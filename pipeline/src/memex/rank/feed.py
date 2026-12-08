"""Picking the day's cards: at most 10, in three slots, from the admitted articles the reader has never been shown.

- 6 fresh: published (or, without a date, graded) in the last FRESH_DAYS days, quality >= 3; the floor rises to 4 when
  at least RAISE_WHEN fresh candidates clear 4.
- 3 back-dated: older than BACKDATED_DAYS, quality >= 4. Freshness does not count, so an old piece competes on fit
  alone. A back-dated pick must fit about as well as the day's fresh picks (BACKDATED_FIT_MARGIN); a slot nothing
  older fills goes to another fresh pick.
- 1 explore: quality >= 4, from the topics the reader has seen least. It is the control: personal picks should be
  read more deeply than it is. It goes at a random place below the first three cards.

Score of a personal pick (WEIGHTS):
  0.30 interest + 0.20 focus - 0.20 avoid          closeness to the profile's points, as a percentile among candidates
  + 0.10 topic + 0.05 category + 0.05 length + 0.05 source    a random draw from each counter (taste.Profile.draw)
  + 0.05 quality (+ 0.05 freshness + 0.15 saved, fresh slots only)
The saved part is closeness to the profile's saved points (the articles the reader keeps in Saved, taste.py): what
they chose to keep gives fresh articles like it a head start, and "Why this?" can name the saved article.
Each pick is then marked down by SAMENESS times its closeness to the cards already chosen, and no more than
MAX_PER_SOURCE cards come from one source or MAX_PER_TOPIC carry one topic. The feed is never padded: when the pool is
thin it has fewer cards. Each card keeps why it was picked, for "Why this?" in the app.

Pure: rank/job.py loads the pool and the profile and stores the cards. All numbers are tuned in phase 5."""
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime

import numpy as np

from memex.rank.taste import Profile, features
from memex.taxonomy import TOPIC_LABELS

SLOTS = {"fresh": 6, "backdated": 3, "explore": 1}
FRESH_DAYS = 7
BACKDATED_DAYS = 14
FRESH_MIN_QUALITY, RAISED_MIN_QUALITY, RAISE_WHEN = 3, 4, 30
BACKDATED_MIN_QUALITY = 4
EXPLORE_MIN_QUALITY = 4
MAX_PER_SOURCE, MAX_PER_TOPIC = 2, 3
SAMENESS = 0.15
BACKDATED_FIT_MARGIN = 0.05
EXPLORE_FIRST_POSITION = 4
WEIGHTS = {"interest": 0.30, "focus": 0.20, "avoid": -0.20, "topic": 0.10, "category": 0.05, "length": 0.05,
           "source": 0.05, "quality": 0.05, "freshness": 0.05, "saved": 0.15}
PERSONAL = ("interest", "focus", "avoid", "topic", "category", "length", "source")
CLOSE_ENOUGH = 0.70  # cosine to a liked read for "Close to ...": above 99% of pairs on different topics in the pool
# (2026-12-08: different topics 0.53 median, 0.68 at the 99th percentile; same topic 0.58 median)
TRUSTED_RATE, TRUSTED_EVIDENCE = 0.6, 2.0  # a counter worth naming in "Why this?"
LENGTH_REASONS = {">15 min": "You finish long reads", "<5 min": "You finish short reads",
                  "5-15 min": "You finish pieces of this length"}


@dataclass
class Card:
    article_id: int
    slot: str
    score: float
    why: dict
    position: int = 0


@dataclass
class Liked:
    """A good read or a saved article, to name in "Close to ...": its title, vector and score."""
    title: str
    vec: np.ndarray
    e: float
    saved: bool = False


@dataclass
class Pool:
    """The candidates: admitted pool rows (id, title, source_id, topics, domain, category, quality, published,
    graded_at, word_count) and their title-and-summary vectors, row for row."""
    rows: list[dict]
    vecs: np.ndarray
    stamps: np.ndarray = field(init=False)  # publication time (grading time without one) as a timestamp; nan: neither

    def __post_init__(self):
        self.stamps = np.array([_stamp(r.get("published")) or _stamp(r.get("graded_at")) or np.nan for r in self.rows])


