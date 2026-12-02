"""API router for F08 declared incidents."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, Request, status

from app.core.client_ip import get_request_client_ip
from app.core.config import settings
from app.core.rate_limit import UserRateLimiter
from app.dependencies import AdminDep, CurrentUserDep, DBWithTenantDep, RedisDep
from app.modules.incidents.deadlines import compute_orientative_deadlines
from app.modules.incidents.models import Incident
from app.modules.incidents.schemas import (
    IncidentCloseRequest,
    IncidentCreateRequest,
    IncidentDeadlineResponse,
    IncidentListResponse,
    IncidentResponse,
)
from app.modules.incidents.service import (
    IncidentAlreadyClosedError,
    IncidentNotFoundError,
    close_incident,
    declare_incident,
    get_incident,
    list_incidents,
)
from app.modules.users.models import User

router = APIRouter(prefix="/incidents", tags=["incidents"])

_DECLARE_LIMIT_PER_HOUR = 5
_DECLARE_WINDOW_SECONDS = 3600


def _require_tenant_id(current_user: User) -> UUID:
    if current_user.tenant_id is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Tenant context required",
        )
    return current_user.tenant_id


def _to_response(incident: Incident) -> IncidentResponse:
    deadlines = compute_orientative_deadlines(
        declared_at=incident.declared_at,
        affects_personal_data=incident.affects_personal_data,
        chile_applies=incident.chile_applies,
    )
    return IncidentResponse(
        id=incident.id,
        category=incident.category,
        affects_personal_data=incident.affects_personal_data,
        chile_applies=incident.chile_applies,
        summary_for_customers=incident.summary_for_customers,
        status=incident.status,
        declared_at=incident.declared_at,
        closed_at=incident.closed_at,
        closed_reason=incident.closed_reason,
        deadlines=[IncidentDeadlineResponse.model_validate(d) for d in deadlines],
    )


async def _enforce_declare_rate_limit(
    tenant_id: UUID,
    redis: RedisDep,
) -> None:
    if not settings.RATE_LIMIT_ENABLED:
        return
    limiter = UserRateLimiter(redis)
    rl = await limiter.check_and_increment(
        str(tenant_id),
        "incidents_declare",
        _DECLARE_LIMIT_PER_HOUR,
        _DECLARE_WINDOW_SECONDS,
    )
    if not rl.allowed:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many incident declarations; try again later",
            headers={"Retry-After": str(rl.retry_after)},
        )


@router.post(
    "",
    response_model=IncidentResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_incident(
    body: IncidentCreateRequest,
    request: Request,
    db: DBWithTenantDep,
    current_user: AdminDep,
    redis: RedisDep,
) -> IncidentResponse:
    tenant_id = _require_tenant_id(current_user)
    await _enforce_declare_rate_limit(tenant_id, redis)
    client_ip = get_request_client_ip(request)
    incident = await declare_incident(
        db,
        tenant_id=tenant_id,
        user_id=current_user.id,
        category=body.category,
        affects_personal_data=body.affects_personal_data,
        chile_applies=body.chile_applies,
        summary_for_customers=body.summary_for_customers,
        ip=client_ip,
    )
    await db.commit()
    return _to_response(incident)


@router.get("", response_model=IncidentListResponse)
async def list_tenant_incidents(
    db: DBWithTenantDep,
    current_user: CurrentUserDep,
    limit: int = Query(default=25, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> IncidentListResponse:
    tenant_id = _require_tenant_id(current_user)
    items, total = await list_incidents(
        db, tenant_id=tenant_id, limit=limit, offset=offset
    )
    return IncidentListResponse(
        items=[_to_response(i) for i in items],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get("/{incident_id}", response_model=IncidentResponse)
async def get_tenant_incident(
    incident_id: UUID,
    db: DBWithTenantDep,
    current_user: CurrentUserDep,
) -> IncidentResponse:
    tenant_id = _require_tenant_id(current_user)
    incident = await get_incident(db, tenant_id=tenant_id, incident_id=incident_id)
    if incident is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Incident not found",
        )
    return _to_response(incident)


@router.post("/{incident_id}/close", response_model=IncidentResponse)
async def close_tenant_incident(
    incident_id: UUID,
    body: IncidentCloseRequest,
    request: Request,
    db: DBWithTenantDep,
    current_user: AdminDep,
) -> IncidentResponse:
    tenant_id = _require_tenant_id(current_user)
    client_ip = get_request_client_ip(request)
    try:
        incident = await close_incident(
            db,
            tenant_id=tenant_id,
            user_id=current_user.id,
            incident_id=incident_id,
            reason=body.reason,
            ip=client_ip,
        )
    except IncidentNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Incident not found"
        ) from exc
    except IncidentAlreadyClosedError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail=str(exc)
        ) from exc
    await db.commit()
    return _to_response(incident)
