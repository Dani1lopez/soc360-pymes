"""Celery maintenance tasks for F09 collective defense."""

from __future__ import annotations

import asyncio

from sqlalchemy import and_, select

from app.core.database import AsyncSessionLocal, set_tenant_context
from app.core.logging import get_logger
from app.core.redis import get_redis_client
from app.modules.assets.models import Asset
from app.modules.assets.ownership.models import AssetOwnershipDeclaration
from app.modules.collective_defense.service import scan_lookalikes_for_domain
from app.worker.celery_app import (
    MAINTENANCE_HARD_LIMIT_SECONDS,
    MAINTENANCE_QUEUE,
    MAINTENANCE_SOFT_LIMIT_SECONDS,
    celery_app,
)

logger = get_logger(__name__)


async def _run_lookalike_scan_all_verified() -> dict[str, int]:
    """Scan lookalike domains for all verified domain assets across tenants."""
    scanned = 0
    new_findings = 0
    redis = await get_redis_client()
    async with AsyncSessionLocal() as db:
        await set_tenant_context(db, None, is_superadmin=True)
        rows = (
            await db.execute(
                select(Asset.tenant_id, Asset.value)
                .join(AssetOwnershipDeclaration, AssetOwnershipDeclaration.asset_id == Asset.id)
                .where(
                    and_(
                        Asset.asset_type == "domain",
                        AssetOwnershipDeclaration.status == "verified",
                        # Decision D4: editing the asset invalidates the old declaration.
                        AssetOwnershipDeclaration.declared_value == Asset.value,
                    )
                )
            )
        ).all()

        for tenant_id, domain in rows:
            try:
                _, _, _, _, created = await scan_lookalikes_for_domain(
                    db,
                    tenant_id=tenant_id,
                    base_domain=domain,
                    include_ct_logs=True,
                    redis=redis,
                )
                await db.commit()
                scanned += 1
                new_findings += created
            except Exception:
                await db.rollback()
                logger.exception(
                    "collective_defense_lookalike_scan_failed",
                    domain=domain,
                )
    return {"scanned": scanned, "new_findings": new_findings}


@celery_app.task(
    name="collective_defense.scan_lookalikes",
    queue=MAINTENANCE_QUEUE,
    soft_time_limit=MAINTENANCE_SOFT_LIMIT_SECONDS,
    time_limit=MAINTENANCE_HARD_LIMIT_SECONDS,
)
def scan_lookalikes_task() -> dict[str, int]:
    """Daily Celery task to scan lookalike domains for verified tenant domains."""
    return asyncio.run(_run_lookalike_scan_all_verified())
