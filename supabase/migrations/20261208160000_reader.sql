-- The reader's side: the day's 10 cards, what the reader did with them, and the taste profile learned from that.
-- The daily job (pipeline/src/memex/rank/) writes feed_items, feed_notes, engagement and taste_*; the app writes reads,
-- impressions and clears, and calls reset_taste and restore_taste. docs/HOW-IT-LEARNS.md explains each piece.
--
-- A reader is a Supabase Auth user: a row in readers is made when the user is created (the trigger below). Every table
-- here carries reader_id, and its row-level security policies let a signed-in user reach only their own rows. The job
-- connects as the database owner, which row-level security does not restrict.
--
-- This project gives the app's roles no table privileges by default, except some that row-level security does not
-- cover (truncate, trigger, references): each table below revokes everything first, then grants what the app needs.

-- Words in the article's text when it was graded, for the expected reading time (words / 230 a minute). Null for the
-- articles graded before this column, and for the old pipeline's: the reader then assumes a 4-minute read.
alter table public.articles add column word_count integer check (word_count >= 0);

create table public.readers (
  id uuid primary key references auth.users (id) on delete cascade,
  tz text not null default 'Asia/Kolkata',
  notify_at time not null default '07:30',
  theme text not null default 'system',
  -- Learning ignores every event before this time. Null: never reset. Set by reset_taste, moved back by restore_taste.
  taste_reset_at timestamptz,
  -- Whether the profile starts from the old pipeline's ratings (legacy_ratings), which fade with a 7-day half-life
  -- counted from taste_reset_at (or created_at). False after "Start from scratch".
  use_seed boolean not null default true,
  created_at timestamptz not null default now()
);

-- The day's cards: at most 10, never the same article twice for a reader (the primary key), whatever the day.
--   slot: fresh (published in the last 7 days), backdated (older than 14 days) or explore (a least-seen topic)
--   why:  {"text": "Close to ... you finished", "parts": [...]}, shown under "Why this?"
create table public.feed_items (
  reader_id uuid not null references public.readers (id) on delete cascade,
  feed_date date not null,
  position smallint not null check (position between 1 and 10),
  article_id bigint not null references public.articles (id) on delete cascade,
  slot text not null check (slot in ('fresh', 'backdated', 'explore')),
  score real,
  why jsonb not null default '{}',
  created_at timestamptz not null default now(),
  primary key (reader_id, article_id),
  unique (reader_id, feed_date, position)
);

-- One line per day for the header: "Today leans toward databases, space", and counts from yesterday's reading.
create table public.feed_notes (
  reader_id uuid not null references public.readers (id) on delete cascade,
  feed_date date not null,
  leans_toward text[] not null default '{}',
  yesterday jsonb not null default '{}',
  primary key (reader_id, feed_date)
);

-- "Clear today's cards": the cards not opened by cleared_at are hidden. Undo within 5 s sets undone.
create table public.clears (
  id uuid primary key default gen_random_uuid(),
  reader_id uuid not null default auth.uid() references public.readers (id) on delete cascade,
  feed_date date not null,
  cleared_at timestamptz not null default now(),
  undone boolean not null default false
);

-- A card on screen: at least half of it visible for at least 1 s. The id is made on the phone, so a retry is harmless.
create table public.impressions (
  id uuid primary key,
  reader_id uuid not null default auth.uid() references public.readers (id) on delete cascade,
  article_id bigint not null references public.articles (id) on delete cascade,
  feed_date date not null,
  position smallint,
  visible_ms integer not null default 0 check (visible_ms >= 0),
  seen_at timestamptz not null default now()
);

-- One opening of an article in the reader, updated as it goes: active time (paused after 45 s without a touch or a
-- scroll, and in the background) and the furthest point reached on the first page (0 to 1). The id is made on the phone.
create table public.reads (
  id uuid primary key,
  reader_id uuid not null default auth.uid() references public.readers (id) on delete cascade,
  article_id bigint not null references public.articles (id) on delete cascade,
  opened_at timestamptz not null,
  closed_at timestamptz,
  active_ms integer not null default 0 check (active_ms >= 0),
  max_depth real not null default 0 check (max_depth between 0 and 1),
  saved boolean not null default false,
  shared boolean not null default false
);
create index reads_reader_opened_idx on public.reads (reader_id, opened_at);

