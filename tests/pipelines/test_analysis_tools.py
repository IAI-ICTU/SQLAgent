"""Tests for the deterministic analysis tools.

These tests cover two layers:

1. Pure SQL template builders — verify identifier quoting, parameter
   sanitization, and the exact shape of generated queries.
2. Tool wrapper behavior — verify input validation surfaces clear
   error messages and that the tool returns markdown with the SQL
   embedded for transparency.

A fake ``DatabaseClient`` is used so we never hit a real database.
"""

from __future__ import annotations

import unittest
from typing import Any, Sequence

from src.adapters.database.base import DatabaseClient
from src.domains.database import QueryResult, SchemaInfo
from src.pipelines.agents.tools.analysis_tools import (
    _build_anomaly_grouped_sql,
    _build_anomaly_raw_sql,
    _build_compare_periods_dim_sql,
    _build_compare_periods_overall_sql,
    _build_decompose_change_sql,
    _build_metric_expr,
    _quote_ident,
    _quote_table,
    _summarize_delta,
    build_analysis_tools,
)


class FakeClient(DatabaseClient):
    """Records the SQL it was asked to run and returns a canned QueryResult."""

    def __init__(self, result: QueryResult | None = None, raise_exc: Exception | None = None) -> None:
        self.calls: list[str] = []
        self._result = result or QueryResult(columns=["x"], rows=[{"x": 1}], row_count=1)
        self._raise = raise_exc

    def check_connection(self) -> None:  # pragma: no cover - not used
        return None

    def execute_sql(
        self,
        query: str,
        params: Sequence[Any] | None = None,
        *,
        limit: int = 100,
    ) -> QueryResult:
        self.calls.append(query)
        if self._raise is not None:
            raise self._raise
        return self._result

    def introspect(self, schema: str = "public") -> SchemaInfo:  # pragma: no cover
        return SchemaInfo(schema=schema, tables=[])

    def close(self) -> None:  # pragma: no cover
        return None


# ---------------------------------------------------------------------------
# Identifier quoting
# ---------------------------------------------------------------------------


class QuoteIdentTests(unittest.TestCase):
    def test_simple_name_quoted(self) -> None:
        self.assertEqual(_quote_ident("revenue"), '"revenue"')

    def test_underscores_and_digits_allowed(self) -> None:
        self.assertEqual(_quote_ident("col_1"), '"col_1"')

    def test_leading_digit_rejected(self) -> None:
        self.assertIsNone(_quote_ident("1col"))

    def test_special_char_rejected(self) -> None:
        for bad in ['"; DROP TABLE x;', "a.b", "a b", "a-b", "a;b", ""]:
            with self.subTest(bad=bad):
                self.assertIsNone(_quote_ident(bad))

    def test_qualified_table_quoted(self) -> None:
        self.assertEqual(_quote_table("public.orders"), '"public"."orders"')

    def test_unqualified_table_quoted(self) -> None:
        self.assertEqual(_quote_table("orders"), '"orders"')

    def test_three_part_table_rejected(self) -> None:
        self.assertIsNone(_quote_table("a.b.c"))

    def test_injection_in_table_rejected(self) -> None:
        self.assertIsNone(_quote_table('orders"; DROP TABLE x; --'))


class MetricExprTests(unittest.TestCase):
    def test_count_star(self) -> None:
        self.assertEqual(_build_metric_expr("*", "count"), "count(*)")

    def test_sum_column(self) -> None:
        self.assertEqual(_build_metric_expr("revenue", "sum"), 'sum("revenue")')

    def test_invalid_column(self) -> None:
        self.assertIsNone(_build_metric_expr("rev; --", "sum"))

    def test_star_only_valid_for_count(self) -> None:
        # '*' is not a valid identifier so non-count aggs reject it.
        self.assertIsNone(_build_metric_expr("*", "sum"))


# ---------------------------------------------------------------------------
# SQL template shape
# ---------------------------------------------------------------------------


