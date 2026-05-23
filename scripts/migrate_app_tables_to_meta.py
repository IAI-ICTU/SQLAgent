"""
Legacy one-shot script: move app-runtime tables (memory + guardrail audit) from the
user's analytical database (POSTGRES_DB) to the metadata database
(META_DB_NAME).

Storage v2 creates a clean Alembic-managed app schema and does not backfill
legacy rows. Keep this script only for manual recovery from pre-storage-v2
deployments.

Usage::

    # Dry-run: report row counts only (default).
    uv run -m scripts.migrate_app_tables_to_meta

    # Actually copy rows from source -> destination (idempotent via
    # ON CONFLICT(id) DO NOTHING).
    uv run -m scripts.migrate_app_tables_to_meta --apply

    # After confirming counts match, drop the original tables from the user
    # database. This is destructive — you must pass --apply too.
    uv run -m scripts.migrate_app_tables_to_meta --apply --drop-source

The original destination tables were created by runtime ``ensure_schema()``
hooks. Those hooks are now no-ops because schema changes must go through
Alembic.
"""
from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

import psycopg
from psycopg.types.json import Json, Jsonb

from src.core.configs import config

logger = logging.getLogger("migrate-app-tables")


# Order matters: parents before children so FK references stay valid in the
# destination database.
TABLES_IN_ORDER: list[str] = [
    "conversation_threads",
    "conversation_turns",
    "memory_items",
    "agent_episodes",
    "guardrail_events",
]

MIGRATION_FILES: list[Path] = [
    Path(__file__).resolve().parent / "migrations" / "001_memory.sql",
    Path(__file__).resolve().parent / "migrations" / "002_guardrails.sql",
    Path(__file__).resolve().parent / "migrations" / "003_conversation_threads_index.sql",
]


def _conninfo(dbname: str) -> str:
    return (
        f"host={config.POSTGRES_HOST} port={config.POSTGRES_PORT} "
        f"user={config.POSTGRES_USER} password={config.POSTGRES_PASSWORD} "
        f"dbname={dbname} connect_timeout={config.POSTGRES_CONNECT_TIMEOUT}"
    )


def ensure_destination_schema(dest_conn: psycopg.Connection) -> None:
    """Apply the raw SQL migrations to the destination DB."""
    for migration in MIGRATION_FILES:
        if not migration.exists():
            logger.warning("migration file missing: %s", migration)
            continue
        sql = migration.read_text(encoding="utf-8")
        with dest_conn.cursor() as cur:
            cur.execute(sql)
    dest_conn.commit()


def table_exists(conn: psycopg.Connection, name: str) -> bool:
    with conn.cursor() as cur:
        cur.execute(
            "SELECT 1 FROM information_schema.tables "
            "WHERE table_schema = 'public' AND table_name = %s",
            (name,),
        )
        return cur.fetchone() is not None


def row_count(conn: psycopg.Connection, name: str) -> int:
    if not table_exists(conn, name):
        return 0
    with conn.cursor() as cur:
        cur.execute(f"SELECT count(*) FROM {name}")
        result = cur.fetchone()
        return int(result[0]) if result else 0


def fetch_columns(conn: psycopg.Connection, name: str) -> list[str]:
    with conn.cursor() as cur:
        cur.execute(
            "SELECT column_name FROM information_schema.columns "
            "WHERE table_schema = 'public' AND table_name = %s "
            "ORDER BY ordinal_position",
            (name,),
        )
        return [row[0] for row in cur.fetchall()]


def fetch_json_column_types(conn: psycopg.Connection, name: str) -> dict[str, str]:
    with conn.cursor() as cur:
        cur.execute(
            "SELECT column_name, data_type FROM information_schema.columns "
            "WHERE table_schema = 'public' AND table_name = %s "
            "AND data_type IN ('json', 'jsonb')",
            (name,),
        )
        return {row[0]: row[1] for row in cur.fetchall()}


def adapt_json_values(
    row: tuple,
    columns: list[str],
    json_column_types: dict[str, str],
) -> tuple:
    if not json_column_types:
        return row
    adapted = list(row)
    for index, column in enumerate(columns):
        json_type = json_column_types.get(column)
        value = adapted[index]
        if json_type is None or value is None:
            continue
        adapted[index] = Jsonb(value) if json_type == "jsonb" else Json(value)
    return tuple(adapted)


