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

    def test_llm_provider_accepts_valid_value_groq(self):
        """LLM_PROVIDER must accept 'groq'."""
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
            LLM_PROVIDER="groq",
        )
        assert s.LLM_PROVIDER == "groq"

    def test_llm_provider_accepts_valid_value_ollama(self):
        """LLM_PROVIDER must accept 'ollama'."""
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
            LLM_PROVIDER="ollama",
        )
        assert s.LLM_PROVIDER == "ollama"

    def test_llm_provider_accepts_valid_value_openai(self):
        """LLM_PROVIDER must accept 'openai'."""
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
            LLM_PROVIDER="openai",
        )
        assert s.LLM_PROVIDER == "openai"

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

    def test_llm_timeout_default_is_30(self):
        """LLM_TIMEOUT should default to 30 seconds."""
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
        assert s.LLM_TIMEOUT == 30

    def test_llm_max_tokens_default_is_2048(self):
        """LLM_MAX_TOKENS should default to 2048."""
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
        assert s.LLM_MAX_TOKENS == 2048

    def test_llm_temperature_default_is_01(self):
        """LLM_TEMPERATURE should default to 0.1."""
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
        assert s.LLM_TEMPERATURE == 0.1

    def test_llm_provider_default_is_groq(self):
        """LLM_PROVIDER should default to 'groq'."""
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
        assert s.LLM_PROVIDER == "groq"
