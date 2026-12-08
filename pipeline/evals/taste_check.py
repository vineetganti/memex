"""Does the taste profile (rank/taste.py) rank what the owner liked above what they skipped?

  python -I evals/taste_check.py

The owner rated 94 articles in the old pipeline (top 23, good 37, skip 34; legacy_ratings in the pool). In 5-fold
cross-validation, a profile is built from four fifths of the ratings (as day one's seed: top +1, good +0.5, skip -0.5)
and scores the fifth it has not seen, with the ranker's personal terms (feed.py's weights, the counters' means instead
of random draws). The score is the AUC of good + top against skip; the split is repeated with 20 shuffles. The plan's
bar is AUC >= 0.70.

Vectors are the title vectors, which every rated article has (the title-and-summary vector exists only once the daily
job has graded it again). Reads the pool through DATABASE_URL and writes nothing; it prints numbers only. Results are
in evals/README.md."""
from datetime import UTC, datetime

import numpy as np

from memex.config import settings
from memex.db.pg_store import connect
from memex.rank import taste

FOLDS, SHUFFLES = 5, 20
NOW = datetime.now(UTC)
# feed.py's weights for the personal terms; quality and freshness are left out: they are not taste
WEIGHTS = {"interest": 0.30, "avoid": -0.20, "topic": 0.10, "category": 0.05, "length": 0.05, "source": 0.05}


def load() -> list[dict]:
    with connect(settings.database_url) as conn:
        cur = conn.execute("select a.id, a.source_id, a.domain, a.topics, a.category, a.word_count, a.title_vec::real[],"
                           " r.rating from legacy_ratings r join articles a using (url_key) where a.title_vec is not null")
        cols = [c.name for c in cur.description]
        return [dict(zip(cols, row, strict=True)) for row in cur.fetchall()]


def auc(scores: np.ndarray, positive: np.ndarray) -> float:
    """Mann-Whitney: the chance that a random liked article scores above a random skipped one (ties count half)."""
    pos, neg = scores[positive], scores[~positive]
    return float(((pos[:, None] > neg[None, :]).sum() + 0.5 * (pos[:, None] == neg[None, :]).sum()) / (len(pos) * len(neg)))


def score(profile: taste.Profile, rows: list[dict], vecs: np.ndarray, terms: set[str]) -> np.ndarray:
    near = profile.closeness(vecs)
    out = np.zeros(len(rows))
    for i, row in enumerate(rows):
        f = taste.features(row)
        parts = {"interest": near["interest"][i], "avoid": near["avoid"][i],
                 **{kind: profile.mean(kind, f.get(kind, ())) for kind in ("topic", "category", "length", "source")}}
        out[i] = sum(WEIGHTS[k] * parts[k] for k in terms)
    return out


def main() -> None:
    rows = load()
    vecs = np.array([r["title_vec"] for r in rows], dtype=np.float32)
    ratings = np.array([r["rating"] for r in rows])
    liked = ratings >= 3
    print(f"{len(rows)} rated articles: {int((ratings == 5).sum())} top, {int((ratings == 3).sum())} good,"
          f" {int((ratings == 1).sum())} skip; {sum(1 for r in rows if r['topics'])} with topics from a new grade")
    variants = {"vectors (interest - avoid)": {"interest", "avoid"},
                "counters (topic, category, length, source)": {"topic", "category", "length", "source"},
                "both": set(WEIGHTS)}
    results: dict[str, list[float]] = {name: [] for name in variants}
    for shuffle in range(SHUFFLES):
        rng = np.random.default_rng(shuffle)
        fold = np.empty(len(rows), dtype=int)
        for label in (True, False):  # stratified: each fold gets its share of liked and skipped
            idx = rng.permutation(np.flatnonzero(liked == label))
            fold[idx] = np.arange(len(idx)) % FOLDS
        for name, terms in variants.items():
            scores = np.zeros(len(rows))
            for k in range(FOLDS):
                train, test = np.flatnonzero(fold != k), np.flatnonzero(fold == k)
                profile = taste.build(taste.seed_signals([(rows[i], vecs[i], int(ratings[i])) for i in train], NOW), NOW)
                scores[test] = score(profile, [rows[i] for i in test], vecs[test], terms)
            results[name].append(auc(scores, liked))
    print(f"\nAUC, good + top vs skip, {FOLDS}-fold, {SHUFFLES} shuffles (mean, lowest, highest):")
    for name, values in results.items():
        print(f"  {name:45} {np.mean(values):.3f}  {np.min(values):.3f}  {np.max(values):.3f}")


if __name__ == "__main__":
    main()
