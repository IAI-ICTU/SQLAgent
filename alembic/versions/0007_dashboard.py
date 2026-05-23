"""dashboard: per-user dashboard with pinned query tiles

Revision ID: 0007_dashboard
Revises: 0006_allow_null_sql_pair_sql
Create Date: 2026-05-02
"""
from __future__ import annotations

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0007_dashboard"
down_revision: Union[str, None] = "0006_allow_null_sql_pair_sql"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "dashboards",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("auto_refresh_enabled", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("auto_refresh_seconds", sa.Integer(), nullable=False, server_default=sa.text("60")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", name="uq_dashboard_user"),
    )

    op.create_table(
        "dashboard_tiles",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("dashboard_id", sa.String(length=36), nullable=False),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("sql", sa.Text(), nullable=False),
        sa.Column("tile_type", sa.String(length=16), nullable=False),
        sa.Column("config_json", sa.JSON(), nullable=True),
        sa.Column("position", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["dashboard_id"], ["dashboards.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_dashboard_tile_dashboard", "dashboard_tiles", ["dashboard_id"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_dashboard_tile_dashboard", table_name="dashboard_tiles")
    op.drop_table("dashboard_tiles")
    op.drop_table("dashboards")
