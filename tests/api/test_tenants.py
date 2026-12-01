from __future__ import annotations

import pytest
from httpx import AsyncClient

from tests.conftest import (
    ADMIN_A_ID,
    ADMIN_B_ID,
    SUPERADMIN_ID,
    TENANT_A_ID,
    TENANT_B_ID,
)


# POST /api/v1/tenants/


async def test_create_tenant_superadmin_ok(
    client: AsyncClient, superadmin_headers, seed_data
):
    resp = await client.post(
        "/api/v1/tenants/",
        json={
            "name": "Nueva Empresa",
            "slug": "nueva-empresa",
            "plan": "pro",
            "max_assets": 25,
        },
        headers=superadmin_headers,
    )
    assert resp.status_code == 201
    data = resp.json()
    assert data["slug"] == "nueva-empresa"
    assert data["plan"] == "pro"
    assert data["is_active"] is True


@pytest.mark.parametrize(
    ("actor", "method", "path", "json_body"),
    [
        pytest.param(
            "admin",
            "POST",
            "/api/v1/tenants/",
            {
                "name": "Intento",
                "slug": "intento-admin",
                "plan": "free",
                "max_assets": 5,
            },
            id="create-as-admin",
        ),
        pytest.param(
            "analyst",
            "POST",
            "/api/v1/tenants/",
            {"name": "Intento", "slug": "intento-analyst"},
            id="create-as-analyst",
        ),
        pytest.param("admin", "GET", "/api/v1/tenants/", None, id="list-as-admin"),
        pytest.param("viewer", "GET", "/api/v1/tenants/", None, id="list-as-viewer"),
        pytest.param(
            "admin",
            "PATCH",
            f"/api/v1/tenants/{TENANT_A_ID}",
            {"plan": "enterprise"},
            id="update-as-admin",
        ),
        pytest.param(
            "admin",
            "DELETE",
            f"/api/v1/tenants/{TENANT_A_ID}",
            None,
            id="deactivate-as-admin",
        ),
    ],
)
async def test_non_superadmin_cannot_manage_tenants(
    client: AsyncClient,
    admin_a_headers,
    analyst_a_headers,
    viewer_a_headers,
    seed_data,
    actor: str,
    method: str,
    path: str,
    json_body: dict | None,
) -> None:
    headers = {
        "admin": admin_a_headers,
        "analyst": analyst_a_headers,
        "viewer": viewer_a_headers,
    }[actor]
    resp = await client.request(method, path, json=json_body, headers=headers)
    assert resp.status_code == 403


@pytest.mark.parametrize(
    ("method", "path", "json_body"),
    [
        pytest.param(
            "POST",
            "/api/v1/tenants/",
            {"name": "Sin auth", "slug": "sin-auth"},
            id="create",
        ),
        pytest.param("GET", "/api/v1/tenants/", None, id="list"),
        pytest.param("GET", f"/api/v1/tenants/{TENANT_A_ID}", None, id="get"),
    ],
)
async def test_tenant_endpoints_require_authentication(
    client: AsyncClient, method: str, path: str, json_body: dict | None
) -> None:
    resp = await client.request(method, path, json=json_body)
    assert resp.status_code == 401


async def test_create_tenant_duplicate_slug(
    client: AsyncClient, superadmin_headers, seed_data
):
    resp = await client.post(
        "/api/v1/tenants/",
        json={"name": "Otra Alpha", "slug": "empresa-alpha"},
        headers=superadmin_headers,
    )
    assert resp.status_code == 409


async def test_create_tenant_max_assets_zero(
    client: AsyncClient, superadmin_headers, seed_data
):
    resp = await client.post(
        "/api/v1/tenants/",
        json={"name": "Empresa", "slug": "empresa-cero", "max_assets": 0},
        headers=superadmin_headers,
    )
    assert resp.status_code == 422


# GET /api/v1/tenants/


@pytest.mark.integration
async def test_superadmin_sees_all_tenants(
    client: AsyncClient, superadmin_headers, seed_data
):
    resp = await client.get("/api/v1/tenants/", headers=superadmin_headers)
    assert resp.status_code == 200
    slugs = [t["slug"] for t in resp.json()]
    assert "empresa-alpha" in slugs
    assert "empresa-beta" in slugs


async def test_list_tenants_pagination_offset(
    client: AsyncClient, superadmin_headers, seed_data
):
    resp1 = await client.get(
        "/api/v1/tenants/?offset=0&limit=1", headers=superadmin_headers
    )
    resp2 = await client.get(
        "/api/v1/tenants/?offset=1&limit=1", headers=superadmin_headers
    )
    assert resp1.status_code == 200
    assert resp2.status_code == 200
    assert len(resp1.json()) == len(resp2.json()) == 1
    assert resp1.json()[0]["id"] != resp2.json()[0]["id"]


