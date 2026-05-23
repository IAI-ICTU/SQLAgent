from __future__ import annotations

import json
import logging
import re
from typing import Any

from langchain_core.messages import HumanMessage, SystemMessage

from src.core.configs import llm_config
from src.services.model_providers import build_env_chat_model

logger = logging.getLogger(__name__)


EXTRACTOR_PROMPT = """You extract durable memories from a SQL Agents conversation.

Decide what is worth remembering. Do not store casual greetings, one-off filler,
or secrets such as API keys/passwords.

Memory types:
- long_term: stable user preference/fact/instruction.
- episodic: useful past interaction, outcome, mistake, or successful workflow.
- semantic: reusable knowledge about schema, business meaning, SQL pattern, or concept.

Return strict JSON only:
{"memories":[{"type":"long_term|episodic|semantic","content":"...","importance":0.0-1.0,"confidence":0.0-1.0,"reason":"..."}]}
"""


async def extract_memories(
    *,
    question: str,
    answer: str,
    route: dict[str, Any],
    tool_calls: list[dict[str, Any]],
    llm=None,
) -> list[dict[str, Any]]:
    """LLM-based Extract step: choose memories worth storing."""
    if not _has_extractable_signal(question, answer, route, tool_calls):
        return []

    if llm is None:
        llm = build_env_chat_model(
            model_ref=llm_config.sql_model,
            task="orchestrator",
            temperature=0.0,
            max_tokens=800,
        )
    payload = {
        "question": question,
        "answer": answer[:3000],
        "route": route,
        "tool_calls": tool_calls[-8:],
    }
    try:
        resp = await llm.ainvoke([
            SystemMessage(content=EXTRACTOR_PROMPT),
            HumanMessage(content=json.dumps(payload, ensure_ascii=False, default=str)),
        ])
        raw = (resp.content or "").strip()
        obj = _extract_json(raw)
        memories = obj.get("memories", [])
        if not isinstance(memories, list):
            return []
        return [_clean_memory(m) for m in memories if _clean_memory(m) is not None]
    except Exception as exc:
        logger.warning("memory extraction failed: %s", exc)
        return []


def _has_extractable_signal(
    question: str,
    answer: str,
    route: dict[str, Any],
    tool_calls: list[dict[str, Any]],
) -> bool:
    text = f"{question}\n{answer}".lower()
    if tool_calls:
        return True
    cues = (
        "remember", "nhớ", "tôi thích", "i prefer", "hãy luôn", "always",
        "my thesis", "luận văn", "schema", "sql", "query", "index", "foreign key",
        "bảng", "cột", "join", "lesson", "lần sau",
    )
    return any(c in text for c in cues) or route.get("intent") in {"sql", "analysis", "schema"}


def _clean_memory(memory: Any) -> dict[str, Any] | None:
    if not isinstance(memory, dict):
        return None
    typ = memory.get("type")
    if typ not in {"long_term", "episodic", "semantic"}:
        return None
    content = str(memory.get("content") or "").strip()
    if len(content) < 12 or _looks_secret(content):
        return None
    importance = _clamp(memory.get("importance"), default=0.0)
    confidence = _clamp(memory.get("confidence"), default=0.0)
    if importance < 0.65 or confidence < 0.70:
        return None
    return {
        "type": typ,
        "content": content,
        "importance": importance,
        "confidence": confidence,
        "reason": str(memory.get("reason") or ""),
    }


def _extract_json(text: str) -> dict:
    match = re.search(r"\{.*\}", text, re.DOTALL)
    if not match:
        return {}
    return json.loads(match.group(0))


def _clamp(value: Any, *, default: float) -> float:
    try:
        return max(0.0, min(float(value), 1.0))
    except Exception:
        return default


def _looks_secret(text: str) -> bool:
    lowered = text.lower()
    secret_words = ("api key", "password", "secret", "token", "private key")
    return any(w in lowered for w in secret_words)
