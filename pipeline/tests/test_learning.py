"""Learning from reading: the engagement score table (rank/engagement.py) and the taste profile built from the scores
(rank/taste.py). Pure functions, no database."""
from datetime import UTC, date, datetime, timedelta

import numpy as np
import pytest

from memex.rank import taste
from memex.rank.engagement import (
    Clear,
    Read,
    Save,
    Shown,
    completion,
    engagement,
    expected_seconds,
)

DAY = date(2026, 12, 9)
MORNING = datetime(2026, 12, 9, 2, 30, tzinfo=UTC)  # 08:00 IST
WORDS_10_MIN = 2300


def card(article_id, position, words=WORDS_10_MIN, day=DAY):
    return Shown(article_id, day, position, words)


def read(article_id, active_s, depth, at=MORNING, **kw):
    return Read(article_id, at, int(active_s * 1000), depth, **kw)


def scores(shown, reads, clears=(), saves=()):
    return {a: round(g.e, 2) for a, g in engagement(shown, reads, list(clears), saves=list(saves)).items()}


# ---- the score table -------------------------------------------------------------------------------------------------
def test_expected_time_follows_the_word_count_within_its_limits():
    assert expected_seconds(WORDS_10_MIN) == 600
    assert expected_seconds(50) == 30 and expected_seconds(100_000) == 20 * 60
    assert expected_seconds(None) == 240  # an unknown length is taken as a 4-minute read


@pytest.mark.parametrize("active_s, depth, e", [
    (5, 1.0, -0.5),     # closed within 10 s, even after a flick to the bottom
    (40, 1.0, -0.2),    # a flick to the bottom: 40 s of a 10-minute article
    (600, 0.05, -0.2),  # left open on the first screen
    (150, 0.5, 0.2),    # skimmed
    (360, 0.6, 0.6),    # read most of it
    (600, 0.85, 1.0),   # read to the end (80% down counts as the end)
])
def test_the_score_table(active_s, depth, e):
    assert scores([card(1, 1)], [read(1, active_s, depth)]) == {1: e}


def test_a_one_screen_article_read_in_full_counts_as_finished():
    assert scores([card(1, 1, words=120)], [read(1, 35, 1.0)]) == {1: 1.0}  # T is 30 s at least; depth 1 at once


def test_openings_add_up_and_a_later_day_saving_and_sharing_each_add_a_bonus_up_to_one():
    first, next_day = read(1, 200, 0.4), read(1, 200, 0.9, at=MORNING + timedelta(days=1))
    assert scores([card(1, 1)], [first, next_day]) == {1: 0.9}  # 400 s of 600 and 0.9 down: read (0.6), opened again
    first, next_day = read(1, 300, 0.4), read(1, 300, 0.9, at=MORNING + timedelta(days=1))
    assert scores([card(1, 1)], [first, next_day]) == {1: 1.0}  # finished; the bonus cannot pass 1.0
    assert scores([card(1, 1)], [read(1, 150, 0.5, saved=True, shared=True)]) == {1: 0.8}  # skimmed 0.2 + 0.3 + 0.3
    late_evening = read(1, 150, 0.5, at=datetime(2026, 12, 9, 17, 0, tzinfo=UTC))  # 22:30 IST: the same local day
    assert scores([card(1, 1)], [read(1, 0, 0.2), late_evening]) == {1: 0.2}


def test_cards_passed_over_count_against_and_cards_below_the_last_opened_say_nothing():
    shown = [card(i, i) for i in range(1, 7)]
    got = scores(shown, [read(4, 600, 1.0)])
    assert got == {1: -0.1, 2: -0.1, 3: -0.1, 4: 1.0}  # 5 and 6 may never have been seen


def test_a_day_without_opening_the_app_says_nothing_and_clearing_counts_against_the_unopened_cards():
    day2 = DAY + timedelta(days=1)
    shown = [card(1, 1), card(2, 2), card(3, 1, day=day2), card(4, 2, day=day2)]
    assert scores(shown, []) == {}
    got = scores(shown, [read(3, 600, 1.0, at=MORNING + timedelta(days=1))], [Clear(day2, MORNING + timedelta(days=1, hours=1))])
    assert got == {3: 1.0, 4: -0.1}  # cleared without opening; day 1 still says nothing


def test_a_save_adds_the_bonus_and_a_card_saved_unopened_counts_for_itself_not_against():
    saved = [Save(2, MORNING), Save(5, MORNING)]
    shown = [card(i, i) for i in range(1, 6)]
    got = scores(shown, [read(2, 150, 0.5), read(4, 600, 1.0)], saves=saved)
    assert got == {1: -0.1, 2: 0.5, 3: -0.1, 4: 1.0, 5: 0.3}  # 2: skimmed + saved; 5: saved from the card, below
    cleared = [Clear(DAY, MORNING + timedelta(hours=1))]
    assert scores(shown, [], cleared, saved)[5] == 0.3  # a saved card is not counted as cleared
    assert scores([card(1, 1)], [read(1, 150, 0.5, saved=True)], saves=[Save(1, MORNING)]) == {1: 0.5}  # counted once


