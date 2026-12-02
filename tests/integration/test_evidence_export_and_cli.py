"""Integration & E2E tests for evidence export API and verify_evidence.py CLI (F04 T8)."""

from __future__ import annotations

import base64
import json
import subprocess
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import UUID

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import (
    Encoding,
    NoEncryption,
    PrivateFormat,
)
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import set_tenant_context
from app.modules.audit.models import AuditEvent
from app.modules.evidence.keys import SigningKeyProvider
from app.modules.evidence.service import EvidenceService
from tests.conftest import ADMIN_A_ID, TENANT_A_ID

pytestmark = pytest.mark.integration

CLI_PATH = Path(__file__).resolve().parents[2] / "scripts" / "verify_evidence.py"


def _test_service() -> EvidenceService:
    priv = Ed25519PrivateKey.generate()
    priv_b64 = base64.b64encode(
        priv.private_bytes(Encoding.Raw, PrivateFormat.Raw, NoEncryption())
    ).decode("ascii")
    return EvidenceService(
        SigningKeyProvider.from_base64(key_id="export-key-1", private_key_b64=priv_b64)
    )


async def test_export_and_cli_e2e_tamper_and_gap_detection(
    client: AsyncClient,
    db_session: AsyncSession,
    admin_a_headers: dict[str, str],
    seed_data,
    tmp_path: Path,
) -> None:
    service = _test_service()
    tenant_id = UUID(TENANT_A_ID)

    await set_tenant_context(db_session, tenant_id, is_superadmin=True)
    await service.ensure_key_registered(db_session)
    await set_tenant_context(db_session, tenant_id, is_superadmin=False)

    base = datetime(2026, 12, 1, 10, 0, tzinfo=UTC)
    for i in range(1, 4):
        await service.record_evidence(
            db_session,
            tenant_id=tenant_id,
            kind="scan_completed",
            subject=f"host-{i}.pyme.es",
            observed_at=base + timedelta(minutes=i),
            valid_until=base + timedelta(days=30),
            payload={"scan_id": f"scan-{i}", "findings_count": i},
            idempotency_key=f"export-e2e:{i}",
        )

    # List endpoint
    list_resp = await client.get("/api/v1/evidence?limit=2&offset=0", headers=admin_a_headers)
    assert list_resp.status_code == 200
    list_body = list_resp.json()
    assert list_body["total"] == 3
    assert len(list_body["items"]) == 2

    # Export endpoint
    export_resp = await client.get("/api/v1/evidence/export", headers=admin_a_headers)
    assert export_resp.status_code == 200
    bundle = export_resp.json()
    assert len(bundle["records"]) == 3
    assert len(bundle["keys"]) == 1

    # Audit event recorded for export
    audit = (
        await db_session.execute(
            select(AuditEvent).where(
                AuditEvent.tenant_id == tenant_id,
                AuditEvent.action == "evidence.exported",
            )
        )
    ).scalar_one_or_none()
    assert audit is not None
    assert audit.actor_user_id == UUID(ADMIN_A_ID)

    # 1. Valid bundle passes standalone CLI
    bundle_file = tmp_path / "bundle.json"
    bundle_file.write_text(json.dumps(bundle), encoding="utf-8")
    ok_proc = subprocess.run(
        [sys.executable, str(CLI_PATH), str(bundle_file)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert ok_proc.returncode == 0, ok_proc.stderr

    # 2. Tamper one byte in payload -> CLI fails
    tampered = json.loads(json.dumps(bundle))
    tampered["records"][1]["payload"]["findings_count"] = 999
    tampered_file = tmp_path / "tampered.json"
    tampered_file.write_text(json.dumps(tampered), encoding="utf-8")
    tamper_proc = subprocess.run(
        [sys.executable, str(CLI_PATH), str(tampered_file)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert tamper_proc.returncode != 0

    # 3. Remove middle evidence record -> CLI fails (broken chain)
    gapped = json.loads(json.dumps(bundle))
    gapped["records"] = [gapped["records"][0], gapped["records"][2]]
    gapped_file = tmp_path / "gapped.json"
    gapped_file.write_text(json.dumps(gapped), encoding="utf-8")
    gap_proc = subprocess.run(
        [sys.executable, str(CLI_PATH), str(gapped_file)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert gap_proc.returncode != 0
