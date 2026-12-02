"""Service layer for F08 tenant-scoped notifications."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy import and_, func, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.notifications.models import Notification


async def create_notification_idempotent(
    db: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    kind: str,
    title: str,
    body: str,
    link: str | None,
    dedup_key: str,
) -> uuid.UUID | None:
    """Insert a notification if (tenant_id, dedup_key) does not yet exist."""
    stmt = (
        pg_insert(Notification)
        .values(
            id=uuid.uuid4(),
            tenant_id=tenant_id,
            kind=kind,
            title=title[:200],
            body=body,
            link=link[:255] if link else None,
            dedup_key=dedup_key[:160],
        )
        .on_conflict_do_nothing(index_elements=["tenant_id", "dedup_key"])
        .returning(Notification.id)
    )
    return (await db.execute(stmt)).scalar_one_or_none()


async def get_unread_count(db: AsyncSession, *, tenant_id: uuid.UUID) -> int:
    """Return unread notification count for the tenant."""
    return int(
        (
            await db.execute(
                select(func.count(Notification.id)).where(
                    and_(
                        Notification.tenant_id == tenant_id,
                        Notification.read_at.is_(None),
                    )
                )
            )
        ).scalar_one()
    )


async def list_notifications(
    db: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    unread_only: bool = False,
    limit: int = 25,
    offset: int = 0,
) -> tuple[list[Notification], int, int]:
    """Return paginated notifications, total count, and unread count."""
    base_filter = [Notification.tenant_id == tenant_id]
    if unread_only:
        base_filter.append(Notification.read_at.is_(None))

    total = int(
        (
            await db.execute(select(func.count(Notification.id)).where(*base_filter))
        ).scalar_one()
    )
    unread_count = await get_unread_count(db, tenant_id=tenant_id)
    rows = (
        await db.execute(
            select(Notification)
            .where(*base_filter)
            .order_by(Notification.created_at.desc())
            .limit(limit)
            .offset(offset)
        )
    ).scalars().all()
    return list(rows), total, unread_count


async def mark_notification_read(
    db: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    notification_id: uuid.UUID,
) -> Notification | None:
    """Mark a single notification as read within the tenant."""
    notif = (
        await db.execute(
            select(Notification).where(
                and_(
                    Notification.id == notification_id,
                    Notification.tenant_id == tenant_id,
                )
            )
        )
    ).scalar_one_or_none()
    if notif is None:
        return None
    if notif.read_at is None:
        notif.read_at = datetime.now(UTC)
        await db.flush()
    return notif


async def mark_all_notifications_read(
    db: AsyncSession,
    *,
    tenant_id: uuid.UUID,
) -> int:
    """Mark all unread notifications for the tenant as read."""
    now = datetime.now(UTC)
    result = await db.execute(
        update(Notification)
        .where(
            and_(
                Notification.tenant_id == tenant_id,
                Notification.read_at.is_(None),
            )
        )
        .values(read_at=now)
    )
    await db.flush()
    return int(result.rowcount or 0)
