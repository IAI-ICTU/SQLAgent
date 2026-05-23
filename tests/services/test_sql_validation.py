from __future__ import annotations

import unittest
from typing import Any, Sequence

from src.adapters.database.base import DatabaseClient
from src.domains.database import ColumnInfo, QueryResult, SchemaInfo, TableInfo
from src.pipelines.agents.tools.sql_tools import build_sql_tools
from src.services.sql_validation import validate_sql_against_schema


class _SchemaClient(DatabaseClient):
    def __init__(self) -> None:
        self.executed: list[str] = []

    def check_connection(self) -> None:
        return None

    def execute_sql(
        self,
        query: str,
        params: Sequence[Any] | None = None,
        *,
        limit: int = 100,
    ) -> QueryResult:
        self.executed.append(query)
        return QueryResult(columns=["ok"], rows=[{"ok": 1}], row_count=1)

    def introspect(self, schema: str = "public") -> SchemaInfo:
        return SchemaInfo(
            schema=schema,
            tables=[
                TableInfo(
                    name="employees",
                    schema=schema,
                    columns=[
                        ColumnInfo("employee_id", "integer", False, True, None),
                        ColumnInfo("full_name", "text", False, False, None),
                        ColumnInfo("department_id", "integer", True, False, None),
                        ColumnInfo("salary", "numeric", True, False, None),
                    ],
                    foreign_keys=[],
                    row_count=10,
                ),
                TableInfo(
                    name="departments",
                    schema=schema,
                    columns=[
                        ColumnInfo("department_id", "integer", False, True, None),
                        ColumnInfo("name", "text", False, False, None),
                    ],
                    foreign_keys=[],
                    row_count=3,
                ),
            ],
        )

    def close(self) -> None:
        return None


class SqlValidationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.client = _SchemaClient()

    def test_valid_alias_column_query_passes(self) -> None:
        error = validate_sql_against_schema(
            self.client,
            "SELECT e.full_name, d.name FROM employees e JOIN departments d "
            "ON e.department_id = d.department_id",
        )

        self.assertIsNone(error)

    def test_unknown_table_is_reported_before_execution(self) -> None:
        error = validate_sql_against_schema(self.client, "SELECT * FROM payroll")

        self.assertIsNotNone(error)
        self.assertIn("unknown table", error.message)
        self.assertIn("employees", error.message)

    def test_unknown_alias_column_is_reported(self) -> None:
        error = validate_sql_against_schema(
            self.client,
            "SELECT e.missing_salary FROM employees e",
        )

        self.assertIsNotNone(error)
        self.assertIn("unknown column", error.message)
        self.assertIn("employees", error.message)

    def test_cte_reference_is_allowed(self) -> None:
        error = validate_sql_against_schema(
            self.client,
            "WITH high_salary AS (SELECT e.employee_id FROM employees e) "
            "SELECT high_salary.employee_id FROM high_salary",
        )

        self.assertIsNone(error)

    def test_information_schema_query_is_allowed(self) -> None:
        error = validate_sql_against_schema(
            self.client,
            "SELECT table_name FROM information_schema.tables WHERE table_schema = 'public'",
        )

        self.assertIsNone(error)

    def test_execute_sql_tool_returns_retryable_error_on_validation_failure(self) -> None:
        tool = next(t for t in build_sql_tools(self.client) if t.name == "execute_sql")

        output = tool.invoke({"query": "SELECT p.amount FROM payroll p"})

        self.assertIn("SQL error: validation failed before execution", output)
        self.assertEqual(self.client.executed, [])


if __name__ == "__main__":
    unittest.main()
