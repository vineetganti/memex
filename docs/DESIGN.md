# Design

How the app looks: colours, fonts, spacing and the shared components, and how to change them. Everything here lives in
[`app/src/theme/`](../app/src/theme) and [`app/src/components/`](../app/src/components). Screens never use a hex value,
a font name or a raw size directly; they use the tokens below, so a change here reaches every screen.

## The colour scheme: Slate & Teal

Chosen at the design checkpoint (phase 4a) from three candidates shown side by side on the phone. Cool greys with a
teal accent: calm for daily reading, and strongest in dark mode. The other two, **Cream & Amber Night** (the blog's
palette) and **Paper & Ink** (near-black on white with a red accent), stay as choices under Settings → Theme.

Light and dark follow the phone unless Settings picks one. Each colour is a *role*, not a hue:

| Token | Used for | Light | Dark |
|---|---|---|---|
| `paper` | screen background, splash screen | `#f3f5f8` | `#0f1419` |
| `card` | cards and sheets | `#ffffff` | `#18202a` |
| `ink` | summaries and body text | `#2a3441` | `#d3dbe4` |
| `strong` | titles | `#111827` | `#f3f6f9` |
| `muted` | the meta line: source · minutes · topic | `#556172` | `#95a2b3` |
| `rule` | borders and dividers (decorative only) | `#dde3ea` | `#273242` |
| `accent` | progress bar, unread dot, buttons, links | `#0f6f68` | `#2fd3bd` |
| `accentTint` | the back-dated and explore labels, a selected chip | `#d3eeea` | `#12352f` |
| `onAccent` | text on a filled (accent) button | `#ffffff` | `#0f1419` |
| `good` | the "read to the end" tick | `#3c7a37` | `#86c98a` |
| `risk` | Reset what Memex learned, Delete my data | `#b42318` | `#f59b8f` |

The values are in [`schemes.ts`](../app/src/theme/schemes.ts); `DEFAULT_SCHEME` there names the scheme a new install
starts with.

## Contrast rules

[`contrast.test.ts`](../app/src/theme/contrast.test.ts) checks every scheme in both modes against the WCAG 2 pairs in
[`contrast.ts`](../app/src/theme/contrast.ts) (`RULES`), so `npm test` fails if a colour change makes text hard to read.

| Pair | Minimum | Why |
|---|---|---|
| `ink`, `strong`, `muted`, `accent`, `risk` on `paper` and on `card` | 4.5:1 | they are text |
| `ink`, `strong`, `muted` on `accentTint` | 4.5:1 | label text on a chip |
| `onAccent` on `accent` | 4.5:1 | a filled button's text |
| `good` on `card` and `paper` | 3:1 | the tick is an icon |
| `accent` on `accentTint` | 3:1 | a mark on a chip |

`rule` has no minimum: borders are decorative, and no meaning depends on seeing one.

Slate & Teal's lowest ratio is 4.77:1 in light mode (the `good` tick on `paper`) and 5.14:1 in dark mode (`muted` on
`accentTint`). The Theme preview shows the lowest ratio of whichever scheme and mode is on screen.

## Fonts

Three free (SIL Open Font License) fonts, the same as the blog's, loaded at start by
[`app/_layout.tsx`](../app/src/app/_layout.tsx) from the `@expo-google-fonts` packages. If they fail to load, the app
uses the system fonts, with bold where a heavier weight was meant.

| Family | Weights | Used for |
|---|---|---|
| Bricolage Grotesque | 700, 600 | screen titles (700), card titles (600) |
| Atkinson Hyperlegible Next | 400, 700 | text (400); labels and buttons (700) |
| Atkinson Hyperlegible Mono | 400 | the meta line |

## Type scale, spacing and shapes

From [`type.ts`](../app/src/theme/type.ts). Sizes are in points and grow with the phone's text-size setting (Dynamic
Type) up to `MAX_SCALE` (1.8×), the largest at which a card still fits.