class AnomalySqlTests(unittest.TestCase):
    def test_raw_zscore_uses_threshold_and_limit(self) -> None:
        sql = _build_anomaly_raw_sql('"orders"', '"amount"', "zscore", 2.5, 10)
        self.assertIn("stddev_samp", sql)
        self.assertIn("> 2.5", sql)
        self.assertIn("LIMIT 10", sql)
        self.assertIn('"orders"', sql)
        self.assertIn('"amount"', sql)

    def test_raw_iqr_uses_percentile(self) -> None:
        sql = _build_anomaly_raw_sql('"orders"', '"amount"', "iqr", 2.5, 5)
        self.assertIn("percentile_cont(0.25)", sql)
        self.assertIn("percentile_cont(0.75)", sql)
        self.assertIn("1.5", sql)
        self.assertIn("LIMIT 5", sql)

    def test_grouped_zscore_uses_agg_and_groups_by_dim(self) -> None:
        sql = _build_anomaly_grouped_sql(
            '"sales"', '"amount"', '"region"', "sum", "zscore", 3.0, 7
        )
        self.assertIn('sum("amount")', sql)
        self.assertIn('GROUP BY "region"', sql)
        self.assertIn("> 3.0", sql)
        self.assertIn("LIMIT 7", sql)


class ComparePeriodsSqlTests(unittest.TestCase):
    def test_overall_uses_date_trunc_and_bucket_count(self) -> None:
        sql = _build_compare_periods_overall_sql(
            '"sales"', '"order_date"', 'sum("revenue")', "month", 1
        )
        self.assertIn("date_trunc('month'", sql)
        self.assertIn('sum("revenue")', sql)
        self.assertIn("LIMIT 3", sql)  # lag=1 → 2+1=3 buckets

    def test_overall_lag_3_returns_5_buckets(self) -> None:
        sql = _build_compare_periods_overall_sql(
            '"sales"', '"order_date"', 'sum("revenue")', "quarter", 3
        )
        self.assertIn("LIMIT 5", sql)

    def test_dim_breakdown_has_full_outer_join(self) -> None:
        sql = _build_compare_periods_dim_sql(
            '"sales"', '"order_date"', 'sum("revenue")', '"region"', "month", 1, 10
        )
        self.assertIn("FULL OUTER JOIN", sql)
        self.assertIn('"region"', sql)
        self.assertIn("LIMIT 10", sql)


class DecomposeChangeSqlTests(unittest.TestCase):
    def test_includes_contribution_pct_and_orders_by_abs_delta(self) -> None:
        sql = _build_decompose_change_sql(
            '"sales"', '"order_date"', '"region"', 'sum("revenue")', "month", 5
        )
        self.assertIn("contribution_pct", sql)
        self.assertIn("ORDER BY abs(j.delta)", sql)
        self.assertIn("LIMIT 5", sql)
        self.assertIn("FULL OUTER JOIN", sql)


# ---------------------------------------------------------------------------
# Δ summary helper
# ---------------------------------------------------------------------------


class SummarizeDeltaTests(unittest.TestCase):
    def test_empty_result(self) -> None:
        self.assertIn("no data", _summarize_delta(QueryResult(columns=[], rows=[], row_count=0), 1))

    def test_too_few_buckets(self) -> None:
        result = QueryResult(
            columns=["bucket", "metric"],
            rows=[{"bucket": "2026-04-01", "metric": 100}],
            row_count=1,
        )
        out = _summarize_delta(result, 1)
        self.assertIn("only 1 bucket", out)

    def test_normal_delta(self) -> None:
        result = QueryResult(
            columns=["bucket", "metric"],
            rows=[
                {"bucket": "2026-04-01", "metric": 120},
                {"bucket": "2026-03-01", "metric": 100},
            ],
            row_count=2,
        )
        out = _summarize_delta(result, 1)
        self.assertIn("100", out)
        self.assertIn("120", out)
        self.assertIn("+20.00%", out)

    def test_zero_prior_marks_pct_unavailable(self) -> None:
        result = QueryResult(
            columns=["bucket", "metric"],
            rows=[
                {"bucket": "2026-04-01", "metric": 50},
                {"bucket": "2026-03-01", "metric": 0},
            ],
            row_count=2,
        )
        out = _summarize_delta(result, 1)
        self.assertIn("n/a", out)