async def test_list_tenants_include_inactive(
    client: AsyncClient, superadmin_headers, seed_data
):
    del_resp = await client.delete(
        f"/api/v1/tenants/{TENANT_B_ID}", headers=superadmin_headers
    )
    assert del_resp.status_code == 204

    resp_active = await client.get(
        "/api/v1/tenants/?include_inactive=false", headers=superadmin_headers
    )
    assert resp_active.status_code == 200
    assert TENANT_B_ID not in [t["id"] for t in resp_active.json()]

    resp_all = await client.get(
        "/api/v1/tenants/?include_inactive=true", headers=superadmin_headers
    )
    assert resp_all.status_code == 200
    by_id = {t["id"]: t for t in resp_all.json()}
    assert TENANT_B_ID in by_id
    assert by_id[TENANT_B_ID]["is_active"] is False


# GET /api/v1/tenants/{tenant_id}


@pytest.mark.integration
async def test_superadmin_can_access_any_tenant_details(
    client: AsyncClient, superadmin_headers, seed_data
):
    resp_a = await client.get(
        f"/api/v1/tenants/{TENANT_A_ID}", headers=superadmin_headers
    )
    resp_b = await client.get(
        f"/api/v1/tenants/{TENANT_B_ID}", headers=superadmin_headers
    )
    assert resp_a.status_code == 200
    assert resp_b.status_code == 200
    assert resp_a.json()["id"] == TENANT_A_ID
    assert resp_b.json()["id"] == TENANT_B_ID


@pytest.mark.parametrize("actor", ["admin", "analyst"])
async def test_admin_and_analyst_read_own_tenant(
    client: AsyncClient, admin_a_headers, analyst_a_headers, seed_data, actor: str
) -> None:
    headers = {"admin": admin_a_headers, "analyst": analyst_a_headers}[actor]
    resp = await client.get(f"/api/v1/tenants/{TENANT_A_ID}", headers=headers)
    assert resp.status_code == 200


@pytest.mark.integration
async def test_rls_admin_a_cannot_access_tenant_b_details(
    client: AsyncClient, admin_a_headers, seed_data
):
    resp = await client.get(f"/api/v1/tenants/{TENANT_B_ID}", headers=admin_a_headers)
    assert (
        resp.status_code == 403
    ), "Cross-tenant tenant access MUST return 403 (unified contract, RK-6)."


async def test_get_tenant_not_found(client: AsyncClient, superadmin_headers, seed_data):
    resp = await client.get(
        "/api/v1/tenants/00000000-0000-0000-0000-000000000000",
        headers=superadmin_headers,
    )
    assert resp.status_code == 404


# PATCH /api/v1/tenants/{tenant_id}


async def test_update_tenant_superadmin_ok(
    client: AsyncClient, superadmin_headers, seed_data
):
    resp = await client.patch(
        f"/api/v1/tenants/{TENANT_A_ID}",
        json={"plan": "enterprise", "max_assets": 500},
        headers=superadmin_headers,
    )
    assert resp.status_code == 200
    assert resp.json()["plan"] == "enterprise"
    assert resp.json()["max_assets"] == 500


async def test_update_tenant_not_found(
    client: AsyncClient, superadmin_headers, seed_data
):
    resp = await client.patch(
        "/api/v1/tenants/00000000-0000-0000-0000-000000000000",
        json={"plan": "pro"},
        headers=superadmin_headers,
    )
    assert resp.status_code == 404


@pytest.mark.integration
async def test_update_plan_updates_max_assets(
    client: AsyncClient, superadmin_headers, seed_data
):
    resp = await client.get(
        f"/api/v1/tenants/{TENANT_A_ID}", headers=superadmin_headers
    )
    assert resp.status_code == 200
    assert resp.json()["plan"] == "starter"
    assert resp.json()["max_assets"] == 50

    resp = await client.patch(
        f"/api/v1/tenants/{TENANT_A_ID}",
        json={"plan": "enterprise"},
        headers=superadmin_headers,
    )
    assert resp.status_code == 200
    assert resp.json()["plan"] == "enterprise"
    assert resp.json()["max_assets"] == 500


@pytest.mark.integration
async def test_update_plan_free_sets_max_assets_10(
    client: AsyncClient, superadmin_headers, seed_data
):
    resp = await client.patch(
        f"/api/v1/tenants/{TENANT_A_ID}",
        json={"plan": "free"},
        headers=superadmin_headers,
    )
    assert resp.status_code == 200
    assert resp.json()["plan"] == "free"
    assert resp.json()["max_assets"] == 10


