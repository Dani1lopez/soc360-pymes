"""Integration tests for F12 declarations, questionnaire lifecycle, export, and RLS."""

from __future__ import annotations

import base64
import io
from uuid import UUID

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import (
    Encoding,
    NoEncryption,
    PrivateFormat,
)
from httpx import AsyncClient
from openpyxl import load_workbook
from pydantic import SecretStr
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.database import set_tenant_context
from app.modules.audit.models import AuditEvent
from app.modules.evidence.models import EvidenceRecord
from app.modules.evidence.service import EvidenceService
from app.modules.questionnaires.service import process_questionnaire
from tests.conftest import TENANT_A_ID

pytestmark = pytest.mark.integration


@pytest.fixture(autouse=True)
async def _configure_signing_key(monkeypatch, db_session: AsyncSession):
    priv = Ed25519PrivateKey.generate()
    priv_b64 = base64.b64encode(
        priv.private_bytes(Encoding.Raw, PrivateFormat.Raw, NoEncryption())
    ).decode("ascii")
    monkeypatch.setattr(settings, "EVIDENCE_SIGNING_KEY_ID", "test-f12-key")
    monkeypatch.setattr(
        settings, "EVIDENCE_SIGNING_PRIVATE_KEY", SecretStr(priv_b64)
    )
    await db_session.execute(text("SET LOCAL app.is_superadmin = 'true'"))
    svc = EvidenceService.from_settings()
    await svc.ensure_key_registered(db_session)
    await db_session.execute(text("SET LOCAL app.is_superadmin = 'false'"))
    await db_session.execute(text("SET LOCAL app.current_tenant = ''"))


