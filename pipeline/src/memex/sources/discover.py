"""Sources that look after themselves: no list to maintain by hand.

- sync_registry: the registry's sources go into the `sources` table (origin 'seed', state 'active', or 'blocked' when
  the registry has parked them), and a seed row the registry has changed since (a new feed url, a parked site) is updated.
- discover: a site that a graded article came from, and that no source covers, is searched for its feed (the page's
  `<link rel="alternate">` tag) and joins on probation. Candidates are well-graded articles that hubs brought in
  (Hacker News, Lobsters), since those come from sites the registry has never listed. Limits: at most
  NEW_PER_WEEK new sources a week, MAX_SOURCES discovered in all, MAX_PER_RUN a run, with at most MAX_TRIES_PER_RUN
  sites looked at (one page fetch each, robots.txt respected).
- review: once a week it moves a discovered source to dormant when it is silent for DORMANT_DAYS or when too few of
  its articles are admitted, and to blocked when most of what it offers is paywalled or refused. A probation source
  becomes active after 3 good reads, which needs the app's reading data (phase 3); until then a probation source is
  read like an active one. Seed sources are never changed by the review.

Called by: cli.py (`memex sources`), daily.py (discovered_sources). Tests: tests/test_discover.py."""
import re
import xml.etree.ElementTree as ET
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from urllib.parse import urljoin, urlsplit

import httpx
from bs4 import BeautifulSoup

from memex.db.store import SOURCE_FIELDS, PoolStore
from memex.sources.article import USER_AGENT, _robots_ok
from memex.sources.registry import READABLE, SOURCES, Source
from memex.sources.rss import FeedEntry, fetch_entries

NEW_PER_WEEK = 10
MAX_PER_RUN = 5
MAX_TRIES_PER_RUN = 20  # pages fetched to look for a feed, per run
MAX_SOURCES = 200
MIN_QUALITY = 4  # an article must be graded this well for its site to be looked at
DORMANT_DAYS = 90
MIN_GRADED = 10  # a source is judged on its admit rate only after this many articles
MIN_ADMIT_RATE = 0.2
MAX_UNREADABLE_RATE = 0.8  # of the urls handled, the share that were paywalled, blocked or disallowed
FEED_TYPES = ("application/rss+xml", "application/atom+xml")
DISCOVERED = "discovered"
STATES_READ = ("active", "probation")
# Sites that are not blogs, or that hold many authors; a feed found there says little about the next article.
SKIP_HOSTS = {"github.com", "gist.github.com", "twitter.com", "x.com", "youtube.com", "youtu.be", "reddit.com", "arxiv.org",
              "huggingface.co", "news.ycombinator.com", "lobste.rs", "medium.com", "wikipedia.org", "linkedin.com",
              "nytimes.com", "bloomberg.com", "wsj.com", "ft.com"}


def host_of(url: str) -> str:
    host = urlsplit(url).netloc.lower().split(":")[0]
    return host.removeprefix("www.")


def covers(known: str, host: str) -> bool:
    """A known host covers itself and its subdomains."""
    return host == known or host.endswith("." + known)


def when(text: str) -> datetime:
    """An ISO time from the store, as UTC when it carries no zone."""
    t = datetime.fromisoformat(text)
    return t if t.tzinfo else t.replace(tzinfo=UTC)


