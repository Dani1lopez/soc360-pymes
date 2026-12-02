"""Integration tests for F10 remediation agreements, permissions, RLS, projection, and disputes."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import set_tenant_context
from app.modules.audit.models import AuditEvent
from app.modules.remediation.models import RemediationAgreement
from app.modules.remediation.service import refresh_all_remediation_projections
from app.modules.threat_intel.models import KevEntry
from app.modules.vulnerabilities.models import Vulnerability
from tests.conftest import TENANT_A_ID, TENANT_B_ID
from tests.helpers.seed import seed_asset, seed_scan

pytestmark = pytest.mark.integration

TENANT_A = UUID(TENANT_A_ID)
TENANT_B = UUID(TENANT_B_ID)


async def _establish_relationship(
    client: AsyncClient,
    supplier_headers: dict[str, str],
    customer_headers: dict[str, str],
) -> str:
    inv_resp = await client.post(
        "/api/v1/sharing/invitations",
        headers=supplier_headers,
        json={"direction": "as_supplier"},
    )
    assert inv_resp.status_code == 201, inv_resp.text
    token = inv_resp.json()["token"]

    acc_resp = await client.post(
        "/api/v1/sharing/invitations/accept",
        headers=customer_headers,
        json={"token": token},
    )
    assert acc_resp.status_code == 200, acc_resp.text
    return str(acc_resp.json()["id"])


def _session_factory(db_session: AsyncSession):
    def make() -> AsyncSession:
        return AsyncSession(
            bind=db_session.bind,
            expire_on_commit=False,
            join_transaction_mode="create_savepoint",
        )

    return make


async def test_agreement_permissions_and_bilateral_acceptance(
    client: AsyncClient,
    db_session: AsyncSession,
    admin_a_headers: dict[str, str],
    admin_b_headers: dict[str, str],
    viewer_a_headers: dict[str, str],
    analyst_a_headers: dict[str, str],
    seed_data,
) -> None:
    rel_id = await _establish_relationship(client, admin_a_headers, admin_b_headers)
    eff = (datetime.now(UTC) - timedelta(days=5)).isoformat()
    payload = {
        "rules": [
            {"match": "kev", "days": 15},
            {"match": "severity:critical", "days": 30},
        ],
        "effective_from": eff,
    }

    # Non-admin (viewer and analyst) cannot propose
    r_viewer = await client.post(
        f"/api/v1/remediation/relationships/{rel_id}/agreements",
        headers=viewer_a_headers,
        json=payload,
    )
    assert r_viewer.status_code == 403
    r_analyst = await client.post(
        f"/api/v1/remediation/relationships/{rel_id}/agreements",
        headers=analyst_a_headers,
        json=payload,
    )
    assert r_analyst.status_code == 403

    # Customer admin proposes
    r_prop = await client.post(
        f"/api/v1/remediation/relationships/{rel_id}/agreements",
        headers=admin_b_headers,
        json=payload,
    )
    assert r_prop.status_code == 201, r_prop.text
    ag_id = r_prop.json()["id"]
    assert r_prop.json()["status"] == "proposed"

    # Proposing party cannot accept its own agreement
    r_self = await client.post(
        f"/api/v1/remediation/agreements/{ag_id}/accept",
        headers=admin_b_headers,
    )
    assert r_self.status_code == 409

    # Non-admin on supplier side cannot accept
    r_sup_viewer = await client.post(
        f"/api/v1/remediation/agreements/{ag_id}/accept",
        headers=viewer_a_headers,
    )
    assert r_sup_viewer.status_code == 403

    # Supplier admin accepts
    r_acc = await client.post(
        f"/api/v1/remediation/agreements/{ag_id}/accept",
        headers=admin_a_headers,
    )
    assert r_acc.status_code == 200, r_acc.text
    assert r_acc.json()["status"] == "active"

    # Dual-tenant audit recorded
    await set_tenant_context(db_session, TENANT_A, is_superadmin=False)
    audits_a = (
        await db_session.execute(
            select(AuditEvent).where(
                AuditEvent.tenant_id == TENANT_A,
                AuditEvent.action == "remediation_agreement.accepted",
            )
        )
    ).scalars().all()
    assert len(audits_a) >= 1


async def test_remediation_metrics_projection_exclusions_disputes_and_revocation(
    client: AsyncClient,
    db_session: AsyncSession,
    admin_a_headers: dict[str, str],
    admin_b_headers: dict[str, str],
    seed_data,
) -> None:
    rel_id = await _establish_relationship(client, admin_a_headers, admin_b_headers)
    now = datetime.now(UTC)

    # Seed supplier (Tenant A) scan + KEV + vulnerabilities
    asset_id = await seed_asset(
        db_session, "api.supplier.test", TENANT_A_ID, asset_type="domain"
    )
    scan = await seed_scan(
        db_session,
        asset_id=asset_id,
        name="Remediation Test Scan",
        tenant_id=TENANT_A_ID,
        status="completed",
    )
    await set_tenant_context(db_session, TENANT_A, is_superadmin=False)

    kev_cve = f"CVE-2026-{uuid4().int % 9000 + 1000}"
    db_session.add(
        KevEntry(
            cve_id=kev_cve,
            vendor="TestVendor",
            product="TestProduct",
            date_added=now.date(),
            due_date=(now + timedelta(days=14)).date(),
            is_active=True,
        )
    )
    v_fixed = Vulnerability(
        id=uuid4(),
        tenant_id=TENANT_A,
        scan_id=scan.id,
        title="KEV Vuln Fixed",
        severity="critical",
        status="fixed",
        cve_id=kev_cve,
        created_at=now - timedelta(days=10),
        closed_at=now - timedelta(days=2),
    )
    v_excl = Vulnerability(
        id=uuid4(),
        tenant_id=TENANT_A,
        scan_id=scan.id,
        title="Accepted Risk Vuln",
        severity="critical",
        status="accepted_risk",
        cve_id="CVE-2026-9999",
        created_at=now - timedelta(days=20),
    )
    v_open_overdue = Vulnerability(
        id=uuid4(),
        tenant_id=TENANT_A,
        scan_id=scan.id,
        title="Open Overdue Vuln",
        severity="critical",
        status="open",
        created_at=now - timedelta(days=40),
    )
    db_session.add_all([v_fixed, v_excl, v_open_overdue])
    await db_session.commit()

    # Propose (B) and accept (A) agreement
    r_prop = await client.post(
        f"/api/v1/remediation/relationships/{rel_id}/agreements",
        headers=admin_b_headers,
        json={
            "rules": [
                {"match": "kev", "days": 15},
                {"match": "severity:critical", "days": 30},
            ],
            "effective_from": (now - timedelta(days=60)).isoformat(),
        },
    )
    assert r_prop.status_code == 201
    ag_id = r_prop.json()["id"]

    r_acc = await client.post(
        f"/api/v1/remediation/agreements/{ag_id}/accept",
        headers=admin_a_headers,
    )
    assert r_acc.status_code == 200

    # Supplier adds justification for accepted_risk vulnerability
    r_excl = await client.put(
        f"/api/v1/remediation/vulnerabilities/{v_excl.id}/exclusion",
        headers=admin_a_headers,
        json={"reason": "Compensating WAF rule deployed"},
    )
    assert r_excl.status_code == 200, r_excl.text
    excl_id = r_excl.json()["id"]

    # Without ShareGrant for remediation_metrics, customer gets 403
    r_no_grant = await client.get(
        f"/api/v1/remediation/relationships/{rel_id}/metrics",
        headers=admin_b_headers,
    )
    assert r_no_grant.status_code == 403

    # Supplier grants remediation_metrics scope
    r_grant = await client.post(
        f"/api/v1/sharing/relationships/{rel_id}/grants",
        headers=admin_a_headers,
        json={"scopes": ["remediation_metrics"]},
    )
    assert r_grant.status_code == 201, r_grant.text
    grant_id = r_grant.json()["id"]

    # Run maintenance projection job (simulates daily Celery beat)
    updated_count = await refresh_all_remediation_projections(_session_factory(db_session))
    assert updated_count >= 1

    # Customer reads metrics via HTTP
    r_metrics = await client.get(
        f"/api/v1/remediation/relationships/{rel_id}/metrics",
        headers=admin_b_headers,
    )
    assert r_metrics.status_code == 200, r_metrics.text
    body = r_metrics.json()
    assert body["has_sufficient_data"] is True
    assert body["fixed_in_sla"] == 1
    assert body["open_overdue"] == 1
    assert body["excluded_count"] == 1
    assert body["mttr_by_category"]["kev"] == pytest.approx(8.0, abs=0.1)
    assert len(body["excluded_items"]) == 1
    assert body["excluded_items"][0]["reason"] == "Compensating WAF rule deployed"
    # No CVE or asset leaked
    assert kev_cve not in r_metrics.text
    assert "api.supplier.test" not in r_metrics.text

    # Customer disputes exclusion
    r_disp = await client.post(
        f"/api/v1/remediation/relationships/{rel_id}/exclusions/{excl_id}/dispute",
        headers=admin_b_headers,
        json={"comment": "Necesitamos evidencia del parche definitivo"},
    )
    assert r_disp.status_code == 201, r_disp.text

    # Dispute is visible on subsequent metrics read
    r_metrics_2 = await client.get(
        f"/api/v1/remediation/relationships/{rel_id}/metrics",
        headers=admin_b_headers,
    )
    assert r_metrics_2.status_code == 200
    assert r_metrics_2.json()["excluded_items"][0]["disputed"] is True

    # Revoke grant -> customer immediately loses access (Invariante 2)
    r_rev = await client.post(
        f"/api/v1/sharing/grants/{grant_id}/revoke",
        headers=admin_a_headers,
    )
    assert r_rev.status_code == 200
    r_after_rev = await client.get(
        f"/api/v1/remediation/relationships/{rel_id}/metrics",
        headers=admin_b_headers,
    )
    assert r_after_rev.status_code == 403


async def test_remediation_agreements_rls_isolation_across_tenants(
    db_session: AsyncSession,
    seed_data,
) -> None:
    """Tenant C (unrelated) cannot see Tenant A <-> Tenant B agreements via RLS."""
    third_tenant_id = uuid4()
    await set_tenant_context(db_session, TENANT_A, is_superadmin=False)
    agreements_before = (
        await db_session.execute(select(RemediationAgreement))
    ).scalars().all()
    assert isinstance(agreements_before, list)

    await set_tenant_context(db_session, third_tenant_id, is_superadmin=False)
    agreements_c = (
        await db_session.execute(select(RemediationAgreement))
    ).scalars().all()
    assert agreements_c == []


async def test_shared_profile_remediation_metrics_does_not_leak_other_customers(
    client: AsyncClient,
    db_session: AsyncSession,
    seed_data,
    admin_a_headers: dict[str, str],
    admin_b_headers: dict[str, str],
) -> None:
    """GET /sharing/relationships/{rel}/profile must filter remediation_metrics per relationship."""
    from app.modules.sharing.models import TenantRelationship
    from app.modules.tenants.models import Tenant

    rel_b_id = await _establish_relationship(client, admin_a_headers, admin_b_headers)
    now = datetime.now(UTC)

    # Create active agreement for Customer B
    r_prop = await client.post(
        f"/api/v1/remediation/relationships/{rel_b_id}/agreements",
        headers=admin_a_headers,
        json={
            "rules": [{"match": "severity:critical", "days": 14}],
            "effective_from": (now - timedelta(days=5)).isoformat(),
        },
    )
    assert r_prop.status_code == 201, r_prop.text
    ag_b_id = r_prop.json()["id"]
    r_acc = await client.post(
        f"/api/v1/remediation/agreements/{ag_b_id}/accept",
        headers=admin_b_headers,
    )
    assert r_acc.status_code == 200, r_acc.text

    # Seed a second customer (Customer C) with its own active relationship and agreement
    customer_c_id = uuid4()
    rel_c_id = uuid4()
    ag_c_id = uuid4()
    await set_tenant_context(db_session, None, is_superadmin=True)
    db_session.add(
        Tenant(
            id=customer_c_id,
            name="Secret Customer C",
            slug=f"secret-c-{customer_c_id.hex[:8]}",
            plan="starter",
            max_assets=25,
            is_active=True,
        )
    )
    await db_session.flush()
    db_session.add(
        TenantRelationship(
            id=rel_c_id,
            supplier_tenant_id=TENANT_A,
            customer_tenant_id=customer_c_id,
            status="active",
            activated_at=now - timedelta(days=5),
        )
    )
    await db_session.flush()
    db_session.add(
        RemediationAgreement(
            id=ag_c_id,
            relationship_id=rel_c_id,
            supplier_tenant_id=TENANT_A,
            customer_tenant_id=customer_c_id,
            proposed_by_tenant_id=TENANT_A,
            accepted_by_tenant_id=customer_c_id,
            rules=[{"match": "kev", "days": 7}],
            effective_from=now - timedelta(days=5),
            status="active",
            accepted_at=now - timedelta(days=5),
        )
    )
    await db_session.commit()

    # Grant remediation_metrics to Customer B and refresh projections
    r_grant = await client.post(
        f"/api/v1/sharing/relationships/{rel_b_id}/grants",
        headers=admin_a_headers,
        json={"scopes": ["remediation_metrics"]},
    )
    assert r_grant.status_code == 201, r_grant.text
    await refresh_all_remediation_projections(_session_factory(db_session))

    # Customer B reads supplier profile -> must NOT see Customer C's relationship or agreement
    r_prof = await client.get(
        f"/api/v1/suppliers/{rel_b_id}/profile",
        headers=admin_b_headers,
    )
    assert r_prof.status_code == 200, r_prof.text
    assert str(rel_c_id) not in r_prof.text
    assert str(ag_c_id) not in r_prof.text
    rem_items = [it for it in r_prof.json()["items"] if it["scope"] == "remediation_metrics"]
    assert len(rem_items) == 1
    assert "relationships" not in rem_items[0]["summary"]
    assert rem_items[0]["summary"]["agreement_id"] == ag_b_id


async def test_viewer_cannot_dispute_and_revoked_relationship_blocks_accept(
    client: AsyncClient,
    seed_data,
    admin_a_headers: dict[str, str],
    admin_b_headers: dict[str, str],
    viewer_a_headers: dict[str, str],
) -> None:
    """Viewer cannot create disputes (403); revoked relationship blocks agreement accept (404)."""
    rel_id = await _establish_relationship(client, admin_a_headers, admin_b_headers)
    now = datetime.now(UTC)

    # Viewer attempting to create a dispute gets 403
    r_disp = await client.post(
        f"/api/v1/remediation/relationships/{rel_id}/exclusions/{uuid4()}/dispute",
        headers=viewer_a_headers,
        json={"comment": "Intento de disputa como viewer"},
    )
    assert r_disp.status_code == 403

    # Propose agreement, then revoke the relationship -> accepting must return 404
    r_prop = await client.post(
        f"/api/v1/remediation/relationships/{rel_id}/agreements",
        headers=admin_a_headers,
        json={
            "rules": [{"match": "kev", "days": 14}],
            "effective_from": now.isoformat(),
        },
    )
    assert r_prop.status_code == 201
    ag_id = r_prop.json()["id"]

    r_rev = await client.post(
        f"/api/v1/sharing/relationships/{rel_id}/revoke",
        headers=admin_a_headers,
    )
    assert r_rev.status_code == 200

    r_acc = await client.post(
        f"/api/v1/remediation/agreements/{ag_id}/accept",
        headers=admin_b_headers,
    )
    assert r_acc.status_code == 404
