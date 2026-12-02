"""Business logic for F11 provider delegations and multi-client console."""

from __future__ import annotations

import hashlib
import json
import secrets
from datetime import UTC, datetime, timedelta
from uuid import UUID

from fastapi import HTTPException, status
from redis.asyncio import Redis
from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import set_tenant_context
from app.core.logging import get_logger
from app.modules.assets.models import Asset
from app.modules.audit.service import AuditActor, record_audit_event
from app.modules.delegations.models import DelegationInvitation, ProviderDelegation
from app.modules.delegations.schemas import (
    DelegationInvitationCreatedOut,
    ProviderClientSummaryOut,
    ProviderDelegationOut,
)
from app.modules.email_posture.models import EmailPostureCheck
from app.modules.evidence.models import EvidenceRecord
from app.modules.tenants.models import Tenant
from app.modules.threat_intel.models import KevEntry
from app.modules.vulnerabilities.models import Vulnerability

logger = get_logger(__name__)

_SUMMARY_CACHE_TTL_SECONDS = 300


def _hash_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def _summary_cache_key(provider_tenant_id: UUID, client_tenant_id: UUID) -> str:
    return f"provider_console:summary:{provider_tenant_id}:{client_tenant_id}"


async def invalidate_provider_client_cache(
    redis: Redis | None,
    provider_tenant_id: UUID,
    client_tenant_id: UUID,
) -> None:
    if redis is None:
        return
    try:
        await redis.delete(_summary_cache_key(provider_tenant_id, client_tenant_id))
    except Exception:
        logger.warning(
            "provider_console_cache_invalidate_failed",
            provider_tenant_id=str(provider_tenant_id),
            client_tenant_id=str(client_tenant_id),
        )


async def create_delegation_invitation(
    db: AsyncSession,
    *,
    client_tenant_id: UUID,
    created_by_user_id: UUID,
    permissions: list[str],
    delegation_days: int,
    invitation_days: int,
    ip: str | None = None,
) -> DelegationInvitationCreatedOut:
    now = datetime.now(UTC)
    raw_token = secrets.token_urlsafe(32)
    invitation = DelegationInvitation(
        client_tenant_id=client_tenant_id,
        created_by_user_id=created_by_user_id,
        permissions=list(permissions),
        delegation_expires_at=now + timedelta(days=delegation_days),
        token_hash=_hash_token(raw_token),
        expires_at=now + timedelta(days=invitation_days),
    )
    db.add(invitation)
    await db.flush()

    await record_audit_event(
        db,
        action="delegation.invitation_created",
        target_type="delegation_invitation",
        target_id=invitation.id,
        actor=AuditActor(
            actor_type="user",
            user_id=created_by_user_id,
            tenant_id=client_tenant_id,
        ),
        metadata={"permissions": list(permissions), "delegation_days": delegation_days},
        ip=ip,
    )
    await db.commit()
    return DelegationInvitationCreatedOut(
        id=invitation.id,
        token=raw_token,
        permissions=list(invitation.permissions),
        expires_at=invitation.expires_at,
        delegation_expires_at=invitation.delegation_expires_at,
    )


