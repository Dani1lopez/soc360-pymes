"""Tests for app/core/config.py — REDIS_OUTAGE_RETRY_AFTER_SECONDS boundary validation.

PR4 #260: must accept 1..300 inclusive and reject 0, 301, non-integers.
"""

from __future__ import annotations

import pytest

from tests.helpers.settings import make_settings


class TestRetryAfterBoundaries:
    """``REDIS_OUTAGE_RETRY_AFTER_SECONDS`` MUST accept 1..300 and reject others."""

    @pytest.mark.parametrize(
        ("value", "match"),
        [
            pytest.param(0, "(?i)REDIS_OUTAGE_RETRY_AFTER_SECONDS", id="zero"),
            pytest.param(301, "(?i)REDIS_OUTAGE_RETRY_AFTER_SECONDS", id="above-range"),
            pytest.param(-1, "(?i)REDIS_OUTAGE_RETRY_AFTER_SECONDS", id="negative"),
            pytest.param("not-an-int", None, id="non-integer"),
        ],
    )
    def test_invalid_value_rejected(self, value: object, match: str | None) -> None:
        with pytest.raises(ValueError, match=match):
            make_settings(REDIS_OUTAGE_RETRY_AFTER_SECONDS=value)  # type: ignore[arg-type]

    @pytest.mark.parametrize("value", [1, 30, 300])
    def test_in_range_accepted(self, value: int) -> None:
        s = make_settings(REDIS_OUTAGE_RETRY_AFTER_SECONDS=value)
        assert s.REDIS_OUTAGE_RETRY_AFTER_SECONDS == value
