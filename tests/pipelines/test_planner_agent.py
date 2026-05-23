"""Tests for the supervisor-pattern Planner agent.

Inject mock SQL/Analysis specialists so we can exercise the planner
graph without an LLM or DB. Mocks return canned final answers; we
verify:

1. Planner LLM output is parsed correctly (incl. markdown-fence
   stripping, dict/list shape variations, malformed JSON fallback).
2. Specialists are dispatched in plan order, with prior step results
   threaded into the prompt of dependent steps.
3. Aggregator is invoked once with all step results.
4. State carries plan + step_results + step_errors.
5. Failure modes (planner returns nothing, specialist crashes, missing
   HumanMessage) are handled gracefully.
"""

from __future__ import annotations

import unittest
from typing import Any
from unittest.mock import MagicMock

from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

from src.domains.database import ColumnInfo, QueryResult, SchemaInfo, TableInfo
from src.pipelines.agents.nodes.planner_agent import (
    DEFAULT_MAX_STEPS,
    PlanStep,
    _format_prior_results,
    _normalize_plan_steps,
    _safe_parse_plan,
    _safe_parse_planner_decision,
    build_planner_agent,
    generate_planner_decision,
    generate_planner_plan,
)


# ---------------------------------------------------------------------------
# Pure helper tests
# ---------------------------------------------------------------------------


class SafeParsePlanTests(unittest.TestCase):
    def test_clean_json_object(self) -> None:
        text = '{"steps": [{"step_id": 1, "description": "x", "agent_type": "sql", "depends_on": []}]}'
        plan = _safe_parse_plan(text)
        self.assertEqual(len(plan), 1)
        self.assertEqual(plan[0]["step_id"], 1)
        self.assertEqual(plan[0]["agent_type"], "sql")

    def test_top_level_list(self) -> None:
        text = '[{"step_id": 1, "agent_type": "sql"}]'
        plan = _safe_parse_plan(text)
        self.assertEqual(len(plan), 1)

    def test_strips_markdown_code_fence(self) -> None:
        text = '```json\n{"steps": [{"step_id": 1, "agent_type": "analysis"}]}\n```'
        plan = _safe_parse_plan(text)
        self.assertEqual(len(plan), 1)
        self.assertEqual(plan[0]["agent_type"], "analysis")

    def test_strips_plain_code_fence(self) -> None:
        text = '```\n{"steps": [{"step_id": 1}]}\n```'
        plan = _safe_parse_plan(text)
        self.assertEqual(len(plan), 1)

    def test_malformed_json_returns_empty(self) -> None:
        self.assertEqual(_safe_parse_plan("not json {"), [])

    def test_empty_input(self) -> None:
        self.assertEqual(_safe_parse_plan(""), [])

    def test_filters_non_dict_entries(self) -> None:
        text = '{"steps": [{"step_id": 1}, "garbage", null]}'
        plan = _safe_parse_plan(text)
        self.assertEqual(len(plan), 1)

    def test_parse_clarification_request(self) -> None:
        text = '{"action": "clarify", "question": "Which metric?", "options": ["Revenue", "Orders"]}'
        steps, clarification = _safe_parse_planner_decision(text)

        self.assertEqual(steps, [])
        self.assertIsNotNone(clarification)
        self.assertEqual(clarification["question"], "Which metric?")
        self.assertEqual(clarification["options"], ["Revenue", "Orders"])


class FormatPriorResultsTests(unittest.TestCase):
    def test_no_dependencies(self) -> None:
        step: PlanStep = {"step_id": 1, "depends_on": []}
        out = _format_prior_results([step], {}, step)
        self.assertIn("no prior", out)

    def test_with_dependencies(self) -> None:
        plan: list[PlanStep] = [
            {"step_id": 1, "description": "fetch X", "agent_type": "sql"},
            {"step_id": 2, "description": "analyze X", "agent_type": "analysis", "depends_on": [1]},
        ]
        results = {1: "X is 42"}
        out = _format_prior_results(plan, results, plan[1])
        self.assertIn("Step 1", out)
        self.assertIn("X is 42", out)

    def test_missing_dep_step_handled(self) -> None:
        plan: list[PlanStep] = [
            {"step_id": 2, "description": "analyze", "depends_on": [99]},
        ]
        out = _format_prior_results(plan, {}, plan[0])
        self.assertIn("missing", out.lower())


