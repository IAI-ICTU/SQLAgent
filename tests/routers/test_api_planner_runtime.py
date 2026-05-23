from __future__ import annotations

import unittest
from unittest.mock import AsyncMock, patch

from src.routers import api


class _User:
    id = "user-1"
    model_provider_mode = "direct"


class PlannerRuntimeAgentTests(unittest.IsolatedAsyncioTestCase):
    async def test_planner_builds_nested_specialists_with_user_llms(self) -> None:
        async def fake_build_user_chat_model(
            _db,
            _user,
            *,
            model_ref=None,
            task=None,
            temperature=0.0,
            **_kwargs,
        ):
            return f"llm:{task}:{model_ref}:{temperature}"

        build_user_llm = AsyncMock(side_effect=fake_build_user_chat_model)

        with (
            patch.object(api, "build_user_chat_model", build_user_llm),
            patch.object(api, "build_sql_agent_with_retry", return_value="sql-specialist") as build_sql,
            patch.object(api, "build_analysis_agent", return_value="analysis-specialist") as build_analysis,
            patch.object(api, "build_planner_agent", return_value="planner-runtime") as build_planner,
        ):
            result = await api._build_runtime_agent(
                db=object(),
                user=_User(),
                client=object(),
                profile="planner_agent",
                short_name="planner",
                primary_llm="planner-llm",
                primary_model_ref="planner-model",
                model_overrides={"sql": "sql-model", "analysis": "analysis-model"},
            )

        self.assertEqual(result, "planner-runtime")
        self.assertEqual(build_user_llm.await_count, 2)
        self.assertEqual(build_user_llm.await_args_list[0].kwargs["task"], "sql")
        self.assertEqual(build_user_llm.await_args_list[0].kwargs["model_ref"], "sql-model")
        self.assertEqual(build_user_llm.await_args_list[1].kwargs["task"], "analysis")
        self.assertEqual(build_user_llm.await_args_list[1].kwargs["model_ref"], "analysis-model")
        sql_temperature = api.get_sql_agent_profile("sql_agent_with_retry").temperature
        analysis_temperature = api.get_sql_agent_profile("analysis_agent").temperature
        self.assertEqual(build_sql.call_args.kwargs["llm"], f"llm:sql:sql-model:{sql_temperature}")
        self.assertEqual(
            build_analysis.call_args.kwargs["llm"],
            f"llm:analysis:analysis-model:{analysis_temperature}",
        )
        self.assertEqual(build_planner.call_args.kwargs["llm"], "planner-llm")
        self.assertEqual(build_planner.call_args.kwargs["sql_agent"], "sql-specialist")
        self.assertEqual(build_planner.call_args.kwargs["analysis_agent"], "analysis-specialist")


if __name__ == "__main__":
    unittest.main()
