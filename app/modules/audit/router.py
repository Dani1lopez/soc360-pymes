from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, HTTPException, Query, status

from app.dependencies import AdminDep, DBWithTenantDep
from app.modules.audit.schemas import AuditEventPageResponse, AuditEventResponse
from app.modules.audit.service import list_audit_events

router = APIRouter(prefix="/audit-events", tags=["audit"])


@router.get("", response_model=AuditEventPageResponse)
async def get_audit_events(
    db: DBWithTenantDep,
    _current_user: AdminDep,
    action: str | None = Query(default=None, max_length=100),
    target_type: str | None = Query(default=None, max_length=64),
    from_dt: datetime | None = Query(default=None),
    to_dt: datetime | None = Query(default=None),
    cursor: str | None = Query(default=None, max_length=256),
    limit: int = Query(default=50, ge=1, le=200),
) -> AuditEventPageResponse:
    """List append-only audit events scoped by tenant RLS with cursor pagination."""
    try:
        items, next_cursor, has_more = await list_audit_events(
            db,
            action=action,
            target_type=target_type,
            from_dt=from_dt,
            to_dt=to_dt,
            cursor=cursor,
            limit=limit,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc

    return AuditEventPageResponse(
        items=[AuditEventResponse.model_validate(item) for item in items],
        next_cursor=next_cursor,
        has_more=has_more,
    )
