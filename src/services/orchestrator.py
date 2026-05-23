"""
Orchestrator service.

Classifies a natural-language question into one of four execution-agent intents,
plus Planner mode handoff and small-talk handled directly by the orchestrator.
Classification is rules-first (cheap, deterministic)
with an LLM fallback when no keyword matches.

Intents map 1:1 to agent profiles:

    sql        -> sql_agent_with_retry
    analysis   -> analysis_agent
    schema     -> schema_advisor_agent
    brainstorm -> brainstorm_agent
    planner    -> planner_agent (internal workflow only; activated by Plan mode)
    chat       -> orchestrator direct response
"""
from __future__ import annotations

import json
import logging
import re
import unicodedata
from dataclasses import dataclass
from typing import Any, Literal

from langchain_core.messages import HumanMessage, SystemMessage

from src.core.configs import llm_config
from src.pipelines.agents.prompts.orchestrator import ORCHESTRATOR_SYSTEM_PROMPT
from src.services.model_providers import build_env_chat_model

logger = logging.getLogger(__name__)


Intent = Literal["chat", "sql", "analysis", "schema", "brainstorm", "planner"]


AGENT_FOR_INTENT: dict[Intent, str] = {
    "chat":       "orchestrator",
    "sql":        "sql_agent_with_retry",
    "analysis":   "analysis_agent",
    "schema":     "schema_advisor_agent",
    "brainstorm": "brainstorm_agent",
    "planner":    "planner_agent",
}


@dataclass(frozen=True)
class RoutingDecision:
    intent: Intent
    agent: str
    confidence: float
    reason: str
    method: Literal["rules", "llm", "default"]


# Planner is no longer an auto-routed peer agent in the UI. These cues route to
# chat unless the client explicitly enables Plan mode and calls /planner/plan.
_PLAN_MODE_CUES: tuple[str, ...] = (
    "planner", "plan mode", "lập kế hoạch", "lap ke hoach", "kế hoạch",
    "ke hoach", "multi-step", "multistep", "nhiều bước", "nhieu buoc",
    "chia thành các bước", "chia thanh cac buoc", "phân rã", "phan ra",
    "decompose", "step by step", "từng bước", "tung buoc",
)


# Vietnamese + English keyword cues. Order matters — earlier keys win ties
# when the input matches multiple categories.
_RULE_KEYWORDS: dict[Intent, tuple[str, ...]] = {
    "schema": (
        "thiết kế bảng", "schema", "chuẩn hóa", "normalize", "normalization",
        "primary key", "foreign key", " fk ", " pk ", "khoá chính", "khoá ngoại",
        "khóa chính", "khóa ngoại", "index", "indexing", "đánh chỉ mục",
        "alter table", "create index", "kiểu dữ liệu",
    ),
    "brainstorm": (
        "brainstorm", "gợi ý", "đề xuất câu hỏi", "nên hỏi", "câu hỏi tiếp theo",
        "hỏi gì tiếp", "khám phá", "suggest", "follow-up", "follow up",
    ),
    "analysis": (
        "tại sao", "vì sao", "lý do", "nguyên nhân", "xu hướng", "trend",
        "so sánh", "compare", "biến động", "phân tích",
        "diễn giải", "interpret", "insight", "đánh giá", "year over year",
        "yoy", "month over month", "mom", "outlier", "bất thường",
        "tim insight", "hay tim insight", "phan tich tong quan", "tong quan",
        "co gi dang chu y", "diem dang chu y", "tim diem bat thuong",
        "kham pha du lieu", "find insight", "find insights", "overview analysis",
    ),
    "sql": (
        "có bao nhiêu", "liệt kê", "danh sách", "top ", " top", "tổng",
        "count", "how many", "list", "show me", "đếm", "trung bình", "average", "max",
        "min", "lớn nhất", "nhỏ nhất", "bao nhiêu",
    ),
}


