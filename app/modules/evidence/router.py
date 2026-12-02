"""API router for evidence listing, export bundles, and key lifecycle (F04)."""

from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, HTTPException, Query, Request, status
from sqlalchemy import select

from app.core.client_ip import get_request_client_ip
from app.dependencies import CurrentUserDep, DBWithTenantDep, SuperadminDep
from app.modules.audit.service import AuditActor, record_audit_event
from app.modules.evidence.models import EvidenceRecord, SigningKey
from app.modules.evidence.schemas import (
    EvidenceExportBundleResponse,
    EvidenceListResponse,
    EvidenceRecordResponse,
    SigningKeyPublicResponse,
    SigningKeyRevokeRequest,
)
from app.modules.evidence.service import MAX_EXPORT_RECORDS, update_signing_key_status

router = APIRouter(prefix="/evidence", tags=["evidence"])


@router.get("", response_model=EvidenceListResponse)
async def list_evidence_records(
    db: DBWithTenantDep,
    current_user: CurrentUserDep,
    kind: str | None = Query(default=None, max_length=48),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> EvidenceListResponse:
    """List signed evidence records for the current tenant (RLS-scoped)."""
    from sqlalchemy import func

    filters = [EvidenceRecord.tenant_id == current_user.tenant_id]
    if kind is not None:
        filters.append(EvidenceRecord.kind == kind)

    total = (
        await db.execute(select(func.count()).select_from(EvidenceRecord).where(*filters))
    ).scalar_one()
    rows = (
        await db.execute(
            select(EvidenceRecord)
            .where(*filters)
            .order_by(EvidenceRecord.seq.desc())
            .limit(limit)
            .offset(offset)
        )
    ).scalars().all()

    return EvidenceListResponse(
        items=[EvidenceRecordResponse.model_validate(r) for r in rows],
        total=int(total),
        limit=limit,
        offset=offset,
    )


@router.get("/export", response_model=EvidenceExportBundleResponse)
async def export_evidence_bundle(
    request: Request,
    db: DBWithTenantDep,
    current_user: CurrentUserDep,
    from_dt: datetime | None = Query(default=None, alias="from"),
    to_dt: datetime | None = Query(default=None, alias="to"),
) -> EvidenceExportBundleResponse:
    """Export signed evidence records and public keys for offline verification."""
    filters = [EvidenceRecord.tenant_id == current_user.tenant_id]
    if from_dt is not None:
        filters.append(EvidenceRecord.observed_at >= from_dt)
    if to_dt is not None:
        filters.append(EvidenceRecord.observed_at <= to_dt)

    records = (
        await db.execute(
            select(EvidenceRecord)
            .where(*filters)
            .order_by(EvidenceRecord.seq.asc())
            .limit(MAX_EXPORT_RECORDS)
        )
    ).scalars().all()

    key_ids = sorted({r.key_id for r in records})
    keys: list[SigningKey] = []
    if key_ids:
        keys = list(
            (await db.execute(select(SigningKey).where(SigningKey.key_id.in_(key_ids))))
            .scalars()
            .all()
        )

    client_ip = get_request_client_ip(request)
    await record_audit_event(
        db,
        tenant_id=current_user.tenant_id,
        actor=AuditActor(
            actor_type="user",
            user_id=current_user.id,
            tenant_id=current_user.tenant_id,
        ),
        action="evidence.exported",
        target_type="evidence_bundle",
        target_id=str(current_user.tenant_id),
        metadata={"record_count": len(records)},
        ip=client_ip,
    )

    from datetime import UTC

    return EvidenceExportBundleResponse(
        spec_version="1.0",
        exported_at=datetime.now(UTC),
        tenant_id=str(current_user.tenant_id),
        records=[EvidenceRecordResponse.model_validate(r) for r in records],
        keys=[SigningKeyPublicResponse.model_validate(k) for k in keys],
    )


@router.post("/keys/{key_id}/retire", response_model=SigningKeyPublicResponse)
async def retire_signing_key(
    key_id: str,
    request: Request,
    db: DBWithTenantDep,
    current_user: SuperadminDep,
) -> SigningKeyPublicResponse:
    """Retire a signing key (still valid for historical verification)."""
    client_ip = get_request_client_ip(request)
    try:
        key = await update_signing_key_status(
            db,
            key_id=key_id,
            new_status="retired",
            actor_user_id=current_user.id,
            ip_address=client_ip,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    return SigningKeyPublicResponse.model_validate(key)


@router.post("/keys/{key_id}/revoke", response_model=SigningKeyPublicResponse)
async def revoke_signing_key(
    key_id: str,
    body: SigningKeyRevokeRequest,
    request: Request,
    db: DBWithTenantDep,
    current_user: SuperadminDep,
) -> SigningKeyPublicResponse:
    """Revoke a compromised signing key with reason and audit trail."""
    client_ip = get_request_client_ip(request)
    try:
        key = await update_signing_key_status(
            db,
            key_id=key_id,
            new_status="revoked",
            actor_user_id=current_user.id,
            reason=body.reason,
            ip_address=client_ip,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    return SigningKeyPublicResponse.model_validate(key)
