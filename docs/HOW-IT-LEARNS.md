# How Memex learns

Memex shows at most 10 articles a day and learns only from what you do with them: how long you actively read and how
far down you get. There are no ratings and no lists of sources to keep. This page follows one day's loop, then lists
every number you might want to change, with its file and a safe range.

## The loop

Every morning at 05:00 IST the daily job ([`OPERATIONS.md`](OPERATIONS.md)) first collects and grades new articles
into the pool. Then, for each reader ([`pipeline/src/memex/rank/job.py`](../pipeline/src/memex/rank/job.py)):

1. **Score yesterday's reading.** Every card ever shown gets a score from the app's records (`reads`, `clears`).
2. **Rebuild the taste profile** from those scores, plus your old ratings while they still count.
3. **Pick today's cards** from the pool, unless today already has cards. Store them with the reason for each.

Steps 1 and 2 start from scratch every morning from everything recorded since the last reset. Nothing is updated
little by little, so a signal is never counted twice, and Reset or Restore only has to move one timestamp.

## 1. From reading to a score

The app records each opening of an article. Active time pauses after 45 s without a touch or a scroll, and while the
app is in the background. It also records the furthest point you reached on the first page. From those
([`rank/engagement.py`](../pipeline/src/memex/rank/engagement.py)):

- **Expected time** `T` = words ÷ 230 a minute, kept between 30 s and 20 min. An article with no word count is taken
  as a 4-minute read.
- **Time share** `t` = active time ÷ `T`, at most 1. **Depth** `d` = furthest point ÷ 0.8 (80% down counts as the end),
  at most 1.
- **Completion** `c = min(t, d)`. A phone left open does not count as reading, and neither does a flick to the bottom.

| What happened to a card | Score |
|---|---|
| Opened, but less than 10 s of reading in all | −0.5 |
| `c` below 0.15 (glanced) | −0.2 |
| `c` 0.15–0.4 (skimmed) | +0.2 |
| `c` 0.4–0.75 (read) | +0.6 |
| `c` 0.75 or more (read to the end) | +1.0 |
| Opened again on a later day, saved, shared | +0.3 each, the score at most 1.0 |
| Not opened, but saved from the card | +0.3 (never counted as passed over or cleared) |
| Not opened, but shown above a card you opened | −0.1 |
| Not opened, then cleared | −0.1 |
| Not opened, below the last card you opened | no signal (you may never have seen it) |
| A day you did not open the app | no signal |

Several openings of one article add up: their active time is summed and the deepest point counts. The scores are
stored in `engagement`, with how each was reached (`parts`: `c`, `t`, `d`, the band and any bonuses).

## 2. The taste profile

[`rank/taste.py`](../pipeline/src/memex/rank/taste.py) turns the scores, and what you keep in Saved, into five kinds of pieces, stored in
`taste_points` and `taste_arms`:

| Piece | What it captures | Fades with |
|---|---|---|
| Up to 5 **interest points**: weighted k-means of the vectors of articles you read well | what you like over weeks | 30-day half-life |
| A **focus point**: the good reads of the last 3 days | what you are into right now | gone after 3 days |
| An **avoid point**: bounces, glances, cards passed over or cleared | what you skip | 30-day half-life |
| **Counters**, Beta(α, β), per topic, domain, source, category, length band (under 5, 5–15, over 15 minutes) and age (fresh or back-dated) | the kind of article you finish | 30-day half-life |
| Up to 3 **saved points**: weighted k-means of the articles still in Saved | what you chose to keep | 180-day half-life, for as long as the article stays saved |

A signal weighs its score times 0.5 ^ (age in days ÷ half-life). A good read adds its weight to α of each of its
counters and to the interest points; a poor one adds to β and to the avoid point. Counters start at Beta(1, 1), so a
topic you have never met is an open question, not a dislike. The number of interest points grows with your good reads
(√(n ÷ 2), from 1 up to 5).

The vectors come from the local embedding model of each article's title and two-line summary
([`embeddings.py`](../pipeline/src/memex/embeddings.py)), so "close" means "about the same thing".

**The saved points are the long memory.** Reading fades in a month; what you save is a deliberate choice, so it lasts.
They are built each morning from every article still in Saved, whatever a reset says (a reset forgets reading, not
what you kept), and a save from half a year ago guides half as much as today's. Unsaving an article takes it out the
next morning. They guide fresh cards only (section 3). A save also adds +0.3 to that card's score (section 1), which
feeds the interest points like any good read, and fades and resets with them.

