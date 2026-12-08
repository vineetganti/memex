"""The reading streak (rank/streak.py): a feed day counts only when every card was read for real, and time that is
claimed twice, or that never passed, is not credited. Pure functions, no database."""
from datetime import UTC, date, datetime, timedelta

from memex.rank.engagement import Shown
from memex.rank.streak import Day, Opening, credit, current_and_best, days

DAY = date(2026, 12, 9)
START = datetime(2026, 12, 9, 2, 30, tzinfo=UTC)  # 08:00 IST
WORDS = 2300  # a 10-minute read: 0.4 of it is 4 minutes
TZ = "Asia/Kolkata"
LATER = datetime(2026, 12, 12, tzinfo=UTC)


def cards(n=10, day=DAY):
    return [Shown(i + 100 * day.day, day, i, WORDS) for i in range(1, n + 1)]


def one_after_another(shown, minutes=5, depth=0.9, start=START):
    """Each card read in turn, `minutes` of active reading each, back to back."""
    out, at = [], start
    for s in shown:
        out.append(Opening(s.article_id, at, at + timedelta(minutes=minutes), minutes * 60_000, depth))
        at += timedelta(minutes=minutes)
    return out


def test_a_day_counts_when_every_card_is_read_enough():
    shown = cards()
    assert days(shown, one_after_another(shown), TZ, LATER) == [Day(DAY, 10, 10)]
    assert days(shown, one_after_another(shown), TZ, LATER)[0].counted


def test_nine_of_ten_or_a_skim_or_a_flick_to_the_bottom_does_not_count():
    shown = cards()
    assert not days(shown, one_after_another(shown[:9]), TZ, LATER)[0].counted
    skim = one_after_another(shown, minutes=2)  # 2 of 10 minutes: c = 0.2
    assert days(shown, skim, TZ, LATER)[0].read_enough == 0
    flick = one_after_another(shown, depth=0.2)  # time enough, but only a quarter of the way down: c = 0.25
    assert days(shown, flick, TZ, LATER)[0].read_enough == 0


def test_time_claimed_for_ten_articles_at_once_is_credited_once():
    shown = cards()
    at_once = [Opening(s.article_id, START, START + timedelta(minutes=5), 5 * 60_000, 0.9) for s in shown]
    assert days(shown, at_once, TZ, LATER)[0].read_enough == 1  # the first gets the five minutes, the rest nothing


def test_more_active_time_than_the_reading_spans_is_cut_to_the_span():
    o = Opening(1, START, START + timedelta(minutes=1), 30 * 60_000, 1.0)
    assert credit([o]) == [(o, 60_000)]


def test_reading_counts_until_five_the_next_morning_and_a_day_is_final_only_then():
    shown = cards()
    next_morning_4am = datetime(2026, 12, 9, 22, 0, tzinfo=UTC)  # 03:30 IST on the 10th
    assert days(shown, one_after_another(shown, start=next_morning_4am), TZ, LATER)[0].counted
    too_late = datetime(2026, 12, 10, 0, 0, tzinfo=UTC)  # 05:30 IST on the 10th
    assert not days(shown, one_after_another(shown, start=too_late), TZ, LATER)[0].counted
    assert days(shown, one_after_another(shown), TZ, datetime(2026, 12, 9, 23, 0, tzinfo=UTC)) == []  # 04:30 IST: not final


def test_a_thin_day_counts_with_all_its_cards_and_days_without_cards_do_not_break_the_streak():
    d1, d3, d4 = DAY, DAY + timedelta(days=2), DAY + timedelta(days=3)
    shown = cards(10, d1) + cards(6, d3) + cards(10, d4)
    reads = (one_after_another(cards(10, d1)) + one_after_another(cards(6, d3), start=START + timedelta(days=2))
             + one_after_another(cards(10, d4), start=START + timedelta(days=3)))
    got = days(shown, reads, TZ, LATER + timedelta(days=2))
    assert [d.counted for d in got] == [True, True, True]
    assert current_and_best(got) == (3, 3)
    assert current_and_best([Day(d1, 10, 10), Day(d3, 10, 9), Day(d4, 10, 10)]) == (1, 1)
