from __future__ import annotations

import re
import uuid
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.auth.models import AgentRun, ConversationMessage, ConversationThread, MemoryItem as MemoryItemRow, ToolCall
from src.services.memory.models import ConversationTurn, MemoryItem
from src.services.workspaces import WorkspaceContext


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _new_id() -> str:
    return str(uuid.uuid4())


class MemoryRepository:
    """SQLAlchemy-backed repository for workspace conversation and memory data."""

    def __init__(self, db: AsyncSession, workspace: WorkspaceContext) -> None:
        self.db = db
        self.workspace = workspace

    async def ensure_schema(self) -> None:
        # Storage v2 is Alembic-managed. This method remains as a no-op
        # compatibility hook for older tests/extensions.
        return None

    async def upsert_thread(self, *, thread_id: str, user_id: str, title: str | None = None) -> None:
        row = await self.get_thread(thread_id)
        now = _utcnow()
        if row is None:
            self.db.add(
                ConversationThread(
                    id=thread_id,
                    organization_id=self.workspace.organization_id,
                    workspace_id=self.workspace.workspace_id,
                    user_id=user_id,
                    title=_derive_title(title or "", limit=120) if title else None,
                    metadata_json={},
                    created_at=now,
                    updated_at=now,
                )
            )
        else:
            record = (
                await self.db.execute(
                    select(ConversationThread).where(
                        ConversationThread.id == thread_id,
                        ConversationThread.workspace_id == self.workspace.workspace_id,
                        ConversationThread.user_id == user_id,
                    )
                )
            ).scalar_one_or_none()
            if record is not None:
                record.title = record.title or (_derive_title(title or "", limit=120) if title else None)
                record.updated_at = now
        await self.db.flush()

    async def get_thread(self, thread_id: str) -> dict[str, Any] | None:
        record = (
            await self.db.execute(
                select(ConversationThread).where(
                    ConversationThread.id == thread_id,
                    ConversationThread.workspace_id == self.workspace.workspace_id,
                    ConversationThread.deleted_at.is_(None),
                )
            )
        ).scalar_one_or_none()
        return _thread_dict(record) if record is not None else None

    async def list_user_threads(
        self,
        *,
        user_id: str,
        agent: str | None = None,
        limit: int = 50,
    ) -> list[dict[str, Any]]:
        sub_first = (
            select(ConversationMessage.content)
            .where(
                ConversationMessage.thread_id == ConversationThread.id,
                ConversationMessage.role == "user",
                ConversationMessage.deleted_at.is_(None),
            )
            .order_by(ConversationMessage.created_at.asc())
            .limit(1)
            .scalar_subquery()
        )
        sub_last_agent = (
            select(ConversationMessage.agent)
            .where(
                ConversationMessage.thread_id == ConversationThread.id,
                ConversationMessage.role == "assistant",
                ConversationMessage.deleted_at.is_(None),
            )
            .order_by(ConversationMessage.created_at.desc())
            .limit(1)
            .scalar_subquery()
        )
        sub_count = (
            select(func.count(ConversationMessage.id))
            .where(
                ConversationMessage.thread_id == ConversationThread.id,
                ConversationMessage.deleted_at.is_(None),
            )
            .scalar_subquery()
        )
        stmt = (
            select(ConversationThread, sub_first, sub_last_agent, sub_count)
            .where(
                ConversationThread.user_id == user_id,
                ConversationThread.workspace_id == self.workspace.workspace_id,
                ConversationThread.deleted_at.is_(None),
            )
            .where(sub_count > 0)
            .order_by(ConversationThread.updated_at.desc())
            .limit(limit)
        )
        if agent:
            stmt = stmt.where(sub_last_agent == agent)
        rows = (await self.db.execute(stmt)).all()
        return [
            {
                **_thread_dict(thread),
                "first_user_message": first,
                "last_agent": last_agent,
                "turn_count": int(count or 0),
            }
            for thread, first, last_agent, count in rows
        ]

    async def get_thread_turns(
        self,
        *,
        thread_id: str,
        user_id: str,
        limit: int = 200,
    ) -> list[ConversationTurn]:
        exists = (
            await self.db.execute(
                select(ConversationThread.id).where(
                    ConversationThread.id == thread_id,
                    ConversationThread.workspace_id == self.workspace.workspace_id,
                    ConversationThread.user_id == user_id,
                    ConversationThread.deleted_at.is_(None),
                )
            )
        ).scalar_one_or_none()
        if exists is None:
            return []
        rows = (
            await self.db.execute(
                select(ConversationMessage)
                .where(
                    ConversationMessage.thread_id == thread_id,
                    ConversationMessage.workspace_id == self.workspace.workspace_id,
                    ConversationMessage.deleted_at.is_(None),
                )
                .order_by(ConversationMessage.created_at.asc())
                .limit(limit)
            )
        ).scalars().all()
        return [_turn(row) for row in rows]

    async def update_thread_title(self, *, thread_id: str, user_id: str, title: str) -> bool:
        record = (
            await self.db.execute(
                select(ConversationThread).where(
                    ConversationThread.id == thread_id,
                    ConversationThread.workspace_id == self.workspace.workspace_id,
                    ConversationThread.user_id == user_id,
                    ConversationThread.deleted_at.is_(None),
                )
            )
        ).scalar_one_or_none()
        if record is None:
            return False
        record.title = _derive_title(title, limit=200)
        record.updated_at = _utcnow()
        await self.db.flush()
        return True

    async def update_thread_metadata(
        self,
        *,
        thread_id: str,
        user_id: str,
        metadata: dict[str, Any],
    ) -> bool:
        record = (
            await self.db.execute(
                select(ConversationThread).where(
                    ConversationThread.id == thread_id,
                    ConversationThread.workspace_id == self.workspace.workspace_id,
                    ConversationThread.user_id == user_id,
                    ConversationThread.deleted_at.is_(None),
                )
            )
        ).scalar_one_or_none()
        if record is None:
            return False
        current = dict(record.metadata_json or {})
        current.update(metadata)
        record.metadata_json = current
        record.updated_at = _utcnow()
        await self.db.flush()
        return True

    async def ensure_thread_title(self, *, thread_id: str, user_id: str, title: str) -> None:
        record = (
            await self.db.execute(
                select(ConversationThread).where(
                    ConversationThread.id == thread_id,
                    ConversationThread.workspace_id == self.workspace.workspace_id,
                    ConversationThread.user_id == user_id,
                    ConversationThread.deleted_at.is_(None),
                )
            )
        ).scalar_one_or_none()
        if record is not None and not record.title:
            record.title = _derive_title(title, limit=120)
            record.updated_at = _utcnow()
            await self.db.flush()

    async def delete_thread(self, *, thread_id: str, user_id: str) -> bool:
        record = (
            await self.db.execute(
                select(ConversationThread).where(
                    ConversationThread.id == thread_id,
                    ConversationThread.workspace_id == self.workspace.workspace_id,
                    ConversationThread.user_id == user_id,
                    ConversationThread.deleted_at.is_(None),
                )
            )
        ).scalar_one_or_none()
        if record is None:
            return False
        record.deleted_at = _utcnow()
        record.updated_at = record.deleted_at
        await self.db.flush()
        return True

    async def add_turn(
        self,
        *,
        thread_id: str,
        user_id: str,
        role: str,
        content: str,
        agent: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> str:
        turn_id = _new_id()
        now = _utcnow()
        self.db.add(
            ConversationMessage(
                id=turn_id,
                organization_id=self.workspace.organization_id,
                workspace_id=self.workspace.workspace_id,
                thread_id=thread_id,
                user_id=user_id,
                role=role,
                agent=agent,
                content=content,
                metadata_json=metadata or {},
                created_at=now,
            )
        )
        thread = (
            await self.db.execute(
                select(ConversationThread).where(
                    ConversationThread.id == thread_id,
                    ConversationThread.workspace_id == self.workspace.workspace_id,
                )
            )
        ).scalar_one_or_none()
        if thread is not None:
            thread.updated_at = now
        await self.db.flush()
        return turn_id

    async def get_recent_turns(self, thread_id: str, *, limit: int = 12) -> list[ConversationTurn]:
        rows = (
            await self.db.execute(
                select(ConversationMessage)
                .where(
                    ConversationMessage.thread_id == thread_id,
                    ConversationMessage.workspace_id == self.workspace.workspace_id,
                    ConversationMessage.deleted_at.is_(None),
                )
                .order_by(ConversationMessage.created_at.desc())
                .limit(limit)
            )
        ).scalars().all()
        return [_turn(row) for row in reversed(rows)]

    async def count_turns(self, thread_id: str) -> int:
        count = (
            await self.db.execute(
                select(func.count(ConversationMessage.id)).where(
                    ConversationMessage.thread_id == thread_id,
                    ConversationMessage.workspace_id == self.workspace.workspace_id,
                    ConversationMessage.deleted_at.is_(None),
                )
            )
        ).scalar_one()
        return int(count or 0)

    async def update_thread_summary(self, thread_id: str, summary: str, *, token_estimate: int = 0) -> None:
        record = (
            await self.db.execute(
                select(ConversationThread).where(
                    ConversationThread.id == thread_id,
                    ConversationThread.workspace_id == self.workspace.workspace_id,
                    ConversationThread.deleted_at.is_(None),
                )
            )
        ).scalar_one_or_none()
        if record is not None:
            record.short_summary = summary[:2000]
            record.long_summary = summary
            record.token_estimate = token_estimate
            record.updated_at = _utcnow()
            await self.db.flush()

    async def add_memory_item(
        self,
        *,
        user_id: str,
        memory_type: str,
        content: str,
        namespace: str = "default",
        thread_id: str | None = None,
        source_turn_id: str | None = None,
        metadata: dict[str, Any] | None = None,
        importance: float = 0.0,
        confidence: float = 0.0,
    ) -> str | None:
        if await self._memory_exists(user_id=user_id, namespace=namespace, content=content):
            return None
        item_id = _new_id()
        now = _utcnow()
        self.db.add(
            MemoryItemRow(
                id=item_id,
                organization_id=self.workspace.organization_id,
                workspace_id=self.workspace.workspace_id,
                user_id=user_id,
                thread_id=thread_id,
                namespace=namespace,
                memory_type=memory_type,
                content=content,
                source_message_id=source_turn_id,
                metadata_json=metadata or {},
                importance=float(importance),
                confidence=float(confidence),
                created_at=now,
                updated_at=now,
            )
        )
        await self.db.flush()
        return item_id

    async def retrieve_memories(
        self,
        *,
        user_id: str,
        namespace: str,
        query: str,
        limit: int = 10,
    ) -> list[MemoryItem]:
        rows = (
            await self.db.execute(
                select(MemoryItemRow)
                .where(
                    MemoryItemRow.user_id == user_id,
                    MemoryItemRow.workspace_id == self.workspace.workspace_id,
                    MemoryItemRow.namespace == namespace,
                    MemoryItemRow.deleted_at.is_(None),
                )
                .order_by(MemoryItemRow.updated_at.desc())
                .limit(200)
            )
        ).scalars().all()
        scored = []
        for row in rows:
            score = _score(query, row.content) + float(row.importance or 0) * 0.15 + float(row.confidence or 0) * 0.1
            scored.append((_memory_item(row, score=score), score))
        scored.sort(key=lambda item: item[1], reverse=True)
        selected = [item for item, score in scored if score > 0][:limit]
        now = _utcnow()
        for item in selected:
            row = next((r for r in rows if r.id == item.id), None)
            if row is not None:
                row.last_accessed_at = now
        await self.db.flush()
        return selected

    async def add_episode(
        self,
        *,
        thread_id: str | None,
        user_id: str,
        agent: str,
        intent: str,
        question: str,
        final_answer: str | None = None,
        route_metadata: dict[str, Any] | None = None,
        tool_calls: list[dict[str, Any]] | None = None,
        sql_text: str | None = None,
        result_preview: dict[str, Any] | None = None,
        status: str = "success",
        latency_ms: int | None = None,
    ) -> str:
        run_id = _new_id()
        now = _utcnow()
        self.db.add(
            AgentRun(
                id=run_id,
                organization_id=self.workspace.organization_id,
                workspace_id=self.workspace.workspace_id,
                thread_id=thread_id,
                user_id=user_id,
                agent=agent,
                intent=intent,
                question=question,
                final_answer=final_answer,
                route_metadata=route_metadata or {},
                result_preview=result_preview,
                sql_text=sql_text,
                status=status,
                latency_ms=latency_ms,
                created_at=now,
            )
        )
        for call in tool_calls or []:
            self.db.add(
                ToolCall(
                    id=_new_id(),
                    organization_id=self.workspace.organization_id,
                    workspace_id=self.workspace.workspace_id,
                    agent_run_id=run_id,
                    name=str(call.get("name") or ""),
                    args_json=call.get("args") if isinstance(call.get("args"), dict) else {"value": call.get("args")},
                    output_preview=call.get("output_preview"),
                    status=str(call.get("status") or "done"),
                    created_at=now,
                )
            )
        await self.db.flush()
        return run_id

    async def _memory_exists(self, *, user_id: str, namespace: str, content: str) -> bool:
        normalized = _normalize(content)
        if not normalized:
            return False
        rows = (
            await self.db.execute(
                select(MemoryItemRow.content).where(
                    MemoryItemRow.user_id == user_id,
                    MemoryItemRow.workspace_id == self.workspace.workspace_id,
                    MemoryItemRow.namespace == namespace,
                    MemoryItemRow.deleted_at.is_(None),
                )
            )
        ).scalars().all()
        return any(_normalize(row) == normalized for row in rows)

    async def purge_expired(self, *, before: datetime | None = None) -> int:
        before = before or _utcnow()
        result = await self.db.execute(
            delete(ConversationThread).where(
                ConversationThread.workspace_id == self.workspace.workspace_id,
                ConversationThread.deleted_at.is_not(None),
                ConversationThread.deleted_at < before,
            )
        )
        await self.db.flush()
        return int(result.rowcount or 0)


def _thread_dict(record: ConversationThread) -> dict[str, Any]:
    return {
        "id": record.id,
        "user_id": record.user_id,
        "title": record.title,
        "short_summary": record.short_summary,
        "long_summary": record.long_summary,
        "token_estimate": record.token_estimate,
        "metadata": record.metadata_json or {},
        "created_at": record.created_at,
        "updated_at": record.updated_at,
    }


def _turn(row: ConversationMessage) -> ConversationTurn:
    return ConversationTurn(
        id=row.id,
        thread_id=row.thread_id,
        user_id=row.user_id,
        role=row.role,
        agent=row.agent,
        content=row.content,
        metadata=row.metadata_json or {},
        created_at=row.created_at,
    )


def _memory_item(row: MemoryItemRow, *, score: float) -> MemoryItem:
    return MemoryItem(
        id=row.id,
        user_id=row.user_id,
        thread_id=row.thread_id,
        namespace=row.namespace,
        memory_type=row.memory_type,  # type: ignore[arg-type]
        content=row.content,
        metadata=row.metadata_json or {},
        importance=float(row.importance or 0.0),
        confidence=float(row.confidence or 0.0),
        score=score,
    )


def _normalize(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").strip().lower())


def _derive_title(text: str, *, limit: int) -> str:
    cleaned = " ".join((text or "").split())
    if len(cleaned) <= limit:
        return cleaned
    return cleaned[: max(0, limit - 3)].rstrip() + "..."


def _tokens(text: str) -> set[str]:
    return {t for t in re.findall(r"[\w']+", (text or "").lower()) if len(t) > 2}


def _score(query: str, content: str) -> float:
    q = _tokens(query)
    c = _tokens(content)
    if not q or not c:
        return 0.0
    overlap = len(q & c)
    return overlap / max(len(q), 1)
