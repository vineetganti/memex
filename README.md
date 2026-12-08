# Memex

A personal reading app for iPhone that picks 10 articles a day and learns only from how you read them: active reading time and scroll depth. No ratings and no source lists to maintain.

Work in progress: the daily job collects and grades articles and picks each reader's 10. The iPhone app has its look
(Slate & Teal, see [`docs/DESIGN.md`](docs/DESIGN.md)); its screens come next.
The full guide will live in `docs/`, starting with `docs/HANDOVER.md`. Already there:
[`docs/OPERATIONS.md`](docs/OPERATIONS.md) (running the daily job) and [`docs/HOW-IT-LEARNS.md`](docs/HOW-IT-LEARNS.md)
(how reading becomes the next day's picks) and [`docs/DESIGN.md`](docs/DESIGN.md) (colours, fonts, components).

| Folder | What it holds |
|---|---|
| [`pipeline/`](pipeline/README.md) | the daily job: collects articles in the owner's domains, grades them with Claude, learns from reading and picks the day's 10 |
| [`app/`](app/README.md) | the iPhone app (Expo, React Native, TypeScript) |
| [`supabase/`](supabase/README.md) | the database schema, as migrations |
| [`docs/`](docs/OPERATIONS.md) | running it ([`OPERATIONS.md`](docs/OPERATIONS.md)), how it learns ([`HOW-IT-LEARNS.md`](docs/HOW-IT-LEARNS.md)) and the look ([`DESIGN.md`](docs/DESIGN.md)) |
| [`.github/workflows/`](.github/workflows) | `ci.yml` (tests), `daily.yml` (the daily job at 05:00 IST), `keepalive.yml` |