class NormalizePlanStepsTests(unittest.TestCase):
    def test_normalizes_agent_type_dependencies_and_ids(self) -> None:
        plan = _normalize_plan_steps([
            {"step_id": "bad", "description": "", "agent_type": "research", "depends_on": ["1", "x", 2]},
            {"step_id": 2, "description": "Analyze result", "agent_type": "analysis", "depends_on": [1]},
        ])

        self.assertEqual(plan[0]["step_id"], 1)
        self.assertEqual(plan[0]["agent_type"], "sql")
        self.assertEqual(plan[0]["description"], "(no description)")
        self.assertEqual(plan[0]["depends_on"], [2])
        self.assertEqual(plan[1]["agent_type"], "analysis")


class GeneratePlannerPlanTests(unittest.TestCase):
    def test_generates_normalized_plan_without_execution(self) -> None:
        llm = _mock_llm_sequence([
            '{"steps": [{"step_id": 1, "description": "count rows", "agent_type": "sql", "depends_on": []}]}'
        ])

        plan, errors, _, _ = generate_planner_plan(llm, "count rows")

        self.assertEqual(errors, [])
        self.assertEqual(plan[0]["description"], "count rows")
        self.assertEqual(llm.invoke.call_count, 1)

    def test_generates_clarification_without_plan(self) -> None:
        llm = _mock_llm_sequence([
            '{"action": "clarify", "question": "Which table should I analyze?", "options": ["employees", "departments"]}'
        ])

        plan, clarification, errors, _, _ = generate_planner_decision(llm, "help me analyze")

        self.assertEqual(plan, [])
        self.assertEqual(errors, [])
        self.assertIsNotNone(clarification)
        self.assertEqual(clarification["options"], ["employees", "departments"])


# ---------------------------------------------------------------------------
# End-to-end graph tests with mocked LLM + specialists
# ---------------------------------------------------------------------------


def _mock_llm_sequence(payloads: list[str]) -> Any:
    """Mock LLM whose .invoke() returns AIMessage(content=...) per call."""
    mock = MagicMock()
    responses = [AIMessage(content=p) for p in payloads]
    mock.invoke.side_effect = responses
    return mock


def _mock_specialist(answer: str) -> Any:
    """Mock specialist agent: .invoke() returns {messages: [final AIMessage]}."""
    agent = MagicMock()
    agent.invoke.return_value = {
        "messages": [AIMessage(content=answer)]
    }
    return agent


class _FakeSchemaClient:
    def check_connection(self) -> None:
        pass

    def execute_sql(self, query: str, params: Any = None, *, limit: int = 100) -> QueryResult:
        return QueryResult(columns=[], rows=[], row_count=0)

    def introspect(self, schema: str = "public") -> SchemaInfo:
        return SchemaInfo(
            schema=schema,
            tables=[
                TableInfo(
                    name="employees",
                    schema=schema,
                    columns=[
                        ColumnInfo(
                            name="id",
                            data_type="integer",
                            is_nullable=False,
                            is_primary_key=True,
                            default=None,
                        ),
                        ColumnInfo(
                            name="department_id",
                            data_type="integer",
                            is_nullable=True,
                            is_primary_key=False,
                            default=None,
                        ),
                    ],
                    foreign_keys=[],
                    row_count=10,
                )
            ],
        )

    def close(self) -> None:
        pass


