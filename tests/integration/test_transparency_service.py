"""Integration tests for transparency log service, sealing, and concurrency (F05 T3)."""

from __future__ import annotations

import asyncio
import base64
import hashlib
import uuid
from datetime import UTC, datetime

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import (
    Encoding,
    NoEncryption,
    PrivateFormat,
)
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.database import set_tenant_context
from app.modules.evidence.keys import KeyRecord, SigningKeyProvider
from app.modules.evidence.service import EvidenceService
from app.modules.transparency import tasks as transparency_tasks
from app.modules.transparency.merkle import verify_consistency, verify_inclusion_from_hash
from app.modules.transparency.models import TransparencyLeaf
from app.modules.transparency.service import TransparencyService, verify_sth_signature
from tests.conftest import TENANT_A_ID

pytestmark = pytest.mark.integration


def _test_provider(key_id: str = "trans-key-1") -> SigningKeyProvider:
    priv = Ed25519PrivateKey.generate()
    priv_b64 = base64.b64encode(
        priv.private_bytes(Encoding.Raw, PrivateFormat.Raw, NoEncryption())
    ).decode("ascii")
    return SigningKeyProvider.from_base64(key_id=key_id, private_key_b64=priv_b64)


async def test_append_seal_verify_sth_and_consistency(
    db_session: AsyncSession, seed_data
) -> None:
    provider = _test_provider()
    ev_service = EvidenceService(provider)
    tr_service = TransparencyService(provider)

    await set_tenant_context(db_session, None, is_superadmin=True)
    await ev_service.ensure_key_registered(db_session)

    # Append 2 leaves and seal
    h1 = hashlib.sha256(b"rec-1").hexdigest()
    h2 = hashlib.sha256(b"rec-2").hexdigest()
    l1 = await tr_service.append_leaf(db_session, record_hash=h1, evidence_id=uuid.uuid4())
    l2 = await tr_service.append_leaf(db_session, record_hash=h2, evidence_id=uuid.uuid4())
    assert (l1.index, l2.index) == (0, 1)

    head1 = await tr_service.seal_tree(db_session)
    assert head1.tree_size == 2

    key_rec = KeyRecord(
        key_id=provider.key_id,
        public_key_b64=provider.public_key_b64,
        status="active",
        activated_at=head1.signed_at,
    )
    assert verify_sth_signature(head1, key_rec).valid is True

    # Append 3rd leaf and seal again
    h3 = hashlib.sha256(b"rec-3").hexdigest()
    await tr_service.append_leaf(db_session, record_hash=h3, evidence_id=uuid.uuid4())
    head2 = await tr_service.seal_tree(db_session)
    assert head2.tree_size == 3

    # Inclusion proof for leaf 1 in head2
    inc = await tr_service.get_inclusion_proof(
        db_session, record_hash=h2, tree_size=head2.tree_size
    )
    assert inc is not None
    assert verify_inclusion_from_hash(
        bytes.fromhex(l2.leaf_hash),
        inc.leaf_index,
        head2.tree_size,
        [bytes.fromhex(p) for p in inc.hashes],
        bytes.fromhex(head2.root_hash),
    )

    # Consistency proof between head1 (2) and head2 (3)
    cons = await tr_service.get_consistency_proof(
        db_session, first=head1.tree_size, second=head2.tree_size
    )
    assert cons is not None
    assert verify_consistency(
        head1.tree_size,
        head2.tree_size,
        bytes.fromhex(head1.root_hash),
        bytes.fromhex(head2.root_hash),
        [bytes.fromhex(p) for p in cons.hashes],
    )


@pytest.mark.serial_only
async def test_transparency_concurrent_appends_no_gaps(pooled_engine) -> None:
    provider = _test_provider("trans-conc-key")
    ev_service = EvidenceService(provider)
    tr_service = TransparencyService(provider)
    session_factory = async_sessionmaker(
        bind=pooled_engine, class_=AsyncSession, expire_on_commit=False
    )

    async with session_factory() as setup_session:
        async with setup_session.begin():
            await set_tenant_context(setup_session, None, is_superadmin=True)
            await ev_service.ensure_key_registered(setup_session)

    async def _append_one(i: int) -> int:
        async with session_factory() as session:
            async with session.begin():
                await set_tenant_context(session, None, is_superadmin=True)
                leaf = await tr_service.append_leaf(
                    session,
                    record_hash=hashlib.sha256(f"conc-{i}-{uuid.uuid4()}".encode()).hexdigest(),
                    evidence_id=uuid.uuid4(),
                )
                return leaf.index

    indices = await asyncio.gather(*(_append_one(i) for i in range(10)))
    assert len(set(indices)) == 10
    assert max(indices) - min(indices) == 9


async def test_seal_task_reconciles_orphan_evidence_and_seals(
    db_session: AsyncSession, seed_data, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The scheduled seal task appends evidence missing from the log, then seals it."""
    provider = _test_provider("seal-task-key")
    ev_service = EvidenceService(provider)

    def _session_on_test_connection() -> AsyncSession:
        return AsyncSession(
            bind=db_session.bind,
            expire_on_commit=False,
            join_transaction_mode="create_savepoint",
        )

    monkeypatch.setattr(transparency_tasks, "AsyncSessionLocal", _session_on_test_connection)
    monkeypatch.setattr(
        transparency_tasks.EvidenceService, "from_settings", classmethod(lambda cls: ev_service)
    )

    await set_tenant_context(db_session, None, is_superadmin=True)
    await ev_service.ensure_key_registered(db_session)
    # Recorded without the immediate transparency append, as when that append fails.
    record = await ev_service.record_evidence(
        db_session,
        tenant_id=uuid.UUID(TENANT_A_ID),
        kind="ownership_verified",
        subject="seal-task.example",
        observed_at=datetime.now(UTC),
        valid_until=None,
        payload={"probe": "seal-task"},
        idempotency_key=f"seal-task-{uuid.uuid4()}",
    )
    await db_session.flush()

    tree_size = await transparency_tasks._seal_tree_async()

    leaf = (
        await db_session.execute(
            select(TransparencyLeaf).where(TransparencyLeaf.record_hash == record.record_hash)
        )
    ).scalar_one()
    assert leaf.evidence_id == record.id
    assert tree_size >= leaf.index + 1
