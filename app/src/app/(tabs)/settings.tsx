// Settings: the theme, what Memex has learned (in words), how the streak counts, Reset and Restore, Delete my data and
// Sign out. Reset, Restore and Delete call the database functions in supabase/migrations/, which act only on the
// signed-in reader; each asks first.
import { router, useFocusEffect } from "expo-router";
import { useCallback, useState } from "react";
import { Alert, ScrollView, StyleSheet, View } from "react-native";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { Button } from "@/components/Button";
import { Txt } from "@/components/Txt";
import { deleteMyData, type Learned, loadLearned, resetTaste, restoreTaste } from "@/lib/data";
import { useSession } from "@/lib/session";
import { supabase } from "@/lib/supabase";
import { useTheme } from "@/theme/ThemeProvider";
import { SCHEMES } from "@/theme/schemes";
import { RADIUS, SPACE } from "@/theme/type";

function Section({ title, children }: { title: string; children: React.ReactNode }) {
  const { colors } = useTheme();
  return (
    <View style={styles.section}>
      <Txt variant="label" color="muted" accessibilityRole="header">{title.toUpperCase()}</Txt>
      <View style={[styles.box, { backgroundColor: colors.card, borderColor: colors.rule }]}>{children}</View>
    </View>
  );
}

function learnedText(l: Learned): string {
  const parts = [
    l.topics.length ? `You read ${l.topics.join(", ")} well.` : null,
    l.length ? `You tend to finish ${l.length}.` : null,
    l.sources.length ? `Sources you trust: ${l.sources.join(", ")}.` : null,
  ].filter(Boolean);
  return parts.length ? parts.join(" ") : "Nothing yet. Memex learns each morning from the day before's reading.";
}

export default function SettingsScreen() {
  const { colors, scheme, mode } = useTheme();
  const insets = useSafeAreaInsets();
  const session = useSession();
  const [learned, setLearned] = useState<Learned | null>(null);

  const load = useCallback(async () => {
    try {
      setLearned(await loadLearned());
    } catch {
      setLearned(null);
    }
  }, []);

  useFocusEffect(useCallback(() => {
    load();
  }, [load]));

  async function reset(kind: "scratch" | "seed") {
    try {
      await resetTaste(kind);
      await load();
      Alert.alert("Reset", "Today's cards stay. Tomorrow's come from the reset profile. You can restore the old one here for 7 days.");
    } catch (e) {
      Alert.alert("Could not reset", e instanceof Error ? e.message : undefined);
    }
  }

  function askReset() {
    Alert.alert("Reset what Memex learned?", "Memex forgets the reading it learned from so far. Choose where to start again.", [
      { text: "Start from scratch", style: "destructive", onPress: () => reset("scratch") },
      { text: "Back to my starting profile", onPress: () => reset("seed") },
      { text: "Cancel", style: "cancel" },
    ]);
  }

  function askRestore() {
    const snap = learned?.snapshot;
    if (!snap) return;
    const when = new Date(snap.takenAt).toLocaleString("en-GB", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
    Alert.alert("Restore the previous profile?", `Puts back what Memex had learned before the reset on ${when}. Reading since then counts again.`, [
      { text: "Restore", onPress: async () => {
        try {
          await restoreTaste(snap.id);
          await load();
          Alert.alert("Restored", "Tomorrow's cards come from the restored profile.");
        } catch (e) {
          Alert.alert("Could not restore", e instanceof Error ? e.message : undefined);
        }
      } },
      { text: "Cancel", style: "cancel" },
    ]);
  }

  function askDelete() {
    Alert.alert("Delete my data?", "Deletes your cards, reading, saves, collections, streak and everything Memex learned. It cannot be undone. Your sign-in stays.", [
      { text: "Delete everything", style: "destructive", onPress: async () => {
        try {
          await deleteMyData();
          await load();
          Alert.alert("Deleted", "Memex starts over. New cards arrive tomorrow morning.");
        } catch (e) {
          Alert.alert("Could not delete", e instanceof Error ? e.message : undefined);
        }
      } },
      { text: "Cancel", style: "cancel" },
    ]);
  }

  return (
    <ScrollView
      style={{ backgroundColor: colors.paper }}
      contentContainerStyle={[styles.page, { paddingTop: insets.top + SPACE.l, paddingBottom: insets.bottom + SPACE.xxl }]}
    >
      <Txt variant="screenTitle" color="strong" accessibilityRole="header">Settings</Txt>

      <Section title="Look">
        <Txt>{SCHEMES[scheme].label} · {mode === "system" ? "follows the phone" : mode}</Txt>
        <Button kind="plain" title="Change the theme" onPress={() => router.push("/theme")} />
      </Section>

      <Section title="What Memex learned">
        <Txt>{learned ? learnedText(learned) : "…"}</Txt>
        <Button kind="risk" title="Reset what Memex learned" onPress={askReset} />
        {learned?.snapshot ? <Button kind="plain" title="Restore previous profile" onPress={askRestore} /> : null}
      </Section>

      <Section title="The streak">
        <Txt variant="summary">
          A day counts when every card gets a fair look (15 s and about a tenth of it) and the day's attention reaches
          60%: read about half the cards properly and look at the rest. Reading time is measured at your own pace. Each
          day's reading counts until 05:00 the next morning.
        </Txt>
      </Section>

      <Section title="Account">
        <Txt variant="summary" color="muted">Signed in as {session?.user.email ?? "…"}</Txt>
        <Button kind="plain" title="Sign out" onPress={() => supabase.auth.signOut()} />
        <Button kind="risk" title="Delete my data" onPress={askDelete} />
      </Section>
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  page: { paddingHorizontal: SPACE.l, gap: SPACE.l },
  section: { gap: SPACE.s },
  box: { borderRadius: RADIUS.card, borderWidth: StyleSheet.hairlineWidth, padding: SPACE.l, gap: SPACE.s },
});
