"""The reading streak (rank/streak.py): a day counts when every card had a fair look and the day's weighted attention
reaches the bar, at the reader's own pace; time claimed twice, or a pace that is really a flick, is not credited. Pure
functions, no database."""
from datetime import UTC, date, datetime, timedelta

import pytest

from memex.rank.engagement import Shown
from memex.rank.streak import (
    DAY_SHARE,
    Day,
    Opening,
    credit,
    current_and_best,
    days,
    pace,
)

DAY = date(2026, 12, 9)
START = datetime(2026, 12, 9, 2, 30, tzinfo=UTC)  # 08:00 IST
WORDS = 2300  # a 10-minute read at 230 words a minute
TZ = "Asia/Kolkata"
LATER = datetime(2026, 12, 12, tzinfo=UTC)


def cards(n=10, day=DAY, words=WORDS):
    return [Shown(i + 100 * (day.toordinal() % 10_000), day, i, words) for i in range(1, n + 1)]


def reading(shown, plan, start=START):
    """Read the cards in turn, back to back: plan is a list of (active minutes, depth), one per card; None skips it."""
    out, at = [], start
    for s, p in zip(shown, plan, strict=False):
        if p is None:
            continue
        minutes, depth = p
        out.append(Opening(s.article_id, at, at + timedelta(minutes=minutes), int(minutes * 60_000), depth))
        at += timedelta(minutes=minutes + 0.5)
    return out


def the_day(shown, openings, now=LATER):
    return days(shown, openings, TZ, now)[0]


DEEP = (5, 0.9)  # half of a 10-minute article: full attention
LOOK = (1.5, 0.3)  # a fair look: 15% of it


def test_interest_can_vary_deep_on_some_cards_and_a_fair_look_at_the_rest():
    shown = cards()
    day = the_day(shown, reading(shown, [DEEP] * 5 + [LOOK] * 5))
    assert day.looked == 10 and day.attention >= DAY_SHARE and day.counted
    assert the_day(shown, reading(shown, [DEEP] * 10)).counted


def test_a_quick_look_at_everything_or_skipping_a_card_does_not_count():
    shown = cards()
    assert not the_day(shown, reading(shown, [LOOK] * 10)).counted  # looked at all, read none: attention 0.3
    assert not the_day(shown, reading(shown, [DEEP] * 3 + [LOOK] * 7)).counted  # 0.51
    skipped = the_day(shown, reading(shown, [DEEP] * 9 + [None]))
    assert skipped.looked == 9 and skipped.attention > DAY_SHARE and not skipped.counted  # one card never opened
    glance = the_day(shown, reading(shown, [DEEP] * 9 + [(0.2, 0.05)]))  # 12 s at the top of the page
    assert glance.looked == 9 and not glance.counted


def test_a_flick_to_the_bottom_has_no_time_behind_it():
    shown = cards()
    assert not the_day(shown, reading(shown, [(0.3, 1.0)] * 10)).counted


def test_one_long_read_cannot_carry_a_day_of_short_ones():
    long, short = cards(1, words=4140)[0], cards(9, words=920)  # 18 minutes and 4 minutes
    shown = [long] + [Shown(s.article_id + 50, DAY, s.position + 1, 920) for s in short]
    day = the_day(shown, reading(shown, [(18, 1.0)] + [(0.6, 0.2)] * 9))
    assert day.looked == 10 and day.attention < DAY_SHARE and not day.counted


def test_time_claimed_for_ten_articles_at_once_is_credited_once():
    shown = cards()
    at_once = [Opening(s.article_id, START, START + timedelta(minutes=5), 5 * 60_000, 0.9) for s in shown]
    assert the_day(shown, at_once).looked == 1


def test_more_active_time_than_the_reading_spans_is_cut_to_the_span():
    o = Opening(1, START, START + timedelta(minutes=1), 30 * 60_000, 1.0)
    assert credit([o]) == [(o, 60_000)]


def test_the_pace_is_the_readers_own_shrunk_to_the_usual_and_bounded():
    def finished(n, wpm):
        out, at = [], START
        for i in range(n):
            minutes = WORDS / wpm
            out.append((Opening(i, at, at + timedelta(minutes=minutes), int(minutes * 60_000), 0.9), int(minutes * 60_000)))
            at += timedelta(hours=1)
        return out, {i: WORDS for i in range(n)}

    assert pace([], {}) == 230  # no finished reads yet: the usual pace
    assert pace(*finished(20, 150)) == pytest.approx((20 * 150 + 5 * 230) / 25)  # a slow reader, mostly their own
    assert pace(*finished(2, 150)) == pytest.approx((2 * 150 + 5 * 230) / 7)  # two reads say little yet
    assert pace(*finished(50, 100)) == 150  # bounded below
    assert pace(*finished(50, 2000)) == 230  # "finished" at 2000 words a minute: flicks, not a pace
    assert pace(*finished(50, 480)) == 350  # bounded above


def test_a_fast_reader_is_not_marked_down_for_reading_fast():
    shown = cards()
    history = cards(20, day=DAY - timedelta(days=30))
    fast = reading(history, [(WORDS / 320, 0.95)] * 20, start=START - timedelta(days=30))  # 320 words a minute
    plan = [(3.5, 0.45)] * 6 + [(1, 0.15)] * 4  # 3.5 minutes at 320 is half of the article, as far as they scrolled
    at_usual = the_day(shown, reading(shown, plan))
    at_theirs = days(history + shown, fast + reading(shown, plan), TZ, LATER)[-1]
    assert at_usual.pace_wpm == 230 and at_theirs.pace_wpm == 302  # (20 x 320 + 5 x 230) / 25
    assert not at_usual.counted and at_theirs.counted
    slow_history = reading(history, [(WORDS / 150, 0.95)] * 20, start=START - timedelta(days=30))
    at_slow = days(history + shown, slow_history + reading(shown, plan), TZ, LATER)[-1]
    assert at_slow.attention <= at_usual.attention  # a slow pace never makes the same reading count for more


def test_reading_counts_until_five_the_next_morning_and_a_day_is_final_only_then():
    shown = cards()
    plan = [DEEP] * 10
    evening = datetime(2026, 12, 9, 13, 30, tzinfo=UTC)  # 19:00 IST
    assert the_day(shown, reading(shown, plan, start=evening)).counted
    too_late = datetime(2026, 12, 10, 0, 0, tzinfo=UTC)  # 05:30 IST on the 10th
    assert not the_day(shown, reading(shown, plan, start=too_late)).counted
    assert days(shown, reading(shown, plan), TZ, datetime(2026, 12, 9, 23, 0, tzinfo=UTC)) == []  # 04:30 IST: not final


def test_a_thin_day_counts_with_all_its_cards_and_days_without_cards_do_not_break_the_streak():
    d1, d3, d4 = DAY, DAY + timedelta(days=2), DAY + timedelta(days=3)
    shown = cards(10, d1) + cards(6, d3) + cards(10, d4)
    reads = (reading(cards(10, d1), [DEEP] * 10) + reading(cards(6, d3), [DEEP] * 6, start=START + timedelta(days=2))
             + reading(cards(10, d4), [DEEP] * 10, start=START + timedelta(days=3)))
    got = days(shown, reads, TZ, LATER + timedelta(days=2))
    assert [d.counted for d in got] == [True, True, True]
    assert current_and_best(got) == (3, 3)
    fail = Day(d3, 10, 10, 0.4, 230)
    assert current_and_best([Day(d1, 10, 10, 0.7, 230), fail, Day(d4, 10, 10, 0.7, 230)]) == (1, 1)
