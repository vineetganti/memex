"""The daily job (ingest.py) and the run limits in daily.py: the grading budget and the order that shares it between
feeds, the dry run that changes nothing, the old pipeline's pending articles, and the run record."""
from datetime import timedelta

import pytest

from memex.daily import ReadOnlyStore, priority_order, run_feed, url_key
from memex.db.store import Store
from memex.ingest import BACKDATED_CALLS, grade_legacy, healthy, run_daily
from memex.schemas import Document
from memex.sources.registry import Source
from memex.summarize.backend import ClaudeUnavailable, LLMError
from tests.test_daily import BODY, NOW, A, B, entry, fake_grade

MKT = Source("m", "Markets", "markets", "rss", "https://m.dev/feed", section="india")
SCI = Source("s", "Science", "science", "rss", "https://s.dev/feed", section="space")


def slugs(order):
    return [e.link.rsplit("/", 1)[-1] for _, e in order]


def test_feeds_take_turns_and_sources_take_turns_within_a_feed():
    lists = [(A, [entry("a1", 1), entry("a2", 1), entry("a3", 1)]), (B, [entry("b1", 2), entry("b2", 2)]),
             (MKT, [entry("m1", 3)]), (SCI, [entry("s1", 1), entry("s2", 1)])]
    order = slugs(priority_order(lists, NOW))
    assert len(order) == 8
    # one candidate per feed per round: the first three cover all three feeds, whatever the day
    assert {o[0] for o in order[:3]} == {"a", "m", "s"} or {o[0] for o in order[:3]} == {"b", "m", "s"}
    eng = [o for o in order if o[0] in "ab"]
    assert eng == ["a1", "b1", "a2", "b2", "a3"]  # within engineering: A (newest post) first, then turns
    assert order.index("m1") < order.index("a2")  # one markets post comes before engineering's second


def test_the_feed_that_starts_a_round_moves_on_each_day():
    lists = [(A, [entry("a1")]), (MKT, [entry("m1")]), (SCI, [entry("s1")])]
    firsts = {slugs(priority_order(lists, NOW + timedelta(days=d)))[0] for d in range(3)}
    assert firsts == {"a1", "m1", "s1"}


def test_the_budget_stops_grading_and_leaves_the_rest_for_the_next_run(tmp_path):
    feeds = {A.url: [entry("p1"), entry("p2"), entry("p3")], B.url: [entry("q1")]}
    store = Store(tmp_path / "t.sqlite")
    rep = run_feed(store=store, sources=[A, B], now=NOW, fetch=lambda u: feeds[u], log=lambda m: None, grade=fake_grade(),
                   max_calls=2)
    assert rep.calls["fresh"] == 2 and len(rep.items) == 2 and rep.over_budget == 2
    graded = {a["url"].rsplit("/", 1)[-1] for a in store.articles()}
    assert "q1" in graded  # B's only post is in the first round, ahead of A's second
    left = [s for s in ("p1", "p2", "p3", "q1") if s not in graded]
    assert all(not store.seen(url_key(f"https://x.dev/{s}")) for s in left)  # new again tomorrow


def test_a_failed_call_still_uses_the_budget(tmp_path):
    def boom(doc):
        raise LLMError("usage limit")

    feeds = {A.url: [entry("p1"), entry("p2")], B.url: [entry("q1")]}
    rep = run_feed(store=Store(tmp_path / "t.sqlite"), sources=[A, B], now=NOW, fetch=lambda u: feeds[u],
                   log=lambda m: None, grade=boom, max_calls=2)
    assert rep.calls["fresh"] == 2 and len(rep.llm_errors) == 2 and rep.over_budget == 1


def test_a_dry_run_counts_what_it_would_grade_and_writes_nothing(tmp_path):
    old = Source("old", "Old", "engineering", "rss", "https://old.dev/feed", section="india")
    feeds = {A.url: [entry("p1"), entry("p2")], B.url: [entry("q1")], old.url: [entry("o1", days_old=30)]}
    store = Store(tmp_path / "t.sqlite")
    graded, fetched = [], []
    rep = run_feed(store=store, sources=[A, B, old], now=NOW, fetch=lambda u: feeds[u], log=lambda m: None, max_calls=2,
                   grade=lambda d: graded.append(d) or fake_grade()(d), ensure=lambda d: fetched.append(d) or (d, "ok"),
                   dry_run=True)
    assert rep.calls["fresh"] == 2 and rep.over_budget == 1 and rep.calls["backdated"] == 1 and rep.archive_lists == 1
    assert graded == [] and fetched == []
    assert store.articles() == [] and not any(store.seen(url_key(f"https://x.dev/{s}")) for s in ("p1", "p2", "q1", "o1"))


