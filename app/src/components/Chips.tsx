// A row of choices, one selected (the selected one on the accent tint). Used for the scheme and light/dark pickers.
import { Pressable, StyleSheet, View } from "react-native";

import { useTheme } from "@/theme/ThemeProvider";
import { RADIUS, SPACE, TAP } from "@/theme/type";

import { Txt } from "./Txt";

export function Chips<T extends string>({ options, value, onChange, label }: {
  options: { value: T; label: string }[];
  value: T;
  onChange: (value: T) => void;
  label: string;
}) {
  const { colors } = useTheme();
  return (
    <View style={styles.row} accessibilityRole="radiogroup" accessibilityLabel={label}>
      {options.map((o) => {
        const selected = o.value === value;
        return (
          <Pressable
            key={o.value}
            onPress={() => onChange(o.value)}
            accessibilityRole="radio"
            accessibilityState={{ selected }}
            style={[
              styles.chip,
              { borderColor: selected ? colors.accent : colors.rule, backgroundColor: selected ? colors.accentTint : colors.card },
            ]}
          >
            <Txt variant="label" color="strong">{o.label}</Txt>
          </Pressable>
        );
      })}
    </View>
  );
}

const styles = StyleSheet.create({
  row: { flexDirection: "row", flexWrap: "wrap", gap: SPACE.s },
  chip: { minHeight: TAP, justifyContent: "center", paddingHorizontal: SPACE.l, borderRadius: RADIUS.chip, borderWidth: 1 },
});
