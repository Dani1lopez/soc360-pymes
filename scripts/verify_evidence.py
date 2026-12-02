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
import urllib.error
import urllib.request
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


def verify_bundle(
    bundle: dict[str, Any],
    *,
    trusted_keys: list[dict[str, Any]] | None = None,
) -> tuple[bool, list[str], list[str]]:
    """Verify hashes, chain continuity, Ed25519 signatures, and key revocation.

    When ``trusted_keys`` is provided, only those pinned keys are trusted and
    keys embedded inside the bundle are ignored.
    """
    errors: list[str] = []
    warnings: list[str] = []

    records = bundle.get("records")
    keys_list = trusted_keys if trusted_keys is not None else bundle.get("keys")
    if not isinstance(records, list) or not isinstance(keys_list, list):
        return False, ["Bundle must contain 'records' and 'keys' lists"], warnings
    if trusted_keys is None:
        warnings.append(
            "No pinned trusted keys provided; verifying against keys embedded in bundle"
        )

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

        signed_at = _parse_iso_utc(rec["observed_at"])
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


def _hash_leaf(data: bytes) -> bytes:
    return hashlib.sha256(b"\x00" + data).digest()


def _hash_children(left: bytes, right: bytes) -> bytes:
    return hashlib.sha256(b"\x01" + left + right).digest()


def verify_inclusion_proof(
    *,
    record_hash_hex: str,
    leaf_index: int,
    tree_size: int,
    proof_hex: list[str],
    root_hash_hex: str,
) -> bool:
    """Verify RFC 6962 / 9162 Merkle inclusion proof for ``record_hash_hex``."""
    if tree_size <= 0 or leaf_index < 0 or leaf_index >= tree_size:
        return False
    r = _hash_leaf(bytes.fromhex(record_hash_hex))
    expected_root = bytes.fromhex(root_hash_hex)
    fn = leaf_index
    sn = tree_size - 1
    for p_hex in proof_hex:
        p = bytes.fromhex(p_hex)
        if len(p) != 32 or sn == 0:
            return False
        if fn % 2 == 1 or fn == sn:
            r = _hash_children(p, r)
            while fn != 0 and fn % 2 == 0:
                fn >>= 1
                sn >>= 1
        else:
            r = _hash_children(r, p)
        fn >>= 1
        sn >>= 1
    return sn == 0 and r == expected_root


def verify_consistency_proof(
    *,
    first: int,
    second: int,
    first_root_hex: str,
    second_root_hex: str,
    proof_hex: list[str],
) -> bool:
    """Verify RFC 9162 consistency proof between two tree sizes."""
    if first <= 0 or second < first:
        return False
    first_root = bytes.fromhex(first_root_hex)
    second_root = bytes.fromhex(second_root_hex)
    if first == second:
        return len(proof_hex) == 0 and first_root == second_root
    if not proof_hex:
        return False
    proof = [bytes.fromhex(h) for h in proof_hex]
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
        fr = proof[0]
        sr = proof[0]
        idx = 1
    for c in proof[idx:]:
        if sn == 0:
            return False
        if fn % 2 == 1 or fn == sn:
            fr = _hash_children(c, fr)
            sr = _hash_children(c, sr)
            while fn != 0 and fn % 2 == 0:
                fn >>= 1
                sn >>= 1
        else:
            sr = _hash_children(sr, c)
        fn >>= 1
        sn >>= 1
    return sn == 0 and fr == first_root and sr == second_root


def verify_sth_signature(
    head: dict[str, Any],
    keys_by_id: dict[str, dict[str, Any]],
) -> tuple[bool, str | None]:
    """Verify the Ed25519 signature of a Signed Tree Head against known keys."""
    key_id = head.get("key_id")
    key = keys_by_id.get(key_id) if isinstance(key_id, str) else None
    if key is None:
        return False, f"Untrusted or missing STH signing key {key_id!r}"
    try:
        tree_size = int(head["tree_size"])
        root_hash = str(head["root_hash"])
        signed_at = _format_observed_at(str(head["signed_at"]))
        preimage = f"{tree_size}|{root_hash}|{signed_at}"
        digest = hashlib.sha256(preimage.encode("utf-8")).hexdigest()
        pub_raw = base64.b64decode(key["public_key"], validate=True)
        pub = Ed25519PublicKey.from_public_bytes(pub_raw)
        sig = base64.b64decode(str(head["signature"]), validate=True)
        pub.verify(sig, digest.encode("ascii"))
    except (InvalidSignature, ValueError, KeyError) as exc:
        return False, f"Invalid STH Ed25519 signature: {exc}"
    return True, None


