from __future__ import annotations

from datetime import datetime, timezone
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from src.adapters.database.base import ConnectionSpec, DatabaseClient, build_client
from src.auth.db import get_session
from src.auth.deps import current_user, require_connection_read, require_connection_write
from src.auth.models import User
from src.auth.roles import Role
from src.core.configs import config
from src.services.connections import ConnectionService
from src.services.schema_visibility import (
    IMPORTED_TABLES_EXTRAS_KEY,
    SchemaVisibilityClient,
    build_imported_tables_config,
    imported_tables_from_extras,
)
from src.services.workspaces import WorkspaceContext

router = APIRouter(prefix="/api/connections", tags=["connections"])

DbType = Literal["postgresql", "mysql", "sqlite"]


class ConnectionIn(BaseModel):
    name: str = Field(min_length=1, max_length=128)
    db_type: DbType
    host: str | None = None
    port: int | None = None
    username: str | None = None
    password: str | None = None
    database: str | None = None
    ssl_mode: str | None = None
    extras: dict | None = None


class ConnectionPatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=128)
    host: str | None = None
    port: int | None = None
    username: str | None = None
    password: str | None = None
    database: str | None = None
    ssl_mode: str | None = None
    extras: dict | None = None


class ConnectionOut(BaseModel):
    id: str
    name: str
    db_type: DbType
    host: str | None
    port: int | None
    username: str | None
    database: str | None
    ssl_mode: str | None
    extras: dict | None
    created_at: str
    last_used_at: str | None
    last_tested_at: str | None = None
    status: str = "untested"
    is_active: bool


class ImportableTableOut(BaseModel):
    name: str
    schema_name: str = Field(alias="schema")
    row_count: int | None = None
    column_count: int
    primary_key_count: int
    foreign_key_count: int
    imported: bool
    columns: list[str] = Field(default_factory=list)

    model_config = {"populate_by_name": True}


class ImportedTablesOut(BaseModel):
    connection_id: str
    connection_name: str
    schema_name: str = Field(alias="schema")
    configured: bool
    imported_tables: list[str]
    table_count: int
    imported_count: int
    tables: list[ImportableTableOut]

    model_config = {"populate_by_name": True}


class ImportedTablesIn(BaseModel):
    schema_name: str = Field(default="public", alias="schema", min_length=1, max_length=128)
    tables: list[str] = Field(default_factory=list)

    model_config = {"populate_by_name": True}


def _to_out(record, active_id: str | None) -> ConnectionOut:
    return ConnectionOut(
        id=record.id,
        name=record.name,
        db_type=record.db_type,
        host=record.host,
        port=record.port,
        username=record.username,
        database=record.database,
        ssl_mode=record.ssl_mode,
        extras=record.extras_json,
        created_at=record.created_at.isoformat(),
        last_used_at=record.last_used_at.isoformat() if record.last_used_at else None,
        last_tested_at=record.last_tested_at.isoformat() if record.last_tested_at else None,
        status=record.status,
        is_active=(active_id == record.id),
    )


def _imported_tables_out(record, info, imported_names: set[str], *, configured: bool) -> ImportedTablesOut:
    tables = [
        _table_to_importable(table, imported=table.name in imported_names)
        for table in info.tables
    ]
    return ImportedTablesOut(
        connection_id=record.id,
        connection_name=record.name,
        schema=info.schema,
        configured=configured,
        imported_tables=sorted(imported_names, key=str.lower),
        table_count=len(tables),
        imported_count=sum(1 for table in tables if table.imported),
        tables=tables,
    )


def _table_to_importable(table, *, imported: bool) -> ImportableTableOut:
    return ImportableTableOut(
        name=table.name,
        schema=table.schema,
        row_count=table.row_count,
        column_count=len(table.columns),
        primary_key_count=sum(1 for column in table.columns if column.is_primary_key),
        foreign_key_count=len(table.foreign_keys),
        imported=imported,
        columns=[column.name for column in table.columns[:8]],
    )


def _assert_connection_visible(user: User, record) -> None:
    if user.role != Role.ADMIN and record.db_type in {"postgres", "postgresql"} and record.database == config.META_DB_NAME:
        raise HTTPException(403, "metadata database connections are admin-only")


def _source_client_for_import(service: ConnectionService, record, user: User) -> DatabaseClient:
    raw_client = service.open_client(record)
    return raw_client if user.role == Role.ADMIN else SchemaVisibilityClient(raw_client)


