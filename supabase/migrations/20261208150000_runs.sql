-- One row per daily run (pipeline/src/memex/ingest.py): when it ran, whether it finished, and what it used. The app
-- shows "Updated 05:31" from the newest finished row; a missing day is a run that failed or never started.
--   summary: counts only (grading calls, fetches, articles admitted, sources found, errors by source id). It never holds
--            article text, account details or secrets.
create table public.runs (
  id bigint generated always as identity primary key,
  started_at timestamptz not null,
  finished_at timestamptz not null default now(),
  ok boolean not null,
  summary jsonb not null default '{}'
);
create index runs_started_at_idx on public.runs (started_at desc);

alter table public.runs enable row level security;
