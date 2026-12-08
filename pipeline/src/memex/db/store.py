"""SQLite store for unit tests and local runs: which URLs were already handled, the graded articles (admitted to the pool
or rejected, with why), and what was last seen of watched pages and feeds.

The shared pool lives in Postgres instead (db/pg_store.py, same methods). open_store() picks one: Postgres when
DATABASE_URL is set, this file otherwise."""
import json
import sqlite3
import threading
import time
from pathlib import Path
from typing import Protocol
from urllib.parse import urlsplit

import numpy as np

from memex.config import settings
from memex.schemas import Grade


class PoolStore(Protocol):
    """What the pipeline needs from a store. Store (SQLite) and PgStore (Postgres) both provide it, and
    tests/test_store_contract.py checks they behave the same."""

    def page_state(self, url_key: str) -> dict | None: ...
    def set_page_state(self, url_key: str, lastmod: str | None, text_hash: str | None) -> None: ...
    def http_validators(self, url: str) -> tuple[str | None, str | None]: ...
    def set_http_validators(self, url: str, etag: str | None, last_modified: str | None) -> None: ...
    def seen(self, url_key: str) -> bool: ...
    def mark_seen(self, url_key: str, source_id: str, url: str, title: str, outcome: str) -> None: ...
    def save_article(self, *, url_key: str, grade: Grade, published: str | None, unverified: list[str], state: str,
                     reason: str | None, via: str, title_vec: np.ndarray | None = None,
                     embedding: np.ndarray | None = None, word_count: int | None = None) -> None: ...
    def articles(self, *, state: str | None = None) -> list[dict]: ...
    def title_index(self) -> tuple[list[str], list[str], np.ndarray]: ...
    def titles_without_vectors(self) -> list[tuple[str, str]]: ...
    def set_title_vectors(self, rows: list[tuple[str, np.ndarray]]) -> None: ...
    def add_sources(self, rows: list[dict]) -> int: ...
    def sources(self, *, origin: str | None = None, states: tuple[str, ...] | None = None) -> list[dict]: ...
    def set_source_state(self, source_id: str, state: str, note: str) -> None: ...
    def source_stats(self) -> dict[str, dict]: ...
    def update_source(self, source_id: str, fields: dict) -> None: ...
    def pending_articles(self, limit: int) -> list[dict]: ...
    def set_article_state(self, url_key: str, state: str, reason: str) -> None: ...
    def save_run(self, *, started_at: str, ok: bool, summary: dict) -> None: ...


def open_store() -> PoolStore:
    """The shared Postgres pool when DATABASE_URL is set, otherwise the local SQLite file."""
    if settings.database_url:
        from memex.db.pg_store import PgStore  # imported here so the SQLite path never loads the Postgres driver

        return PgStore(settings.database_url)
    return Store()

SCHEMA = """
CREATE TABLE IF NOT EXISTS seen_documents (
    url_key TEXT PRIMARY KEY, source_id TEXT, url TEXT, title TEXT, first_seen TEXT, outcome TEXT);
CREATE TABLE IF NOT EXISTS articles (
    url_key TEXT PRIMARY KEY, doc_id TEXT, source_id TEXT, url TEXT, host TEXT, title TEXT, published TEXT, graded_at TEXT,
    domain TEXT, topics TEXT, category TEXT, type TEXT, quality INTEGER, confidence TEXT, is_promotional INTEGER,
    breakthrough INTEGER, open_source INTEGER, highlight_note TEXT, summary TEXT, why TEXT, unverified_numbers TEXT,
    state TEXT, reason TEXT, via TEXT, title_vec BLOB, embedding BLOB, word_count INTEGER);
CREATE TABLE IF NOT EXISTS page_state (
    url_key TEXT PRIMARY KEY, lastmod TEXT, text_hash TEXT, checked_at TEXT);
CREATE TABLE IF NOT EXISTS http_validators (
    url TEXT PRIMARY KEY, etag TEXT, last_modified TEXT);
CREATE TABLE IF NOT EXISTS sources (
    id TEXT PRIMARY KEY, name TEXT, url TEXT, host TEXT, kind TEXT, feed TEXT, origin TEXT, state TEXT, found_on TEXT,
    note TEXT NOT NULL DEFAULT '', added_at TEXT, reviewed_at TEXT);
CREATE TABLE IF NOT EXISTS legacy_ratings (
    url_key TEXT PRIMARY KEY, rating INTEGER NOT NULL, rated_at TEXT);
CREATE TABLE IF NOT EXISTS runs (
    id INTEGER PRIMARY KEY, started_at TEXT NOT NULL, finished_at TEXT NOT NULL, ok INTEGER NOT NULL, summary TEXT NOT NULL);
"""
ARTICLE_COLUMNS = ("url_key, doc_id, source_id, url, host, title, published, graded_at, domain, topics, category, type, quality,"
                   " confidence, is_promotional, breakthrough, open_source, highlight_note, summary, why, unverified_numbers, state,"
                   " reason, via, word_count")
