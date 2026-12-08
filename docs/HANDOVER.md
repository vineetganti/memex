# Handover: Memex on a Mac, in Xcode

**Start here.** Memex was built on Windows and runs on an iPhone through Expo Go. This guide moves it to a Mac. There,
Xcode builds a real app for the iPhone, and you keep working on it without the tools it was built with. Each step names
the exact file or command. When something goes wrong, look in [`TROUBLESHOOTING.md`](TROUBLESHOOTING.md) first.

The other guides:

| Guide | Read it when |
|---|---|
| [`ARCHITECTURE.md`](ARCHITECTURE.md) | you want the whole picture: the pieces, where each runs, the daily timeline, the tables, the secrets |
| [`CODE-MAP.md`](CODE-MAP.md) | you want to change something and need the file: every folder in a line, and "to change X, edit Y" |
| [`HOW-IT-LEARNS.md`](HOW-IT-LEARNS.md) | you want to know why a card was picked, or to tune the learning |
| [`DESIGN.md`](DESIGN.md) | you change colours, fonts or components |
| [`OPERATIONS.md`](OPERATIONS.md) | the daily job fails, or the Claude token needs renewing (by 24 November 2027) |
| [`DECISIONS.md`](DECISIONS.md) | you wonder why something is done the way it is, before changing it |
| [`TROUBLESHOOTING.md`](TROUBLESHOOTING.md) | something breaks: symptom, cause, fix |

## What runs where

Only the app moves to the Mac. The rest stays where it is and needs nothing from you:

- **The daily job** runs on GitHub Actions at 05:00 IST. It collects and grades articles and picks your 10
  ([`OPERATIONS.md`](OPERATIONS.md)).
- **The data** lives in Supabase: the article pool, your cards, your reading and what Memex learned.
- **The app** is the only part you build. Xcode compiles it from `app/`, and you install it on your iPhone.

## Before you start

