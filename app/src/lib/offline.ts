// Reading without a connection. Today's cards are kept on the phone (AsyncStorage) each time they load, and a copy of
// each card's page is kept in the app's cache folder (the system may empty it when space runs low). Offline, Today
// shows the kept cards and the Reader opens the kept page. Pages are kept for 8 days, only on the phone; nothing goes
// to the server. Called by Today (keep, read back) and the Reader (read back).
import AsyncStorage from "@react-native-async-storage/async-storage";
import { Directory, File, Paths } from "expo-file-system";

import { type Item, remember, type Today } from "./data";

const TODAY_KEY = "memex.today";
const MAX_BYTES = 3_000_000; // a page bigger than this is not kept
const KEEP_DAYS = 8;
const TIMEOUT_MS = 20_000;

type Kept = Omit<Today, "hidden"> & { hidden: number[]; keptAt: string };

export async function keepToday(today: Today): Promise<void> {
  const kept: Kept = { ...today, hidden: [...today.hidden], keptAt: new Date().toISOString() };
  await AsyncStorage.setItem(TODAY_KEY, JSON.stringify(kept)).catch(() => {});
}

/** The last cards that loaded, and when; null if none were ever kept. */
export async function keptToday(): Promise<{ today: Today; keptAt: string } | null> {
  try {
    const raw = await AsyncStorage.getItem(TODAY_KEY);
    if (!raw) return null;
    const kept = JSON.parse(raw) as Kept;
    remember(kept.cards);
    return { today: { ...kept, hidden: new Set(kept.hidden) }, keptAt: kept.keptAt };
  } catch {
    return null;
  }
}

function pages(): Directory {
  const dir = new Directory(Paths.cache, "pages");
  if (!dir.exists) dir.create({ intermediates: true });
  return dir;
}

function pageFile(id: number): File {
  return new File(pages(), `${id}.html`);
}

/** The kept copy of an article's page, or null. */
export async function keptPage(id: number): Promise<string | null> {
  try {
    const file = pageFile(id);
    return file.exists ? await file.text() : null;
  } catch {
    return null;
  }
}

async function fetchPage(url: string): Promise<string | null> {
  if (!url.startsWith("https://")) return null;
  const abort = new AbortController();
  const timer = setTimeout(() => abort.abort(), TIMEOUT_MS);
  try {
    const res = await fetch(url, { signal: abort.signal, headers: { Accept: "text/html" } });
    const type = res.headers.get("content-type") ?? "";
    if (!res.ok || !type.includes("text/html")) return null;
    const html = await res.text();
    return html.length <= MAX_BYTES ? html : null;
  } catch {
    return null;
  } finally {
    clearTimeout(timer);
  }
}

let keeping = false;

/** Keep a copy of each card's page not kept yet, one at a time, and drop copies older than KEEP_DAYS. */
export async function keepPages(cards: Item[]): Promise<void> {
  if (keeping) return;
  keeping = true;
  try {
    const cutoff = Date.now() - KEEP_DAYS * 864e5;
    for (const entry of pages().list()) {
      if (entry instanceof File && (entry.modificationTime ?? 0) < cutoff) entry.delete();
    }
    for (const card of cards) {
      const file = pageFile(card.id);
      if (file.exists) continue;
      const html = await fetchPage(card.url);
      if (html) {
        file.create({ overwrite: true });
        await file.write(html);
      }
    }
  } catch {
    // a full disk or a removed cache folder: try again next time
  } finally {
    keeping = false;
  }
}
