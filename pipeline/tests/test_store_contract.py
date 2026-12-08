"""Store (SQLite) and PgStore (Postgres) behave the same; the migrations lock every table; the old pipeline's database
imports once; a daily run works on Postgres. The Postgres tests run only when TEST_DATABASE_URL points at a local server
(README); without it they are skipped."""
import sqlite3

import numpy as np
import psycopg
import pytest

from memex.db.migrate import MIGRATIONS, migrate
from memex.schemas import Grade


def grade(url="https://x.dev/a", **kw) -> Grade:
    base = dict(domain="systems", topics=["databases", "performance"], category="core_engineering", type="article", quality=4,
                confidence="high", is_promotional=False, breakthrough=True, open_source=False, highlight_note="n",
                summary_2_lines="s", why_it_matters="w", doc_id="d1", source="src", title="T", url=url)
    return Grade(**{**base, **kw})


def test_page_state_keeps_the_old_hash_when_none_is_given(store):
    assert store.page_state("k") is None
    store.set_page_state("k", "2026-12-01", "h1")
    store.set_page_state("k", "2026-12-02", None)
    assert store.page_state("k") == {"lastmod": "2026-12-02", "text_hash": "h1"}
    store.set_page_state("k", None, "h2")
    assert store.page_state("k") == {"lastmod": None, "text_hash": "h2"}


def test_http_validators_are_replaced(store):
    feed = "https://f.dev/feed"
    assert store.http_validators(feed) == (None, None)
    store.set_http_validators(feed, '"e1"', "Mon, 01 Dec 2026 00:00:00 GMT")
    store.set_http_validators(feed, '"e2"', None)
    assert store.http_validators(feed) == ('"e2"', None)


def test_a_url_once_seen_stays_seen(store):
    assert not store.seen("k")
    store.mark_seen("k", "src", "https://x.dev/a", "T", "graded")
    store.mark_seen("k", "src", "https://x.dev/a", "T", "rejected:low_quality")  # marking again is fine
    assert store.seen("k") and not store.seen("other")


def test_articles_round_trip_and_a_later_grade_replaces_the_earlier_one(store):
    store.save_article(url_key="k1", grade=grade(), published="2026-11-30T08:00:00+00:00", unverified=["99"], state="admitted",
                       reason=None, via="seed")
    store.save_article(url_key="k2", grade=grade("https://y.dev/b", quality=2), published=None, unverified=[], state="rejected",
                       reason="low_quality", via="archive")
    store.save_article(url_key="k1", grade=grade(quality=5), published="2026-11-30T08:00:00+00:00", unverified=[],
                       state="admitted", reason=None, via="seed")
    rows = store.articles()
    assert [r["url_key"] for r in rows] == ["k2", "k1"]  # grading order: the re-graded article moves last
    k1 = rows[1]
    assert k1["published"].startswith("2026-11-30T08:00:00") and k1["graded_at"] and rows[0]["published"] is None
    assert {k: v for k, v in k1.items() if k not in ("published", "graded_at")} == {
        "url_key": "k1", "doc_id": "d1", "source_id": "src", "url": "https://x.dev/a", "host": "x.dev", "title": "T",
        "domain": "systems", "topics": ["databases", "performance"], "category": "core_engineering", "type": "article",
        "quality": 5, "confidence": "high", "is_promotional": False, "breakthrough": True, "open_source": False,
        "highlight_note": "n", "summary": "s", "why": "w", "unverified_numbers": [], "state": "admitted", "reason": None,
        "via": "seed", "word_count": None}
    assert [r["url_key"] for r in store.articles(state="rejected")] == ["k2"]


def test_title_vectors_are_stored_backfilled_and_kept_on_a_regrade(store):
    unit = lambda i: np.eye(384, dtype=np.float32)[i]
    store.save_article(url_key="k1", grade=grade(title="One"), published=None, unverified=[], state="admitted", reason=None,
                       via="seed", title_vec=unit(1), embedding=unit(2))
    store.save_article(url_key="k2", grade=grade("https://y.dev/b", title="Two"), published=None, unverified=[],
                       state="rejected", reason="low_quality", via="seed")
    assert store.titles_without_vectors() == [("k2", "Two")]
    store.set_title_vectors([("k2", unit(3))])
    store.save_article(url_key="k1", grade=grade(title="One", quality=5), published=None, unverified=[], state="admitted",
                       reason=None, via="seed")  # a later grade without vectors keeps them
    keys, titles, vectors = store.title_index()
    got = {k: (t, v) for k, t, v in zip(keys, titles, vectors, strict=True)}  # in no particular order
    assert sorted(got) == ["k1", "k2"] and store.titles_without_vectors() == []
    assert got["k1"][0] == "One" and np.array_equal(got["k1"][1], unit(1)) and np.array_equal(got["k2"][1], unit(3))


# ---- Postgres only ----------------------------------------------------------------------------------------------------
def test_migrations_apply_once_and_lock_every_table(pg_conn):
    assert migrate(pg_conn) == []  # the session fixture applied them all
    rls = dict(pg_conn.execute("select relname, relrowsecurity from pg_class"
                               " where relnamespace = 'public'::regnamespace and relkind = 'r'").fetchall())
    assert set(rls) >= {"articles", "seen_urls", "page_state", "http_validators", "legacy_ratings", "sources", "runs"}
    assert all(rls.values())  # row-level security on every table: the app's keys see nothing without a policy
    versions = [r[0] for r in pg_conn.execute("select version from supabase_migrations.schema_migrations order by version")]
    assert versions == sorted(p.stem.split("_", 1)[0] for p in MIGRATIONS.glob("*.sql"))


