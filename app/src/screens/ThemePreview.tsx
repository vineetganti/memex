// The Theme preview: Today, a "Why this?" sheet and the Settings actions, drawn in each colour scheme, light and dark,
// so a scheme can be judged on the phone itself. Choosing one keeps it (lib/prefs.ts). It is the design checkpoint of
// phase 4 and now opens from Settings → Look. The sample articles are made up for the preview.
import { router } from "expo-router";
import { ScrollView, StyleSheet, View } from "react-native";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { ArticleCard, type CardData } from "@/components/ArticleCard";
import { Button } from "@/components/Button";
import { Chips } from "@/components/Chips";
import { Txt } from "@/components/Txt";
import { lowest } from "@/theme/contrast";
import { type Mode, useTheme } from "@/theme/ThemeProvider";
import { SCHEME_ORDER, SCHEMES } from "@/theme/schemes";
import { RADIUS, SPACE } from "@/theme/type";

const SAMPLE: CardData[] = [
  { id: 1, title: "How a query planner chooses between a hash join and a nested loop", source: "Postgres Weekly", minutes: 14,
    topic: "databases", summary: "A walk through the cost model with real plans, showing why a small change in row estimates flips the join, and how to read EXPLAIN to catch it." },
  { id: 2, title: "Why reusable rockets changed the economics of small satellites", source: "Ars Technica", minutes: 9,
    topic: "space", progress: 0.4, summary: "Launch prices fell by a factor of ten in a decade; this traces where the savings came from and which missions became possible." },
  { id: 3, title: "Designing a queue that survives a node failing mid-write", source: "Engineering blog", minutes: 18,
    topic: "distributed systems", label: "From Mar 2025", summary: "An old favourite: the write-ahead log, fencing tokens and the three failure cases most designs miss." },
  { id: 4, title: "What foreign labour trends suggest about wage growth", source: "Liberty Street Economics", minutes: 7,
    topic: "the global economy", label: "Something different", summary: "Comparing participation across ten economies, the authors find a pattern that predicts the next two years better than local data alone." },
  { id: 5, title: "Inside an agent that fixes its own failing tests", source: "Research blog", minutes: 11, topic: "AI agents",
    progress: 1, saved: true, summary: "How the loop plans, runs the tests, reads the failure and tries again, and where it still gets stuck." },
];

const MODES: { value: Mode; label: string }[] = [
  { value: "system", label: "System" },
  { value: "light", label: "Light" },
  { value: "dark", label: "Dark" },
];

export function ThemePreview() {
  const { colors, scheme, mode, setScheme, setMode, dark } = useTheme();
  const insets = useSafeAreaInsets();
  const current = SCHEMES[scheme];
  return (
    <ScrollView
      style={{ backgroundColor: colors.paper }}
      contentContainerStyle={[styles.page, { paddingTop: insets.top + SPACE.l, paddingBottom: insets.bottom + SPACE.xxl }]}
    >
      <View style={styles.header}>
        <Txt variant="screenTitle" color="strong" accessibilityRole="header" style={{ flex: 1 }}>Theme preview</Txt>
        {router.canGoBack() ? <Button kind="plain" title="Done" onPress={() => router.back()} /> : null}
      </View>
      <Txt color="muted">Pick a scheme, then look at it in light and dark. Your choice is kept.</Txt>
      <Chips label="Colour scheme" value={scheme} onChange={setScheme}
        options={SCHEME_ORDER.map((s) => ({ value: s, label: SCHEMES[s].label }))} />
      <Chips label="Light or dark" value={mode} onChange={setMode} options={MODES} />
      <Txt variant="summary">{current.note}</Txt>
      <Txt variant="meta" color="muted">
        Lowest contrast here: {lowest(current[dark ? "dark" : "light"]).toFixed(1)}:1 (text needs 4.5:1)
      </Txt>

      <View style={[styles.rule, { backgroundColor: colors.rule }]} />

      <View style={styles.header}>
        <View style={{ flex: 1 }}>
          <Txt variant="screenTitle" color="strong">Today</Txt>
          <Txt variant="meta" color="muted">Updated 05:31 · leans toward databases, space</Txt>
        </View>
        <Button kind="plain" title="Clear" onPress={() => {}} hint="Hides the cards you have not opened" />
      </View>
      {SAMPLE.map((card) => <ArticleCard key={card.id} card={card} />)}
      <View style={[styles.end, { borderColor: colors.rule }]}>
        <Txt color="muted" style={styles.center}>That's today's 10. New picks tomorrow at about 05:30.</Txt>
      </View>

      <Txt variant="label" color="muted">WHY THIS? (LONG-PRESS A CARD)</Txt>
      <View style={[styles.sheet, { backgroundColor: colors.card, borderColor: colors.rule }]}>
        <Txt variant="cardTitle" color="strong">Why this?</Txt>
        <Txt>Close to “Inside the Postgres planner”, which you finished.</Txt>
        <Button kind="plain" title="Close" onPress={() => {}} />
      </View>

      <Txt variant="label" color="muted">SETTINGS</Txt>
      <View style={[styles.sheet, { backgroundColor: colors.card, borderColor: colors.rule }]}>
        <Txt>What Memex learned: you finish long reads, mostly on databases and space.</Txt>
        <Button kind="risk" title="Reset what Memex learned" onPress={() => {}} />
      </View>

      <Button title={`Use ${current.label}`} onPress={() => router.canGoBack() && router.back()} />
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  page: { paddingHorizontal: SPACE.l, gap: SPACE.m },
  rule: { height: StyleSheet.hairlineWidth, marginVertical: SPACE.s },
  header: { flexDirection: "row", alignItems: "flex-end", gap: SPACE.m },
  end: { borderTopWidth: StyleSheet.hairlineWidth, paddingVertical: SPACE.xl },
  center: { textAlign: "center" },
  sheet: { borderRadius: RADIUS.card, borderWidth: StyleSheet.hairlineWidth, padding: SPACE.l, gap: SPACE.s },
});
