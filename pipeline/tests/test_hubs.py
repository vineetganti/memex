"""The hubs (sources/hubs.py) on made-up responses in each API's shape, and how the daily run reads them: each hub's
cap, its own order, its id as the article's via, and papers graded on their abstract without a fetch."""
from datetime import UTC, datetime, timedelta

import httpx
import pytest

from memex.daily import run_feed
from memex.db.store import Store
from memex.parse.canonicalize import canonicalize
from memex.sources import hubs
from memex.sources.registry import ARXIV_CATEGORIES, HUBS, Source, by_feed
from memex.sources.rss import FeedEntry
from tests.test_daily import fake_grade

NOW = datetime(2026, 12, 8, 0, 0, tzinfo=UTC)
ABSTRACT = "We show that a new method halves the error of quantum gates on a superconducting chip. " * 5


def client_for(routes: dict[str, object], seen: list[httpx.Request] | None = None) -> httpx.Client:
    """A client whose responses come from `routes` (host -> JSON-able object or bytes), recording each request."""
    def handler(request: httpx.Request) -> httpx.Response:
        if seen is not None:
            seen.append(request)
        body = routes[request.url.host]
        return httpx.Response(200, content=body) if isinstance(body, bytes) else httpx.Response(200, json=body)
    return httpx.Client(transport=httpx.MockTransport(handler))


def test_hacker_news_asks_for_two_days_over_100_points_and_lists_the_most_points_first():
    hits = {"hits": [
        {"objectID": "1", "title": "A small post", "url": "https://a.dev/small", "points": 120, "created_at_i": 1765100000},
        {"objectID": "2", "title": "Ask HN: How do you test migrations?", "url": None, "points": 300,
         "created_at_i": 1765150000, "story_text": "<p>We run them twice.</p>"},
        {"objectID": "3", "title": "", "url": "https://a.dev/untitled", "points": 500, "created_at_i": 1765150000},
    ]}
    seen: list[httpx.Request] = []
    entries = hubs.hacker_news(NOW, client_for({"hn.algolia.com": hits}, seen))
    assert [e.title for e in entries] == ["Ask HN: How do you test migrations?", "A small post"]  # no title: dropped
    assert entries[0].link == "https://news.ycombinator.com/item?id=2" and entries[0].body_html == "<p>We run them twice.</p>"
    assert entries[1].date == datetime.fromtimestamp(1765100000, UTC)
    filters = seen[0].url.params["numericFilters"]
    assert "points>=100" in filters and f"created_at_i>{int((NOW - timedelta(hours=48)).timestamp())}" in filters


def test_lobsters_adds_the_tags_and_uses_the_discussion_page_for_a_text_post():
    stories = [
        {"title": "Inside a query planner", "url": "https://b.dev/planner", "comments_url": "https://lobste.rs/s/x1/inside",
         "created_at": "2026-12-07T07:32:28.079-06:00", "description": "", "tags": ["databases", "performance"]},
        {"title": "Ask: favourite profiler?", "url": "", "comments_url": "https://lobste.rs/s/x2/ask",
         "created_at": "2026-12-07T09:00:00.000-06:00", "description": "<p>Which one?</p>", "tags": ["ask"]},
    ]
    entries = hubs.lobsters(client_for({"lobste.rs": stories}))
    assert entries[0].body_html == "<p>Tags: databases, performance</p>"
    assert entries[0].date == datetime(2026, 12, 7, 13, 32, 28, 79000, tzinfo=UTC)
    assert entries[1].link == "https://lobste.rs/s/x2/ask" and entries[1].body_html == "<p>Which one?</p><p>Tags: ask</p>"


def test_hugging_face_papers_keep_the_upvoted_ones_and_link_the_arxiv_abstract():
    papers = [
        {"paper": {"id": "2612.00001", "title": "A  modest\n result", "summary": "x < y holds. " * 30, "upvotes": 12,
                   "publishedAt": "2026-12-03T00:00:00.000Z", "submittedOnDailyAt": "2026-12-07T00:00:00.000Z"}},
        {"paper": {"id": "2612.00002", "title": "A big result", "summary": ABSTRACT, "upvotes": 80,
                   "submittedOnDailyAt": "2026-12-07T00:00:00.000Z"}},
        {"paper": {"id": "2612.00003", "title": "Unnoticed", "summary": ABSTRACT, "upvotes": 3}},
    ]
    entries = hubs.hf_papers(client_for({"huggingface.co": papers}))
    assert [e.link for e in entries] == ["https://arxiv.org/abs/2612.00002", "https://arxiv.org/abs/2612.00001"]
    assert entries[1].title == "A modest result" and entries[1].date == datetime(2026, 12, 7, tzinfo=UTC)
    assert entries[1].body_html.startswith("x &lt; y holds.")  # the abstract is text, not HTML


