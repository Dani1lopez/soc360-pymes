"""Integration tests for EPSS/KEV enrichment in vulnerabilities & dashboard APIs (F02 T5)."""

from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal
from uuid import UUID

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import set_tenant_context
from app.modules.assets.models import Asset
from app.modules.scans.models import Scan
from app.modules.threat_intel.models import EpssScore, KevEntry, ThreatIntelSync
from app.modules.vulnerabilities.models import Vulnerability
from tests.conftest import TENANT_A_ID

pytestmark = pytest.mark.integration


async def test_vulnerabilities_expose_kev_epss_and_priority_sort(
    client: AsyncClient,
    db_session: AsyncSession,
    admin_a_token: str,
    seed_data,
) -> None:
    await set_tenant_context(db_session, UUID(TENANT_A_ID), is_superadmin=False)
    asset = Asset(
        tenant_id=UUID(TENANT_A_ID),
        asset_type="domain",
        value="ti-test.example.com",
        status="active",
    )
    db_session.add(asset)
    await db_session.flush()

    scan = Scan(
        tenant_id=UUID(TENANT_A_ID),
        asset_id=asset.id,
        name="TI Scan",
        scan_type="discovery",
        status="completed",
        config={"host_discovery": True},
    )
    db_session.add(scan)
    await db_session.flush()

    # Seed global KEV + EPSS rows
    db_session.add(
        KevEntry(
            cve_id="CVE-2021-44228",
            vendor="Apache",
            product="Log4j2",
            date_added=date(2021, 12, 10),
            due_date=date(2021, 12, 24),
            known_ransomware=True,
            is_active=True,
        )
    )
    db_session.add(
        EpssScore(
            cve_id="CVE-2021-44228",
            score=Decimal("0.97565"),
            percentile=Decimal("0.99999"),
            score_date=date(2026, 11, 30),
        )
    )
    db_session.add(
        EpssScore(
            cve_id="CVE-2024-99999",
            score=Decimal("0.85000"),
            percentile=Decimal("0.98000"),
            score_date=date(2026, 11, 30),
        )
    )
    db_session.add(
        ThreatIntelSync(
            source="kev",
            last_success_at=datetime(2026, 11, 30, 12, 0, tzinfo=timezone.utc),
            row_count=1,
            data_date=date(2026, 11, 30),
        )
    )

    # 3 vulnerabilities:
    # v_none: no CVE, high CVSS 9.5
    # v_epss: EPSS 0.85, not in KEV, CVSS 7.0
    # v_kev: in KEV (lowercase cve_id to test normalization!), CVSS 6.5
    v_none = Vulnerability(
        tenant_id=UUID(TENANT_A_ID),
        scan_id=scan.id,
        title="No CVE High CVSS",
        severity="critical",
        status="open",
        cve_id=None,
        cvss_score=Decimal("9.5"),
    )
    v_epss = Vulnerability(
        tenant_id=UUID(TENANT_A_ID),
        scan_id=scan.id,
        title="High EPSS Non-KEV",
        severity="high",
        status="open",
        cve_id="CVE-2024-99999",
        cvss_score=Decimal("7.0"),
    )
    v_kev = Vulnerability(
        tenant_id=UUID(TENANT_A_ID),
        scan_id=scan.id,
        title="Active KEV",
        severity="medium",
        status="open",
        cve_id=" cve-2021-44228 ",
        cvss_score=Decimal("6.5"),
    )
    db_session.add_all([v_none, v_epss, v_kev])
    await db_session.commit()

    # Priority sort: KEV first -> EPSS second -> CVSS third
    resp_prio = await client.get(
        "/api/v1/vulnerabilities/",
        params={"scan_id": str(scan.id), "sort": "priority"},
        headers={"Authorization": f"Bearer {admin_a_token}"},
    )
    assert resp_prio.status_code == 200
    body_prio = resp_prio.json()
    assert body_prio["threat_intel_updated_at"] is not None
    items = body_prio["items"]
    assert [i["title"] for i in items] == [
        "Active KEV",
        "High EPSS Non-KEV",
        "No CVE High CVSS",
    ]
    assert items[0]["in_kev"] is True
    assert items[0]["kev_due_date"] == "2021-12-24"
    assert items[0]["epss_score"] == pytest.approx(0.97565)
    assert items[1]["in_kev"] is False
    assert items[1]["epss_score"] == pytest.approx(0.85)
    assert items[2]["in_kev"] is False
    assert items[2]["epss_score"] is None
    assert items[2]["epss_percentile"] is None
    assert items[2]["kev_due_date"] is None

    # Default sort (no sort param) preserves previous contract
    resp_default = await client.get(
        "/api/v1/vulnerabilities/",
        params={"scan_id": str(scan.id)},
        headers={"Authorization": f"Bearer {admin_a_token}"},
    )
    assert resp_default.status_code == 200
    assert len(resp_default.json()["items"]) == 3

    # Single vulnerability detail also includes KEV/EPSS
    resp_one = await client.get(
        f"/api/v1/vulnerabilities/{v_kev.id}",
        headers={"Authorization": f"Bearer {admin_a_token}"},
    )
    assert resp_one.status_code == 200
    assert resp_one.json()["in_kev"] is True
    assert resp_one.json()["epss_score"] == pytest.approx(0.97565)

    # Dashboard summary exposes actively_exploited_open count
    resp_dash = await client.get(
        "/api/v1/dashboard/summary",
        headers={"Authorization": f"Bearer {admin_a_token}"},
    )
    assert resp_dash.status_code == 200
    dash = resp_dash.json()
    assert dash["actively_exploited_open"] >= 1
    assert dash["threat_intel_updated_at"] is not None


