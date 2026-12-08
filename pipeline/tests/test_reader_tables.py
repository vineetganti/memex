"""The reader's tables (supabase/migrations/20261208160000_reader.sql) on Postgres: a new Auth user becomes a reader, each
signed-in user reaches only their own rows and only the columns the app may change, and reset_taste / restore_taste
keep a snapshot and put it back. These run only with TEST_DATABASE_URL (README); conftest stands in for Supabase Auth."""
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
