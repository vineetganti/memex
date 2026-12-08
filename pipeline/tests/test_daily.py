"""One run over a feed (daily.run_feed) on the SQLite store: the window and cap, idempotent reruns, skip and retry
rules, rejected articles kept with why, the number check and near-duplicate titles, include prefixes."""
from datetime import datetime, timedelta, timezone

from memex.daily import run_feed, url_key
from memex.db.store import Store
from memex.schemas import Document, Grade
from memex.sources.registry import Source
from memex.sources.rss import FeedEntry
from memex.summarize.backend import LLMError
from memex.summarize.checks import unverified_numbers

NOW = datetime(2026, 11, 2, 12, 0, tzinfo=timezone.utc)
BODY = "<p>" + "Latency fell by 42 percent after the change. " * 60 + "</p>"  # long enough to count as full text
A = Source("a", "Blog A", "engineering", "rss", "https://a.dev/feed", section="bigtech")
B = Source("b", "Blog B", "engineering", "rss", "https://b.dev/feed", section="ai-lab")


def entry(slug, days_old=1, body=BODY, host="x.dev", title=None):
    return FeedEntry(title or f"Post {slug}", f"https://{host}/{slug}", NOW - timedelta(days=days_old), body)


def fake_grade(quality_by_slug=None, number=None):
    def grade(doc: Document):
        slug = doc.url.rsplit("/", 1)[-1]
        summary = "A summary with no figures." + (f" It reports {number} percent." if number else "")
        return Grade(domain="systems", topics=["performance"], category="core_engineering", type="article",
                     quality=(quality_by_slug or {}).get(slug, 4), confidence="high", is_promotional=False, breakthrough=False,
                     open_source=False, highlight_note="", summary_2_lines=summary, why_it_matters="w",
                     doc_id=doc.id, source=doc.source_id, title=doc.title, url=doc.url)
    return grade


def run(tmp_path, feeds, **kw):
    store = Store(tmp_path / "t.sqlite")
    return run_feed(store=store, sources=[A, B], now=NOW, fetch=lambda url: feeds[url], log=lambda m: None, **kw), store


def test_window_cap_and_ranking(tmp_path):
    feeds = {A.url: [entry("old", days_old=9), entry("p1", 1), entry("p2", 2), entry("p3", 2)], B.url: [entry("q1", 1)]}
    rep, _ = run(tmp_path, feeds, days=3, per_source_cap=2, grade=fake_grade({"q1": 5, "p1": 3}))
    slugs = [f.item.url.rsplit("/", 1)[-1] for f in rep.ranked()]
    assert "old" not in slugs  # outside the window
    assert len(slugs) == 3 and rep.over_cap == 1  # A had 3 new in window, cap 2
    assert slugs[0] == "q1"  # highest quality first
    assert rep.entries_in_window == 4


def test_second_run_is_idempotent(tmp_path):
    feeds = {A.url: [entry("p1")], B.url: [entry("q1")]}
    store = Store(tmp_path / "t.sqlite")
    calls = []
    kw = dict(store=store, sources=[A, B], now=NOW, fetch=lambda u: feeds[u], log=lambda m: None,
              grade=lambda d: calls.append(d.id) or fake_grade()(d))
    first = run_feed(**kw)
    second = run_feed(**kw)
    assert len(first.items) == 2 and len(second.items) == 0 and len(calls) == 2 and second.already_seen == 2


def test_skip_decisions_and_retry_rules(tmp_path):
    summary_only = entry("short", body="<p>teaser</p>")
    feeds = {A.url: [summary_only, entry("cut", body="<p>Teaser</p><a>Continue reading on Medium</a>")], B.url: []}
    store = Store(tmp_path / "t.sqlite")
    base = dict(store=store, sources=[A, B], now=NOW, fetch=lambda u: feeds[u], log=lambda m: None, grade=fake_grade())
    rep = run_feed(ensure=lambda d: (None, "blocked"), **base)
    assert rep.skipped["blocked"] == 1 and rep.skipped["paywalled"] == 1
    assert not store.seen(url_key(summary_only.link))  # transient: retried next run
    assert store.seen(url_key("https://x.dev/cut"))  # paywalled: final, not retried
    run_feed(ensure=lambda d: (None, "paywalled"), **base)
    assert store.seen(url_key(summary_only.link))  # a final reason is remembered


