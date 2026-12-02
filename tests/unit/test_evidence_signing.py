"""Unit tests for Ed25519 signing, key loading, and revocation rules (F04 T3)."""

from __future__ import annotations

import base64
from datetime import UTC, datetime, timedelta

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import (
    Encoding,
    NoEncryption,
    PrivateFormat,
    PublicFormat,
)

from app.modules.evidence.keys import (
    KeyConfigurationError,
    KeyRecord,
    SigningKeyProvider,
    generate_keypair,
)
from app.modules.evidence.signing import (
    VerificationResult,
    compute_payload_hash,
    compute_record_hash,
    sign_record_hash,
    verify_record_signature,
)


def _make_key_b64() -> tuple[str, str]:
    priv = Ed25519PrivateKey.generate()
    priv_raw = priv.private_bytes(Encoding.Raw, PrivateFormat.Raw, NoEncryption())
    pub_raw = priv.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)
    return (
        base64.b64encode(priv_raw).decode("ascii"),
        base64.b64encode(pub_raw).decode("ascii"),
    )


def test_sign_and_verify_roundtrip() -> None:
    priv_b64, pub_b64 = _make_key_b64()
    provider = SigningKeyProvider.from_base64(key_id="k1", private_key_b64=priv_b64)
    assert provider.public_key_b64 == pub_b64

    payload_hash = compute_payload_hash({"asset": "example.com"})
    record_hash = compute_record_hash(
        seq=1,
        kind="ownership_verified",
        payload_hash=payload_hash,
        prev_hash="0" * 64,
        observed_at=datetime(2026, 12, 1, 10, 0, tzinfo=UTC),
    )
    signature = sign_record_hash(provider, record_hash)

    key_record = KeyRecord(
        key_id="k1",
        public_key_b64=pub_b64,
        status="active",
        activated_at=datetime(2026, 11, 1, 0, 0, tzinfo=UTC),
        retired_at=None,
        revoked_at=None,
    )
    res: VerificationResult = verify_record_signature(
        record_hash=record_hash,
        signature_b64=signature,
        key=key_record,
        signed_at=datetime(2026, 12, 1, 10, 0, tzinfo=UTC),
    )
    assert res.valid is True
    assert res.warning is None


def test_tampered_signature_or_hash_fails() -> None:
    priv_b64, pub_b64 = _make_key_b64()
    provider = SigningKeyProvider.from_base64(key_id="k1", private_key_b64=priv_b64)
    record_hash = "a" * 64
    signature = sign_record_hash(provider, record_hash)

    key_record = KeyRecord(
        key_id="k1",
        public_key_b64=pub_b64,
        status="active",
        activated_at=datetime(2026, 11, 1, 0, 0, tzinfo=UTC),
    )

    # Tampered signature
    raw_sig = bytearray(base64.b64decode(signature))
    raw_sig[0] ^= 0xFF
    bad_sig = base64.b64encode(bytes(raw_sig)).decode("ascii")
    res_sig = verify_record_signature(
        record_hash=record_hash,
        signature_b64=bad_sig,
        key=key_record,
        signed_at=datetime(2026, 12, 1, 10, 0, tzinfo=UTC),
    )
    assert res_sig.valid is False

    # Tampered record_hash
    res_hash = verify_record_signature(
        record_hash="b" * 64,
        signature_b64=signature,
        key=key_record,
        signed_at=datetime(2026, 12, 1, 10, 0, tzinfo=UTC),
    )
    assert res_hash.valid is False


def test_revoked_before_signature_is_invalid() -> None:
    priv_b64, pub_b64 = _make_key_b64()
    provider = SigningKeyProvider.from_base64(key_id="k1", private_key_b64=priv_b64)
    record_hash = "c" * 64
    signature = sign_record_hash(provider, record_hash)

    signed_at = datetime(2026, 12, 1, 12, 0, tzinfo=UTC)
    revoked_at = signed_at - timedelta(minutes=5)
    key_record = KeyRecord(
        key_id="k1",
        public_key_b64=pub_b64,
        status="revoked",
        activated_at=datetime(2026, 11, 1, 0, 0, tzinfo=UTC),
        revoked_at=revoked_at,
    )

    res = verify_record_signature(
        record_hash=record_hash,
        signature_b64=signature,
        key=key_record,
        signed_at=signed_at,
    )
    assert res.valid is False
    assert "revoked" in (res.error or "").lower()


def test_revoked_after_signature_is_valid_with_warning() -> None:
    priv_b64, pub_b64 = _make_key_b64()
    provider = SigningKeyProvider.from_base64(key_id="k1", private_key_b64=priv_b64)
    record_hash = "d" * 64
    signature = sign_record_hash(provider, record_hash)

    signed_at = datetime(2026, 12, 1, 12, 0, tzinfo=UTC)
    revoked_at = signed_at + timedelta(hours=1)
    key_record = KeyRecord(
        key_id="k1",
        public_key_b64=pub_b64,
        status="revoked",
        activated_at=datetime(2026, 11, 1, 0, 0, tzinfo=UTC),
        revoked_at=revoked_at,
    )

    res = verify_record_signature(
        record_hash=record_hash,
        signature_b64=signature,
        key=key_record,
        signed_at=signed_at,
    )
    assert res.valid is True
    assert res.warning is not None
    assert "revoked" in res.warning.lower()


def test_missing_key_configuration_fails_closed_on_startup() -> None:
    with pytest.raises(KeyConfigurationError):
        SigningKeyProvider.from_config(key_id="", private_key_b64="", key_file=None)

    with pytest.raises(KeyConfigurationError):
        SigningKeyProvider.from_config(key_id="k1", private_key_b64=None, key_file=None)


def test_private_key_never_leaks_in_repr_or_errors() -> None:
    priv_b64, _ = _make_key_b64()
    provider = SigningKeyProvider.from_base64(key_id="k1", private_key_b64=priv_b64)
    assert priv_b64 not in repr(provider)
    assert priv_b64 not in str(provider)

    # Force an error with invalid base64 containing a marker
    secret_marker = "SUPER_SECRET_PRIVATE_KEY_MARKER_12345"
    with pytest.raises(KeyConfigurationError) as exc_info:
        SigningKeyProvider.from_base64(key_id="k1", private_key_b64=secret_marker)
    assert secret_marker not in str(exc_info.value)


def test_generate_keypair_returns_valid_32_byte_keys() -> None:
    pair = generate_keypair()
    assert len(base64.b64decode(pair.private_key_b64)) == 32
    assert len(base64.b64decode(pair.public_key_b64)) == 32
