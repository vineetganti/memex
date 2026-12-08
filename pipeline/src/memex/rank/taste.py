"""The taste profile, learned from engagement scores (engagement.py) and, at the start, the old pipeline's ratings.

Worked out again from scratch every morning from every signal since taste_reset_at, so a reset or a restore needs
nothing but moving that time, and no signal is ever counted twice. The pieces:

| Piece | What it captures | Fades with |
|---|---|---|
| up to MAX_INTEREST interest points: weighted k-means of the good reads' vectors | what the reader likes over weeks | HALF_LIFE_DAYS |
| a focus point: the good reads of the last FOCUS_DAYS days | what they are into right now | gone after FOCUS_DAYS |
| an avoid point: the bounces, glances, cards passed over and cleared | what they skip | HALF_LIFE_DAYS |
| Beta(alpha, beta) counters per topic, domain, source, category, length band and age (fresh or back-dated) | the kind of article they finish | HALF_LIFE_DAYS |
| up to MAX_SAVED saved points: weighted k-means of the articles they keep saved | what they chose to keep | SAVED_HALF_LIFE_DAYS, while still saved |

A signal weighs e times 0.5 ** (age in days / half-life). A good read (e > 0) adds its weight to its counters' alpha
and to the interest points; a poor one (e < 0) adds |weight| to beta and to the avoid point. Counters start at
Beta(1, 1). The old pipeline's ratings seed the first profile (top +1, good +0.5, skip -0.5) with a SEED_HALF_LIFE_DAYS
half-life counted from the profile's start, so within about two weeks the profile comes from reading alone.

The saved points are the reader's long memory: built from every article still in Saved, whatever taste_reset_at says
(a reset forgets reading, not what they chose to keep; unsaving an article takes it out the next morning), and used by
feed.py to give fresh candidates close to them a head start.

Pure: the daily job loads the signals and stores the rows; feed.py scores candidates with closeness() and draw()."""
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime

import numpy as np

HALF_LIFE_DAYS = 30.0
SEED_HALF_LIFE_DAYS = 7.0
FOCUS_DAYS = 3.0
MAX_INTEREST = 5
SAVED_HALF_LIFE_DAYS = 180.0  # a save made half a year ago guides half as much as today's
MAX_SAVED = 3
SEED_E = {5: 1.0, 3: 0.5, 1: -0.5}  # legacy rating (5 top, 3 good, 1 skip) -> e
ARM_KINDS = ("topic", "domain", "source", "category", "length", "age")
LENGTH_BANDS = ((5, "<5 min"), (15, "5-15 min"))  # minutes below; longer: LONG_BAND
LONG_BAND = ">15 min"
KMEANS_ROUNDS = 20


@dataclass(frozen=True)
class Signal:
    """One thing learned: an article's score, when it was learned, its vector and what kind of article it is."""
    article_id: int
    e: float
    at: datetime
    vec: np.ndarray | None
    features: dict[str, tuple[str, ...]] = field(default_factory=dict)  # arm kind -> keys, e.g. {"topic": ("databases",)}
    seed: bool = False  # from the old pipeline's ratings: fades faster and is never part of the focus point

    @property
    def half_life(self) -> float:
        return SEED_HALF_LIFE_DAYS if self.seed else HALF_LIFE_DAYS


@dataclass
class Point:
    vec: np.ndarray  # unit length
    weight: float


