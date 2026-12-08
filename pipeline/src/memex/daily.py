"""One run over a feed: fetch the sources, keep what is new, drop what is outside the owner's domains or a near-duplicate
(two free local checks, embeddings.py), get the full text, grade it, and store it as admitted to the pool or rejected
(with why).

Idempotent: every handled URL goes into the seen-set, so a second run only touches new items. Transient failures
(network errors, LLM errors) are NOT marked seen and are retried next run; deliberate skips (paywalled, robots,
too short) are marked seen so they are not retried every day.

A grading call is the scarce resource, so a run can be given a budget (max_calls). Candidates are then graded in
priority_order, which shares the budget fairly between feeds, and the ones left over wait for the next run. A dry run
(dry_run=True) fetches the feeds and runs the free checks, then counts what it would fetch and grade, with no page
fetch, model call or write.

Called by: ingest.py (the daily job, over every feed), cli.py (`memex daily --feed`). Tests: tests/test_daily.py,
tests/test_ingest.py and the source tests.
"""
import hashlib
import json
import time
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Callable
from urllib.parse import urlsplit

import numpy as np
from pydantic import ValidationError

from memex import embeddings
from memex.config import settings
from memex.db.store import PoolStore, open_store
from memex.embeddings import DomainGate, TitleIndex, article_text, gate_text
from memex.parse.canonicalize import canonicalize
from memex.schemas import Document, Grade
from memex.sources.adapters import Adapter, open_adapter
from memex.sources.article import ensure_full_text
from memex.sources.discover import discovered_sources
from memex.sources.hubs import fetch_hub, fetch_hub_archive
from memex.sources.pagepoll import fetch_page_entries
from memex.sources.registry import FEEDS, READABLE, Source, by_feed
from memex.sources.rss import FeedEntry, entry_to_document, fetch_entries
from memex.sources.sitemap import fetch_sitemap_entries, include_prefixes
from memex.summarize.backend import ClaudeUnavailable, LLMError
from memex.summarize.checks import unverified_numbers
from memex.summarize.grade import admit, grade_article

WATCHED = ("sitemap", "page")  # kinds with no feed: pages are named by a sitemap or a listing page, then hash-gated
# Kinds that say themselves what is new, so the date window is not applied: a hub picks recent items (and arXiv lists
# Friday's papers after the weekend), and an adapter's NITI reports are dated only by their month.
NO_WINDOW = ("hub", "adapter")
ARCHIVED = ("rss", "sitemap")  # kinds whose older entries are back-dated candidates; a listing page gives no dates
CONFIDENCE_RANK = {"high": 2, "medium": 1, "low": 0}
TRANSIENT = {"blocked", "error"}  # retried next run; everything else is a final decision
DORMANT_DAYS = 90  # a feed whose newest post is older than this is dormant: all its posts are back-dated candidates
ARCHIVE_AGE_DAYS = 14  # an active source's posts older than this are back-dated candidates, as the back-dated slot needs
ARCHIVE_MIN_QUALITY = 4  # an old post is only worth resurfacing if it would qualify for a back-dated slot
ALL = "all"  # every feed, with the discovered sources


def url_key(url: str) -> str:
    return hashlib.sha1(canonicalize(url).encode()).hexdigest()[:16]


@dataclass
class FeedItem:
    item: Grade
    source: Source
    published: datetime | None
    unverified: list[str]


