"""Milestone 8: External connector sync interval and error tracking columns.

Revision ID: 20261202_0007
Revises: 20261202_0006
Create Date: 2026-12-02 22:53:00
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "20261202_0007"
down_revision: Union[str, Sequence[str], None] = "20261202_0006"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "data_sources",
        sa.Column("sync_interval_minutes", sa.Integer(), nullable=True),
    )
    op.add_column(
        "data_sources",
        sa.Column("last_sync_error", sa.Text(), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("data_sources", "last_sync_error")
    op.drop_column("data_sources", "sync_interval_minutes")
