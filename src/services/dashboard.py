"""
Dashboard service.

One ``Dashboard`` per user with pinned ``DashboardTile`` rows. Each tile stores
a SQL query plus metadata describing how to render it (table / bar / number).

Tile execution always runs against the user's currently active database
connection — tiles are NOT tied to a specific connection record. If the active
connection schema differs, the tile may error; the UI surfaces the error.
"""
from __future__ import annotations

from typing import Any
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.adapters.database.base import DatabaseClient
from src.auth.models import Dashboard, DashboardTile
from src.domains.database import QueryResult
from src.services.workspaces import WorkspaceContext


_VALID_TILE_TYPES = frozenset({"table", "bar", "number"})
_MAX_AUTO_REFRESH_SECONDS = 3600
_MIN_AUTO_REFRESH_SECONDS = 10
_MAX_TITLE_LEN = 200
_MAX_SQL_LEN = 8000


class DashboardService:
    def __init__(self, db: AsyncSession):
        self.db = db

    # ------------------------------------------------------------------ #
    # Dashboard
    # ------------------------------------------------------------------ #

    async def get_or_create(self, user_id: str, *, workspace: WorkspaceContext) -> Dashboard:
        row = await self.db.execute(
            select(Dashboard).where(
                Dashboard.user_id == user_id,
                Dashboard.workspace_id == workspace.workspace_id,
                Dashboard.deleted_at.is_(None),
            )
        )
        record = row.scalar_one_or_none()
        if record is not None:
            return record
        record = Dashboard(
            organization_id=workspace.organization_id,
            workspace_id=workspace.workspace_id,
            user_id=user_id,
        )
        self.db.add(record)
        await self.db.flush()
        return record

    async def list_tiles(self, dashboard_id: str) -> list[DashboardTile]:
        rows = await self.db.execute(
            select(DashboardTile)
            .where(DashboardTile.dashboard_id == dashboard_id)
            .where(DashboardTile.deleted_at.is_(None))
            .order_by(DashboardTile.position.asc(), DashboardTile.created_at.asc())
        )
        return list(rows.scalars())

    async def update_settings(
        self,
        *,
        dashboard: Dashboard,
        auto_refresh_enabled: bool | None = None,
        auto_refresh_seconds: int | None = None,
    ) -> Dashboard:
        if auto_refresh_enabled is not None:
            dashboard.auto_refresh_enabled = bool(auto_refresh_enabled)
        if auto_refresh_seconds is not None:
            seconds = int(auto_refresh_seconds)
            if seconds < _MIN_AUTO_REFRESH_SECONDS or seconds > _MAX_AUTO_REFRESH_SECONDS:
                raise ValueError(
                    f"auto_refresh_seconds must be between "
                    f"{_MIN_AUTO_REFRESH_SECONDS} and {_MAX_AUTO_REFRESH_SECONDS}"
                )
            dashboard.auto_refresh_seconds = seconds
        await self.db.flush()
        return dashboard

    # ------------------------------------------------------------------ #
    # Tiles
    # ------------------------------------------------------------------ #

    async def get_tile(self, *, user_id: str, workspace_id: str, tile_id: str) -> DashboardTile | None:
        row = await self.db.execute(
            select(DashboardTile)
            .join(Dashboard, Dashboard.id == DashboardTile.dashboard_id)
            .where(
                DashboardTile.id == tile_id,
                Dashboard.user_id == user_id,
                Dashboard.workspace_id == workspace_id,
                Dashboard.deleted_at.is_(None),
                DashboardTile.deleted_at.is_(None),
            )
        )
        return row.scalar_one_or_none()

    async def create_tile(
        self,
        *,
        dashboard: Dashboard,
        title: str,
        sql: str,
        tile_type: str,
        config: dict[str, Any] | None = None,
    ) -> DashboardTile:
        title_clean = (title or "").strip()
        sql_clean = (sql or "").strip()
        if not title_clean:
            raise ValueError("title must not be empty")
        if not sql_clean:
            raise ValueError("sql must not be empty")
        if len(title_clean) > _MAX_TITLE_LEN:
            raise ValueError(f"title too long (max {_MAX_TITLE_LEN} chars)")
        if len(sql_clean) > _MAX_SQL_LEN:
            raise ValueError(f"sql too long (max {_MAX_SQL_LEN} chars)")
        if tile_type not in _VALID_TILE_TYPES:
            raise ValueError(f"tile_type must be one of {sorted(_VALID_TILE_TYPES)}")

        next_position = await self._next_position(dashboard.id)
        record = DashboardTile(
            organization_id=dashboard.organization_id,
            workspace_id=dashboard.workspace_id,
            dashboard_id=dashboard.id,
            connection_id=dashboard.connection_id,
            title=title_clean,
            sql=sql_clean,
            tile_type=tile_type,
            config_json=_clean_config(config),
            position=next_position,
        )
        self.db.add(record)
        await self.db.flush()
        return record

    async def update_tile(
        self,
        *,
        user_id: str,
        workspace_id: str,
        tile_id: str,
        payload: dict[str, Any],
    ) -> DashboardTile:
        record = await self.get_tile(user_id=user_id, workspace_id=workspace_id, tile_id=tile_id)
        if record is None:
            raise LookupError("tile not found")
        if "title" in payload:
            title = (payload["title"] or "").strip()
            if not title:
                raise ValueError("title must not be empty")
            if len(title) > _MAX_TITLE_LEN:
                raise ValueError(f"title too long (max {_MAX_TITLE_LEN} chars)")
            record.title = title
        if "tile_type" in payload:
            tile_type = payload["tile_type"]
            if tile_type not in _VALID_TILE_TYPES:
                raise ValueError(f"tile_type must be one of {sorted(_VALID_TILE_TYPES)}")
            record.tile_type = tile_type
        if "config" in payload:
            record.config_json = _clean_config(payload["config"])
        if "sql" in payload:
            sql = (payload["sql"] or "").strip()
            if not sql:
                raise ValueError("sql must not be empty")
            if len(sql) > _MAX_SQL_LEN:
                raise ValueError(f"sql too long (max {_MAX_SQL_LEN} chars)")
            record.sql = sql
        await self.db.flush()
        return record

    async def delete_tile(self, *, user_id: str, workspace_id: str, tile_id: str) -> None:
        record = await self.get_tile(user_id=user_id, workspace_id=workspace_id, tile_id=tile_id)
        if record is None:
            return
        deleted_position = record.position
        dashboard_id = record.dashboard_id
        record.deleted_at = datetime.now(timezone.utc)
        # reflow positions
        rows = await self.db.execute(
            select(DashboardTile)
            .where(
                DashboardTile.dashboard_id == dashboard_id,
                DashboardTile.deleted_at.is_(None),
                DashboardTile.position > deleted_position,
            )
        )
        for tile in rows.scalars():
            tile.position -= 1
        await self.db.flush()

    async def move_tile(
        self,
        *,
        user_id: str,
        workspace_id: str,
        tile_id: str,
        direction: str,
    ) -> None:
        if direction not in {"up", "down"}:
            raise ValueError("direction must be 'up' or 'down'")
        record = await self.get_tile(user_id=user_id, workspace_id=workspace_id, tile_id=tile_id)
        if record is None:
            raise LookupError("tile not found")
        target_position = record.position - 1 if direction == "up" else record.position + 1
        if target_position < 0:
            return
        neighbor_row = await self.db.execute(
            select(DashboardTile).where(
                DashboardTile.dashboard_id == record.dashboard_id,
                DashboardTile.position == target_position,
                DashboardTile.deleted_at.is_(None),
            )
        )
        neighbor = neighbor_row.scalar_one_or_none()
        if neighbor is None:
            return
        record.position, neighbor.position = neighbor.position, record.position
        await self.db.flush()

    # ------------------------------------------------------------------ #
    # Tile execution
    # ------------------------------------------------------------------ #

    def execute_tile(
        self,
        *,
        tile: DashboardTile,
        client: DatabaseClient,
        limit: int = 200,
    ) -> QueryResult:
        return client.execute_sql(tile.sql, limit=limit)

    # ------------------------------------------------------------------ #
    # Internal helpers
    # ------------------------------------------------------------------ #

    async def _next_position(self, dashboard_id: str) -> int:
        rows = await self.db.execute(
            select(DashboardTile.position)
            .where(DashboardTile.dashboard_id == dashboard_id)
            .where(DashboardTile.deleted_at.is_(None))
            .order_by(DashboardTile.position.desc())
            .limit(1)
        )
        last = rows.scalar_one_or_none()
        return 0 if last is None else int(last) + 1


def _clean_config(value: Any) -> dict[str, Any]:
    if not isinstance(value, dict):
        return {}
    out: dict[str, Any] = {}
    for k, v in value.items():
        if not isinstance(k, str):
            continue
        if isinstance(v, (str, int, float, bool)) or v is None:
            out[k] = v
    return out
