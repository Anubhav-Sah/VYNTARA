"""Milestone 6: Root-cause investigation analyses and analysis_evidence tables with RLS.

Revision ID: 20261202_0005
Revises: 20261202_0004
Create Date: 2026-12-02 22:10:00
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "20261202_0005"
down_revision: Union[str, Sequence[str], None] = "20261202_0004"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

INVESTIGATION_TABLES = ("analyses", "analysis_evidence")


def _enable_tenant_rls(table_name: str) -> None:
    op.execute(f"ALTER TABLE {table_name} ENABLE ROW LEVEL SECURITY;")
    op.execute(f"ALTER TABLE {table_name} FORCE ROW LEVEL SECURITY;")
    op.execute(
        f"""
        CREATE POLICY {table_name}_tenant_isolation ON {table_name}
            USING (
                (
                    NULLIF(current_setting('app.current_org_id', true), '') IS NOT NULL
                    AND organization_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid
                )
                OR (
                    NULLIF(current_setting('app.current_org_id', true), '') IS NULL
                    AND NULLIF(current_setting('app.current_user_id', true), '') IS NOT NULL
                    AND EXISTS (
                        SELECT 1
                        FROM organization_members m
                        WHERE m.organization_id = {table_name}.organization_id
                          AND m.user_id = NULLIF(current_setting('app.current_user_id', true), '')::uuid
                    )
                )
            )
            WITH CHECK (
                NULLIF(current_setting('app.current_org_id', true), '') IS NOT NULL
                AND organization_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid
            );
        """
    )


def upgrade() -> None:
    op.create_table(
        "analyses",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("organization_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("created_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("conversation_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("analysis_type", sa.String(length=32), nullable=False, server_default=sa.text("'root_cause'")),
        sa.Column("question", sa.Text(), nullable=False),
        sa.Column("metric_name", sa.String(length=255), nullable=True),
        sa.Column("status", sa.String(length=32), nullable=False, server_default=sa.text("'completed'")),
        sa.Column("summary", sa.Text(), nullable=False),
        sa.Column("findings_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("limitations_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["conversation_id"], ["conversations.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_analyses_organization_id", "analyses", ["organization_id"], unique=False)

    op.create_table(
        "analysis_evidence",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("organization_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("analysis_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("evidence_type", sa.String(length=32), nullable=False),
        sa.Column("title", sa.String(length=255), nullable=False),
        sa.Column("source_ref", sa.String(length=512), nullable=False),
        sa.Column("data_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("supports_hypothesis", sa.Boolean(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["analysis_id"], ["analyses.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_analysis_evidence_organization_id", "analysis_evidence", ["organization_id"], unique=False)
    op.create_index("ix_analysis_evidence_analysis_id", "analysis_evidence", ["analysis_id"], unique=False)

    op.execute("GRANT SELECT, INSERT, UPDATE, DELETE ON analyses, analysis_evidence TO vyntara_app;")
    for table in INVESTIGATION_TABLES:
        _enable_tenant_rls(table)


def downgrade() -> None:
    for table in reversed(INVESTIGATION_TABLES):
        op.execute(f"DROP POLICY IF EXISTS {table}_tenant_isolation ON {table};")
        op.execute(f"ALTER TABLE {table} DISABLE ROW LEVEL SECURITY;")

    op.execute("REVOKE SELECT, INSERT, UPDATE, DELETE ON analyses, analysis_evidence FROM vyntara_app;")

    op.drop_index("ix_analysis_evidence_analysis_id", table_name="analysis_evidence")
    op.drop_index("ix_analysis_evidence_organization_id", table_name="analysis_evidence")
    op.drop_table("analysis_evidence")

    op.drop_index("ix_analyses_organization_id", table_name="analyses")
    op.drop_table("analyses")
