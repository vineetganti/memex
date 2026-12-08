# Code map

Every folder and key file in one line, then "to change X, edit Y". Every source file also opens with a comment saying
what it does and what calls it, and [`scripts/check-docs.mjs`](../scripts/check-docs.mjs) fails CI when one does not.

## The repository

| Path | What it holds |
|---|---|
| [`README.md`](../README.md) | what Memex is, and where to start |
| [`docs/`](HANDOVER.md) | these guides |
| [`scripts/check-docs.mjs`](../scripts/check-docs.mjs) | the docs check: every file a guide names exists, every `npm run` and `memex` command exists, every source file opens with a comment |
| [`.github/workflows/`](../.github/workflows) | `ci.yml` (tests and the docs check on every push), `daily.yml` (the daily job), `keepalive.yml` (keeps the schedule on) |
| [`supabase/migrations/`](../supabase/migrations) | the database schema, one SQL file per change, applied in name order by `memex migrate` |
| [`.gitattributes`](../.gitattributes), [`.nvmrc`](../.nvmrc) | LF line endings everywhere; Node 24 |

## The app (`app/`)

| Path | What it does |
|---|---|
| [`app.config.ts`](../app/app.config.ts) | name, bundle id, icons, splash, plugins, runtime version, the update channel. Prebuild makes `ios/` from it |
| [`eas.json`](../app/eas.json) | the EAS build profile for an unsigned Simulator build |
| [`plugins/withoutPushEntitlement.js`](../app/plugins/withoutPushEntitlement.js) | removes the push entitlement, so a free Personal Team can sign the app |
| [`scripts/publish.mjs`](../app/scripts/publish.mjs) | `npm run publish-update`: publishes the JavaScript with the Supabase settings and checks they are inside |
| [`scripts/vendor-readability.mjs`](../app/scripts/vendor-readability.mjs) | `npm run vendor-readability`: copies Mozilla's Readability into `src/lib/` as a string |
| [`src/app/_layout.tsx`](../app/src/app/_layout.tsx) | the root: fonts, theme, session; Sign in or the tabs |
| [`src/app/sign-in.tsx`](../app/src/app/sign-in.tsx) | email and password sign-in |
| [`src/app/(tabs)/index.tsx`](../app/src/app/(tabs)/index.tsx) | Today: the 10 cards, the header line, the streak, Clear, "Why this?", impressions |
| [`src/app/(tabs)/saved.tsx`](../app/src/app/(tabs)/saved.tsx) | Saved: by topic or by your collections |
| [`src/app/(tabs)/past.tsx`](../app/src/app/(tabs)/past.tsx) | Past days: the 7 days before today, read-only |
| [`src/app/(tabs)/settings.tsx`](../app/src/app/(tabs)/settings.tsx) | Settings: look, reminder, what Memex learned, Reset and Restore, the streak's rules, sign out, delete my data |
| [`src/app/read/[id].tsx`](../app/src/app/read/[id].tsx) | the Reader: WebView, the tracking script, Memex view, the toolbar |
| [`src/app/theme.tsx`](../app/src/app/theme.tsx), [`src/screens/ThemePreview.tsx`](../app/src/screens/ThemePreview.tsx) | the Theme preview |
| [`src/components/`](../app/src/components) | `Txt`, `ArticleCard`, `Button`, `Chips`, `Field`, `Sheet`, `Toast` |
| [`src/theme/schemes.ts`](../app/src/theme/schemes.ts) | every colour, by role, per scheme, light and dark; `DEFAULT_SCHEME` |
| [`src/theme/contrast.ts`](../app/src/theme/contrast.ts) | the WCAG contrast rules the schemes must pass (`contrast.test.ts`) |
| [`src/theme/type.ts`](../app/src/theme/type.ts) | fonts and the type scale; `SPACE` and `RADIUS` |
| [`src/theme/ThemeProvider.tsx`](../app/src/theme/ThemeProvider.tsx) | `useTheme()` |
| [`src/lib/supabase.ts`](../app/src/lib/supabase.ts) | the Supabase client |
| [`src/lib/session.tsx`](../app/src/lib/session.tsx) | `useSession()` |
| [`src/lib/data.ts`](../app/src/lib/data.ts) | every query the screens make |
| [`src/lib/events.ts`](../app/src/lib/events.ts) | the queue of reads and impressions, sent every 30 s |
| [`src/lib/offline.ts`](../app/src/lib/offline.ts) | today's cards and pages kept on the phone |
| [`src/lib/readerView.ts`](../app/src/lib/readerView.ts) | Memex view: the script that lays the article out in the app's colours; the per-site choice |
| [`src/lib/readability.vendored.ts`](../app/src/lib/readability.vendored.ts) | generated: Readability as a string (do not edit) |
| [`src/lib/notify.ts`](../app/src/lib/notify.ts) | the daily reminder (a local notification) |
| [`src/lib/streak.ts`](../app/src/lib/streak.ts) | counts the streak from `reading_days` |
| [`src/lib/topics.ts`](../app/src/lib/topics.ts) | topic keys to words; a copy of `TOPIC_LABELS` in `taxonomy.py` |
| [`src/lib/prefs.ts`](../app/src/lib/prefs.ts), [`src/lib/nav.ts`](../app/src/lib/nav.ts) | the theme choice on the phone; opening the Reader |

