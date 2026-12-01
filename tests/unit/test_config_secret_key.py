"""Tests for app/core/config.py — SECRET_KEY strength validation (issue #250)."""

from __future__ import annotations

import pytest

# Shared required fields to create Settings instances in tests
_REQUIRED = dict(
    DATABASE_URL="postgresql+asyncpg://test:test@localhost/test",
    DATABASE_URL_MIGRATION="postgresql+asyncpg://test:test@localhost/test",
    POSTGRES_USER="test",
    POSTGRES_PASSWORD="test",
    POSTGRES_DB="test",
)

# Valid high-entropy key (~4.7 bits/char, 128 chars)
_VALID_KEY = "abcdefghijklmnopqrstuvwxyz" * 5  # 130 chars


class TestSecretKeyMinimumLength:
    """SECRET_KEY must be at least 128 characters."""

    def test_127_char_key_rejected(self):
        """A 127-character key must be rejected."""
        from app.core.config import Settings

        with pytest.raises(ValueError, match="128"):
            Settings(
                _env_file=None,
                SECRET_KEY="a" * 127,
                LLM_PROVIDER="ollama",
                **_REQUIRED,
            )

    @pytest.mark.parametrize(
        "key",
        [
            pytest.param(
                "".join(chr(ord("a") + (i % 26)) for i in range(128)),
                id="128-chars-diverse",
            ),
            pytest.param(_VALID_KEY, id="valid-random-like"),
            pytest.param(
                "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_"
                "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_",
                id="token-urlsafe-style",
            ),
        ],
    )
    def test_strong_key_accepted(self, key):
        """High-entropy keys of at least 128 characters must be accepted unchanged."""
        from app.core.config import Settings

        s = Settings(
            _env_file=None,
            SECRET_KEY=key,
            LLM_PROVIDER="ollama",
            **_REQUIRED,
        )
        assert s.SECRET_KEY == key


class TestSecretKeyEntropy:
    """SECRET_KEY must have sufficient entropy."""

    @pytest.mark.parametrize(
        "key",
        [
            # 128 identical characters: max freq ratio = 1.0 > 0.5
            pytest.param("x" * 128, id="single-repeated-char"),
            # 65 identical 'x' out of 128: max freq ratio ≈ 0.508 > 0.5
            pytest.param(
                "x" * 65 + "".join(chr(ord("a") + (i % 26)) for i in range(63)),
                id="mostly-repeated-char",
            ),
            # 128 chars, only 4 unique, Shannon entropy = 2.0 bits/char < 3.0
            pytest.param("abcd" * 32, id="low-shannon-entropy"),
        ],
    )
    def test_low_entropy_key_rejected(self, key):
        """Keys with a dominant character or low Shannon entropy MUST be rejected."""
        from app.core.config import Settings

        with pytest.raises(ValueError, match="entropía|entrop"):
            Settings(
                _env_file=None,
                SECRET_KEY=key,
                LLM_PROVIDER="ollama",
                **_REQUIRED,
            )
