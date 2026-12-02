"""Unit tests for F12 global controls catalog (T1)."""

from __future__ import annotations

import pytest

from app.modules.controls.catalog_data import CATALOG_CONTROLS
from app.modules.evidence.models import EVIDENCE_KINDS

pytestmark = pytest.mark.unit


def test_catalog_has_at_least_30_controls_with_unique_ids():
    assert len(CATALOG_CONTROLS) >= 30
    ids = [c["id"] for c in CATALOG_CONTROLS]
    assert len(ids) == len(set(ids))


def test_every_control_has_mapping_and_evidence_or_declarable():
    for ctrl in CATALOG_CONTROLS:
        mappings = ctrl["mappings"]
        total_mappings = (
            len(mappings.get("nis2", []))
            + len(mappings.get("ens", []))
            + len(mappings.get("iso27001", []))
        )
        assert total_mappings >= 1, f"{ctrl['id']} has no framework mappings"
        assert ctrl["evidence_kinds"] or ctrl["declarable"], (
            f"{ctrl['id']} must have evidence_kinds or declarable=True"
        )
        for kind in ctrl["evidence_kinds"]:
            assert kind in EVIDENCE_KINDS, f"Unknown evidence kind {kind!r} in {ctrl['id']}"