**Day one.** Your 94 ratings from the old pipeline seed the profile: top +1, good +0.5, skip −0.5. They fade with a
7-day half-life counted from when the profile started, so within about two weeks the profile comes from your reading
alone. Seeded from four fifths of those ratings, the profile ranks the remaining fifth at AUC 0.795
([`evals/README.md`](../pipeline/evals/README.md#taste-check-does-the-profile-rank-liked-articles-above-skipped-ones)).

## 3. Picking the day's cards

[`rank/feed.py`](../pipeline/src/memex/rank/feed.py) picks from the admitted articles you have never been shown:

| Slot | Cards | Which articles |
|---|---|---|
| Fresh | 6 | published (or graded, without a date) in the last 7 days, quality 3 or more; 4 or more once at least 30 fresh articles reach 4 |
| Back-dated | 3 | older than 14 days, quality 4 or more, and fitting about as well as today's fresh picks. A slot nothing older fills goes to another fresh pick |
| Explore | 1 | quality 4 or more, from the topic you have seen least; placed at a random position from the 4th down |

The score of a fresh or back-dated pick:

```
  0.30 interest + 0.20 focus − 0.20 avoid     closeness to the profile's points, as a percentile among today's candidates
+ 0.10 topic + 0.05 category + 0.05 length + 0.05 source     a random draw from each counter
+ 0.05 quality  (+ 0.05 freshness + 0.15 saved, fresh slots only)
```

**Saved** is the closeness to the saved points, as a percentile: a fresh article like something you kept gets a head
start. It is not added to back-dated picks (they compete on fit to your reading). Measured on a synthetic pool of 24
topics (more topics than slots, as in the real pool), 2026-12-08: with saves as the only signal, the saved topic gets
a fresh card on 77% of days (22% without the saved part); next to active reading on another topic, on 25% of days
(5% without), while the cards for the topic being read barely change (1.58 → 1.57 a day). 0.10 gave 60% and 13%;
0.20 gave 87% and 30% but began to take cards from what you read.

A **draw** is a random sample from a counter, so a little-known topic sometimes wins and gets tested. The draws are
seeded by the reader and the date, so a run repeated on the same day picks the same cards.

Then:

- **Variety.** Each pick is marked down by 0.15 × its closeness to the cards already chosen. At most 2 cards come from
  one source, and at most 3 carry one topic.
- **No repeats.** An article is never shown to you twice, whatever the day (the database refuses it).
- **No padding.** When the pool is thin, there are fewer than 10 cards.
- **Order.** Personal picks by score, the explore card placed among them.

The explore card is the control: personal picks should be read more deeply than it is. If they are not, the profile
is not helping.

**"Why this?"** Each card keeps its reason (`feed_items.why`). The reason is one of these, in order:

1. A liked read it is close to (similarity 0.70 or more): "Close to "…", which you finished". For a fresh card, a saved
   article counts too: "Close to "…", which you saved".
2. A counter that trusts its kind: "You finish long reads", "You tend to finish what you open on databases", "You
   often finish pieces from …".
3. Its quality.

The explore card says "Something different: …". The reason also keeps the score's parts, to see later what drove a pick.

**The header.** `feed_notes` holds the topics today's cards share with your good reads of the last 3 days ("Today
leans toward databases, space"), and yesterday's counts: shown, opened, finished, cleared.

Saves live in their own table, `saves`, so a save from the card counts without an opening. Unsaving removes the row,
and the bonus and the saved point with it the next morning. The collections you file saves in only sort the Saved
list; the saved points group saves by what they are about, not by collection.

## The reading streak

Interest varies from card to card, so the streak does not ask for every card to be read alike. A feed day counts when
([`rank/streak.py`](../pipeline/src/memex/rank/streak.py)):

1. **Every card had a fair look:** at least 15 s of reading and completion `c` of at least 0.1, about a tenth of the
   article in time and in scroll. A card that was never opened, or was cleared, has no look, so that day cannot count.
2. **The day had enough attention.** Each card's attention is `q = min(1, c / 0.5)`: reading half of it is full
   attention, a quick look is a little. The day's attention is the mean of `q`, weighted by the square root of each
   card's expected minutes, and it must reach **0.6**. A long piece weighs more than a short one, but one long read
   cannot carry a day of short ones.

In practice: about half the cards read properly and a fair look at the rest passes; a quick look at all ten does not,
and neither does reading nine and skipping one. On a day the pool was thin, the day's cards are however many it had.

**Your own pace.** Time share is measured against your reading speed, not the usual 230 words a minute: the median
words a minute of the articles you finished, pulled towards 230 as if 5 finished reads at 230 were added, and kept
between 150 and 350. A fast reader is not marked down because the usual pace says they cannot have read that far yet.
A slow reader gains nothing they have not read, because `c` needs depth as well as time. A "finished" reading faster
than 500 words a minute is a flick and says nothing about pace.

**Fixed bars.** Only the pace is personal. The bars (the look, 0.5, 0.6) never move with your history: a bar that
follows you drifts down when you coast, which is a way to game it.

- **The window.** Reading for a day counts until 05:00 the next morning, local time. The morning job then stores the
  day in `reading_days`: cards shown, cards with a fair look, the day's attention, the pace used, and whether it
  counted. It works out the last 7 final days again each morning, so reading the phone sent late, after being offline,
  still counts.
- **The streak** is the number of counted days in a row up to the latest final day. Days without cards (a failed run)
  are skipped: they neither count nor break it. Reset and Restore do not touch it: it is about reading, not taste.
- **What keeps it honest:**
  - `c = min(t, d)` needs time and scrolling together. A phone left open stops at 45 s idle, and a flick to the bottom
    has no time behind it.
  - The database checks every reading the app sends (`check_read`, in
    [`20261208180000_streak.sql`](../supabase/migrations/20261208180000_streak.sql)). It refuses a reading of an article
    that was never on your cards, one that starts before its card existed or in the future, more active time than has
    passed since it opened by the server's clock, time or depth that goes down, and any change once it is closed.
  - The job credits a reading no more active time than the wall-clock time it spans. Readings that overlap share that
    time, so ten articles "read" at once count as one.
  - Faking a fast pace is bounded: at 350 words a minute the time asked for is at most about two thirds of the usual,
    and depth is still needed.
  - The save, share and reopen bonuses never count, and `reading_days` is written only by the job. The app can read it
    but not change it.

  The checks use the server's clock and the times the phone reports. Someone with the account's sign-in and their own
  client could still send a made-up but self-consistent timeline. For a personal app that is the line: every shortcut
  through the app itself is closed.

## Clear, Reset and Restore

- **Clear today's cards** (the app writes a row in `clears`). It hides the cards you have not opened. Undo within 5 s
  marks the row `undone`. No replacements come: new cards arrive tomorrow. Each cleared card that was never opened
  scores −0.1, and none comes back.
- **Reset what Memex learned** calls the database function `reset_taste(mode)`:
  - `'scratch'` starts from nothing;
  - `'seed'` starts from your old ratings again.

  It saves the profile to `taste_snapshots`, empties `engagement`, `taste_points` and `taste_arms`, and sets
  `readers.taste_reset_at` to now. From then on the morning steps ignore everything recorded before that time.
  Today's cards stay; tomorrow's come from the reset profile. The saved points come back the next morning: what is
  still in Saved keeps guiding fresh cards (unsave to stop that, or Delete my data to remove everything).
- **Restore previous profile** calls `restore_taste(snapshot_id)` with a snapshot from the last 7 days. It puts the
  profile back and moves `taste_reset_at` back. Nothing recorded is ever deleted, so the reading done in between
  counts again the next morning.

Both functions act only on the signed-in reader's rows
([`supabase/migrations/20261208160000_reader.sql`](../supabase/migrations/20261208160000_reader.sql)).

## Tuning

All of these are module constants. Change one, run the tests (`pytest` in `pipeline/`), and watch the next week's
reading. Phase 5 tunes them on two weeks of real use.

| What | Constant | File | Now | Safe range |
|---|---|---|---|---|
| Reading speed | `WORDS_PER_MINUTE` | `rank/engagement.py` | 230 | 180–300 |
| A bounce | `BOUNCE_MS` | `rank/engagement.py` | 10 s | 5–20 s |
| Where the end is | `END_DEPTH` | `rank/engagement.py` | 0.8 | 0.6–0.95 |
| Score bands | `BANDS`, `FINISHED`, `BOUNCE`, `BONUS`, `PASSED_OVER`, `CLEARED`, `SAVED_UNREAD` | `rank/engagement.py` | the table above | keep them in order, between −1 and 1 |
| A fair look | `LOOK_MS`, `LOOK_C` | `rank/streak.py` | 15 s, 0.1 | 10–30 s, 0.05–0.2 |
| Full attention to a card, and what a day needs | `FULL_C`, `DAY_SHARE` | `rank/streak.py` | 0.5, 0.6 | 0.3–0.75, 0.4–0.8 |
| The personal pace | `PRIOR_READS`, `PACE_LIMITS`, `SKIM_WPM` | `rank/streak.py` | 5, 150–350, 500 | 3–20, keep around 230, 400–700 |
| When a day's reading closes | `DAY_ENDS` | `rank/streak.py` | 05:00 the next morning | before the daily job, 05:00 IST |
| How long tastes last | `HALF_LIFE_DAYS` | `rank/taste.py` | 30 | 14–90 |
| How long the old ratings last | `SEED_HALF_LIFE_DAYS` | `rank/taste.py` | 7 | 3–14 |
| "Right now" | `FOCUS_DAYS` | `rank/taste.py` | 3 | 1–7 |
| Interest points | `MAX_INTEREST` | `rank/taste.py` | 5 | 3–8 |
| Saved points, and how long a save guides | `MAX_SAVED`, `SAVED_HALF_LIFE_DAYS` | `rank/taste.py` | 3, 180 | 1–5, 60–365 |
| The slot split | `SLOTS` | `rank/feed.py` | 6 / 3 / 1 | 10 in all; keep explore at 1 |
| Fresh and back-dated ages | `FRESH_DAYS`, `BACKDATED_DAYS` | `rank/feed.py` | 7, 14 | 3–14, 14–60 |
| Quality floors | `FRESH_MIN_QUALITY`, `RAISED_MIN_QUALITY`, `RAISE_WHEN`, `BACKDATED_MIN_QUALITY`, `EXPLORE_MIN_QUALITY` | `rank/feed.py` | 3, 4, 30, 4, 4 | 3–5 |
| Score weights | `WEIGHTS` | `rank/feed.py` | the formula above | each 0–0.5; avoid stays negative; saved 0.10–0.20 (measured above) |
| Variety | `SAMENESS`, `MAX_PER_SOURCE`, `MAX_PER_TOPIC` | `rank/feed.py` | 0.15, 2, 3 | 0–0.4, 1–3, 2–5 |
| Back-dated fit | `BACKDATED_FIT_MARGIN` | `rank/feed.py` | 0.05 | 0–0.15 |
| "Close to …" | `CLOSE_ENOUGH` | `rank/feed.py` | 0.70 | 0.65–0.85 (on this model, unrelated articles are about 0.53 alike) |

## How it is checked

- **The score table, the profile and the picking** are tested without a database
  ([`tests/test_learning.py`](../pipeline/tests/test_learning.py), [`tests/test_feed.py`](../pipeline/tests/test_feed.py)).
  The tests cover exactly 6 / 3 / 1, the back-dated age and quality, the caps, no padding, and the explore topic.
  They check that saved articles lift fresh cards like them (never back-dated ones) and are named in "Why this?".
  They also check that finishing database pieces and bouncing off markets one day gives more database cards and fewer
  markets cards the next. Over 14 simulated days, a reader who finishes two topics finishes 56% of the personal cards
  with learning, against about 33% without it.
- **The whole morning step on Postgres** ([`tests/test_rank_job.py`](../pipeline/tests/test_rank_job.py)): two
  mornings with reading in between, a second run on the same day, Clear, Reset, the seed, and saves that guide the
  next fresh cards and outlast a reset.
- **The reader tables' security** ([`tests/test_reader_tables.py`](../pipeline/tests/test_reader_tables.py)): each
  signed-in user reaches only their own rows, and only the columns the app may change. Reset and Restore, saves and
  collections, Delete my data, and the readings the database refuses are tested there too.
- **The streak** ([`tests/test_streak.py`](../pipeline/tests/test_streak.py)): deep on some cards and a look at the rest
  counts; a look at everything, nine of ten, a flick, or one long read carrying short ones does not; ten articles
  claimed at once count as one; the personal pace, its bounds and a fast reader; the 05:00 window; thin days.
