"""Tests for the benchmark helper functions in ``scripts.benchmark.run``.

These helpers carry non-trivial logic that affects every reported metric:
extracting the agent's SQL from message traces, comparing execution results,
and preprocessing gold SQL from Spider's SQLite-flavored syntax to PostgreSQL.

Bugs here would silently change accuracy numbers across the whole thesis,
so they're locked down with explicit unit tests.
"""

from __future__ import annotations

import unittest

from langchain_core.messages import AIMessage, HumanMessage

from scripts.benchmark.run import (
    _scope_client_to_allowed_tables,
    execution_match,
    extract_sql_from_agent,
    preprocess_gold_sql,
    strip_sql_fences,
)
from src.domains.database import ColumnInfo, QueryResult, SchemaInfo, TableInfo


def _qresult(rows: list[dict], columns: list[str]) -> QueryResult:
    return QueryResult(rows=rows, columns=columns, row_count=len(rows))


def _table(name: str) -> TableInfo:
    return TableInfo(
        name=name,
        schema="public",
        columns=[
            ColumnInfo(
                name="id",
                data_type="integer",
                is_nullable=False,
                is_primary_key=True,
                default=None,
            )
        ],
        foreign_keys=[],
        row_count=1,
    )


class _DummyClient:
    def check_connection(self) -> None:
        return None

    def execute_sql(self, query, params=None, *, limit=100) -> QueryResult:
        return QueryResult(columns=["id"], rows=[{"id": 1}], row_count=1)

    def introspect(self, schema: str = "public") -> SchemaInfo:
        return SchemaInfo(schema=schema, tables=[_table("account"), _table("unrelated")])

    def close(self) -> None:
        return None


class ExtractSqlFromAgentTests(unittest.TestCase):
    def test_returns_empty_when_no_tool_calls(self) -> None:
        messages = [HumanMessage(content="q"), AIMessage(content="hello")]
        self.assertEqual(extract_sql_from_agent(messages), "")

    def test_extracts_last_execute_sql_query(self) -> None:
        msg = AIMessage(
            content="",
            tool_calls=[
                {"name": "get_schema", "args": {"schema_name": "public"}, "id": "1"},
                {"name": "execute_sql", "args": {"query": "SELECT 1"}, "id": "2"},
            ],
        )
        self.assertEqual(extract_sql_from_agent([msg]), "SELECT 1")

    def test_walks_messages_in_reverse(self) -> None:
        first = AIMessage(
            content="",
            tool_calls=[{"name": "execute_sql", "args": {"query": "SELECT 1"}, "id": "1"}],
        )
        second = AIMessage(
            content="",
            tool_calls=[{"name": "execute_sql", "args": {"query": "SELECT 2"}, "id": "2"}],
        )
        # Latest call wins.
        self.assertEqual(extract_sql_from_agent([first, second]), "SELECT 2")

    def test_ignores_non_execute_sql_calls(self) -> None:
        msg = AIMessage(
            content="",
            tool_calls=[{"name": "make_chart", "args": {"title": "x"}, "id": "1"}],
        )
        self.assertEqual(extract_sql_from_agent([msg]), "")


class ExecutionMatchTests(unittest.TestCase):
    def test_returns_false_when_pred_or_gold_is_none(self) -> None:
        gold = _qresult([{"a": 1}], ["a"])
        self.assertFalse(execution_match(None, gold, "SELECT a FROM t"))
        self.assertFalse(execution_match(gold, None, "SELECT a FROM t"))

    def test_column_count_mismatch_returns_false(self) -> None:
        pred = _qresult([{"a": 1, "b": 2}], ["a", "b"])
        gold = _qresult([{"a": 1}], ["a"])
        self.assertFalse(execution_match(pred, gold, "SELECT a FROM t"))

    def test_truncated_results_never_match(self) -> None:
        pred = QueryResult(columns=["a"], rows=[{"a": 1}], row_count=1, truncated=True)
        gold = _qresult([{"a": 1}], ["a"])
        self.assertFalse(execution_match(pred, gold, "SELECT a FROM t"))
        self.assertFalse(execution_match(gold, pred, "SELECT a FROM t"))

    def test_order_insensitive_when_no_order_by(self) -> None:
        pred = _qresult([{"a": 2}, {"a": 1}], ["a"])
        gold = _qresult([{"a": 1}, {"a": 2}], ["a"])
        self.assertTrue(execution_match(pred, gold, "SELECT a FROM t"))

    def test_order_sensitive_when_gold_has_order_by(self) -> None:
        pred = _qresult([{"a": 2}, {"a": 1}], ["a"])
        gold = _qresult([{"a": 1}, {"a": 2}], ["a"])
        self.assertFalse(execution_match(pred, gold, "SELECT a FROM t ORDER BY a"))

    def test_order_sensitive_match(self) -> None:
        pred = _qresult([{"a": 1}, {"a": 2}], ["a"])
        gold = _qresult([{"a": 1}, {"a": 2}], ["a"])
        self.assertTrue(execution_match(pred, gold, "SELECT a FROM t ORDER BY a"))

    def test_column_labels_ignored(self) -> None:
        # Pred and gold have different column names but same values in
        # positional order — should still match.
        pred = _qresult([{"x": 1, "y": "a"}], ["x", "y"])
        gold = _qresult([{"col1": 1, "col2": "a"}], ["col1", "col2"])
        self.assertTrue(execution_match(pred, gold, "SELECT x, y FROM t"))


