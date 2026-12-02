"""Celery task for weekly email posture checks across verified domains."""

from __future__ import annotations

import asyncio
from collections.abc import Callable

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from app.core.database import set_tenant_context
from app.core.logging import get_logger
from app.modules.assets.models import Asset
from app.modules.assets.ownership.models import AssetOwnershipDeclaration
from app.modules.email_posture.checker import (
    DnsResolver,
    DnspythonResolver,
    EmailPostureReport,
    check_domain_email_posture,
)
from app.modules.email_posture.models import EmailPostureCheck
from app.modules.evidence.dispatch import enqueue_evidence_event
from app.worker.celery_app import celery_app
from app.worker.tasks import build_task_engine

logger = get_logger(__name__)

WEEKLY_CHECK_MAX_CONCURRENCY = 5
WEEKLY_EVIDENCE_PUBLISH_BUDGET_SECONDS = 10.0


async def run_weekly_email_posture_checks(
    db: AsyncSession,
    *,
    resolver: DnsResolver | None = None,
    max_concurrency: int = WEEKLY_CHECK_MAX_CONCURRENCY,
) -> int:
    """Check all verified domain assets with bounded concurrency and persist snapshots."""
    await set_tenant_context(db, None, is_superadmin=True)
    stmt = (
        select(Asset.id, Asset.tenant_id, Asset.value)
        .join(
            AssetOwnershipDeclaration,
            AssetOwnershipDeclaration.asset_id == Asset.id,
        )
        .where(
            Asset.asset_type == "domain",
            Asset.status == "active",
            AssetOwnershipDeclaration.status == "verified",
            AssetOwnershipDeclaration.declared_value == Asset.value,
        )
        .distinct()
    )
    targets = list((await db.execute(stmt)).all())
    if not targets:
        return 0

    active_resolver = resolver or DnspythonResolver()
    semaphore = asyncio.Semaphore(max(1, max_concurrency))

    async def _check_one(domain: str) -> EmailPostureReport:
        async with semaphore:
            return await check_domain_email_posture(domain, resolver=active_resolver)

    reports = await asyncio.gather(*[_check_one(row.value) for row in targets])

    created: list[EmailPostureCheck] = []
    for target, report in zip(targets, reports, strict=True):
        row = EmailPostureCheck(
            tenant_id=target.tenant_id,
            asset_id=target.id,
            overall=report.overall,
            results=report.to_dict(),
        )
        db.add(row)
        created.append(row)
    await db.commit()
    if created:
        publish_sem = asyncio.Semaphore(max_concurrency)

        async def _publish_one(row: EmailPostureCheck) -> None:
            async with publish_sem:
                await enqueue_evidence_event(
                    "email_posture.checked", row.tenant_id, {"check_id": str(row.id)}
                )

        try:
            await asyncio.wait_for(
                asyncio.gather(*(_publish_one(row) for row in created)),
                timeout=WEEKLY_EVIDENCE_PUBLISH_BUDGET_SECONDS,
            )
        except TimeoutError:
            logger.warning(
                "email_posture_evidence_batch_timeout",
                count=len(created),
                budget_seconds=WEEKLY_EVIDENCE_PUBLISH_BUDGET_SECONDS,
            )
    return len(targets)


async def _run_weekly_task(
    *,
    engine_factory: Callable[[], AsyncEngine] = build_task_engine,
) -> int:
    engine = engine_factory()
    try:
        maker = async_sessionmaker(engine, expire_on_commit=False)
        async with maker() as session:
            return await run_weekly_email_posture_checks(session)
    finally:
        await engine.dispose()


@celery_app.task(
    name="email_posture.check_all_verified",
    ignore_result=True,
    soft_time_limit=300,
    time_limit=360,
)
def check_all_verified_domains() -> int:
    """Weekly maintenance task to refresh email posture for verified domains."""
    checked = asyncio.run(_run_weekly_task())
    logger.info("weekly_email_posture_checks_completed", checked_domains=checked)
    return checked
