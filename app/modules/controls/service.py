"""Business logic for F12 controls catalog and tenant self-declarations."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from fastapi import HTTPException, status
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import set_tenant_context
from app.modules.audit.service import AuditActor, record_audit_event
from app.modules.controls.models import Control, ControlDeclaration
from app.modules.controls.schemas import ControlDeclarationOut
from app.modules.evidence.service import EvidenceService
from app.modules.transparency.service import TransparencyService


async def list_controls(
    db: AsyncSession,
    *,
    q: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[Control], int]:
    stmt = select(Control)
    count_stmt = select(func.count(Control.id))
    if q and q.strip():
        escaped = q.strip().lower().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        needle = f"%{escaped}%"
        cond = func.lower(Control.title_es).like(needle, escape="\\") | func.lower(
            Control.description_es
        ).like(needle, escape="\\")
        stmt = stmt.where(cond)
        count_stmt = count_stmt.where(cond)
    total = int((await db.execute(count_stmt)).scalar_one())
    rows = (
        await db.execute(stmt.order_by(Control.id.asc()).limit(limit).offset(offset))
    ).scalars().all()
    return list(rows), total


async def declare_control(
    db: AsyncSession,
    *,
    tenant_id: UUID,
    user_id: UUID,
    control_id: str,
    statement: str,
    valid_days: int = 365,
    ip: str | None = None,
) -> ControlDeclarationOut:
    control = await db.get(Control, control_id)
    if control is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Control no encontrado",
        )
    if not control.declarable:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Este control requiere evidencia técnica y no admite autodeclaración",
        )

    now = datetime.now(UTC)
    valid_until = now + timedelta(days=valid_days)

    # Supersede previous active declaration for the same tenant+control
    await db.execute(
        update(ControlDeclaration)
        .where(
            ControlDeclaration.tenant_id == tenant_id,
            ControlDeclaration.control_id == control_id,
            ControlDeclaration.status == "active",
        )
        .values(status="superseded")
    )

    declaration_id = uuid4()
    evidence_service = EvidenceService.from_settings()
    evidence = await evidence_service.record_evidence(
        db,
        tenant_id=tenant_id,
        kind="self_declaration",
        subject=f"control:{control_id}",
        observed_at=now,
        valid_until=valid_until,
        payload={
            "control_id": control_id,
            "control_title_es": control.title_es,
            "declaration_type": "self_declaration",
            "verification_note": "Declarado por el cliente (no verificado técnicamente)",
            "statement": statement.strip(),
            "declared_by_user_id": str(user_id),
        },
        idempotency_key=f"self_declaration:{tenant_id}:{control_id}:{declaration_id}",
    )

    declaration = ControlDeclaration(
        id=declaration_id,
        tenant_id=tenant_id,
        control_id=control_id,
        statement=statement.strip(),
        status="active",
        declared_by_user_id=user_id,
        evidence_id=evidence.id,
        declared_at=now,
        valid_until=valid_until,
    )
    db.add(declaration)
    await db.flush()

    await record_audit_event(
        db,
        action="control.declared",
        target_type="control_declaration",
        target_id=declaration.id,
        actor=AuditActor(actor_type="user", user_id=user_id, tenant_id=tenant_id),
        metadata={"control_id": control_id, "evidence_id": str(evidence.id)},
        ip=ip,
    )
    # Append self_declaration evidence to the public F05 transparency Merkle log.
    await set_tenant_context(db, None, is_superadmin=True)
    try:
        await TransparencyService().append_leaf(
            db, record_hash=evidence.record_hash, evidence_id=evidence.id
        )
    finally:
        await set_tenant_context(db, tenant_id, is_superadmin=False)
    await db.commit()
    return ControlDeclarationOut(
        id=declaration.id,
        tenant_id=declaration.tenant_id,
        control_id=declaration.control_id,
        statement=declaration.statement,
        status=declaration.status,
        evidence_id=declaration.evidence_id,
        badge_label="Declarado",
        declared_at=declaration.declared_at,
        valid_until=declaration.valid_until,
    )


async def list_declarations(
    db: AsyncSession,
    *,
    tenant_id: UUID,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[ControlDeclarationOut], int]:
    total = int(
        (
            await db.execute(
                select(func.count(ControlDeclaration.id)).where(
                    ControlDeclaration.tenant_id == tenant_id,
                    ControlDeclaration.status == "active",
                )
            )
        ).scalar_one()
    )
    rows = (
        await db.execute(
            select(ControlDeclaration)
            .where(
                ControlDeclaration.tenant_id == tenant_id,
                ControlDeclaration.status == "active",
            )
            .order_by(ControlDeclaration.declared_at.desc())
            .limit(limit)
            .offset(offset)
        )
    ).scalars().all()
    items = [
        ControlDeclarationOut(
            id=r.id,
            tenant_id=r.tenant_id,
            control_id=r.control_id,
            statement=r.statement,
            status=r.status,
            evidence_id=r.evidence_id,
            badge_label="Declarado",
            declared_at=r.declared_at,
            valid_until=r.valid_until,
        )
        for r in rows
    ]
    return items, total
