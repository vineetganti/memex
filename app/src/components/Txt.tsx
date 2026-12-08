// Text in the app's type scale (theme/type.ts): pick a variant and a colour role, and the font, size, line height and
// Dynamic Type limit follow. Every screen uses this instead of <Text>.
import { Text, type TextProps } from "react-native";

import { useTheme } from "@/theme/ThemeProvider";
import type { Tokens } from "@/theme/schemes";
import { MAX_SCALE, SIZES } from "@/theme/type";

type Variant = keyof typeof SIZES;

const FAMILY: Record<Variant, "display" | "title" | "text" | "textBold" | "mono"> = {
  screenTitle: "display",
  cardTitle: "title",
  body: "text",
  summary: "text",
  meta: "mono",
  label: "textBold",
  button: "textBold",
};

export function Txt({ variant = "body", color = "ink", style, ...rest }: TextProps & { variant?: Variant; color?: keyof Tokens }) {
  const { colors, fonts } = useTheme();
  const [fontSize, lineHeight] = SIZES[variant];
  const family = fonts[FAMILY[variant]];
  const bold = !family && (FAMILY[variant] === "display" || FAMILY[variant] === "title" || FAMILY[variant] === "textBold");
  return (
    <Text
      maxFontSizeMultiplier={MAX_SCALE}
      style={[{ color: colors[color], fontSize, lineHeight, fontFamily: family, fontWeight: bold ? "700" : undefined }, style]}
      {...rest}
    />
  );
}
