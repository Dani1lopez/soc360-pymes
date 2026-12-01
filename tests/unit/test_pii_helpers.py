"""Tests for app/core/pii.py — PII sanitization helpers."""

from __future__ import annotations

import pytest

from app.core.pii import hash_email, mask_ip, sanitize_user_agent


class TestHashEmail:
    """Validate hash_email behaviour."""

    def test_hash_email_returns_32_char_hex(self):
        """hash_email MUST return a 32-character hexadecimal string."""
        result = hash_email("user@example.com")
        assert result is not None
        assert len(result) == 32
        assert int(result, 16) >= 0  # valid hex

    def test_hash_email_is_deterministic(self):
        """The same email MUST always hash to the same value."""
        assert hash_email("user@example.com") == hash_email("user@example.com")

    def test_hash_email_ignores_case_and_surrounding_spaces(self):
        """Case and surrounding whitespace MUST NOT change the hash."""
        assert hash_email(" User@Example.COM ") == hash_email("user@example.com")

    def test_hash_email_differs_per_email(self):
        """Different emails MUST hash to different values."""
        assert hash_email("user@example.com") != hash_email("other@example.com")

    @pytest.mark.parametrize(
        "value",
        [pytest.param(None, id="none"), pytest.param("", id="empty-string")],
    )
    def test_hash_email_with_missing_value_returns_none(self, value):
        """hash_email MUST return None when input is None or the empty string."""
        assert hash_email(value) is None


class TestMaskIp:
    """Validate mask_ip behaviour."""

    def test_mask_ip_ipv4_returns_24_prefix(self):
        """mask_ip MUST return /24 prefix for a valid IPv4 address."""
        result = mask_ip("192.168.1.100")
        assert result == "192.168.1.0/24"

    def test_mask_ip_ipv6_returns_64_prefix(self):
        """mask_ip MUST return /64 prefix for a valid IPv6 address."""
        result = mask_ip("2001:db8::1")
        assert result == "2001:db8::/64"

    @pytest.mark.parametrize(
        "value",
        [pytest.param(None, id="none"), pytest.param("", id="empty-string")],
    )
    def test_mask_ip_with_missing_value_returns_none(self, value):
        """mask_ip MUST return None when input is None or the empty string."""
        assert mask_ip(value) is None

    def test_mask_ip_non_ipv4_returns_original(self):
        """mask_ip MUST return original string for non-IPv4 input."""
        assert mask_ip("not-an-ip") == "not-an-ip"


class TestSanitizeUserAgent:
    """Validate sanitize_user_agent behaviour (REQ-140-R08)."""

    @pytest.mark.parametrize(
        "value",
        [
            pytest.param(None, id="none"),
            pytest.param("", id="empty-string"),
            pytest.param("   \t  \n  ", id="whitespace-only"),
        ],
    )
    def test_blank_user_agent_returns_none(self, value):
        """sanitize_user_agent MUST return None for None, empty, or whitespace-only input."""
        assert sanitize_user_agent(value) is None

    def test_control_chars_are_replaced(self):
        """Control characters MUST be replaced with space."""
        result = sanitize_user_agent("Mozilla\x00Foo\x1fBar\x7f")
        assert result is not None
        assert "\x00" not in result
        assert "\x1f" not in result
        assert "\x7f" not in result
        # Replaced with spaces, then collapsed
        assert result == "Mozilla Foo Bar"

    def test_whitespace_is_collapsed(self):
        """Runs of whitespace MUST be collapsed to single space."""
        result = sanitize_user_agent("Mozilla/5.0   (Linux;   Android 13)")
        assert result == "Mozilla/5.0 (Linux; Android 13)"

    def test_long_ua_is_capped_at_256(self):
        """Output MUST be capped at 256 characters."""
        long_ua = "Mozilla/5.0 " + "x" * 500
        result = sanitize_user_agent(long_ua)
        assert result is not None
        assert len(result) == 256

    def test_normal_ua_passes_through(self):
        """Normal User-Agent MUST remain unchanged (except whitespace normalization)."""
        ua = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36"
        result = sanitize_user_agent(ua)
        assert result == ua

    def test_leading_trailing_whitespace_stripped(self):
        """Leading and trailing whitespace MUST be stripped."""
        result = sanitize_user_agent("  Chrome/120  ")
        assert result == "Chrome/120"