- A Mac with a macOS recent enough for the current Xcode (the App Store says which, on Xcode's page).
- About 40 GB free for Xcode and a Simulator.
- Your iPhone and its cable.
- A free Apple ID. A paid developer account is not needed.
- Your Supabase **Project URL** and **publishable key** (Supabase dashboard: Project Settings → Data API, and API Keys).
  These are the same two values as in `app/.env` on the Windows PC. Never use the secret or `service_role` key.
- The email and password you sign in to Memex with.

## The Mac checklist

### 1. Xcode

1. Install **Xcode** from the App Store, open it once, and accept the licence.
2. In Xcode: **Settings → Components** (called Platforms in older versions): add an **iOS Simulator**.
3. In Terminal: `xcode-select --install` (the command-line tools; if it says they are installed, that is fine).

### 2. The tools

Install [Homebrew](https://brew.sh) by following its page, then:

```sh
brew install node@24 watchman cocoapods
```

Node must be version 24, as [`.nvmrc`](../.nvmrc) says. Check with `node --version`. If an older Node comes first,
follow what Homebrew printed about adding `node@24` to your `PATH`.

### 3. The code

Clone the repository fresh. Never copy the Windows folder or its `node_modules`.

```sh
git clone https://github.com/vineetganti/memex.git
cd memex/app
npm ci
cp .env.example .env
```

Open `app/.env` and fill in three values:

| Name | Value |
|---|---|
| `EXPO_PUBLIC_SUPABASE_URL` | the Project URL, `https://<project ref>.supabase.co` |
| `EXPO_PUBLIC_SUPABASE_KEY` | the publishable key, `sb_publishable_…` |
| `IOS_BUNDLE_ID` | `com.<you>.memex`, any reverse-domain name no one else has used. A free Personal Team refuses a bundle id that another team has registered |

`app/.env` is git-ignored and must stay that way.

### 4. Switch the update rule for a built app

Expo Go opens only updates labelled with its SDK, so [`app.config.ts`](../app/app.config.ts) sets
`runtimeVersion: \`exposdk:${sdkMajor}.0.0\``. A built app should match updates to its own version instead. In
`app/app.config.ts`, replace that line with:

```ts
  runtimeVersion: { policy: "appVersion" },
```

From then on the app follows the `version` in `app.config.ts` (now `0.1.0`), and `npm run publish-update` publishes
for that version. Expo Go stops receiving updates; that is expected, since the built app replaces it. Commit this
change.

### 5. Generate the iOS project and open it

```sh
npx expo prebuild -p ios
open ios/Memex.xcworkspace
```

Open the **`.xcworkspace`**, never the `.xcodeproj`. CocoaPods' libraries are only linked through the workspace.

`ios/` is generated from `app.config.ts` and is never committed. Change native settings (name, bundle id, icons,
plugins) in `app.config.ts`, then run `npx expo prebuild -p ios --clean` again. Edits made inside Xcode are lost at the
next prebuild.

Check two things while it is open:

- **Signing & Capabilities** shows no **Push Notifications** capability. A plugin removes it
  ([`withoutPushEntitlement.js`](../app/plugins/withoutPushEntitlement.js)), because a free Personal Team cannot sign
  it. Memex's reminder is a local notification and needs none.
- The file `Expo.plist` inside `ios/` has `EXUpdatesRequestHeaders` with `expo-channel-name` = `production` (set by
  `updates.requestHeaders` in `app.config.ts`). That is how the built app finds the published updates.

### 6. Signing

In Xcode, select the **Memex** target, then **Signing & Capabilities**:

1. Tick **Automatically manage signing**.
2. **Team**: add your Apple ID (Xcode → Settings → Accounts) and choose its **Personal Team**.
3. **Bundle Identifier** shows the `IOS_BUNDLE_ID` you set. If Xcode says it is taken, pick another in `app/.env` and
   run prebuild again.

### 7. Run it

**In the Simulator first.** In one Terminal window, in `app/`:

```sh
npx expo start
```

Then in Xcode pick an iPhone Simulator and press **Run** (⌘R). A Debug build loads its JavaScript from that Metro
server, so changes to the TypeScript show at once.

**Then on your iPhone,** over the cable:

1. Plug it in and choose it as the run destination in Xcode.
2. On the iPhone: **Settings → Privacy & Security → Developer Mode** on (it restarts).
3. Trust the Mac when the iPhone asks.
4. Press **Run**. The first time, iOS refuses to open the app: **Settings → General → VPN & Device Management**, tap your
   Apple ID's developer certificate, then **Trust**.
5. Sign in with your Memex email and password.

### 8. A build for daily use

A Debug build needs the Mac and Metro running. For daily use, make a **Release** build. It carries the JavaScript
inside the app, so it runs anywhere:

```sh
npx expo run:ios --configuration Release --device
```

Or in Xcode: **Product → Scheme → Edit Scheme → Run → Build Configuration: Release**, then Run.

### 9. Every 7 days

An app signed by a free Personal Team stops opening after 7 days. Plug the iPhone in and run step 8 again. Your data is
in Supabase, so nothing is lost. A free team can also have only a few apps on a device at once. The paid Apple
Developer Program ($99 a year) gives one-year installs and TestFlight.

## Day to day

| You want to | Do this |
|---|---|
| change the app's screens or logic | edit TypeScript in `app/src/` (VS Code is fine), with `npx expo start` running; then `npm test` and `npm run typecheck` |
| put a JavaScript-only change on the phone without the cable | `npm run publish-update -- "what changed"` in `app/`. The Release build downloads it when it starts and uses it from the next start ([`app/README.md`](../app/README.md#publishing-no-computer-needed-on-the-phone)) |
| add a native package or change `app.config.ts` | `npx expo install <package>`, raise `version` in `app.config.ts` (so older builds never receive JavaScript they cannot run), `npx expo prebuild -p ios --clean`, then build again (step 8) |
| upgrade the Expo SDK | follow Expo's upgrade guide, then `npx expo install --fix`, `npm run doctor`, prebuild with `--clean`, and build again |
| change what Memex picks or learns | the `pipeline/` folder (Python); see "Your first three changes" below |
| run the daily job now | GitHub → Actions → **Daily** → **Run workflow** ([`OPERATIONS.md`](OPERATIONS.md#running-it-by-hand)) |

## Debugging

- **Metro's log** is in the Terminal window running `npx expo start`: JavaScript errors and `console.log`.
- **React Native DevTools:** press `j` in that window.
- **Native logs:** Xcode's console (the bottom pane while the app runs).
- **The article page in the Reader:** Safari → Settings → Advanced → "Show features for web developers", then
  **Develop → your iPhone or Simulator → the page**. This works in Debug builds only (`webviewDebuggingEnabled` is on
  only in development, in [`read/[id].tsx`](../app/src/app/read/[id].tsx)). You can see the tracking script's messages
  and Memex view's page there.
- **The daily job:** GitHub → Actions → **Daily** → the run's log, and the `runs` table in Supabase's Table Editor.

## Your first three changes

Each is small, and each shows one part of the system.

### 1. Change the accent colour (the app)

1. In [`app/src/theme/schemes.ts`](../app/src/theme/schemes.ts), find the `slate` scheme and change `accent` in
   `light` (now `#0f6f68`) or `dark` (now `#2fd3bd`).
2. In `app/`: `npm test`. The contrast test fails if the new colour is too faint against the paper or with white text
   on it. Pick a stronger shade until it passes.
3. See it with `npx expo start`, then put it on the phone with `npm run publish-update -- "new accent"`.

Colours are JavaScript, so no rebuild is needed. [`DESIGN.md`](DESIGN.md#changing-the-look) covers whole schemes and
fonts.

### 2. Change the slot split (the pipeline)

The day's 10 are 6 fresh, 3 back-dated and 1 explore pick.

1. In [`pipeline/src/memex/rank/feed.py`](../pipeline/src/memex/rank/feed.py), change
   `SLOTS = {"fresh": 6, "backdated": 3, "explore": 1}`, for example to 7 / 2 / 1. Keep 10 in all, and explore at 1.
2. [`pipeline/tests/test_feed.py`](../pipeline/tests/test_feed.py) checks the split: update the expected counts in
   `test_ten_cards_six_fresh_three_back_dated_one_explore_with_the_caps` to the new numbers (and its name).
3. Run the tests (below), commit and push. The next morning's run uses the new split; nothing changes in the app.

### 3. Add a topic (both halves)

Topics live in [`pipeline/src/memex/taxonomy.py`](../pipeline/src/memex/taxonomy.py). A new topic needs, in that file:

1. an entry under its domain in `DOMAINS` (`"robotics": "robots, actuators, autonomy"`),
2. a short name in `TOPIC_LABELS`,
3. three example headlines in `ANCHORS` (the free domain gate compares new headlines with these),

and then:

4. a search for old Hacker News classics in `EVERGREEN_QUERIES` in
   [`pipeline/src/memex/sources/hubs.py`](../pipeline/src/memex/sources/hubs.py),
5. the same short name in [`app/src/lib/topics.ts`](../app/src/lib/topics.ts) (then publish an update).

A test (`tests/test_grade.py`) checks that the lists agree, the app's copy included. No database change is needed: topics are stored as text. Grading picks the new
topic up the next morning. To check the gate still lets the right headlines through, run the domain-gate eval
([`pipeline/evals/README.md`](../pipeline/evals/README.md)).

## Running the pipeline on the Mac

You rarely need to: GitHub runs it every morning. To try a change before pushing it, in `pipeline/`:

```sh
python3.14 -m venv .venv && source .venv/bin/activate
python -m pip install -e ".[dev]"
python -m pytest -q
```

Python 3.14 comes from `brew install python@3.14`. The Postgres tests run only with a local test database
([`pipeline/README.md`](../pipeline/README.md#postgres-tests)); without one they are skipped. A real run needs
`DATABASE_URL` in `pipeline/.env` and Claude Code signed in, which this Mac does not have. Push the change and run
**Daily** from GitHub instead, ticking **Dry run** first to see what it would do.

## Rules that keep the repository safe

The repository is public. Before every commit:

- **No secrets:** `app/.env`, `pipeline/.env`, Supabase's secret keys, the Claude token. `.gitignore` covers the files.
  Never paste the values into code or docs.
- **No personal data:** your email, phone details, and the Windows or Mac user folder paths.
- **Commit author:** set this repository's name and email once (`git config user.name` and `git config user.email`,
  with GitHub's no-reply address from GitHub → Settings → Emails). Check with `git log --format='%an %ae' -3` before
  pushing.
- **`ios/` is never committed.** It is generated.
