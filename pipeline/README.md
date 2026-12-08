# Memex pipeline

The Python half of Memex: the daily job that collects articles in the owner's domains and grades each one with Claude
(`claude -p` on a Claude subscription, never an API key). Then it learns from each reader's reading time and picks
their 10 articles for the day.

Every morning it fetches the feeds and grades what is new, within a fixed Claude budget. Two free local checks come first: a domain gate drops headlines
outside the owner's domains, and a near-duplicate check drops a story the pool already has. Only articles in the owner's
domains that clear the quality bar enter the pool; the rest are stored with the reason, so nothing is graded twice. The pool lives in Postgres on Supabase
when `DATABASE_URL` is set, and in a local SQLite file otherwise (tests, offline runs).

> This folder is in a public repository. Private data (the database, `.env` and everything under `data/`) is git-ignored.

## Set up (Windows, from this folder)

```powershell
py -3.14 -m venv .venv
.venv\Scripts\python -m pip install -e ".[dev]"
copy .env.example .env      # optional for the tests; .env is git-ignored
.venv\Scripts\python -m pytest -q
```

The first run that needs the embedding model downloads it (about 70 MB, into the git-ignored `data/models/`). The tests
use a stand-in and never download it.

To use the shared pool, put Supabase's Session pooler string in `.env` as `DATABASE_URL` (Supabase dashboard,
**Connect** at the top of the project, **Session pooler**: port 5432, user `postgres.<project-ref>`, with the password
filled in). Then create the tables with `memex migrate`.

### Postgres tests

Without a test database the Postgres tests are skipped. To run them, start a throwaway local Postgres (Docker Desktop
running) and point `TEST_DATABASE_URL` at it, in `.env` or the environment:

```text
docker run -d --name memex-test-pg -e POSTGRES_PASSWORD=memex -p 127.0.0.1:55433:5432 pgvector/pgvector:pg17
TEST_DATABASE_URL=postgresql://postgres:memex@127.0.0.1:55433/postgres
```

The tests accept only a local server, and they work in their own `memex_test` database, which they create and wipe.
`docker start memex-test-pg` brings the container back after a restart.

## Commands

```text
memex daily [--dry-run]            the daily job: every feed, within the day's Claude budget (see below)
memex daily --feed NAME [--days 3] [--cap 5] [--max-docs 60] [--max-calls N] [--archive 1] [--refresh] [--dry-run]
                                    one feed only, with no budget unless --max-calls gives one
memex sources sync|discover|review|list   the sources table: seed it from the registry, find feeds, retire quiet ones
memex grade URL [--model MODEL]     grade one article and print the result, without storing it
memex migrate                       apply ../supabase/migrations to the DATABASE_URL database (each file once)
memex import OLD_DB                 copy the old pipeline's SQLite database into it, once (running it again adds nothing)
```

## The daily job

