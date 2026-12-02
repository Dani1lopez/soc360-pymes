"""F04 evidence wiring: committed business events become signed evidence.

Covers the Celery entry points (fail closed without a key, replay-safe builders,
KEV sweep matching) and the emitters that enqueue after each commit.
"""

from __future__ import annotations

import base64
from datetime import UTC, date, datetime
from unittest.mock import AsyncMock, MagicMock
from uuid import UUID, uuid4

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import (
    Encoding,
    NoEncryption,
    PrivateFormat,
)
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import set_tenant_context
from app.modules.assets.ownership.models import AssetOwnershipDeclaration
from app.modules.email_posture import service as posture_service
from app.modules.email_posture.checker import DnsNxdomainError
from app.modules.email_posture.models import EmailPostureCheck
from app.modules.evidence import tasks as evidence_tasks
from app.modules.evidence.keys import KeyConfigurationError, SigningKeyProvider
from app.modules.evidence.models import EvidenceRecord
from app.modules.evidence.service import EvidenceService
from app.modules.scans.models import Scan
from app.modules.threat_intel.models import KevEntry
from app.modules.transparency.models import TransparencyLeaf
from app.modules.vulnerabilities import service as vuln_service
from app.modules.vulnerabilities.models import Vulnerability
from app.modules.vulnerabilities.schemas import VulnerabilityCreate, VulnerabilityUpdate
from tests.conftest import TENANT_A_ID
from tests.helpers.seed import declare_ownership, seed_asset, seed_scan

pytestmark = pytest.mark.integration

TENANT = UUID(TENANT_A_ID)


def _test_service() -> EvidenceService:
    priv = Ed25519PrivateKey.generate()
    priv_b64 = base64.b64encode(
        priv.private_bytes(Encoding.Raw, PrivateFormat.Raw, NoEncryption())
    ).decode("ascii")
    return EvidenceService(
        SigningKeyProvider.from_base64(key_id="wiring-key-1", private_key_b64=priv_b64)
    )


def _session_factory(db_session: AsyncSession):
    """Sessions on the test's own connection, so they see its uncommitted seed rows."""

    def make() -> AsyncSession:
        return AsyncSession(
            bind=db_session.bind,
            expire_on_commit=False,
            join_transaction_mode="create_savepoint",
        )

    return make


async def _superadmin(db: AsyncSession) -> None:
    await set_tenant_context(db, None, is_superadmin=True)


async def _seed_domain_with_scan(db: AsyncSession, value: str = "pyme.es") -> dict:
    """Verified domain, a completed scan with one open CVE-tagged finding."""
    await _superadmin(db)
    asset_id = await seed_asset(db, value, asset_type="domain")
    await declare_ownership(db, asset_id)
    scan = await seed_scan(
        db, asset_id=asset_id, name=f"wiring-{uuid4().hex[:8]}", scan_type="vulnerability", status="completed"
    )
    await db.execute(
        update(Scan).where(Scan.id == scan.id).values(completed_at=datetime.now(UTC))
    )
    vuln = Vulnerability(
        tenant_id=TENANT,
        scan_id=scan.id,
        title="Exposed service",
        severity="high",
        status="open",
        cve_id="CVE-2025-1234",
    )
    db.add(vuln)
    await db.flush()
    declaration_id = await db.scalar(
        select(AssetOwnershipDeclaration.id).where(AssetOwnershipDeclaration.asset_id == UUID(asset_id))
    )
    return {
        "asset_id": UUID(asset_id),
        "scan_id": scan.id,
        "vulnerability_id": vuln.id,
        "declaration_id": declaration_id,
    }


async def _seed_posture_check(db: AsyncSession, asset_id: UUID) -> UUID:
    check = EmailPostureCheck(
        tenant_id=TENANT,
        asset_id=asset_id,
        checked_at=datetime.now(UTC),
        overall="protected",
        results={
            "spf": {"status": "pass"},
            "dkim": {"status": "pass"},
            "dmarc": {"status": "enforce"},
            "mta_sts": {"status": "enforce"},
        },
    )
    db.add(check)
    await db.flush()
    return check.id


async def _records(db: AsyncSession, kind: str) -> list[EvidenceRecord]:
    await _superadmin(db)
    rows = await db.execute(
        select(EvidenceRecord).where(EvidenceRecord.tenant_id == TENANT, EvidenceRecord.kind == kind)
    )
    return list(rows.scalars().all())


