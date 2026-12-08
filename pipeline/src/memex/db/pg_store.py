"""The shared pool on Postgres: Supabase in production, a throwaway local database in tests. Same methods as the SQLite
Store (db/store.py), so daily.py runs on either; open_store() picks this one when DATABASE_URL is set. The tables come
from supabase/migrations (db/migrate.py applies them).

Every write is one upsert in autocommit mode, so repeating a write after a dropped connection does no harm.

Called by: db/store.py (open_store), cli.py (migrate, import) and the Postgres tests."""
import json
import threading
from datetime import datetime, timezone
from urllib.parse import urlsplit

import numpy as np
import psycopg

from memex.config import database_url_problem
from memex.db.store import SOURCE_FIELDS
from memex.schemas import Grade

ARTICLE_SELECT = ("url_key, doc_id, source_id, url, host, title, published_at, graded_at, domain, topics, category, type, quality,"
                  " confidence, is_promotional, breakthrough, open_source, highlight_note, summary, why, unverified_numbers, state,"
                  " reason, via, word_count")
VECTORS = ("title_vec", "embedding")
KEPT = VECTORS + ("word_count",)  # a later grade that does not bring these keeps the stored ones


def connect(url: str) -> psycopg.Connection:
    """Autocommit; no server-side prepared statements, which a transaction-mode pooler would break."""
    if problem := database_url_problem(url):  # psycopg's own error would read the string as key=value options
        raise ValueError(f"DATABASE_URL is not usable: {problem}")
    return psycopg.connect(url, autocommit=True, connect_timeout=20, prepare_threshold=None)


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value else None


def _floats(vector: np.ndarray | None) -> list[float] | None:
    """A vector as a list of numbers, sent as real[]; the assignment to a vector(384) column converts it (and checks
    its length)."""
    return None if vector is None else np.asarray(vector, dtype=np.float32).tolist()


