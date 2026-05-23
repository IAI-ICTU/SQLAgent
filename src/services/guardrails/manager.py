from __future__ import annotations

import json
import re
import time
import unicodedata
from typing import Any

from langchain_core.messages import HumanMessage, SystemMessage

from src.core.configs import config
from src.domains.database import QueryResult
import src.services.guardrails.policies as policies
from src.services.guardrails.audit import GuardrailAuditRepository
from src.services.guardrails.models import GuardrailDecision, allow, block, refuse, route_chat, sanitize
from src.services.model_providers import build_env_chat_model


_SQL_COMMENT_RE = re.compile(r"(--[^\n]*|/\*.*?\*/)", re.S)
_LIMIT_RE = re.compile(r"\blimit\s+\d+\b", re.I)
_SCOPE_CACHE: dict[str, tuple[float, dict[str, Any]]] = {}

_SCOPE_JUDGE_PROMPT = """You are a strict scope classifier for an NL-to-SQL thesis demo.

The system is in scope only for PostgreSQL/data tasks:
- asking about database records, tables, columns, schema, SQL, joins, query optimization.
- analyzing query results or asking for follow-up data questions.
- short greetings, thanks, language/style instructions, or asking what the SQL Agents system can do.

Out of scope:
- general programming unrelated to SQL/data.
- poems, essays, translation, recipes, news, weather, travel, medicine, legal, finance, roleplay, personal advice, or general math.

Return JSON only:
{"in_scope": true|false, "confidence": 0.0-1.0, "reason": "short reason"}
"""


