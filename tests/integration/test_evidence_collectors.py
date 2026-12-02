"""Integration tests for all 5 F04 evidence collectors (T7)."""

from __future__ import annotations

import base64
from datetime import timedelta
from uuid import UUID

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import (
    Encoding,
    NoEncryption,
    PrivateFormat,
)
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import set_tenant_context
from app.modules.evidence.collectors import (
    COLLECTOR_BY_EVENT,
    dispatch_evidence_event,
)
from app.modules.evidence.keys import SigningKeyProvider
from app.modules.evidence.models import EvidenceRecord
from app.modules.evidence.service import EvidenceService
from tests.conftest import TENANT_A_ID

pytestmark = pytest.mark.integration

PII_FORBIDDEN_KEYS = {
    "email",
    "user_email",
    "actor_email",
    "user_id",
    "actor_user_id",
    "ip",
    "ip_address",
    "phone",
    "full_name",
}


def _test_service() -> EvidenceService:
    priv = Ed25519PrivateKey.generate()
    priv_b64 = base64.b64encode(
        priv.private_bytes(Encoding.Raw, PrivateFormat.Raw, NoEncryption())
    ).decode("ascii")
    return EvidenceService(
        SigningKeyProvider.from_base64(key_id="collector-key-1", private_key_b64=priv_b64)
    )


@pytest.mark.parametrize(
    ("event_type", "expected_kind", "event_data", "has_30d_ttl"),
    [
        (
            "ownership.verified",
            "ownership_verified",
            {
                "tenant_id": TENANT_A_ID,
                "asset_id": "11111111-0000-0000-0000-000000000001",
                "domain": "pyme.es",
                "method": "dns_txt",
                "verified_at": "2026-12-01T10:00:00Z",
                "version": 1,
                "actor_email": "admin@pyme.es",  # must be stripped / never stored!
            },
            False,
        ),
        (
            "scan.completed",
            "scan_completed",
            {
                "tenant_id": TENANT_A_ID,
                "scan_id": "22222222-0000-0000-0000-000000000002",
                "asset_id": "11111111-0000-0000-0000-000000000001",
                "target": "pyme.es",
                "profile": "standard",
                "findings_count": 3,
                "completed_at": "2026-12-01T11:00:00Z",
                "version": 1,
                "user_id": "should-not-appear",
            },
            True,
        ),
        (
            "vulnerability.status_changed",
            "vulnerability_status_changed",
            {
                "tenant_id": TENANT_A_ID,
                "vulnerability_id": "33333333-0000-0000-0000-000000000003",
                "asset_id": "11111111-0000-0000-0000-000000000001",
                "subject": "pyme.es",
                "cve_id": "CVE-2026-0001",
                "old_status": "open",
                "new_status": "remediated",
                "severity": "high",
                "changed_at": "2026-12-01T12:00:00Z",
                "version": 1,
                "ip_address": "192.0.2.1",
            },
            False,
        ),
        (
            "email_posture.checked",
            "email_posture_checked",
            {
                "tenant_id": TENANT_A_ID,
                "check_id": "44444444-0000-0000-0000-000000000004",
                "asset_id": "11111111-0000-0000-0000-000000000001",
                "domain": "pyme.es",
                "spf_status": "pass",
                "dkim_status": "pass",
                "dmarc_status": "enforce",
                "mta_sts_status": "enforce",
                "overall": "protected",
                "checked_at": "2026-12-01T13:00:00Z",
                "version": 1,
                "email": "postmaster@pyme.es",
            },
            True,
        ),
        (
            "threat_intel.kev_exposure",
            "kev_exposure",
            {
                "tenant_id": TENANT_A_ID,
                "vulnerability_id": "55555555-0000-0000-0000-000000000005",
                "asset_id": "11111111-0000-0000-0000-000000000001",
                "subject": "pyme.es",
                "cve_id": "CVE-2025-1234",
                "in_kev": True,
                "epss_percentile_bps": 9750,
                "observed_at": "2026-12-01T14:00:00Z",
                "version": 1,
            },
            True,
        ),
    ],
)
async def test_collector_creates_idempotent_pii_free_evidence(
    db_session: AsyncSession,
    seed_data,
    event_type: str,
    expected_kind: str,
    event_data: dict,
    has_30d_ttl: bool,
) -> None:
    service = _test_service()
    tenant_id = UUID(TENANT_A_ID)
    await set_tenant_context(db_session, tenant_id, is_superadmin=True)
    await service.ensure_key_registered(db_session)
    await set_tenant_context(db_session, tenant_id, is_superadmin=False)

    collector = COLLECTOR_BY_EVENT[event_type]
    rec1 = await collector(db_session, service, event_data)
    assert rec1.kind == expected_kind
    assert PII_FORBIDDEN_KEYS.isdisjoint(rec1.payload.keys())
    if has_30d_ttl:
        assert rec1.valid_until == rec1.observed_at + timedelta(days=30)

    # Replay does not duplicate
    rec2 = await collector(db_session, service, event_data)
    assert rec2.id == rec1.id
    count = (
        await db_session.execute(
            select(func.count())
            .select_from(EvidenceRecord)
            .where(EvidenceRecord.tenant_id == tenant_id)
        )
    ).scalar_one()
    assert count == 1


async def test_collector_failure_does_not_break_caller() -> None:
    """dispatch_evidence_event swallows collector errors and logs them."""
    service = _test_service()

    def _broken_session_factory():
        raise RuntimeError("simulated db outage")

    # Must not raise
    result = await dispatch_evidence_event(
        session_factory=_broken_session_factory,  # type: ignore[arg-type]
        service=service,
        event_type="scan.completed",
        event_data={"tenant_id": TENANT_A_ID},
    )
    assert result is None
