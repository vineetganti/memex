"""The reader's tables (supabase/migrations/20261208160000_reader.sql and 20261208170000_app.sql) on Postgres: a new
Auth user becomes a reader, each signed-in user reaches only their own rows and only the columns the app may change,
reset_taste / restore_taste keep a snapshot and put it back, a reader reads and saves only the articles on their own
cards, and delete_my_data starts the reader over. These run only with TEST_DATABASE_URL (README); conftest stands in for Supabase Auth."""
import uuid
from contextlib import contextmanager

import psycopg
import pytest

A, B = str(uuid.uuid4()), str(uuid.uuid4())
VEC = "[" + ",".join(["0.5"] * 4 + ["0"] * 380) + "]"


@contextmanager
def signed_in(conn, user: str | None):
    """Run as the app does: the authenticated role (anon when user is None) with the user's id in the JWT claims."""
    with conn.transaction():
        conn.execute("set local role " + ("authenticated" if user else "anon"))
        if user:
            conn.execute("select set_config('request.jwt.claim.sub', %s, true)", (user,))
        yield conn


@pytest.fixture
def db(pg_conn):
    for user in (A, B):
        pg_conn.execute("insert into auth.users (id) values (%s)", (user,))
    for i in range(1, 4):
        pg_conn.execute("insert into articles (url_key, source_id, url, host, title, state, via)"
                        " values (%s, 's', %s, 'x.dev', %s, 'pending', 'seed')", (f"k{i}", f"https://x.dev/{i}", f"T{i}"))
    return pg_conn


def test_a_new_auth_user_becomes_a_reader_with_the_defaults(db):
    rows = db.execute("select id::text, tz, use_seed, taste_reset_at from readers order by created_at").fetchall()
    assert {r[0] for r in rows} == {A, B} and all(r[1:] == ("Asia/Kolkata", True, None) for r in rows)


def test_a_reader_sees_only_their_own_rows(db):
    db.execute("insert into feed_items (reader_id, feed_date, position, article_id, slot) values"
               " (%s, '2026-12-09', 1, 1, 'fresh'), (%s, '2026-12-09', 1, 2, 'fresh')", (A, B))
    with signed_in(db, A):
        assert [r[0] for r in db.execute("select article_id from feed_items").fetchall()] == [1]
        assert [str(r[0]) for r in db.execute("select id from readers").fetchall()] == [A]
    with pytest.raises(psycopg.errors.InsufficientPrivilege), signed_in(db, None):  # signed out: nothing at all
        db.execute("select * from feed_items")


def test_the_app_records_reading_for_its_own_reader_only(db):
    db.execute("insert into feed_items (reader_id, feed_date, position, article_id, slot) values (%s, '2026-12-09', 1, 1, 'fresh')",
               (A,))
    with signed_in(db, A):
        db.execute("insert into reads (id, article_id, opened_at, active_ms, max_depth) values (%s, 1, now(), 5000, 0.3)",
                   (str(uuid.uuid4()),))  # reader_id comes from the JWT
        db.execute("update reads set active_ms = 90000, max_depth = 0.9")
        db.execute("insert into clears (feed_date) values ('2026-12-09')")
    assert db.execute("select reader_id::text, active_ms from reads").fetchone() == (A, 90000)
    assert db.execute("select reader_id::text from clears").fetchone()[0] == A
    with pytest.raises(psycopg.errors.InsufficientPrivilege), signed_in(db, A):  # B's row: refused by the policy
        db.execute("insert into reads (id, reader_id, article_id, opened_at) values (%s, %s, 1, now())", (str(uuid.uuid4()), B))


def test_the_app_cannot_write_what_the_job_works_out(db):
    for sql in (("insert into feed_items (reader_id, feed_date, position, article_id, slot) values"
                 f" ('{A}', '2026-12-09', 1, 1, 'fresh')"),
                "update readers set taste_reset_at = now()",  # only reset_taste moves it
                f"insert into engagement (reader_id, article_id, e) values ('{A}', 1, 1)",
                "delete from reads"):
        with pytest.raises(psycopg.errors.InsufficientPrivilege), signed_in(db, A):
            db.execute(sql)
    with signed_in(db, A):
        db.execute("update readers set notify_at = '06:45', theme = 'dark'")  # these it may change
    assert db.execute("select notify_at::text, theme from readers where id = %s", (A,)).fetchone() == ("06:45:00", "dark")


