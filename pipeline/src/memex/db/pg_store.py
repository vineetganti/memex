"""The shared pool on Postgres: Supabase in production, a throwaway local database in tests. Same methods as the SQLite
Store (db/store.py), so daily.py runs on either; open_store() picks this one when DATABASE_URL is set. The tables come
from supabase/migrations (db/migrate.py applies them).

Every write is one upsert in autocommit mode, so repeating a write after a dropped connection does no harm.

Called by: db/store.py (open_store), cli.py (migrate, import) and the Postgres tests."""
import threading
from datetime import datetime, timezone
from urllib.parse import urlsplit

import psycopg

from memex.schemas import Grade

ARTICLE_SELECT = ("url_key, doc_id, source_id, url, host, title, published_at, graded_at, domain, topics, category, type, quality,"
                  " confidence, is_promotional, breakthrough, open_source, highlight_note, summary, why, unverified_numbers, state,"
                  " reason, via")


def connect(url: str) -> psycopg.Connection:
    """Autocommit; no server-side prepared statements, which a transaction-mode pooler would break."""
    return psycopg.connect(url, autocommit=True, connect_timeout=20, prepare_threshold=None)


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value else None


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
                     reason: str | None, via: str) -> None:
        """One graded article: state 'admitted' (in the pool) or 'rejected' (reason says why). via says how it was found.
        A later grade of the same URL replaces the earlier one."""
        row = {"url_key": url_key, "doc_id": grade.doc_id, "source_id": grade.source, "url": grade.url,
               "host": urlsplit(grade.url).netloc, "title": grade.title,
               "published_at": datetime.fromisoformat(published) if published else None,
               "graded_at": datetime.now(timezone.utc), "domain": grade.domain, "topics": list(grade.topics),
               "category": grade.category, "type": grade.type, "quality": grade.quality, "confidence": grade.confidence,
               "is_promotional": grade.is_promotional, "breakthrough": grade.breakthrough, "open_source": grade.open_source,
               "highlight_note": grade.highlight_note, "summary": grade.summary_2_lines, "why": grade.why_it_matters,
               "unverified_numbers": list(unverified), "state": state, "reason": reason, "via": via}
        cols = list(row)
        self._exec(f"insert into articles ({', '.join(cols)}) values ({', '.join(['%s'] * len(cols))}) on conflict (url_key)"
                   f" do update set {', '.join(f'{c} = excluded.{c}' for c in cols if c != 'url_key')}", tuple(row.values()))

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
