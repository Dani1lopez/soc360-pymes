"""Add controls, control_declarations, questionnaires, questionnaire_items, and self_declaration kind.

Revision ID: f12a1b2c3d4e
Revises: f11a1b2c3d4e
Create Date: 2026-12-14 12:00:00.000000
"""

from __future__ import annotations

import json

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from app.modules.controls.catalog_data import CATALOG_CONTROLS

revision = "f12a1b2c3d4e"
down_revision = "f11a1b2c3d4e"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "controls",
        sa.Column("id", sa.String(length=64), primary_key=True, nullable=False),
        sa.Column("title_es", sa.String(length=200), nullable=False),
        sa.Column("description_es", sa.Text(), nullable=False),
        sa.Column("mappings", postgresql.JSONB(), nullable=False),
        sa.Column(
            "evidence_kinds",
            postgresql.ARRAY(sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::text[]"),
        ),
        sa.Column(
            "declarable",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("true"),
        ),
        sa.Column(
            "keywords",
            postgresql.ARRAY(sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::text[]"),
        ),
    )
    op.execute("GRANT SELECT ON controls TO soc360_app")
    op.execute("ALTER TABLE controls ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE controls FORCE ROW LEVEL SECURITY")
    op.execute(
        "CREATE POLICY rls_controls_select ON controls FOR SELECT USING (true)"
    )

    if op.get_context().as_sql:
        for control in CATALOG_CONTROLS:
            cid = str(control["id"]).replace("'", "''")
            title_es = str(control["title_es"]).replace("'", "''")
            desc_es = str(control["description_es"]).replace("'", "''")
            mappings_json = json.dumps(control["mappings"], ensure_ascii=False).replace(
                "'", "''"
            )
            ev_kinds = ",".join(
                "'" + str(k).replace("'", "''") + "'"
                for k in control["evidence_kinds"]
            )
            ev_sql = f"ARRAY[{ev_kinds}]::text[]" if ev_kinds else "'{}'::text[]"
            decl_sql = "true" if control["declarable"] else "false"
            kw = ",".join(
                "'" + str(k).replace("'", "''") + "'" for k in control["keywords"]
            )
            kw_sql = f"ARRAY[{kw}]::text[]" if kw else "'{}'::text[]"
            op.execute(
                "INSERT INTO controls "
                "(id, title_es, description_es, mappings, evidence_kinds, declarable, keywords) "
                f"VALUES ('{cid}', '{title_es}', '{desc_es}', "
                f"'{mappings_json}'::jsonb, {ev_sql}, {decl_sql}, {kw_sql})"
            )
    else:
        controls_table = sa.table(
            "controls",
            sa.column("id", sa.String),
            sa.column("title_es", sa.String),
            sa.column("description_es", sa.Text),
            sa.column("mappings", postgresql.JSONB),
            sa.column("evidence_kinds", postgresql.ARRAY(sa.Text)),
            sa.column("declarable", sa.Boolean),
            sa.column("keywords", postgresql.ARRAY(sa.Text)),
        )
        op.bulk_insert(controls_table, [dict(c) for c in CATALOG_CONTROLS])

    op.create_table(
        "control_declarations",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "tenant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tenants.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "control_id",
            sa.String(length=64),
            sa.ForeignKey("controls.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("statement", sa.Text(), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False, server_default="active"),
        sa.Column(
            "declared_by_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "evidence_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("evidence_records.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "declared_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column("valid_until", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "status IN ('active', 'superseded')",
            name="chk_control_declarations_status",
        ),
    )
    op.create_index(
        "ix_control_declarations_tenant_control_status",
        "control_declarations",
        ["tenant_id", "control_id", "status"],
    )
    op.execute("ALTER TABLE control_declarations ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE control_declarations FORCE ROW LEVEL SECURITY")
    op.execute("GRANT SELECT, INSERT, UPDATE ON control_declarations TO soc360_app")
    op.execute(
        """
        CREATE POLICY control_declarations_tenant_policy ON control_declarations
        USING (
            current_setting('app.is_superadmin', true) = 'true'
            OR tenant_id = NULLIF(current_setting('app.current_tenant', true), '')::uuid
        )
        WITH CHECK (
            current_setting('app.is_superadmin', true) = 'true'
            OR tenant_id = NULLIF(current_setting('app.current_tenant', true), '')::uuid
        )
        """
    )

    op.create_table(
        "questionnaires",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "tenant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tenants.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("source_format", sa.String(length=8), nullable=False),
        sa.Column("question_column", sa.String(length=120), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False, server_default="uploaded"),
        sa.Column("total_questions", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("processed_questions", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("llm_calls_used", sa.Integer(), nullable=False, server_default="0"),
        sa.Column(
            "created_by_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("retention_expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.CheckConstraint(
            "source_format IN ('xlsx', 'csv')",
            name="chk_questionnaires_source_format",
        ),
        sa.CheckConstraint(
            "status IN ('uploaded', 'processing', 'ready', 'failed')",
            name="chk_questionnaires_status",
        ),
    )
    op.create_index(
        "ix_questionnaires_tenant_created",
        "questionnaires",
        ["tenant_id", "created_at"],
    )
    op.execute("ALTER TABLE questionnaires ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE questionnaires FORCE ROW LEVEL SECURITY")
    op.execute("GRANT SELECT, INSERT, UPDATE, DELETE ON questionnaires TO soc360_app")
    op.execute(
        """
        CREATE POLICY questionnaires_tenant_policy ON questionnaires
        USING (
            current_setting('app.is_superadmin', true) = 'true'
            OR tenant_id = NULLIF(current_setting('app.current_tenant', true), '')::uuid
        )
        WITH CHECK (
            current_setting('app.is_superadmin', true) = 'true'
            OR tenant_id = NULLIF(current_setting('app.current_tenant', true), '')::uuid
        )
        """
    )

    op.create_table(
        "questionnaire_items",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "questionnaire_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("questionnaires.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "tenant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tenants.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("row_index", sa.Integer(), nullable=False),
        sa.Column("question_text", sa.Text(), nullable=False),
        sa.Column(
            "control_ids",
            postgresql.ARRAY(sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::text[]"),
        ),
        sa.Column("answer_draft", sa.Text(), nullable=False, server_default=""),
        sa.Column(
            "evidence_ids",
            postgresql.ARRAY(postgresql.UUID(as_uuid=True)),
            nullable=False,
            server_default=sa.text("'{}'::uuid[]"),
        ),
        sa.Column("confidence", sa.String(length=16), nullable=False, server_default="low"),
        sa.Column("approval_status", sa.String(length=16), nullable=False, server_default="draft"),
        sa.Column("approved_answer", sa.Text(), nullable=True),
        sa.Column(
            "approved_by_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "warnings",
            postgresql.ARRAY(sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::text[]"),
        ),
        sa.CheckConstraint(
            "confidence IN ('high', 'medium', 'low', 'manual')",
            name="chk_questionnaire_items_confidence",
        ),
        sa.CheckConstraint(
            "approval_status IN ('draft', 'approved', 'edited')",
            name="chk_questionnaire_items_approval_status",
        ),
    )
    op.create_index(
        "ix_questionnaire_items_questionnaire_row",
        "questionnaire_items",
        ["questionnaire_id", "row_index"],
    )
    op.execute("ALTER TABLE questionnaire_items ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE questionnaire_items FORCE ROW LEVEL SECURITY")
    op.execute("GRANT SELECT, INSERT, UPDATE, DELETE ON questionnaire_items TO soc360_app")
    op.execute(
        """
        CREATE POLICY questionnaire_items_tenant_policy ON questionnaire_items
        USING (
            current_setting('app.is_superadmin', true) = 'true'
            OR tenant_id = NULLIF(current_setting('app.current_tenant', true), '')::uuid
        )
        WITH CHECK (
            current_setting('app.is_superadmin', true) = 'true'
            OR tenant_id = NULLIF(current_setting('app.current_tenant', true), '')::uuid
        )
        """
    )

    op.drop_constraint("chk_evidence_records_kind", "evidence_records", type_="check")
    op.create_check_constraint(
        "chk_evidence_records_kind",
        "evidence_records",
        "kind IN ('ownership_verified', 'scan_completed', 'vulnerability_status_changed', 'email_posture_checked', 'kev_exposure', 'self_declaration')",
    )


def downgrade() -> None:
    op.drop_constraint("chk_evidence_records_kind", "evidence_records", type_="check")
    op.create_check_constraint(
        "chk_evidence_records_kind",
        "evidence_records",
        "kind IN ('ownership_verified', 'scan_completed', 'vulnerability_status_changed', 'email_posture_checked', 'kev_exposure')",
    )

    op.execute("DROP POLICY IF EXISTS questionnaire_items_tenant_policy ON questionnaire_items")
    op.drop_index("ix_questionnaire_items_questionnaire_row", table_name="questionnaire_items")
    op.drop_table("questionnaire_items")

    op.execute("DROP POLICY IF EXISTS questionnaires_tenant_policy ON questionnaires")
    op.drop_index("ix_questionnaires_tenant_created", table_name="questionnaires")
    op.drop_table("questionnaires")

    op.execute("DROP POLICY IF EXISTS control_declarations_tenant_policy ON control_declarations")
    op.drop_index("ix_control_declarations_tenant_control_status", table_name="control_declarations")
    op.drop_table("control_declarations")

    op.drop_table("controls")
