"""Fraud indicators logic: trust weighting, auto-dismiss, disputes, expiry, visibility (F09 Slice C)."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import set_tenant_context
from app.modules.assets.models import Asset
from app.modules.assets.ownership.models import AssetOwnershipDeclaration
from app.modules.audit.service import AuditActor, record_audit_event
from app.modules.collective_defense.iban import hmac_iban
from app.modules.collective_defense.lookalike import normalize_domain
from app.modules.collective_defense.models import FraudIndicator
from app.modules.notifications.service import create_notification_idempotent
from app.modules.sharing.models import TenantRelationship

DEFAULT_INDICATOR_TTL_DAYS = 180

# Anti-poisoning weights
BASE_REPORTER_WEIGHT = 0.1
VERIFIED_DOMAIN_BONUS = 0.4
ACTIVE_RELATIONSHIP_BONUS = 0.4
MAX_REPORTER_WEIGHT = 1.0


class IndicatorNotFoundError(LookupError):
    """Raised when an indicator does not exist or is not visible to the tenant."""


class IndicatorPermissionError(PermissionError):
    """Raised when a tenant is not authorized to target or mutate an indicator."""


async def compute_reporter_weight(db: AsyncSession, *, tenant_id: uuid.UUID) -> float:
    """Compute trust weight for a reporting tenant to mitigate poisoning.

    Unverified tenants with no active relationships get low weight (0.1).
    Tenants with verified domain ownership (+0.4) and active relationships (+0.4)
    get higher weight (up to 1.0).
    """
    verified_domains = int(
        (
            await db.execute(
                select(func.count(AssetOwnershipDeclaration.id)).where(
                    and_(
                        AssetOwnershipDeclaration.tenant_id == tenant_id,
                        AssetOwnershipDeclaration.status == "verified",
                    )
                )
            )
        ).scalar_one()
    )
    active_rels = int(
        (
            await db.execute(
                select(func.count(TenantRelationship.id)).where(
                    and_(
                        TenantRelationship.status == "active",
                        or_(
                            TenantRelationship.supplier_tenant_id == tenant_id,
                            TenantRelationship.customer_tenant_id == tenant_id,
                        ),
                    )
                )
            )
        ).scalar_one()
    )
    weight = BASE_REPORTER_WEIGHT
    if verified_domains > 0:
        weight += VERIFIED_DOMAIN_BONUS
    if active_rels > 0:
        weight += ACTIVE_RELATIONSHIP_BONUS
    return min(round(weight, 2), MAX_REPORTER_WEIGHT)


async def _find_verified_domain_owner(
    db: AsyncSession,
    *,
    domain: str,
    restore_tenant_id: uuid.UUID,
) -> uuid.UUID | None:
    """Return the tenant_id that has verified ownership of `domain`, if any."""
    await set_tenant_context(db, None, is_superadmin=True)
    try:
        row = (
            await db.execute(
                select(Asset.tenant_id)
                .join(
                    AssetOwnershipDeclaration,
                    AssetOwnershipDeclaration.asset_id == Asset.id,
                )
                .where(
                    and_(
                        func.lower(Asset.value) == domain.lower(),
                        AssetOwnershipDeclaration.status == "verified",
                    )
                )
                .limit(1)
            )
        ).scalar_one_or_none()
        return row
    finally:
        await set_tenant_context(db, restore_tenant_id)


async def report_indicator(
    db: AsyncSession,
    *,
    reporter_tenant_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    kind: str,
    raw_value: str,
    target_tenant_id: uuid.UUID | None,
    reason: str,
    iban_hmac_secret: str,
) -> FraudIndicator:
    """Create a suspected indicator, auto-dismissing if it is a verified owned domain."""
    if kind == "domain":
        value = normalize_domain(raw_value)
    else:
        # Accept either raw IBAN (hashed server-side) or already-64-hex HMAC
        cleaned = raw_value.strip().lower()
        if len(cleaned) == 64 and all(c in "0123456789abcdef" for c in cleaned):
            value = cleaned
        else:
            value = hmac_iban(raw_value, iban_hmac_secret)

    # Finding 1: prevent arbitrary cross-tenant targeting without an active relationship
    if target_tenant_id is not None and target_tenant_id != reporter_tenant_id:
        related_ids = await _get_direct_related_tenant_ids(
            db, tenant_id=reporter_tenant_id
        )
        if str(target_tenant_id) not in {str(r) for r in related_ids}:
            raise IndicatorPermissionError(
                "Active relationship required to target another tenant in an indicator"
            )

    weight = await compute_reporter_weight(db, tenant_id=reporter_tenant_id)
    now = datetime.now(UTC)
    expires_at = now + timedelta(days=DEFAULT_INDICATOR_TTL_DAYS)
    status = "suspected"

    verified_owner_id: uuid.UUID | None = None
    if kind == "domain":
        verified_owner_id = await _find_verified_domain_owner(
            db, domain=value, restore_tenant_id=reporter_tenant_id
        )
        if verified_owner_id is not None:
            status = "dismissed"

    indicator = FraudIndicator(
        id=uuid.uuid4(),
        kind=kind,
        value=value,
        reported_by_tenant_id=reporter_tenant_id,
        target_tenant_id=target_tenant_id or verified_owner_id,
        reason=reason,
        weight=weight,
        status=status,
        expires_at=expires_at,
    )
    db.add(indicator)
    await db.flush()

    await record_audit_event(
        db,
        tenant_id=reporter_tenant_id,
        actor=AuditActor(
            user_id=actor_user_id, actor_type="user", tenant_id=reporter_tenant_id
        ),
        action="collective_defense.indicator_reported",
        target_type="fraud_indicator",
        target_id=str(indicator.id),
        metadata={
            "kind": kind,
            "status": status,
            "weight": weight,
            "auto_dismissed_verified_owner": verified_owner_id is not None,
        },
    )

    if verified_owner_id is not None:
        await set_tenant_context(db, None, is_superadmin=True)
        try:
            await create_notification_idempotent(
                db,
                tenant_id=verified_owner_id,
                kind="collective_defense.domain_report_dismissed",
                title=f"Reporte descartado automáticamente sobre tu dominio {value}",
                body=(
                    f"Se recibió un reporte señalando el dominio {value} como sospechoso, "
                    "pero está verificado como propio en tu cuenta y se descartó automáticamente. "
                    "Revisa tu postura de correo (SPF/DKIM/DMARC) por si alguien intenta suplantarte."
                ),
                link="/collective-defense",
                dedup_key=f"cd:auto-dismiss:{indicator.id}",
            )
        finally:
            await set_tenant_context(db, reporter_tenant_id)

    return indicator


async def _get_direct_related_tenant_ids(
    db: AsyncSession,
    *,
    tenant_id: uuid.UUID,
) -> set[uuid.UUID]:
    """Return tenant IDs with an active direct relationship to `tenant_id`."""
    rows = (
        await db.execute(
            select(
                TenantRelationship.supplier_tenant_id,
                TenantRelationship.customer_tenant_id,
            ).where(
                and_(
                    TenantRelationship.status == "active",
                    or_(
                        TenantRelationship.supplier_tenant_id == tenant_id,
                        TenantRelationship.customer_tenant_id == tenant_id,
                    ),
                )
            )
        )
    ).all()
    related: set[uuid.UUID] = set()
    for sup_id, cust_id in rows:
        if sup_id != tenant_id:
            related.add(sup_id)
        if cust_id != tenant_id:
            related.add(cust_id)
    return related


async def list_visible_indicators(
    db: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    include_expired: bool = False,
    status_filter: str | None = None,
    limit: int = 25,
    offset: int = 0,
) -> tuple[list[FraudIndicator], int]:
    """List indicators visible to `tenant_id` (reporter, target, or direct relationship)."""
    related_ids = await _get_direct_related_tenant_ids(db, tenant_id=tenant_id)
    visibility_clauses = [
        FraudIndicator.reported_by_tenant_id == tenant_id,
        FraudIndicator.target_tenant_id == tenant_id,
    ]
    if related_ids:
        visibility_clauses.append(
            and_(
                FraudIndicator.target_tenant_id.is_not(None),
                FraudIndicator.target_tenant_id.in_(related_ids),
            )
        )
        visibility_clauses.append(
            and_(
                FraudIndicator.target_tenant_id.is_(None),
                FraudIndicator.reported_by_tenant_id.in_(related_ids),
            )
        )
    visibility = or_(*visibility_clauses)
    filters = [visibility]
    if not include_expired:
        filters.append(FraudIndicator.expires_at > datetime.now(UTC))
    if status_filter is not None:
        filters.append(FraudIndicator.status == status_filter)

    total = int(
        (
            await db.execute(select(func.count(FraudIndicator.id)).where(*filters))
        ).scalar_one()
    )
    rows = (
        await db.execute(
            select(FraudIndicator)
            .where(*filters)
            .order_by(FraudIndicator.created_at.desc())
            .limit(limit)
            .offset(offset)
        )
    ).scalars().all()
    return list(rows), total


async def dispute_indicator(
    db: AsyncSession,
    *,
    indicator_id: uuid.UUID,
    tenant_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    reason: str,
) -> FraudIndicator:
    """Transition an indicator to `disputed` so it is no longer shown as suspected."""
    indicator = (
        await db.execute(
            select(FraudIndicator).where(FraudIndicator.id == indicator_id)
        )
    ).scalar_one_or_none()
    if indicator is None:
        raise IndicatorNotFoundError("Indicator not found")

    if (
        indicator.target_tenant_id is not None
        and indicator.target_tenant_id != tenant_id
        and indicator.reported_by_tenant_id != tenant_id
    ):
        raise IndicatorPermissionError(
            "Only the affected or reporting tenant may dispute this indicator"
        )

    indicator.status = "disputed"
    indicator.dispute_reason = reason
    indicator.disputed_by_tenant_id = tenant_id
    indicator.disputed_at = datetime.now(UTC)
    await db.flush()

    await record_audit_event(
        db,
        tenant_id=tenant_id,
        actor=AuditActor(user_id=actor_user_id, actor_type="user", tenant_id=tenant_id),
        action="collective_defense.indicator_disputed",
        target_type="fraud_indicator",
        target_id=str(indicator.id),
        metadata={"kind": indicator.kind},
    )
    return indicator


async def dismiss_indicator(
    db: AsyncSession,
    *,
    indicator_id: uuid.UUID,
    tenant_id: uuid.UUID,
    actor_user_id: uuid.UUID,
) -> FraudIndicator:
    """Dismiss an indicator (reporter or target tenant)."""
    indicator = (
        await db.execute(
            select(FraudIndicator).where(
                and_(
                    FraudIndicator.id == indicator_id,
                    or_(
                        FraudIndicator.reported_by_tenant_id == tenant_id,
                        FraudIndicator.target_tenant_id == tenant_id,
                    ),
                )
            )
        )
    ).scalar_one_or_none()
    if indicator is None:
        raise IndicatorNotFoundError("Indicator not found")

    if (
        indicator.target_tenant_id is not None
        and indicator.target_tenant_id != tenant_id
        and indicator.reported_by_tenant_id != tenant_id
    ):
        raise IndicatorPermissionError(
            "Only the affected or reporting tenant may dispute this indicator"
        )

    indicator.status = "dismissed"
    await db.flush()

    await record_audit_event(
        db,
        tenant_id=tenant_id,
        actor=AuditActor(user_id=actor_user_id, actor_type="user", tenant_id=tenant_id),
        action="collective_defense.indicator_dismissed",
        target_type="fraud_indicator",
        target_id=str(indicator.id),
        metadata={"kind": indicator.kind},
    )
    return indicator
