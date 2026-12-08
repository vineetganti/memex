// A short message at the bottom of the screen with one action, such as "Cleared 7 cards · Undo". It goes away by itself
// after `ms` (5 s for Undo, as Clear promises). VoiceOver reads it when it appears.
import { useEffect } from "react";
import { StyleSheet, View } from "react-native";

import { useTheme } from "@/theme/ThemeProvider";
import { RADIUS, SPACE } from "@/theme/type";

import { Button } from "./Button";
import { Txt } from "./Txt";

export function Toast({ message, action, onAction, onDone, ms = 5000 }: {
  message: string;
  action?: string;
  onAction?: () => void;
  onDone: () => void;
  ms?: number;
}) {
  const { colors } = useTheme();
  useEffect(() => {
    const t = setTimeout(onDone, ms);
    return () => clearTimeout(t);
  }, [onDone, ms]);
  return (
    <View
      accessibilityLiveRegion="polite"
      accessibilityRole="alert"
      style={[styles.toast, { backgroundColor: colors.strong }]}
    >
      <Txt style={styles.text} color="paper">{message}</Txt>
      {action && onAction ? (
        <View style={[styles.action, { backgroundColor: colors.paper }]}>
          <Button kind="plain" title={action} onPress={onAction} />
        </View>
      ) : null}
    </View>
  );
}

const styles = StyleSheet.create({
  toast: {
    position: "absolute",
    left: SPACE.l,
    right: SPACE.l,
    bottom: SPACE.l,
    borderRadius: RADIUS.card,
    paddingLeft: SPACE.l,
    paddingRight: SPACE.s,
    paddingVertical: SPACE.s,
    flexDirection: "row",
    alignItems: "center",
    gap: SPACE.m,
  },
  text: { flex: 1 },
  action: { borderRadius: RADIUS.button, paddingHorizontal: SPACE.m },
});
