from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Any, Sequence

from src.adapters.database.base import ConnectionSpec, DatabaseClient, DatabaseConnectionError
from src.domains.database import ColumnInfo, ForeignKeyInfo, QueryResult, SchemaInfo, TableInfo


class SqliteClient(DatabaseClient):
    def __init__(self, *, database: str) -> None:
        if not database:
            raise DatabaseConnectionError("SQLite database path is required")
        self._path = _resolve_sqlite_path(database)

    @classmethod
    def from_spec(cls, spec: ConnectionSpec) -> "SqliteClient":
        return cls(database=spec.database or "")

    def check_connection(self) -> None:
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            with sqlite3.connect(str(self._path)) as conn:
                result = conn.execute("PRAGMA quick_check").fetchone()
                if not result or str(result[0]).lower() != "ok":
                    raise DatabaseConnectionError(f"SQLite quick_check failed: {result}")
        except DatabaseConnectionError:
            raise
        except Exception as exc:
            raise self._wrap_connection_error(exc) from exc

    def execute_sql(
        self,
        query: str,
        params: Sequence[Any] | None = None,
        *,
        limit: int = 100,
    ) -> QueryResult:
        try:
            with self._readonly_connection() as conn:
                cur = conn.execute(query, params or ())
                if cur.description is None:
                    return QueryResult(columns=[], rows=[], row_count=0, truncated=False)
                columns = [d[0] for d in cur.description]
                rows: list[dict[str, Any]] = []
                truncated = False
                for i, row in enumerate(cur):
                    if i >= limit:
                        truncated = True
                        break
                    rows.append({col: row[col] for col in columns})
        except Exception as exc:
            raise self._wrap_connection_error(exc) from exc
        return QueryResult(columns=columns, rows=rows, row_count=len(rows), truncated=truncated)

    def introspect(self, schema: str = "main") -> SchemaInfo:
        del schema
        try:
            with self._readonly_connection() as conn:
                table_names = [
                    row["name"]
                    for row in conn.execute(
                        """
                        SELECT name
                        FROM sqlite_master
                        WHERE type = 'table' AND name NOT LIKE 'sqlite_%'
                        ORDER BY name
                        """
                    )
                ]
                tables = [
                    TableInfo(
                        name=name,
                        schema="main",
                        columns=self._columns(conn, name),
                        foreign_keys=self._foreign_keys(conn, name),
                        row_count=self._row_count(conn, name),
                    )
                    for name in table_names
                ]
        except Exception as exc:
            raise self._wrap_connection_error(exc) from exc
        return SchemaInfo(schema="main", tables=tables)

    def close(self) -> None:
        return None

    def _readonly_connection(self) -> sqlite3.Connection:
        if not self._path.exists():
            raise DatabaseConnectionError(f"SQLite database file does not exist: {self._path}")
        uri = f"{self._path.as_uri()}?mode=ro"
        conn = sqlite3.connect(uri, uri=True)
        conn.row_factory = sqlite3.Row
        return conn

    def _columns(self, conn: sqlite3.Connection, table: str) -> list[ColumnInfo]:
        return [
            ColumnInfo(
                name=row["name"],
                data_type=row["type"] or "unknown",
                is_nullable=not bool(row["notnull"]),
                is_primary_key=bool(row["pk"]),
                default=row["dflt_value"],
            )
            for row in conn.execute(f"PRAGMA table_info({_quote_identifier(table)})")
        ]

    def _foreign_keys(self, conn: sqlite3.Connection, table: str) -> list[ForeignKeyInfo]:
        return [
            ForeignKeyInfo(
                column=row["from"],
                ref_table=row["table"],
                ref_column=row["to"],
            )
            for row in conn.execute(f"PRAGMA foreign_key_list({_quote_identifier(table)})")
        ]

    def _row_count(self, conn: sqlite3.Connection, table: str) -> int | None:
        try:
            row = conn.execute(f"SELECT COUNT(*) AS n FROM {_quote_identifier(table)}").fetchone()
            return int(row["n"]) if row else None
        except Exception:
            return None

    def _wrap_connection_error(self, exc: Exception) -> DatabaseConnectionError:
        return DatabaseConnectionError(
            f"Cannot use SQLite database at {self._path}. "
            f"Original error: {type(exc).__name__}: {exc}"
        )


def _resolve_sqlite_path(value: str) -> Path:
    path = Path(value).expanduser()
    if not path.is_absolute() and ".." in path.parts:
        raise DatabaseConnectionError("SQLite relative paths cannot contain '..'")
    return path.resolve()


def _quote_identifier(value: str) -> str:
    return '"' + value.replace('"', '""') + '"'
