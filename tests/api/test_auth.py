from __future__ import annotations

import pytest
import pytest_asyncio
from httpx import AsyncClient
from unittest.mock import AsyncMock, patch

from app.core.config import settings
from app.core.redis import get_redis
from app.event_bus import EventBus
from fakeredis.aioredis import FakeRedis
from redis.exceptions import RedisError


@pytest_asyncio.fixture(autouse=True)
async def _clear_login_attempts_before_auth_test(
    client: AsyncClient, request: pytest.FixtureRequest,
):
    """Keep the integration tests' auth Redis lockout state isolated."""
    if request.node.get_closest_marker("integration") is None:
        return

    redis_override = client._transport.app.dependency_overrides[get_redis]
    async for redis in redis_override():
        keys = await redis.keys("login_attempts:*")
        if keys:
            await redis.delete(*keys)
        # Also clear new rate limit keys
        rl_keys = await redis.keys("ratelimit:*")
        if rl_keys:
            await redis.delete(*rl_keys)
        break


# ---------------------------------------------------------------------------
# RATE LIMITING / ACCOUNT LOCKOUT
# ---------------------------------------------------------------------------

@pytest.mark.integration
async def test_account_lockout_after_10_failed_attempts(client: AsyncClient, seed_data):
    """Después de 10 intentos fallidos de login, la cuenta se bloquea con 401 público.

    Internamente el lockout se rastrea (Redis) pero el response público es 401
    genérico para no revelar que la cuenta existe.
    """
    # 10 intentos fallidos
    for i in range(10):
        resp = await client.post(
            "/api/v1/auth/login",
            json={"email": "admin@alpha.test", "password": f"WrongPassword{i}!"},
        )
        assert resp.status_code == 401, f"Intento {i+1} debería fallar con 401"

    # El intento 11 con la contraseña CORRECTA debe ser rechazado con 401 genérico
    resp = await client.post(
        "/api/v1/auth/login",
        json={"email": "admin@alpha.test", "password": "AdminAlpha123!"},
    )
    assert resp.status_code == 401, "Lockout debe bloquear incluso contraseña correcta con 401 público"
    # El mensaje debe ser genérico — no revela lockout
    assert "bloqueada" not in resp.json()["detail"].lower()
    assert "429" not in resp.json()["detail"]


@pytest.mark.integration
async def test_account_lockout_reset_after_successful_login(client: AsyncClient, seed_data):
    """Después de login exitoso, el contador de intentos fallidos se resetea."""
    # 4 intentos fallidos (por debajo del umbral de 5)
    for i in range(4):
        resp = await client.post(
            "/api/v1/auth/login",
            json={"email": "admin@alpha.test", "password": f"WrongPassword{i}!"},
        )
        assert resp.status_code == 401

    # Login exitoso resetea el contador
    resp = await client.post(
        "/api/v1/auth/login",
        json={"email": "admin@alpha.test", "password": "AdminAlpha123!"},
    )
    assert resp.status_code == 200, "El login exitoso debería funcionar y resetear el contador"

    # 4 fallos más + contraseña correcta → debe dar 200 (si no se reseteó, ya estaría bloqueado)
    for i in range(4):
        resp = await client.post(
            "/api/v1/auth/login",
            json={"email": "admin@alpha.test", "password": f"WrongAfterReset{i}!"},
        )
        assert resp.status_code == 401

    resp = await client.post(
        "/api/v1/auth/login",
        json={"email": "admin@alpha.test", "password": "AdminAlpha123!"},
    )
    assert resp.status_code == 200, "Tras reset, 4 fallos no deben disparar lockout"

    # Ahora 10 fallos seguidos sí bloquean incluso la contraseña correcta
    for i in range(10):
        resp = await client.post(
            "/api/v1/auth/login",
            json={"email": "admin@alpha.test", "password": f"WrongLock{i}!"},
        )
        assert resp.status_code == 401

    resp = await client.post(
        "/api/v1/auth/login",
        json={"email": "admin@alpha.test", "password": "AdminAlpha123!"},
    )
    assert resp.status_code == 401, "Lockout debe devolver 401 público incluso con contraseña correcta"
    assert "bloqueada" not in resp.json()["detail"].lower()


# ---------------------------------------------------------------------------
# LOGIN ENUMERATION RESISTANCE (#19)
# ---------------------------------------------------------------------------

@pytest.mark.integration
async def test_login_unknown_user_returns_401_generic_message(client: AsyncClient, seed_data):
    """Email que no existe devuelve 401 con mensaje genérico no-enumerante."""
    resp = await client.post(
        "/api/v1/auth/login",
        json={"email": "noexiste@test.test", "password": "AnyPassword123!"},
    )
    assert resp.status_code == 401
    # El mensaje no debe revelar si el usuario existe o no
    detail = resp.json()["detail"].lower()
    assert "no existe" not in detail
    assert "no encontrado" not in detail
    assert "not found" not in detail
    assert "locked" not in detail
    assert "bloqueada" not in detail