def test_the_read_only_store_reads_through_and_drops_writes(tmp_path):
    store = Store(tmp_path / "t.sqlite")
    store.mark_seen("k1", "a", "https://x.dev/1", "t", "graded")
    ro = ReadOnlyStore(store)
    ro.mark_seen("k2", "a", "https://x.dev/2", "t", "graded")
    assert ro.seen("k1") and not store.seen("k2")
    assert ro.add_sources([{"id": "x"}]) == 0


# The old pipeline's articles: imported as 'pending', graded a few a day.

def add_pending(store, slug, *, rating=None, days_old=20, title=None):
    key, url = url_key(f"https://x.dev/{slug}"), f"https://x.dev/{slug}"
    published = (NOW - timedelta(days=days_old)).isoformat()
    title = title or f"Post {slug}"
    if isinstance(store, Store):
        store.db.execute("INSERT INTO articles (url_key, source_id, url, host, title, published, state, via)"
                         " VALUES (?, 'legacy', ?, 'x.dev', ?, ?, 'pending', 'legacy')", (key, url, title, published))
        if rating:
            store.db.execute("INSERT INTO legacy_ratings (url_key, rating) VALUES (?, ?)", (key, rating))
        store.db.commit()
    else:
        store._exec("insert into articles (url_key, source_id, url, host, title, published_at, state, via)"
                    " values (%s, 'legacy', %s, 'x.dev', %s, %s, 'pending', 'legacy')", (key, url, title, published))
        if rating:
            store._exec("insert into legacy_ratings (url_key, rating) values (%s, %s)", (key, rating))
    return key


def fetched(doc: Document):
    return doc.model_copy(update={"body_text": "Latency fell by 42 percent after the change. " * 60, "full_text": True}), "ok"


def test_pending_articles_come_rated_first_best_rating_first_then_newest(store):
    add_pending(store, "new", days_old=1)
    add_pending(store, "older", days_old=9)
    add_pending(store, "good", rating=3)
    add_pending(store, "top", rating=5)
    add_pending(store, "skip", rating=1)
    assert [r["url"].rsplit("/", 1)[-1] for r in store.pending_articles(10)] == ["top", "good", "skip", "new", "older"]
    assert len(store.pending_articles(2)) == 2


def test_legacy_articles_are_graded_up_to_the_limit_and_kept_as_legacy(store):
    for s, r in (("t1", 5), ("t2", 3), ("t3", None)):
        add_pending(store, s, rating=r)
    out = grade_legacy(store, limit=2, ensure=fetched, grade=fake_grade({"t2": 2}), log=lambda m: None)
    assert out["calls"] == 2 and out["admitted"] == 1 and out["rejected"] == 1
    rows = {a["url"].rsplit("/", 1)[-1]: a for a in store.articles()}
    assert rows["t1"]["state"] == "admitted" and rows["t1"]["via"] == "legacy" and rows["t1"]["published"]
    assert rows["t2"]["state"] == "rejected" and rows["t2"]["reason"] == "low_quality"
    assert rows["t3"]["state"] == "pending"  # tomorrow's
    assert [r["url"].rsplit("/", 1)[-1] for r in store.pending_articles(10)] == ["t3"]


def test_an_unreadable_legacy_page_is_rejected_for_good_and_a_blocked_one_waits(store):
    add_pending(store, "gone", rating=5)
    add_pending(store, "blocked", rating=3)
    reasons = {"gone": "paywalled", "blocked": "blocked"}
    out = grade_legacy(store, limit=5, ensure=lambda d: (None, reasons[d.url.rsplit("/", 1)[-1]]), grade=fake_grade(),
                       log=lambda m: None)
    assert out["calls"] == 0 and out["paywalled"] == 1 and out["blocked"] == 1
    rows = {a["url"].rsplit("/", 1)[-1]: a for a in store.articles()}
    assert (rows["gone"]["state"], rows["gone"]["reason"]) == ("rejected", "unreadable:paywalled")
    assert rows["blocked"]["state"] == "pending"


def test_the_domain_gate_stops_an_off_domain_legacy_title_before_any_fetch(store, monkeypatch):
    from memex import embeddings

    monkeypatch.setattr(embeddings, "GATE_MARGIN", 2.0)  # nothing passes
    add_pending(store, "celebs", title="Ten celebrity weddings")
    out = grade_legacy(store, limit=5, ensure=lambda d: pytest.fail("fetched"), grade=fake_grade(), log=lambda m: None)
    assert out["outside_domains"] == 1 and store.articles()[0]["reason"] == "outside_domains"


# The whole job.

def job(store, feeds, **kw):
    kw.setdefault("grade", fake_grade())
    return run_daily(store, now=NOW, sources=[A, B], fetch=lambda u: feeds[u], ensure=fetched, review=False,
                     log=lambda m: None, **kw)


