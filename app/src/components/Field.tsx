// A labelled text field in the theme: the label above, at least 44 points tall, text in the body size. Used by Sign in
// and, later, by the collection name prompt in Saved.
import { StyleSheet, TextInput, type TextInputProps, View } from "react-native";

import { useTheme } from "@/theme/ThemeProvider";
import { MAX_SCALE, RADIUS, SIZES, SPACE, TAP } from "@/theme/type";

import { Txt } from "./Txt";

export function Field({ label, style, ...rest }: TextInputProps & { label: string }) {
  const { colors, fonts } = useTheme();
  const [fontSize] = SIZES.body;
  return (
    <View style={styles.wrap}>
      <Txt variant="label" color="muted">{label}</Txt>
      <TextInput
        accessibilityLabel={label}
        placeholderTextColor={colors.muted}
        maxFontSizeMultiplier={MAX_SCALE}
        style={[
          styles.input,
          { backgroundColor: colors.card, borderColor: colors.rule, color: colors.ink, fontFamily: fonts.text, fontSize },
          style,
        ]}
        {...rest}
      />
    </View>
  );
}

const styles = StyleSheet.create({
  wrap: { gap: SPACE.xs },
  input: { minHeight: TAP, borderWidth: 1, borderRadius: RADIUS.button, paddingHorizontal: SPACE.m },
});
