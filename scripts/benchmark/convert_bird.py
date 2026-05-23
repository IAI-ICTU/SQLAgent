"""
Import BIRD Mini-Dev PostgreSQL dump into a local Postgres database.

The MINIDEV_postgresql folder contains a single ``BIRD_dev.sql`` dump that
creates **all 11 databases** in one shot. This script creates a target
database (default ``bird_minidev``) and runs ``psql`` to load the dump.

    python -m scripts.benchmark.convert_bird
    python -m scripts.benchmark.convert_bird --overwrite
    python -m scripts.benchmark.convert_bird --bird-root data/minidev --dbname bird_minidev
    python -m scripts.benchmark.convert_bird --use-docker  # auto if psql missing

After loading, each BIRD DB lives in its own **schema** inside the target
database. For example, the ``formula_1`` database is accessible as schema
``formula_1`` in Postgres database ``bird_minidev``.

Requirements
------------
EITHER ``psql`` on the host PATH, OR a running Docker container with
psql inside (``--use-docker --docker-container <name>``). When neither
``--use-docker`` is passed nor a host psql exists, we auto-fall-back to
the docker route using the default container name from
``docker-compose.yml`` (``sql-agents-db``).
"""
from __future__ import annotations

import argparse
import logging
import shutil
import subprocess
import sys
from pathlib import Path

import psycopg

from src.core.configs import config

logger = logging.getLogger(__name__)

DEFAULT_BIRD_ROOT = Path("data/minidev")
DEFAULT_DBNAME = "bird_minidev"
DEFAULT_DOCKER_CONTAINER = "sql-agents-db"


# ---------------------------------------------------------------------------
# Postgres helpers
# ---------------------------------------------------------------------------


def _admin_conninfo() -> str:
    return (
        f"host={config.POSTGRES_HOST} port={config.POSTGRES_PORT} "
        f"user={config.POSTGRES_USER} password={config.POSTGRES_PASSWORD} "
        f"dbname=postgres"
    )


def ensure_database(dbname: str) -> None:
    """Create ``dbname`` if it does not exist (idempotent)."""
    with psycopg.connect(_admin_conninfo(), autocommit=True) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT 1 FROM pg_database WHERE datname = %s", (dbname,))
            if cur.fetchone():
                logger.info("Database '%s' already exists", dbname)
                return
            logger.info("Creating database '%s' …", dbname)
            cur.execute(f'CREATE DATABASE "{dbname}"')


def drop_database(dbname: str) -> None:
    """Drop ``dbname``, terminating any open sessions first."""
    with psycopg.connect(_admin_conninfo(), autocommit=True) as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                "WHERE datname = %s AND pid <> pg_backend_pid()",
                (dbname,),
            )
            cur.execute(f'DROP DATABASE IF EXISTS "{dbname}"')
            logger.info("Dropped database '%s'", dbname)


# The BIRD MINIDEV PostgreSQL dump was produced by ``pg_dump`` from a
# developer's machine and contains ``ALTER TABLE ... OWNER TO xiaolongli``.
# Without that role, every ALTER OWNER fails and ``--single-transaction``
# rolls back the entire import — psql still exits 0 but no schemas are
# created. Pre-creating the role as a no-privilege placeholder lets the
# OWNER statements succeed.
BIRD_DUMP_OWNER_ROLES: tuple[str, ...] = ("xiaolongli",)


def ensure_dump_owner_roles(roles: tuple[str, ...] = BIRD_DUMP_OWNER_ROLES) -> None:
    with psycopg.connect(_admin_conninfo(), autocommit=True) as conn:
        with conn.cursor() as cur:
            for role in roles:
                cur.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (role,))
                if cur.fetchone():
                    logger.info("Role '%s' already exists", role)
                    continue
                logger.info("Creating placeholder role '%s' for ALTER OWNER", role)
                cur.execute(f'CREATE ROLE "{role}" NOLOGIN')


# ---------------------------------------------------------------------------
# Main conversion logic
# ---------------------------------------------------------------------------


def _run_psql_local(sql_path: Path, dbname: str) -> subprocess.CompletedProcess:
    import os

    env = {**os.environ, "PGPASSWORD": config.POSTGRES_PASSWORD}
    cmd = [
        "psql",
        "--host", config.POSTGRES_HOST,
        "--port", str(config.POSTGRES_PORT),
        "--username", config.POSTGRES_USER,
        "--dbname", dbname,
        "--file", str(sql_path),
        "--echo-errors",
        "--single-transaction",
    ]
    logger.info("Running: %s", " ".join(cmd))
    # Force UTF-8 + replace because the dump and psql output contain bytes
    # that the default Windows console encoding (cp1252) cannot decode —
    # the subprocess reader thread would otherwise raise
    # UnicodeDecodeError, kill the read pipe, and silently abort the import.
    return subprocess.run(
        cmd,
        env=env,
        capture_output=True,
        encoding="utf-8",
        errors="replace",
    )


