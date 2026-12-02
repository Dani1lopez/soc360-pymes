"""Transparency log service: append leaves, seal Signed Tree Heads, and build proofs (F05)."""

from __future__ import annotations

import base64
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.evidence.keys import KeyRecord, SigningKeyProvider
from app.modules.evidence.signing import VerificationResult, verify_record_signature
from app.modules.transparency.merkle import (
    EMPTY_TREE_ROOT,
    consistency_proof_from_hashes,
    hash_leaf,
    inclusion_proof_from_hashes,
    merkle_root_from_hashes,
)
from app.modules.transparency.models import (
    TransparencyLeaf,
    TransparencyLogState,
    TransparencyTreeHead,
)


@dataclass(frozen=True)
class InclusionProofResult:
    record_hash: str
    tree_size: int
    leaf_index: int
    hashes: list[str]
    root_hash: str


@dataclass(frozen=True)
class ConsistencyProofResult:
    first: int
    second: int
    first_root: str
    second_root: str
    hashes: list[str]


def format_sth_preimage(tree_size: int, root_hash: str, signed_at: datetime) -> str:
    """Canonical STH preimage signed by Ed25519."""
    dt = signed_at.replace(tzinfo=UTC) if signed_at.tzinfo is None else signed_at.astimezone(UTC)
    return f"{tree_size}|{root_hash}|{dt.isoformat().replace('+00:00', 'Z')}"


def verify_sth_signature(
    head: TransparencyTreeHead, key: KeyRecord
) -> VerificationResult:
    """Verify the Ed25519 signature of a Signed Tree Head."""
    import hashlib

    preimage = format_sth_preimage(head.tree_size, head.root_hash, head.signed_at)
    digest = hashlib.sha256(preimage.encode("utf-8")).hexdigest()
    return verify_record_signature(
        record_hash=digest,
        signature_b64=head.signature,
        key=key,
        signed_at=head.signed_at,
    )