def test_model_error_is_not_marked_seen_and_feed_error_does_not_stop_run(tmp_path):
    def boom(doc):
        raise LLMError("rate limited")

    def fetch(url):
        if url == A.url:
            raise RuntimeError("down")
        return [entry("q1", host="b.dev")]

    store = Store(tmp_path / "t.sqlite")
    rep = run_feed(store=store, sources=[A, B], now=NOW, fetch=fetch, grade=boom, log=lambda m: None)
    assert [e[0] for e in rep.feed_errors] == ["a"] and len(rep.llm_errors) == 1 and not store.seen(url_key("https://b.dev/q1"))


def test_rejected_articles_are_stored_with_why_and_never_graded_again(tmp_path):
    def grader(doc):
        return fake_grade({"thin": 2})(doc).model_copy(update={"is_promotional": doc.url.endswith("/launch")})

    feeds = {A.url: [entry("good"), entry("thin"), entry("launch")], B.url: []}
    calls = []
    kw = dict(store=Store(tmp_path / "t.sqlite"), sources=[A, B], now=NOW, fetch=lambda u: feeds[u], log=lambda m: None,
              grade=lambda d: calls.append(d.url) or grader(d))
    rep = run_feed(**kw)
    assert [f.item.url.rsplit("/", 1)[-1] for f in rep.items] == ["good"]
    assert rep.rejected == {"low_quality": 1, "promotional": 1}
    rows = {r["url"].rsplit("/", 1)[-1]: r for r in kw["store"].articles()}
    assert rows["good"]["state"] == "admitted" and rows["good"]["topics"] == ["performance"] and rows["good"]["host"] == "x.dev"
    assert (rows["thin"]["state"], rows["thin"]["reason"]) == ("rejected", "low_quality") and rows["launch"]["reason"] == "promotional"
    run_feed(**kw)
    assert len(calls) == 3  # a rejection is final: nothing is graded twice


def test_numbers_check_and_near_duplicate_titles(tmp_path):
    feeds = {A.url: [entry("p1", title="Making Failure Diagnosis Reliable")], B.url: [entry("q1", title="Making failure diagnosis reliable!")]}
    rep, store = run(tmp_path, feeds, grade=fake_grade(number=99))
    assert all(f.unverified == ["99"] for f in rep.items)  # 99 is not in the article; 42 is, but was not claimed
    assert len(rep.items) == 1 and rep.skipped["near_duplicate"] == 1  # the second copy is neither fetched nor graded
    assert store.seen(url_key("https://x.dev/q1"))  # and it is not looked at again
    assert unverified_numbers("cut by 42 percent in 2026-07", "fell 42% since 2026-07-01 and 7 times") == ["7"]


def test_a_feed_with_include_prefixes_keeps_only_those_paths(tmp_path):
    sebi = Source("sebi", "SEBI", "regulation", "rss", "https://sebi.dev/feed", include=("/legal/",))
    feeds = {sebi.url: [entry("legal/circulars/c1", host="sebi.dev"), entry("enforcement/recovery/r1", host="sebi.dev")]}
    rep = run_feed(store=Store(tmp_path / "t.sqlite"), sources=[sebi], now=NOW, fetch=lambda u: feeds[u], grade=fake_grade(),
                   log=lambda m: None)
    assert [f.item.url for f in rep.items] == ["https://sebi.dev/legal/circulars/c1"] and rep.entries_in_window == 1


def test_rounding_is_supported_but_conversions_and_date_digits_are_not():
    assert unverified_numbers("speeds 73.3 and 126.9 tokens/s, 105.3 on 2K", "from about 73 to roughly 105-127 tokens/s") == []
    assert unverified_numbers("the offer is $9,800,000", "worth 9.8 million") == ["9.8"]  # unit conversion still flagged
    assert unverified_numbers("cut by 42 percent in 2026-07", "fell 42% and 7 times") == ["7"]
    assert unverified_numbers("a 15.52 gain", "up 15.5 percent") == []


# --- archive: old posts from blogs silent for 90+ days -------------------------------------------------------------
OLD = Source("old", "Old Blog", "engineering", "rss", "https://old.dev/feed", section="india")
OLD2 = Source("old2", "Older Blog", "engineering", "rss", "https://old2.dev/feed", section="india")


