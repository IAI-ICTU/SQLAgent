"""
Dashboard router — pinned query tiles with optional auto-refresh.
"""
from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from src.adapters.database import DatabaseConnectionError
from src.adapters.database.base import DatabaseClient
from src.auth.db import get_session
from src.auth.deps import active_db_client, current_user, require_dashboard_manage, require_dashboard_read
from src.auth.models import Dashboard, DashboardTile, User
from src.routers.schemas import QueryResultDTO, serialize_query_result
from src.services.dashboard import DashboardService
from src.services.workspaces import WorkspaceContext

router = APIRouter(prefix="/api/dashboard", tags=["dashboard"])

TileType = Literal["table", "bar", "number"]


# ---------------------------------------------------------------------- #
# DTOs
# ---------------------------------------------------------------------- #


class TileIn(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    sql: str = Field(min_length=1, max_length=8000)
    tile_type: TileType
    config: dict[str, Any] | None = None


class TilePatch(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    sql: str | None = Field(default=None, min_length=1, max_length=8000)
    tile_type: TileType | None = None
    config: dict[str, Any] | None = None


class TileOut(BaseModel):
    id: str
    title: str
    sql: str
    tile_type: TileType
    config: dict[str, Any]
    position: int
    created_at: str
    updated_at: str


class DashboardSettingsPatch(BaseModel):
    auto_refresh_enabled: bool | None = None
    auto_refresh_seconds: int | None = Field(default=None, ge=10, le=3600)


class DashboardOut(BaseModel):
    id: str
    auto_refresh_enabled: bool
    auto_refresh_seconds: int
    tiles: list[TileOut]


class MovePayload(BaseModel):
    direction: Literal["up", "down"]


def _tile_out(record: DashboardTile) -> TileOut:
    return TileOut(
        id=record.id,
        title=record.title,
        sql=record.sql,
        tile_type=record.tile_type,  # type: ignore[arg-type]
        config=dict(record.config_json or {}),
        position=int(record.position),
        created_at=record.created_at.isoformat(),
        updated_at=record.updated_at.isoformat(),
    )


def _dashboard_out(dashboard: Dashboard, tiles: list[DashboardTile]) -> DashboardOut:
    return DashboardOut(
        id=dashboard.id,
        auto_refresh_enabled=bool(dashboard.auto_refresh_enabled),
        auto_refresh_seconds=int(dashboard.auto_refresh_seconds),
        tiles=[_tile_out(record) for record in tiles],
    )


# ---------------------------------------------------------------------- #
# Dashboard
# ---------------------------------------------------------------------- #


@router.get("", response_model=DashboardOut)
async def get_dashboard(
    user: User = Depends(current_user),
    workspace: WorkspaceContext = Depends(require_dashboard_read),
    db: AsyncSession = Depends(get_session),
):
    service = DashboardService(db)
    dashboard = await service.get_or_create(user.id, workspace=workspace)
    tiles = await service.list_tiles(dashboard.id)
    await db.commit()
    return _dashboard_out(dashboard, tiles)


@router.patch("/settings", response_model=DashboardOut)
async def update_settings(
    payload: DashboardSettingsPatch,
    user: User = Depends(current_user),
    workspace: WorkspaceContext = Depends(require_dashboard_manage),
    db: AsyncSession = Depends(get_session),
):
    service = DashboardService(db)
    dashboard = await service.get_or_create(user.id, workspace=workspace)
    try:
        await service.update_settings(
            dashboard=dashboard,
            auto_refresh_enabled=payload.auto_refresh_enabled,
            auto_refresh_seconds=payload.auto_refresh_seconds,
        )
        tiles = await service.list_tiles(dashboard.id)
        await db.commit()
    except ValueError as exc:
        await db.rollback()
        raise HTTPException(400, str(exc)) from exc
    return _dashboard_out(dashboard, tiles)


# ---------------------------------------------------------------------- #
# Tiles
# ---------------------------------------------------------------------- #


@router.post("/tiles", response_model=TileOut, status_code=201)
async def create_tile(
    payload: TileIn,
    user: User = Depends(current_user),
    workspace: WorkspaceContext = Depends(require_dashboard_manage),
    db: AsyncSession = Depends(get_session),
):
    service = DashboardService(db)
    dashboard = await service.get_or_create(user.id, workspace=workspace)
    try:
        record = await service.create_tile(
            dashboard=dashboard,
            title=payload.title,
            sql=payload.sql,
            tile_type=payload.tile_type,
            config=payload.config,
        )
        await db.commit()
    except ValueError as exc:
        await db.rollback()
        raise HTTPException(400, str(exc)) from exc
    return _tile_out(record)


@router.patch("/tiles/{tile_id}", response_model=TileOut)
async def update_tile(
    tile_id: str,
    payload: TilePatch,
    user: User = Depends(current_user),
    workspace: WorkspaceContext = Depends(require_dashboard_manage),
    db: AsyncSession = Depends(get_session),
):
    service = DashboardService(db)
    try:
        record = await service.update_tile(
            user_id=user.id,
            workspace_id=workspace.workspace_id,
            tile_id=tile_id,
            payload=payload.model_dump(exclude_unset=True),
        )
        await db.commit()
    except LookupError as exc:
        raise HTTPException(404, "tile not found") from exc
    except ValueError as exc:
        await db.rollback()
        raise HTTPException(400, str(exc)) from exc
    return _tile_out(record)


@router.delete("/tiles/{tile_id}", status_code=204)
async def delete_tile(
    tile_id: str,
    user: User = Depends(current_user),
    workspace: WorkspaceContext = Depends(require_dashboard_manage),
    db: AsyncSession = Depends(get_session),
):
    service = DashboardService(db)
    await service.delete_tile(user_id=user.id, workspace_id=workspace.workspace_id, tile_id=tile_id)
    await db.commit()


@router.post("/tiles/{tile_id}/move", status_code=204)
async def move_tile(
    tile_id: str,
    payload: MovePayload,
    user: User = Depends(current_user),
    workspace: WorkspaceContext = Depends(require_dashboard_manage),
    db: AsyncSession = Depends(get_session),
):
    service = DashboardService(db)
    try:
        await service.move_tile(
            user_id=user.id,
            workspace_id=workspace.workspace_id,
            tile_id=tile_id,
            direction=payload.direction,
        )
        await db.commit()
    except LookupError as exc:
        raise HTTPException(404, "tile not found") from exc
    except ValueError as exc:
        await db.rollback()
        raise HTTPException(400, str(exc)) from exc


@router.get("/tiles/{tile_id}/data", response_model=QueryResultDTO)
async def get_tile_data(
    tile_id: str,
    user: User = Depends(current_user),
    workspace: WorkspaceContext = Depends(require_dashboard_read),
    db: AsyncSession = Depends(get_session),
    client: DatabaseClient = Depends(active_db_client),
):
    service = DashboardService(db)
    tile = await service.get_tile(user_id=user.id, workspace_id=workspace.workspace_id, tile_id=tile_id)
    if tile is None:
        raise HTTPException(404, "tile not found")
    try:
        result = service.execute_tile(tile=tile, client=client)
    except DatabaseConnectionError as exc:
        raise HTTPException(503, str(exc)) from exc
    except Exception as exc:
        raise HTTPException(400, f"{type(exc).__name__}: {exc}") from exc
    return serialize_query_result(result, sql=tile.sql)