@pytest.mark.integration
async def test_update_plan_pro_sets_max_assets_100(
    client: AsyncClient, superadmin_headers, seed_data
):
    resp = await client.patch(
        f"/api/v1/tenants/{TENANT_A_ID}",
        json={"plan": "pro"},
        headers=superadmin_headers,
    )
    assert resp.status_code == 200
    assert resp.json()["plan"] == "pro"
    assert resp.json()["max_assets"] == 100


@pytest.mark.integration
async def test_update_plan_preserves_explicit_max_assets_within_limit(
    client: AsyncClient, superadmin_headers, seed_data
):
    resp = await client.patch(
        f"/api/v1/tenants/{TENANT_A_ID}",
        json={"plan": "enterprise", "max_assets": 400},
        headers=superadmin_headers,
    )
    assert resp.status_code == 200
    assert resp.json()["plan"] == "enterprise"
    assert resp.json()["max_assets"] == 400


@pytest.mark.integration
async def test_update_plan_rejects_max_assets_exceeding_plan_limit(
    client: AsyncClient, superadmin_headers, seed_data
):
    resp = await client.patch(
        f"/api/v1/tenants/{TENANT_A_ID}",
        json={"plan": "enterprise", "max_assets": 750},
        headers=superadmin_headers,
    )
    assert resp.status_code == 422


@pytest.mark.integration
async def test_tenant_plan_upgrade_downgrade_flow(
    client: AsyncClient, superadmin_headers, seed_data
):
    resp = await client.post(
        "/api/v1/tenants/",
        json={"name": "Plan Test", "slug": "plan-test", "plan": "free"},
        headers=superadmin_headers,
    )
    assert resp.status_code == 201
    assert resp.json()["max_assets"] == 10
    tenant_id = resp.json()["id"]

    for plan, max_assets in [("pro", 100), ("enterprise", 500), ("starter", 25)]:
        resp = await client.patch(
            f"/api/v1/tenants/{tenant_id}",
            json={"plan": plan},
            headers=superadmin_headers,
        )
        assert resp.status_code == 200
        assert resp.json()["max_assets"] == max_assets


# DELETE /api/v1/tenants/{tenant_id}


@pytest.mark.integration
async def test_deactivate_tenant_cascades_to_users(
    client: AsyncClient, superadmin_headers, seed_data
):
    resp = await client.get(f"/api/v1/users/{ADMIN_B_ID}", headers=superadmin_headers)
    assert resp.status_code == 200
    assert resp.json()["is_active"] is True

    resp = await client.delete(
        f"/api/v1/tenants/{TENANT_B_ID}", headers=superadmin_headers
    )
    assert resp.status_code == 204

    resp = await client.get(
        f"/api/v1/tenants/{TENANT_B_ID}", headers=superadmin_headers
    )
    assert resp.status_code == 200
    assert resp.json()["is_active"] is False

    resp = await client.get(f"/api/v1/users/{ADMIN_B_ID}", headers=superadmin_headers)
    assert resp.status_code == 200
    assert resp.json()["is_active"] is False


async def test_deactivate_tenant_not_found(
    client: AsyncClient, superadmin_headers, seed_data
):
    resp = await client.delete(
        "/api/v1/tenants/00000000-0000-0000-0000-000000000000",
        headers=superadmin_headers,
    )
    assert resp.status_code == 404


async def test_deactivate_already_inactive_tenant(
    client: AsyncClient, superadmin_headers, seed_data
):
    await client.delete(f"/api/v1/tenants/{TENANT_B_ID}", headers=superadmin_headers)
    resp = await client.delete(
        f"/api/v1/tenants/{TENANT_B_ID}", headers=superadmin_headers
    )
    assert resp.status_code == 409


@pytest.mark.integration
async def test_deactivated_tenant_users_cannot_login(
    client: AsyncClient, superadmin_headers, seed_data
):
    resp = await client.delete(
        f"/api/v1/tenants/{TENANT_B_ID}", headers=superadmin_headers
    )
    assert resp.status_code == 204
    resp = await client.post(
        "/api/v1/auth/login",
        json={"email": "admin@beta.test", "password": "AdminBeta123!"},
    )
    assert resp.status_code == 401


@pytest.mark.integration
async def test_deactivated_tenant_users_tokens_revoked(
    client: AsyncClient, admin_b_headers, superadmin_headers, seed_data
):
    resp = await client.get("/api/v1/users/me", headers=admin_b_headers)
    assert resp.status_code == 200
    resp = await client.delete(
        f"/api/v1/tenants/{TENANT_B_ID}", headers=superadmin_headers
    )
    assert resp.status_code == 204
    resp = await client.get("/api/v1/users/me", headers=admin_b_headers)
    assert resp.status_code == 401


