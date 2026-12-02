"""Change audit_events FKs from CASCADE/SET NULL to RESTRICT.

Revision ID: f16a1b2c3d4e
Revises: f15a1b2c3d4e
Create Date: 2026-12-16 12:00:00.000000

audit_events is enforced append-only via trg_audit_events_immutable (BEFORE UPDATE OR DELETE).
Previously, tenant_id had ON DELETE CASCADE and actor_user_id had ON DELETE SET NULL,
which triggered UPDATE/DELETE referential actions that always collided with the immutability
trigger. Switching both FKs to ON DELETE RESTRICT aligns the schema with the append-only
retention model: production soft-deactivates tenants and users, and any privileged offboarding
purge must follow an explicit DBA/superadmin procedure.
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "f16a1b2c3d4e"
down_revision: str | None = "f15a1b2c3d4e"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.drop_constraint("audit_events_tenant_id_fkey", "audit_events", type_="foreignkey")
    op.drop_constraint("audit_events_actor_user_id_fkey", "audit_events", type_="foreignkey")
    op.create_foreign_key(
        "audit_events_tenant_id_fkey",
        "audit_events",
        "tenants",
        ["tenant_id"],
        ["id"],
        ondelete="RESTRICT",
    )
    op.create_foreign_key(
        "audit_events_actor_user_id_fkey",
        "audit_events",
        "users",
        ["actor_user_id"],
        ["id"],
        ondelete="RESTRICT",
    )


def downgrade() -> None:
    op.drop_constraint("audit_events_tenant_id_fkey", "audit_events", type_="foreignkey")
    op.drop_constraint("audit_events_actor_user_id_fkey", "audit_events", type_="foreignkey")
    op.create_foreign_key(
        "audit_events_tenant_id_fkey",
        "audit_events",
        "tenants",
        ["tenant_id"],
        ["id"],
        ondelete="CASCADE",
    )
    op.create_foreign_key(
        "audit_events_actor_user_id_fkey",
        "audit_events",
        "users",
        ["actor_user_id"],
        ["id"],
        ondelete="SET NULL",
    )
