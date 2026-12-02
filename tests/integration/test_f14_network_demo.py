"""Integration tests for F14 network demo dataset (3 tenants, sharing, evidence, lookalike, agreement)."""

from __future__ import annotations

import pytest
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.collective_defense.models import LookalikeFinding
from app.modules.evidence.models import EvidenceRecord
from app.modules.remediation.models import RemediationAgreement
from app.modules.sharing.models import ShareGrant, TenantRelationship
from app.modules.tenants.models import Tenant
from scripts.demo_dataset import (
    DEMO_CLIENT_TENANT_ID,
    DEMO_IT_PROVIDER_TENANT_ID,
    DEMO_SUPPLIER_TENANT_ID,
    build_network_demo_dataset,
    insert_network_demo_dataset,
)

pytestmark = pytest.mark.integration


async def test_network_demo_dataset_complete_and_idempotent(db_session: AsyncSession):
    await db_session.execute(text("SET LOCAL app.is_superadmin = 'true'"))
    net = build_network_demo_dataset(client_tenant_id=DEMO_CLIENT_TENANT_ID)

    first_inserted = await insert_network_demo_dataset(db_session, net)
    await db_session.flush()
    assert first_inserted > 0

    second_inserted = await insert_network_demo_dataset(db_session, net)
    await db_session.flush()
    assert second_inserted == 0

    # 3 tenants exist
    tenants = (
        await db_session.execute(
            select(Tenant.id).where(
                Tenant.id.in_(
                    [
                        DEMO_CLIENT_TENANT_ID,
                        DEMO_SUPPLIER_TENANT_ID,
                        DEMO_IT_PROVIDER_TENANT_ID,
                    ]
                )
            )
        )
    ).scalars().all()
    assert len(tenants) == 3

    # Active relationship + share grant
    rel = (
        await db_session.execute(
            select(TenantRelationship).where(
                TenantRelationship.supplier_tenant_id == DEMO_SUPPLIER_TENANT_ID,
                TenantRelationship.customer_tenant_id == DEMO_CLIENT_TENANT_ID,
                TenantRelationship.status == "active",
            )
        )
    ).scalar_one_or_none()
    assert rel is not None

    grant = (
        await db_session.execute(
            select(ShareGrant).where(
                ShareGrant.relationship_id == rel.id,
                ShareGrant.revoked_at.is_(None),
            )
        )
    ).scalar_one_or_none()
    assert grant is not None
    assert "email_posture" in grant.scopes

    # Chained evidences exist
    ev_count = int(
        (
            await db_session.execute(
                select(func.count(EvidenceRecord.id)).where(
                    EvidenceRecord.tenant_id == DEMO_CLIENT_TENANT_ID
                )
            )
        ).scalar_one()
    )
    assert ev_count >= 2

    # Lookalike finding exists
    lookalike = (
        await db_session.execute(
            select(LookalikeFinding).where(
                LookalikeFinding.tenant_id == DEMO_SUPPLIER_TENANT_ID
            )
        )
    ).scalar_one_or_none()
    assert lookalike is not None

    # Active remediation agreement exists
    agreement = (
        await db_session.execute(
            select(RemediationAgreement).where(
                RemediationAgreement.relationship_id == rel.id,
                RemediationAgreement.status == "active",
            )
        )
    ).scalar_one_or_none()
    assert agreement is not None
