-- What the iPhone app reads and writes beyond the reader's own tables (20261208160000_reader.sql):
--
-- - saves: the articles the reader saved, from a card or from the reader's toolbar, listed under Saved. A save counts
--   for learning (rank/engagement.py): +0.3 on top of the reading, or +0.3 alone for a card saved without opening it.
--   Saved groups itself by each article's topic; the reader may also file a save in a collection of their own
--   ("Work", "To try"): at most one per save, a name of 1 to 40 characters. Collections only sort; they teach nothing.
-- - articles: a signed-in reader may read the articles on their own cards (feed_items), which covers their saves too,
--   and only the columns a card and the reader need. Never the vectors, the grading notes or other readers' articles.
-- - sources: the name of each source, for the card's meta line.
-- - runs: when each run finished and whether it went well, for the "Updated 05:31" line. Not the summary.
-- - delete_my_data(): Settings → "Delete my data".
--
-- The pool's tables kept the truncate, trigger and references privileges this project gives the app's roles on every
-- new table (row-level security does not cover them; the REST API cannot use them, but nothing needs them): revoked here.

revoke all on public.articles, public.seen_urls, public.page_state, public.http_validators, public.legacy_ratings,
  public.sources, public.runs from anon, authenticated;

grant select (id, url, host, source_id, title, published_at, domain, topics, category, quality, summary, why, word_count)
  on public.articles to authenticated;
create policy "read articles on own cards" on public.articles for select to authenticated using (
  exists (select 1 from public.feed_items f where f.reader_id = (select auth.uid()) and f.article_id = articles.id));

grant select (id, name) on public.sources to authenticated;
create policy "read source names" on public.sources for select to authenticated using (true);

grant select (finished_at, ok) on public.runs to authenticated;
create policy "read when runs finished" on public.runs for select to authenticated using (true);

-- Unsaving deletes the row. Only an article that was on one of the reader's cards can be saved. collection: null, or the
-- name of the reader's own collection; renaming one updates its rows, and a collection with no saves left is gone.
create table public.saves (
  reader_id uuid not null default auth.uid() references public.readers (id) on delete cascade,
  article_id bigint not null references public.articles (id) on delete cascade,
  saved_at timestamptz not null default now(),
  collection text check (collection = btrim(collection) and char_length(collection) between 1 and 40),
  primary key (reader_id, article_id)
);
create index saves_reader_saved_idx on public.saves (reader_id, saved_at desc);
alter table public.saves enable row level security;
revoke all on public.saves from anon, authenticated;
grant select, insert (article_id, collection), delete on public.saves to authenticated;
grant update (collection) on public.saves to authenticated;
create policy "read own rows" on public.saves for select to authenticated using (reader_id = (select auth.uid()));
create policy "add own rows" on public.saves for insert to authenticated with check (
  reader_id = (select auth.uid())
  and exists (select 1 from public.feed_items f where f.reader_id = (select auth.uid()) and f.article_id = saves.article_id));
create policy "change own rows" on public.saves for update to authenticated
  using (reader_id = (select auth.uid())) with check (reader_id = (select auth.uid()));
create policy "remove own rows" on public.saves for delete to authenticated using (reader_id = (select auth.uid()));

-- "Delete my data": everything Memex holds about the signed-in reader (cards, reading, saves, what it learned,
-- snapshots) goes, and a fresh reader row with the defaults takes its place, so the account keeps working. Articles
-- shown before may be shown again, since the record of them is gone. The sign-in itself (auth.users) stays; deleting
-- that is done in the Supabase dashboard.
create function public.delete_my_data() returns void
language plpgsql security definer set search_path = '' as $$
declare
  me uuid := auth.uid();
begin
  if me is null then
    raise exception 'delete_my_data needs a signed-in reader';
  end if;
  delete from public.readers where id = me; -- every reader table cascades from it
  insert into public.readers (id) values (me);
end
$$;
revoke all on function public.delete_my_data() from public, anon;
grant execute on function public.delete_my_data() to authenticated;