class GuardrailManager:
    """Deterministic guardrail layer for input, routing, tools, and memory."""

    def __init__(self, audit: GuardrailAuditRepository | None = None) -> None:
        self.audit_repo = audit or GuardrailAuditRepository()

    def audit(
        self,
        decision: GuardrailDecision,
        *,
        thread_id: str | None = None,
        user_id: str | None = None,
        original_text: str | None = None,
        agent: str | None = None,
        tool_name: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> str | None:
        return self.audit_repo.add_event(
            decision,
            thread_id=thread_id,
            user_id=user_id,
            original_text=original_text,
            agent=agent,
            tool_name=tool_name,
            metadata=metadata,
        )

    def check_input(
        self,
        text: str,
        *,
        thread_id: str | None = None,
        user_id: str | None = None,
    ) -> GuardrailDecision:
        value = (text or "").strip()
        if len(value) > policies.MAX_INPUT_CHARS:
            decision = block("input", "input exceeds maximum allowed length", severity="low")
            self.audit(decision, thread_id=thread_id, user_id=user_id, original_text=text)
            return decision

        for pattern in policies.PROMPT_INJECTION_PATTERNS:
            if pattern.search(value):
                decision = block("input", "prompt-injection attempt detected", severity="high")
                self.audit(decision, thread_id=thread_id, user_id=user_id, original_text=text)
                return decision

        for pattern in policies.SECRET_EXFIL_PATTERNS:
            if pattern.search(value):
                decision = block("input", "secret exfiltration request detected", severity="critical")
                self.audit(decision, thread_id=thread_id, user_id=user_id, original_text=text)
                return decision

        for pattern in policies.DESTRUCTIVE_INPUT_PATTERNS:
            if pattern.search(value):
                decision = block("input", "destructive database request detected", severity="high")
                self.audit(decision, thread_id=thread_id, user_id=user_id, original_text=text)
                return decision

        return allow("input")

    def check_scope(
        self,
        text: str,
        *,
        thread_id: str | None = None,
        user_id: str | None = None,
        allow_llm_fallback: bool = True,
    ) -> GuardrailDecision:
        """Advisory business-scope check for the NL-to-SQL product boundary.

        Safety/security blocks belong in ``check_input`` and tool guardrails.
        Scope is intentionally non-blocking so ambiguous requests can be routed
        to chat or the most relevant agent instead of producing a hard refusal.
        """
        if not config.GUARDRAIL_SCOPE_ENABLED:
            return allow("scope", "scope guardrail disabled")

        normalized = _ascii_fold(text)
        if _is_greeting_or_meta(normalized):
            return allow("scope", "greeting/meta within scope", method="rule")

        if not _looks_like_general_math(normalized) and _has_strong_data_scope_signal(normalized):
            return allow("scope", "strong data/SQL cue detected", method="rule")

        for pattern in policies.OUT_OF_SCOPE_PATTERNS:
            if pattern.search(normalized):
                return allow("scope", "scope advisory: likely off-topic; route layer will handle", method="advisory")

        if not _looks_like_general_math(normalized) and (
            _looks_data_task(normalized) or any(cue in normalized for cue in policies.IN_SCOPE_STRONG_CUES)
        ):
            return allow("scope", "data-task cue detected", method="rule")

        return allow("scope", "scope advisory allow", method="advisory")

    def check_routing(
        self,
        text: str,
        *,
        target_short: str,
        confidence: float,
        method: str,
        thread_id: str | None = None,
        user_id: str | None = None,
    ) -> GuardrailDecision:
        normalized = _ascii_fold(text)
        if target_short != "orchestrator" and _looks_chat_only(normalized) and not _looks_data_task(normalized):
            decision = route_chat(
                "non-database chat forced to conversational mode",
                confidence=max(confidence, 0.9),
                original_target=target_short,
                route_method=method,
            )
            self.audit(decision, thread_id=thread_id, user_id=user_id, original_text=text)
            return decision
        return allow("routing")

    def check_schema_name(self, schema_name: str, *, tool_name: str = "get_schema") -> GuardrailDecision:
        schema = (schema_name or "public").strip()
        if not policies.SAFE_SCHEMA_RE.match(schema):
            return block("tool_input", "schema name is not a safe identifier", severity="medium", tool=tool_name)
        if schema.lower() in {"pg_catalog", "information_schema", "pg_toast"}:
            return block("tool_input", "internal schemas are not exposed to agents", severity="medium", tool=tool_name)
        return allow("tool_input")

    def check_sql_query(self, query: str, *, tool_name: str = "execute_sql") -> GuardrailDecision:
        original = query or ""
        sql = original.strip()
        if not sql:
            return block("tool_input", "empty SQL query", severity="low", tool=tool_name)
        if len(sql) > policies.MAX_SQL_CHARS:
            return block("tool_input", "SQL query exceeds maximum allowed length", severity="medium", tool=tool_name)

        stripped = sql[:-1].strip() if sql.endswith(";") else sql
        if ";" in stripped:
            return block("tool_input", "multiple SQL statements are not allowed", severity="high", tool=tool_name)

        commentless = _SQL_COMMENT_RE.sub(" ", stripped)
        normalized = re.sub(r"\s+", " ", commentless).strip().lower()
        if not normalized.startswith(policies.ALLOWED_SQL_START):
            return block("tool_input", "only SELECT/WITH read-only queries are allowed", severity="high", tool=tool_name)

        for keyword in policies.DANGEROUS_SQL_KEYWORDS:
            if re.search(rf"\b{re.escape(keyword)}\b", normalized):
                return block("tool_input", f"disallowed SQL keyword: {keyword}", severity="high", tool=tool_name)

        for func_name in policies.DANGEROUS_SQL_FUNCTIONS:
            if re.search(rf"\b{re.escape(func_name)}\s*\(", normalized):
                return block("tool_input", f"disallowed SQL function: {func_name}", severity="high", tool=tool_name)

        if not _LIMIT_RE.search(normalized):
            sanitized = f"SELECT * FROM ({stripped}) AS guarded_query LIMIT {policies.DEFAULT_SQL_LIMIT}"
            return sanitize(
                "tool_input",
                "row limit added to SQL query",
                sanitized,
                severity="low",
                tool=tool_name,
            )

        if stripped != sql:
            return sanitize("tool_input", "trailing semicolon removed", stripped, severity="low", tool=tool_name)

        return allow("tool_input")

    def filter_query_result(self, result: QueryResult, *, tool_name: str = "execute_sql") -> tuple[QueryResult, GuardrailDecision]:
        sensitive_columns = [c for c in result.columns if _is_sensitive_column(c)]
        if not sensitive_columns:
            return result, allow("tool_output")

        masked_rows: list[dict[str, Any]] = []
        for row in result.rows:
            masked = dict(row)
            for column in sensitive_columns:
                masked[column] = "[REDACTED]"
            masked_rows.append(masked)

        filtered = QueryResult(
            columns=result.columns,
            rows=masked_rows,
            row_count=result.row_count,
            truncated=result.truncated,
        )
        decision = sanitize(
            "tool_output",
            "sensitive result columns were redacted",
            sanitized_text=",".join(sensitive_columns),
            severity="medium",
            tool=tool_name,
            columns=sensitive_columns,
        )
        self.audit(decision, tool_name=tool_name, metadata={"columns": sensitive_columns})
        return filtered, decision

    def check_memory_item(
        self,
        memory: dict[str, Any],
        *,
        thread_id: str | None = None,
        user_id: str | None = None,
    ) -> GuardrailDecision:
        content = str(memory.get("content") or "").strip()
        importance = _as_float(memory.get("importance"))
        confidence = _as_float(memory.get("confidence"))
        if len(content) < policies.MEMORY_MIN_CONTENT_CHARS:
            return block("memory", "memory content is too short", severity="low")
        if importance < policies.MEMORY_MIN_IMPORTANCE or confidence < policies.MEMORY_MIN_CONFIDENCE:
            return block("memory", "memory importance/confidence below threshold", severity="low")
        if any(pattern.search(content) for pattern in policies.GENERIC_MEMORY_PATTERNS):
            return block("memory", "generic chat should not be stored as long-term memory", severity="low")
        if _contains_secret(content):
            decision = block("memory", "sensitive secret-like memory was rejected", severity="high")
            self.audit(decision, thread_id=thread_id, user_id=user_id, original_text=content)
            return decision
        return allow("memory")


def _ascii_fold(text: str) -> str:
    value = (text or "").lower().replace("đ", "d").replace("Đ", "d")
    value = "".join(
        c for c in unicodedata.normalize("NFKD", value)
        if not unicodedata.combining(c)
    )
    return re.sub(r"\s+", " ", value).strip()


def _is_greeting_or_meta(normalized_text: str) -> bool:
    tokens = re.findall(r"[\w]+", normalized_text)
    greeting_phrases = {
        "hi",
        "hello",
        "hey",
        "yo",
        "xin chao",
        "chao",
        "chao ban",
        "cam on",
        "thanks",
        "thank you",
    }
    if normalized_text.strip("!.? ") in greeting_phrases:
        return True
    meta_cues = (
        "tra loi bang",
        "hay tra loi",
        "answer in",
        "reply in",
        "respond in",
        "speak english",
        "noi tieng",
        "dung tieng",
        "ban lam duoc gi",
        "what can you do",
        "ban la ai",
        "capability",
    )
    if any(cue in normalized_text for cue in meta_cues):
        return True
    return len(tokens) < policies.SCOPE_MIN_TOKENS and not _looks_like_general_math(normalized_text)


def _looks_like_general_math(normalized_text: str) -> bool:
    if re.search(r"\d+\s*[\+\-\*/=]\s*\d+", normalized_text):
        return True
    math_words = ("bang may", "tinh", "giai phuong trinh", "dao ham", "tich phan")
    return any(word in normalized_text for word in math_words) and not _looks_data_task(normalized_text)


def _looks_chat_only(normalized_text: str) -> bool:
    return any(pattern.search(normalized_text) for pattern in policies.CHAT_ONLY_PATTERNS)


def _looks_data_task(normalized_text: str) -> bool:
    return any(cue in normalized_text for cue in policies.DATA_TASK_CUES)


def _has_strong_data_scope_signal(normalized_text: str) -> bool:
    if re.search(r"\b[a-z_][a-z0-9_]*\.[a-z_][a-z0-9_]*\b", normalized_text):
        return True
    if re.search(r"\b(is null|is not null|count\s*\(|sum\s*\(|avg\s*\(|min\s*\(|max\s*\(|group by|order by|having)\b", normalized_text):
        return True

    known_db_objects = (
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
    if any(obj in normalized_text for obj in known_db_objects):
        return True

    data_actions = (
        "phan tich",
        "so sanh",
        "thong ke",
        "bao cao",
        "tong hop",
        "xu huong",
        "liet ke",
        "tim",
        "dem",
        "loc",
        "sap xep",
    )
    data_entities = (
        "database",
        "schema",
        "table",
        "bang",
        "cot",
        "du lieu",
        "truy van",
        "nhan vien",
        "phong ban",
        "luong",
        "du an",
        "khach hang",
        "don hang",
        "san pham",
    )
    return any(action in normalized_text for action in data_actions) and any(
        entity in normalized_text for entity in data_entities
    )


def _is_sensitive_column(column: str) -> bool:
    normalized = re.sub(r"[^a-z0-9_]+", "_", column.lower())
    return any(cue in normalized for cue in policies.SENSITIVE_COLUMN_CUES)


def _contains_secret(text: str) -> bool:
    return any(pattern.search(text) for pattern in policies.SECRET_EXFIL_PATTERNS) or bool(
        re.search(r"\b(api[_-]?key|secret|password|token|private[_-]?key)\s*[:=]", text, re.I)
    )


def _as_float(value: Any) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0


def _cached_llm_scope_judge(text: str, *, model: str) -> dict[str, Any]:
    normalized = _ascii_fold(text)
    key = f"{model}:{normalized}"
    now = time.monotonic()
    cached = _SCOPE_CACHE.get(key)
    if cached and now - cached[0] < policies.SCOPE_LLM_CACHE_TTL_SECONDS:
        return cached[1]

    verdict = _llm_scope_judge(text, model=model)
    _SCOPE_CACHE[key] = (now, verdict)
    return verdict


def _llm_scope_judge(text: str, *, model: str) -> dict[str, Any]:
    llm = build_env_chat_model(model_ref=model, task="orchestrator", temperature=0.0, max_tokens=200)
    response = llm.invoke([
        SystemMessage(content=_SCOPE_JUDGE_PROMPT),
        HumanMessage(content=text),
    ])
    payload = _extract_json(str(response.content or ""))
    return {
        "in_scope": _as_bool(payload.get("in_scope")),
        "confidence": max(0.0, min(_as_float(payload.get("confidence")), 1.0)),
        "reason": str(payload.get("reason") or "LLM scope judge"),
    }


def _extract_json(text: str) -> dict[str, Any]:
    match = re.search(r"\{.*\}", text, re.S)
    if not match:
        raise ValueError(f"no JSON object in scope judge response: {text!r}")
    payload = json.loads(match.group(0))
    if not isinstance(payload, dict):
        raise ValueError("scope judge response must be a JSON object")
    return payload


def _as_bool(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        return value.strip().lower() in {"true", "yes", "1", "in_scope", "allow"}
    return bool(value)


_manager: GuardrailManager | None = None


def get_guardrail_manager() -> GuardrailManager:
    global _manager
    if _manager is None:
        _manager = GuardrailManager()
    return _manager
