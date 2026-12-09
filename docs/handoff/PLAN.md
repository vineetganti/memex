# Plan: Memex as a personal iPhone app: 10 articles a day, learned from how you read (a portfolio project)

## Context
**How it works today**
- Memex is a Python pipeline in `second-brain/` that you run by hand (`nb daily`).
- It reads 54 engineering feeds, and Claude (`claude -p`, Sonnet, on your subscription) scores them against interests hard-coded in `summarize/prompts.py`.
- You rate items on a local page: 94 rated over 7 days (23 top, 37 good, 34 skip).
- `nb publish` feeds the website's `/memex` page through Vercel Blob.

**The problem**
- You have to rate items and add sources by hand.
- You aren't consistent, and the result is only ever your own curated list.

**The goal**
- Memex becomes its own iPhone app, **for your personal use only**, kept as a **portfolio project** in a public repo.
- **Strictly 10 articles a day.** Up to 3 of them can be older, back-dated pieces.
- **Learning comes only from what you do with those 10:** active reading time and scroll depth. Each day's reading shapes the next day's 10.
- No ratings and no source lists to maintain.
- You can clear recommendations whenever you want.
- The look starts from the blog's colours.
- It's built on Windows with Claude Code, then moved to a Mac and opened in Xcode. You won't have Claude Code there, so the repo carries a complete guided handover.

**Decided**
- **Who:** you only.
- **Phone:** iPhone, no paid Apple account. Expo Go before the Mac, then Xcode with a free Apple ID.
- **Claude:** your subscription through `claude -p`.
- **Model:** Haiku vs Sonnet is tested on your 94 ratings first.
- **Website:** `/memex` becomes the project page once the app is your daily reader.

## Claude on your subscription
- **The backend stays as is.** `summarize/backend.py` (`ClaudeCliBackend`) keeps its settings: no tools, no settings files, no MCP, JSON schema output and Pydantic checks.
- **Cloud runs use a token.** Run `claude setup-token` once; it creates a one-year token meant for CI. Save it as the GitHub secret `CLAUDE_CODE_OAUTH_TOKEN`. `child_env()` already keeps it and strips `ANTHROPIC_API_KEY`.
- **`check_auth()` needs one change.** It must accept the token method as well as `claude.ai`. Read what `claude auth status` reports in the first CI run.
- **Usage is capped.** The run makes at most 60 calls a day, at 05:00 IST, because it shares your plan's usage limits. Calls are sequential, about 3.7 s each.
- **The token needs renewing yearly.** If it expires, the run fails loudly and the app keeps showing yesterday's cards.
- **This is personal use only.** If the app ever serves others, switch to the API; the `LLMBackend` seam makes that a one-class change.

## How it works
One job runs every morning, in three steps:
1. **Collect.** Fetch new articles, plus some older ones, from a source list that maintains itself. Keep only articles inside your domains. Claude summarises and grades each one.
2. **Learn.** Read yesterday's events for the 10 cards (opened, active time, depth, cleared) and update your taste profile.
3. **Pick.** Choose exactly 10: 6 fresh personal picks, 3 back-dated personal picks and 1 explore pick.

### Reading → engagement score
- **Expected time:** `T = words ÷ 230 per minute`, clamped to between 30 s and 20 min.
- **Active time:** pauses after 45 s without a touch or a scroll, and while the app is in the background.
- **Time share:** `t = active ÷ T`, capped at 1.
- **Depth:** `d` is the furthest point reached on the page; 80% counts as the end.
- **Completion:** `c = min(t, d)`. A phone left open, or a flick to the bottom, doesn't count as reading.

| What happened to one of the 10 | Score |
|---|---|
| Closed within 10 s | −0.5 |
| c < 0.15 (glanced) | −0.2 |
| c 0.15–0.4 (skimmed) | +0.2 |
| c 0.4–0.75 (read) | +0.6 |
| c ≥ 0.75 (read to the end) | +1.0 |
| Opened again on a later day, saved or shared | +0.3 each, capped at 1.0 |
| Shown above one you opened, but not opened | −0.1 |
| Cleared without opening | −0.1 |
| Shown below the last one you opened | no signal |
| A day you didn't open the app | no signal (not counted against anything) |

### Taste profile
These pieces are updated every morning from the 10 cards' scores:

