"""API router for F06 consented sharing."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, Request, status

from app.core.config import settings
from app.core.rate_limit import UserRateLimiter
from app.dependencies import AdminDep, CurrentUserDep, DBWithTenantDep, RedisDep
from app.modules.sharing.schemas import (
    InvitationAcceptRequest,
    InvitationCreateRequest,
    InvitationCreateResponse,
    RelationshipListResponse,
    RelationshipResponse,
)
from app.modules.sharing.service import (
    InvitationError,
    SharingConflictError,
    SharingNotFoundError,
    accept_invitation,
    create_invitation,
    list_relationships,
    revoke_relationship,
)

router = APIRouter(tags=["sharing"])

_INVITE_CREATE_LIMIT = 20
_INVITE_ACCEPT_LIMIT = 10
_RATE_WINDOW_SECONDS = 60


async def _enforce_accept_rate_limit(
    request: Request,
    user_id: UUID,
    redis: RedisDep,
) -> None:
    if not settings.RATE_LIMIT_ENABLED:
        return
    limiter = UserRateLimiter(redis)
    client_ip = request.client.host if request.client else "unknown"
    for key, bucket in (
        (str(user_id), "sharing_accept_user"),
        (f"ip:{client_ip}", "sharing_accept_ip"),
    ):
        rl = await limiter.check_and_increment(
            key, bucket, _INVITE_ACCEPT_LIMIT, _RATE_WINDOW_SECONDS
        )
        if not rl.allowed:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Too many requests",
                headers={"Retry-After": str(rl.retry_after)},
            )


@router.post(
    "/sharing/invitations",
    response_model=InvitationCreateResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_sharing_invitation(
    body: InvitationCreateRequest,
    db: DBWithTenantDep,
    current_user: AdminDep,
    redis: RedisDep,
) -> InvitationCreateResponse:
    """Create a single-use 7-day invitation token (shown once)."""
    if settings.RATE_LIMIT_ENABLED:
        rl = await UserRateLimiter(redis).check_and_increment(
            str(current_user.id),
            "sharing_invite_create",
            _INVITE_CREATE_LIMIT,
            _RATE_WINDOW_SECONDS,
        )
        if not rl.allowed:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Too many requests",
                headers={"Retry-After": str(rl.retry_after)},
            )

    invitation, raw_token = await create_invitation(
        db,
        created_by_tenant_id=current_user.tenant_id,
        direction=body.direction,
    )
    await db.commit()
    return InvitationCreateResponse(
        id=invitation.id,
        direction=invitation.direction,
        token=raw_token,
        expires_at=invitation.expires_at,
        created_at=invitation.created_at,
    )


@router.post(
    "/sharing/invitations/accept",
    response_model=RelationshipResponse,
)
async def accept_sharing_invitation(
    body: InvitationAcceptRequest,
    request: Request,
    db: DBWithTenantDep,
    current_user: AdminDep,
    redis: RedisDep,
) -> RelationshipResponse:
    """Accept a single-use invitation token and activate the relationship."""
    await _enforce_accept_rate_limit(request, current_user.id, redis)
    try:
        rel = await accept_invitation(
            db,
            raw_token=body.token,
            accepting_tenant_id=current_user.tenant_id,
        )
    except InvitationError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc
    except SharingConflictError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc
    await db.commit()
    return RelationshipResponse.model_validate(rel)


@router.get(
    "/sharing/relationships",
    response_model=RelationshipListResponse,
)
async def list_sharing_relationships(
    db: DBWithTenantDep,
    current_user: CurrentUserDep,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> RelationshipListResponse:
    """List relationships for the current tenant (RLS-scoped)."""
    rows, total = await list_relationships(
        db,
        tenant_id=current_user.tenant_id,
        limit=limit,
        offset=offset,
    )
    return RelationshipListResponse(
        items=[RelationshipResponse.model_validate(r) for r in rows],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.post(
    "/sharing/relationships/{relationship_id}/revoke",
    response_model=RelationshipResponse,
)
async def revoke_sharing_relationship(
    relationship_id: UUID,
    db: DBWithTenantDep,
    current_user: AdminDep,
) -> RelationshipResponse:
    """Revoke a relationship immediately."""
    try:
        rel = await revoke_relationship(
            db,
            relationship_id=relationship_id,
            acting_tenant_id=current_user.tenant_id,
        )
    except SharingNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Not found",
        ) from exc
    await db.commit()
    return RelationshipResponse.model_validate(rel)
