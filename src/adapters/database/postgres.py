"""
PostgreSQL adapter — thin wrapper around psycopg3 with a connection pool.

Exposes two primitives used by agent tools:

- ``execute_sql(query, params=None, limit=...)``: run a SELECT, return rows as
  dicts. Enforces a read-only transaction and a row cap by default so an agent
  cannot accidentally mutate data or pull a multi-million-row result set.
- ``execute_sql_unsafe(...)``: escape hatch for trusted callers (seed scripts,
  migrations). Not exposed to agents.
"""

import logging
from contextlib import contextmanager
from typing import Any, Iterator, Sequence

import psycopg
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

from src.adapters.database.base import ConnectionSpec, DatabaseClient, DatabaseConnectionError
from src.core.configs import config
from src.domains.database import QueryResult

logger = logging.getLogger(__name__)


DEFAULT_ROW_LIMIT = 100


class PostgresClient(DatabaseClient):
    """
    Pooled PostgreSQL client.

    The pool is lazily opened on first use and reused across calls.
    Callers should treat this as a singleton — use the module-level
    ``get_client()`` factory rather than instantiating directly.
    """

    def __init__(
        self,
        *,
        host: str = config.POSTGRES_HOST,
        port: int = config.POSTGRES_PORT,
        user: str = config.POSTGRES_USER,
        password: str = config.POSTGRES_PASSWORD,
        dbname: str = config.POSTGRES_DB,
        min_size: int = 1,
        max_size: int = 5,
        connect_timeout: int = config.POSTGRES_CONNECT_TIMEOUT,
        pool_timeout: int = config.POSTGRES_POOL_TIMEOUT,
        search_path: str | None = None,
    ) -> None:
        conninfo = (
            f"host={host} port={port} user={user} "
            f"password={password} dbname={dbname} connect_timeout={connect_timeout}"
        )
        self._conninfo = conninfo
        pool_kwargs: dict[str, Any] = {"row_factory": dict_row}
        if search_path:
            # Applied to every new connection in the pool — cheaper and safer
            # than prepending SET LOCAL to every query. Used by the BIRD
            # benchmark adapter where each BIRD DB is a Postgres schema.
            pool_kwargs["options"] = f"-c search_path={search_path}"
        self._pool = ConnectionPool(
            conninfo=conninfo,
            min_size=min_size,
            max_size=max_size,
            open=False,
            timeout=pool_timeout,
            reconnect_timeout=pool_timeout,
            kwargs=pool_kwargs,
        )
        self._dbname = dbname
        self._host = host
        self._port = port
        self._user = user
        self._connect_timeout = connect_timeout
        self._pool_timeout = pool_timeout
        self._search_path = search_path

    @classmethod
    def from_spec(cls, spec: ConnectionSpec) -> "PostgresClient":
        return cls(
            host=spec.host or "localhost",
            port=spec.port or 5432,
            user=spec.username or "",
            password=spec.password or "",
            dbname=spec.database or "",
            connect_timeout=int((spec.extras or {}).get("connect_timeout", config.POSTGRES_CONNECT_TIMEOUT)),
            pool_timeout=int((spec.extras or {}).get("pool_timeout", config.POSTGRES_POOL_TIMEOUT)),
        )

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------

    def open(self) -> None:
        self._pool.open()

    def close(self) -> None:
        self._pool.close()

    def check_connection(self) -> None:
        """
        Force a short-lived connection attempt so callers can fail fast with a
        human-readable error before invoking the agent loop.
        """
        try:
            with psycopg.connect(self._conninfo, row_factory=dict_row) as conn:
                with conn.cursor() as cur:
                    cur.execute("SELECT 1")
        except Exception as exc:
            raise self._wrap_connection_error(exc) from exc

    @contextmanager
    def connection(self, *, read_only: bool = True) -> Iterator[psycopg.Connection]:
        """Yield a pooled connection, optionally in a read-only transaction."""
        self.open()
        pool_ctx = self._pool.connection()
        try:
            conn = pool_ctx.__enter__()
        except Exception as exc:
            raise self._wrap_connection_error(exc) from exc
        try:
            conn.read_only = read_only
            yield conn
        finally:
            pool_ctx.__exit__(None, None, None)

    def _wrap_connection_error(self, exc: Exception) -> DatabaseConnectionError:
        return DatabaseConnectionError(
            "Cannot connect to PostgreSQL "
            f"at {self._host}:{self._port}/{self._dbname} as '{self._user}'. "
            f"connect_timeout={self._connect_timeout}s, pool_timeout={self._pool_timeout}s. "
            "Start PostgreSQL/Docker or verify the POSTGRES_* values in .env. "
            f"Original error: {type(exc).__name__}: {exc}"
        )

    # ------------------------------------------------------------------
    # Query execution
    # ------------------------------------------------------------------

    def execute_sql(
        self,
        query: str,
        params: Sequence[Any] | None = None,
        *,
        limit: int = DEFAULT_ROW_LIMIT,
    ) -> QueryResult:
        """
        Execute a read-only SELECT and return the rows.

        The query runs inside a READ ONLY transaction — any attempt to
        ``INSERT``/``UPDATE``/``DELETE``/``DROP`` will raise at the database
        level. A hard row cap (``limit``) is enforced in Python as a second
        line of defense against runaway result sets.
        """
        logger.debug("execute_sql: %s", query)
        with self.connection(read_only=True) as conn:
            with conn.cursor() as cur:
                cur.execute(query, params)
                if cur.description is None:
                    return QueryResult(columns=[], rows=[], row_count=0, truncated=False)
                columns = [d.name for d in cur.description]
                rows: list[dict[str, Any]] = []
                truncated = False
                for i, row in enumerate(cur):
                    if i >= limit:
                        truncated = True
                        break
                    rows.append(dict(row))
        return QueryResult(
            columns=columns,
            rows=rows,
            row_count=len(rows),
            truncated=truncated,
        )

    def execute_sql_unsafe(
        self,
        query: str,
        params: Sequence[Any] | None = None,
    ) -> None:
        """
        Execute an arbitrary statement (DDL, DML) without a row cap.

        Reserved for seed scripts, migrations, and tests. **Never** expose
        this to an agent tool.
        """
        with self.connection(read_only=False) as conn:
            with conn.cursor() as cur:
                cur.execute(query, params)

    def introspect(self, schema: str = "public"):
        from src.adapters.database.schema_introspector import SchemaIntrospector

        return SchemaIntrospector(self).introspect(schema)


# ---------------------------------------------------------------------------
# Module-level singleton
# ---------------------------------------------------------------------------

_client: PostgresClient | None = None
_meta_client: PostgresClient | None = None


def get_client() -> PostgresClient:
    """Return a process-wide PostgresClient singleton.

    Connected to ``POSTGRES_DB`` — i.e. the user's analytical database. Use
    this for the seed/CLI scripts and health checks; agent endpoints should
    use ``active_db_client`` (per-user connection) instead.
    """
    global _client
    if _client is None:
        _client = PostgresClient()
    return _client


def get_meta_client() -> PostgresClient:
    """Return a process-wide PostgresClient singleton for the **metadata DB**.

    Used by app-runtime subsystems (memory, guardrail audit) so their tables
    do NOT pollute the user's analytical database. Targets
    ``config.META_DB_NAME`` (default ``sql_agents_meta``) on the same host as
    ``POSTGRES_HOST``.
    """
    global _meta_client
    if _meta_client is None:
        _meta_client = PostgresClient(dbname=config.META_DB_NAME)
    return _meta_client
