// The one Supabase client. The URL and the publishable key come from app/.env (EXPO_PUBLIC_*, built into the app: row-
// level security protects the data, not the key). The session is kept on the phone (AsyncStorage) and refreshed while
// the app is in the foreground. Used by lib/session.tsx and every screen that reads or writes data.
import "react-native-url-polyfill/auto";

import AsyncStorage from "@react-native-async-storage/async-storage";
import { createClient } from "@supabase/supabase-js";
import { AppState } from "react-native";

const url = process.env.EXPO_PUBLIC_SUPABASE_URL ?? "";
const key = process.env.EXPO_PUBLIC_SUPABASE_KEY ?? "";

// False until app/.env has both values; the sign-in screen says so instead of failing to connect.
export const configured = url.startsWith("https://") && key.length > 0;

export const supabase = createClient(configured ? url : "https://not-configured.supabase.co", key || "not-configured", {
  auth: { storage: AsyncStorage, autoRefreshToken: true, persistSession: true, detectSessionInUrl: false },
});

AppState.addEventListener("change", (state) => {
  if (state === "active") supabase.auth.startAutoRefresh();
  else supabase.auth.stopAutoRefresh();
});