def _stamp(value) -> float | None:
    if value is None:
        return None
    return (value if isinstance(value, datetime) else datetime.fromisoformat(value)).timestamp()


def percentile(values: np.ndarray) -> np.ndarray:
    """Each value's place among the others, 0 to 1, ties sharing their average place; all equal: 0.5 each."""
    n = len(values)
    if n == 0:
        return values
    if n == 1 or np.allclose(values, values[0]):
        return np.full(n, 0.5)
    order = np.argsort(values, kind="stable")
    ranks = np.empty(n)
    ranks[order] = np.arange(n)
    for v in np.unique(values):  # ties: the average of their places
        same = values == v
        ranks[same] = ranks[same].mean()
    return ranks / (n - 1)


def _label(topic: str) -> str:
    return TOPIC_LABELS.get(topic, topic.replace("-", " "))


def pick(pool: Pool, profile: Profile, *, now: datetime, rng: np.random.Generator, liked: list[Liked] = (),
         saved: list[Liked] = (), source_names: dict[str, str] | None = None) -> list[Card]:
    rows, vecs, n = pool.rows, pool.vecs, len(pool.rows)
    if n == 0:
        return []
    ages = (now.timestamp() - pool.stamps) / 86400  # nan: no date at all
    quality = np.array([r.get("quality") or 0 for r in rows])
    near = profile.closeness(vecs)
    present = {"interest": bool(profile.interest), "focus": profile.focus is not None, "avoid": profile.avoid is not None,
               "saved": bool(profile.saved)}
    parts = {k: percentile(near[k]) if present[k] else np.zeros(n) for k in present}
    feats = [features(r) for r in rows]
    for kind in ("topic", "category", "length", "source"):
        parts[kind] = np.array([profile.draw(kind, f.get(kind, ()), rng) for f in feats])
    parts["quality"] = (quality - 1) / 4
    parts["freshness"] = np.clip(1 - np.nan_to_num(ages, nan=FRESH_DAYS) / FRESH_DAYS, 0, 1)
    personal = sum(WEIGHTS[k] * parts[k] for k in PERSONAL)
    backdated_score = personal + WEIGHTS["quality"] * parts["quality"]
    fresh_score = backdated_score + WEIGHTS["freshness"] * parts["freshness"] + WEIGHTS["saved"] * parts["saved"]

    fresh = np.flatnonzero(~(ages > FRESH_DAYS))  # a row with no date counts as fresh
    floor = RAISED_MIN_QUALITY if (quality[fresh] >= RAISED_MIN_QUALITY).sum() >= RAISE_WHEN else FRESH_MIN_QUALITY
    fresh = fresh[quality[fresh] >= floor]
    backdated = np.flatnonzero((ages > BACKDATED_DAYS) & (quality >= BACKDATED_MIN_QUALITY))

    chosen: list[tuple[int, str]] = []
    per_source: Counter = Counter()
    per_topic: Counter = Counter()

    def allowed(i: int) -> bool:
        return (all(i != j for j, _ in chosen) and per_source[rows[i].get("source_id")] < MAX_PER_SOURCE
                and all(per_topic[t] < MAX_PER_TOPIC for t in rows[i].get("topics") or ()))

    def add(i: int, slot: str) -> None:
        chosen.append((i, slot))
        per_source[rows[i].get("source_id")] += 1
        per_topic.update(rows[i].get("topics") or ())

    def take(candidates: np.ndarray, scores: np.ndarray, k: int, slot: str, min_fit: float | None = None) -> int:
        taken = 0
        for _ in range(k):
            best, best_value = None, -np.inf
            same = vecs[[j for j, _ in chosen]] if chosen else None
            for i in candidates:
                if not allowed(i) or (min_fit is not None and personal[i] < min_fit):
                    continue
                value = scores[i] - (SAMENESS * float(np.max(same @ vecs[i])) if same is not None else 0)
                if value > best_value:
                    best, best_value = i, value
            if best is None:
                break
            add(best, slot)
            taken += 1
        return taken

    take(fresh, fresh_score, SLOTS["fresh"], "fresh")
    fresh_fits = [personal[i] for i, _ in chosen]
    min_fit = min(fresh_fits) - BACKDATED_FIT_MARGIN if fresh_fits else None
    missing = SLOTS["backdated"] - take(backdated, backdated_score, SLOTS["backdated"], "backdated", min_fit)
    take(fresh, fresh_score, missing, "fresh")  # what nothing older filled

    explore, explore_topic = _explore(rows, quality, profile, allowed, rng)
    cards = [Card(int(rows[i]["id"]), slot, float(fresh_score[i] if slot == "fresh" else backdated_score[i]),
                  _why(i, slot, rows, vecs, parts, profile, liked, saved, source_names or {})) for i, slot in chosen]
    cards.sort(key=lambda c: -c.score)
    if explore is not None:
        add(explore, "explore")
        card = Card(int(rows[explore]["id"]), "explore", float(fresh_score[explore]),
                    {"text": f"Something different: {_label(explore_topic)}, which you have seen little of",
                     "parts": {"topic": explore_topic}})
        first = min(EXPLORE_FIRST_POSITION - 1, len(cards))
        cards.insert(int(rng.integers(first, len(cards) + 1)), card)
    for position, card in enumerate(cards, 1):
        card.position = position
    return cards


