"""Share grant creation and immediate revocation (F06)."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import and_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.sharing.models import ShareGrant, TenantRelationship


class GrantNotFoundError(LookupError):
    """Raised when a relationship or grant is missing or not owned by supplier."""


async def create_share_grant(
    db: AsyncSession,
    *,
    relationship_id: UUID,
    supplier_tenant_id: UUID,
    created_by_user_id: UUID,
    scopes: list[str],
    expires_at: datetime | None = None,
) -> ShareGrant:
    """Create a consented share grant (only the supplier may grant scopes)."""
    rel = (
        await db.execute(
            select(TenantRelationship).where(
                and_(
                    TenantRelationship.id == relationship_id,
                    TenantRelationship.supplier_tenant_id == supplier_tenant_id,
                    TenantRelationship.status == "active",
                )
            )
        )
    ).scalar_one_or_none()
    if rel is None:
        raise GrantNotFoundError("Not found")

    deduped_scopes = list(dict.fromkeys(scopes))
    grant = ShareGrant(
        relationship_id=relationship_id,
        scopes=deduped_scopes,
        expires_at=expires_at,
        created_by_user_id=created_by_user_id,
    )
    db.add(grant)
    await db.flush()
    return grant


async def revoke_share_grant(
    db: AsyncSession,
    *,
    grant_id: UUID,
    supplier_tenant_id: UUID,
) -> ShareGrant:
    """Revoke a share grant immediately (only the supplier may revoke)."""
    grant = (
        await db.execute(
            select(ShareGrant)
            .join(TenantRelationship, TenantRelationship.id == ShareGrant.relationship_id)
            .where(
                and_(
                    ShareGrant.id == grant_id,
                    TenantRelationship.supplier_tenant_id == supplier_tenant_id,
                )
            )
        )
    ).scalar_one_or_none()
    if grant is None:
        raise GrantNotFoundError("Not found")
    if grant.revoked_at is None:
        grant.revoked_at = datetime.now(UTC)
        await db.flush()
    return grant