-- What each shown article's reading was worth, from -0.5 (closed within 10 s) to 1.0 (rank/engagement.py). Worked out
-- again every morning from reads and clears since taste_reset_at, so it is a cache: reset_taste empties it.
create table public.engagement (
  reader_id uuid not null references public.readers (id) on delete cascade,
  article_id bigint not null references public.articles (id) on delete cascade,
  e real not null check (e between -1 and 1),
  parts jsonb not null default '{}',
  computed_at timestamptz not null default now(),
  primary key (reader_id, article_id)
);

-- The taste profile (rank/taste.py), also worked out again every morning.
--   taste_points: up to 5 interest points, a focus point (the last 3 days) and an avoid point: unit vectors in the
--                 articles' embedding space, each with a weight
--   taste_arms:   Beta(alpha, beta) counters per topic, domain, source, category, length band and age
create table public.taste_points (
  reader_id uuid not null references public.readers (id) on delete cascade,
  kind text not null check (kind in ('interest', 'focus', 'avoid')),
  k smallint not null,
  vec extensions.vector(384) not null,
  weight real not null,
  primary key (reader_id, kind, k)
);

create table public.taste_arms (
  reader_id uuid not null references public.readers (id) on delete cascade,
  kind text not null check (kind in ('topic', 'domain', 'source', 'category', 'length', 'age')),
  key text not null,
  alpha real not null check (alpha > 0),
  beta real not null check (beta > 0),
  primary key (reader_id, kind, key)
);

-- The profile as it was before each reset, for "Restore previous profile" (7 days). The job deletes older ones.
create table public.taste_snapshots (
  id bigint generated always as identity primary key,
  reader_id uuid not null references public.readers (id) on delete cascade,
  taken_at timestamptz not null default now(),
  data jsonb not null
);

-- Row-level security, privileges and policies. `(select auth.uid())` is evaluated once per statement, not per row.
alter table public.readers enable row level security;
alter table public.feed_items enable row level security;
alter table public.feed_notes enable row level security;
alter table public.clears enable row level security;
alter table public.impressions enable row level security;
alter table public.reads enable row level security;
alter table public.engagement enable row level security;
alter table public.taste_points enable row level security;
alter table public.taste_arms enable row level security;
alter table public.taste_snapshots enable row level security;

revoke all on public.readers, public.feed_items, public.feed_notes, public.clears, public.impressions, public.reads,
  public.engagement, public.taste_points, public.taste_arms, public.taste_snapshots from anon, authenticated;

grant select on public.readers, public.feed_items, public.feed_notes, public.clears, public.impressions, public.reads,
  public.engagement, public.taste_points, public.taste_arms, public.taste_snapshots to authenticated;
grant update (tz, notify_at, theme) on public.readers to authenticated;
grant insert, update on public.clears, public.impressions, public.reads to authenticated;

create policy "read own row" on public.readers for select to authenticated using (id = (select auth.uid()));
create policy "change own row" on public.readers for update to authenticated
  using (id = (select auth.uid())) with check (id = (select auth.uid()));

create policy "read own rows" on public.feed_items for select to authenticated using (reader_id = (select auth.uid()));
create policy "read own rows" on public.feed_notes for select to authenticated using (reader_id = (select auth.uid()));
create policy "read own rows" on public.engagement for select to authenticated using (reader_id = (select auth.uid()));
create policy "read own rows" on public.taste_points for select to authenticated using (reader_id = (select auth.uid()));
create policy "read own rows" on public.taste_arms for select to authenticated using (reader_id = (select auth.uid()));
create policy "read own rows" on public.taste_snapshots for select to authenticated using (reader_id = (select auth.uid()));

create policy "read own rows" on public.clears for select to authenticated using (reader_id = (select auth.uid()));
create policy "add own rows" on public.clears for insert to authenticated with check (reader_id = (select auth.uid()));
create policy "change own rows" on public.clears for update to authenticated
  using (reader_id = (select auth.uid())) with check (reader_id = (select auth.uid()));
create policy "read own rows" on public.impressions for select to authenticated using (reader_id = (select auth.uid()));
create policy "add own rows" on public.impressions for insert to authenticated with check (reader_id = (select auth.uid()));
create policy "change own rows" on public.impressions for update to authenticated
  using (reader_id = (select auth.uid())) with check (reader_id = (select auth.uid()));
