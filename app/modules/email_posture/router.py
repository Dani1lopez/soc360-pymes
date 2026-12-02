"""FastAPI router for email posture checks, domain summaries, and history."""

from __future__ import annotations

import uuid
from typing import Annotated, cast

from fastapi import APIRouter, Body, Depends, HTTPException, Query, status
from redis.asyncio import Redis
from redis.exceptions import RedisError

from app.core.config import settings
from app.core.logging import get_logger
from app.core.redis import get_redis
from app.dependencies import DBWithTenantDep
from app.dependencies.auth import require_any_role
from app.modules.email_posture import service
from app.modules.email_posture.checker import DnsResolver, DnspythonResolver, OverallPosture
from app.modules.email_posture.schemas import (
    EmailPostureCheckRequest,
    EmailPostureCheckResponse,
    EmailPostureDomainListResponse,
    EmailPostureDomainSummary,
    EmailPostureGuidanceItem,
    EmailPostureHistoryItem,
    EmailPostureHistoryResponse,
    EmailPostureResultsSchema,
)
from app.modules.users.models import User

logger = get_logger(__name__)

router = APIRouter(prefix="/email-posture", tags=["email-posture"])

CHECK_COOLDOWN_SECONDS = 600  # 10 minutes per domain


def get_dns_resolver() -> DnsResolver:
    """Dependency returning the active DNS resolver (overridable in tests)."""
    return DnspythonResolver()


ResolverDep = Annotated[DnsResolver, Depends(get_dns_resolver)]
RedisDep = Annotated[Redis, Depends(get_redis)]


async def _acquire_domain_cooldown(redis: Redis, asset_id: uuid.UUID) -> None:
    if not settings.RATE_LIMIT_ENABLED:
        return
    key = f"ratelimit:email_posture:{asset_id}"
    try:
        acquired = await redis.set(key, "1", ex=CHECK_COOLDOWN_SECONDS, nx=True)
        if not acquired:
            ttl = await redis.ttl(key)
            retry_after = max(int(ttl) if ttl and ttl > 0 else CHECK_COOLDOWN_SECONDS, 1)
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Espera unos minutos antes de volver a comprobar este dominio.",
                headers={"Retry-After": str(retry_after)},
            )
    except HTTPException:
        raise
    except RedisError as exc:
        logger.warning("email_posture_rate_limit_unavailable", error=str(exc))


@router.get(
    "/domains",
    response_model=EmailPostureDomainListResponse,
    summary="List domain assets and their latest email posture snapshot",
)
async def list_domains(
    db: DBWithTenantDep,
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    current_user: User = Depends(
        require_any_role("admin", "analyst", "viewer", "superadmin")
    ),
) -> EmailPostureDomainListResponse:
    items, total = await service.list_domain_postures(
        db,
        tenant_id=current_user.tenant_id,
        is_superadmin=current_user.is_superadmin,
        limit=limit,
        offset=offset,
    )
    return EmailPostureDomainListResponse(
        items=[EmailPostureDomainSummary.model_validate(item) for item in items],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.post(
    "/domains/{asset_id}/check",
    response_model=EmailPostureCheckResponse,
    summary="Run an on-demand SPF/DKIM/DMARC/MTA-STS check for a verified domain",
)
async def check_domain(
    asset_id: uuid.UUID,
    db: DBWithTenantDep,
    redis: RedisDep,
    resolver: ResolverDep,
    payload: EmailPostureCheckRequest | None = Body(default=None),
    current_user: User = Depends(require_any_role("admin", "analyst", "superadmin")),
) -> EmailPostureCheckResponse:
    await service.ensure_checkable_domain(
        db,
        asset_id=asset_id,
        tenant_id=current_user.tenant_id,
        is_superadmin=current_user.is_superadmin,
    )
    await _acquire_domain_cooldown(redis, asset_id)

    selectors = payload.dkim_selectors if payload is not None else []
    row, guidance = await service.run_posture_check(
        db,
        asset_id=asset_id,
        tenant_id=current_user.tenant_id,
        is_superadmin=current_user.is_superadmin,
        selectors=selectors,
        resolver=resolver,
    )
    return EmailPostureCheckResponse(
        id=row.id,
        asset_id=row.asset_id,
        domain=str(row.results["domain"]),
        checked_at=row.checked_at,
        overall=cast(OverallPosture, row.overall),
        results=EmailPostureResultsSchema.model_validate(row.results),
        guidance=[EmailPostureGuidanceItem.model_validate(g) for g in guidance],
    )


@router.get(
    "/domains/{asset_id}/history",
    response_model=EmailPostureHistoryResponse,
    summary="List paginated email posture check history for a domain",
)
async def get_domain_history(
    asset_id: uuid.UUID,
    db: DBWithTenantDep,
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    current_user: User = Depends(
        require_any_role("admin", "analyst", "viewer", "superadmin")
    ),
) -> EmailPostureHistoryResponse:
    rows, total = await service.list_check_history(
        db,
        asset_id=asset_id,
        tenant_id=current_user.tenant_id,
        is_superadmin=current_user.is_superadmin,
        limit=limit,
        offset=offset,
    )
    return EmailPostureHistoryResponse(
        items=[
            EmailPostureHistoryItem(
                id=row.id,
                asset_id=row.asset_id,
                checked_at=row.checked_at,
                overall=cast(OverallPosture, row.overall),
                results=row.results,
            )
            for row in rows
        ],
        total=total,
        limit=limit,
        offset=offset,
    )
