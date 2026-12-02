"""Best-effort, bounded publishing of evidence triggers after business commits (F04).

Business actions call these helpers only after their transaction has committed.
Messages carry references, never evidence payloads: the Celery task rebuilds the
payload from the database under the tenant's RLS context. A publish failure is
logged and reported as False; it never raises into the business action.
"""

from __future__ import annotations

import asyncio
import uuid
from typing import Any

from app.core.config import settings
from app.core.logging import get_logger

logger = get_logger(__name__)

PUBLISH_TIMEOUT_SECONDS = 3.0
_RETRY_POLICY: dict[str, Any] = {
    "max_retries": 2,
    "interval_start": 0,
    "interval_step": 0.5,
    "interval_max": 1,
}


async def _publish(task_name: str, args: list[Any]) -> bool:
    try:
        # Lazy imports keep worker modules out of the API import path and
        # register the evidence tasks with the Celery app before lookup.
        from app.modules.evidence import tasks as _evidence_tasks  # noqa: F401
        from app.worker.celery_app import MAINTENANCE_QUEUE, celery_app

        task = celery_app.tasks[task_name]
        await asyncio.wait_for(
            asyncio.to_thread(
                task.apply_async,
                args=args,
                queue=MAINTENANCE_QUEUE,
                retry=True,
                retry_policy=dict(_RETRY_POLICY),
            ),
            timeout=PUBLISH_TIMEOUT_SECONDS,
        )
        return True
    except Exception:
        logger.warning("evidence_enqueue_failed", task=task_name, exc_info=True)
        return False


async def enqueue_evidence_event(
    event_type: str,
    tenant_id: uuid.UUID | str,
    refs: dict[str, str],
) -> bool:
    """Queue ``evidence.collect`` for one committed event; never raises."""
    if not settings.EVIDENCE_ENABLED:
        return False
    return await _publish("evidence.collect", [event_type, str(tenant_id), refs])


async def enqueue_kev_sweep(cve_ids: list[str]) -> bool:
    """Queue ``evidence.kev_sweep`` for distinct CVEs; never raises."""
    if not settings.EVIDENCE_ENABLED:
        return False
    unique = list(dict.fromkeys(cve.strip() for cve in cve_ids if cve and cve.strip()))
    if not unique:
        return False
    return await _publish("evidence.kev_sweep", [unique])
