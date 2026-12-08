-- The reading streak: the number of feed days in a row on which every card was read for real (rank/streak.py).
--
-- The phone records reading, so the database checks what it is sent:
-- - check_read (a trigger on reads) refuses, from the app's roles, a reading of an article that was never on the
--   reader's cards, one that starts before the card existed or in the future, more active time than has passed since
--   it opened (by the server's clock), time or depth that goes down, and changes to a reading once it is closed. It
--   stamps first_seen_at and last_seen_at with the server's clock.
-- - reading_days is worked out by the daily job alone; the app may only read it.
-- The job adds its own check: overlapping readings share their time, since one person reads one article at a time.

alter table public.reads add column first_seen_at timestamptz, add column last_seen_at timestamptz;

create function public.check_read() returns trigger
language plpgsql set search_path = '' as $$
declare
  skew constant interval := interval '2 minutes'; -- the phone's clock may be a little off the server's
  shown_at timestamptz;
begin
  new.last_seen_at := now();
  new.first_seen_at := case when tg_op = 'INSERT' then now() else old.first_seen_at end;
  if current_user not in ('anon', 'authenticated') then
    return new; -- the daily job and the tests, connecting as the owner
  end if;
  if tg_op = 'INSERT' then
    select f.created_at into shown_at from public.feed_items f
    where f.reader_id = new.reader_id and f.article_id = new.article_id;
    if shown_at is null then
      raise exception 'only an article on the reader''s cards can be read' using errcode = '42501';
    end if;
    if new.opened_at < shown_at - skew then
      raise exception 'a reading cannot start before its card existed' using errcode = '23514';
    end if;
  else
    if new.reader_id <> old.reader_id or new.article_id <> old.article_id or new.opened_at <> old.opened_at then
      raise exception 'a reading''s reader, article and opening time cannot change' using errcode = '42501';
    end if;
    if new.active_ms < old.active_ms or new.max_depth < old.max_depth then
      raise exception 'reading time and depth only grow' using errcode = '23514';
    end if;
    if old.closed_at is not null and (new.closed_at is distinct from old.closed_at or new.active_ms <> old.active_ms
                                      or new.max_depth <> old.max_depth) then
      raise exception 'a closed reading cannot change' using errcode = '23514';
    end if;
  end if;
  if new.opened_at > now() + skew then
    raise exception 'a reading cannot start in the future' using errcode = '23514';
  end if;
  if new.closed_at is not null and (new.closed_at < new.opened_at or new.closed_at > now() + skew) then
    raise exception 'a reading must close after it opens and not in the future' using errcode = '23514';
  end if;
  if new.active_ms > extract(epoch from (least(coalesce(new.closed_at, now()), now()) - new.opened_at + skew)) * 1000 then
    raise exception 'more reading time than has passed since the article opened' using errcode = '23514';
  end if;
  return new;
end
$$;
revoke all on function public.check_read() from public, anon, authenticated;
create trigger check_read before insert or update on public.reads for each row execute function public.check_read();

-- One row per finished feed day (its reading window closes at 05:00 the next morning, local time): how many cards it
-- had, how many were read enough (completion of at least 0.4, the "read" band), and whether the day counts.
create table public.reading_days (
  reader_id uuid not null references public.readers (id) on delete cascade,
  feed_date date not null,
  shown smallint not null check (shown between 0 and 10),
  read_enough smallint not null check (read_enough between 0 and 10),
  counted boolean not null,
  computed_at timestamptz not null default now(),
  primary key (reader_id, feed_date)
);
alter table public.reading_days enable row level security;
revoke all on public.reading_days from anon, authenticated;
grant select on public.reading_days to authenticated;
create policy "read own rows" on public.reading_days for select to authenticated using (reader_id = (select auth.uid()));