| Piece | What it captures | Fades with |
|---|---|---|
| Up to 5 **interest points** (embedding averages of good reads) | what you like over weeks | 30-day half-life |
| A **focus point** (good reads from the last 3 days) | what you're into right now | gone after 3 days |
| An **avoid point** (bounces, glances, clears) | what you skip | 30-day half-life |
| Beta(α, β) **counters** for topic, domain, source, category, length band (<5, 5–15, >15 min) and age (fresh vs back-dated) | the *kind* of article you finish, e.g. long deep-dives over news, or old classics over launches | 30-day half-life |

- **Day one:** your 94 old ratings seed the first profile (top = +1, good = +0.5, skip = −0.5).
- **Seed fades fast:** the seed uses a 7-day half-life, so within about two weeks the profile comes entirely from your 10-a-day reading.

### Picking the 10 (`rank/feed.py`)
- **Score:**
  ```
  0.30·long-term closeness + 0.20·focus closeness − 0.20·avoid closeness
  + 0.10·topic draw + 0.05·category draw + 0.05·length draw + 0.05·source draw
  + 0.05·quality (+ 0.05·freshness, fresh slots only)
  ```
  A *draw* is a random sample from a counter, so a little-known topic occasionally wins and gets tested. All weights are tuned in phase 5.
- **Slots:**
  - **6 fresh:** published in the last 7 days, quality ≥ 3. The floor rises to 4 when at least 30 candidates clear it.
  - **3 back-dated:** older than 14 days, quality ≥ 4. Freshness doesn't count, so an old classic competes on fit alone. If nothing older fits well, a slot falls back to a fresh pick.
  - **1 explore:** quality ≥ 4, from your least-seen topics. With 10 a day this stays at one slot. It's the control: personal picks should be read more deeply than explore picks.
- **Variety:** each pick is penalised for resembling those already chosen. There are at most 2 cards per source and 3 per topic.
- **No repeats:** no article is ever shown twice. If the pool is short, the feed shows fewer than 10 rather than pad with weak items.
- **Showing the reasoning:** the job stores why each card was picked. The app shows it on long-press under "Why this?", for example "close to the Postgres internals piece you finished" or "you finish long reads". It also shows a line such as "Today leans toward databases and space, from yesterday's reading."

## Clearing recommendations on demand
A **Clear** button on Today opens two choices:
- **Clear today's cards.** This hides the cards you haven't opened, and you can undo it for 5 s.
  - **No replacements:** the 10-a-day limit is strict, so new cards arrive tomorrow.
  - **Learning:** each cleared, unopened card scores −0.1, and none of them come back.
- **Reset what Memex learned.** This needs a confirmation step, and is also in Settings. It offers two starting points:
  - **"Start from scratch"**
  - **"Back to my starting profile"** (your 94 ratings)

  It runs the Postgres function `reset_taste(mode)`, which only touches your reader. The function:
  - saves the current profile to `taste_snapshots`;
  - clears `taste_points`, `taste_arms` and `engagement`;
  - sets `readers.taste_reset_at`, so learning ignores events before it.

  Today's 10 stay. Tomorrow's 10 are picked from the reset profile. **Restore previous profile** stays in Settings for 7 days.

## Where articles come from (no plugging in sources)
**Domains** live in `taxonomy.py`:

| Domain | Topics |
|---|---|
| AI and LLMs | LLM internals, AI research, AI agents, ML infrastructure |
| Software and systems | distributed systems, databases, infrastructure, performance, security, languages, engineering at scale |
| Startups and product | startups, product engineering, Indian tech |
| Markets and economy | Indian markets, global macro, energy |
| Policy and regulation | Indian regulation (SEBI, RBI, NITI), tech policy |
| Science | space and astronomy, semiconductors, quantum, neuroscience and psychology |
| Aerospace and defence | aerospace, defence |
| Self-development | learning and careers |

World news and Gmail newsletters are left out, because they came only from your inbox.

**Fresh candidates:**
- **Seed sources:** the 109 usable sources in `sources/registry.py`, imported once. Markets and policy start thin; the first run probes RBI, the Fed, the EIA and a few public Indian business feeds.
- **Hacker News:** stories from the last 24 h with at least 100 points, via the Algolia API.
- **Lobsters:** the hottest stories.
- **arXiv listings:** at most 15 a day.

