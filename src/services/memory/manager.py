from __future__ import annotations

import asyncio
import logging
from typing import Any

from langchain_core.messages import HumanMessage, SystemMessage
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.configs import llm_config
from src.services.memory.context_builder import build_memory_context_block
from src.services.memory.extractor import extract_memories
from src.services.memory.models import MemoryContext
from src.services.memory.repository import MemoryRepository
from src.services.guardrails import get_guardrail_manager
from src.services.model_providers import ModelProviderError, build_env_chat_model, build_user_chat_model
from src.services.workspaces import WorkspaceContext

logger = logging.getLogger(__name__)


SUMMARY_PROMPT = """Summarize the older part of this conversation for short-term memory.
Keep only facts needed for future turns: user preferences, current task, decisions,
important SQL/results, unresolved issues. Be concise, in Vietnamese unless the user
clearly prefers another language.
"""


class MemoryManager:
    """Coordinates Buffer, Summarize, Extract, Store, Retrieve."""

    def __init__(self, repository: MemoryRepository) -> None:
        self.repo = repository

    async def prepare_context(
        self,
        *,
        thread_id: str,
        user_id: str,
        query: str,
        namespace: str = "default",
        enabled: bool = True,
    ) -> MemoryContext:
        if not enabled:
            return MemoryContext(thread_id=thread_id, user_id=user_id)
        try:
            await self.repo.upsert_thread(thread_id=thread_id, user_id=user_id, title=query[:120])
            thread = await self.repo.get_thread(thread_id) or {}
            recent_turns = await self.repo.get_recent_turns(thread_id, limit=12)
            retrieved = await self.repo.retrieve_memories(
                user_id=user_id,
                namespace=namespace,
                query=query,
                limit=10,
            )
            await self.repo.db.commit()
            return MemoryContext(
                thread_id=thread_id,
                user_id=user_id,
                short_summary=thread.get("short_summary"),
                recent_turns=recent_turns,
                long_term=[m for m in retrieved if m.memory_type == "long_term"][:3],
                episodic=[m for m in retrieved if m.memory_type == "episodic"][:2],
                semantic=[m for m in retrieved if m.memory_type == "semantic"][:4],
            )
        except Exception as exc:
            await self.repo.db.rollback()
            logger.warning("memory prepare failed: %s", exc)
            return MemoryContext(thread_id=thread_id, user_id=user_id)

    async def record_turn(
        self,
        *,
        thread_id: str,
        user_id: str,
        role: str,
        content: str,
        agent: str | None = None,
        metadata: dict[str, Any] | None = None,
        enabled: bool = True,
    ) -> str | None:
        if not enabled or not content:
            return None
        try:
            await self.repo.upsert_thread(thread_id=thread_id, user_id=user_id)
            turn_id = await self.repo.add_turn(
                thread_id=thread_id,
                user_id=user_id,
                role=role,
                agent=agent,
                content=content,
                metadata=metadata,
            )
            if role == "user":
                await self.repo.ensure_thread_title(
                    thread_id=thread_id,
                    user_id=user_id,
                    title=content,
                )
            await self.repo.db.commit()
            return turn_id
        except Exception as exc:
            await self.repo.db.rollback()
            logger.warning("memory turn record failed: %s", exc)
            return None

    async def after_response(
        self,
        *,
        thread_id: str,
        user_id: str,
        user_turn_id: str | None,
        question: str,
        answer: str,
        route: dict[str, Any],
        events: list[dict[str, Any]],
        enabled: bool = True,
    ) -> None:
        if not enabled:
            return
        try:
            agent = route.get("target_short") or route.get("intent") or "orchestrator"
            tool_calls = _tool_calls_from_events(events)
            result_payload = _last_result(events)
            ui_result = _last_result_full(events)
            await self.record_turn(
                thread_id=thread_id,
                user_id=user_id,
                role="assistant",
                agent=agent,
                content=answer,
                metadata={
                    "route": route,
                    "result": ui_result,
                    "tool_calls": tool_calls,
                },
                enabled=enabled,
            )
            await self.repo.add_episode(
                thread_id=thread_id,
                user_id=user_id,
                agent=agent,
                intent=route.get("intent", agent),
                question=question,
                final_answer=answer,
                route_metadata=route,
                tool_calls=tool_calls,
                sql_text=(result_payload or {}).get("sql"),
                result_preview=result_payload,
                status="error" if any(e.get("type") == "error" for e in events) else "success",
                latency_ms=_elapsed_ms(events),
            )

            extractor_llm = await self._build_memory_llm(
                user_id=user_id,
                max_tokens=800,
            )
            memories = await extract_memories(
                question=question,
                answer=answer,
                route=route,
                tool_calls=tool_calls,
                llm=extractor_llm,
            )
            guardrails = get_guardrail_manager()
            for memory in memories:
                decision = guardrails.check_memory_item(
                    memory,
                    thread_id=thread_id,
                    user_id=user_id,
                )
                if decision.blocked:
                    guardrails.audit(
                        decision,
                        thread_id=thread_id,
                        user_id=user_id,
                        original_text=str(memory.get("content") or ""),
                        metadata={"route": route, "memory_type": memory.get("type")},
                    )
                    continue
                await self.repo.add_memory_item(
                    user_id=user_id,
                    thread_id=thread_id,
                    source_turn_id=user_turn_id,
                    memory_type=memory["type"],
                    content=memory["content"],
                    metadata={"reason": memory.get("reason"), "route": route},
                    importance=memory["importance"],
                    confidence=memory["confidence"],
                )

            await self._summarize_if_needed(thread_id=thread_id, user_id=user_id)
            await self.repo.db.commit()
        except Exception as exc:
            await self.repo.db.rollback()
            logger.warning("memory after_response failed: %s", exc)

    async def _summarize_if_needed(self, *, thread_id: str, user_id: str) -> None:
        count = await self.repo.count_turns(thread_id)
        if count < 24 or count % 6 != 0:
            return
        turns = await self.repo.get_recent_turns(thread_id, limit=36)
        older = turns[:-12]
        if not older:
            return
        transcript = "\n".join(f"{t.role}/{t.agent or ''}: {t.content}" for t in older)
        try:
            llm = await self._build_memory_llm(user_id=user_id, max_tokens=600)
            resp = await llm.ainvoke([
                SystemMessage(content=SUMMARY_PROMPT),
                HumanMessage(content=transcript[:12000]),
            ])
            summary = (resp.content or "").strip()
            if summary:
                await self.repo.update_thread_summary(
                    thread_id,
                    summary,
                    token_estimate=max(1, len(summary) // 4),
                )
        except Exception as exc:
            logger.warning("memory summarization failed: %s", exc)

    def context_block(self, ctx: MemoryContext) -> str:
        return build_memory_context_block(ctx)

    async def _build_memory_llm(self, *, user_id: str, max_tokens: int):
        try:
            return await build_user_chat_model(
                self.repo.db,
                user_id,
                task="orchestrator",
                temperature=0.0,
                max_tokens=max_tokens,
            )
        except ModelProviderError:
            return build_env_chat_model(
                model_ref=llm_config.sql_model,
                task="orchestrator",
                temperature=0.0,
                max_tokens=max_tokens,
            )


def _tool_calls_from_events(events: list[dict[str, Any]]) -> list[dict[str, Any]]:
    calls: list[dict[str, Any]] = []
    for ev in events:
        typ = ev.get("type")
        if typ == "tool_start":
            calls.append({
                "name": ev.get("name"),
                "args": ev.get("args"),
                "status": "running",
            })
        elif typ == "tool_end":
            for call in reversed(calls):
                if call.get("name") == ev.get("name") and call.get("status") == "running":
                    call["status"] = "done"
                    call["output_preview"] = ev.get("output_preview")
                    break
    return calls


def _last_result(events: list[dict[str, Any]]) -> dict[str, Any] | None:
    for ev in reversed(events):
        if ev.get("type") == "result":
            return {
                "sql": ev.get("sql"),
                "columns": ev.get("columns"),
                "row_count": ev.get("row_count"),
                "truncated": ev.get("truncated"),
                "rows": (ev.get("rows") or [])[:5],
            }
    return None


def _last_result_full(events: list[dict[str, Any]]) -> dict[str, Any] | None:
    """Like _last_result but keeps all rows (already capped at 100 by the SQL
    tool). Used to rehydrate the chat UI on thread reload."""
    for ev in reversed(events):
        if ev.get("type") == "result":
            return {
                "agent": ev.get("agent"),
                "sql": ev.get("sql"),
                "columns": ev.get("columns"),
                "row_count": ev.get("row_count"),
                "truncated": ev.get("truncated"),
                "rows": list(ev.get("rows") or []),
            }
    return None


def _elapsed_ms(events: list[dict[str, Any]]) -> int | None:
    for ev in reversed(events):
        if ev.get("type") == "done" and ev.get("elapsed_ms") is not None:
            return int(ev["elapsed_ms"])
    return None


def get_memory_manager(db: AsyncSession, workspace: WorkspaceContext) -> MemoryManager:
    return MemoryManager(MemoryRepository(db, workspace))
