"""Milestone 4: Document chunks table with pgvector index and PostgreSQL RLS.

Revision ID: 20261202_0004
Revises: 20261202_0003
Create Date: 2026-12-02 16:50:00
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from app.core.config import get_settings

revision: str = "20261202_0004"
down_revision: Union[str, Sequence[str], None] = "20261202_0003"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    dim = get_settings().embedding_dimension

    op.create_table(
        "document_chunks",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("organization_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("data_source_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("data_asset_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("chunk_index", sa.Integer(), nullable=False),
        sa.Column("page_number", sa.Integer(), nullable=True),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("token_count", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("metadata_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["data_asset_id"], ["data_assets.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["data_source_id"], ["data_sources.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.execute(f"ALTER TABLE document_chunks ADD COLUMN embedding vector({dim}) NOT NULL;")
    op.create_index("ix_document_chunks_organization_id", "document_chunks", ["organization_id"], unique=False)
    op.create_index("ix_document_chunks_data_source_id", "document_chunks", ["data_source_id"], unique=False)
    op.create_index("ix_document_chunks_data_asset_id", "document_chunks", ["data_asset_id"], unique=False)
    op.execute(
        "CREATE INDEX ix_document_chunks_embedding_hnsw ON document_chunks "
        "USING hnsw (embedding vector_cosine_ops);"
    )

    op.execute("GRANT SELECT, INSERT, UPDATE, DELETE ON document_chunks TO vyntara_app;")
    op.execute("ALTER TABLE document_chunks ENABLE ROW LEVEL SECURITY;")
    op.execute("ALTER TABLE document_chunks FORCE ROW LEVEL SECURITY;")
    op.execute(
        """
        CREATE POLICY document_chunks_tenant_isolation ON document_chunks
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
                        WHERE m.organization_id = document_chunks.organization_id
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


def downgrade() -> None:
    op.execute("DROP POLICY IF EXISTS document_chunks_tenant_isolation ON document_chunks;")
    op.execute("ALTER TABLE document_chunks DISABLE ROW LEVEL SECURITY;")
    op.execute("REVOKE SELECT, INSERT, UPDATE, DELETE ON document_chunks FROM vyntara_app;")
    op.execute("DROP INDEX IF EXISTS ix_document_chunks_embedding_hnsw;")
    op.drop_index("ix_document_chunks_data_asset_id", table_name="document_chunks")
    op.drop_index("ix_document_chunks_data_source_id", table_name="document_chunks")
    op.drop_index("ix_document_chunks_organization_id", table_name="document_chunks")
    op.drop_table("document_chunks")
