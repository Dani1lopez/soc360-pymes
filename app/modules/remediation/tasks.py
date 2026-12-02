"""Celery maintenance tasks for F10 remediation metrics caching."""

from __future__ import annotations

import asyncio

from app.core.database import AsyncSessionLocal
from app.modules.remediation.service import refresh_all_remediation_projections
from app.worker.celery_app import (
    MAINTENANCE_HARD_LIMIT_SECONDS,
    MAINTENANCE_SOFT_LIMIT_SECONDS,
    celery_app,
)


@celery_app.task(
    name="remediation.refresh_projections",
    soft_time_limit=MAINTENANCE_SOFT_LIMIT_SECONDS,
    time_limit=MAINTENANCE_HARD_LIMIT_SECONDS,
)
def refresh_remediation_projections_task() -> int:
    """Daily maintenance task to cache remediation_metrics projections."""
    return asyncio.run(refresh_all_remediation_projections(AsyncSessionLocal))
