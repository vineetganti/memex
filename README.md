# Memex

A personal reading app for iPhone that picks 10 articles a day and learns only from how you read them: active reading time and scroll depth. No ratings and no source lists to maintain.

Work in progress. The full guide will live in `docs/`, starting with `docs/HANDOVER.md`.

| Folder | What it holds |
|---|---|
| [`pipeline/`](pipeline/README.md) | the daily job: collects articles in the owner's domains and grades them with Claude |
| [`supabase/`](supabase/README.md) | the database schema, as migrations |