class TestControlsAndQuestionnairesFlow:
    async def test_declare_control_creates_self_declaration_evidence(
        self,
        client: AsyncClient,
        db_session: AsyncSession,
        admin_a_headers: dict[str, str],
        seed_data: dict,
    ):
        resp = await client.post(
            "/api/v1/controls/ctrl-mfa-access/declare",
            headers=admin_a_headers,
            json={
                "statement": "Usamos MFA obligatorio en Microsoft 365 y panel de administración.",
                "valid_days": 180,
            },
        )
        assert resp.status_code == 200, resp.text
        data = resp.json()
        assert data["badge_label"] == "Declarado"
        assert data["evidence_id"] is not None

        await set_tenant_context(db_session, UUID(TENANT_A_ID), False)
        ev = await db_session.get(EvidenceRecord, UUID(data["evidence_id"]))
        assert ev is not None
        assert ev.kind == "self_declaration"
        assert ev.payload["declaration_type"] == "self_declaration"

    async def test_upload_process_approve_export_and_tenant_isolation(
        self,
        client: AsyncClient,
        db_session: AsyncSession,
        admin_a_headers: dict[str, str],
        admin_b_headers: dict[str, str],
        seed_data: dict,
    ):
        # First declare MFA twice; only the latest active declaration should be cited
        decl_old = await client.post(
            "/api/v1/controls/ctrl-mfa-access/declare",
            headers=admin_a_headers,
            json={"statement": "MFA antiguo en prueba.", "valid_days": 365},
        )
        assert decl_old.status_code == 200
        old_ev_id = decl_old.json()["evidence_id"]

        decl_resp = await client.post(
            "/api/v1/controls/ctrl-mfa-access/declare",
            headers=admin_a_headers,
            json={"statement": "MFA activo en correo corporativo.", "valid_days": 365},
        )
        assert decl_resp.status_code == 200
        active_ev_id = decl_resp.json()["evidence_id"]

        csv_bytes = (
            "Pregunta\n"
            "¿Utilizan MFA en el acceso?\n"
            "¿Disponen de certificación espacial?\n"
        ).encode("utf-8")

        up_resp = await client.post(
            "/api/v1/questionnaires",
            headers=admin_a_headers,
            files={"file": ("cliente.csv", csv_bytes, "text/csv")},
            data={"name": "Cuestionario Cliente ACME"},
        )
        assert up_resp.status_code == 201, up_resp.text
        q_id = up_resp.json()["id"]

        # Approving before processing must fail with 400
        pre_detail = await client.get(
            f"/api/v1/questionnaires/{q_id}", headers=admin_a_headers
        )
        pre_items = pre_detail.json()["items"]
        empty_app = await client.patch(
            f"/api/v1/questionnaires/{q_id}/items/{pre_items[0]['id']}",
            headers=admin_a_headers,
            json={"action": "approve"},
        )
        assert empty_app.status_code == 400

        proc_resp = await client.post(
            f"/api/v1/questionnaires/{q_id}/process",
            headers=admin_a_headers,
        )
        assert proc_resp.status_code == 202, proc_resp.text
        assert proc_resp.json()["status"] == "processing"

        await set_tenant_context(db_session, UUID(TENANT_A_ID), False)
        await process_questionnaire(
            db_session,
            questionnaire_id=UUID(q_id),
            tenant_id=UUID(TENANT_A_ID),
        )

        detail_resp = await client.get(
            f"/api/v1/questionnaires/{q_id}",
            headers=admin_a_headers,
        )
        assert detail_resp.status_code == 200
        assert detail_resp.json()["questionnaire"]["status"] == "ready"
        items = detail_resp.json()["items"]
        assert len(items) == 2
        assert active_ev_id in items[0]["evidence_ids"]
        assert old_ev_id not in items[0]["evidence_ids"]

        # Tenant B cannot read or export Tenant A's questionnaire (RLS isolation)
        b_detail = await client.get(
            f"/api/v1/questionnaires/{q_id}",
            headers=admin_b_headers,
        )
        assert b_detail.status_code == 404

        # Approve only item 0; leave item 1 in 'draft'
        app_resp = await client.patch(
            f"/api/v1/questionnaires/{q_id}/items/{items[0]['id']}",
            headers=admin_a_headers,
            json={"action": "approve"},
        )
        assert app_resp.status_code == 200
        assert app_resp.json()["approval_status"] == "approved"

        exp_resp = await client.get(
            f"/api/v1/questionnaires/{q_id}/export",
            headers=admin_a_headers,
        )
        assert exp_resp.status_code == 200
        wb = load_workbook(io.BytesIO(exp_resp.content), read_only=True, data_only=True)
        ws = wb.active
        assert ws is not None
        exported_rows = list(ws.iter_rows(values_only=True))
        wb.close()
        # Header + 1 approved item (draft item excluded)
        assert len(exported_rows) == 2
        assert exported_rows[1][0] == "¿Utilizan MFA en el acceso?"
        assert "/verificar?id=" in str(exported_rows[1][4])

        # Verify audit events recorded
        await set_tenant_context(db_session, UUID(TENANT_A_ID), False)
        audits = (
            await db_session.execute(
                select(AuditEvent.action).where(AuditEvent.tenant_id == UUID(TENANT_A_ID))
            )
        ).scalars().all()
        assert "questionnaire.item_approved" in audits
        assert "questionnaire.exported" in audits

        # Verify self_declaration evidence was appended to the F05 transparency log
        from app.modules.transparency.models import TransparencyLeaf

        await set_tenant_context(db_session, None, is_superadmin=True)
        leaf = (
            await db_session.execute(
                select(TransparencyLeaf).where(
                    TransparencyLeaf.evidence_id == UUID(active_ev_id)
                )
            )
        ).scalar_one_or_none()
        assert leaf is not None

        # Whitespace-only declaration statement is rejected (422)
        bad_decl = await client.post(
            "/api/v1/controls/ctrl-mfa-access/declare",
            headers=admin_a_headers,
            json={"statement": "          ", "valid_days": 365},
        )
        assert bad_decl.status_code == 422
