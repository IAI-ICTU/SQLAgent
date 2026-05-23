"""Specialized analysis tools backed by deterministic SQL templates.

These wrap canonical analytical patterns (anomaly detection, period
comparison, change decomposition) so the Analysis Agent can answer
"vì sao", "có bất thường không", "so với tháng trước" without having to
hand-write the SQL each turn.

All identifiers are validated against ``[A-Za-z_][A-Za-z0-9_]*`` and
inlined via Postgres double-quoting; numeric/enum params are clamped or
checked against allow-lists. We do NOT route through guardrails because
the templates are fixed and read-only by construction.
"""

from __future__ import annotations

import logging
import re
from typing import Any

from langchain_core.tools import tool

from src.adapters.database.base import DatabaseClient
from src.domains.database import QueryResult
from src.services.sql_validation import validate_sql_against_schema

logger = logging.getLogger(__name__)

_IDENT_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_VALID_AGGS = {"sum", "avg", "count", "min", "max"}
_VALID_PERIODS = {"day", "week", "month", "quarter", "year"}
_VALID_METHODS = {"zscore", "iqr"}
_DEFAULT_TOP_N = 10
_MAX_TOP_N = 50
_MIN_THRESHOLD = 1.0
_MAX_THRESHOLD = 6.0


def _err(msg: str) -> str:
    return f"analysis tool error: {msg}"


def _quote_ident(name: str) -> str | None:
    name = (name or "").strip()
    if not _IDENT_RE.match(name):
        return None
    return f'"{name}"'


def _quote_table(name: str) -> str | None:
    parts = (name or "").strip().split(".")
    if not 1 <= len(parts) <= 2:
        return None
    quoted = [_quote_ident(p) for p in parts]
    if any(p is None for p in quoted):
        return None
    return ".".join(quoted)  # type: ignore[arg-type]


def _clamp_top_n(top_n: int) -> int:
    try:
        n = int(top_n)
    except (TypeError, ValueError):
        return _DEFAULT_TOP_N
    return max(1, min(_MAX_TOP_N, n))


def _fmt_num(value: Any) -> str:
    if value is None:
        return "NULL"
    try:
        f = float(value)
    except (TypeError, ValueError):
        return str(value)
    if abs(f - round(f)) < 1e-9 and abs(f) < 1e15:
        return f"{int(round(f)):,}"
    return f"{f:,.4g}"


def _result_to_markdown(result: QueryResult) -> str:
    return result.to_markdown()


def _validate_sql(client: DatabaseClient, sql: str) -> str | None:
    validation_error = validate_sql_against_schema(client, sql)
    if validation_error is None:
        return None
    return _err(f"validation failed before execution: {validation_error.message}")


