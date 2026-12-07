# Memex pipeline

The Python half of Memex: the daily job that collects articles in the owner's domains and grades each one with Claude
(`claude -p` on a Claude subscription, never an API key). Later milestones add the shared Postgres pool, new sources,
learning from reading time and the pick of ten articles a day.

Today it fetches the seed feeds into a local SQLite store and grades what is new.

> This folder is in a public repository. Private data (the database, `.env` and everything under `data/`) is git-ignored.

## Set up (Windows, from this folder)

```powershell
py -3.14 -m venv .venv
.venv\Scripts\python -m pip install -e ".[dev]"
copy .env.example .env      # optional for the tests; .env is git-ignored
.venv\Scripts\python -m pytest -q
```

## Command

```text
memex daily [--days 3] [--cap 5] [--max-docs 60] [--archive 1] [--refresh]
```

## Layout

| Path | What it does |
|---|---|
| `src/memex/cli.py` | the `memex` command |
| `src/memex/daily.py` | one run over a feed: fetch, skip what was seen, get the full text, grade, store |
| `src/memex/config.py` | settings from the environment |
| `src/memex/db/store.py` | SQLite store for tests and local runs |
| `src/memex/parse/` | URL canonicalisation, HTML to text, links, paywall and redirect handling |
| `src/memex/sources/` | the seed registry; RSS, sitemap, listing-page, EDGAR and NITI adapters; full-text fetching |
| `src/memex/summarize/` | the locked-down `claude -p` backend, the prompts, the grading call and the number check |
| `tests/` | unit tests, with no network and no model calls |
| `scripts/probe_feeds.py` | checks candidate engineering feeds |
| `docs/sources.md` | research notes on sources |
