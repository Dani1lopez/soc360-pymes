"""Helpers to build isolated ``Settings`` instances in config tests."""

from __future__ import annotations

# Shared required fields (no REDIS_URL: structured fields only).
REQUIRED_SETTINGS = dict(
    ENVIRONMENT="development",
    DATABASE_URL="postgresql+asyncpg://test:test@localhost/test",
    DATABASE_URL_MIGRATION="postgresql+asyncpg://test:test@localhost/test",
    POSTGRES_USER="test",
    POSTGRES_PASSWORD="test",
    POSTGRES_DB="test",
    LLM_PROVIDER="ollama",
)


def make_settings(**overrides):
    """Construct a ``Settings`` instance; ``_env_file=None`` isolates from operator ``.env``."""
    from app.core.config import Settings

    base = dict(
        _env_file=None,
        DATABASE_URL="postgresql+asyncpg://test:test@localhost/test",
        DATABASE_URL_MIGRATION="postgresql+asyncpg://test:test@localhost/test",
        POSTGRES_USER="test",
        POSTGRES_PASSWORD="test",
        POSTGRES_DB="test",
        SECRET_KEY="".join(chr(ord("a") + (i % 26)) for i in range(128)),
        IBAN_HMAC_SECRET="test-iban-hmac-secret-at-least-32-bytes-long!",
        LLM_PROVIDER="ollama",
        ENVIRONMENT="development",
    )
    base.update(overrides)
    return Settings(**base)
