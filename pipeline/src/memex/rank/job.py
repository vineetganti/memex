"""The daily job's last step, once the pool is graded: for each reader, learn from what they did with their cards and
pick today's.

1. Engagement: every card ever shown, scored from the reads, saves and clears since taste_reset_at (engagement.py).
2. Taste: the profile built again from those scores, plus the old pipeline's ratings while use_seed is on, and the
   saved points from every article still saved (taste.py). Both are stored, replacing yesterday's.
3. The reading streak's final days (streak.py), worked out again for the last week, whatever taste_reset_at says:
   the streak is about reading, not about the profile.
4. Today's cards (feed.py), unless the reader already has cards for today (a second run on the same day changes
   nothing), with the header note: the topics today leans toward and yesterday's counts.

Today is the reader's local date (readers.tz). The random draws are seeded by the reader and the date, so a run that is
repeated picks the same cards. Called by ingest.run_daily on Postgres; returns counts only, for the public log."""
import uuid
from collections import Counter
from collections.abc import Callable
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import numpy as np

from memex.db.pg_store import PgStore
from memex.db.readers import Reader, ReaderTables
from memex.rank import feed, streak, taste
from memex.rank.engagement import Engagement, Shown, engagement

LIKED_E = 0.6  # a read at least this good can be named in "Close to ..."


def _rng(reader_id: str, day) -> np.random.Generator:
    return np.random.default_rng([uuid.UUID(reader_id).int % 2**32, day.toordinal()])


def learn(tables: ReaderTables, reader: Reader, now: datetime, seed: list | None = None,
          kept: list[dict] | None = None) -> tuple[taste.Profile, dict, list[dict], dict[int, Engagement]]:
    """Engagement and the profile for one reader, saved. kept: the articles still saved (ReaderTables.saved_articles),
    read here when not given. Returns the profile, the shown cards by article id, the signals' source rows (for "Close
    to ...") and the scores."""
    shown = tables.shown(reader.id)
    by_id = {r["id"]: r for r in shown}
    scored = engagement([Shown(r["id"], r["feed_date"], r["position"], r["word_count"]) for r in shown],
                        tables.reads(reader.id, reader.taste_reset_at), tables.clears(reader.id, reader.taste_reset_at),
                        reader.tz, tables.saves(reader.id, reader.taste_reset_at))
    signals = [taste.Signal(a, g.e, g.at, by_id[a]["vec"], taste.features(by_id[a], by_id[a]["slot"]))
               for a, g in scored.items()]
    if reader.use_seed:
        signals += taste.seed_signals(seed if seed is not None else tables.seed(), reader.taste_reset_at or reader.created_at)
    profile = taste.build(signals, now)
    kept = tables.saved_articles(reader.id) if kept is None else kept
    profile.saved = taste.saved_points([(r["vec"], r["saved_at"]) for r in kept], now)
    tables.save_learning(reader, scored, profile)
    return profile, by_id, shown, scored


def _yesterday(shown: list[dict], scored: dict[int, Engagement], day) -> dict:
    cards = [r for r in shown if r["feed_date"] == day]
    bands = Counter(scored[r["id"]].parts.get("band") for r in cards if r["id"] in scored)
    opened = sum(n for band, n in bands.items() if band not in ("passed_over", "cleared", "saved"))
    return {"shown": len(cards), "opened": opened, "finished": bands.get("finished", 0), "cleared": bands.get("cleared", 0)}


def learn_and_pick(store: PgStore, now: datetime, log: Callable[[str], None] = print) -> dict:
    tables = ReaderTables(store)
    readers = tables.readers()
    out = {"readers": len(readers), "cards": [], "learned_from": [], "skipped_today": 0, "days_checked": 0}
    if not readers:
        return out
    names = tables.source_names()
    seed = tables.seed() if any(r.use_seed for r in readers) else []
    for reader in readers:
        today = now.astimezone(ZoneInfo(reader.tz)).date()
        kept = tables.saved_articles(reader.id)
        profile, by_id, shown, scored = learn(tables, reader, now, seed, kept)
        out["learned_from"].append(len(scored))
        days = streak.days([Shown(r["id"], r["feed_date"], r["position"], r["word_count"]) for r in shown],
                           tables.openings(reader.id), reader.tz, now, since=today - timedelta(days=streak.RECHECK_DAYS))
        tables.save_days(reader.id, days)
        out["days_checked"] += len(days)
        if tables.has_feed(reader.id, today):
            out["skipped_today"] += 1
            continue
        pool = tables.pool(reader.id)
        good = sorted((g.at, a) for a, g in scored.items() if g.e >= LIKED_E and by_id[a]["vec"] is not None)
        liked = [feed.Liked(by_id[a]["title"], by_id[a]["vec"], scored[a].e) for _, a in reversed(good)]
        saved = [feed.Liked(r["title"], r["vec"], 1.0, saved=True) for r in reversed(kept)]  # newest first
        cards = feed.pick(pool, profile, now=now, rng=_rng(reader.id, today), liked=liked, saved=saved, source_names=names)
        recent = {t for a, g in scored.items() if g.e > 0 and now - g.at <= timedelta(days=taste.FOCUS_DAYS)
                  for t in by_id[a].get("topics") or ()}
        rows_by_id = {r["id"]: r for r in pool.rows}
        tables.save_feed(reader.id, today, cards, feed.leans_toward(cards, rows_by_id, recent),
                         _yesterday(shown, scored, today - timedelta(days=1)))
        out["cards"].append(len(cards))
        log(f"cards for {today}: {len(cards)} ({dict(Counter(c.slot for c in cards))}) from a pool of {len(pool.rows)}")
    tables.drop_old_snapshots()
    return out