def build_analysis_tools(client: DatabaseClient) -> list:
    """Build deterministic analysis tools bound to a database client."""

    @tool
    def detect_anomalies(
        table: str,
        numeric_col: str,
        dim_col: str | None = None,
        method: str = "zscore",
        threshold: float = 2.5,
        agg: str = "sum",
        top_n: int = 10,
    ) -> str:
        """Find statistical outliers in a numeric column.

        Two modes:
        - Without ``dim_col``: scan raw rows and surface individual rows
          whose ``numeric_col`` value is far from the mean.
        - With ``dim_col``: aggregate ``numeric_col`` by ``dim_col`` first
          (using ``agg``), then surface dimensions whose aggregate is far
          from the cross-dimension mean. Use this for "which category is
          unusually high/low".

        Args:
            table: Table name, optionally schema-qualified ("schema.table").
            numeric_col: Numeric column to score for outliers.
            dim_col: Optional grouping column. When provided, anomalies are
                computed across aggregated values per group.
            method: 'zscore' (sensitive to mean/std) or 'iqr' (robust,
                uses Q1/Q3 fences). Default 'zscore'.
            threshold: For zscore, |z| above this is flagged (1.0..6.0).
                Ignored for IQR (uses 1.5*IQR fence). Default 2.5.
            agg: Aggregate function used when ``dim_col`` is set. One of
                sum/avg/count/min/max. Default 'sum'.
            top_n: Maximum rows to return (1..50). Default 10.
        """
        method_l = (method or "zscore").lower()
        if method_l not in _VALID_METHODS:
            return _err(f"method must be one of {sorted(_VALID_METHODS)}")
        agg_l = (agg or "sum").lower()
        if agg_l not in _VALID_AGGS:
            return _err(f"agg must be one of {sorted(_VALID_AGGS)}")
        try:
            thr = float(threshold)
        except (TypeError, ValueError):
            return _err("threshold must be numeric")
        if not _MIN_THRESHOLD <= thr <= _MAX_THRESHOLD:
            return _err(f"threshold must be in [{_MIN_THRESHOLD},{_MAX_THRESHOLD}]")
        n = _clamp_top_n(top_n)

        q_table = _quote_table(table)
        q_num = _quote_ident(numeric_col)
        if q_table is None:
            return _err(f"invalid table name: {table!r}")
        if q_num is None:
            return _err(f"invalid numeric_col: {numeric_col!r}")

        if dim_col is None:
            sql = _build_anomaly_raw_sql(q_table, q_num, method_l, thr, n)
        else:
            q_dim = _quote_ident(dim_col)
            if q_dim is None:
                return _err(f"invalid dim_col: {dim_col!r}")
            sql = _build_anomaly_grouped_sql(q_table, q_num, q_dim, agg_l, method_l, thr, n)

        validation = _validate_sql(client, sql)
        if validation:
            return validation
        try:
            result = client.execute_sql(sql, limit=n)
        except Exception as exc:
            logger.info("detect_anomalies SQL error: %s", exc)
            return _err(f"SQL failed: {exc}")

        header = (
            f"**detect_anomalies** on `{table}.{numeric_col}` "
            f"(method={method_l}"
            + (f", grouped by `{dim_col}` agg={agg_l}" if dim_col else "")
            + (f", threshold={thr}" if method_l == "zscore" else "")
            + ")"
        )
        return f"{header}\n\n{_result_to_markdown(result)}\n\n_SQL used:_\n```sql\n{sql}\n```"

    @tool
    def compare_periods(
        table: str,
        time_col: str,
        metric_col: str,
        period: str = "month",
        agg: str = "sum",
        lag: int = 1,
        dim_col: str | None = None,
        top_n: int = 10,
    ) -> str:
        """Compare a metric between two time buckets (current vs prior).

        Aggregates ``metric_col`` by ``date_trunc(period, time_col)`` and
        returns the most recent ``2 + lag`` buckets along with absolute
        and percentage deltas between the latest bucket and the bucket
        ``lag`` steps before it.

        With ``dim_col``: report current vs prior per-dimension breakdown
        (top N by absolute current value). Useful for "doanh thu tháng
        này so với tháng trước theo từng khu vực".

        Args:
            table: Table name, optionally schema-qualified.
            time_col: Date/timestamp column to bucket on.
            metric_col: Numeric column to aggregate. For ``agg='count'``,
                pass any non-null column or '*' (we substitute count(*)).
            period: Bucket size: day/week/month/quarter/year. Default 'month'.
            agg: sum/avg/count/min/max. Default 'sum'.
            lag: Steps between current and prior bucket (1 = consecutive).
                Default 1.
            dim_col: Optional grouping column for per-dimension comparison.
            top_n: Max rows for per-dimension breakdown (1..50). Default 10.
        """
        period_l = (period or "month").lower()
        if period_l not in _VALID_PERIODS:
            return _err(f"period must be one of {sorted(_VALID_PERIODS)}")
        agg_l = (agg or "sum").lower()
        if agg_l not in _VALID_AGGS:
            return _err(f"agg must be one of {sorted(_VALID_AGGS)}")
        try:
            lag_i = int(lag)
        except (TypeError, ValueError):
            return _err("lag must be integer")
        if not 1 <= lag_i <= 24:
            return _err("lag must be in [1,24]")
        n = _clamp_top_n(top_n)

        q_table = _quote_table(table)
        q_time = _quote_ident(time_col)
        if q_table is None:
            return _err(f"invalid table name: {table!r}")
        if q_time is None:
            return _err(f"invalid time_col: {time_col!r}")

        metric_expr = _build_metric_expr(metric_col, agg_l)
        if metric_expr is None:
            return _err(f"invalid metric_col: {metric_col!r}")

        if dim_col is None:
            sql = _build_compare_periods_overall_sql(q_table, q_time, metric_expr, period_l, lag_i)
            validation = _validate_sql(client, sql)
            if validation:
                return validation
            try:
                result = client.execute_sql(sql, limit=lag_i + 2)
            except Exception as exc:
                logger.info("compare_periods SQL error: %s", exc)
                return _err(f"SQL failed: {exc}")
            delta_block = _summarize_delta(result, lag_i)
            header = (
                f"**compare_periods** on `{table}` "
                f"(metric={agg_l}({metric_col}), period={period_l}, lag={lag_i})"
            )
            return f"{header}\n\n{_result_to_markdown(result)}\n\n{delta_block}\n\n_SQL used:_\n```sql\n{sql}\n```"

        q_dim = _quote_ident(dim_col)
        if q_dim is None:
            return _err(f"invalid dim_col: {dim_col!r}")
        sql = _build_compare_periods_dim_sql(q_table, q_time, metric_expr, q_dim, period_l, lag_i, n)
        validation = _validate_sql(client, sql)
        if validation:
            return validation
        try:
            result = client.execute_sql(sql, limit=n)
        except Exception as exc:
            logger.info("compare_periods (dim) SQL error: %s", exc)
            return _err(f"SQL failed: {exc}")
        header = (
            f"**compare_periods** on `{table}` grouped by `{dim_col}` "
            f"(metric={agg_l}({metric_col}), period={period_l}, lag={lag_i})"
        )
        return f"{header}\n\n{_result_to_markdown(result)}\n\n_SQL used:_\n```sql\n{sql}\n```"

    @tool
    def decompose_change(
        table: str,
        dim_col: str,
        metric_col: str,
        time_col: str,
        period: str = "month",
        agg: str = "sum",
        top_n: int = 10,
    ) -> str:
        """Identify top contributors to the change in a metric between the
        latest two time buckets.

        For each value of ``dim_col``, computes the metric in the latest
        bucket and the previous bucket, then ranks dimensions by
        |delta| descending. Use for "vì sao doanh thu giảm" — the top
        rows show which categories drove the change.

        Args:
            table: Table name, optionally schema-qualified.
            dim_col: Grouping column whose contribution we decompose.
            metric_col: Numeric column to aggregate (or '*' for count).
            time_col: Date/timestamp column to bucket on.
            period: day/week/month/quarter/year. Default 'month'.
            agg: sum/avg/count/min/max. Default 'sum'.
            top_n: Number of contributors to return (1..50). Default 10.
        """
        period_l = (period or "month").lower()
        if period_l not in _VALID_PERIODS:
            return _err(f"period must be one of {sorted(_VALID_PERIODS)}")
        agg_l = (agg or "sum").lower()
        if agg_l not in _VALID_AGGS:
            return _err(f"agg must be one of {sorted(_VALID_AGGS)}")
        n = _clamp_top_n(top_n)

        q_table = _quote_table(table)
        q_time = _quote_ident(time_col)
        q_dim = _quote_ident(dim_col)
        if q_table is None:
            return _err(f"invalid table name: {table!r}")
        if q_time is None:
            return _err(f"invalid time_col: {time_col!r}")
        if q_dim is None:
            return _err(f"invalid dim_col: {dim_col!r}")
        metric_expr = _build_metric_expr(metric_col, agg_l)
        if metric_expr is None:
            return _err(f"invalid metric_col: {metric_col!r}")

        sql = _build_decompose_change_sql(q_table, q_time, q_dim, metric_expr, period_l, n)
        validation = _validate_sql(client, sql)
        if validation:
            return validation
        try:
            result = client.execute_sql(sql, limit=n)
        except Exception as exc:
            logger.info("decompose_change SQL error: %s", exc)
            return _err(f"SQL failed: {exc}")
        header = (
            f"**decompose_change** on `{table}` by `{dim_col}` "
            f"(metric={agg_l}({metric_col}), period={period_l})"
        )
        return f"{header}\n\n{_result_to_markdown(result)}\n\n_SQL used:_\n```sql\n{sql}\n```"

    return [detect_anomalies, compare_periods, decompose_change]


