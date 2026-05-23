"""allow draft sql pairs without SQL

Revision ID: 0006_allow_null_sql_pair_sql
Revises: 0005_knowledge_tables
Create Date: 2026-05-01
"""
from __future__ import annotations

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0006_allow_null_sql_pair_sql"
down_revision: Union[str, None] = "0005_knowledge_tables"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.alter_column(
        "knowledge_sql_pairs",
        "sql",
        existing_type=sa.Text(),
        nullable=True,
    )


def downgrade() -> None:
    op.execute("UPDATE knowledge_sql_pairs SET sql = '' WHERE sql IS NULL")
    op.alter_column(
        "knowledge_sql_pairs",
        "sql",
        existing_type=sa.Text(),
        nullable=False,
    )
