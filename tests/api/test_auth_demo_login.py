"""Integration tests for GET /auth/demo-status and POST /auth/demo-login."""

from __future__ import annotations

import pytest
from httpx import AsyncClient

from app.core.config import settings
from app.core.redis import get_redis


@pytest.fixture(autouse=True)
async def _clear_rate_limits(client: AsyncClient):
    redis_override = client._transport.app.dependency_overrides[get_redis]
    async for redis in redis_override():
        for pattern in ("login_attempts:*", "ratelimit:*"):
            keys = await redis.keys(pattern)
            if keys:
                await redis.delete(*keys)
        break


@pytest.mark.integration
async def test_demo_status_reflects_runtime_setting(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setattr(settings, "PUBLIC_DEMO_ENABLED", False)
    off = await client.get("/api/v1/auth/demo-status")
    assert off.status_code == 200
    assert off.json() == {"enabled": False}

    monkeypatch.setattr(settings, "PUBLIC_DEMO_ENABLED", True)
    on = await client.get("/api/v1/auth/demo-status")
    assert on.status_code == 200
    assert on.json() == {"enabled": True}


@pytest.mark.integration
async def test_demo_login_returns_404_when_disabled(
    client: AsyncClient, seed_data, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setattr(settings, "PUBLIC_DEMO_ENABLED", False)
    resp = await client.post("/api/v1/auth/demo-login")
    assert resp.status_code == 404


@pytest.mark.integration
async def test_demo_login_signs_in_configured_viewer(
    client: AsyncClient, seed_data, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setattr(settings, "PUBLIC_DEMO_ENABLED", True)
    monkeypatch.setattr(settings, "PUBLIC_DEMO_EMAIL", "viewer@alpha.test")

    resp = await client.post("/api/v1/auth/demo-login")
    assert resp.status_code == 200
    body = resp.json()
    assert body["access_token"]
    assert body["token_type"] == "bearer"
    assert client.cookies.get("refresh_token") is not None

    me = await client.get(
        "/api/v1/users/me",
        headers={"Authorization": f"Bearer {body['access_token']}"},
    )
    assert me.status_code == 200
    assert me.json()["email"] == "viewer@alpha.test"
    assert me.json()["role"] == "viewer"


@pytest.mark.integration
@pytest.mark.parametrize("email", ["admin@alpha.test", "superadmin@soc360.test"])
async def test_demo_login_rejects_non_viewer_accounts(
    client: AsyncClient, seed_data, monkeypatch: pytest.MonkeyPatch, email: str
):
    monkeypatch.setattr(settings, "PUBLIC_DEMO_ENABLED", True)
    monkeypatch.setattr(settings, "PUBLIC_DEMO_EMAIL", email)

    resp = await client.post("/api/v1/auth/demo-login")
    assert resp.status_code == 403


@pytest.mark.integration
async def test_demo_login_returns_404_when_user_missing(
    client: AsyncClient, seed_data, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setattr(settings, "PUBLIC_DEMO_ENABLED", True)
    monkeypatch.setattr(settings, "PUBLIC_DEMO_EMAIL", "missing@alpha.test")

    resp = await client.post("/api/v1/auth/demo-login")
    assert resp.status_code == 404