def _selected_imported_names(record, info) -> tuple[set[str], bool]:
    imported = imported_tables_from_extras(record.extras_json)
    if imported is None:
        return {table.name for table in info.tables}, False
    visible = {table.name for table in info.tables}
    return {table for table in imported.tables if table in visible}, True


@router.get("", response_model=list[ConnectionOut])
async def list_connections(
    user: User = Depends(current_user),
    workspace: WorkspaceContext = Depends(require_connection_read),
    db: AsyncSession = Depends(get_session),
):
    service = ConnectionService(db)
    items = await service.list_for_user(user.id, workspace_id=workspace.workspace_id)
    active = await service.get_active(user.id, workspace_id=workspace.workspace_id)
    active_id = active.id if active else None
    return [_to_out(record, active_id) for record in items]


@router.post("", response_model=ConnectionOut, status_code=201)
async def create_connection(
    payload: ConnectionIn,
    user: User = Depends(current_user),
    workspace: WorkspaceContext = Depends(require_connection_write),
    db: AsyncSession = Depends(get_session),
):
    service = ConnectionService(db)
    try:
        record = await service.create(
            user_id=user.id,
            workspace=workspace,
            payload=payload.model_dump(),
            actor_role=user.role,
        )
        await db.commit()
    except PermissionError as exc:
        await db.rollback()
        raise HTTPException(403, str(exc)) from exc
    except IntegrityError as exc:
        await db.rollback()
        raise HTTPException(409, "connection name already exists") from exc
    return _to_out(record, None)


@router.post("/test")
async def test_connection(
    payload: ConnectionIn,
    user: User = Depends(current_user),
):
    if (
        user.role != Role.ADMIN
        and payload.db_type == "postgresql"
        and (payload.database or "").strip() == config.META_DB_NAME
    ):
        raise HTTPException(403, "metadata database connections are admin-only")
    spec = ConnectionSpec(
        db_type=payload.db_type,
        host=payload.host,
        port=payload.port,
        username=payload.username,
        password=payload.password,
        database=payload.database,
        ssl_mode=payload.ssl_mode,
        extras=payload.extras,
    )
    client: DatabaseClient | None = None
    try:
        client = build_client(spec)
        client.check_connection()
        return {"ok": True}
    except Exception as exc:
        return {"ok": False, "error": f"{type(exc).__name__}: {exc}"}
    finally:
        if client is not None:
            try:
                client.close()
            except Exception:
                pass


@router.get("/active", response_model=ConnectionOut | None)
async def get_active(
    user: User = Depends(current_user),
    workspace: WorkspaceContext = Depends(require_connection_read),
    db: AsyncSession = Depends(get_session),
):
    service = ConnectionService(db)
    record = await service.get_active(user.id, workspace_id=workspace.workspace_id)
    if record is None:
        return None
    return _to_out(record, record.id)


@router.get("/active/imported-tables", response_model=ImportedTablesOut)
async def get_active_imported_tables(
    schema: str = Query(default="public", min_length=1, max_length=128),
    user: User = Depends(current_user),
    workspace: WorkspaceContext = Depends(require_connection_read),
    db: AsyncSession = Depends(get_session),
):
    service = ConnectionService(db)
    record = await service.get_active(user.id, workspace_id=workspace.workspace_id)
    if record is None:
        raise HTTPException(409, "no active database connection")
    _assert_connection_visible(user, record)

    client = _source_client_for_import(service, record, user)
    try:
        info = client.introspect(schema)
    except Exception as exc:
        raise HTTPException(503, f"schema introspection failed: {type(exc).__name__}: {exc}") from exc
    finally:
        try:
            client.close()
        except Exception:
            pass

    imported_names, configured = _selected_imported_names(record, info)
    return _imported_tables_out(record, info, imported_names, configured=configured)


