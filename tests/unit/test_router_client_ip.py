"""Tests that routers resolve client IP via get_request_client_ip behind trusted proxies (#73, #71)."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest

from app.core.client_ip import get_request_client_ip
from app.modules.transparency.router import _enforce_ip_rate_limit

pytestmark = pytest.mark.unit


def _fake_request(peer_ip: str, xff: str | None = None):
    headers = {"x-forwarded-for": xff} if xff is not None else {}
    return SimpleNamespace(client=SimpleNamespace(host=peer_ip), headers=headers)


def test_get_request_client_ip_uses_xff_behind_trusted_proxy() -> None:
    with patch("app.core.client_ip.settings.TRUSTED_PROXIES", ["127.0.0.1"]):
        req = _fake_request("127.0.0.1", "203.0.113.42")
        assert get_request_client_ip(req) == "203.0.113.42"


def test_get_request_client_ip_ignores_xff_from_untrusted_peer() -> None:
    with patch("app.core.client_ip.settings.TRUSTED_PROXIES", ["10.0.0.1"]):
        req = _fake_request("198.51.100.7", "203.0.113.42")
        assert get_request_client_ip(req) == "198.51.100.7"


async def test_transparency_rate_limit_keys_on_resolved_client_ip() -> None:
    redis = AsyncMock()
    redis.incr = AsyncMock(return_value=1)
    redis.expire = AsyncMock(return_value=True)

    with patch("app.core.client_ip.settings.TRUSTED_PROXIES", ["127.0.0.1"]):
        req_a = _fake_request("127.0.0.1", "203.0.113.10")
        req_b = _fake_request("127.0.0.1", "203.0.113.20")
        await _enforce_ip_rate_limit(req_a, redis)
        await _enforce_ip_rate_limit(req_b, redis)

    keys = [call.args[0] for call in redis.incr.call_args_list]
    assert len(keys) == 2
    assert keys[0] != keys[1], "Distinct clients behind trusted proxy must not share one bucket"
