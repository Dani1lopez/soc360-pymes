"""RFC 8785 (JCS) canonical JSON subset for signed evidence payloads.

By design (F04), this implementation rejects ``float`` (including ``NaN`` and
``Infinity``) and ``Decimal`` values to guarantee deterministic, cross-language
byte representations without an external JCS dependency.

NOTE FOR FUTURE MAINTAINERS: If a future evidence payload requires real
floating-point numbers, ``canonicalize_json`` MUST be extended with RFC 8785
ECMAScript ``Number.toString()`` IEEE-754 formatting (or replaced by a verified
JCS library) before accepting floats.
"""

from __future__ import annotations

import json
from decimal import Decimal
from typing import Any


class CanonicalizationError(ValueError):
    """Raised when a payload cannot be canonicalized under the JCS subset."""


def _encode_value(value: Any) -> str:
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, (float, Decimal)):
        raise CanonicalizationError(
            "Floating-point and Decimal values are not supported in canonical evidence payloads"
        )
    if isinstance(value, str):
        try:
            # Verify valid UTF-8 (reject lone surrogates)
            value.encode("utf-8")
        except UnicodeEncodeError as exc:
            raise CanonicalizationError("Invalid Unicode string in payload") from exc
        return json.dumps(value, ensure_ascii=False, allow_nan=False)
    if isinstance(value, list):
        return "[" + ",".join(_encode_value(item) for item in value) + "]"
    if isinstance(value, dict):
        for k in value:
            if not isinstance(k, str):
                raise CanonicalizationError(f"Object keys must be strings, got {type(k).__name__}")
        sorted_items = sorted(value.items(), key=lambda kv: kv[0].encode("utf-16-be"))
        return (
            "{"
            + ",".join(f"{_encode_value(k)}:{_encode_value(v)}" for k, v in sorted_items)
            + "}"
        )
    raise CanonicalizationError(f"Unsupported type in evidence payload: {type(value).__name__}")


def canonicalize_json(payload: Any) -> bytes:
    """Return RFC 8785 canonical UTF-8 bytes for ``payload`` (no floats allowed)."""
    return _encode_value(payload).encode("utf-8")
