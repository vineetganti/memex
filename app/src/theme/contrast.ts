// WCAG 2 contrast: the relative luminance of two colours and their ratio, and the pairs every scheme must pass.
// Used by contrast.test.ts, and shown on the Theme preview screen.
import type { Tokens } from "./schemes";

function channel(hex: string, i: number): number {
  const v = parseInt(hex.slice(1 + 2 * i, 3 + 2 * i), 16) / 255;
  return v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4;
}

export function luminance(hex: string): number {
  return 0.2126 * channel(hex, 0) + 0.7152 * channel(hex, 1) + 0.0722 * channel(hex, 2);
}

export function ratio(a: string, b: string): number {
  const [hi, lo] = [luminance(a), luminance(b)].sort((x, y) => y - x);
  return (hi + 0.05) / (lo + 0.05);
}

// [foreground, background, minimum]. 4.5:1 for text; 3:1 for icons, large text and meaningful marks. Borders (rule)
// are decorative here and carry no meaning on their own, so they have no minimum.
export const RULES: [keyof Tokens, keyof Tokens, number][] = [
  ...(["ink", "strong", "muted", "accent", "risk"] as const).flatMap((fg) =>
    (["paper", "card"] as const).map((bg): [keyof Tokens, keyof Tokens, number] => [fg, bg, 4.5]),
  ),
  ["ink", "accentTint", 4.5], // the label text on a back-dated or explore chip
  ["strong", "accentTint", 4.5],
  ["muted", "accentTint", 4.5],
  ["onAccent", "accent", 4.5], // a filled button's text
  ["good", "card", 3], // the tick is an icon
  ["good", "paper", 3],
  ["accent", "accentTint", 3], // the unread dot on a chip
];

export function failures(tokens: Tokens): string[] {
  return RULES.filter(([fg, bg, min]) => ratio(tokens[fg], tokens[bg]) < min).map(
    ([fg, bg, min]) => `${fg} on ${bg}: ${ratio(tokens[fg], tokens[bg]).toFixed(2)} < ${min}`,
  );
}

export function lowest(tokens: Tokens): number {
  return Math.min(...RULES.map(([fg, bg]) => ratio(tokens[fg], tokens[bg])));
}
