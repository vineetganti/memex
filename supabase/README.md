# Database

Memex keeps its data in Postgres on Supabase (Mumbai region). This folder holds the schema as migrations: SQL files
applied in name order, each once.

| Migration | What it adds |
|---|---|
| [`20261208120000_pool.sql`](migrations/20261208120000_pool.sql) | the shared pool: articles (graded, rejected or pending), the urls already handled, page and feed caches, and the ratings from the old pipeline |
| [`20261208130000_vectors.sql`](migrations/20261208130000_vectors.sql) | pgvector (in the `extensions` schema) and two vectors per article: its title, and its title with the summary |
| [`20261208140000_sources.sql`](migrations/20261208140000_sources.sql) | the `sources` table: the registry's sources and the feeds discovery finds, each with a state (active, probation, dormant, blocked) |
| [`20261208150000_runs.sql`](migrations/20261208150000_runs.sql) | one row per daily run: when, whether it finished, and what it used (counts only); the app's "Updated" line reads it |

## Applying them

From `pipeline/`, with `DATABASE_URL` set in `pipeline/.env`:

```text
memex migrate
```

It records each applied file in `supabase_migrations.schema_migrations`, the table the Supabase CLI uses, so the CLI
agrees with it if you ever use it (`supabase migration list --db-url ...`). The Postgres tests apply the same files to a
throwaway local database (`pipeline/README.md`).

## Rules

- Never edit a migration that has been applied: add a new file, named with the current UTC time, such as
  `20261215093000_reader.sql`.
- Every table gets row-level security in the migration that creates it.
- This project gives the app's roles (`anon`, `authenticated`) no privileges on new tables: today they get "permission
  denied" on every table. When the app needs to read or write a table, its migration must both grant the privilege
  (for example `grant select on public.articles to authenticated;`) and add a row-level security policy for it.
- The pipeline connects as the database owner through the Session pooler (port 5432, IPv4), which is what GitHub
  Actions can reach; the direct connection is IPv6 only.