## The pipeline (`pipeline/src/memex/`)

| Path | What it does |
|---|---|
| [`cli.py`](../pipeline/src/memex/cli.py) | the `memex` command: `daily`, `grade`, `sources`, `migrate`, `import` |
| [`ingest.py`](../pipeline/src/memex/ingest.py) | the daily job: budget, pending legacy articles, every feed, back-dated picks, discovery, learn and pick, the `runs` row |
| [`daily.py`](../pipeline/src/memex/daily.py) | one run over a feed: fetch, skip what was seen, free checks, order, budget, full text, grade, store |
| [`config.py`](../pipeline/src/memex/config.py) | settings from the environment and `.env` |
| [`taxonomy.py`](../pipeline/src/memex/taxonomy.py) | the domains and topics, their labels, the gate's example headlines and outside subjects |
| [`embeddings.py`](../pipeline/src/memex/embeddings.py) | the local embedding model, the domain gate, the near-duplicate check |
| [`schemas.py`](../pipeline/src/memex/schemas.py) | what the grading model must return; the `Document` every source produces |
| [`summarize/backend.py`](../pipeline/src/memex/summarize/backend.py) | `claude -p`, locked down: no tools, no settings, JSON schema, the token and its errors |
| [`summarize/prompts.py`](../pipeline/src/memex/summarize/prompts.py), [`grade.py`](../pipeline/src/memex/summarize/grade.py), [`checks.py`](../pipeline/src/memex/summarize/checks.py) | the grading prompt, the call and the admission rule, the number check |
| [`sources/registry.py`](../pipeline/src/memex/sources/registry.py) | every seed source, its feed and kind; parked ones with why |
| [`sources/rss.py`](../pipeline/src/memex/sources/rss.py), [`sitemap.py`](../pipeline/src/memex/sources/sitemap.py), [`pagepoll.py`](../pipeline/src/memex/sources/pagepoll.py) | the three ways of finding new posts |
| [`sources/hubs.py`](../pipeline/src/memex/sources/hubs.py) | Hacker News (fresh and evergreen), Lobsters, Hugging Face papers, arXiv |
| [`sources/adapters.py`](../pipeline/src/memex/sources/adapters.py), [`niti.py`](../pipeline/src/memex/sources/niti.py), [`edgar.py`](../pipeline/src/memex/sources/edgar.py) | sources whose documents are PDFs or filings |
| [`sources/article.py`](../pipeline/src/memex/sources/article.py) | fetching an article's full text: robots.txt, paywalls, blocks |
| [`sources/discover.py`](../pipeline/src/memex/sources/discover.py) | the `sources` table: sync, discovery, the weekly review |
| [`parse/`](../pipeline/src/memex/parse) | URL canonicalisation, HTML to text, links, paywalls, redirects |
| [`db/store.py`](../pipeline/src/memex/db/store.py), [`pg_store.py`](../pipeline/src/memex/db/pg_store.py) | the pool on SQLite (tests) or Postgres (Supabase); `open_store()` picks |
| [`db/readers.py`](../pipeline/src/memex/db/readers.py) | the reader tables, for learn and pick |
| [`db/migrate.py`](../pipeline/src/memex/db/migrate.py), [`legacy.py`](../pipeline/src/memex/db/legacy.py) | applying migrations; the one-time import |
| [`rank/engagement.py`](../pipeline/src/memex/rank/engagement.py) | a score per card from what the reader did |
| [`rank/taste.py`](../pipeline/src/memex/rank/taste.py) | the taste profile |
| [`rank/feed.py`](../pipeline/src/memex/rank/feed.py) | picking the day's 10, and "Why this?" |
| [`rank/streak.py`](../pipeline/src/memex/rank/streak.py) | which days count for the streak |
| [`rank/job.py`](../pipeline/src/memex/rank/job.py) | the morning step that runs the four above for each reader |

