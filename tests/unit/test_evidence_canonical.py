"""Unit tests for RFC 8785 (JCS) canonical JSON subset (F04 T1)."""

from __future__ import annotations

import math
from decimal import Decimal

import pytest

from app.modules.evidence.canonical import CanonicalizationError, canonicalize_json


def test_canonicalize_sorts_object_keys_deterministically() -> None:
    obj_a = {"z": 1, "a": 2, "m": {"d": 4, "b": 3}}
    obj_b = {"m": {"b": 3, "d": 4}, "a": 2, "z": 1}

    bytes_a = canonicalize_json(obj_a)
    bytes_b = canonicalize_json(obj_b)

    assert bytes_a == bytes_b
    assert bytes_a == b'{"a":2,"m":{"b":3,"d":4},"z":1}'


def test_canonicalize_preserves_unicode_literals_and_escapes_controls() -> None:
    payload = {
        "greeting": "Café ☕ €",
        "controls": 'line1\nline2\t"quoted"\\slash',
    }
    raw = canonicalize_json(payload)
    assert raw == (
        '{"controls":"line1\\nline2\\t\\"quoted\\"\\\\slash","greeting":"Café ☕ €"}'
    ).encode("utf-8")


def test_canonicalize_sorts_keys_by_utf16_code_units() -> None:
    """RFC 8785 sorts keys by UTF-16 code units, not Unicode code points.

    U+E000 (BMP, 0xE000) < U+10000 (supplementary, surrogate pair 0xD800 0xDC00
    in UTF-16: 0xD800 < 0xE000!).
    """
    payload = {"\ue000": 1, "\U00010000": 2}
    raw = canonicalize_json(payload)
    assert raw == '{"\U00010000":2,"\ue000":1}'.encode("utf-8")


@pytest.mark.parametrize(
    "bad_value",
    [
        1.5,
        0.0,
        math.nan,
        math.inf,
        -math.inf,
        Decimal("1.25"),
        {"nested": {"score": 0.95}},
        [1, 2, 3.14],
    ],
)
def test_canonicalize_rejects_floats_nan_infinity_and_decimal(bad_value: object) -> None:
    with pytest.raises(CanonicalizationError):
        canonicalize_json({"value": bad_value})


def test_canonicalize_rfc8785_applicable_vectors() -> None:
    """Applicable RFC 8785 vectors (no floats)."""
    vector = {
        "numbers": [333333333, 1, 0, -42],
        "string": "\u20ac$\u000f\u000aA'\u0042\u0022\u005c/",
        "literals": [None, True, False],
    }
    raw = canonicalize_json(vector)
    assert raw == (
        '{"literals":[null,true,false],'
        '"numbers":[333333333,1,0,-42],'
        '"string":"€$\\u000f\\nA\'B\\"\\\\/"}'
    ).encode("utf-8")