class TransparencyService:
    """Manages the append-only Merkle transparency log."""

    def __init__(self, provider: SigningKeyProvider | None = None) -> None:
        self._provider = provider

    def _require_provider(self) -> SigningKeyProvider:
        if self._provider is None:
            raise RuntimeError("SigningKeyProvider is required for sealing")
        return self._provider

    async def append_leaf(
        self,
        db: AsyncSession,
        *,
        record_hash: str,
        evidence_id: uuid.UUID,
    ) -> TransparencyLeaf:
        """Append ``record_hash`` idempotently with gap-free sequential index."""
        existing = (
            await db.execute(
                select(TransparencyLeaf).where(
                    TransparencyLeaf.record_hash == record_hash
                )
            )
        ).scalar_one_or_none()
        if existing is not None:
            return existing

        state = (
            await db.execute(
                select(TransparencyLogState)
                .where(TransparencyLogState.id == 1)
                .with_for_update()
            )
        ).scalar_one()

        existing_locked = (
            await db.execute(
                select(TransparencyLeaf).where(
                    TransparencyLeaf.record_hash == record_hash
                )
            )
        ).scalar_one_or_none()
        if existing_locked is not None:
            return existing_locked

        idx = state.next_index
        leaf_hash_hex = hash_leaf(bytes.fromhex(record_hash)).hex()
        leaf = TransparencyLeaf(
            index=idx,
            record_hash=record_hash,
            leaf_hash=leaf_hash_hex,
            evidence_id=evidence_id,
        )
        db.add(leaf)
        await db.flush()

        await db.execute(
            update(TransparencyLogState)
            .where(TransparencyLogState.id == 1)
            .values(next_index=idx + 1)
        )
        return leaf

    async def seal_tree(self, db: AsyncSession) -> TransparencyTreeHead:
        """Seal the current tree size into a Signed Tree Head (idempotent per size)."""
        import hashlib

        provider = self._require_provider()
        tree_size = int(
            (
                await db.execute(
                    select(func.count()).select_from(TransparencyLeaf)
                )
            ).scalar_one()
        )
        existing = (
            await db.execute(
                select(TransparencyTreeHead).where(
                    TransparencyTreeHead.tree_size == tree_size
                )
            )
        ).scalar_one_or_none()
        if existing is not None:
            return existing

        if tree_size == 0:
            root_hex = EMPTY_TREE_ROOT.hex()
        else:
            leaf_hashes = [
                bytes.fromhex(h)
                for h in (
                    await db.execute(
                        select(TransparencyLeaf.leaf_hash)
                        .where(TransparencyLeaf.index < tree_size)
                        .order_by(TransparencyLeaf.index.asc())
                    )
                )
                .scalars()
                .all()
            ]
            root_hex = merkle_root_from_hashes(leaf_hashes).hex()

        signed_at = datetime.now(UTC)
        preimage = format_sth_preimage(tree_size, root_hex, signed_at)
        digest = hashlib.sha256(preimage.encode("utf-8")).hexdigest()
        sig_b64 = base64.b64encode(provider.sign(digest.encode("ascii"))).decode("ascii")

        head = TransparencyTreeHead(
            tree_size=tree_size,
            root_hash=root_hex,
            signed_at=signed_at,
            signature=sig_b64,
            key_id=provider.key_id,
        )
        db.add(head)
        await db.flush()
        return head

    async def get_latest_head(
        self, db: AsyncSession
    ) -> TransparencyTreeHead | None:
        return (
            await db.execute(
                select(TransparencyTreeHead)
                .order_by(TransparencyTreeHead.tree_size.desc())
                .limit(1)
            )
        ).scalar_one_or_none()

    async def get_inclusion_proof(
        self,
        db: AsyncSession,
        *,
        record_hash: str,
        tree_size: int,
    ) -> InclusionProofResult | None:
        head = (
            await db.execute(
                select(TransparencyTreeHead).where(
                    TransparencyTreeHead.tree_size == tree_size
                )
            )
        ).scalar_one_or_none()
        if head is None:
            return None

        leaf = (
            await db.execute(
                select(TransparencyLeaf).where(
                    TransparencyLeaf.record_hash == record_hash
                )
            )
        ).scalar_one_or_none()
        if leaf is None or leaf.index >= tree_size:
            return None

        leaf_hashes = [
            bytes.fromhex(h)
            for h in (
                await db.execute(
                    select(TransparencyLeaf.leaf_hash)
                    .where(TransparencyLeaf.index < tree_size)
                    .order_by(TransparencyLeaf.index.asc())
                )
            )
            .scalars()
            .all()
        ]
        proof_bytes = inclusion_proof_from_hashes(leaf_hashes, leaf.index)
        return InclusionProofResult(
            record_hash=record_hash,
            tree_size=tree_size,
            leaf_index=leaf.index,
            hashes=[p.hex() for p in proof_bytes],
            root_hash=head.root_hash,
        )

    async def get_consistency_proof(
        self,
        db: AsyncSession,
        *,
        first: int,
        second: int,
    ) -> ConsistencyProofResult | None:
        if first <= 0 or second < first:
            return None
        heads = list(
            (
                await db.execute(
                    select(TransparencyTreeHead).where(
                        TransparencyTreeHead.tree_size.in_([first, second])
                    )
                )
            )
            .scalars()
            .all()
        )
        by_size = {h.tree_size: h for h in heads}
        if first not in by_size or second not in by_size:
            return None

        leaf_hashes = [
            bytes.fromhex(h)
            for h in (
                await db.execute(
                    select(TransparencyLeaf.leaf_hash)
                    .where(TransparencyLeaf.index < second)
                    .order_by(TransparencyLeaf.index.asc())
                )
            )
            .scalars()
            .all()
        ]
        proof_bytes = consistency_proof_from_hashes(leaf_hashes, first, second)
        return ConsistencyProofResult(
            first=first,
            second=second,
            first_root=by_size[first].root_hash,
            second_root=by_size[second].root_hash,
            hashes=[p.hex() for p in proof_bytes],
        )
