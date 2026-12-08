// The queue of what the phone records (reads, impressions), sent to Supabase every 30 s and when the app goes to the
// background. Each row has an id made on the phone, so sending it twice is harmless (an upsert). The queue is kept on
// the phone (AsyncStorage), so nothing is lost offline. A row the database refuses (supabase/migrations/
// 20261208180000_streak.sql: check_read) is dropped rather than retried for ever. Started by app/_layout.tsx; written
// by the Reader (app/read/[id].tsx) and Today.
import AsyncStorage from "@react-native-async-storage/async-storage";
import * as Crypto from "expo-crypto";
import { AppState } from "react-native";

import { supabase } from "./supabase";

type Table = "reads" | "impressions";
type Row = { id: string } & Record<string, unknown>;

const KEY = "memex.queue";
const FLUSH_MS = 30_000;
const REFUSED = new Set(["23514", "42501", "23503"]); // check_read, not allowed, article gone: retrying cannot help

let queue = new Map<string, { table: Table; row: Row }>();
let loaded = false;
let flushing: Promise<void> | null = null;

export function newId(): string {
  return Crypto.randomUUID();
}

async function load() {
  if (loaded) return;
  loaded = true;
  try {
    const raw = await AsyncStorage.getItem(KEY);
    if (raw) {
      const saved = JSON.parse(raw) as [string, { table: Table; row: Row }][];
      for (const [k, v] of saved) if (!queue.has(k)) queue.set(k, v);
    }
  } catch {
    // unreadable: start empty
  }
}

function persist() {
  AsyncStorage.setItem(KEY, JSON.stringify([...queue.entries()])).catch(() => {});
}

/** Queue the latest state of a row; a newer state of the same row replaces the older one. */
export function record(table: Table, row: Row) {
  queue.set(`${table}:${row.id}`, { table, row });
  persist();
}

/** Send what is queued. Safe to call often: one send runs at a time. */
export function flush(): Promise<void> {
  if (!flushing) {
    flushing = (async () => {
      await load();
      for (const table of ["reads", "impressions"] as const) {
        const batch = [...queue.entries()].filter(([, v]) => v.table === table);
        if (batch.length === 0) continue;
        const { error } = await supabase.from(table).upsert(batch.map(([, v]) => v.row), { onConflict: "id" });
        if (error && !REFUSED.has(error.code ?? "")) continue; // offline or a server hiccup: keep for the next send
        if (error && batch.length > 1) {
          // one refused row would block the rest: send them one by one and drop only the refused ones
          for (const [k, v] of batch) {
            const one = await supabase.from(table).upsert(v.row, { onConflict: "id" });
            if ((!one.error || REFUSED.has(one.error.code ?? "")) && queue.get(k) === v) queue.delete(k);
          }
        } else {
          for (const [k, v] of batch) if (queue.get(k) === v) queue.delete(k);
        }
      }
      persist();
    })().finally(() => {
      flushing = null;
    });
  }
  return flushing;
}

let started = false;

/** Send every 30 s and whenever the app leaves the foreground. */
export function startSending() {
  if (started) return;
  started = true;
  load().then(flush);
  setInterval(flush, FLUSH_MS);
  AppState.addEventListener("change", (state) => {
    if (state !== "active") flush();
  });
}

// How far each article was read on this phone, for the cards before the server has the rows.
const localDepth = new Map<number, number>();

export function noteDepth(articleId: number, depth: number) {
  localDepth.set(articleId, Math.max(depth, localDepth.get(articleId) ?? 0));
}

export function knownDepth(articleId: number): number | undefined {
  return localDepth.get(articleId);
}
