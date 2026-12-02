"""Add share_grants and shared_profile_items with cross-tenant RLS (F06 slice b).

Revision ID: f6a7b8c9d0e1
Revises: e5f6a7b8c9d0
Create Date: 2026-12-09 13:00:00.000000
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "f6a7b8c9d0e1"
down_revision: str | None = "e5f6a7b8c9d0"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_ALLOWED_SCOPES_SQL = (
    "ARRAY['email_posture', 'vulnerability_summary', 'kev_exposure', "
    "'scan_activity', 'ownership', 'impersonation_alerts', 'remediation_metrics']::text[]"
)


def upgrade() -> None:
    op.create_table(
        "share_grants",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("relationship_id", sa.UUID(), nullable=False),
        sa.Column("scopes", postgresql.ARRAY(sa.Text()), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_by_user_id", sa.UUID(), nullable=True),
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
        sa.ForeignKeyConstraint(["created_by_user_id"], ["users.id"], ondelete="SET NULL"),
        sa.CheckConstraint(
            f"cardinality(scopes) > 0 AND scopes <@ {_ALLOWED_SCOPES_SQL}",
            name="chk_share_grants_scopes",
        ),
    )
    op.create_index(
        "ix_share_grants_relationship_active",
        "share_grants",
        ["relationship_id"],
        postgresql_where=sa.text("revoked_at IS NULL"),
    )

    op.execute("ALTER TABLE share_grants ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE share_grants FORCE ROW LEVEL SECURITY")
    op.execute("""
        CREATE POLICY rls_share_grants_select ON share_grants
        FOR SELECT
        USING (
            current_setting('app.is_superadmin', TRUE) = 'true'
            OR EXISTS (
                SELECT 1
                FROM tenant_relationships tr
                WHERE tr.id = share_grants.relationship_id
                  AND (
                      tr.supplier_tenant_id::text = current_setting('app.current_tenant', TRUE)
                      OR tr.customer_tenant_id::text = current_setting('app.current_tenant', TRUE)
                  )
            )
        )
    """)
    op.execute("""
        CREATE POLICY rls_share_grants_insert ON share_grants
        FOR INSERT
        WITH CHECK (
            current_setting('app.is_superadmin', TRUE) = 'true'
            OR EXISTS (
                SELECT 1
                FROM tenant_relationships tr
                WHERE tr.id = share_grants.relationship_id
                  AND tr.supplier_tenant_id::text = current_setting('app.current_tenant', TRUE)
            )
        )
    """)
    op.execute("""
        CREATE POLICY rls_share_grants_update ON share_grants
        FOR UPDATE
        USING (
            current_setting('app.is_superadmin', TRUE) = 'true'
            OR EXISTS (
                SELECT 1
                FROM tenant_relationships tr
                WHERE tr.id = share_grants.relationship_id
                  AND tr.supplier_tenant_id::text = current_setting('app.current_tenant', TRUE)
            )
        )
        WITH CHECK (
            current_setting('app.is_superadmin', TRUE) = 'true'
            OR EXISTS (
                SELECT 1
                FROM tenant_relationships tr
                WHERE tr.id = share_grants.relationship_id
                  AND tr.supplier_tenant_id::text = current_setting('app.current_tenant', TRUE)
            )
        )
    """)
    op.execute("GRANT SELECT, INSERT, UPDATE ON share_grants TO soc360_app")

    op.create_table(
        "shared_profile_items",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("supplier_tenant_id", sa.UUID(), nullable=False),
        sa.Column("scope", sa.Text(), nullable=False),
        sa.Column("summary", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("evidence_id", sa.UUID(), nullable=True),
        sa.Column("record_hash", sa.String(length=64), nullable=True),
        sa.Column("observed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("valid_until", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(["supplier_tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["evidence_id"], ["evidence_records.id"], ondelete="SET NULL"),
        sa.UniqueConstraint(
            "supplier_tenant_id", "scope", name="uq_shared_profile_items_supplier_scope"
        ),
        sa.CheckConstraint(
            f"ARRAY[scope]::text[] <@ {_ALLOWED_SCOPES_SQL}",
            name="chk_shared_profile_items_scope",
        ),
    )
    op.create_index(
        "ix_shared_profile_items_supplier_scope",
        "shared_profile_items",
        ["supplier_tenant_id", "scope"],
    )

    op.execute("""
        CREATE OR REPLACE FUNCTION is_tenant_active(p_tenant_id uuid)
        RETURNS boolean
        LANGUAGE sql
        STABLE
        SECURITY DEFINER
        SET search_path = public, pg_temp
        AS $$
            SELECT EXISTS (
                SELECT 1 FROM tenants WHERE id = p_tenant_id AND is_active = TRUE
            )
        $$
    """)
    op.execute("REVOKE ALL ON FUNCTION is_tenant_active(uuid) FROM PUBLIC")
    op.execute("GRANT EXECUTE ON FUNCTION is_tenant_active(uuid) TO soc360_app")

    op.execute("ALTER TABLE shared_profile_items ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE shared_profile_items FORCE ROW LEVEL SECURITY")
    op.execute("""
        CREATE POLICY rls_shared_profile_items_select ON shared_profile_items
        FOR SELECT
        USING (
            current_setting('app.is_superadmin', TRUE) = 'true'
            OR supplier_tenant_id::text = current_setting('app.current_tenant', TRUE)
            OR EXISTS (
                SELECT 1
                FROM tenant_relationships tr
                JOIN share_grants sg ON sg.relationship_id = tr.id
                WHERE tr.supplier_tenant_id = shared_profile_items.supplier_tenant_id
                  AND tr.customer_tenant_id::text = current_setting('app.current_tenant', TRUE)
                  AND tr.status = 'active'
                  AND is_tenant_active(tr.supplier_tenant_id)
                  AND sg.revoked_at IS NULL
                  AND (sg.expires_at IS NULL OR sg.expires_at > now())
                  AND shared_profile_items.scope = ANY(sg.scopes)
            )
        )
    """)
    op.execute("""
        CREATE POLICY rls_shared_profile_items_insert ON shared_profile_items
        FOR INSERT
        WITH CHECK (
            current_setting('app.is_superadmin', TRUE) = 'true'
            OR supplier_tenant_id::text = current_setting('app.current_tenant', TRUE)
        )
    """)
    op.execute("""
        CREATE POLICY rls_shared_profile_items_update ON shared_profile_items
        FOR UPDATE
        USING (
            current_setting('app.is_superadmin', TRUE) = 'true'
            OR supplier_tenant_id::text = current_setting('app.current_tenant', TRUE)
        )
        WITH CHECK (
            current_setting('app.is_superadmin', TRUE) = 'true'
            OR supplier_tenant_id::text = current_setting('app.current_tenant', TRUE)
        )
    """)
    op.execute("GRANT SELECT, INSERT, UPDATE ON shared_profile_items TO soc360_app")


def downgrade() -> None:
    op.execute("DROP POLICY IF EXISTS rls_shared_profile_items_update ON shared_profile_items")
    op.execute("DROP POLICY IF EXISTS rls_shared_profile_items_insert ON shared_profile_items")
    op.execute("DROP POLICY IF EXISTS rls_shared_profile_items_select ON shared_profile_items")
    op.execute("DROP FUNCTION IF EXISTS is_tenant_active(uuid)")
    op.drop_index("ix_shared_profile_items_supplier_scope", table_name="shared_profile_items")
    op.drop_table("shared_profile_items")

    op.execute("DROP POLICY IF EXISTS rls_share_grants_update ON share_grants")
    op.execute("DROP POLICY IF EXISTS rls_share_grants_insert ON share_grants")
    op.execute("DROP POLICY IF EXISTS rls_share_grants_select ON share_grants")
    op.drop_index("ix_share_grants_relationship_active", table_name="share_grants")
    op.drop_table("share_grants")
