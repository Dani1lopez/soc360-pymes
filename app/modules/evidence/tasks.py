"""Celery tasks that turn committed business events into signed evidence (F04).

`evidence.collect` rebuilds one event from its source row under the tenant's RLS
context and records it through the collector registry. `evidence.kev_sweep` checks
CVEs against the active KEV catalog under the superadmin context. Both run on the
maintenance queue and fail closed: without a signing key they log and record nothing.
"""

from __future__ import annotations

import asyncio
import uuid
from collections.abc import Callable, Sequence

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from app.core.database import set_tenant_context
from app.core.logging import get_logger
from app.modules.evidence.builders import BUILDER_BY_EVENT, find_kev_exposures
from app.modules.evidence.collectors import dispatch_evidence_event
from app.modules.evidence.keys import KeyConfigurationError
from app.modules.evidence.models import EvidenceRecord
from app.modules.evidence.service import EvidenceService
from app.modules.sharing.projection import dispatch_sharing_projection_event
from app.modules.transparency.service import TransparencyService
from app.modules.vulnerabilities.models import Vulnerability
from app.worker.celery_app import (
    MAINTENANCE_HARD_LIMIT_SECONDS,
    MAINTENANCE_QUEUE,
    MAINTENANCE_SOFT_LIMIT_SECONDS,
    celery_app,
)
from app.worker.tasks import build_task_engine

logger = get_logger(__name__)

SessionFactory = async_sessionmaker[AsyncSession]


def build_evidence_service() -> EvidenceService | None:
    """Return the configured service, or None (fail closed) without a signing key."""
    try:
        return EvidenceService.from_settings()
    except KeyConfigurationError:
        logger.error("evidence_signing_key_missing")
        return None


async def _ensure_key_registered(
    session_factory: SessionFactory, service: EvidenceService
) -> None:
    async with session_factory() as session:
        async with session.begin():
            await set_tenant_context(session, None, is_superadmin=True)
            await service.ensure_key_registered(session)


async def _append_to_transparency_log(
    session_factory: SessionFactory, record: EvidenceRecord
) -> None:
    """Add a recorded evidence to the public Merkle log (idempotent per record_hash).

    Leaves are global and insertable only under the superadmin context. A failure is
    logged, never raised: a replay of the same task re-attempts the append.
    """
    try:
        async with session_factory() as session:
            async with session.begin():
                await set_tenant_context(session, None, is_superadmin=True)
                await TransparencyService().append_leaf(
                    session, record_hash=record.record_hash, evidence_id=record.id
                )
    except Exception:
        logger.error(
            "transparency_append_failed", evidence_id=str(record.id), exc_info=True
        )


async def _update_shared_profile(
    session_factory: SessionFactory, record: EvidenceRecord
) -> None:
    """Update the supplier's shared profile projection from a newly recorded evidence."""
    await dispatch_sharing_projection_event(
        session_factory=session_factory,
        event_type="evidence.recorded",
        event_data={
            "tenant_id": str(record.tenant_id),
            "evidence_id": str(record.id),
        },
    )


async def _scan_cve_ids(
    session_factory: SessionFactory, tenant_id: uuid.UUID, scan_id: uuid.UUID
) -> list[str]:
    async with session_factory() as session:
        async with session.begin():
            await set_tenant_context(session, tenant_id, is_superadmin=False)
            rows = await session.execute(
                select(Vulnerability.cve_id)
                .where(
                    Vulnerability.tenant_id == tenant_id,
                    Vulnerability.scan_id == scan_id,
                    Vulnerability.cve_id.is_not(None),
                )
                .distinct()
            )
            return [cve for cve in rows.scalars().all() if cve]


