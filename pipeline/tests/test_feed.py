"""Picking the day's cards (rank/feed.py): the slots, the caps, no padding, the explore pick, "Why this?", and that what
is read one day changes the next day's cards. Synthetic pools of unit vectors; no database."""
from collections import Counter
from datetime import UTC, datetime, timedelta

import numpy as np
import pytest

from memex.rank import feed, taste
from memex.rank.engagement import Read, Shown, engagement
from memex.rank.feed import Liked, Pool, pick

NOW = datetime(2026, 12, 20, 0, 0, tzinfo=UTC)
TOPICS = ["databases", "indian-markets", "space-astronomy", "ai-agents", "security", "energy"]


def centre(topic: str) -> np.ndarray:
    v = np.zeros(384, dtype=np.float32)
    k = TOPICS.index(topic) * 20
    v[k:k + 4] = 1
    return v / np.linalg.norm(v)


def make_pool(per_topic=12, ages=(1, 3, 5, 20, 40), quality=(3, 4, 5), seed=0, now=NOW, topics=TOPICS) -> Pool:
    rng = np.random.default_rng(seed)
    rows, vecs = [], []
    for t in topics:
        for j in range(per_topic):
            v = centre(t) + rng.normal(0, 0.03, 384).astype(np.float32)
            rows.append({"id": len(rows) + 1, "title": f"{t} {j}", "source_id": f"{t}-src{j % 4}", "topics": [t],
                         "domain": "d", "category": "c", "quality": int(quality[j % len(quality)]), "word_count": 1500,
                         "published": now - timedelta(days=ages[j % len(ages)], hours=j)})
            vecs.append(v / np.linalg.norm(v))
    return Pool(rows, np.array(vecs, dtype=np.float32))


def rows_of(pool, cards):
    by_id = {r["id"]: r for r in pool.rows}
    return [by_id[c.article_id] for c in cards]


def age(row):
    return (NOW - row["published"]).total_seconds() / 86400


def test_ten_cards_six_fresh_three_back_dated_one_explore_with_the_caps():
    pool = make_pool()
    cards = pick(pool, taste.Profile(), now=NOW, rng=np.random.default_rng(1))
    assert len(cards) == 10 and [c.position for c in cards] == list(range(1, 11))
    assert Counter(c.slot for c in cards) == {"fresh": 6, "backdated": 3, "explore": 1}
    assert len({c.article_id for c in cards}) == 10
    for card, row in zip(cards, rows_of(pool, cards), strict=True):
        if card.slot == "backdated":
            assert age(row) > 14 and row["quality"] >= 4
        if card.slot == "fresh":
            assert age(row) <= 7 and row["quality"] >= 3
    rows = rows_of(pool, cards)
    assert max(Counter(r["source_id"] for r in rows).values()) <= 2
    assert max(Counter(t for r in rows for t in r["topics"]).values()) <= 3
    assert next(c.position for c in cards if c.slot == "explore") >= 4
    assert all(c.why["text"] for c in cards)


def test_the_fresh_floor_rises_to_four_when_there_are_enough_good_fresh_articles():
    many = make_pool(per_topic=20, ages=(1, 2), quality=(4, 3))  # 60 fresh at quality 4
    cards = pick(many, taste.Profile(), now=NOW, rng=np.random.default_rng(1))
    assert all(r["quality"] >= 4 for c, r in zip(cards, rows_of(many, cards), strict=True) if c.slot == "fresh")


def test_a_thin_pool_gives_fewer_cards_and_never_pads():
    pool = make_pool(per_topic=1, ages=(2,), quality=(3,), topics=TOPICS[:4])  # 4 fresh, none good enough to explore
    cards = pick(pool, taste.Profile(), now=NOW, rng=np.random.default_rng(1))
    assert len(cards) == 4 and {c.slot for c in cards} == {"fresh"}
    assert pick(Pool([], np.zeros((0, 384), dtype=np.float32)), taste.Profile(), now=NOW, rng=np.random.default_rng(1)) == []


def test_back_dated_slots_nothing_older_fills_go_to_fresh_picks():
    pool = make_pool(ages=(1, 2, 3, 4, 5))
    cards = pick(pool, taste.Profile(), now=NOW, rng=np.random.default_rng(1))
    assert Counter(c.slot for c in cards) == {"fresh": 9, "explore": 1}


