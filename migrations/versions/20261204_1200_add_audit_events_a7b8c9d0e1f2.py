"""Add append-only audit_events table with RLS and immutability trigger.

Revision ID: a7b8c9d0e1f2
Revises: f1a2b3c4d5e6
Create Date: 2026-12-04 12:00:00.000000
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "a7b8c9d0e1f2"
down_revision: str | None = "f1a2b3c4d5e6"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "audit_events",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("tenant_id", sa.UUID(), nullable=True),
        sa.Column("actor_user_id", sa.UUID(), nullable=True),
        sa.Column("actor_type", sa.String(length=32), nullable=False),
        sa.Column("action", sa.String(length=100), nullable=False),
        sa.Column("target_type", sa.String(length=64), nullable=False),
        sa.Column("target_id", sa.String(length=128), nullable=True),
        sa.Column(
            "metadata",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column("ip_hash", sa.String(length=64), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.CheckConstraint(
            "actor_type IN ('user', 'system', 'share_grantee')",
            name="chk_audit_events_actor_type",
        ),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["actor_user_id"], ["users.id"], ondelete="SET NULL"),
    )
    op.create_index(
        "ix_audit_events_tenant_created_at",
        "audit_events",
        ["tenant_id", sa.literal_column("created_at DESC")],
    )
    op.create_index(
        "ix_audit_events_tenant_action_created_at",
        "audit_events",
        ["tenant_id", "action", sa.literal_column("created_at DESC")],
    )

    op.execute("""
        CREATE OR REPLACE FUNCTION prevent_audit_events_mutation()
        RETURNS TRIGGER AS $$
        BEGIN
            RAISE EXCEPTION 'audit_events is append-only: % is not allowed', TG_OP;
        END;
        $$ LANGUAGE plpgsql;
    """)
    op.execute("""
        CREATE TRIGGER trg_audit_events_immutable
        BEFORE UPDATE OR DELETE ON audit_events
        FOR EACH ROW EXECUTE FUNCTION prevent_audit_events_mutation();
    """)

    op.execute("ALTER TABLE audit_events ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE audit_events FORCE ROW LEVEL SECURITY")
    op.execute("""
        CREATE POLICY rls_audit_events_select ON audit_events
        FOR SELECT
        USING (
            current_setting('app.is_superadmin', TRUE) = 'true'
            OR (
                tenant_id IS NOT NULL
                AND tenant_id::text = current_setting('app.current_tenant', TRUE)
            )
        )
    """)
    op.execute("""
        CREATE POLICY rls_audit_events_insert ON audit_events
        FOR INSERT
        WITH CHECK (
            current_setting('app.is_superadmin', TRUE) = 'true'
            OR (
                tenant_id IS NOT NULL
                AND tenant_id::text = current_setting('app.current_tenant', TRUE)
            )
        )
    """)

    op.execute("REVOKE UPDATE, DELETE ON audit_events FROM PUBLIC")
    op.execute("REVOKE UPDATE, DELETE ON audit_events FROM soc360_app")
    op.execute("GRANT SELECT, INSERT ON audit_events TO soc360_app")


def downgrade() -> None:
    op.drop_table("audit_events")
    op.execute("DROP FUNCTION IF EXISTS prevent_audit_events_mutation()")