# ---------------------------------------------------------------------------
# SQL template builders (pure functions, easy to unit test)
# ---------------------------------------------------------------------------


def _build_metric_expr(metric_col: str, agg: str) -> str | None:
    """Return a safe SQL expression like ``sum("revenue")`` or ``count(*)``."""
    raw = (metric_col or "").strip()
    if agg == "count" and raw == "*":
        return "count(*)"
    q = _quote_ident(raw)
    if q is None:
        return None
    return f"{agg}({q})"


def _build_anomaly_raw_sql(q_table: str, q_num: str, method: str, threshold: float, top_n: int) -> str:
    if method == "zscore":
        return (
            f"WITH stats AS (\n"
            f"  SELECT avg({q_num})::numeric AS mu, stddev_samp({q_num})::numeric AS sigma\n"
            f"  FROM {q_table}\n"
            f"  WHERE {q_num} IS NOT NULL\n"
            f")\n"
            f"SELECT t.{q_num} AS value,\n"
            f"       round(((t.{q_num}::numeric - s.mu) / NULLIF(s.sigma, 0)), 3) AS zscore\n"
            f"FROM {q_table} t CROSS JOIN stats s\n"
            f"WHERE s.sigma IS NOT NULL AND s.sigma <> 0\n"
            f"  AND abs((t.{q_num}::numeric - s.mu) / NULLIF(s.sigma, 0)) > {threshold}\n"
            f"ORDER BY abs((t.{q_num}::numeric - s.mu) / NULLIF(s.sigma, 0)) DESC\n"
            f"LIMIT {top_n}"
        )
    return (
        f"WITH stats AS (\n"
        f"  SELECT percentile_cont(0.25) WITHIN GROUP (ORDER BY {q_num}) AS q1,\n"
        f"         percentile_cont(0.75) WITHIN GROUP (ORDER BY {q_num}) AS q3\n"
        f"  FROM {q_table}\n"
        f"  WHERE {q_num} IS NOT NULL\n"
        f"),\n"
        f"fences AS (\n"
        f"  SELECT q1, q3, (q3 - q1) AS iqr,\n"
        f"         q1 - 1.5 * (q3 - q1) AS lo,\n"
        f"         q3 + 1.5 * (q3 - q1) AS hi\n"
        f"  FROM stats\n"
        f")\n"
        f"SELECT t.{q_num} AS value,\n"
        f"       round((t.{q_num}::numeric - f.q3) / NULLIF(f.iqr, 0), 3) AS iqr_score\n"
        f"FROM {q_table} t CROSS JOIN fences f\n"
        f"WHERE f.iqr IS NOT NULL AND f.iqr <> 0\n"
        f"  AND (t.{q_num} < f.lo OR t.{q_num} > f.hi)\n"
        f"ORDER BY abs((t.{q_num}::numeric - (f.q1 + f.q3) / 2) / NULLIF(f.iqr, 0)) DESC\n"
        f"LIMIT {top_n}"
    )