ARXIV_FEED = """<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns="http://www.w3.org/2005/Atom" xmlns:arxiv="http://arxiv.org/schemas/atom">
{entries}
</feed>"""
ARXIV_ENTRY = """<entry><id>http://arxiv.org/abs/{id}v2</id><published>2026-12-07T18:00:00Z</published>
<title>{title}</title><summary>{summary}</summary>
<arxiv:primary_category term="{primary}"/><category term="{primary}"/>{extra}</entry>"""


def arxiv_feed(*papers: tuple[str, str, str, str]) -> bytes:
    """papers: (id, title, primary category, another category or "")."""
    return ARXIV_FEED.format(entries="".join(
        ARXIV_ENTRY.format(id=i, title=t, summary=ABSTRACT, primary=p, extra=f'<category term="{x}"/>' if x else "")
        for i, t, p, x in papers)).encode()


def test_arxiv_takes_two_per_category_in_one_call_and_drops_the_version():
    feed = arxiv_feed(("2612.1", "Q one", "quant-ph", ""), ("2612.2", "Q two", "quant-ph", ""),
                      ("2612.3", "Q three", "quant-ph", ""), ("2612.4", "Cross-listed", "cs.CR", "q-bio.NC"),
                      ("2612.5", "Elsewhere", "math.CO", ""))
    seen: list[httpx.Request] = []
    entries = hubs.arxiv(("quant-ph", "q-bio.NC"), client_for({"export.arxiv.org": feed}, seen))
    assert [e.title for e in entries] == ["Q one", "Q two", "Cross-listed"]  # the third quant-ph paper is over the quota
    assert entries[0].link == "https://arxiv.org/abs/2612.1" and entries[0].date == datetime(2026, 12, 7, 18, tzinfo=UTC)
    assert len(seen) == 1 and seen[0].url.params["search_query"] == "cat:quant-ph OR cat:q-bio.NC"


def test_every_form_of_an_arxiv_link_is_the_same_paper():
    forms = ["http://arxiv.org/abs/2612.04896v1", "https://arxiv.org/pdf/2612.04896v3", "https://www.arxiv.org/abs/2612.04896",
             "https://arxiv.org/pdf/2612.04896.pdf"]
    assert {canonicalize(u) for u in forms} == {"https://arxiv.org/abs/2612.04896"}
    assert canonicalize("https://arxiv.org/abs/hep-th/9901001v2") == "https://arxiv.org/abs/hep-th/9901001"
    assert canonicalize("https://arxiv.org/list/cs.AI/new") == "https://arxiv.org/list/cs.AI/new"  # not a paper


def test_the_registry_reads_the_hubs_and_retires_the_arxiv_feeds():
    assert [s.id for s in by_feed("hubs", usable_only=True)] == ["hn", "lobsters", "hf-papers", "arxiv"]
    assert len(ARXIV_CATEGORIES) == 8 and "quant-ph" in ARXIV_CATEGORIES
    assert not any(s.section == "arxiv" for s in by_feed("science", usable_only=True))
    assert all(s.cap > 0 for s in HUBS) and {s.id for s in HUBS if s.no_fetch} == {"hf-papers", "arxiv"}
    with pytest.raises(ValueError, match="no hub adapter"):
        hubs.fetch_hub(Source("x", "X", "hubs", "hub", "https://x.dev/"), client=client_for({}))


def test_the_daily_run_keeps_a_hubs_order_and_cap_and_stores_its_id(tmp_path):
    hn = Source("hn", "Hacker News", "hubs", "hub", "https://hn.dev", cap=2)
    body = "<p>" + "Latency fell by 42 percent after the change. " * 60 + "</p>"
    listing = [FeedEntry(f"Story {n}", f"https://s.dev/{n}", NOW - timedelta(hours=h), body) for n, h in (("top", 30), ("next", 2), ("third", 1))]
    store = Store(tmp_path / "t.sqlite")
    rep = run_feed(store=store, sources=[hn], now=NOW, per_source_cap=5, fetch_hub=lambda s, st, n: listing, grade=fake_grade(),
                   fetch_hub_archive=lambda s, st, n: [], log=lambda m: None)
    assert sorted(f.item.title for f in rep.items) == ["Story next", "Story top"] and rep.over_cap == 1  # most points, not newest
    assert {r["via"] for r in store.articles()} == {"hn"}


