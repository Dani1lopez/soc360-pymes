"""Integration tests for evidence_records chain, concurrency, RLS, and immutability (F04 T5)."""

from __future__ import annotations

import asyncio
import base64
import uuid
from datetime import UTC, datetime, timedelta
from uuid import UUID

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import (
    Encoding,
    NoEncryption,
    PrivateFormat,
)
from sqlalchemy import delete, select, update
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.database import set_tenant_context
from app.modules.evidence.keys import SigningKeyProvider
from app.modules.evidence.models import EvidenceRecord
from app.modules.evidence.service import EvidenceService
from app.modules.evidence.signing import GENESIS_PREV_HASH
from app.modules.tenants.models import Tenant
from tests.conftest import TENANT_A_ID, TENANT_B_ID

pytestmark = pytest.mark.integration


def _test_provider() -> SigningKeyProvider:
    priv = Ed25519PrivateKey.generate()
    priv_b64 = base64.b64encode(
        priv.private_bytes(Encoding.Raw, PrivateFormat.Raw, NoEncryption())
    ).decode("ascii")
    return SigningKeyProvider.from_base64(key_id="test-key-1", private_key_b64=priv_b64)


async def test_evidence_chain_sequential_and_idempotent(
    db_session: AsyncSession, seed_data
) -> None:
    provider = _test_provider()
    service = EvidenceService(provider)
    tenant_id = UUID(TENANT_A_ID)

    await set_tenant_context(db_session, tenant_id, is_superadmin=True)
    await service.ensure_key_registered(db_session)
    await set_tenant_context(db_session, tenant_id, is_superadmin=False)
    rec1 = await service.record_evidence(
        db_session,
        tenant_id=tenant_id,
        kind="ownership_verified",
        subject="example.com",
        observed_at=datetime(2026, 12, 1, 10, 0, tzinfo=UTC),
        valid_until=datetime(2027, 12, 1, 10, 0, tzinfo=UTC),
        payload={"domain": "example.com", "method": "dns_txt"},
        idempotency_key="ownership_verified:asset-1:1",
    )
    assert rec1.seq == 1
    assert rec1.prev_hash == GENESIS_PREV_HASH

    # Replaying same idempotency_key returns existing record without incrementing seq
    rec1_dup = await service.record_evidence(
        db_session,
        tenant_id=tenant_id,
        kind="ownership_verified",
        subject="example.com",
        observed_at=datetime(2026, 12, 1, 10, 0, tzinfo=UTC),
        valid_until=datetime(2027, 12, 1, 10, 0, tzinfo=UTC),
        payload={"domain": "example.com", "method": "dns_txt"},
        idempotency_key="ownership_verified:asset-1:1",
    )
    assert rec1_dup.id == rec1.id
    assert rec1_dup.seq == 1

    rec2 = await service.record_evidence(
        db_session,
        tenant_id=tenant_id,
        kind="scan_completed",
        subject="example.com",
        observed_at=datetime(2026, 12, 1, 11, 0, tzinfo=UTC),
        valid_until=datetime(2026, 12, 31, 11, 0, tzinfo=UTC),
        payload={"scan_id": "scan-1", "open_ports": [443]},
        idempotency_key="scan_completed:scan-1:1",
    )
    assert rec2.seq == 2
    assert rec2.prev_hash == rec1.record_hash


async def test_evidence_records_tenant_isolation_and_immutability(
    db_session: AsyncSession, seed_data
) -> None:
    provider = _test_provider()
    service = EvidenceService(provider)
    tenant_a = UUID(TENANT_A_ID)
    tenant_b = UUID(TENANT_B_ID)

    await set_tenant_context(db_session, tenant_a, is_superadmin=True)
    await service.ensure_key_registered(db_session)
    await set_tenant_context(db_session, tenant_a, is_superadmin=False)
    rec = await service.record_evidence(
        db_session,
        tenant_id=tenant_a,
        kind="email_posture_checked",
        subject="example.com",
        observed_at=datetime(2026, 12, 1, 12, 0, tzinfo=UTC),
        valid_until=datetime(2026, 12, 31, 12, 0, tzinfo=UTC),
        payload={"domain": "example.com", "score": 90},
        idempotency_key="email_posture_checked:chk-1:1",
    )

    # Tenant B cannot see Tenant A's evidence
    await set_tenant_context(db_session, tenant_b, is_superadmin=False)
    rows_b = (await db_session.execute(select(EvidenceRecord))).scalars().all()
    assert all(r.id != rec.id for r in rows_b)

    # Switch back to Tenant A: UPDATE and DELETE are forbidden
    await set_tenant_context(db_session, tenant_a, is_superadmin=True)
    await service.ensure_key_registered(db_session)
    await set_tenant_context(db_session, tenant_a, is_superadmin=False)
    with pytest.raises(DBAPIError):
        async with db_session.begin_nested():
            await db_session.execute(
                update(EvidenceRecord)
                .where(EvidenceRecord.id == rec.id)
                .values(subject="tampered.com")
            )

    with pytest.raises(DBAPIError):
        async with db_session.begin_nested():
            await db_session.execute(
                delete(EvidenceRecord).where(EvidenceRecord.id == rec.id)
            )


@pytest.mark.serial_only
async def test_evidence_chain_20_concurrent_inserts_no_gaps_or_duplicates(
    pooled_engine,
) -> None:
    """20 concurrent insertions in one tenant produce seq 1..20 with valid prev_hash chain."""
    provider = _test_provider()
    service = EvidenceService(provider)
    tenant_id = uuid.uuid4()
    base_time = datetime(2026, 12, 2, 0, 0, tzinfo=UTC)
    session_factory = async_sessionmaker(
        bind=pooled_engine, class_=AsyncSession, expire_on_commit=False
    )

    async with session_factory() as setup_session:
        async with setup_session.begin():
            await set_tenant_context(setup_session, tenant_id, is_superadmin=True)
            setup_session.add(
                Tenant(
                    id=tenant_id,
                    name="Concurrent Evidence Tenant",
                    slug=f"concurrent-{tenant_id.hex[:8]}",
                )
            )
            await setup_session.flush()
            await service.ensure_key_registered(setup_session)

    async def _insert_one(idx: int) -> int:
        async with session_factory() as session:
            async with session.begin():
                await set_tenant_context(session, tenant_id, is_superadmin=False)
                rec = await service.record_evidence(
                    session,
                    tenant_id=tenant_id,
                    kind="scan_completed",
                    subject=f"host-{idx}.example.com",
                    observed_at=base_time + timedelta(seconds=idx),
                    valid_until=base_time + timedelta(days=30),
                    payload={"idx": idx},
                    idempotency_key=f"concurrent-test:{idx}",
                )
                return rec.seq

    seqs = await asyncio.gather(*(_insert_one(i) for i in range(20)))
    assert sorted(seqs) == list(range(1, 21))

    async with session_factory() as verify_session:
        await set_tenant_context(verify_session, tenant_id, is_superadmin=False)
        records = (
            await verify_session.execute(
                select(EvidenceRecord)
                .where(EvidenceRecord.tenant_id == tenant_id)
                .order_by(EvidenceRecord.seq.asc())
            )
        ).scalars().all()
        assert len(records) == 20
        for i, rec in enumerate(records):
            assert rec.seq == i + 1
            expected_prev = GENESIS_PREV_HASH if i == 0 else records[i - 1].record_hash
            assert rec.prev_hash == expected_prev
