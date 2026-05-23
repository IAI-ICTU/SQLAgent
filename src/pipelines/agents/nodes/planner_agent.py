"""Planner agent — supervisor-pattern multi-agent.

Decomposes a compound user question into 1..N sequential steps, dispatches
each step to the appropriate specialist (sql_agent_with_retry or
analysis_agent), then aggregates the per-step results into one final
answer.

Architecture:

    START
      ↓
    plan_node           (LLM → JSON list[PlanStep])
      ↓
    execute_steps       (for each step: dispatch to specialist, collect result)
      ↓
    aggregate           (LLM → final natural-language answer)
      ↓
    END

State:
- ``messages``       : final answer surfaced as the last AIMessage
- ``user_question``  : extracted from the input HumanMessage
- ``plan``           : list[PlanStep]
- ``step_results``   : dict[step_id → result_text]
- ``step_errors``    : list[str] for any failure mode encountered

Why this design:
- Wraps EXISTING specialists (`sql_agent_with_retry`, `analysis_agent`)
  unchanged — zero risk of regression to non-planner flows.
- Plan is JSON, easy to inspect/validate/log, makes the supervisor
  pattern explicit and ablatable.
- Aggregator is a separate LLM call with its own prompt — keeps step
  results raw and lets the aggregator focus on coherent narration.
"""

from __future__ import annotations

import json
import logging
from functools import lru_cache
from typing import Annotated, Any, TypedDict

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import add_messages

from src.adapters.database import get_client
from src.adapters.database.base import DatabaseClient
from src.pipelines.agents.config import MODEL_NAME
from src.pipelines.agents.nodes.analysis_agent import build_analysis_agent
from src.pipelines.agents.nodes.sql_agent_with_retry import build_sql_agent_with_retry
from src.pipelines.agents.prompts.planner import (
    PLANNER_AGGREGATOR_PROMPT,
    PLANNER_SYSTEM_PROMPT,
)
from src.pipelines.agents.tools.sql_tools import build_schema_read_tools
from src.services.model_providers import build_env_chat_model

logger = logging.getLogger(__name__)

DEFAULT_MAX_STEPS = 5
_PRIOR_RESULT_TRUNCATE = 2000  # cap context fed to next specialist
_PLANNER_SCHEMA_CONTEXT_MAX_CHARS = 12000
_PLANNER_CONVERSATION_CONTEXT_MAX_CHARS = 6000
_STEP_SQL_OBSERVATION_MAX_CHARS = 8000
_SQL_ERROR_MARKERS: tuple[str, ...] = (
    "SQL error:",
    "Guardrail blocked SQL:",
)


class PlanStep(TypedDict, total=False):
    step_id: int
    description: str
    agent_type: str  # "sql" | "analysis"
    depends_on: list[int]


class PlannerClarification(TypedDict, total=False):
    question: str
    options: list[str]


class PlannerState(TypedDict, total=False):
    messages: Annotated[list, add_messages]
    user_question: str
    conversation_context: str
    schema_context: str
    approved_plan: list[PlanStep]
    plan: list[PlanStep]
    clarification: PlannerClarification
    step_results: dict[int, str]
    step_errors: list[str]
    # Token accounting — accumulated across plan_node, every specialist
    # call, and aggregate_node. Outer messages alone CANNOT see specialist
    # token usage because LangGraph nesting hides it; we explicitly carry
    # the totals on state so external callers (benchmark harness) can read
    # them.
    total_input_tokens: int
    total_output_tokens: int


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _safe_parse_plan(text: str) -> list[PlanStep]:
    """Parse planner LLM output as JSON. Strips code fences. Returns [] on failure."""
    steps, _ = _safe_parse_planner_decision(text)
    return steps


def _safe_parse_planner_decision(text: str) -> tuple[list[PlanStep], PlannerClarification | None]:
    """Parse planner LLM output as either an executable plan or a clarification request."""
    if not text:
        return [], None
    cleaned = text.strip()
    # Strip markdown code fences ``` or ```json
    if cleaned.startswith("```"):
        cleaned = cleaned.strip("`")
        if cleaned.startswith("json"):
            cleaned = cleaned[4:]
        cleaned = cleaned.strip()
    try:
        data = json.loads(cleaned)
    except json.JSONDecodeError as exc:
        logger.warning("Planner JSON parse failed: %s. Raw head: %r", exc, cleaned[:200])
        return [], None

    clarification = _extract_clarification(data)

    if isinstance(data, dict):
        steps = data.get("steps", [])
    elif isinstance(data, list):
        steps = data
    else:
        return [], clarification
    if not isinstance(steps, list):
        return [], clarification
    # Defensive: only keep dict entries
    return [s for s in steps if isinstance(s, dict)], clarification


