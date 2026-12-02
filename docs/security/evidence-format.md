# SOC360 Signed Evidence Format Specification (v1.0)

## 1. Overview
Each `evidence_record` is an immutable, append-only attestation scoped to a tenant,
cryptographically signed with **Ed25519** (RFC 8032) and hash-chained per tenant using **SHA-256**.
Anyone with an exported JSON bundle and the public keys can verify the entire chain offline
using `scripts/verify_evidence.py` without trusting the SOC360 server.

## 2. Canonical JSON Subset (RFC 8785)
`payload` is serialized using a strict subset of **RFC 8785 (JCS)**:
- Object keys are sorted lexicographically by **UTF-16BE code units**.
- No insignificant whitespace (`separators=(",", ":")`).
- Minimal string escaping (`\b`, `\f`, `\n`, `\r`, `\t`, `\"`, `\\`, and C0 `\u0000`–`\u001f`).
- Non-ASCII Unicode is emitted as literal UTF-8.
- **`float`, `NaN`, `Infinity`, and `Decimal` are rejected by design.** Represent decimals
  as integers (e.g., basis points `9750`) or strings (e.g., `"0.9750"`).
  > **Future Maintainer Note:** If a future payload schema requires real floating-point
  > numbers, `app/modules/evidence/canonical.py` and `scripts/verify_evidence.py` MUST be
  > extended with RFC 8785 ECMAScript `Number.toString()` IEEE-754 formatting (or a verified
  > JCS library) before accepting floats.

## 3. Hash & Signature Construction
1. `payload_hash = SHA256_hex(canonical_json(payload))`
2. `preimage = f"{seq}|{kind}|{payload_hash}|{prev_hash}|{observed_at_utc_z}"`
   - `seq = 1` uses `prev_hash = "0" * 64` (genesis).
   - `seq > 1` uses `prev_hash = previous_record.record_hash`.
   - `observed_at_utc_z` is UTC ISO-8601 ending in `Z` (e.g. `2026-12-01T10:00:00Z`).
3. `record_hash = SHA256_hex(preimage.encode("utf-8"))`
4. `signature = base64(Ed25519_sign(private_key, record_hash.encode("ascii")))`

## 4. Key Lifecycle (NIST SP 800-57)
- Private keys live **outside the database** (`EVIDENCE_SIGNING_PRIVATE_KEY` or `EVIDENCE_SIGNING_KEY_FILE`).
- **Rotation (`retired`)**: Generate a new keypair with `scripts/generate_signing_key.py`, deploy the
  new key as active, and call `POST /api/v1/evidence/keys/{old_key_id}/retire`. Historical
  records signed by the retired key remain valid.
- **Compromise Revocation (`revoked`)**: Call `POST /api/v1/evidence/keys/{key_id}/revoke` with
  a reason. Records signed **before** `revoked_at` remain valid with a warning; records signed
  **at or after** `revoked_at` fail verification.
- **Loss of private key**: No new records can be signed with it; all prior records remain
  verifiable using the stored `public_key`.
- **Corrections (`supersedes_id`)**: Never edit or delete a record. Append a new record
  referencing the superseded `id`.

## 5. Verifiable Example Bundle
```json
{
  "spec_version": "1.0",
  "exported_at": "2026-12-01T10:05:00Z",
  "tenant_id": "11111111-1111-1111-1111-111111111111",
  "keys": [
    {
      "key_id": "example-key-1",
      "public_key": "11qYAYKxCrfVS/7TyWQHOg7hcvPapiMlrwIaaPcHURo=",
      "status": "active",
      "activated_at": "2026-12-01T00:00:00Z",
      "retired_at": null,
      "revoked_at": null
    }
  ],
  "records": [
    {
      "seq": 1,
      "kind": "ownership_verified",
      "subject": "pyme.es",
      "observed_at": "2026-12-01T10:00:00Z",
      "schema_version": 1,
      "payload": {
        "asset_id": "11111111-0000-0000-0000-000000000001",
        "domain": "pyme.es",
        "method": "dns_txt",
        "schema_version": 1,
        "verified_at": "2026-12-01T10:00:00Z"
      },
      "payload_hash": "<sha256-of-canonical-payload>",
      "prev_hash": "0000000000000000000000000000000000000000000000000000000000000000",
      "record_hash": "<sha256-of-preimage>",
      "signature": "<base64-ed25519-signature>",
      "key_id": "example-key-1",
      "created_at": "2026-12-01T10:00:01Z"
    }
  ]
}
```
Verify any exported bundle offline:
```bash
python scripts/verify_evidence.py bundle.json
```

## 6. Transparency Log (F05 — RFC 6962 / RFC 9162)
- Each evidence `record_hash` (32 raw bytes) is appended to `transparency_leaves` with a
  domain-separated leaf hash `SHA256(0x00 || bytes.fromhex(record_hash))`.
- Internal Merkle nodes use `SHA256(0x01 || left || right)` to prevent second-preimage attacks.
- Every 10 minutes, `transparency.seal_tree` seals `tree_size` into `transparency_tree_heads`
  and signs `SHA256(f"{tree_size}|{root_hash}|{signed_at_utc_z}")` with Ed25519 (recommended
  dedicated `key_id` or the active evidence signing key).
- Verify inclusion and consistency against the public log:
```bash
python scripts/verify_evidence.py bundle.json --transparency-url https://soc360.example/api/v1/transparency --prev-head prev_head.json
```

## 7. How evidence is produced (F04 wiring)
- Business actions enqueue a reference-only message **after** their transaction commits: ownership
  verification or approval, scan completion, vulnerability status change, email posture checks, KEV
  sync additions, and vulnerability creation with a CVE. The helpers never raise into the action.
- Two Celery tasks on the `maintenance` queue build the evidence: `evidence.collect` rebuilds one
  event from its database row under the tenant's RLS context, and `evidence.kev_sweep` matches CVEs
  against active KEV entries under the superadmin context. Replays are idempotent.
- Fail closed: without a configured signing key the task logs `evidence_signing_key_missing` and
  records nothing; the business action still succeeds.
- Every recorded evidence is then appended to the public transparency log (`transparency_leaves`)
  under the superadmin context, idempotently by `record_hash`; the next `transparency.seal_tree` run
  includes it in a Signed Tree Head. A failed append is logged and retried by any replay of the task.
- `EVIDENCE_ENABLED` (default `true`) gates enqueueing. The test suite sets it to `false`.