async def accept_delegation_invitation(
    db: AsyncSession,
    *,
    provider_tenant_id: UUID,
    provider_user_id: UUID,
    raw_token: str,
    redis: Redis | None = None,
    ip: str | None = None,
) -> ProviderDelegationOut:
    token_hash = _hash_token(raw_token.strip())
    now = datetime.now(UTC)

    await db.execute(
        text(
            "SELECT "
            "set_config('app.is_superadmin', 'true', true), "
            "set_config('app.current_tenant', '', true)"
        )
    )
    try:
        inv_res = await db.execute(
            select(DelegationInvitation)
            .where(DelegationInvitation.token_hash == token_hash)
            .with_for_update()
        )
        invitation = inv_res.scalar_one_or_none()
        if (
            invitation is None
            or invitation.used_at is not None
            or invitation.expires_at <= now
            or invitation.delegation_expires_at <= now
        ):
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Invitación no encontrada o expirada",
            )
        if invitation.client_tenant_id == provider_tenant_id:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Un tenant no puede delegarse a sí mismo",
            )

        client_tenant = await db.get(Tenant, invitation.client_tenant_id)
        if client_tenant is None or not client_tenant.is_active:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Tenant cliente inactivo o no encontrado",
            )

        existing = (
            await db.execute(
                select(ProviderDelegation).where(
                    ProviderDelegation.provider_tenant_id == provider_tenant_id,
                    ProviderDelegation.client_tenant_id == invitation.client_tenant_id,
                    ProviderDelegation.status == "active",
                )
            )
        ).scalar_one_or_none()
        if existing is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Ya existe una delegación activa para este cliente",
            )

        delegation = ProviderDelegation(
            provider_tenant_id=provider_tenant_id,
            client_tenant_id=invitation.client_tenant_id,
            permissions=list(invitation.permissions),
            status="active",
            created_by_user_id=invitation.created_by_user_id,
            expires_at=invitation.delegation_expires_at,
        )
        db.add(delegation)
        invitation.used_at = now
        invitation.used_by_provider_tenant_id = provider_tenant_id
        try:
            await db.flush()
        except IntegrityError as exc:
            await db.rollback()
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Ya existe una delegación activa para este cliente",
            ) from exc

        await set_tenant_context(db, invitation.client_tenant_id, False)
        await record_audit_event(
            db,
            action="delegation.activated",
            target_type="provider_delegation",
            target_id=delegation.id,
            actor=AuditActor(
                actor_type="provider",
                user_id=provider_user_id,
                tenant_id=invitation.client_tenant_id,
            ),
            tenant_id=invitation.client_tenant_id,
            metadata={
                "provider_tenant_id": str(provider_tenant_id),
                "permissions": list(delegation.permissions),
            },
            ip=ip,
        )
        await db.commit()
    finally:
        await set_tenant_context(db, provider_tenant_id, False)

    await invalidate_provider_client_cache(
        redis, provider_tenant_id, invitation.client_tenant_id
    )
    return ProviderDelegationOut(
        id=delegation.id,
        provider_tenant_id=delegation.provider_tenant_id,
        client_tenant_id=delegation.client_tenant_id,
        client_name=client_tenant.name,
        permissions=list(delegation.permissions),
        status=delegation.status,
        expires_at=delegation.expires_at,
        revoked_at=delegation.revoked_at,
        created_at=delegation.created_at,
    )


async def _fetch_tenant_map(
    db: AsyncSession,
    tenant_ids: list[UUID],
    *,
    restore_tenant_id: UUID,
) -> dict[UUID, Tenant]:
    if not tenant_ids:
        return {}
    await db.execute(
        text(
            "SELECT "
            "set_config('app.is_superadmin', 'true', true), "
            "set_config('app.current_tenant', '', true)"
        )
    )
    try:
        rows = (
            await db.execute(select(Tenant).where(Tenant.id.in_(tenant_ids)))
        ).scalars().all()
        return {t.id: t for t in rows}
    finally:
        await set_tenant_context(db, restore_tenant_id, False)


async def list_granted_delegations(
    db: AsyncSession,
    *,
    client_tenant_id: UUID,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[ProviderDelegationOut], int]:
    total = (
        await db.execute(
            select(func.count(ProviderDelegation.id)).where(
                ProviderDelegation.client_tenant_id == client_tenant_id
            )
        )
    ).scalar_one()
    delegations = (
        await db.execute(
            select(ProviderDelegation)
            .where(ProviderDelegation.client_tenant_id == client_tenant_id)
            .order_by(ProviderDelegation.created_at.desc())
            .limit(limit)
            .offset(offset)
        )
    ).scalars().all()
    tenants = await _fetch_tenant_map(
        db,
        [d.provider_tenant_id for d in delegations],
        restore_tenant_id=client_tenant_id,
    )
    items = [
        ProviderDelegationOut(
            id=d.id,
            provider_tenant_id=d.provider_tenant_id,
            client_tenant_id=d.client_tenant_id,
            provider_name=tenants[d.provider_tenant_id].name
            if d.provider_tenant_id in tenants
            else None,
            permissions=list(d.permissions),
            status=d.status,
            expires_at=d.expires_at,
            revoked_at=d.revoked_at,
            created_at=d.created_at,
        )
        for d in delegations
    ]
    return items, int(total)


