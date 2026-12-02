"""Service layer for F08 declared incidents and customer notifications."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy import and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import set_tenant_context
from app.modules.audit.service import AuditActor, record_audit_event
from app.modules.incidents.deadlines import compute_orientative_deadlines
from app.modules.incidents.models import Incident
from app.modules.notifications.service import create_notification_idempotent
from app.modules.sharing.models import ShareGrant, TenantRelationship
from app.modules.tenants.models import Tenant


class IncidentNotFoundError(LookupError):
    """Raised when an incident does not exist in the current tenant."""


class IncidentAlreadyClosedError(ValueError):
    """Raised when attempting to close an already closed incident."""


async def _find_connected_customer_ids(
    db: AsyncSession, *, supplier_tenant_id: uuid.UUID
) -> tuple[str, list[uuid.UUID]]:
    """Return supplier name and active customers with any valid ShareGrant."""
    now = datetime.now(UTC)
    supplier_name = (
        await db.execute(select(Tenant.name).where(Tenant.id == supplier_tenant_id))
    ).scalar_one_or_none() or "Proveedor"

    customer_ids = list(
        (
            await db.execute(
                select(TenantRelationship.customer_tenant_id)
                .join(
                    ShareGrant,
                    ShareGrant.relationship_id == TenantRelationship.id,
                )
                .where(
                    and_(
                        TenantRelationship.supplier_tenant_id == supplier_tenant_id,
                        TenantRelationship.status == "active",
                        ShareGrant.revoked_at.is_(None),
                        or_(
                            ShareGrant.expires_at.is_(None),
                            ShareGrant.expires_at > now,
                        ),
                    )
                )
                .distinct()
            )
        )
        .scalars()
        .all()
    )
    return supplier_name, customer_ids


async def _notify_customers_for_incident(
    db: AsyncSession,
    *,
    supplier_tenant_id: uuid.UUID,
    supplier_name: str,
    customer_ids: list[uuid.UUID],
    kind: str,
    title: str,
    body: str,
    dedup_key: str,
) -> None:
    """Append notification in each customer's RLS context without superadmin."""
    if not customer_ids:
        return
    try:
        for customer_id in customer_ids:
            await set_tenant_context(db, customer_id, is_superadmin=False)
            await create_notification_idempotent(
                db,
                tenant_id=customer_id,
                kind=kind,
                title=title,
                body=body,
                link=f"/app/proveedores/{supplier_tenant_id}",
                dedup_key=dedup_key,
            )
    finally:
        await set_tenant_context(db, supplier_tenant_id, is_superadmin=False)


async def declare_incident(
    db: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    user_id: uuid.UUID,
    category: str,
    affects_personal_data: bool,
    chile_applies: bool,
    summary_for_customers: str,
    ip: str | None = None,
) -> Incident:
    """Declare an incident, audit it (F01), and notify connected customers."""
    incident = Incident(
        id=uuid.uuid4(),
        tenant_id=tenant_id,
        declared_by=user_id,
        declared_at=datetime.now(UTC),
        category=category,
        affects_personal_data=affects_personal_data,
        chile_applies=chile_applies,
        summary_for_customers=summary_for_customers,
        status="open",
    )
    db.add(incident)
    await db.flush()

    await record_audit_event(
        db,
        action="incident.declared",
        target_type="incident",
        target_id=incident.id,
        actor=AuditActor(actor_type="user", user_id=user_id, tenant_id=tenant_id),
        tenant_id=tenant_id,
        metadata={
            "category": category,
            "affects_personal_data": affects_personal_data,
            "chile_applies": chile_applies,
        },
        ip=ip,
    )

    supplier_name, customer_ids = await _find_connected_customer_ids(
        db, supplier_tenant_id=tenant_id
    )
    deadlines = compute_orientative_deadlines(
        declared_at=incident.declared_at,
        affects_personal_data=affects_personal_data,
        chile_applies=chile_applies,
    )
    deadline_summary = "; ".join(
        f"{d.framework} {d.title} ({d.due_at.strftime('%Y-%m-%d %H:%M UTC')})"
        for d in deadlines
    )
    plain_summary = summary_for_customers.strip()
    body = f"{supplier_name} ha declarado un incidente ({category}): {plain_summary}"
    if deadline_summary:
        body = f"{body} | Plazos orientativos: {deadline_summary}."
    await _notify_customers_for_incident(
        db,
        supplier_tenant_id=tenant_id,
        supplier_name=supplier_name,
        customer_ids=customer_ids,
        kind="incident_declared",
        title=f"Incidente declarado por {supplier_name}",
        body=body,
        dedup_key=f"incident_declared:{incident.id}",
    )
    return incident


async def close_incident(
    db: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    user_id: uuid.UUID,
    incident_id: uuid.UUID,
    reason: str,
    ip: str | None = None,
) -> Incident:
    """Close an incident with reason (never deleted) and notify customers."""
    incident = await get_incident(db, tenant_id=tenant_id, incident_id=incident_id)
    if incident is None:
        raise IncidentNotFoundError("Incident not found")
    if incident.status == "closed":
        raise IncidentAlreadyClosedError("Incident is already closed")

    incident.status = "closed"
    incident.closed_at = datetime.now(UTC)
    incident.closed_reason = reason
    await db.flush()

    await record_audit_event(
        db,
        action="incident.closed",
        target_type="incident",
        target_id=incident.id,
        actor=AuditActor(actor_type="user", user_id=user_id, tenant_id=tenant_id),
        tenant_id=tenant_id,
        metadata={"reason_length": len(reason)},
        ip=ip,
    )

    supplier_name, customer_ids = await _find_connected_customer_ids(
        db, supplier_tenant_id=tenant_id
    )
    plain_reason = reason.strip()
    await _notify_customers_for_incident(
        db,
        supplier_tenant_id=tenant_id,
        supplier_name=supplier_name,
        customer_ids=customer_ids,
        kind="incident_closed",
        title=f"Incidente cerrado por {supplier_name}",
        body=f"{supplier_name} ha cerrado el incidente: {plain_reason}",
        dedup_key=f"incident_closed:{incident.id}",
    )
    return incident


async def get_incident(
    db: AsyncSession, *, tenant_id: uuid.UUID, incident_id: uuid.UUID
) -> Incident | None:
    """Fetch a single incident belonging to the tenant."""
    return (
        await db.execute(
            select(Incident).where(
                and_(Incident.id == incident_id, Incident.tenant_id == tenant_id)
            )
        )
    ).scalar_one_or_none()


async def list_incidents(
    db: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    limit: int = 25,
    offset: int = 0,
) -> tuple[list[Incident], int]:
    """Return paginated incidents for the tenant."""
    total = int(
        (
            await db.execute(
                select(func.count(Incident.id)).where(Incident.tenant_id == tenant_id)
            )
        ).scalar_one()
    )
    rows = (
        await db.execute(
            select(Incident)
            .where(Incident.tenant_id == tenant_id)
            .order_by(Incident.declared_at.desc())
            .limit(limit)
            .offset(offset)
        )
    ).scalars().all()
    return list(rows), total
