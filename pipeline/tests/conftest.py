"""Shared test setup. pytest loads this before any test module imports memex."""
import hashlib
import os
import re
from urllib.parse import urlsplit, urlunsplit

import numpy as np
import pytest

# The real pool's DATABASE_URL may be in pipeline/.env. dotenv never overrides a variable that is already set, even to an
# empty string, so this keeps every test off the real database.
os.environ["DATABASE_URL"] = ""

LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}
TEST_DB = "memex_test"  # the Postgres tests only ever write here, never to the database named in TEST_DATABASE_URL
POOL_TABLES = ("articles, seen_urls, page_state, http_validators, legacy_ratings, sources, runs, auth.users, readers, feed_items,"
               " feed_notes, clears, impressions, reads, saves, reading_days, engagement, taste_points, taste_arms,"
               " taste_snapshots")

# What Supabase provides and the migrations rely on, for a plain Postgres test server: the app's roles, Auth's users
# table and auth.uid(), defined as Supabase defines it (the user id from the request's JWT, set per transaction).
SUPABASE_STUB = """
do $$ begin
  if not exists (select from pg_roles where rolname = 'anon') then create role anon nologin; end if;
  if not exists (select from pg_roles where rolname = 'authenticated') then create role authenticated nologin; end if;
end $$;
create schema auth;
create table auth.users (id uuid primary key, email text);
create function auth.uid() returns uuid language sql stable as $f$
  select coalesce(nullif(current_setting('request.jwt.claim.sub', true), ''),
                  (nullif(current_setting('request.jwt.claims', true), '')::jsonb ->> 'sub'))::uuid
$f$;
grant usage on schema auth, public to anon, authenticated;
"""
SUPABASE_GRANTS = "grant usage on schema extensions to anon, authenticated;"  # after the migrations make the schema


def words_embed(texts) -> np.ndarray:
    """A stand-in for the embedding model: each word adds one to a slot picked by its hash, so texts that share words are
    alike, the same text always gets the same vector, and nothing is downloaded."""
    out = np.zeros((len(texts), 384), dtype=np.float32)
    for i, text in enumerate(texts):
        for word in re.findall(r"\w+", text.lower()):
            out[i, int(hashlib.md5(word.encode()).hexdigest(), 16) % 384] += 1
    norms = np.linalg.norm(out, axis=1, keepdims=True)
    return out / np.where(norms == 0, 1, norms)


@pytest.fixture(autouse=True)
def no_embedding_model(monkeypatch):
    """Tests never load the embedding model, and the domain gate lets everything through unless a test sets its margin
    (tests/test_embeddings.py)."""
    from memex import embeddings

    monkeypatch.setattr(embeddings, "default_embed", words_embed)
    monkeypatch.setattr(embeddings, "GATE_MARGIN", -2.0)


@pytest.fixture(scope="session")
def pg_url() -> str:
    """A freshly migrated memex_test database on the TEST_DATABASE_URL server, or a skip when that is not set."""
    url = os.environ.get("TEST_DATABASE_URL", "")
    if not url:
        pytest.skip("set TEST_DATABASE_URL to run the Postgres tests (README: a throwaway local container)")
    if urlsplit(url).hostname not in LOCAL_HOSTS:
        pytest.exit("TEST_DATABASE_URL must point at a local server: the Postgres tests wipe their database.", returncode=2)
    from memex.db.migrate import migrate
    from memex.db.pg_store import connect

    with connect(url) as server:
        if not server.execute("select 1 from pg_database where datname = %s", (TEST_DB,)).fetchone():
            server.execute(f"create database {TEST_DB}")
    test_url = urlunsplit(urlsplit(url)._replace(path="/" + TEST_DB))
    with connect(test_url) as conn:
        conn.execute("drop extension if exists vector cascade")
        conn.execute("drop schema if exists extensions cascade")
        conn.execute("drop schema if exists supabase_migrations cascade")
        conn.execute("drop schema if exists auth cascade")
        conn.execute("drop schema public cascade")
        conn.execute("create schema public")
        conn.execute(SUPABASE_STUB)
        migrate(conn)
        conn.execute(SUPABASE_GRANTS)
    return test_url


@pytest.fixture
def pg_conn(pg_url):
    """A connection to the test database, with every pool table emptied first."""
    from memex.db.pg_store import connect

    with connect(pg_url) as conn:
        conn.execute(f"truncate {POOL_TABLES} restart identity cascade")
        yield conn


# One fixture for the tests that run on both stores: the SQLite Store and the Postgres PgStore.
@pytest.fixture(params=["sqlite", "postgres"])
def store(request, tmp_path):
    from memex.db.store import Store

    if request.param == "sqlite":
        yield Store(tmp_path / "t.sqlite")
        return
    request.getfixturevalue("pg_conn")  # empties the tables, or skips without a test database
    from memex.db.pg_store import PgStore

    pg = PgStore(request.getfixturevalue("pg_url"))
    yield pg
    pg.close()
