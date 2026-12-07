-- The shared pool: every article the pipeline has graded or still has to grade, and what it remembers between runs.
-- Written by the daily job, which connects as the database owner.
--
-- Row-level security is on for every table and no policy exists yet, so the app's keys (anon, authenticated) can
-- neither read nor write these tables; the owner is not restricted by it. Policies for what the app may read come with
-- the app (phase 4).

-- One row per article url. url_key is the first 16 hex characters of sha1(canonical url), as daily.url_key makes it.
-- The article text is never stored: only the title, the url and what the grading call returned.
create table public.articles (
  id bigint generated always as identity primary key,
  url_key text not null unique,
  doc_id text,
  source_id text not null,
  url text not null,
  host text not null,
  title text not null,
  published_at timestamptz,
  graded_at timestamptz,
  domain text,
  topics text[] not null default '{}',
  category text,
  type text,
  quality smallint check (quality between 1 and 5),
  confidence text check (confidence in ('low', 'medium', 'high')),
  is_promotional boolean,
  breakthrough boolean,
  open_source boolean,
  highlight_note text,
  summary text,
  why text,
  unverified_numbers text[] not null default '{}',
  -- pending: still to be graded (the old pipeline's articles); admitted: in the pool; rejected: kept out, reason says why
  state text not null check (state in ('pending', 'admitted', 'rejected')),
  reason text,
  -- how it was found: seed (a seed feed's new post), archive (an old post of a quiet blog), legacy (the old pipeline)
  via text not null,
  created_at timestamptz not null default now(),
  constraint admitted_articles_are_graded
    check (state <> 'admitted' or (graded_at is not null and domain is not null and quality is not null))
);
create index articles_state_published_idx on public.articles (state, published_at);

-- Every url the pipeline has handled, so nothing is fetched or graded twice.
-- outcome: graded, rejected:<reason>, skipped:<reason>, or triaged (handled by the old pipeline).
create table public.seen_urls (
  url_key text primary key,
  source_id text,
  url text,
  title text,
  first_seen timestamptz not null default now(),
  outcome text
);

-- What was last seen of a watched page (sitemaps and listing pages): its lastmod and a hash of its text.
create table public.page_state (
  url_key text primary key,
  lastmod text,
  text_hash text,
  checked_at timestamptz not null default now()
);

-- The ETag and Last-Modified of each feed, for conditional requests.
create table public.http_validators (
  url text primary key,
  etag text,
  last_modified text
);

-- The owner's ratings in the old pipeline (1 skip, 3 good, 5 top learning). They seed the first taste profile and then
-- fade (phase 3).
create table public.legacy_ratings (
  url_key text primary key references public.articles (url_key) on delete cascade,
  rating smallint not null check (rating in (1, 3, 5)),
  rated_at timestamptz
);

alter table public.articles enable row level security;
alter table public.seen_urls enable row level security;
alter table public.page_state enable row level security;
alter table public.http_validators enable row level security;
alter table public.legacy_ratings enable row level security;
