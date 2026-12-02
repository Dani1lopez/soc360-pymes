"""Standalone offline CLI verifier for SOC360 signed evidence bundles (F04).

Zero server dependencies: relies only on Python stdlib and ``cryptography``.

Usage:
    python scripts/verify_evidence.py path/to/bundle.json
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import json
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

GENESIS_PREV_HASH = "0" * 64


def _canonicalize_value(value: Any) -> str:
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        raise ValueError("Floats are not supported in canonical evidence payloads")
    if isinstance(value, str):
        return json.dumps(value, ensure_ascii=False, allow_nan=False)
    if isinstance(value, list):
        return "[" + ",".join(_canonicalize_value(item) for item in value) + "]"
    if isinstance(value, dict):
        items = sorted(value.items(), key=lambda kv: kv[0].encode("utf-16-be"))
        return "{" + ",".join(f"{_canonicalize_value(k)}:{_canonicalize_value(v)}" for k, v in items) + "}"
    raise ValueError(f"Unsupported type: {type(value).__name__}")


def _parse_iso_utc(raw: str) -> datetime:
    dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    return dt.replace(tzinfo=UTC) if dt.tzinfo is None else dt.astimezone(UTC)


def _format_observed_at(raw: str) -> str:
    return _parse_iso_utc(raw).isoformat().replace("+00:00", "Z")


def verify_bundle(bundle: dict[str, Any]) -> tuple[bool, list[str], list[str]]:
    """Verify hashes, chain continuity, Ed25519 signatures, and key revocation."""
    errors: list[str] = []
    warnings: list[str] = []

    records = bundle.get("records")
    keys_list = bundle.get("keys")
    if not isinstance(records, list) or not isinstance(keys_list, list):
        return False, ["Bundle must contain 'records' and 'keys' lists"], warnings

    keys_by_id: dict[str, dict[str, Any]] = {
        k["key_id"]: k for k in keys_list if isinstance(k, dict) and "key_id" in k
    }

    expected_prev_hash = GENESIS_PREV_HASH
    expected_seq: int | None = None

    for idx, rec in enumerate(records):
        seq = rec.get("seq")
        if expected_seq is None:
            if seq != 1 and idx == 0:
                # Full chain bundles start at seq 1; windowed exports start at first seq
                # unless seq is missing. If a gap exists between records, catch it below.
                pass
            expected_seq = seq
        elif seq != expected_seq:
            errors.append(f"Chain gap at index {idx}: expected seq {expected_seq}, got {seq}")
            break

        if seq == 1 and rec.get("prev_hash") != GENESIS_PREV_HASH:
            errors.append("Record seq=1 has invalid genesis prev_hash")
            break
        if idx > 0 and rec.get("prev_hash") != expected_prev_hash:
            errors.append(
                f"Broken prev_hash at seq={seq}: expected {expected_prev_hash}, got {rec.get('prev_hash')}"
            )
            break

        try:
            canonical_bytes = _canonicalize_value(rec["payload"]).encode("utf-8")
        except Exception as exc:
            errors.append(f"Payload canonicalization failed at seq={seq}: {exc}")
            break

        computed_payload_hash = hashlib.sha256(canonical_bytes).hexdigest()
        if computed_payload_hash != rec.get("payload_hash"):
            errors.append(f"Payload hash mismatch at seq={seq}")
            break

        preimage = (
            f"{seq}|{rec['kind']}|{computed_payload_hash}|"
            f"{rec['prev_hash']}|{_format_observed_at(rec['observed_at'])}"
        )
        computed_record_hash = hashlib.sha256(preimage.encode("utf-8")).hexdigest()
        if computed_record_hash != rec.get("record_hash"):
            errors.append(f"Record hash mismatch at seq={seq}")
            break

        key_id = rec.get("key_id")
        key = keys_by_id.get(key_id) if isinstance(key_id, str) else None
        if key is None:
            errors.append(f"Missing public key {key_id!r} for seq={seq}")
            break

        signed_at = _parse_iso_utc(rec.get("created_at") or rec["observed_at"])
        if key.get("status") == "revoked":
            revoked_raw = key.get("revoked_at")
            if not revoked_raw:
                errors.append(f"Key {key_id} revoked without timestamp at seq={seq}")
                break
            revoked_at = _parse_iso_utc(revoked_raw)
            if revoked_at <= signed_at:
                errors.append(
                    f"Key {key_id} was revoked before signature at seq={seq} ({revoked_at.isoformat()})"
                )
                break
            warnings.append(
                f"Key {key_id} was revoked after signature at seq={seq} ({revoked_at.isoformat()})"
            )

        try:
            pub_raw = base64.b64decode(key["public_key"], validate=True)
            pub = Ed25519PublicKey.from_public_bytes(pub_raw)
            sig = base64.b64decode(rec["signature"], validate=True)
            pub.verify(sig, computed_record_hash.encode("ascii"))
        except (InvalidSignature, ValueError, KeyError) as exc:
            errors.append(f"Invalid Ed25519 signature at seq={seq}: {exc}")
            break

        expected_prev_hash = computed_record_hash
        expected_seq = int(seq) + 1

    return len(errors) == 0, errors, warnings


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify a SOC360 signed evidence bundle.")
    parser.add_argument("bundle", type=Path, help="Path to exported bundle.json")
    args = parser.parse_args()

    try:
        bundle = json.loads(args.bundle.read_text(encoding="utf-8"))
    except Exception as exc:
        print(f"ERROR: failed to read bundle: {exc}", file=sys.stderr)
        return 1

    ok, errors, warnings = verify_bundle(bundle)
    for w in warnings:
        print(f"WARNING: {w}", file=sys.stderr)
    if not ok:
        for e in errors:
            print(f"ERROR: {e}", file=sys.stderr)
        return 1

    print(f"OK: verified {len(bundle.get('records', []))} evidence record(s).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
