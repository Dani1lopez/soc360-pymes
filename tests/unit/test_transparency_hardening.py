"""Unit tests for transparency log hardening (#71)."""

from __future__ import annotations

import uuid
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import HTTPException

from app.modules.evidence import tasks as evidence_tasks
from app.modules.evidence.keys import KeyConfigurationError
from app.modules.transparency import router as transparency_router
from app.modules.transparency import tasks as transparency_tasks


@pytest.mark.asyncio
async def test_transparency_rate_limit_uses_atomic_pipeline() -> None:
    """Rate limit uses atomic MULTI/EXEC pipeline (INCR + EXPIRE NX) and returns 429 above threshold."""
    pipe = MagicMock()
    pipe.__aenter__ = AsyncMock(return_value=pipe)
    pipe.__aexit__ = AsyncMock(return_value=False)
    pipe.execute = AsyncMock(
        side_effect=[[1, True], [transparency_router.TRANSPARENCY_RATE_LIMIT_MAX + 1, False]]
    )
    redis = MagicMock()
    redis.pipeline = MagicMock(return_value=pipe)
    request = SimpleNamespace(
        client=SimpleNamespace(host="198.51.100.7"),
        headers={},
    )

    await transparency_router._enforce_ip_rate_limit(request, redis)  # type: ignore[arg-type]
    redis.pipeline.assert_called_once_with(transaction=True)
    pipe.incr.assert_called_once()
    pipe.expire.assert_called_once()
    assert pipe.expire.call_args.kwargs == {"nx": True}

    with pytest.raises(HTTPException) as exc_info:
        await transparency_router._enforce_ip_rate_limit(request, redis)  # type: ignore[arg-type]
    assert exc_info.value.status_code == 429


@pytest.mark.asyncio
async def test_seal_tree_skips_gracefully_when_signing_key_unconfigured() -> None:
    """seal_tree logs and returns 0 instead of raising KeyConfigurationError every 10m."""
    with patch.object(
        transparency_tasks.EvidenceService,
        "from_settings",
        side_effect=KeyConfigurationError("missing key"),
    ):
        size = await transparency_tasks._seal_tree_async()
    assert size == 0


@pytest.mark.asyncio
async def test_append_to_transparency_log_logs_error_without_raising() -> None:
    """Failed transparency append logs transparency_append_failed and keeps the evidence."""
    record = SimpleNamespace(id=uuid.uuid4(), record_hash="a" * 64)

    class _BrokenSessionCM:
        async def __aenter__(self):
            raise RuntimeError("db timeout")

        async def __aexit__(self, *_args):
            return False

    with patch.object(evidence_tasks.logger, "error") as log_error:
        await evidence_tasks._append_to_transparency_log(
            lambda: _BrokenSessionCM(), record  # type: ignore[arg-type]
        )

    log_error.assert_called_once()
    assert log_error.call_args.args[0] == "transparency_append_failed"
