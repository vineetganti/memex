// Today: the day's 10 cards, the header ("Updated 05:31 · leans toward databases, space"), the streak, and Clear.
// A card counts as seen once at least half of it has been on screen for 1 s (an impression). Long-press shows
// "Why this?". Clear hides the cards not opened or saved, with Undo for 5 s; no replacements come until tomorrow.
import { router, useFocusEffect } from "expo-router";
import { useCallback, useRef, useState } from "react";
import { Alert, FlatList, RefreshControl, StyleSheet, View } from "react-native";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { ArticleCard } from "@/components/ArticleCard";
import { Button } from "@/components/Button";
import { Sheet } from "@/components/Sheet";
import { Toast } from "@/components/Toast";
import { Txt } from "@/components/Txt";
import { clearDay, type Item, loadToday, setSaved, type Today, undoClear } from "@/lib/data";
import { newId, record } from "@/lib/events";
import { openArticle } from "@/lib/nav";
import { streakLine } from "@/lib/streak";
import { useTheme } from "@/theme/ThemeProvider";
import { SPACE } from "@/theme/type";

const SLOT_NOTE = {
  fresh: "A personal pick from the last 7 days.",
  backdated: "A personal pick from the archive: older than 2 weeks, and highly rated.",
  explore: "Something different: from a topic you have seen least, so Memex can learn whether you like it.",
};

function time(iso: string | null): string | null {
  return iso ? new Date(iso).toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" }) : null;
}

