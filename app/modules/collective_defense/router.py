"""API router for F09 collective defense."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, status

from app.core.config import settings
from app.core.rate_limit import UserRateLimiter
from app.dependencies import AdminDep, CurrentUserDep, DBWithTenantDep, RedisDep
from app.modules.collective_defense.iban import InvalidIBANError
from app.modules.collective_defense.indicators import (
    IndicatorNotFoundError,
    IndicatorPermissionError,
    dismiss_indicator,
    dispute_indicator,
    list_visible_indicators,
    report_indicator,
)
from app.modules.collective_defense.schemas import (
    FraudIndicatorCreateRequest,
    FraudIndicatorDisputeRequest,
    FraudIndicatorListResponse,
    FraudIndicatorResponse,
    InvoiceCheckRequest,
    InvoiceCheckResponse,
    LookalikeCheckRequest,
    LookalikeCheckResponse,
    LookalikeFindingResponse,
    LookalikeListResponse,
    LookalikeStatusUpdateRequest,
    VerifiedIBANCreateRequest,
    VerifiedIBANListResponse,
    VerifiedIBANResponse,
)
from app.modules.collective_defense.service import (
    DomainOwnershipRequiredError,
    LookalikeNotFoundError,
    RelationshipRequiredError,
    VerifiedIBANNotFoundError,
    add_verified_iban,
    check_invoice,
    list_lookalike_findings,
    list_verified_ibans,
    retire_verified_iban,
    scan_lookalikes_for_domain,
    update_lookalike_status,
    verify_domain_owned_by_tenant,
)
from app.modules.users.models import User

router = APIRouter(prefix="/collective-defense", tags=["collective-defense"])

_INVOICE_CHECK_LIMIT_PER_HOUR = 30
_INDICATOR_REPORT_LIMIT_PER_HOUR = 20
_LOOKALIKE_CHECK_LIMIT_PER_HOUR = 10
_MUTATION_LIMIT_PER_HOUR = 60
_WINDOW_SECONDS = 3600


def _require_tenant_id(current_user: User) -> UUID:
    if current_user.tenant_id is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Tenant context required",
        )
    return current_user.tenant_id


async def _enforce_rate_limit(
    key: str,
    action: str,
    limit: int,
    redis: RedisDep,
) -> None:
    if not settings.RATE_LIMIT_ENABLED:
        return
    limiter = UserRateLimiter(redis)
    rl = await limiter.check_and_increment(key, action, limit, _WINDOW_SECONDS)
    if not rl.allowed:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Rate limit exceeded. Please try again later.",
            headers={"Retry-After": str(rl.retry_after)},
        )


# --- Lookalike domains (Slice A) ---


@router.get("/lookalikes", response_model=LookalikeListResponse)
async def get_lookalikes(
    current_user: CurrentUserDep,
    db: DBWithTenantDep,
    finding_status: str | None = Query(default=None, alias="status"),
    limit: int = Query(default=25, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> LookalikeListResponse:
    tenant_id = _require_tenant_id(current_user)
    rows, total = await list_lookalike_findings(
        db,
        tenant_id=tenant_id,
        status_filter=finding_status,
        limit=limit,
        offset=offset,
    )
    return LookalikeListResponse(
        items=[LookalikeFindingResponse.model_validate(r) for r in rows],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.post("/lookalikes/check", response_model=LookalikeCheckResponse)
async def trigger_lookalike_check(
    payload: LookalikeCheckRequest,
    current_user: AdminDep,
    db: DBWithTenantDep,
    redis: RedisDep,
) -> LookalikeCheckResponse:
    tenant_id = _require_tenant_id(current_user)
    await _enforce_rate_limit(
        str(tenant_id),
        "cd_lookalike_check",
        _LOOKALIKE_CHECK_LIMIT_PER_HOUR,
        redis,
    )
    try:
        await verify_domain_owned_by_tenant(
            db, tenant_id=tenant_id, domain=payload.domain
        )
    except DomainOwnershipRequiredError as exc:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)
        ) from exc
    findings, checked, wildcard, ct_degraded, new_count = (
        await scan_lookalikes_for_domain(
            db,
            tenant_id=tenant_id,
            base_domain=payload.domain,
            include_ct_logs=payload.include_ct_logs,
            redis=redis,
        )
    )
    await db.commit()
    return LookalikeCheckResponse(
        base_domain=payload.domain.strip().lower(),
        checked_candidates=checked,
        wildcard_detected=wildcard,
        ct_degraded=ct_degraded,
        new_findings=new_count,
        findings=[LookalikeFindingResponse.model_validate(f) for f in findings],
    )


@router.patch("/lookalikes/{finding_id}", response_model=LookalikeFindingResponse)
async def patch_lookalike_status(
    finding_id: UUID,
    payload: LookalikeStatusUpdateRequest,
    current_user: AdminDep,
    db: DBWithTenantDep,
    redis: RedisDep,
) -> LookalikeFindingResponse:
    tenant_id = _require_tenant_id(current_user)
    await _enforce_rate_limit(
        str(current_user.id), "cd_lookalike_update", _MUTATION_LIMIT_PER_HOUR, redis
    )
    try:
        finding = await update_lookalike_status(
            db,
            tenant_id=tenant_id,
            actor_user_id=current_user.id,
            finding_id=finding_id,
            new_status=payload.status,
        )
    except LookalikeNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)
        ) from exc
    await db.commit()
    return LookalikeFindingResponse.model_validate(finding)


# --- Verified IBANs & Invoice check (Slice B) ---


@router.get("/ibans", response_model=VerifiedIBANListResponse)
async def get_verified_ibans(
    current_user: CurrentUserDep,
    db: DBWithTenantDep,
    include_retired: bool = Query(default=False),
) -> VerifiedIBANListResponse:
    tenant_id = _require_tenant_id(current_user)
    rows = await list_verified_ibans(
        db, tenant_id=tenant_id, include_retired=include_retired
    )
    return VerifiedIBANListResponse(
        items=[VerifiedIBANResponse.model_validate(r) for r in rows],
        total=len(rows),
    )


@router.post(
    "/ibans",
    response_model=VerifiedIBANResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_verified_iban(
    payload: VerifiedIBANCreateRequest,
    current_user: AdminDep,
    db: DBWithTenantDep,
    redis: RedisDep,
) -> VerifiedIBANResponse:
    tenant_id = _require_tenant_id(current_user)
    await _enforce_rate_limit(
        str(current_user.id), "cd_iban_create", _MUTATION_LIMIT_PER_HOUR, redis
    )
    try:
        row = await add_verified_iban(
            db,
            tenant_id=tenant_id,
            actor_user_id=current_user.id,
            raw_iban=payload.iban,
            label=payload.label,
        )
    except IndicatorPermissionError as exc:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)
        ) from exc
    except InvalidIBANError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)
        ) from exc
    await db.commit()
    return VerifiedIBANResponse.model_validate(row)


@router.delete("/ibans/{iban_id}", response_model=VerifiedIBANResponse)
async def delete_verified_iban(
    iban_id: UUID,
    current_user: AdminDep,
    db: DBWithTenantDep,
    redis: RedisDep,
) -> VerifiedIBANResponse:
    tenant_id = _require_tenant_id(current_user)
    await _enforce_rate_limit(
        str(current_user.id), "cd_iban_retire", _MUTATION_LIMIT_PER_HOUR, redis
    )
    try:
        row = await retire_verified_iban(
            db,
            tenant_id=tenant_id,
            actor_user_id=current_user.id,
            iban_id=iban_id,
        )
    except VerifiedIBANNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)
        ) from exc
    await db.commit()
    return VerifiedIBANResponse.model_validate(row)


@router.post("/invoice-check", response_model=InvoiceCheckResponse)
async def post_invoice_check(
    payload: InvoiceCheckRequest,
    current_user: CurrentUserDep,
    db: DBWithTenantDep,
    redis: RedisDep,
) -> InvoiceCheckResponse:
    tenant_id = _require_tenant_id(current_user)
    await _enforce_rate_limit(
        str(current_user.id),
        "cd_invoice_check",
        _INVOICE_CHECK_LIMIT_PER_HOUR,
        redis,
    )
    if payload.iban is None and payload.sender_domain is None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Provide at least an IBAN or a sender domain to check.",
        )
    try:
        result = await check_invoice(
            db,
            customer_tenant_id=tenant_id,
            actor_user_id=current_user.id,
            supplier_tenant_id=payload.supplier_tenant_id,
            raw_iban=payload.iban,
            sender_domain=payload.sender_domain,
        )
    except RelationshipRequiredError as exc:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)
        ) from exc
    except IndicatorPermissionError as exc:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)
        ) from exc
    except InvalidIBANError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)
        ) from exc
    await db.commit()
    return result


# --- Fraud indicators & disputes (Slice C) ---


@router.get("/indicators", response_model=FraudIndicatorListResponse)
async def get_indicators(
    current_user: CurrentUserDep,
    db: DBWithTenantDep,
    indicator_status: str | None = Query(default=None, alias="status"),
    include_expired: bool = Query(default=False),
    limit: int = Query(default=25, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> FraudIndicatorListResponse:
    tenant_id = _require_tenant_id(current_user)
    rows, total = await list_visible_indicators(
        db,
        tenant_id=tenant_id,
        include_expired=include_expired,
        status_filter=indicator_status,
        limit=limit,
        offset=offset,
    )
    return FraudIndicatorListResponse(
        items=[FraudIndicatorResponse.model_validate(r) for r in rows],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.post(
    "/indicators",
    response_model=FraudIndicatorResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_indicator(
    payload: FraudIndicatorCreateRequest,
    current_user: CurrentUserDep,
    db: DBWithTenantDep,
    redis: RedisDep,
) -> FraudIndicatorResponse:
    tenant_id = _require_tenant_id(current_user)
    await _enforce_rate_limit(
        str(current_user.id),
        "cd_indicator_report",
        _INDICATOR_REPORT_LIMIT_PER_HOUR,
        redis,
    )
    try:
        row = await report_indicator(
            db,
            reporter_tenant_id=tenant_id,
            actor_user_id=current_user.id,
            kind=payload.kind,
            raw_value=payload.value,
            target_tenant_id=payload.target_tenant_id,
            reason=payload.reason,
            iban_hmac_secret=settings.IBAN_HMAC_SECRET.get_secret_value(),
        )
    except IndicatorPermissionError as exc:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)
        ) from exc
    except InvalidIBANError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)
        ) from exc
    await db.commit()
    return FraudIndicatorResponse.model_validate(row)


@router.post("/indicators/{indicator_id}/dispute", response_model=FraudIndicatorResponse)
async def post_dispute_indicator(
    indicator_id: UUID,
    payload: FraudIndicatorDisputeRequest,
    current_user: AdminDep,
    db: DBWithTenantDep,
    redis: RedisDep,
) -> FraudIndicatorResponse:
    tenant_id = _require_tenant_id(current_user)
    await _enforce_rate_limit(
        str(current_user.id), "cd_indicator_dispute", _MUTATION_LIMIT_PER_HOUR, redis
    )
    try:
        row = await dispute_indicator(
            db,
            indicator_id=indicator_id,
            tenant_id=tenant_id,
            actor_user_id=current_user.id,
            reason=payload.reason,
        )
    except IndicatorPermissionError as exc:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)
        ) from exc
    except IndicatorNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)
        ) from exc
    await db.commit()
    return FraudIndicatorResponse.model_validate(row)


@router.post("/indicators/{indicator_id}/dismiss", response_model=FraudIndicatorResponse)
async def post_dismiss_indicator(
    indicator_id: UUID,
    current_user: AdminDep,
    db: DBWithTenantDep,
    redis: RedisDep,
) -> FraudIndicatorResponse:
    tenant_id = _require_tenant_id(current_user)
    await _enforce_rate_limit(
        str(current_user.id), "cd_indicator_dismiss", _MUTATION_LIMIT_PER_HOUR, redis
    )
    try:
        row = await dismiss_indicator(
            db,
            indicator_id=indicator_id,
            tenant_id=tenant_id,
            actor_user_id=current_user.id,
        )
    except IndicatorNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)
        ) from exc
    await db.commit()
    return FraudIndicatorResponse.model_validate(row)
