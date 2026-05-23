from __future__ import annotations

import inspect
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from src.auth.db import get_session
from src.auth.deps import current_user, require_chat_read, require_chat_run
from src.auth.models import User
from src.services.memory import get_memory_manager
from src.services.memory.models import ConversationTurn
from src.services.workspaces import WorkspaceContext

router = APIRouter(prefix="/api/threads", tags=["threads"])


class UpdateThreadPayload(BaseModel):
    title: str = Field(min_length=1, max_length=200)


@router.get("")
async def list_threads(
    agent: str | None = Query(default=None, max_length=32),
    limit: int = Query(default=50, ge=1, le=100),
    user: User = Depends(current_user),
    workspace: WorkspaceContext = Depends(require_chat_read),
    db: AsyncSession = Depends(get_session),
) -> dict[str, list[dict[str, Any]]]:
    repo = get_memory_manager(db, workspace).repo
    rows = await _maybe_await(repo.list_user_threads(user_id=user.id, agent=agent, limit=limit))
    return {"items": [_serialize_thread(row) for row in rows]}


@router.get("/{thread_id}/turns")
async def get_thread_turns(
    thread_id: str,
    limit: int = Query(default=200, ge=1, le=500),
    user: User = Depends(current_user),
    workspace: WorkspaceContext = Depends(require_chat_read),
    db: AsyncSession = Depends(get_session),
) -> dict[str, list[dict[str, Any]]]:
    repo = get_memory_manager(db, workspace).repo
    turns = await _maybe_await(repo.get_thread_turns(thread_id=thread_id, user_id=user.id, limit=limit))
    return {"items": [_serialize_turn(turn) for turn in turns]}


@router.patch("/{thread_id}")
async def update_thread(
    thread_id: str,
    payload: UpdateThreadPayload,
    user: User = Depends(current_user),
    workspace: WorkspaceContext = Depends(require_chat_run),
    db: AsyncSession = Depends(get_session),
) -> dict[str, bool]:
    repo = get_memory_manager(db, workspace).repo
    ok = await _maybe_await(repo.update_thread_title(thread_id=thread_id, user_id=user.id, title=payload.title))
    if not ok:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="thread not found")
    await db.commit()
    return {"ok": True}


@router.delete("/{thread_id}")
async def delete_thread(
    thread_id: str,
    user: User = Depends(current_user),
    workspace: WorkspaceContext = Depends(require_chat_run),
    db: AsyncSession = Depends(get_session),
) -> dict[str, bool]:
    repo = get_memory_manager(db, workspace).repo
    ok = await _maybe_await(repo.delete_thread(thread_id=thread_id, user_id=user.id))
    if not ok:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="thread not found")
    await db.commit()
    return {"ok": True}


def _serialize_thread(row: dict[str, Any]) -> dict[str, Any]:
    title = row.get("title") or _fallback_title(row.get("first_user_message"))
    return {
        "id": row["id"],
        "title": title,
        "short_summary": row.get("short_summary"),
        "turn_count": int(row.get("turn_count") or 0),
        "last_agent": row.get("last_agent"),
        "created_at": _iso(row.get("created_at")),
        "updated_at": _iso(row.get("updated_at")),
    }


def _serialize_turn(turn: ConversationTurn) -> dict[str, Any]:
    return {
        "id": turn.id,
        "role": turn.role,
        "agent": turn.agent,
        "content": turn.content,
        "metadata": turn.metadata,
        "created_at": _iso(turn.created_at),
    }


def _fallback_title(message: str | None) -> str:
    cleaned = " ".join((message or "").split())
    if not cleaned:
        return "Untitled"
    if len(cleaned) <= 60:
        return cleaned
    return cleaned[:57].rstrip() + "..."


def _iso(value: Any) -> str | None:
    if value is None:
        return None
    if hasattr(value, "isoformat"):
        return value.isoformat()
    return str(value)


async def _maybe_await(value):
    if inspect.isawaitable(value):
        return await value
    return value