async def test_stale_epss_not_hidden_by_recent_kev_sync(
    client: AsyncClient,
    db_session: AsyncSession,
    seed_data,
    admin_a_token: str,
) -> None:
    """KEV synced today + EPSS synced 10 days ago -> API reports the 10-day-old timestamp."""
    from datetime import timedelta

    now = datetime.now(timezone.utc)
    ten_days_ago = now - timedelta(days=10)

    await set_tenant_context(db_session, None, is_superadmin=True)
    for source, ts in (("kev", now), ("epss", ten_days_ago)):
        existing = await db_session.get(ThreatIntelSync, source)
        if existing is None:
            db_session.add(
                ThreatIntelSync(source=source, last_success_at=ts, row_count=100)
            )
        else:
            existing.last_success_at = ts
    await db_session.flush()

    headers = {"Authorization": f"Bearer {admin_a_token}"}
    vuln_resp = await client.get("/api/v1/vulnerabilities/", headers=headers)
    assert vuln_resp.status_code == 200
    reported_vuln = datetime.fromisoformat(vuln_resp.json()["threat_intel_updated_at"])
    assert abs((reported_vuln - ten_days_ago).total_seconds()) < 2

    dash_resp = await client.get("/api/v1/dashboard/summary", headers=headers)
    assert dash_resp.status_code == 200
    reported_dash = datetime.fromisoformat(dash_resp.json()["threat_intel_updated_at"])
    assert abs((reported_dash - ten_days_ago).total_seconds()) < 2


async def test_post_and_patch_vulnerability_return_kev_and_epss(
    client: AsyncClient,
    db_session: AsyncSession,
    seed_data,
    admin_a_token: str,
) -> None:
    await set_tenant_context(db_session, None, is_superadmin=True)
    db_session.add(
        KevEntry(
            cve_id="CVE-2024-55555",
            vendor="Acme",
            product="Widget",
            date_added=date(2024, 5, 1),
            due_date=date(2024, 5, 22),
            known_ransomware=True,
            is_active=True,
        )
    )
    db_session.add(
        EpssScore(
            cve_id="CVE-2024-55555",
            score=0.91234,
            percentile=0.99123,
            score_date=date(2026, 12, 1),
        )
    )
    await db_session.flush()

    await set_tenant_context(db_session, UUID(TENANT_A_ID), is_superadmin=False)
    asset = Asset(
        tenant_id=UUID(TENANT_A_ID),
        asset_type="domain",
        value="post-patch-kev.example.com",
        status="active",
    )
    db_session.add(asset)
    await db_session.flush()
    scan = Scan(
        tenant_id=UUID(TENANT_A_ID),
        asset_id=asset.id,
        name="Post Patch KEV Scan",
        scan_type="vulnerability",
        status="completed",
        config={},
    )
    db_session.add(scan)
    await db_session.flush()

    headers = {"Authorization": f"Bearer {admin_a_token}"}
    post_resp = await client.post(
        "/api/v1/vulnerabilities/",
        headers=headers,
        json={
            "tenant_id": TENANT_A_ID,
            "scan_id": str(scan.id),
            "title": "KEV Widget RCE",
            "severity": "critical",
            "cve_id": "CVE-2024-55555",
        },
    )
    assert post_resp.status_code == 201, post_resp.text
    created = post_resp.json()
    assert created["in_kev"] is True
    assert created["kev_due_date"] == "2024-05-22"
    assert created["epss_score"] == pytest.approx(0.91234)
    assert created["epss_percentile"] == pytest.approx(0.99123)

    patch_resp = await client.patch(
        f"/api/v1/vulnerabilities/{created['id']}",
        headers=headers,
        json={"status": "fixed"},
    )
    assert patch_resp.status_code == 200, patch_resp.text
    updated = patch_resp.json()
    assert updated["in_kev"] is True
    assert updated["kev_due_date"] == "2024-05-22"
    assert updated["epss_score"] == pytest.approx(0.91234)
    assert updated["epss_percentile"] == pytest.approx(0.99123)
