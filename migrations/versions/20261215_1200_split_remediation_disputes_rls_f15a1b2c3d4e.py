"""Split remediation_disputes RLS policy so only customer can insert/update disputes.

Revision ID: f15a1b2c3d4e
Revises: f12a1b2c3d4e
Create Date: 2026-12-15 12:00:00.000000
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "f15a1b2c3d4e"
down_revision: str | None = "f12a1b2c3d4e"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        "DROP POLICY IF EXISTS rls_remediation_disputes_access ON remediation_disputes"
    )
    op.execute(
        """
        CREATE POLICY rls_remediation_disputes_select ON remediation_disputes
        FOR SELECT
        USING (
            current_setting('app.is_superadmin', TRUE) = 'true'
            OR supplier_tenant_id::text = current_setting('app.current_tenant', TRUE)
            OR customer_tenant_id::text = current_setting('app.current_tenant', TRUE)
        )
        """
    )
    op.execute(
        """
        CREATE POLICY rls_remediation_disputes_write ON remediation_disputes
        FOR ALL
        USING (
            current_setting('app.is_superadmin', TRUE) = 'true'
            OR customer_tenant_id::text = current_setting('app.current_tenant', TRUE)
        )
        WITH CHECK (
            current_setting('app.is_superadmin', TRUE) = 'true'
            OR customer_tenant_id::text = current_setting('app.current_tenant', TRUE)
        )
        """
    )


def downgrade() -> None:
    op.execute(
        "DROP POLICY IF EXISTS rls_remediation_disputes_write ON remediation_disputes"
    )
    op.execute(
        "DROP POLICY IF EXISTS rls_remediation_disputes_select ON remediation_disputes"
    )
    op.execute(
        """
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
        """
    )