def copy_table(
    src: psycopg.Connection,
    dest: psycopg.Connection,
    name: str,
    *,
    batch: int = 500,
) -> tuple[int, int]:
    """Copy all rows from ``src.public.{name}`` to ``dest.public.{name}``.

    Returns ``(read, written)``. ``written`` may be lower than ``read`` if
    some rows already exist in destination (ON CONFLICT(id) DO NOTHING).
    """
    if not table_exists(src, name):
        logger.info("source table %s does not exist; skipping", name)
        return (0, 0)
    if not table_exists(dest, name):
        raise RuntimeError(
            f"destination table {name} missing; run ensure_destination_schema first"
        )

    columns = fetch_columns(src, name)
    if not columns:
        logger.info("source table %s has no columns; skipping", name)
        return (0, 0)
    cols_sql = ", ".join(columns)
    placeholders = ", ".join(["%s"] * len(columns))
    json_column_types = fetch_json_column_types(src, name)
    insert_sql = (
        f"INSERT INTO {name} ({cols_sql}) VALUES ({placeholders}) "
        f"ON CONFLICT (id) DO NOTHING"
    )

    read = 0
    written = 0
    with src.cursor(name=f"cur_{name}") as src_cur:
        src_cur.itersize = batch
        src_cur.execute(f"SELECT {cols_sql} FROM {name}")
        with dest.cursor() as dest_cur:
            buffer: list[tuple] = []
            for row in src_cur:
                buffer.append(adapt_json_values(tuple(row), columns, json_column_types))
                read += 1
                if len(buffer) >= batch:
                    dest_cur.executemany(insert_sql, buffer)
                    written += dest_cur.rowcount if dest_cur.rowcount > 0 else 0
                    buffer.clear()
            if buffer:
                dest_cur.executemany(insert_sql, buffer)
                written += dest_cur.rowcount if dest_cur.rowcount > 0 else 0
    dest.commit()
    return (read, written)


def drop_source_tables(src: psycopg.Connection, names: list[str]) -> None:
    # Drop in reverse FK order
    with src.cursor() as cur:
        for name in reversed(names):
            if not table_exists(src, name):
                continue
            logger.warning("dropping source table %s", name)
            cur.execute(f"DROP TABLE {name} CASCADE")
    src.commit()


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument(
        "--apply",
        action="store_true",
        help="actually copy data (default: dry-run, just report counts)",
    )
    parser.add_argument(
        "--drop-source",
        action="store_true",
        help="DROP the source tables in POSTGRES_DB after a successful copy "
             "(implies --apply must also be set)",
    )
    args = parser.parse_args()

    if args.drop_source and not args.apply:
        parser.error("--drop-source requires --apply")

    src_dbname = config.POSTGRES_DB
    dest_dbname = config.META_DB_NAME
    if src_dbname == dest_dbname:
        logger.error(
            "source DB (%s) and destination DB (%s) are the same — nothing to migrate",
            src_dbname, dest_dbname,
        )
        return 1

    logger.info("Source database (POSTGRES_DB): %s", src_dbname)
    logger.info("Destination database (META_DB_NAME): %s", dest_dbname)

    with psycopg.connect(_conninfo(src_dbname)) as src, \
            psycopg.connect(_conninfo(dest_dbname)) as dest:
        if args.apply:
            logger.info("Ensuring destination schema...")
            ensure_destination_schema(dest)

        logger.info("=== Pre-migration counts ===")
        for name in TABLES_IN_ORDER:
            src_count = row_count(src, name)
            dest_count = row_count(dest, name)
            logger.info("  %-25s source=%-6d dest=%-6d", name, src_count, dest_count)

        if not args.apply:
            logger.info("Dry-run complete. Re-run with --apply to perform copy.")
            return 0

        logger.info("=== Copying ===")
        for name in TABLES_IN_ORDER:
            read, written = copy_table(src, dest, name)
            logger.info("  %-25s read=%d  written=%d", name, read, written)

        logger.info("=== Post-migration counts ===")
        ok = True
        for name in TABLES_IN_ORDER:
            src_count = row_count(src, name)
            dest_count = row_count(dest, name)
            logger.info("  %-25s source=%-6d dest=%-6d", name, src_count, dest_count)
            if dest_count < src_count:
                logger.error("    -> destination has fewer rows than source for %s", name)
                ok = False

        if not ok:
            logger.error("Row count mismatch detected. NOT dropping source tables.")
            return 2

        if args.drop_source:
            logger.warning("Dropping source tables from %s ...", src_dbname)
            drop_source_tables(src, TABLES_IN_ORDER)
            logger.info("Source tables dropped.")
        else:
            logger.info(
                "Copy complete. Re-run with --drop-source to remove the original "
                "tables from %s.",
                src_dbname,
            )
        return 0


if __name__ == "__main__":
    sys.exit(main())