def _build_anomaly_grouped_sql(
    q_table: str,
    q_num: str,
    q_dim: str,
    agg: str,
    method: str,
    threshold: float,
    top_n: int,
) -> str:
    metric_expr = f"{agg}({q_num})"
    if method == "zscore":
        return (
            f"WITH agg AS (\n"
            f"  SELECT {q_dim} AS dim, {metric_expr}::numeric AS metric\n"
            f"  FROM {q_table}\n"
            f"  WHERE {q_num} IS NOT NULL\n"
            f"  GROUP BY {q_dim}\n"
            f"),\n"
            f"stats AS (\n"
            f"  SELECT avg(metric) AS mu, stddev_samp(metric) AS sigma FROM agg\n"
            f")\n"
            f"SELECT a.dim, a.metric,\n"
            f"       round((a.metric - s.mu) / NULLIF(s.sigma, 0), 3) AS zscore\n"
            f"FROM agg a CROSS JOIN stats s\n"
            f"WHERE s.sigma IS NOT NULL AND s.sigma <> 0\n"
            f"  AND abs((a.metric - s.mu) / NULLIF(s.sigma, 0)) > {threshold}\n"
            f"ORDER BY abs((a.metric - s.mu) / NULLIF(s.sigma, 0)) DESC\n"
            f"LIMIT {top_n}"
        )
    return (
        f"WITH agg AS (\n"
        f"  SELECT {q_dim} AS dim, {metric_expr}::numeric AS metric\n"
        f"  FROM {q_table}\n"
        f"  WHERE {q_num} IS NOT NULL\n"
        f"  GROUP BY {q_dim}\n"
        f"),\n"
        f"stats AS (\n"
        f"  SELECT percentile_cont(0.25) WITHIN GROUP (ORDER BY metric) AS q1,\n"
        f"         percentile_cont(0.75) WITHIN GROUP (ORDER BY metric) AS q3\n"
        f"  FROM agg\n"
        f"),\n"
        f"fences AS (\n"
        f"  SELECT q1, q3, (q3 - q1) AS iqr,\n"
        f"         q1 - 1.5 * (q3 - q1) AS lo,\n"
        f"         q3 + 1.5 * (q3 - q1) AS hi\n"
        f"  FROM stats\n"
        f")\n"
        f"SELECT a.dim, a.metric,\n"
        f"       round((a.metric - (f.q1 + f.q3) / 2) / NULLIF(f.iqr, 0), 3) AS iqr_score\n"
        f"FROM agg a CROSS JOIN fences f\n"
        f"WHERE f.iqr IS NOT NULL AND f.iqr <> 0\n"
        f"  AND (a.metric < f.lo OR a.metric > f.hi)\n"
        f"ORDER BY abs((a.metric - (f.q1 + f.q3) / 2) / NULLIF(f.iqr, 0)) DESC\n"
        f"LIMIT {top_n}"
    )


