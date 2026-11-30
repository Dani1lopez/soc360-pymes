"""Free-text search helpers shared by list endpoints."""

from __future__ import annotations

from typing import Annotated

from fastapi import Query

SEARCH_MAX_LENGTH = 100

#: ``q`` query parameter shared by searchable list endpoints (default ``None``).
SearchQuery = Annotated[
    str | None,
    Query(
        max_length=SEARCH_MAX_LENGTH,
        description="Case-insensitive substring search; blank values are ignored.",
    ),
]


def normalize_search(q: str | None) -> str | None:
    """Return the trimmed search text, or ``None`` when there is nothing to search."""
    if q is None:
        return None
    text = q.strip()
    return text or None


def contains_pattern(text: str) -> str:
    """Build an ``ILIKE`` pattern that matches ``text`` literally anywhere.

    ``%``, ``_`` and the escape character itself are escaped so user input
    never acts as a wildcard. Use with ``escape="\\"``.
    """
    escaped = text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"