def _explore(rows, quality, profile: Profile, allowed, rng) -> tuple[int | None, str | None]:
    """The explore pick: quality >= EXPLORE_MIN_QUALITY, from the topic with the least evidence in the counters (alpha +
    beta beyond the prior); the best quality among those, ties drawn at random."""
    best, best_key, best_topic = None, None, None
    for i, row in enumerate(rows):
        topics = row.get("topics") or ()
        if quality[i] < EXPLORE_MIN_QUALITY or not topics or not allowed(i):
            continue
        evidence, topic = min((sum(profile.arm("topic", t)) - 2, t) for t in topics)
        key = (evidence, -quality[i], rng.random())
        if best_key is None or key < best_key:
            best, best_key, best_topic = i, key, topic
    return best, best_topic


def _why(i, slot, rows, vecs, parts, profile: Profile, liked: list[Liked], saved: list[Liked],
         source_names: dict[str, str]) -> dict:
    """The reason shown under "Why this?": a liked read (or, for a fresh card, a saved article) it is close to, else a
    counter that trusts its kind, else its quality. The parts are kept too, to see later what drove the pick."""
    row = rows[i]
    kept = {k: round(float(parts[k][i]), 3) for k in WEIGHTS}
    near = list(liked) if max(kept["interest"], kept["focus"]) >= 0.5 else []
    near += list(saved) if slot == "fresh" and kept["saved"] >= 0.5 else []
    if near:
        sims = np.array([float(vecs[i] @ like.vec) for like in near])
        j = int(np.argmax(sims))
        if sims[j] >= CLOSE_ENOUGH:
            done = "saved" if near[j].saved else "finished" if near[j].e >= 1.0 else "read"
            return {"text": f"Close to “{near[j].title}”, which you {done}", "parts": kept,
                    "near": {"title": near[j].title, "similarity": round(float(sims[j]), 3), "saved": near[j].saved}}
    f = features(row)
    reasons = []
    for kind in ("length", "topic", "source"):
        for key in f.get(kind, ()):
            a, b = profile.arm(kind, key)
            if a / (a + b) >= TRUSTED_RATE and a + b - 2 >= TRUSTED_EVIDENCE:
                reasons.append((a / (a + b), kind, key))
    if reasons:
        _, kind, key = max(reasons)
        text = (LENGTH_REASONS[key] if kind == "length" else f"You tend to finish what you open on {_label(key)}" if kind == "topic"
                else f"You often finish pieces from {source_names.get(key, key)}")
        return {"text": text, "parts": kept, "counter": {"kind": kind, "key": key}}
    return {"text": f"Rated {row.get('quality')} of 5 for depth and evidence", "parts": kept}


def leans_toward(cards: list[Card], rows_by_id: dict[int, dict], recent_topics: set[str], most: int = 2) -> list[str]:
    """The topics today's personal cards share with the last few days' good reads, most frequent first, as labels for
    the header ("Today leans toward databases, space"). Empty when nothing was read lately."""
    counts = Counter(t for c in cards if c.slot != "explore" for t in rows_by_id[c.article_id].get("topics") or ()
                     if t in recent_topics)
    return [_label(t) for t, _ in counts.most_common(most)]
