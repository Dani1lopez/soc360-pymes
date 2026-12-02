"""Add collective defense tables (lookalike_findings, verified_ibans, fraud_indicators) (F09).

Revision ID: c3d4e5f6a7b9
Revises: b2c3d4e5f6a8
Create Date: 2026-12-11 12:00:00.000000
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "c3d4e5f6a7b9"
down_revision: str | None = "b2c3d4e5f6a8"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "lookalike_findings",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("base_domain", sa.String(length=253), nullable=False),
        sa.Column("candidate", sa.String(length=253), nullable=False),
        sa.Column("technique", sa.String(length=32), nullable=False),
        sa.Column("has_mx", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("has_a", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("source", sa.String(length=16), nullable=False, server_default="dns"),
        sa.Column(
            "first_seen",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column(
            "last_seen",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column("status", sa.String(length=16), nullable=False, server_default="new"),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.CheckConstraint(
            "status IN ('new', 'dismissed', 'reported', 'own_defensive')",
            name="chk_lookalike_findings_status",
        ),
        sa.CheckConstraint(
            "source IN ('dns', 'ct_log', 'both')",
            name="chk_lookalike_findings_source",
        ),
        sa.UniqueConstraint(
            "tenant_id",
            "base_domain",
            "candidate",
            name="uq_lookalike_findings_tenant_base_candidate",
        ),
    )
    op.create_index(
        "ix_lookalike_findings_tenant_status_last_seen",
        "lookalike_findings",
        ["tenant_id", "status", "last_seen"],
    )

    op.create_table(
        "verified_ibans",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("iban_hmac", sa.String(length=64), nullable=False),
        sa.Column("key_version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("last4", sa.String(length=4), nullable=False),
        sa.Column("country_code", sa.String(length=2), nullable=False),
        sa.Column("label", sa.String(length=100), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column("retired_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "tenant_id",
            "iban_hmac",
            "key_version",
            name="uq_verified_ibans_tenant_hmac_version",
        ),
    )
    op.create_index(
        "ix_verified_ibans_tenant_retired",
        "verified_ibans",
        ["tenant_id", "retired_at"],
    )

    op.create_table(
        "fraud_indicators",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("kind", sa.String(length=16), nullable=False),
        sa.Column("value", sa.String(length=253), nullable=False),
        sa.Column("reported_by_tenant_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("target_tenant_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("weight", sa.Float(), nullable=False, server_default="0.1"),
        sa.Column(
            "status", sa.String(length=16), nullable=False, server_default="suspected"
        ),
        sa.Column("dispute_reason", sa.Text(), nullable=True),
        sa.Column("disputed_by_tenant_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("disputed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["reported_by_tenant_id"], ["tenants.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["target_tenant_id"], ["tenants.id"], ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(
            ["disputed_by_tenant_id"], ["tenants.id"], ondelete="SET NULL"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.CheckConstraint(
            "kind IN ('domain', 'iban_hmac')",
            name="chk_fraud_indicators_kind",
        ),
        sa.CheckConstraint(
            "status IN ('suspected', 'disputed', 'dismissed')",
            name="chk_fraud_indicators_status",
        ),
    )
    op.create_index(
        "ix_fraud_indicators_kind_value_status",
        "fraud_indicators",
        ["kind", "value", "status"],
    )
    op.create_index(
        "ix_fraud_indicators_status_expires",
        "fraud_indicators",
        ["status", "expires_at"],
    )
    op.create_index(
        "ix_fraud_indicators_reporter_created",
        "fraud_indicators",
        ["reported_by_tenant_id", "created_at"],
    )

    # RLS for tenant-scoped tables: lookalike_findings and verified_ibans
    for table in ("lookalike_findings", "verified_ibans"):
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(
            f"""
            CREATE POLICY {table}_tenant_isolation ON {table}
            FOR ALL
            USING (
                current_setting('app.is_superadmin', true) = 'true'
                OR tenant_id::text = current_setting('app.current_tenant', true)
            )
            WITH CHECK (
                current_setting('app.is_superadmin', true) = 'true'
                OR tenant_id::text = current_setting('app.current_tenant', true)
            )
            """
        )
        op.execute(f"GRANT SELECT, INSERT, UPDATE ON {table} TO soc360_app")

    # RLS for fraud_indicators: superadmin, reporter, target, or direct active relationship
    op.execute("ALTER TABLE fraud_indicators ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE fraud_indicators FORCE ROW LEVEL SECURITY")
    op.execute(
        """
        CREATE POLICY fraud_indicators_visibility ON fraud_indicators
        FOR ALL
        USING (
            current_setting('app.is_superadmin', true) = 'true'
            OR reported_by_tenant_id::text = current_setting('app.current_tenant', true)
            OR target_tenant_id::text = current_setting('app.current_tenant', true)
            OR EXISTS (
                SELECT 1
                FROM tenant_relationships tr
                WHERE tr.status = 'active'
                  AND (
                    (
                        fraud_indicators.target_tenant_id IS NOT NULL
                        AND (
                            (tr.supplier_tenant_id = fraud_indicators.target_tenant_id
                             AND tr.customer_tenant_id::text = current_setting('app.current_tenant', true))
                            OR
                            (tr.customer_tenant_id = fraud_indicators.target_tenant_id
                             AND tr.supplier_tenant_id::text = current_setting('app.current_tenant', true))
                        )
                    )
                    OR (
                        fraud_indicators.target_tenant_id IS NULL
                        AND (
                            (tr.supplier_tenant_id = fraud_indicators.reported_by_tenant_id
                             AND tr.customer_tenant_id::text = current_setting('app.current_tenant', true))
                            OR
                            (tr.customer_tenant_id = fraud_indicators.reported_by_tenant_id
                             AND tr.supplier_tenant_id::text = current_setting('app.current_tenant', true))
                        )
                    )
                  )
            )
        )
        WITH CHECK (
            current_setting('app.is_superadmin', true) = 'true'
            OR reported_by_tenant_id::text = current_setting('app.current_tenant', true)
            OR target_tenant_id::text = current_setting('app.current_tenant', true)
        )
        """
    )
    op.execute("GRANT SELECT, INSERT, UPDATE ON fraud_indicators TO soc360_app")


def downgrade() -> None:
    op.execute("DROP POLICY IF EXISTS fraud_indicators_visibility ON fraud_indicators")
    op.execute("DROP POLICY IF EXISTS verified_ibans_tenant_isolation ON verified_ibans")
    op.execute(
        "DROP POLICY IF EXISTS lookalike_findings_tenant_isolation ON lookalike_findings"
    )
    op.drop_index("ix_fraud_indicators_reporter_created", table_name="fraud_indicators")
    op.drop_index("ix_fraud_indicators_status_expires", table_name="fraud_indicators")
    op.drop_index("ix_fraud_indicators_kind_value_status", table_name="fraud_indicators")
    op.drop_table("fraud_indicators")

    op.drop_index("ix_verified_ibans_tenant_retired", table_name="verified_ibans")
    op.drop_table("verified_ibans")

    op.drop_index(
        "ix_lookalike_findings_tenant_status_last_seen",
        table_name="lookalike_findings",
    )
    op.drop_table("lookalike_findings")
