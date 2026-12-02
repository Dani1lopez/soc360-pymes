"""Add provider_delegations, delegation_invitations, and provider actor_type.

Revision ID: f11a1b2c3d4e
Revises: f10a1b2c3d4e
Create Date: 2026-12-13 12:00:00.000000
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "f11a1b2c3d4e"
down_revision = "f10a1b2c3d4e"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "provider_delegations",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "provider_tenant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tenants.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "client_tenant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tenants.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("permissions", postgresql.ARRAY(sa.Text()), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False, server_default="active"),
        sa.Column(
            "created_by_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "revoked_by_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.CheckConstraint(
            "status IN ('active', 'revoked')",
            name="chk_provider_delegations_status",
        ),
        sa.CheckConstraint(
            "provider_tenant_id <> client_tenant_id",
            name="chk_provider_delegations_distinct_tenants",
        ),
        sa.CheckConstraint(
            "permissions <@ ARRAY['read', 'manage_assets', 'run_scans', 'triage']::text[] "
            "AND cardinality(permissions) > 0",
            name="chk_provider_delegations_permissions",
        ),
    )
    op.create_index(
        "uq_provider_delegations_active_pair",
        "provider_delegations",
        ["provider_tenant_id", "client_tenant_id"],
        unique=True,
        postgresql_where=sa.text("status = 'active'"),
    )
    op.create_index(
        "ix_provider_delegations_provider_status",
        "provider_delegations",
        ["provider_tenant_id", "status", "expires_at"],
    )
    op.create_index(
        "ix_provider_delegations_client_status",
        "provider_delegations",
        ["client_tenant_id", "status"],
    )

    op.execute("ALTER TABLE provider_delegations ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE provider_delegations FORCE ROW LEVEL SECURITY")
    op.execute("GRANT SELECT, INSERT, UPDATE ON provider_delegations TO soc360_app")
    op.execute(
        """
        CREATE POLICY provider_delegations_select_policy ON provider_delegations
        FOR SELECT USING (
            current_setting('app.is_superadmin', true) = 'true'
            OR client_tenant_id = NULLIF(current_setting('app.current_tenant', true), '')::uuid
            OR provider_tenant_id = NULLIF(current_setting('app.current_tenant', true), '')::uuid
        )
        """
    )
    op.execute(
        """
        CREATE POLICY provider_delegations_write_policy ON provider_delegations
        FOR ALL USING (
            current_setting('app.is_superadmin', true) = 'true'
            OR client_tenant_id = NULLIF(current_setting('app.current_tenant', true), '')::uuid
        )
        WITH CHECK (
            current_setting('app.is_superadmin', true) = 'true'
            OR client_tenant_id = NULLIF(current_setting('app.current_tenant', true), '')::uuid
        )
        """
    )

    op.create_table(
        "delegation_invitations",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "client_tenant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tenants.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "created_by_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("permissions", postgresql.ARRAY(sa.Text()), nullable=False),
        sa.Column("delegation_expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("token_hash", sa.String(length=64), nullable=False, unique=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "used_by_provider_tenant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tenants.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.CheckConstraint(
            "permissions <@ ARRAY['read', 'manage_assets', 'run_scans', 'triage']::text[] "
            "AND cardinality(permissions) > 0",
            name="chk_delegation_invitations_permissions",
        ),
    )
    op.execute("ALTER TABLE delegation_invitations ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE delegation_invitations FORCE ROW LEVEL SECURITY")
    op.execute("GRANT SELECT, INSERT, UPDATE ON delegation_invitations TO soc360_app")
    op.execute(
        """
        CREATE POLICY delegation_invitations_tenant_policy ON delegation_invitations
        USING (
            current_setting('app.is_superadmin', true) = 'true'
            OR client_tenant_id = NULLIF(current_setting('app.current_tenant', true), '')::uuid
        )
        WITH CHECK (
            current_setting('app.is_superadmin', true) = 'true'
            OR client_tenant_id = NULLIF(current_setting('app.current_tenant', true), '')::uuid
        )
        """
    )

    op.drop_constraint("chk_audit_events_actor_type", "audit_events", type_="check")
    op.create_check_constraint(
        "chk_audit_events_actor_type",
        "audit_events",
        "actor_type IN ('user', 'system', 'share_grantee', 'provider')",
    )


def downgrade() -> None:
    op.drop_constraint("chk_audit_events_actor_type", "audit_events", type_="check")
    op.create_check_constraint(
        "chk_audit_events_actor_type",
        "audit_events",
        "actor_type IN ('user', 'system', 'share_grantee')",
    )

    op.execute(
        "DROP POLICY IF EXISTS delegation_invitations_tenant_policy ON delegation_invitations"
    )
    op.drop_table("delegation_invitations")

    op.execute(
        "DROP POLICY IF EXISTS provider_delegations_write_policy ON provider_delegations"
    )
    op.execute(
        "DROP POLICY IF EXISTS provider_delegations_select_policy ON provider_delegations"
    )
    op.drop_index("ix_provider_delegations_client_status", table_name="provider_delegations")
    op.drop_index("ix_provider_delegations_provider_status", table_name="provider_delegations")
    op.drop_index("uq_provider_delegations_active_pair", table_name="provider_delegations")
    op.drop_table("provider_delegations")