@pytest.mark.integration
async def test_login_wrong_password_returns_same_401_as_unknown_user(client: AsyncClient, seed_data):
    """Password incorrecto devuelve el MISMO 401 que usuario desconocido.

    Un atacante no puede distinguir.
    """
    # Caso A: usuario desconocido
    resp_unknown = await client.post(
        "/api/v1/auth/login",
        json={"email": "noexiste@test.test", "password": "WrongPass!"},
    )
    assert resp_unknown.status_code == 401
    detail_unknown = resp_unknown.json()["detail"]

    # Caso B: password incorrecto (usuario existe)
    resp_wrong = await client.post(
        "/api/v1/auth/login",
        json={"email": "admin@alpha.test", "password": "WrongPassword!"},
    )
    assert resp_wrong.status_code == 401
    detail_wrong = resp_wrong.json()["detail"]

    # Deben ser IDENTICOS
    assert detail_unknown == detail_wrong, \
        f"Unknown user and wrong password must return identical body. Got: {detail_unknown!r} vs {detail_wrong!r}"


@pytest.mark.integration
async def test_login_locked_account_returns_same_401_as_unknown_user(client: AsyncClient, seed_data):
    """Cuenta bloqueada devuelve el MISMO 401 que usuario desconocido.

    El 429 delata que la cuenta existe y está bloqueada.
    Por eso se возвращает 401 genérico.
    """
    # Trigger lockout: 10 intentos fallidos
    for i in range(10):
        await client.post(
            "/api/v1/auth/login",
            json={"email": "analyst@alpha.test", "password": f"BadPass{i}!"},
        )

    # Caso A: usuario desconocido (para comparar)
    resp_unknown = await client.post(
        "/api/v1/auth/login",
        json={"email": "noexiste@test.test", "password": "WrongPass!"},
    )
    assert resp_unknown.status_code == 401
    detail_unknown = resp_unknown.json()["detail"]

    # Caso B: cuenta bloqueada (intento 11 con contraseña CORRECTA)
    resp_locked = await client.post(
        "/api/v1/auth/login",
        json={"email": "analyst@alpha.test", "password": "AnalystAlpha123!"},
    )
    assert resp_locked.status_code == 401, "Lockout debe retornar 401 público incluso con contraseña correcta"
    detail_locked = resp_locked.json()["detail"]

    # Deben ser IDENTICOS
    assert detail_unknown == detail_locked, \
        f"Unknown user and locked account must return identical body. Got: {detail_unknown!r} vs {detail_locked!r}"
    # No debe revelar lockout
    assert "bloqueada" not in detail_locked.lower()
    assert "locked" not in detail_locked.lower()


@pytest.mark.integration
async def test_login_all_three_failures_identical_401(client: AsyncClient, seed_data):
    """Unknown user, wrong password, locked account → mismo {status_code, detail}.

    Este es el test de enumeración resistencia más estricto:
    todas las respuestas públicas deben ser indistinguibles.
    """
    # Trigger lockout en analyst@alpha.test
    for i in range(10):
        await client.post(
            "/api/v1/auth/login",
            json={"email": "analyst@alpha.test", "password": f"BadPass{i}!"},
        )

    # Caso 1: usuario desconocido
    r1 = await client.post(
        "/api/v1/auth/login",
        json={"email": "noexiste@test.test", "password": "WrongPass!"},
    )
    # Caso 2: password incorrecto
    r2 = await client.post(
        "/api/v1/auth/login",
        json={"email": "admin@alpha.test", "password": "WrongPassword!"},
    )
    # Caso 3: cuenta bloqueada (con contraseña CORRECTA para demostrar lockout real)
    r3 = await client.post(
        "/api/v1/auth/login",
        json={"email": "analyst@alpha.test", "password": "AnalystAlpha123!"},
    )

    assert r1.status_code == r2.status_code == r3.status_code == 401
    assert r1.json()["detail"] == r2.json()["detail"] == r3.json()["detail"], \
        f"All three must return identical body. Got: {r1.json()['detail']!r}, {r2.json()['detail']!r}, {r3.json()['detail']!r}"


@pytest.mark.integration
async def test_login_inactive_user_returns_401(client: AsyncClient, seed_data):
    """Un usuario inactivo no puede loguear, recibe 401."""
    # Primero desactivamos al viewer
    login = await client.post(
        "/api/v1/auth/login",
        json={"email": "admin@alpha.test", "password": "AdminAlpha123!"},
    )
    assert login.status_code == 200
    token = login.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}
    
    # Desactivamos viewer_a
    from tests.conftest import VIEWER_A_ID
    resp = await client.delete(f"/api/v1/users/{VIEWER_A_ID}", headers=headers)
    assert resp.status_code == 204
    
    # Intentamos loguear con viewer_a desactivado
    resp = await client.post(
        "/api/v1/auth/login",
        json={"email": "viewer@alpha.test", "password": "ViewerAlpha123!"},
    )
    assert resp.status_code == 401, "Usuario inactivo no debería poder loguear"


# ---------------------------------------------------------------------------
# REAL-PATH LOGIN SUCCESS (fix #183 — over-mocking)
# ---------------------------------------------------------------------------

