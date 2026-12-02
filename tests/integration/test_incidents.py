"""RED-first integration tests for F08b declared incidents and orientative deadlines."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import set_tenant_context
from app.modules.audit.models import AuditEvent
from app.modules.sharing.models import ShareGrant, TenantRelationship
from tests.conftest import TENANT_A_ID, TENANT_B_ID

pytestmark = pytest.mark.integration


async def test_t4_declare_incident_rbac_deadlines_notifications_and_close(
    client: AsyncClient,
    db_session: AsyncSession,
    seed_data: dict,
    admin_a_headers: dict[str, str],
    analyst_a_headers: dict[str, str],
    admin_b_headers: dict[str, str],
) -> None:
    admin_a = seed_data["admin_a"]

    # Connect Tenant A (supplier) -> Tenant B (customer) with any active scope
    await set_tenant_context(db_session, TENANT_A_ID, is_superadmin=False)
    rel = TenantRelationship(
        supplier_tenant_id=TENANT_A_ID,
        customer_tenant_id=TENANT_B_ID,
        status="active",
        activated_at=datetime.now(UTC),
    )
    db_session.add(rel)
    await db_session.flush()
    grant = ShareGrant(
        relationship_id=rel.id,
        scopes=["email_posture"],
        created_by_user_id=admin_a.id,
    )
    db_session.add(grant)
    await db_session.commit()

    # Non-admin (analyst) cannot declare an incident
    forbidden_resp = await client.post(
        "/api/v1/incidents",
        headers=analyst_a_headers,
        json={
            "category": "data_breach",
            "affects_personal_data": True,
            "chile_applies": False,
            "summary_for_customers": "Acceso no autorizado detectado en servidor de correo.",
        },
    )
    assert forbidden_resp.status_code == 403

    # Admin declares an incident
    create_resp = await client.post(
        "/api/v1/incidents",
        headers=admin_a_headers,
        json={
            "category": "data_breach",
            "affects_personal_data": True,
            "chile_applies": True,
            "summary_for_customers": "Acceso no autorizado detectado y contenido.",
        },
    )
    assert create_resp.status_code == 201
    data = create_resp.json()
    incident_id = data["id"]
    assert data["status"] == "open"
    assert data["affects_personal_data"] is True

    # Deadlines calculated from declared_at: RGPD 72h + NIS2 (24h, 72h, 1m) + Chile (3h, 72h)
    deadline_keys = {d["key"] for d in data["deadlines"]}
    assert {
        "rgpd_aepd_72h",
        "nis2_early_24h",
        "nis2_notification_72h",
        "nis2_final_1m",
        "cl_anci_3h",
        "cl_anci_72h",
    }.issubset(deadline_keys)

    # Customer B received a notification
    b_notif_resp = await client.get("/api/v1/notifications", headers=admin_b_headers)
    assert b_notif_resp.status_code == 200
    assert b_notif_resp.json()["total"] == 1
    assert b_notif_resp.json()["items"][0]["kind"] == "incident_declared"

    # Tenant B cannot view or close Tenant A's incident
    b_get = await client.get(f"/api/v1/incidents/{incident_id}", headers=admin_b_headers)
    assert b_get.status_code == 404

    # Close incident (declared by mistake -> never deleted, notifies customers)
    close_resp = await client.post(
        f"/api/v1/incidents/{incident_id}/close",
        headers=admin_a_headers,
        json={"reason": "Declarado por error durante simulacro interno."},
    )
    assert close_resp.status_code == 200
    assert close_resp.json()["status"] == "closed"
    assert (
        close_resp.json()["closed_reason"]
        == "Declarado por error durante simulacro interno."
    )

    b_notif_after = await client.get("/api/v1/notifications", headers=admin_b_headers)
    assert b_notif_after.json()["total"] == 2
    kinds = {item["kind"] for item in b_notif_after.json()["items"]}
    assert kinds == {"incident_declared", "incident_closed"}

    # F01 audit events recorded for declare & close
    await set_tenant_context(db_session, TENANT_A_ID, is_superadmin=False)
    audit_actions = set(
        (
            await db_session.execute(
                select(AuditEvent.action).where(
                    AuditEvent.target_id == incident_id
                )
            )
        )
        .scalars()
        .all()
    )
    assert {"incident.declared", "incident.closed"}.issubset(audit_actions)