**Back-dated candidates.** These are older than 14 days and steered by your current focus:
- **Source archives:** older entries in seed feeds and sitemaps. This extends the existing `daily.py` archive picks (`_archive_picks`) to all sources, biased to the topics you read well this week.
- **Evergreen Hacker News:** stories from past years with at least 300 points, matching your top 3 topics this week (Algolia search with a points filter).
- **Your old pool:** admitted articles you were never shown. This includes the 288 items from the old pipeline that you never rated; they get re-graded at most 10 a day until done.

**Claude budget split:** about 45 calls a day for fresh candidates and about 15 for back-dated ones, 60 in total.

**Gate, cheapest check first:**
1. **Domain gate.** A local embedding model compares the title and snippet with the domain anchors. It's free and runs before any fetch.
2. **Duplicates.** Match on the canonical URL key, then on near-duplicates (similarity ≥ 0.92). Already-shown articles are excluded for good.
3. **Fetch rules** (existing). Respect robots.txt, skip paywalls, never evade blocks, and drop pages under 800 characters. Use **https only**, which keeps iOS App Transport Security strict.
4. **Claude** (effort low). Returns:
   - domain and topics;
   - quality on a 1–5 scale, judged on depth, originality and evidence, not on your taste;
   - category and a promotional flag;
   - a summary and "why it matters".
5. **Admit** if quality is 3 or more, confidence is at least medium, and the article isn't promotional (unless it's a breakthrough or open source).

**Sources look after themselves:**
- **Discovery:** when you read a piece from a new site, its feed is found through the `<link rel="alternate">` tag on the page already fetched. The site joins on **probation**.
- **Weekly review:**
  - probation → active after 3 good reads;
  - active → dormant if the counter mean is below 0.2 after 10 articles, or the site is silent for 90 days;
  - dropped if mostly blocked or paywalled.
- **Daily limits:** 200 conditional feed checks, about 8 hub calls, 250 page fetches and 60 Claude calls. New sources are capped at 10 a week, with at most 200 active. Each run logs what it used.

## Architecture
```
GitHub Actions (public repo `memex`)            Supabase (free plan)
 daily.yml 05:00 IST, about 15–20 min:           Postgres + pgvector: sources, articles, feed_items,
  poll → gate → dedupe → fetch → embed  ──►       feed_notes, clears, impressions, reads, engagement,
  → claude -p (token secret) → admit              taste_*, taste_snapshots
  → learn from yesterday's 10 → pick 10 ──►      Auth: email code, sign-ups off; row-level security
                                                        ▲   │
                                                        │   ▼
                                     iPhone app: Expo Go before the Mac, Xcode build after
```
- **Daily timing:** Today is ready by about 05:30 IST, and a local notification comes at 07:30 (time adjustable). If a run fails, yesterday's cards stay, with "last updated" shown.
- **Repo layout:**
  - `pipeline/`: `second-brain/` with its git history, brought over with `git subtree split` and `subtree add`
  - `app/`: Expo
  - `supabase/migrations/`
  - `docs/`
  - `.github/workflows/`

## Data model (`supabase/migrations/`)
Per-reader tables carry `reader_id`. Row-level security allows only rows where `reader_id = auth.uid()`.
- **`sources`:** `id, name, host, feed_url, kind, domain, origin (seed|discovered), state (active|probation|dormant|blocked), alpha, beta, etag, last_modified, newest_entry_at, counts`
- **`articles`:** `id, url_key unique, url, host, source_id, title, published_at, word_count, domain, topics[], category, quality, confidence, is_promotional, breakthrough, open_source, summary, why, embedding vector(384), state, reason, via (seed|hn|hn-evergreen|lobsters|arxiv|archive|legacy)`. Article text is never stored.
- **`seen_urls`, `page_state`, `http_validators`:** ported from the SQLite store.
- **`runs`:** per-stage counts, limits used, errors and Claude usage.
- **`readers`:** `id, notify_at, tz, taste_reset_at, theme`
- **`feed_items`:** `reader_id, feed_date, position (1–10), article_id, slot (fresh|backdated|explore), score, why jsonb`, with a unique `(reader_id, article_id)` so nothing repeats.
- **`feed_notes`:** `reader_id, feed_date, leans_toward[], yesterday jsonb`
- **`clears`:** `id, reader_id, feed_date, cleared_at, undone`
- **`impressions`:** `id (made on the phone), reader_id, article_id, feed_date, position, visible_ms`
- **`reads`:** `id (made on the phone), reader_id, article_id, opened_at, closed_at, active_ms, max_depth, saved, shared`
- **`engagement`:** `reader_id, article_id, e`
- **Taste:**
  - `taste_points`: `reader_id, kind (interest|focus|avoid), k, vec, weight`
  - `taste_arms`: `reader_id, kind (topic|domain|source|category|length|age), key, alpha, beta`
  - `taste_snapshots`: `reader_id, taken_at, data jsonb`