@dataclass
class Report:
    feed: str
    days: int
    sources_ok: int = 0
    feed_errors: list[tuple[str, str]] = field(default_factory=list)
    entries_in_window: int = 0
    already_seen: int = 0
    over_cap: int = 0
    updated: int = 0  # watched pages whose text really changed and were graded again
    skipped: Counter = field(default_factory=Counter)
    dormant: list[str] = field(default_factory=list)  # ids of feeds with nothing newer than DORMANT_DAYS
    archive_picked: list[str] = field(default_factory=list)  # urls of this run's back-dated picks
    rejected: Counter = field(default_factory=Counter)  # graded but kept out of the pool, by reason
    llm_errors: list[tuple[str, str]] = field(default_factory=list)
    calls: Counter = field(default_factory=Counter)  # grading calls made (a dry run: that would be made): fresh, backdated
    over_budget: int = 0  # candidates left for a later run because the budget was spent
    stopped: int = 0  # the HTTP status that stopped grading (a rejected token, the usage limit); 0 when it ran through
    archive_lists: int = 0  # lists of back-dated candidates found
    items: list[FeedItem] = field(default_factory=list)
    seconds: float = 0.0
    usage: dict = field(default_factory=dict)

    def ranked(self) -> list[FeedItem]:
        return sorted(self.items, key=lambda f: (-f.item.quality, -CONFIDENCE_RANK[f.item.confidence],
                                                 -(f.published.timestamp() if f.published else 0)))


def _usage_since(offset: int) -> dict:
    if not settings.usage_log.exists():
        return {}
    with settings.usage_log.open("rb") as f:
        f.seek(offset)
        rows = [json.loads(l) for l in f.read().decode("utf-8").splitlines() if l.strip()]
    return {"calls": len(rows), "output_tokens": sum(r.get("output_tokens") or 0 for r in rows),
            "cost_usd": round(sum(r.get("cost_usd") or 0 for r in rows), 4)}


class Screen:
    """The free checks before an article is fetched and graded (embeddings.py): the domain gate on its title and snippet,
    then its title against every article in the pool and those accepted earlier in this run. It also makes the vectors
    stored with each graded article."""

    def __init__(self, store: PoolStore, embed: embeddings.Embed):
        self.embed = embed
        self.gate = DomainGate(embed)
        missing = store.titles_without_vectors()  # e.g. the old pipeline's articles, on the first run after the import
        if missing:
            store.set_title_vectors(list(zip([k for k, _ in missing], embed([t for _, t in missing]))))
        self.titles = TitleIndex(*store.title_index())

    def outside_domains(self, entries: list[FeedEntry]) -> list[bool]:
        """Which entries the gate stops. One with no title yet (a watched page, named only by its url) passes: its source
        lists only the paths worth reading."""
        stopped = [False] * len(entries)
        titled = [i for i, e in enumerate(entries) if e.title.strip()]
        for i, score in zip(titled, self.gate.score([gate_text(entries[i].title, entries[i].body_html) for i in titled])):
            stopped[i] = not score.passes
        return stopped

    def duplicate(self, key: str, title: str) -> tuple[str | None, np.ndarray]:
        """The url key of an earlier article with the same title (or None), and the title's vector. A title that is not a
        duplicate joins the index, so a second copy later in this run is caught too."""
        vector = self.embed([title])[0]
        earlier = self.titles.duplicate_of(title, vector, own_key=key)
        if earlier is None:
            self.titles.add(key, title, vector)
        return earlier, vector

    def article_vector(self, item: Grade) -> np.ndarray:
        return self.embed([article_text(item.title, item.summary_2_lines)])[0]


class ReadOnlyStore:
    """The store a dry run uses: reads go to the real store, writes go nowhere."""

    WRITES = frozenset({"set_page_state", "set_http_validators", "mark_seen", "save_article", "set_title_vectors", "add_sources",
                        "set_source_state", "update_source", "set_article_state", "save_run"})

    def __init__(self, store: PoolStore):
        self._store = store

    def __getattr__(self, name: str):
        if name in self.WRITES:
            return lambda *args, **kwargs: 0  # add_sources reports how many it added: none
        return getattr(self._store, name)


def feed_sources(feed: str, store: PoolStore) -> list[Source]:
    """The sources a run over `feed` reads: a feed's usable sources, the discovered ones, or (ALL) both."""
    if feed == "discovered":
        return discovered_sources(store)
    feeds = [f for f in FEEDS if f != "discovered"] if feed == ALL else [feed]
    registry = [s for f in feeds for s in by_feed(f, usable_only=True) if s.kind in READABLE]
    return registry + (discovered_sources(store) if feed == ALL else [])


def _round_robin(queues: list[list]) -> list:
    out: list = []
    for i in range(max((len(q) for q in queues), default=0)):
        out += [q[i] for q in queues if i < len(q)]
    return out


