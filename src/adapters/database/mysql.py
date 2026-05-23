from __future__ import annotations

import logging
from typing import Any, Sequence

import pymysql
from pymysql.cursors import DictCursor

from src.adapters.database.base import ConnectionSpec, DatabaseClient, DatabaseConnectionError
from src.domains.database import ColumnInfo, ForeignKeyInfo, QueryResult, SchemaInfo, TableInfo

logger = logging.getLogger(__name__)


class MySQLClient(DatabaseClient):
    def __init__(
        self,
        *,
        host: str,
        port: int,
        user: str,
        password: str,
        database: str,
        connect_timeout: int = 5,
    ) -> None:
        self._kwargs = {
            "host": host,
            "port": port,
            "user": user,
            "password": password,
            "database": database,
            "connect_timeout": connect_timeout,
            "cursorclass": DictCursor,
            "charset": "utf8mb4",
            "autocommit": False,
        }
        self._host = host
        self._port = port
        self._database = database
        self._user = user

    @classmethod
    def from_spec(cls, spec: ConnectionSpec) -> "MySQLClient":
        extras = spec.extras or {}
        return cls(
            host=spec.host or "localhost",
            port=spec.port or 3306,
            user=spec.username or "",
            password=spec.password or "",
            database=spec.database or "",
            connect_timeout=int(extras.get("connect_timeout", 5)),
        )

    def _connect(self):
        try:
            return pymysql.connect(**self._kwargs)
        except Exception as exc:
            raise self._wrap_connection_error(exc) from exc

    def check_connection(self) -> None:
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT 1")

    def execute_sql(
        self,
        query: str,
        params: Sequence[Any] | None = None,
        *,
        limit: int = 100,
    ) -> QueryResult:
        logger.debug("mysql execute_sql: %s", query)
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute("START TRANSACTION READ ONLY")
                cur.execute(query, params)
                if cur.description is None:
                    conn.rollback()
                    return QueryResult(columns=[], rows=[], row_count=0, truncated=False)
                columns = [d[0] for d in cur.description]
                rows: list[dict[str, Any]] = []
                truncated = False
                for i, row in enumerate(cur):
                    if i >= limit:
                        truncated = True
                        break
                    rows.append(dict(row))
                conn.rollback()
        return QueryResult(columns=columns, rows=rows, row_count=len(rows), truncated=truncated)

    def introspect(self, schema: str = "public") -> SchemaInfo:
        db_name = self._database if schema == "public" else schema
        tables = self._fetch_tables(db_name)
        columns = self._fetch_columns(db_name)
        fks = self._fetch_foreign_keys(db_name)
        return SchemaInfo(
            schema=db_name,
            tables=[
                TableInfo(
                    name=t["table_name"],
                    schema=db_name,
                    columns=columns.get(t["table_name"], []),
                    foreign_keys=fks.get(t["table_name"], []),
                    row_count=t["row_count"],
                )
                for t in tables
            ],
        )

    def close(self) -> None:
        return None

    def _fetch_tables(self, db_name: str) -> list[dict[str, Any]]:
        result = self.execute_sql(
            """
            SELECT TABLE_NAME AS table_name, TABLE_ROWS AS row_count
            FROM information_schema.TABLES
            WHERE TABLE_SCHEMA = %s AND TABLE_TYPE = 'BASE TABLE'
            ORDER BY TABLE_NAME
            """,
            (db_name,),
            limit=10_000,
        )
        return result.rows

    def _fetch_columns(self, db_name: str) -> dict[str, list[ColumnInfo]]:
        result = self.execute_sql(
            """
            SELECT
                c.TABLE_NAME AS table_name,
                c.COLUMN_NAME AS column_name,
                c.COLUMN_TYPE AS column_type,
                c.IS_NULLABLE AS is_nullable,
                c.COLUMN_DEFAULT AS column_default,
                c.COLUMN_KEY AS column_key
            FROM information_schema.COLUMNS c
            WHERE c.TABLE_SCHEMA = %s
            ORDER BY c.TABLE_NAME, c.ORDINAL_POSITION
            """,
            (db_name,),
            limit=100_000,
        )
        by_table: dict[str, list[ColumnInfo]] = {}
        for row in result.rows:
            by_table.setdefault(row["table_name"], []).append(
                ColumnInfo(
                    name=row["column_name"],
                    data_type=row["column_type"],
                    is_nullable=row["is_nullable"] == "YES",
                    is_primary_key=row["column_key"] == "PRI",
                    default=row["column_default"],
                )
            )
        return by_table

    def _fetch_foreign_keys(self, db_name: str) -> dict[str, list[ForeignKeyInfo]]:
        result = self.execute_sql(
            """
            SELECT
                TABLE_NAME AS table_name,
                COLUMN_NAME AS column_name,
                REFERENCED_TABLE_NAME AS ref_table,
                REFERENCED_COLUMN_NAME AS ref_column
            FROM information_schema.KEY_COLUMN_USAGE
            WHERE TABLE_SCHEMA = %s
              AND REFERENCED_TABLE_NAME IS NOT NULL
            ORDER BY TABLE_NAME, COLUMN_NAME
            """,
            (db_name,),
            limit=10_000,
        )
        by_table: dict[str, list[ForeignKeyInfo]] = {}
        for row in result.rows:
            by_table.setdefault(row["table_name"], []).append(
                ForeignKeyInfo(
                    column=row["column_name"],
                    ref_table=row["ref_table"],
                    ref_column=row["ref_column"],
                )
            )
        return by_table

    def _wrap_connection_error(self, exc: Exception) -> DatabaseConnectionError:
        return DatabaseConnectionError(
            "Cannot connect to MySQL "
            f"at {self._host}:{self._port}/{self._database} as '{self._user}'. "
            f"Original error: {type(exc).__name__}: {exc}"
        )
