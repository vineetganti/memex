-- The streak weighs attention instead of asking every card to be read alike (pipeline/src/memex/rank/streak.py): a day
-- counts when every card had a fair look and the day's weighted attention reaches the bar, with reading time measured
-- at the reader's own pace. reading_days keeps what the decision was made from. It had no rows yet.
alter table public.reading_days
  drop column read_enough,
  add column looked smallint not null default 0 check (looked between 0 and 10),
  add column attention real not null default 0 check (attention between 0 and 1),
  add column pace_wpm smallint check (pace_wpm between 50 and 1000);
