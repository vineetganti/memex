"""What one shown card's reading was worth: a score e from -0.5 to 1.0, from what the app recorded.

The app records each opening of an article (reads: active time, which pauses after 45 s without a touch or a scroll and
while the app is in the background, and the furthest point reached on the page), each save and each Clear. From those:

- expected time T = words / 230 a minute, kept between 30 s and 20 min (DEFAULT_WORDS when the count is unknown)
- time share t = active time / T, at most 1; depth d = furthest point / 0.8 (80% down counts as the end), at most 1
- completion c = min(t, d): a phone left open, or a flick to the bottom, does not count as reading

| What happened                                  | e                  |
|------------------------------------------------|--------------------|
| opened, but less than 10 s of reading in all   | -0.5 (a bounce)    |
| c < 0.15                                       | -0.2 (glanced)     |
| c 0.15-0.4                                     | +0.2 (skimmed)     |
| c 0.4-0.75                                     | +0.6 (read)        |
| c >= 0.75                                      | +1.0 (to the end)  |
| opened again on a later day, saved, shared     | +0.3 each, e at most 1.0 |
| not opened, but saved from the card            | +0.3 (saved)       |
| not opened, shown above a card that was opened | -0.1 (passed over) |
| not opened, then cleared                       | -0.1               |
| not opened, below the last card opened         | no signal          |
| a day the app was not opened                   | no signal          |

Every number is a module constant, tuned in phase 5. Called by the daily job before taste.py; pure, so the tests and the
simulations need no database."""
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, time
from zoneinfo import ZoneInfo

WORDS_PER_MINUTE = 230
MIN_EXPECTED_S, MAX_EXPECTED_S = 30, 20 * 60
DEFAULT_WORDS = 4 * WORDS_PER_MINUTE  # an article graded before word counts were kept: a 4-minute read
END_DEPTH = 0.8
BOUNCE_MS = 10_000
BANDS = ((0.15, -0.2, "glanced"), (0.4, 0.2, "skimmed"), (0.75, 0.6, "read"))  # (c below, e, name); above all: FINISHED
FINISHED = (1.0, "finished")
BOUNCE = -0.5
BONUS = 0.3
PASSED_OVER = -0.1
CLEARED = -0.1
SAVED_UNREAD = BONUS  # saved from the card, not opened (yet)


@dataclass(frozen=True)
class Shown:
    """A card on a feed day."""
    article_id: int
    feed_date: date
    position: int
    word_count: int | None = None


@dataclass(frozen=True)
class Read:
    """One opening of an article in the app."""
    article_id: int
    opened_at: datetime
    active_ms: int
    max_depth: float
    saved: bool = False
    shared: bool = False


@dataclass(frozen=True)
class Save:
    """An article in the reader's Saved list (the saves table), from a card or from the reader's toolbar."""
    article_id: int
    saved_at: datetime


@dataclass(frozen=True)
class Clear:
    feed_date: date
    cleared_at: datetime


@dataclass
class Engagement:
    e: float
    at: datetime  # when it was learned: the first opening, or the feed day for a card passed over or cleared
    parts: dict = field(default_factory=dict)  # how e was reached, kept in the engagement table


def expected_seconds(words: int | None, wpm: float = WORDS_PER_MINUTE) -> float:
    """How long the article takes to read at wpm words a minute (the streak passes the reader's own pace)."""
    return min(MAX_EXPECTED_S, max(MIN_EXPECTED_S, (words or DEFAULT_WORDS) / wpm * 60))


def completion(active_ms: int, max_depth: float, words: int | None, wpm: float = WORDS_PER_MINUTE) -> tuple[float, float, float]:
    """(c, t, d) for the reading of one article."""
    t = min(1.0, active_ms / 1000 / expected_seconds(words, wpm))
    d = min(1.0, max_depth / END_DEPTH)
    return min(t, d), t, d


def score_reads(reads: list[Read], words: int | None, tz: ZoneInfo, saved: bool = False) -> Engagement:
    """One article's openings, taken together: their active time adds up and the deepest point counts. saved: the
    article is in the Saved list (a save made in the reader also sets Read.saved)."""
    first = min(reads, key=lambda r: r.opened_at)
    active = sum(r.active_ms for r in reads)
    c, t, d = completion(active, max(r.max_depth for r in reads), words)
    parts: dict = {"c": round(c, 3), "t": round(t, 3), "d": round(d, 3), "active_s": round(active / 1000)}
    if active < BOUNCE_MS:
        e, parts["band"] = BOUNCE, "bounce"
    else:
        e, parts["band"] = next(((score, name) for below, score, name in BANDS if c < below), FINISHED)
    days = {r.opened_at.astimezone(tz).date() for r in reads}
    bonuses = [name for name, hit in (("reopened", len(days) > 1), ("saved", saved or any(r.saved for r in reads)),
                                      ("shared", any(r.shared for r in reads))) if hit]
    if bonuses:
        parts["bonus"] = bonuses
    return Engagement(min(1.0, e + BONUS * len(bonuses)), first.opened_at, parts)


def engagement(shown: list[Shown], reads: list[Read], clears: list[Clear], tz: str = "Asia/Kolkata",
               saves: Sequence[Save] = ()) -> dict[int, Engagement]:
    """Scores for the shown cards that carry a signal, by article id. Pass only the reads, clears and saves to learn
    from (the ones after taste_reset_at): a card with nothing to learn from is left out, never scored zero. A saved card
    is never counted as passed over or cleared: saving it was a choice."""
    zone = ZoneInfo(tz)
    saved = {s.article_id: s.saved_at for s in saves}
    by_article: dict[int, list[Read]] = defaultdict(list)
    for r in reads:
        by_article[r.article_id].append(r)
    days: dict[date, list[Shown]] = defaultdict(list)
    for s in shown:
        days[s.feed_date].append(s)
    out: dict[int, Engagement] = {}
    for day, cards in days.items():
        day_start = datetime.combine(day, time(), zone)
        opened = [s.position for s in cards if s.article_id in by_article]
        lowest_opened = max(opened, default=0)
        cleared = [c.cleared_at for c in clears if c.feed_date == day]
        for s in cards:
            if s.article_id in by_article:
                out[s.article_id] = score_reads(by_article[s.article_id], s.word_count, zone, s.article_id in saved)
            elif s.article_id in saved:
                out[s.article_id] = Engagement(SAVED_UNREAD, saved[s.article_id], {"band": "saved"})
            elif cleared:
                out[s.article_id] = Engagement(CLEARED, min(cleared), {"band": "cleared"})
            elif s.position < lowest_opened:
                out[s.article_id] = Engagement(PASSED_OVER, day_start, {"band": "passed_over"})
    return out
