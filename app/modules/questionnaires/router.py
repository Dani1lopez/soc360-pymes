"""API endpoints for F12 security questionnaires."""

from __future__ import annotations

from uuid import UUID

from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    HTTPException,
    Query,
    Request,
    Response,
    UploadFile,
    status,
)
from redis.asyncio import Redis
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.client_ip import get_request_client_ip
from app.core.redis import get_redis
from app.dependencies.auth import enforce_enrichment_rate_limit, require_any_role
from app.dependencies.db_deps import get_db_with_tenant
from app.modules.questionnaires.importer import MAX_UPLOAD_BYTES
from app.modules.questionnaires.models import Questionnaire
from app.modules.questionnaires.schemas import (
    CopilotQuotaOut,
    QuestionnaireDetailOut,
    QuestionnaireItemApproveRequest,
    QuestionnaireItemOut,
    QuestionnaireListOut,
    QuestionnaireOut,
)
from app.modules.questionnaires.service import (
    approve_or_edit_item,
    create_questionnaire_from_upload,
    delete_questionnaire,
    export_questionnaire_xlsx,
    get_copilot_quota,
    get_questionnaire_detail,
    list_questionnaires,
)
from app.modules.questionnaires.tasks import process_questionnaire_task
from app.modules.users.models import User

router = APIRouter(prefix="/questionnaires", tags=["questionnaires"])


def _require_tenant(user: User) -> UUID:
    if user.tenant_id is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="Se requiere tenant"
        )
    return user.tenant_id


@router.get("/quota", response_model=CopilotQuotaOut)
async def get_quota_endpoint(
    current_user: User = Depends(
        require_any_role("admin", "analyst", "viewer", "superadmin")
    ),
    db: AsyncSession = Depends(get_db_with_tenant),
    redis: Redis = Depends(get_redis),
) -> CopilotQuotaOut:
    tenant_id = _require_tenant(current_user)
    return await get_copilot_quota(db, tenant_id=tenant_id, redis=redis)


@router.get("", response_model=QuestionnaireListOut)
async def list_questionnaires_endpoint(
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    current_user: User = Depends(
        require_any_role("admin", "analyst", "viewer", "superadmin")
    ),
    db: AsyncSession = Depends(get_db_with_tenant),
) -> QuestionnaireListOut:
    tenant_id = _require_tenant(current_user)
    rows, total = await list_questionnaires(
        db, tenant_id=tenant_id, limit=limit, offset=offset
    )
    return QuestionnaireListOut(
        items=[QuestionnaireOut.model_validate(r) for r in rows],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.post("", response_model=QuestionnaireOut, status_code=status.HTTP_201_CREATED)
async def upload_questionnaire_endpoint(
    request: Request,
    file: UploadFile = File(...),
    name: str = Form(default="", max_length=200),
    question_column: str | None = Form(default=None, max_length=120),
    current_user: User = Depends(require_any_role("admin", "superadmin")),
    db: AsyncSession = Depends(get_db_with_tenant),
) -> QuestionnaireOut:
    tenant_id = _require_tenant(current_user)
    content = await file.read(MAX_UPLOAD_BYTES + 1)
    q = await create_questionnaire_from_upload(
        db,
        tenant_id=tenant_id,
        user_id=current_user.id,
        name=name or (file.filename or "Cuestionario"),
        filename=file.filename or "cuestionario.csv",
        content=content,
        question_column=question_column,
        ip=get_request_client_ip(request),
    )
    return QuestionnaireOut.model_validate(q)


@router.post(
    "/{questionnaire_id}/process",
    response_model=QuestionnaireOut,
    status_code=status.HTTP_202_ACCEPTED,
)
async def process_questionnaire_endpoint(
    questionnaire_id: UUID,
    _rate_limit: None = Depends(enforce_enrichment_rate_limit),
    current_user: User = Depends(require_any_role("admin", "superadmin")),
    db: AsyncSession = Depends(get_db_with_tenant),
) -> QuestionnaireOut:
    tenant_id = _require_tenant(current_user)
    q = (
        await db.execute(
            select(Questionnaire)
            .where(
                Questionnaire.id == questionnaire_id,
                Questionnaire.tenant_id == tenant_id,
            )
            .with_for_update()
        )
    ).scalar_one_or_none()
    if q is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Cuestionario no encontrado",
        )
    if q.status == "processing":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="El cuestionario ya se está procesando",
        )
    q.status = "processing"
    await db.commit()
    try:
        process_questionnaire_task.delay(str(q.id), str(tenant_id))
    except Exception as exc:
        q.status = "failed"
        await db.commit()
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="No se pudo encolar el procesamiento del cuestionario",
        ) from exc
    await db.refresh(q)
    return QuestionnaireOut.model_validate(q)


@router.get("/{questionnaire_id}", response_model=QuestionnaireDetailOut)
async def get_questionnaire_endpoint(
    questionnaire_id: UUID,
    current_user: User = Depends(
        require_any_role("admin", "analyst", "viewer", "superadmin")
    ),
    db: AsyncSession = Depends(get_db_with_tenant),
) -> QuestionnaireDetailOut:
    tenant_id = _require_tenant(current_user)
    q, items = await get_questionnaire_detail(
        db, questionnaire_id=questionnaire_id, tenant_id=tenant_id
    )
    return QuestionnaireDetailOut(
        questionnaire=QuestionnaireOut.model_validate(q),
        items=[QuestionnaireItemOut.model_validate(it) for it in items],
    )


@router.patch(
    "/{questionnaire_id}/items/{item_id}", response_model=QuestionnaireItemOut
)
async def approve_or_edit_item_endpoint(
    questionnaire_id: UUID,
    item_id: UUID,
    payload: QuestionnaireItemApproveRequest,
    request: Request,
    current_user: User = Depends(require_any_role("admin", "superadmin")),
    db: AsyncSession = Depends(get_db_with_tenant),
) -> QuestionnaireItemOut:
    tenant_id = _require_tenant(current_user)
    item = await approve_or_edit_item(
        db,
        questionnaire_id=questionnaire_id,
        item_id=item_id,
        tenant_id=tenant_id,
        user_id=current_user.id,
        action=payload.action,
        approved_answer=payload.approved_answer,
        ip=get_request_client_ip(request),
    )
    return QuestionnaireItemOut.model_validate(item)


@router.get("/{questionnaire_id}/export")
async def export_questionnaire_endpoint(
    questionnaire_id: UUID,
    request: Request,
    current_user: User = Depends(
        require_any_role("admin", "analyst", "viewer", "superadmin")
    ),
    db: AsyncSession = Depends(get_db_with_tenant),
) -> Response:
    tenant_id = _require_tenant(current_user)
    xlsx_bytes, filename = await export_questionnaire_xlsx(
        db,
        questionnaire_id=questionnaire_id,
        tenant_id=tenant_id,
        user_id=current_user.id,
        ip=get_request_client_ip(request),
    )
    return Response(
        content=xlsx_bytes,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.delete(
    "/{questionnaire_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
)
async def delete_questionnaire_endpoint(
    questionnaire_id: UUID,
    request: Request,
    current_user: User = Depends(require_any_role("admin", "superadmin")),
    db: AsyncSession = Depends(get_db_with_tenant),
) -> Response:
    tenant_id = _require_tenant(current_user)
    await delete_questionnaire(
        db,
        questionnaire_id=questionnaire_id,
        tenant_id=tenant_id,
        user_id=current_user.id,
        ip=get_request_client_ip(request),
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)
