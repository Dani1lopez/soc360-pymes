"""Login, refresh and logout throttling exercised through the HTTP client."""

from __future__ import annotations

import time

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

from app.core.redis import get_redis


async def _redis_from_client(client: AsyncClient):
    """Return the FakeRedis the app under test is bound to."""
    redis_override = client._transport.app.dependency_overrides[get_redis]
    async for redis in redis_override():
        return redis
    raise AssertionError("no Redis override registered on the test app")


async def _seed_active_ip_lock(client: AsyncClient) -> None:
    """Seed an existing IP lock through the test client's Redis override."""
    redis_override = client._transport.app.dependency_overrides[get_redis]
    async for redis in redis_override():
        await redis.hset(
            "ratelimit:ip:127.0.0.1",
            mapping={"failures": "6", "locked_until": str(time.time() + 60)},
        )
        break


# ---------------------------------------------------------------------------
# End-to-end tests with HTTP client
# ---------------------------------------------------------------------------


@pytest.mark.integration
class TestRateLimitingE2E:
    """Test rate limiting through the actual HTTP endpoints."""

    @pytest_asyncio.fixture(autouse=True)
    async def _cleanup_rate_limits(self, client: AsyncClient):
        """Clean up rate limit keys after each test."""
        yield
        redis_override = client._transport.app.dependency_overrides[get_redis]
        async for redis in redis_override():
            keys = await redis.keys("ratelimit:*")
            if keys:
                await redis.delete(*keys)
            break

    async def test_valid_credentials_rejected_while_ip_locked(
        self, client: AsyncClient, seed_data
    ):
        """An active shared lock rejects otherwise valid login credentials."""
        credentials = {"email": "admin@alpha.test", "password": "AdminAlpha123!"}
        unlocked = await client.post("/api/v1/auth/login", json=credentials)
        assert unlocked.status_code == 200
        assert client.cookies.get("refresh_token") is not None

        client.cookies.clear()
        wrong = await client.post(
            "/api/v1/auth/login",
            json={"email": credentials["email"], "password": "WrongPassword!"},
        )
        assert wrong.status_code == 401
        client.cookies.clear()
        await _seed_active_ip_lock(client)

        locked = await client.post("/api/v1/auth/login", json=credentials)

        assert locked.status_code == 401
        assert locked.json()["detail"] == wrong.json()["detail"]
        assert "access_token" not in locked.json()
        assert client.cookies.get("refresh_token") is None
        assert "rate" not in locked.json()["detail"].lower()
        assert "lock" not in locked.json()["detail"].lower()

    async def test_login_locked_returns_401_generic(
        self, client: AsyncClient, seed_data
    ):
        """Rate-limited login returns 401 (not 429) for enumeration resistance."""
        # Trigger lockout: 6 failed attempts (exceeds threshold of 5)
        for i in range(6):
            resp = await client.post(
                "/api/v1/auth/login",
                json={"email": "admin@alpha.test", "password": f"Wrong{i}!"},
            )
            assert resp.status_code == 401

        # 7th attempt with CORRECT password: rate-limited, returns 401 (not 429)
        resp = await client.post(
            "/api/v1/auth/login",
            json={"email": "admin@alpha.test", "password": "AdminAlpha123!"},
        )
        assert resp.status_code == 401
        # Message should be generic, not revealing rate limit
        assert "rate" not in resp.json()["detail"].lower()
        assert "429" not in resp.json()["detail"]

    async def test_login_success_resets_rate_limit(
        self, client: AsyncClient, seed_data
    ):
        """Successful login resets the rate limit counter."""
        # Build up failures (4, below threshold)
        for i in range(4):
            resp = await client.post(
                "/api/v1/auth/login",
                json={"email": "admin@alpha.test", "password": f"Wrong{i}!"},
            )
            assert resp.status_code == 401

        # Successful login resets counter
        resp = await client.post(
            "/api/v1/auth/login",
            json={"email": "admin@alpha.test", "password": "AdminAlpha123!"},
        )
        assert resp.status_code == 200

        # 4 more failures + correct password must still succeed (proves reset)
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
        assert resp.status_code == 200

        # Now exceed threshold (6 failures) -> correct password is locked (401)
        for i in range(6):
            resp = await client.post(
                "/api/v1/auth/login",
                json={"email": "admin@alpha.test", "password": f"WrongLock{i}!"},
            )
            assert resp.status_code == 401

        resp = await client.post(
            "/api/v1/auth/login",
            json={"email": "admin@alpha.test", "password": "AdminAlpha123!"},
        )
        assert resp.status_code == 401  # locked even with valid password

    async def test_same_ip_lockout_blocks_other_emails(
        self, client: AsyncClient, seed_data
    ):
        """Rate limits are per-email AND per-IP (dual key).

        Note: In tests, all requests come from 127.0.0.1, so the IP gets locked
        after 6 total failures regardless of email. In production with different
        IPs, emails would be independent.
        """
        # Lock admin@alpha.test (6 failures from same IP)
        for i in range(6):
            await client.post(
                "/api/v1/auth/login",
                json={"email": "admin@alpha.test", "password": f"Wrong{i}!"},
            )

        # IP is now locked, so analyst@alpha.test also gets blocked
        resp = await client.post(
            "/api/v1/auth/login",
            json={"email": "analyst@alpha.test", "password": "AnalystAlpha123!"},
        )
        # IP lockout affects all emails from that IP
        assert resp.status_code == 401

    async def test_locked_refresh_returns_429(self, client: AsyncClient, seed_data):
        login = await client.post(
            "/api/v1/auth/login",
            json={"email": "admin@alpha.test", "password": "AdminAlpha123!"},
        )
        assert login.status_code == 200
        await _seed_active_ip_lock(client)

        response = await client.post("/api/v1/auth/refresh")

        assert response.status_code == 429
        assert "access_token" not in response.json()

    async def test_locked_logout_returns_429(self, client: AsyncClient, seed_data):
        login = await client.post(
            "/api/v1/auth/login",
            json={"email": "admin@alpha.test", "password": "AdminAlpha123!"},
        )
        token = login.json()["access_token"]
        headers = {"Authorization": f"Bearer {token}"}
        await _seed_active_ip_lock(client)

        response = await client.post("/api/v1/auth/logout", headers=headers)
        still_valid = await client.get("/api/v1/users/me", headers=headers)

        assert response.status_code == 429
        assert still_valid.status_code == 200

    async def test_locked_change_password_returns_429(
        self, client: AsyncClient, seed_data
    ):
        login = await client.post(
            "/api/v1/auth/login",
            json={"email": "admin@alpha.test", "password": "AdminAlpha123!"},
        )
        token = login.json()["access_token"]
        await _seed_active_ip_lock(client)

        response = await client.post(
            "/api/v1/auth/change-password",
            headers={"Authorization": f"Bearer {token}"},
            json={
                "current_password": "AdminAlpha123!",
                "new_password": "NewAdminAlpha123!",
            },
        )

        assert response.status_code == 429

        redis_override = client._transport.app.dependency_overrides[get_redis]
        async for redis in redis_override():
            await redis.delete("ratelimit:ip:127.0.0.1")
            break
        client.cookies.clear()
        old_password_login = await client.post(
            "/api/v1/auth/login",
            json={"email": "admin@alpha.test", "password": "AdminAlpha123!"},
        )
        assert old_password_login.status_code == 200

    async def test_rate_limit_message_matches_enum_resistance(
        self, client: AsyncClient, seed_data
    ):
        """Rate-limited response is indistinguishable from wrong password."""
        # Wrong password (no lockout)
        resp_wrong = await client.post(
            "/api/v1/auth/login",
            json={"email": "viewer@alpha.test", "password": "Wrong!"},
        )
        assert resp_wrong.status_code == 401

        # Trigger lockout
        for i in range(5):
            await client.post(
                "/api/v1/auth/login",
                json={"email": "viewer@alpha.test", "password": f"Wrong{i}!"},
            )

        # Rate-limited (using CORRECT password to prove lockout is active)
        resp_limited = await client.post(
            "/api/v1/auth/login",
            json={"email": "viewer@alpha.test", "password": "ViewerAlpha123!"},
        )
        assert resp_limited.status_code == 401

        # Messages should be identical
        assert resp_wrong.json()["detail"] == resp_limited.json()["detail"]

    async def test_forwarded_for_from_trusted_proxy_sets_ip_bucket(
        self, client: AsyncClient, seed_data
    ):
        """Behind a trusted proxy the X-Forwarded-For client owns the IP bucket."""
        redis = await _redis_from_client(client)

        resp = await client.post(
            "/api/v1/auth/login",
            json={"email": "viewer@alpha.test", "password": "Wrong!"},
            headers={"X-Forwarded-For": "203.0.113.7"},
        )

        assert resp.status_code == 401
        assert await redis.keys("ratelimit:ip:*") == ["ratelimit:ip:203.0.113.7"]

    async def test_forwarded_for_from_untrusted_peer_is_ignored(
        self, client: AsyncClient, seed_data
    ):
        """A direct client cannot pick its own rate-limit bucket via XFF."""
        redis = await _redis_from_client(client)
        app = client._transport.app

        async with AsyncClient(
            transport=ASGITransport(app=app, client=("198.51.100.9", 4321)),
            base_url="http://test",
        ) as spoofing:
            resp = await spoofing.post(
                "/api/v1/auth/login",
                json={"email": "viewer@alpha.test", "password": "Wrong!"},
                headers={"X-Forwarded-For": "10.0.0.1"},
            )

        assert resp.status_code == 401
        ip_keys = await redis.keys("ratelimit:ip:*")
        assert ip_keys == ["ratelimit:ip:198.51.100.9"]
        assert "ratelimit:ip:10.0.0.1" not in ip_keys

    async def test_throttled_refresh_returns_429_with_retry_after(
        self, client: AsyncClient, seed_data
    ):
        """A throttled request reports 429 plus a Retry-After hint."""
        login = await client.post(
            "/api/v1/auth/login",
            json={"email": "admin@alpha.test", "password": "AdminAlpha123!"},
        )
        assert login.status_code == 200
        await _seed_active_ip_lock(client)

        response = await client.post("/api/v1/auth/refresh")

        assert response.status_code == 429
        retry_after = response.headers.get("retry-after")
        assert retry_after is not None
        assert 1 <= int(retry_after) <= 3600

    async def test_only_one_login_lockout_mechanism_remains(
        self, client: AsyncClient, seed_data
    ):
        """The rate limiter alone owns the account lock (no duplicate counter)."""
        redis = await _redis_from_client(client)

        for i in range(6):
            resp = await client.post(
                "/api/v1/auth/login",
                json={"email": "admin@alpha.test", "password": f"Wrong{i}!"},
            )
            assert resp.status_code == 401

        # Account is locked by the canonical limiter: generic 401, no 429.
        locked = await client.post(
            "/api/v1/auth/login",
            json={"email": "admin@alpha.test", "password": "AdminAlpha123!"},
        )
        assert locked.status_code == 401
        assert locked.json()["detail"] == "Credenciales incorrectas"

        # The removed service-level counter must leave no state behind.
        assert await redis.keys("login_attempts:*") == []
        assert await redis.keys("ratelimit:*") != []

        # Clearing only the limiter's state restores login: one mechanism.
        await redis.delete(*(await redis.keys("ratelimit:*")))
        restored = await client.post(
            "/api/v1/auth/login",
            json={"email": "admin@alpha.test", "password": "AdminAlpha123!"},
        )
        assert restored.status_code == 200
