// Saved: everything saved from a card or the Reader, newest first, grouped two ways: by topic (automatic, from each
// article's grading) or by the reader's own collections ("Work", "To try"; one per save). Long-press a card to file it
// in a collection or remove it; rename a collection from its heading. Collections only sort: they teach Memex nothing.
import { useFocusEffect } from "expo-router";
import { useCallback, useMemo, useState } from "react";
import { Alert, RefreshControl, SectionList, StyleSheet, View } from "react-native";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { ArticleCard } from "@/components/ArticleCard";
import { Button } from "@/components/Button";
import { Chips } from "@/components/Chips";
import { Field } from "@/components/Field";
import { Sheet } from "@/components/Sheet";
import { Txt } from "@/components/Txt";
import { cleanCollection, type Item, loadSaved, renameCollection, setCollection, setSaved } from "@/lib/data";
import { openArticle } from "@/lib/nav";
import { useTheme } from "@/theme/ThemeProvider";
import { SPACE } from "@/theme/type";

type Mode = "topics" | "collections";
const UNFILED = "Not in a collection";

export default function SavedScreen() {
  const { colors } = useTheme();
  const insets = useSafeAreaInsets();
  const [items, setItems] = useState<Item[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [mode, setMode] = useState<Mode>("topics");
  const [refreshing, setRefreshing] = useState(false);
  const [filing, setFiling] = useState<Item | null>(null);
  const [newName, setNewName] = useState("");
  const [renaming, setRenaming] = useState<string | null>(null);
  const [rename, setRename] = useState("");

  const load = useCallback(async () => {
    try {
      setItems(await loadSaved());
      setError(null);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not load Saved.");
    }
  }, []);

  useFocusEffect(useCallback(() => {
    load();
  }, [load]));

  const collections = useMemo(
    () => [...new Set((items ?? []).flatMap((i) => (i.collection ? [i.collection] : [])))].sort((a, b) => a.localeCompare(b)),
    [items],
  );

  const sections = useMemo(() => {
    const groups = new Map<string, Item[]>();
    for (const item of items ?? []) {
      const key = mode === "topics" ? item.topic : item.collection ?? UNFILED;
      groups.set(key, [...(groups.get(key) ?? []), item]);
    }
    return [...groups.entries()]
      .sort(([a, ai], [b, bi]) => (a === UNFILED ? 1 : b === UNFILED ? -1 : mode === "topics" ? bi.length - ai.length || a.localeCompare(b) : a.localeCompare(b)))
      .map(([title, data]) => ({ title, data }));
  }, [items, mode]);

  async function file(item: Item, collection: string | null) {
    setFiling(null);
    setNewName("");
    setItems((list) => list?.map((i) => (i.id === item.id ? { ...i, collection } : i)) ?? null);
    try {
      await setCollection(item.id, collection);
    } catch (e) {
      Alert.alert("Could not file it", e instanceof Error ? e.message : undefined);
      load();
    }
  }

  async function remove(item: Item) {
    setFiling(null);
    setItems((list) => list?.filter((i) => i.id !== item.id) ?? null);
    try {
      await setSaved(item.id, false);
    } catch (e) {
      Alert.alert("Could not remove it", e instanceof Error ? e.message : undefined);
      load();
    }
  }

  async function doRename() {
    const from = renaming;
    const to = cleanCollection(rename);
    if (!from || !to) return;
    setRenaming(null);
    setItems((list) => list?.map((i) => (i.collection === from ? { ...i, collection: to } : i)) ?? null);
    try {
      await renameCollection(from, to);
    } catch (e) {
      Alert.alert("Could not rename it", e instanceof Error ? e.message : undefined);
      load();
    }
  }

  const named = cleanCollection(newName);

  return (
    <View style={[styles.fill, { backgroundColor: colors.paper }]}>
      <SectionList
        sections={sections}
        keyExtractor={(i) => String(i.id)}
        stickySectionHeadersEnabled={false}
        contentContainerStyle={[styles.list, { paddingTop: insets.top + SPACE.l }]}
        refreshControl={<RefreshControl refreshing={refreshing} tintColor={colors.muted}
          onRefresh={async () => { setRefreshing(true); await load(); setRefreshing(false); }} />}
        ListHeaderComponent={
          <View style={styles.header}>
            <Txt variant="screenTitle" color="strong" accessibilityRole="header">Saved</Txt>
            <Chips label="Group by" value={mode} onChange={setMode}
              options={[{ value: "topics", label: "Topics" }, { value: "collections", label: "Collections" }]} />
            {error ? <Txt color="risk">{error} Pull down to try again.</Txt> : null}
          </View>
        }
        renderSectionHeader={({ section }) => (
          <View style={styles.sectionHeader}>
            <Txt variant="label" color="muted" style={styles.fill}>
              {section.title.toUpperCase()} · {section.data.length}
            </Txt>
            {mode === "collections" && section.title !== UNFILED ? (
              <Button kind="plain" title="Rename" onPress={() => { setRenaming(section.title); setRename(section.title); }} />
            ) : null}
          </View>
        )}
        SectionSeparatorComponent={() => <View style={{ height: SPACE.s }} />}
        ItemSeparatorComponent={() => <View style={{ height: SPACE.m }} />}
        renderItem={({ item }) => (
          <ArticleCard
            card={mode === "topics" && item.collection ? { ...item, label: item.collection } : item}
            onPress={() => openArticle(item.id)}
            onLongPress={() => setFiling(item)}
            longPressHint="collections and removing it"
            onToggleSave={() => remove(item)}
          />
        )}
        ListEmptyComponent={items && !error ? (
          <Txt color="muted" style={styles.center}>
            Nothing saved yet. Tap the bookmark on a card, or Save in the Reader.
          </Txt>
        ) : undefined}
      />

      <Sheet visible={filing !== null} title="Put in a collection" onClose={() => { setFiling(null); setNewName(""); }}>
        <Txt variant="summary" color="muted" numberOfLines={2}>{filing?.title}</Txt>
        {collections.length ? (
          <Chips label="Collections" value={filing?.collection ?? ""} onChange={(c) => filing && file(filing, c)}
            options={collections.map((c) => ({ value: c, label: c }))} />
        ) : null}
        <Field label="New collection" value={newName} onChangeText={setNewName} placeholder="Work, To try…"
          maxLength={40} returnKeyType="done" onSubmitEditing={() => filing && named && file(filing, named)} />
        {named ? <Button title={`Put in “${named}”`} onPress={() => filing && file(filing, named)} /> : null}
        {filing?.collection ? <Button kind="plain" title="Take out of its collection" onPress={() => filing && file(filing, null)} /> : null}
        <Button kind="risk" title="Remove from Saved" onPress={() => filing && remove(filing)} />
      </Sheet>

      <Sheet visible={renaming !== null} title="Rename collection" onClose={() => setRenaming(null)}>
        <Field label="Name" value={rename} onChangeText={setRename} maxLength={40} autoFocus returnKeyType="done"
          onSubmitEditing={doRename} />
        <Button title="Rename" onPress={doRename} />
      </Sheet>
    </View>
  );
}

const styles = StyleSheet.create({
  fill: { flex: 1 },
  list: { paddingHorizontal: SPACE.l, paddingBottom: SPACE.xxl * 2 },
  header: { gap: SPACE.m, marginBottom: SPACE.m },
  sectionHeader: { flexDirection: "row", alignItems: "center", marginTop: SPACE.l },
  center: { textAlign: "center", marginTop: SPACE.xl },
});
