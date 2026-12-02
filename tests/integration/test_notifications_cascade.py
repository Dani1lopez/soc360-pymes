"""RED-first integration tests for F08a notifications and KEV cascade."""

from __future__ import annotations

import uuid
from contextlib import asynccontextmanager
from datetime import UTC, date, datetime, timedelta

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import set_tenant_context
from app.core.security import hash_password
from app.event_schemas import KevEntryAddedEvent, VulnerabilityCreatedEvent
from app.modules.assets.models import Asset
from app.modules.notifications.consumer import (
    handle_kev_entry_added,
    handle_vulnerability_created,
)
from app.modules.notifications.models import Notification
from app.modules.scans.models import Scan
from app.modules.sharing.models import ShareGrant, TenantRelationship
from app.modules.tenants.models import Tenant
from app.modules.threat_intel.models import KevEntry
from app.modules.users.models import User
from app.modules.vulnerabilities.models import Vulnerability
from tests.conftest import TENANT_A_ID, TENANT_B_ID

pytestmark = pytest.mark.integration

TENANT_C_ID = uuid.UUID("33333333-3333-3333-3333-333333333333")
ADMIN_C_ID = uuid.UUID("33333333-3333-3333-3333-333333333334")
TENANT_D_ID = uuid.UUID("44444444-4444-4444-4444-444444444444")
ADMIN_D_ID = uuid.UUID("44444444-4444-4444-4444-444444444445")


async def _seed_extra_tenant(
    db_session: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    user_id: uuid.UUID,
    name: str,
    slug: str,
    email: str,
) -> None:
    await set_tenant_context(db_session, None, is_superadmin=True)
    tenant = Tenant(
        id=tenant_id,
        name=name,
        slug=slug,
        plan="free",
        is_active=True,
        max_assets=10,
    )
    db_session.add(tenant)
    await db_session.flush()
    user = User(
        id=user_id,
        tenant_id=tenant_id,
        email=email,
        hashed_password=hash_password("Extra_Pass123!"),
        full_name=name,
        role="admin",
        is_active=True,
        is_superadmin=False,
    )
    db_session.add(user)
    await db_session.commit()


async def _seed_supplier_vuln(
    db_session: AsyncSession,
    *,
    supplier_tenant_id: uuid.UUID,
    cve_id: str,
    status: str = "open",
    asset_value: str = "10.20.30.40",
) -> Vulnerability:
    await set_tenant_context(db_session, supplier_tenant_id, is_superadmin=False)
    asset = Asset(
        tenant_id=supplier_tenant_id,
        asset_type="ip",
        value=asset_value,
        status="active",
    )
    db_session.add(asset)
    await db_session.flush()

    scan = Scan(
        tenant_id=supplier_tenant_id,
        asset_id=asset.id,
        name="Kev Cascade Test Scan",
        scan_type="vulnerability",
        status="completed",
    )
    db_session.add(scan)
    await db_session.flush()

    vuln = Vulnerability(
        tenant_id=supplier_tenant_id,
        scan_id=scan.id,
        title=f"Exploited vuln {cve_id}",
        severity="critical",
        status=status,
        cve_id=cve_id,
    )
    db_session.add(vuln)
    await db_session.commit()
    return vuln


async def _create_relationship_and_grant(
    db_session: AsyncSession,
    *,
    supplier_tenant_id: uuid.UUID,
    customer_tenant_id: uuid.UUID,
    created_by_user_id: uuid.UUID,
    scopes: list[str],
    revoked_at: datetime | None = None,
) -> ShareGrant:
    await set_tenant_context(db_session, supplier_tenant_id, is_superadmin=False)
    rel = TenantRelationship(
        supplier_tenant_id=supplier_tenant_id,
        customer_tenant_id=customer_tenant_id,
        status="active",
        activated_at=datetime.now(UTC),
    )
    db_session.add(rel)
    await db_session.flush()

    grant = ShareGrant(
        relationship_id=rel.id,
        scopes=scopes,
        created_by_user_id=created_by_user_id,
        revoked_at=revoked_at,
    )
    db_session.add(grant)
    await db_session.commit()
    return grant


def _make_session_factory(db_session: AsyncSession):
    @asynccontextmanager
    async def _factory(tenant_id: uuid.UUID | None, is_superadmin: bool = False):
        await set_tenant_context(db_session, tenant_id, is_superadmin=is_superadmin)
        yield db_session

    return _factory


async def _seed_kev_entry(db_session: AsyncSession, cve_id: str) -> None:
    await set_tenant_context(db_session, None, is_superadmin=True)
    entry = KevEntry(
        cve_id=cve_id,
        vendor="Acme",
        product="Gateway",
        date_added=date(2026, 12, 1),
        is_active=True,
    )
    db_session.add(entry)
    await db_session.commit()


