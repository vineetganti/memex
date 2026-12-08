"""The daily job: everything one morning run does, within fixed limits. `memex daily` runs it, by hand or from
.github/workflows/daily.yml at 05:00 IST.

1. The registry's new sources go into the sources table (sync_registry).
2. The old pipeline's articles that were never graded: at most LEGACY_CALLS a day, the ones the owner rated first
   (their grades seed the first taste profile in phase 3), until none are left.
3. Every feed and the discovered sources (daily.run_feed over ALL), with at most FRESH_CALLS grading calls, shared
   between the feeds by daily.priority_order. What the budget does not reach waits for the next run.
4. Back-dated picks with what is left of BACKDATED_CALLS after step 2: up to ARCHIVE_PICKS older articles.
5. Feed discovery (bounded by discover.py's limits), and on Mondays (IST) the review of discovered sources.
6. On Postgres, for each reader: learn from what they did with their cards, and pick today's (rank/job.py).
7. One row in `runs` with what the run used, which the app reads for its "Updated 05:31" line.

The Claude budget is the subscription's: FRESH_CALLS + BACKDATED_CALLS = 60 calls a day at most.

A dry run fetches the feeds and runs the free checks, then reports what it would fetch and grade; it fetches no
article page, calls no model and writes nothing (daily.ReadOnlyStore).

Called by: cli.py (`memex daily`). Tests: tests/test_ingest.py."""
import re
from collections import Counter
from collections.abc import Callable
from datetime import UTC, datetime, timedelta, timezone

from pydantic import ValidationError

from memex import embeddings
from memex.config import settings
from memex.daily import (
    ALL,
    TRANSIENT,
    ReadOnlyStore,
    Report,
    _usage_since,
    run_feed,
    word_count,
)
from memex.db.store import PoolStore, open_store
from memex.embeddings import DomainGate, article_text, gate_text
from memex.schemas import Document, Grade
from memex.sources import discover
from memex.sources.article import ensure_full_text
from memex.summarize.backend import ClaudeUnavailable, LLMError
from memex.summarize.checks import unverified_numbers
from memex.summarize.grade import admit, grade_article

FRESH_CALLS = 45
BACKDATED_CALLS = 15
LEGACY_CALLS = 10  # taken from the back-dated budget while the old pipeline's articles last
ARCHIVE_PICKS = 3  # the feed shows 3 back-dated cards a day; picks that are never shown stay in the pool
DAYS = 3  # fresh means published in the last DAYS days (hubs and adapters pick their own)
PER_SOURCE_CAP = 5
MAX_DOCS = 150  # candidates looked at in one run, at most: bounds the page fetches when many are unreadable
LEGACY_LOOKAHEAD = 3  # pending rows read per call allowed, since some are stopped by the gate or unreadable
IST = timezone(timedelta(hours=5, minutes=30))
REVIEW_WEEKDAY = 0  # Monday, in IST


def grade_legacy(store: PoolStore, *, limit: int, ensure: Callable[[Document], tuple[Document | None, str]] = ensure_full_text,
                 grade: Callable[[Document], Grade] = grade_article, embed: embeddings.Embed | None = None,
                 dry_run: bool = False, log: Callable[[str], None] = print) -> Counter:
    """Grade up to `limit` of the old pipeline's pending articles. Each is fetched again (the text was never stored),
    graded with today's prompt and saved as admitted or rejected with via 'legacy'. One the domain gate stops, or whose
    page is gone or paywalled, is rejected with the reason and not tried again; one that fails for a passing reason
    (blocked, a network error, a model error) stays pending. Returns counts: calls, admitted, rejected and the reasons,
    and `stopped`, the HTTP status, when Claude refused in a way every later call would share."""
    out: Counter = Counter()
    if limit <= 0:
        return out
    embed = embed or embeddings.default_embed
    gate = DomainGate(embed)
    for row in store.pending_articles(limit * LEGACY_LOOKAHEAD):
        if out["calls"] >= limit:
            break
        key, title = row["url_key"], row["title"] or ""
        if title and not title.startswith("http") and not gate.score([gate_text(title)])[0].passes:
            store.set_article_state(key, "rejected", "outside_domains")
            out["outside_domains"] += 1
            continue
        if dry_run:
            out["calls"] += 1
            continue
        doc, why = ensure(Document(id=f"legacy:{key}", source_id=row["source_id"], source_type="page", title=title,
                                   url=row["url"], body_text="", full_text=False))
        if doc is None:
            out[why] += 1
            if why not in TRANSIENT:
                store.set_article_state(key, "rejected", f"unreadable:{why}")
            continue
        out["calls"] += 1
        try:
            item = grade(doc)
        except ClaudeUnavailable as ex:  # a rejected token or the usage limit: every later call would fail too
            out["model_errors"] += 1
            out["stopped"] = ex.status
            log(f"Stopped grading: {str(ex)[:200]}")
            return out
        except (LLMError, ValidationError) as ex:
            out["model_errors"] += 1
            log(f"  [legacy] model error: {str(ex)[:200]}")
            continue
        reason = admit(item)
        store.save_article(url_key=key, grade=item, published=row["published"], state="rejected" if reason else "admitted",
                           unverified=unverified_numbers(doc.body_text, f"{item.summary_2_lines} {item.why_it_matters}"),
                           reason=reason, via="legacy", embedding=embed([article_text(item.title, item.summary_2_lines)])[0],
                           word_count=word_count(doc.body_text))
        out["rejected" if reason else "admitted"] += 1
        log(f"  [legacy] q{item.quality} {'rejected (' + reason + ')' if reason else 'admitted'}: {item.title[:70]}")
    return out