@pytest.mark.integration
async def test_regular_user_login_real_path_updates_state_publishes_event_and_rotates_refresh(
    client: AsyncClient, seed_data, db_session,
):
    """Real-path login: updates last_login_at, publishes auth.login event, rotates refresh.

    Replaces the over-mocked test_login_success with a true integration test
    that exercises the real router, service, DB, token/cookie path, and event bus.
    Only get_event_bus is patched so the published event can be observed on a
    local FakeRedis without reaching external Redis.
    """
    user = seed_data["viewer_a"]
    previous_last_login_at = user.last_login_at

    fake_redis = FakeRedis()
    try:
        with patch("app.modules.auth.service.get_event_bus") as mock_get_bus:
            mock_get_bus.return_value = EventBus(fake_redis)

            resp = await client.post(
                "/api/v1/auth/login",
                json={"email": "viewer@alpha.test", "password": "ViewerAlpha123!"},
            )

        # --- Assert login success ---
        assert resp.status_code == 200, f"Login failed: {resp.text}"
        body = resp.json()
        assert body["access_token"], "access_token must be non-empty"
        refresh_cookie = client.cookies.get("refresh_token")
        assert refresh_cookie, "refresh_token cookie must be set"

        # --- Assert last_login_at updated ---
        await db_session.refresh(user)
        assert user.last_login_at is not None, "last_login_at must be set after login"
        assert user.last_login_at != previous_last_login_at, "last_login_at must change"

        # --- Assert auth.login event in Redis stream ---
        stream_name = f"{settings.EVENT_STREAM_PREFIX}:auth.login"
        stream_length = await fake_redis.xlen(stream_name)
        assert stream_length >= 1, (
            f"Expected at least 1 message in {stream_name}, "
            f"got {stream_length}"
        )

        messages = await fake_redis.xrange(stream_name)
        found_event = None
        for _msg_id, fields in messages:
            field_dict = {
                k.decode() if isinstance(k, bytes) else k: v.decode() if isinstance(v, bytes) else v
                for k, v in fields.items()
            }
            if field_dict.get("event_type") == "auth.login":
                found_event = field_dict
                break

        assert found_event is not None, "auth.login event not found in stream"
        assert found_event["user_id"] == str(user.id), "user_id must match"
        assert found_event["tenant_id"] == str(user.tenant_id), "tenant_id must match"
        assert "email_hash" in found_event, "email_hash must be present"
        assert "email" not in found_event, "raw email must NOT be present"

        # --- Assert refresh token rotation ---
        first_rt = client.cookies.get("refresh_token")

        refresh_resp = await client.post("/api/v1/auth/refresh")
        assert refresh_resp.status_code == 200, f"Refresh failed: {refresh_resp.text}"

        second_rt = client.cookies.get("refresh_token")
        assert second_rt is not None, "refresh_token must be set after refresh"
        assert second_rt != first_rt, "refresh_token must rotate"

    finally:
        await fake_redis.aclose()


# ---------------------------------------------------------------------------
# REFRESH TOKEN ROTATION
# ---------------------------------------------------------------------------

@pytest.mark.integration
async def test_refresh_token_rotation_creates_new_tokens(client: AsyncClient, seed_data):
    """Al hacer refresh, se genera un nuevo access_token y se revoca el refresh anterior."""
    # Login inicial
    login = await client.post(
        "/api/v1/auth/login",
        json={"email": "admin@alpha.test", "password": "AdminAlpha123!"},
    )
    assert login.status_code == 200
    first_access_token = login.json()["access_token"]
    first_refresh_token = client.cookies.get("refresh_token")
    assert first_refresh_token is not None
    
    # Refresh
    refresh = await client.post("/api/v1/auth/refresh")
    assert refresh.status_code == 200
    second_access_token = refresh.json()["access_token"]
    second_refresh_token = client.cookies.get("refresh_token")
    
    # Los tokens son diferentes
    assert second_access_token != first_access_token, "El access_token debería ser nuevo"
    assert second_refresh_token != first_refresh_token, "El refresh_token debería ser nuevo"
    
    # El refresh token anterior está revocado
    # Simulamos usar el refresh token anterior (necesitamos hacer un nuevo cliente o manipular cookies)
    # En este caso, verificamos que el token de acceso anterior sigue funcionando mientras no expire
    headers = {"Authorization": f"Bearer {second_access_token}"}
    me = await client.get("/api/v1/users/me", headers=headers)
    assert me.status_code == 200


@pytest.mark.integration
async def test_old_refresh_token_is_revoked_after_rotation(client: AsyncClient, seed_data):
    """El refresh token anterior queda revocado después de rotación."""
    # Login
    login = await client.post(
        "/api/v1/auth/login",
        json={"email": "admin@alpha.test", "password": "AdminAlpha123!"},
    )
    assert login.status_code == 200
    old_refresh_token = client.cookies.get("refresh_token")
    
    # Refresh (rota el token)
    refresh = await client.post("/api/v1/auth/refresh")
    assert refresh.status_code == 200
    new_refresh_token = client.cookies.get("refresh_token")
    assert new_refresh_token != old_refresh_token
    
    # Intentar usar el refresh token anterior — debe estar revocado
    client.cookies.clear()
    resp = await client.post(
        "/api/v1/auth/refresh",
        headers={"Cookie": f"refresh_token={old_refresh_token}"},
    )
    assert resp.status_code == 401, "El refresh token anterior debería estar revocado"