# ---------------------------------------------------------------------------
# Tool wrapper validation + happy path
# ---------------------------------------------------------------------------


class ToolWrapperTests(unittest.TestCase):
    def setUp(self) -> None:
        self.client = FakeClient()
        self.tools = {t.name: t for t in build_analysis_tools(self.client)}

    def test_three_tools_registered(self) -> None:
        self.assertEqual(
            set(self.tools.keys()),
            {"detect_anomalies", "compare_periods", "decompose_change"},
        )

    def test_detect_anomalies_rejects_bad_table(self) -> None:
        out = self.tools["detect_anomalies"].invoke({"table": "a; DROP", "numeric_col": "x"})
        self.assertIn("invalid table name", out)
        self.assertEqual(self.client.calls, [])

    def test_detect_anomalies_rejects_bad_method(self) -> None:
        out = self.tools["detect_anomalies"].invoke(
            {"table": "orders", "numeric_col": "amount", "method": "bogus"}
        )
        self.assertIn("method must be", out)

    def test_detect_anomalies_clamps_threshold(self) -> None:
        out = self.tools["detect_anomalies"].invoke(
            {"table": "orders", "numeric_col": "amount", "threshold": 99}
        )
        self.assertIn("threshold must be", out)

    def test_detect_anomalies_runs_grouped_when_dim_col_set(self) -> None:
        self.tools["detect_anomalies"].invoke(
            {
                "table": "sales",
                "numeric_col": "amount",
                "dim_col": "region",
                "agg": "sum",
            }
        )
        self.assertEqual(len(self.client.calls), 1)
        sql = self.client.calls[0]
        self.assertIn('GROUP BY "region"', sql)
        self.assertIn('sum("amount")', sql)

    def test_compare_periods_rejects_bad_period(self) -> None:
        out = self.tools["compare_periods"].invoke(
            {
                "table": "sales",
                "time_col": "ts",
                "metric_col": "rev",
                "period": "decade",
            }
        )
        self.assertIn("period must be", out)

    def test_compare_periods_overall_path(self) -> None:
        # Result must have at least 2 buckets for delta summary to fire.
        self.client._result = QueryResult(
            columns=["bucket", "metric"],
            rows=[
                {"bucket": "2026-04-01", "metric": 200},
                {"bucket": "2026-03-01", "metric": 100},
            ],
            row_count=2,
        )
        out = self.tools["compare_periods"].invoke(
            {"table": "sales", "time_col": "ts", "metric_col": "rev"}
        )
        self.assertIn("compare_periods", out)
        self.assertIn("Δ", out)
        self.assertIn("+100.00%", out)
        self.assertIn("```sql", out)

    def test_decompose_change_rejects_bad_dim(self) -> None:
        out = self.tools["decompose_change"].invoke(
            {
                "table": "sales",
                "dim_col": "region; DROP",
                "metric_col": "rev",
                "time_col": "ts",
            }
        )
        self.assertIn("invalid dim_col", out)

    def test_decompose_change_happy_path(self) -> None:
        self.tools["decompose_change"].invoke(
            {
                "table": "sales",
                "dim_col": "region",
                "metric_col": "rev",
                "time_col": "ts",
            }
        )
        self.assertEqual(len(self.client.calls), 1)
        self.assertIn("contribution_pct", self.client.calls[0])

    def test_sql_error_returns_friendly_message(self) -> None:
        bad_client = FakeClient(raise_exc=RuntimeError("table does not exist"))
        bad_tools = {t.name: t for t in build_analysis_tools(bad_client)}
        out = bad_tools["detect_anomalies"].invoke({"table": "nope", "numeric_col": "x"})
        self.assertIn("SQL failed", out)


if __name__ == "__main__":
    unittest.main()
