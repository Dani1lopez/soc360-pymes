"""API router for F10 remediation agreements, metrics, exclusions, and disputes."""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, status

from app.core.client_ip import get_request_client_ip
from app.core.config import settings
from app.core.database import set_tenant_context
from app.core.rate_limit import UserRateLimiter
from app.dependencies import AdminDep, CurrentUserDep, DBWithTenantDep, RedisDep
from app.dependencies.auth import require_any_role
from app.modules.remediation.models import RemediationAgreement
from app.modules.remediation.schemas import (
    AgreementRuleSchema,
    RemediationAgreementListResponse,
    RemediationAgreementProposeRequest,
    RemediationAgreementResponse,
    RemediationDisputeCreateRequest,
    RemediationDisputeResponse,
    RemediationExclusionResponse,
    RemediationExclusionUpsertRequest,
    RemediationMetricsResponse,
)
from app.modules.remediation.service import (
    RemediationConflictError,
    RemediationForbiddenError,
    RemediationNotFoundError,
    accept_agreement,
    create_dispute,
    get_relationship_remediation_metrics,
    list_agreements,
    propose_agreement,
    refresh_remediation_projection_for_supplier,
    reject_agreement,
    upsert_exclusion,
)
from app.modules.users.models import User

router = APIRouter(prefix="/remediation", tags=["remediation"])

_WRITE_LIMIT = 20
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
    client_ip = get_request_client_ip(request)
    for key, b in ((str(user_id), bucket), (f"ip:{client_ip}", f"{bucket}_ip")):
        rl = await limiter.check_and_increment(
            key, b, _WRITE_LIMIT, _RATE_WINDOW_SECONDS
        )
        if not rl.allowed:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Too many requests",
                headers={"Retry-After": str(rl.retry_after)},
            )


async def _refresh_supplier_projection(
    db: DBWithTenantDep,
    supplier_tenant_id: UUID,
    acting_tenant_id: UUID,
) -> None:
    if supplier_tenant_id != acting_tenant_id:
        await set_tenant_context(db, supplier_tenant_id, is_superadmin=False)
    try:
        await refresh_remediation_projection_for_supplier(
            db, supplier_tenant_id=supplier_tenant_id
        )
        await db.commit()
    except Exception:
        await db.rollback()
        raise


def _to_agreement_response(ag: RemediationAgreement) -> RemediationAgreementResponse:
    return RemediationAgreementResponse(
        id=ag.id,
        relationship_id=ag.relationship_id,
        supplier_tenant_id=ag.supplier_tenant_id,
        customer_tenant_id=ag.customer_tenant_id,
        proposed_by_tenant_id=ag.proposed_by_tenant_id,
        accepted_by_tenant_id=ag.accepted_by_tenant_id,
        rules=[AgreementRuleSchema.model_validate(r) for r in ag.rules],
        effective_from=ag.effective_from,
        status=ag.status,
        created_at=ag.created_at,
        accepted_at=ag.accepted_at,
    )


@router.post(
    "/relationships/{relationship_id}/agreements",
    response_model=RemediationAgreementResponse,
    status_code=status.HTTP_201_CREATED,
)
async def propose_agreement_endpoint(
    relationship_id: UUID,
    body: RemediationAgreementProposeRequest,
    request: Request,
    current_user: AdminDep,
    db: DBWithTenantDep,
    redis: RedisDep,
) -> RemediationAgreementResponse:
    tenant_id = _require_tenant_id(current_user)
    await _enforce_write_rate_limit(
        request, current_user.id, redis, "remediation_propose"
    )
    try:
        ag = await propose_agreement(
            db,
            relationship_id=relationship_id,
            acting_tenant_id=tenant_id,
            user_id=current_user.id,
            rules=body.rules,
            effective_from=body.effective_from,
            ip=get_request_client_ip(request),
        )
    except RemediationNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)
        ) from exc
    return _to_agreement_response(ag)


@router.get(
    "/relationships/{relationship_id}/agreements",
    response_model=RemediationAgreementListResponse,
)
async def list_agreements_endpoint(
    relationship_id: UUID,
    current_user: CurrentUserDep,
    db: DBWithTenantDep,
) -> RemediationAgreementListResponse:
    tenant_id = _require_tenant_id(current_user)
    try:
        items = await list_agreements(
            db, relationship_id=relationship_id, acting_tenant_id=tenant_id
        )
    except RemediationNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)
        ) from exc
    return RemediationAgreementListResponse(
        items=[_to_agreement_response(ag) for ag in items]
    )


