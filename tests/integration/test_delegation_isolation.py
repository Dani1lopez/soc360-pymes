"""Integration tests for F11 provider delegation isolation, acting context, and edge cases."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from httpx import AsyncClient
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import set_tenant_context
from app.core.security import hash_password
from app.modules.audit.models import AuditEvent
from app.modules.tenants.models import Tenant
from app.modules.users.models import User
from tests.conftest import TENANT_A_ID, TENANT_B_ID
from tests.helpers.seed import seed_asset

pytestmark = pytest.mark.integration

TENANT_A = UUID(TENANT_A_ID)
TENANT_B = UUID(TENANT_B_ID)


async def _create_tenant_and_admin(
    db_session: AsyncSession,
    *,
    name: str,
    slug: str,
    email: str,
    password: str = "SecretPass123!",
) -> tuple[Tenant, User]:
    await db_session.execute(text("SET LOCAL app.is_superadmin = 'true'"))
    tenant = Tenant(id=uuid4(), name=name, slug=slug, is_active=True)
    db_session.add(tenant)
    await db_session.flush()
    user = User(
        id=uuid4(),
        tenant_id=tenant.id,
        email=email,
        hashed_password=hash_password(password),
        full_name=f"Admin {name}",
        role="admin",
        is_active=True,
        is_superadmin=False,
    )
    db_session.add(user)
    await db_session.flush()
    await db_session.execute(text("SET LOCAL app.is_superadmin = 'false'"))
    await db_session.execute(text("SET LOCAL app.current_tenant = ''"))
    return tenant, user


async def _login(client: AsyncClient, email: str, password: str) -> dict[str, str]:
    resp = await client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": password},
    )
    assert resp.status_code == 200, resp.text
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


async def _establish_delegation(
    client: AsyncClient,
    client_headers: dict[str, str],
    provider_headers: dict[str, str],
    permissions: list[str],
    delegation_days: int = 30,
) -> dict:
    inv_resp = await client.post(
        "/api/v1/delegations/invitations",
        headers=client_headers,
        json={"permissions": permissions, "delegation_days": delegation_days},
    )
    assert inv_resp.status_code == 201, inv_resp.text
    token = inv_resp.json()["token"]

    acc_resp = await client.post(
        "/api/v1/delegations/invitations/accept",
        headers=provider_headers,
        json={"token": token},
    )
    assert acc_resp.status_code == 200, acc_resp.text
    return acc_resp.json()


class TestDelegationIsolationMatrix:
    """T1: Isolation matrix for X-Acting-Tenant and provider delegations."""

    async def test_no_delegation_returns_404(
        self,
        client: AsyncClient,
        admin_a_headers: dict[str, str],
        seed_data: dict,
    ):
        resp = await client.get(
            "/api/v1/assets/",
            headers={**admin_a_headers, "X-Acting-Tenant": TENANT_B_ID},
        )
        assert resp.status_code == 404

    async def test_forged_random_tenant_header_returns_404(
        self,
        client: AsyncClient,
        admin_a_headers: dict[str, str],
        seed_data: dict,
    ):
        resp = await client.get(
            "/api/v1/assets/",
            headers={**admin_a_headers, "X-Acting-Tenant": str(uuid4())},
        )
        assert resp.status_code == 404

    async def test_invalid_uuid_header_returns_404(
        self,
        client: AsyncClient,
        admin_a_headers: dict[str, str],
        seed_data: dict,
    ):
        resp = await client.get(
            "/api/v1/assets/",
            headers={**admin_a_headers, "X-Acting-Tenant": "not-a-uuid"},
        )
        assert resp.status_code == 404

    async def test_revoked_delegation_returns_404_on_next_request(
        self,
        client: AsyncClient,
        admin_a_headers: dict[str, str],
        admin_b_headers: dict[str, str],
        seed_data: dict,
    ):
        delegation = await _establish_delegation(
            client,
            client_headers=admin_b_headers,
            provider_headers=admin_a_headers,
            permissions=["read"],
        )
        ok_resp = await client.get(
            "/api/v1/assets/",
            headers={**admin_a_headers, "X-Acting-Tenant": TENANT_B_ID},
        )
        assert ok_resp.status_code == 200

        rev_resp = await client.post(
            f"/api/v1/delegations/{delegation['id']}/revoke",
            headers=admin_b_headers,
        )
        assert rev_resp.status_code == 200

        blocked_resp = await client.get(
            "/api/v1/assets/",
            headers={**admin_a_headers, "X-Acting-Tenant": TENANT_B_ID},
        )
        assert blocked_resp.status_code == 404

    async def test_expired_delegation_returns_404_on_next_request(
        self,
        client: AsyncClient,
        db_session: AsyncSession,
        admin_a_headers: dict[str, str],
        admin_b_headers: dict[str, str],
        seed_data: dict,
    ):
        delegation = await _establish_delegation(
            client,
            client_headers=admin_b_headers,
            provider_headers=admin_a_headers,
            permissions=["read"],
        )
        await db_session.execute(text("SET LOCAL app.is_superadmin = 'true'"))
        await db_session.execute(
            text(
                "UPDATE provider_delegations SET expires_at = :past WHERE id = :id"
            ),
            {"past": datetime.now(UTC) - timedelta(minutes=1), "id": delegation["id"]},
        )
        await db_session.commit()

        resp = await client.get(
            "/api/v1/assets/",
            headers={**admin_a_headers, "X-Acting-Tenant": TENANT_B_ID},
        )
        assert resp.status_code == 404

    async def test_read_permission_cannot_run_scans_returns_403(
        self,
        client: AsyncClient,
        db_session: AsyncSession,
        admin_a_headers: dict[str, str],
        admin_b_headers: dict[str, str],
        seed_data: dict,
    ):
        await _establish_delegation(
            client,
            client_headers=admin_b_headers,
            provider_headers=admin_a_headers,
            permissions=["read"],
        )
        asset_id = await seed_asset(db_session, value="10.0.0.10", tenant_id=TENANT_B_ID)

        resp = await client.post(
            "/api/v1/scans/",
            headers={**admin_a_headers, "X-Acting-Tenant": TENANT_B_ID},
            json={"asset_id": asset_id, "profile": "quick"},
        )
        assert resp.status_code == 403

    async def test_provider_cannot_read_non_delegated_client_asset_by_uuid(
        self,
        client: AsyncClient,
        db_session: AsyncSession,
        admin_a_headers: dict[str, str],
        admin_b_headers: dict[str, str],
        seed_data: dict,
    ):
        tenant_c, _ = await _create_tenant_and_admin(
            db_session,
            name="Gamma",
            slug=f"gamma-{uuid4().hex[:6]}",
            email=f"gamma-{uuid4().hex[:6]}@gamma.test",
        )
        asset_c_id = await seed_asset(
            db_session, value="10.0.0.99", tenant_id=str(tenant_c.id)
        )

        await _establish_delegation(
            client,
            client_headers=admin_b_headers,
            provider_headers=admin_a_headers,
            permissions=["read"],
        )

        # Acting in B cannot see C's asset UUID
        resp_in_b = await client.get(
            f"/api/v1/assets/{asset_c_id}",
            headers={**admin_a_headers, "X-Acting-Tenant": TENANT_B_ID},
        )
        assert resp_in_b.status_code == 404

        # Acting in C without delegation returns 404
        resp_in_c = await client.get(
            f"/api/v1/assets/{asset_c_id}",
            headers={**admin_a_headers, "X-Acting-Tenant": str(tenant_c.id)},
        )
        assert resp_in_c.status_code == 404

    async def test_user_without_delegations_behavior_unchanged(
        self,
        client: AsyncClient,
        db_session: AsyncSession,
        admin_a_headers: dict[str, str],
        seed_data: dict,
    ):
        asset_a_id = await seed_asset(db_session, value="10.0.0.1", tenant_id=TENANT_A_ID)

        resp = await client.get("/api/v1/assets/", headers=admin_a_headers)
        assert resp.status_code == 200
        ids = [item["id"] for item in resp.json()["items"]]
        assert asset_a_id in ids

    async def test_provider_action_audited_in_client_tenant_with_provider_actor(
        self,
        client: AsyncClient,
        db_session: AsyncSession,
        admin_a_headers: dict[str, str],
        admin_b_headers: dict[str, str],
        seed_data: dict,
    ):
        await _establish_delegation(
            client,
            client_headers=admin_b_headers,
            provider_headers=admin_a_headers,
            permissions=["read", "manage_assets"],
        )
        create_resp = await client.post(
            "/api/v1/assets/",
            headers={**admin_a_headers, "X-Acting-Tenant": TENANT_B_ID},
            json={
                "tenant_id": TENANT_B_ID,
                "value": "client.example.test",
                "type": "domain",
            },
        )
        assert create_resp.status_code == 201, create_resp.text

        await set_tenant_context(db_session, TENANT_B, False)
        rows = (
            await db_session.execute(
                select(AuditEvent).where(
                    AuditEvent.tenant_id == TENANT_B,
                    AuditEvent.actor_type == "provider",
                )
            )
        ).scalars().all()
        assert len(rows) >= 1
        assert any(
            r.event_metadata.get("provider_tenant_id") == TENANT_A_ID for r in rows
        )

    async def test_delegations_are_not_transitive(
        self,
        client: AsyncClient,
        db_session: AsyncSession,
        admin_a_headers: dict[str, str],
        admin_b_headers: dict[str, str],
        seed_data: dict,
    ):
        # C delegates to B, B delegates to A -> A CANNOT act on C.
        c_email = f"gamma-{uuid4().hex[:6]}@gamma.test"
        tenant_c, _ = await _create_tenant_and_admin(
            db_session,
            name="Gamma",
            slug=f"gamma-{uuid4().hex[:6]}",
            email=c_email,
        )
        await db_session.commit()
        admin_c_headers = await _login(client, c_email, "SecretPass123!")

        await _establish_delegation(
            client,
            client_headers=admin_c_headers,
            provider_headers=admin_b_headers,
            permissions=["read"],
        )
        await _establish_delegation(
            client,
            client_headers=admin_b_headers,
            provider_headers=admin_a_headers,
            permissions=["read"],
        )

        resp = await client.get(
            "/api/v1/assets/",
            headers={**admin_a_headers, "X-Acting-Tenant": str(tenant_c.id)},
        )
        assert resp.status_code == 404

    async def test_deactivated_client_tenant_blocks_delegation(
        self,
        client: AsyncClient,
        db_session: AsyncSession,
        admin_a_headers: dict[str, str],
        seed_data: dict,
    ):
        c_email = f"gamma-{uuid4().hex[:6]}@gamma.test"
        tenant_c, _ = await _create_tenant_and_admin(
            db_session,
            name="Gamma",
            slug=f"gamma-{uuid4().hex[:6]}",
            email=c_email,
        )
        await db_session.commit()
        admin_c_headers = await _login(client, c_email, "SecretPass123!")

        await _establish_delegation(
            client,
            client_headers=admin_c_headers,
            provider_headers=admin_a_headers,
            permissions=["read"],
        )

        await db_session.execute(text("SET LOCAL app.is_superadmin = 'true'"))
        await db_session.execute(
            text("UPDATE tenants SET is_active = false WHERE id = :id"),
            {"id": str(tenant_c.id)},
        )
        await db_session.commit()

        resp = await client.get(
            "/api/v1/assets/",
            headers={**admin_a_headers, "X-Acting-Tenant": str(tenant_c.id)},
        )
        assert resp.status_code == 404

    async def test_deactivated_provider_user_credential_version_invalidates_token(
        self,
        client: AsyncClient,
        db_session: AsyncSession,
        admin_b_headers: dict[str, str],
        seed_data: dict,
    ):
        p_email = f"msp-{uuid4().hex[:6]}@msp.test"
        _, p_user = await _create_tenant_and_admin(
            db_session,
            name="MSP",
            slug=f"msp-{uuid4().hex[:6]}",
            email=p_email,
        )
        await db_session.commit()
        msp_headers = await _login(client, p_email, "SecretPass123!")

        await _establish_delegation(
            client,
            client_headers=admin_b_headers,
            provider_headers=msp_headers,
            permissions=["read"],
        )

        await db_session.execute(text("SET LOCAL app.is_superadmin = 'true'"))
        await db_session.execute(
            text(
                "UPDATE users SET is_active = false, credential_version = credential_version + 1 WHERE id = :id"
            ),
            {"id": str(p_user.id)},
        )
        await db_session.commit()
        db_session.expire_all()

        resp = await client.get(
            "/api/v1/assets/",
            headers={**msp_headers, "X-Acting-Tenant": TENANT_B_ID},
        )
        assert resp.status_code == 401

    async def test_prohibited_provider_cannot_manage_client_users_or_delegations(
        self,
        client: AsyncClient,
        admin_a_headers: dict[str, str],
        admin_b_headers: dict[str, str],
        seed_data: dict,
    ):
        await _establish_delegation(
            client,
            client_headers=admin_b_headers,
            provider_headers=admin_a_headers,
            permissions=["read", "manage_assets", "run_scans", "triage"],
        )

        users_resp = await client.get(
            "/api/v1/users/",
            headers={**admin_a_headers, "X-Acting-Tenant": TENANT_B_ID},
        )
        assert users_resp.status_code == 403

        create_del_resp = await client.post(
            "/api/v1/delegations/invitations",
            headers={**admin_a_headers, "X-Acting-Tenant": TENANT_B_ID},
            json={"permissions": ["read"], "delegation_days": 30},
        )
        assert create_del_resp.status_code == 403

        list_del_resp = await client.get(
            "/api/v1/delegations/granted",
            headers={**admin_a_headers, "X-Acting-Tenant": TENANT_B_ID},
        )
        assert list_del_resp.status_code == 403

    async def test_triage_permission_cannot_mutate_remediation_agreements(
        self,
        client: AsyncClient,
        admin_a_headers: dict[str, str],
        admin_b_headers: dict[str, str],
        seed_data: dict,
    ):
        await _establish_delegation(
            client,
            client_headers=admin_b_headers,
            provider_headers=admin_a_headers,
            permissions=["read", "triage"],
        )
        resp = await client.post(
            f"/api/v1/remediation/relationships/{uuid4()}/agreements",
            headers={**admin_a_headers, "X-Acting-Tenant": TENANT_B_ID},
            json={"sla_days": 7},
        )
        assert resp.status_code == 403

    async def test_read_only_delegation_caps_role_and_blocks_sensitive_get_routes(
        self,
        client: AsyncClient,
        admin_a_headers: dict[str, str],
        admin_b_headers: dict[str, str],
        seed_data: dict,
    ):
        await _establish_delegation(
            client,
            client_headers=admin_b_headers,
            provider_headers=admin_a_headers,
            permissions=["read"],
        )
        acting_headers = {**admin_a_headers, "X-Acting-Tenant": TENANT_B_ID}

        # Allowed operational read succeeds
        assets_resp = await client.get("/api/v1/assets/", headers=acting_headers)
        assert assets_resp.status_code == 200

        # Sensitive routes outside the explicit read allowlist are denied (403)
        for blocked_path in (
            "/api/v1/audit-events",
            "/api/v1/questionnaires",
            "/api/v1/controls/declarations",
            "/api/v1/collective-defense/ibans",
            f"/api/v1/remediation/relationships/{uuid4()}/agreements",
        ):
            r = await client.get(blocked_path, headers=acting_headers)
            assert r.status_code == 403, f"Expected 403 on {blocked_path}, got {r.status_code}"
