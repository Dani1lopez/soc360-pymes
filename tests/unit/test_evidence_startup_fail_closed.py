"""Tests for fail-closed evidence signing key validation at startup (#69)."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from pydantic import SecretStr

from app.core.config import settings
from app.main import create_app, lifespan
from app.modules.evidence.keys import KeyConfigurationError, generate_keypair
from app.worker.celery_app import validate_worker_evidence_signing_key


@pytest.mark.asyncio
async def test_api_lifespan_fails_closed_in_production_without_signing_key(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "ENVIRONMENT", "production")
    monkeypatch.setattr(settings, "LLM_PROVIDER", "groq")
    monkeypatch.setattr(settings, "EVIDENCE_SIGNING_KEY_ID", "")
    monkeypatch.setattr(settings, "EVIDENCE_SIGNING_PRIVATE_KEY", None)
    monkeypatch.setattr(settings, "EVIDENCE_SIGNING_KEY_FILE", None)

    app = create_app()
    with pytest.raises(KeyConfigurationError):
        async with lifespan(app):
            pass


@pytest.mark.asyncio
async def test_api_lifespan_fails_closed_on_partial_signing_key_config(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "ENVIRONMENT", "development")
    monkeypatch.setattr(settings, "EVIDENCE_SIGNING_KEY_ID", "broken-key-id")
    monkeypatch.setattr(settings, "EVIDENCE_SIGNING_PRIVATE_KEY", None)
    monkeypatch.setattr(settings, "EVIDENCE_SIGNING_KEY_FILE", None)

    app = create_app()
    with pytest.raises(KeyConfigurationError):
        async with lifespan(app):
            pass


@pytest.mark.asyncio
async def test_api_lifespan_registers_public_key_at_startup(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    kp = generate_keypair()
    monkeypatch.setattr(settings, "ENVIRONMENT", "development")
    monkeypatch.setattr(settings, "EVIDENCE_SIGNING_KEY_ID", "startup-key-1")
    monkeypatch.setattr(
        settings, "EVIDENCE_SIGNING_PRIVATE_KEY", SecretStr(kp.private_key_b64)
    )
    monkeypatch.setattr(settings, "EVIDENCE_SIGNING_KEY_FILE", None)

    fake_session = AsyncMock()
    fake_cm = MagicMock()
    fake_cm.__aenter__ = AsyncMock(return_value=fake_session)
    fake_cm.__aexit__ = AsyncMock(return_value=False)

    mock_register = AsyncMock()
    mock_redis = AsyncMock()
    mock_redis.xreadgroup = AsyncMock(return_value=[])
    mock_redis.xpending_range = AsyncMock(return_value=[])

    with (
        patch("app.main.AsyncSessionLocal", return_value=fake_cm),
        patch("app.main.set_tenant_context", new=AsyncMock()),
        patch(
            "app.modules.evidence.service.EvidenceService.ensure_key_registered",
            new=mock_register,
        ),
        patch("app.main.ping_redis_with_retry", new=AsyncMock(return_value=True)),
        patch("app.main.get_redis_client", new=AsyncMock(return_value=mock_redis)),
        patch("app.main.close_pool", new=AsyncMock()),
    ):
        app = create_app()
        async with lifespan(app):
            pass

    mock_register.assert_awaited_once_with(fake_session)
    fake_session.commit.assert_awaited_once()


def test_worker_startup_fails_closed_in_production_without_signing_key(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "ENVIRONMENT", "production")
    monkeypatch.setattr(settings, "EVIDENCE_SIGNING_KEY_ID", "")
    monkeypatch.setattr(settings, "EVIDENCE_SIGNING_PRIVATE_KEY", None)
    monkeypatch.setattr(settings, "EVIDENCE_SIGNING_KEY_FILE", None)

    with pytest.raises(KeyConfigurationError):
        validate_worker_evidence_signing_key()
