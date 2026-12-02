"""Controlled-context dual-tenant and share.viewed audit helpers (F06 slice c)."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import set_tenant_context
from app.modules.audit.service import AuditActor, record_audit_event

_VIEW_COUNTER_TTL_SECONDS = 48 * 3600


async def record_single_tenant_audit(
    db: AsyncSession,
    *,
    tenant_id: UUID,
    user_id: UUID,
    action: str,
    target_type: str,
    target_id: UUID | str,
    metadata: dict[str, Any] | None = None,
    ip: str | None = None,
) -> None:
    """Record an audit event in the acting tenant's context."""
    await record_audit_event(
        db,
        action=action,
        target_type=target_type,
        target_id=target_id,
        actor=AuditActor(actor_type="user", user_id=user_id, tenant_id=tenant_id),
        tenant_id=tenant_id,
        metadata=metadata,
        ip=ip,
    )


async def record_dual_tenant_audit(
    db: AsyncSession,
    *,
    primary_tenant_id: UUID,
    secondary_tenant_id: UUID,
    user_id: UUID,
    action: str,
    target_type: str,
    target_id: UUID | str,
    metadata: dict[str, Any] | None = None,
    ip: str | None = None,
) -> None:
    """Record an audit event in both supplier and customer tenants without superadmin."""
    await record_audit_event(
        db,
        action=action,
        target_type=target_type,
        target_id=target_id,
        actor=AuditActor(actor_type="user", user_id=user_id, tenant_id=primary_tenant_id),
        tenant_id=primary_tenant_id,
        metadata=metadata,
        ip=ip,
    )

    await set_tenant_context(db, secondary_tenant_id, is_superadmin=False)
    try:
        await record_audit_event(
            db,
            action=action,
            target_type=target_type,
            target_id=target_id,
            actor=AuditActor(actor_type="user", user_id=None, tenant_id=secondary_tenant_id),
            tenant_id=secondary_tenant_id,
            metadata=metadata,
            ip=ip,
        )
    finally:
        await set_tenant_context(db, primary_tenant_id, is_superadmin=False)


async def record_share_viewed(
    db: AsyncSession,
    redis: Redis,
    *,
    supplier_tenant_id: UUID,
    customer_tenant_id: UUID,
    relationship_id: UUID,
    ip: str | None = None,
) -> int:
    """Record a daily-aggregated ``share.viewed`` audit event in the supplier tenant.

    Never elevates privileges to superadmin: temporarily scopes the session to
    ``supplier_tenant_id`` (with ``is_superadmin=False``) for the single append
    into ``audit_events``, and restores ``customer_tenant_id`` in ``finally``.
    """
    today_iso = datetime.now(UTC).date().isoformat()
    redis_key = f"sharing:viewed:{supplier_tenant_id}:{customer_tenant_id}:{today_iso}"
    pipe_fn = getattr(redis, "pipeline", None)
    if callable(pipe_fn):
        async with pipe_fn(transaction=True) as pipe:
            pipe.incr(redis_key)
            pipe.expire(redis_key, _VIEW_COUNTER_TTL_SECONDS, nx=True)
            results = await pipe.execute()
        daily_count = int(results[0])
    else:
        daily_count = int(await redis.incr(redis_key))
        if daily_count == 1:
            await redis.expire(redis_key, _VIEW_COUNTER_TTL_SECONDS)

    # Emit one share.viewed audit row per supplier/customer/day (#74) so
    # dashboard polling does not flood the append-only audit_events table.
    if daily_count > 1:
        return daily_count

    await set_tenant_context(db, supplier_tenant_id, is_superadmin=False)
    try:
        await record_audit_event(
            db,
            action="share.viewed",
            target_type="tenant_relationship",
            target_id=relationship_id,
            actor=AuditActor(
                actor_type="share_grantee",
                user_id=None,
                tenant_id=customer_tenant_id,
            ),
            tenant_id=supplier_tenant_id,
            metadata={
                "customer_tenant_id": str(customer_tenant_id),
                "date": today_iso,
                "daily_count": daily_count,
            },
            ip=ip,
        )
    finally:
        await set_tenant_context(db, customer_tenant_id, is_superadmin=False)
    return daily_count
