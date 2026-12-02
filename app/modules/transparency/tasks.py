"""Celery task to seal the transparency Merkle tree every 10 minutes (F05)."""

from __future__ import annotations

import asyncio

from app.core.database import AsyncSessionLocal, set_tenant_context
from app.core.logging import get_logger
from app.modules.evidence.service import EvidenceService
from app.modules.transparency.service import TransparencyService
from app.worker.celery_app import celery_app

logger = get_logger(__name__)


async def _seal_tree_async() -> int:
    ev_service = EvidenceService.from_settings()
    tr_service = TransparencyService(ev_service._provider)
    async with AsyncSessionLocal() as session:
        async with session.begin():
            await set_tenant_context(session, None, is_superadmin=True)
            await ev_service.ensure_key_registered(session)
            head = await tr_service.seal_tree(session)
            return head.tree_size


@celery_app.task(name="transparency.seal_tree")
def seal_transparency_tree_task() -> int:
    """Seal current transparency leaves into a Signed Tree Head."""
    tree_size = asyncio.run(_seal_tree_async())
    logger.info("transparency_tree_sealed", tree_size=tree_size)
    return tree_size
