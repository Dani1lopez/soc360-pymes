"""Spec #6: 100-concurrent scrape smoke + no credential leak.

Integration test that hits ``/metrics`` 100 times concurrently with a valid
token and asserts:

1. All 100 requests return 200 with ``text/plain; version=0.0.4``.
2. No ``METRICS_TOKEN`` substring in ``caplog`` or response bodies.
3. No metric values that would expose the token.

Run with ``--noconftest`` to skip the integration DB conftest (the test
exercises only Prometheus multiprocess + ``app.main`` — no PostgreSQL/Redis
required, since the ``/metrics`` route is read-only and the auth token is
held in module-level settings).

The module-level env-var priming is required because the file is run with
``--noconftest`` (which skips ``tests/conftest.py`` and its
env-var priming block). Without these, the
``from app.main import create_app`` import below would fail because
``app.core.config.settings = Settings()`` runs at module load.
"""

from __future__ import annotations

import asyncio
import os
from pathlib import Path

# Env-var priming (must precede the app.main import below).
os.environ.setdefault("ENVIRONMENT", "development")

_ENV_FILE = Path(__file__).resolve().parents[1] / ".env"


def _load_env_file(path: Path) -> None:
    """Load KEY=VALUE pairs from tests/.env (dependency-free).

    This module is also run with ``--noconftest``, so it cannot rely on
    ``tests/conftest.py`` priming the environment. Blank lines and ``#``
    comments are ignored; surrounding quotes are stripped; real environment
    variables always win via ``os.environ.setdefault``.
    """
    if not path.exists():
        return
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in {'"', "'"}:
            value = value[1:-1]
        if key:
            os.environ.setdefault(key, value)


_load_env_file(_ENV_FILE)
os.environ.setdefault("POSTGRES_USER", "soc360_app")
os.environ.setdefault("POSTGRES_DB", "soc360_test")
os.environ.setdefault("REDIS_HOST", "localhost")
os.environ.setdefault("REDIS_PORT", "6379")
os.environ.setdefault("REDIS_DB", "15")
os.environ.setdefault("REDIS_PASSWORD", "soc360_redis_dev_password")

import pytest  # noqa: E402
from httpx import ASGITransport, AsyncClient  # noqa: E402
from pydantic import SecretStr  # noqa: E402

from app.core import metrics_auth  # noqa: E402
from app.core.config import settings  # noqa: E402
from app.main import create_app  # noqa: E402


@pytest.fixture(autouse=True)
def _install_token(monkeypatch: pytest.MonkeyPatch):
    """Install a known token and clear the encoded-bytes cache.

    Restores the singleton ``settings.METRICS_TOKEN`` on teardown via
    ``monkeypatch`` and re-clears the caches so the next test starts clean.
    """
    monkeypatch.setattr(settings, "METRICS_TOKEN", SecretStr("test-token-correct"))
    monkeypatch.setattr(settings, "METRICS_TOKEN_PREVIOUS", None)
    metrics_auth._current_bytes.cache_clear()
    metrics_auth._previous_bytes.cache_clear()
    yield
    metrics_auth._current_bytes.cache_clear()
    metrics_auth._previous_bytes.cache_clear()


@pytest.mark.parametrize(
    ("headers", "expected_status", "sent_token"),
    [
        ({"x-metrics-token": "test-token-correct"}, 200, "test-token-correct"),
        ({"x-metrics-token": "wrong-secret-token"}, 401, "wrong-secret-token"),
        ({}, 401, None),
    ],
    ids=["valid_token", "wrong_token", "missing_token"],
)
@pytest.mark.asyncio
async def test_100_concurrent_metrics_auth_no_credential_leak(
    headers: dict[str, str],
    expected_status: int,
    sent_token: str | None,
    caplog: pytest.LogCaptureFixture,
    tmp_path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Spec #6: 100 concurrent /metrics requests enforce auth and never leak tokens in body or logs."""
    monkeypatch.setenv("PROMETHEUS_MULTIPROC_DIR", str(tmp_path))
    app = create_app()
    configured_token = "test-token-correct"

    async def _hit(client: AsyncClient) -> tuple[int, str, str]:
        response = await client.get("/metrics", headers=headers)
        return response.status_code, response.headers.get("content-type", ""), response.text

    with caplog.at_level("DEBUG"):
        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://test"
        ) as client:
            results = await asyncio.gather(*[_hit(client) for _ in range(100)])

    statuses = [r[0] for r in results]
    assert all(s == expected_status for s in statuses), (
        f"Expected all {expected_status}, got {set(statuses)}"
    )
    if expected_status == 200:
        assert all(
            ct.startswith("text/plain; version=0.0.4") for _, ct, _ in results
        ), f"Unexpected content-type: {results[0][1]!r}"

    full_log = caplog.text
    for secret in {t for t in (configured_token, sent_token) if t}:
        assert secret not in full_log, f"Token {secret!r} leaked in logs"
        assert all(secret not in body for _, _, body in results), (
            f"Token {secret!r} leaked in /metrics response body"
        )
