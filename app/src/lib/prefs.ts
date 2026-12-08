// Small settings kept on the phone (AsyncStorage): the colour scheme and light/dark mode. Read once at start by
// app/_layout.tsx and written when Settings or the Theme preview changes them.
import AsyncStorage from "@react-native-async-storage/async-storage";

import type { Mode } from "@/theme/ThemeProvider";
import { SCHEMES, type SchemeName } from "@/theme/schemes";

const KEY = "memex.theme";

export type ThemePref = { scheme: SchemeName; mode: Mode };

export async function loadTheme(): Promise<ThemePref | null> {
  try {
    const raw = await AsyncStorage.getItem(KEY);
    if (!raw) return null;
    const value = JSON.parse(raw) as Partial<ThemePref>;
    if (!value.scheme || !(value.scheme in SCHEMES)) return null;
    const mode = value.mode === "light" || value.mode === "dark" ? value.mode : "system";
    return { scheme: value.scheme, mode };
  } catch {
    return null; // unreadable: start from the defaults
  }
}

export async function saveTheme(pref: ThemePref): Promise<void> {
  await AsyncStorage.setItem(KEY, JSON.stringify(pref));
}
