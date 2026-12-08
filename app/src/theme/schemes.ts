// The colour schemes: every colour the app uses, by role, for light and dark. Screens never use a hex value directly;
// they take these tokens from useTheme() (ThemeProvider.tsx). contrast.test.ts checks every scheme against the WCAG
// contrast rules in contrast.ts, so a new or changed scheme must pass `npm test`. docs/DESIGN.md explains each role.

export type Tokens = {
  paper: string; // screen background
  card: string; // cards and sheets
  ink: string; // summaries and body text
  strong: string; // titles
  muted: string; // the meta line: source · minutes · topic
  rule: string; // borders and dividers (decorative)
  accent: string; // progress bar, unread dot, buttons, links
  accentTint: string; // the back-dated and explore labels, a selected chip
  onAccent: string; // text on an accent-filled button
  good: string; // the "read to the end" tick
  risk: string; // Reset, Delete my data
};

export type SchemeName = "cream" | "paper" | "slate";

export type Scheme = {
  name: SchemeName;
  label: string;
  note: string;
  light: Tokens;
  dark: Tokens;
};

export const SCHEMES: Record<SchemeName, Scheme> = {
  cream: {
    name: "cream",
    label: "Cream & Amber Night",
    note: "The blog's palette: warm paper by day, amber on brown at night.",
    light: {
      paper: "#fbf7ee", card: "#fffdf8", ink: "#3a3226", strong: "#241e15", muted: "#6b5f4d", rule: "#e8dfca",
      accent: "#9a5400", accentTint: "#f6e6c8", onAccent: "#fffdf8", good: "#4f6b3a", risk: "#a3283f",
    },
    dark: {
      paper: "#1a1814", card: "#23201b", ink: "#e0d6c0", strong: "#f4ecd8", muted: "#a89c84", rule: "#38332a",
      accent: "#f0b43a", accentTint: "#3a2f14", onAccent: "#1a1814", good: "#9dbb7f", risk: "#f29a8e",
    },
  },
  paper: {
    name: "paper",
    label: "Paper & Ink",
    note: "Near-black on warm white with one red accent: the highest contrast, for scanning.",
    light: {
      paper: "#fafaf7", card: "#ffffff", ink: "#262626", strong: "#111111", muted: "#5c5c5c", rule: "#e2e2dc",
      accent: "#c8102e", accentTint: "#fbe8ea", onAccent: "#ffffff", good: "#2f6b3b", risk: "#8f1424",
    },
    dark: {
      paper: "#121212", card: "#1c1c1c", ink: "#e4e4e4", strong: "#ffffff", muted: "#a6a6a6", rule: "#2e2e2e",
      accent: "#ff5c62", accentTint: "#3b1618", onAccent: "#121212", good: "#86c592", risk: "#ff8f87",
    },
  },
  slate: {
    name: "slate",
    label: "Slate & Teal",
    note: "Cool greys with a teal accent: calmer, and strongest in dark mode.",
    light: {
      paper: "#f3f5f8", card: "#ffffff", ink: "#2a3441", strong: "#111827", muted: "#556172", rule: "#dde3ea",
      accent: "#0f6f68", accentTint: "#d3eeea", onAccent: "#ffffff", good: "#3c7a37", risk: "#b42318",
    },
    dark: {
      paper: "#0f1419", card: "#18202a", ink: "#d3dbe4", strong: "#f3f6f9", muted: "#95a2b3", rule: "#273242",
      accent: "#2fd3bd", accentTint: "#12352f", onAccent: "#0f1419", good: "#86c98a", risk: "#f59b8f",
    },
  },
};

// Slate & Teal was chosen at the design checkpoint (docs/DESIGN.md); the other two stay as choices in Settings.
export const SCHEME_ORDER: SchemeName[] = ["slate", "cream", "paper"];
export const DEFAULT_SCHEME: SchemeName = "slate";