# ---------------------------------------------------------------------------
# SESIONES CONCURRENTES (MAX 5)
# ---------------------------------------------------------------------------

@pytest.mark.integration
async def test_concurrent_sessions_max_5(client: AsyncClient, seed_data):
    """Un usuario puede tener hasta 5 sesiones activas simultáneamente."""
    refresh_tokens = []
    
    # Crear 5 sesiones
    for i in range(5):
        # Usamos el mismo cliente pero limpiamos cookies entre logins
        client.cookies.clear()
        resp = await client.post(
            "/api/v1/auth/login",
            json={"email": "admin@alpha.test", "password": "AdminAlpha123!"},
        )
        assert resp.status_code == 200, f"Login {i+1} debería funcionar"
        refresh_tokens.append(client.cookies.get("refresh_token"))
    
    # Todas las 5 sesiones deberían poder hacer refresh
    for i, rt in enumerate(refresh_tokens):
        client.cookies.clear()
        resp = await client.post(
            "/api/v1/auth/refresh",
            headers={"Cookie": f"refresh_token={rt}"},
        )
        assert resp.status_code == 200, f"Refresh de sesión {i+1} debería funcionar"


@pytest.mark.integration
async def test_sixth_session_revokes_oldest(client: AsyncClient, seed_data):
    """La sexta sesión de login revoca exactamente UN refresh token previo.

    El servicio mantiene MAX 5 refresh tokens activos por usuario.
    Al crear el sexto, revoca el más viejo (por created_at ASC).
    Como los logins ocurren rápidamente (mismo timestamp posible), verificamos
    que exactamente 1 de los 5 tokens fue revocado, sin asumir cuál.
    """
    refresh_tokens = []

    # Crear 5 sesiones sin tocarlas — todas activas en DB
    for i in range(5):
        client.cookies.clear()
        resp = await client.post(
            "/api/v1/auth/login",
            json={"email": "admin@alpha.test", "password": "AdminAlpha123!"},
        )
        assert resp.status_code == 200, f"Login {i+1} falló"
        rt = resp.cookies.get("refresh_token")
        assert rt is not None, f"No se recibió refresh_token en login {i+1}"
        refresh_tokens.append(rt)

    # Verificar que los 5 tokens funcionan antes de la sexta sesión
    for i, rt in enumerate(refresh_tokens):
        client.cookies.clear()
        resp = await client.post(
            "/api/v1/auth/refresh",
            headers={"Cookie": f"refresh_token={rt}"},
        )
        assert resp.status_code == 200, f"Token {i+1} debe funcionar antes de la sexta sesión"
        # Rotar de vuelta para mantener el token activo
        refresh_tokens[i] = resp.cookies.get("refresh_token") or rt

    # Crear la SEXTA sesión — revoca el más antiguo
    client.cookies.clear()
    resp6 = await client.post(
        "/api/v1/auth/login",
        json={"email": "admin@alpha.test", "password": "AdminAlpha123!"},
    )
    assert resp6.status_code == 200, "La sexta sesión debe poder loguear"
    sixth_token = resp6.cookies.get("refresh_token")

    # Exactamente 1 de los tokens existentes debe haber sido revocado
    # y 4 deben seguir activos (más el nuevo de la sexta sesión = 5 total)
    revoked_count = 0
    active_count = 0
    for i, rt in enumerate(refresh_tokens):
        client.cookies.clear()
        resp = await client.post(
            "/api/v1/auth/refresh",
            headers={"Cookie": f"refresh_token={rt}"},
        )
        if resp.status_code == 401:
            revoked_count += 1
        elif resp.status_code == 200:
            active_count += 1
            # Rotar para no romper el conteo de sesiones
            refresh_tokens[i] = resp.cookies.get("refresh_token") or rt

    assert revoked_count == 1, f"Exactamente 1 token debe estar revocado, got {revoked_count}"
    assert active_count == 4, f"Exactamente 4 tokens deben seguir activos, got {active_count}"

    # El token de la sexta sesión sigue funcionando
    client.cookies.clear()
    resp = await client.post(
        "/api/v1/auth/refresh",
        headers={"Cookie": f"refresh_token={sixth_token}"},
    )
    assert resp.status_code == 200, "El token de la sexta sesión debe seguir activo"


# ---------------------------------------------------------------------------
# LOGOUT REVOCA JTI
# ---------------------------------------------------------------------------

@pytest.mark.integration
async def test_logout_revokes_access_token_jti(client: AsyncClient, seed_data):
    """Después de logout, el access token (por su JTI) queda revocado."""
    # Login
    login = await client.post(
        "/api/v1/auth/login",
        json={"email": "admin@alpha.test", "password": "AdminAlpha123!"},
    )
    assert login.status_code == 200
    access_token = login.json()["access_token"]
    headers = {"Authorization": f"Bearer {access_token}"}
    
    assert client.cookies.get("refresh_token") is not None

    # Verificamos que el token funciona
    me = await client.get("/api/v1/users/me", headers=headers)
    assert me.status_code == 200
    
    # Logout
    logout = await client.post("/api/v1/auth/logout", headers=headers)
    assert logout.status_code == 200
    
    assert "detail" in logout.json()
    assert client.cookies.get("refresh_token") is None

    # El access token ahora está revocado
    me = await client.get("/api/v1/users/me", headers=headers)
    assert me.status_code == 401, "El access token debería estar revocado después del logout"


