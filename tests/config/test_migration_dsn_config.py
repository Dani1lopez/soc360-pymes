"""Static configuration tests for the migration-owner DSN wiring."""

from __future__ import annotations

import runpy
from pathlib import Path
from unittest.mock import MagicMock

import pytest
import yaml

_ROOT = Path(__file__).resolve().parents[2]


def test_compose_only_migrate_receives_migration_owner_dsn() -> None:
    data = yaml.safe_load(
        (_ROOT / "docker-compose.app.yml").read_text(encoding="utf-8")
    )
    services = data["services"]

    assert (
        services["migrate"]["environment"]["DATABASE_URL_MIGRATION"]
        == "${STACK_DB_MIGRATION_DSN}"
    )
    for service_name in ("api", "worker", "beat", "maintenance", "enrichment"):
        env = services[service_name]["environment"]
        assert env.get("DATABASE_URL_MIGRATION") == ""


def test_settings_loads_without_database_url_migration(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.core.config import Settings

    monkeypatch.delenv("DATABASE_URL_MIGRATION", raising=False)
    s = Settings(
        _env_file=None,
        SECRET_KEY="".join(chr(ord("a") + (i % 26)) for i in range(130)),
        LLM_PROVIDER="ollama",
        DATABASE_URL="postgresql+asyncpg://test:test@localhost/test",
        POSTGRES_USER="test",
        POSTGRES_PASSWORD="test",
        POSTGRES_DB="test",
    )
    assert s.DATABASE_URL_MIGRATION == ""


def test_alembic_env_rejects_empty_migration_dsn(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("app.core.config.settings.DATABASE_URL_MIGRATION", "")
    fake_context = MagicMock()
    fake_context.config.config_file_name = None
    monkeypatch.setattr("alembic.context", fake_context)

    with pytest.raises(RuntimeError, match="DATABASE_URL_MIGRATION"):
        runpy.run_path(str(_ROOT / "migrations" / "env.py"))
