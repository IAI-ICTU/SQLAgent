"""One-shot metadata database bootstrap."""

from __future__ import annotations

import psycopg

from src.core.configs import config


def main() -> None:
    conninfo = (
        f"host={config.POSTGRES_HOST} port={config.POSTGRES_PORT} "
        f"user={config.POSTGRES_USER} password={config.POSTGRES_PASSWORD} dbname=postgres"
    )
    with psycopg.connect(conninfo, autocommit=True) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT 1 FROM pg_database WHERE datname = 'sql_agents_meta'")
            if cur.fetchone() is None:
                cur.execute("CREATE DATABASE sql_agents_meta")
                print("Created sql_agents_meta")
            else:
                print("sql_agents_meta already exists")


if __name__ == "__main__":
    main()
