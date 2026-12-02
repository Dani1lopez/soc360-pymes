"""API endpoints for F12 controls catalog and tenant self-declarations."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.client_ip import get_request_client_ip
from app.dependencies.auth import require_any_role
from app.dependencies.db_deps import get_db_with_tenant
from app.modules.controls.schemas import (
    ControlDeclarationListOut,
    ControlDeclarationOut,
    ControlDeclareRequest,
    ControlListOut,
    ControlOut,
)
from app.modules.controls.service import declare_control, list_controls, list_declarations
from app.modules.users.models import User

router = APIRouter(prefix="/controls", tags=["controls"])


@router.get("", response_model=ControlListOut)
async def list_controls_endpoint(
    q: str | None = Query(default=None, max_length=120),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    current_user: User = Depends(
        require_any_role("admin", "analyst", "viewer", "superadmin")
    ),
    db: AsyncSession = Depends(get_db_with_tenant),
) -> ControlListOut:
    rows, total = await list_controls(db, q=q, limit=limit, offset=offset)
    return ControlListOut(
        items=[ControlOut.model_validate(r) for r in rows],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get("/declarations", response_model=ControlDeclarationListOut)
async def list_declarations_endpoint(
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    current_user: User = Depends(
        require_any_role("admin", "analyst", "viewer", "superadmin")
    ),
    db: AsyncSession = Depends(get_db_with_tenant),
) -> ControlDeclarationListOut:
    if current_user.tenant_id is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="Se requiere tenant"
        )
    items, total = await list_declarations(
        db, tenant_id=current_user.tenant_id, limit=limit, offset=offset
    )
    return ControlDeclarationListOut(items=items, total=total, limit=limit, offset=offset)


@router.post("/{control_id}/declare", response_model=ControlDeclarationOut)
async def declare_control_endpoint(
    control_id: str,
    payload: ControlDeclareRequest,
    request: Request,
    current_user: User = Depends(require_any_role("admin", "superadmin")),
    db: AsyncSession = Depends(get_db_with_tenant),
) -> ControlDeclarationOut:
    if current_user.tenant_id is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="Se requiere tenant"
        )
    return await declare_control(
        db,
        tenant_id=current_user.tenant_id,
        user_id=current_user.id,
        control_id=control_id,
        statement=payload.statement,
        valid_days=payload.valid_days,
        ip=get_request_client_ip(request),
    )