@dataclass
class Profile:
    interest: list[Point] = field(default_factory=list)
    focus: Point | None = None
    avoid: Point | None = None
    arms: dict[tuple[str, str], tuple[float, float]] = field(default_factory=dict)  # (kind, key) -> (alpha, beta)
    saved: list[Point] = field(default_factory=list)

    def closeness(self, vecs: np.ndarray) -> dict[str, np.ndarray]:
        """Cosine similarity of each vector (rows, unit length) to the interest points and the saved points (the closest
        one of each), the focus point and the avoid point; 0 where the profile has no such point."""
        n = len(vecs)

        def nearest(points: list[Point]) -> np.ndarray:
            return (np.max(vecs @ np.array([p.vec for p in points]).T, axis=1) if points and n
                    else np.zeros(n, dtype=np.float32))

        focus = vecs @ self.focus.vec if self.focus and n else np.zeros(n, dtype=np.float32)
        avoid = vecs @ self.avoid.vec if self.avoid and n else np.zeros(n, dtype=np.float32)
        return {"interest": nearest(self.interest), "focus": focus, "avoid": avoid, "saved": nearest(self.saved)}

    def arm(self, kind: str, key: str) -> tuple[float, float]:
        return self.arms.get((kind, key), (1.0, 1.0))

    def mean(self, kind: str, keys: tuple[str, ...]) -> float:
        """The counters' expected rate, averaged over keys (0.5 when there are none)."""
        if not keys:
            return 0.5
        return float(np.mean([a / (a + b) for a, b in (self.arm(kind, k) for k in keys)]))

    def draw(self, kind: str, keys: tuple[str, ...], rng: np.random.Generator) -> float:
        """A random draw from each key's counter, averaged: a little-known key sometimes draws high and gets tested."""
        if not keys:
            return 0.5
        return float(np.mean([rng.beta(*self.arm(kind, k)) for k in keys]))

    def rows(self) -> tuple[list[tuple[str, int, np.ndarray, float]], list[tuple[str, str, float, float]]]:
        """For taste_points (kind, k, vec, weight) and taste_arms (kind, key, alpha, beta)."""
        points = [("interest", k, p.vec, p.weight) for k, p in enumerate(self.interest)]
        points += [(kind, 0, p.vec, p.weight) for kind, p in (("focus", self.focus), ("avoid", self.avoid)) if p]
        points += [("saved", k, p.vec, p.weight) for k, p in enumerate(self.saved)]
        return points, [(kind, key, a, b) for (kind, key), (a, b) in sorted(self.arms.items())]


def length_band(word_count: int | None, words_per_minute: int = 230) -> str | None:
    if word_count is None:
        return None
    minutes = word_count / words_per_minute
    return next((band for below, band in LENGTH_BANDS if minutes < below), LONG_BAND)


def features(article: dict, slot: str | None = None) -> dict[str, tuple[str, ...]]:
    """An article's counter keys. article: a pool row (topics, domain, source_id, category, word_count); slot: the card's
    slot, which sets the age key (an explore card counts as fresh). Missing values give no key."""
    out = {"topic": tuple(article.get("topics") or ()), "domain": (article.get("domain"),), "source": (article.get("source_id"),),
           "category": (article.get("category"),), "length": (length_band(article.get("word_count")),),
           "age": (("backdated" if slot == "backdated" else "fresh") if slot else None,)}
    return {kind: tuple(k for k in keys if k) for kind, keys in out.items() if any(keys)}


def seed_signals(rated: list[tuple[dict, np.ndarray | None, int]], start: datetime) -> list[Signal]:
    """The old pipeline's ratings as signals dated `start` (the profile's start): (article row, vector, rating 1/3/5)."""
    return [Signal(article.get("id", 0), SEED_E[rating], start, vec, features(article), seed=True)
            for article, vec, rating in rated if rating in SEED_E]


def decay(signal: Signal, now: datetime) -> float:
    age_days = max(0.0, (now - signal.at).total_seconds() / 86400)
    return 0.5 ** (age_days / signal.half_life)


def _unit(v: np.ndarray) -> np.ndarray:
    n = float(np.linalg.norm(v))
    return v / n if n > 0 else v


def _mean_point(vecs: np.ndarray, weights: np.ndarray) -> Point | None:
    if not len(vecs) or weights.sum() <= 0:
        return None
    return Point(_unit((weights[:, None] * vecs).sum(axis=0)).astype(np.float32), float(weights.sum()))