@pytest.fixture
async def signed(db_session, seed_data):
    service = _test_service()
    await _superadmin(db_session)
    await service.ensure_key_registered(db_session)
    return service


async def test_builders_produce_one_record_per_source_and_replay_is_idempotent(db_session, signed):
    service = signed
    factory = _session_factory(db_session)
    seeded = await _seed_domain_with_scan(db_session)
    check_id = await _seed_posture_check(db_session, seeded["asset_id"])
    status_at = "2026-12-01T12:00:00Z"
    cases = [
        ("ownership.verified", {"declaration_id": str(seeded["declaration_id"])}, "ownership_verified"),
        ("scan.completed", {"scan_id": str(seeded["scan_id"])}, "scan_completed"),
        (
            "vulnerability.status_changed",
            {
                "vulnerability_id": str(seeded["vulnerability_id"]),
                "old_status": "open",
                "new_status": "fixed",
                "changed_at": status_at,
            },
            "vulnerability_status_changed",
        ),
        ("email_posture.checked", {"check_id": str(check_id)}, "email_posture_checked"),
    ]
    for event_type, refs, kind in cases:
        first = await evidence_tasks.run_evidence_collection(
            event_type, TENANT_A_ID, refs, session_factory=factory, service=service
        )
        assert first is not None, event_type
        assert first.kind == kind
        replay = await evidence_tasks.run_evidence_collection(
            event_type, TENANT_A_ID, refs, session_factory=factory, service=service
        )
        assert replay is not None and replay.id == first.id

    scan_record = (await _records(db_session, "scan_completed"))[0]
    assert scan_record.payload["findings_count"] == 1
    assert scan_record.payload["target"] == "pyme.es"
    posture = (await _records(db_session, "email_posture_checked"))[0]
    assert posture.payload["overall"] == "protected"
    assert "score" not in posture.payload
    assert posture.payload["spf_status"] == "pass"
    ownership = (await _records(db_session, "ownership_verified"))[0]
    assert ownership.payload["domain"] == "pyme.es"


async def test_missing_source_row_creates_nothing(db_session, signed):
    result = await evidence_tasks.run_evidence_collection(
        "scan.completed",
        TENANT_A_ID,
        {"scan_id": str(uuid4())},
        session_factory=_session_factory(db_session),
        service=signed,
    )
    assert result is None
    assert await _records(db_session, "scan_completed") == []


async def test_two_status_changes_produce_two_distinct_records(db_session, signed):
    seeded = await _seed_domain_with_scan(db_session)
    factory = _session_factory(db_session)
    for changed_at, new_status in [
        ("2026-12-01T12:00:00Z", "fixed"),
        ("2026-12-01T12:05:00Z", "open"),
    ]:
        record = await evidence_tasks.run_evidence_collection(
            "vulnerability.status_changed",
            TENANT_A_ID,
            {
                "vulnerability_id": str(seeded["vulnerability_id"]),
                "old_status": "open",
                "new_status": new_status,
                "changed_at": changed_at,
            },
            session_factory=factory,
            service=signed,
        )
        assert record is not None
    records = await _records(db_session, "vulnerability_status_changed")
    assert len(records) == 2
    assert len({r.idempotency_key for r in records}) == 2


async def test_kev_sweep_matches_normalized_active_entries_only(db_session, signed):
    await _superadmin(db_session)
    db_session.add_all(
        [
            KevEntry(cve_id="CVE-2099-0001", vendor="v", product="p", date_added=date(2026, 1, 1), is_active=True),
            KevEntry(cve_id="CVE-2099-0002", vendor="v", product="p", date_added=date(2026, 1, 1), is_active=False),
            KevEntry(cve_id="CVE-2099-0003", vendor="v", product="p", date_added=date(2026, 1, 1), is_active=True),
        ]
    )
    await db_session.flush()
    seeded = await _seed_domain_with_scan(db_session)
    matching = Vulnerability(
        tenant_id=TENANT, scan_id=seeded["scan_id"], title="kev match", severity="high",
        status="open", cve_id="  cve-2099-0001 ",
    )
    inactive = Vulnerability(
        tenant_id=TENANT, scan_id=seeded["scan_id"], title="inactive", severity="high",
        status="open", cve_id="CVE-2099-0002",
    )
    fixed = Vulnerability(
        tenant_id=TENANT, scan_id=seeded["scan_id"], title="fixed", severity="high",
        status="fixed", cve_id="CVE-2099-0003",
    )
    db_session.add_all([matching, inactive, fixed])
    await db_session.flush()

    created = await evidence_tasks.run_kev_sweep(
        ["cve-2099-0001", "CVE-2099-0002", "CVE-2099-0003"],
        session_factory=_session_factory(db_session),
        service=signed,
    )
    assert created == 1
    records = await _records(db_session, "kev_exposure")
    exposed = {r.payload["vulnerability_id"] for r in records}
    assert exposed == {str(matching.id)}
    assert records[0].subject == "pyme.es"
    assert records[0].payload["in_kev"] is True


