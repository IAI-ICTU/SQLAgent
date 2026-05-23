"""user model provider settings

Revision ID: 0009_model_providers
Revises: 0008_storage_v2_app_schema
Create Date: 2026-05-06
"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0009_model_providers"
down_revision: Union[str, None] = "0008_storage_v2_app_schema"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

APP_SCHEMA = "app"


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column("model_provider_mode", sa.String(length=32), nullable=False, server_default="direct"),
        schema=APP_SCHEMA,
    )
    op.add_column(
        "users",
        sa.Column("model_preferences_json", sa.JSON(), nullable=True),
        schema=APP_SCHEMA,
    )
    op.create_table(
        "user_model_provider_keys",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("provider", sa.String(length=32), nullable=False),
        sa.Column("api_key_enc", sa.String(length=4096), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="untested"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_tested_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["user_id"], [f"{APP_SCHEMA}.users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", "provider", name="uq_user_model_provider_key"),
        schema=APP_SCHEMA,
    )
    op.create_index(
        "ix_user_model_provider_keys_user",
        "user_model_provider_keys",
        ["user_id"],
        schema=APP_SCHEMA,
    )


def downgrade() -> None:
    op.drop_index("ix_user_model_provider_keys_user", table_name="user_model_provider_keys", schema=APP_SCHEMA)
    op.drop_table("user_model_provider_keys", schema=APP_SCHEMA)
    op.drop_column("users", "model_preferences_json", schema=APP_SCHEMA)
    op.drop_column("users", "model_provider_mode", schema=APP_SCHEMA)