`memex daily` ([`ingest.py`](src/memex/ingest.py)) is what [`daily.yml`](../.github/workflows/daily.yml) runs at
05:00 IST. A Claude call is the scarce resource (the subscription's usage is shared with everything else), so the run
has a budget of 60 calls:

| Step | Calls |
|---|---|
| The registry's new or changed sources go into the `sources` table | none |
| The old pipeline's articles that were never graded: rated ones first (best rating first), then the newest | up to 10, from the back-dated 15, until none are left |
| Fresh articles from every feed and the discovered sources | up to 45 |
| Back-dated picks: up to 3 older articles | what is left of the 15 |
| Feed discovery; on Mondays the review of discovered sources | none |
| For each reader: learn from what they did with their cards, and pick today's 10 ([`rank/job.py`](src/memex/rank/job.py); Postgres only) | none |
| One row in `runs` with what the run used | none |

There are about three times more new candidates each day than calls, so they are graded in turn: the feeds
(engineering, markets, science and the rest) take one each per round, and within a feed its sources take turns. The 54
engineering blogs therefore cannot crowd out the few markets and policy sources, and the feed that opens each round
moves on daily. What the budget does not reach is not marked as seen: it competes again the next day while it is
still within the 3-day window. A call that fails still counts, so a usage limit cannot turn into a loop.

When Claude refuses in a way every later call would share (the token is rejected, 401 or 403, or the usage limit is
reached, 429), grading stops at that call and the rest waits for the next run. The run fails (exit 1, a red run in
Actions) when grading stopped this way, when no source could be read or when every call failed; the app then keeps
showing yesterday's cards. `memex daily --dry-run` reads the feeds and
runs the free checks, then reports what it would fetch and grade, with no page fetch, no model call and no write.
Running the job and renewing the token are in [`docs/OPERATIONS.md`](../docs/OPERATIONS.md).

## Where articles come from

- **Seed feeds** ([`sources/registry.py`](src/memex/sources/registry.py)): about 120 blogs, journals, news sites and
  official sources in the owner's domains, read by RSS, sitemap or listing page. A run takes at most `--cap` new posts
  from each. Markets and policy bring Indian markets news, the Federal Reserve, the ECB, the EIA, SEBI and tech-policy
  sites; [`docs/sources.md`](docs/sources.md) lists what was probed and what was left out, and why.
- **Adapters** ([`sources/adapters.py`](src/memex/sources/adapters.py)): sources whose documents are not web pages.
  NITI Aayog's reports are read from their PDFs, at most 2 a run, and new SEC S-1 filings from energy and tech companies
  from their main document. EDGAR reads nothing until `SEC_CONTACT` is set in `.env`, because the SEC asks every client
  to name a contact. Adapters skip the `--days` window, since NITI dates a report by its month only.
- **Hubs** ([`sources/hubs.py`](src/memex/sources/hubs.py)): places where other readers already picked what is worth
  reading. Each has its own cap per run and keeps its own order:

| Hub | What it takes | Cap |
|---|---|---|
| Hacker News | stories from the last 48 hours with at least 100 points, most points first | 15 |
| Lobsters | the 25 hottest stories, with their tags | 10 |
| Hugging Face daily papers | AI papers with at least 10 upvotes, most upvotes first | 8 |
| arXiv | the newest papers in the registry's eight science categories, two per category, from one API call | 7 |

Papers are graded on their abstract. arxiv.org bars its HTML pages to crawlers and asks for 15 seconds between
requests, so its pages are never fetched; the reader opens the abstract page. Any arXiv link (abstract or PDF, any
version) counts as the same paper. Hubs skip the `--days` window: they pick recent items themselves, and arXiv lists
Friday's papers after the weekend. `memex daily --feed hubs` reads only the hubs.

### Back-dated picks

Every run also resurfaces older articles, one list per turn, starting at a different list each day, with a bounded
number of tries so a bad day costs a bounded number of model calls: the daily job takes up to 3 with what is left of
its 15 back-dated calls, and a one-feed run takes `--archive` (default 1) in at most 3 tries. The lists are:

- the posts older than 14 days of every RSS feed and sitemap (all of a feed's posts once it has been silent for 90
  days), newest first, stored with `via = archive`;
- Hacker News stories from past years with at least 300 points, one search per topic of the taxonomy for three topics
  a day in turn (every topic comes round in nine days), best match first, stored with `via = hn-evergreen`. Once the
  app records reading (phase 3), the reader's top topics of the week replace the rotation.

A back-dated pick must grade 4 or more. The free checks apply to them too.

### Sources that look after themselves

The `sources` table holds every source the pipeline reads. `memex sources sync` seeds it from the registry. After
that `memex sources discover` looks at the sites of well-graded articles that Hacker News and Lobsters brought in, finds
the site's feed from its `<link rel="alternate">` tag (robots.txt respected, https only), and adds it on probation: at
most 5 a run, 10 a week and 200 in all. `memex daily --feed discovered` reads them. `memex sources review` is the
weekly pass: a discovered source goes dormant when it is silent for 90 days or fewer than 2 in 10 of its first 10 articles
are admitted, and blocked when most of its urls are paywalled or refused. Seed sources are never changed. A probation
source becomes active after 3 good reads, which needs the app (phase 3); until then it is read like an active one.

## How an article is graded

One `claude -p` call per article ([`summarize/grade.py`](src/memex/summarize/grade.py)) returns its domain and up to three
topics from [`taxonomy.py`](src/memex/taxonomy.py), a quality score from 1 to 5, whether it is promotional, a
breakthrough or open source, and a two-line summary. The grade is about the article, never about the reader: taste is
learned later from reading time.

An article enters the pool when its domain is not `none`, its quality is 3 or more, the model's confidence is not low,
and it is not promotional (unless it is a breakthrough or open source). Back-dated picks need quality 4 or more.

The model is `claude-haiku-5-5` (setting `GRADE_MODEL`), chosen by the eval in [`evals/`](evals/README.md).

## The free checks before grading

A Claude call is the scarce resource (at most 60 a day), so two checks run on the PC or runner first, with a small local
embedding model ([`embeddings.py`](src/memex/embeddings.py): `BAAI/bge-small-en-v1.5` through fastembed, CPU only).

- **Domain gate.** The title and the start of the feed's snippet are compared with each topic's description and
  example headlines, and with subjects outside every domain ([`taxonomy.py`](src/memex/taxonomy.py)). A headline
  must be closer to a topic than to any outside subject by `GATE_MARGIN`. This runs before the per-source cap, so a
  source's off-domain posts do not take its places. A watched page with no title yet skips it.
- **Near-duplicates.** A title at least 0.92 alike to one already in the pool (or accepted earlier in the run) is the
  same story from another url, unless both titles carry numbers and they differ (Postgres 17 and 18 stay apart).

What they stop is remembered as seen, with the reason (`skipped:outside_domains`, `skipped:near_duplicate`). Both
thresholds were set by [`evals/domain_gate.py`](evals/domain_gate.py) on real headlines; the results are in the evals
README. `memex grade URL` also prints what the gate would decide.

Each graded article keeps two vectors in the pool: its title (for the near-duplicate check) and its title with the
two-line summary (for picking the day's ten, phase 3).

## Layout

| Path | What it does |
|---|---|
| `src/memex/cli.py` | the `memex` command |
| `src/memex/ingest.py` | the daily job: the budget, the old pipeline's pending articles, discovery and the run record |
| `src/memex/daily.py` | one run over a feed: fetch, skip what was seen, the free checks, the order and the budget, get the full text, grade, store |
| `src/memex/embeddings.py` | the local embedding model, the domain gate and the near-duplicate check |
| `src/memex/config.py` | settings from the environment |
| `src/memex/taxonomy.py` | the owner's domains and topics, with the gate's example headlines and outside subjects |
| `src/memex/db/store.py` | SQLite store for tests and local runs; `open_store()` picks Postgres when `DATABASE_URL` is set |
| `src/memex/db/pg_store.py` | the same store on Postgres (the shared pool on Supabase) |
| `src/memex/db/migrate.py` | applies `../supabase/migrations`, recording each in the Supabase CLI's history table |
| `src/memex/db/legacy.py` | the one-time import of the old pipeline's database |
| `src/memex/db/readers.py` | the reader's tables on Postgres: what was shown and read in, engagement, the profile and the day's cards out |
| `src/memex/rank/` | learning and picking: `engagement.py` (a score per card), `taste.py` (the profile), `feed.py` (the day's 10), `job.py` (the morning step); [`docs/HOW-IT-LEARNS.md`](../docs/HOW-IT-LEARNS.md) |
| `src/memex/parse/` | URL canonicalisation, HTML to text, links, paywall and redirect handling |
| `src/memex/sources/` | the seed registry; RSS, sitemap, listing-page and hub readers; the NITI and EDGAR adapters (`adapters.py`); feed discovery and the weekly review (`discover.py`); full-text fetching |
| `src/memex/summarize/` | the locked-down `claude -p` backend, the prompt, the grading call, the admission rule and the number check |
| `tests/` | unit tests, with no network and no model calls; the Postgres ones need `TEST_DATABASE_URL` |
| `evals/` | the model-choice, domain-gate and taste-check evals and their results |
| `scripts/probe_feeds.py` | checks candidate engineering feeds |
| `docs/sources.md` | research notes on sources |