async def test_missing_signing_key_logs_and_creates_nothing(monkeypatch, db_session, seed_data):
    def no_key(cls):
        raise KeyConfigurationError("no key configured")

    monkeypatch.setattr(EvidenceService, "from_settings", classmethod(no_key))
    logger = MagicMock()
    monkeypatch.setattr(evidence_tasks, "logger", logger)
    engine_factory = MagicMock(side_effect=AssertionError("no engine without a key"))

    ok = await evidence_tasks._collect_async(
        "ownership.verified", TENANT_A_ID, {"declaration_id": str(uuid4())}, engine_factory=engine_factory
    )
    assert ok is False
    logger.error.assert_called_once_with("evidence_signing_key_missing")
    engine_factory.assert_not_called()


async def test_status_change_enqueues_only_when_status_changes(monkeypatch, db_session, seed_data):
    seeded = await _seed_domain_with_scan(db_session)
    await db_session.commit()
    enqueue = AsyncMock(return_value=True)
    monkeypatch.setattr(vuln_service, "enqueue_evidence_event", enqueue)
    bus = AsyncMock()

    await vuln_service.update_vulnerability(
        seeded["vulnerability_id"], TENANT, VulnerabilityUpdate(description="new text"), db_session, bus
    )
    enqueue.assert_not_called()

    await vuln_service.update_vulnerability(
        seeded["vulnerability_id"], TENANT, VulnerabilityUpdate(status="fixed"), db_session, bus
    )
    enqueue.assert_awaited_once()
    event_type, tenant_id, refs = enqueue.await_args.args
    assert event_type == "vulnerability.status_changed"
    assert tenant_id == TENANT
    assert refs["vulnerability_id"] == str(seeded["vulnerability_id"])
    assert refs["old_status"] == "open"
    assert refs["new_status"] == "fixed"
    assert refs["changed_at"]


async def test_posture_check_enqueues_evidence_after_commit(monkeypatch, db_session, seed_data):
    await _superadmin(db_session)
    asset_id = await seed_asset(db_session, "ejemplo-wiring.es", asset_type="domain")
    await declare_ownership(db_session, asset_id)
    enqueue = AsyncMock(return_value=True)
    monkeypatch.setattr(posture_service, "enqueue_evidence_event", enqueue)

    class EmptyResolver:
        async def query_txt(self, qname: str) -> list[str]:
            raise DnsNxdomainError(qname)

        async def query_mx(self, domain: str) -> list[str]:
            return []

        async def query_a_exists(self, domain: str) -> bool:
            return False

    row, _ = await posture_service.run_posture_check(
        db_session,
        asset_id=UUID(asset_id),
        tenant_id=TENANT,
        is_superadmin=False,
        resolver=EmptyResolver(),
    )
    enqueue.assert_awaited_once_with("email_posture.checked", row.tenant_id, {"check_id": str(row.id)})


async def test_cve_vulnerability_creation_enqueues_kev_sweep(monkeypatch, db_session, seed_data):
    await _superadmin(db_session)
    seeded = await _seed_domain_with_scan(db_session, value="create-wiring.es")
    await db_session.commit()
    sweep = AsyncMock(return_value=True)
    monkeypatch.setattr(vuln_service, "enqueue_kev_sweep", sweep)

    await vuln_service.create_vulnerability(
        VulnerabilityCreate(
            tenant_id=TENANT,
            scan_id=seeded["scan_id"],
            title="Created with CVE",
            severity="medium",
            cve_id="CVE-2099-0100",
        ),
        TENANT,
        db_session,
        AsyncMock(),
    )
    sweep.assert_awaited_once_with(["CVE-2099-0100"])