def test_the_job_grades_legacy_then_fresh_then_back_dated_and_records_the_run(tmp_path):
    store = Store(tmp_path / "t.sqlite")
    add_pending(store, "l1", rating=5)
    add_pending(store, "l2")
    feeds = {A.url: [entry("p1"), entry("old", days_old=30)], B.url: [entry("q1")]}
    summary = job(store, feeds)
    assert summary["calls"] == {"legacy": 2, "fresh": 2, "backdated": 1}
    assert summary["admitted"] == 5 and summary["archive_picked"] == 1 and summary["sources"]["synced"] > 100
    assert healthy(summary)
    runs = store.db.execute("SELECT ok, summary FROM runs").fetchall()
    assert len(runs) == 1 and runs[0][0] == 1


def test_legacy_grading_takes_its_calls_from_the_back_dated_budget(tmp_path, monkeypatch):
    from memex import ingest

    seen = {}
    real = ingest.run_feed

    def spy(*args, **kw):
        seen["tries"] = kw["archive_tries"]
        return real(*args, **kw)

    monkeypatch.setattr(ingest, "run_feed", spy)
    store = Store(tmp_path / "t.sqlite")
    for i in range(4):
        add_pending(store, f"l{i}")
    job(store, {A.url: [], B.url: []}, legacy_calls=3)
    assert seen["tries"] == BACKDATED_CALLS - 3


def test_a_run_where_every_call_fails_is_recorded_as_failed(tmp_path):
    def boom(doc):
        raise LLMError("token expired")

    store = Store(tmp_path / "t.sqlite")
    summary = job(store, {A.url: [entry("p1")], B.url: [entry("q1")]}, grade=boom)
    assert summary["model_errors"] == summary["calls"]["fresh"] == 2 and not healthy(summary)
    assert store.db.execute("SELECT ok FROM runs").fetchone()[0] == 0


def test_a_dry_run_of_the_job_writes_nothing(tmp_path):
    store = Store(tmp_path / "t.sqlite")
    add_pending(store, "l1")
    summary = job(store, {A.url: [entry("p1")], B.url: [entry("q1")]}, dry_run=True,
                  grade=lambda d: pytest.fail("graded in a dry run"))
    assert summary["dry_run"] and summary["calls"]["fresh"] == 2 and summary["calls"]["legacy"] == 1
    assert store.sources() == [] and store.db.execute("SELECT COUNT(*) FROM runs").fetchone()[0] == 0
    assert store.pending_articles(5)[0]["url"].endswith("/l1")


def test_the_run_record_works_on_postgres_too(store):
    store.save_run(started_at=NOW.isoformat(), ok=True, summary={"calls": {"fresh": 1}})
    if isinstance(store, Store):
        row = store.db.execute("SELECT ok, summary FROM runs").fetchone()
        assert row[0] == 1 and '"fresh": 1' in row[1]
    else:
        row = store._exec("select ok, summary from runs").fetchone()
        assert row[0] is True and row[1] == {"calls": {"fresh": 1}}


def test_the_job_summary_holds_no_text_that_could_identify_the_owner(tmp_path):
    store = Store(tmp_path / "t.sqlite")
    summary = job(store, {A.url: [entry("p1", body=BODY)], B.url: []})
    text = str(summary)
    assert "@" not in text and "http" not in text


def refused(doc):
    raise ClaudeUnavailable("claude reported an error (401): Failed to authenticate.", 401)


def test_a_rejected_token_stops_grading_at_the_first_call_and_fails_the_run(tmp_path):
    store = Store(tmp_path / "t.sqlite")
    feeds = {A.url: [entry("p1"), entry("p2"), entry("old", days_old=30)], B.url: [entry("q1")]}
    summary = job(store, feeds, grade=refused)
    assert summary["calls"] == {"legacy": 0, "fresh": 1} and summary["over_budget"] == 2
    assert summary["stopped"].startswith("401") and not healthy(summary)
    assert store.db.execute("SELECT ok FROM runs").fetchone()[0] == 0
    assert not any(store.seen(url_key(f"https://x.dev/{s}")) for s in ("p1", "p2", "q1"))  # all new again tomorrow


def test_a_refusal_in_the_legacy_step_skips_the_rest_of_the_grading(tmp_path):
    store = Store(tmp_path / "t.sqlite")
    add_pending(store, "l1")
    add_pending(store, "l2")
    summary = job(store, {A.url: [entry("p1"), entry("old", days_old=30)], B.url: [entry("q1")]}, grade=refused)
    assert summary["calls"] == {"legacy": 1} and summary["legacy"]["stopped"] == 401
    assert summary["sources"]["ok"] == 2 and summary["stopped"] and not healthy(summary)
    assert len(store.pending_articles(5)) == 2  # both wait for a run with a working token


def test_a_failed_source_is_kept_with_its_error_type_and_status_and_no_url():
    from memex.ingest import short_reason

    assert short_reason("HTTPStatusError: Client error '403 Forbidden' for url 'https://x.dev/feed'") == "HTTPStatusError 403"
    assert short_reason("ReadTimeout: The read operation timed out") == "ReadTimeout"