def interest_points(vecs: np.ndarray, weights: np.ndarray, most: int = MAX_INTEREST) -> list[Point]:
    """Weighted k-means on the unit sphere (cosine), started from the heaviest vector and then, each time, the one
    farthest from every centre so far (weighted). k grows with the number of good reads: sqrt(n / 2), 1 to `most`."""
    n = len(vecs)
    if n == 0:
        return []
    k = min(most, n, max(1, int(np.sqrt(n / 2))))
    centres = [vecs[int(np.argmax(weights))]]
    while len(centres) < k:
        far = (1 - np.max(vecs @ np.array(centres).T, axis=1)) * weights
        centres.append(vecs[int(np.argmax(far))])
    centres = np.array(centres)
    for _ in range(KMEANS_ROUNDS):
        assign = np.argmax(vecs @ centres.T, axis=1)
        moved = np.array([_unit((weights[assign == j, None] * vecs[assign == j]).sum(axis=0)) if np.any(assign == j)
                          else centres[j] for j in range(len(centres))])
        if np.allclose(moved, centres):
            break
        centres = moved
    assign = np.argmax(vecs @ centres.T, axis=1)
    points = [Point(centres[j].astype(np.float32), float(weights[assign == j].sum())) for j in range(len(centres))
              if np.any(assign == j)]
    return sorted(points, key=lambda p: -p.weight)


def saved_points(saved: list[tuple[np.ndarray, datetime]], now: datetime, most: int = MAX_SAVED) -> list[Point]:
    """The saved points from the articles still saved: (vector, saved_at). Each weighs 0.5 ** (age / SAVED_HALF_LIFE_DAYS),
    so newer saves lead; grouped like the interest points."""
    if not saved:
        return []
    vecs = np.array([v for v, _ in saved], dtype=np.float32)
    weights = np.array([0.5 ** (max(0.0, (now - at).total_seconds() / 86400) / SAVED_HALF_LIFE_DAYS) for _, at in saved])
    return interest_points(vecs, weights, most)


def build(signals: list[Signal], now: datetime) -> Profile:
    """The profile from every signal since the last reset (the caller filters them), as of `now`."""
    arms: dict[tuple[str, str], list[float]] = defaultdict(lambda: [1.0, 1.0])
    good: list[tuple[np.ndarray, float]] = []
    poor: list[tuple[np.ndarray, float]] = []
    recent: list[tuple[np.ndarray, float]] = []
    for s in signals:
        w = s.e * decay(s, now)
        if w == 0:
            continue
        for kind, keys in s.features.items():
            for key in keys:  # an article's weight is shared between its keys (up to three topics)
                arms[(kind, key)][0 if w > 0 else 1] += abs(w) / len(keys)
        if s.vec is None:
            continue
        if w > 0:
            good.append((s.vec, w))
            if not s.seed and (now - s.at).total_seconds() <= FOCUS_DAYS * 86400:
                recent.append((s.vec, s.e))
        else:
            poor.append((s.vec, -w))

    def stack(pairs):
        if not pairs:
            return np.zeros((0, 1), dtype=np.float32), np.zeros(0)
        return np.array([v for v, _ in pairs], dtype=np.float32), np.array([w for _, w in pairs], dtype=np.float64)

    return Profile(interest=interest_points(*stack(good)), focus=_mean_point(*stack(recent)), avoid=_mean_point(*stack(poor)),
                   arms={key: (a, b) for key, (a, b) in arms.items()})


def from_rows(points: list[tuple[str, int, np.ndarray, float]], arms: list[tuple[str, str, float, float]]) -> Profile:
    """The profile as stored (taste_points, taste_arms), for the app's "What Memex learned" and for tests."""
    by_kind: dict[str, list[tuple[int, Point]]] = defaultdict(list)
    for kind, k, vec, weight in points:
        by_kind[kind].append((k, Point(np.asarray(vec, dtype=np.float32), float(weight))))
    first = {kind: min(ps, key=lambda kp: kp[0])[1] for kind, ps in by_kind.items() if kind in ("focus", "avoid")}
    ordered = {kind: [p for _, p in sorted(by_kind[kind], key=lambda kp: kp[0])] for kind in ("interest", "saved")}
    return Profile(interest=ordered["interest"], focus=first.get("focus"), avoid=first.get("avoid"),
                   arms={(kind, key): (a, b) for kind, key, a, b in arms}, saved=ordered["saved"])
