"""Hashing, signing, and signature verification for evidence records (F04)."""

from __future__ import annotations

import base64
import hashlib
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from cryptography.exceptions import InvalidSignature

from app.modules.evidence.canonical import canonicalize_json
from app.modules.evidence.keys import (
    KeyRecord,
    SigningKeyProvider,
    load_public_key_from_b64,
)

GENESIS_PREV_HASH = "0" * 64


@dataclass(frozen=True)
class VerificationResult:
    """Outcome of verifying a single evidence record's signature."""

    valid: bool
    warning: str | None = None
    error: str | None = None


def format_observed_at(observed_at: datetime) -> str:
    """Format ``observed_at`` as canonical UTC ISO-8601 with ``Z`` suffix."""
    if observed_at.tzinfo is None:
        observed_at = observed_at.replace(tzinfo=UTC)
    return observed_at.astimezone(UTC).isoformat().replace("+00:00", "Z")


def compute_payload_hash(payload: Any) -> str:
    """Compute SHA-256 hex digest of the RFC 8785 canonical JSON payload."""
    canonical_bytes = canonicalize_json(payload)
    return hashlib.sha256(canonical_bytes).hexdigest()


def compute_record_hash(
    *,
    seq: int,
    kind: str,
    payload_hash: str,
    prev_hash: str,
    observed_at: datetime,
) -> str:
    """Compute SHA-256 hex digest of ``seq|kind|payload_hash|prev_hash|observed_at``."""
    preimage = f"{seq}|{kind}|{payload_hash}|{prev_hash}|{format_observed_at(observed_at)}"
    return hashlib.sha256(preimage.encode("utf-8")).hexdigest()


def sign_record_hash(provider: SigningKeyProvider, record_hash: str) -> str:
    """Sign ``record_hash`` (ASCII hex) with Ed25519 and return base64 signature."""
    sig_bytes = provider.sign(record_hash.encode("ascii"))
    return base64.b64encode(sig_bytes).decode("ascii")


def verify_record_signature(
    *,
    record_hash: str,
    signature_b64: str,
    key: KeyRecord,
    signed_at: datetime,
) -> VerificationResult:
    """Verify Ed25519 signature and key revocation status at ``signed_at``."""
    signed_utc = signed_at.replace(tzinfo=UTC) if signed_at.tzinfo is None else signed_at.astimezone(UTC)

    warning: str | None = None
    if key.status == "revoked":
        if key.revoked_at is None:
            return VerificationResult(valid=False, error="Signing key is revoked without timestamp")
        revoked_utc = (
            key.revoked_at.replace(tzinfo=UTC)
            if key.revoked_at.tzinfo is None
            else key.revoked_at.astimezone(UTC)
        )
        if revoked_utc <= signed_utc:
            return VerificationResult(
                valid=False,
                error=f"Signing key {key.key_id} was revoked before signature ({revoked_utc.isoformat()})",
            )
        warning = f"Signing key {key.key_id} was revoked after signature ({revoked_utc.isoformat()})"

    try:
        pub = load_public_key_from_b64(key.public_key_b64)
        sig_bytes = base64.b64decode(signature_b64.strip(), validate=True)
        pub.verify(sig_bytes, record_hash.encode("ascii"))
    except (InvalidSignature, ValueError):
        return VerificationResult(valid=False, error="Invalid Ed25519 signature")

    return VerificationResult(valid=True, warning=warning)
