"""Unit tests for collective_defense.lookalike (F09 T2)."""

from __future__ import annotations

import pytest

from app.modules.collective_defense.lookalike import (
    MAX_PERMUTATIONS,
    LookalikeCandidate,
    generate_lookalikes,
)


@pytest.mark.unit
def test_expected_techniques_for_acme_es() -> None:
    candidates = generate_lookalikes("acme.es")
    assert candidates
    assert all(isinstance(c, LookalikeCandidate) for c in candidates)

    techniques = {c.technique for c in candidates}
    expected = {
        "omission",
        "transposition",
        "insertion",
        "homoglyph",
        "bitsquatting",
        "tld_swap",
    }
    assert expected.issubset(techniques)

    domains = {c.domain for c in candidates}
    # Omission: acm.es, ame.es, ace.es, cme.es
    assert "acm.es" in domains
    # Transposition: came.es, amce.es, acem.es
    assert "amce.es" in domains
    # TLD swap: acme.com, acme.net
    assert "acme.com" in domains


@pytest.mark.unit
def test_homoglyphs_encoded_as_punycode() -> None:
    candidates = generate_lookalikes("acme.es")
    homoglyphs = [c for c in candidates if c.technique == "homoglyph"]
    assert homoglyphs
    assert any(c.domain.startswith("xn--") for c in homoglyphs)
    # Every candidate domain must be valid ASCII (punycode-encoded if IDN)
    assert all(c.domain.isascii() for c in candidates)


@pytest.mark.unit
def test_no_duplicates_and_original_excluded() -> None:
    candidates = generate_lookalikes("ACME.ES.")
    domains = [c.domain for c in candidates]
    assert "acme.es" not in domains
    assert len(domains) == len(set(domains))


@pytest.mark.unit
def test_respects_max_limit_of_300() -> None:
    candidates = generate_lookalikes("very-long-company-name-example.es")
    assert len(candidates) <= MAX_PERMUTATIONS
    assert MAX_PERMUTATIONS == 300