def _extract_clarification(data: Any) -> PlannerClarification | None:
    """Normalize a planner clarification payload if the LLM asks for more context."""
    if not isinstance(data, dict):
        return None

    raw: Any = data.get("clarification")
    if raw is None and str(data.get("action", "")).lower().strip() in {"clarify", "ask_user", "need_context"}:
        raw = data
    if raw is None and data.get("needs_clarification"):
        raw = data
    if not isinstance(raw, dict):
        return None

    question = str(
        raw.get("question")
        or raw.get("clarification_question")
        or raw.get("message")
        or ""
    ).strip()
    raw_options = raw.get("options") or raw.get("suggested_options") or raw.get("suggestions") or []
    options = [
        str(option).strip()
        for option in raw_options
        if isinstance(option, (str, int, float)) and str(option).strip()
    ][:5]

    if not question and not options:
        return None
    if not question:
        question = "Can you provide more context before I build the plan?"
    return {"question": question, "options": options}


def _normalize_plan_steps(steps: list[PlanStep], *, max_steps: int = DEFAULT_MAX_STEPS) -> list[PlanStep]:
    """Normalize planner output or a human-approved plan before execution."""
    normalized: list[PlanStep] = []
    valid_ids: set[int] = set()
    for i, raw in enumerate(steps[:max_steps], start=1):
        sid = raw.get("step_id", i)
        try:
            step_id = int(sid)
        except (TypeError, ValueError):
            step_id = i
        if step_id <= 0 or step_id in valid_ids:
            step_id = i
        valid_ids.add(step_id)

        agent_type = str(raw.get("agent_type") or "sql").lower().strip()
        if agent_type not in {"sql", "analysis"}:
            agent_type = "sql"

        depends_on: list[int] = []
        for dep in raw.get("depends_on") or []:
            try:
                dep_id = int(dep)
            except (TypeError, ValueError):
                continue
            if dep_id > 0 and dep_id != step_id:
                depends_on.append(dep_id)

        description = str(raw.get("description") or "").strip() or "(no description)"
        normalized.append({
            "step_id": step_id,
            "description": description,
            "agent_type": agent_type,
            "depends_on": depends_on,
        })
    return normalized


def _fetch_planner_schema_context(
    client: DatabaseClient,
    *,
    schema_name: str = "public",
) -> str:
    """Call get_schema before planning so the planner can ground table/column choices."""
    try:
        schema_tool = build_schema_read_tools(client)[0]
        output = schema_tool.invoke({"schema_name": schema_name, "table_filter": None})
    except Exception as exc:
        logger.warning("planner get_schema failed: %s", exc)
        return f"get_schema failed before planning: {exc}"

    text = output if isinstance(output, str) else str(output)
    return _truncate_context(text, _PLANNER_SCHEMA_CONTEXT_MAX_CHARS, label="get_schema")


def _truncate_context(text: str, max_chars: int, *, label: str) -> str:
    if len(text) <= max_chars:
        return text
    suffix = f"\n\n[{label} truncated to {max_chars} chars for planner context]"
    return text[: max(0, max_chars - len(suffix))].rstrip() + suffix


def _format_conversation_context(messages: list[Any]) -> str:
    """Keep prior turns and system context visible to the planner."""
    if not messages:
        return ""
    lines: list[str] = []
    for msg in messages:
        cls_name = msg.__class__.__name__
        if cls_name == "SystemMessage":
            role = "system"
        elif cls_name == "AIMessage":
            role = "assistant"
        elif cls_name == "HumanMessage":
            role = "user"
        else:
            role = cls_name
        content = str(getattr(msg, "content", "") or "").strip()
        if not content:
            continue
        lines.append(f"{role}: {content}")
    return _truncate_context(
        "\n\n".join(lines),
        _PLANNER_CONVERSATION_CONTEXT_MAX_CHARS,
        label="conversation context",
    )


