"""Lockout escalation table and email hashing for rate-limit keys (pure logic)."""

from __future__ import annotations

import pytest

from app.core.rate_limit import _get_lockout_seconds, _hash_email

_LOCKOUT_TABLE = [
    (0, 0),
    (1, 0),
    (4, 0),
    (5, 0),  # below or at threshold: no lockout yet
    (6, 3 * 60),
    (10, 3 * 60),
    (11, 15 * 60),
    (15, 15 * 60),
    (16, 60 * 60),
    (20, 60 * 60),
    (21, 4 * 60 * 60),
    (25, 4 * 60 * 60),
    (26, 24 * 60 * 60),
    (100, 24 * 60 * 60),
]


class TestLockoutEscalation:
    """Test the lockout threshold → duration mapping."""

    @pytest.mark.parametrize(
        ("failures", "expected_seconds"),
        [pytest.param(f, s, id=f"failures-{f}") for f, s in _LOCKOUT_TABLE],
    )
    def test_lockout_seconds_escalate_after_each_threshold(
        self, failures, expected_seconds
    ):
        """Lockout starts when failures EXCEED the threshold (not at it), then escalates."""
        assert _get_lockout_seconds(failures) == expected_seconds


class TestEmailHashing:
    """Test that emails are properly hashed for Redis keys."""

    @pytest.mark.parametrize(
        ("first", "second"),
        [
            pytest.param("user@example.com", "user@example.com", id="deterministic"),
            pytest.param("User@Example.COM", "user@example.com", id="case-insensitive"),
            pytest.param(
                "  user@example.com  ", "user@example.com", id="strips-whitespace"
            ),
        ],
    )
    def test_equivalent_emails_hash_equal(self, first, second):
        """Same email, modulo case and surrounding whitespace, produces the same hash."""
        assert _hash_email(first) == _hash_email(second)

    def test_hash_length(self):
        """Hash is truncated to 16 chars for readability."""
        assert len(_hash_email("any@email.com")) == 16

    def test_different_emails_different_hashes(self):
        """Different emails produce different hashes."""
        assert _hash_email("user1@example.com") != _hash_email("user2@example.com")


# ---------------------------------------------------------------------------
# Integration tests with FakeRedis
# ---------------------------------------------------------------------------