FLAGS = ("is_promotional", "breakthrough", "open_source")
VECTORS = ("title_vec", "embedding")  # float32 bytes here; vector(384) columns in Postgres
SOURCE_FIELDS = ("name", "url", "host", "kind", "feed", "state", "note")  # what update_source may change


def _blob(vector: np.ndarray | None) -> bytes | None:
    return None if vector is None else np.asarray(vector, dtype=np.float32).tobytes()


class Store:
    def __init__(self, path: Path | None = None):
        path = path or settings.db_path
        path.parent.mkdir(parents=True, exist_ok=True)
        # Usable from any thread; writes are serialised by a lock.
        self.db = sqlite3.connect(path, check_same_thread=False)
        self._lock = threading.RLock()
        self.db.executescript(SCHEMA)
        have = {row[1] for row in self.db.execute("PRAGMA table_info(articles)")}
        for col, kind in [(v, "BLOB") for v in VECTORS] + [("word_count", "INTEGER")]:  # a file made before these columns
            if col not in have:
                self.db.execute(f"ALTER TABLE articles ADD COLUMN {col} {kind}")
        self.db.commit()

    def page_state(self, url_key: str) -> dict | None:
        """What was last seen of a watched page: the sitemap lastmod (ISO) and a hash of its extracted text."""
        row = self.db.execute("SELECT lastmod, text_hash FROM page_state WHERE url_key = ?", (url_key,)).fetchone()
        return {"lastmod": row[0], "text_hash": row[1]} if row else None

    def set_page_state(self, url_key: str, lastmod: str | None, text_hash: str | None) -> None:
        with self._lock:
            old = self.page_state(url_key) or {}
            self.db.execute("INSERT OR REPLACE INTO page_state VALUES (?, ?, ?, ?)",
                            (url_key, lastmod, text_hash or old.get("text_hash"), time.strftime("%Y-%m-%dT%H:%M:%S")))
            self.db.commit()

    def http_validators(self, url: str) -> tuple[str | None, str | None]:
        row = self.db.execute("SELECT etag, last_modified FROM http_validators WHERE url = ?", (url,)).fetchone()
        return (row[0], row[1]) if row else (None, None)

    def set_http_validators(self, url: str, etag: str | None, last_modified: str | None) -> None:
        with self._lock:
            self.db.execute("INSERT OR REPLACE INTO http_validators VALUES (?, ?, ?)", (url, etag, last_modified))
            self.db.commit()

    def seen(self, url_key: str) -> bool:
        return self.db.execute("SELECT 1 FROM seen_documents WHERE url_key = ?", (url_key,)).fetchone() is not None

    def mark_seen(self, url_key: str, source_id: str, url: str, title: str, outcome: str) -> None:
        with self._lock:
            self._mark_seen(url_key, source_id, url, title, outcome)

    def _mark_seen(self, url_key: str, source_id: str, url: str, title: str, outcome: str) -> None:
        self.db.execute(
            "INSERT OR REPLACE INTO seen_documents VALUES (?, ?, ?, ?, ?, ?)",
            (url_key, source_id, url, title, time.strftime("%Y-%m-%dT%H:%M:%S"), outcome),
        )
        self.db.commit()

    def save_article(self, *, url_key: str, grade: Grade, published: str | None, unverified: list[str], state: str,
                     reason: str | None, via: str, title_vec: np.ndarray | None = None,
                     embedding: np.ndarray | None = None, word_count: int | None = None) -> None:
        """One graded article: state 'admitted' (in the pool) or 'rejected' (reason says why). via says how it was found:
        'seed' (a feed's new post), a hub's id ('hn', 'lobsters', 'hf-papers', 'arxiv'), 'archive' (a back-dated post from a
        feed or sitemap, older than ARCHIVE_AGE_DAYS) or 'hn-evergreen' (an old, much-upvoted story). word_count is the
        length of the text that was graded. A later grade of the same URL replaces it, keeping the vectors and word count it
        does not bring."""
        row = (url_key, grade.doc_id, grade.source, grade.url, urlsplit(grade.url).netloc, grade.title, published,
               time.strftime("%Y-%m-%dT%H:%M:%S"), grade.domain, json.dumps(grade.topics), grade.category, grade.type, grade.quality,
               grade.confidence, int(grade.is_promotional), int(grade.breakthrough), int(grade.open_source), grade.highlight_note,
               grade.summary_2_lines, grade.why_it_matters, json.dumps(unverified), state, reason, via)
        with self._lock:
            old = (self.db.execute("SELECT title_vec, embedding, word_count FROM articles WHERE url_key = ?", (url_key,)).fetchone()
                   or (None, None, None))
            row += (word_count if word_count is not None else old[2],)
            vectors = (_blob(title_vec) or old[0], _blob(embedding) or old[1])
            self.db.execute(f"INSERT OR REPLACE INTO articles ({ARTICLE_COLUMNS}, {', '.join(VECTORS)})"
                            f" VALUES ({', '.join('?' * (len(row) + 2))})", row + vectors)
            self.db.commit()

    def articles(self, *, state: str | None = None) -> list[dict]:
        """Stored articles in the order they were graded; topics and unverified numbers come back as lists."""
        where, args = ("WHERE state = ?", (state,)) if state else ("", ())
        cur = self.db.execute(f"SELECT {ARTICLE_COLUMNS} FROM articles {where} ORDER BY graded_at, rowid", args)
        cols = [c[0] for c in cur.description]
        rows = [dict(zip(cols, r)) for r in cur.fetchall()]
        for r in rows:
            r["topics"], r["unverified_numbers"] = json.loads(r["topics"] or "[]"), json.loads(r["unverified_numbers"] or "[]")
            r.update({f: bool(r[f]) for f in FLAGS})
        return rows

    def title_index(self) -> tuple[list[str], list[str], np.ndarray]:
        """Url keys, titles and title vectors of every article that has one, for the near-duplicate check."""
        rows = self.db.execute("SELECT url_key, title, title_vec FROM articles WHERE title_vec IS NOT NULL ORDER BY rowid").fetchall()
        vectors = np.array([np.frombuffer(r[2], dtype=np.float32) for r in rows], dtype=np.float32)
        return [r[0] for r in rows], [r[1] for r in rows], vectors

    def titles_without_vectors(self) -> list[tuple[str, str]]:
        return self.db.execute("SELECT url_key, title FROM articles WHERE title_vec IS NULL ORDER BY rowid").fetchall()

    def set_title_vectors(self, rows: list[tuple[str, np.ndarray]]) -> None:
        with self._lock:
            self.db.executemany("UPDATE articles SET title_vec = ? WHERE url_key = ?", [(_blob(v), k) for k, v in rows])
            self.db.commit()

    SOURCE_COLUMNS = "id, name, url, host, kind, feed, origin, state, found_on, note, added_at, reviewed_at"

    def add_sources(self, rows: list[dict]) -> int:
        """Insert the sources not known yet (by id); a known one is left as it is. Returns how many were new."""
        with self._lock:
            added = 0
            for r in rows:
                cur = self.db.execute(
                    "INSERT OR IGNORE INTO sources (id, name, url, host, kind, feed, origin, state, found_on, note, added_at)"
                    " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (r["id"], r["name"], r["url"], r["host"], r["kind"], r["feed"], r["origin"], r["state"], r.get("found_on"),
                     r.get("note", ""), time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime())))
                added += cur.rowcount
            self.db.commit()
            return added

    def sources(self, *, origin: str | None = None, states: tuple[str, ...] | None = None) -> list[dict]:
        where, args = [], []
        if origin:
            where.append("origin = ?")
            args.append(origin)
        if states:
            where.append(f"state IN ({', '.join('?' * len(states))})")
            args += states
        cur = self.db.execute(f"SELECT {self.SOURCE_COLUMNS} FROM sources {'WHERE ' + ' AND '.join(where) if where else ''}"
                              " ORDER BY added_at, id", args)
        cols = [c[0] for c in cur.description]
        return [dict(zip(cols, r)) for r in cur.fetchall()]

    def set_source_state(self, source_id: str, state: str, note: str) -> None:
        with self._lock:
            self.db.execute("UPDATE sources SET state = ?, note = ?, reviewed_at = ? WHERE id = ?",
                            (state, note, time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime()), source_id))
            self.db.commit()

    def source_stats(self) -> dict[str, dict]:
        """Per source id: articles graded and admitted, the newest published date (ISO text, or None), the urls handled and
        how many of those were paywalled, blocked or disallowed."""
        stats = {r[0]: {"graded": r[1], "admitted": r[2] or 0, "newest": r[3], "handled": 0, "unreadable": 0}
                 for r in self.db.execute("SELECT source_id, COUNT(*), SUM(state = 'admitted'), MAX(published) FROM articles"
                                          " WHERE state IN ('admitted', 'rejected') GROUP BY source_id")}
        for sid, handled, unreadable in self.db.execute(
                "SELECT source_id, COUNT(*), SUM(outcome IN ('skipped:paywalled', 'skipped:blocked', 'skipped:robots'))"
                " FROM seen_documents GROUP BY source_id"):
            stats.setdefault(sid, {"graded": 0, "admitted": 0, "newest": None})
            stats[sid].update(handled=handled, unreadable=unreadable or 0)
        return stats

    def pending_articles(self, limit: int) -> list[dict]:
        """Articles still to be graded (the old pipeline's), the ones the owner rated first (best rating first), then the
        newest. Keys: url_key, source_id, url, title, published, rating."""
        cur = self.db.execute(
            "SELECT a.url_key, a.source_id, a.url, a.title, a.published, r.rating FROM articles a"
            " LEFT JOIN legacy_ratings r ON r.url_key = a.url_key WHERE a.state = 'pending'"
            " ORDER BY r.rating IS NULL, r.rating DESC, a.published IS NULL, a.published DESC, a.rowid LIMIT ?", (limit,))
        cols = [c[0] for c in cur.description]
        return [dict(zip(cols, r)) for r in cur.fetchall()]

    def set_article_state(self, url_key: str, state: str, reason: str) -> None:
        """For an article that cannot be graded (its page is gone or paywalled): kept, with the reason, never retried."""
        with self._lock:
            self.db.execute("UPDATE articles SET state = ?, reason = ? WHERE url_key = ?", (state, reason, url_key))
            self.db.commit()

    def save_run(self, *, started_at: str, ok: bool, summary: dict) -> None:
        with self._lock:
            self.db.execute("INSERT INTO runs (started_at, finished_at, ok, summary) VALUES (?, ?, ?, ?)",
                            (started_at, time.strftime("%Y-%m-%dT%H:%M:%S+00:00", time.gmtime()), int(ok), json.dumps(summary)))
            self.db.commit()

    def update_source(self, source_id: str, fields: dict) -> None:
        """Change a source's description (name, url, host, kind, feed, state, note), as the registry now has it."""
        cols = [c for c in fields if c in SOURCE_FIELDS]
        with self._lock:
            self.db.execute(f"UPDATE sources SET {', '.join(f'{c} = ?' for c in cols)} WHERE id = ?",
                            [fields[c] for c in cols] + [source_id])
            self.db.commit()