def test_a_back_dated_pick_must_fit_as_well_as_the_fresh_ones():
    profile = taste.build([taste.Signal(0, 1.0, NOW, centre("databases"))], NOW)
    pool = make_pool(topics=["databases"], ages=(1, 2, 3), per_topic=12)
    old = make_pool(topics=["energy"], ages=(30,), per_topic=6, quality=(5,), seed=1)
    for r in old.rows:
        r["id"] += 100
    both = Pool(pool.rows + old.rows, np.vstack([pool.vecs, old.vecs]))
    cards = pick(both, profile, now=NOW, rng=np.random.default_rng(1))
    assert not [c for c in cards if c.slot == "backdated"]  # energy is far from the only interest


def test_the_explore_card_comes_from_the_least_seen_topic():
    seen = [taste.Signal(0, 1.0, NOW, None, {"topic": (t,)}) for t in TOPICS if t != "energy" for _ in range(3)]
    profile = taste.build(seen, NOW)
    pool = make_pool()
    cards = pick(pool, profile, now=NOW, rng=np.random.default_rng(1))
    explore = next(c for c in cards if c.slot == "explore")
    assert rows_of(pool, [explore])[0]["topics"] == ["energy"] and "energy" in explore.why["text"]


def test_the_same_day_and_seed_give_the_same_cards():
    pool = make_pool()
    one = [(c.article_id, c.slot) for c in pick(pool, taste.Profile(), now=NOW, rng=np.random.default_rng(5))]
    two = [(c.article_id, c.slot) for c in pick(pool, taste.Profile(), now=NOW, rng=np.random.default_rng(5))]
    assert one == two


def test_why_names_a_close_liked_read_or_a_trusted_counter():
    pool = make_pool()
    liked = [Liked("Inside the Postgres planner", centre("databases"), 1.0)]
    profile = taste.build([taste.Signal(0, 1.0, NOW - timedelta(days=1), centre("databases"))], NOW)
    cards = pick(pool, profile, now=NOW, rng=np.random.default_rng(1), liked=liked)
    db = [c for c, r in zip(cards, rows_of(pool, cards), strict=True) if r["topics"] == ["databases"] and c.slot != "explore"]
    assert db and db[0].why["text"] == "Close to “Inside the Postgres planner”, which you finished"
    long_reads = taste.build([taste.Signal(0, 1.0, NOW, None, {"length": (">15 min",)}) for _ in range(4)], NOW)
    pool.rows[0]["word_count"] = 5000
    why = feed._why(0, "fresh", pool.rows, pool.vecs, {k: np.zeros(len(pool.rows)) for k in feed.WEIGHTS}, long_reads,
                    [], [], {})
    assert why["text"] == "You finish long reads"


def test_saved_articles_give_fresh_picks_a_head_start_and_are_named():
    pool = make_pool()
    space = centre("space-astronomy")
    saved_profile = taste.Profile(saved=taste.saved_points([(space, NOW - timedelta(days=2))], NOW))
    saved = [Liked("A tour of the Webb telescope", space, 1.0, saved=True)]

    def best_space(cards):  # the highest fresh card on space, 11 when there is none
        return min([c.position for c, r in zip(cards, rows_of(pool, cards), strict=True)
                    if c.slot == "fresh" and r["topics"] == ["space-astronomy"]], default=11)

    plain = [pick(pool, taste.Profile(), now=NOW, rng=np.random.default_rng(k)) for k in range(20)]
    kept = [pick(pool, saved_profile, now=NOW, rng=np.random.default_rng(k), saved=saved) for k in range(20)]
    assert np.mean([best_space(c) for c in kept]) < np.mean([best_space(c) for c in plain]) - 2
    for cards in kept:
        named = {c.slot for c in cards if c.why["text"] == "Close to “A tour of the Webb telescope”, which you saved"}
        assert named <= {"fresh"}  # the saved part counts for fresh slots only
        for c in cards:
            if c.slot == "backdated":
                assert c.score == pytest.approx(sum(feed.WEIGHTS[k] * c.why["parts"][k] for k in feed.WEIGHTS
                                                    if k not in ("freshness", "saved")), abs=1e-3)
    assert sum(any("which you saved" in c.why["text"] for c in cards) for cards in kept) >= 15


def test_saved_points_lean_to_newer_saves_and_round_trip():
    old, new = centre("databases"), centre("energy")
    points = taste.saved_points([(old, NOW - timedelta(days=360)), (new, NOW)], NOW, most=1)
    assert len(points) == 1 and float(points[0].vec @ new) > float(points[0].vec @ old)
    assert taste.saved_points([], NOW) == []
    profile = taste.Profile(saved=taste.saved_points([(old, NOW), (new, NOW)], NOW))
    rows, arms = profile.rows()
    assert sum(kind == "saved" for kind, *_ in rows) == len(profile.saved) >= 1
    again = taste.from_rows(rows, arms)
    assert len(again.saved) == len(profile.saved) and again.interest == [] and again.focus is None
    near = again.closeness(np.array([old, new]))
    assert near["saved"].min() > 0.5 and near["interest"].tolist() == [0, 0]