class PlannerEndToEndTests(unittest.TestCase):
    def test_single_step_sql(self) -> None:
        plan_json = '{"steps": [{"step_id": 1, "description": "count loans", "agent_type": "sql", "depends_on": []}]}'
        aggregated = "Có **203** khoản vay status A."
        llm = _mock_llm_sequence([plan_json, aggregated])
        sql = _mock_specialist("203 loans found.")
        ana = _mock_specialist("(should not be called)")

        agent = build_planner_agent(
            client=_FakeSchemaClient(), llm=llm, sql_agent=sql, analysis_agent=ana,
        )
        result = agent.invoke({"messages": [HumanMessage(content="Đếm khoản vay status A")]})

        self.assertEqual(len(result["plan"]), 1)
        self.assertIn(1, result["step_results"])
        self.assertIn("203", result["step_results"][1])
        # SQL was invoked, analysis was NOT
        self.assertEqual(sql.invoke.call_count, 1)
        self.assertEqual(ana.invoke.call_count, 0)
        # Final aggregated answer surfaces as last AIMessage
        last = result["messages"][-1]
        self.assertIn("203", last.content)

    def test_sql_tool_observation_is_passed_to_aggregator(self) -> None:
        plan_json = '{"steps": [{"step_id": 1, "description": "top salaries", "agent_type": "sql", "depends_on": []}]}'
        llm = _mock_llm_sequence([plan_json, "aggregated"])
        sql = MagicMock()
        sql.invoke.return_value = {
            "messages": [
                AIMessage(
                    content="",
                    tool_calls=[{
                        "id": "call_1",
                        "name": "execute_sql",
                        "args": {"query": "SELECT id, full_name, salary FROM employees ORDER BY salary DESC LIMIT 10"},
                    }],
                ),
                ToolMessage(
                    content=(
                        "| id | full_name | salary |\n"
                        "| --- | --- | --- |\n"
                        "| 39 | Omar Le | 4.800 |\n"
                        "| 34 | Nhi Phan | 4.700 |"
                    ),
                    name="execute_sql",
                    tool_call_id="call_1",
                ),
                AIMessage(content="Top three: Omar, Nhi, Tuan."),
            ]
        }
        ana = _mock_specialist("noop")

        agent = build_planner_agent(client=_FakeSchemaClient(), llm=llm, sql_agent=sql, analysis_agent=ana)
        result = agent.invoke({"messages": [HumanMessage(content="top 10 luong cao nhat")]})

        self.assertIn("Authoritative execute_sql observation", result["step_results"][1])
        self.assertIn("Omar Le", result["step_results"][1])
        aggregate_messages = llm.invoke.call_args_list[1][0][0]
        aggregate_prompt = aggregate_messages[1].content
        self.assertIn("Authoritative execute_sql observation", aggregate_prompt)
        self.assertIn("Nhi Phan", aggregate_prompt)

    def test_planner_fetches_schema_before_llm_plan(self) -> None:
        plan_json = '{"steps": [{"step_id": 1, "description": "count employees", "agent_type": "sql", "depends_on": []}]}'
        llm = _mock_llm_sequence([plan_json, "aggregated"])
        sql = _mock_specialist("10 employees")
        ana = _mock_specialist("noop")

        agent = build_planner_agent(
            client=_FakeSchemaClient(), llm=llm, sql_agent=sql, analysis_agent=ana,
        )
        agent.invoke({"messages": [HumanMessage(content="count employees")]})

        planning_messages = llm.invoke.call_args_list[0][0][0]
        planning_prompt = planning_messages[1].content
        self.assertIn("Database schema already fetched via get_schema", planning_prompt)
        self.assertIn("employees", planning_prompt)
        self.assertIn("department_id", planning_prompt)

    def test_clarification_stops_before_specialist_execution(self) -> None:
        clarify_json = (
            '{"action": "clarify", "question": "Which metric should I analyze?", '
            '"options": ["Count employees", "Compare departments"]}'
        )
        llm = _mock_llm_sequence([clarify_json])
        sql = _mock_specialist("should not run")
        ana = _mock_specialist("should not run")

        agent = build_planner_agent(
            client=_FakeSchemaClient(), llm=llm, sql_agent=sql, analysis_agent=ana,
        )
        result = agent.invoke({"messages": [HumanMessage(content="I do not know what to do")]})

        self.assertEqual(result["plan"], [])
        self.assertEqual(sql.invoke.call_count, 0)
        self.assertEqual(ana.invoke.call_count, 0)
        self.assertEqual(llm.invoke.call_count, 1, "aggregator should not run for clarification")
        self.assertIn("Which metric", result["messages"][-1].content)
        self.assertIn("Count employees", result["messages"][-1].content)

    def test_approved_plan_bypasses_planner_llm_generation(self) -> None:
        approved_plan: list[PlanStep] = [
            {"step_id": 1, "description": "approved count", "agent_type": "sql", "depends_on": []}
        ]
        llm = _mock_llm_sequence(["aggregated approved answer"])
        sql = _mock_specialist("approved result")
        ana = _mock_specialist("noop")

        agent = build_planner_agent(client=_FakeSchemaClient(), llm=llm, sql_agent=sql, analysis_agent=ana)
        result = agent.invoke({
            "messages": [HumanMessage(content="original question")],
            "approved_plan": approved_plan,
        })

        self.assertEqual(result["plan"], approved_plan)
        self.assertEqual(sql.invoke.call_count, 1)
        self.assertEqual(llm.invoke.call_count, 1, "only aggregator should call the LLM")
        self.assertIn("aggregated approved answer", result["messages"][-1].content)

    def test_two_step_sql_then_analysis_with_handoff(self) -> None:
        plan_json = (
            '{"steps": ['
            '{"step_id": 1, "description": "find peak month", "agent_type": "sql", "depends_on": []},'
            '{"step_id": 2, "description": "decompose for that month", "agent_type": "analysis", "depends_on": [1]}'
            ']}'
        )
        aggregated = "Tháng cao nhất là **1998-06**, k_symbol UROK đóng góp lớn nhất."
        llm = _mock_llm_sequence([plan_json, aggregated])
        sql = _mock_specialist("Peak month: 1998-06 with sum=209M")
        ana = _mock_specialist("Top contributor: UROK +50M")

        agent = build_planner_agent(client=_FakeSchemaClient(), llm=llm, sql_agent=sql, analysis_agent=ana)
        result = agent.invoke({"messages": [HumanMessage(content="...")]})

        self.assertEqual(len(result["plan"]), 2)
        self.assertEqual(sql.invoke.call_count, 1)
        self.assertEqual(ana.invoke.call_count, 1)
        # Verify analysis specialist saw step 1's result in its prompt
        ana_call_payload = ana.invoke.call_args[0][0]
        ana_input_text = ana_call_payload["messages"][0].content
        self.assertIn("1998-06", ana_input_text, "step 2 must see step 1's result")
        self.assertIn("Peak month", ana_input_text)

    def test_invalid_plan_returns_friendly_message(self) -> None:
        llm = _mock_llm_sequence(["not valid json {"])
        sql = _mock_specialist("never called")
        ana = _mock_specialist("never called")

        agent = build_planner_agent(client=_FakeSchemaClient(), llm=llm, sql_agent=sql, analysis_agent=ana)
        result = agent.invoke({"messages": [HumanMessage(content="anything")]})

        self.assertEqual(result["plan"], [])
        self.assertIn("planner", result["messages"][-1].content.lower())
        self.assertEqual(sql.invoke.call_count, 0)
        self.assertEqual(ana.invoke.call_count, 0)
        self.assertTrue(result.get("step_errors"))

    def test_specialist_crash_recorded_as_error(self) -> None:
        plan_json = '{"steps": [{"step_id": 1, "agent_type": "sql", "description": "x", "depends_on": []}]}'
        aggregated = "Step failed."
        llm = _mock_llm_sequence([plan_json, aggregated])
        sql = MagicMock()
        sql.invoke.side_effect = RuntimeError("DB connection lost")
        ana = _mock_specialist("never")

        agent = build_planner_agent(client=_FakeSchemaClient(), llm=llm, sql_agent=sql, analysis_agent=ana)
        result = agent.invoke({"messages": [HumanMessage(content="x")]})

        self.assertIn("ERROR", result["step_results"][1])
        self.assertIn("DB connection lost", result["step_results"][1])
        self.assertTrue(any("Step 1" in e for e in result["step_errors"]))

    def test_max_steps_cap(self) -> None:
        # Planner returns 7 steps; with max_steps=3 only 3 should run.
        too_many_steps = ",".join(
            f'{{"step_id": {i}, "agent_type": "sql", "description": "s{i}", "depends_on": []}}'
            for i in range(1, 8)
        )
        plan_json = f'{{"steps": [{too_many_steps}]}}'
        llm = _mock_llm_sequence([plan_json, "agg"])
        sql = _mock_specialist("ok")
        ana = _mock_specialist("noop")

        agent = build_planner_agent(
            client=_FakeSchemaClient(), llm=llm, sql_agent=sql, analysis_agent=ana, max_steps=3
        )
        result = agent.invoke({"messages": [HumanMessage(content="x")]})

        self.assertEqual(len(result["plan"]), 3)
        self.assertEqual(sql.invoke.call_count, 3)

    def test_default_max_steps_constant(self) -> None:
        self.assertEqual(DEFAULT_MAX_STEPS, 5)

    def test_no_human_message_returns_error(self) -> None:
        llm = _mock_llm_sequence(["unused"])
        sql = _mock_specialist("noop")
        ana = _mock_specialist("noop")
        agent = build_planner_agent(client=_FakeSchemaClient(), llm=llm, sql_agent=sql, analysis_agent=ana)
        # Empty messages list — no HumanMessage to plan from
        result = agent.invoke({"messages": []})
        self.assertTrue(result.get("step_errors"))
        # LLM should NOT be called since we bail out before planning
        self.assertEqual(llm.invoke.call_count, 0)


if __name__ == "__main__":
    unittest.main()
