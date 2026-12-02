"""Integration tests for F11 multi-client console, cache invalidation, and provider RLS."""

from __future__ import annotations

from uuid import UUID, uuid4

import pytest
from httpx import AsyncClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import hash_password
from app.modules.tenants.models import Tenant
from app.modules.users.models import User
from tests.conftest import TENANT_A_ID, TENANT_B_ID
from tests.helpers.seed import seed_asset

pytestmark = pytest.mark.integration

TENANT_B = UUID(TENANT_B_ID)


async def _establish_delegation(
    client: AsyncClient,
    client_headers: dict[str, str],
    provider_headers: dict[str, str],
    permissions: list[str],
) -> dict:
    inv_resp = await client.post(
        "/api/v1/delegations/invitations",
        headers=client_headers,
        json={"permissions": permissions, "delegation_days": 30},
    )
    assert inv_resp.status_code == 201, inv_resp.text
    acc_resp = await client.post(
        "/api/v1/delegations/invitations/accept",
        headers=provider_headers,
        json={"token": inv_resp.json()["token"]},
    )
    assert acc_resp.status_code == 200, acc_resp.text
    return acc_resp.json()


class TestProviderConsoleAndRLS:
    async def test_console_lists_delegated_clients_with_summary_and_invalidates_on_revoke(
        self,
        client: AsyncClient,
        db_session: AsyncSession,
        admin_a_headers: dict[str, str],
        admin_b_headers: dict[str, str],
        seed_data: dict,
    ):
        await seed_asset(db_session, value="b1.example.test", tenant_id=TENANT_B_ID)
        delegation = await _establish_delegation(
            client,
            client_headers=admin_b_headers,
            provider_headers=admin_a_headers,
            permissions=["read"],
        )

        # First call computes & caches
        resp1 = await client.get(
            "/api/v1/delegations/console/clients",
            headers=admin_a_headers,
        )
        assert resp1.status_code == 200, resp1.text
        data1 = resp1.json()
        assert data1["total"] == 1
        assert data1["items"][0]["client_tenant_id"] == TENANT_B_ID
        assert data1["items"][0]["asset_count"] >= 1

        # Revoke removes client from console and invalidates cache
        rev_resp = await client.post(
            f"/api/v1/delegations/{delegation['id']}/revoke",
            headers=admin_b_headers,
        )
        assert rev_resp.status_code == 200

        resp2 = await client.get(
            "/api/v1/delegations/console/clients",
            headers=admin_a_headers,
        )
        assert resp2.status_code == 200
        assert resp2.json()["total"] == 0

    async def test_provider_cannot_see_other_providers_delegations_for_same_client(
        self,
        client: AsyncClient,
        db_session: AsyncSession,
        admin_a_headers: dict[str, str],
        admin_b_headers: dict[str, str],
        seed_data: dict,
    ):
        await db_session.execute(text("SET LOCAL app.is_superadmin = 'true'"))
        p2_email = f"msp2-{uuid4().hex[:6]}@msp2.test"
        p2_tenant = Tenant(
            id=uuid4(), name="MSP2", slug=f"msp2-{uuid4().hex[:6]}", is_active=True
        )
        db_session.add(p2_tenant)
        await db_session.flush()
        p2_user = User(
            id=uuid4(),
            tenant_id=p2_tenant.id,
            email=p2_email,
            hashed_password=hash_password("SecretPass123!"),
            full_name="MSP2 Admin",
            role="admin",
            is_active=True,
            is_superadmin=False,
        )
        db_session.add(p2_user)
        await db_session.commit()

        login_resp = await client.post(
            "/api/v1/auth/login",
            json={"email": p2_email, "password": "SecretPass123!"},
        )
        assert login_resp.status_code == 200
        p2_headers = {"Authorization": f"Bearer {login_resp.json()['access_token']}"}

        # Client B delegates to A and to MSP2
        del_a = await _establish_delegation(
            client,
            client_headers=admin_b_headers,
            provider_headers=admin_a_headers,
            permissions=["read"],
        )
        del_p2 = await _establish_delegation(
            client,
            client_headers=admin_b_headers,
            provider_headers=p2_headers,
            permissions=["read"],
        )

        # Provider A sees only del_a in /received, never del_p2
        recv_a = await client.get("/api/v1/delegations/received", headers=admin_a_headers)
        assert recv_a.status_code == 200
        ids_a = [item["id"] for item in recv_a.json()["items"]]
        assert del_a["id"] in ids_a
        assert del_p2["id"] not in ids_a
        assert all(item["provider_tenant_id"] == TENANT_A_ID for item in recv_a.json()["items"])

    async def test_console_hides_metrics_when_read_permission_missing(
        self,
        client: AsyncClient,
        db_session: AsyncSession,
        admin_a_headers: dict[str, str],
        admin_b_headers: dict[str, str],
        seed_data: dict,
    ):
        await seed_asset(db_session, value="hidden-metric.example.test", tenant_id=TENANT_B_ID)
        await _establish_delegation(
            client,
            client_headers=admin_b_headers,
            provider_headers=admin_a_headers,
            permissions=["run_scans"],
        )
        resp = await client.get(
            "/api/v1/delegations/console/clients",
            headers=admin_a_headers,
        )
        assert resp.status_code == 200
        item = resp.json()["items"][0]
        assert item["asset_count"] == 0
        assert item["open_kev_count"] == 0
        assert item["email_posture_status"] is None
        assert item["last_evidence_at"] is None
