"""Add tenant_relationships and relationship_invitations tables (F06 slice a).

Revision ID: e5f6a7b8c9d0
Revises: e4f5a6b7c8d9
Create Date: 2026-12-09 12:00:00.000000
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "e5f6a7b8c9d0"
down_revision: str | None = "e4f5a6b7c8d9"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "tenant_relationships",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("supplier_tenant_id", sa.UUID(), nullable=False),
        sa.Column("customer_tenant_id", sa.UUID(), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False, server_default="active"),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column("activated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_by_tenant_id", sa.UUID(), nullable=True),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(["supplier_tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["customer_tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["revoked_by_tenant_id"], ["tenants.id"], ondelete="SET NULL"),
        sa.CheckConstraint(
            "status IN ('pending', 'active', 'revoked')",
            name="chk_tenant_relationships_status",
        ),
        sa.CheckConstraint(
            "supplier_tenant_id <> customer_tenant_id",
            name="chk_tenant_relationships_distinct_tenants",
        ),
    )
    op.create_index(
        "uq_tenant_relationships_active_pair",
        "tenant_relationships",
        ["supplier_tenant_id", "customer_tenant_id"],
        unique=True,
        postgresql_where=sa.text("status <> 'revoked'"),
    )
    op.create_index(
        "ix_tenant_relationships_customer_status",
        "tenant_relationships",
        ["customer_tenant_id", "status"],
    )

    op.execute("ALTER TABLE tenant_relationships ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE tenant_relationships FORCE ROW LEVEL SECURITY")
    op.execute("""
        CREATE POLICY rls_tenant_relationships_access ON tenant_relationships
        FOR ALL
        USING (
            current_setting('app.is_superadmin', TRUE) = 'true'
            OR supplier_tenant_id::text = current_setting('app.current_tenant', TRUE)
            OR customer_tenant_id::text = current_setting('app.current_tenant', TRUE)
        )
        WITH CHECK (
            current_setting('app.is_superadmin', TRUE) = 'true'
            OR supplier_tenant_id::text = current_setting('app.current_tenant', TRUE)
            OR customer_tenant_id::text = current_setting('app.current_tenant', TRUE)
        )
    """)
    op.execute("GRANT SELECT, INSERT, UPDATE ON tenant_relationships TO soc360_app")

    op.create_table(
        "relationship_invitations",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("created_by_tenant_id", sa.UUID(), nullable=False),
        sa.Column("direction", sa.String(length=16), nullable=False),
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("used_by_tenant_id", sa.UUID(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("token_hash", name="uq_relationship_invitations_token_hash"),
        sa.ForeignKeyConstraint(["created_by_tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["used_by_tenant_id"], ["tenants.id"], ondelete="SET NULL"),
        sa.CheckConstraint(
            "direction IN ('as_supplier', 'as_customer')",
            name="chk_relationship_invitations_direction",
        ),
    )

    op.execute("ALTER TABLE relationship_invitations ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE relationship_invitations FORCE ROW LEVEL SECURITY")
    op.execute("""
        CREATE POLICY rls_relationship_invitations_select ON relationship_invitations
        FOR SELECT
        USING (
            current_setting('app.is_superadmin', TRUE) = 'true'
            OR created_by_tenant_id::text = current_setting('app.current_tenant', TRUE)
            OR used_by_tenant_id::text = current_setting('app.current_tenant', TRUE)
        )
    """)
    op.execute("""
        CREATE POLICY rls_relationship_invitations_write ON relationship_invitations
        FOR INSERT
        WITH CHECK (
            current_setting('app.is_superadmin', TRUE) = 'true'
            OR created_by_tenant_id::text = current_setting('app.current_tenant', TRUE)
        )
    """)
    op.execute("""
        CREATE POLICY rls_relationship_invitations_update ON relationship_invitations
        FOR UPDATE
        USING (
            current_setting('app.is_superadmin', TRUE) = 'true'
            OR created_by_tenant_id::text = current_setting('app.current_tenant', TRUE)
        )
        WITH CHECK (
            current_setting('app.is_superadmin', TRUE) = 'true'
            OR created_by_tenant_id::text = current_setting('app.current_tenant', TRUE)
        )
    """)
    op.execute("GRANT SELECT, INSERT, UPDATE ON relationship_invitations TO soc360_app")


def downgrade() -> None:
    op.execute("DROP POLICY IF EXISTS rls_relationship_invitations_update ON relationship_invitations")
    op.execute("DROP POLICY IF EXISTS rls_relationship_invitations_write ON relationship_invitations")
    op.execute("DROP POLICY IF EXISTS rls_relationship_invitations_select ON relationship_invitations")
    op.drop_table("relationship_invitations")

    op.execute("DROP POLICY IF EXISTS rls_tenant_relationships_access ON tenant_relationships")
    op.drop_index("ix_tenant_relationships_customer_status", table_name="tenant_relationships")
    op.drop_index("uq_tenant_relationships_active_pair", table_name="tenant_relationships")
    op.drop_table("tenant_relationships")