- **Functions:** `reset_taste(mode)` and `restore_taste(snapshot_id)`, both `security definer` and limited to `auth.uid()`.

## The app (`app/`: Expo, TypeScript, expo-router)
- **Today**
  - Exactly 10 cards. Each card shows:
    - the title;
    - a source · minutes · topic line, plus "From Mar 2025" on back-dated cards and "Something different" on the explore card;
    - a two-line summary.
  - A header line reads "Updated 05:31 · leans toward databases, space".
  - Clear sits in the header, and an end card says "That's today's 10. New picks tomorrow at about 05:30."
  - Long-press shows "Why this?".
  - An impression counts when at least 50% of a card is visible for at least 1 s (FlatList `viewabilityConfig`).
- **Reader**
  - The original page loads in `react-native-webview`, with a toolbar for back, progress, save, share and open in Safari.
  - A small injected script reports only scroll position and touches, never page content.
  - Only the first page's depth counts.
  - PDFs fall back to time only. arXiv items open their abstract page.
  - Safari View Controller can't be used: it hides scroll and time from the app.
- **Past days:** the last 7 days' lists, read-only, with no new articles. Opening one still records reading.
- **Saved:** articles you saved.
- **Settings:**
  - theme (System, Light or Dark, plus the scheme);
  - notification time;
  - "What Memex learned": top topics, the kinds of article you finish, trusted sources;
  - Reset and Restore;
  - Delete my data.
- **Sign-in:** a one-time email code to your Supabase project, with sign-ups turned off afterwards. There are no magic links and no Sign in with Apple, because both need capabilities a free Apple ID can't sign.
- **Events:** queued on the phone and sent every 30 s and when the app goes to the background. The IDs are made on the phone, so retries are safe. Today's 10 are cached for offline reading.
- **Notifications:** local only. The config plugin `app/plugins/withoutPushEntitlement.js` removes the `aps-environment` entitlement that `expo-notifications` adds. Without it, a free Personal Team can't sign the app, and Xcode reports "Personal development teams do not support the Push Notifications capability".

### Look and feel
The starting point is the blog's **Cream & Amber Night**, from `src/app/globals.css` and `src/app/layout.tsx`:

| Token | Used for | Light | Dark |
|---|---|---|---|
| paper | screen background | #fbf7ee | #1a1814 |
| card | cards, sheets | #fffdf8 | #23201b |
| ink | summaries, body text | #3a3226 | #e0d6c0 |
| strong | titles | #241e15 | #f4ecd8 |
| muted | source · minutes · topic | #6b5f4d | #a89c84 |
| rule | borders, dividers | #e8dfca | #38332a |
| accent | progress bar, unread dot, buttons, links | #9a5400 | #f0b43a |
| accent-tint | back-dated and explore labels, selected chip | #f6e6c8 | #3a2f14 |
| good | "read to the end" tick | #4f6b3a | #9dbb7f |
| risk | Reset, Delete my data | #a3283f | #f29a8e |

- **Fonts:**
  - Bricolage Grotesque for titles;
  - Atkinson Hyperlegible Next for text;
  - Atkinson Hyperlegible Mono for the meta line.

  All three are OFL fonts, loaded with `expo-font` and falling back to system fonts.
- **Design checkpoint (start of phase 4):** a Theme preview screen on your phone shows Today in three schemes, in both light and dark. You pick one.
  1. **Cream & Amber Night:** the blog's palette, and the default. It ties the app to the site.
  2. **Paper & Ink:** near-black on warm white with one red accent. Highest contrast for scanning.
  3. **Slate & Teal:** cool greys with a teal accent. Calmer and more "app-like", strongest in dark mode.
