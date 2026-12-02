"""Pure IBAN validation (ISO 13616 mod-97) and HMAC-SHA256 fingerprinting.

Security note:
    IBANs are NEVER logged by this module. The IBAN keyspace is relatively small,
    so the HMAC secret must remain server-side and rotatable (with key_version
    stored alongside each fingerprint).
"""

from __future__ import annotations

import hashlib
import hmac
import re

# Minimal ISO 13616 country length table (SEPA + major trading partners).
IBAN_COUNTRY_LENGTHS: dict[str, int] = {
    "AD": 24,
    "AT": 20,
    "BE": 16,
    "BG": 22,
    "CH": 21,
    "CY": 28,
    "CZ": 24,
    "DE": 22,
    "DK": 18,
    "EE": 20,
    "ES": 24,
    "FI": 18,
    "FR": 27,
    "GB": 22,
    "GI": 23,
    "GR": 27,
    "HR": 21,
    "HU": 28,
    "IE": 22,
    "IS": 26,
    "IT": 27,
    "LI": 21,
    "LT": 20,
    "LU": 20,
    "LV": 21,
    "MC": 27,
    "MT": 31,
    "NL": 18,
    "NO": 15,
    "PL": 28,
    "PT": 25,
    "RO": 24,
    "SE": 24,
    "SI": 19,
    "SK": 24,
    "SM": 27,
}

_ALNUM_RE = re.compile(r"^[A-Z]{2}[0-9]{2}[A-Z0-9]+$")


class InvalidIBANError(ValueError):
    """Raised when an IBAN fails structural or mod-97 validation."""


def normalize_iban(raw: str) -> str:
    """Strip whitespace and hyphens and convert to uppercase."""
    return re.sub(r"[\s-]+", "", raw).upper()


def _mod97(rearranged: str) -> int:
    """Compute ISO 7064 mod-97-10 iteratively without constructing huge ints."""
    remainder = 0
    for ch in rearranged:
        if ch.isdigit():
            remainder = (remainder * 10 + (ord(ch) - ord("0"))) % 97
        else:
            val = ord(ch) - ord("A") + 10
            remainder = (remainder * 100 + val) % 97
    return remainder


def validate_iban(raw: str) -> str:
    """Validate an IBAN and return its normalized canonical form.

    Raises InvalidIBANError without including the raw IBAN in the error message.
    """
    normalized = normalize_iban(raw)
    if len(normalized) < 5 or not _ALNUM_RE.match(normalized):
        raise InvalidIBANError("Invalid IBAN format")

    country = normalized[:2]
    expected_len = IBAN_COUNTRY_LENGTHS.get(country)
    if expected_len is None:
        raise InvalidIBANError(f"Unsupported IBAN country code: {country}")
    if len(normalized) != expected_len:
        raise InvalidIBANError(
            f"Invalid IBAN length for {country}: expected {expected_len}"
        )

    rearranged = normalized[4:] + normalized[:4]
    if _mod97(rearranged) != 1:
        raise InvalidIBANError("Invalid IBAN check digits (mod-97 failed)")

    return normalized


def extract_last4(raw: str) -> str:
    """Return the last 4 characters of a normalized IBAN."""
    normalized = normalize_iban(raw)
    if len(normalized) < 4:
        raise InvalidIBANError("IBAN too short to extract last 4 characters")
    return normalized[-4:]


def hmac_iban(raw: str, secret: str) -> str:
    """Validate, normalize, and compute HMAC-SHA256 hex digest of an IBAN."""
    if not secret:
        raise ValueError("IBAN HMAC secret must not be empty")
    normalized = validate_iban(raw)
    return hmac.new(
        secret.encode("utf-8"),
        normalized.encode("ascii"),
        hashlib.sha256,
    ).hexdigest()
