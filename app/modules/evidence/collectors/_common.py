"""Shared helpers for evidence collectors (F04)."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any


def parse_observed_at(raw: Any) -> datetime:
    """Parse an ISO-8601 timestamp or datetime into UTC-aware datetime."""
    if isinstance(raw, datetime):
        return raw.replace(tzinfo=UTC) if raw.tzinfo is None else raw.astimezone(UTC)
    if isinstance(raw, str):
        parsed = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        return parsed.replace(tzinfo=UTC) if parsed.tzinfo is None else parsed.astimezone(UTC)
    raise ValueError(f"Invalid observed_at value: {raw!r}")
