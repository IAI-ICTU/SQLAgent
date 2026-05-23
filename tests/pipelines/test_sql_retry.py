"""Tests for the SQL agent self-correction loop.

These tests inject a mock ReAct agent into ``build_sql_agent_with_retry`` so
the outer LangGraph can be exercised without hitting an LLM or a real
database. The mock returns scripted message sequences that simulate
``execute_sql`` succeeding or failing on each attempt.
"""

from __future__ import annotations

import unittest
from typing import Any
from unittest.mock import MagicMock

from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

from src.pipelines.agents.nodes.sql_agent_with_retry import (
    DEFAULT_MAX_RETRIES,
    _last_execute_sql_failed,
    build_sql_agent_with_retry,
)


def _tool_msg(content: str, name: str = "execute_sql", tool_call_id: str = "tc-1") -> ToolMessage:
    return ToolMessage(content=content, name=name, tool_call_id=tool_call_id)


class _ScriptedReactAgent:
    """Mock ReAct agent that returns a scripted set of new messages each call.

    Each entry in ``scripts`` is the list of messages the inner agent
    "produces" on that invocation (appended after whatever was passed in).
    """

    def __init__(self, scripts: list[list[Any]]) -> None:
        self.scripts = scripts
        self.calls: list[list[Any]] = []

    def invoke(self, payload: dict[str, Any]) -> dict[str, Any]:
        prior = list(payload.get("messages", []))
        self.calls.append(prior)
        index = min(len(self.calls) - 1, len(self.scripts) - 1)
        new_msgs = list(self.scripts[index])
        return {"messages": prior + new_msgs}


class LastExecuteSqlFailedTests(unittest.TestCase):
    def test_no_execute_sql_messages_returns_false(self) -> None:
        messages = [HumanMessage(content="hi"), AIMessage(content="hello")]
        failed, error = _last_execute_sql_failed(messages)
        self.assertFalse(failed)
        self.assertIsNone(error)

    def test_successful_execute_sql_returns_false(self) -> None:
        messages = [
            HumanMessage(content="q"),
            AIMessage(content="thinking"),
            _tool_msg("| col |\n| --- |\n| 1 |"),
        ]
        failed, error = _last_execute_sql_failed(messages)
        self.assertFalse(failed)
        self.assertIsNone(error)

    def test_failed_execute_sql_returns_true(self) -> None:
        messages = [
            HumanMessage(content="q"),
            _tool_msg('SQL error: column "foo" does not exist'),
        ]
        failed, error = _last_execute_sql_failed(messages)
        self.assertTrue(failed)
        self.assertIn("SQL error", error or "")

    def test_only_most_recent_execute_sql_counts(self) -> None:
        # First execute_sql failed, second succeeded -> overall not failed.
        messages = [
            HumanMessage(content="q"),
            _tool_msg("SQL error: bad"),
            AIMessage(content="retrying"),
            _tool_msg("| ok |"),
        ]
        failed, _ = _last_execute_sql_failed(messages)
        self.assertFalse(failed)

    def test_other_tool_messages_ignored(self) -> None:
        messages = [
            HumanMessage(content="q"),
            _tool_msg("SQL error: bad", name="execute_sql"),
            _tool_msg("schema info", name="get_schema"),
        ]
        # The most recent execute_sql is still the failure.
        failed, error = _last_execute_sql_failed(messages)
        self.assertTrue(failed)
        self.assertIn("SQL error", error or "")

    def test_guardrail_block_treated_as_failure(self) -> None:
        messages = [
            HumanMessage(content="q"),
            _tool_msg("Guardrail blocked SQL: write attempt"),
        ]
        failed, error = _last_execute_sql_failed(messages)
        self.assertTrue(failed)
        self.assertIn("Guardrail", error or "")


