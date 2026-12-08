// Every read and write the screens make to Supabase, in one place. Row-level security limits each query to the
// signed-in reader's rows (supabase/migrations/), so no query names the reader. Cards come from feed_items joined to
// the articles the reader may see; progress comes from reads (and, before they are sent, from events.ts).
import type { CardData } from "@/components/ArticleCard";

import { knownDepth } from "./events";
import type { ReadingDay } from "./streak";
import { supabase } from "./supabase";
import { topicLabel } from "./topics";

const ARTICLE = "id, url, host, source_id, title, published_at, topics, summary, word_count";
const END_DEPTH = 0.8; // as rank/engagement.py: 80% down counts as the end
const WORDS_PER_MINUTE = 230;

type ArticleRow = {
  id: number; url: string; host: string; source_id: string; title: string; published_at: string | null;
  topics: string[] | null; summary: string | null; word_count: number | null;
};

export type Slot = "fresh" | "backdated" | "explore";

export type Item = CardData & {
  url: string;
  host: string;
  topicKey: string | null;
  slot?: Slot;
  feedDate?: string;
  position?: number;
  why?: string;
  savedAt?: string;
  collection?: string | null;
};

// Articles already loaded, for the Reader to open without another query.
const articles = new Map<number, Item>();
let sourceNames: Map<string, string> | null = null;

export function cached(id: number): Item | undefined {
  return articles.get(id);
}

/** Put cards loaded from the offline copy (lib/offline.ts) where the Reader looks for them. */
export function remember(items: Item[]) {
  for (const item of items) articles.set(item.id, item);
}

function must<T>(result: { data: T | null; error: { message: string } | null }): T {
  if (result.error) throw new Error(result.error.message);
  return result.data as T;
}

async function sources(): Promise<Map<string, string>> {
  if (!sourceNames) {
    const rows = must(await supabase.from("sources").select("id, name")) as { id: string; name: string }[];
    sourceNames = new Map(rows.map((r) => [r.id, r.name]));
  }
  return sourceNames;
}

function monthYear(iso: string | null): string | undefined {
  if (!iso) return undefined;
  return new Date(iso).toLocaleDateString("en-GB", { month: "short", year: "numeric" });
}

function toItem(a: ArticleRow, names: Map<string, string>, extra: Partial<Item> = {}): Item {
  const topicKey = a.topics?.[0] ?? null;
  const item: Item = {
    id: a.id,
    title: a.title,
    source: names.get(a.source_id) ?? a.host,
    minutes: Math.max(1, Math.round((a.word_count ?? 4 * WORDS_PER_MINUTE) / WORDS_PER_MINUTE)),
    topic: topicLabel(topicKey),
    topicKey,
    summary: a.summary ?? "",
    url: a.url,
    host: a.host,
    ...extra,
  };
  articles.set(a.id, item);
  return item;
}

/** One article, for the Reader when it was not loaded by a list (opened from a link or after a restart). */
export async function loadArticle(id: number): Promise<Item> {
  const have = articles.get(id);
  if (have) return have;
  const row = must(await supabase.from("articles").select(ARTICLE).eq("id", id).single()) as ArticleRow;
  const [names, saved] = await Promise.all([sources(), savedIds([id])]);
  return toItem(row, names, { saved: saved.has(id), collection: saved.get(id) ?? null });
}

/** How far each article was read (0..1, 1 = to the end), from the server's reads and this phone's. */
async function progress(ids: number[]): Promise<Map<number, number>> {
  const out = new Map<number, number>();
  if (ids.length) {
    const rows = must(await supabase.from("reads").select("article_id, max_depth").in("article_id", ids)) as
      { article_id: number; max_depth: number }[];
    for (const r of rows) out.set(r.article_id, Math.max(out.get(r.article_id) ?? 0, r.max_depth));
  }
  for (const id of ids) {
    const local = knownDepth(id);
    if (local !== undefined) out.set(id, Math.max(out.get(id) ?? 0, local));
  }
  for (const [id, depth] of out) out.set(id, Math.min(1, depth / END_DEPTH));
  return out;
}

async function savedIds(ids: number[]): Promise<Map<number, string | null>> {
  if (!ids.length) return new Map();
  const rows = must(await supabase.from("saves").select("article_id, collection").in("article_id", ids)) as
    { article_id: number; collection: string | null }[];
  return new Map(rows.map((r) => [r.article_id, r.collection]));
}

