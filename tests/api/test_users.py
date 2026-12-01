from __future__ import annotations

from uuid import uuid4

import pytest
from httpx import AsyncClient

from tests.conftest import (
    ADMIN_A_ID,
    ADMIN_B_ID,
    ANALYST_A_ID,
    SUPERADMIN_ID,
    TENANT_A_ID,
    TENANT_B_ID,
    VIEWER_A_ID,
)


# GET /api/v1/users/me


async def test_get_me_superadmin(client: AsyncClient, superadmin_headers, seed_data):
    resp = await client.get("/api/v1/users/me", headers=superadmin_headers)
    assert resp.status_code == 200
    data = resp.json()
    assert data["id"] == SUPERADMIN_ID
    assert data["is_superadmin"] is True
    assert data["tenant_id"] is None


async def test_get_me_admin(client: AsyncClient, admin_a_headers, seed_data):
    resp = await client.get("/api/v1/users/me", headers=admin_a_headers)
    assert resp.status_code == 200
    assert resp.json()["id"] == ADMIN_A_ID


async def test_get_me_analyst(client: AsyncClient, analyst_a_headers, seed_data):
    resp = await client.get("/api/v1/users/me", headers=analyst_a_headers)
    assert resp.status_code == 200
    assert resp.json()["role"] == "analyst"


async def test_get_me_unauthenticated(client: AsyncClient):
    resp = await client.get("/api/v1/users/me")
    assert resp.status_code == 401


# POST /api/v1/users/


async def test_create_user_admin_ok(client: AsyncClient, admin_a_headers, seed_data):
    resp = await client.post(
        "/api/v1/users/",
        json={
            "email": "nuevo@alpha.test",
            "password": "Password123!",
            "full_name": "Nuevo Analyst",
            "role": "analyst",
            "tenant_id": TENANT_A_ID,
        },
        headers=admin_a_headers,
    )
    assert resp.status_code == 201
    assert resp.json()["email"] == "nuevo@alpha.test"
    assert resp.json()["tenant_id"] == TENANT_A_ID


async def test_create_user_normal_without_tenant_id_rejected(
    client: AsyncClient, superadmin_headers, seed_data
):
    resp = await client.post(
        "/api/v1/users/",
        json={
            "email": "sin_tenant@alpha.test",
            "password": "Password123!",
            "full_name": "Sin Tenant",
            "role": "viewer",
            "tenant_id": None,
        },
        headers=superadmin_headers,
    )
    assert resp.status_code == 422


@pytest.mark.integration
async def test_superadmin_can_create_any_role(
    client: AsyncClient, superadmin_headers, seed_data
):
    """Superadmin puede crear usuarios de cualquier rol."""
    for role in ["viewer", "analyst", "admin"]:
        resp = await client.post(
            "/api/v1/users/",
            json={
                "email": f"super-{role}@test.test",
                "password": "Password123!",
                "full_name": f"Super {role}",
                "role": role,
                "tenant_id": TENANT_A_ID,
            },
            headers=superadmin_headers,
        )
        assert resp.status_code == 201, f"Superadmin deberia poder crear {role}"
        assert resp.json()["role"] == role


@pytest.mark.integration
async def test_post_users_rejects_superadmin_role_at_schema_level(
    client: AsyncClient, superadmin_headers, seed_data
):
    """POST /api/v1/users/ rechaza role='superadmin' en validación de schema (422)."""
    resp = await client.post(
        "/api/v1/users/",
        json={
            "email": "new-superadmin@soc360.test",
            "password": "Password123!",
            "full_name": "New Superadmin",
            "role": "superadmin",
            "tenant_id": None,
            "is_superadmin": True,
        },
        headers=superadmin_headers,
    )
    assert resp.status_code == 422


