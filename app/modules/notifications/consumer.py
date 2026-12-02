"""Idempotent event consumers and batch tasks for F08 KEV cascade alerts."""

from __future__ import annotations

import asyncio
import uuid
from collections.abc import Callable
from contextlib import AbstractAsyncContextManager
from datetime import UTC, date, datetime

from sqlalchemy import and_, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_session_with_tenant
from app.core.logging import get_logger
from app.event_schemas import KevEntryAddedEvent, VulnerabilityCreatedEvent
from app.modules.notifications.service import create_notification_idempotent
from app.modules.sharing.models import ShareGrant, TenantRelationship
from app.modules.tenants.models import Tenant
from app.modules.threat_intel.models import KevEntry
from app.modules.vulnerabilities.models import Vulnerability
from app.worker.celery_app import (
    MAINTENANCE_HARD_LIMIT_SECONDS,
    MAINTENANCE_QUEUE,
    MAINTENANCE_SOFT_LIMIT_SECONDS,
    celery_app,
)

logger = get_logger(__name__)


SessionFactory = Callable[
    [uuid.UUID | None, bool], AbstractAsyncContextManager[AsyncSession]
]


async def _find_kev_exposure_targets(
    cve_id: str,
    *,
    only_supplier_id: uuid.UUID | None = None,
    session_factory: SessionFactory = get_session_with_tenant,
) -> list[tuple[uuid.UUID, str, list[uuid.UUID]]]:
    """Discover affected suppliers and their active kev_exposure customer IDs."""
    now = datetime.now(UTC)
    async with session_factory(None, True) as db:
        supplier_stmt = (
            select(Tenant.id, Tenant.name)
            .join(Vulnerability, Vulnerability.tenant_id == Tenant.id)
            .where(
                and_(
                    Vulnerability.cve_id == cve_id,
                    Vulnerability.status == "open",
                    Tenant.is_active.is_(True),
                )
            )
            .distinct()
        )
        if only_supplier_id is not None:
            supplier_stmt = supplier_stmt.where(Tenant.id == only_supplier_id)
        suppliers = (await db.execute(supplier_stmt)).all()
        if not suppliers:
            return []

        results: list[tuple[uuid.UUID, str, list[uuid.UUID]]] = []
        for supplier_id, supplier_name in suppliers:
            cust_stmt = (
                select(TenantRelationship.customer_tenant_id)
                .join(
                    ShareGrant,
                    ShareGrant.relationship_id == TenantRelationship.id,
                )
                .join(
                    Tenant,
                    Tenant.id == TenantRelationship.customer_tenant_id,
                )
                .where(
                    and_(
                        TenantRelationship.supplier_tenant_id == supplier_id,
                        TenantRelationship.status == "active",
                        Tenant.is_active.is_(True),
                        ShareGrant.revoked_at.is_(None),
                        or_(
                            ShareGrant.expires_at.is_(None),
                            ShareGrant.expires_at > now,
                        ),
                        ShareGrant.scopes.contains(["kev_exposure"]),
                    )
                )
                .distinct()
            )
            customer_ids = list((await db.execute(cust_stmt)).scalars().all())
            results.append((supplier_id, supplier_name, customer_ids))
        return results


async def _dispatch_kev_notifications(
    cve_id: str,
    targets: list[tuple[uuid.UUID, str, list[uuid.UUID]]],
    target_date: date,
    *,
    session_factory: SessionFactory = get_session_with_tenant,
) -> int:
    """Write notifications in each tenant's own RLS context (never superadmin)."""
    date_iso = target_date.isoformat()
    created = 0
    for supplier_id, supplier_name, customer_ids in targets:
        async with session_factory(supplier_id, False) as db:
            nid = await create_notification_idempotent(
                db,
                tenant_id=supplier_id,
                kind="kev_exposure",
                title=f"Vulnerabilidad explotada activamente ({cve_id})",
                body=(
                    f"Se ha detectado 1 vulnerabilidad explotada activamente ({cve_id}) "
                    "sin corregir en tus activos."
                ),
                link="/app/vulnerabilities",
                dedup_key=f"kev_exposure:self:{date_iso}",
            )
            if nid is not None:
                created += 1

        for customer_id in customer_ids:
            async with session_factory(customer_id, False) as db:
                nid = await create_notification_idempotent(
                    db,
                    tenant_id=customer_id,
                    kind="kev_exposure",
                    title=f"Aviso de exposición KEV en {supplier_name}",
                    body=(
                        f"{supplier_name}: 1 vulnerabilidad explotada activamente "
                        f"({cve_id}) sin corregir."
                    ),
                    link=f"/app/proveedores/{supplier_id}",
                    dedup_key=f"kev_exposure:{supplier_id}:{date_iso}",
                )
                if nid is not None:
                    created += 1
    return created


