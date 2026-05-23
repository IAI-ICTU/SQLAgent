"""
Convert a Spider SQLite database to a Postgres database using pgloader.

The conversion uses the ``dimitri/pgloader`` Docker image so we do not need a
local pgloader install. Each Spider database becomes its own Postgres
database named ``spider_<db_id>``.

Usage::

    python -m scripts.benchmark.convert_spider --db-id concert_singer
    python -m scripts.benchmark.convert_spider --db-id concert_singer --spider-root data/spider
"""
import argparse
import logging
import subprocess
import sys
from pathlib import Path

import psycopg

from src.core.configs import config

logger = logging.getLogger(__name__)

PGLOADER_IMAGE = "dimitri/pgloader:latest"
DEFAULT_SPIDER_ROOT = Path("data/spider")


def _admin_conninfo() -> str:
    """Connection info for the ``postgres`` maintenance DB (for CREATE DATABASE)."""
    return (
        f"host={config.POSTGRES_HOST} port={config.POSTGRES_PORT} "
        f"user={config.POSTGRES_USER} password={config.POSTGRES_PASSWORD} "
        f"dbname=postgres"
    )


def ensure_database(dbname: str) -> None:
    """Create ``dbname`` if it doesn't exist (idempotent)."""
    with psycopg.connect(_admin_conninfo(), autocommit=True) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT 1 FROM pg_database WHERE datname = %s", (dbname,))
            if cur.fetchone():
                logger.info("Database %s already exists", dbname)
                return
            logger.info("Creating database %s", dbname)
            cur.execute(f'CREATE DATABASE "{dbname}"')


def drop_database(dbname: str) -> None:
    """Drop ``dbname`` if it exists, disconnecting any active sessions first."""
    with psycopg.connect(_admin_conninfo(), autocommit=True) as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                "WHERE datname = %s AND pid <> pg_backend_pid()",
                (dbname,),
            )
            cur.execute(f'DROP DATABASE IF EXISTS "{dbname}"')


def convert_db(db_id: str, spider_root: Path, *, overwrite: bool = False) -> None:
    """
    Convert ``<spider_root>/database/<db_id>/<db_id>.sqlite`` to Postgres
    database ``spider_<db_id>`` using pgloader in Docker.
    """
    sqlite_path = (spider_root / "database" / db_id / f"{db_id}.sqlite").resolve()
    if not sqlite_path.exists():
        raise FileNotFoundError(f"SQLite DB not found: {sqlite_path}")

    pg_dbname = f"spider_{db_id}"
    if overwrite:
        drop_database(pg_dbname)
    ensure_database(pg_dbname)

    # pgloader inside docker: mount the SQLite file and point at the host Postgres.
    # On Docker Desktop (Windows/Mac) the host is reachable via host.docker.internal.
    sqlite_dir = sqlite_path.parent
    sqlite_name = sqlite_path.name

    pg_url = (
        f"postgresql://{config.POSTGRES_USER}:{config.POSTGRES_PASSWORD}"
        f"@host.docker.internal:{config.POSTGRES_PORT}/{pg_dbname}"
    )

    # Do NOT pass "quote identifiers" — we want pgloader to fold identifiers
    # to lowercase so Spider's gold SQL (which uses mixed-case unquoted
    # identifiers like "Stadium_ID") works against Postgres without rewriting.
    cmd = [
        "docker", "run", "--rm",
        "-v", f"{sqlite_dir}:/data",
        PGLOADER_IMAGE,
        "pgloader",
        f"sqlite:///data/{sqlite_name}",
        pg_url,
    ]

    logger.info("Running pgloader: %s", " ".join(cmd))
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        print(result.stdout)
        print(result.stderr, file=sys.stderr)
        raise RuntimeError(f"pgloader failed for {db_id} (exit {result.returncode})")
    print(result.stdout)
    logger.info("Converted %s -> %s", db_id, pg_dbname)


def main() -> None:
    parser = argparse.ArgumentParser(description="Convert a Spider SQLite DB to Postgres.")
    parser.add_argument("--db-id", required=True, help="Spider database id, e.g. concert_singer")
    parser.add_argument(
        "--spider-root",
        type=Path,
        default=DEFAULT_SPIDER_ROOT,
        help="Spider dataset root (contains 'database/' and 'dev.json').",
    )
    parser.add_argument(
        "--overwrite",
        action="store_true",
        help="Drop the Postgres database before converting.",
    )
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    convert_db(args.db_id, args.spider_root, overwrite=args.overwrite)


if __name__ == "__main__":
    main()
