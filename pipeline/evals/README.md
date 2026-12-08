# Evals

Three evals, each run by hand and recorded here: which Claude model grades the pool, the thresholds of the free checks
that run before grading, and whether the taste profile ranks what the owner liked above what they skipped.

## Model choice: which Claude model grades the pool

[`model_choice.py`](model_choice.py) answers one question: can the cheaper model grade articles as well as the stronger one?
Every new article gets one grading call (domain, topics, quality 1–5, a two-line summary), so this model runs up to 60
times a day on the owner's subscription.

**Data.** The owner rated 94 articles in the old pipeline over seven days: 23 top learning, 37 good and 34 skip.
The eval re-fetches them (93 still had readable text) and grades each one with both models. The prompt is
reader-independent: it never sees the ratings. It measures quality, not the owner's taste, which the app learns
from reading time.

**Rule, fixed before the first run.** Use the cheaper model if its AUC (quality score, good + top vs skip) is within 0.05
of the stronger model's, and its share of summaries with numbers the article does not contain is at most 5 points worse.

### Results (2026-12-07)

Run with Claude Code's aliases `haiku` and `sonnet`, which resolve to `claude-haiku-5-5` and `claude-sonnet-5-5`
(checked the next day). Effort low, text clipped at 16,000 characters.

| Model | AUC good+top vs skip | AUC top vs rest | Spearman vs rating | Mean quality (skip / good / top) | Unverified numbers | Flagged promotional | Mean input / output tokens | Mean seconds |
|---|---|---|---|---|---|---|---|---|
| Haiku | 0.66 | 0.60 | 0.27 | 2.9 / 3.4 / 3.5 | 3% | 32% | 7,297 / 568 | 4.5 |
| Sonnet | 0.66 | 0.58 | 0.26 | 2.6 / 3.1 / 3.2 | 4% | 40% | 7,053 / 500 | 5.3 |

The old pipeline's personal relevance score reached AUC 0.65 on the same articles, and it was tuned to these very
ratings. A grade that never sees the reader matches it, which supports learning taste separately from quality.

What the admission rule ([`summarize/grade.py`](../src/memex/summarize/grade.py)) does to each rating group (top / good / skip):

| Model | Admitted to the pool | Quality 4+ (back-dated and explore) | Flagged promotional |
|---|---|---|---|
| Haiku | 91% / 83% / 41% | 57% / 56% / 32% | 13% / 25% / 53% |
| Sonnet | 78% / 69% / 41% | 39% / 39% / 21% | 4% / 39% / 65% |

The two models agree on the domain for 78% of articles, give the same quality for 69% and are within one point for all of them.

**Decision: Haiku.** Its AUC equals Sonnet's (a paired bootstrap puts the difference between −0.06 and +0.06), and it
flags fewer unverified numbers. It admits more of the articles the owner valued for the same share of skipped ones.
The daily job pins the full ID: `GRADE_MODEL=claude-haiku-5-5` ([`config.py`](../src/memex/config.py)).

Without the promotional check, the pool would take 59% of the skipped articles instead of 41% for 3 points more of the
good ones, so the check stays.

### Follow-up: the ai/systems boundary (2026-12-08)

Half of the domain disagreements (10 of 20) were articles Haiku filed under systems and Sonnet under ai. The prompt now
has one more sentence: building, training, serving or speeding up ML models (including GPUs and inference performance)
is ai, and general software infrastructure that merely uses AI is systems. Nothing else in the prompt or the schema
changed.

Haiku re-graded those 10 articles with the new sentence. Judged by hand against the rule (not against Sonnet, which put
two articles about sandboxing AI products under ai), its labels matched the rule on 7 instead of 4. Three still land in
systems: two about running GPU and distributed AI workloads, and an AI research result on verifying software. Of 10 articles where both models had agreed on ai or systems, 9 kept their domain; the one that changed
was a product announcement that fits neither well. This was a single run, and Haiku's answers vary a little between
runs, so read it as a direction, not a measurement.

### Running it again

Re-run it after changing the grading prompt, the schema or the admission rule, or when a new model comes out. Run it
from `pipeline/`. The article texts, grades and ratings are private and stay in the git-ignored `data/model-choice/`.

```text
python -I evals/model_choice.py fetch --db OLD_DB           # OLD_DB: the old pipeline's SQLite with the ratings
python -I evals/model_choice.py grade --models haiku,sonnet   # resumes where it stopped; about 190 calls
python -I evals/model_choice.py report --models haiku,sonnet  # writes data/model-choice/report.md
```

Grading goes through `grade_article`, the function the daily job calls, so the eval always measures the production
prompt, schema and settings. Use the venv's Python (`.venv\Scripts\python` on Windows, `.venv/bin/python` on a Mac).

## Domain gate and near-duplicates: the free checks before grading

[`domain_gate.py`](domain_gate.py) sets the two thresholds in [`embeddings.py`](../src/memex/embeddings.py). Both checks
run on a small local embedding model (`BAAI/bge-small-en-v1.5`) before an article is fetched, so whatever they stop
costs no fetch and no Claude call.

**Data (2026-12-08).** 890 headlines, each with its title and, where the source has one, a snippet:

