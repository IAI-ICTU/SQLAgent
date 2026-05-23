from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from src.auth.db import get_session
from src.auth.deps import current_user
from src.auth.models import User
from src.services.workspaces import PermissionDenied, WorkspaceNotFound, WorkspaceService

router = APIRouter(prefix="/api/workspaces", tags=["workspaces"])


class WorkspaceOut(BaseModel):
    id: str
    organization_id: str
    organization_name: str
    name: str
    slug: str
    is_personal: bool
    role: str
    is_active: bool
    created_at: str
    updated_at: str


def _iso(value) -> str | None:
    return value.isoformat() if value else None


def _workspace_out(row: dict) -> WorkspaceOut:
    return WorkspaceOut(
        id=row["id"],
        organization_id=row["organization_id"],
        organization_name=row["organization_name"],
        name=row["name"],
        slug=row["slug"],
        is_personal=bool(row["is_personal"]),
        role=row["role"],
        is_active=bool(row["is_active"]),
        created_at=_iso(row["created_at"]) or "",
        updated_at=_iso(row["updated_at"]) or "",
    )


@router.get("", response_model=list[WorkspaceOut])
async def list_workspaces(
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_session),
):
    service = WorkspaceService(db)
    await service.ensure_personal_workspace(user)
    rows = await service.list_for_user(user)
    await db.commit()
    return [_workspace_out(row) for row in rows]


@router.post("/{workspace_id}/switch")
async def switch_workspace(
    workspace_id: str,
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_session),
) -> JSONResponse:
    try:
        ctx = await WorkspaceService(db).switch(user, workspace_id)
        await db.commit()
    except WorkspaceNotFound as exc:
        await db.rollback()
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="workspace not found") from exc
    return JSONResponse({"ok": True, "workspace_id": ctx.workspace_id})


@router.get("/{workspace_id}/members")
async def list_members(
    workspace_id: str,
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_session),
) -> JSONResponse:
    try:
        rows = await WorkspaceService(db).list_members(user, workspace_id)
        await db.commit()
    except WorkspaceNotFound as exc:
        await db.rollback()
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="workspace not found") from exc
    except PermissionDenied as exc:
        await db.rollback()
        raise HTTPException(status.HTTP_403_FORBIDDEN, detail="missing permission: workspace.read") from exc
    return JSONResponse(
        {
            "items": [
                {
                    "user_id": row["user_id"],
                    "email": row["email"],
                    "name": row["name"],
                    "role": row["role"],
                    "status": row["status"],
                    "created_at": _iso(row["created_at"]),
                }
                for row in rows
            ]
        }
    )
