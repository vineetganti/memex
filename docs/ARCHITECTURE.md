# Architecture

Memex has three pieces: a daily job, a database and an iPhone app. They talk only through the database.

```mermaid
flowchart LR
  subgraph GH["GitHub Actions (daily.yml, 05:00 IST)"]
    C[Collect: feeds, hubs, archives] --> G[Free checks: domain gate, near-duplicates] --> F[Fetch the page] --> Q["Grade: claude -p (Haiku)"] --> A[Admit to the pool]
    A --> L[Learn from yesterday's reading] --> P[Pick each reader's 10]
  end
  subgraph SB["Supabase (Postgres + pgvector, Auth)"]
    POOL[(articles, sources, runs)]
    RDR[(feed_items, reads, impressions, saves, taste_*)]
  end
  subgraph PH["iPhone app (Expo, React Native)"]
    T[Today] --> R[Reader: WebView + tracker]
    R --> Qu[Event queue]
  end
  A --> POOL
  P --> RDR
  RDR -- "cards (row-level security)" --> T
  Qu -- "reads, impressions every 30 s" --> RDR
  RDR -- "next morning" --> L
  R -- "the page itself" --> WEB[(the publisher's site)]
```

## The pieces

| Piece | Where it runs | What it is | What it reaches |
|---|---|---|---|
| The daily job | GitHub Actions, `ubuntu-latest`, once a day ([`daily.yml`](../.github/workflows/daily.yml)) | Python 3.14, the `memex` package in [`pipeline/`](../pipeline/README.md) | the feeds and article pages (https only, robots.txt respected); Claude through `claude -p`; Supabase as the database owner |
| The database | Supabase, free plan, Mumbai | Postgres 17 with pgvector 0.8 in the `extensions` schema; Supabase Auth for the one user | nothing: the others reach it |
| The app | the iPhone: Expo Go today, an Xcode build after the handover | Expo SDK 58, React Native, TypeScript, expo-router ([`app/`](../app/README.md)) | Supabase with the publishable key, as the signed-in user; article pages in a WebView; EAS Update for new JavaScript |
| Updates | Expo's servers (EAS Update) | the app's JavaScript bundle, channel `production` | nothing |
| CI | GitHub Actions on every push ([`ci.yml`](../.github/workflows/ci.yml)) | the pipeline's tests on a throwaway Postgres, the app's tests, TypeScript, expo-doctor and the docs check | no secrets, no network services |

## A day

All times IST.

| When | What happens | Where |
|---|---|---|
| 05:00 (often a few minutes late) | GitHub starts **Daily**. It reads the feeds, runs the free checks, fetches pages and grades up to 60 articles with Claude, then admits the good ones to the pool | Actions, then Supabase |
| about 05:10 | **Learn and pick:** for each reader, score what they did with every card since `taste_reset_at`, rebuild the taste profile from scratch, pick today's 10, write `feed_items`, `feed_notes` and `reading_days` | Actions ([`rank/job.py`](../pipeline/src/memex/rank/job.py)) |
| about 05:15 | One `runs` row records what the run used. The app's "Updated 05:15" line reads it | Supabase |
| 07:30 (your choice) | The phone shows the reminder. It is scheduled on the phone, so it fires even if the run failed | iPhone |
| during the day | Today shows the 10. Opening one loads the publisher's page; the tracker counts active time and depth; the queue sends `reads` and `impressions` every 30 s and when the app goes to the background | iPhone, then Supabase |
| until 05:00 next day | Reading still counts for the day it was shown, for the streak | Supabase ([`rank/streak.py`](../pipeline/src/memex/rank/streak.py)) |

If the run fails, nothing is written for today: the app keeps showing the last good day's cards with their "Updated"
time. [`OPERATIONS.md`](OPERATIONS.md) has the fixes.

## Data flow, in words

1. **Collect.** About 125 seed sources ([`sources/registry.py`](../pipeline/src/memex/sources/registry.py)), four hubs
   (Hacker News, Lobsters, Hugging Face papers, arXiv), two adapters (NITI PDFs, EDGAR filings), older posts from every
   feed, and feeds discovered from well-graded articles. Each item becomes a `Document`.
2. **Free checks, before any fetch or model call.** A local embedding model (bge-small, on the CPU) drops headlines
   outside the owner's domains and near-duplicates of what the pool already has. What they drop is remembered with
   the reason, so it is never looked at again.