def _build_compare_periods_overall_sql(
    q_table: str, q_time: str, metric_expr: str, period: str, lag: int
) -> str:
    bucket_count = lag + 2
    return (
        f"SELECT date_trunc('{period}', {q_time}) AS bucket,\n"
        f"       {metric_expr} AS metric\n"
        f"FROM {q_table}\n"
        f"WHERE {q_time} IS NOT NULL\n"
        f"GROUP BY bucket\n"
        f"ORDER BY bucket DESC\n"
        f"LIMIT {bucket_count}"
    )


def _build_compare_periods_dim_sql(
    q_table: str,
    q_time: str,
    metric_expr: str,
    q_dim: str,
    period: str,
    lag: int,
    top_n: int,
) -> str:
    return (
        f"WITH buckets AS (\n"
        f"  SELECT DISTINCT date_trunc('{period}', {q_time}) AS bucket\n"
        f"  FROM {q_table} WHERE {q_time} IS NOT NULL\n"
        f"  ORDER BY bucket DESC\n"
        f"  LIMIT {lag + 1}\n"
        f"),\n"
        f"latest AS (\n"
        f"  SELECT (SELECT bucket FROM buckets ORDER BY bucket DESC LIMIT 1) AS cur,\n"
        f"         (SELECT bucket FROM buckets ORDER BY bucket DESC OFFSET {lag} LIMIT 1) AS prv\n"
        f"),\n"
        f"cur AS (\n"
        f"  SELECT {q_dim} AS dim, {metric_expr} AS metric\n"
        f"  FROM {q_table}, latest\n"
        f"  WHERE date_trunc('{period}', {q_time}) = latest.cur\n"
        f"  GROUP BY {q_dim}\n"
        f"),\n"
        f"prv AS (\n"
        f"  SELECT {q_dim} AS dim, {metric_expr} AS metric\n"
        f"  FROM {q_table}, latest\n"
        f"  WHERE date_trunc('{period}', {q_time}) = latest.prv\n"
        f"  GROUP BY {q_dim}\n"
        f")\n"
        f"SELECT COALESCE(cur.dim, prv.dim) AS dim,\n"
        f"       COALESCE(cur.metric, 0) AS current_metric,\n"
        f"       COALESCE(prv.metric, 0) AS prior_metric,\n"
        f"       (COALESCE(cur.metric, 0) - COALESCE(prv.metric, 0)) AS delta\n"
        f"FROM cur FULL OUTER JOIN prv ON cur.dim = prv.dim\n"
        f"ORDER BY abs(COALESCE(cur.metric, 0) - COALESCE(prv.metric, 0)) DESC\n"
        f"LIMIT {top_n}"
    )