async def test_ownership_reverification_with_new_timestamp_is_a_new_record(db_session, signed):
    seeded = await _seed_domain_with_scan(db_session)
    factory = _session_factory(db_session)
    refs = {"declaration_id": str(seeded["declaration_id"])}
    first = await evidence_tasks.run_evidence_collection(
        "ownership.verified", TENANT_A_ID, refs, session_factory=factory, service=signed
    )
    await _superadmin(db_session)
    await db_session.execute(
        update(AssetOwnershipDeclaration)
        .where(AssetOwnershipDeclaration.id == seeded["declaration_id"])
        .values(verified_at=datetime(2027, 1, 1, tzinfo=UTC))
    )
    second = await evidence_tasks.run_evidence_collection(
        "ownership.verified", TENANT_A_ID, refs, session_factory=factory, service=signed
    )
    replay = await evidence_tasks.run_evidence_collection(
        "ownership.verified", TENANT_A_ID, refs, session_factory=factory, service=signed
    )
    assert first is not None and second is not None
    assert second.id != first.id
    assert replay is not None and replay.id == second.id
    assert len(await _records(db_session, "ownership_verified")) == 2


async def test_broker_failure_never_breaks_the_status_change(monkeypatch, db_session, seed_data):
    from app.core.config import settings
    from app.modules.evidence import tasks as _registered  # noqa: F401
    from app.worker.celery_app import celery_app

    seeded = await _seed_domain_with_scan(db_session)
    await db_session.commit()
    monkeypatch.setattr(settings, "EVIDENCE_ENABLED", True)
    publish = MagicMock(side_effect=OSError("broker unavailable"))
    monkeypatch.setattr(celery_app.tasks["evidence.collect"], "apply_async", publish)

    updated = await vuln_service.update_vulnerability(
        seeded["vulnerability_id"], TENANT, VulnerabilityUpdate(status="fixed"), db_session, AsyncMock()
    )
    assert updated is not None and updated.status == "fixed"
    publish.assert_called_once()
    await _superadmin(db_session)
    persisted = await db_session.scalar(
        select(Vulnerability.status).where(Vulnerability.id == seeded["vulnerability_id"])
    )
    assert persisted == "fixed"


async def _leaf_hashes(db: AsyncSession) -> list[str]:
    await _superadmin(db)
    rows = await db.execute(select(TransparencyLeaf.record_hash))
    return list(rows.scalars().all())


async def test_recorded_evidence_is_appended_to_transparency_log_once(db_session, signed):
    seeded = await _seed_domain_with_scan(db_session)
    factory = _session_factory(db_session)
    refs = {"scan_id": str(seeded["scan_id"])}
    record = await evidence_tasks.run_evidence_collection(
        "scan.completed", TENANT_A_ID, refs, session_factory=factory, service=signed
    )
    replay = await evidence_tasks.run_evidence_collection(
        "scan.completed", TENANT_A_ID, refs, session_factory=factory, service=signed
    )
    assert record is not None and replay is not None
    leaves = await _leaf_hashes(db_session)
    assert leaves.count(record.record_hash) == 1
    leaf = await db_session.scalar(
        select(TransparencyLeaf).where(TransparencyLeaf.record_hash == record.record_hash)
    )
    assert leaf is not None and leaf.evidence_id == record.id


async def test_kev_exposure_evidence_is_appended_to_transparency_log(db_session, signed):
    await _superadmin(db_session)
    db_session.add(
        KevEntry(cve_id="CVE-2099-0101", vendor="v", product="p", date_added=date(2026, 1, 1), is_active=True)
    )
    seeded = await _seed_domain_with_scan(db_session)
    db_session.add(
        Vulnerability(
            tenant_id=TENANT, scan_id=seeded["scan_id"], title="kev", severity="high",
            status="open", cve_id="CVE-2099-0101",
        )
    )
    await db_session.flush()
    created = await evidence_tasks.run_kev_sweep(
        ["CVE-2099-0101"], session_factory=_session_factory(db_session), service=signed
    )
    assert created == 1
    records = await _records(db_session, "kev_exposure")
    assert records[0].record_hash in await _leaf_hashes(db_session)
