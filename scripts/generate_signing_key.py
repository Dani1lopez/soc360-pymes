"""Generate an Ed25519 signing keypair for evidence records (F04).

Usage:
    uv run python scripts/generate_signing_key.py [--key-id key-2026-12]
"""

from __future__ import annotations

import argparse
from datetime import UTC, datetime

from app.modules.evidence.keys import generate_keypair


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate an Ed25519 evidence signing keypair.")
    parser.add_argument(
        "--key-id",
        default=f"key-{datetime.now(UTC).strftime('%Y%m%d%H%M%S')}",
        help="Logical key identifier (e.g. key-2026-12).",
    )
    args = parser.parse_args()
    pair = generate_keypair()

    print(f"Key ID:     {args.key_id}")
    print(f"Public Key: {pair.public_key_b64}")
    print()
    print("Set these environment variables (or mount the private key as a secret file):")
    print(f"EVIDENCE_SIGNING_KEY_ID={args.key_id}")
    print(f"EVIDENCE_SIGNING_PRIVATE_KEY={pair.private_key_b64}")


if __name__ == "__main__":
    main()
