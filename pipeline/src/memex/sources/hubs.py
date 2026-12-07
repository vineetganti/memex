"""The hubs: places where other readers have already picked what is worth reading. Each one returns FeedEntry items like
a feed, and the daily run treats it as a source of kind "hub" (registry.HUBS), with its own cap per run.

- Hacker News (Algolia's API): stories from the last 48 hours with at least 100 points, most points first.
- Lobsters: the hottest stories, with their tags added to the snippet.
- Hugging Face daily papers: AI papers with at least 10 upvotes, most upvotes first.
- arXiv: the newest papers in the owner's science categories (registry.ARXIV_CATEGORIES), a few per category, in one
  API call.

Papers are graded on their abstract (Source.no_fetch). arxiv.org's robots.txt bars its /html pages and asks for 15
seconds between requests, so its pages are never fetched; the reader opens the abstract page.

Called by: daily.py (fetch_hub). Tests: tests/test_hubs.py, on made-up responses in each API's shape."""
import html
import xml.etree.ElementTree as ET
from collections import Counter
from datetime import UTC, datetime, timedelta

import httpx

from memex.parse.canonicalize import canonicalize
from memex.sources.registry import ARXIV_CATEGORIES, Source
from memex.sources.rss import USER_AGENT, FeedEntry, parse_date

HN_SEARCH = "https://hn.algolia.com/api/v1/search_by_date"
HN_ITEM = "https://news.ycombinator.com/item?id={}"
HN_MIN_POINTS = 100
HN_HOURS = 48  # a story can pass 100 points a day after it was posted
LOBSTERS = "https://lobste.rs/hottest.json"
HF_PAPERS = "https://huggingface.co/api/daily_papers"
HF_MIN_UPVOTES = 10
ARXIV_API = "https://export.arxiv.org/api/query"
ARXIV_RESULTS = 200  # newest first, across all the categories; enough for the quieter ones to appear
ARXIV_PER_CATEGORY = 2
ATOM = "{http://www.w3.org/2005/Atom}"
ARXIV = "{http://arxiv.org/schemas/atom}"


def arxiv_abs(paper_id: str) -> str:
    """The abstract page: the one url a paper has here, wherever it was found."""
    return f"https://arxiv.org/abs/{paper_id}"


def _get(client: httpx.Client, url: str, **params) -> httpx.Response:
    resp = client.get(url, params=params)
    resp.raise_for_status()
    return resp


def hacker_news(now: datetime, client: httpx.Client) -> list[FeedEntry]:
    since = int((now - timedelta(hours=HN_HOURS)).timestamp())
    hits = _get(client, HN_SEARCH, tags="story", numericFilters=f"created_at_i>{since},points>={HN_MIN_POINTS}",
                hitsPerPage=200).json()["hits"]
    hits = sorted((h for h in hits if (h.get("title") or "").strip()), key=lambda h: -(h.get("points") or 0))
    return [FeedEntry(h["title"].strip(), h.get("url") or HN_ITEM.format(h["objectID"]),
                      datetime.fromtimestamp(h["created_at_i"], UTC), h.get("story_text") or "") for h in hits]


def lobsters(client: httpx.Client) -> list[FeedEntry]:
    out = []
    for s in _get(client, LOBSTERS).json():
        tags = ", ".join(s.get("tags") or [])
        body = (s.get("description") or "") + (f"<p>Tags: {html.escape(tags)}</p>" if tags else "")
        out.append(FeedEntry(s["title"].strip(), s.get("url") or s["comments_url"], parse_date(s.get("created_at")), body))
    return out


def hf_papers(client: httpx.Client) -> list[FeedEntry]:
    """Dated by the day the paper reached the list, which is when it is new to a reader."""
    papers = [item.get("paper") or {} for item in _get(client, HF_PAPERS).json()]
    papers = sorted((p for p in papers if p.get("id") and (p.get("upvotes") or 0) >= HF_MIN_UPVOTES),
                    key=lambda p: -p["upvotes"])
    return [FeedEntry(" ".join((p.get("title") or "").split()), arxiv_abs(p["id"]),
                      parse_date(p.get("submittedOnDailyAt") or p.get("publishedAt")), html.escape(p.get("summary") or ""))
            for p in papers]


def arxiv(categories: tuple[str, ...], client: httpx.Client) -> list[FeedEntry]:
    """The newest papers listed in any of the categories, at most ARXIV_PER_CATEGORY each (counted by the first of the
    paper's categories that is in the list, its primary one first)."""
    feed = ET.fromstring(_get(client, ARXIV_API, search_query=" OR ".join(f"cat:{c}" for c in categories),
                              sortBy="submittedDate", sortOrder="descending", max_results=ARXIV_RESULTS).content)
    taken: Counter = Counter()
    out = []
    for en in feed.findall(f"{ATOM}entry"):
        primary = en.find(f"{ARXIV}primary_category")
        cats = ([primary.get("term")] if primary is not None else []) + [c.get("term") for c in en.findall(f"{ATOM}category")]
        cat = next((c for c in cats if c in categories), None)
        link = canonicalize(en.findtext(f"{ATOM}id") or "")  # http://arxiv.org/abs/2612.04896v1 -> the abstract page
        if cat is None or not link.startswith(arxiv_abs("")) or taken[cat] >= ARXIV_PER_CATEGORY:
            continue
        taken[cat] += 1
        out.append(FeedEntry(" ".join((en.findtext(f"{ATOM}title") or "").split()), link,
                             parse_date(en.findtext(f"{ATOM}published")),
                             html.escape(" ".join((en.findtext(f"{ATOM}summary") or "").split()))))
    return out


def fetch_hub(src: Source, store=None, now: datetime | None = None, client: httpx.Client | None = None) -> list[FeedEntry]:
    """The hub's current entries. Same call shape as the sitemap and page adapters; store is not needed here."""
    now = now or datetime.now(UTC)
    own = client is None
    client = client or httpx.Client(headers={"User-Agent": USER_AGENT}, timeout=30, follow_redirects=True)
    try:
        if src.id == "hn":
            return hacker_news(now, client)
        if src.id == "lobsters":
            return lobsters(client)
        if src.id == "hf-papers":
            return hf_papers(client)
        if src.id == "arxiv":
            return arxiv(ARXIV_CATEGORIES, client)
        raise ValueError(f"no hub adapter for {src.id!r}")
    finally:
        if own:
            client.close()
