"""Shared free-text search helpers (app/core/search.py)."""

from __future__ import annotations

import pytest

from app.core.search import contains_pattern, normalize_search


@pytest.mark.parametrize(("raw", "expected"), [(None, None), ("", None), ("   ", None), (" web ", "web")])
def test_normalize_search_trims_and_ignores_blank(raw: str | None, expected: str | None) -> None:
    assert normalize_search(raw) == expected


@pytest.mark.parametrize(
    ("text", "pattern"),
    [
        ("web", "%web%"),
        ("50%", "%50\\%%"),
        ("a_b", "%a\\_b%"),
        ("c:\\tmp", "%c:\\\\tmp%"),
    ],
)
def test_contains_pattern_escapes_like_wildcards(text: str, pattern: str) -> None:
    assert contains_pattern(text) == pattern