def _build_decompose_change_sql(
    q_table: str,
    q_time: str,
    q_dim: str,
    metric_expr: str,
    period: str,
    top_n: int,
) -> str:
    return (
        f"WITH buckets AS (\n"
        f"  SELECT DISTINCT date_trunc('{period}', {q_time}) AS bucket\n"
        f"  FROM {q_table} WHERE {q_time} IS NOT NULL\n"
        f"  ORDER BY bucket DESC\n"
        f"  LIMIT 2\n"
        f"),\n"
        f"latest AS (\n"
        f"  SELECT (SELECT bucket FROM buckets ORDER BY bucket DESC LIMIT 1) AS cur,\n"
        f"         (SELECT bucket FROM buckets ORDER BY bucket ASC LIMIT 1) AS prv\n"
        f"),\n"
        f"cur AS (\n"
        f"  SELECT {q_dim} AS dim, {metric_expr} AS metric\n"
        f"  FROM {q_table}, latest\n"
        f"  WHERE date_trunc('{period}', {q_time}) = latest.cur\n"
        f"  GROUP BY {q_dim}\n"
        f"),\n"
        f"prv AS (\n"
        f"  SELECT {q_dim} AS dim, {metric_expr} AS metric\n"
        f"  FROM {q_table}, latest\n"
        f"  WHERE date_trunc('{period}', {q_time}) = latest.prv\n"
        f"  GROUP BY {q_dim}\n"
        f"),\n"
        f"joined AS (\n"
        f"  SELECT COALESCE(cur.dim, prv.dim) AS dim,\n"
        f"         COALESCE(cur.metric, 0) AS current_metric,\n"
        f"         COALESCE(prv.metric, 0) AS prior_metric,\n"
        f"         (COALESCE(cur.metric, 0) - COALESCE(prv.metric, 0)) AS delta\n"
        f"  FROM cur FULL OUTER JOIN prv ON cur.dim = prv.dim\n"
        f"),\n"
        f"totals AS (\n"
        f"  SELECT NULLIF(sum(abs(delta)), 0) AS abs_total FROM joined\n"
        f")\n"
        f"SELECT j.dim, j.current_metric, j.prior_metric, j.delta,\n"
        f"       round((abs(j.delta) / t.abs_total * 100)::numeric, 2) AS contribution_pct\n"
        f"FROM joined j CROSS JOIN totals t\n"
        f"ORDER BY abs(j.delta) DESC\n"
        f"LIMIT {top_n}"
    )


def _summarize_delta(result: QueryResult, lag: int) -> str:
    """Compute Δ between row 0 (latest) and row ``lag`` of an overall trend."""
    if not result.rows:
        return "_(no data in window)_"
    if len(result.rows) <= lag:
        return f"_(only {len(result.rows)} bucket(s) available, need at least {lag + 1} for delta)_"
    cur_row = result.rows[0]
    prv_row = result.rows[lag]
    cur = cur_row.get("metric")
    prv = prv_row.get("metric")
    cur_b = cur_row.get("bucket")
    prv_b = prv_row.get("bucket")
    if cur is None or prv is None:
        return "_(missing metric values, cannot compute delta)_"
    try:
        cur_f = float(cur)
        prv_f = float(prv)
    except (TypeError, ValueError):
        return "_(non-numeric metric, cannot compute delta)_"
    delta = cur_f - prv_f
    pct = (delta / prv_f * 100) if prv_f != 0 else None
    pct_txt = f"{pct:+.2f}%" if pct is not None else "n/a (prior=0)"
    return (
        f"**Δ vs lag={lag}**: `{prv_b}` → `{cur_b}` "
        f"= {_fmt_num(prv_f)} → {_fmt_num(cur_f)} "
        f"(Δ {_fmt_num(delta)}, {pct_txt})"
    )
