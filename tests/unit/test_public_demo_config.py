"""Tests for runtime public demo configuration in app/core/config.py."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from app.core.config import Settings


def test_public_demo_disabled_by_default() -> None:
    s = Settings()
    assert s.PUBLIC_DEMO_ENABLED is False
    assert s.PUBLIC_DEMO_EMAIL == "viewer@acme.com"


def test_public_demo_rejects_empty_email_when_enabled(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("PUBLIC_DEMO_ENABLED", "true")
    monkeypatch.setenv("PUBLIC_DEMO_EMAIL", "   ")
    with pytest.raises(ValidationError, match="PUBLIC_DEMO_EMAIL"):
        Settings()


def test_public_demo_normalizes_email_when_enabled(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("PUBLIC_DEMO_ENABLED", "true")
    monkeypatch.setenv("PUBLIC_DEMO_EMAIL", "  Viewer@Acme.COM ")
    s = Settings()
    assert s.PUBLIC_DEMO_ENABLED is True
    assert s.PUBLIC_DEMO_EMAIL == "viewer@acme.com"