def test_a_paper_is_graded_on_its_abstract_and_its_page_is_never_fetched(tmp_path):
    arxiv = Source("arxiv", "arXiv", "hubs", "hub", "https://export.arxiv.org/api/query", cap=5, no_fetch=True)
    listing = [FeedEntry("Halving gate errors", "https://arxiv.org/abs/2612.1", NOW - timedelta(days=4), ABSTRACT),  # Friday's
               FeedEntry("Too short", "https://arxiv.org/abs/2612.2", NOW, "Only a line.")]
    fetched: list[str] = []
    store = Store(tmp_path / "t.sqlite")
    rep = run_feed(store=store, sources=[arxiv], now=NOW, fetch_hub=lambda s, st, n: listing, grade=fake_grade(),
                   ensure=lambda d: fetched.append(d.url) or (None, "error"), log=lambda m: None)
    assert [f.item.title for f in rep.items] == ["Halving gate errors"] and fetched == []
    assert rep.skipped["too_short"] == 1 and store.articles()[0]["via"] == "arxiv"



def test_evergreen_asks_for_old_stories_with_300_points_one_search_per_topic():
    hits = {"hits": [{"objectID": "9", "title": "How Postgres MVCC works", "url": "https://a.dev/mvcc", "points": 650,
                      "created_at_i": 1500000000}, {"objectID": "8", "title": "", "url": "https://a.dev/x", "points": 400,
                                                    "created_at_i": 1500000000}]}
    seen: list[httpx.Request] = []
    hn = Source("hn", "Hacker News", "hubs", "hub", "https://hn.dev", cap=2)
    lists = hubs.fetch_hub_archive(hn, now=NOW, client=client_for({"hn.algolia.com": hits}, seen), topics=["databases", "quantum"])
    assert [[e.title for e in entries] for entries in lists] == [["How Postgres MVCC works"]] * 2
    assert [r.url.params["query"] for r in seen] == [hubs.EVERGREEN_QUERIES["databases"], hubs.EVERGREEN_QUERIES["quantum"]]
    filters = seen[0].url.params["numericFilters"]
    assert "points>=300" in filters and f"created_at_i<{int((NOW - timedelta(days=14)).timestamp())}" in filters
    assert hubs.fetch_hub_archive(Source("arxiv", "arXiv", "hubs", "hub", "https://x.dev"), now=NOW, client=client_for({})) == []


def test_every_topic_has_a_query_and_comes_round_within_nine_days():
    from memex.taxonomy import TOPIC_KEYS
    assert set(hubs.EVERGREEN_QUERIES) == set(TOPIC_KEYS)
    days = [NOW + timedelta(days=d) for d in range(9)]
    assert {t for d in days for t in hubs.evergreen_topics(d)} == set(TOPIC_KEYS)
    assert len(set(hubs.evergreen_topics(NOW))) == 3


def test_the_daily_run_takes_a_back_dated_pick_from_hacker_news_evergreen_first_of_its_list(tmp_path):
    hn = Source("hn", "Hacker News", "hubs", "hub", "https://hn.dev", cap=2)
    body = "<p>" + "Latency fell by 42 percent after the change. " * 60 + "</p>"
    old = [FeedEntry("Why Postgres is fast", "https://s.dev/pg", NOW - timedelta(days=900), body),
           FeedEntry("A second classic", "https://s.dev/two", NOW - timedelta(days=800), body)]
    store = Store(tmp_path / "t.sqlite")
    rep = run_feed(store=store, sources=[hn], now=NOW, fetch_hub=lambda s, st, n: [], fetch_hub_archive=lambda s, st, n: [old],
                   grade=fake_grade(), log=lambda m: None)
    assert rep.archive_picked == ["https://s.dev/pg"]  # the hub's own order, not the newest
    assert [r["via"] for r in store.articles()] == ["hn-evergreen"]
