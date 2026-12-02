"""Isolation & security matrix tests for F06 consented sharing (RED-first TDD)."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from httpx import AsyncClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import set_tenant_context
from app.core.security import hash_password
from app.modules.tenants.models import Tenant
from app.modules.users.models import User
from tests.conftest import TENANT_A_ID, TENANT_B_ID

pytestmark = pytest.mark.integration

TENANT_C_ID = uuid.UUID("33333333-3333-3333-3333-333333333333")
ADMIN_C_ID = uuid.UUID("33333333-3333-3333-3333-333333333334")


async def _seed_tenant_c(client: AsyncClient, db_session: AsyncSession) -> dict[str, str]:
    """Create an isolated third tenant C with an active admin user."""
    await set_tenant_context(db_session, None, is_superadmin=True)
    tenant_c = Tenant(
        id=TENANT_C_ID,
        name="Tenant C",
        slug="tenant-c-f06",
        plan="free",
        is_active=True,
        max_assets=10,
    )
    db_session.add(tenant_c)
    await db_session.flush()

    admin_c = User(
        id=ADMIN_C_ID,
        tenant_id=TENANT_C_ID,
        email="admin-c-f06@tenant-c.local",
        hashed_password=hash_password("AdminC_Pass123!"),
        full_name="Admin C",
        role="admin",
        is_active=True,
        is_superadmin=False,
    )
    db_session.add(admin_c)
    await db_session.commit()
    await set_tenant_context(db_session, TENANT_C_ID, is_superadmin=False)

    login_resp = await client.post(
        "/api/v1/auth/login",
        json={"email": "admin-c-f06@tenant-c.local", "password": "AdminC_Pass123!"},
    )
    assert login_resp.status_code == 200
    token = login_resp.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


async def test_1_tenant_c_sees_nothing_of_a_or_b(
    client: AsyncClient,
    db_session: AsyncSession,
    admin_a_headers: dict[str, str],
    admin_b_headers: dict[str, str],
    seed_data,
) -> None:
    admin_c_headers = await _seed_tenant_c(client, db_session)

    inv_resp = await client.post(
        "/api/v1/sharing/invitations",
        json={"direction": "as_supplier"},
        headers=admin_a_headers,
    )
    assert inv_resp.status_code == 201
    token = inv_resp.json()["token"]

    acc_resp = await client.post(
        "/api/v1/sharing/invitations/accept",
        json={"token": token},
        headers=admin_b_headers,
    )
    assert acc_resp.status_code == 200
    rel_id = acc_resp.json()["id"]

    # C lists relationships -> empty
    list_c = await client.get("/api/v1/sharing/relationships", headers=admin_c_headers)
    assert list_c.status_code == 200
    assert list_c.json()["total"] == 0

    # C tries to read A->B profile -> 404 (no existence leak)
    prof_c = await client.get(f"/api/v1/suppliers/{rel_id}/profile", headers=admin_c_headers)
    assert prof_c.status_code == 404


async def test_2_b_sees_nothing_of_a_without_relationship(
    client: AsyncClient,
    admin_b_headers: dict[str, str],
    seed_data,
) -> None:
    fake_rel_id = str(uuid.uuid4())
    resp = await client.get(
        f"/api/v1/suppliers/{fake_rel_id}/profile",
        headers=admin_b_headers,
    )
    assert resp.status_code == 404


async def test_3_b_sees_nothing_with_pending_relationship(
    client: AsyncClient,
    db_session: AsyncSession,
    admin_b_headers: dict[str, str],
    seed_data,
) -> None:
    from app.modules.sharing.models import TenantRelationship

    rel_id = uuid.uuid4()
    await set_tenant_context(db_session, uuid.UUID(TENANT_A_ID), is_superadmin=False)
    rel = TenantRelationship(
        id=rel_id,
        supplier_tenant_id=uuid.UUID(TENANT_A_ID),
        customer_tenant_id=uuid.UUID(TENANT_B_ID),
        status="pending",
    )
    db_session.add(rel)
    await db_session.flush()

    resp = await client.get(
        f"/api/v1/suppliers/{rel_id}/profile",
        headers=admin_b_headers,
    )
    assert resp.status_code == 404


async def test_4_b_sees_only_granted_scopes(
    client: AsyncClient,
    db_session: AsyncSession,
    admin_a_headers: dict[str, str],
    admin_b_headers: dict[str, str],
    seed_data,
) -> None:
    from app.modules.sharing.models import SharedProfileItem

    inv_resp = await client.post(
        "/api/v1/sharing/invitations",
        json={"direction": "as_supplier"},
        headers=admin_a_headers,
    )
    assert inv_resp.status_code == 201
    acc_resp = await client.post(
        "/api/v1/sharing/invitations/accept",
        json={"token": inv_resp.json()["token"]},
        headers=admin_b_headers,
    )
    assert acc_resp.status_code == 200
    rel_id = acc_resp.json()["id"]

    # Seed two profile items in A: email_posture (granted) and kev_exposure (not granted)
    now = datetime.now(UTC)
    await set_tenant_context(db_session, uuid.UUID(TENANT_A_ID), is_superadmin=False)
    db_session.add_all(
        [
            SharedProfileItem(
                supplier_tenant_id=uuid.UUID(TENANT_A_ID),
                scope="email_posture",
                summary={"dmarc": "reject", "spf": "valid"},
                observed_at=now,
                valid_until=now + timedelta(days=30),
            ),
            SharedProfileItem(
                supplier_tenant_id=uuid.UUID(TENANT_A_ID),
                scope="kev_exposure",
                summary={"open_kev": 2},
                observed_at=now,
                valid_until=now + timedelta(days=30),
            ),
        ]
    )
    await db_session.flush()

    grant_resp = await client.post(
        f"/api/v1/sharing/relationships/{rel_id}/grants",
        json={"scopes": ["email_posture"]},
        headers=admin_a_headers,
    )
    assert grant_resp.status_code == 201

    prof_resp = await client.get(
        f"/api/v1/suppliers/{rel_id}/profile",
        headers=admin_b_headers,
    )
    assert prof_resp.status_code == 200
    items = prof_resp.json()["items"]
    assert len(items) == 1
    assert items[0]["scope"] == "email_posture"


async def test_5_b_stops_seeing_immediately_on_revoke(
    client: AsyncClient,
    db_session: AsyncSession,
    admin_a_headers: dict[str, str],
    admin_b_headers: dict[str, str],
    seed_data,
) -> None:
    from app.modules.sharing.models import SharedProfileItem

    inv_resp = await client.post(
        "/api/v1/sharing/invitations",
        json={"direction": "as_supplier"},
        headers=admin_a_headers,
    )
    acc_resp = await client.post(
        "/api/v1/sharing/invitations/accept",
        json={"token": inv_resp.json()["token"]},
        headers=admin_b_headers,
    )
    rel_id = acc_resp.json()["id"]

    now = datetime.now(UTC)
    await set_tenant_context(db_session, uuid.UUID(TENANT_A_ID), is_superadmin=False)
    db_session.add(
        SharedProfileItem(
            supplier_tenant_id=uuid.UUID(TENANT_A_ID),
            scope="email_posture",
            summary={"dmarc": "reject"},
            observed_at=now,
            valid_until=now + timedelta(days=30),
        )
    )
    await db_session.flush()

    grant_resp = await client.post(
        f"/api/v1/sharing/relationships/{rel_id}/grants",
        json={"scopes": ["email_posture"]},
        headers=admin_a_headers,
    )
    grant_id = grant_resp.json()["id"]

    assert (
        len((await client.get(f"/api/v1/suppliers/{rel_id}/profile", headers=admin_b_headers)).json()["items"])
        == 1
    )

    rev_resp = await client.post(
        f"/api/v1/sharing/grants/{grant_id}/revoke",
        headers=admin_a_headers,
    )
    assert rev_resp.status_code == 200

    # Immediate next request sees 0 items
    after_resp = await client.get(
        f"/api/v1/suppliers/{rel_id}/profile",
        headers=admin_b_headers,
    )
    assert after_resp.status_code == 200
    assert after_resp.json()["items"] == []


async def test_6_b_stops_seeing_when_grant_expires(
    client: AsyncClient,
    db_session: AsyncSession,
    admin_a_headers: dict[str, str],
    admin_b_headers: dict[str, str],
    seed_data,
) -> None:
    from app.modules.sharing.models import SharedProfileItem, ShareGrant

    inv_resp = await client.post(
        "/api/v1/sharing/invitations",
        json={"direction": "as_supplier"},
        headers=admin_a_headers,
    )
    acc_resp = await client.post(
        "/api/v1/sharing/invitations/accept",
        json={"token": inv_resp.json()["token"]},
        headers=admin_b_headers,
    )
    rel_id = acc_resp.json()["id"]

    now = datetime.now(UTC)
    await set_tenant_context(db_session, uuid.UUID(TENANT_A_ID), is_superadmin=False)
    db_session.add(
        SharedProfileItem(
            supplier_tenant_id=uuid.UUID(TENANT_A_ID),
            scope="scan_activity",
            summary={"last_scan": "2026-12-01"},
            observed_at=now,
            valid_until=now + timedelta(days=30),
        )
    )
    db_session.add(
        ShareGrant(
            relationship_id=uuid.UUID(rel_id),
            scopes=["scan_activity"],
            expires_at=now - timedelta(minutes=1),
        )
    )
    await db_session.flush()

    prof_resp = await client.get(
        f"/api/v1/suppliers/{rel_id}/profile",
        headers=admin_b_headers,
    )
    assert prof_resp.status_code == 200
    assert prof_resp.json()["items"] == []


async def test_7_b_never_reads_base_tables_of_a_via_api_or_sql(
    client: AsyncClient,
    db_session: AsyncSession,
    admin_a_headers: dict[str, str],
    admin_b_headers: dict[str, str],
    seed_data,
) -> None:
    inv_resp = await client.post(
        "/api/v1/sharing/invitations",
        json={"direction": "as_supplier"},
        headers=admin_a_headers,
    )
    acc_resp = await client.post(
        "/api/v1/sharing/invitations/accept",
        json={"token": inv_resp.json()["token"]},
        headers=admin_b_headers,
    )
    rel_id = acc_resp.json()["id"]
    await client.post(
        f"/api/v1/sharing/relationships/{rel_id}/grants",
        json={"scopes": ["email_posture", "vulnerability_summary", "kev_exposure", "scan_activity"]},
        headers=admin_a_headers,
    )

    # Even with active relationship + all grants, B cannot read A's base tables via SQL
    await set_tenant_context(db_session, uuid.UUID(TENANT_B_ID), is_superadmin=False)
    for table in ("evidence_records", "vulnerabilities", "assets", "scans"):
        rows = (
            await db_session.execute(
                text(f"SELECT id FROM {table} WHERE tenant_id = :tid"),
                {"tid": TENANT_A_ID},
            )
        ).fetchall()
        assert rows == [], f"Tenant B must never read {table} of Tenant A"

    # And B cannot access A's evidence export API
    ev_resp = await client.get("/api/v1/evidence/export", headers=admin_b_headers)
    assert ev_resp.status_code == 200
    for rec in ev_resp.json().get("records", []):
        assert rec["tenant_id"] != TENANT_A_ID


async def test_8_b_cannot_create_or_revoke_grants_of_a(
    client: AsyncClient,
    admin_a_headers: dict[str, str],
    admin_b_headers: dict[str, str],
    seed_data,
) -> None:
    inv_resp = await client.post(
        "/api/v1/sharing/invitations",
        json={"direction": "as_supplier"},
        headers=admin_a_headers,
    )
    acc_resp = await client.post(
        "/api/v1/sharing/invitations/accept",
        json={"token": inv_resp.json()["token"]},
        headers=admin_b_headers,
    )
    rel_id = acc_resp.json()["id"]

    # B (customer) tries to create a grant on A->B relationship -> 404
    bad_grant = await client.post(
        f"/api/v1/sharing/relationships/{rel_id}/grants",
        json={"scopes": ["email_posture"]},
        headers=admin_b_headers,
    )
    assert bad_grant.status_code == 404

    # A creates grant; B tries to revoke it -> 404
    good_grant = await client.post(
        f"/api/v1/sharing/relationships/{rel_id}/grants",
        json={"scopes": ["email_posture"]},
        headers=admin_a_headers,
    )
    grant_id = good_grant.json()["id"]
    bad_revoke = await client.post(
        f"/api/v1/sharing/grants/{grant_id}/revoke",
        headers=admin_b_headers,
    )
    assert bad_revoke.status_code == 404


async def test_9_a_does_not_see_b_data_for_being_supplier_of_b(
    client: AsyncClient,
    admin_a_headers: dict[str, str],
    admin_b_headers: dict[str, str],
    seed_data,
) -> None:
    inv_resp = await client.post(
        "/api/v1/sharing/invitations",
        json={"direction": "as_supplier"},
        headers=admin_a_headers,
    )
    acc_resp = await client.post(
        "/api/v1/sharing/invitations/accept",
        json={"token": inv_resp.json()["token"]},
        headers=admin_b_headers,
    )
    rel_id = acc_resp.json()["id"]

    # A is supplier in rel_id, NOT customer -> cannot read B's profile via rel_id
    resp = await client.get(f"/api/v1/suppliers/{rel_id}/profile", headers=admin_a_headers)
    assert resp.status_code == 404


async def test_10_reused_expired_or_tampered_invitation_rejected(
    client: AsyncClient,
    db_session: AsyncSession,
    admin_a_headers: dict[str, str],
    admin_b_headers: dict[str, str],
    seed_data,
) -> None:
    inv_resp = await client.post(
        "/api/v1/sharing/invitations",
        json={"direction": "as_supplier"},
        headers=admin_a_headers,
    )
    token = inv_resp.json()["token"]

    # Tampered token
    tampered = token[:-4] + "XXXX"
    resp_tampered = await client.post(
        "/api/v1/sharing/invitations/accept",
        json={"token": tampered},
        headers=admin_b_headers,
    )
    assert resp_tampered.status_code in (400, 404)

    # First accept succeeds
    resp_ok = await client.post(
        "/api/v1/sharing/invitations/accept",
        json={"token": token},
        headers=admin_b_headers,
    )
    assert resp_ok.status_code == 200

    # Reuse rejected
    resp_reuse = await client.post(
        "/api/v1/sharing/invitations/accept",
        json={"token": token},
        headers=admin_b_headers,
    )
    assert resp_reuse.status_code in (400, 404, 409)
