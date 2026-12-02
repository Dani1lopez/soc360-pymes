"""Add email_posture_checks table with RLS and composite index.

Revision ID: c2d3e4f5a6b7
Revises: f1a2b3c4d5e6
Create Date: 2026-12-06 12:00:00.000000
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "c2d3e4f5a6b7"
down_revision: str | None = "f1a2b3c4d5e6"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "email_posture_checks",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("tenant_id", sa.UUID(), nullable=False),
        sa.Column("asset_id", sa.UUID(), nullable=False),
        sa.Column(
            "checked_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column("overall", sa.String(length=16), nullable=False),
        sa.Column(
            "results",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.CheckConstraint(
            "overall IN ('protected', 'partial', 'spoofable', 'unknown')",
            name="chk_email_posture_checks_overall",
        ),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["asset_id"], ["assets.id"], ondelete="CASCADE"),
    )
    op.create_index(
        "ix_email_posture_checks_tenant_asset_checked_at",
        "email_posture_checks",
        ["tenant_id", "asset_id", sa.literal_column("checked_at DESC")],
    )

    op.execute("ALTER TABLE email_posture_checks ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE email_posture_checks FORCE ROW LEVEL SECURITY")
    op.execute("""
        CREATE POLICY rls_email_posture_checks ON email_posture_checks
        USING (
            current_setting('app.is_superadmin', TRUE) = 'true'
            OR tenant_id::text = current_setting('app.current_tenant', TRUE)
        )
    """)
    op.execute(
        "GRANT SELECT, INSERT, UPDATE, DELETE ON email_posture_checks TO soc360_app"
    )


def downgrade() -> None:
    op.execute(
        "DROP POLICY IF EXISTS rls_email_posture_checks ON email_posture_checks"
    )
    op.drop_index(
        "ix_email_posture_checks_tenant_asset_checked_at",
        table_name="email_posture_checks",
    )
    op.drop_table("email_posture_checks")
