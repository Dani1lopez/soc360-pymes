"""Service layer for F08 tenant-scoped notifications."""

from __future__ import annotations

import re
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


_CVE_TOKEN_RE = re.compile(r"CVE-\d{4}-\d{4,7}", re.IGNORECASE)


def _format_kev_copy(
    *,
    cves: list[str],
    supplier_name: str | None,
) -> tuple[str, str]:
    count = len(cves)
    cve_list = ", ".join(cves)
    noun = "vulnerabilidad explotada activamente" if count == 1 else "vulnerabilidades explotadas activamente"
    if supplier_name is None:
        title = (
            f"Vulnerabilidad explotada activamente ({cves[0]})"
            if count == 1
            else f"{count} vulnerabilidades explotadas activamente ({cve_list})"
        )
        verb = "Se ha detectado" if count == 1 else "Se han detectado"
        body = f"{verb} {count} {noun} ({cve_list}) sin corregir en tus activos."
        return title[:200], body
    title = f"Aviso de exposición KEV en {supplier_name}"
    body = f"{supplier_name}: {count} {noun} ({cve_list}) sin corregir."
    return title[:200], body


async def upsert_daily_kev_notification(
    db: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    cve_id: str,
    link: str | None,
    dedup_key: str,
    supplier_name: str | None = None,
) -> uuid.UUID | None:
    """Create or update the daily KEV notification to group all CVEs seen that day (#78).

    Returns the notification UUID when a new row is created or a new CVE is
    appended; returns None when ``cve_id`` is already present in today's row.
    """
    norm_cve = cve_id.strip().upper()
    title, body = _format_kev_copy(cves=[norm_cve], supplier_name=supplier_name)
    inserted_id = await create_notification_idempotent(
        db,
        tenant_id=tenant_id,
        kind="kev_exposure",
        title=title,
        body=body,
        link=link,
        dedup_key=dedup_key,
    )
    if inserted_id is not None:
        return inserted_id

    existing = (
        await db.execute(
            select(Notification)
            .where(
                and_(
                    Notification.tenant_id == tenant_id,
                    Notification.dedup_key == dedup_key[:160],
                )
            )
            .with_for_update()
        )
    ).scalar_one_or_none()
    if existing is None:
        return None

    existing_cves = list(
        dict.fromkeys(m.upper() for m in _CVE_TOKEN_RE.findall(existing.body))
    )
    if norm_cve in existing_cves:
        return None

    merged_cves = [*existing_cves, norm_cve]
    new_title, new_body = _format_kev_copy(
        cves=merged_cves, supplier_name=supplier_name
    )
    existing.title = new_title
    existing.body = new_body
    existing.read_at = None
    await db.flush()
    return existing.id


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
