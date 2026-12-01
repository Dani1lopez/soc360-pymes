"""Unit tests for RateLimiter behavior and its login wiring.

Covers skipping per-email Redis rate-limit keys for non-existent accounts and
the fixed-window per-IP throttle.
"""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import pytest
from fakeredis.aioredis import FakeRedis
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from app.core import rate_limit as rate_limit_module
from app.core.config import settings
from app.core.database import get_db
from app.core.exceptions import AuthError
from app.core.rate_limit import (
    _EMAIL_PREFIX,
    _IP_PREFIX,
    _IP_THROTTLE_THRESHOLD,
    RateLimiter,
)
from app.core.redis import get_redis
from app.modules.auth import router as auth_router
from app.modules.auth import service as auth_service


@pytest.mark.asyncio
async def test_record_failure_with_record_email_false_only_writes_ip_key() -> None:
    redis = FakeRedis(decode_responses=True)
    limiter = RateLimiter(redis)

    status = await limiter.record_failure(
        "198.51.100.10", "ghost@example.com", record_email=False
    )

    keys = await redis.keys("*")
    assert keys == [f"{_IP_PREFIX}198.51.100.10"]
    assert not any(k.startswith(_EMAIL_PREFIX) for k in keys)
    assert status.failures == 1


@pytest.mark.asyncio
async def test_record_failure_default_writes_both_ip_and_email_keys() -> None:
    redis = FakeRedis(decode_responses=True)
    limiter = RateLimiter(redis)

    await limiter.record_failure("198.51.100.11", "real@example.com")

    keys = await redis.keys("*")
    assert f"{_IP_PREFIX}198.51.100.11" in keys
    assert any(k.startswith(_EMAIL_PREFIX) for k in keys)


def _make_auth_app(fake_redis: FakeRedis) -> FastAPI:
    app = FastAPI()
    app.include_router(auth_router.router, prefix="/api/v1")

    async def _override_db():
        yield MagicMock()

    async def _override_redis():
        yield fake_redis

    app.dependency_overrides[get_db] = _override_db
    app.dependency_overrides[get_redis] = _override_redis
    return app


