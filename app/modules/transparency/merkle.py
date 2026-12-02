"""Pure RFC 6962 / RFC 9162 Merkle tree, inclusion, and consistency proofs (F05).

Uses domain-separation prefixes (0x00 for leaves, 0x01 for internal nodes) to
prevent second-preimage / node-as-leaf attacks.
"""

from __future__ import annotations

import hashlib
from collections.abc import Sequence

EMPTY_TREE_ROOT: bytes = hashlib.sha256(b"").digest()


def hash_leaf(data: bytes) -> bytes:
    """RFC 6962 leaf hash: SHA-256(0x00 || data)."""
    return hashlib.sha256(b"\x00" + data).digest()


def hash_children(left: bytes, right: bytes) -> bytes:
    """RFC 6962 internal node hash: SHA-256(0x01 || left || right)."""
    return hashlib.sha256(b"\x01" + left + right).digest()


def _largest_pow2_lt(n: int) -> int:
    """Return the largest power of 2 strictly less than n (for n >= 2)."""
    return 1 << ((n - 1).bit_length() - 1)


def merkle_root_from_hashes(leaf_hashes: Sequence[bytes]) -> bytes:
    """Compute Merkle Tree Hash (MTH) from pre-hashed 32-byte leaves."""
    n = len(leaf_hashes)
    if n == 0:
        return EMPTY_TREE_ROOT
    if n == 1:
        return leaf_hashes[0]
    k = _largest_pow2_lt(n)
    return hash_children(
        merkle_root_from_hashes(leaf_hashes[:k]),
        merkle_root_from_hashes(leaf_hashes[k:]),
    )


def merkle_root(leaves: Sequence[bytes]) -> bytes:
    """Compute Merkle Tree Hash (MTH) from raw leaf byte strings."""
    return merkle_root_from_hashes([hash_leaf(leaf) for leaf in leaves])


def inclusion_proof_from_hashes(
    leaf_hashes: Sequence[bytes], index: int
) -> list[bytes]:
    """Generate RFC 6962 PATH(index, D[0..n]) from pre-hashed leaves."""
    n = len(leaf_hashes)
    if index < 0 or index >= n:
        raise ValueError(f"Leaf index {index} out of range [0, {n})")
    if n == 1:
        return []
    k = _largest_pow2_lt(n)
    if index < k:
        return inclusion_proof_from_hashes(leaf_hashes[:k], index) + [
            merkle_root_from_hashes(leaf_hashes[k:])
        ]
    return inclusion_proof_from_hashes(leaf_hashes[k:], index - k) + [
        merkle_root_from_hashes(leaf_hashes[:k])
    ]


def inclusion_proof(leaves: Sequence[bytes], index: int) -> list[bytes]:
    """Generate RFC 6962 inclusion proof for raw leaves at ``index``."""
    return inclusion_proof_from_hashes([hash_leaf(leaf) for leaf in leaves], index)


def verify_inclusion(
    leaf: bytes,
    index: int,
    tree_size: int,
    proof: Sequence[bytes],
    expected_root: bytes,
) -> bool:
    """Verify an RFC 6962 / RFC 9162 inclusion proof."""
    return verify_inclusion_from_hash(
        hash_leaf(leaf), index, tree_size, proof, expected_root
    )


def verify_inclusion_from_hash(
    leaf_hash: bytes,
    index: int,
    tree_size: int,
    proof: Sequence[bytes],
    expected_root: bytes,
) -> bool:
    """Verify an inclusion proof given a pre-hashed 32-byte ``leaf_hash``."""
    if tree_size <= 0 or index < 0 or index >= tree_size:
        return False
    if len(leaf_hash) != 32 or len(expected_root) != 32:
        return False

    fn = index
    sn = tree_size - 1
    r = leaf_hash

    for p in proof:
        if len(p) != 32 or sn == 0:
            return False
        if fn % 2 == 1 or fn == sn:
            r = hash_children(p, r)
            while fn != 0 and fn % 2 == 0:
                fn >>= 1
                sn >>= 1
        else:
            r = hash_children(r, p)
        fn >>= 1
        sn >>= 1

    return sn == 0 and r == expected_root


def _subproof(m: int, leaf_hashes: Sequence[bytes], b: bool) -> list[bytes]:
    n = len(leaf_hashes)
    if m == n:
        return [] if b else [merkle_root_from_hashes(leaf_hashes)]
    k = _largest_pow2_lt(n)
    if m <= k:
        return _subproof(m, leaf_hashes[:k], b) + [
            merkle_root_from_hashes(leaf_hashes[k:])
        ]
    return _subproof(m - k, leaf_hashes[k:], False) + [
        merkle_root_from_hashes(leaf_hashes[:k])
    ]


def consistency_proof_from_hashes(
    leaf_hashes: Sequence[bytes], first: int, second: int
) -> list[bytes]:
    """Generate RFC 6962 consistency proof between ``first`` and ``second``."""
    if first <= 0 or second < first or second > len(leaf_hashes):
        raise ValueError(f"Invalid consistency range: first={first}, second={second}")
    if first == second:
        return []
    return _subproof(first, leaf_hashes[:second], True)


def consistency_proof(
    leaves: Sequence[bytes], first: int, second: int
) -> list[bytes]:
    """Generate RFC 6962 consistency proof for raw leaves."""
    return consistency_proof_from_hashes(
        [hash_leaf(leaf) for leaf in leaves], first, second
    )


def verify_consistency(
    first: int,
    second: int,
    first_root: bytes,
    second_root: bytes,
    proof: Sequence[bytes],
) -> bool:
    """Verify an RFC 9162 Section 2.1.4.2 consistency proof."""
    if first <= 0 or second < first:
        return False
    if len(first_root) != 32 or len(second_root) != 32:
        return False
    if first == second:
        return len(proof) == 0 and first_root == second_root
    if not proof:
        return False

    proof_list = list(proof)
    if any(len(p) != 32 for p in proof_list):
        return False

    fn = first - 1
    sn = second - 1
    while fn % 2 == 1:
        fn >>= 1
        sn >>= 1

    if fn == 0:
        fr = first_root
        sr = first_root
        idx = 0
    else:
        fr = proof_list[0]
        sr = proof_list[0]
        idx = 1

    for c in proof_list[idx:]:
        if sn == 0:
            return False
        if fn % 2 == 1 or fn == sn:
            fr = hash_children(c, fr)
            sr = hash_children(c, sr)
            while fn != 0 and fn % 2 == 0:
                fn >>= 1
                sn >>= 1
        else:
            sr = hash_children(sr, c)
        fn >>= 1
        sn >>= 1

    return sn == 0 and fr == first_root and sr == second_root
