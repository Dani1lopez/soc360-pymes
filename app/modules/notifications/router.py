"""API router for F08 tenant-scoped notifications."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, Request, status

from app.core.config import settings
from app.core.rate_limit import UserRateLimiter
from app.dependencies import CurrentUserDep, DBWithTenantDep, RedisDep
from app.modules.notifications.schemas import (
    MarkAllReadResponse,
    NotificationListResponse,
    NotificationResponse,
    UnreadCountResponse,
)
from app.modules.notifications.service import (
    get_unread_count,
    list_notifications,
    mark_all_notifications_read,
    mark_notification_read,
)
from app.modules.users.models import User

router = APIRouter(prefix="/notifications", tags=["notifications"])

_WRITE_LIMIT = 60
_RATE_WINDOW_SECONDS = 60


def _require_tenant_id(current_user: User) -> UUID:
    if current_user.tenant_id is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Tenant context required",
        )
    return current_user.tenant_id


async def _enforce_write_rate_limit(
    request: Request,
    user_id: UUID,
    redis: RedisDep,
    bucket: str,
) -> None:
    if not settings.RATE_LIMIT_ENABLED:
        return
    limiter = UserRateLimiter(redis)
    rl = await limiter.check_and_increment(
        str(user_id), bucket, _WRITE_LIMIT, _RATE_WINDOW_SECONDS
    )
    if not rl.allowed:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many requests",
            headers={"Retry-After": str(rl.retry_after)},
        )


@router.get("", response_model=NotificationListResponse)
async def list_tenant_notifications(
    db: DBWithTenantDep,
    current_user: CurrentUserDep,
    unread_only: bool = Query(default=False),
    limit: int = Query(default=25, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> NotificationListResponse:
    tenant_id = _require_tenant_id(current_user)
    items, total, unread_count = await list_notifications(
        db,
        tenant_id=tenant_id,
        unread_only=unread_only,
        limit=limit,
        offset=offset,
    )
    return NotificationListResponse(
        items=[NotificationResponse.model_validate(item) for item in items],
        total=total,
        unread_count=unread_count,
        limit=limit,
        offset=offset,
    )


@router.get("/unread-count", response_model=UnreadCountResponse)
async def get_tenant_unread_count(
    db: DBWithTenantDep,
    current_user: CurrentUserDep,
) -> UnreadCountResponse:
    tenant_id = _require_tenant_id(current_user)
    count = await get_unread_count(db, tenant_id=tenant_id)
    return UnreadCountResponse(unread_count=count)


@router.post("/{notification_id}/read", response_model=NotificationResponse)
async def mark_single_notification_read(
    notification_id: UUID,
    request: Request,
    db: DBWithTenantDep,
    current_user: CurrentUserDep,
    redis: RedisDep,
) -> NotificationResponse:
    tenant_id = _require_tenant_id(current_user)
    await _enforce_write_rate_limit(
        request, current_user.id, redis, "notifications_read"
    )
    notif = await mark_notification_read(
        db, tenant_id=tenant_id, notification_id=notification_id
    )
    if notif is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Notification not found",
        )
    await db.commit()
    return NotificationResponse.model_validate(notif)


@router.post("/read-all", response_model=MarkAllReadResponse)
async def mark_all_tenant_notifications_read(
    request: Request,
    db: DBWithTenantDep,
    current_user: CurrentUserDep,
    redis: RedisDep,
) -> MarkAllReadResponse:
    tenant_id = _require_tenant_id(current_user)
    await _enforce_write_rate_limit(
        request, current_user.id, redis, "notifications_read_all"
    )
    updated = await mark_all_notifications_read(db, tenant_id=tenant_id)
    await db.commit()
    return MarkAllReadResponse(updated=updated)