def priority_order(lists: list[tuple[Source, list[FeedEntry]]], now: datetime) -> list[tuple[Source, FeedEntry]]:
    """The order candidates are graded in, so that a short budget is shared fairly. The feeds (engineering, markets,
    science and the rest) take turns, one candidate each per round, so the 54 engineering blogs cannot crowd out the
    few markets and policy sources; within a feed its sources take turns, each in its own order (newest first, a hub's
    best first), the one with the newest post first. The feed that starts each round moves on by one every day."""
    by_feed: dict[str, list[list[tuple[Source, FeedEntry]]]] = {}
    for src, entries in lists:
        if entries:
            by_feed.setdefault(src.feed, []).append([(src, e) for e in entries])

    def newest(queue: list[tuple[Source, FeedEntry]]) -> datetime:
        return max((e.date for _, e in queue if e.date), default=datetime.min.replace(tzinfo=timezone.utc))

    feeds = sorted(by_feed)
    shift = now.toordinal() % len(feeds) if feeds else 0
    return _round_robin([_round_robin(sorted(by_feed[f], key=newest, reverse=True)) for f in feeds[shift:] + feeds[:shift]])


def _final_skip(store: PoolStore, report: "Report", src: Source, entry: FeedEntry, key: str, why: str) -> None:
    """A decision that holds: remembered as seen, so the entry is not looked at again (a watched page: until it changes)."""
    report.skipped[why] += 1
    store.mark_seen(key, src.id, entry.link, entry.title, f"skipped:{why}")
    if src.kind in WATCHED:
        store.set_page_state(key, entry.date.isoformat() if entry.date else None, None)


def word_count(text: str) -> int:
    """Words in the graded text, stored with the article for its expected reading time (rank/engagement.py)."""
    return len(text.split())


def _page_changed(store: PoolStore, entry: FeedEntry) -> bool:
    """A watched (sitemap) page is worth a look when it was never handled, or its lastmod moved past the one we recorded.
    A page with no lastmod can only be new, never updated."""
    key = url_key(entry.link)
    state = store.page_state(key)
    if state is None:
        return not store.seen(key)
    if entry.date is None or not state["lastmod"]:
        return False
    return entry.date > datetime.fromisoformat(state["lastmod"])