| Source | Headlines |
|---|---|
| Hacker News, previous 10 days, at least 100 points | 417 |
| Lobsters (hottest and newest) | 25 |
| arXiv, newest 15 in each of 14 categories | 187 |
| Seed feeds: the newest posts of the last 60 days, up to 4 per feed, from 85 feeds | 261 |

**Labels.** The grading model (Haiku) named each headline's topic and domain from the same title and snippet the gate
sees. It was told to choose a topic when unsure, because a later step reads the whole article; the gate should stop
only what the grader would call `none`. A first pass that asked for the domain alone called just 48 of the 890 `none`,
putting an earthquake report and the extinction of Steller's sea cow under science. The labels used here require one
of the listed topics: 730 in a domain and 160 `none`. Spot checks show noise in both directions (it calls some
condensed-matter arXiv papers `none`), so read the figures as approximate. The two passes took 30 Haiku calls.

**Results.** The score is the similarity to the closest topic (its description or an example headline) minus the
similarity to the closest subject outside the domains.

| Score | AUC | Keeping 95% of in-domain stops | Keeping 97% stops | Keeping 99% stops |
|---|---|---|---|---|
| Margin: closest topic minus closest outside subject | 0.83 | 45% of `none` | 29% | 17% |
| Closest topic alone | 0.77 | 31% | 25% | 16% |

At a margin of 0, by source:

| Source | In-domain headlines stopped | `none` headlines stopped |
|---|---|---|
| Hacker News | 14 of 318 | 31 of 99 |
| Seed feeds | 5 of 224 | 13 of 37 |
| arXiv | 3 of 169 | 2 of 18 |
| Lobsters | 0 of 19 | 1 of 6 |

**Decision.** `GATE_MARGIN = 0`, which keeps 97% of what the labels put in a domain. On Hacker News about one
off-domain story in three never costs a fetch or a Claude call, for about one in-domain story in 25. The in-domain
stories it stops are mostly opinion pieces and AI applied to other fields (an archaeology dataset, a media model).
After reading them, one example headline for applied AI was added to `taxonomy.py`; it rescued one story and left the
totals unchanged. Because that change was made on this sample, check the figures again on a fresh one.

**Near-duplicates.** `python -I evals/domain_gate.py pairs` lists the most alike titles in the sample:

- **Real duplicates scored 0.93 to 1.00.** These were the same story from two outlets, or posted twice. Examples:
  "Tesla, SpaceX Call Off Merger Talks" and "Tesla and SpaceX end talks over merger" (0.93); two Intel hyper-threading
  bug reports (0.95).
- **The closest two different articles scored 0.925.** Both were post-quantum cryptography pieces in a busy week.
- **One false match above that:** "Ask HN: Who is hiring?" and "Who wants to be hired?" for the same month (0.965).

The threshold stays at the planned 0.92. The number rule separated "Cohere Transcribe 2" from "MAI Transcribe 2.5"
(0.915). In its first form, which required equal numbers, it also split two real duplicates: "1st images" and "First
Images" (0.93), and "4D" and "four-dimensional" (0.93). It now applies only when both titles carry numbers.

### Running it again

Re-run it after changing the anchors in `taxonomy.py`, the model or the thresholds. Run it from `pipeline/`. The
headlines and labels stay in the git-ignored `data/domain-gate/`.

```text
python -I evals/domain_gate.py collect          # about 900 headlines; a few minutes
python -I evals/domain_gate.py label            # about 15 Haiku calls; resumes where it stopped
python -I evals/domain_gate.py report --show    # the table above, and the headlines the gate gets wrong
python -I evals/domain_gate.py pairs            # the most alike titles
```

## Taste check: does the profile rank liked articles above skipped ones?

[`taste_check.py`](taste_check.py) tests the taste profile (`src/memex/rank/taste.py`) before any reading exists, on
the 94 ratings from the old pipeline. In 5-fold cross-validation, a profile is built from four fifths of the ratings,
the way day one's seed is (top +1, good +0.5, skip -0.5), and scores the fifth it has not seen with the ranker's
personal terms: closeness to the interest and avoid points, and the counters' means (the ranker draws from them at
random instead). Quality and freshness are left out, since they are not taste. The split is shuffled 20 times.

**Bar, set in the plan:** AUC of at least 0.70 for good + top against skip.

### Results (2026-12-08)

94 rated articles (23 top, 37 good, 34 skip). Vectors are title vectors, which all 94 have; only 20 had been graded
again by then, so most have no topics or category, and the counters that carry the signal are mostly the source's.

| Terms | Mean AUC | Lowest | Highest |
|---|---|---|---|
| vectors: interest points minus the avoid point | 0.654 | 0.610 | 0.705 |
| counters: topic, category, length, source | 0.762 | 0.738 | 0.788 |
| both, with the ranker's weights | **0.795** | 0.767 | 0.824 |

The profile passes the bar. The ratings were made on the old pipeline's lists, where the source was visible and the
sources were few, so part of what the source counter learns here is which feeds the owner trusted. Reading in the app
replaces the seed within about two weeks (a 7-day half-life), and the check is worth running again in phase 5 with
title-and-summary vectors and topics for every rated article.

### Running it again

From `pipeline/`, with `DATABASE_URL` in `.env`: `python -I evals/taste_check.py`. It reads the pool, writes nothing
and prints only numbers.
