"""Business logic for F12 questionnaires: upload, processing, approval, export, delete."""

from __future__ import annotations

import io
from datetime import UTC, datetime, timedelta
from uuid import UUID

from fastapi import HTTPException, status
from openpyxl import Workbook
from redis.asyncio import Redis
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.llm.factory import get_llm_provider
from app.core.llm.providers import LLMProvider
from app.modules.audit.service import AuditActor, record_audit_event
from app.modules.controls.models import Control, ControlDeclaration
from app.modules.evidence.models import EvidenceRecord
from app.modules.questionnaires.copilot import (
    get_daily_quota_usage,
    propose_answer_for_question,
)
from app.modules.questionnaires.importer import (
    parse_questionnaire_bytes,
    sanitize_export_cell,
)
from app.modules.questionnaires.models import Questionnaire, QuestionnaireItem
from app.modules.questionnaires.schemas import CopilotQuotaOut
from app.modules.tenants.models import Tenant

RETENTION_DAYS = 90


async def create_questionnaire_from_upload(
    db: AsyncSession,
    *,
    tenant_id: UUID,
    user_id: UUID,
    name: str,
    filename: str,
    content: bytes,
    question_column: str | None = None,
    ip: str | None = None,
) -> Questionnaire:
    source_format, resolved_col, questions = parse_questionnaire_bytes(
        content=content,
        filename=filename,
        question_column=question_column,
    )
    now = datetime.now(UTC)
    questionnaire = Questionnaire(
        tenant_id=tenant_id,
        name=name.strip()[:200] or filename[:200],
        source_format=source_format,
        question_column=resolved_col[:120],
        status="uploaded",
        total_questions=len(questions),
        processed_questions=0,
        llm_calls_used=0,
        created_by_user_id=user_id,
        retention_expires_at=now + timedelta(days=RETENTION_DAYS),
    )
    db.add(questionnaire)
    await db.flush()

    for idx, q_text in enumerate(questions, start=1):
        db.add(
            QuestionnaireItem(
                questionnaire_id=questionnaire.id,
                tenant_id=tenant_id,
                row_index=idx,
                question_text=q_text,
                control_ids=[],
                answer_draft="",
                evidence_ids=[],
                confidence="low",
                approval_status="draft",
                warnings=[],
            )
        )

    await record_audit_event(
        db,
        action="questionnaire.uploaded",
        target_type="questionnaire",
        target_id=questionnaire.id,
        actor=AuditActor(actor_type="user", user_id=user_id, tenant_id=tenant_id),
        metadata={"total_questions": len(questions), "source_format": source_format},
        ip=ip,
    )
    await db.commit()
    await db.refresh(questionnaire)
    return questionnaire


def _resolve_provider_for_tenant(
    tenant: Tenant | None, override_provider: LLMProvider | None
) -> LLMProvider | None:
    if override_provider is not None:
        return override_provider
    if not settings.ENRICHMENT_ENABLED:
        return None
    if tenant is None or tenant.ai_enrichment_level == "off":
        return None
    return get_llm_provider()