def archive_run(tmp_path, feeds, now=NOW, store=None, **kw):
    store = store or Store(tmp_path / "t.sqlite")
    base = dict(store=store, sources=[A, OLD, OLD2], now=now, fetch=lambda u: feeds[u], log=lambda m: None, grade=fake_grade())
    return run_feed(**{**base, **kw}), store


def test_a_blog_silent_for_90_days_resurfaces_one_old_post_per_run(tmp_path):
    feeds = {A.url: [entry("p1")],
             OLD.url: [entry("o1", 200, host="old.dev"), entry("o2", 300, host="old.dev")],
             OLD2.url: [entry("q1", 100, host="old2.dev")]}
    rep, store = archive_run(tmp_path, feeds)
    assert sorted(rep.dormant) == ["old", "old2"]
    assert len(rep.archive_picked) == 1  # limited: one per run, not one per dormant blog
    assert len(rep.items) == 2  # the fresh post plus the single archive pick
    picked = [r for r in store.articles(state="admitted") if r["via"] == "archive"]
    assert len(picked) == 1 and picked[0]["published"] is not None  # keeps the original date for display


def test_archive_rotates_across_blogs_by_day_and_never_repeats_a_post(tmp_path):
    feeds = {A.url: [], OLD.url: [entry("o1", 200, host="old.dev"), entry("o2", 300, host="old.dev")],
             OLD2.url: [entry("q1", 100, host="old2.dev")]}
    store = Store(tmp_path / "t.sqlite")
    sources_seen = []
    for day in range(4):
        rep, _ = archive_run(tmp_path, feeds, now=NOW + timedelta(days=day), store=store)
        sources_seen += [f.source.id for f in rep.items]
    assert sources_seen.count("old") == 2 and sources_seen.count("old2") == 1  # three posts exist, each used once
    assert len(set(sources_seen)) == 2 and len(sources_seen) == 3  # day 4: pool empty, nothing repeated


def test_an_old_post_the_model_rates_low_is_remembered_and_the_next_source_is_tried(tmp_path):
    feeds = {A.url: [], OLD.url: [entry("o1", 200, host="old.dev")], OLD2.url: [entry("q1", 100, host="old2.dev")]}
    rep, store = archive_run(tmp_path, feeds, grade=fake_grade({"o1": 2, "q1": 2}), archive_tries=3)
    assert rep.archive_picked == [] and rep.skipped["archive_not_worth_it"] == 2  # tries are bounded by the number of sources here
    assert store.seen(url_key("https://old.dev/o1")) and store.seen(url_key("https://old2.dev/q1"))  # not graded again tomorrow


def test_archive_can_be_turned_off_and_a_revived_blog_is_not_archived(tmp_path):
    feeds = {A.url: [], OLD.url: [entry("o1", 200, host="old.dev")], OLD2.url: [entry("q1", 2, host="old2.dev")]}
    rep, _ = archive_run(tmp_path, feeds, archive_per_run=0)
    assert rep.archive_picked == [] and rep.dormant == ["old"]  # old2 posted 2 days ago: a normal source again
    assert [f.source.id for f in rep.items] == ["old2"]


def test_archive_pick_is_marked_as_archive_and_keeps_its_original_date(tmp_path):
    feeds = {A.url: [], OLD.url: [entry("o1", 400, host="old.dev")], OLD2.url: []}
    _, store = archive_run(tmp_path, feeds, grade=fake_grade({"o1": 5}))
    rows = store.articles()
    assert len(rows) == 1 and rows[0]["via"] == "archive" and rows[0]["state"] == "admitted"
    assert rows[0]["published"][:4] == str((NOW - timedelta(days=400)).year)  # the original date is kept for display


def test_an_active_feeds_posts_older_than_14_days_are_back_dated_candidates(tmp_path):
    feeds = {A.url: [entry("new", 1), entry("mid", 10), entry("old", 40)], OLD.url: [], OLD2.url: []}
    rep, store = archive_run(tmp_path, feeds, days=3)
    assert rep.dormant == []  # A posted yesterday, and the other two feeds are empty: none is dormant
    assert rep.archive_picked == ["https://x.dev/old"]  # 10 days old is neither fresh (window 3) nor back-dated (14)
    assert {r["url"].rsplit("/", 1)[-1]: r["via"] for r in store.articles()} == {"new": "seed", "old": "archive"}