def test_an_article_is_never_shown_twice_to_a_reader(db):
    db.execute("insert into feed_items (reader_id, feed_date, position, article_id, slot) values (%s, '2026-12-09', 1, 1, 'fresh')",
               (A,))
    with pytest.raises(psycopg.errors.UniqueViolation):
        db.execute("insert into feed_items (reader_id, feed_date, position, article_id, slot)"
                   " values (%s, '2026-12-10', 2, 1, 'backdated')", (A,))
    db.execute("insert into feed_items (reader_id, feed_date, position, article_id, slot) values (%s, '2026-12-09', 1, 1, 'fresh')",
               (B,))  # another reader may get it


def learned(db, user):
    db.execute("insert into taste_points (reader_id, kind, k, vec, weight) values (%s, 'interest', 0, %s, 2.5)", (user, VEC))
    db.execute("insert into taste_arms (reader_id, kind, key, alpha, beta) values (%s, 'topic', 'databases', 4, 1.5)", (user,))
    db.execute("insert into engagement (reader_id, article_id, e) values (%s, 1, 1)", (user,))


def counts(db, user):
    return tuple(db.execute(f"select count(*) from {t} where reader_id = %s", (user,)).fetchone()[0]
                 for t in ("taste_points", "taste_arms", "engagement"))


def test_reset_keeps_a_snapshot_and_starts_over_and_restore_puts_it_back(db):
    learned(db, A)
    learned(db, B)
    with signed_in(db, A):
        snap = db.execute("select reset_taste('scratch')").fetchone()[0]
    assert counts(db, A) == (0, 0, 0) and counts(db, B) == (1, 1, 1)  # B is untouched
    reset_at, use_seed = db.execute("select taste_reset_at, use_seed from readers where id = %s", (A,)).fetchone()
    assert reset_at is not None and use_seed is False
    with signed_in(db, A):
        assert db.execute("select count(*) from taste_snapshots").fetchone()[0] == 1
        db.execute("select restore_taste(%s)", (snap,))
    assert counts(db, A) == (1, 1, 0)  # engagement is worked out again the next morning
    assert db.execute("select taste_reset_at, use_seed from readers where id = %s", (A,)).fetchone() == (None, True)
    vec, weight = db.execute("select vec::real[], weight from taste_points where reader_id = %s", (A,)).fetchone()
    assert vec[:5] == [0.5, 0.5, 0.5, 0.5, 0] and weight == 2.5
    assert db.execute("select alpha, beta from taste_arms where reader_id = %s", (A,)).fetchone() == (4, 1.5)


def test_reset_back_to_the_starting_profile_keeps_the_seed(db):
    with signed_in(db, A):
        db.execute("select reset_taste('seed')")
    assert db.execute("select use_seed from readers where id = %s", (A,)).fetchone()[0] is True


def test_reset_and_restore_refuse_what_is_not_the_readers(db):
    with signed_in(db, B):
        snap = db.execute("select reset_taste('scratch')").fetchone()[0]
    for sql, args in (("select restore_taste(%s)", (snap,)),  # B's snapshot
                      ("select reset_taste('everything')", ())):
        with pytest.raises(psycopg.errors.RaiseException), signed_in(db, A):
            db.execute(sql, args)
    db.execute("update taste_snapshots set taken_at = now() - interval '8 days'")
    with pytest.raises(psycopg.errors.RaiseException), signed_in(db, B):  # older than 7 days
        db.execute("select restore_taste(%s)", (snap,))
    with pytest.raises(psycopg.errors.InsufficientPrivilege), signed_in(db, None):
        db.execute("select reset_taste('scratch')")