def slug(host: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", host.lower()).strip("-")


def registry_rows() -> list[dict]:
    return [{"id": s.id, "name": s.name, "url": s.url, "host": host_of(s.url), "kind": s.kind, "feed": s.feed, "origin": "seed",
             "state": "blocked" if s.status == "parked" else "active", "note": s.note}
            for s in SOURCES if s.status in ("verified", "candidate", "parked") and s.active and s.kind in READABLE]


def sync_registry(store: PoolStore) -> int:
    """Bring the table's seed rows in line with the registry: add the new ones, update the changed ones. Returns how many
    were added."""
    rows = registry_rows()
    added = store.add_sources(rows)
    have = {s["id"]: s for s in store.sources(origin="seed")}
    for row in rows:
        old = have.get(row["id"])
        changed = {k: row[k] for k in SOURCE_FIELDS if old and old[k] != row[k]}
        if changed:
            store.update_source(row["id"], changed)
    return added


def known_hosts(store: PoolStore) -> set[str]:
    """Every host a source covers: the whole registry (parked ones too) and the table."""
    return {h for h in ({host_of(s.url) for s in SOURCES if s.url.startswith("http")} | {s["host"] for s in store.sources()}) if h}


def find_feed(page_url: str, client: httpx.Client, robots: dict, read: Callable[[str], list[FeedEntry]] = fetch_entries) -> dict | None:
    """The first RSS or Atom feed the page links to that reads and has entries: {'url', 'title'}; None otherwise. The
    page is not fetched when its robots.txt disallows it."""
    try:
        if not _robots_ok(client, page_url, robots):
            return None
        resp = client.get(page_url)
        resp.raise_for_status()
    except httpx.HTTPError:
        return None
    soup = BeautifulSoup(resp.text, "html.parser")
    for link in soup.find_all("link", href=True):
        rel = link.get("rel") or []
        if "alternate" not in [r.lower() for r in rel] or (link.get("type") or "").lower() not in FEED_TYPES:
            continue
        url = urljoin(page_url, link["href"])
        if not url.startswith("https://"):  # the app is https only
            continue
        try:
            entries = read(url)
        except (httpx.HTTPError, ET.ParseError, ValueError):  # a feed that does not read is not a feed
            continue
        if entries:
            return {"url": url, "title": (link.get("title") or "").strip()}
    return None


def discover(store: PoolStore, *, now: datetime | None = None, client: httpx.Client | None = None,
             read: Callable[[str], list[FeedEntry]] = fetch_entries) -> list[dict]:
    """Add probation sources for new sites among the well-graded articles hubs brought in. Returns the rows added."""
    now = now or datetime.now(UTC)
    mine = store.sources(origin=DISCOVERED)
    week_ago = now - timedelta(days=7)
    room = min(MAX_PER_RUN, NEW_PER_WEEK - sum(when(s["added_at"]) >= week_ago for s in mine), MAX_SOURCES - len(mine))
    if room <= 0:
        return []
    hubs = {s.id for s in SOURCES if s.kind == "hub"}
    known = known_hosts(store)
    tried: set[str] = set()
    own = client is None
    client = client or httpx.Client(headers={"User-Agent": USER_AGENT}, timeout=25, follow_redirects=True)
    robots: dict = {}
    added: list[dict] = []
    try:
        for a in sorted(store.articles(state="admitted"), key=lambda r: -(r["quality"] or 0)):
            host = host_of(a["url"])
            if len(added) >= room or len(tried) >= MAX_TRIES_PER_RUN:
                break
            if (a["source_id"] not in hubs or (a["quality"] or 0) < MIN_QUALITY or host in tried or not host
                    or any(covers(k, host) for k in known | SKIP_HOSTS)):
                continue
            tried.add(host)
            found = find_feed(a["url"], client, robots, read)
            if found is None:
                continue
            row = {"id": slug(host), "name": found["title"] or host, "url": found["url"], "host": host, "kind": "rss",
                   "feed": DISCOVERED, "origin": "discovered", "state": "probation", "found_on": a["url"],
                   "note": f"found on the site of a {a['source_id']} article graded {a['quality']}"}
            if store.add_sources([row]):
                added.append(row)
    finally:
        if own:
            client.close()
    return added


def review(store: PoolStore, now: datetime | None = None) -> list[tuple[str, str, str]]:
    """One weekly pass over the discovered sources that are read. Returns (id, new state, why) for each change."""
    now = now or datetime.now(UTC)
    stats = store.source_stats()
    changes = []
    for s in store.sources(origin=DISCOVERED, states=STATES_READ):
        st = stats.get(s["id"], {"graded": 0, "admitted": 0, "newest": None, "handled": 0, "unreadable": 0})
        silent_since = when(st["newest"] or s["added_at"])
        if st["handled"] >= MIN_GRADED and st["unreadable"] / st["handled"] > MAX_UNREADABLE_RATE:
            change = ("blocked", f"{st['unreadable']} of {st['handled']} urls were paywalled, blocked or disallowed")
        elif st["graded"] >= MIN_GRADED and st["admitted"] / st["graded"] < MIN_ADMIT_RATE:
            change = ("dormant", f"{st['admitted']} of {st['graded']} articles admitted")
        elif now - silent_since > timedelta(days=DORMANT_DAYS):
            change = ("dormant", f"nothing newer than {silent_since:%Y-%m-%d}")
        else:
            continue
        store.set_source_state(s["id"], *change)
        changes.append((s["id"], *change))
    return changes


def discovered_sources(store: PoolStore) -> list[Source]:
    """The discovered sources the daily run reads (probation and active), as registry sources."""
    return [Source(s["id"], s["name"], DISCOVERED, s["kind"], s["url"], "", "candidate", note=s["note"])
            for s in store.sources(origin=DISCOVERED, states=STATES_READ)]