Also in `pipeline/`: [`tests/`](../pipeline/tests) (no network, no model; the Postgres ones need `TEST_DATABASE_URL`),
[`evals/`](../pipeline/evals/README.md) (model choice, domain gate, taste check, with results),
[`docs/sources.md`](../pipeline/docs/sources.md) (source research) and
[`scripts/probe_feeds.py`](../pipeline/scripts/probe_feeds.py).

## To change X, edit Y

| To change | Edit | Then |
|---|---|---|
| a colour, or the default scheme | `app/src/theme/schemes.ts` | `npm test` (contrast); publish an update ([`DESIGN.md`](DESIGN.md#changing-the-look)) |
| a font or text size | `app/src/theme/type.ts` | `npm test`; a new font package needs `npx expo install` |
| a card's layout | `app/src/components/ArticleCard.tsx` | look at Today, Saved and Past days |
| what Today shows above the cards | `app/src/app/(tabs)/index.tsx` | |
| the Reader's toolbar, or what the tracker sends | `app/src/app/read/[id].tsx` | the pipeline reads `reads` as it is: keep the columns |
| Memex view's layout or its text floor | `app/src/lib/readerView.ts` (`css`, `MIN_CHARS`) | `npm test` |
| how often events are sent | `app/src/lib/events.ts` | |
| the reminder times on offer | `TIMES` in `app/src/lib/notify.ts` | |
| the app's name, bundle id, icon or splash | `app/app.config.ts`, `app/assets/` | prebuild and build again (native) |
| the slot split, quality floors, variety | `pipeline/src/memex/rank/feed.py` | `pytest`; [`HOW-IT-LEARNS.md`](HOW-IT-LEARNS.md#tuning) has safe ranges |
| how reading becomes a score | `pipeline/src/memex/rank/engagement.py` | `pytest` |
| how long tastes last | `pipeline/src/memex/rank/taste.py` | `pytest` |
| the streak's rules | `pipeline/src/memex/rank/streak.py`, and the words in `settings.tsx` | `pytest`; `npm test` (`streak.test.ts`) |
| a topic or domain | `pipeline/src/memex/taxonomy.py`, `sources/hubs.py` (`EVERGREEN_QUERIES`), `app/src/lib/topics.ts` | `pytest` checks they agree ([`HANDOVER.md`](HANDOVER.md#3-add-a-topic-both-halves)) |
| the grading prompt or quality bar | `pipeline/src/memex/summarize/prompts.py`, `grade.py` (`admit`) | `pytest`; run the model eval again ([`evals/README.md`](../pipeline/evals/README.md)) |
| the grading model | `GRADE_MODEL` (the environment or `pipeline/.env`; default in `pipeline/src/memex/config.py`) | run the model eval first |
| the daily Claude budget | `FRESH_CALLS`, `BACKDATED_CALLS`, `LEGACY_CALLS` in `pipeline/src/memex/ingest.py` | stay within what the subscription can spare |
| add or park a source | `pipeline/src/memex/sources/registry.py` | `pytest`; the next run syncs the `sources` table |
| the run's time | the `cron` line in `.github/workflows/daily.yml` (UTC) | keep it before 05:00 IST if the streak's day still ends then |
| a table or column | a new file in `supabase/migrations/` ([rules](../supabase/README.md#rules)) | `memex migrate` from `pipeline/`; then the code that uses it |
