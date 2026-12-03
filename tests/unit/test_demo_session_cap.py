"""Session cap applied to the shared public demo viewer."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from app.core.config import settings
from app.modules.auth.service import MAX_ACTIVE_SESSIONS, _session_cap_for


def _user(**overrides: object) -> SimpleNamespace:
    base: dict[str, object] = {
        "email": "viewer@acme.com",
        "role": "viewer",
        "is_superadmin": False,
    }
    base.update(overrides)
    return SimpleNamespace(**base)


@pytest.fixture(autouse=True)
def _demo_on(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "PUBLIC_DEMO_ENABLED", True)
    monkeypatch.setattr(settings, "PUBLIC_DEMO_EMAIL", "viewer@acme.com")
    monkeypatch.setattr(settings, "PUBLIC_DEMO_MAX_SESSIONS", 50)


def test_demo_viewer_gets_demo_cap() -> None:
    assert _session_cap_for(_user(email=" Viewer@Acme.com ")) == 50  # type: ignore[arg-type]


@pytest.mark.parametrize(
    "overrides",
    [
        {"email": "other@acme.com"},
        {"role": "admin"},
        {"is_superadmin": True},
    ],
)
def test_other_users_keep_default_cap(overrides: dict[str, object]) -> None:
    assert _session_cap_for(_user(**overrides)) == MAX_ACTIVE_SESSIONS  # type: ignore[arg-type]


def test_demo_disabled_keeps_default_cap(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "PUBLIC_DEMO_ENABLED", False)
    assert _session_cap_for(_user()) == MAX_ACTIVE_SESSIONS  # type: ignore[arg-type]