async def handle_kev_entry_added(
    event: KevEntryAddedEvent,
    *,
    today: date | None = None,
    session_factory: SessionFactory = get_session_with_tenant,
) -> int:
    """Handle kev.entry_added: notify affected suppliers and kev_exposure customers."""
    target_date = today or datetime.now(UTC).date()
    targets = await _find_kev_exposure_targets(
        event.cve_id, session_factory=session_factory
    )
    if not targets:
        return 0
    return await _dispatch_kev_notifications(
        event.cve_id, targets, target_date, session_factory=session_factory
    )


async def handle_vulnerability_created(
    event: VulnerabilityCreatedEvent,
    *,
    today: date | None = None,
    session_factory: SessionFactory = get_session_with_tenant,
) -> int:
    """Handle vulnerability.created: notify if CVE is in active KEV and still open."""
    if not event.cve_id or event.status != "open":
        return 0

    async with session_factory(event.tenant_id, False) as db:
        is_in_kev = (
            await db.execute(
                select(KevEntry.cve_id).where(
                    and_(
                        KevEntry.cve_id == event.cve_id,
                        KevEntry.is_active.is_(True),
                    )
                )
            )
        ).scalar_one_or_none()
        if is_in_kev is None:
            return 0

        still_open = (
            await db.execute(
                select(Vulnerability.id).where(
                    and_(
                        Vulnerability.id == event.vulnerability_id,
                        Vulnerability.tenant_id == event.tenant_id,
                        Vulnerability.status == "open",
                    )
                )
            )
        ).scalar_one_or_none()
        if still_open is None:
            return 0

    target_date = today or datetime.now(UTC).date()
    targets = await _find_kev_exposure_targets(
        event.cve_id,
        only_supplier_id=event.tenant_id,
        session_factory=session_factory,
    )
    if not targets:
        return 0
    return await _dispatch_kev_notifications(
        event.cve_id, targets, target_date, session_factory=session_factory
    )


async def run_kev_cascade_batch(
    cve_ids: list[str] | None = None,
    *,
    session_factory: SessionFactory = get_session_with_tenant,
) -> int:
    """Process pending KEV CVEs (derived from DB when cve_ids is None) and mark notified_at."""
    if cve_ids is None:
        async with session_factory(None, True) as db:
            rows = await db.execute(
                select(KevEntry.cve_id).where(
                    and_(
                        KevEntry.is_active.is_(True),
                        KevEntry.notified_at.is_(None),
                    )
                )
            )
            pending = list(rows.scalars().all())
    else:
        pending = list(dict.fromkeys(c.strip() for c in cve_ids if c and c.strip()))

    total = 0
    for cve_id in pending:
        total += await handle_kev_entry_added(
            KevEntryAddedEvent(
                event_id=uuid.uuid4(),
                tenant_id=None,
                timestamp=datetime.now(UTC),
                cve_id=cve_id,
            ),
            session_factory=session_factory,
        )
        async with session_factory(None, True) as db:
            await db.execute(
                update(KevEntry)
                .where(KevEntry.cve_id == cve_id)
                .values(notified_at=datetime.now(UTC))
            )
    return total


async def enqueue_kev_cascade_batch(cve_ids: list[str] | None = None) -> bool:
    """Queue ``notifications.process_kev_cascade_batch`` on maintenance queue; never raises."""
    try:
        task = celery_app.tasks["notifications.process_kev_cascade_batch"]
        await asyncio.wait_for(
            asyncio.to_thread(
                task.apply_async,
                args=[cve_ids],
                queue=MAINTENANCE_QUEUE,
                retry=True,
                retry_policy={"max_retries": 2, "interval_start": 0, "interval_step": 0.5, "interval_max": 1},
            ),
            timeout=3.0,
        )
        return True
    except Exception:
        logger.warning("notifications_kev_cascade_enqueue_failed", exc_info=True)
        return False


@celery_app.task(
    name="notifications.process_kev_cascade_batch",
    queue=MAINTENANCE_QUEUE,
    soft_time_limit=MAINTENANCE_SOFT_LIMIT_SECONDS,
    time_limit=MAINTENANCE_HARD_LIMIT_SECONDS,
)
def process_kev_cascade_batch_task(cve_ids: list[str] | None = None) -> int:
    """Process a batch of newly added KEV CVEs in the maintenance queue."""
    created = asyncio.run(run_kev_cascade_batch(cve_ids))
    logger.info(
        "notifications_kev_batch_done",
        cves=len(cve_ids) if cve_ids is not None else "pending",
        created=created,
    )
    return created