@pytest.mark.asyncio
async def test_login_unknown_user_creates_no_email_key_in_redis(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake_redis = FakeRedis(decode_responses=True)
    monkeypatch.setattr(settings, "RATE_LIMIT_ENABLED", True)
    monkeypatch.setattr(
        auth_service,
        "login",
        AsyncMock(
            side_effect=AuthError(
                status_code=401,
                detail="Credenciales incorrectas",
                record_email=False,
            )
        ),
    )

    app = _make_auth_app(fake_redis)
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        resp = await client.post(
            "/api/v1/auth/login",
            json={"email": "unknown@example.com", "password": "WrongPassword123!"},
        )

    assert resp.status_code == 401
    keys = await fake_redis.keys("*")
    assert len(keys) == 1
    assert keys[0].startswith(_IP_PREFIX)
    assert not any(k.startswith(_EMAIL_PREFIX) for k in keys)


@pytest.mark.asyncio
async def test_login_existing_user_wrong_password_creates_email_key_in_redis(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake_redis = FakeRedis(decode_responses=True)
    monkeypatch.setattr(settings, "RATE_LIMIT_ENABLED", True)
    monkeypatch.setattr(
        auth_service,
        "login",
        AsyncMock(
            side_effect=AuthError(
                status_code=401,
                detail="Credenciales incorrectas",
            )
        ),
    )

    app = _make_auth_app(fake_redis)
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        resp = await client.post(
            "/api/v1/auth/login",
            json={"email": "existing@example.com", "password": "WrongPassword123!"},
        )

    assert resp.status_code == 401
    keys = await fake_redis.keys("*")
    assert any(k.startswith(_IP_PREFIX) for k in keys)
    assert any(k.startswith(_EMAIL_PREFIX) for k in keys)


@pytest.mark.asyncio
async def test_service_login_unknown_user_sets_record_email_false(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        auth_service, "check_redis_healthy", AsyncMock(return_value=True)
    )
    monkeypatch.setattr(auth_service, "set_tenant_context", AsyncMock())
    monkeypatch.setattr(
        auth_service,
        "_get_active_user",
        AsyncMock(
            side_effect=AuthError(status_code=401, detail="Credenciales incorrectas")
        ),
    )
    monkeypatch.setattr(
        auth_service, "verify_password_async", AsyncMock(return_value=False)
    )

    with pytest.raises(AuthError) as exc_info:
        await auth_service.login(
            email="nobody@example.com",
            password="WrongPassword123!",
            db=MagicMock(),
            redis=MagicMock(),
        )

    assert exc_info.value.status_code == 401
    assert exc_info.value.record_email is False


@pytest.mark.asyncio
async def test_ip_throttle_resets_window_after_expiry(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """After an IP throttle expires, the IP gets a fresh threshold before re-throttling."""
    redis = FakeRedis(decode_responses=True)
    limiter = RateLimiter(redis)
    now = 1_000_000.0
    monkeypatch.setattr(rate_limit_module.time, "time", lambda: now)

    ip = "198.51.100.50"
    for i in range(_IP_THROTTLE_THRESHOLD + 1):
        status = await limiter.record_failure(
            ip, f"u{i}@example.com", record_email=False
        )

    assert status.is_locked is True
    assert status.retry_after == settings.RATE_LIMIT_IP_THROTTLE_SECONDS

    # Advance time past the fixed throttle window
    now += settings.RATE_LIMIT_IP_THROTTLE_SECONDS + 1

    # Next single failure must NOT immediately re-lock the IP; it starts at failure 1.
    after_expiry = await limiter.record_failure(
        ip, "fresh@example.com", record_email=False
    )
    assert after_expiry.is_locked is False
    assert after_expiry.failures == 1

    # Up to _IP_THROTTLE_THRESHOLD failures remain unlocked
    for i in range(2, _IP_THROTTLE_THRESHOLD + 1):
        mid = await limiter.record_failure(ip, f"m{i}@example.com", record_email=False)
        assert mid.is_locked is False
        assert mid.failures == i

    # Exceeding the threshold again triggers a fresh throttle window
    relocked = await limiter.record_failure(ip, "over@example.com", record_email=False)
    assert relocked.is_locked is True
    assert relocked.retry_after == settings.RATE_LIMIT_IP_THROTTLE_SECONDS


@pytest.mark.asyncio
async def test_ip_bucket_uses_bounded_fixed_window_ttl(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The IP bucket TTL stays bounded to RATE_LIMIT_IP_THROTTLE_SECONDS, not 25h."""
    redis = FakeRedis(decode_responses=True)
    limiter = RateLimiter(redis)
    now = 2_000_000.0
    monkeypatch.setattr(rate_limit_module.time, "time", lambda: now)

    ip = "198.51.100.51"
    ip_key = f"{_IP_PREFIX}{ip}"

    await limiter.record_failure(ip, "a@example.com", record_email=False)
    ttl_initial = await redis.ttl(ip_key)
    assert 0 < ttl_initial <= settings.RATE_LIMIT_IP_THROTTLE_SECONDS

    # Simulate 30s passing without exceeding threshold; subsequent failure must not
    # extend the counting window TTL back to full window_seconds.
    await redis.expire(ip_key, 30)
    await limiter.record_failure(ip, "b@example.com", record_email=False)
    ttl_after = await redis.ttl(ip_key)
    assert 0 < ttl_after <= 30


@pytest.mark.asyncio
async def test_ip_throttle_does_not_extend_while_active(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Sustained failures while IP throttle is active do not extend locked_until."""
    redis = FakeRedis(decode_responses=True)
    limiter = RateLimiter(redis)
    now = 3_000_000.0
    monkeypatch.setattr(rate_limit_module.time, "time", lambda: now)

    ip = "198.51.100.52"
    for i in range(_IP_THROTTLE_THRESHOLD + 1):
        await limiter.record_failure(ip, f"s{i}@example.com", record_email=False)

    first = await limiter.check(ip, "legit@example.com")
    assert first.is_locked is True
    assert first.retry_after == settings.RATE_LIMIT_IP_THROTTLE_SECONDS

    # Advance 20s and send more failures
    now += 20
    for i in range(10):
        await limiter.record_failure(ip, f"more{i}@example.com", record_email=False)

    second = await limiter.check(ip, "legit@example.com")
    assert second.is_locked is True
    assert second.retry_after == settings.RATE_LIMIT_IP_THROTTLE_SECONDS - 20


@pytest.mark.asyncio
async def test_check_returns_at_least_one_second_retry_after_when_locked(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Sub-second remaining lockout still reports retry_after >= 1."""
    redis = FakeRedis(decode_responses=True)
    limiter = RateLimiter(redis)
    now = 4_000_000.0
    monkeypatch.setattr(rate_limit_module.time, "time", lambda: now)

    ip = "198.51.100.53"
    for i in range(_IP_THROTTLE_THRESHOLD + 1):
        await limiter.record_failure(ip, f"sub{i}@example.com", record_email=False)

    now += settings.RATE_LIMIT_IP_THROTTLE_SECONDS - 0.4
    status = await limiter.check(ip, "legit@example.com")
    assert status.is_locked is True
    assert status.retry_after == 1