def short_reason(error: str) -> str:
    """A feed error cut to its type and HTTP status ('HTTPStatusError 403', 'ReadTimeout'): enough to tell a site that
    blocks GitHub's runners from one that was slow, with no URL in the public log."""
    status = re.search(r"'(\d{3})\b", error)
    return error.split(":", 1)[0] + (f" {status.group(1)}" if status else "")


def stop_reason(status: int) -> str | None:
    """Why grading stopped, in words for the public log and the `runs` row (docs/OPERATIONS.md has the fixes)."""
    if not status:
        return None
    if status == 429:
        return "429: the Claude subscription's usage limit was reached"
    return f"{status}: Claude rejected the token in CLAUDE_CODE_OAUTH_TOKEN"


def summarise(report: Report, legacy: Counter, *, dry_run: bool, synced: int, found: list[str],
              changes: list[tuple[str, str, str]], errors: list[str]) -> dict:
    """What the run did, as counts and source ids only: it is stored in `runs` and printed to a public log."""
    calls = dict(report.calls) | {"legacy": legacy["calls"]}
    model_errors = len(report.llm_errors) + legacy["model_errors"]
    return {
        "dry_run": dry_run,
        "calls": calls,
        "budget": {"fresh": FRESH_CALLS, "backdated": BACKDATED_CALLS},
        "admitted": len(report.items) + legacy["admitted"],
        "archive_picked": len(report.archive_picked),
        "rejected": dict(report.rejected),
        "skipped": dict(report.skipped),
        "legacy": dict(legacy),
        "over_budget": report.over_budget,
        "over_cap": report.over_cap,
        "model_errors": model_errors,
        "stopped": stop_reason(legacy["stopped"] or report.stopped),
        "sources": {"ok": report.sources_ok, "failed": {sid: short_reason(why) for sid, why in report.feed_errors}, "synced": synced,
                    "discovered": found, "review": [f"{sid}: {state}" for sid, state, _ in changes]},
        "errors": errors,
        "seconds": round(report.seconds),
        "usage": report.usage,
    }


def healthy(summary: dict) -> bool:
    """A run failed when no source could be read, when Claude refused in a way that stopped grading (a rejected token,
    the usage limit), when every grading call failed, or when the day's cards could not be picked: the job then exits with an error so the failure is seen, and
    the app keeps showing yesterday's cards."""
    calls = sum(summary["calls"].values())
    picked = not any(e.startswith("rank:") for e in summary["errors"])
    return (summary["sources"]["ok"] > 0 and not summary["stopped"] and picked
            and not (calls and summary["model_errors"] >= calls))


def run_daily(store: PoolStore | None = None, *, now: datetime | None = None, dry_run: bool = False, review: bool | None = None,
              legacy_calls: int = LEGACY_CALLS, log: Callable[[str], None] = print, **feed_kwargs) -> dict:
    """One morning run (the module docstring has the steps). feed_kwargs go to run_feed (tests pass their stand-ins for
    fetching and grading through it). Returns the summary, also stored in `runs` unless this is a dry run."""
    now = now or datetime.now(UTC)
    started = now.isoformat()
    store = store or open_store()
    if dry_run:
        store = ReadOnlyStore(store)
    errors: list[str] = []
    usage_offset = settings.usage_log.stat().st_size if settings.usage_log.exists() else 0
    synced = discover.sync_registry(store)
    legacy = grade_legacy(store, limit=min(legacy_calls, BACKDATED_CALLS), dry_run=dry_run, log=log,
                          **{k: feed_kwargs[k] for k in ("ensure", "grade", "embed") if k in feed_kwargs})
    stopped = bool(legacy["stopped"])  # then the feeds are still read (their failures are worth knowing), but not graded
    report = run_feed(ALL, days=DAYS, per_source_cap=PER_SOURCE_CAP, max_docs=MAX_DOCS, max_calls=0 if stopped else FRESH_CALLS,
                      archive_per_run=ARCHIVE_PICKS, archive_tries=0 if stopped else BACKDATED_CALLS - legacy["calls"], dry_run=dry_run,
                      store=store, now=now, log=log, **feed_kwargs)
    found: list[str] = []
    changes: list[tuple[str, str, str]] = []
    if not dry_run:  # discovery fetches article pages, which a dry run does not do
        try:
            found = [row["id"] for row in discover.discover(store, now=now)]
        except Exception as ex:  # noqa: BLE001 -- a new source is a bonus; the run's articles are already stored
            errors.append(f"discover: {type(ex).__name__}")
        if review if review is not None else now.astimezone(IST).weekday() == REVIEW_WEEKDAY:
            try:
                changes = discover.review(store, now=now)
            except Exception as ex:  # noqa: BLE001 -- as for discovery
                errors.append(f"review: {type(ex).__name__}")
    cards = None
    if not dry_run and hasattr(store, "conn"):  # the reader's tables exist only on Postgres (Supabase)
        from memex.rank.job import learn_and_pick

        try:
            cards = learn_and_pick(store, now, log=log)
        except Exception as ex:  # noqa: BLE001 -- recorded and fails the run: without it there are no cards today
            errors.append(f"rank: {type(ex).__name__}: {str(ex)[:120]}")
            log(f"Picking the cards failed: {type(ex).__name__}: {str(ex)[:200]}")
    summary = summarise(report, legacy, dry_run=dry_run, synced=synced, found=found, changes=changes, errors=errors)
    summary["feed"] = cards
    summary["usage"] = _usage_since(usage_offset)  # the whole run's, legacy grading included
    if not dry_run:
        store.save_run(started_at=started, ok=healthy(summary), summary=summary)
    return summary
