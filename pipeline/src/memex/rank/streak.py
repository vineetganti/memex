"""The reading streak: how many feed days in a row the reader gave the day's cards a fair share of real reading.

Interest varies, so a day does not ask for every card to be read alike. It asks for two things:

1. **A fair look at every card**: at least LOOK_MS of reading and completion c >= LOOK_C (about a tenth of the
   article, in time and in scroll). A card cleared or never opened gets no look, so the day cannot count.
2. **Enough attention across the day**: each card's attention q = min(1, c / FULL_C), so a card read half-way (at the
   reader's own pace) is full attention and a quick look is a little. The day's attention is the mean of q weighted by
   sqrt(expected minutes): a long piece weighs more than a short one, but not so much that one long read carries the
   day. The day counts when it reaches DAY_SHARE. About half the cards read properly and the rest looked at passes;
   a quick look at all ten does not.

c is engagement.py's completion, min(time share, depth), with the time measured against the reader's own pace (pace()):
the median words a minute of their finished reads, pulled towards the population's 230 until there are enough of them
(PRIOR_READS) and kept within PACE_LIMITS. A fast reader is not marked down because the usual pace says they cannot
have read that far yet; a slow reader gains nothing they have not read, because depth has to be reached as well.

The bars are fixed, never adjusted to the reader's history: a bar that follows the reader drifts down when they coast,
which is a way to game it. Only the pace is personal, and it is bounded.

What keeps it honest, beyond the app's own rules (time pauses after 45 s without a touch and in the background):
- c needs time and depth together: a phone left open, or a flick to the bottom, is not reading.
- the database refuses impossible readings (supabase/migrations/20261208180000_streak.sql: check_read).
- credit(): a reading is credited no more active time than the wall-clock time it spans, and readings that overlap share
  that time, since one person reads one article at a time. Ten articles "read" at once count as one.
- pace() ignores readings faster than SKIM_WPM (a flick is not a pace) and stays within PACE_LIMITS, so faking a fast
  pace makes the time asked for at most 230/350 of the usual, and depth is still needed.
- the save, share and reopen bonuses never count: only reading does.

Reading for a feed day counts until DAY_ENDS the next morning, local time; after that the day is final. Days without
cards (a run that failed) are skipped, neither counting nor breaking the streak. Called by job.py, which stores the
final days in reading_days; the app counts the streak from those rows."""
import math
import statistics
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from memex.rank.engagement import (
    END_DEPTH,
    WORDS_PER_MINUTE,
    Shown,
    completion,
    expected_seconds,
)

LOOK_MS = 15_000  # a fair look: at least this much reading ...
LOOK_C = 0.1  # ... and this much completion
FULL_C = 0.5  # completion that counts as full attention to a card
DAY_SHARE = 0.6  # the weighted attention a day needs
DAY_ENDS = time(5)  # a feed day's reading counts until 05:00 the next morning
RECHECK_DAYS = 7  # final days worked out again each morning, for readings the phone sent late (offline)

PRIOR_READS = 5  # the population's pace counts as this many finished reads
PACE_LIMITS = (150, 350)  # words a minute: the personal pace stays within these
SKIM_WPM = 500  # a "finished" reading faster than this was a skim, not a pace
MIN_PACE_MS = 30_000  # and one shorter than this says nothing about pace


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
    looked: int  # cards with a fair look
    attention: float  # weighted, 0 to 1
    pace_wpm: int

    @property
    def counted(self) -> bool:
        return self.shown > 0 and self.looked == self.shown and self.attention >= DAY_SHARE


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


def pace(credited: list[tuple[Opening, int]], words: dict[int, int | None]) -> float:
    """The reader's words a minute, from the articles they finished (scrolled to the end): the median, shrunk towards
    WORDS_PER_MINUTE by PRIOR_READS, within PACE_LIMITS. Articles without a word count are left out."""
    by_article: dict[int, list[tuple[Opening, int]]] = defaultdict(list)
    for o, ms in credited:
        by_article[o.article_id].append((o, ms))
    rates = []
    for article_id, readings in by_article.items():
        n_words = words.get(article_id)
        ms = sum(m for _, m in readings)
        if not n_words or ms < MIN_PACE_MS or max(o.max_depth for o, _ in readings) < END_DEPTH:
            continue
        wpm = n_words / (ms / 60_000)
        if wpm <= SKIM_WPM:
            rates.append(wpm)
    if not rates:
        return float(WORDS_PER_MINUTE)
    n = len(rates)
    shrunk = (n * statistics.median(rates) + PRIOR_READS * WORDS_PER_MINUTE) / (n + PRIOR_READS)
    return min(PACE_LIMITS[1], max(PACE_LIMITS[0], shrunk))


def window_end(feed_date: date, tz: ZoneInfo) -> datetime:
    return datetime.combine(feed_date + timedelta(days=1), DAY_ENDS, tz)


def card_attention(active_ms: int, max_depth: float, words: int | None, wpm: float) -> tuple[bool, float]:
    """(a fair look?, attention q from 0 to 1) for one card's reading."""
    c = completion(active_ms, max_depth, words, wpm)[0]
    return active_ms >= LOOK_MS and c >= LOOK_C, min(1.0, c / FULL_C)


def days(shown: list[Shown], openings: list[Opening], tz: str, now: datetime, since: date | None = None) -> list[Day]:
    """The final feed days (window closed by now), from since on, oldest first. openings: all of the reader's, so that
    overlaps with any article (a saved one, an older card) are found and the pace has all the finished reads."""
    zone = ZoneInfo(tz)
    credited = credit(openings)
    wpm = pace(credited, {s.article_id: s.word_count for s in shown})
    by_day: dict[date, list[Shown]] = defaultdict(list)
    for s in shown:
        by_day[s.feed_date].append(s)
    out = []
    for day in sorted(by_day):
        end = window_end(day, zone)
        if end > now or (since and day < since):
            continue
        looked, weighted, total = 0, 0.0, 0.0
        for card in by_day[day]:
            mine = [(o, ms) for o, ms in credited if o.article_id == card.article_id and o.opened_at < end]
            look, q = card_attention(sum(ms for _, ms in mine), max((o.max_depth for o, _ in mine), default=0.0),
                                     card.word_count, wpm) if mine else (False, 0.0)
            w = math.sqrt(expected_seconds(card.word_count, wpm) / 60)
            looked += look
            weighted += w * q
            total += w
        out.append(Day(day, len(by_day[day]), looked, round(weighted / total, 3), round(wpm)))
    return out


def current_and_best(rows: list[Day]) -> tuple[int, int]:
    """The streak up to the latest final day, and the longest one. The app does the same with reading_days."""
    current = best = 0
    for d in sorted(rows, key=lambda d: d.feed_date):
        current = current + 1 if d.counted else 0
        best = max(best, current)
    return current, best