@pytest.mark.integration
async def test_admin_can_create_viewer_analyst_but_not_admin(
    client: AsyncClient, admin_a_headers, seed_data
):
    """Admin puede crear viewer y analyst, pero no otro admin."""
    resp = await client.post(
        "/api/v1/users/",
        json={
            "email": "new-viewer@alpha.test",
            "password": "Password123!",
            "full_name": "New Viewer",
            "role": "viewer",
            "tenant_id": TENANT_A_ID,
        },
        headers=admin_a_headers,
    )
    assert resp.status_code == 201

    resp = await client.post(
        "/api/v1/users/",
        json={
            "email": "new-analyst@alpha.test",
            "password": "Password123!",
            "full_name": "New Analyst",
            "role": "analyst",
            "tenant_id": TENANT_A_ID,
        },
        headers=admin_a_headers,
    )
    assert resp.status_code == 201

    resp = await client.post(
        "/api/v1/users/",
        json={
            "email": "new-admin@alpha.test",
            "password": "Password123!",
            "full_name": "New Admin",
            "role": "admin",
            "tenant_id": TENANT_A_ID,
        },
        headers=admin_a_headers,
    )
    assert resp.status_code == 403


@pytest.mark.integration
async def test_admin_cannot_create_superadmin(
    client: AsyncClient, admin_a_headers, seed_data
):
    """Admin cannot create a superadmin through the public user endpoint."""
    resp = await client.post(
        "/api/v1/users/",
        json={
            "email": "fake-super@alpha.test",
            "password": "Password123!",
            "full_name": "Fake Super",
            "role": "superadmin",
            "tenant_id": None,
            "is_superadmin": True,
        },
        headers=admin_a_headers,
    )
    assert resp.status_code == 422


@pytest.mark.integration
async def test_analyst_cannot_create_any_user(
    client: AsyncClient, analyst_a_headers, seed_data
):
    """Analyst no puede crear usuarios de ningun tipo."""
    for role in ["viewer", "analyst", "admin"]:
        resp = await client.post(
            "/api/v1/users/",
            json={
                "email": f"analyst-tries-{role}@alpha.test",
                "password": "Password123!",
                "full_name": f"Test {role}",
                "role": role,
                "tenant_id": TENANT_A_ID,
            },
            headers=analyst_a_headers,
        )
        assert resp.status_code == 403


@pytest.mark.integration
async def test_viewer_cannot_create_any_user(
    client: AsyncClient, viewer_a_headers, seed_data
):
    """Viewer no puede crear usuarios de ningun tipo."""
    for role in ["viewer", "analyst", "admin"]:
        resp = await client.post(
            "/api/v1/users/",
            json={
                "email": f"viewer-tries-{role}@alpha.test",
                "password": "Password123!",
                "full_name": f"Test {role}",
                "role": role,
                "tenant_id": TENANT_A_ID,
            },
            headers=viewer_a_headers,
        )
        assert resp.status_code == 403


@pytest.mark.integration
async def test_admin_cannot_create_ingestor(
    client: AsyncClient, admin_a_headers, seed_data
):
    """El rol ingestor eliminado es rechazado con 422."""
    resp = await client.post(
        "/api/v1/users/",
        json={
            "email": "new-ingestor@alpha.test",
            "password": "Password123!",
            "full_name": "New Ingestor",
            "role": "ingestor",
            "tenant_id": TENANT_A_ID,
        },
        headers=admin_a_headers,
    )
    assert resp.status_code == 422


@pytest.mark.integration
async def test_hierarchy_enforcement_complete(
    client: AsyncClient,
    superadmin_headers,
    admin_a_headers,
    analyst_a_headers,
    viewer_a_headers,
    seed_data,
):
    """Verificacion completa de la jerarquia de roles."""
    # Superadmin creation is internal-only and rejected at schema validation.
    assert await _can_create_user(client, superadmin_headers, "superadmin") is False
    assert await _can_create_user(client, superadmin_headers, "admin") is True
    assert await _can_create_user(client, superadmin_headers, "analyst") is True

    assert await _can_create_user(client, admin_a_headers, "admin") is False
    assert await _can_create_user(client, admin_a_headers, "analyst") is True
    assert await _can_create_user(client, admin_a_headers, "viewer") is True

    assert await _can_create_user(client, analyst_a_headers, "viewer") is False
    assert await _can_create_user(client, analyst_a_headers, "analyst") is False

    assert await _can_create_user(client, viewer_a_headers, "viewer") is False


async def _can_create_user(
    client: AsyncClient, headers: dict[str, str], role: str
) -> bool:
    unique_id = str(uuid4())[:8]
    resp = await client.post(
        "/api/v1/users/",
        json={
            "email": f"test-{role}-{unique_id}@test.test",
            "password": "Password123!",
            "full_name": f"Test {role}",
            "role": role,
            "tenant_id": TENANT_A_ID,
        },
        headers=headers,
    )
    return resp.status_code == 201


