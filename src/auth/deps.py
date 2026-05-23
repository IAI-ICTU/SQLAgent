from __future__ import annotations

from collections.abc import AsyncIterator

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from src.adapters.database.base import DatabaseClient
from src.auth.db import get_session
from src.auth.models import User
from src.auth.roles import Role
from src.auth.sessions import get_session_user
from src.core.configs import config
from src.services.connections import ConnectionService
from src.services.schema_visibility import (
    ImportedTablesVisibilityClient,
    SchemaVisibilityClient,
    imported_tables_from_extras,
)
from src.services.workspaces import PermissionDenied, WorkspaceContext, WorkspaceNotFound, WorkspaceService


async def optional_user(
    request: Request,
    db: AsyncSession = Depends(get_session),
) -> User | None:
    session_id = request.cookies.get(config.SESSION_COOKIE_NAME)
    if not session_id:
        return None
    return await get_session_user(db, session_id)


async def current_user(
    user: User | None = Depends(optional_user),
) -> User:
    if user is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, detail="not authenticated")
    return user


async def workspace_context(
    request: Request,
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_session),
) -> WorkspaceContext:
    workspace_id = request.headers.get("X-Workspace-Id") or request.query_params.get("workspace_id")
    try:
        ctx = await WorkspaceService(db).resolve_or_raise(user, workspace_id=workspace_id)
        await db.commit()
        return ctx
    except WorkspaceNotFound as exc:
        await db.rollback()
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="workspace not found") from exc


def require_permission(permission: str):
    async def _dependency(
        request: Request,
        user: User = Depends(current_user),
        db: AsyncSession = Depends(get_session),
    ) -> WorkspaceContext:
        workspace_id = request.headers.get("X-Workspace-Id") or request.query_params.get("workspace_id")
        try:
            ctx = await WorkspaceService(db).require(user, permission, workspace_id=workspace_id)
            await db.commit()
            return ctx
        except WorkspaceNotFound as exc:
            await db.rollback()
            raise HTTPException(status.HTTP_404_NOT_FOUND, detail="workspace not found") from exc
        except PermissionDenied as exc:
            await db.rollback()
            raise HTTPException(status.HTTP_403_FORBIDDEN, detail=f"missing permission: {permission}") from exc

    return _dependency


require_connection_read = require_permission("connection.read")
require_connection_write = require_permission("connection.write")
require_chat_read = require_permission("chat.read")
require_chat_run = require_permission("chat.run")
require_knowledge_read = require_permission("knowledge.read")
require_knowledge_write = require_permission("knowledge.write")
require_dashboard_read = require_permission("dashboard.read")
require_dashboard_manage = require_permission("dashboard.manage")


async def active_db_client(
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_session),
    workspace: WorkspaceContext = Depends(require_connection_read),
) -> AsyncIterator[DatabaseClient]:
    service = ConnectionService(db)
    record = await service.get_active(user.id, workspace_id=workspace.workspace_id)
    if record is None:
        raise HTTPException(status.HTTP_409_CONFLICT, detail="no active database connection")
    if user.role != Role.ADMIN and record.db_type in {"postgres", "postgresql"} and record.database == config.META_DB_NAME:
        raise HTTPException(status.HTTP_403_FORBIDDEN, detail="metadata database is internal")

    raw_client = service.open_client(record)
    client = raw_client if user.role == Role.ADMIN else SchemaVisibilityClient(raw_client)
    imported_tables = imported_tables_from_extras(record.extras_json)
    if imported_tables is not None:
        client = ImportedTablesVisibilityClient(client, imported_tables)
    try:
        yield client
    finally:
        try:
            raw_client.close()
        except Exception:
            pass
