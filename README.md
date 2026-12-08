# Memex

A personal reading app for iPhone that picks 10 articles a day and learns only from how you read them: active reading time and scroll depth. No ratings and no source lists to maintain.

Work in progress: the daily job runs; the ranker and the app come next. The full guide will live in `docs/`, starting
with `docs/HANDOVER.md`; [`docs/OPERATIONS.md`](docs/OPERATIONS.md) already covers running the daily job.

| Folder | What it holds |
|---|---|
| [`pipeline/`](pipeline/README.md) | the daily job: collects articles in the owner's domains and grades them with Claude |
| [`supabase/`](supabase/README.md) | the database schema, as migrations |
| [`docs/`](docs/OPERATIONS.md) | running it: secrets, the schedule, renewing the Claude token |
| [`.github/workflows/`](.github/workflows) | `ci.yml` (tests), `daily.yml` (the daily job at 05:00 IST), `keepalive.yml` |
