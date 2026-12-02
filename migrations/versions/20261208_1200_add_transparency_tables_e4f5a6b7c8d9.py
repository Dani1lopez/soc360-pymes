"""Add transparency_log_state, transparency_leaves, and transparency_tree_heads tables.

Revision ID: e4f5a6b7c8d9
Revises: d3e4f5a6b7c8
Create Date: 2026-12-08 12:00:00.000000
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "e4f5a6b7c8d9"
down_revision: str | None = "d3e4f5a6b7c8"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "transparency_log_state",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("next_index", sa.BigInteger(), nullable=False, server_default="0"),
        sa.PrimaryKeyConstraint("id"),
        sa.CheckConstraint("id = 1", name="chk_transparency_log_state_singleton"),
    )
    op.execute("INSERT INTO transparency_log_state (id, next_index) VALUES (1, 0)")
    op.execute("ALTER TABLE transparency_log_state ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE transparency_log_state FORCE ROW LEVEL SECURITY")
    op.execute("""
        CREATE POLICY rls_transparency_log_state_select ON transparency_log_state
        FOR SELECT USING (true)
    """)
    op.execute("""
        CREATE POLICY rls_transparency_log_state_write ON transparency_log_state
        FOR ALL
        USING (current_setting('app.is_superadmin', TRUE) = 'true')
        WITH CHECK (current_setting('app.is_superadmin', TRUE) = 'true')
    """)
    op.execute("REVOKE DELETE ON transparency_log_state FROM PUBLIC")
    op.execute("REVOKE DELETE ON transparency_log_state FROM soc360_app")
    op.execute("GRANT SELECT, INSERT, UPDATE ON transparency_log_state TO soc360_app")

    op.create_table(
        "transparency_leaves",
        sa.Column("index", sa.BigInteger(), nullable=False),
        sa.Column("record_hash", sa.String(length=64), nullable=False),
        sa.Column("leaf_hash", sa.String(length=64), nullable=False),
        sa.Column("evidence_id", sa.UUID(), nullable=False),
        sa.Column(
            "appended_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.PrimaryKeyConstraint("index"),
        sa.UniqueConstraint("record_hash", name="uq_transparency_leaves_record_hash"),
        sa.UniqueConstraint("evidence_id", name="uq_transparency_leaves_evidence_id"),
    )
    op.execute("ALTER TABLE transparency_leaves ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE transparency_leaves FORCE ROW LEVEL SECURITY")
    op.execute("""
        CREATE POLICY rls_transparency_leaves_select ON transparency_leaves
        FOR SELECT USING (true)
    """)
    op.execute("""
        CREATE POLICY rls_transparency_leaves_insert ON transparency_leaves
        FOR INSERT
        WITH CHECK (current_setting('app.is_superadmin', TRUE) = 'true')
    """)
    op.execute("REVOKE UPDATE, DELETE ON transparency_leaves FROM PUBLIC")
    op.execute("REVOKE UPDATE, DELETE ON transparency_leaves FROM soc360_app")
    op.execute("GRANT SELECT, INSERT ON transparency_leaves TO soc360_app")

    op.create_table(
        "transparency_tree_heads",
        sa.Column("tree_size", sa.BigInteger(), nullable=False),
        sa.Column("root_hash", sa.String(length=64), nullable=False),
        sa.Column("signed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("signature", sa.String(length=128), nullable=False),
        sa.Column("key_id", sa.String(length=64), nullable=False),
        sa.PrimaryKeyConstraint("tree_size"),
        sa.ForeignKeyConstraint(["key_id"], ["signing_keys.key_id"]),
    )
    op.execute("ALTER TABLE transparency_tree_heads ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE transparency_tree_heads FORCE ROW LEVEL SECURITY")
    op.execute("""
        CREATE POLICY rls_transparency_tree_heads_select ON transparency_tree_heads
        FOR SELECT USING (true)
    """)
    op.execute("""
        CREATE POLICY rls_transparency_tree_heads_insert ON transparency_tree_heads
        FOR INSERT
        WITH CHECK (current_setting('app.is_superadmin', TRUE) = 'true')
    """)
    op.execute("REVOKE UPDATE, DELETE ON transparency_tree_heads FROM PUBLIC")
    op.execute("REVOKE UPDATE, DELETE ON transparency_tree_heads FROM soc360_app")
    op.execute("GRANT SELECT, INSERT ON transparency_tree_heads TO soc360_app")


def downgrade() -> None:
    op.drop_table("transparency_tree_heads")
    op.drop_table("transparency_leaves")
    op.drop_table("transparency_log_state")
