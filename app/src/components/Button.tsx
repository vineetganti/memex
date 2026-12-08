// Buttons: "filled" (the accent, for the main action), "plain" (accent text, such as Clear in a header) and "risk"
// (destructive: Reset, Delete my data; always behind a confirmation). At least 44 points tall.
import { Pressable, StyleSheet } from "react-native";

import { useTheme } from "@/theme/ThemeProvider";
import { RADIUS, SPACE, TAP } from "@/theme/type";

import { Txt } from "./Txt";

export function Button({ title, onPress, kind = "filled", hint }: {
  title: string;
  onPress: () => void;
  kind?: "filled" | "plain" | "risk";
  hint?: string;
}) {
  const { colors } = useTheme();
  const filled = kind === "filled";
  return (
    <Pressable
      onPress={onPress}
      accessibilityRole="button"
      accessibilityHint={hint}
      hitSlop={8}
      style={({ pressed }) => [
        styles.base,
        filled && { backgroundColor: colors.accent, paddingHorizontal: SPACE.xl },
        kind === "risk" && { borderColor: colors.risk, borderWidth: 1, paddingHorizontal: SPACE.xl },
        { opacity: pressed ? 0.7 : 1 },
      ]}
    >
      <Txt variant="button" color={filled ? "onAccent" : kind === "risk" ? "risk" : "accent"}>{title}</Txt>
    </Pressable>
  );
}

const styles = StyleSheet.create({
  base: { minHeight: TAP, minWidth: TAP, borderRadius: RADIUS.button, alignItems: "center", justifyContent: "center" },
});