async def list_received_delegations(
    db: AsyncSession,
    *,
    provider_tenant_id: UUID,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[ProviderDelegationOut], int]:
    total = (
        await db.execute(
            select(func.count(ProviderDelegation.id)).where(
                ProviderDelegation.provider_tenant_id == provider_tenant_id
            )
        )
    ).scalar_one()
    delegations = (
        await db.execute(
            select(ProviderDelegation)
            .where(ProviderDelegation.provider_tenant_id == provider_tenant_id)
            .order_by(ProviderDelegation.created_at.desc())
            .limit(limit)
            .offset(offset)
        )
    ).scalars().all()
    tenants = await _fetch_tenant_map(
        db,
        [d.client_tenant_id for d in delegations],
        restore_tenant_id=provider_tenant_id,
    )
    items = [
        ProviderDelegationOut(
            id=d.id,
            provider_tenant_id=d.provider_tenant_id,
            client_tenant_id=d.client_tenant_id,
            client_name=tenants[d.client_tenant_id].name
            if d.client_tenant_id in tenants
            else None,
            permissions=list(d.permissions),
            status=d.status,
            expires_at=d.expires_at,
            revoked_at=d.revoked_at,
            created_at=d.created_at,
        )
        for d in delegations
    ]
    return items, int(total)


async def revoke_delegation(
    db: AsyncSession,
    *,
    delegation_id: UUID,
    client_tenant_id: UUID,
    actor_user_id: UUID,
    redis: Redis | None = None,
    ip: str | None = None,
) -> ProviderDelegationOut:
    delegation = (
        await db.execute(
            select(ProviderDelegation).where(
                ProviderDelegation.id == delegation_id,
                ProviderDelegation.client_tenant_id == client_tenant_id,
            )
        )
    ).scalar_one_or_none()
    if delegation is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Delegación no encontrada",
        )
    if delegation.status == "revoked":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="La delegación ya está revocada",
        )

    now = datetime.now(UTC)
    delegation.status = "revoked"
    delegation.revoked_at = now
    delegation.revoked_by_user_id = actor_user_id

    await record_audit_event(
        db,
        action="delegation.revoked",
        target_type="provider_delegation",
        target_id=delegation.id,
        actor=AuditActor(
            actor_type="user",
            user_id=actor_user_id,
            tenant_id=client_tenant_id,
        ),
        metadata={"provider_tenant_id": str(delegation.provider_tenant_id)},
        ip=ip,
    )
    await db.commit()
    await invalidate_provider_client_cache(
        redis, delegation.provider_tenant_id, delegation.client_tenant_id
    )
    return ProviderDelegationOut(
        id=delegation.id,
        provider_tenant_id=delegation.provider_tenant_id,
        client_tenant_id=delegation.client_tenant_id,
        permissions=list(delegation.permissions),
        status=delegation.status,
        expires_at=delegation.expires_at,
        revoked_at=delegation.revoked_at,
        created_at=delegation.created_at,
    )


async def _compute_client_metrics(
    db: AsyncSession,
    *,
    provider_tenant_id: UUID,
    client_tenant_id: UUID,
) -> tuple[int, int, str | None, datetime | None]:
    await set_tenant_context(db, client_tenant_id, False)
    try:
        asset_count = int(
            (
                await db.execute(
                    select(func.count(Asset.id)).where(
                        Asset.tenant_id == client_tenant_id
                    )
                )
            ).scalar_one()
        )
        open_kev_count = int(
            (
                await db.execute(
                    select(func.count(Vulnerability.id))
                    .join(KevEntry, Vulnerability.cve_id == KevEntry.cve_id)
                    .where(
                        Vulnerability.tenant_id == client_tenant_id,
                        Vulnerability.status == "open",
                        KevEntry.is_active.is_(True),
                    )
                )
            ).scalar_one()
        )
        email_posture_status = (
            await db.execute(
                select(EmailPostureCheck.overall)
                .where(EmailPostureCheck.tenant_id == client_tenant_id)
                .order_by(EmailPostureCheck.checked_at.desc())
                .limit(1)
            )
        ).scalar_one_or_none()
        last_evidence_at = (
            await db.execute(
                select(func.max(EvidenceRecord.created_at)).where(
                    EvidenceRecord.tenant_id == client_tenant_id
                )
            )
        ).scalar_one_or_none()
    finally:
        await set_tenant_context(db, provider_tenant_id, False)
    return asset_count, open_kev_count, email_posture_status, last_evidence_at


