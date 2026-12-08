# Memex app

The iPhone app: Expo (SDK 58), React Native, TypeScript and expo-router. It shows the day's 10 articles picked by the
pipeline, opens each in a reader, and reports only reading time and scroll depth back.

**Status:** phase 4b in progress. Built: sign-in, Today (with the streak, Clear and "Why this?"), the Reader (reading
tracker), Saved (by topic or your own collections), Past days and Settings (theme, what Memex learned, Reset and
Restore, Delete my data). Still to come: the daily notification, offline cache, and `eas update` so it runs with the
PC off. The look is described in [`docs/DESIGN.md`](../docs/DESIGN.md).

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

CI (`.github/workflows/ci.yml`, the `app` job) runs all three on every push.

Add native packages with `npx expo install <package>`, never plain `npm install`, so the version matches the SDK.

## Layout

| Path | What it holds |
|---|---|
| [`app.config.ts`](app.config.ts) | name, bundle id, icons, splash screen, plugins. `npx expo prebuild` turns it into `ios/` (never committed) |
| [`src/app/`](src/app) | routes, one file per screen (expo-router): [`_layout.tsx`](src/app/_layout.tsx) loads fonts, theme and session; `sign-in.tsx`; `(tabs)/` Today (`index`), `saved`, `past`, `settings`; `read/[id].tsx` the Reader; `theme.tsx` the Theme preview |
| [`src/screens/`](src/screens) | screen bodies, kept out of `src/app/` so they can be reused |
| [`src/components/`](src/components) | `Txt`, `ArticleCard`, `Button`, `Chips`, `Field`, `Sheet`, `Toast` |
| [`src/theme/`](src/theme) | colour schemes, contrast rules and test, fonts and type scale, `ThemeProvider` |
| [`src/lib/`](src/lib) | `supabase.ts` (the client), `session.tsx`, `data.ts` (every query), `events.ts` (the reading queue, sent every 30 s and on leaving the app), `streak.ts`, `topics.ts`, `nav.ts`, `prefs.ts` (the theme choice) |
| [`assets/`](assets) | the icon and splash images |

Imports use `@/` for `src/` (set in [`tsconfig.json`](tsconfig.json)).