@pytest.mark.integration
async def test_token_usage_after_logout_returns_401(client: AsyncClient, seed_data):
    """Usar un token después de logout devuelve 401."""
    # Login
    login = await client.post(
        "/api/v1/auth/login",
        json={"email": "analyst@alpha.test", "password": "AnalystAlpha123!"},
    )
    assert login.status_code == 200
    access_token = login.json()["access_token"]
    headers = {"Authorization": f"Bearer {access_token}"}
    
    # Logout
    await client.post("/api/v1/auth/logout", headers=headers)
    
    # Intentar usar el token
    resp = await client.get("/api/v1/users/me", headers=headers)
    assert resp.status_code == 401


# ---------------------------------------------------------------------------
# CHANGE PASSWORD INVALIDA TODAS LAS SESIONES
# ---------------------------------------------------------------------------

@pytest.mark.integration
async def test_change_password_invalidates_all_sessions(client: AsyncClient, seed_data):
    """Al cambiar contraseña:
    - El JTI usado para cambiar la contraseña queda revocado en Redis
    - Todos los refresh tokens del usuario quedan revocados en DB
    - Se puede loguear con la nueva contraseña
    Nota: TODOS los access tokens quedan revocados (no solo el que hizo el cambio).
    """
    # Login para obtener el token que va a hacer el cambio
    client.cookies.clear()
    resp = await client.post(
        "/api/v1/auth/login",
        json={"email": "admin@alpha.test", "password": "AdminAlpha123!"},
    )
    assert resp.status_code == 200
    change_token = resp.json()["access_token"]
    rt = resp.cookies.get("refresh_token")

    # Cambiar contraseña con ese token
    headers = {"Authorization": f"Bearer {change_token}"}
    change = await client.post(
        "/api/v1/auth/change-password",
        json={"current_password": "AdminAlpha123!", "new_password": "NuevaPassword456!"},
        headers=headers,
    )
    assert change.status_code == 200

    assert "detail" in change.json()

    # El JTI del token que hizo el cambio queda revocado
    resp = await client.get("/api/v1/users/me", headers=headers)
    assert resp.status_code == 401, "El token usado para cambiar contraseña debe quedar revocado"

    # El refresh token también debe estar revocado
    client.cookies.clear()
    resp = await client.post(
        "/api/v1/auth/refresh",
        headers={"Cookie": f"refresh_token={rt}"},
    )
    assert resp.status_code == 401, "El refresh token debe quedar revocado al cambiar contraseña"

    # Se puede loguear con la nueva contraseña
    login = await client.post(
        "/api/v1/auth/login",
        json={"email": "admin@alpha.test", "password": "NuevaPassword456!"},
    )
    assert login.status_code == 200


@pytest.mark.integration
async def test_change_password_revokes_all_refresh_tokens(client: AsyncClient, seed_data):
    """Al cambiar contraseña, todos los refresh tokens del usuario se revocan."""
    refresh_tokens = []
    
    # Crear 3 sesiones
    for i in range(3):
        client.cookies.clear()
        resp = await client.post(
            "/api/v1/auth/login",
            json={"email": "admin@alpha.test", "password": "AdminAlpha123!"},
        )
        assert resp.status_code == 200
        refresh_tokens.append(client.cookies.get("refresh_token"))
    
    # Usar la primera sesión para cambiar contraseña
    client.cookies.clear()
    resp = await client.post(
        "/api/v1/auth/refresh",
        headers={"Cookie": f"refresh_token={refresh_tokens[0]}"},
    )
    assert resp.status_code == 200
    access_token = resp.json()["access_token"]

    headers = {"Authorization": f"Bearer {access_token}"}
    change = await client.post(
        "/api/v1/auth/change-password",
        json={"current_password": "AdminAlpha123!", "new_password": "NuevaPassword789!"},
        headers=headers,
    )
    assert change.status_code == 200

    # Todos los refresh tokens deberían estar revocados en DB
    for i, rt in enumerate(refresh_tokens):
        client.cookies.clear()
        resp = await client.post(
            "/api/v1/auth/refresh",
            headers={"Cookie": f"refresh_token={rt}"},
        )
        assert resp.status_code == 401, f"Refresh token {i+1} debería estar revocado"


# ---------------------------------------------------------------------------
# FLUJOS COMPLETOS
# ---------------------------------------------------------------------------

