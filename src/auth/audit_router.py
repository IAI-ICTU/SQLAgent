from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from fastapi.responses import JSONResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.auth.admin_deps import require_admin
from src.auth.db import get_session
from src.auth.models import AuditEvent, User
from src.services.retention import RetentionService

router = APIRouter(prefix="/api/admin/audit", tags=["admin"])


def _iso(value) -> str | None:
    return value.isoformat() if value else None


@router.get("")
async def list_audit_events(
    _: User = Depends(require_admin),
    db: AsyncSession = Depends(get_session),
    event_type: str | None = Query(default=None, max_length=96),
    limit: int = Query(default=100, ge=1, le=500),
) -> JSONResponse:
    stmt = select(AuditEvent).order_by(AuditEvent.created_at.desc()).limit(limit)
    if event_type:
        stmt = stmt.where(AuditEvent.event_type == event_type)
    rows = (await db.execute(stmt)).scalars().all()
    return JSONResponse(
        {
            "items": [
                {
                    "id": row.id,
                    "organization_id": row.organization_id,
                    "workspace_id": row.workspace_id,
                    "actor_user_id": row.actor_user_id,
                    "event_type": row.event_type,
                    "stage": row.stage,
                    "action": row.action,
                    "severity": row.severity,
                    "reason": row.reason,
                    "agent": row.agent,
                    "tool_name": row.tool_name,
                    "metadata": row.metadata_json or {},
                    "created_at": _iso(row.created_at),
                    "purge_after": _iso(row.purge_after),
                }
                for row in rows
            ]
        }
    )


@router.post("/retention/run")
async def run_retention_once(
    _: User = Depends(require_admin),
    db: AsyncSession = Depends(get_session),
) -> JSONResponse:
    counts = await RetentionService(db).run_once()
    await db.commit()
    return JSONResponse({"ok": True, "purged": counts})
