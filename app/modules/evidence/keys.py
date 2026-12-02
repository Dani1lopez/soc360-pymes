"""Ed25519 signing key management for evidence records (F04)."""

from __future__ import annotations

import base64
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Literal

from cryptography.hazmat.primitives.asymmetric.ed25519 import (
    Ed25519PrivateKey,
    Ed25519PublicKey,
)
from cryptography.hazmat.primitives.serialization import (
    Encoding,
    NoEncryption,
    PrivateFormat,
    PublicFormat,
)

KeyStatus = Literal["active", "retired", "revoked"]


class KeyConfigurationError(RuntimeError):
    """Raised when signing key configuration is missing or invalid."""


@dataclass(frozen=True)
class GeneratedKeypair:
    """Newly generated Ed25519 keypair in base64 raw 32-byte format."""

    private_key_b64: str = field(repr=False)
    public_key_b64: str


@dataclass(frozen=True)
class KeyRecord:
    """Public metadata for a signing key used to verify evidence."""

    key_id: str
    public_key_b64: str
    status: KeyStatus
    activated_at: datetime
    retired_at: datetime | None = None
    revoked_at: datetime | None = None
    revocation_reason: str | None = None


class SigningKeyProvider:
    """Holds the active Ed25519 private key in memory without ever exposing it."""

    def __init__(self, key_id: str, private_key: Ed25519PrivateKey) -> None:
        if not key_id or not key_id.strip():
            raise KeyConfigurationError("Signing key_id must not be empty")
        self._key_id = key_id.strip()
        self._private_key = private_key
        pub_raw = private_key.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)
        self._public_key_b64 = base64.b64encode(pub_raw).decode("ascii")

    @property
    def key_id(self) -> str:
        return self._key_id

    @property
    def public_key_b64(self) -> str:
        return self._public_key_b64

    def sign(self, message: bytes) -> bytes:
        """Sign ``message`` with Ed25519 and return raw 64-byte signature."""
        return self._private_key.sign(message)

    def __repr__(self) -> str:
        return f"SigningKeyProvider(key_id={self._key_id!r}, public_key_b64={self._public_key_b64!r})"

    __str__ = __repr__

    @classmethod
    def from_base64(cls, *, key_id: str, private_key_b64: str) -> SigningKeyProvider:
        if not private_key_b64 or not private_key_b64.strip():
            raise KeyConfigurationError("Signing private key material is empty")
        try:
            raw = base64.b64decode(private_key_b64.strip(), validate=True)
        except Exception as exc:
            raise KeyConfigurationError("Invalid base64 encoding for signing private key") from exc
        if len(raw) != 32:
            raise KeyConfigurationError("Ed25519 private key must be exactly 32 raw bytes")
        try:
            priv = Ed25519PrivateKey.from_private_bytes(raw)
        except Exception as exc:
            raise KeyConfigurationError("Failed to load Ed25519 private key") from exc
        return cls(key_id=key_id, private_key=priv)

    @classmethod
    def from_config(
        cls,
        *,
        key_id: str | None,
        private_key_b64: str | None,
        key_file: str | None,
    ) -> SigningKeyProvider:
        """Load the active signing key from config (base64 env or mounted file).

        Fails closed with ``KeyConfigurationError`` if no key is configured.
        """
        if not key_id or not key_id.strip():
            raise KeyConfigurationError("EVIDENCE_SIGNING_KEY_ID is required")

        material = (private_key_b64 or "").strip()
        if not material and key_file:
            path = Path(key_file)
            if not path.is_file():
                raise KeyConfigurationError(
                    f"EVIDENCE_SIGNING_KEY_FILE does not exist: {key_file}"
                )
            material = path.read_text(encoding="utf-8").strip()

        if not material:
            raise KeyConfigurationError(
                "Neither EVIDENCE_SIGNING_PRIVATE_KEY nor EVIDENCE_SIGNING_KEY_FILE is configured"
            )
        return cls.from_base64(key_id=key_id, private_key_b64=material)


def generate_keypair() -> GeneratedKeypair:
    """Generate a fresh CSPRNG Ed25519 keypair."""
    priv = Ed25519PrivateKey.generate()
    priv_raw = priv.private_bytes(Encoding.Raw, PrivateFormat.Raw, NoEncryption())
    pub_raw = priv.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)
    return GeneratedKeypair(
        private_key_b64=base64.b64encode(priv_raw).decode("ascii"),
        public_key_b64=base64.b64encode(pub_raw).decode("ascii"),
    )


def load_public_key_from_b64(public_key_b64: str) -> Ed25519PublicKey:
    """Decode a base64 raw 32-byte Ed25519 public key."""
    raw = base64.b64decode(public_key_b64.strip(), validate=True)
    if len(raw) != 32:
        raise ValueError("Ed25519 public key must be 32 bytes")
    return Ed25519PublicKey.from_public_bytes(raw)
