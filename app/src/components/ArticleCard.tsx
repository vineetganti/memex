// One card on Today, Past days or Saved: an optional label (back-dated, explore), the title, the meta line
// (source · minutes · topic), a two-line summary, how far it was read (unread dot, progress bar or a tick), and a save
// button. Tapping opens the reader; long-pressing shows "Why this?" or the save's options (onLongPress). Used by the
// Theme preview too.
import Ionicons from "@expo/vector-icons/Ionicons";
import { Pressable, StyleSheet, View } from "react-native";

import { useTheme } from "@/theme/ThemeProvider";
import { RADIUS, SPACE, TAP } from "@/theme/type";

import { Txt } from "./Txt";

export type CardData = {
  id: number;
  title: string;
  source: string;
  minutes: number;
  topic: string;
  summary: string;
  label?: string; // "From Mar 2025", "Something different"
  progress?: number; // 0 unread .. 1 read to the end; undefined: never opened
  saved?: boolean;
};

export function ArticleCard({ card, onPress, onLongPress, onToggleSave, longPressHint }: {
  card: CardData;
  onPress?: () => void;
  onLongPress?: () => void;
  onToggleSave?: () => void;
  longPressHint?: string;
}) {
  const { colors } = useTheme();
  const finished = (card.progress ?? 0) >= 1;
  const reading = card.progress !== undefined && !finished;
  const state = card.progress === undefined ? "not opened" : finished ? "read to the end" : `${Math.round(card.progress * 100)}% read`;
  return (
    <Pressable
      onPress={onPress}
      onLongPress={onLongPress}
      accessibilityRole="button"
      accessibilityLabel={`${card.title}. ${card.source}, ${card.minutes} minutes, ${card.topic}. ${state}${card.label ? `. ${card.label}` : ""}${card.saved ? ". Saved" : ""}`}
      accessibilityHint={`Opens the article.${longPressHint ? ` Long-press for ${longPressHint}.` : ""}`}
      style={({ pressed }) => [
        styles.card,
        { backgroundColor: colors.card, borderColor: colors.rule, opacity: pressed ? 0.85 : 1 },
      ]}
    >
      <View style={styles.top}>
        <View style={styles.main}>
          {card.label ? (
            <View style={[styles.chip, { backgroundColor: colors.accentTint }]}>
              <Txt variant="label" color="strong">{card.label}</Txt>
            </View>
          ) : null}
          <View style={styles.titleRow}>
            {card.progress === undefined ? <View style={[styles.dot, { backgroundColor: colors.accent }]} /> : null}
            <Txt variant="cardTitle" color="strong" style={styles.title}>{card.title}</Txt>
            {finished ? <Txt variant="cardTitle" color="good" accessibilityElementsHidden>✓</Txt> : null}
          </View>
        </View>
        {onToggleSave ? (
          <Pressable
            onPress={onToggleSave}
            hitSlop={6}
            accessibilityRole="button"
            accessibilityLabel={card.saved ? "Remove from Saved" : "Save"}
            style={styles.save}
          >
            <Ionicons name={card.saved ? "bookmark" : "bookmark-outline"} size={22} color={colors.accent} />
          </Pressable>
        ) : null}
      </View>
      <Txt variant="meta" color="muted">
        {card.source} · {card.minutes} min · {card.topic}{card.saved && !onToggleSave ? " · saved" : ""}
      </Txt>
      <Txt variant="summary" numberOfLines={2} style={styles.summary}>{card.summary}</Txt>
      {reading ? (
        <View style={[styles.track, { backgroundColor: colors.rule }]}>
          <View style={[styles.bar, { backgroundColor: colors.accent, width: `${Math.round((card.progress ?? 0) * 100)}%` }]} />
        </View>
      ) : null}
    </Pressable>
  );
}

const styles = StyleSheet.create({
  card: {
    borderRadius: RADIUS.card,
    borderWidth: StyleSheet.hairlineWidth,
    padding: SPACE.l,
    gap: SPACE.xs,
    minHeight: TAP,
  },
  top: { flexDirection: "row", alignItems: "flex-start", gap: SPACE.s },
  main: { flex: 1 },
  save: { width: TAP, height: TAP, alignItems: "center", justifyContent: "center", marginTop: -SPACE.s, marginRight: -SPACE.s },
  chip: { alignSelf: "flex-start", borderRadius: RADIUS.chip, paddingHorizontal: SPACE.s + 2, paddingVertical: 3, marginBottom: SPACE.xs },
  titleRow: { flexDirection: "row", alignItems: "flex-start", gap: SPACE.s },
  dot: { width: 8, height: 8, borderRadius: 4, marginTop: 8 },
  title: { flex: 1 },
  summary: { marginTop: SPACE.xs },
  track: { height: 3, borderRadius: 2, marginTop: SPACE.s, overflow: "hidden" },
  bar: { height: 3 },
});