| Variant | Size / line height | Font |
|---|---|---|
| `screenTitle` | 32 / 38 | Bricolage 700 |
| `cardTitle` | 19 / 24 | Bricolage 600 |
| `body` | 16 / 23 | Atkinson Next 400 |
| `summary` | 15 / 21 | Atkinson Next 400 |
| `meta` | 12.5 / 17 | Atkinson Mono 400 |
| `label` | 12 / 16 | Atkinson Next 700 |
| `button` | 16 / 20 | Atkinson Next 700 |

- **Spacing** (`SPACE`): 4, 8, 12, 16, 24, 32 (`xs` to `xxl`). Screens use 16 at the sides.
- **Corners** (`RADIUS`): cards 14, buttons 12, chips fully rounded.
- **Tap targets** (`TAP`): at least 44 × 44 points, the iOS minimum.

## Components

| Component | What it is |
|---|---|
| [`Txt`](../app/src/components/Txt.tsx) | all text: pick a `variant` from the type scale and a `color` role |
| [`ArticleCard`](../app/src/components/ArticleCard.tsx) | one article: optional label chip, title, meta line, two-line summary, and how far it was read (accent dot = not opened, progress bar = part read, `good` tick = read to the end). Tap opens it, long-press shows "Why this?" |
| [`Button`](../app/src/components/Button.tsx) | `filled` for the main action, `plain` (accent text) for header actions such as Clear, `risk` for destructive actions, which always ask for confirmation first |
| [`Chips`](../app/src/components/Chips.tsx) | a row of choices with one selected (on `accentTint` with an `accent` border) |
| [`Field`](../app/src/components/Field.tsx) | a labelled text field (Sign in, collection names) |
| [`Sheet`](../app/src/components/Sheet.tsx) | a sheet that slides up: "Why this?", a save's collections, renaming |
| [`Toast`](../app/src/components/Toast.tsx) | a short message with one action, gone after 5 s ("Cleared 7 cards · Undo"); `paper` text on `strong` |

**Memex view** ([`lib/readerView.ts`](../app/src/lib/readerView.ts)) lays an article out in the current scheme inside the
Reader: `paper` background, `ink` text at 19 px with 1.6 line height in a column of at most 40 rem, `strong` headings,
`accent` links and quote rules, `card` code blocks with a `rule` border, and the source's name in a small mono line
above the title. The page's own fonts and colours are dropped; system fonts stand in for the app's (a WebView cannot
use the app's loaded fonts). A footer credits the site. The Aa button in the Reader's toolbar switches to the
original page, and the choice is kept per site. Pages it cannot lay out (less than 800 characters of article text)
stay as they are, with a note.

The [Theme preview](../app/src/screens/ThemePreview.tsx) draws all of them in the current scheme. It was the design
checkpoint and opens from Settings → Look. The tab bar uses `card` with `accent` for the current tab and `muted` for the
rest; icons are Ionicons from `@expo/vector-icons`.

## Accessibility

- Every card reads as one VoiceOver element: title, source, minutes, topic, how far it was read, and its label.
- Reading state is never colour alone: the dot, the bar and the tick are different shapes, and VoiceOver says the state.
- Destructive actions use `risk` and a confirmation step.
- Text scales with Dynamic Type; nothing is drawn as an image of text.

## Changing the look

**Change a colour.** Edit the value in [`schemes.ts`](../app/src/theme/schemes.ts), run `npm test` in `app/`, and fix
any pair it reports. If you change `paper` in the default scheme, change the splash-screen colours in
[`app.config.ts`](../app/app.config.ts) to match (the splash is native, so it needs `npx expo prebuild` on the Mac).

**Switch the default scheme.** Set `DEFAULT_SCHEME` in `schemes.ts` and update the splash colours as above. A phone that
already picked a scheme keeps its choice.

**Add a scheme.**
1. Add its name to `SchemeName`, an entry in `SCHEMES` with a `label`, a one-line `note`, and `light` and `dark` token
   sets, and its name to `SCHEME_ORDER`.
2. Run `npm test`. The contrast test picks the new scheme up by itself.
3. Look at it on the phone in the Theme preview, in light and in dark.

**Change a font.** Install the `@expo-google-fonts/<family>` package with `npx expo install`, import the weight from its
subpath in `type.ts`, add it to `FONT_FILES`, and point `families()` at its name.