def classify_intent(
    question: str,
    *,
    allow_llm_fallback: bool = True,
    model: str | None = None,
    llm: Any | None = None,
) -> RoutingDecision:
    """Classify ``question`` and return a routing decision.

    ``model`` overrides the LLM used by the fallback classifier. Rule-based
    decisions ignore it.
    """
    rule_decision = _classify_by_rules(question)
    if rule_decision is not None:
        return rule_decision

    chat_decision = _classify_chat(question)
    if chat_decision is not None:
        return chat_decision

    if allow_llm_fallback:
        try:
            return _classify_by_llm(question, model=model, llm=llm)
        except Exception as exc:
            logger.warning("LLM intent classification failed, defaulting to sql: %s", exc)

    return _chat_decision("default fallback to chat")


def _classify_by_rules(question: str) -> RoutingDecision | None:
    normalized = _ascii_fold(question)
    if _has_plan_mode_request(normalized):
        return _chat_decision("plan mode cue detected; Planner is a user-enabled mode", confidence=0.94)

    if _has_analysis_request(normalized):
        return RoutingDecision(
            intent="analysis",
            agent=AGENT_FOR_INTENT["analysis"],
            confidence=0.95,
            reason="analysis/insight cue detected",
            method="rules",
        )

    if _has_sql_query_shape(normalized):
        return RoutingDecision(
            intent="sql",
            agent=AGENT_FOR_INTENT["sql"],
            confidence=0.96,
            reason="SQL/table-column cue detected",
            method="rules",
        )

    text = f" {question.lower()} "
    normalized_text = f" {normalized} "
    matches: list[tuple[Intent, int, str]] = []
    for intent, keywords in _RULE_KEYWORDS.items():
        for kw in keywords:
            kw_normalized = _ascii_fold(kw)
            if kw in text or (kw_normalized and kw_normalized in normalized_text):
                matches.append((intent, len(kw), kw))
                break

    if not matches:
        return None

    intent, kw_len, kw = max(matches, key=lambda m: (m[1], list(_RULE_KEYWORDS).index(m[0]) * -1))
    confidence = min(0.6 + 0.05 * kw_len, 0.99)
    return RoutingDecision(
        intent=intent,
        agent=AGENT_FOR_INTENT[intent],
        confidence=confidence,
        reason=f"keyword match: '{kw}'",
        method="rules",
    )


def _classify_chat(question: str) -> RoutingDecision | None:
    """Route greetings, meta instructions, and non-DB chat directly."""
    text = re.sub(r"[^\w\sÀ-ỹ]", " ", question.lower(), flags=re.UNICODE)
    text = re.sub(r"\s+", " ", text).strip()
    if not text:
        return None

    greetings = {
        "hi", "hello", "hey", "yo", "good morning", "good afternoon", "good evening",
        "xin chào", "chào", "chào bạn", "hello bạn", "hi bạn",
    }
    thanks = {
        "thanks", "thank you", "ok thanks", "cảm ơn", "cám ơn", "cam on", "cảm ơn bạn",
    }
    meta_phrases = (
        "trả lời tôi bằng", "trả lời bằng", "hãy trả lời", "nói tiếng", "dùng tiếng",
        "answer me in", "answer in", "respond in", "reply in", "speak english",
        "what can you do", "bạn làm được gì", "help", "giúp tôi", "hướng dẫn",
    )

    tokens = text.split()
    if text in greetings or text in thanks or (tokens and tokens[0] in {"hi", "hello", "hey"} and len(tokens) <= 3):
        return _chat_decision("small-talk greeting/thanks", confidence=0.99)
    if any(phrase in text for phrase in meta_phrases) and not _looks_like_data_task(text):
        return _chat_decision("chat/meta instruction, no database task", confidence=0.94)
    if len(tokens) <= 8 and not _looks_like_data_task(text):
        return _chat_decision("short non-database chat", confidence=0.86)
    return None