async def test_t1_kev_cascade_idempotency_and_out_of_order(
    db_session: AsyncSession,
    seed_data: dict,
) -> None:
    cve_open = "CVE-2026-90001"
    cve_fixed = "CVE-2026-90002"
    admin_a = seed_data["admin_a"]

    await _seed_supplier_vuln(
        db_session, supplier_tenant_id=TENANT_A_ID, cve_id=cve_open, status="open"
    )
    fixed_vuln = await _seed_supplier_vuln(
        db_session,
        supplier_tenant_id=TENANT_A_ID,
        cve_id=cve_fixed,
        status="fixed",
        asset_value="10.20.30.41",
    )
    await _create_relationship_and_grant(
        db_session,
        supplier_tenant_id=TENANT_A_ID,
        customer_tenant_id=TENANT_B_ID,
        created_by_user_id=admin_a.id,
        scopes=["kev_exposure"],
    )

    event_open = KevEntryAddedEvent(
        event_id=uuid.uuid4(),
        cve_id=cve_open,
        vendor="Acme",
        product="Gateway",
        date_added=date(2026, 12, 2),
    )
    sf = _make_session_factory(db_session)
    # Same event delivered twice -> only 1 notification per tenant
    await handle_kev_entry_added(event_open, today=date(2026, 12, 2), session_factory=sf)
    await handle_kev_entry_added(event_open, today=date(2026, 12, 2), session_factory=sf)

    await set_tenant_context(db_session, TENANT_B_ID, is_superadmin=False)
    b_notifs = (await db_session.execute(select(Notification))).scalars().all()
    assert len(b_notifs) == 1

    await set_tenant_context(db_session, TENANT_A_ID, is_superadmin=False)
    a_notifs = (await db_session.execute(select(Notification))).scalars().all()
    assert len(a_notifs) == 1

    # Out-of-order: fixed before KEV arrives -> no alert
    event_fixed = KevEntryAddedEvent(
        event_id=uuid.uuid4(),
        cve_id=cve_fixed,
        vendor="Acme",
        product="Gateway",
        date_added=date(2026, 12, 2),
    )
    created_count = await handle_kev_entry_added(
        event_fixed, today=date(2026, 12, 3), session_factory=sf
    )
    assert created_count == 0

    # Out-of-order vulnerability.created when already fixed in DB -> no alert
    await _seed_kev_entry(db_session, cve_fixed)
    vuln_event = VulnerabilityCreatedEvent(
        event_id=uuid.uuid4(),
        tenant_id=TENANT_A_ID,
        vulnerability_id=fixed_vuln.id,
        scan_id=fixed_vuln.scan_id,
        title=fixed_vuln.title,
        severity="critical",
        status="open",
        cve_id=cve_fixed,
        cvss_score=9.8,
        created_at=datetime.now(UTC),
    )
    created_from_vuln = await handle_vulnerability_created(
        vuln_event, today=date(2026, 12, 4), session_factory=sf
    )
    assert created_from_vuln == 0


async def test_daily_kev_dedup_groups_multiple_cves_same_day(
    db_session: AsyncSession,
    seed_data: dict,
) -> None:
    """Two distinct KEV CVEs on the same day update the single daily notification (#78)."""
    admin_a = seed_data["admin_a"]
    cve_1 = "CVE-2026-88101"
    cve_2 = "CVE-2026-88102"
    await _seed_supplier_vuln(
        db_session, supplier_tenant_id=TENANT_A_ID, cve_id=cve_1, status="open"
    )
    await _seed_supplier_vuln(
        db_session,
        supplier_tenant_id=TENANT_A_ID,
        cve_id=cve_2,
        status="open",
        asset_value="10.20.30.99",
    )
    await _create_relationship_and_grant(
        db_session,
        supplier_tenant_id=TENANT_A_ID,
        customer_tenant_id=TENANT_B_ID,
        created_by_user_id=admin_a.id,
        scopes=["kev_exposure"],
    )
    sf = _make_session_factory(db_session)
    day = date(2026, 12, 5)
    for cve in (cve_1, cve_2):
        await handle_kev_entry_added(
            KevEntryAddedEvent(
                event_id=uuid.uuid4(),
                cve_id=cve,
                vendor="Acme",
                product="Gateway",
                date_added=day,
            ),
            today=day,
            session_factory=sf,
        )

    for tid in (TENANT_A_ID, TENANT_B_ID):
        await set_tenant_context(db_session, tid, is_superadmin=False)
        rows = (await db_session.execute(select(Notification))).scalars().all()
        assert len(rows) == 1
        assert "2 vulnerabilidades" in rows[0].body
        assert cve_1 in rows[0].body
        assert cve_2 in rows[0].body


