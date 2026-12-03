"""Refresh and logout reject cross-origin browser requests (sibling subdomain CSRF).

The refresh cookie is SameSite=strict, which a sibling subdomain bypasses
because it counts as the same site. These endpoints therefore also check the
browser's Sec-Fetch-Site / Origin headers.
"""

from __future__ import annotations

import pytest
from httpx import AsyncClient

from app.core.redis import get_redis

SIBLING = {"Origin": "https://evil.test.example", "Sec-Fetch-Site": "same-site"}
CROSS_SITE_LEGACY = {"Origin": "https://evil.example"}  # no Sec-Fetch-Site


@pytest.fixture(autouse=True)
async def _clear_rate_limits(client: AsyncClient):
    redis_override = client._transport.app.dependency_overrides[get_redis]
    async for redis in redis_override():
        for pattern in ("login_attempts:*", "ratelimit:*"):
            keys = await redis.keys(pattern)
            if keys:
                await redis.delete(*keys)
        break


async def _login(client: AsyncClient) -> str:
    resp = await client.post(
        "/api/v1/auth/login",
        json={"email": "admin@alpha.test", "password": "AdminAlpha123!"},
    )
    assert resp.status_code == 200
    return resp.json()["access_token"]


@pytest.mark.integration
@pytest.mark.parametrize("headers", [SIBLING, CROSS_SITE_LEGACY])
async def test_refresh_rejects_untrusted_origin_without_rotating(
    client: AsyncClient, seed_data, headers: dict[str, str]
):
    await _login(client)
    cookie_before = client.cookies.get("refresh_token")

    resp = await client.post("/api/v1/auth/refresh", headers=headers)

    assert resp.status_code == 403
    assert client.cookies.get("refresh_token") == cookie_before
    # The cookie was not consumed: a legitimate refresh still works.
    ok = await client.post(
        "/api/v1/auth/refresh", headers={"Sec-Fetch-Site": "same-origin"}
    )
    assert ok.status_code == 200


@pytest.mark.integration
@pytest.mark.parametrize(
    "headers",
    [
        {"Sec-Fetch-Site": "same-origin", "Origin": "http://test"},
        {"Origin": "http://test:8088"},  # legacy browser behind the nginx proxy
        {},  # non-browser client
    ],
)
async def test_refresh_accepts_same_origin(
    client: AsyncClient, seed_data, headers: dict[str, str]
):
    await _login(client)
    resp = await client.post("/api/v1/auth/refresh", headers=headers)
    assert resp.status_code == 200
    assert resp.json()["access_token"]


@pytest.mark.integration
async def test_logout_rejects_sibling_subdomain_and_keeps_session(
    client: AsyncClient, seed_data
):
    access = await _login(client)
    auth = {"Authorization": f"Bearer {access}"}

    resp = await client.post("/api/v1/auth/logout", headers={**auth, **SIBLING})

    assert resp.status_code == 403
    assert client.cookies.get("refresh_token") is not None
    me = await client.get("/api/v1/users/me", headers=auth)
    assert me.status_code == 200


@pytest.mark.integration
async def test_logout_accepts_same_origin(client: AsyncClient, seed_data):
    access = await _login(client)
    resp = await client.post(
        "/api/v1/auth/logout",
        headers={"Authorization": f"Bearer {access}", "Sec-Fetch-Site": "same-origin"},
    )
    assert resp.status_code == 200
    assert client.cookies.get("refresh_token") is None
