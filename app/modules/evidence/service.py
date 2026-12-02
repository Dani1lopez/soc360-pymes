"""Evidence service: hash-chained, Ed25519-signed records and key lifecycle (F04)."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.modules.audit.service import AuditActor, record_audit_event
from app.modules.evidence.keys import KeyStatus, SigningKeyProvider
from app.modules.evidence.models import EvidenceChainHead, EvidenceRecord, SigningKey
from app.modules.evidence.signing import (
    GENESIS_PREV_HASH,
    compute_payload_hash,
    compute_record_hash,
    sign_record_hash,
)

MAX_EXPORT_RECORDS = 10_000


class EvidenceService:
    """Creates, lists, and exports signed, hash-chained evidence records."""

    def __init__(self, provider: SigningKeyProvider) -> None:
        self._provider = provider

    @property
    def key_id(self) -> str:
        return self._provider.key_id

    @classmethod
    def from_settings(cls) -> EvidenceService:
        """Instantiate from global Settings; fails closed if signing key is missing."""
        priv = (
            settings.EVIDENCE_SIGNING_PRIVATE_KEY.get_secret_value()
            if settings.EVIDENCE_SIGNING_PRIVATE_KEY
            else None
        )
        provider = SigningKeyProvider.from_config(
            key_id=settings.EVIDENCE_SIGNING_KEY_ID,
            private_key_b64=priv,
            key_file=settings.EVIDENCE_SIGNING_KEY_FILE,
        )
        return cls(provider)

    async def ensure_key_registered(self, db: AsyncSession) -> None:
        """Register the active public key in ``signing_keys`` if not already present.

        Requires superadmin RLS context (startup or admin operation).
        """
        stmt = (
            pg_insert(SigningKey)
            .values(
                key_id=self._provider.key_id,
                public_key=self._provider.public_key_b64,
                status="active",
            )
            .on_conflict_do_nothing(index_elements=["key_id"])
        )
        await db.execute(stmt)

    async def record_evidence(
        self,
        db: AsyncSession,
        *,
        tenant_id: uuid.UUID,
        kind: str,
        subject: str,
        observed_at: datetime,
        valid_until: datetime | None,
        payload: dict[str, Any],
        idempotency_key: str,
        schema_version: int = 1,
        supersedes_id: uuid.UUID | None = None,
    ) -> EvidenceRecord:
        """Append a signed, hash-chained evidence record idempotently."""
        existing = (
            await db.execute(
                select(EvidenceRecord).where(
                    EvidenceRecord.tenant_id == tenant_id,
                    EvidenceRecord.idempotency_key == idempotency_key,
                )
            )
        ).scalar_one_or_none()
        if existing is not None:
            return existing

        # Ensure chain head exists, then lock it for this tenant
        await db.execute(
            pg_insert(EvidenceChainHead)
            .values(
                tenant_id=tenant_id,
                last_seq=0,
                last_hash=GENESIS_PREV_HASH,
            )
            .on_conflict_do_nothing(index_elements=["tenant_id"])
        )
        head = (
            await db.execute(
                select(EvidenceChainHead)
                .where(EvidenceChainHead.tenant_id == tenant_id)
                .with_for_update()
            )
        ).scalar_one()

        # Re-check idempotency after acquiring lock in case of concurrent replay
        existing_after_lock = (
            await db.execute(
                select(EvidenceRecord).where(
                    EvidenceRecord.tenant_id == tenant_id,
                    EvidenceRecord.idempotency_key == idempotency_key,
                )
            )
        ).scalar_one_or_none()
        if existing_after_lock is not None:
            return existing_after_lock

        next_seq = head.last_seq + 1
        prev_hash = head.last_hash
        canonical_payload = {**payload, "schema_version": schema_version}
        payload_hash = compute_payload_hash(canonical_payload)
        record_hash = compute_record_hash(
            seq=next_seq,
            kind=kind,
            payload_hash=payload_hash,
            prev_hash=prev_hash,
            observed_at=observed_at,
        )
        signature = sign_record_hash(self._provider, record_hash)

        record = EvidenceRecord(
            tenant_id=tenant_id,
            seq=next_seq,
            kind=kind,
            subject=subject,
            observed_at=observed_at,
            valid_until=valid_until,
            schema_version=schema_version,
            payload=canonical_payload,
            payload_hash=payload_hash,
            prev_hash=prev_hash,
            record_hash=record_hash,
            signature=signature,
            key_id=self._provider.key_id,
            supersedes_id=supersedes_id,
            idempotency_key=idempotency_key,
        )
        db.add(record)
        await db.flush()

        await db.execute(
            update(EvidenceChainHead)
            .where(EvidenceChainHead.tenant_id == tenant_id)
            .values(
                last_seq=next_seq,
                last_hash=record_hash,
                updated_at=datetime.now(UTC),
            )
        )
        return record

    async def list_evidence(
        self,
        db: AsyncSession,
        *,
        tenant_id: uuid.UUID,
        kind: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[EvidenceRecord], int]:
        """List evidence records for a tenant, ordered by seq DESC."""
        filters = [EvidenceRecord.tenant_id == tenant_id]
        if kind is not None:
            filters.append(EvidenceRecord.kind == kind)

        total = (
            await db.execute(
                select(func.count()).select_from(EvidenceRecord).where(*filters)
            )
        ).scalar_one()

        rows = (
            await db.execute(
                select(EvidenceRecord)
                .where(*filters)
                .order_by(EvidenceRecord.seq.desc())
                .limit(limit)
                .offset(offset)
            )
        ).scalars().all()
        return list(rows), int(total)

    async def export_bundle(
        self,
        db: AsyncSession,
        *,
        tenant_id: uuid.UUID,
        actor_user_id: uuid.UUID | None,
        from_dt: datetime | None = None,
        to_dt: datetime | None = None,
        ip_address: str | None = None,
    ) -> dict[str, Any]:
        """Export up to MAX_EXPORT_RECORDS evidence records + used public keys."""
        filters = [EvidenceRecord.tenant_id == tenant_id]
        if from_dt is not None:
            filters.append(EvidenceRecord.observed_at >= from_dt)
        if to_dt is not None:
            filters.append(EvidenceRecord.observed_at <= to_dt)

        records = (
            await db.execute(
                select(EvidenceRecord)
                .where(*filters)
                .order_by(EvidenceRecord.seq.asc())
                .limit(MAX_EXPORT_RECORDS)
            )
        ).scalars().all()

        key_ids = sorted({r.key_id for r in records})
        keys: list[SigningKey] = []
        if key_ids:
            keys = list(
                (
                    await db.execute(
                        select(SigningKey).where(SigningKey.key_id.in_(key_ids))
                    )
                )
                .scalars()
                .all()
            )

        actor = (
            AuditActor(actor_type="user", user_id=actor_user_id, tenant_id=tenant_id)
            if actor_user_id
            else AuditActor(actor_type="system", tenant_id=tenant_id)
        )
        await record_audit_event(
            db,
            tenant_id=tenant_id,
            actor=actor,
            action="evidence.exported",
            target_type="evidence_bundle",
            target_id=str(tenant_id),
            metadata={"record_count": len(records)},
            ip=ip_address,
        )

        return {
            "spec_version": "1.0",
            "exported_at": datetime.now(UTC),
            "tenant_id": str(tenant_id),
            "records": records,
            "keys": keys,
        }


async def update_signing_key_status(
    db: AsyncSession,
    *,
    key_id: str,
    new_status: KeyStatus,
    actor_user_id: uuid.UUID | None,
    reason: str | None = None,
    ip_address: str | None = None,
) -> SigningKey:
    """Retire or revoke a signing key (requires superadmin context) and audit it."""
    key = (
        await db.execute(select(SigningKey).where(SigningKey.key_id == key_id))
    ).scalar_one_or_none()
    if key is None:
        raise ValueError(f"Signing key {key_id!r} not found")

    now = datetime.now(UTC)
    values: dict[str, Any] = {"status": new_status}
    if new_status == "retired":
        values["retired_at"] = now
    elif new_status == "revoked":
        values["revoked_at"] = now
        values["revocation_reason"] = reason or "manual_revocation"

    await db.execute(
        update(SigningKey).where(SigningKey.key_id == key_id).values(**values)
    )
    await db.refresh(key)

    action = "signing_key.revoked" if new_status == "revoked" else "signing_key.retired"
    actor = (
        AuditActor(actor_type="user", user_id=actor_user_id)
        if actor_user_id
        else AuditActor(actor_type="system")
    )
    await record_audit_event(
        db,
        tenant_id=None,
        actor=actor,
        action=action,
        target_type="signing_key",
        target_id=key_id,
        metadata={"status": new_status, "reason": reason or ""},
        ip=ip_address,
    )
    return key
