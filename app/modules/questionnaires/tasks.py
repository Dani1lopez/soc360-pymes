"""Celery tasks for F12 questionnaire batch processing and 90-day retention purge."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import delete, select

from app.core.database import get_session_with_tenant
from app.core.redis import get_redis_client
from app.modules.questionnaires.models import Questionnaire
from app.modules.questionnaires.service import process_questionnaire
from app.modules.tenants.models import Tenant
from app.worker.celery_app import celery_app


async def _run_process_questionnaire(questionnaire_id: str, tenant_id: str) -> None:
    t_uuid = UUID(tenant_id)
    q_uuid = UUID(questionnaire_id)
    redis = await get_redis_client()
    try:
        async with get_session_with_tenant(t_uuid, is_superadmin=False) as db:
            await process_questionnaire(
                db,
                questionnaire_id=q_uuid,
                tenant_id=t_uuid,
                redis=redis,
            )
    finally:
        await redis.aclose()


async def _run_purge_expired_questionnaires() -> int:
    now = datetime.now(UTC)
    deleted_total = 0
    async with get_session_with_tenant(None, is_superadmin=True) as db:
        tenant_ids = list((await db.execute(select(Tenant.id))).scalars().all())
    for tid in tenant_ids:
        async with get_session_with_tenant(tid, is_superadmin=False) as db:
            res = await db.execute(
                delete(Questionnaire).where(
                    Questionnaire.tenant_id == tid,
                    Questionnaire.retention_expires_at < now,
                )
            )
            deleted_total += res.rowcount or 0
            await db.commit()
    return deleted_total


@celery_app.task(name="questionnaires.process", queue="enrichment")
def process_questionnaire_task(questionnaire_id: str, tenant_id: str) -> None:
    asyncio.run(_run_process_questionnaire(questionnaire_id, tenant_id))


@celery_app.task(name="questionnaires.purge_expired", queue="maintenance")
def purge_expired_questionnaires_task() -> int:
    return asyncio.run(_run_purge_expired_questionnaires())
