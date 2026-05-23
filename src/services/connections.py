from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.adapters.database.base import ConnectionSpec, DatabaseClient, build_client
from src.auth.crypto import decrypt, encrypt
from src.auth.models import ActiveConnection, UserDbConnection
from src.auth.roles import Role
from src.core.configs import config
from src.services.workspaces import WorkspaceContext


class ConnectionService:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def list_for_user(self, user_id: str, *, workspace_id: str) -> list[UserDbConnection]:
        return list(
            (
                await self.db.execute(
                    select(UserDbConnection)
                    .where(UserDbConnection.user_id == user_id)
                    .where(UserDbConnection.workspace_id == workspace_id)
                    .where(UserDbConnection.deleted_at.is_(None))
                    .order_by(UserDbConnection.created_at.desc())
                )
            ).scalars()
        )

    async def get(self, user_id: str, conn_id: str, *, workspace_id: str) -> UserDbConnection | None:
        return (
            await self.db.execute(
                select(UserDbConnection).where(
                    UserDbConnection.id == conn_id,
                    UserDbConnection.user_id == user_id,
                    UserDbConnection.workspace_id == workspace_id,
                    UserDbConnection.deleted_at.is_(None),
                )
            )
        ).scalar_one_or_none()

    async def create(
        self,
        *,
        user_id: str,
        workspace: WorkspaceContext,
        payload: dict[str, Any],
        actor_role: str = Role.USER,
    ) -> UserDbConnection:
        payload = _normalize_payload(payload)
        _guard_metadata_connection(payload, actor_role=actor_role)
        password = payload.pop("password", None)
        record = UserDbConnection(
            organization_id=workspace.organization_id,
            workspace_id=workspace.workspace_id,
            user_id=user_id,
            password_enc=encrypt(password) if password else None,
            **payload,
        )
        self.db.add(record)
        await self.db.flush()
        return record

    async def update(
        self,
        *,
        user_id: str,
        workspace_id: str,
        conn_id: str,
        payload: dict[str, Any],
        actor_role: str = Role.USER,
    ) -> UserDbConnection:
        record = await self.get(user_id, conn_id, workspace_id=workspace_id)
        if record is None:
            raise LookupError("connection not found")

        payload = _normalize_payload(payload)
        merged = {
            "db_type": record.db_type,
            "database": record.database,
            **payload,
        }
        _guard_metadata_connection(merged, actor_role=actor_role)
        if "password" in payload:
            password = payload.pop("password")
            if password:
                record.password_enc = encrypt(password)
        for key, value in payload.items():
            setattr(record, key, value)
        record.updated_at = datetime.now(timezone.utc)
        await self.db.flush()
        return record

    async def delete(self, *, user_id: str, workspace_id: str, conn_id: str) -> None:
        await self.db.execute(
            delete(ActiveConnection).where(
                ActiveConnection.user_id == user_id,
                ActiveConnection.workspace_id == workspace_id,
                ActiveConnection.connection_id == conn_id,
            )
        )
        record = await self.get(user_id, conn_id, workspace_id=workspace_id)
        if record is not None:
            record.deleted_at = datetime.now(timezone.utc)
            record.updated_at = record.deleted_at
        await self.db.flush()

    async def mark_test_result(
        self,
        *,
        user_id: str,
        workspace_id: str,
        conn_id: str,
        ok: bool,
    ) -> None:
        record = await self.get(user_id, conn_id, workspace_id=workspace_id)
        if record is None:
            return
        record.status = "ready" if ok else "error"
        record.last_tested_at = datetime.now(timezone.utc)
        record.updated_at = record.last_tested_at
        await self.db.flush()

    def to_spec(self, record: UserDbConnection) -> ConnectionSpec:
        return ConnectionSpec(
            db_type=record.db_type,
            host=record.host,
            port=record.port,
            username=record.username,
            password=decrypt(record.password_enc) if record.password_enc else None,
            database=record.database,
            ssl_mode=record.ssl_mode,
            extras=record.extras_json,
        )

    def open_client(self, record: UserDbConnection) -> DatabaseClient:
        return build_client(self.to_spec(record))

    async def get_active(self, user_id: str, *, workspace_id: str) -> UserDbConnection | None:
        link = (
            await self.db.execute(
                select(ActiveConnection).where(
                    ActiveConnection.user_id == user_id,
                    ActiveConnection.workspace_id == workspace_id,
                )
            )
        ).scalar_one_or_none()
        if link is None:
            return None
        return await self.get(user_id, link.connection_id, workspace_id=workspace_id)

    async def set_active(self, user_id: str, conn_id: str, *, workspace_id: str) -> None:
        record = await self.get(user_id, conn_id, workspace_id=workspace_id)
        if record is None:
            raise LookupError("connection not found")
        await self.db.execute(
            delete(ActiveConnection).where(
                ActiveConnection.user_id == user_id,
                ActiveConnection.workspace_id == workspace_id,
            )
        )
        self.db.add(ActiveConnection(user_id=user_id, workspace_id=workspace_id, connection_id=conn_id))
        record.last_used_at = datetime.now(timezone.utc)
        record.status = "ready"

    async def clear_active(self, user_id: str, *, workspace_id: str) -> None:
        await self.db.execute(
            delete(ActiveConnection).where(
                ActiveConnection.user_id == user_id,
                ActiveConnection.workspace_id == workspace_id,
            )
        )


def _normalize_payload(payload: dict[str, Any]) -> dict[str, Any]:
    payload = dict(payload)
    if "extras" in payload:
        payload["extras_json"] = payload.pop("extras")
    return payload


def _guard_metadata_connection(payload: dict[str, Any], *, actor_role: str) -> None:
    db_type = str(payload.get("db_type") or "").lower()
    database = str(payload.get("database") or "").strip()
    if actor_role != Role.ADMIN and db_type in {"postgres", "postgresql"} and database == config.META_DB_NAME:
        raise PermissionError("metadata database connections are admin-only")
