"""Applies the SQL files in supabase/migrations to a Postgres database: oldest first, each once, each in its own
transaction. A file's version is the timestamp before the first underscore of its name (20261208120000_pool.sql).

Applied versions are recorded in supabase_migrations.schema_migrations, the table the Supabase CLI keeps, so
`supabase migration list` and `supabase db push` agree with this if the CLI is ever used.

Called by: cli.py (`memex migrate`) and the Postgres tests."""
from pathlib import Path

import psycopg

from memex.config import ROOT

MIGRATIONS = ROOT.parent / "supabase" / "migrations"

HISTORY = """
create schema if not exists supabase_migrations;
create table if not exists supabase_migrations.schema_migrations (version text primary key);
alter table supabase_migrations.schema_migrations add column if not exists statements text[];
alter table supabase_migrations.schema_migrations add column if not exists name text;
"""


def pending(conn: psycopg.Connection, folder: Path = MIGRATIONS) -> list[Path]:
    """Migration files not yet applied to this database, oldest first."""
    conn.execute(HISTORY)
    done = {row[0] for row in conn.execute("select version from supabase_migrations.schema_migrations")}
    return [p for p in sorted(folder.glob("*.sql")) if p.stem.split("_", 1)[0] not in done]


def migrate(conn: psycopg.Connection, folder: Path = MIGRATIONS) -> list[str]:
    """Apply every pending migration; returns the file names applied. A failing file is rolled back whole."""
    applied = []
    for path in pending(conn, folder):
        version, _, name = path.stem.partition("_")
        sql = path.read_text(encoding="utf-8")
        with conn.transaction():
            conn.execute(sql)
            conn.execute("insert into supabase_migrations.schema_migrations (version, name, statements) values (%s, %s, %s)",
                         (version, name, [sql]))
        applied.append(path.name)
    return applied
