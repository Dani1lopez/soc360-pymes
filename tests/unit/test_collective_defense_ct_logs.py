"""Unit tests for collective_defense.ct_logs (F09 T3)."""

from __future__ import annotations

import httpx
import pytest

from app.modules.collective_defense.ct_logs import (
    DEFAULT_MAX_RESPONSE_BYTES,
    CrtShClient,
    CrtShError,
)


@pytest.mark.unit
async def test_429_triggers_backoff_and_succeeds() -> None:
    attempts = 0
    slept: list[float] = []

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        if attempts < 3:
            return httpx.Response(429, headers={"Retry-After": "1"})
        return httpx.Response(
            200,
            json=[
                {"name_value": "acme-login.es\nwww.acme-login.es"},
                {"name_value": "*.acme.es"},
            ],
        )

    async def fake_sleep(delay: float) -> None:
        slept.append(delay)

    client = CrtShClient(
        transport=httpx.MockTransport(handler),
        sleep_fn=fake_sleep,
        max_retries=3,
        min_interval_seconds=0.0,
    )
    domains = await client.query_domain("acme.es")

    assert attempts == 3
    assert len(slept) == 2
    assert slept[0] >= 1.0
    assert slept[1] >= slept[0]
    assert "acme-login.es" in domains
    assert "www.acme-login.es" in domains


@pytest.mark.unit
async def test_invalid_json_raises_crtsh_error() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text="<html>502 Bad Gateway</html>")

    client = CrtShClient(
        transport=httpx.MockTransport(handler),
        max_retries=1,
        min_interval_seconds=0.0,
    )
    with pytest.raises(CrtShError, match="invalid JSON"):
        await client.query_domain("acme.es")


@pytest.mark.unit
async def test_oversized_response_truncated_or_rejected() -> None:
    big_payload = "x" * (DEFAULT_MAX_RESPONSE_BYTES + 1024)

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=big_payload.encode("ascii"))

    client = CrtShClient(
        transport=httpx.MockTransport(handler),
        max_retries=1,
        max_response_bytes=1024,
        min_interval_seconds=0.0,
    )
    with pytest.raises(CrtShError, match="exceeded"):
        await client.query_domain("acme.es")


@pytest.mark.unit
async def test_timeout_raises_crtsh_error() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("timed out")

    async def fake_sleep(delay: float) -> None:
        pass

    client = CrtShClient(
        transport=httpx.MockTransport(handler),
        sleep_fn=fake_sleep,
        max_retries=2,
        min_interval_seconds=0.0,
    )
    with pytest.raises(CrtShError, match="timeout|failed"):
        await client.query_domain("acme.es")
