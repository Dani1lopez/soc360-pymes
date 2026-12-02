"""Unit tests for RFC 6962 / RFC 9162 Merkle tree, inclusion, and consistency proofs (F05 T1)."""

from __future__ import annotations

import hashlib

import pytest

from app.modules.transparency.merkle import (
    EMPTY_TREE_ROOT,
    consistency_proof,
    hash_children,
    hash_leaf,
    inclusion_proof,
    merkle_root,
    verify_consistency,
    verify_inclusion,
)


def _leaves(n: int) -> list[bytes]:
    return [f"leaf-{i}".encode("utf-8") for i in range(n)]


def test_empty_tree_root_matches_sha256_empty() -> None:
    assert EMPTY_TREE_ROOT == hashlib.sha256(b"").digest()
    assert merkle_root([]) == EMPTY_TREE_ROOT


def test_domain_separation_prefixes() -> None:
    d0 = b"abc"
    assert hash_leaf(d0) == hashlib.sha256(b"\x00" + d0).digest()
    left = hash_leaf(b"a")
    right = hash_leaf(b"b")
    assert hash_children(left, right) == hashlib.sha256(b"\x01" + left + right).digest()


@pytest.mark.parametrize("n", [0, 1, 2, 3, 7, 8])
def test_merkle_root_sizes_and_inclusion_proofs(n: int) -> None:
    leaves = _leaves(n)
    root = merkle_root(leaves)
    assert len(root) == 32

    for idx in range(n):
        proof = inclusion_proof(leaves, idx)
        assert verify_inclusion(leaves[idx], idx, n, proof, root) is True

        # Tampered leaf fails
        assert verify_inclusion(b"tampered", idx, n, proof, root) is False

        # Tampered proof element fails (when proof non-empty)
        if proof:
            bad_proof = list(proof)
            bad_proof[0] = bytes([bad_proof[0][0] ^ 0xFF]) + bad_proof[0][1:]
            assert verify_inclusion(leaves[idx], idx, n, bad_proof, root) is False


def test_merkle_root_3_leaves_matches_rfc6962_split() -> None:
    """For 3 leaves, k=2: MTH({d0, d1, d2}) = H(0x01 || MTH({d0, d1}) || MTH({d2}))."""
    l0, l1, l2 = _leaves(3)
    h01 = hash_children(hash_leaf(l0), hash_leaf(l1))
    h2 = hash_leaf(l2)
    expected = hash_children(h01, h2)
    assert merkle_root([l0, l1, l2]) == expected


@pytest.mark.parametrize(
    ("m", "n"),
    [
        (1, 1),
        (1, 2),
        (1, 7),
        (2, 3),
        (3, 7),
        (4, 8),
        (5, 8),
        (7, 8),
    ],
)
def test_consistency_proofs_valid_and_tamper_rejected(m: int, n: int) -> None:
    leaves = _leaves(n)
    first_root = merkle_root(leaves[:m])
    second_root = merkle_root(leaves)

    proof = consistency_proof(leaves, m, n)
    assert verify_consistency(m, n, first_root, second_root, proof) is True

    # Wrong old root fails
    bad_first = bytes([first_root[0] ^ 0xFF]) + first_root[1:]
    assert verify_consistency(m, n, bad_first, second_root, proof) is False

    # Wrong new root fails
    bad_second = bytes([second_root[0] ^ 0xFF]) + second_root[1:]
    assert verify_consistency(m, n, first_root, bad_second, proof) is False

    # Tampered proof fails
    if proof:
        bad_proof = list(proof)
        bad_proof[0] = bytes([bad_proof[0][0] ^ 0xFF]) + bad_proof[0][1:]
        assert verify_consistency(m, n, first_root, second_root, bad_proof) is False