class PgStore:
    def __init__(self, url: str):
        self.url = url
        self._lock = threading.RLock()  # one connection, used by one thread at a time
        self.conn = connect(url)

    def close(self) -> None:
        self.conn.close()

    def _exec(self, sql: str, params: tuple = ()) -> psycopg.Cursor:
        """Run one statement. If the connection was lost (a long run, a pooler restart), reconnect once and retry."""
        with self._lock:
            try:
                return self.conn.execute(sql, params)
            except psycopg.OperationalError:
                if not (self.conn.broken or self.conn.closed):
                    raise
                self.conn = connect(self.url)
                return self.conn.execute(sql, params)

    def page_state(self, url_key: str) -> dict | None:
        """What was last seen of a watched page: the sitemap lastmod (ISO) and a hash of its extracted text."""
        row = self._exec("select lastmod, text_hash from page_state where url_key = %s", (url_key,)).fetchone()
        return {"lastmod": row[0], "text_hash": row[1]} if row else None

    def set_page_state(self, url_key: str, lastmod: str | None, text_hash: str | None) -> None:
        self._exec("insert into page_state (url_key, lastmod, text_hash) values (%s, %s, %s) on conflict (url_key) do update"
                   " set lastmod = excluded.lastmod, text_hash = coalesce(excluded.text_hash, page_state.text_hash), checked_at = now()",
                   (url_key, lastmod, text_hash or None))  # no hash given: keep the old one

    def http_validators(self, url: str) -> tuple[str | None, str | None]:
        row = self._exec("select etag, last_modified from http_validators where url = %s", (url,)).fetchone()
        return (row[0], row[1]) if row else (None, None)

    def set_http_validators(self, url: str, etag: str | None, last_modified: str | None) -> None:
        self._exec("insert into http_validators (url, etag, last_modified) values (%s, %s, %s) on conflict (url) do update"
                   " set etag = excluded.etag, last_modified = excluded.last_modified", (url, etag, last_modified))

    def seen(self, url_key: str) -> bool:
        return self._exec("select 1 from seen_urls where url_key = %s", (url_key,)).fetchone() is not None

    def mark_seen(self, url_key: str, source_id: str, url: str, title: str, outcome: str) -> None:
        self._exec("insert into seen_urls (url_key, source_id, url, title, outcome) values (%s, %s, %s, %s, %s)"
                   " on conflict (url_key) do update set source_id = excluded.source_id, url = excluded.url,"
                   " title = excluded.title, outcome = excluded.outcome", (url_key, source_id, url, title, outcome))

    def save_article(self, *, url_key: str, grade: Grade, published: str | None, unverified: list[str], state: str,
                     reason: str | None, via: str, title_vec: np.ndarray | None = None,
                     embedding: np.ndarray | None = None, word_count: int | None = None) -> None:
        """One graded article: state 'admitted' (in the pool) or 'rejected' (reason says why). via says how it was found.
        A later grade of the same URL replaces the earlier one, keeping the vectors and word count it does not bring."""
        row = {"url_key": url_key, "doc_id": grade.doc_id, "source_id": grade.source, "url": grade.url,
               "host": urlsplit(grade.url).netloc, "title": grade.title,
               "published_at": datetime.fromisoformat(published) if published else None,
               "graded_at": datetime.now(timezone.utc), "domain": grade.domain, "topics": list(grade.topics),
               "category": grade.category, "type": grade.type, "quality": grade.quality, "confidence": grade.confidence,
               "is_promotional": grade.is_promotional, "breakthrough": grade.breakthrough, "open_source": grade.open_source,
               "highlight_note": grade.highlight_note, "summary": grade.summary_2_lines, "why": grade.why_it_matters,
               "unverified_numbers": list(unverified), "state": state, "reason": reason, "via": via,
               "title_vec": _floats(title_vec), "embedding": _floats(embedding), "word_count": word_count}
        cols = list(row)
        values = ", ".join("%s::real[]" if c in VECTORS else "%s" for c in cols)
        updates = ", ".join(f"{c} = coalesce(excluded.{c}, articles.{c})" if c in KEPT else f"{c} = excluded.{c}"
                            for c in cols if c != "url_key")
        self._exec(f"insert into articles ({', '.join(cols)}) values ({values}) on conflict (url_key) do update set {updates}",
                   tuple(row.values()))

    def articles(self, *, state: str | None = None) -> list[dict]:
        """Stored articles in the order they were graded (pending ones first), with the same keys as the SQLite Store."""
        where, args = ("where state = %s", (state,)) if state else ("", ())
        cur = self._exec(f"select {ARTICLE_SELECT} from articles {where} order by graded_at nulls first, id", args)
        cols = [c.name for c in cur.description]
        rows = []
        for values in cur.fetchall():
            r = dict(zip(cols, values, strict=True))
            r["published"] = _iso(r.pop("published_at"))
            r["graded_at"] = _iso(r["graded_at"])
            rows.append(r)
        return rows

    def title_index(self) -> tuple[list[str], list[str], np.ndarray]:
        """Url keys, titles and title vectors of every article that has one, for the near-duplicate check."""
        rows = self._exec("select url_key, title, title_vec::real[] from articles where title_vec is not null order by id").fetchall()
        return [r[0] for r in rows], [r[1] for r in rows], np.array([r[2] for r in rows], dtype=np.float32)

    def titles_without_vectors(self) -> list[tuple[str, str]]:
        return self._exec("select url_key, title from articles where title_vec is null order by id").fetchall()

    def set_title_vectors(self, rows: list[tuple[str, np.ndarray]]) -> None:
        """One round trip for all of them: the old pipeline's articles arrive in the hundreds."""
        if rows:
            self._exec("update articles a set title_vec = v.vec::real[]::extensions.vector from"
                       " unnest(%s::text[], %s::text[]) as v(url_key, vec) where a.url_key = v.url_key",
                       ([k for k, _ in rows], ["{" + ",".join(map(str, _floats(v))) + "}" for _, v in rows]))

    SOURCE_COLUMNS = "id, name, url, host, kind, feed, origin, state, found_on, note, added_at, reviewed_at"

    def add_sources(self, rows: list[dict]) -> int:
        """Insert the sources not known yet (by id); a known one is left as it is. Returns how many were new."""
        added = 0
        for r in rows:
            added += self._exec(
                "insert into sources (id, name, url, host, kind, feed, origin, state, found_on, note)"
                " values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s) on conflict (id) do nothing",
                (r["id"], r["name"], r["url"], r["host"], r["kind"], r["feed"], r["origin"], r["state"], r.get("found_on"),
                 r.get("note", ""))).rowcount
        return added

    def sources(self, *, origin: str | None = None, states: tuple[str, ...] | None = None) -> list[dict]:
        where, args = [], []
        if origin:
            where.append("origin = %s")
            args.append(origin)
        if states:
            where.append("state = any(%s)")
            args.append(list(states))
        cur = self._exec(f"select {self.SOURCE_COLUMNS} from sources {'where ' + ' and '.join(where) if where else ''}"
                         " order by added_at, id", tuple(args))
        cols = [c.name for c in cur.description]
        rows = [dict(zip(cols, values, strict=True)) for values in cur.fetchall()]
        for r in rows:
            r["added_at"], r["reviewed_at"] = _iso(r["added_at"]), _iso(r["reviewed_at"])
        return rows

    def set_source_state(self, source_id: str, state: str, note: str) -> None:
        self._exec("update sources set state = %s, note = %s, reviewed_at = now() where id = %s", (state, note, source_id))

    def source_stats(self) -> dict[str, dict]:
        """Per source id: articles graded and admitted, the newest published date (ISO text, or None), the urls handled and
        how many of those were paywalled, blocked or disallowed."""
        stats = {r[0]: {"graded": r[1], "admitted": r[2], "newest": _iso(r[3]), "handled": 0, "unreadable": 0}
                 for r in self._exec("select source_id, count(*), count(*) filter (where state = 'admitted'), max(published_at)"
                                     " from articles where state in ('admitted', 'rejected') group by source_id").fetchall()}
        for sid, handled, unreadable in self._exec(
                "select source_id, count(*), count(*) filter (where outcome in ('skipped:paywalled', 'skipped:blocked',"
                " 'skipped:robots')) from seen_urls group by source_id").fetchall():
            stats.setdefault(sid, {"graded": 0, "admitted": 0, "newest": None})
            stats[sid].update(handled=handled, unreadable=unreadable)
        return stats

    def pending_articles(self, limit: int) -> list[dict]:
        """Articles still to be graded (the old pipeline's), the ones the owner rated first (best rating first), then the
        newest. Keys: url_key, source_id, url, title, published, rating."""
        cur = self._exec("select a.url_key, a.source_id, a.url, a.title, a.published_at, r.rating from articles a"
                         " left join legacy_ratings r on r.url_key = a.url_key where a.state = 'pending'"
                         " order by r.rating is null, r.rating desc, a.published_at desc nulls last, a.id limit %s", (limit,))
        cols = [c.name for c in cur.description]
        rows = [dict(zip(cols, values, strict=True)) for values in cur.fetchall()]
        for r in rows:
            r["published"] = _iso(r.pop("published_at"))
        return rows

    def set_article_state(self, url_key: str, state: str, reason: str) -> None:
        """For an article that cannot be graded (its page is gone or paywalled): kept, with the reason, never retried."""
        self._exec("update articles set state = %s, reason = %s where url_key = %s", (state, reason, url_key))

    def save_run(self, *, started_at: str, ok: bool, summary: dict) -> None:
        self._exec("insert into runs (started_at, ok, summary) values (%s, %s, %s::jsonb)",
                   (datetime.fromisoformat(started_at), ok, json.dumps(summary)))

    def update_source(self, source_id: str, fields: dict) -> None:
        """Change a source's description (name, url, host, kind, feed, state, note), as the registry now has it."""
        cols = [c for c in fields if c in SOURCE_FIELDS]
        self._exec(f"update sources set {', '.join(f'{c} = %s' for c in cols)} where id = %s",
                   tuple(fields[c] for c in cols) + (source_id,))