@router.post(
    "/agreements/{agreement_id}/accept",
    response_model=RemediationAgreementResponse,
)
async def accept_agreement_endpoint(
    agreement_id: UUID,
    request: Request,
    current_user: AdminDep,
    db: DBWithTenantDep,
    redis: RedisDep,
) -> RemediationAgreementResponse:
    tenant_id = _require_tenant_id(current_user)
    await _enforce_write_rate_limit(
        request, current_user.id, redis, "remediation_accept"
    )
    try:
        ag = await accept_agreement(
            db,
            agreement_id=agreement_id,
            acting_tenant_id=tenant_id,
            user_id=current_user.id,
            ip=get_request_client_ip(request),
        )
        await _refresh_supplier_projection(db, ag.supplier_tenant_id, tenant_id)
    except RemediationNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)
        ) from exc
    except RemediationConflictError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail=str(exc)
        ) from exc
    return _to_agreement_response(ag)


@router.post(
    "/agreements/{agreement_id}/reject",
    response_model=RemediationAgreementResponse,
)
async def reject_agreement_endpoint(
    agreement_id: UUID,
    request: Request,
    current_user: AdminDep,
    db: DBWithTenantDep,
    redis: RedisDep,
) -> RemediationAgreementResponse:
    tenant_id = _require_tenant_id(current_user)
    await _enforce_write_rate_limit(
        request, current_user.id, redis, "remediation_reject"
    )
    try:
        ag = await reject_agreement(
            db,
            agreement_id=agreement_id,
            acting_tenant_id=tenant_id,
            user_id=current_user.id,
            ip=get_request_client_ip(request),
        )
    except RemediationNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)
        ) from exc
    except RemediationConflictError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail=str(exc)
        ) from exc
    return _to_agreement_response(ag)


@router.put(
    "/vulnerabilities/{vulnerability_id}/exclusion",
    response_model=RemediationExclusionResponse,
)
async def upsert_exclusion_endpoint(
    vulnerability_id: UUID,
    body: RemediationExclusionUpsertRequest,
    request: Request,
    current_user: AdminDep,
    db: DBWithTenantDep,
    redis: RedisDep,
) -> RemediationExclusionResponse:
    tenant_id = _require_tenant_id(current_user)
    await _enforce_write_rate_limit(
        request, current_user.id, redis, "remediation_exclusion"
    )
    try:
        excl = await upsert_exclusion(
            db,
            supplier_tenant_id=tenant_id,
            vulnerability_id=vulnerability_id,
            user_id=current_user.id,
            reason=body.reason,
            ip=get_request_client_ip(request),
        )
        await refresh_remediation_projection_for_supplier(
            db, supplier_tenant_id=tenant_id
        )
        await db.commit()
    except RemediationNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)
        ) from exc
    except RemediationConflictError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail=str(exc)
        ) from exc
    return RemediationExclusionResponse.model_validate(excl)


@router.get(
    "/relationships/{relationship_id}/metrics",
    response_model=RemediationMetricsResponse,
)
async def get_metrics_endpoint(
    relationship_id: UUID,
    current_user: CurrentUserDep,
    db: DBWithTenantDep,
) -> RemediationMetricsResponse:
    tenant_id = _require_tenant_id(current_user)
    try:
        return await get_relationship_remediation_metrics(
            db, relationship_id=relationship_id, acting_tenant_id=tenant_id
        )
    except RemediationNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)
        ) from exc
    except RemediationForbiddenError as exc:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)
        ) from exc


@router.post(
    "/relationships/{relationship_id}/exclusions/{exclusion_id}/dispute",
    response_model=RemediationDisputeResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_dispute_endpoint(
    relationship_id: UUID,
    exclusion_id: UUID,
    body: RemediationDisputeCreateRequest,
    request: Request,
    current_user: Annotated[User, Depends(require_any_role("admin", "analyst", "superadmin"))],
    db: DBWithTenantDep,
    redis: RedisDep,
) -> RemediationDisputeResponse:
    tenant_id = _require_tenant_id(current_user)
    await _enforce_write_rate_limit(
        request, current_user.id, redis, "remediation_dispute"
    )
    try:
        dispute = await create_dispute(
            db,
            relationship_id=relationship_id,
            exclusion_id=exclusion_id,
            customer_tenant_id=tenant_id,
            user_id=current_user.id,
            comment=body.comment,
            ip=get_request_client_ip(request),
        )
    except RemediationNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)
        ) from exc
    except RemediationForbiddenError as exc:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)
        ) from exc
    return RemediationDisputeResponse.model_validate(dispute)
