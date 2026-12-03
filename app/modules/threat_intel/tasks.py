from __future__ import annotations

import asyncio
import uuid
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from typing import Any

from redis.asyncio import Redis
from sqlalchemy import and_, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import settings
from app.core.database import AsyncSessionLocal
from app.core.logging import get_logger
from app.core.redis import get_redis_client
from app.event_bus import EventBus
from app.event_schemas import KevEntryAddedEvent
from app.modules.evidence.dispatch import enqueue_kev_sweep
from app.modules.notifications.consumer import enqueue_kev_cascade_batch
from app.modules.threat_intel.models import KevEntry
from app.modules.threat_intel.service import sync_epss, sync_kev
from app.worker.celery_app import (
    MAINTENANCE_HARD_LIMIT_SECONDS,
    MAINTENANCE_QUEUE,
    MAINTENANCE_SOFT_LIMIT_SECONDS,
    celery_app,
)
from app.worker.tasks import build_task_engine

logger = get_logger(__name__)
_DEFAULT_SESSION_LOCAL = AsyncSessionLocal
_DEFAULT_GET_REDIS_CLIENT = get_redis_client


@asynccontextmanager
async def _task_session_maker() -> AsyncIterator[Callable[[], Any]]:
    """Build a fresh NullPool session maker per task event loop unless patched."""
    if AsyncSessionLocal is not _DEFAULT_SESSION_LOCAL:
        yield AsyncSessionLocal
        return
    engine = build_task_engine()
    try:
        yield async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    finally:
        await engine.dispose()


@asynccontextmanager
async def _task_redis_client() -> AsyncIterator[Redis]:
    """Create a task-scoped Redis client closed on exit unless patched."""
    if get_redis_client is not _DEFAULT_GET_REDIS_CLIENT:
        yield await get_redis_client()
        return
    client = Redis(
        host=settings.REDIS_HOST,
        port=settings.REDIS_PORT,
        db=settings.REDIS_DB,
        password=settings.REDIS_PASSWORD.get_secret_value() or None,
        decode_responses=True,
        socket_connect_timeout=5.0,
        socket_timeout=5.0,
    )
    try:
        yield client
    finally:
        await client.aclose()


async def _run_sync_kev() -> str:
    if not settings.THREAT_INTEL_ENABLED:
        return "disabled"
    async with _task_session_maker() as session_maker:
        async with session_maker() as session:
            async with session.begin():
                outcome = await sync_kev(
                    session,
                    url=settings.THREAT_INTEL_KEV_URL,
                    timeout_seconds=settings.THREAT_INTEL_HTTP_TIMEOUT_SECONDS,
                )
        logger.info(
            "threat_intel_kev_sync",
            status=outcome.status,
            row_count=outcome.row_count,
            skipped=outcome.skipped,
            added_cves=len(outcome.added_cves),
        )
        if outcome.status == "updated" and outcome.added_cves:
            try:
                async with _task_redis_client() as redis:
                    bus = EventBus(redis)
                    for cve_id in outcome.added_cves:
                        await bus.publish(
                            KevEntryAddedEvent(
                                event_id=uuid.uuid4(),
                                tenant_id=None,
                                timestamp=datetime.now(UTC),
                                cve_id=cve_id,
                            )
                        )
            except Exception as exc:
                logger.warning("kev_entry_added_publish_failed", error=str(exc))
        if outcome.status == "updated" and outcome.added_cves:
            await enqueue_kev_sweep(list(outcome.added_cves))
        async with session_maker() as session:
            pending_cves = list(
                (
                    await session.execute(
                        select(KevEntry.cve_id).where(
                            and_(
                                KevEntry.is_active.is_(True),
                                KevEntry.notified_at.is_(None),
                            )
                        )
                    )
                )
                .scalars()
                .all()
            )
    if pending_cves:
        await enqueue_kev_cascade_batch(pending_cves)
    return outcome.status


async def _run_sync_epss() -> str:
    if not settings.THREAT_INTEL_ENABLED:
        return "disabled"
    async with _task_session_maker() as session_maker:
        async with session_maker() as session:
            async with session.begin():
                outcome = await sync_epss(
                    session,
                    url=settings.THREAT_INTEL_EPSS_URL,
                    timeout_seconds=settings.THREAT_INTEL_HTTP_TIMEOUT_SECONDS,
                )
    logger.info(
        "threat_intel_epss_sync",
        status=outcome.status,
        row_count=outcome.row_count,
        skipped=outcome.skipped,
    )
    return outcome.status


@celery_app.task(
    name="threat_intel.sync_kev",
    queue=MAINTENANCE_QUEUE,
    soft_time_limit=MAINTENANCE_SOFT_LIMIT_SECONDS,
    time_limit=MAINTENANCE_HARD_LIMIT_SECONDS,
)
def sync_kev_task() -> str:
    """Periodic Celery task: sync CISA KEV catalog."""
    return asyncio.run(_run_sync_kev())


@celery_app.task(
    name="threat_intel.sync_epss",
    queue=MAINTENANCE_QUEUE,
    soft_time_limit=120,
    time_limit=180,
)
def sync_epss_task() -> str:
    """Periodic Celery task: sync FIRST EPSS daily CSV."""
    return asyncio.run(_run_sync_epss())