@pytest.mark.integration
async def test_complete_login_refresh_logout_flow(client: AsyncClient, seed_data):
    """Flujo completo: login → refresh → logout → token revocado."""
    # 1. Login
    login = await client.post(
        "/api/v1/auth/login",
        json={"email": "viewer@alpha.test", "password": "ViewerAlpha123!"},
    )
    assert login.status_code == 200
    access_token = login.json()["access_token"]
    assert client.cookies.get("refresh_token") is not None
    
    # 2. Usar token
    headers = {"Authorization": f"Bearer {access_token}"}
    me = await client.get("/api/v1/users/me", headers=headers)
    assert me.status_code == 200
    
    # 3. Refresh
    refresh = await client.post("/api/v1/auth/refresh")
    assert refresh.status_code == 200
    new_access_token = refresh.json()["access_token"]
    
    # 4. Usar nuevo token
    new_headers = {"Authorization": f"Bearer {new_access_token}"}
    me2 = await client.get("/api/v1/users/me", headers=new_headers)
    assert me2.status_code == 200
    
    # 5. Logout
    logout = await client.post("/api/v1/auth/logout", headers=new_headers)
    assert logout.status_code == 200
    
    # 6. Verificar que la cookie se limpió
    assert client.cookies.get("refresh_token") is None
    
    # 7. Token revocado
    me3 = await client.get("/api/v1/users/me", headers=new_headers)
    assert me3.status_code == 401


@pytest.mark.integration
async def test_complete_session_management_flow(client: AsyncClient, seed_data):
    """Flujo de gestión de sesiones: múltiples logins, rotación, revocación."""
    # Login 1 — capturamos refresh token de la respuesta (no del cliente compartido)
    client.cookies.clear()
    login1 = await client.post(
        "/api/v1/auth/login",
        json={"email": "analyst@alpha.test", "password": "AnalystAlpha123!"},
    )
    assert login1.status_code == 200
    token1 = login1.json()["access_token"]
    rt1 = login1.cookies.get("refresh_token")
    assert rt1 is not None, "Login 1 debe setear refresh_token"

    # Login 2 (mismo usuario, segunda sesión)
    client.cookies.clear()
    login2 = await client.post(
        "/api/v1/auth/login",
        json={"email": "analyst@alpha.test", "password": "AnalystAlpha123!"},
    )
    assert login2.status_code == 200
    token2 = login2.json()["access_token"]
    rt2 = login2.cookies.get("refresh_token")
    assert rt2 is not None, "Login 2 debe setear refresh_token"

    # Ambos access tokens deberían funcionar (son JTIs distintos, ambos válidos)
    headers1 = {"Authorization": f"Bearer {token1}"}
    headers2 = {"Authorization": f"Bearer {token2}"}

    me1 = await client.get("/api/v1/users/me", headers=headers1)
    me2 = await client.get("/api/v1/users/me", headers=headers2)
    assert me1.status_code == 200, "Token 1 debe funcionar"
    assert me2.status_code == 200, "Token 2 debe funcionar"

    # Refresh en sesión 1 — rt1 se rota (queda revocado, obtenemos uno nuevo)
    # Pasamos la cookie en el header para evitar restricciones de path de httpx.
    client.cookies.clear()
    refresh1 = await client.post(
        "/api/v1/auth/refresh",
        headers={"Cookie": f"refresh_token={rt1}"},
    )
    assert refresh1.status_code == 200, "Refresh de sesión 1 debe funcionar"

    # El rt1 original está revocado — no se puede usar de nuevo
    client.cookies.clear()
    resp = await client.post(
        "/api/v1/auth/refresh",
        headers={"Cookie": f"refresh_token={rt1}"},
    )
    assert resp.status_code == 401, "El rt1 original debe estar revocado después de la rotación"

    # El rt2 sigue funcionando — es una sesión independiente
    client.cookies.clear()
    resp = await client.post(
        "/api/v1/auth/refresh",
        headers={"Cookie": f"refresh_token={rt2}"},
    )
    assert resp.status_code == 200, "El rt2 debe seguir funcionando"


# ---------------------------------------------------------------------------
# JWT VALIDATION EDGE CASES
# ---------------------------------------------------------------------------

@pytest.mark.integration
async def test_jwt_invalid_signature_returns_401(client: AsyncClient, seed_data):
    """Un token con firma inválida devuelve 401."""
    # Login para obtener un token válido
    login = await client.post(
        "/api/v1/auth/login",
        json={"email": "admin@alpha.test", "password": "AdminAlpha123!"},
    )
    assert login.status_code == 200
    access_token = login.json()["access_token"]
    
    # Modificar el token (cambiar un carácter en el payload o signature)
    # Los JWT tienen formato header.payload.signature, modificamos el signature
    parts = access_token.split(".")
    if len(parts) == 3:
        # Invertir un carácter del último segmento (signature)
        modified_signature = parts[2][:5] + ("0" if parts[2][5] == "1" else "1") + parts[2][6:]
        modified_token = f"{parts[0]}.{parts[1]}.{modified_signature}"
    else:
        modified_token = access_token + "x"
    
    # Hacer request con el token modificado
    headers = {"Authorization": f"Bearer {modified_token}"}
    resp = await client.get("/api/v1/users/me", headers=headers)
    assert resp.status_code == 401, "Token con firma inválida debería devolver 401"


@pytest.mark.integration
async def test_request_without_auth_header_returns_401(client: AsyncClient, seed_data):
    """Una request sin header Authorization devuelve 401."""
    resp = await client.get("/api/v1/users/me")
    assert resp.status_code == 401, "Request sin auth header debería devolver 401"


