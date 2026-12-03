"""Celery task to seal the transparency Merkle tree every 10 minutes (F05)."""

from __future__ import annotations

import asyncio

from sqlalchemy import select

from app.core.database import AsyncSessionLocal, set_tenant_context
from app.core.logging import get_logger
from app.modules.evidence.keys import KeyConfigurationError
from app.modules.evidence.models import EvidenceRecord
from app.modules.evidence.service import EvidenceService
from app.modules.transparency.models import TransparencyLeaf
from app.modules.transparency.service import TransparencyService
from app.worker.celery_app import celery_app

logger = get_logger(__name__)

_RECONCILE_BATCH_LIMIT = 500


async def _seal_tree_async() -> int:
    try:
        ev_service = EvidenceService.from_settings()
    except KeyConfigurationError:
        logger.warning("transparency_seal_skipped_no_key")
        return 0
    tr_service = TransparencyService(ev_service._provider)
    async with AsyncSessionLocal() as session:
        async with session.begin():
            await set_tenant_context(session, None, is_superadmin=True)
            await ev_service.ensure_key_registered(session)
            # Reconcile any evidence records whose immediate transparency append failed (#71).
            missing_rows = (
                await session.execute(
                    select(EvidenceRecord.id, EvidenceRecord.record_hash)
                    .outerjoin(
                        TransparencyLeaf,
                        TransparencyLeaf.record_hash == EvidenceRecord.record_hash,
                    )
                    .where(TransparencyLeaf.record_hash.is_(None))
                    .order_by(EvidenceRecord.created_at.asc())
                    .limit(_RECONCILE_BATCH_LIMIT)
                )
            ).all()
            for ev_id, record_hash in missing_rows:
                await tr_service.append_leaf(
                    session, record_hash=record_hash, evidence_id=ev_id
                )
            head = await tr_service.seal_tree(session)
            return head.tree_size


@celery_app.task(name="transparency.seal_tree")
def seal_transparency_tree_task() -> int:
    """Seal current transparency leaves into a Signed Tree Head."""
    tree_size = asyncio.run(_seal_tree_async())
    logger.info("transparency_tree_sealed", tree_size=tree_size)
    return tree_size