async def list_provider_clients_summary(
    db: AsyncSession,
    *,
    provider_tenant_id: UUID,
    redis: Redis | None = None,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[ProviderClientSummaryOut], int]:
    now = datetime.now(UTC)
    delegations = (
        await db.execute(
            select(ProviderDelegation)
            .where(
                ProviderDelegation.provider_tenant_id == provider_tenant_id,
                ProviderDelegation.status == "active",
                ProviderDelegation.revoked_at.is_(None),
                ProviderDelegation.expires_at > now,
            )
            .order_by(ProviderDelegation.created_at.desc())
        )
    ).scalars().all()
    tenants = await _fetch_tenant_map(
        db,
        [d.client_tenant_id for d in delegations],
        restore_tenant_id=provider_tenant_id,
    )
    active_pairs = [
        (d, tenants[d.client_tenant_id].name)
        for d in delegations
        if d.client_tenant_id in tenants and tenants[d.client_tenant_id].is_active
    ]
    active_pairs.sort(key=lambda pair: pair[1])
    total = len(active_pairs)
    rows = active_pairs[offset : offset + limit]

    readable_rows = [
        (idx, d) for idx, (d, _name) in enumerate(rows) if "read" in d.permissions
    ]
    cached_by_idx: dict[int, str | None] = {}
    if redis is not None and readable_rows:
        cache_keys = [
            _summary_cache_key(provider_tenant_id, d.client_tenant_id)
            for _idx, d in readable_rows
        ]
        try:
            raw_values = await redis.mget(cache_keys)
            for (idx, _d), val in zip(readable_rows, raw_values, strict=True):
                cached_by_idx[idx] = val
        except Exception:
            cached_by_idx = {}

    pending_cache_writes: list[tuple[str, str]] = []
    summaries: list[ProviderClientSummaryOut] = []
    for idx, (delegation, client_name) in enumerate(rows):
        if "read" not in delegation.permissions:
            asset_count = 0
            open_kev_count = 0
            email_posture_status = None
            last_evidence_at = None
        else:
            cached_raw = cached_by_idx.get(idx)
            if cached_raw is not None:
                cached = json.loads(cached_raw)
                asset_count = int(cached["asset_count"])
                open_kev_count = int(cached["open_kev_count"])
                email_posture_status = cached.get("email_posture_status")
                last_ev_raw = cached.get("last_evidence_at")
                last_evidence_at = (
                    datetime.fromisoformat(last_ev_raw) if last_ev_raw else None
                )
            else:
                (
                    asset_count,
                    open_kev_count,
                    email_posture_status,
                    last_evidence_at,
                ) = await _compute_client_metrics(
                    db,
                    provider_tenant_id=provider_tenant_id,
                    client_tenant_id=delegation.client_tenant_id,
                )
                if redis is not None:
                    pending_cache_writes.append(
                        (
                            _summary_cache_key(
                                provider_tenant_id, delegation.client_tenant_id
                            ),
                            json.dumps(
                                {
                                    "asset_count": asset_count,
                                    "open_kev_count": open_kev_count,
                                    "email_posture_status": email_posture_status,
                                    "last_evidence_at": (
                                        last_evidence_at.isoformat()
                                        if last_evidence_at
                                        else None
                                    ),
                                }
                            ),
                        )
                    )

        summaries.append(
            ProviderClientSummaryOut(
                client_tenant_id=delegation.client_tenant_id,
                client_name=client_name,
                delegation_id=delegation.id,
                permissions=list(delegation.permissions),
                expires_at=delegation.expires_at,
                asset_count=asset_count,
                open_kev_count=open_kev_count,
                email_posture_status=email_posture_status,
                last_evidence_at=last_evidence_at,
            )
        )

    if redis is not None and pending_cache_writes:
        try:
            async with redis.pipeline(transaction=False) as pipe:
                for key, payload in pending_cache_writes:
                    pipe.setex(key, _SUMMARY_CACHE_TTL_SECONDS, payload)
                await pipe.execute()
        except Exception:
            logger.warning(
                "provider_console_cache_write_failed",
                provider_tenant_id=str(provider_tenant_id),
            )
    return summaries, total
