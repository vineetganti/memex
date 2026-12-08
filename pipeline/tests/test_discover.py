"""The sources table and discovery (sources/discover.py): a feed is found from an article's page, a site joins on probation
within the weekly limits, the weekly review retires the quiet or unreadable, and the daily run reads what was found.
Both stores (SQLite and Postgres) behave the same."""
from datetime import UTC, datetime, timedelta

import httpx

from memex.daily import run_feed, url_key
from memex.db.store import Store
from memex.sources import discover
from memex.sources.registry import SOURCES
from memex.sources.rss import FeedEntry
from tests.test_daily import entry, fake_grade
from tests.test_store_contract import grade

NOW = datetime(2026, 12, 8, 12, tzinfo=UTC)
PAGE = ('<html><head><link rel="alternate" type="application/rss+xml" title="Notes" href="/feed.xml">'
        '<link rel="alternate" type="application/atom+xml" href="http://plain.dev/atom"></head><body>post</body></html>')


def site(pages: dict[str, tuple[int, str]]) -> httpx.Client:
    def handler(request: httpx.Request) -> httpx.Response:
        status, body = pages.get(str(request.url), (404, ""))
        if request.url.path == "/robots.txt" and str(request.url) not in pages:
            return httpx.Response(200, text="User-agent: *\nAllow: /")
        return httpx.Response(status, text=body)
    return httpx.Client(transport=httpx.MockTransport(handler), follow_redirects=True)


def feed_with_entries(url: str) -> list[FeedEntry]:
    return [entry("a")]


def admitted(store, url, source_id="hn", quality=4, **kw):
    store.save_article(url_key=url_key(url), grade=grade(url=url, quality=quality, source=source_id, doc_id=url), published="2026-12-01T00:00:00+00:00",
                       unverified=[], state="admitted", reason=None, via=source_id, **kw)


def test_the_registry_seeds_the_table_once(store):
    first = discover.sync_registry(store)
    assert first > 100 and discover.sync_registry(store) == 0
    rows = {r["id"]: r for r in store.sources()}
    assert rows["hn"]["state"] == "active" and rows["hn"]["origin"] == "seed" and rows["sebi"]["kind"] == "rss"
    assert rows["rbi-notifications"]["state"] == "blocked" and "tldr" not in rows  # parked: recorded as blocked; email: never


def test_a_seed_row_the_registry_changed_is_updated(store, monkeypatch):
    discover.sync_registry(store)
    rows = discover.registry_rows()
    moved = next(r for r in rows if r["id"] == "hn") | {"url": "https://hn.example/new", "host": "hn.example", "state": "blocked"}
    monkeypatch.setattr(discover, "registry_rows", lambda: [moved if r["id"] == "hn" else r for r in rows])
    assert discover.sync_registry(store) == 0
    hn = next(r for r in store.sources() if r["id"] == "hn")
    assert (hn["url"], hn["host"], hn["state"]) == ("https://hn.example/new", "hn.example", "blocked")


def test_a_feed_is_found_from_the_alternate_link_and_must_read(tmp_path):
    client = site({"https://plain.dev/post": (200, PAGE)})
    found = discover.find_feed("https://plain.dev/post", client, {}, feed_with_entries)
    assert found == {"url": "https://plain.dev/feed.xml", "title": "Notes"}  # the http feed is skipped: https only
    assert discover.find_feed("https://plain.dev/post", client, {}, lambda u: []) is None  # nothing to read
    assert discover.find_feed("https://plain.dev/missing", client, {}, feed_with_entries) is None
    closed = site({"https://plain.dev/robots.txt": (200, "User-agent: *\nDisallow: /"), "https://plain.dev/post": (200, PAGE)})
    assert discover.find_feed("https://plain.dev/post", closed, {}, feed_with_entries) is None  # robots.txt is respected