def test_a_reader_reads_only_the_articles_on_their_own_cards_and_only_some_columns(db):
    db.execute("insert into feed_items (reader_id, feed_date, position, article_id, slot) values"
               " (%s, '2026-12-09', 1, 1, 'fresh'), (%s, '2026-12-09', 1, 2, 'fresh')", (A, B))
    with signed_in(db, A):
        assert db.execute("select id, title from articles").fetchall() == [(1, "T1")]
    db.execute("insert into runs (started_at, ok, summary) values (now(), true, '{\"calls\": 3}')")
    with signed_in(db, A):
        assert db.execute("select ok from runs where finished_at is not null").fetchall() == [(True,)]  # "Updated 05:31"
    for sql in ("select reason from articles", "select embedding from articles", "update articles set title = 'x'",
                "select * from seen_urls", "select summary from runs"):
        with pytest.raises(psycopg.errors.InsufficientPrivilege), signed_in(db, A):
            db.execute(sql)
    with pytest.raises(psycopg.errors.InsufficientPrivilege), signed_in(db, None):
        db.execute("select id from articles")


def test_a_reader_saves_and_unsaves_only_articles_from_their_own_cards(db):
    db.execute("insert into feed_items (reader_id, feed_date, position, article_id, slot) values"
               " (%s, '2026-12-09', 1, 1, 'fresh'), (%s, '2026-12-09', 1, 2, 'fresh')", (A, B))
    with signed_in(db, A):
        db.execute("insert into saves (article_id) values (1)")  # reader_id comes from the JWT
        assert db.execute("select article_id from saves").fetchall() == [(1,)]
    for sql in ("insert into saves (article_id) values (2)",  # B's card
                "insert into saves (article_id) values (3)",  # on nobody's cards
                f"insert into saves (reader_id, article_id) values ('{B}', 2)"):
        with pytest.raises(psycopg.errors.InsufficientPrivilege), signed_in(db, A):
            db.execute(sql)
    with signed_in(db, B):
        assert db.execute("select * from saves").fetchall() == []  # A's save is not B's to see
        db.execute("delete from saves")  # nor to remove
    with signed_in(db, A):
        db.execute("delete from saves where article_id = 1")
    assert db.execute("select count(*) from saves").fetchone()[0] == 0


def test_delete_my_data_starts_the_reader_over_and_leaves_others_alone(db):
    db.execute("insert into feed_items (reader_id, feed_date, position, article_id, slot) values"
               " (%s, '2026-12-09', 1, 1, 'fresh'), (%s, '2026-12-09', 1, 2, 'fresh')", (A, B))
    db.execute("update readers set notify_at = '06:00', use_seed = false where id = %s", (A,))
    with signed_in(db, A):
        db.execute("insert into saves (article_id) values (1)")
        db.execute("insert into reads (id, article_id, opened_at) values (%s, 1, now())", (str(uuid.uuid4()),))
        db.execute("select delete_my_data()")
    assert db.execute("select reader_id::text from feed_items").fetchall() == [(B,)]
    assert db.execute("select count(*) from saves").fetchone()[0] == 0
    assert db.execute("select count(*) from reads").fetchone()[0] == 0
    assert db.execute("select notify_at::text, use_seed from readers where id = %s", (A,)).fetchone() == ("07:30:00", True)
    with pytest.raises(psycopg.errors.InsufficientPrivilege), signed_in(db, None):
        db.execute("select delete_my_data()")


def _card(db, reader, article, created="now()"):
    db.execute(f"insert into feed_items (reader_id, feed_date, position, article_id, slot, created_at)"
               f" values (%s, '2026-12-09', %s, %s, 'fresh', {created})", (reader, article, article))