@pytest.mark.integration
async def test_role_hierarchy_edge_cases(
    client: AsyncClient, admin_a_headers, superadmin_headers, seed_data
):
    """Casos borde de la jerarquia de roles."""
    resp = await client.post(
        "/api/v1/users/",
        json={
            "email": "another-analyst@alpha.test",
            "password": "Password123!",
            "full_name": "Another Analyst",
            "role": "analyst",
            "tenant_id": TENANT_A_ID,
        },
        headers=admin_a_headers,
    )
    assert resp.status_code == 201


@pytest.mark.integration
async def test_cross_tenant_user_creation_prevention(
    client: AsyncClient, admin_a_headers, seed_data
):
    """Prevencion completa de creacion cross-tenant."""
    resp = await client.post(
        "/api/v1/users/",
        json={
            "email": "intruso@beta.test",
            "password": "Password123!",
            "full_name": "Intruso",
            "role": "viewer",
            "tenant_id": TENANT_B_ID,
        },
        headers=admin_a_headers,
    )
    assert resp.status_code == 403


@pytest.mark.integration
async def test_email_unique_globally_returns_409(
    client: AsyncClient, admin_a_headers, admin_b_headers, seed_data
):
    """El email es único globalmente, no solo por tenant."""
    resp = await client.post(
        "/api/v1/users/",
        json={
            "email": "duplicate@test.test",
            "password": "Password123!",
            "full_name": "Duplicate Email User A",
            "role": "viewer",
            "tenant_id": TENANT_A_ID,
        },
        headers=admin_a_headers,
    )
    assert resp.status_code == 201, "Primer usuario con email debería crearse"

    resp = await client.post(
        "/api/v1/users/",
        json={
            "email": "duplicate@test.test",
            "password": "Password123!",
            "full_name": "Duplicate Email User A2",
            "role": "viewer",
            "tenant_id": TENANT_A_ID,
        },
        headers=admin_a_headers,
    )
    assert resp.status_code == 409, "Email duplicado en mismo tenant debería dar 409"

    resp = await client.post(
        "/api/v1/users/",
        json={
            "email": "duplicate@test.test",
            "password": "Password123!",
            "full_name": "Duplicate Email User B",
            "role": "viewer",
            "tenant_id": TENANT_B_ID,
        },
        headers=admin_b_headers,
    )
    assert (
        resp.status_code == 409
    ), "Email duplicado en otro tenant debería dar 409 (email es único global)"


# GET /api/v1/users/


async def test_list_users_analyst_forbidden(
    client: AsyncClient, analyst_a_headers, seed_data
):
    resp = await client.get("/api/v1/users/", headers=analyst_a_headers)
    assert resp.status_code == 403


async def test_list_users_pagination(client: AsyncClient, admin_a_headers, seed_data):
    resp = await client.get("/api/v1/users/?limit=1&offset=0", headers=admin_a_headers)
    assert resp.status_code == 200
    assert len(resp.json()) == 1


async def test_list_users_unauthenticated(client: AsyncClient):
    resp = await client.get("/api/v1/users/")
    assert resp.status_code == 401


# GET /api/v1/users/{user_id}


async def test_get_user_self(client: AsyncClient, analyst_a_headers, seed_data):
    resp = await client.get(f"/api/v1/users/{ANALYST_A_ID}", headers=analyst_a_headers)
    assert resp.status_code == 200
    assert resp.json()["id"] == ANALYST_A_ID


async def test_get_user_admin_sees_own_tenant(
    client: AsyncClient, admin_a_headers, seed_data
):
    resp = await client.get(f"/api/v1/users/{ANALYST_A_ID}", headers=admin_a_headers)
    assert resp.status_code == 200


async def test_get_user_superadmin_any_tenant(
    client: AsyncClient, superadmin_headers, seed_data
):
    resp = await client.get(f"/api/v1/users/{ADMIN_B_ID}", headers=superadmin_headers)
    assert resp.status_code == 200


async def test_get_user_not_found(client: AsyncClient, superadmin_headers, seed_data):
    resp = await client.get(
        "/api/v1/users/00000000-0000-0000-0000-000000000000",
        headers=superadmin_headers,
    )
    assert resp.status_code == 404


