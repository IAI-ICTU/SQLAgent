from __future__ import annotations

import json
import unittest
from typing import Any, Sequence

from src.adapters.database.base import DatabaseClient
from src.domains.database import ColumnInfo, ForeignKeyInfo, QueryResult, SchemaInfo, TableInfo
from src.pipelines.agents.tools.sql_tools import (
    build_brainstorm_tools,
    build_schema_advisor_tools,
    build_sql_tools,
)


class _FakeClient(DatabaseClient):
    def check_connection(self) -> None:
        return None

    def execute_sql(
        self,
        query: str,
        params: Sequence[Any] | None = None,
        *,
        limit: int = 100,
    ) -> QueryResult:
        return QueryResult(columns=["ok"], rows=[{"ok": 1}], row_count=1)

    def introspect(self, schema: str = "public") -> SchemaInfo:
        return SchemaInfo(schema=schema, tables=[])

    def close(self) -> None:
        return None


class _FakeSchemaClient(_FakeClient):
    def introspect(self, schema: str = "public") -> SchemaInfo:
        return SchemaInfo(
            schema=schema,
            tables=[
                TableInfo(
                    name="employees",
                    schema=schema,
                    row_count=42,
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
                    foreign_keys=[
                        ForeignKeyInfo(
                            column="department_id",
                            ref_table="departments",
                            ref_column="id",
                        )
                    ],
                )
            ],
        )


def _tool_names(tools: list[Any]) -> set[str]:
    return {tool.name for tool in tools}


def _get_tool(tools: list[Any], name: str) -> Any:
    return next(tool for tool in tools if tool.name == name)


class AgentToolsetTests(unittest.TestCase):
    def test_sql_agent_gets_raw_sql_execution(self) -> None:
        names = _tool_names(build_sql_tools(_FakeClient()))

        self.assertEqual(names, {"get_schema", "execute_sql"})

    def test_brainstorm_agent_is_schema_only(self) -> None:
        names = _tool_names(build_brainstorm_tools(_FakeClient()))

        self.assertEqual(names, {"get_schema"})

    def test_schema_advisor_gets_metadata_tools_not_raw_sql(self) -> None:
        names = _tool_names(build_schema_advisor_tools(_FakeClient()))

        self.assertIn("get_schema", names)
        self.assertIn("inspect_schema_health", names)
        self.assertIn("inspect_table_profile", names)
        self.assertIn("inspect_indexes", names)
        self.assertNotIn("execute_sql", names)

    def test_get_schema_defaults_to_markdown_output(self) -> None:
        tool = _get_tool(build_sql_tools(_FakeSchemaClient()), "get_schema")

        output = tool.invoke({"schema_name": "public"})

        self.assertIn("# Schema: `public`", output)
        self.assertIn("## `employees`", output)
        self.assertIn("`department_id` -> `departments.id`", output)

    def test_get_schema_can_return_structured_json_output(self) -> None:
        tool = _get_tool(
            build_sql_tools(_FakeSchemaClient(), schema_format="json"),
            "get_schema",
        )

        payload = json.loads(tool.invoke({"schema_name": "public"}))

        self.assertEqual(payload["format"], "schema_introspection_v1")
        self.assertEqual(payload["schema"], "public")
        self.assertEqual(payload["tables"][0]["name"], "employees")
        self.assertEqual(payload["tables"][0]["columns"][0]["name"], "id")
        self.assertTrue(payload["tables"][0]["columns"][0]["primary_key"])
        self.assertEqual(payload["tables"][0]["foreign_keys"][0]["ref_table"], "departments")


if __name__ == "__main__":
    unittest.main()
