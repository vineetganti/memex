# Memex app

The iPhone app: Expo (SDK 58), React Native, TypeScript and expo-router. It shows the day's 10 articles picked by the
pipeline, opens each in a reader, and reports only reading time and scroll depth back.

**Status:** phase 4a, the design checkpoint. The app opens on the Theme preview; Today, the Reader, Past days, Saved and
Settings come in phase 4b. The look is described in [`docs/DESIGN.md`](../docs/DESIGN.md).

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
| [`src/app/`](src/app) | routes, one file per screen (expo-router); [`_layout.tsx`](src/app/_layout.tsx) loads fonts and the theme |
| [`src/screens/`](src/screens) | screen bodies, kept out of `src/app/` so they can be reused |
| [`src/components/`](src/components) | `Txt`, `ArticleCard`, `Button`, `Chips` |
| [`src/theme/`](src/theme) | colour schemes, contrast rules and test, fonts and type scale, `ThemeProvider` |
| [`src/lib/`](src/lib) | small helpers, such as the theme choice kept on the phone (`prefs.ts`) |
| [`assets/`](assets) | the icon and splash images |

Imports use `@/` for `src/` (set in [`tsconfig.json`](tsconfig.json)).