async def process_questionnaire(
    db: AsyncSession,
    *,
    questionnaire_id: UUID,
    tenant_id: UUID,
    redis: Redis | None = None,
    provider: LLMProvider | None = None,
    daily_limit: int | None = None,
) -> Questionnaire:
    questionnaire = (
        await db.execute(
            select(Questionnaire).where(
                Questionnaire.id == questionnaire_id,
                Questionnaire.tenant_id == tenant_id,
            )
        )
    ).scalar_one_or_none()
    if questionnaire is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Cuestionario no encontrado",
        )

    questionnaire.status = "processing"
    await db.flush()

    tenant = await db.get(Tenant, tenant_id)
    active_provider = _resolve_provider_for_tenant(tenant, provider)
    controls = list((await db.execute(select(Control).order_by(Control.id.asc()))).scalars().all())
    superseded_ids = set(
        (
            await db.execute(
                select(ControlDeclaration.evidence_id).where(
                    ControlDeclaration.tenant_id == tenant_id,
                    ControlDeclaration.status == "superseded",
                    ControlDeclaration.evidence_id.is_not(None),
                )
            )
        )
        .scalars()
        .all()
    )
    all_evidences = list(
        (
            await db.execute(
                select(EvidenceRecord)
                .where(EvidenceRecord.tenant_id == tenant_id)
                .order_by(EvidenceRecord.observed_at.desc())
                .limit(500)
            )
        )
        .scalars()
        .all()
    )
    evidences = [ev for ev in all_evidences if ev.id not in superseded_ids]
    items = list(
        (
            await db.execute(
                select(QuestionnaireItem)
                .where(
                    QuestionnaireItem.questionnaire_id == questionnaire_id,
                    QuestionnaireItem.tenant_id == tenant_id,
                )
                .order_by(QuestionnaireItem.row_index.asc())
            )
        )
        .scalars()
        .all()
    )

    processed = 0
    llm_used = 0
    batch_size = 10
    try:
        for item in items:
            proposal = await propose_answer_for_question(
                question_text=item.question_text,
                controls=controls,
                evidences=evidences,
                tenant_id=tenant_id,
                provider=active_provider,
                redis=redis,
                daily_limit=daily_limit,
            )
            item.control_ids = proposal.control_ids
            item.answer_draft = proposal.answer_draft
            item.evidence_ids = proposal.evidence_ids
            item.confidence = proposal.confidence
            item.warnings = proposal.warnings
            processed += 1
            if proposal.used_llm:
                llm_used += 1
            questionnaire.processed_questions = processed
            questionnaire.llm_calls_used = llm_used
            if processed % batch_size == 0:
                await db.commit()

        questionnaire.status = "ready"
        await db.commit()
    except Exception:
        await db.rollback()
        failed_q = (
            await db.execute(
                select(Questionnaire).where(
                    Questionnaire.id == questionnaire_id,
                    Questionnaire.tenant_id == tenant_id,
                )
            )
        ).scalar_one_or_none()
        if failed_q is not None:
            failed_q.status = "failed"
            await db.commit()
        raise
    await db.refresh(questionnaire)
    return questionnaire


async def list_questionnaires(
    db: AsyncSession,
    *,
    tenant_id: UUID,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[Questionnaire], int]:
    total = int(
        (
            await db.execute(
                select(func.count(Questionnaire.id)).where(
                    Questionnaire.tenant_id == tenant_id
                )
            )
        ).scalar_one()
    )
    rows = (
        await db.execute(
            select(Questionnaire)
            .where(Questionnaire.tenant_id == tenant_id)
            .order_by(Questionnaire.created_at.desc())
            .limit(limit)
            .offset(offset)
        )
    ).scalars().all()
    return list(rows), total


async def get_questionnaire_detail(
    db: AsyncSession,
    *,
    questionnaire_id: UUID,
    tenant_id: UUID,
) -> tuple[Questionnaire, list[QuestionnaireItem]]:
    q = (
        await db.execute(
            select(Questionnaire).where(
                Questionnaire.id == questionnaire_id,
                Questionnaire.tenant_id == tenant_id,
            )
        )
    ).scalar_one_or_none()
    if q is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Cuestionario no encontrado",
        )
    items = list(
        (
            await db.execute(
                select(QuestionnaireItem)
                .where(
                    QuestionnaireItem.questionnaire_id == questionnaire_id,
                    QuestionnaireItem.tenant_id == tenant_id,
                )
                .order_by(QuestionnaireItem.row_index.asc())
            )
        )
        .scalars()
        .all()
    )
    return q, items


