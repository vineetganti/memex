"""The reader tables on Postgres (supabase/migrations/20261208160000_reader.sql), for the daily job's learn-and-pick step
(rank/job.py): what was shown and read, the seed ratings and the pool to pick from in; engagement, the taste profile and
the day's cards out. Postgres only: the reader's side needs Supabase Auth, so the SQLite Store has no such tables.

Saving the profile checks that taste_reset_at has not moved since the step read it: a reset made from the app while the
job runs is kept, and the next morning learns from it."""
import json
from dataclasses import dataclass
from datetime import date, datetime

import numpy as np

from memex.db.pg_store import PgStore
from memex.rank.engagement import Clear, Engagement, Read, Save
from memex.rank.feed import Card, Pool
from memex.rank.streak import Day, Opening
from memex.rank.taste import Profile

ARTICLE_FIELDS = "a.id, a.title, a.source_id, a.topics, a.domain, a.category, a.quality, a.published_at, a.graded_at, a.word_count"


@dataclass
class Reader:
    id: str
    tz: str
    taste_reset_at: datetime | None
    use_seed: bool
    created_at: datetime


def _vec(values) -> np.ndarray | None:
    return None if values is None else np.asarray(values, dtype=np.float32)


def _rows(cur) -> list[dict]:
    cols = [c.name for c in cur.description]
    rows = [dict(zip(cols, values, strict=True)) for values in cur.fetchall()]
    for r in rows:
        if "published_at" in r:
            r["published"] = r.pop("published_at")
    return rows


