"""Tests for app/core/config.py — settings env override behavior."""
from __future__ import annotations

import pytest
from pydantic import ValidationError


class TestSettingsEnvOverride:
    """Validate that Settings fields can be overridden via environment variables."""

    def test_event_max_retries_env_override(self, monkeypatch: pytest.MonkeyPatch):
        """EVENT_MAX_RETRIES MUST be overridable via environment variable."""
        from app.core.config import Settings

        monkeypatch.setenv("EVENT_MAX_RETRIES", "7")
        # Create a fresh Settings instance — the module-level `settings` singleton
        # was already loaded with defaults; we test override on a new instance.
        local_settings = Settings()
        assert local_settings.EVENT_MAX_RETRIES == 7

    def test_event_stream_prefix_env_override(self, monkeypatch: pytest.MonkeyPatch):
        """EVENT_STREAM_PREFIX MUST be overridable via environment variable."""
        from app.core.config import Settings

        monkeypatch.setenv("EVENT_STREAM_PREFIX", "custom_events")
        local_settings = Settings()
        assert local_settings.EVENT_STREAM_PREFIX == "custom_events"

    def test_threat_intel_allowed_hosts_env_override(self, monkeypatch: pytest.MonkeyPatch):
        from app.core.config import Settings

        monkeypatch.setenv(
            "THREAT_INTEL_ALLOWED_HOSTS", '[" FEEDS.EXAMPLE. ", "backup.example"]'
        )
        assert Settings().THREAT_INTEL_ALLOWED_HOSTS == ["feeds.example", "backup.example"]

    @pytest.mark.parametrize("value", ['[""]', '["  "]', '["."]'])
    def test_threat_intel_allowed_hosts_rejects_empty_entries(
        self, monkeypatch: pytest.MonkeyPatch, value: str
    ):
        from app.core.config import Settings

        monkeypatch.setenv("THREAT_INTEL_ALLOWED_HOSTS", value)
        with pytest.raises(ValidationError, match="THREAT_INTEL_ALLOWED_HOSTS"):
            Settings()

    def test_db_statement_timeout_ms_default(self):
        """DB_STATEMENT_TIMEOUT_MS MUST default to 30000 (30s) for safety."""
        from app.core.config import Settings

        s = Settings()
        assert s.DB_STATEMENT_TIMEOUT_MS == 30_000

    def test_db_statement_timeout_ms_env_override(self, monkeypatch: pytest.MonkeyPatch):
        """DB_STATEMENT_TIMEOUT_MS MUST be overridable via environment variable."""
        from app.core.config import Settings

        monkeypatch.setenv("DB_STATEMENT_TIMEOUT_MS", "15000")
        s = Settings()
        assert s.DB_STATEMENT_TIMEOUT_MS == 15_000

    def test_db_lock_timeout_ms_default(self):
        """DB_LOCK_TIMEOUT_MS MUST default to 5000 (5s) for safety."""
        from app.core.config import Settings

        s = Settings()
        assert s.DB_LOCK_TIMEOUT_MS == 5_000

    def test_db_lock_timeout_ms_env_override(self, monkeypatch: pytest.MonkeyPatch):
        """DB_LOCK_TIMEOUT_MS MUST be overridable via environment variable."""
        from app.core.config import Settings

        monkeypatch.setenv("DB_LOCK_TIMEOUT_MS", "10000")
        s = Settings()
        assert s.DB_LOCK_TIMEOUT_MS == 10_000

    @pytest.mark.parametrize(
        ("field", "value"),
        [
            ("DB_STATEMENT_TIMEOUT_MS", "0"),
            ("DB_STATEMENT_TIMEOUT_MS", "-5000"),
            ("DB_LOCK_TIMEOUT_MS", "0"),
            ("DB_LOCK_TIMEOUT_MS", "-1"),
        ],
    )
    def test_db_timeout_rejects_zero_and_negative(
        self, monkeypatch: pytest.MonkeyPatch, field: str, value: str
    ):
        """DB timeouts MUST be positive: PostgreSQL treats 0 as 'disabled',
        which silently defeats the safety net."""
        from app.core.config import Settings

        monkeypatch.setenv(field, value)
        with pytest.raises(ValidationError, match=rf"{field}\n.*must be positive"):
            Settings(
                _env_file=None,
                SECRET_KEY="abcdefghijklmnopqrstuvwxyz" * 5,
                DATABASE_URL="postgresql+asyncpg://test:test@localhost/test",
                DATABASE_URL_MIGRATION="postgresql+asyncpg://test:test@localhost/test",
                POSTGRES_USER="test",
                POSTGRES_PASSWORD="test",
                POSTGRES_DB="test",
                GROQ_API_KEY="gsk_" + "test_only_for_unit_tests_not_a_real_key",
            )