def _run_psql_docker(
    sql_path: Path,
    dbname: str,
    container: str,
) -> subprocess.CompletedProcess:
    """Run psql inside the Docker container against the BIRD dump.

    Uses ``docker cp`` to copy the dump into the container, then runs
    ``psql --file`` so the import reads the file directly from the container
    filesystem. This avoids piping ~1 GB through stdin via docker exec,
    which truncates silently on Windows when subprocess.run handles the
    pipe.
    """
    if not shutil.which("docker"):
        raise RuntimeError(
            "docker not found on PATH. Install Docker Desktop or run with "
            "local psql instead."
        )
    container_path = f"/tmp/{sql_path.name}"
    cp_cmd = ["docker", "cp", str(sql_path), f"{container}:{container_path}"]
    logger.info("Copying dump into container: %s", " ".join(cp_cmd))
    cp_result = subprocess.run(
        cp_cmd,
        capture_output=True,
        encoding="utf-8",
        errors="replace",
    )
    if cp_result.returncode != 0:
        raise RuntimeError(
            f"docker cp failed (exit {cp_result.returncode}):\n"
            f"stdout: {cp_result.stdout}\nstderr: {cp_result.stderr}"
        )

    psql_cmd = [
        "docker", "exec",
        "-e", f"PGPASSWORD={config.POSTGRES_PASSWORD}",
        container,
        "psql",
        "--host", "localhost",
        "--port", "5432",
        "--username", config.POSTGRES_USER,
        "--dbname", dbname,
        "--file", container_path,
        "--echo-errors",
        "--single-transaction",
    ]
    logger.info("Running: %s", " ".join(psql_cmd))
    try:
        return subprocess.run(
            psql_cmd,
            capture_output=True,
            encoding="utf-8",
            errors="replace",
        )
    finally:
        # Best-effort cleanup of the dump from the container.
        subprocess.run(
            ["docker", "exec", container, "rm", "-f", container_path],
            capture_output=True,
        )


def import_bird(
    bird_root: Path,
    dbname: str,
    *,
    overwrite: bool = False,
    use_docker: bool | None = None,
    docker_container: str = DEFAULT_DOCKER_CONTAINER,
) -> None:
    """
    Load ``MINIDEV_postgresql/BIRD_dev.sql`` into Postgres database ``dbname``.

    The SQL dump uses ``SET search_path`` to switch between schemas, so every
    BIRD DB ends up as its own schema inside ``dbname``.

    Args:
        bird_root: Root of the extracted MINIDEV bundle.
        dbname: Target Postgres database name.
        overwrite: If true, drop and recreate ``dbname`` before importing.
        use_docker: Force docker exec mode (True) or local psql (False). When
            None (default), auto-detects: if local psql is missing, falls
            back to docker.
        docker_container: Container name for docker mode.
    """
    sql_path = (bird_root / "MINIDEV_postgresql" / "BIRD_dev.sql").resolve()
    if not sql_path.exists():
        raise FileNotFoundError(
            f"BIRD PostgreSQL dump not found: {sql_path}\n"
            f"Expected layout: {bird_root}/MINIDEV_postgresql/BIRD_dev.sql"
        )

    if overwrite:
        drop_database(dbname)
    ensure_database(dbname)
    ensure_dump_owner_roles()

    if use_docker is None:
        use_docker = shutil.which("psql") is None
        if use_docker:
            print(
                "psql not found on PATH; falling back to docker exec via "
                f"container '{docker_container}'."
            )

    print(f"Loading {sql_path} -> database '{dbname}' ...")
    print("This may take several minutes (the dump is ~1 GB).\n")

    if use_docker:
        result = _run_psql_docker(sql_path, dbname, docker_container)
    else:
        result = _run_psql_local(sql_path, dbname)

    if result.stdout:
        print(result.stdout)
    if result.stderr:
        # psql writes progress to stderr even on success; only treat as fatal
        # if the return code is non-zero.
        print(result.stderr, file=sys.stderr)

    if result.returncode != 0:
        raise RuntimeError(
            f"psql failed (exit {result.returncode}). "
            f"Check the output above for details."
        )

    print(f"\n[OK] BIRD Mini-Dev loaded into database '{dbname}'.")
    print("     Each BIRD DB is a separate schema, e.g. 'formula_1', 'card_games', ...")
    print(
        "\nVerify:\n"
        f"  docker exec {docker_container} psql -U {config.POSTGRES_USER} "
        f"-d {dbname} -c '\\dn'"
    )


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Import BIRD Mini-Dev PostgreSQL dump into a local Postgres DB."
    )
    parser.add_argument(
        "--bird-root",
        type=Path,
        default=DEFAULT_BIRD_ROOT,
        help=(
            "Path to the minidev directory that contains 'MINIDEV_postgresql/'. "
            f"Default: {DEFAULT_BIRD_ROOT}"
        ),
    )
    parser.add_argument(
        "--dbname",
        default=DEFAULT_DBNAME,
        help=f"Target Postgres database name. Default: {DEFAULT_DBNAME}",
    )
    parser.add_argument(
        "--overwrite",
        action="store_true",
        help="Drop the target database before importing (destructive!).",
    )
    parser.add_argument(
        "--use-docker",
        action="store_true",
        help=(
            "Force using docker exec to run psql inside a container. "
            "Auto-detects when psql is not on PATH."
        ),
    )
    parser.add_argument(
        "--docker-container",
        default=DEFAULT_DOCKER_CONTAINER,
        help=f"Container name for docker mode. Default: {DEFAULT_DOCKER_CONTAINER}",
    )
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    import_bird(
        args.bird_root,
        args.dbname,
        overwrite=args.overwrite,
        use_docker=True if args.use_docker else None,
        docker_container=args.docker_container,
    )


if __name__ == "__main__":
    main()
