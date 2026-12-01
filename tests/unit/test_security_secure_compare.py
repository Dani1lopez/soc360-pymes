"""Constant-time comparison helper."""

# fmt: off
from __future__ import annotations

from app.core.security import (
    secure_compare,
)


class TestSecureCompare:
    """Unit coverage for constant-time string comparisons."""

    def test_equal_strings_return_true(self):
        assert secure_compare("same-token", "same-token") is True

    def test_unequal_strings_return_false(self):
        assert secure_compare("same-token", "other-token") is False

    def test_different_lengths_return_false(self):
        assert secure_compare("short", "short-but-longer") is False

    def test_empty_strings_return_true(self):
        assert secure_compare("", "") is True