async def test_get_user_viewer_cannot_see_other_user(
    client: AsyncClient, viewer_a_headers, seed_data
):
    resp = await client.get(f"/api/v1/users/{ANALYST_A_ID}", headers=viewer_a_headers)
    assert resp.status_code == 403


async def test_get_user_unauthenticated(client: AsyncClient):
    resp = await client.get(f"/api/v1/users/{ANALYST_A_ID}")
    assert resp.status_code == 401


# PATCH /api/v1/users/{user_id}


@pytest.mark.integration
async def test_user_can_update_own_name(
    client: AsyncClient, analyst_a_headers, seed_data
):
    resp = await client.patch(
        f"/api/v1/users/{ANALYST_A_ID}",
        json={"full_name": "Analyst Actualizado"},
        headers=analyst_a_headers,
    )
    assert resp.status_code == 200
    assert resp.json()["full_name"] == "Analyst Actualizado"


@pytest.mark.integration
async def test_user_can_update_own_email(
    client: AsyncClient, analyst_a_headers, seed_data
):
    resp = await client.patch(
        f"/api/v1/users/{ANALYST_A_ID}",
        json={"email": "analyst-nuevo@alpha.test"},
        headers=analyst_a_headers,
    )
    assert resp.status_code == 200
    assert resp.json()["email"] == "analyst-nuevo@alpha.test"


@pytest.mark.integration
async def test_user_cannot_change_own_role(
    client: AsyncClient, analyst_a_headers, seed_data
):
    resp = await client.patch(
        f"/api/v1/users/{ANALYST_A_ID}",
        json={"role": "admin"},
        headers=analyst_a_headers,
    )
    assert resp.status_code == 403


@pytest.mark.integration
async def test_user_cannot_deactivate_self(
    client: AsyncClient, analyst_a_headers, seed_data
):
    resp = await client.patch(
        f"/api/v1/users/{ANALYST_A_ID}",
        json={"is_active": False},
        headers=analyst_a_headers,
    )
    assert resp.status_code == 403


async def test_patch_user_admin_updates_own_tenant_user(
    client: AsyncClient, admin_a_headers, seed_data
):
    resp = await client.patch(
        f"/api/v1/users/{ANALYST_A_ID}",
        json={"full_name": "Analyst Actualizado"},
        headers=admin_a_headers,
    )
    assert resp.status_code == 200


@pytest.mark.integration
async def test_admin_cannot_promote_analyst_to_admin(
    client: AsyncClient, admin_a_headers, seed_data
):
    resp = await client.patch(
        f"/api/v1/users/{ANALYST_A_ID}",
        json={"role": "admin"},
        headers=admin_a_headers,
    )
    assert resp.status_code == 403


@pytest.mark.integration
async def test_admin_can_promote_viewer_to_analyst(
    client: AsyncClient, admin_a_headers, seed_data
):
    resp = await client.patch(
        f"/api/v1/users/{VIEWER_A_ID}",
        json={"role": "analyst"},
        headers=admin_a_headers,
    )
    assert (
        resp.status_code == 200
    ), f"Admin debe poder promover viewer→analyst, got {resp.status_code}: {resp.text}"
    assert resp.json()["role"] == "analyst"


async def test_patch_superadmin_cannot_self_deactivate(
    client: AsyncClient, superadmin_headers, seed_data
):
    resp = await client.patch(
        f"/api/v1/users/{SUPERADMIN_ID}",
        json={"is_active": False},
        headers=superadmin_headers,
    )
    assert resp.status_code == 409


async def test_patch_user_role_superadmin_rejected_by_schema(
    client: AsyncClient, superadmin_headers, seed_data
):
    resp = await client.patch(
        f"/api/v1/users/{ANALYST_A_ID}",
        json={"role": "superadmin"},
        headers=superadmin_headers,
    )
    assert resp.status_code == 422


async def test_patch_user_not_found(client: AsyncClient, superadmin_headers, seed_data):
    resp = await client.patch(
        "/api/v1/users/00000000-0000-0000-0000-000000000000",
        json={"full_name": "Ghost"},
        headers=superadmin_headers,
    )
    assert resp.status_code == 404


