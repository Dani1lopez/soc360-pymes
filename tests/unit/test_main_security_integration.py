"""Tests for app/main.py — security integration guards."""

from __future__ import annotations

import pytest

from app.core.config import settings
from app.main import create_app


class TestMainSecurityIntegration:
    """Validate production vs development guards in FastAPI bootstrap."""

    @pytest.mark.parametrize(
        ("environment", "attr", "expected"),
        [
            pytest.param(
                "production", "docs_url", None, id="docs-hidden-in-production"
            ),
            pytest.param(
                "development", "docs_url", "/api/docs", id="docs-kept-in-development"
            ),
            pytest.param(
                "production", "redoc_url", None, id="redoc-hidden-in-production"
            ),
            pytest.param(
                "production", "openapi_url", None, id="openapi-hidden-in-production"
            ),
            pytest.param(
                "development",
                "openapi_url",
                "/api/openapi.json",
                id="openapi-kept-in-development",
            ),
        ],
    )
    def test_docs_routes_follow_environment(
        self,
        monkeypatch: pytest.MonkeyPatch,
        environment: str,
        attr: str,
        expected: str | None,
    ):
        """Interactive docs and the OpenAPI schema are exposed only outside production."""
        monkeypatch.setattr(settings, "ENVIRONMENT", environment)
        app = create_app()
        assert getattr(app, attr) == expected