def test_discovery_adds_a_probation_source_for_a_new_site_only(store):
    admitted(store, "https://plain.dev/post")                      # a new site: found
    admitted(store, "https://github.com/x/y")                      # not a blog
    admitted(store, "https://www.postgresql.org/docs/x", "hn")     # covered by no source, no feed on its page
    admitted(store, "https://netflixtechblog.com/a", "hn")         # covered by a registry source
    admitted(store, "https://low.dev/p", "hn", quality=3)          # graded too low to follow
    admitted(store, "https://seedpost.dev/p", "a-seed-feed")       # not brought in by a hub
    client = site({"https://plain.dev/post": (200, PAGE), "https://www.postgresql.org/docs/x": (200, "<html></html>")})
    added = discover.discover(store, now=NOW, client=client, read=feed_with_entries)
    assert [(r["id"], r["state"], r["url"]) for r in added] == [("plain-dev", "probation", "https://plain.dev/feed.xml")]
    assert [s.id for s in discover.discovered_sources(store)] == ["plain-dev"]
    assert discover.discover(store, now=NOW, client=client, read=feed_with_entries) == []  # known now


def test_new_sources_are_limited_to_ten_a_week_and_five_a_run(store):
    for n in range(12):
        admitted(store, f"https://site{n}.dev/p")
    client = site({f"https://site{n}.dev/p": (200, PAGE.replace("/feed.xml", f"https://site{n}.dev/feed")) for n in range(12)})
    assert len(discover.discover(store, now=NOW, client=client, read=feed_with_entries)) == 5
    assert len(discover.discover(store, now=NOW, client=client, read=feed_with_entries)) == 5
    assert discover.discover(store, now=NOW, client=client, read=feed_with_entries) == []  # ten this week
    later = discover.discover(store, now=NOW + timedelta(days=8), client=client, read=feed_with_entries)
    assert len(later) == 2


def test_the_review_retires_quiet_and_unreadable_sources_and_keeps_the_good(store):
    rows = [{"id": s, "name": s, "url": f"https://{s}.dev/feed", "host": f"{s}.dev", "kind": "rss", "feed": "discovered",
             "origin": "discovered", "state": "probation"} for s in ("good", "weak", "paywalled", "silent")]
    store.add_sources(rows + [{**rows[0], "id": "seedlike", "origin": "seed", "state": "active"}])
    for n in range(12):
        admitted(store, f"https://good.dev/{n}", "good")
        store.save_article(url_key=url_key(f"https://weak.dev/{n}"), grade=grade(url=f"https://weak.dev/{n}", quality=2, source="weak"),
                           published="2026-12-01T00:00:00+00:00", unverified=[], state="rejected" if n else "admitted", reason="low_quality" if n else None, via="seed")
        store.mark_seen(url_key(f"https://paywalled.dev/{n}"), "paywalled", f"https://paywalled.dev/{n}", "t", "skipped:paywalled")
    today = datetime.now(UTC)  # the store stamps when a source was added with the real clock
    first = {c[0]: (c[1], c[2]) for c in discover.review(store, today)}
    assert set(first) == {"weak", "paywalled"}  # good and silent are fine today
    assert first["weak"] == ("dormant", "1 of 12 articles admitted")
    assert first["paywalled"][0] == "blocked" and first["paywalled"][1].startswith("12 of 12 urls")
    assert discover.review(store, today) == []  # the review is a pass over what is still read
    later = {c[0]: c[2] for c in discover.review(store, today + timedelta(days=120))}
    assert later["silent"].startswith("nothing newer than") and later["good"].startswith("nothing newer than 2026-12-01")
    assert store.sources(origin="seed")[0]["state"] == "active"  # seed sources are never touched
    assert discover.discovered_sources(store) == []


def test_the_daily_run_reads_the_discovered_feed(tmp_path):
    store = Store(tmp_path / "t.sqlite")
    store.add_sources([{"id": "plain-dev", "name": "Notes", "url": "https://plain.dev/feed.xml", "host": "plain.dev", "kind": "rss",
                        "feed": "discovered", "origin": "discovered", "state": "probation"},
                       {"id": "gone", "name": "Gone", "url": "https://gone.dev/feed", "host": "gone.dev", "kind": "rss",
                        "feed": "discovered", "origin": "discovered", "state": "dormant"}])
    from tests.test_daily import NOW as RUN_NOW
    rep = run_feed("discovered", store=store, now=RUN_NOW, fetch=lambda u: {"https://plain.dev/feed.xml": [entry("p1", host="plain.dev")]}[u],
                   grade=fake_grade(), log=lambda m: None)
    assert [f.source.id for f in rep.items] == ["plain-dev"]


def test_seed_ids_never_collide_with_a_discovered_slug():
    assert discover.slug("www.Plain-Dev.com") == "www-plain-dev-com"
    assert len({s.id for s in SOURCES}) == len(SOURCES)