@pytest.mark.integration
async def test_admin_cannot_deactivate_another_admin_via_patch(
    client: AsyncClient, admin_a_headers, superadmin_headers, seed_data
):
    """Admin no puede desactivar a otro admin del mismo tenant via PATCH."""
    resp = await client.post(
        "/api/v1/users/",
        json={
            "email": "second-admin@alpha.test",
            "password": "Password123!",
            "full_name": "Second Admin",
            "role": "admin",
            "tenant_id": TENANT_A_ID,
        },
        headers=superadmin_headers,
    )
    assert resp.status_code == 201
    second_admin_id = resp.json()["id"]
    assert resp.json()["role"] == "admin"

    resp = await client.patch(
        f"/api/v1/users/{second_admin_id}",
        json={"is_active": False},
        headers=admin_a_headers,
    )
    assert resp.status_code == 403, (
        f"Admin no deberia poder desactivar a otro admin via PATCH. "
        f"Got {resp.status_code}: {resp.text}"
    )


@pytest.mark.integration
async def test_admin_cannot_deactivate_superadmin_via_patch(
    client: AsyncClient, admin_a_headers, seed_data
):
    resp = await client.patch(
        f"/api/v1/users/{SUPERADMIN_ID}",
        json={"is_active": False},
        headers=admin_a_headers,
    )
    assert resp.status_code == 403, (
        f"Admin no deberia poder desactivar superadmin via PATCH. "
        f"Got {resp.status_code}: {resp.text}"
    )


@pytest.mark.integration
async def test_admin_can_deactivate_analyst_via_patch(
    client: AsyncClient, admin_a_headers, seed_data
):
    resp = await client.patch(
        f"/api/v1/users/{ANALYST_A_ID}",
        json={"is_active": False},
        headers=admin_a_headers,
    )
    assert resp.status_code == 200, (
        f"Admin debe poder desactivar analyst via PATCH. "
        f"Got {resp.status_code}: {resp.text}"
    )
    assert resp.json()["is_active"] is False


@pytest.mark.integration
async def test_mass_assignment_rejected(
    client: AsyncClient, admin_a_headers, seed_data
):
    """Campos no permitidos en PATCH son ignorados (no se aplica mass assignment)."""
    resp = await client.get(f"/api/v1/users/{ANALYST_A_ID}", headers=admin_a_headers)
    assert resp.status_code == 200
    assert (
        resp.json()["is_superadmin"] is False
    ), "Analyst no debería ser superadmin inicialmente"

    # El contrato que se comprueba es que el campo no se aplique.
    await client.patch(
        f"/api/v1/users/{ANALYST_A_ID}",
        json={"is_superadmin": True},
        headers=admin_a_headers,
    )

    resp = await client.get(f"/api/v1/users/{ANALYST_A_ID}", headers=admin_a_headers)
    assert resp.status_code == 200
    assert (
        resp.json()["is_superadmin"] is False
    ), "El campo is_superadmin no debería haberse aplicado"


# DELETE /api/v1/users/{user_id}


async def test_deactivate_user_admin_ok(
    client: AsyncClient, admin_a_headers, seed_data
):
    resp = await client.delete(f"/api/v1/users/{VIEWER_A_ID}", headers=admin_a_headers)
    assert resp.status_code == 204


@pytest.mark.integration
async def test_user_self_deactivate_via_delete_forbidden(
    client: AsyncClient, admin_a_headers, seed_data
):
    # An analyst would get 403 from the role check before reaching the self-delete check.
    resp = await client.delete(f"/api/v1/users/{ADMIN_A_ID}", headers=admin_a_headers)
    assert (
        resp.status_code == 409
    ), f"Self-delete debe devolver 409, got {resp.status_code}: {resp.text}"


async def test_deactivate_user_admin_cannot_deactivate_admin(
    client: AsyncClient, superadmin_headers, admin_a_headers, seed_data
):
    create_resp = await client.post(
        "/api/v1/users/",
        json={
            "email": "admin2@alpha.test",
            "password": "AdminAlpha2123!",
            "full_name": "Admin Alpha 2",
            "role": "admin",
            "tenant_id": TENANT_A_ID,
        },
        headers=superadmin_headers,
    )
    assert create_resp.status_code == 201
    new_admin_id = create_resp.json()["id"]
    resp = await client.delete(f"/api/v1/users/{new_admin_id}", headers=admin_a_headers)
    assert resp.status_code == 403