def test_percentiles_share_ties_and_treat_all_equal_as_the_middle():
    assert feed.percentile(np.array([0.1, 0.5, 0.5, 0.9])).tolist() == pytest.approx([0, 0.5, 0.5, 1])
    assert feed.percentile(np.array([0.3, 0.3])).tolist() == [0.5, 0.5]


# ---- what is read one day changes the next day's cards --------------------------------------------------------------
def learn(pool, shown_cards, reads, now):
    """What the job does each morning: engagement from the cards and reads, then the profile."""
    by_id = {r["id"]: (r, v) for r, v in zip(pool.rows, pool.vecs, strict=True)}
    shown = [Shown(c.article_id, day, c.position, by_id[c.article_id][0]["word_count"]) for day, c in shown_cards]
    slots = {c.article_id: c.slot for _, c in shown_cards}
    scored = engagement(shown, reads, [], "UTC")
    signals = [taste.Signal(a, g.e, g.at, by_id[a][1], taste.features(by_id[a][0], slots[a])) for a, g in scored.items()]
    return taste.build(signals, now), scored


def test_finishing_databases_and_bouncing_off_markets_moves_the_next_day_toward_databases():
    pool = make_pool(per_topic=20, ages=(1, 2, 3, 4, 5, 20, 40))
    day1 = pick(pool, taste.Profile(), now=NOW, rng=np.random.default_rng(3))
    topic = {c.article_id: r["topics"][0] for c, r in zip(day1, rows_of(pool, day1), strict=True)}
    db = [c for c in day1 if topic[c.article_id] == "databases"][:3]
    mk = [c for c in day1 if topic[c.article_id] == "indian-markets"][:2]
    assert len(db) >= 1 and len(mk) >= 1, "day 1 should show both topics"
    at = NOW + timedelta(hours=8)
    reads = [Read(c.article_id, at, 400_000, 0.9) for c in db] + [Read(c.article_id, at, 4_000, 0.1) for c in mk]
    profile, _ = learn(pool, [(NOW.date(), c) for c in day1], reads, NOW + timedelta(days=1))
    shown = {c.article_id for c in day1}
    rest = Pool([r for r in pool.rows if r["id"] not in shown], pool.vecs[[r["id"] not in shown for r in pool.rows]])
    day2 = pick(rest, profile, now=NOW + timedelta(days=1), rng=np.random.default_rng(3))

    def count(cards, p, t):
        return sum(r["topics"] == [t] for c, r in zip(cards, rows_of(p, cards), strict=True) if c.slot != "explore")

    assert count(day2, rest, "databases") > count(day1, pool, "databases")
    assert count(day2, rest, "indian-markets") < count(day1, pool, "indian-markets")


def simulate(days: int, learning: bool, seed: int) -> float:
    """A reader who finishes databases and space and bounces off the rest, for `days` days; the share of cards finished."""
    start = NOW
    pool = make_pool(per_topic=60, ages=tuple(range(-days, 45, 2)), seed=seed, now=start)
    rng = np.random.default_rng(seed)
    shown_ids: set[int] = set()
    history: list = []
    reads: list[Read] = []
    finished = total = 0
    for d in range(days):
        now = start + timedelta(days=d)
        visible = [i for i, r in enumerate(pool.rows) if r["published"] <= now and r["id"] not in shown_ids]
        today = Pool([pool.rows[i] for i in visible], pool.vecs[visible])
        profile = learn(pool, history, reads, now)[0] if learning else taste.Profile()
        cards = pick(today, profile, now=now, rng=rng)
        for c in cards:
            row = next(r for r in today.rows if r["id"] == c.article_id)
            shown_ids.add(c.article_id)
            history.append((now.date(), c))
            likes = row["topics"][0] in ("databases", "space-astronomy")
            reads.append(Read(c.article_id, now + timedelta(hours=3), 400_000 if likes else 3_000, 0.9 if likes else 0.05))
            finished += likes and c.slot != "explore"
            total += c.slot != "explore"
    return finished / total


def test_over_two_weeks_learning_finds_more_of_what_is_read_than_not_learning():
    learned = np.mean([simulate(14, True, s) for s in range(2)])
    unlearned = np.mean([simulate(14, False, s) for s in range(2)])
    assert learned > unlearned + 0.2, (learned, unlearned)
