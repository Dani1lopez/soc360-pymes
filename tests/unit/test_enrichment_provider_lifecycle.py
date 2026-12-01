"""Unit tests for the enrichment task provider and engine lifecycle."""

from __future__ import annotations

import inspect
from typing import Self
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from app.core.llm.factory import create_llm_provider
from app.worker import enrichment_tasks


class _ClosableProvider:
    def __init__(self, close_error: Exception | None = None) -> None:
        self.closed = False
        self._close_error = close_error

    async def complete(self, *args: object, **kwargs: object) -> str:
        return "ok"

    async def close(self) -> None:
        self.closed = True
        if self._close_error is not None:
            raise self._close_error


class _FakeSession:
    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(self, exc_type: object, exc: object, tb: object) -> bool:
        return False

    async def commit(self) -> None:
        return None


class _FakeEngine:
    def __init__(self) -> None:
        self.disposed = False

    async def dispose(self) -> None:
        self.disposed = True


def _patch_enrichment(
    monkeypatch: pytest.MonkeyPatch, enrich_side_effect: Exception
) -> None:
    monkeypatch.setattr(
        enrichment_tasks,
        "async_sessionmaker",
        lambda *a, **kw: lambda: _FakeSession(),
    )
    monkeypatch.setattr(enrichment_tasks, "set_tenant_context", AsyncMock())
    monkeypatch.setattr(
        enrichment_tasks,
        "enrich_vulnerability",
        AsyncMock(side_effect=enrich_side_effect),
    )


def test_enrichment_task_defaults_to_fresh_provider_factory() -> None:
    sig = inspect.signature(enrichment_tasks._enrich)
    assert sig.parameters["provider_factory"].default is create_llm_provider


@pytest.mark.asyncio
async def test_enrichment_closes_provider_and_disposes_engine_on_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _patch_enrichment(monkeypatch, RuntimeError("boom"))
    engine = _FakeEngine()
    provider = _ClosableProvider()

    with pytest.raises(RuntimeError, match="boom"):
        await enrichment_tasks._enrich(
            str(uuid4()),
            str(uuid4()),
            None,
            engine_factory=lambda: engine,
            provider_factory=lambda: provider,
            model_name=lambda: "test-model",
        )

    assert provider.closed is True
    assert engine.disposed is True


@pytest.mark.asyncio
async def test_enrichment_disposes_engine_when_provider_factory_fails() -> None:
    engine = _FakeEngine()

    def _boom() -> _ClosableProvider:
        raise RuntimeError("factory boom")

    with pytest.raises(RuntimeError, match="factory boom"):
        await enrichment_tasks._enrich(
            str(uuid4()),
            str(uuid4()),
            None,
            engine_factory=lambda: engine,
            provider_factory=_boom,
            model_name=lambda: "test-model",
        )

    assert engine.disposed is True


@pytest.mark.asyncio
async def test_enrichment_disposes_engine_when_provider_close_fails(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _patch_enrichment(monkeypatch, RuntimeError("boom"))
    engine = _FakeEngine()
    provider = _ClosableProvider(close_error=RuntimeError("close boom"))

    with pytest.raises(RuntimeError, match="close boom"):
        await enrichment_tasks._enrich(
            str(uuid4()),
            str(uuid4()),
            None,
            engine_factory=lambda: engine,
            provider_factory=lambda: provider,
            model_name=lambda: "test-model",
        )

    assert provider.closed is True
    assert engine.disposed is True