type FeedRow = { feed_date: string; position: number; slot: Slot; why: { text?: string } | null; article: ArticleRow | null };

async function cardsFor(dates: string[]): Promise<Item[]> {
  if (!dates.length) return [];
  const rows = must(await supabase.from("feed_items").select(`feed_date, position, slot, why, article:articles(${ARTICLE})`)
    .in("feed_date", dates).order("feed_date", { ascending: false }).order("position")) as unknown as FeedRow[];
  const names = await sources();
  const ids = rows.flatMap((r) => (r.article ? [r.article.id] : []));
  const [read, saved] = await Promise.all([progress(ids), savedIds(ids)]);
  return rows.filter((r) => r.article).map((r) => {
    const a = r.article as ArticleRow;
    const label = r.slot === "backdated" ? (monthYear(a.published_at) ? `From ${monthYear(a.published_at)}` : "From the archive")
      : r.slot === "explore" ? "Something different" : undefined;
    return toItem(a, names, {
      slot: r.slot, feedDate: r.feed_date, position: r.position, why: r.why?.text, label,
      progress: read.get(a.id), saved: saved.has(a.id), collection: saved.get(a.id) ?? null,
    });
  });
}

/** The newest feed days, newest first (today's cards are the first of them). */
async function feedDates(limit: number): Promise<string[]> {
  const rows = must(await supabase.from("feed_items").select("feed_date").order("feed_date", { ascending: false })
    .limit(limit * 10)) as { feed_date: string }[];
  return [...new Set(rows.map((r) => r.feed_date))].slice(0, limit);
}

export type Today = {
  date: string | null;
  cards: Item[];
  hidden: Set<number>; // cleared and never opened
  clearId: string | null;
  leans: string[];
  updatedAt: string | null;
  days: ReadingDay[];
};

export async function loadToday(): Promise<Today> {
  const [dates, runs, days] = await Promise.all([
    feedDates(1),
    supabase.from("runs").select("finished_at").eq("ok", true).order("finished_at", { ascending: false }).limit(1),
    supabase.from("reading_days").select("feed_date, shown, looked, attention, counted").order("feed_date"),
  ]);
  const date = dates[0] ?? null;
  const cards = date ? await cardsFor([date]) : [];
  let hidden = new Set<number>();
  let clearId: string | null = null;
  let leans: string[] = [];
  if (date) {
    const [clears, note] = await Promise.all([
      supabase.from("clears").select("id").eq("feed_date", date).eq("undone", false).limit(1),
      supabase.from("feed_notes").select("leans_toward").eq("feed_date", date).maybeSingle(),
    ]);
    clearId = (must(clears) as { id: string }[])[0]?.id ?? null;
    if (clearId) hidden = new Set(cards.filter((c) => c.progress === undefined && !c.saved).map((c) => c.id));
    leans = (must(note) as { leans_toward: string[] } | null)?.leans_toward ?? [];
  }
  return {
    date, cards, hidden, clearId, leans,
    updatedAt: (must(runs) as { finished_at: string }[])[0]?.finished_at ?? null,
    days: must(days) as ReadingDay[],
  };
}

/** Clear today's unopened cards; returns the clear's id, for Undo. */
export async function clearDay(date: string): Promise<string> {
  const row = must(await supabase.from("clears").insert({ feed_date: date }).select("id").single()) as { id: string };
  return row.id;
}

export async function undoClear(id: string): Promise<void> {
  must(await supabase.from("clears").update({ undone: true }).eq("id", id));
}

export type PastDay = { date: string; cards: Item[]; day?: ReadingDay };

/** The 7 feed days before today's, newest first, with how each counted for the streak. */
export async function loadPast(): Promise<PastDay[]> {
  const dates = (await feedDates(8)).slice(1);
  const [cards, days] = await Promise.all([
    cardsFor(dates),
    supabase.from("reading_days").select("feed_date, shown, looked, attention, counted").in("feed_date", dates),
  ]);
  const byDate = new Map((must(days) as ReadingDay[]).map((d) => [d.feed_date, d]));
  return dates.map((date) => ({ date, cards: cards.filter((c) => c.feedDate === date), day: byDate.get(date) }));
}

type SaveRow = { article_id: number; saved_at: string; collection: string | null; article: ArticleRow | null };