- **Contrast is tested.** The schemes live in `app/src/theme/schemes.ts`. A unit test checks WCAG contrast for every scheme in both modes: 4.5:1 or more for text, and 3:1 or more for large text, icons and meaningful borders.
- **UX rules:**
  - tap targets of at least 44 pt;
  - Dynamic Type, VoiceOver labels and Reduce Motion supported;
  - destructive actions use the risk colour and a confirmation step.

## Built to move to a Mac and Xcode
**How it works in Xcode**
- `npx expo prebuild` generates `ios/` from `app/app.config.ts`.
- Xcode opens `ios/Memex.xcworkspace` to build, sign, run and debug.
- You edit the app's own code (TypeScript in `app/src/`) in VS Code on the Mac.
- `ios/` isn't committed. Native settings (bundle id, name, icons, Info.plist, minimum iOS) live in `app.config.ts`.

**Rules kept from day one**
- **Portable files:** LF line endings (`.gitattributes`), exact-case imports, no Windows paths, and npm scripts in Node rather than PowerShell.
- **Pinned toolchain:** Node pinned (`.nvmrc`, `engines`), `package-lock.json` committed, native packages installed with `npx expo install`, and `npx expo-doctor` clean in CI.
- **Env and ignores:** `.env.example` lists every variable. `node_modules/`, `ios/`, `android/` and `.env` are gitignored.
- **Libraries:** only ones that run in Expo Go and in a prebuilt app. The only custom native code is the entitlement plugin.

**Checked from Windows before the port**
- **EAS cloud build for the iOS Simulator:** it compiles the project in Xcode on Expo's Macs. Simulator builds are unsigned, so no Apple account is needed.
- **`npx expo prebuild -p ios --no-install`:** check the bundle id and name, and that there's no `aps-environment`. If prebuild refuses to run on Windows, the cloud build covers it.

**The Mac checklist** (written out in full in `docs/HANDOVER.md`):
1. Install Xcode from the App Store, open it once, accept the licence and add an iOS Simulator. Run `xcode-select --install`.
2. Install Homebrew, then Node (the `.nvmrc` version), Watchman and CocoaPods.
3. `git clone` the repo. Never copy the Windows folder or `node_modules`.
4. `cd app && npm ci`. Copy `.env.example` to `.env` and fill in the two Supabase values.
5. Run `npx expo prebuild -p ios`, then `open ios/Memex.xcworkspace` (the workspace, not the project).
6. In Signing & Capabilities, choose the free Personal Team and a unique bundle id (`com.<you>.memex`).
7. Run on a Simulator, then on your iPhone over a cable. Turn on Developer Mode, and trust both the Mac and the developer certificate.
8. For daily use, make a Release build. It bundles the JavaScript, so it doesn't need the Mac or Metro. Use the Release scheme, or `npx expo run:ios --configuration Release --device`.
9. A free Personal Team install lasts 7 days, so re-run it weekly. The $99/yr account gives one-year installs and TestFlight.
10. Day to day:
    - edit TypeScript in VS Code;
    - make native changes only in `app.config.ts`, then run `npx expo prebuild --clean`;
    - after an Expo SDK upgrade, run `npx expo install --fix`.

**Debugging on the Mac**
- Metro logs in Terminal.
- React Native DevTools: press `j` in Metro.
- Xcode's console for native logs.
- Safari → Develop to inspect the article WebView and its tracking script. Debug builds enable `webviewDebuggingEnabled`.

## Handover documentation (in the repo, finished before you port)
You won't have Claude Code in Xcode, so the repo has to explain itself. Each phase writes its part, and phase 7 finishes and rehearses them.