3. **Grade.** One `claude -p` call per article, with no tools and a JSON schema
   ([`summarize/backend.py`](../pipeline/src/memex/summarize/backend.py)), returns domain, topics, quality 1–5, flags
   and a two-line summary. At most 60 calls a day, shared round-robin between the feeds.
4. **Store.** Admitted and rejected articles both go to `articles` (rejected ones with why). Article text is never
   stored, only the title, the summary and two vectors.
5. **Learn.** Engagement per card (from time, depth, saves, clears), then the profile: interest, focus, avoid and saved
   points, and Beta counters per topic, domain, source, category, length and age
   ([`HOW-IT-LEARNS.md`](HOW-IT-LEARNS.md)).
6. **Pick.** 6 fresh, 3 back-dated, 1 explore, never an article shown before, with a "Why this?" for each.
7. **Read.** The app shows the cards, opens the publisher's page, and sends back only time, depth, saves and clears.

## The database

Every per-reader table has `reader_id` and row-level security that lets a signed-in user reach only their own rows.
The pool tables are closed to the app except for the columns of articles on the reader's own cards.
[`supabase/README.md`](../supabase/README.md) lists the migrations and the rules for new ones.

| Table | Written by | Read by | Holds |
|---|---|---|---|
| `articles` | job | job; app (only articles on its cards, some columns) | every graded article: url, source, title, dates, domain, topics, quality, summary, why, vectors, state (admitted, rejected, pending) |
| `seen_urls`, `page_state`, `http_validators` | job | job | what was already handled, and the caches that make unchanged feeds cost nothing |
| `sources` | job | job; app (names) | every source, with its kind, state (active, probation, dormant, blocked) and counts |
| `runs` | job | app ("Updated") | one row per run: ok, and a summary of counts and failed sources |
| `readers` | Auth trigger, app (theme, reminder time) | job, app | one row per user: `taste_reset_at`, `notify_at`, `theme` |
| `feed_items`, `feed_notes` | job | app | the day's cards with slot, score and "Why this?"; the day's "leans toward" line |
| `reads`, `impressions`, `clears` | app | job | what the reader did, each with an id made on the phone; a trigger refuses impossible readings |
| `saves` (with collections) | app | app, job | what the reader kept |
| `engagement`, `taste_points`, `taste_arms`, `taste_snapshots` | job (snapshots: `reset_taste`) | job, app ("What Memex learned") | the learned profile and the snapshot Restore puts back |
| `reading_days` | job | app | each day's streak result |
| `legacy_ratings` | the one-time import | job (the seed profile) | the 94 ratings from the old pipeline |

Functions the app calls: `reset_taste(mode)`, `restore_taste(snapshot_id)` and `delete_my_data()`. Each is
`security definer` and acts only on `auth.uid()`'s rows.

## Secrets and where they live

| Secret | Lives in | Used by | Never |
|---|---|---|---|
| `CLAUDE_CODE_OAUTH_TOKEN` (one year, from `claude setup-token`) | GitHub Actions secret | `daily.yml` only | in a file, a log or a pull-request workflow |
| `DATABASE_URL` (Session pooler, database owner) | GitHub Actions secret; `pipeline/.env` on the PC | the job | in the app |
| `SEC_CONTACT` (optional) | GitHub Actions secret; `pipeline/.env` | the EDGAR adapter's User-Agent | in the repo |
| Supabase URL and publishable key | `app/.env`, built into the app and its updates | the app | the secret or `service_role` key: never in the app |
| Your Memex password | Supabase Auth; the session is kept on the phone | sign-in | anywhere else |

The repository and its Actions logs are public, so the job prints counts, titles and source ids only.

## Limits that shape the design

| Limit | Effect |
|---|---|
| Claude calls share the subscription's usage | at most 60 a day; free checks run first; 401, 403 and 429 stop grading for the day |
| GitHub turns off a public repo's schedules after 60 days without a commit | [`keepalive.yml`](../.github/workflows/keepalive.yml) turns them on monthly |
| Supabase's free plan pauses an idle project after a week | the daily job uses it every day |
| Supabase's direct connection is IPv6 only | the job uses the Session pooler (IPv4) |
| Expo Go opens only updates for its SDK | runtime version `exposdk:58.0.0` until the Xcode build ([`HANDOVER.md`](HANDOVER.md)) |
| A free Apple Personal Team | no push notifications (local reminder only), no Sign in with Apple, installs last 7 days |