class ReaderTables:
    def __init__(self, store: PgStore):
        self.store = store

    def _exec(self, sql: str, params: tuple = ()):
        return self.store._exec(sql, params)

    def readers(self) -> list[Reader]:
        return [Reader(str(r[0]), *r[1:]) for r in self._exec(
            "select id, tz, taste_reset_at, use_seed, created_at from readers order by created_at").fetchall()]

    def source_names(self) -> dict[str, str]:
        return dict(self._exec("select id, name from sources").fetchall())

    def shown(self, reader_id: str) -> list[dict]:
        """Every card the reader was ever shown, with its article and vector (key 'vec')."""
        rows = _rows(self._exec(f"select f.feed_date, f.position, f.slot, {ARTICLE_FIELDS}, a.embedding::real[] as vec"
                                " from feed_items f join articles a on a.id = f.article_id where f.reader_id = %s"
                                " order by f.feed_date, f.position", (reader_id,)))
        for r in rows:
            r["vec"] = _vec(r["vec"])
        return rows

    def reads(self, reader_id: str, since: datetime | None) -> list[Read]:
        return [Read(*r) for r in self._exec(
            "select article_id, opened_at, active_ms, max_depth, saved, shared from reads"
            " where reader_id = %s and (%s::timestamptz is null or opened_at >= %s) order by opened_at",
            (reader_id, since, since)).fetchall()]

    def saves(self, reader_id: str, since: datetime | None) -> list[Save]:
        return [Save(*r) for r in self._exec(
            "select article_id, saved_at from saves where reader_id = %s and (%s::timestamptz is null or saved_at >= %s)",
            (reader_id, since, since)).fetchall()]

    def saved_articles(self, reader_id: str) -> list[dict]:
        """Every article still saved, oldest save first, with its title, vector (key 'vec') and saved_at, whatever
        taste_reset_at says: the saved points remember what the reader chose to keep."""
        rows = _rows(self._exec("select a.id, a.title, s.saved_at, a.embedding::real[] as vec from saves s"
                                " join articles a on a.id = s.article_id where s.reader_id = %s and a.embedding is not null"
                                " order by s.saved_at, a.id", (reader_id,)))
        for r in rows:
            r["vec"] = _vec(r["vec"])
        return rows

    def clears(self, reader_id: str, since: datetime | None) -> list[Clear]:
        return [Clear(*r) for r in self._exec(
            "select feed_date, cleared_at from clears where reader_id = %s and not undone"
            " and (%s::timestamptz is null or cleared_at >= %s)", (reader_id, since, since)).fetchall()]

    def seed(self) -> list[tuple[dict, np.ndarray | None, int]]:
        """The old pipeline's ratings: (article row, vector, rating). The title-and-summary vector once the article has
        been graded again, the title vector until then."""
        rows = _rows(self._exec(f"select {ARTICLE_FIELDS}, coalesce(a.embedding, a.title_vec)::real[] as vec, r.rating"
                                " from legacy_ratings r join articles a using (url_key)"))
        return [(r, _vec(r.pop("vec")), r.pop("rating")) for r in rows]

    def pool(self, reader_id: str) -> Pool:
        """Admitted articles with a vector that this reader has never been shown."""
        rows = _rows(self._exec(f"select {ARTICLE_FIELDS}, a.embedding::real[] as vec from articles a"
                                " where a.state = 'admitted' and a.embedding is not null and not exists"
                                " (select 1 from feed_items f where f.reader_id = %s and f.article_id = a.id) order by a.id",
                                (reader_id,)))
        vecs = np.array([r.pop("vec") for r in rows], dtype=np.float32).reshape(len(rows), -1 if rows else 384)
        return Pool(rows, vecs)

    def has_feed(self, reader_id: str, feed_date: date) -> bool:
        return self._exec("select 1 from feed_items where reader_id = %s and feed_date = %s limit 1",
                          (reader_id, feed_date)).fetchone() is not None

    def save_learning(self, reader: Reader, scored: dict[int, Engagement], profile: Profile) -> bool:
        """Replace the reader's engagement and profile. False (nothing saved) when a reset or restore moved
        taste_reset_at after the step read it."""
        points, arms = profile.rows()
        with self.store._lock, self.store.conn.transaction():
            conn = self.store.conn
            now_at = conn.execute("select taste_reset_at from readers where id = %s for update", (reader.id,)).fetchone()
            if now_at is None or now_at[0] != reader.taste_reset_at:
                return False
            for table in ("engagement", "taste_points", "taste_arms"):
                conn.execute(f"delete from {table} where reader_id = %s", (reader.id,))
            with conn.cursor() as cur:
                cur.executemany("insert into engagement (reader_id, article_id, e, parts) values (%s, %s, %s, %s::jsonb)",
                                [(reader.id, a, round(g.e, 3), _json(g.parts)) for a, g in scored.items()])
                cur.executemany("insert into taste_points (reader_id, kind, k, vec, weight) values (%s, %s, %s, %s::real[], %s)",
                                [(reader.id, kind, k, np.asarray(v, dtype=np.float32).tolist(), w) for kind, k, v, w in points])
                cur.executemany("insert into taste_arms (reader_id, kind, key, alpha, beta) values (%s, %s, %s, %s, %s)",
                                [(reader.id, *row) for row in arms])
        return True

    def save_feed(self, reader_id: str, feed_date: date, cards: list[Card], leans: list[str], yesterday: dict) -> None:
        with self.store._lock, self.store.conn.transaction(), self.store.conn.cursor() as cur:
            cur.executemany("insert into feed_items (reader_id, feed_date, position, article_id, slot, score, why)"
                            " values (%s, %s, %s, %s, %s, %s, %s::jsonb)",
                            [(reader_id, feed_date, c.position, c.article_id, c.slot, round(c.score, 4), _json(c.why))
                             for c in cards])
            cur.execute("insert into feed_notes (reader_id, feed_date, leans_toward, yesterday) values (%s, %s, %s, %s::jsonb)"
                        " on conflict (reader_id, feed_date) do update set leans_toward = excluded.leans_toward,"
                        " yesterday = excluded.yesterday", (reader_id, feed_date, leans, _json(yesterday)))

    def openings(self, reader_id: str) -> list[Opening]:
        """Every reading, with its end as the server knows it: closed_at, else the last time the phone reported it."""
        return [Opening(*r) for r in self._exec(
            "select article_id, opened_at, greatest(coalesce(closed_at, last_seen_at), opened_at), active_ms, max_depth from reads"
            " where reader_id = %s order by opened_at", (reader_id,)).fetchall()]

    def save_days(self, reader_id: str, rows: list[Day]) -> None:
        with self.store._lock, self.store.conn.transaction(), self.store.conn.cursor() as cur:
            cur.executemany("insert into reading_days (reader_id, feed_date, shown, looked, attention, pace_wpm, counted)"
                            " values (%s, %s, %s, %s, %s, %s, %s) on conflict (reader_id, feed_date) do update set"
                            " shown = excluded.shown, looked = excluded.looked, attention = excluded.attention,"
                            " pace_wpm = excluded.pace_wpm, counted = excluded.counted, computed_at = now()",
                            [(reader_id, d.feed_date, d.shown, d.looked, d.attention, d.pace_wpm, d.counted) for d in rows])

    def drop_old_snapshots(self) -> int:
        return self._exec("delete from taste_snapshots where taken_at < now() - interval '7 days'").rowcount


def _json(value) -> str:
    return json.dumps(value, ensure_ascii=False)
