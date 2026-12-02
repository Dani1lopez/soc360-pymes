"""API endpoints for F11 provider delegations and multi-client console."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.client_ip import get_request_client_ip
from app.core.redis import get_redis
from app.dependencies.auth import require_any_role
from app.dependencies.db_deps import get_db_with_tenant
from app.modules.delegations.schemas import (
    DelegationInvitationAccept,
    DelegationInvitationCreate,
    DelegationInvitationCreatedOut,
    ProviderClientListOut,
    ProviderDelegationListOut,
    ProviderDelegationOut,
)
from app.modules.delegations.service import (
    accept_delegation_invitation,
    create_delegation_invitation,
    list_granted_delegations,
    list_provider_clients_summary,
    list_received_delegations,
    revoke_delegation,
)
from app.modules.users.models import User

router = APIRouter(prefix="/delegations", tags=["delegations"])


def _require_own_tenant(user: User) -> UUID:
    if user.tenant_id is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Se requiere pertenecer a un tenant",
        )
    return user.tenant_id


@router.post(
    "/invitations",
    response_model=DelegationInvitationCreatedOut,
    status_code=status.HTTP_201_CREATED,
)
async def create_invitation_endpoint(
    payload: DelegationInvitationCreate,
    request: Request,
    current_user: User = Depends(require_any_role("admin", "superadmin")),
    db: AsyncSession = Depends(get_db_with_tenant),
) -> DelegationInvitationCreatedOut:
    client_tenant_id = _require_own_tenant(current_user)
    return await create_delegation_invitation(
        db,
        client_tenant_id=client_tenant_id,
        created_by_user_id=current_user.id,
        permissions=list(payload.permissions),
        delegation_days=payload.delegation_days,
        invitation_days=payload.invitation_days,
        ip=get_request_client_ip(request),
    )


@router.post(
    "/invitations/accept",
    response_model=ProviderDelegationOut,
    status_code=status.HTTP_200_OK,
)
async def accept_invitation_endpoint(
    payload: DelegationInvitationAccept,
    request: Request,
    current_user: User = Depends(require_any_role("admin", "superadmin")),
    db: AsyncSession = Depends(get_db_with_tenant),
    redis: Redis = Depends(get_redis),
) -> ProviderDelegationOut:
    provider_tenant_id = _require_own_tenant(current_user)
    return await accept_delegation_invitation(
        db,
        provider_tenant_id=provider_tenant_id,
        provider_user_id=current_user.id,
        raw_token=payload.token,
        redis=redis,
        ip=get_request_client_ip(request),
    )


@router.get("/granted", response_model=ProviderDelegationListOut)
async def list_granted_endpoint(
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    current_user: User = Depends(require_any_role("admin", "superadmin")),
    db: AsyncSession = Depends(get_db_with_tenant),
) -> ProviderDelegationListOut:
    client_tenant_id = _require_own_tenant(current_user)
    items, total = await list_granted_delegations(
        db, client_tenant_id=client_tenant_id, limit=limit, offset=offset
    )
    return ProviderDelegationListOut(items=items, total=total, limit=limit, offset=offset)


@router.get("/received", response_model=ProviderDelegationListOut)
async def list_received_endpoint(
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    current_user: User = Depends(
        require_any_role("admin", "analyst", "viewer", "superadmin")
    ),
    db: AsyncSession = Depends(get_db_with_tenant),
) -> ProviderDelegationListOut:
    provider_tenant_id = _require_own_tenant(current_user)
    items, total = await list_received_delegations(
        db, provider_tenant_id=provider_tenant_id, limit=limit, offset=offset
    )
    return ProviderDelegationListOut(items=items, total=total, limit=limit, offset=offset)


@router.post("/{delegation_id}/revoke", response_model=ProviderDelegationOut)
async def revoke_delegation_endpoint(
    delegation_id: UUID,
    request: Request,
    current_user: User = Depends(require_any_role("admin", "superadmin")),
    db: AsyncSession = Depends(get_db_with_tenant),
    redis: Redis = Depends(get_redis),
) -> ProviderDelegationOut:
    client_tenant_id = _require_own_tenant(current_user)
    return await revoke_delegation(
        db,
        delegation_id=delegation_id,
        client_tenant_id=client_tenant_id,
        actor_user_id=current_user.id,
        redis=redis,
        ip=get_request_client_ip(request),
    )


@router.get("/console/clients", response_model=ProviderClientListOut)
async def list_console_clients_endpoint(
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    current_user: User = Depends(
        require_any_role("admin", "analyst", "viewer", "superadmin")
    ),
    db: AsyncSession = Depends(get_db_with_tenant),
    redis: Redis = Depends(get_redis),
) -> ProviderClientListOut:
    provider_tenant_id = _require_own_tenant(current_user)
    items, total = await list_provider_clients_summary(
        db,
        provider_tenant_id=provider_tenant_id,
        redis=redis,
        limit=limit,
        offset=offset,
    )
    return ProviderClientListOut(items=items, total=total, limit=limit, offset=offset)
