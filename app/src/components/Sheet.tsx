// A sheet that slides up over the screen: "Why this?", a save's options, renaming a collection. Tapping outside or
// Close dismisses it. Uses React Native's Modal, which respects Reduce Motion through the system.
import type { ReactNode } from "react";
import { KeyboardAvoidingView, Modal, Platform, Pressable, ScrollView, StyleSheet, View } from "react-native";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { useTheme } from "@/theme/ThemeProvider";
import { RADIUS, SPACE } from "@/theme/type";

import { Button } from "./Button";
import { Txt } from "./Txt";

export function Sheet({ visible, title, onClose, children }: {
  visible: boolean;
  title: string;
  onClose: () => void;
  children: ReactNode;
}) {
  const { colors } = useTheme();
  const insets = useSafeAreaInsets();
  return (
    <Modal visible={visible} transparent animationType="slide" onRequestClose={onClose}>
      <KeyboardAvoidingView style={styles.fill} behavior={Platform.OS === "ios" ? "padding" : undefined}>
        <Pressable style={styles.fill} onPress={onClose} accessibilityLabel="Close" accessibilityRole="button" />
        <View style={[styles.sheet, { backgroundColor: colors.card, borderColor: colors.rule, paddingBottom: insets.bottom + SPACE.l }]}>
          <ScrollView contentContainerStyle={styles.body} keyboardShouldPersistTaps="handled">
            <Txt variant="cardTitle" color="strong" accessibilityRole="header">{title}</Txt>
            {children}
            <Button kind="plain" title="Close" onPress={onClose} />
          </ScrollView>
        </View>
      </KeyboardAvoidingView>
    </Modal>
  );
}

const styles = StyleSheet.create({
  fill: { flex: 1 },
  sheet: {
    maxHeight: "80%",
    borderTopLeftRadius: RADIUS.card,
    borderTopRightRadius: RADIUS.card,
    borderWidth: StyleSheet.hairlineWidth,
  },
  body: { padding: SPACE.l, gap: SPACE.m },
});