def _looks_like_data_task(text: str) -> bool:
    data_cues = (
        "database", "schema", "table", "column", "sql", "query", "select",
        "bảng", "cột", "dữ liệu", "truy vấn", "nhân viên", "phòng ban", "lương",
        "employees", "departments", "salary", "projects", "assignments",
    )
    return any(cue in text for cue in data_cues)


def _has_analysis_request(normalized_text: str) -> bool:
    analysis_cues = (
        "insight",
        "insights",
        "phan tich",
        "phan tich tong quan",
        "tong quan",
        "co gi dang chu y",
        "diem dang chu y",
        "tim diem bat thuong",
        "bat thuong",
        "xu huong",
        "so sanh",
        "nguyen nhan",
        "ly do",
        "driver",
        "drivers",
        "anomaly",
        "anomalies",
        "outlier",
        "overview analysis",
    )
    if any(cue in normalized_text for cue in analysis_cues):
        return True
    return bool(re.search(r"\b(tim|hay tim|kham pha)\b.{0,30}\b(du lieu|insight|bat thuong)\b", normalized_text))


def _has_plan_mode_request(normalized_text: str) -> bool:
    return any(_ascii_fold(cue) in normalized_text for cue in _PLAN_MODE_CUES)


def _has_sql_query_shape(normalized_text: str) -> bool:
    if re.search(r"\b[a-z_][a-z0-9_]*\.[a-z_][a-z0-9_]*\b", normalized_text):
        return True
    if re.search(r"\b(is null|is not null|where|group by|order by|having|count\s*\(|sum\s*\(|avg\s*\()\b", normalized_text):
        return True
    db_objects = (
        "employees",
        "departments",
        "projects",
        "assignments",
        "manager_id",
        "department_id",
        "employee_id",
        "project_id",
        "salary",
        "hire_date",
        "allocation_pct",
        "is_active",
    )
    return any(obj in normalized_text for obj in db_objects)


def _ascii_fold(text: str) -> str:
    value = (text or "").lower().replace("đ", "d").replace("Đ", "d")
    value = "".join(
        c for c in unicodedata.normalize("NFKD", value)
        if not unicodedata.combining(c)
    )
    return re.sub(r"\s+", " ", value).strip()


def _chat_decision(reason: str, confidence: float = 0.8) -> RoutingDecision:
    return RoutingDecision(
        intent="chat",
        agent=AGENT_FOR_INTENT["chat"],
        confidence=confidence,
        reason=reason,
        method="rules",
    )


def _classify_by_llm(question: str, *, model: str | None = None, llm: Any | None = None) -> RoutingDecision:
    runtime_llm = llm or build_env_chat_model(
        model_ref=model or llm_config.sql_model,
        task="orchestrator",
        temperature=0.0,
        max_tokens=200,
    )
    response = runtime_llm.invoke([
        SystemMessage(content=ORCHESTRATOR_SYSTEM_PROMPT),
        HumanMessage(content=question),
    ])
    content = (response.content or "").strip()
    payload = _extract_json(content)
    intent = payload.get("intent", "chat")
    if intent == "planner":
        intent = "chat"
    if intent not in AGENT_FOR_INTENT:
        intent = "sql"
    confidence = float(payload.get("confidence", 0.7))
    reason = str(payload.get("reason", "LLM classification"))
    return RoutingDecision(
        intent=intent,  # type: ignore[arg-type]
        agent=AGENT_FOR_INTENT[intent],  # type: ignore[index]
        confidence=max(0.0, min(confidence, 1.0)),
        reason=reason,
        method="llm",
    )


def _extract_json(text: str) -> dict:
    match = re.search(r"\{.*\}", text, re.DOTALL)
    if not match:
        raise ValueError(f"no JSON object in response: {text!r}")
    return json.loads(match.group(0))


__all__ = [
    "AGENT_FOR_INTENT",
    "Intent",
    "RoutingDecision",
    "classify_intent",
]