async def run_kev_sweep(
    cve_ids: Sequence[str],
    *,
    session_factory: SessionFactory,
    service: EvidenceService,
) -> int:
    """Record one kev_exposure per open vulnerability matching an active KEV entry."""
    if not cve_ids:
        return 0
    async with session_factory() as session:
        async with session.begin():
            await set_tenant_context(session, None, is_superadmin=True)
            exposures = await find_kev_exposures(session, cve_ids)
    recorded = 0
    for exposure in exposures:
        record = await dispatch_evidence_event(
            session_factory=session_factory,
            service=service,
            event_type="threat_intel.kev_exposure",
            event_data=exposure,
        )
        if record is not None:
            await _append_to_transparency_log(session_factory, record)
            await _update_shared_profile(session_factory, record)
            recorded += 1
    return recorded


async def run_evidence_collection(
    event_type: str,
    tenant_id_str: str,
    refs: dict[str, str],
    *,
    session_factory: SessionFactory,
    service: EvidenceService,
) -> EvidenceRecord | None:
    """Rebuild one event from its source row and record it; None when nothing applies."""
    builder = BUILDER_BY_EVENT.get(event_type)
    if builder is None:
        logger.warning("evidence_event_unknown", event_type=event_type)
        return None
    tenant_id = uuid.UUID(tenant_id_str)
    async with session_factory() as session:
        async with session.begin():
            await set_tenant_context(session, tenant_id, is_superadmin=False)
            event_data = await builder(session, tenant_id, refs)
    if event_data is None:
        logger.info("evidence_source_missing", event_type=event_type)
        return None
    record = await dispatch_evidence_event(
        session_factory=session_factory,
        service=service,
        event_type=event_type,
        event_data=event_data,
    )
    if record is not None:
        await _append_to_transparency_log(session_factory, record)
        await _update_shared_profile(session_factory, record)
    if event_type == "scan.completed":
        cve_ids = await _scan_cve_ids(
            session_factory, tenant_id, uuid.UUID(refs["scan_id"])
        )
        await run_kev_sweep(cve_ids, session_factory=session_factory, service=service)
    return record


async def _collect_async(
    event_type: str,
    tenant_id: str,
    refs: dict[str, str],
    *,
    engine_factory: Callable[[], AsyncEngine] = build_task_engine,
) -> bool:
    service = build_evidence_service()
    if service is None:
        return False
    engine = engine_factory()
    try:
        session_factory = async_sessionmaker(engine, expire_on_commit=False)
        await _ensure_key_registered(session_factory, service)
        record = await run_evidence_collection(
            event_type, tenant_id, refs, session_factory=session_factory, service=service
        )
        return record is not None
    finally:
        await engine.dispose()


async def _kev_sweep_async(
    cve_ids: list[str],
    *,
    engine_factory: Callable[[], AsyncEngine] = build_task_engine,
) -> int:
    service = build_evidence_service()
    if service is None:
        return 0
    engine = engine_factory()
    try:
        session_factory = async_sessionmaker(engine, expire_on_commit=False)
        await _ensure_key_registered(session_factory, service)
        return await run_kev_sweep(
            cve_ids, session_factory=session_factory, service=service
        )
    finally:
        await engine.dispose()


@celery_app.task(
    name="evidence.collect",
    queue=MAINTENANCE_QUEUE,
    soft_time_limit=MAINTENANCE_SOFT_LIMIT_SECONDS,
    time_limit=MAINTENANCE_HARD_LIMIT_SECONDS,
)
def collect_evidence_task(event_type: str, tenant_id: str, refs: dict[str, str]) -> bool:
    """Record one evidence event from its committed source row."""
    return asyncio.run(_collect_async(event_type, tenant_id, refs))


@celery_app.task(
    name="evidence.kev_sweep",
    queue=MAINTENANCE_QUEUE,
    soft_time_limit=MAINTENANCE_SOFT_LIMIT_SECONDS,
    time_limit=MAINTENANCE_HARD_LIMIT_SECONDS,
)
def kev_sweep_task(cve_ids: list[str]) -> int:
    """Record KEV exposures for the given CVEs across tenants."""
    return asyncio.run(_kev_sweep_async(cve_ids))
