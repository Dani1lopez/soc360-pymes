from __future__ import annotations

import pytest

# Deterministic high-entropy key (128 chars, ~4.7 bits/char Shannon entropy)
# Satisfies SECRET_KEY validator: length >= 128, max freq ratio <= 0.5, entropy >= 3.0
_TEST_SECRET_KEY = "abcdefghijklmnopqrstuvwxyz" * 5  # 130 chars


class TestLLMProviderValidator:
    """Verify LLM_PROVIDER validator rejects invalid values."""

    def test_llm_provider_rejects_invalid_value(self):
        """LLM_PROVIDER must be validated against allowed providers."""
        from app.core.config import Settings

        # These required fields must be present even if we're testing the validator
        with pytest.raises(ValueError, match="LLM_PROVIDER"):
            Settings(
                _env_file=None,
                SECRET_KEY=_TEST_SECRET_KEY,
                DATABASE_URL="postgresql+asyncpg://test:test@localhost/test",
                DATABASE_URL_MIGRATION="postgresql+asyncpg://test:test@localhost/test",
                POSTGRES_USER="test",
                POSTGRES_PASSWORD="test",
                POSTGRES_DB="test",
                GROQ_API_KEY="gsk_" + "test_only_for_unit_tests_not_a_real_key",
                LLM_PROVIDER="invalid_provider",
            )

    @pytest.mark.parametrize("provider", ["groq", "ollama", "openai"])
    def test_llm_provider_accepts_valid_value(self, provider: str):
        """LLM_PROVIDER must accept each supported provider name."""
        from app.core.config import Settings

        s = Settings(
            _env_file=None,
            SECRET_KEY=_TEST_SECRET_KEY,
            DATABASE_URL="postgresql+asyncpg://test:test@localhost/test",
            DATABASE_URL_MIGRATION="postgresql+asyncpg://test:test@localhost/test",
            POSTGRES_USER="test",
            POSTGRES_PASSWORD="test",
            POSTGRES_DB="test",
            GROQ_API_KEY="gsk_" + "test_only_for_unit_tests_not_a_real_key",
            LLM_PROVIDER=provider,
        )
        assert s.LLM_PROVIDER == provider

    def test_non_groq_provider_does_not_require_groq_api_key(self):
        """Non-Groq providers must not require GROQ_API_KEY."""
        from app.core.config import Settings

        s = Settings(
            _env_file=None,
            SECRET_KEY=_TEST_SECRET_KEY,
            DATABASE_URL="postgresql+asyncpg://test:test@localhost/test",
            DATABASE_URL_MIGRATION="postgresql+asyncpg://test:test@localhost/test",
            POSTGRES_USER="test",
            POSTGRES_PASSWORD="test",
            POSTGRES_DB="test",
            LLM_PROVIDER="ollama",
            GROQ_API_KEY=None,
        )

        assert s.LLM_PROVIDER == "ollama"
        assert s.GROQ_API_KEY is None

    def test_groq_provider_requires_groq_api_key(self):
        """Groq provider still requires a Groq API key."""
        from app.core.config import Settings

        with pytest.raises(ValueError, match="GROQ_API_KEY"):
            Settings(
                _env_file=None,
                SECRET_KEY=_TEST_SECRET_KEY,
                DATABASE_URL="postgresql+asyncpg://test:test@localhost/test",
                DATABASE_URL_MIGRATION="postgresql+asyncpg://test:test@localhost/test",
                POSTGRES_USER="test",
                POSTGRES_PASSWORD="test",
                POSTGRES_DB="test",
                LLM_PROVIDER="groq",
                GROQ_API_KEY=None,
            )


class TestLLMSettingsDefaults:
    """Verify LLM settings have sensible defaults."""

    @pytest.mark.parametrize(
        ("field", "expected"),
        [
            pytest.param("LLM_TIMEOUT", 30, id="timeout-30"),
            pytest.param("LLM_MAX_TOKENS", 2048, id="max-tokens-2048"),
            pytest.param("LLM_TEMPERATURE", 0.1, id="temperature-0.1"),
            pytest.param("LLM_PROVIDER", "groq", id="provider-groq"),
        ],
    )
    def test_llm_default(self, field: str, expected: object):
        """LLM settings default to their documented values."""
        from app.core.config import Settings

        s = Settings(
            _env_file=None,
            SECRET_KEY=_TEST_SECRET_KEY,
            DATABASE_URL="postgresql+asyncpg://test:test@localhost/test",
            DATABASE_URL_MIGRATION="postgresql+asyncpg://test:test@localhost/test",
            POSTGRES_USER="test",
            POSTGRES_PASSWORD="test",
            POSTGRES_DB="test",
            GROQ_API_KEY="gsk_" + "test_only_for_unit_tests_not_a_real_key",
        )
        assert getattr(s, field) == expected