create policy "read own rows" on public.reads for select to authenticated using (reader_id = (select auth.uid()));
create policy "add own rows" on public.reads for insert to authenticated with check (reader_id = (select auth.uid()));
create policy "change own rows" on public.reads for update to authenticated
  using (reader_id = (select auth.uid())) with check (reader_id = (select auth.uid()));

-- A new Auth user becomes a reader. Security definer: the trigger runs in Auth's session, which cannot write here.
create function public.add_reader() returns trigger
language plpgsql security definer set search_path = '' as $$
begin
  insert into public.readers (id) values (new.id) on conflict (id) do nothing;
  return new;
end
$$;
revoke all on function public.add_reader() from public, anon, authenticated;
create trigger add_reader after insert on auth.users for each row execute function public.add_reader();
insert into public.readers (id) select id from auth.users on conflict (id) do nothing;

-- "Reset what Memex learned". mode 'scratch' starts from nothing, 'seed' from the old pipeline's ratings. Saves the
-- profile to taste_snapshots first and returns that snapshot's id; empties the learned tables; and moves
-- taste_reset_at to now, so the next morning's learning ignores everything read before. Today's cards stay.
create function public.reset_taste(mode text) returns bigint
language plpgsql security definer set search_path = '' as $$
declare
  me uuid := auth.uid();
  snap bigint;
begin
  if me is null then
    raise exception 'reset_taste needs a signed-in reader';
  end if;
  if mode is null or mode not in ('scratch', 'seed') then
    raise exception 'mode must be scratch or seed';
  end if;
  insert into public.taste_snapshots (reader_id, data)
  select me, jsonb_build_object(
    'taste_reset_at', r.taste_reset_at,
    'use_seed', r.use_seed,
    'points', coalesce((select jsonb_agg(jsonb_build_object('kind', p.kind, 'k', p.k, 'vec', p.vec::real[], 'weight', p.weight))
                        from public.taste_points p where p.reader_id = me), '[]'::jsonb),
    'arms', coalesce((select jsonb_agg(jsonb_build_object('kind', a.kind, 'key', a.key, 'alpha', a.alpha, 'beta', a.beta))
                      from public.taste_arms a where a.reader_id = me), '[]'::jsonb))
  from public.readers r where r.id = me
  returning id into snap;
  if snap is null then
    raise exception 'no reader for this user';
  end if;
  delete from public.taste_points where reader_id = me;
  delete from public.taste_arms where reader_id = me;
  delete from public.engagement where reader_id = me;
  update public.readers set taste_reset_at = now(), use_seed = (mode = 'seed') where id = me;
  return snap;
end
$$;

-- "Restore previous profile": puts back a snapshot taken by reset_taste in the last 7 days. Learning then counts the
-- events from the restored taste_reset_at again, so nothing read in between is lost.
create function public.restore_taste(snapshot_id bigint) returns void
language plpgsql security definer set search_path = '' as $$
declare
  me uuid := auth.uid();
  snap jsonb;
begin
  select s.data into snap from public.taste_snapshots s
  where s.id = snapshot_id and s.reader_id = me and s.taken_at > now() - interval '7 days';
  if snap is null then
    raise exception 'no snapshot % from the last 7 days for this reader', snapshot_id;
  end if;
  delete from public.taste_points where reader_id = me;
  delete from public.taste_arms where reader_id = me;
  delete from public.engagement where reader_id = me;
  insert into public.taste_points (reader_id, kind, k, vec, weight)
  select me, p->>'kind', (p->>'k')::smallint, (p->>'vec')::extensions.vector, (p->>'weight')::real
  from jsonb_array_elements(snap->'points') p;
  insert into public.taste_arms (reader_id, kind, key, alpha, beta)
  select me, a->>'kind', a->>'key', (a->>'alpha')::real, (a->>'beta')::real
  from jsonb_array_elements(snap->'arms') a;
  update public.readers
  set taste_reset_at = (snap->>'taste_reset_at')::timestamptz, use_seed = (snap->>'use_seed')::boolean
  where id = me;
end
$$;

revoke all on function public.reset_taste(text), public.restore_taste(bigint) from public, anon;
grant execute on function public.reset_taste(text), public.restore_taste(bigint) to authenticated;
