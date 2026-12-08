"""The reading streak: how many feed days in a row every card was read for real.

A feed day counts when each of its cards (10, or fewer on a day the pool was thin) reached the "read" band of the
engagement score (engagement.py): completion c = min(time share, depth) of at least STREAK_MIN_C, with at least
BOUNCE_MS of reading. The bonuses for saving, sharing or opening again never count here: only reading does.

Reading for a feed day counts until DAY_ENDS the next morning, local time; after that the day is final. Days without
cards (a run that failed) are skipped, neither counted nor breaking the streak. A day with a cleared card cannot count.

What keeps the streak honest, beyond the app's own rules (time pauses after 45 s without a touch and in the background):
- c needs time and depth together: a phone left open, or a flick to the bottom, is not reading.
- the database refuses impossible readings (supabase/migrations/20261208180000_streak.sql: check_read).
- credit() below: a reading is credited no more active time than the wall-clock time it spans, and readings that overlap
  share that time, since one person reads one article at a time. Ten articles "read" at once count as one.
Called by job.py, which stores the final days in reading_days; the app counts the streak from those rows."""
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from memex.rank.engagement import BOUNCE_MS, Shown, completion

STREAK_MIN_C = 0.4  # the "read" band
DAY_ENDS = time(5)  # a feed day's reading counts until 05:00 the next morning
RECHECK_DAYS = 7  # final days worked out again each morning, for readings the phone sent late (offline)


@dataclass(frozen=True)
class Opening:
    """One reading as the server recorded it. ended_at: closed_at, or the last time the server heard of it."""
    article_id: int
    opened_at: datetime
    ended_at: datetime
    active_ms: int
    max_depth: float


@dataclass(frozen=True)
class Day:
    feed_date: date
    shown: int
    read_enough: int

    @property
    def counted(self) -> bool:
        return self.shown > 0 and self.read_enough == self.shown


def credit(openings: list[Opening]) -> list[tuple[Opening, int]]:
    """Each opening with the active time it may be credited: at most the time from its start to its end, where its
    start moves past the end of every earlier opening it overlaps."""
    out: list[tuple[Opening, int]] = []
    reached: datetime | None = None
    for o in sorted(openings, key=lambda o: (o.opened_at, o.ended_at)):
        start = o.opened_at if reached is None else max(o.opened_at, reached)
        span_ms = max(0.0, (o.ended_at - start).total_seconds() * 1000)
        out.append((o, int(min(o.active_ms, span_ms))))
        reached = o.ended_at if reached is None else max(reached, o.ended_at)
    return out


def window_end(feed_date: date, tz: ZoneInfo) -> datetime:
    return datetime.combine(feed_date + timedelta(days=1), DAY_ENDS, tz)


def read_enough(active_ms: int, max_depth: float, words: int | None) -> bool:
    return active_ms >= BOUNCE_MS and completion(active_ms, max_depth, words)[0] >= STREAK_MIN_C


def days(shown: list[Shown], openings: list[Opening], tz: str, now: datetime, since: date | None = None) -> list[Day]:
    """The final feed days (window closed by now), from since on, oldest first. openings: all of the reader's, so that
    overlaps with any article (a saved one, an older card) are found."""
    zone = ZoneInfo(tz)
    credited = credit(openings)
    by_day: dict[date, list[Shown]] = defaultdict(list)
    for s in shown:
        by_day[s.feed_date].append(s)
    out = []
    for day in sorted(by_day):
        end = window_end(day, zone)
        if end > now or (since and day < since):
            continue
        cards = by_day[day]
        done = 0
        for card in cards:
            mine = [(o, ms) for o, ms in credited if o.article_id == card.article_id and o.opened_at < end]
            if mine and read_enough(sum(ms for _, ms in mine), max(o.max_depth for o, _ in mine), card.word_count):
                done += 1
        out.append(Day(day, len(cards), done))
    return out


def current_and_best(rows: list[Day]) -> tuple[int, int]:
    """The streak up to the latest final day, and the longest one. The app does the same with reading_days."""
    current = best = 0
    for d in sorted(rows, key=lambda d: d.feed_date):
        current = current + 1 if d.counted else 0
        best = max(best, current)
    return current, best