def _build_planner_human_prompt(
    question: str,
    *,
    schema_context: str = "",
    conversation_context: str = "",
) -> str:
    blocks = []
    if schema_context:
        blocks.append(
            "Database schema already fetched via get_schema before planning:\n"
            f"{schema_context}"
        )
    if conversation_context:
        blocks.append(
            "Available conversation/user context. Use this to resolve follow-ups:\n"
            f"{conversation_context}"
        )
    blocks.append(f"Current user request:\n{question}")
    blocks.append(
        "Decide whether you have enough context to create executable steps. "
        "If yes, return a plan. If not, ask for clarification with options."
    )
    return "\n\n".join(blocks)


def prepare_planner_context(
    client: DatabaseClient,
    messages: list[Any],
    *,
    schema_name: str = "public",
) -> tuple[str, str]:
    """Return (schema_context, conversation_context) for plan preview/runtime."""
    return (
        _fetch_planner_schema_context(client, schema_name=schema_name),
        _format_conversation_context(messages),
    )


def generate_planner_decision(
    llm: Any,
    question: str,
    *,
    prompt: str = PLANNER_SYSTEM_PROMPT,
    max_steps: int = DEFAULT_MAX_STEPS,
    schema_context: str = "",
    conversation_context: str = "",
) -> tuple[list[PlanStep], PlannerClarification | None, list[str], int, int]:
    """Generate either a normalized plan or a clarification request."""
    response = llm.invoke([
        SystemMessage(content=prompt),
        HumanMessage(content=_build_planner_human_prompt(
            question,
            schema_context=schema_context,
            conversation_context=conversation_context,
        )),
    ])
    raw_text = response.content if isinstance(response.content, str) else str(response.content)
    in_tok, out_tok = _usage_from_response(response)
    raw_steps, clarification = _safe_parse_planner_decision(raw_text)
    plan = _normalize_plan_steps(raw_steps, max_steps=max_steps)
    errors: list[str] = []
    if not plan and clarification is None:
        errors.append("Planner returned empty/unparseable plan")
    return plan, clarification, errors, in_tok, out_tok


def generate_planner_plan(
    llm: Any,
    question: str,
    *,
    prompt: str = PLANNER_SYSTEM_PROMPT,
    max_steps: int = DEFAULT_MAX_STEPS,
    schema_context: str = "",
    conversation_context: str = "",
) -> tuple[list[PlanStep], list[str], int, int]:
    """Generate and normalize a plan without executing any specialist step."""
    plan, clarification, errors, in_tok, out_tok = generate_planner_decision(
        llm,
        question,
        prompt=prompt,
        max_steps=max_steps,
        schema_context=schema_context,
        conversation_context=conversation_context,
    )
    if clarification is not None and not plan:
        errors.append(clarification["question"])
    return plan, errors, in_tok, out_tok


def _format_prior_results(
    plan: list[PlanStep],
    step_results: dict[int, str],
    current_step: PlanStep,
) -> str:
    """Build context block for the specialist: descriptions + results of
    only the steps this step depends on."""
    deps = current_step.get("depends_on") or []
    if not deps:
        return "(no prior step results — this is an independent step)"
    lines = ["Prior step results (input context for this step):"]
    for dep_id in deps:
        prior = next((s for s in plan if s.get("step_id") == dep_id), None)
        if prior is None:
            lines.append(f"- Step {dep_id}: (missing — planner referenced unknown step_id)")
            continue
        result = step_results.get(dep_id, "(not yet executed)")
        if len(result) > _PRIOR_RESULT_TRUNCATE:
            result = result[:_PRIOR_RESULT_TRUNCATE] + "\n[...truncated]"
        lines.append(f"- Step {dep_id} ({prior.get('agent_type', '?')}): {prior.get('description', '')}")
        lines.append(f"  Result: {result}")
    return "\n".join(lines)


def _extract_final_answer_from_state(state: dict[str, Any]) -> str:
    """Read the most recent AIMessage with no pending tool_calls."""
    for msg in reversed(state.get("messages", [])):
        if msg.__class__.__name__ != "AIMessage":
            continue
        if getattr(msg, "tool_calls", None):
            continue
        content = getattr(msg, "content", "")
        if content:
            return str(content).strip()
    return ""