def _archive_picks(archive: list[tuple[Source, list[FeedEntry]]], *, store: PoolStore, report: Report, feed: str, now: datetime,
                   per_run: int, tries: int, screen: Screen, ensure, grade, log, dry_run: bool = False) -> None:
    """Resurface up to `per_run` back-dated posts, one list per turn, starting at a different list each day (so no source
    dominates). A list is a dormant feed, an active feed's or sitemap's posts older than ARCHIVE_AGE_DAYS, or one of
    Hacker News's evergreen searches.

    From each list it takes the newest post not handled yet (from a hub's list, its best). A post that is paywalled,
    unreadable, not admitted or graded below ARCHIVE_MIN_QUALITY is remembered as seen and the next list is tried, at
    most `tries` posts in all, so a run that finds nothing worth reading costs a bounded number of model calls. A post
    the free checks stop does not count as a try. Picks are stored with via 'archive' ('hn-evergreen' from the hub)."""
    order = sorted(archive, key=lambda p: p[0].id)
    start = now.toordinal() % len(order)
    picked = attempts = 0
    for k in range(len(order)):
        if picked >= per_run or attempts >= tries:
            break
        src, entries = order[(start + k) % len(order)]
        pool = [e for e in entries if e.link and not store.seen(url_key(e.link))]
        if src.kind != "hub":  # a hub's list is in its own order: best match, then points
            pool.sort(key=lambda e: e.date or datetime.min.replace(tzinfo=timezone.utc), reverse=True)
        if not pool:
            continue
        via = f"{src.id}-evergreen" if src.kind == "hub" else "archive"
        entry, key = pool[0], url_key(pool[0].link)
        if screen.outside_domains([entry])[0]:
            _final_skip(store, report, src, entry, key, "outside_domains")
            continue
        title_vec = None
        if entry.title.strip():
            earlier, title_vec = screen.duplicate(key, entry.title)
            if earlier:
                _final_skip(store, report, src, entry, key, "near_duplicate")
                continue
        attempts += 1
        if dry_run:  # a real run would fetch and grade this one
            report.calls["backdated"] += 1
            picked += 1
            continue
        doc = entry_to_document(src, entry)
        if doc is None:
            store.mark_seen(key, src.id, entry.link, entry.title, "skipped:paywalled")
            continue
        if not doc.full_text:
            doc, why = ensure(doc)
            if doc is None:
                if why not in TRANSIENT:
                    store.mark_seen(key, src.id, entry.link, entry.title, f"skipped:{why}")
                continue
        if title_vec is None:  # no title in the feed: it is known only now
            earlier, title_vec = screen.duplicate(key, doc.title)
            if earlier:
                _final_skip(store, report, src, entry, key, "near_duplicate")
                continue
        report.calls["backdated"] += 1
        try:
            item = grade(doc)
        except ClaudeUnavailable as ex:  # every later call would fail the same way
            report.llm_errors.append((src.id, str(ex)[:300]))
            report.stopped = ex.status
            log(f"Stopped grading: {str(ex)[:200]}")
            return
        except (LLMError, ValidationError) as ex:
            report.llm_errors.append((src.id, str(ex)[:300]))
            continue
        published = doc.published.isoformat() if doc.published else None
        unverified = unverified_numbers(doc.body_text, f"{item.summary_2_lines} {item.why_it_matters}")
        reason = admit(item) or ("below_archive_bar" if item.quality < ARCHIVE_MIN_QUALITY else None)
        vectors = dict(title_vec=title_vec, embedding=screen.article_vector(item))
        if reason:
            report.skipped["archive_not_worth_it"] += 1
            store.save_article(url_key=key, grade=item, published=published, unverified=unverified, state="rejected", reason=reason,
                               via=via, word_count=word_count(doc.body_text), **vectors)
            store.mark_seen(key, src.id, doc.url, doc.title, "skipped:archive_not_worth_it")
            continue
        report.items.append(FeedItem(item, src, doc.published, unverified))
        report.archive_picked.append(doc.url)
        store.save_article(url_key=key, grade=item, published=published, unverified=unverified, state="admitted", reason=None,
                           via=via, word_count=word_count(doc.body_text), **vectors)
        store.mark_seen(key, src.id, doc.url, doc.title, "graded")
        log(f"  [{via}] q{item.quality} {src.id:16} {item.title[:70]}")
        picked += 1


