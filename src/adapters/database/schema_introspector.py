"""
Schema introspection — read table/column/foreign-key metadata from the
``information_schema`` and ``pg_catalog`` views.
"""
import logging

from src.adapters.database.base import DatabaseClient
from src.adapters.database.postgres import get_client
from src.domains.database import (
    ColumnInfo,
    ForeignKeyInfo,
    SchemaInfo,
    TableInfo,
)

logger = logging.getLogger(__name__)


_COLUMNS_QUERY = """
SELECT
    c.table_name,
    c.column_name,
    c.data_type,
    c.udt_name,
    c.is_nullable,
    c.column_default,
    EXISTS (
        SELECT 1
        FROM information_schema.key_column_usage kcu
        JOIN information_schema.table_constraints tc
            ON tc.constraint_name = kcu.constraint_name
            AND tc.table_schema = kcu.table_schema
        WHERE kcu.table_schema = c.table_schema
          AND kcu.table_name = c.table_name
          AND kcu.column_name = c.column_name
          AND tc.constraint_type = 'PRIMARY KEY'
    ) AS is_primary_key
FROM information_schema.columns c
WHERE c.table_schema = %s
ORDER BY c.table_name, c.ordinal_position;
"""

_FKS_QUERY = """
SELECT
    tc.table_name,
    kcu.column_name,
    ccu.table_name AS ref_table,
    ccu.column_name AS ref_column
FROM information_schema.table_constraints tc
JOIN information_schema.key_column_usage kcu
    ON tc.constraint_name = kcu.constraint_name
    AND tc.table_schema = kcu.table_schema
JOIN information_schema.constraint_column_usage ccu
    ON ccu.constraint_name = tc.constraint_name
    AND ccu.table_schema = tc.table_schema
WHERE tc.constraint_type = 'FOREIGN KEY'
  AND tc.table_schema = %s
ORDER BY tc.table_name, kcu.column_name;
"""

_TABLES_QUERY = """
SELECT table_name
FROM information_schema.tables
WHERE table_schema = %s
  AND table_type = 'BASE TABLE'
ORDER BY table_name;
"""

_ROWCOUNT_QUERY = """
SELECT relname AS table_name, reltuples::bigint AS row_count
FROM pg_class c
JOIN pg_namespace n ON n.oid = c.relnamespace
WHERE n.nspname = %s
  AND c.relkind = 'r';
"""


class SchemaIntrospector:
    """Pull schema metadata from a live PostgreSQL database."""

    def __init__(self, client: DatabaseClient | None = None) -> None:
        self._client = client or get_client()

    def introspect(self, schema: str = "public") -> SchemaInfo:
        """Return a full ``SchemaInfo`` snapshot for ``schema``."""
        tables = self._fetch_tables(schema)
        if not tables:
            return SchemaInfo(schema=schema, tables=[])

        columns_by_table = self._fetch_columns(schema)
        fks_by_table = self._fetch_foreign_keys(schema)
        rowcounts = self._fetch_row_counts(schema)

        table_infos: list[TableInfo] = []
        for name in tables:
            table_infos.append(
                TableInfo(
                    name=name,
                    schema=schema,
                    columns=columns_by_table.get(name, []),
                    foreign_keys=fks_by_table.get(name, []),
                    row_count=rowcounts.get(name),
                )
            )
        return SchemaInfo(schema=schema, tables=table_infos)

    # ------------------------------------------------------------------
    # Individual fetches
    # ------------------------------------------------------------------

    def _fetch_tables(self, schema: str) -> list[str]:
        result = self._client.execute_sql(_TABLES_QUERY, (schema,), limit=10_000)
        return [r["table_name"] for r in result.rows]

    def _fetch_columns(self, schema: str) -> dict[str, list[ColumnInfo]]:
        result = self._client.execute_sql(_COLUMNS_QUERY, (schema,), limit=100_000)
        by_table: dict[str, list[ColumnInfo]] = {}
        for r in result.rows:
            col = ColumnInfo(
                name=r["column_name"],
                data_type=_pretty_type(r["data_type"], r["udt_name"]),
                is_nullable=(r["is_nullable"] == "YES"),
                is_primary_key=bool(r["is_primary_key"]),
                default=r["column_default"],
            )
            by_table.setdefault(r["table_name"], []).append(col)
        return by_table

    def _fetch_foreign_keys(self, schema: str) -> dict[str, list[ForeignKeyInfo]]:
        result = self._client.execute_sql(_FKS_QUERY, (schema,), limit=10_000)
        by_table: dict[str, list[ForeignKeyInfo]] = {}
        for r in result.rows:
            fk = ForeignKeyInfo(
                column=r["column_name"],
                ref_table=r["ref_table"],
                ref_column=r["ref_column"],
            )
            by_table.setdefault(r["table_name"], []).append(fk)
        return by_table

    def _fetch_row_counts(self, schema: str) -> dict[str, int]:
        try:
            result = self._client.execute_sql(_ROWCOUNT_QUERY, (schema,), limit=10_000)
        except Exception as exc:
            logger.warning("Failed to fetch row counts: %s", exc)
            return {}
        counts: dict[str, int] = {}
        for r in result.rows:
            rc = int(r["row_count"])
            if rc >= 0:
                counts[r["table_name"]] = rc
        return counts


def _pretty_type(data_type: str, udt_name: str) -> str:
    """Collapse Postgres type names into something short and readable."""
    if data_type == "USER-DEFINED":
        return udt_name
    if data_type == "ARRAY":
        return f"{udt_name.lstrip('_')}[]"
    return data_type
