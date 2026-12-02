"""Add F10 remediation agreements, exclusions, and disputes tables.

Revision ID: f10a1b2c3d4e
Revises: e5f6a7b8c9d1
Create Date: 2026-12-12 12:00:00.000000
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "f10a1b2c3d4e"
down_revision: str | None = "e5f6a7b8c9d1"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "remediation_agreements",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("relationship_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("supplier_tenant_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("customer_tenant_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("proposed_by_tenant_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("accepted_by_tenant_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("rules", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("effective_from", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "status", sa.String(length=16), nullable=False, server_default="proposed"
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column("accepted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(
            ["relationship_id"], ["tenant_relationships.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["supplier_tenant_id"], ["tenants.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["customer_tenant_id"], ["tenants.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["proposed_by_tenant_id"], ["tenants.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["accepted_by_tenant_id"], ["tenants.id"], ondelete="SET NULL"
        ),
        sa.CheckConstraint(
            "status IN ('proposed', 'active', 'superseded', 'rejected')",
            name="chk_remediation_agreements_status",
        ),
        sa.CheckConstraint(
            "supplier_tenant_id <> customer_tenant_id",
            name="chk_remediation_agreements_distinct_tenants",
        ),
    )
    op.create_index(
        "uq_remediation_agreements_active_rel",
        "remediation_agreements",
        ["relationship_id"],
        unique=True,
        postgresql_where=sa.text("status = 'active'"),
    )
    op.create_index(
        "ix_remediation_agreements_rel_status",
        "remediation_agreements",
        ["relationship_id", "status"],
    )
    op.create_index(
        "ix_remediation_agreements_supplier",
        "remediation_agreements",
        ["supplier_tenant_id"],
    )
    op.create_index(
        "ix_remediation_agreements_customer",
        "remediation_agreements",
        ["customer_tenant_id"],
    )

    op.execute("ALTER TABLE remediation_agreements ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE remediation_agreements FORCE ROW LEVEL SECURITY")
    op.execute("""
        CREATE POLICY rls_remediation_agreements_access ON remediation_agreements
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
    op.execute("GRANT SELECT, INSERT, UPDATE ON remediation_agreements TO soc360_app")

    op.create_table(
        "remediation_exclusions",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("supplier_tenant_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("vulnerability_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("status_at_exclusion", sa.String(length=24), nullable=False),
        sa.Column("category", sa.String(length=24), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("created_by_user_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(
            ["supplier_tenant_id"], ["tenants.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["vulnerability_id"], ["vulnerabilities.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["created_by_user_id"], ["users.id"], ondelete="SET NULL"
        ),
        sa.CheckConstraint(
            "status_at_exclusion IN ('accepted_risk', 'false_positive')",
            name="chk_remediation_exclusions_status",
        ),
        sa.UniqueConstraint(
            "supplier_tenant_id",
            "vulnerability_id",
            name="uq_remediation_exclusions_tenant_vuln",
        ),
    )
    op.create_index(
        "ix_remediation_exclusions_supplier",
        "remediation_exclusions",
        ["supplier_tenant_id"],
    )

    op.execute("ALTER TABLE remediation_exclusions ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE remediation_exclusions FORCE ROW LEVEL SECURITY")
    op.execute("""
        CREATE POLICY rls_remediation_exclusions_tenant ON remediation_exclusions
        FOR ALL
        USING (
            current_setting('app.is_superadmin', TRUE) = 'true'
            OR supplier_tenant_id::text = current_setting('app.current_tenant', TRUE)
        )
        WITH CHECK (
            current_setting('app.is_superadmin', TRUE) = 'true'
            OR supplier_tenant_id::text = current_setting('app.current_tenant', TRUE)
        )
    """)
    op.execute("GRANT SELECT, INSERT, UPDATE ON remediation_exclusions TO soc360_app")

    op.create_table(
        "remediation_disputes",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("relationship_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("exclusion_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("supplier_tenant_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("customer_tenant_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("comment", sa.Text(), nullable=False),
        sa.Column(
            "status", sa.String(length=16), nullable=False, server_default="disputed"
        ),
        sa.Column("created_by_user_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(
            ["relationship_id"], ["tenant_relationships.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["exclusion_id"], ["remediation_exclusions.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["supplier_tenant_id"], ["tenants.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["customer_tenant_id"], ["tenants.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["created_by_user_id"], ["users.id"], ondelete="SET NULL"
        ),
        sa.CheckConstraint(
            "status IN ('disputed')",
            name="chk_remediation_disputes_status",
        ),
        sa.UniqueConstraint(
            "relationship_id",
            "exclusion_id",
            name="uq_remediation_disputes_rel_exclusion",
        ),
    )
    op.create_index(
        "ix_remediation_disputes_rel",
        "remediation_disputes",
        ["relationship_id"],
    )

    op.execute("ALTER TABLE remediation_disputes ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE remediation_disputes FORCE ROW LEVEL SECURITY")
    op.execute("""
        CREATE POLICY rls_remediation_disputes_access ON remediation_disputes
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
    op.execute("GRANT SELECT, INSERT, UPDATE ON remediation_disputes TO soc360_app")


def downgrade() -> None:
    op.execute("DROP POLICY IF EXISTS rls_remediation_disputes_access ON remediation_disputes")
    op.drop_index("ix_remediation_disputes_rel", table_name="remediation_disputes")
    op.drop_table("remediation_disputes")

    op.execute("DROP POLICY IF EXISTS rls_remediation_exclusions_tenant ON remediation_exclusions")
    op.drop_index("ix_remediation_exclusions_supplier", table_name="remediation_exclusions")
    op.drop_table("remediation_exclusions")

    op.execute("DROP POLICY IF EXISTS rls_remediation_agreements_access ON remediation_agreements")
    op.drop_index("ix_remediation_agreements_customer", table_name="remediation_agreements")
    op.drop_index("ix_remediation_agreements_supplier", table_name="remediation_agreements")
    op.drop_index("ix_remediation_agreements_rel_status", table_name="remediation_agreements")
    op.drop_index("uq_remediation_agreements_active_rel", table_name="remediation_agreements")
    op.drop_table("remediation_agreements")
