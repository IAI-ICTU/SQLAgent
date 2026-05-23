"""knowledge: instructions and sql pairs

Revision ID: 0005_knowledge_tables
Revises: 0004_user_roles_status
Create Date: 2026-05-01
"""
from __future__ import annotations

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0005_knowledge_tables"
down_revision: Union[str, None] = "0004_user_roles_status"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "knowledge_instructions",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("instruction", sa.Text(), nullable=False),
        sa.Column("questions", sa.JSON(), nullable=True),
        sa.Column("is_default", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_knowledge_instr_user", "knowledge_instructions", ["user_id"], unique=False)

    op.create_table(
        "knowledge_sql_pairs",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("question", sa.String(length=1000), nullable=False),
        sa.Column("sql", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_knowledge_sqlpair_user", "knowledge_sql_pairs", ["user_id"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_knowledge_sqlpair_user", table_name="knowledge_sql_pairs")
    op.drop_table("knowledge_sql_pairs")
    op.drop_index("ix_knowledge_instr_user", table_name="knowledge_instructions")
    op.drop_table("knowledge_instructions")
