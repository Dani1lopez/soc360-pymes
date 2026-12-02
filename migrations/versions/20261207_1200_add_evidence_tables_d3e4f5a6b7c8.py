"""Add signing_keys, evidence_chain_heads, and append-only evidence_records tables.

Revision ID: d3e4f5a6b7c8
Revises: c2d3e4f5a6b7
Create Date: 2026-12-07 12:00:00.000000
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "d3e4f5a6b7c8"
down_revision: str | None = "c2d3e4f5a6b7"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "signing_keys",
        sa.Column("key_id", sa.String(length=64), nullable=False),
        sa.Column("public_key", sa.String(length=128), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False, server_default="active"),
        sa.Column(
            "activated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column("retired_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revocation_reason", sa.String(length=255), nullable=True),
        sa.PrimaryKeyConstraint("key_id"),
        sa.CheckConstraint(
            "status IN ('active', 'retired', 'revoked')",
            name="chk_signing_keys_status",
        ),
    )

    op.execute("ALTER TABLE signing_keys ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE signing_keys FORCE ROW LEVEL SECURITY")
    op.execute("""
        CREATE POLICY rls_signing_keys_select ON signing_keys
        FOR SELECT USING (true)
    """)
    op.execute("""
        CREATE POLICY rls_signing_keys_write ON signing_keys
        FOR ALL
        USING (current_setting('app.is_superadmin', TRUE) = 'true')
        WITH CHECK (current_setting('app.is_superadmin', TRUE) = 'true')
    """)
    op.execute("REVOKE DELETE ON signing_keys FROM PUBLIC")
    op.execute("REVOKE DELETE ON signing_keys FROM soc360_app")
    op.execute("GRANT SELECT, INSERT, UPDATE ON signing_keys TO soc360_app")

    op.create_table(
        "evidence_chain_heads",
        sa.Column("tenant_id", sa.UUID(), nullable=False),
        sa.Column("last_seq", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column(
            "last_hash",
            sa.String(length=64),
            nullable=False,
            server_default="0" * 64,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.PrimaryKeyConstraint("tenant_id"),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
    )
    op.execute("ALTER TABLE evidence_chain_heads ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE evidence_chain_heads FORCE ROW LEVEL SECURITY")
    op.execute("""
        CREATE POLICY rls_evidence_chain_heads_tenant ON evidence_chain_heads
        FOR ALL
        USING (
            current_setting('app.is_superadmin', TRUE) = 'true'
            OR tenant_id::text = current_setting('app.current_tenant', TRUE)
        )
        WITH CHECK (
            current_setting('app.is_superadmin', TRUE) = 'true'
            OR tenant_id::text = current_setting('app.current_tenant', TRUE)
        )
    """)
    op.execute("GRANT SELECT, INSERT, UPDATE ON evidence_chain_heads TO soc360_app")

    op.create_table(
        "evidence_records",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("tenant_id", sa.UUID(), nullable=False),
        sa.Column("seq", sa.BigInteger(), nullable=False),
        sa.Column("kind", sa.String(length=48), nullable=False),
        sa.Column("subject", sa.String(length=255), nullable=False),
        sa.Column("observed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("valid_until", sa.DateTime(timezone=True), nullable=True),
        sa.Column("schema_version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("payload", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("payload_hash", sa.String(length=64), nullable=False),
        sa.Column("prev_hash", sa.String(length=64), nullable=False),
        sa.Column("record_hash", sa.String(length=64), nullable=False),
        sa.Column("signature", sa.String(length=128), nullable=False),
        sa.Column("key_id", sa.String(length=64), nullable=False),
        sa.Column("supersedes_id", sa.UUID(), nullable=True),
        sa.Column("idempotency_key", sa.String(length=160), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.CheckConstraint(
            "kind IN ('ownership_verified', 'scan_completed', "
            "'vulnerability_status_changed', 'email_posture_checked', 'kev_exposure')",
            name="chk_evidence_records_kind",
        ),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["key_id"], ["signing_keys.key_id"]),
        sa.ForeignKeyConstraint(["supersedes_id"], ["evidence_records.id"]),
        sa.UniqueConstraint("tenant_id", "seq", name="uq_evidence_records_tenant_seq"),
        sa.UniqueConstraint(
            "tenant_id", "idempotency_key", name="uq_evidence_records_tenant_idempotency"
        ),
    )
    op.create_index(
        "ix_evidence_records_tenant_kind_observed",
        "evidence_records",
        ["tenant_id", "kind", sa.literal_column("observed_at DESC")],
    )

    op.execute("""
        CREATE OR REPLACE FUNCTION prevent_evidence_records_mutation()
        RETURNS TRIGGER AS $$
        BEGIN
            RAISE EXCEPTION 'evidence_records is append-only: % is not allowed', TG_OP;
        END;
        $$ LANGUAGE plpgsql;
    """)
    op.execute("""
        CREATE TRIGGER trg_evidence_records_immutable
        BEFORE UPDATE OR DELETE ON evidence_records
        FOR EACH ROW EXECUTE FUNCTION prevent_evidence_records_mutation();
    """)

    op.execute("ALTER TABLE evidence_records ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE evidence_records FORCE ROW LEVEL SECURITY")
    op.execute("""
        CREATE POLICY rls_evidence_records_select ON evidence_records
        FOR SELECT
        USING (
            current_setting('app.is_superadmin', TRUE) = 'true'
            OR tenant_id::text = current_setting('app.current_tenant', TRUE)
        )
    """)
    op.execute("""
        CREATE POLICY rls_evidence_records_insert ON evidence_records
        FOR INSERT
        WITH CHECK (
            current_setting('app.is_superadmin', TRUE) = 'true'
            OR tenant_id::text = current_setting('app.current_tenant', TRUE)
        )
    """)
    op.execute("REVOKE UPDATE, DELETE ON evidence_records FROM PUBLIC")
    op.execute("REVOKE UPDATE, DELETE ON evidence_records FROM soc360_app")
    op.execute("GRANT SELECT, INSERT ON evidence_records TO soc360_app")


def downgrade() -> None:
    op.drop_table("evidence_records")
    op.execute("DROP FUNCTION IF EXISTS prevent_evidence_records_mutation()")
    op.drop_table("evidence_chain_heads")
    op.drop_table("signing_keys")