# ---------------------------------------------------------------------------
# JTI TRACKING (REFRESH-JTI-TRACKING)
# ---------------------------------------------------------------------------

@pytest.mark.integration
async def test_old_access_token_revoked_after_refresh(client: AsyncClient, seed_data):
    """Después de hacer refresh, el access token anterior queda revocado."""
    # Login inicial
    login = await client.post(
        "/api/v1/auth/login",
        json={"email": "admin@alpha.test", "password": "AdminAlpha123!"},
    )
    assert login.status_code == 200
    old_access_token = login.json()["access_token"]
    assert client.cookies.get("refresh_token") is not None
    
    # Refresh — el old access token debe quedar revocado
    refresh = await client.post(
        "/api/v1/auth/refresh",
        headers={"Authorization": f"Bearer {old_access_token}"},
    )
    assert refresh.status_code == 200
    
    # El access token anterior ahora está revocado
    headers = {"Authorization": f"Bearer {old_access_token}"}
    resp = await client.get("/api/v1/users/me", headers=headers)
    assert resp.status_code == 401, "El access token anterior debería estar revocado después del refresh"


@pytest.mark.integration
async def test_change_password_revokes_all_access_tokens(client: AsyncClient, seed_data):
    """Al cambiar contraseña, TODOS los access tokens activos del usuario se revocan."""
    # Crear 3 sesiones independientes
    tokens = []
    refresh_tokens = []
    
    for i in range(3):
        client.cookies.clear()
        resp = await client.post(
            "/api/v1/auth/login",
            json={"email": "admin@alpha.test", "password": "AdminAlpha123!"},
        )
        assert resp.status_code == 200, f"Login {i+1} debería funcionar"
        tokens.append(resp.json()["access_token"])
        refresh_tokens.append(client.cookies.get("refresh_token"))
    
    # Usar la primera sesión para cambiar contraseña
    headers = {"Authorization": f"Bearer {tokens[0]}"}
    change = await client.post(
        "/api/v1/auth/change-password",
        json={"current_password": "AdminAlpha123!", "new_password": "NuevaPassword999!"},
        headers=headers,
    )
    assert change.status_code == 200
    
    # TODOS los access tokens deberían estar revocados (incluyendo los de sesiones 2 y 3)
    for i, token in enumerate(tokens):
        headers = {"Authorization": f"Bearer {token}"}
        resp = await client.get("/api/v1/users/me", headers=headers)
        assert resp.status_code == 401, f"El access token {i+1} debería estar revocado después del cambio de contraseña"
    
    # Se puede loguear con la nueva contraseña
    client.cookies.clear()
    login = await client.post(
        "/api/v1/auth/login",
        json={"email": "admin@alpha.test", "password": "NuevaPassword999!"},
    )
    assert login.status_code == 200


@pytest.mark.integration
async def test_concurrent_refreshes_both_tracked(client: AsyncClient, seed_data):
    """Dos refresh feitos com o mesmo refresh token resultam em dois access tokens rastreados."""
    # Login inicial
    client.cookies.clear()
    login = await client.post(
        "/api/v1/auth/login",
        json={"email": "analyst@alpha.test", "password": "AnalystAlpha123!"},
    )
    assert login.status_code == 200
    first_access_token = login.json()["access_token"]
    first_rt = client.cookies.get("refresh_token")
    
    # Primer refresh — funciona
    refresh1 = await client.post(
        "/api/v1/auth/refresh",
        headers={"Cookie": f"refresh_token={first_rt}"},
    )
    assert refresh1.status_code == 200
    second_access_token = refresh1.json()["access_token"]
    second_rt = client.cookies.get("refresh_token")
    assert second_access_token != first_access_token, "Los access tokens deben ser diferentes"
    
    # El primer access token sigue funcionando (no fue reemplazado, solo trackeado)
    headers1 = {"Authorization": f"Bearer {first_access_token}"}
    resp1 = await client.get("/api/v1/users/me", headers=headers1)
    assert resp1.status_code == 200, "El primer access token debería seguir funcionando"
    
    # Segundo refresh con el nuevo refresh token
    client.cookies.clear()
    refresh2 = await client.post(
        "/api/v1/auth/refresh",
        headers={"Cookie": f"refresh_token={second_rt}"},
    )
    assert refresh2.status_code == 200
    third_access_token = refresh2.json()["access_token"]
    assert third_access_token != second_access_token, "Los access tokens deben ser diferentes"
    
    # Tanto el segundo como el tercer access token funcionan
    headers2 = {"Authorization": f"Bearer {second_access_token}"}
    headers3 = {"Authorization": f"Bearer {third_access_token}"}
    resp2 = await client.get("/api/v1/users/me", headers=headers2)
    resp3 = await client.get("/api/v1/users/me", headers=headers3)
    assert resp2.status_code == 200, "El segundo access token debería funcionar"
    assert resp3.status_code == 200, "El tercer access token debería funcionar"


# ---------------------------------------------------------------------------
# REDIS TRANSPORT ERROR — FAIL CLOSED (#251)
# ---------------------------------------------------------------------------


