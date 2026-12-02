"""Unit tests for pinned-key and STH signature verification in verify_evidence.py (#67, #71)."""

from __future__ import annotations

import base64
import hashlib
import json

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

from scripts.verify_evidence import (
    GENESIS_PREV_HASH,
    verify_bundle,
    verify_sth_signature,
)

pytestmark = pytest.mark.unit


def _make_keypair() -> tuple[Ed25519PrivateKey, str]:
    priv = Ed25519PrivateKey.generate()
    pub_b64 = base64.b64encode(
        priv.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)
    ).decode("ascii")
    return priv, pub_b64


def _make_signed_bundle(
    priv: Ed25519PrivateKey,
    pub_b64: str,
    *,
    key_id: str = "k1",
    observed_at: str = "2026-12-02T12:00:00Z",
    created_at: str = "2026-12-02T12:00:00Z",
    key_status: str = "active",
    revoked_at: str | None = None,
) -> dict:
    payload = {"domain": "acme.es", "overall": "protected"}
    payload_bytes = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
    payload_hash = hashlib.sha256(payload_bytes).hexdigest()
    preimage = f"1|email_posture_checked|{payload_hash}|{GENESIS_PREV_HASH}|{observed_at}"
    record_hash = hashlib.sha256(preimage.encode("utf-8")).hexdigest()
    sig = base64.b64encode(priv.sign(record_hash.encode("ascii"))).decode("ascii")
    key_entry: dict = {"key_id": key_id, "public_key": pub_b64, "status": key_status}
    if revoked_at is not None:
        key_entry["revoked_at"] = revoked_at
    return {
        "keys": [key_entry],
        "records": [
            {
                "seq": 1,
                "kind": "email_posture_checked",
                "payload": payload,
                "payload_hash": payload_hash,
                "prev_hash": GENESIS_PREV_HASH,
                "observed_at": observed_at,
                "created_at": created_at,
                "record_hash": record_hash,
                "key_id": key_id,
                "signature": sig,
            }
        ],
    }


def test_forged_bundle_with_attacker_key_rejected_when_pinned_keys_supplied() -> None:
    attacker_priv, attacker_pub = _make_keypair()
    _real_priv, real_pub = _make_keypair()

    forged = _make_signed_bundle(attacker_priv, attacker_pub, key_id="k1")
    pinned = [{"key_id": "k1", "public_key": real_pub, "status": "active"}]

    ok, errors, _warnings = verify_bundle(forged, trusted_keys=pinned)
    assert not ok
    assert any("Invalid Ed25519 signature" in e for e in errors)


def test_backdated_unsigned_created_at_cannot_bypass_key_revocation() -> None:
    priv, pub = _make_keypair()
    # Key revoked at 11:00Z, observed_at is 12:00Z, attacker backdates unsigned created_at to 10:00Z.
    bundle = _make_signed_bundle(
        priv,
        pub,
        observed_at="2026-12-02T12:00:00Z",
        created_at="2026-12-02T10:00:00Z",
        key_status="revoked",
        revoked_at="2026-12-02T11:00:00Z",
    )
    ok, errors, _warnings = verify_bundle(bundle, trusted_keys=bundle["keys"])
    assert not ok
    assert any("revoked before signature" in e for e in errors)


def test_sth_signature_verification_accepts_valid_and_rejects_forged() -> None:
    priv, pub = _make_keypair()
    keys_by_id = {"k1": {"key_id": "k1", "public_key": pub}}
    root_hash = "a" * 64
    signed_at = "2026-12-02T12:00:00Z"
    preimage = f"3|{root_hash}|{signed_at}"
    digest = hashlib.sha256(preimage.encode("utf-8")).hexdigest()
    sig = base64.b64encode(priv.sign(digest.encode("ascii"))).decode("ascii")

    head = {
        "tree_size": 3,
        "root_hash": root_hash,
        "signed_at": signed_at,
        "key_id": "k1",
        "signature": sig,
    }
    ok, err = verify_sth_signature(head, keys_by_id)
    assert ok and err is None

    forged_head = {**head, "root_hash": "b" * 64}
    ok2, err2 = verify_sth_signature(forged_head, keys_by_id)
    assert not ok2 and err2 is not None