@router.put("/active/imported-tables", response_model=ImportedTablesOut)
async def save_active_imported_tables(
    payload: ImportedTablesIn,
    user: User = Depends(current_user),
    workspace: WorkspaceContext = Depends(require_connection_write),
    db: AsyncSession = Depends(get_session),
):
    selected_raw = [str(table).strip() for table in payload.tables if str(table).strip()]
    if not selected_raw:
        raise HTTPException(422, "select at least one table to import")

    service = ConnectionService(db)
    record = await service.get_active(user.id, workspace_id=workspace.workspace_id)
    if record is None:
        raise HTTPException(409, "no active database connection")
    _assert_connection_visible(user, record)

    client = _source_client_for_import(service, record, user)
    try:
        info = client.introspect(payload.schema_name)
    except Exception as exc:
        raise HTTPException(503, f"schema introspection failed: {type(exc).__name__}: {exc}") from exc
    finally:
        try:
            client.close()
        except Exception:
            pass

    available_by_lower = {table.name.lower(): table.name for table in info.tables}
    selected_names: list[str] = []
    missing: list[str] = []
    seen: set[str] = set()
    for raw_name in selected_raw:
        name = available_by_lower.get(raw_name.lower())
        if name is None:
            missing.append(raw_name)
            continue
        if name.lower() in seen:
            continue
        seen.add(name.lower())
        selected_names.append(name)
    if missing:
        raise HTTPException(400, f"table(s) not found in schema '{info.schema}': {', '.join(missing[:8])}")

    extras = dict(record.extras_json or {})
    extras[IMPORTED_TABLES_EXTRAS_KEY] = build_imported_tables_config(info.schema, selected_names)
    record.extras_json = extras
    record.updated_at = datetime.now(timezone.utc)
    await db.flush()
    await db.commit()

    return _imported_tables_out(record, info, set(selected_names), configured=True)


@router.delete("/active", status_code=204)
async def clear_active(
    user: User = Depends(current_user),
    workspace: WorkspaceContext = Depends(require_connection_write),
    db: AsyncSession = Depends(get_session),
):
    service = ConnectionService(db)
    await service.clear_active(user.id, workspace_id=workspace.workspace_id)
    await db.commit()


@router.patch("/{conn_id}", response_model=ConnectionOut)
async def update_connection(
    conn_id: str,
    payload: ConnectionPatch,
    user: User = Depends(current_user),
    workspace: WorkspaceContext = Depends(require_connection_write),
    db: AsyncSession = Depends(get_session),
):
    service = ConnectionService(db)
    try:
        record = await service.update(
            user_id=user.id,
            workspace_id=workspace.workspace_id,
            conn_id=conn_id,
            payload=payload.model_dump(exclude_unset=True),
            actor_role=user.role,
        )
        active = await service.get_active(user.id, workspace_id=workspace.workspace_id)
        if active is not None and active.id == record.id:
            await service.clear_active(user.id, workspace_id=workspace.workspace_id)
            active = None
        await db.commit()
    except LookupError as exc:
        raise HTTPException(404, "connection not found") from exc
    except PermissionError as exc:
        await db.rollback()
        raise HTTPException(403, str(exc)) from exc
    except IntegrityError as exc:
        await db.rollback()
        raise HTTPException(409, "connection name already exists") from exc
    return _to_out(record, active.id if active else None)


@router.delete("/{conn_id}", status_code=204)
async def delete_connection(
    conn_id: str,
    user: User = Depends(current_user),
    workspace: WorkspaceContext = Depends(require_connection_write),
    db: AsyncSession = Depends(get_session),
):
    service = ConnectionService(db)
    await service.delete(user_id=user.id, workspace_id=workspace.workspace_id, conn_id=conn_id)
    await db.commit()


@router.post("/{conn_id}/activate", response_model=ConnectionOut)
async def activate_connection(
    conn_id: str,
    user: User = Depends(current_user),
    workspace: WorkspaceContext = Depends(require_connection_write),
    db: AsyncSession = Depends(get_session),
):
    service = ConnectionService(db)

    record = await service.get(user.id, conn_id, workspace_id=workspace.workspace_id)
    if record is None:
        raise HTTPException(404, "connection not found")

    spec = service.to_spec(record)
    client: DatabaseClient | None = None
    try:
        client = build_client(spec)
        client.check_connection()
    except Exception as exc:
        raise HTTPException(400, f"connection test failed: {type(exc).__name__}: {exc}") from exc
    finally:
        if client is not None:
            try:
                client.close()
            except Exception:
                pass

    await service.mark_test_result(
        user_id=user.id,
        workspace_id=workspace.workspace_id,
        conn_id=conn_id,
        ok=True,
    )
    await service.set_active(user.id, conn_id, workspace_id=workspace.workspace_id)
    await db.commit()
    return _to_out(record, conn_id)