| File | What it gives you |
|---|---|
| `README.md` | What Memex is, screenshots, the architecture diagram, where to start |
| `docs/HANDOVER.md` | **Start here.** The Mac checklist; your first three changes (accent colour, the slot split, a new topic) with exact files and commands; how to ship a change to your phone; how to run the pipeline by hand |
| `docs/ARCHITECTURE.md` | The pieces, where each runs, the daily timeline, data flow, tables, secrets |
| `docs/HOW-IT-LEARNS.md` | Signals, the score table, the profile, picking the 10, back-dated sources, Clear and Reset, every tuning knob with its file and safe range |
| `docs/CODE-MAP.md` | Every folder and key file in one line, plus "to change X, edit Y" |
| `docs/DESIGN.md` | Tokens (light and dark), fonts, spacing, components, how to add or switch a scheme, contrast rules |
| `docs/OPERATIONS.md` | GitHub secrets, renewing the `claude setup-token` token (with the expiry date), Supabase settings, the keep-alive, re-running a missed day, logs |
| `docs/TROUBLESHOOTING.md` | Symptom → cause → fix: CocoaPods, signing, untrusted developer, 7-day expiry, the push-capability error, "No bundle URL present", Metro port busy, blank WebView, Supabase permission errors, fewer than 10 cards, feed not updated, expired token, disabled schedule |
| `docs/DECISIONS.md` | Why each choice was made: Expo with generated native code, subscription `claude -p`, Supabase, WebView over Safari View Controller, min(time, scroll), 10 a day with 3 back-dated, one explore slot, Clear and Reset rules, public repo |
| `app/README.md`, `pipeline/README.md` | Local commands for each half |

- **File headers:** every source file opens with a short comment on what it does and what calls it, as the pipeline already does.
- **`scripts/check-docs.mjs`:** runs in CI. It fails when a doc names a missing file or command, or when a source file lacks its opening comment.
- **Rehearsal:** follow `HANDOVER.md` on a fresh clone on Windows, up to the Mac-only steps. The EAS Simulator build stands in for steps 5–7.

## Portfolio
- **README:** the "How it works" diagram, screenshots or a screen recording, and the docs above.
- **Public-repo safety:**
  - Port `scripts/check-public-safety.mjs` into CI.
  - Only `daily.yml` uses the token, and it runs on a schedule or by hand, never on pull requests.
  - The private SQLite and keys never enter the repo, and your email appears nowhere.
- **Website (phase 6):** a `/memex` project page, a `content/projects/memex.md` card, and update-log rows.

## Phases
Each phase ends by updating the docs it touched.

**0. Set up (no code)**
1. Commit the pending `second-brain` `nb daily` diagnostics in my-portfolio.
2. Create the public `memex` repo with `second-brain/` as `pipeline/`. From then on `second-brain/` is frozen; the old site feed runs from it until phase 6.
3. Create a Supabase project and an Expo account.
4. Run `claude setup-token`, then add the secrets `CLAUDE_CODE_OAUTH_TOKEN` and `DATABASE_URL`.

**1. Model test**
- `pipeline/evals/model_choice.py` runs on your PC under your login.
- It re-fetches the 94 rated articles and grades each one with the new reader-independent prompt, using `claude -p --model haiku` and `--model sonnet` with effort low.
- The report covers:
  - AUC for quality (top + good vs skip);
  - Spearman correlation with your ratings;
  - topic and promotional-flag agreement;
  - the rate of unverified numbers (`summarize/checks.py`);
  - tokens and seconds per call.
- **Rule set beforehand:** use Haiku if its AUC is within 0.05 of Sonnet's and its unverified-number rate is at most 5 points worse. Otherwise use Sonnet.

**2. Shared pool** (`pipeline/`)
- **Storage:**
  - `db/pg_store.py`: the same methods as `db/store.py`. SQLite stays for unit tests.
  - `scripts/import_sqlite.py`: imports the seen URLs, the 382 items (288 unrated go into the back-dated backfill) and the 94 ratings.
- **Domains and duplicates:**
  - `taxonomy.py`: domains, topics and anchors.
  - `dedupe/embeddings.py`: an empty stub today. It gets fastembed `BAAI/bge-small-en-v1.5`, the domain gate and the near-duplicate check.
- **Sources:**
  - `sources/hubs.py`: Hacker News (fresh and evergreen), Lobsters and arXiv.
  - `sources/archive.py`: extends `_archive_picks` to every source.
  - `sources/discover.py`: autodiscovery and the weekly review.
- **Claude:**
  - `summarize/prompts.py` and `schemas.py`: `POOL_TRIAGE_SYSTEM` and `PoolTriageOut`, with no `INTERESTS` and no rating examples.
  - `summarize/backend.py`: relax `check_auth()`.
