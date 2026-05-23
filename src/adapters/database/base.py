from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any, Sequence

from src.domains.database import QueryResult, SchemaInfo


class DatabaseConnectionError(RuntimeError):
    """Raised when the application cannot acquire a database connection."""


@dataclass(frozen=True)
class ConnectionSpec:
    """Connection settings for one user-owned database."""

    db_type: str
    host: str | None
    port: int | None
    username: str | None
    password: str | None
    database: str | None
    ssl_mode: str | None = None
    extras: dict | None = None


class DatabaseClient(ABC):
    @abstractmethod
    def check_connection(self) -> None:
        ...

    @abstractmethod
    def execute_sql(
        self,
        query: str,
        params: Sequence[Any] | None = None,
        *,
        limit: int = 100,
    ) -> QueryResult:
        ...

    @abstractmethod
    def introspect(self, schema: str = "public") -> SchemaInfo:
        ...

    @abstractmethod
    def close(self) -> None:
        ...


def build_client(spec: ConnectionSpec) -> DatabaseClient:
    from src.adapters.database.mysql import MySQLClient
    from src.adapters.database.postgres import PostgresClient
    from src.adapters.database.sqlite import SqliteClient

    if spec.db_type == "postgresql":
        return PostgresClient.from_spec(spec)
    if spec.db_type == "mysql":
        return MySQLClient.from_spec(spec)
    if spec.db_type == "sqlite":
        return SqliteClient.from_spec(spec)
    raise ValueError(f"unsupported db_type: {spec.db_type}")