@pytest.mark.integration
async def test_complete_tenant_lifecycle(
    client: AsyncClient, superadmin_headers, seed_data
):
    """The tenant and all three user roles remain stored but inactive after deletion."""
    resp = await client.post(
        "/api/v1/tenants/",
        json={"name": "Test Corp", "slug": "test-corp", "plan": "pro"},
        headers=superadmin_headers,
    )
    assert resp.status_code == 201
    tenant_id = resp.json()["id"]
    assert resp.json()["max_assets"] == 100

    users = []
    for role in ["admin", "analyst", "viewer"]:
        resp = await client.post(
            "/api/v1/users/",
            json={
                "email": f"{role}@testcorp.test",
                "password": "Password123!",
                "full_name": f"Test {role.title()}",
                "role": role,
                "tenant_id": tenant_id,
            },
            headers=superadmin_headers,
        )
        assert resp.status_code == 201, f"Error creando usuario {role}"
        users.append(resp.json()["id"])

    for user_id in users:
        resp = await client.get(f"/api/v1/users/{user_id}", headers=superadmin_headers)
        assert resp.status_code == 200
        assert resp.json()["is_active"] is True

    resp = await client.delete(
        f"/api/v1/tenants/{tenant_id}", headers=superadmin_headers
    )
    assert resp.status_code == 204

    for user_id in users:
        resp = await client.get(f"/api/v1/users/{user_id}", headers=superadmin_headers)
        assert resp.status_code == 200
        assert (
            resp.json()["is_active"] is False
        ), f"Usuario {user_id} debería estar inactivo"
        assert resp.json()["tenant_id"] == tenant_id

    resp = await client.post(
        "/api/v1/auth/login",
        json={"email": "admin@testcorp.test", "password": "Password123!"},
    )
    assert resp.status_code == 401


# Cross-tenant user visibility under the tenant context


@pytest.mark.integration
async def test_rls_admin_a_cannot_see_tenant_b_users_in_list(
    client: AsyncClient, admin_a_headers, seed_data
):
    resp = await client.get("/api/v1/users/", headers=admin_a_headers)
    assert resp.status_code == 200
    users = resp.json()
    for user in users:
        assert user["tenant_id"] == TENANT_A_ID
    assert ADMIN_B_ID not in [user["id"] for user in users]


@pytest.mark.integration
async def test_rls_admin_a_query_params_cannot_bypass_isolation(
    client: AsyncClient, admin_a_headers, seed_data
):
    resp = await client.get(
        f"/api/v1/users/?tenant_id={TENANT_B_ID}", headers=admin_a_headers
    )
    assert resp.status_code == 403


@pytest.mark.integration
async def test_superadmin_sees_all_users_across_tenants(
    client: AsyncClient, superadmin_headers, seed_data
):
    resp = await client.get("/api/v1/users/", headers=superadmin_headers)
    assert resp.status_code == 200
    user_ids = [user["id"] for user in resp.json()]
    assert ADMIN_A_ID in user_ids
    assert ADMIN_B_ID in user_ids
    assert SUPERADMIN_ID in user_ids


@pytest.mark.integration
async def test_superadmin_can_filter_users_by_tenant(
    client: AsyncClient, superadmin_headers, seed_data
):
    resp = await client.get(
        f"/api/v1/users/?tenant_id={TENANT_B_ID}", headers=superadmin_headers
    )
    assert resp.status_code == 200
    for user in resp.json():
        assert user["tenant_id"] == TENANT_B_ID


@pytest.mark.integration
async def test_cross_tenant_isolation_complete(
    client: AsyncClient, admin_a_headers, admin_b_headers, seed_data
):
    resp_a = await client.get("/api/v1/users/", headers=admin_a_headers)
    assert resp_a.status_code == 200
    users_a = {user["id"] for user in resp_a.json()}

    resp_b = await client.get("/api/v1/users/", headers=admin_b_headers)
    assert resp_b.status_code == 200
    users_b = {user["id"] for user in resp_b.json()}

    intersection = users_a & users_b
    assert len(intersection) == 0, f"Usuarios en común detectados: {intersection}"

    resp = await client.get(f"/api/v1/users/{ADMIN_B_ID}", headers=admin_a_headers)
    assert resp.status_code == 403

    resp = await client.get(f"/api/v1/tenants/{TENANT_A_ID}", headers=admin_b_headers)
    assert resp.status_code == 403
