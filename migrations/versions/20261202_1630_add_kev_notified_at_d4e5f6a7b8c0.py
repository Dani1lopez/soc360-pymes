"""Add notified_at to kev_entries for durable KEV cascade notifications (#77).

Revision ID: d4e5f6a7b8c0
Revises: c3d4e5f6a7b9
Create Date: 2026-12-02 16:30:00.000000
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "d4e5f6a7b8c0"
down_revision = "c3d4e5f6a7b9"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "kev_entries",
        sa.Column("notified_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.execute("UPDATE kev_entries SET notified_at = now() WHERE notified_at IS NULL")
    op.create_index(
        "ix_kev_entries_pending_notify",
        "kev_entries",
        ["is_active", "notified_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_kev_entries_pending_notify", table_name="kev_entries")
    op.drop_column("kev_entries", "notified_at")