async def test_t2_kev_cascade_scope_revocation_and_3_customers_no_internal_data(
    client: AsyncClient,
    db_session: AsyncSession,
    seed_data: dict,
    admin_a_headers: dict[str, str],
    admin_b_headers: dict[str, str],
) -> None:
    cve_id = "CVE-2026-90003"
    admin_a = seed_data["admin_a"]

    await _seed_extra_tenant(
        db_session,
        tenant_id=TENANT_C_ID,
        user_id=ADMIN_C_ID,
        name="Cliente C",
        slug="cliente-c-f08",
        email="admin-c@f08.test",
    )
    await _seed_extra_tenant(
        db_session,
        tenant_id=TENANT_D_ID,
        user_id=ADMIN_D_ID,
        name="Cliente D",
        slug="cliente-d-f08",
        email="admin-d@f08.test",
    )

    await _seed_supplier_vuln(
        db_session,
        supplier_tenant_id=TENANT_A_ID,
        cve_id=cve_id,
        status="open",
        asset_value="192.168.99.77",
    )

    # B has kev_exposure; C has kev_exposure; D has only email_posture (no kev_exposure)
    await _create_relationship_and_grant(
        db_session,
        supplier_tenant_id=TENANT_A_ID,
        customer_tenant_id=TENANT_B_ID,
        created_by_user_id=admin_a.id,
        scopes=["kev_exposure"],
    )
    await _create_relationship_and_grant(
        db_session,
        supplier_tenant_id=TENANT_A_ID,
        customer_tenant_id=TENANT_C_ID,
        created_by_user_id=admin_a.id,
        scopes=["kev_exposure"],
    )
    await _create_relationship_and_grant(
        db_session,
        supplier_tenant_id=TENANT_A_ID,
        customer_tenant_id=TENANT_D_ID,
        created_by_user_id=admin_a.id,
        scopes=["email_posture"],
    )

    sf = _make_session_factory(db_session)
    event = KevEntryAddedEvent(
        event_id=uuid.uuid4(),
        cve_id=cve_id,
        vendor="Acme",
        product="Gateway",
        date_added=date(2026, 12, 2),
    )
    await handle_kev_entry_added(event, today=date(2026, 12, 2), session_factory=sf)

    # D (no kev_exposure) receives nothing
    await set_tenant_context(db_session, TENANT_D_ID, is_superadmin=False)
    d_notifs = (await db_session.execute(select(Notification))).scalars().all()
    assert len(d_notifs) == 0

    # B and C receive 1 notification each without internal IP/host
    for tid in (TENANT_B_ID, TENANT_C_ID):
        await set_tenant_context(db_session, tid, is_superadmin=False)
        notifs = (await db_session.execute(select(Notification))).scalars().all()
        assert len(notifs) == 1
        assert cve_id in notifs[0].body
        assert "192.168.99.77" not in notifs[0].body
        assert "Internal Host" not in notifs[0].body

    # Revoked grant receives nothing on a new day
    await set_tenant_context(db_session, TENANT_A_ID, is_superadmin=False)
    b_grant = (
        await db_session.execute(
            select(ShareGrant)
            .join(TenantRelationship, TenantRelationship.id == ShareGrant.relationship_id)
            .where(TenantRelationship.customer_tenant_id == TENANT_B_ID)
        )
    ).scalar_one()
    b_grant.revoked_at = datetime.now(UTC) - timedelta(seconds=1)
    await db_session.commit()

    await handle_kev_entry_added(event, today=date(2026, 12, 3), session_factory=sf)
    await set_tenant_context(db_session, TENANT_B_ID, is_superadmin=False)
    b_notifs_after = (await db_session.execute(select(Notification))).scalars().all()
    assert len(b_notifs_after) == 1  # still 1, not 2

    # API isolation & read flow: B lists its notification, A cannot mark B's as read
    resp_b = await client.get("/api/v1/notifications", headers=admin_b_headers)
    assert resp_b.status_code == 200
    payload_b = resp_b.json()
    assert payload_b["total"] == 1
    assert payload_b["unread_count"] == 1
    b_notif_id = payload_b["items"][0]["id"]

    resp_a_cross = await client.post(
        f"/api/v1/notifications/{b_notif_id}/read",
        headers=admin_a_headers,
    )
    assert resp_a_cross.status_code == 404

    resp_b_read = await client.post(
        f"/api/v1/notifications/{b_notif_id}/read",
        headers=admin_b_headers,
    )
    assert resp_b_read.status_code == 200
    assert resp_b_read.json()["read_at"] is not None

    resp_unread = await client.get(
        "/api/v1/notifications/unread-count", headers=admin_b_headers
    )
    assert resp_unread.status_code == 200
    assert resp_unread.json()["unread_count"] == 0