def test_the_database_refuses_readings_that_could_not_have_happened(db):
    _card(db, A, 1, "now() - interval '1 hour'")
    _card(db, A, 2)
    bad = [
        ("insert into reads (id, article_id, opened_at) values (%s, 3, now())", psycopg.errors.InsufficientPrivilege),  # not a card
        ("insert into reads (id, article_id, opened_at) values (%s, 2, now() - interval '1 hour')", psycopg.errors.CheckViolation),
        ("insert into reads (id, article_id, opened_at) values (%s, 1, now() + interval '1 hour')", psycopg.errors.CheckViolation),
        ("insert into reads (id, article_id, opened_at, active_ms) values (%s, 1, now() - interval '5 minutes', 3600000)",
         psycopg.errors.CheckViolation),  # an hour of reading in five minutes
        (("insert into reads (id, article_id, opened_at, closed_at, active_ms) values"
          " (%s, 1, now() - interval '50 minutes', now() - interval '45 minutes', 1200000)"), psycopg.errors.CheckViolation),
    ]
    for sql, error in bad:
        with pytest.raises(error), signed_in(db, A):
            db.execute(sql, (str(uuid.uuid4()),))
    rid = str(uuid.uuid4())
    with signed_in(db, A):
        db.execute("insert into reads (id, article_id, opened_at, active_ms, max_depth) values"
                   " (%s, 1, now() - interval '30 minutes', 600000, 0.5)", (rid,))  # 10 minutes in 30: fine
    for sql, error in [("update reads set active_ms = 1000", psycopg.errors.CheckViolation),  # time only grows
                       ("update reads set max_depth = 0.1", psycopg.errors.CheckViolation),
                       ("update reads set opened_at = now() - interval '50 minutes'", psycopg.errors.InsufficientPrivilege),
                       ("update reads set article_id = 2", psycopg.errors.InsufficientPrivilege)]:
        with pytest.raises(error), signed_in(db, A):
            db.execute(sql)
    with signed_in(db, A):
        db.execute("update reads set active_ms = 900000, max_depth = 0.9, closed_at = now()")
    with pytest.raises(psycopg.errors.CheckViolation), signed_in(db, A):
        db.execute("update reads set active_ms = 1000000")  # closed
    with signed_in(db, A):
        db.execute("update reads set shared = true")  # the flags may still change
    row = db.execute("select first_seen_at is not null, last_seen_at >= first_seen_at, shared from reads").fetchone()
    assert row == (True, True, True)


def test_the_app_may_read_its_streak_days_but_not_write_them(db):
    db.execute("insert into reading_days (reader_id, feed_date, shown, looked, attention, pace_wpm, counted) values"
               " (%s, '2026-12-09', 10, 10, 0.7, 230, true), (%s, '2026-12-09', 10, 3, 0.2, 230, false)", (A, B))
    with signed_in(db, A):
        assert db.execute("select looked, counted from reading_days").fetchall() == [(10, True)]
    with pytest.raises(psycopg.errors.InsufficientPrivilege), signed_in(db, A):
        db.execute("update reading_days set counted = true")


def test_a_reader_files_their_saves_in_collections_of_their_own(db):
    for reader, article in ((A, 1), (A, 2), (B, 3)):
        _card(db, reader, article)
    with signed_in(db, A):
        db.execute("insert into saves (article_id, collection) values (1, 'Work')")
        db.execute("insert into saves (article_id) values (2)")
        db.execute("update saves set collection = 'To try' where article_id = 2")
        db.execute("update saves set collection = 'At work' where collection = 'Work'")  # renaming a collection
    with signed_in(db, B):
        db.execute("insert into saves (article_id) values (3)")
        assert db.execute("update saves set collection = 'Mine' where article_id = 1").rowcount == 0  # A's: not B's to file
    assert db.execute("select article_id, collection from saves order by article_id").fetchall() == [
        (1, "At work"), (2, "To try"), (3, None)]
    for sql, error in [("update saves set collection = ''", psycopg.errors.CheckViolation),
                       ("update saves set collection = ' Work'", psycopg.errors.CheckViolation),
                       ("update saves set collection = %s" % ("'" + "x" * 41 + "'"), psycopg.errors.CheckViolation),
                       ("update saves set saved_at = now() - interval '9 days'", psycopg.errors.InsufficientPrivilege),
                       ("update saves set article_id = 3", psycopg.errors.InsufficientPrivilege),
                       ("insert into saves (article_id, saved_at) values (1, now())", psycopg.errors.InsufficientPrivilege)]:
        with pytest.raises(error), signed_in(db, A):
            db.execute(sql)
