"""Imports the old pipeline's SQLite database (the website-era Memex, before this repo) into the Postgres pool, once.

What comes over:
- every article it collected, as 'pending': graded again with today's prompt by the daily job, a few a day;
- the owner's ratings (1 skip, 3 good, 5 top learning), which seed the first taste profile;
- every url it handled, so nothing is fetched or graded twice;
- its page and feed caches, so the first run makes conditional requests.

The old database is opened read-only. Running the import again adds nothing: every insert skips rows that exist.

Called by: cli.py (`memex import OLD_DB`)."""
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit

import psycopg

OLD_TABLES = ("items", "labels", "seen_documents", "page_state", "http_validators")


def _ts(value: str | None) -> datetime | None:
    """The old pipeline wrote ISO timestamps; those without a zone were in this computer's local time."""
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(value)
    except ValueError:
        return None
    return dt if dt.tzinfo else dt.astimezone()


def read_old(old_db: Path) -> dict[str, list[tuple]]:
    """The rows to import from the old database, which is opened read-only."""
    old = sqlite3.connect(f"file:{old_db.resolve().as_posix()}?mode=ro", uri=True)
    try:
        have = {row[0] for row in old.execute("select name from sqlite_master where type = 'table'")}
        missing = [t for t in OLD_TABLES if t not in have]
        if missing:
            raise ValueError(f"not the old pipeline's database: it has no {', '.join(missing)} table")
        return {
            "items": old.execute("select url_key, doc_id, source_id, url, title, published from items where url <> ''").fetchall(),
            "ratings": old.execute("select url_key, rating, labeled_at from labels where rating in (1, 3, 5)").fetchall(),
            "seen": old.execute("select url_key, source_id, url, title, first_seen, outcome from seen_documents").fetchall(),
            "pages": old.execute("select url_key, lastmod, text_hash, checked_at from page_state").fetchall(),
            "validators": old.execute("select url, etag, last_modified from http_validators").fetchall(),
        }
    finally:
        old.close()


def import_legacy(old_db: Path, conn: psycopg.Connection) -> list[tuple[str, int, int]]:
    """Copy the old database into the pool in one transaction. Returns (table, rows found, rows added) per table."""
    old = read_old(old_db)
    now = datetime.now(timezone.utc)
    item_keys = {row[0] for row in old["items"]}
    plan = [
        ("articles", ("url_key", "doc_id", "source_id", "url", "host", "title", "published_at", "state", "via"),
         [(k, d, s or "legacy", u, urlsplit(u).netloc, t or u, _ts(p), "pending", "legacy") for k, d, s, u, t, p in old["items"]]),
        ("legacy_ratings", ("url_key", "rating", "rated_at"),
         [(k, r, _ts(at)) for k, r, at in old["ratings"] if k in item_keys]),
        ("seen_urls", ("url_key", "source_id", "url", "title", "first_seen", "outcome"),
         [(k, s, u, t, _ts(f) or now, o) for k, s, u, t, f, o in old["seen"]]),
        ("page_state", ("url_key", "lastmod", "text_hash", "checked_at"),
         [(k, m, h, _ts(c) or now) for k, m, h, c in old["pages"]]),
        ("http_validators", ("url", "etag", "last_modified"), old["validators"]),
    ]
    report = []
    with conn.transaction():
        for table, cols, rows in plan:
            before = conn.execute(f"select count(*) from {table}").fetchone()[0]
            if rows:
                with conn.cursor() as cur:
                    cur.executemany(f"insert into {table} ({', '.join(cols)}) values ({', '.join(['%s'] * len(cols))})"
                                    " on conflict do nothing", rows)
            after = conn.execute(f"select count(*) from {table}").fetchone()[0]
            report.append((table, len(rows), after - before))
    return report
