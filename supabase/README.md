# Database

Memex keeps its data in Postgres on Supabase (Mumbai region). This folder holds the schema as migrations: SQL files
applied in name order, each once.

| Migration | What it adds |
|---|---|
| [`20261208120000_pool.sql`](migrations/20261208120000_pool.sql) | the shared pool: articles (graded, rejected or pending), the urls already handled, page and feed caches, and the ratings from the old pipeline |
| [`20261208130000_vectors.sql`](migrations/20261208130000_vectors.sql) | pgvector (in the `extensions` schema) and two vectors per article: its title, and its title with the summary |
| [`20261208140000_sources.sql`](migrations/20261208140000_sources.sql) | the `sources` table: the registry's sources and the feeds discovery finds, each with a state (active, probation, dormant, blocked) |
| [`20261208150000_runs.sql`](migrations/20261208150000_runs.sql) | one row per daily run: when, whether it finished, and what it used (counts only); the app's "Updated" line reads it |
| [`20261208160000_reader.sql`](migrations/20261208160000_reader.sql) | the reader's side: a `readers` row per Auth user (made by a trigger), the day's cards (`feed_items`, `feed_notes`), what the app records (`reads`, `impressions`, `clears`), what the job learns (`engagement`, `taste_points`, `taste_arms`, `taste_snapshots`), the functions `reset_taste` and `restore_taste`, and each article's `word_count`. Each table's policies let a signed-in user reach only their own rows |
| [`20261208170000_app.sql`](migrations/20261208170000_app.sql) | what the app reads beyond its own rows: the articles on the reader's cards (some columns only), source names and when runs finished; `saves`, with an optional collection per save; `delete_my_data()`; and the pool tables' leftover privileges revoked |
| [`20261208180000_streak.sql`](migrations/20261208180000_streak.sql) | the reading streak: `check_read`, a trigger that refuses impossible readings from the app, with server-time stamps on `reads`; and `reading_days`, written by the job, read by the app |
| [`20261208190000_streak_attention.sql`](migrations/20261208190000_streak_attention.sql) | the streak weighs attention: `reading_days` keeps the cards with a fair look, the day's weighted attention and the reader's pace |
| [`20261208200000_saved_memory.sql`](migrations/20261208200000_saved_memory.sql) | `taste_points` takes the kind `saved`: up to 3 points from the articles still in Saved, which give fresh cards like them a head start |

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
  New tables do get `truncate`, `trigger` and `references` for those roles, which row-level security does not cover,
  so a migration that opens a table to the app revokes everything first (as `20261208160000_reader.sql` does).
- New functions are not executable by the app's roles: grant `execute` to `authenticated` for the ones it calls, and
  write them `security definer set search_path = ''`, limited to the rows of the user `auth.uid()` returns.
- The Postgres tests run on plain Postgres, so `tests/conftest.py` stands in for what Supabase provides: the `anon`
  and `authenticated` roles, `auth.users`, and `auth.uid()` defined as Supabase defines it.
- The pipeline connects as the database owner through the Session pooler (port 5432, IPv4), which is what GitHub
  Actions can reach; the direct connection is IPv6 only.
