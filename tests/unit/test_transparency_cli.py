"""Unit tests for verify_evidence.py transparency inclusion & consistency checks (F05 T5)."""

from __future__ import annotations

import hashlib

from app.modules.transparency.merkle import (
    consistency_proof,
    inclusion_proof,
    merkle_root,
)
from scripts.verify_evidence import verify_consistency_proof, verify_inclusion_proof


def test_cli_verify_inclusion_and_consistency_detects_inconsistent_head() -> None:
    record_hashes = [hashlib.sha256(f"r-{i}".encode()).hexdigest() for i in range(4)]
    raw_leaves = [bytes.fromhex(h) for h in record_hashes]

    root_2 = merkle_root(raw_leaves[:2]).hex()
    root_4 = merkle_root(raw_leaves).hex()

    inc_proof = [p.hex() for p in inclusion_proof(raw_leaves, 1)]
    assert verify_inclusion_proof(
        record_hash_hex=record_hashes[1],
        leaf_index=1,
        tree_size=4,
        proof_hex=inc_proof,
        root_hash_hex=root_4,
    )

    cons_proof = [p.hex() for p in consistency_proof(raw_leaves, 2, 4)]
    assert verify_consistency_proof(
        first=2,
        second=4,
        first_root_hex=root_2,
        second_root_hex=root_4,
        proof_hex=cons_proof,
    )

    # Inconsistent server head (altered root_2) MUST fail
    bad_root_2 = "f" * 64
    assert (
        verify_consistency_proof(
            first=2,
            second=4,
            first_root_hex=bad_root_2,
            second_root_hex=root_4,
            proof_hex=cons_proof,
        )
        is False
    )