def test_completion_is_the_smaller_of_time_and_depth():
    c, t, d = completion(300_000, 0.4, WORDS_10_MIN)
    assert (round(c, 2), round(t, 2), round(d, 2)) == (0.5, 0.5, 0.5)
    assert completion(600_000, 0.2, WORDS_10_MIN)[0] == pytest.approx(0.25)


# ---- the taste profile -----------------------------------------------------------------------------------------------
NOW = datetime(2026, 12, 20, tzinfo=UTC)


def unit(*hot):
    v = np.zeros(384, dtype=np.float32)
    v[list(hot)] = 1
    return v / np.linalg.norm(v)


def sig(e, days_ago, vec=None, seed=False, **features):
    return taste.Signal(0, e, NOW - timedelta(days=days_ago), vec, {k: tuple(v) for k, v in features.items()}, seed=seed)


def test_counters_learn_the_kind_of_article_that_is_finished_and_fade():
    profile = taste.build([sig(1.0, 0, length=[">15 min"], age=["backdated"]), sig(-0.5, 0, length=["<5 min"]),
                           sig(1.0, 30, topic=["databases", "performance"])], NOW)
    assert profile.arm("length", ">15 min") == (2.0, 1.0) and profile.arm("length", "<5 min") == (1.0, 1.5)
    assert profile.arm("topic", "databases") == pytest.approx((1.25, 1.0))  # half of a month-old read, shared by two topics
    assert profile.arm("source", "never-seen") == (1.0, 1.0)
    assert profile.mean("length", (">15 min",)) > profile.mean("length", ("<5 min",))


def test_the_focus_point_holds_only_the_last_three_days_and_the_avoid_point_the_poor_reads():
    db, space, markets = unit(0, 1), unit(10, 11), unit(20, 21)
    profile = taste.build([sig(1.0, 1, db), sig(0.6, 10, space), sig(-0.5, 2, markets)], NOW)
    assert np.allclose(profile.focus.vec, db) and np.allclose(profile.avoid.vec, markets)
    near = profile.closeness(np.array([db, space, markets]))
    assert near["focus"][0] == pytest.approx(1) and near["focus"][1] == pytest.approx(0)
    assert near["interest"][0] > 0.8 and near["interest"][1] > 0.3  # two reads make one interest point, nearer the newer
    assert near["avoid"][2] == pytest.approx(1)
    assert taste.build([sig(1.0, 4, db)], NOW).focus is None


def test_interest_points_grow_with_the_good_reads_up_to_five_and_follow_their_clusters():
    rng = np.random.default_rng(1)
    centres = [unit(i * 10, i * 10 + 1) for i in range(6)]

    def reads_around(c, n=12):
        return [sig(1.0, 1, v / np.linalg.norm(v)) for v in (c + rng.normal(0, 0.05, (n, 384)).astype(np.float32))]

    five = [s for c in centres[:5] for s in reads_around(c)]
    profile = taste.build(five, NOW)
    assert len(profile.interest) == 5
    assert sorted(int(np.argmax([float(p.vec @ c) for c in centres])) for p in profile.interest) == [0, 1, 2, 3, 4]
    assert len(taste.build(five + reads_around(centres[5]), NOW).interest) == 5  # never more than five
    assert len(taste.build(five[:4], NOW).interest) == 1


def test_the_seed_fades_within_about_two_weeks():
    db = unit(0, 1)
    seed = taste.build([sig(1.0, 0, db, seed=True, topic=["databases"])], NOW)
    later = taste.build([sig(1.0, 14, db, seed=True, topic=["databases"])], NOW)
    assert seed.arm("topic", "databases")[0] == pytest.approx(2.0)
    assert later.arm("topic", "databases")[0] == pytest.approx(1.25)  # a quarter left after two half-lives
    assert seed.focus is None  # the seed is never "right now"
    rated = taste.seed_signals([({"topics": ["databases"], "domain": "systems"}, db, 5), ({}, None, 1), ({}, None, 2)], NOW)
    assert [s.e for s in rated] == [1.0, -0.5] and rated[0].features == {"topic": ("databases",), "domain": ("systems",)}


def test_features_name_the_counters_and_skip_what_is_missing():
    article = {"topics": ["llm_internals"], "domain": "ai", "source_id": "hn", "category": "ai_research", "word_count": 4000}
    assert taste.features(article, "backdated") == {"topic": ("llm_internals",), "domain": ("ai",), "source": ("hn",),
                                                    "category": ("ai_research",), "length": (">15 min",), "age": ("backdated",)}
    assert taste.features({"word_count": 1200}, "explore") == {"length": ("5-15 min",), "age": ("fresh",)}


def test_draws_are_random_but_repeatable_and_the_profile_survives_its_rows():
    profile = taste.build([sig(1.0, 0, unit(0), topic=["databases"]), sig(-0.5, 0, unit(5))], NOW)
    one = [profile.draw("topic", ("databases",), np.random.default_rng(7)) for _ in range(2)]
    assert one[0] == one[1] and 0 < one[0] < 1
    back = taste.from_rows(*profile.rows())
    assert back.arms == profile.arms and np.allclose(back.interest[0].vec, profile.interest[0].vec)
    assert back.focus.weight == profile.focus.weight and np.allclose(back.avoid.vec, unit(5))
