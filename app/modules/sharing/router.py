"""API router for F06 consented sharing."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, Request, status

from app.core.client_ip import get_request_client_ip
from app.core.config import settings
from app.core.rate_limit import UserRateLimiter
from app.dependencies import AdminDep, CurrentUserDep, DBWithTenantDep, RedisDep
from app.modules.users.models import User
from app.modules.sharing.audit import (
    record_dual_tenant_audit,
    record_share_viewed,
    record_single_tenant_audit,
)
from app.modules.sharing.grants import GrantNotFoundError, create_share_grant, revoke_share_grant
from app.modules.sharing.projection import get_supplier_profile_for_customer
from app.modules.sharing.schemas import (
    InvitationAcceptRequest,
    InvitationCreateRequest,
    InvitationCreateResponse,
    RelationshipListResponse,
    RelationshipResponse,
    SharedProfileItemResponse,
    ShareGrantCreateRequest,
    ShareGrantResponse,
    SupplierProfileResponse,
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


def _require_tenant_id(current_user: User) -> UUID:
    if current_user.tenant_id is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Tenant context required",
        )
    return current_user.tenant_id


async def _enforce_accept_rate_limit(
    request: Request,
    user_id: UUID,
    redis: RedisDep,
) -> None:
    if not settings.RATE_LIMIT_ENABLED:
        return
    limiter = UserRateLimiter(redis)
    client_ip = get_request_client_ip(request)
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
    request: Request,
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

    tenant_id = _require_tenant_id(current_user)
    invitation, raw_token = await create_invitation(
        db,
        created_by_tenant_id=tenant_id,
        direction=body.direction,
    )
    await record_single_tenant_audit(
        db,
        tenant_id=tenant_id,
        user_id=current_user.id,
        action="sharing.invitation_created",
        target_type="relationship_invitation",
        target_id=invitation.id,
        metadata={"direction": body.direction},
        ip=get_request_client_ip(request),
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
    tenant_id = _require_tenant_id(current_user)
    await _enforce_accept_rate_limit(request, current_user.id, redis)
    try:
        rel = await accept_invitation(
            db,
            raw_token=body.token,
            accepting_tenant_id=tenant_id,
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
    other_tenant_id = (
        rel.customer_tenant_id
        if rel.supplier_tenant_id == tenant_id
        else rel.supplier_tenant_id
    )
    await record_dual_tenant_audit(
        db,
        primary_tenant_id=tenant_id,
        secondary_tenant_id=other_tenant_id,
        user_id=current_user.id,
        action="sharing.invitation_accepted",
        target_type="tenant_relationship",
        target_id=rel.id,
        ip=get_request_client_ip(request),
    )
    await db.commit()
    return RelationshipResponse.model_validate(rel)


@router.get(
    "/sharing/relationships",
    response_model=RelationshipListResponse,
)
async def list_sharing_relationships(
    db: DBWithTenantDep,
    current_user: CurrentUserDep,
    role: Literal["supplier", "customer"] | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> RelationshipListResponse:
    """List relationships for the current tenant (RLS-scoped)."""
    tenant_id = _require_tenant_id(current_user)
    rows, total = await list_relationships(
        db,
        tenant_id=tenant_id,
        role=role,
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
    request: Request,
    db: DBWithTenantDep,
    current_user: AdminDep,
) -> RelationshipResponse:
    """Revoke a relationship immediately."""
    tenant_id = _require_tenant_id(current_user)
    try:
        rel = await revoke_relationship(
            db,
            relationship_id=relationship_id,
            acting_tenant_id=tenant_id,
        )
    except SharingNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Not found",
        ) from exc
    other_tenant_id = (
        rel.customer_tenant_id
        if rel.supplier_tenant_id == tenant_id
        else rel.supplier_tenant_id
    )
    await record_dual_tenant_audit(
        db,
        primary_tenant_id=tenant_id,
        secondary_tenant_id=other_tenant_id,
        user_id=current_user.id,
        action="sharing.relationship_revoked",
        target_type="tenant_relationship",
        target_id=rel.id,
        ip=get_request_client_ip(request),
    )
    await db.commit()
    return RelationshipResponse.model_validate(rel)


@router.post(
    "/sharing/relationships/{relationship_id}/grants",
    response_model=ShareGrantResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_sharing_grant(
    relationship_id: UUID,
    body: ShareGrantCreateRequest,
    request: Request,
    db: DBWithTenantDep,
    current_user: AdminDep,
) -> ShareGrantResponse:
    """Create a consented share grant (supplier admin only)."""
    tenant_id = _require_tenant_id(current_user)
    try:
        grant = await create_share_grant(
            db,
            relationship_id=relationship_id,
            supplier_tenant_id=tenant_id,
            created_by_user_id=current_user.id,
            scopes=list(body.scopes),
            expires_at=body.expires_at,
        )
    except GrantNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Not found",
        ) from exc
    from sqlalchemy import select
    from app.modules.sharing.models import TenantRelationship

    rel = (
        await db.execute(
            select(TenantRelationship).where(TenantRelationship.id == relationship_id)
        )
    ).scalar_one()
    await record_dual_tenant_audit(
        db,
        primary_tenant_id=tenant_id,
        secondary_tenant_id=rel.customer_tenant_id,
        user_id=current_user.id,
        action="sharing.grant_created",
        target_type="share_grant",
        target_id=grant.id,
        metadata={"scopes": list(grant.scopes)},
        ip=get_request_client_ip(request),
    )
    await db.commit()
    return ShareGrantResponse.model_validate(grant)


@router.post(
    "/sharing/grants/{grant_id}/revoke",
    response_model=ShareGrantResponse,
)
async def revoke_sharing_grant(
    grant_id: UUID,
    request: Request,
    db: DBWithTenantDep,
    current_user: AdminDep,
) -> ShareGrantResponse:
    """Revoke a share grant immediately (supplier admin only)."""
    tenant_id = _require_tenant_id(current_user)
    try:
        grant = await revoke_share_grant(
            db,
            grant_id=grant_id,
            supplier_tenant_id=tenant_id,
        )
    except GrantNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Not found",
        ) from exc
    from sqlalchemy import select
    from app.modules.sharing.models import TenantRelationship

    rel = (
        await db.execute(
            select(TenantRelationship).where(TenantRelationship.id == grant.relationship_id)
        )
    ).scalar_one()
    await record_dual_tenant_audit(
        db,
        primary_tenant_id=tenant_id,
        secondary_tenant_id=rel.customer_tenant_id,
        user_id=current_user.id,
        action="sharing.grant_revoked",
        target_type="share_grant",
        target_id=grant.id,
        ip=get_request_client_ip(request),
    )
    await db.commit()
    return ShareGrantResponse.model_validate(grant)


@router.get(
    "/suppliers/{relationship_id}/profile",
    response_model=SupplierProfileResponse,
)
async def get_supplier_profile(
    relationship_id: UUID,
    request: Request,
    db: DBWithTenantDep,
    current_user: CurrentUserDep,
    redis: RedisDep,
) -> SupplierProfileResponse:
    """Return summarized supplier profile items visible to the customer via RLS."""
    tenant_id = _require_tenant_id(current_user)
    try:
        supplier_tenant_id, items = await get_supplier_profile_for_customer(
            db,
            relationship_id=relationship_id,
            customer_tenant_id=tenant_id,
        )
    except LookupError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Not found",
        ) from exc

    if items:
        await record_share_viewed(
            db,
            redis,
            supplier_tenant_id=supplier_tenant_id,
            customer_tenant_id=tenant_id,
            relationship_id=relationship_id,
            ip=get_request_client_ip(request),
        )
        await db.commit()

    now = datetime.now(UTC)
    item_responses = []
    for item in items:
        is_expired = item.valid_until is not None and item.valid_until < now
        status_label = (
            f"caducada el {item.valid_until.date().isoformat()}"
            if is_expired and item.valid_until is not None
            else "vigente"
        )
        summary = item.summary
        if item.scope == "remediation_metrics" and isinstance(summary, dict):
            rels = summary.get("relationships")
            if isinstance(rels, dict):
                rel_entry = rels.get(str(relationship_id))
                summary = dict(rel_entry) if isinstance(rel_entry, dict) else {}
        item_responses.append(
            SharedProfileItemResponse(
                id=item.id,
                scope=item.scope,
                summary=summary,
                evidence_id=item.evidence_id,
                record_hash=item.record_hash,
                observed_at=item.observed_at,
                valid_until=item.valid_until,
                updated_at=item.updated_at,
                is_expired=is_expired,
                status_label=status_label,
            )
        )
    return SupplierProfileResponse(
        relationship_id=relationship_id,
        supplier_tenant_id=supplier_tenant_id,
        items=item_responses,
    )