@pytest.mark.integration
async def test_login_redis_error_returns_401_and_skips_service(
    client: AsyncClient, seed_data,
):
    """When pre-login RateLimiter.check() raises RedisError, return 401 without calling service.login.

    This is the fail-closed fix for #251. The Redis transport error must short-circuit
    the login flow before credential evaluation.
    """
    mock_token = type("TokenResponse", (), {})()
    mock_login = AsyncMock(return_value=(mock_token, "fake_refresh_token"))

    with patch(
        "app.modules.auth.router.RateLimiter.check",
        side_effect=RedisError("Connection refused"),
    ), patch(
        "app.modules.auth.router.service.login",
        new=mock_login,
    ):
        resp = await client.post(
            "/api/v1/auth/login",
            json={"email": "admin@alpha.test", "password": "AdminAlpha123!"},
        )

        assert resp.status_code == 401, (
            f"Expected 401 on Redis transport error, got {resp.status_code}"
        )
        assert resp.json()["detail"] == "Credenciales incorrectas", (
            f"Expected generic 401 message, got {resp.json()['detail']!r}"
        )
        mock_login.assert_not_called()


@pytest.mark.integration
async def test_login_redis_connection_error_also_returns_401(
    client: AsyncClient, seed_data,
):
    """ConnectionError (a RedisError subclass) is also caught and returns 401.

    Triangulation: proves the catch works for all RedisError subtypes, not
    just the base class.
    """
    from redis.exceptions import ConnectionError as RedisConnectionError

    mock_token = type("TokenResponse", (), {})()
    mock_login = AsyncMock(return_value=(mock_token, "fake_refresh_token"))

    with patch(
        "app.modules.auth.router.RateLimiter.check",
        side_effect=RedisConnectionError("Connection refused"),
    ), patch(
        "app.modules.auth.router.service.login",
        new=mock_login,
    ):
        resp = await client.post(
            "/api/v1/auth/login",
            json={"email": "viewer@alpha.test", "password": "ViewerAlpha123!"},
        )

        assert resp.status_code == 401
        assert resp.json()["detail"] == "Credenciales incorrectas"
        mock_login.assert_not_called()


@pytest.mark.integration
async def test_login_rate_limited_skips_service_call(
    client: AsyncClient, seed_data,
):
    """When RateLimiter.check reports locked, return 401 without calling service.login.

    Regression guard: the locked branch already returned 401 before #251, but
    this test explicitly proves service.login is never reached.
    """
    from app.core.rate_limit import LockoutStatus

    mock_token = type("TokenResponse", (), {})()
    mock_login = AsyncMock(return_value=(mock_token, "fake_refresh_token"))

    with patch(
        "app.modules.auth.router.RateLimiter.check",
        return_value=LockoutStatus(is_locked=True, retry_after=60, failures=6),
    ), patch(
        "app.modules.auth.router.service.login",
        new=mock_login,
    ):
        resp = await client.post(
            "/api/v1/auth/login",
            json={"email": "analyst@alpha.test", "password": "AnalystAlpha123!"},
        )

        assert resp.status_code == 401
        assert resp.json()["detail"] == "Credenciales incorrectas"
        mock_login.assert_not_called()


# ---------------------------------------------------------------------------
# API CONTRACTS (without the integration marker)
# ---------------------------------------------------------------------------

async def test_login_superadmin_ok(client: AsyncClient, seed_data):
    """Login correcto devuelve 200 con access_token."""
    resp = await client.post(
        "/api/v1/auth/login",
        json={"email": "superadmin@soc360.test", "password": "SuperAdmin123!"},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert "access_token" in body
    assert body["token_type"] == "bearer"
    assert isinstance(body["expires_in"], int)
    assert body["expires_in"] > 0


async def test_login_normalizes_email(client: AsyncClient, seed_data):
    """El email con mayúsculas y espacios se normaliza antes de buscar."""
    resp = await client.post(
        "/api/v1/auth/login",
        json={"email": "  ADMIN@ALPHA.TEST  ", "password": "AdminAlpha123!"},
    )
    assert resp.status_code == 200


async def test_refresh_no_cookie(client: AsyncClient, seed_data):
    """Sin cookie de refresh devuelve 401."""
    # Cliente limpio, sin login previo → sin cookie en el jar
    resp = await client.post("/api/v1/auth/refresh")
    assert resp.status_code == 401


async def test_logout_no_auth(client: AsyncClient, seed_data):
    """Logout sin token devuelve 401."""
    resp = await client.post("/api/v1/auth/logout")
    assert resp.status_code == 401


async def test_change_password_wrong_current(
    client: AsyncClient,
    admin_a_headers: dict,
    seed_data,
):
    """Contraseña actual incorrecta devuelve 400."""
    resp = await client.post(
        "/api/v1/auth/change-password",
        json={
            "current_password": "ContraseñaEquivocada999!",
            "new_password": "NuevaContrasena456!",
        },
        headers=admin_a_headers,
    )
    assert resp.status_code == 400


async def test_change_password_no_auth(client: AsyncClient, seed_data):
    """Change-password sin token devuelve 401."""
    resp = await client.post(
        "/api/v1/auth/change-password",
        json={
            "current_password": "AdminAlpha123!",
            "new_password": "NuevaContrasena456!",
        },
    )
    assert resp.status_code == 401