- **Running it:**
  - `ingest.py`: reuses `daily.url_key`, `_page_changed`, the per-source cap and the dormant check.
  - `cli.py`: `memex daily` and `memex import`. `--dry-run` prints counts and limits without calling Claude.
  - Workflows:
    - `ci.yml`: pytest plus a Postgres service, with no secrets;
    - `daily.yml`: installs the Claude Code CLI and runs `memex daily`;
    - a monthly keep-alive.

**3. Ranker, Clear and Reset (server side):**
- `rank/engagement.py`, `rank/taste.py` and `rank/feed.py` produce exactly 10 (6/3/1), plus `why` and `feed_notes`.
- `reset_taste` and `restore_taste`, and the `clears` table.

**4. iPhone app** (`app/`)
- **4a, design checkpoint:** tokens, fonts and the Theme preview with three schemes. You choose, then `docs/DESIGN.md` is written.
- **4b, the app itself:**
  - Screens: Today, Reader, Past days, Saved and Settings.
  - Plumbing: the tracker, the event queue, sign-in, Clear and Reset, "Why this?", and the entitlement plugin.
  - Testing: the Android emulator, then the iPhone in Expo Go, then `eas update` so the app works with the PC off.

**5. Two weeks of daily use, then tune:**
- Tune the bounce, idle and weight values, and the 6/3/1 split.
- Check that personal picks beat the explore pick, and that back-dated picks hold their own.
- Take README screenshots.

**6. Detach from the website** (once the app is your daily reader)

Read the matching guides in `node_modules/next/dist/docs/` first (AGENTS.md).
- **Replace:**
  - `src/app/memex/page.tsx` with a static project page.
  - Add `content/projects/memex.md`.
- **Redirects** (`next.config.ts`):
  - `/reads` → `/memex`;
  - keep `/second-brain` → `/memex`;
  - drop the `/second-brain/feed.xml` redirect.
- **Remove:**
  - The Memex code: `src/app/memex/feed.xml/route.ts`, `src/lib/secondBrain.ts` and `src/lib/secondBrainCore.mjs`.
  - The scripts and fixtures: `scripts/upload-second-brain.mjs`, `scripts/second-brain.test.mjs` and `scripts/fixtures/second-brain/`.
  - `content/reads.json`.
  - The Header nav item and its prop in `src/app/layout.tsx`.
  - The `test:second-brain` and `second-brain:upload` scripts and `@vercel/blob`.
  - The `test:second-brain` step and the pytest job in `ci.yml`.
  - The `second-brain` entries in `.gitattributes`, `.gitignore` and `eslint.config.mjs`.
  - The `second-brain/` folder.
- **Posts and logs:**
  - Add a "moved to its own app" note to `site-second-brain-page.mdx`, `second-brain-pipeline.mdx` and the feed section of `site-notes-and-feeds.mdx`.
  - Add update-log rows to `site-architecture.mdx` and `README.md`.
- **Your steps:** remove the `SECOND_BRAIN_*` variables in Vercel, then delete the Blob store and the signing key.

**7. Handover:**
- Finish every doc.
- Make `check-docs` pass.
- Run the EAS Simulator build and the prebuild check.
- Rehearse the handover on a fresh clone.
- Tag `v1.0-handover`.

**8. You port to the Mac,** following `docs/HANDOVER.md`.

**Later (optional):**
- a "Building Memex" blog series;
- an Android build;
- the $99/yr Apple account;
- learning-to-rank once there are a few thousand reads.

## Reused as is
- **Claude backend:** `summarize/backend.py`.
- **Fetching and parsing:**
  - `parse/canonicalize.py`;
  - `sources/article.py` (robots, paywall and block rules);
  - `sources/rss.py`, `sources/pagepoll.py` and `sources/sitemap.py`.
- **Checks:** `summarize/checks.py`.
- **Seed sources:** `sources/registry.py`.
- **Pipeline helpers:** `daily.py`, including `_archive_picks` as the model for back-dated picks.
- **Tests:** the 141 existing tests.

**Dropped:**
- the Gradio curator;
- rating examples (`memory/semantic.py`);
- the `nb mode automatic` gates;
- Gmail ingestion;
- the Notion writer;
- signed Blob publishing, after phase 6.