def test_an_admitted_article_must_carry_its_grade(pg_conn):
    with pytest.raises(psycopg.errors.CheckViolation):
        pg_conn.execute("insert into articles (url_key, source_id, url, host, title, state, via)"
                        " values ('k', 's', 'https://x.dev/a', 'x.dev', 'T', 'admitted', 'seed')")


def old_database(path):
    """A small database in the old pipeline's layout: three articles (two rated), a url it skipped, and its caches."""
    con = sqlite3.connect(path)
    con.executescript("""
        create table items (doc_id text, url_key text, source_id text, url text, title text, published text);
        create table labels (url_key text, decision text, rating integer, labeled_at text);
        create table seen_documents (url_key text, source_id text, url text, title text, first_seen text, outcome text);
        create table page_state (url_key text, lastmod text, text_hash text, checked_at text);
        create table http_validators (url text, etag text, last_modified text);
        insert into items values ('a:1', 'k1', 'a', 'https://a.dev/1', 'One', '2026-11-12T22:03:34+00:00'),
                                 ('a:2', 'k2', 'a', 'https://a.dev/2', 'Two', null),
                                 ('b:3', 'k3', 'b', 'https://b.dev/3', 'Three', '2025-01-02T00:00:00+00:00');
        insert into labels values ('k1', 'approve', 5, '2026-11-20T10:00:00'), ('k2', 'skip', 1, '2026-11-20T10:01:00'),
                                  ('k3', '', 0, '2026-11-20T10:02:00');
        insert into seen_documents values ('k1', 'a', 'https://a.dev/1', 'One', '2026-11-13T09:00:00', 'triaged'),
                                          ('k2', 'a', 'https://a.dev/2', 'Two', '2026-11-13T09:00:00', 'triaged'),
                                          ('k3', 'b', 'https://b.dev/3', 'Three', '2026-11-13T09:00:00', 'triaged'),
                                          ('k4', 'b', 'https://b.dev/4', 'Four', '2026-11-13T09:00:00', 'skipped:robots');
        insert into page_state values ('k3', '2025-01-02', 'h', '2026-11-13T09:00:00');
        insert into http_validators values ('https://a.dev/feed', '"e"', null);
    """)
    con.commit()
    con.close()
    return path


def test_the_old_database_imports_once(pg_conn, pg_url, tmp_path):
    from memex.db.legacy import import_legacy
    from memex.db.pg_store import PgStore

    old = old_database(tmp_path / "old.sqlite")
    assert import_legacy(old, pg_conn) == [("articles", 3, 3), ("legacy_ratings", 2, 2), ("seen_urls", 4, 4),
                                           ("page_state", 1, 1), ("http_validators", 1, 1)]
    assert [added for _, _, added in import_legacy(old, pg_conn)] == [0] * 5  # running it again adds nothing
    pg = PgStore(pg_url)
    try:
        pending = pg.articles(state="pending")
        assert [(r["url_key"], r["via"], r["host"]) for r in pending] == [("k1", "legacy", "a.dev"), ("k2", "legacy", "a.dev"),
                                                                           ("k3", "legacy", "b.dev")]
        assert pending[0]["published"].startswith("2026-11-12T22:03:34") and pending[1]["published"] is None
        assert pg.seen("k4") and pg.http_validators("https://a.dev/feed") == ('"e"', None)
        assert pg.page_state("k3") == {"lastmod": "2025-01-02", "text_hash": "h"}
    finally:
        pg.close()
    assert dict(pg_conn.execute("select url_key, rating from legacy_ratings").fetchall()) == {"k1": 5, "k2": 1}


def test_import_refuses_a_database_that_is_not_the_old_pipelines(pg_conn, tmp_path):
    from memex.db.legacy import import_legacy

    other = tmp_path / "other.sqlite"
    sqlite3.connect(other).execute("create table notes (x text)").connection.close()
    with pytest.raises(ValueError, match="no items"):
        import_legacy(other, pg_conn)


def test_a_daily_run_works_on_postgres(pg_conn, pg_url):
    from memex.daily import run_feed
    from memex.db.pg_store import PgStore
    from tests.test_daily import A, B, NOW, entry, fake_grade

    pg = PgStore(pg_url)
    try:
        feeds = {A.url: [entry("p1"), entry("thin")], B.url: []}
        kw = dict(store=pg, sources=[A, B], now=NOW, fetch=lambda u: feeds[u], log=lambda m: None)
        first = run_feed(grade=fake_grade({"thin": 2}), **kw)
        assert [f.item.url.rsplit("/", 1)[-1] for f in first.items] == ["p1"] and first.rejected == {"low_quality": 1}
        second = run_feed(grade=fake_grade(), **kw)
        assert second.items == [] and second.already_seen == 2  # nothing is graded twice
        assert {r["url"].rsplit("/", 1)[-1]: r["state"] for r in pg.articles()} == {"p1": "admitted", "thin": "rejected"}
    finally:
        pg.close()


def test_a_database_url_pasted_with_its_name_is_refused_without_repeating_it():
    from memex.config import database_url_problem
    from memex.db.pg_store import connect

    assert database_url_problem("") is None and database_url_problem("postgresql://u:p@h:5432/db") is None
    assert "name" in database_url_problem("DATABASE_URL=postgresql://u:secret@h/db")
    with pytest.raises(ValueError) as err:
        connect("DATABASE_URL=postgresql://u:secret@h/db")
    assert "secret" not in str(err.value)


def test_the_word_count_is_stored_and_kept_by_a_regrade_that_does_not_bring_one(store):
    store.save_article(url_key="k1", grade=grade(), published=None, unverified=[], state="admitted", reason=None, via="seed",
                       word_count=1200)
    store.save_article(url_key="k1", grade=grade(quality=5), published=None, unverified=[], state="admitted", reason=None,
                       via="seed")
    assert store.articles()[0]["word_count"] == 1200
