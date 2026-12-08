-- The sources the pipeline reads. The registry in pipeline/src/memex/sources/registry.py seeds it (`memex sources sync`);
-- sources found later by discovery (pipeline/src/memex/sources/discover.py) are added here and nowhere else.
--   origin: seed (from the registry) or discovered (a feed found on the site of an article that was graded)
--   state:  active, probation (discovered, being tried), dormant (silent or rarely admitted: not read) or blocked
-- The seed rows are never changed by the review: it only moves discovered sources between states.
create table public.sources (
  id text primary key,
  name text not null,
  url text not null,
  host text not null,
  kind text not null,
  feed text not null,
  origin text not null check (origin in ('seed', 'discovered')),
  state text not null check (state in ('active', 'probation', 'dormant', 'blocked')),
  found_on text,        -- discovered: the url of the article whose site led here
  note text not null default '',
  added_at timestamptz not null default now(),
  reviewed_at timestamptz
);
create index sources_origin_state_idx on public.sources (origin, state);

alter table public.sources enable row level security;
