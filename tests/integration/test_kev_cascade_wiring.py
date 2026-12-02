"""End-to-end wiring tests for F08 KEV cascade notifications (#77).

Verifies that:
1. `app.modules.notifications.consumer` is included in Celery and
   `notifications.process_kev_cascade_batch` is routed to `maintenance`.
2. `_run_sync_kev` with a mocked KEV feed enqueues the cascade batch task,
   and running the batch creates real `notifications` rows for both the
   affected supplier and its `kev_exposure` customer, then marks `notified_at`.
"""

from __future__ import annotations

from contextlib import asynccontextmanager
from unittest.mock import AsyncMock, patch
from uuid import UUID, uuid4

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import set_tenant_context
from app.modules.notifications.models import Notification
from app.modules.sharing.models import ShareGrant, TenantRelationship
from app.modules.threat_intel import tasks as ti_tasks
from app.modules.threat_intel.models import KevEntry
from app.modules.threat_intel.service import SyncOutcome
from app.modules.vulnerabilities.models import Vulnerability
from app.worker.celery_app import MAINTENANCE_QUEUE, celery_app
from tests.conftest import TENANT_A_ID, TENANT_B_ID
from tests.helpers.seed import seed_asset, seed_scan

pytestmark = pytest.mark.integration

TENANT_A = UUID(TENANT_A_ID)
TENANT_B = UUID(TENANT_B_ID)


def test_kev_cascade_task_registered_in_celery() -> None:
    assert "app.modules.notifications.consumer" in celery_app.conf.include
    assert celery_app.conf.task_routes["notifications.process_kev_cascade_batch"] == {
        "queue": MAINTENANCE_QUEUE
    }


async def test_sync_kev_to_notification_end_to_end(
    db_session: AsyncSession,
    seed_data,
) -> None:
    cve_id = f"CVE-2025-{uuid4().int % 90000 + 10000}"

    # 1. Seed Supplier A open vulnerability with cve_id and active grant to Customer B.
    await set_tenant_context(db_session, None, is_superadmin=True)
    asset_id = await seed_asset(db_session, "kev-wiring.example", asset_type="domain")
    scan = await seed_scan(
        db_session,
        asset_id=asset_id,
        name=f"kev-scan-{uuid4().hex[:8]}",
        scan_type="vulnerability",
        status="completed",
    )
    db_session.add(
        Vulnerability(
            tenant_id=TENANT_A,
            scan_id=scan.id,
            title="KEV target",
            severity="critical",
            status="open",
            cve_id=cve_id,
        )
    )
    rel = TenantRelationship(
        supplier_tenant_id=TENANT_A,
        customer_tenant_id=TENANT_B,
        status="active",
    )
    db_session.add(rel)
    await db_session.flush()
    db_session.add(
        ShareGrant(
            relationship_id=rel.id,
            scopes=["kev_exposure"],
        )
    )
    # Simulate sync_kev inserting a new KevEntry (notified_at=None).
    db_session.add(
        KevEntry(
            cve_id=cve_id,
            vendor="Acme",
            product="Widget",
            date_added=scan.created_at.date(),
            is_active=True,
        )
    )
    await db_session.flush()

    @asynccontextmanager
    async def _session_cm(tenant_id: UUID | None = None, is_superadmin: bool = False):
        async with AsyncSession(
            bind=db_session.bind,
            expire_on_commit=False,
            join_transaction_mode="create_savepoint",
        ) as sess:
            async with sess.begin():
                await set_tenant_context(sess, tenant_id, is_superadmin=is_superadmin)
                yield sess

    @asynccontextmanager
    async def _plain_session_cm():
        async with AsyncSession(
            bind=db_session.bind,
            expire_on_commit=False,
            join_transaction_mode="create_savepoint",
        ) as sess:
            yield sess

    # 2. Run _run_sync_kev with mocked sync_kev returning our new CVE, capturing enqueue.
    enqueued: list[list[str] | None] = []

    async def _fake_enqueue(cve_ids: list[str] | None = None) -> bool:
        enqueued.append(cve_ids)
        return True

    with (
        patch.object(ti_tasks, "AsyncSessionLocal", _plain_session_cm),
        patch.object(
            ti_tasks,
            "sync_kev",
            new=AsyncMock(
                return_value=SyncOutcome(
                    source="kev",
                    status="updated",
                    row_count=1,
                    skipped=0,
                    added_cves=(cve_id,),
                )
            ),
        ),
        patch.object(ti_tasks, "enqueue_kev_sweep", new=AsyncMock(return_value=True)),
        patch.object(ti_tasks, "enqueue_kev_cascade_batch", new=_fake_enqueue),
    ):
        status = await ti_tasks._run_sync_kev()

    assert status == "updated"
    assert len(enqueued) == 1
    assert enqueued[0] is not None and cve_id in enqueued[0]

    # 3. Execute the batch handler (same coroutine as the Celery task) and verify DB notifications.
    from app.modules.notifications.consumer import run_kev_cascade_batch

    created = await run_kev_cascade_batch(session_factory=_session_cm)
    assert created == 2

    await set_tenant_context(db_session, None, is_superadmin=True)
    supplier_notifs = (
        await db_session.execute(
            select(Notification).where(
                Notification.tenant_id == TENANT_A,
                Notification.kind == "kev_exposure",
            )
        )
    ).scalars().all()
    customer_notifs = (
        await db_session.execute(
            select(Notification).where(
                Notification.tenant_id == TENANT_B,
                Notification.kind == "kev_exposure",
            )
        )
    ).scalars().all()
    assert any(cve_id in n.title for n in supplier_notifs)
    assert any(cve_id in n.body for n in customer_notifs)

    # 4. KevEntry.notified_at is now set, so a second run processes 0 pending CVEs.
    kev_row = (
        await db_session.execute(select(KevEntry).where(KevEntry.cve_id == cve_id))
    ).scalar_one()
    assert kev_row.notified_at is not None
    assert await run_kev_cascade_batch(session_factory=_session_cm) == 0
