"""SQL agent with explicit self-correction loop.

Wraps the inner ReAct SQL agent (``build_sql_agent``) in an outer LangGraph
that detects failed ``execute_sql`` calls and forces a retry with an explicit
reminder message. This makes self-correction a measurable, ablatable step
rather than relying on the inner prompt to follow "try again" instructions.

Why this is its own module:
- Keeps ``sql_agent.py`` untouched so it can serve as the no-retry baseline
  for ablation studies.
- The outer state machine (``agent -> validate -> retry|end``) is explicit
  and easy to diagram in the thesis report.
"""

from __future__ import annotations

import logging
from functools import lru_cache
from typing import Annotated, Any, TypedDict

from langchain_core.messages import HumanMessage, ToolMessage
from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import add_messages

from src.adapters.database.base import DatabaseClient
from src.pipelines.agents.config import MODEL_NAME, TEMPERATURE
from src.pipelines.agents.nodes.sql_agent import build_sql_agent
from src.pipelines.agents.prompts.starter import STARTER_SYSTEM_PROMPT

logger = logging.getLogger(__name__)

DEFAULT_MAX_RETRIES = 3

# Markers produced by ``build_sql_tools`` when execute_sql fails or is blocked.
# See src/pipelines/agents/tools/sql_tools.py.
SQL_ERROR_MARKERS: tuple[str, ...] = (
    "SQL error:",
    "Guardrail blocked SQL:",
)

_RETRY_REMINDER_TEMPLATE = (
    "The previous SQL query failed.\n\n"
    "Error message:\n{error}\n\n"
    "This is retry attempt {attempt} of {max_retries}. "
    "Analyze the error carefully and rewrite the SQL to fix it.\n"
    "- If the error mentions a missing or unknown column/table, call "
    "`get_schema` with a `table_filter` to verify the correct names "
    "before writing the next query.\n"
    "- If the error is a syntax issue, simplify the query.\n"
    "- Do not repeat the exact same query."
)


class SqlRetryState(TypedDict, total=False):
    """State for the outer self-correction graph."""

    messages: Annotated[list, add_messages]
    retry_count: int
    error_history: list[str]


def _tool_message_name(message: Any) -> str:
    return getattr(message, "name", "") or ""


def _tool_message_content(message: Any) -> str:
    content = getattr(message, "content", "")
    if isinstance(content, str):
        return content
    return str(content)


def _last_execute_sql_failed(messages: list[Any]) -> tuple[bool, str | None]:
    """Inspect messages and return ``(failed, error_text)`` for the most
    recent ``execute_sql`` tool call.

    If the last ``execute_sql`` ToolMessage contains any of
    :data:`SQL_ERROR_MARKERS`, the call is treated as failed. If no
    ``execute_sql`` was ever called, returns ``(False, None)``.
    """
    for msg in reversed(messages):
        if isinstance(msg, ToolMessage) and _tool_message_name(msg) == "execute_sql":
            content = _tool_message_content(msg)
            for marker in SQL_ERROR_MARKERS:
                if marker in content:
                    return True, content
            return False, None
    return False, None


def build_sql_agent_with_retry(
    *,
    client: DatabaseClient | None = None,
    model: str | None = None,
    llm: Any | None = None,
    temperature: float = TEMPERATURE,
    prompt: str = STARTER_SYSTEM_PROMPT,
    max_retries: int = DEFAULT_MAX_RETRIES,
    inner_agent: Any | None = None,
) -> Any:
    """Build a SQL agent with explicit self-correction loop.

    Args:
        client: Database client. Defaults to the module-level singleton.
        model: Override the chat model.
        llm: Pre-built LangChain chat model. Mutually exclusive with ``model``.
        temperature: Sampling temperature for the inner agent.
        prompt: System prompt for the inner ReAct agent.
        max_retries: Maximum number of explicit re-invocations of the inner
            agent after a failed ``execute_sql``. Defaults to 3.
        inner_agent: Optional pre-built ReAct agent. Used by tests to inject
            mocks; in production leave as ``None`` to build via
            :func:`build_sql_agent`.

    Returns:
        A compiled LangGraph runnable that accepts ``{"messages": [...]}`` and
        returns ``{"messages": [...], "retry_count": int, "error_history":
        [...]}``.
    """
    react_agent = inner_agent or build_sql_agent(
        client=client,
        model=model,
        llm=llm,
        temperature=temperature,
        prompt=prompt,
    )

    def agent_node(state: SqlRetryState) -> dict[str, Any]:
        prior_messages = list(state.get("messages", []))
        result = react_agent.invoke({"messages": prior_messages})
        all_messages = list(result.get("messages", []))
        new_messages = all_messages[len(prior_messages):]
        return {"messages": new_messages}

    def validate_node(state: SqlRetryState) -> dict[str, Any]:
        failed, error = _last_execute_sql_failed(list(state.get("messages", [])))
        history = list(state.get("error_history", []))
        if failed and error:
            history.append(error)
            logger.info(
                "sql_retry: detected SQL failure attempt=%d error=%s",
                state.get("retry_count", 0),
                error[:200].replace("\n", " "),
            )
        return {"error_history": history}

    def should_retry(state: SqlRetryState) -> str:
        failed, _ = _last_execute_sql_failed(list(state.get("messages", [])))
        retries = int(state.get("retry_count", 0))
        if failed and retries < max_retries:
            return "retry"
        return "end"

    def retry_node(state: SqlRetryState) -> dict[str, Any]:
        history = list(state.get("error_history", []))
        last_error = history[-1] if history else "unknown error"
        # Trim error to keep the reminder prompt small.
        trimmed_error = last_error if len(last_error) <= 600 else last_error[:600] + "..."
        attempt = int(state.get("retry_count", 0)) + 1
        reminder = HumanMessage(
            content=_RETRY_REMINDER_TEMPLATE.format(
                error=trimmed_error,
                attempt=attempt,
                max_retries=max_retries,
            )
        )
        logger.info("sql_retry: scheduling retry attempt=%d", attempt)
        return {"messages": [reminder], "retry_count": attempt}

    builder = StateGraph(SqlRetryState)
    builder.add_node("agent", agent_node)
    builder.add_node("validate", validate_node)
    builder.add_node("retry", retry_node)

    builder.add_edge(START, "agent")
    builder.add_edge("agent", "validate")
    builder.add_conditional_edges(
        "validate",
        should_retry,
        {"retry": "retry", "end": END},
    )
    builder.add_edge("retry", "agent")

    return builder.compile()


@lru_cache(maxsize=1)
def get_default_sql_agent_with_retry() -> Any:
    return build_sql_agent_with_retry()