def run_feed(
    feed: str = "engineering", days: int = 3, per_source_cap: int = 5, max_docs: int = 60, *,
    archive_per_run: int = 1, archive_tries: int = 3, max_calls: int | None = None, dry_run: bool = False,
    refresh: bool = False, store: PoolStore | None = None, sources: list[Source] | None = None, now: datetime | None = None,
    fetch: Callable[[str], list[FeedEntry]] = fetch_entries,
    fetch_sitemap: Callable[[Source, PoolStore, datetime], list[FeedEntry]] = fetch_sitemap_entries,
    fetch_page: Callable[[Source, PoolStore, datetime], list[FeedEntry]] = fetch_page_entries,
    fetch_hub: Callable[[Source, PoolStore, datetime], list[FeedEntry]] = fetch_hub,
    fetch_hub_archive: Callable[[Source, PoolStore, datetime], list[list[FeedEntry]]] = fetch_hub_archive,
    open_adapter: Callable[[Source], Adapter] = open_adapter,
    ensure: Callable[[Document], tuple[Document | None, str]] = ensure_full_text,
    grade: Callable[[Document], Grade] = grade_article,
    embed: embeddings.Embed | None = None,
    log: Callable[[str], None] = print,
) -> Report:
    store = store or open_store()
    if dry_run:
        store = ReadOnlyStore(store)
    screen = Screen(store, embed or embeddings.default_embed)
    now = now or datetime.now(timezone.utc)
    report = Report(feed=feed, days=days)
    usage_offset = settings.usage_log.stat().st_size if settings.usage_log.exists() else 0
    t0 = time.time()
    cutoff = now - timedelta(days=days)

    pending: list[tuple[Source, list[FeedEntry]]] = []
    archive: list[tuple[Source, list[FeedEntry]]] = []  # lists of back-dated candidates, for _archive_picks
    adapters: dict[str, Adapter] = {}  # they build their own documents in the second loop
    for src in (sources if sources is not None else feed_sources(feed, store)):
        try:
            if src.kind == "adapter":
                adapters[src.id] = open_adapter(src)
                entries = adapters[src.id].entries()
            else:
                entries = (fetch_sitemap(src, store, now) if src.kind == "sitemap"
                           else fetch_page(src, store, now) if src.kind == "page"
                           else fetch_hub(src, store, now) if src.kind == "hub" else fetch(src.url))
        except Exception as ex:  # one broken feed must not stop the run
            report.feed_errors.append((src.id, f"{type(ex).__name__}: {str(ex)[:80]}"))
            continue
        report.sources_ok += 1
        if src.kind == "rss" and src.include:  # a feed that mixes what is worth reading with notices (SEBI)
            prefixes = include_prefixes(src.include, now)
            entries = [e for e in entries if urlsplit(e.link).path.startswith(prefixes)]
        dated = [e.date for e in entries if e.date]
        if src.kind == "rss" and dated and max(dated) < now - timedelta(days=DORMANT_DAYS):
            archive.append((src, entries))  # decided from the feed itself, so a blog that starts posting again is read again
            report.dormant.append(src.id)
            continue
        if src.kind in ARCHIVED:  # older posts the run never handled (over a cap, or from before Memex)
            old = [e for e in entries if e.link and e.date and e.date < now - timedelta(days=ARCHIVE_AGE_DAYS)]
            archive += [(src, old)] if old else []
        elif src.kind == "hub" and archive_per_run > 0:
            try:
                archive += [(src, old) for old in fetch_hub_archive(src, store, now) if old]
            except Exception as ex:  # the hub's fresh items still count
                report.feed_errors.append((f"{src.id}-archive", f"{type(ex).__name__}: {str(ex)[:80]}"))
        fresh = [e for e in entries if e.link and (src.kind in NO_WINDOW or e.date is None or e.date >= cutoff)]
        report.entries_in_window += len(fresh)
        if src.kind in WATCHED:
            new = fresh if refresh else [e for e in fresh if _page_changed(store, e)]
        else:
            new = fresh if refresh else [e for e in fresh if not store.seen(url_key(e.link))]  # refresh: grade again what was seen
        report.already_seen += len(fresh) - len(new)
        pending.append((src, new))
    # The domain gate runs before the caps, so a source's off-domain posts do not take its places.
    flat = [(src, e) for src, new in pending for e in new]
    stopped = {e.link for (src, e), stop in zip(flat, screen.outside_domains([e for _, e in flat])) if stop}
    for src, e in flat:
        if e.link in stopped:
            _final_skip(store, report, src, e, url_key(e.link), "outside_domains")
    capped: list[tuple[Source, list[FeedEntry]]] = []
    for src, new in pending:
        new = [e for e in new if e.link not in stopped]
        if src.kind != "hub":  # a hub lists its best first (points, upvotes); everything else goes newest first
            new.sort(key=lambda e: e.date or datetime.min.replace(tzinfo=timezone.utc), reverse=True)
        cap = src.cap or per_source_cap
        report.over_cap += max(0, len(new) - cap)  # not marked seen: picked up on a later run
        capped.append((src, new[:cap]))
    candidates = priority_order(capped, now)
    report.over_cap += max(0, len(candidates) - max_docs)
    candidates = candidates[:max_docs]
    log(f"fetched {report.sources_ok} feeds ({len(report.feed_errors)} failed): {report.entries_in_window} entries in the last {days} days, "
        f"{report.already_seen} already seen, {len(candidates)} to process")

    for i, (src, entry) in enumerate(candidates, 1):
        if max_calls is not None and report.calls["fresh"] >= max_calls:
            report.over_budget = len(candidates) - i + 1  # not marked seen: graded on a later run while still new
            break
        key = url_key(entry.link)
        watched = src.kind in WATCHED
        lastmod = entry.date.isoformat() if entry.date else None
        title_vec = None
        if entry.title.strip():  # the title is known before the fetch, so a duplicate costs nothing
            earlier, title_vec = screen.duplicate(key, entry.title)
            if earlier:
                _final_skip(store, report, src, entry, key, "near_duplicate")
                continue
        if dry_run:  # a real run would fetch this one and, unless it is unreadable, grade it
            report.calls["fresh"] += 1
            continue
        if src.kind == "adapter":  # a report's PDF or a filing: read by the source's own module, never as a page
            doc, why = adapters[src.id].document(entry)
        else:
            doc, why = entry_to_document(src, entry), "paywalled"
            if doc is not None and not doc.full_text:  # a teaser: fetch the page, unless the source's pages are never
                doc, why = (None, "too_short") if src.no_fetch else ensure(doc)  # fetched (a paper's abstract was too short)
        if doc is None:
            report.skipped[why] += 1
            if why not in TRANSIENT:
                store.mark_seen(key, src.id, entry.link, entry.title, f"skipped:{why}")
                if watched:
                    store.set_page_state(key, lastmod, None)  # final: not looked at again until the page is updated
            continue
        text_hash = hashlib.sha1(doc.body_text.encode()).hexdigest()
        if watched:
            old = store.page_state(key)
            if old and old["text_hash"] == text_hash:  # lastmod moved but the text did not: no model call
                store.set_page_state(key, lastmod, text_hash)
                report.skipped["unchanged"] += 1
                continue
            report.updated += 1 if old and old["text_hash"] else 0
        if title_vec is None:  # a watched page: its title is known only now
            earlier, title_vec = screen.duplicate(key, doc.title)
            if earlier:
                _final_skip(store, report, src, entry, key, "near_duplicate")
                continue
        report.calls["fresh"] += 1
        try:
            item = grade(doc)
        except ClaudeUnavailable as ex:  # every later call would fail the same way; nothing is marked seen
            report.llm_errors.append((src.id, str(ex)[:300]))
            report.stopped = ex.status
            report.over_budget = len(candidates) - i
            log(f"Stopped grading: {str(ex)[:200]}")
            break
        except (LLMError, ValidationError) as ex:  # not marked seen: graded again next run
            report.llm_errors.append((src.id, str(ex)[:300]))
            continue
        if watched:
            store.set_page_state(key, lastmod, text_hash)
        reason = admit(item)
        unverified = unverified_numbers(doc.body_text, f"{item.summary_2_lines} {item.why_it_matters}")
        store.save_article(url_key=key, grade=item, published=doc.published.isoformat() if doc.published else None,
                           unverified=unverified, state="rejected" if reason else "admitted", reason=reason,
                           via=src.id if src.kind == "hub" else "seed",
                           title_vec=title_vec, embedding=screen.article_vector(item), word_count=word_count(doc.body_text))
        store.mark_seen(key, src.id, doc.url, doc.title, f"rejected:{reason}" if reason else "graded")  # final either way
        if reason:
            report.rejected[reason] += 1
            log(f"  [{i}/{len(candidates)}] q{item.quality} {src.id:16} rejected ({reason}): {item.title[:60]}")
            continue
        report.items.append(FeedItem(item, src, doc.published, unverified))
        log(f"  [{i}/{len(candidates)}] q{item.quality} {src.id:16} {item.title[:70]}")
    report.archive_lists = len(archive)
    if archive and archive_per_run > 0 and archive_tries > 0 and not report.stopped:
        _archive_picks(archive, store=store, report=report, feed=feed, now=now, per_run=archive_per_run, tries=archive_tries,
                       screen=screen, ensure=ensure, grade=grade, log=log, dry_run=dry_run)
    report.seconds = time.time() - t0
    report.usage = _usage_since(usage_offset)
    return report