def _extract_latest_execute_sql_observation(state: dict[str, Any]) -> str:
    """Return the latest execute_sql observation from a specialist state.

    Planner aggregation must be grounded in the actual tool observation, not
    only in the specialist's prose summary. This preserves full result tables
    for list/top-N questions where the specialist may summarize only a few
    rows in its final answer.
    """
    messages = list(state.get("messages", []))
    execute_calls_by_id: dict[str, str] = {}
    latest_execute_query = ""
    observations: list[tuple[str, str]] = []

    for msg in messages:
        if msg.__class__.__name__ == "AIMessage":
            for call in getattr(msg, "tool_calls", []) or []:
                if not isinstance(call, dict) or call.get("name") != "execute_sql":
                    continue
                args = call.get("args") or {}
                query = str(args.get("query") or "") if isinstance(args, dict) else str(args)
                latest_execute_query = query
                call_id = call.get("id") or call.get("tool_call_id")
                if call_id:
                    execute_calls_by_id[str(call_id)] = query
            continue

        if msg.__class__.__name__ != "ToolMessage":
            continue
        tool_call_id = getattr(msg, "tool_call_id", None)
        tool_name = getattr(msg, "name", "") or ""
        if tool_name != "execute_sql" and str(tool_call_id) not in execute_calls_by_id:
            continue

        content = getattr(msg, "content", "")
        output = content if isinstance(content, str) else str(content)
        query = execute_calls_by_id.get(str(tool_call_id), latest_execute_query)
        observations.append((query, output))

    if not observations:
        return ""

    query, output = next(
        (
            (candidate_query, candidate_output)
            for candidate_query, candidate_output in reversed(observations)
            if not _is_execute_sql_error(candidate_output)
        ),
        observations[-1],
    )
    return _format_execute_sql_observation(query=query, output=output)


def _is_execute_sql_error(output: str) -> bool:
    return any(marker in output for marker in _SQL_ERROR_MARKERS)


def _format_execute_sql_observation(*, query: str, output: str) -> str:
    parts = [
        "Authoritative execute_sql observation for this step.",
        "Use this table/result as the source of truth for final aggregation.",
    ]
    if query:
        parts.append(f"SQL query:\n```sql\n{query.strip()}\n```")
    parts.append(f"SQL result:\n{output.strip()}")
    return _truncate_context(
        "\n\n".join(parts),
        _STEP_SQL_OBSERVATION_MAX_CHARS,
        label="execute_sql observation",
    )


def _combine_step_result(final_answer: str, sql_observation: str) -> str:
    final = final_answer or "(no answer produced)"
    if not sql_observation:
        return final
    return f"Specialist final answer:\n{final}\n\n{sql_observation}"


def _extract_user_question(messages: list[Any]) -> str:
    """Latest HumanMessage that is NOT a planner-internal reminder."""
    for msg in reversed(messages):
        if msg.__class__.__name__ == "HumanMessage":
            content = str(getattr(msg, "content", "") or "")
            if content:
                return content
    return ""


def _format_clarification_message(clarification: PlannerClarification) -> str:
    question = str(clarification.get("question") or "").strip()
    options = [str(option).strip() for option in clarification.get("options", []) if str(option).strip()]
    if not options:
        return question
    option_lines = "\n".join(f"{idx}. {option}" for idx, option in enumerate(options, start=1))
    return f"{question}\n\nGoi y lua chon:\n{option_lines}"


def _usage_from_response(response: Any) -> tuple[int, int]:
    """Read input/output tokens from a single LangChain LLM response."""
    usage = getattr(response, "usage_metadata", None) or {}
    return int(usage.get("input_tokens", 0) or 0), int(usage.get("output_tokens", 0) or 0)


def _usage_from_messages(messages: list[Any]) -> tuple[int, int]:
    """Sum input/output tokens across every AIMessage with usage_metadata
    in a specialist's returned message list."""
    in_tok = 0
    out_tok = 0
    for msg in messages:
        if msg.__class__.__name__ != "AIMessage":
            continue
        usage = getattr(msg, "usage_metadata", None) or {}
        in_tok += int(usage.get("input_tokens", 0) or 0)
        out_tok += int(usage.get("output_tokens", 0) or 0)
    return in_tok, out_tok


# ---------------------------------------------------------------------------
# Builder
# ---------------------------------------------------------------------------


