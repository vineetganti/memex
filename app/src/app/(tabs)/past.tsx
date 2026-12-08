// Past days: the 7 feed days before today's, read-only lists (no new cards), each with how it counted for the streak.
// Opening an article here still records reading, and it still counts for its own day until 05:00 the next morning.
import { useFocusEffect } from "expo-router";
import { useCallback, useState } from "react";
import { Alert, RefreshControl, SectionList, StyleSheet, View } from "react-native";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { ArticleCard } from "@/components/ArticleCard";
import { Txt } from "@/components/Txt";
import { type Item, loadPast, type PastDay, setSaved } from "@/lib/data";
import { openArticle } from "@/lib/nav";
import { useTheme } from "@/theme/ThemeProvider";
import { SPACE } from "@/theme/type";

function dayTitle(date: string): string {
  return new Date(`${date}T12:00:00`).toLocaleDateString("en-GB", { weekday: "short", day: "numeric", month: "short" });
}

function dayNote(d: PastDay): string {
  if (!d.day) return "Still counting until 05:00 the next morning";
  if (d.day.counted) return "Counted for your streak";
  return `${d.day.looked} of ${d.day.shown} had a fair look · attention ${Math.round(d.day.attention * 100)}% (60% counts)`;
}

export default function PastScreen() {
  const { colors } = useTheme();
  const insets = useSafeAreaInsets();
  const [days, setDays] = useState<PastDay[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [refreshing, setRefreshing] = useState(false);

  const load = useCallback(async () => {
    try {
      setDays(await loadPast());
      setError(null);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not load past days.");
    }
  }, []);

  useFocusEffect(useCallback(() => {
    load();
  }, [load]));

  async function toggleSave(card: Item) {
    const next = !card.saved;
    const flip = (saved: boolean) => setDays((ds) => ds?.map((d) => ({ ...d, cards: d.cards.map((c) => (c.id === card.id ? { ...c, saved } : c)) })) ?? null);
    flip(next);
    try {
      await setSaved(card.id, next);
    } catch (e) {
      flip(!next);
      Alert.alert("Could not save", e instanceof Error ? e.message : undefined);
    }
  }

  return (
    <SectionList
      style={{ backgroundColor: colors.paper }}
      sections={(days ?? []).map((d) => ({ ...d, title: d.date, data: d.cards }))}
      keyExtractor={(c) => `${c.feedDate}:${c.id}`}
      stickySectionHeadersEnabled={false}
      contentContainerStyle={[styles.list, { paddingTop: insets.top + SPACE.l }]}
      refreshControl={<RefreshControl refreshing={refreshing} tintColor={colors.muted}
        onRefresh={async () => { setRefreshing(true); await load(); setRefreshing(false); }} />}
      ListHeaderComponent={
        <View style={styles.header}>
          <Txt variant="screenTitle" color="strong" accessibilityRole="header">Past days</Txt>
          <Txt variant="summary" color="muted">The last 7 days' cards. Nothing new is added here.</Txt>
          {error ? <Txt color="risk">{error} Pull down to try again.</Txt> : null}
        </View>
      }
      renderSectionHeader={({ section }) => (
        <View style={styles.sectionHeader}>
          <Txt variant="cardTitle" color="strong" accessibilityRole="header">{dayTitle(section.date)}</Txt>
          <Txt variant="meta" color={section.day?.counted ? "good" : "muted"}>{dayNote(section)}</Txt>
        </View>
      )}
      ItemSeparatorComponent={() => <View style={{ height: SPACE.m }} />}
      renderItem={({ item }) => (
        <ArticleCard card={item} onPress={() => openArticle(item.id)} onToggleSave={() => toggleSave(item)} />
      )}
      ListEmptyComponent={days && !error ? (
        <Txt color="muted" style={styles.center}>No past days yet. Yesterday's cards will show here tomorrow.</Txt>
      ) : undefined}
    />
  );
}

const styles = StyleSheet.create({
  list: { paddingHorizontal: SPACE.l, paddingBottom: SPACE.xxl * 2 },
  header: { gap: SPACE.s, marginBottom: SPACE.s },
  sectionHeader: { gap: 2, marginTop: SPACE.xl, marginBottom: SPACE.m },
  center: { textAlign: "center", marginTop: SPACE.xl },
});
