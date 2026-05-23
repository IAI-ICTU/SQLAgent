from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

from src.adapters.database.base import DatabaseClient
from src.domains.database import SchemaInfo


DB_FRESHNESS_METADATA_KEY = "db_freshness"


@dataclass(frozen=True)
class DatabaseFreshnessSignal:
    status: str
    schema_name: str
    current: dict[str, Any] | None
    previous: dict[str, Any] | None = None
    reason: str = ""
    error: str | None = None

    @property
    def requires_fresh_tool(self) -> bool:
        return self.status in {"baseline", "changed", "unknown"}

    def to_prompt_block(self) -> str:
        lines = [
            "[Database freshness signal]",
            f"status: {self.status}",
            f"schema: {self.schema_name}",
            f"reason: {self.reason or 'no reason provided'}",
        ]
        if self.current:
            lines.extend(
                [
                    f"current_fingerprint: {self.current.get('fingerprint')}",
                    f"current_table_count: {self.current.get('table_count')}",
                    f"current_total_row_estimate: {self.current.get('total_row_estimate')}",
                ]
            )
        if self.previous:
            lines.extend(
                [
                    f"previous_fingerprint: {self.previous.get('fingerprint')}",
                    f"previous_table_count: {self.previous.get('table_count')}",
                    f"previous_total_row_estimate: {self.previous.get('total_row_estimate')}",
                ]
            )
        if self.error:
            lines.append(f"error: {self.error}")
        lines.append("")
        lines.append("Policy:")
        lines.append(
            "- If status is changed, baseline, or unknown, previous database answers/results in chat or memory may be stale."
        )
        lines.append(
            "- In that case, call the required database tool(s) before making any schema, data, analysis, or suggestion claim."
        )
        lines.append(
            "- If status is unchanged, you may reuse recent context for direct follow-ups, but call tools for new metrics, tables, filters, or validation."
        )
        return "\n".join(lines)

    def to_event(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "schema": self.schema_name,
            "reason": self.reason,
            "current": _event_snapshot(self.current),
            "previous": _event_snapshot(self.previous),
            "requires_fresh_tool": self.requires_fresh_tool,
            "error": self.error,
        }


def build_database_freshness_signal(
    client: DatabaseClient,
    *,
    previous: dict[str, Any] | None,
    schema_name: str = "public",
) -> DatabaseFreshnessSignal:
    try:
        info = client.introspect(schema_name)
        current = build_database_snapshot(client, info)
    except Exception as exc:
        return DatabaseFreshnessSignal(
            status="unknown",
            schema_name=schema_name,
            current=None,
            previous=previous,
            reason="could not compute database fingerprint",
            error=f"{type(exc).__name__}: {exc}",
        )

    if not previous:
        return DatabaseFreshnessSignal(
            status="baseline",
            schema_name=schema_name,
            current=current,
            previous=None,
            reason="no previous database fingerprint was stored for this thread",
        )

    if previous.get("fingerprint") == current.get("fingerprint"):
        return DatabaseFreshnessSignal(
            status="unchanged",
            schema_name=schema_name,
            current=current,
            previous=previous,
            reason="database fingerprint matches the previous turn",
        )

    parts = []
    if previous.get("schema_hash") != current.get("schema_hash"):
        parts.append("schema")
    if previous.get("data_hash") != current.get("data_hash"):
        parts.append("table statistics/data")
    if not parts:
        parts.append("fingerprint")
    return DatabaseFreshnessSignal(
        status="changed",
        schema_name=schema_name,
        current=current,
        previous=previous,
        reason="changed parts: " + ", ".join(parts),
    )


def build_database_snapshot(client: DatabaseClient, info: SchemaInfo) -> dict[str, Any]:
    schema_payload = _schema_payload(info)
    table_stats = _table_stats_payload(client, info.schema)
    if not table_stats:
        table_stats = [
            {
                "table": table.name,
                "row_count": table.row_count,
            }
            for table in sorted(info.tables, key=lambda item: item.name)
        ]

    schema_hash = _hash_json(schema_payload)
    data_hash = _hash_json(table_stats)
    fingerprint = _hash_json({"schema": schema_hash, "data": data_hash})
    total_row_estimate = sum(
        int(stat.get("row_count") or stat.get("n_live_tup") or 0)
        for stat in table_stats
        if _is_int_like(stat.get("row_count") or stat.get("n_live_tup") or 0)
    )

    return {
        "schema": info.schema,
        "fingerprint": fingerprint,
        "schema_hash": schema_hash,
        "data_hash": data_hash,
        "table_count": len(schema_payload["tables"]),
        "table_names": [table["name"] for table in schema_payload["tables"]],
        "total_row_estimate": total_row_estimate,
        "captured_at": datetime.now(timezone.utc).isoformat(),
    }


