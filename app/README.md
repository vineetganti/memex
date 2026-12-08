# Memex app

The iPhone app: Expo (SDK 58), React Native, TypeScript and expo-router. It shows the day's 10 articles picked by the
pipeline, opens each in a reader, and reports only reading time and scroll depth back.

**Status:** phase 4 is built: sign-in, Today (with the streak, Clear and "Why this?"), the Reader (reading tracker, and Memex view: the article in the app's colours),
Saved (by topic or your own collections), Past days, Settings (theme, daily reminder, what Memex learned, Reset and
Restore, Delete my data), offline reading, and publishing with EAS Update so the phone needs no computer. The look is described in [`docs/DESIGN.md`](../docs/DESIGN.md).

## Sign-in

One user, made by hand; no one else can make an account. Email and password, because Supabase's built-in mail cannot
send sign-in codes without your own SMTP server, and a password needs no mail at all. In the Supabase dashboard:

1. **Authentication → Sign In / Providers → Email:** keep Email on; turn **off** "Allow new users to sign up".
2. **Authentication → Users → Add user → Create new user:** your email, a strong password, **Auto Confirm User** on. A
   trigger makes your `readers` row.
3. **`app/.env`** (copy [`.env.example`](.env.example)): `EXPO_PUBLIC_SUPABASE_URL` is the Project URL
   (`https://<project ref>.supabase.co`, under the **Connect** button or Project Settings → Data API) and
   `EXPO_PUBLIC_SUPABASE_KEY` is the **publishable** key (`sb_publishable_…`, Project Settings → API Keys). Never the
   secret or `service_role` key. Restart Metro with `npx expo start --clear` after changing it.

The session stays on the phone, so you sign in once.

## Run it

Node 24 (see [`.nvmrc`](../.nvmrc)). From this folder:

```
npm ci
npx expo login        # once: the same Expo account as the Expo Go app on the phone
npx expo start        # scan the QR code with the iPhone camera; it opens in Expo Go
```

If the phone cannot reach the computer (Wi-Fi isolation, a firewall), use `npx expo start --tunnel`.

| Command | What it does |
|---|---|
| `npm test` | unit tests (jest-expo), including the colour-contrast check for every scheme |
| `npm run typecheck` | TypeScript, no output files |
| `npm run doctor` | `expo-doctor`: dependency versions and config |
| `npm run publish-update` | publish an EAS Update (below) |

CI (`.github/workflows/ci.yml`, the `app` job) runs all three on every push.

Add native packages with `npx expo install <package>`, never plain `npm install`, so the version matches the SDK.

## Publishing (no computer needed on the phone)

`npm run publish-update` (or `npm run publish-update -- "what changed"`) sends the app's JavaScript to EAS Update,
channel and branch `production`, built with the values in `app/.env`. Use the script, not `eas update` on its own: with
`--environment` EAS does not build the local `.env` into the update, so the script passes the values in and then checks
the uploaded bundle contains them (it stops with an error if not). The phone opens it in Expo Go from this link, which always loads the
newest update (save it, or scan the QR code on the update's page at expo.dev → Projects → memex → Updates → Preview):

```
exp://u.expo.dev/8bcf3b2a-a230-4ddf-8b5a-56e1f56d9016?runtime-version=exposdk%3A58.0.0&channel-name=production
```

- **Runtime version.** Expo Go opens only updates whose runtime version names its SDK, so `app.config.ts` sets
  `exposdk:<SDK>.0.0` from the installed `expo` package. After an SDK upgrade the link's `runtime-version` changes too.
  When the app is built in Xcode, switch to `runtimeVersion: { policy: "appVersion" }` (docs/HANDOVER.md).
- **Native changes** (a new native package, `app.config.ts` plugins) cannot be sent as an update; Expo Go must already
  include them, and the Xcode build needs rebuilding.
- **What is public.** The update holds the Supabase URL and the publishable key, which are meant for apps; row-level
  security protects the data. The update link is unlisted but not secret.

## Layout

| Path | What it holds |
|---|---|
| [`app.config.ts`](app.config.ts) | name, bundle id, icons, splash screen, plugins, EAS project and runtime version. `npx expo prebuild` turns it into `ios/` (never committed) |
| [`eas.json`](eas.json) | EAS settings: the `simulator` build profile (phase 7) |
| [`plugins/`](plugins) | `withoutPushEntitlement.js`: keeps the push entitlement out, so a free Personal Team can sign the app |
| [`scripts/publish.mjs`](scripts/publish.mjs) | `npm run publish-update` |
| [`src/app/`](src/app) | routes, one file per screen (expo-router): [`_layout.tsx`](src/app/_layout.tsx) loads fonts, theme and session; `sign-in.tsx`; `(tabs)/` Today (`index`), `saved`, `past`, `settings`; `read/[id].tsx` the Reader; `theme.tsx` the Theme preview |
| [`src/screens/`](src/screens) | screen bodies, kept out of `src/app/` so they can be reused |
| [`src/components/`](src/components) | `Txt`, `ArticleCard`, `Button`, `Chips`, `Field`, `Sheet`, `Toast` |
| [`src/theme/`](src/theme) | colour schemes, contrast rules and test, fonts and type scale, `ThemeProvider` |
| [`src/lib/`](src/lib) | `supabase.ts` (the client), `session.tsx`, `data.ts` (every query), `events.ts` (the reading queue, sent every 30 s and on leaving the app), `streak.ts`, `topics.ts`, `nav.ts`, `prefs.ts` (the theme choice), `notify.ts` (the daily reminder), `offline.ts` (kept cards and pages), `readerView.ts` (Memex view) and `readability.vendored.ts` (Mozilla's Readability as a string, made by `npm run vendor-readability`) |
| [`assets/`](assets) | the icon and splash images |

Imports use `@/` for `src/` (set in [`tsconfig.json`](tsconfig.json)).