async def approve_or_edit_item(
    db: AsyncSession,
    *,
    questionnaire_id: UUID,
    item_id: UUID,
    tenant_id: UUID,
    user_id: UUID,
    action: str,
    approved_answer: str | None,
    ip: str | None = None,
) -> QuestionnaireItem:
    item = (
        await db.execute(
            select(QuestionnaireItem).where(
                QuestionnaireItem.id == item_id,
                QuestionnaireItem.questionnaire_id == questionnaire_id,
                QuestionnaireItem.tenant_id == tenant_id,
            )
        )
    ).scalar_one_or_none()
    if item is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Pregunta no encontrada",
        )

    now = datetime.now(UTC)
    if action == "edit":
        if not approved_answer or not approved_answer.strip():
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="La respuesta editada no puede estar vacía",
            )
        item.approval_status = "edited"
        item.approved_answer = approved_answer.strip()
        audit_action = "questionnaire.item_edited"
    else:
        if not item.answer_draft or not item.answer_draft.strip():
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="No se puede aprobar una respuesta vacía antes de procesar",
            )
        item.approval_status = "approved"
        item.approved_answer = item.answer_draft
        audit_action = "questionnaire.item_approved"

    item.approved_by_user_id = user_id
    item.approved_at = now
    await db.flush()

    await record_audit_event(
        db,
        action=audit_action,
        target_type="questionnaire_item",
        target_id=item.id,
        actor=AuditActor(actor_type="user", user_id=user_id, tenant_id=tenant_id),
        metadata={"questionnaire_id": str(questionnaire_id)},
        ip=ip,
    )
    await db.commit()
    await db.refresh(item)
    return item


async def export_questionnaire_xlsx(
    db: AsyncSession,
    *,
    questionnaire_id: UUID,
    tenant_id: UUID,
    user_id: UUID,
    ip: str | None = None,
) -> tuple[bytes, str]:
    q, items = await get_questionnaire_detail(
        db, questionnaire_id=questionnaire_id, tenant_id=tenant_id
    )
    exportable = [
        item for item in items if item.approval_status in ("approved", "edited")
    ]

    wb = Workbook()
    ws = wb.active
    if ws is None:
        raise RuntimeError("Workbook active worksheet missing")
    ws.title = "Respuestas"
    ws.append(
        [
            "Pregunta",
            "Respuesta aprobada",
            "Controles",
            "IDs de evidencia",
            "Enlace de verificación",
        ]
    )
    for item in exportable:
        ev_ids = [str(eid) for eid in item.evidence_ids]
        verify_links = ", ".join(f"/verificar?id={eid}" for eid in ev_ids)
        ws.append(
            [
                sanitize_export_cell(item.question_text),
                sanitize_export_cell(item.approved_answer or ""),
                sanitize_export_cell(", ".join(item.control_ids)),
                sanitize_export_cell(", ".join(ev_ids)),
                sanitize_export_cell(verify_links),
            ]
        )

    buf = io.BytesIO()
    wb.save(buf)
    wb.close()

    await record_audit_event(
        db,
        action="questionnaire.exported",
        target_type="questionnaire",
        target_id=q.id,
        actor=AuditActor(actor_type="user", user_id=user_id, tenant_id=tenant_id),
        metadata={"exported_count": len(exportable)},
        ip=ip,
    )
    await db.commit()

    safe_name = "".join(c if c.isalnum() or c in ("-", "_") else "_" for c in q.name)[:60]
    return buf.getvalue(), f"{safe_name or 'cuestionario'}_respondido.xlsx"


async def delete_questionnaire(
    db: AsyncSession,
    *,
    questionnaire_id: UUID,
    tenant_id: UUID,
    user_id: UUID,
    ip: str | None = None,
) -> None:
    q = (
        await db.execute(
            select(Questionnaire).where(
                Questionnaire.id == questionnaire_id,
                Questionnaire.tenant_id == tenant_id,
            )
        )
    ).scalar_one_or_none()
    if q is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Cuestionario no encontrado",
        )
    await db.delete(q)
    await record_audit_event(
        db,
        action="questionnaire.deleted",
        target_type="questionnaire",
        target_id=questionnaire_id,
        actor=AuditActor(actor_type="user", user_id=user_id, tenant_id=tenant_id),
        ip=ip,
    )
    await db.commit()


async def get_copilot_quota(
    db: AsyncSession,
    *,
    tenant_id: UUID,
    redis: Redis | None,
) -> CopilotQuotaOut:
    tenant = await db.get(Tenant, tenant_id)
    llm_enabled = bool(
        settings.ENRICHMENT_ENABLED
        and tenant is not None
        and tenant.ai_enrichment_level != "off"
    )
    limit = getattr(settings, "COPILOT_DAILY_LLM_LIMIT", 100)
    used = await get_daily_quota_usage(redis, tenant_id)
    return CopilotQuotaOut(
        daily_limit=limit,
        used_today=used,
        remaining_today=max(0, limit - used),
        llm_enabled=llm_enabled,
    )
