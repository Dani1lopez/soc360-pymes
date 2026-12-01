"""Unit tests for the LLM provider factory and singleton lifecycle."""

from __future__ import annotations

import pytest

from app.core.llm import _llm_singletons, get_llm_provider
from app.core.llm.factory import create_llm_provider


@pytest.mark.asyncio
async def test_create_llm_provider_is_fresh_and_get_llm_provider_is_singleton(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _llm_singletons.clear()
    monkeypatch.setattr("app.core.llm.settings.LLM_PROVIDER", "openai")
    monkeypatch.setattr("app.core.llm.settings.OPENAI_API_KEY", "test-key")
    monkeypatch.setattr("app.core.llm.settings.OPENAI_MODEL", "test-model")

    p1 = create_llm_provider()
    p2 = create_llm_provider()
    g1 = get_llm_provider()
    g2 = get_llm_provider()
    try:
        assert p1 is not p2
        assert g1 is g2
        assert g1 is not p1
        assert g1 is not p2

        await p1.close()
        assert p1._client.is_closed is True
        assert p2._client.is_closed is False
    finally:
        await p2.close()
        await p1.close()
        await g1.close()
        _llm_singletons.clear()