class SqlAgentRetryGraphTests(unittest.TestCase):
    """End-to-end tests for the outer retry graph using a scripted inner agent."""

    def test_no_retry_when_first_call_succeeds(self) -> None:
        inner = _ScriptedReactAgent(
            scripts=[
                [
                    AIMessage(content="will run sql"),
                    _tool_msg("| count |\n| --- |\n| 5 |"),
                    AIMessage(content="The answer is 5."),
                ],
            ]
        )
        agent = build_sql_agent_with_retry(inner_agent=inner, max_retries=3)

        result = agent.invoke({"messages": [HumanMessage(content="how many?")]})

        self.assertEqual(len(inner.calls), 1)
        self.assertEqual(result.get("retry_count", 0), 0)
        self.assertEqual(result.get("error_history", []), [])

    def test_retries_until_success(self) -> None:
        inner = _ScriptedReactAgent(
            scripts=[
                # Attempt 1: SQL fails.
                [
                    AIMessage(content="trying"),
                    _tool_msg("SQL error: column doesnotexist not found"),
                    AIMessage(content="I cannot answer."),
                ],
                # Attempt 2: SQL succeeds.
                [
                    AIMessage(content="rewriting"),
                    _tool_msg("| count |\n| --- |\n| 7 |"),
                    AIMessage(content="The answer is 7."),
                ],
            ]
        )
        agent = build_sql_agent_with_retry(inner_agent=inner, max_retries=3)

        result = agent.invoke({"messages": [HumanMessage(content="how many?")]})

        self.assertEqual(len(inner.calls), 2)
        self.assertEqual(result["retry_count"], 1)
        self.assertEqual(len(result["error_history"]), 1)
        self.assertIn("SQL error", result["error_history"][0])

        # The reminder HumanMessage should have been added before the second call.
        second_input = inner.calls[1]
        reminder_added = any(
            isinstance(m, HumanMessage) and "retry attempt" in m.content
            for m in second_input
        )
        self.assertTrue(reminder_added, "expected a retry reminder before retry")

    def test_stops_after_max_retries(self) -> None:
        # All attempts fail. With max_retries=2 we expect 1 initial + 2 retries = 3 calls.
        failing_script = [
            AIMessage(content="trying"),
            _tool_msg("SQL error: still broken"),
            AIMessage(content="failed"),
        ]
        inner = _ScriptedReactAgent(scripts=[failing_script] * 5)
        agent = build_sql_agent_with_retry(inner_agent=inner, max_retries=2)

        result = agent.invoke({"messages": [HumanMessage(content="q")]})

        self.assertEqual(len(inner.calls), 3)
        self.assertEqual(result["retry_count"], 2)
        self.assertEqual(len(result["error_history"]), 3)

    def test_default_max_retries_constant(self) -> None:
        self.assertEqual(DEFAULT_MAX_RETRIES, 3)

    def test_inner_agent_called_with_accumulated_messages(self) -> None:
        inner = _ScriptedReactAgent(
            scripts=[
                [_tool_msg("SQL error: bad"), AIMessage(content="failed")],
                [_tool_msg("| ok |"), AIMessage(content="done")],
            ]
        )
        agent = build_sql_agent_with_retry(inner_agent=inner, max_retries=3)

        agent.invoke({"messages": [HumanMessage(content="q")]})

        # First call sees only the user question.
        self.assertEqual(len(inner.calls[0]), 1)
        # Second call sees user question + first attempt's messages + reminder.
        self.assertGreater(len(inner.calls[1]), len(inner.calls[0]))


class BuildAgentSmokeTests(unittest.TestCase):
    """Smoke test that the builder wires nodes correctly without real LLM."""

    def test_builder_returns_runnable(self) -> None:
        mock_agent = MagicMock()
        mock_agent.invoke.return_value = {
            "messages": [
                HumanMessage(content="q"),
                AIMessage(content="answer"),
            ]
        }
        agent = build_sql_agent_with_retry(inner_agent=mock_agent)
        self.assertTrue(hasattr(agent, "invoke"))

        result = agent.invoke({"messages": [HumanMessage(content="q")]})
        self.assertIn("messages", result)


if __name__ == "__main__":
    unittest.main()