def _schema_payload(info: SchemaInfo) -> dict[str, Any]:
    tables = []
    for table in sorted(info.tables, key=lambda item: item.name):
        tables.append(
            {
                "name": table.name,
                "schema": table.schema,
                "columns": [
                    {
                        "name": column.name,
                        "data_type": column.data_type,
                        "is_nullable": column.is_nullable,
                        "is_primary_key": column.is_primary_key,
                        "default": column.default,
                    }
                    for column in table.columns
                ],
                "foreign_keys": [
                    {
                        "column": fk.column,
                        "ref_table": fk.ref_table,
                        "ref_column": fk.ref_column,
                    }
                    for fk in sorted(table.foreign_keys, key=lambda item: (item.column, item.ref_table, item.ref_column))
                ],
            }
        )
    return {"schema": info.schema, "tables": tables}


def _table_stats_payload(client: DatabaseClient, schema_name: str) -> list[dict[str, Any]]:
    query = """
        SELECT
            relname AS table_name,
            n_live_tup,
            n_dead_tup,
            n_tup_ins,
            n_tup_upd,
            n_tup_del,
            n_mod_since_analyze,
            COALESCE(EXTRACT(EPOCH FROM last_vacuum), 0)::bigint AS last_vacuum_epoch,
            COALESCE(EXTRACT(EPOCH FROM last_autovacuum), 0)::bigint AS last_autovacuum_epoch,
            COALESCE(EXTRACT(EPOCH FROM last_analyze), 0)::bigint AS last_analyze_epoch,
            COALESCE(EXTRACT(EPOCH FROM last_autoanalyze), 0)::bigint AS last_autoanalyze_epoch
        FROM pg_stat_user_tables
        WHERE schemaname = %s
        ORDER BY relname
    """
    try:
        result = client.execute_sql(query, (schema_name,), limit=10_000)
    except Exception:
        return []

    stats = []
    for row in result.rows:
        stats.append(
            {
                "table": row.get("table_name"),
                "n_live_tup": _safe_int(row.get("n_live_tup")),
                "n_dead_tup": _safe_int(row.get("n_dead_tup")),
                "n_tup_ins": _safe_int(row.get("n_tup_ins")),
                "n_tup_upd": _safe_int(row.get("n_tup_upd")),
                "n_tup_del": _safe_int(row.get("n_tup_del")),
                "n_mod_since_analyze": _safe_int(row.get("n_mod_since_analyze")),
                "last_vacuum_epoch": _safe_int(row.get("last_vacuum_epoch")),
                "last_autovacuum_epoch": _safe_int(row.get("last_autovacuum_epoch")),
                "last_analyze_epoch": _safe_int(row.get("last_analyze_epoch")),
                "last_autoanalyze_epoch": _safe_int(row.get("last_autoanalyze_epoch")),
            }
        )
    return stats


def _hash_json(value: Any) -> str:
    payload = json.dumps(value, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:24]


def _safe_int(value: Any) -> int:
    try:
        return int(value or 0)
    except Exception:
        return 0


def _is_int_like(value: Any) -> bool:
    try:
        int(value)
        return True
    except Exception:
        return False


def _event_snapshot(snapshot: dict[str, Any] | None) -> dict[str, Any] | None:
    if not snapshot:
        return None
    return {
        "fingerprint": snapshot.get("fingerprint"),
        "schema_hash": snapshot.get("schema_hash"),
        "data_hash": snapshot.get("data_hash"),
        "table_count": snapshot.get("table_count"),
        "total_row_estimate": snapshot.get("total_row_estimate"),
        "captured_at": snapshot.get("captured_at"),
    }