def _fetch_json(url: str) -> dict[str, Any]:
    with urllib.request.urlopen(url, timeout=10) as resp:  # noqa: S310
        return json.loads(resp.read().decode("utf-8"))


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify a SOC360 signed evidence bundle.")
    parser.add_argument("bundle", type=Path, help="Path to exported bundle.json")
    parser.add_argument(
        "--trusted-keys",
        type=Path,
        default=None,
        help="Path to JSON file with pinned SOC360 public keys (overrides bundle keys).",
    )
    parser.add_argument(
        "--transparency-url",
        default=None,
        help="Optional base URL (e.g. https://soc360.example/api/v1/transparency) to verify Merkle inclusion.",
    )
    parser.add_argument(
        "--prev-head",
        type=Path,
        default=None,
        help="Optional JSON file with a previously seen Signed Tree Head to verify consistency.",
    )
    args = parser.parse_args()

    try:
        bundle = json.loads(args.bundle.read_text(encoding="utf-8"))
    except Exception as exc:
        print(f"ERROR: failed to read bundle: {exc}", file=sys.stderr)
        return 1

    trusted_keys: list[dict[str, Any]] | None = None
    if args.trusted_keys:
        try:
            loaded = json.loads(args.trusted_keys.read_text(encoding="utf-8"))
            if isinstance(loaded, dict) and isinstance(loaded.get("keys"), list):
                trusted_keys = loaded["keys"]
            elif isinstance(loaded, list):
                trusted_keys = loaded
            else:
                print("ERROR: --trusted-keys must be a JSON list or {'keys': [...]}", file=sys.stderr)
                return 1
        except Exception as exc:
            print(f"ERROR: failed to read --trusted-keys: {exc}", file=sys.stderr)
            return 1

    ok, errors, warnings = verify_bundle(bundle, trusted_keys=trusted_keys)
    for w in warnings:
        print(f"WARNING: {w}", file=sys.stderr)
    if not ok:
        for e in errors:
            print(f"ERROR: {e}", file=sys.stderr)
        return 1

    if args.transparency_url:
        base = args.transparency_url.rstrip("/")
        try:
            head = _fetch_json(f"{base}/head")
            sth_keys_list = trusted_keys if trusted_keys is not None else bundle.get("keys", [])
            sth_keys_by_id = {
                k["key_id"]: k
                for k in sth_keys_list
                if isinstance(k, dict) and "key_id" in k
            }
            sth_ok, sth_err = verify_sth_signature(head, sth_keys_by_id)
            if not sth_ok:
                print(f"ERROR: {sth_err}", file=sys.stderr)
                return 1
            tree_size = int(head["tree_size"])
            root_hash = str(head["root_hash"])

            if args.prev_head and args.prev_head.is_file():
                prev = json.loads(args.prev_head.read_text(encoding="utf-8"))
                prev_size = int(prev["tree_size"])
                prev_root = str(prev["root_hash"])
                cons = _fetch_json(
                    f"{base}/proof/consistency?first={prev_size}&second={tree_size}"
                )
                if not verify_consistency_proof(
                    first=prev_size,
                    second=tree_size,
                    first_root_hex=prev_root,
                    second_root_hex=root_hash,
                    proof_hex=cons["hashes"],
                ):
                    print(
                        "ERROR: transparency log head is INCONSISTENT with previously seen head!",
                        file=sys.stderr,
                    )
                    return 1

            for rec in bundle.get("records", []):
                rhash = rec["record_hash"]
                try:
                    inc = _fetch_json(
                        f"{base}/proof/inclusion?record_hash={rhash}&tree_size={tree_size}"
                    )
                except urllib.error.HTTPError as http_exc:
                    if http_exc.code == 404:
                        print(
                            f"WARNING: record seq={rec['seq']} pending sealing (<10 min).",
                            file=sys.stderr,
                        )
                        continue
                    raise
                if not verify_inclusion_proof(
                    record_hash_hex=rhash,
                    leaf_index=int(inc["leaf_index"]),
                    tree_size=tree_size,
                    proof_hex=inc["hashes"],
                    root_hash_hex=root_hash,
                ):
                    print(
                        f"ERROR: invalid Merkle inclusion proof for seq={rec['seq']}",
                        file=sys.stderr,
                    )
                    return 1
        except Exception as exc:
            print(f"ERROR: transparency verification failed: {exc}", file=sys.stderr)
            return 1

    print(f"OK: verified {len(bundle.get('records', []))} evidence record(s).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