## Costs
Nothing beyond your Claude subscription:
- **Supabase:** free plan. Check its limits at setup; idle projects pause, but the daily job keeps it active.
- **GitHub Actions:** free for public repos.
- **Expo:** Expo Go, EAS Update and the free EAS build allowance.
- **Apple:** Xcode with a free Apple ID.

## Risks and limits
- **Ten a day is little data.** About 10 signals a day means learning is slower to be sure, even though the next day reacts quickly through the focus point and counters. The seed and the 30-day memory soften one-off days.
- **Reading signals are noisy.** Idle screens, interruptions and reading on the laptop all distort them. The min(time, scroll) rule, the idle cut-off and the explore slot limit the damage, but the first week will be rough.
- **Scroll depth is unreliable** on pages with infinite scroll or comments.
- **Thin pool.** Back-dated and markets/policy candidates depend on archives and discovery. The feed may show fewer than 10 rather than pad with weak items.
- **Claude limits.** The daily run uses a share of your plan's limits (the model test measures how much). The token expires yearly.
- **GitHub scheduling.** Scheduled workflows in a public repo switch off after 60 days without activity; the keep-alive and the "last updated" line cover this. Cron runs can also start late.
- **Free Apple setup.** Expo Go supports only recent SDKs. A free Personal Team install lasts 7 days and allows only a few apps on the device.
- **Copyright.** The app shows only the title, source, an AI summary and the original page. It never stores article text.

## Verification
- **Pipeline:**
  - The 141 existing tests pass.
  - New unit tests cover:
    - the score table (bounce, idle, flick, a one-screen article, a long read);
    - counters, including the length and age bands, and the focus point's 3-day window;
    - **exactly 10 cards with the 6/3/1 slots**;
    - back-dated cards: at least 14 days old with quality ≥ 4;
    - no repeats, ever, and the variety caps;
    - fewer than 10 when the pool is thin, never padding;
    - Clear adds no cards;
    - `check_auth` accepts the token method.
  - Postgres integration tests in CI cover `reset_taste` and `restore_taste`, and that events before `taste_reset_at` are ignored.
  - `memex daily --dry-run` stays within the limits and the 45/15 Claude split.
  - One real run on the PC, then one in Actions.
- **Model test:** the phase 1 report and its decision under the rule set beforehand.
- **Next-day curation:** simulated readers, on two weeks of real pool data:
  - After one day of finishing 3 database pieces and bouncing on 2 markets pieces, day 2 has more database picks and fewer markets picks than day 1.
  - Across 14 simulated days, the next-day deep-read rate beats a quality-only ranking.
  - The explore slot is still filled every day.
  - A 5-fold check on your 94 ratings gives AUC ≥ 0.70.
- **App, on the phone:**
  - **Reading:**
    - a 2-minute read to the end records about 120 s and depth about 1.0;
    - a phone left idle for 3 minutes stops at about 45 s;
    - backgrounding the app stops the timer;
    - closing within 5 s counts as a bounce.
  - **Cards:**
    - Today shows exactly 10, with back-dated and explore labels and "Why this?";
    - Clear hides the unopened cards and adds none, Undo restores them, and cleared cards never return.
  - **Reset and update:**
    - Reset saves a snapshot, tomorrow's picks use the reset profile, and Restore works;
    - the published update opens with the PC off.
- **Design:**
  - The contrast test passes for every scheme in both modes.
  - Screenshots in light and dark mode.
- **Before the port:**
  - `expo-doctor` is clean.
  - The EAS Simulator build passes.
  - Prebuild produces the right bundle id with no `aps-environment`.
  - `check-docs` passes.
  - The handover rehearsal is done.
- **Website (phase 6):**
  - `npm run lint`, `npx tsc --noEmit`, `npm run build` and `npm run check:safety` pass.
  - `/memex` checked in light and dark.
  - Redirects checked with curl.

**Checked during planning**
- **Subscription token:** `claude setup-token` gives a one-year token for CI ([Claude Code authentication](https://code.claude.com/docs/en/authentication)).
- **Expo Go:** EAS Update QR codes open in Expo Go ([Expo QR codes](https://docs.expo.dev/more/qr-codes)).
- **Simulator builds:** iOS Simulator builds are unsigned and need no Apple account ([Expo Simulator builds](https://docs.expo.dev/build-reference/simulators/)).
