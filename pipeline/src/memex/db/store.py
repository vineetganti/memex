"""SQLite store for unit tests and local runs: which URLs were already handled, the graded items, and what was last seen
of watched pages and feeds."""
import json
import sqlite3
import threading
import time
from pathlib import Path

from memex.config import settings

SCHEMA = """
CREATE TABLE IF NOT EXISTS seen_documents (
    url_key TEXT PRIMARY KEY, source_id TEXT, url TEXT, title TEXT, first_seen TEXT, outcome TEXT);
CREATE TABLE IF NOT EXISTS items (
    doc_id TEXT PRIMARY KEY, url_key TEXT, source_id TEXT, feed TEXT, section TEXT, title TEXT, url TEXT,
    published TEXT, relevance INTEGER, type TEXT, summary TEXT, why TEXT, topics TEXT, confidence TEXT,
    is_promotional INTEGER, unverified_numbers TEXT, triaged_at TEXT, status TEXT DEFAULT 'pending',
    breakthrough INTEGER DEFAULT 0, open_source INTEGER DEFAULT 0, highlight_note TEXT DEFAULT '', category TEXT DEFAULT '');
CREATE TABLE IF NOT EXISTS page_state (
    url_key TEXT PRIMARY KEY, lastmod TEXT, text_hash TEXT, checked_at TEXT);
CREATE TABLE IF NOT EXISTS http_validators (
    url TEXT PRIMARY KEY, etag TEXT, last_modified TEXT);
"""
ITEM_COLUMNS = ("url_key, doc_id, source_id, section, title, url, published, relevance, type, summary, why, topics, confidence,"
                " is_promotional, unverified_numbers, breakthrough, open_source, highlight_note, category")


class Store:
    def __init__(self, path: Path | None = None):
        path = path or settings.db_path
        path.parent.mkdir(parents=True, exist_ok=True)
        # Usable from any thread; writes are serialised by a lock.
        self.db = sqlite3.connect(path, check_same_thread=False)
        self._lock = threading.RLock()
        self.db.executescript(SCHEMA)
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

    def save_item(self, *, url_key: str, feed: str, section: str, published: str | None, item, unverified: list[str]) -> None:
        self.db.execute(
            "INSERT OR REPLACE INTO items (doc_id, url_key, source_id, feed, section, title, url, published, relevance, type, summary, why,"
            " topics, confidence, is_promotional, unverified_numbers, triaged_at, breakthrough, open_source, highlight_note, category)"
            " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (item.doc_id, url_key, item.source, feed, section, item.title, item.url, published, item.relevance, item.type,
             item.summary_2_lines, item.why_it_matters, json.dumps(item.topics), item.confidence, int(item.is_promotional),
             json.dumps(unverified), time.strftime("%Y-%m-%dT%H:%M:%S"), int(item.breakthrough), int(item.open_source), item.highlight_note, item.category),
        )
        self.db.commit()

    def items(self, feed: str, since_iso: str) -> list[dict]:
        """Stored items for a feed whose date (published, else graded) is on or after `since_iso`.
        An archive item (an old post resurfaced from a dormant blog) is dated by when it was picked, not when it was written;
        `published` is still returned."""
        shown = "CASE WHEN section = 'archive' THEN triaged_at ELSE COALESCE(published, triaged_at) END"
        cur = self.db.execute(
            f"SELECT {ITEM_COLUMNS} FROM items WHERE feed = ? AND {shown} >= ? ORDER BY {shown}",
            (feed, since_iso),
        )
        cols = [c[0] for c in cur.description]
        return [dict(zip(cols, row)) for row in cur.fetchall()]
