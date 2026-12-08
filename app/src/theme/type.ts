// Fonts and the type scale. Three OFL fonts, the blog's: Bricolage Grotesque for titles, Atkinson Hyperlegible Next for
// text, Atkinson Hyperlegible Mono for the meta line. They load at start (FONT_FILES, in app/_layout.tsx); if loading
// fails the app falls back to the system fonts (families() returns undefined names). Sizes scale with the phone's text
// size setting (Dynamic Type), up to MAX_SCALE.
import { AtkinsonHyperlegibleMono_400Regular } from "@expo-google-fonts/atkinson-hyperlegible-mono/400Regular";
import { AtkinsonHyperlegibleNext_400Regular } from "@expo-google-fonts/atkinson-hyperlegible-next/400Regular";
import { AtkinsonHyperlegibleNext_700Bold } from "@expo-google-fonts/atkinson-hyperlegible-next/700Bold";
import { BricolageGrotesque_600SemiBold } from "@expo-google-fonts/bricolage-grotesque/600SemiBold";
import { BricolageGrotesque_700Bold } from "@expo-google-fonts/bricolage-grotesque/700Bold";

export const FONT_FILES = {
  BricolageGrotesque_600SemiBold,
  BricolageGrotesque_700Bold,
  AtkinsonHyperlegibleNext_400Regular,
  AtkinsonHyperlegibleNext_700Bold,
  AtkinsonHyperlegibleMono_400Regular,
};

export type Families = {
  display: string | undefined; // screen titles
  title: string | undefined; // card titles
  text: string | undefined;
  textBold: string | undefined;
  mono: string | undefined;
};

export function families(loaded: boolean): Families {
  if (!loaded) return { display: undefined, title: undefined, text: undefined, textBold: undefined, mono: undefined };
  return {
    display: "BricolageGrotesque_700Bold",
    title: "BricolageGrotesque_600SemiBold",
    text: "AtkinsonHyperlegibleNext_400Regular",
    textBold: "AtkinsonHyperlegibleNext_700Bold",
    mono: "AtkinsonHyperlegibleMono_400Regular",
  };
}

// size / line height, in points
export const SIZES = {
  screenTitle: [32, 38],
  cardTitle: [19, 24],
  body: [16, 23],
  summary: [15, 21],
  meta: [12.5, 17],
  label: [12, 16],
  button: [16, 20],
} as const;

export const MAX_SCALE = 1.8; // the largest text-size setting still fits a card

export const SPACE = { xs: 4, s: 8, m: 12, l: 16, xl: 24, xxl: 32 } as const;
export const RADIUS = { card: 14, chip: 999, button: 12 } as const;
export const TAP = 44; // the smallest tap target, in points