export async function loadSaved(): Promise<Item[]> {
  const rows = must(await supabase.from("saves").select(`article_id, saved_at, collection, article:articles(${ARTICLE})`)
    .order("saved_at", { ascending: false })) as unknown as SaveRow[];
  const names = await sources();
  const ids = rows.flatMap((r) => (r.article ? [r.article.id] : []));
  const read = await progress(ids);
  return rows.filter((r) => r.article).map((r) => toItem(r.article as ArticleRow, names, {
    saved: true, savedAt: r.saved_at, collection: r.collection, progress: read.get(r.article_id),
  }));
}

export async function setSaved(articleId: number, saved: boolean): Promise<void> {
  if (saved) must(await supabase.from("saves").upsert({ article_id: articleId }, { onConflict: "reader_id,article_id", ignoreDuplicates: true }));
  else must(await supabase.from("saves").delete().eq("article_id", articleId));
  const item = articles.get(articleId);
  if (item) articles.set(articleId, { ...item, saved, collection: saved ? item.collection : null });
}

/** File a save in a collection (null: none). Names are trimmed; 1 to 40 characters. */
export async function setCollection(articleId: number, collection: string | null): Promise<void> {
  must(await supabase.from("saves").update({ collection }).eq("article_id", articleId));
}

export async function renameCollection(from: string, to: string): Promise<void> {
  must(await supabase.from("saves").update({ collection: to }).eq("collection", from));
}

export function cleanCollection(name: string): string | null {
  const trimmed = name.trim().replace(/\s+/g, " ");
  return trimmed.length >= 1 && trimmed.length <= 40 ? trimmed : null;
}

export type Learned = { topics: string[]; sources: string[]; length: string | null; saved: number; snapshot: { id: number; takenAt: string } | null };

const LENGTHS: Record<string, string> = { "<5 min": "short reads", "5-15 min": "reads of 5 to 15 minutes", ">15 min": "long reads" }; // taste.length_band

/** What Memex has learned, in words, for Settings: the counters with the best means, with enough behind them, and how
 * many saved articles guide new picks. */
export async function loadLearned(): Promise<Learned> {
  const [arms, snaps, names, kept] = await Promise.all([
    supabase.from("taste_arms").select("kind, key, alpha, beta"),
    supabase.from("taste_snapshots").select("id, taken_at").gte("taken_at", new Date(Date.now() - 7 * 864e5).toISOString())
      .order("taken_at", { ascending: false }).limit(1),
    sources(),
    supabase.from("saves").select("article_id", { count: "exact", head: true }),
  ]);
  if (kept.error) throw new Error(kept.error.message);
  const rows = must(arms) as { kind: string; key: string; alpha: number; beta: number }[];
  const best = (kind: string, n: number) => rows.filter((r) => r.kind === kind && r.alpha + r.beta >= 3)
    .map((r) => ({ key: r.key, mean: r.alpha / (r.alpha + r.beta) })).filter((r) => r.mean > 0.55)
    .sort((a, b) => b.mean - a.mean).slice(0, n).map((r) => r.key);
  const snap = (must(snaps) as { id: number; taken_at: string }[])[0];
  return {
    topics: best("topic", 3).map(topicLabel),
    sources: best("source", 3).map((k) => names.get(k) ?? k),
    length: LENGTHS[best("length", 1)[0] ?? ""] ?? null,
    saved: kept.count ?? 0,
    snapshot: snap ? { id: snap.id, takenAt: snap.taken_at } : null,
  };
}

export async function resetTaste(mode: "scratch" | "seed"): Promise<void> {
  must(await supabase.rpc("reset_taste", { mode }));
}

export async function restoreTaste(snapshotId: number): Promise<void> {
  must(await supabase.rpc("restore_taste", { snapshot_id: snapshotId }));
}

export async function deleteMyData(): Promise<void> {
  must(await supabase.rpc("delete_my_data"));
}

/** The reminder time kept on the server (readers.notify_at), as "HH:MM". */
export async function loadNotifyAt(): Promise<string> {
  const row = must(await supabase.from("readers").select("notify_at").single()) as { notify_at: string };
  return row.notify_at.slice(0, 5);
}

export async function setNotifyAt(time: string): Promise<void> {
  must(await supabase.from("readers").update({ notify_at: time }).not("id", "is", null));
}
