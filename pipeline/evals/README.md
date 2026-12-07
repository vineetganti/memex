# Evals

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