async def test_deactivate_user_not_found(
    client: AsyncClient, admin_a_headers, seed_data
):
    resp = await client.delete(
        "/api/v1/users/00000000-0000-0000-0000-000000000000",
        headers=admin_a_headers,
    )
    assert resp.status_code == 404


async def test_deactivate_user_analyst_forbidden(
    client: AsyncClient, analyst_a_headers, seed_data
):
    resp = await client.delete(
        f"/api/v1/users/{VIEWER_A_ID}", headers=analyst_a_headers
    )
    assert resp.status_code == 403


async def test_deactivate_user_superadmin_ok(
    client: AsyncClient, superadmin_headers, seed_data
):
    resp = await client.delete(
        f"/api/v1/users/{VIEWER_A_ID}", headers=superadmin_headers
    )
    assert resp.status_code == 204


# Cross-tenant access and user lifecycle


@pytest.mark.integration
async def test_admin_a_never_access_tenant_b_resources(
    client: AsyncClient, admin_a_headers, seed_data
):
    resp = await client.get(f"/api/v1/users/{ADMIN_B_ID}", headers=admin_a_headers)
    assert resp.status_code == 403

    resp = await client.patch(
        f"/api/v1/users/{ADMIN_B_ID}",
        json={"full_name": "Hacked"},
        headers=admin_a_headers,
    )
    assert resp.status_code == 403

    resp = await client.delete(f"/api/v1/users/{ADMIN_B_ID}", headers=admin_a_headers)
    assert resp.status_code == 403

    resp = await client.get(f"/api/v1/tenants/{TENANT_B_ID}", headers=admin_a_headers)
    assert resp.status_code == 403


@pytest.mark.integration
async def test_deactivated_user_cannot_login(
    client: AsyncClient, admin_a_headers, seed_data
):
    for user_id, email, password in (
        (VIEWER_A_ID, "viewer@alpha.test", "ViewerAlpha123!"),
        (ANALYST_A_ID, "analyst@alpha.test", "AnalystAlpha123!"),
    ):
        resp = await client.delete(f"/api/v1/users/{user_id}", headers=admin_a_headers)
        assert resp.status_code == 204

        resp = await client.post(
            "/api/v1/auth/login",
            json={"email": email, "password": password},
        )
        assert resp.status_code == 401


@pytest.mark.integration
async def test_deactivated_user_token_invalidated(
    client: AsyncClient, viewer_a_headers, admin_a_headers, seed_data
):
    resp = await client.get("/api/v1/users/me", headers=viewer_a_headers)
    assert resp.status_code == 200

    resp = await client.delete(f"/api/v1/users/{VIEWER_A_ID}", headers=admin_a_headers)
    assert resp.status_code == 204

    resp = await client.get("/api/v1/users/me", headers=viewer_a_headers)
    assert (
        resp.status_code == 401
    ), "El token debería estar revocado después de desactivar al usuario"


@pytest.mark.integration
async def test_complete_user_lifecycle(client: AsyncClient, admin_a_headers, seed_data):
    """Flujo completo: crear -> actualizar -> desactivar -> verificar."""
    resp = await client.post(
        "/api/v1/users/",
        json={
            "email": "lifecycle@alpha.test",
            "password": "Password123!",
            "full_name": "Lifecycle User",
            "role": "viewer",
            "tenant_id": TENANT_A_ID,
        },
        headers=admin_a_headers,
    )
    assert resp.status_code == 201
    user_id = resp.json()["id"]

    resp = await client.post(
        "/api/v1/auth/login",
        json={"email": "lifecycle@alpha.test", "password": "Password123!"},
    )
    assert resp.status_code == 200
    token = resp.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    resp = await client.patch(
        f"/api/v1/users/{user_id}",
        json={"full_name": "Lifecycle Updated"},
        headers=headers,
    )
    assert resp.status_code == 200

    resp = await client.patch(
        f"/api/v1/users/{user_id}",
        json={"role": "admin"},
        headers=headers,
    )
    assert resp.status_code == 403

    resp = await client.delete(f"/api/v1/users/{user_id}", headers=admin_a_headers)
    assert resp.status_code == 204

    resp = await client.post(
        "/api/v1/auth/login",
        json={"email": "lifecycle@alpha.test", "password": "Password123!"},
    )
    assert resp.status_code == 401