export default function TodayScreen() {
  const { colors } = useTheme();
  const insets = useSafeAreaInsets();
  const [today, setToday] = useState<Today | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [refreshing, setRefreshing] = useState(false);
  const [why, setWhy] = useState<Item | null>(null);
  const [toast, setToast] = useState<{ message: string; undo?: () => void } | null>(null);
  const seen = useRef(new Set<string>());
  const hideToast = useCallback(() => setToast(null), []);

  const load = useCallback(async () => {
    try {
      setToday(await loadToday());
      setError(null);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not load today's cards.");
    }
  }, []);

  useFocusEffect(useCallback(() => {
    load();
  }, [load]));

  const onViewable = useRef(({ viewableItems }: { viewableItems: { item: Item | null }[] }) => {
    for (const v of viewableItems) {
      const card = v.item;
      if (!card?.feedDate) continue;
      const key = `${card.feedDate}:${card.id}`;
      if (seen.current.has(key)) continue;
      seen.current.add(key);
      record("impressions", { id: newId(), article_id: card.id, feed_date: card.feedDate, position: card.position, visible_ms: 1000 });
    }
  }).current;

  async function toggleSave(card: Item) {
    const next = !card.saved;
    setToday((t) => t && { ...t, cards: t.cards.map((c) => (c.id === card.id ? { ...c, saved: next } : c)) });
    try {
      await setSaved(card.id, next);
      if (next) setToast({ message: "Saved. Find it in the Saved tab." });
    } catch (e) {
      setToday((t) => t && { ...t, cards: t.cards.map((c) => (c.id === card.id ? { ...c, saved: !next } : c)) });
      Alert.alert("Could not save", e instanceof Error ? e.message : undefined);
    }
  }

  async function clear() {
    if (!today?.date) return;
    const hide = today.cards.filter((c) => c.progress === undefined && !c.saved);
    if (hide.length === 0) {
      setToast({ message: "Nothing to clear: every card is opened or saved." });
      return;
    }
    try {
      const id = await clearDay(today.date);
      setToday({ ...today, clearId: id, hidden: new Set(hide.map((c) => c.id)) });
      setToast({
        message: `Cleared ${hide.length} card${hide.length === 1 ? "" : "s"}. New picks tomorrow.`,
        undo: async () => {
          await undoClear(id);
          setToast(null);
          load();
        },
      });
    } catch (e) {
      Alert.alert("Could not clear", e instanceof Error ? e.message : undefined);
    }
  }

  function askClear() {
    Alert.alert("Clear", "Clearing hides the cards you have not opened or saved. Memex counts them as not for you, and no new cards come until tomorrow.", [
      { text: "Clear today's cards", style: "destructive", onPress: clear },
      { text: "Reset what Memex learned…", onPress: () => router.push("/settings") },
      { text: "Cancel", style: "cancel" },
    ]);
  }

  const visible = today ? today.cards.filter((c) => !today.hidden.has(c.id)) : [];
  const updated = time(today?.updatedAt ?? null);
  const meta = [updated ? `Updated ${updated}` : null, today?.leans.length ? `leans toward ${today.leans.join(", ")}` : null]
    .filter(Boolean).join(" · ");

  return (
    <View style={[styles.fill, { backgroundColor: colors.paper }]}>
      <FlatList
        data={visible}
        keyExtractor={(c) => String(c.id)}
        contentContainerStyle={[styles.list, { paddingTop: insets.top + SPACE.l }]}
        refreshControl={<RefreshControl refreshing={refreshing} tintColor={colors.muted}
          onRefresh={async () => { setRefreshing(true); await load(); setRefreshing(false); }} />}
        viewabilityConfig={{ itemVisiblePercentThreshold: 50, minimumViewTime: 1000 }}
        onViewableItemsChanged={onViewable}
        ListHeaderComponent={
          <View style={styles.header}>
            <View style={styles.headerRow}>
              <View style={styles.fill}>
                <Txt variant="screenTitle" color="strong" accessibilityRole="header">Today</Txt>
                {meta ? <Txt variant="meta" color="muted">{meta}</Txt> : null}
              </View>
              {visible.length ? <Button kind="plain" title="Clear" onPress={askClear} hint="Hides the cards you have not opened" /> : null}
            </View>
            {today ? <Txt variant="label" color="accent">{streakLine(today.days)}</Txt> : null}
            {error ? <Txt color="risk">{error} Pull down to try again.</Txt> : null}
          </View>
        }
        ItemSeparatorComponent={() => <View style={{ height: SPACE.m }} />}
        renderItem={({ item }) => (
          <ArticleCard
            card={item}
            onPress={() => openArticle(item.id)}
            onLongPress={() => setWhy(item)}
            longPressHint="why it was picked"
            onToggleSave={() => toggleSave(item)}
          />
        )}
        ListEmptyComponent={today && !error ? (
          <Txt color="muted" style={styles.center}>
            {today.date ? "You cleared today's cards. New picks tomorrow at about 05:30." : "No cards yet. The first picks arrive at about 05:30."}
          </Txt>
        ) : undefined}
        ListFooterComponent={visible.length ? (
          <View style={[styles.end, { borderColor: colors.rule }]}>
            <Txt color="muted" style={styles.center}>
              That's today's {today?.cards.length}. New picks tomorrow at about 05:30.
            </Txt>
          </View>
        ) : undefined}
      />
      <Sheet visible={why !== null} title="Why this?" onClose={() => setWhy(null)}>
        <Txt>{why?.why ?? "Picked for its rating and your recent reading."}</Txt>
        {why?.slot ? <Txt variant="summary" color="muted">{SLOT_NOTE[why.slot]}</Txt> : null}
      </Sheet>
      {toast ? (
        <Toast message={toast.message} action={toast.undo ? "Undo" : undefined} onAction={toast.undo}
          onDone={hideToast} />
      ) : null}
    </View>
  );
}

const styles = StyleSheet.create({
  fill: { flex: 1 },
  list: { paddingHorizontal: SPACE.l, paddingBottom: SPACE.xxl * 2 },
  header: { gap: SPACE.s, marginBottom: SPACE.l },
  headerRow: { flexDirection: "row", alignItems: "flex-end", gap: SPACE.m },
  end: { borderTopWidth: StyleSheet.hairlineWidth, paddingVertical: SPACE.xl, marginTop: SPACE.l },
  center: { textAlign: "center" },
});