def build_planner_agent(
    *,
    client: DatabaseClient | None = None,
    model: str | None = None,
    llm: Any | None = None,
    temperature: float = 0.0,
    prompt: str = PLANNER_SYSTEM_PROMPT,
    aggregator_prompt: str = PLANNER_AGGREGATOR_PROMPT,
    max_steps: int = DEFAULT_MAX_STEPS,
    sql_agent: Any | None = None,
    analysis_agent: Any | None = None,
) -> Any:
    """Build the planner supervisor agent.

    Args:
        client: Database client. Defaults to the module-level singleton.
        model: Override model id for planner+aggregator LLM calls.
        llm: Pre-built planner LLM. Mutually exclusive with ``model``.
        temperature: Planner+aggregator sampling temperature. Default 0.0
            (deterministic — planning shouldn't be creative).
        prompt: Planner system prompt.
        aggregator_prompt: Aggregator system prompt.
        max_steps: Hard cap on plan length.
        sql_agent: Inject pre-built SQL specialist (for tests).
        analysis_agent: Inject pre-built Analysis specialist (for tests).
    """
    db_client = client or get_client()
    planner_llm = llm or build_env_chat_model(
        model_ref=model or MODEL_NAME, task="planner", temperature=temperature
    )

    # Specialists are built once per planner instance and reused across steps.
    _sql = sql_agent if sql_agent is not None else build_sql_agent_with_retry(
        client=db_client, model=model
    )
    _analysis = analysis_agent if analysis_agent is not None else build_analysis_agent(
        client=db_client, model=model, enable_few_shot=True
    )

    def plan_node(state: PlannerState) -> dict[str, Any]:
        messages = list(state.get("messages", []))
        user_q = _extract_user_question(messages)
        if not user_q:
            return {
                "user_question": "",
                "conversation_context": "",
                "schema_context": "",
                "plan": [],
                "clarification": {},
                "step_results": {},
                "step_errors": ["No HumanMessage found in input state"],
            }

        schema_context, conversation_context = prepare_planner_context(db_client, messages)

        approved_plan = _normalize_plan_steps(
            list(state.get("approved_plan", [])),
            max_steps=max_steps,
        )
        if approved_plan:
            logger.info("planner: using human-approved plan with %d step(s)", len(approved_plan))
            return {
                "user_question": user_q,
                "conversation_context": conversation_context,
                "schema_context": schema_context,
                "plan": approved_plan,
                "clarification": {},
                "step_results": {},
                "step_errors": [],
                "total_input_tokens": 0,
                "total_output_tokens": 0,
            }

        try:
            plan, clarification, errors, plan_in_tok, plan_out_tok = generate_planner_decision(
                planner_llm,
                user_q,
                prompt=prompt,
                max_steps=max_steps,
                schema_context=schema_context,
                conversation_context=conversation_context,
            )
        except Exception as exc:
            logger.exception("planner LLM call failed")
            return {
                "user_question": user_q,
                "conversation_context": conversation_context,
                "schema_context": schema_context,
                "plan": [],
                "clarification": {},
                "step_results": {},
                "step_errors": [f"Planner LLM crash: {exc}"],
                "total_input_tokens": 0,
                "total_output_tokens": 0,
            }

        if clarification is not None and not plan:
            logger.info("planner: requesting clarification before execution")
            return {
                "user_question": user_q,
                "conversation_context": conversation_context,
                "schema_context": schema_context,
                "plan": [],
                "clarification": clarification,
                "step_results": {},
                "step_errors": errors,
                "total_input_tokens": plan_in_tok,
                "total_output_tokens": plan_out_tok,
            }

        logger.info(
            "planner: decomposed into %d step(s) (plan_llm tokens %d/%d)",
            len(plan), plan_in_tok, plan_out_tok,
        )
        return {
            "user_question": user_q,
            "conversation_context": conversation_context,
            "schema_context": schema_context,
            "plan": plan,
            "clarification": {},
            "step_results": {},
            "step_errors": errors,
            "total_input_tokens": plan_in_tok,
            "total_output_tokens": plan_out_tok,
        }

    def execute_steps_node(state: PlannerState) -> dict[str, Any]:
        if state.get("clarification"):
            return {
                "step_results": dict(state.get("step_results", {})),
                "step_errors": list(state.get("step_errors", [])),
            }

        plan = list(state.get("plan", []))
        step_results = dict(state.get("step_results", {}))
        step_errors = list(state.get("step_errors", []))
        user_q = state.get("user_question", "")
        conversation_context = state.get("conversation_context", "")
        schema_context = state.get("schema_context", "")
        in_tok_acc = int(state.get("total_input_tokens", 0))
        out_tok_acc = int(state.get("total_output_tokens", 0))

        for step in plan:
            sid = int(step.get("step_id", -1))
            agent_type = (step.get("agent_type") or "").lower()
            description = step.get("description", "")

            prior_context = _format_prior_results(plan, step_results, step)
            specialist_input = (
                f"User's original question: {user_q}\n\n"
                f"Conversation context:\n{conversation_context or '(none)'}\n\n"
                f"Schema context fetched before planning via get_schema:\n{schema_context or '(unavailable)'}\n\n"
                f"{prior_context}\n\n"
                f"Now execute this step ({sid}/{len(plan)}):\n{description}"
            )

            agent = _sql if agent_type == "sql" else _analysis
            try:
                result_state = agent.invoke({
                    "messages": [HumanMessage(content=specialist_input)]
                })
                final_answer = _extract_final_answer_from_state(result_state) or "(no answer produced)"
                sql_observation = _extract_latest_execute_sql_observation(result_state)
                result_text = _combine_step_result(final_answer, sql_observation)
                # Capture specialist token usage (sum across all internal AIMessages)
                step_in_tok, step_out_tok = _usage_from_messages(result_state.get("messages", []))
                in_tok_acc += step_in_tok
                out_tok_acc += step_out_tok
            except Exception as exc:
                logger.warning("planner: step %d crashed: %s", sid, exc)
                result_text = f"ERROR: {exc}"
                step_errors.append(f"Step {sid}: {exc}")
                step_in_tok, step_out_tok = 0, 0

            step_results[sid] = result_text
            logger.info(
                "planner: completed step %d via %s (result %d chars, tokens %d/%d)",
                sid, agent_type, len(result_text), step_in_tok, step_out_tok,
            )

        return {
            "step_results": step_results,
            "step_errors": step_errors,
            "total_input_tokens": in_tok_acc,
            "total_output_tokens": out_tok_acc,
        }

    def aggregate_node(state: PlannerState) -> dict[str, Any]:
        plan = state.get("plan", [])
        step_results = state.get("step_results", {})
        user_q = state.get("user_question", "")
        step_errors = state.get("step_errors", [])
        in_tok_acc = int(state.get("total_input_tokens", 0))
        out_tok_acc = int(state.get("total_output_tokens", 0))

        clarification = state.get("clarification")
        if clarification:
            return {
                "messages": [AIMessage(content=_format_clarification_message(clarification))],
                "total_input_tokens": in_tok_acc,
                "total_output_tokens": out_tok_acc,
            }

        if not plan:
            err_text = "; ".join(step_errors) if step_errors else "unknown failure"
            return {
                "messages": [AIMessage(content=f"Xin lỗi, planner không tạo được kế hoạch: {err_text}")],
                "total_input_tokens": in_tok_acc,
                "total_output_tokens": out_tok_acc,
            }

        result_block = "\n\n".join(
            f"### Step {s.get('step_id')} (agent: {s.get('agent_type')})\n"
            f"Task: {s.get('description')}\n"
            f"Result: {step_results.get(int(s.get('step_id', -1)), '(missing)')}"
            for s in plan
        )

        try:
            response = planner_llm.invoke([
                SystemMessage(content=aggregator_prompt),
                HumanMessage(content=(
                    f"User's original question: {user_q}\n\n"
                    f"Plan executed:\n{result_block}\n\n"
                    "Write the final unified answer in Vietnamese."
                )),
            ])
            final = response.content if isinstance(response.content, str) else str(response.content)
            agg_in_tok, agg_out_tok = _usage_from_response(response)
            in_tok_acc += agg_in_tok
            out_tok_acc += agg_out_tok
        except Exception as exc:
            logger.exception("aggregator LLM call failed")
            final = (
                f"Xin lỗi, aggregator gặp lỗi ({exc}). Kết quả thô từ các bước:\n\n"
                + result_block
            )

        return {
            "messages": [AIMessage(content=final.strip())],
            "total_input_tokens": in_tok_acc,
            "total_output_tokens": out_tok_acc,
        }

    builder = StateGraph(PlannerState)
    builder.add_node("plan", plan_node)
    builder.add_node("execute_steps", execute_steps_node)
    builder.add_node("aggregate", aggregate_node)

    builder.add_edge(START, "plan")
    builder.add_edge("plan", "execute_steps")
    builder.add_edge("execute_steps", "aggregate")
    builder.add_edge("aggregate", END)

    return builder.compile()


@lru_cache(maxsize=1)
def get_default_planner_agent() -> Any:
    return build_planner_agent()
