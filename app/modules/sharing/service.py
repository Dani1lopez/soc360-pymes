"""Service layer for F06 consented sharing (relationships & invitations)."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Literal
from uuid import UUID

from sqlalchemy import and_, func, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import set_tenant_context
from app.modules.sharing.invitations import (
    InvitationError,
    create_invitation_record,
    redeem_invitation_token,
)
from app.modules.sharing.models import (
    RelationshipInvitation,
    ShareGrant,
    TenantRelationship,
)


class SharingNotFoundError(LookupError):
    """Raised when a relationship or grant does not exist or is inaccessible."""


class SharingConflictError(ValueError):
    """Raised when a non-revoked relationship already exists between the pair."""


async def create_invitation(
    db: AsyncSession,
    *,
    created_by_tenant_id: UUID,
    direction: str,
) -> tuple[RelationshipInvitation, str]:
    """Create a single-use invitation for the current tenant."""
    return await create_invitation_record(
        db,
        created_by_tenant_id=created_by_tenant_id,
        direction=direction,
    )


async def accept_invitation(
    db: AsyncSession,
    *,
    raw_token: str,
    accepting_tenant_id: UUID,
) -> TenantRelationship:
    """Redeem an invitation token and activate the supplier-customer relationship."""
    _inv_id, created_by_tenant_id, direction = await redeem_invitation_token(
        db,
        raw_token=raw_token,
        accepting_tenant_id=accepting_tenant_id,
    )
    if direction == "as_supplier":
        supplier_id = created_by_tenant_id
        customer_id = accepting_tenant_id
    else:
        supplier_id = accepting_tenant_id
        customer_id = created_by_tenant_id

    existing = (
        await db.execute(
            select(TenantRelationship).where(
                and_(
                    TenantRelationship.supplier_tenant_id == supplier_id,
                    TenantRelationship.customer_tenant_id == customer_id,
                    TenantRelationship.status != "revoked",
                )
            )
        )
    ).scalar_one_or_none()
    if existing is not None:
        if existing.status == "active":
            raise SharingConflictError("Active relationship already exists")
        existing.status = "active"
        existing.activated_at = datetime.now(UTC)
        await db.flush()
        return existing

    now = datetime.now(UTC)
    relationship = TenantRelationship(
        supplier_tenant_id=supplier_id,
        customer_tenant_id=customer_id,
        status="active",
        activated_at=now,
    )
    db.add(relationship)
    try:
        async with db.begin_nested():
            await db.flush()
    except IntegrityError as exc:
        raise SharingConflictError("Active relationship already exists") from exc
    return relationship


async def list_relationships(
    db: AsyncSession,
    *,
    tenant_id: UUID,
    role: Literal["supplier", "customer"] | None = None,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[TenantRelationship], int]:
    """List relationships where the current tenant is supplier, customer, or either."""
    if role == "supplier":
        predicate = TenantRelationship.supplier_tenant_id == tenant_id
    elif role == "customer":
        predicate = TenantRelationship.customer_tenant_id == tenant_id
    else:
        predicate = or_(
            TenantRelationship.supplier_tenant_id == tenant_id,
            TenantRelationship.customer_tenant_id == tenant_id,
        )
    total = (
        await db.execute(
            select(func.count()).select_from(TenantRelationship).where(predicate)
        )
    ).scalar_one()
    rows = (
        await db.execute(
            select(TenantRelationship)
            .where(predicate)
            .order_by(TenantRelationship.created_at.desc())
            .limit(limit)
            .offset(offset)
        )
    ).scalars().all()
    return list(rows), int(total)


async def revoke_relationship(
    db: AsyncSession,
    *,
    relationship_id: UUID,
    acting_tenant_id: UUID,
) -> TenantRelationship:
    """Revoke an existing relationship (either supplier or customer may revoke)."""
    rel = (
        await db.execute(
            select(TenantRelationship).where(
                and_(
                    TenantRelationship.id == relationship_id,
                    or_(
                        TenantRelationship.supplier_tenant_id == acting_tenant_id,
                        TenantRelationship.customer_tenant_id == acting_tenant_id,
                    ),
                )
            )
        )
    ).scalar_one_or_none()
    if rel is None:
        raise SharingNotFoundError("Not found")
    if rel.status != "revoked":
        now = datetime.now(UTC)
        rel.status = "revoked"
        rel.revoked_at = now
        rel.revoked_by_tenant_id = acting_tenant_id
        await db.flush()
        await set_tenant_context(db, None, is_superadmin=True)
        try:
            await db.execute(
                update(ShareGrant)
                .where(
                    and_(
                        ShareGrant.relationship_id == rel.id,
                        ShareGrant.revoked_at.is_(None),
                    )
                )
                .values(revoked_at=now)
            )
            await db.flush()
        finally:
            await set_tenant_context(db, acting_tenant_id, is_superadmin=False)
    return rel


__all__ = [
    "InvitationError",
    "SharingConflictError",
    "SharingNotFoundError",
    "accept_invitation",
    "create_invitation",
    "list_relationships",
    "revoke_relationship",
]
