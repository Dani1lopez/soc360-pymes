"""Add global threat-intel tables (KEV, EPSS, sync state) and vulnerabilities.cve_id index.

Revision ID: b1c2d3e4f5a6
Revises: a7b8c9d0e1f2
Create Date: 2026-12-05 12:00:00.000000
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "b1c2d3e4f5a6"
down_revision: str | None = "a7b8c9d0e1f2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "kev_entries",
        sa.Column("cve_id", sa.String(length=50), nullable=False),
        sa.Column("vendor", sa.String(length=255), nullable=False),
        sa.Column("product", sa.String(length=255), nullable=False),
        sa.Column("date_added", sa.Date(), nullable=False),
        sa.Column("due_date", sa.Date(), nullable=True),
        sa.Column(
            "known_ransomware",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
        sa.Column(
            "is_active",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("true"),
        ),
        sa.Column("removed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.PrimaryKeyConstraint("cve_id"),
    )

    op.create_table(
        "epss_scores",
        sa.Column("cve_id", sa.String(length=50), nullable=False),
        sa.Column("score", sa.Numeric(precision=6, scale=5), nullable=False),
        sa.Column("percentile", sa.Numeric(precision=6, scale=5), nullable=False),
        sa.Column("score_date", sa.Date(), nullable=False),
        sa.PrimaryKeyConstraint("cve_id"),
    )

    op.create_table(
        "threat_intel_sync",
        sa.Column("source", sa.String(length=32), nullable=False),
        sa.Column("last_success_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column("etag", sa.String(length=255), nullable=True),
        sa.Column("last_modified", sa.String(length=255), nullable=True),
        sa.Column("row_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("data_date", sa.Date(), nullable=True),
        sa.PrimaryKeyConstraint("source"),
    )

    op.create_index("ix_vulnerabilities_cve_id", "vulnerabilities", ["cve_id"])

    # Global catalogs (no tenant_id): enable + force RLS with explicit global
    # policies so every public table satisfies the DB-wide FORCE RLS invariant,
    # while revoking DELETE so removed KEV entries are soft-marked (is_active=false).
    for table in ("kev_entries", "epss_scores", "threat_intel_sync"):
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY rls_{table}_select ON {table} FOR SELECT USING (true)"
        )
        op.execute(
            f"CREATE POLICY rls_{table}_insert ON {table} FOR INSERT WITH CHECK (true)"
        )
        op.execute(
            f"CREATE POLICY rls_{table}_update ON {table} FOR UPDATE "
            "USING (true) WITH CHECK (true)"
        )
        op.execute(f"REVOKE DELETE ON {table} FROM PUBLIC")
        op.execute(f"REVOKE DELETE ON {table} FROM soc360_app")
        op.execute(f"GRANT SELECT, INSERT, UPDATE ON {table} TO soc360_app")


def downgrade() -> None:
    op.drop_index("ix_vulnerabilities_cve_id", table_name="vulnerabilities")
    op.drop_table("threat_intel_sync")
    op.drop_table("epss_scores")
    op.drop_table("kev_entries")
