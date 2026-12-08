-- The saved points: the daily job keeps up to 3 points built from the articles the reader keeps in Saved
-- (pipeline/src/memex/rank/taste.py, saved_points), which give fresh candidates close to them a head start
-- (rank/feed.py). They are stored with the rest of the profile, so taste_points takes a fourth kind.
alter table public.taste_points drop constraint taste_points_kind_check;
alter table public.taste_points add constraint taste_points_kind_check
  check (kind in ('interest', 'focus', 'avoid', 'saved'));