class PreprocessGoldSqlTests(unittest.TestCase):
    def test_rewrites_double_quoted_string_literal(self) -> None:
        sql = 'SELECT * FROM countries WHERE region = "Caribbean"'
        out = preprocess_gold_sql(sql)
        self.assertIn("'Caribbean'", out)
        self.assertNotIn('"Caribbean"', out)

    def test_preserves_qualified_identifiers(self) -> None:
        # "Stadium"."id" must NOT be rewritten — both sides of the qualifier
        # (left via lookahead, right via lookbehind) need to be preserved.
        sql = 'SELECT "Stadium"."id" FROM stadium'
        out = preprocess_gold_sql(sql)
        self.assertIn('"Stadium"."id"', out)
        self.assertNotIn("'Stadium'", out)
        self.assertNotIn("'id'", out)

    def test_preserves_alias_qualified_identifier(self) -> None:
        sql = 'SELECT T1."col" FROM t T1'
        out = preprocess_gold_sql(sql)
        self.assertIn('T1."col"', out)

    def test_escapes_embedded_single_quotes(self) -> None:
        sql = "SELECT * FROM t WHERE name = \"O'Brien\""
        out = preprocess_gold_sql(sql)
        self.assertIn("'O''Brien'", out)

    def test_no_change_when_no_double_quotes(self) -> None:
        sql = "SELECT a FROM t WHERE b = 'x'"
        self.assertEqual(preprocess_gold_sql(sql), sql)

    def test_period_between_quoted_idents_not_treated_as_literal(self) -> None:
        # Regression: a regex with "([^"]*)" matches the period between
        # "a"."b" as a literal. The hand-rolled scanner must not.
        sql = 'SELECT "T1"."col" FROM t T1'
        out = preprocess_gold_sql(sql)
        self.assertEqual(out, sql)

    def test_preserves_single_quoted_string_with_double_quotes_inside(self) -> None:
        # Single-quoted strings are passed through; do not interpret " inside.
        sql = "SELECT 'he said \"hi\"' FROM t"
        out = preprocess_gold_sql(sql)
        self.assertEqual(out, sql)


class StripSqlFencesTests(unittest.TestCase):
    def test_strips_sql_fence(self) -> None:
        self.assertEqual(strip_sql_fences("```sql\nSELECT 1\n```"), "SELECT 1")

    def test_strips_plain_fence(self) -> None:
        self.assertEqual(strip_sql_fences("```\nSELECT 1\n```"), "SELECT 1")

    def test_passthrough_when_no_fence(self) -> None:
        self.assertEqual(strip_sql_fences("SELECT 1"), "SELECT 1")

    def test_handles_extra_whitespace(self) -> None:
        self.assertEqual(strip_sql_fences("  ```sql\n  SELECT 1\n  ```  "), "SELECT 1")


class ScopedClientTests(unittest.TestCase):
    def test_allowed_tables_filter_schema_and_sql(self) -> None:
        client = _scope_client_to_allowed_tables(
            _DummyClient(),
            schema="public",
            allowed_tables=["account"],
        )

        self.assertEqual(client.introspect("public").table_names(), ["account"])
        self.assertEqual(client.execute_sql("SELECT * FROM account").row_count, 1)
        with self.assertRaises(PermissionError):
            client.execute_sql("SELECT * FROM unrelated")


if __name__ == "__main__":
    unittest.main()
