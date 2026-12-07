"""Shared test setup. pytest loads this before any test module imports memex."""
import os
from urllib.parse import urlsplit, urlunsplit

import pytest

# The real pool's DATABASE_URL may be in pipeline/.env. dotenv never overrides a variable that is already set, even to an
# empty string, so this keeps every test off the real database.
os.environ["DATABASE_URL"] = ""

LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}
TEST_DB = "memex_test"  # the Postgres tests only ever write here, never to the database named in TEST_DATABASE_URL
POOL_TABLES = "articles, seen_urls, page_state, http_validators, legacy_ratings"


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
        conn.execute("drop schema if exists supabase_migrations cascade")
        conn.execute("drop schema public cascade")
        conn.execute("create schema public")
        migrate(conn)
    return test_url


@pytest.fixture
def pg_conn(pg_url):
    """A connection to the test database, with every pool table emptied first."""
    from memex.db.pg_store import connect

    with connect(pg_url) as conn:
        conn.execute(f"truncate {POOL_TABLES} restart identity cascade")
        yield conn
