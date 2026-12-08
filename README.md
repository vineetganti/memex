# Memex

A personal reading app for iPhone that picks 10 articles a day and learns only from how you read them: active reading time and scroll depth. No ratings and no source lists to maintain.

**Status:** the daily job and the app work end to end, and the app runs on an iPhone through Expo Go. Next
come two weeks of use and tuning, then the move to a Mac and Xcode.

**Start with [`docs/HANDOVER.md`](docs/HANDOVER.md)**, which also lists the other guides:

| Guide | What it covers |
|---|---|
| [`HANDOVER.md`](docs/HANDOVER.md) | moving the app to a Mac and Xcode, day-to-day changes, your first three changes |
| [`ARCHITECTURE.md`](docs/ARCHITECTURE.md) | the pieces, where each runs, a day's timeline, the tables, the secrets |
| [`CODE-MAP.md`](docs/CODE-MAP.md) | every folder and key file, and "to change X, edit Y" |
| [`HOW-IT-LEARNS.md`](docs/HOW-IT-LEARNS.md) | how reading becomes the next day's picks, the streak, every tuning knob |
| [`DESIGN.md`](docs/DESIGN.md) | colours, fonts, components, contrast rules |
| [`OPERATIONS.md`](docs/OPERATIONS.md) | running the daily job, secrets, renewing the Claude token |
| [`DECISIONS.md`](docs/DECISIONS.md) | why each choice was made |
| [`TROUBLESHOOTING.md`](docs/TROUBLESHOOTING.md) | symptom, cause, fix |

| Folder | What it holds |
|---|---|
| [`pipeline/`](pipeline/README.md) | the daily job: collects articles in the owner's domains, grades them with Claude, learns from reading and picks the day's 10 |
| [`app/`](app/README.md) | the iPhone app (Expo, React Native, TypeScript) |
| [`supabase/`](supabase/README.md) | the database schema, as migrations |
| [`docs/`](docs/HANDOVER.md) | the guides above |
| [`scripts/`](scripts/check-docs.mjs) | `check-docs.mjs`, the docs check CI runs |
| [`.github/workflows/`](.github/workflows) | `ci.yml` (tests and the docs check), `daily.yml` (the daily job at 05:00 IST), `keepalive.yml` |
