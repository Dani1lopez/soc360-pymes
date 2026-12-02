"""Split tenant_relationships RLS policy so tenants can only revoke on UPDATE (#74).

Revision ID: e5f6a7b8c9d1
Revises: d4e5f6a7b8c0
Create Date: 2026-12-02 16:40:00.000000
"""

from __future__ import annotations

from alembic import op

revision = "e5f6a7b8c9d1"
down_revision = "d4e5f6a7b8c0"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        "DROP POLICY IF EXISTS rls_tenant_relationships_access ON tenant_relationships"
    )
    op.execute("""
        CREATE POLICY rls_tenant_relationships_select ON tenant_relationships
        FOR SELECT
        USING (
            current_setting('app.is_superadmin', TRUE) = 'true'
            OR supplier_tenant_id::text = current_setting('app.current_tenant', TRUE)
            OR customer_tenant_id::text = current_setting('app.current_tenant', TRUE)
        )
    """)
    op.execute("""
        CREATE POLICY rls_tenant_relationships_insert ON tenant_relationships
        FOR INSERT
        WITH CHECK (
            current_setting('app.is_superadmin', TRUE) = 'true'
            OR supplier_tenant_id::text = current_setting('app.current_tenant', TRUE)
            OR customer_tenant_id::text = current_setting('app.current_tenant', TRUE)
        )
    """)
    op.execute("""
        CREATE POLICY rls_tenant_relationships_update ON tenant_relationships
        FOR UPDATE
        USING (
            current_setting('app.is_superadmin', TRUE) = 'true'
            OR supplier_tenant_id::text = current_setting('app.current_tenant', TRUE)
            OR customer_tenant_id::text = current_setting('app.current_tenant', TRUE)
        )
        WITH CHECK (
            current_setting('app.is_superadmin', TRUE) = 'true'
            OR (
                (
                    supplier_tenant_id::text = current_setting('app.current_tenant', TRUE)
                    OR customer_tenant_id::text = current_setting('app.current_tenant', TRUE)
                )
                AND status = 'revoked'
            )
        )
    """)


def downgrade() -> None:
    op.execute(
        "DROP POLICY IF EXISTS rls_tenant_relationships_select ON tenant_relationships"
    )
    op.execute(
        "DROP POLICY IF EXISTS rls_tenant_relationships_insert ON tenant_relationships"
    )
    op.execute(
        "DROP POLICY IF EXISTS rls_tenant_relationships_update ON tenant_relationships"
    )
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
