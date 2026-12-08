// The root of the app: loads the fonts, the saved theme and the saved session while the splash screen shows, then wraps
// every screen in the theme. Signed out, only Sign in is reachable; signed in, everything else. Screens live next to
// this file (expo-router: one file per route).
import { useFonts } from "expo-font";
import { Stack } from "expo-router";
import * as SplashScreen from "expo-splash-screen";
import { StatusBar } from "expo-status-bar";
import * as SystemUI from "expo-system-ui";
import { useCallback, useEffect, useState } from "react";
import { SafeAreaProvider } from "react-native-safe-area-context";

import { loadTheme, saveTheme, type ThemePref } from "@/lib/prefs";
import { loadNotifyAt } from "@/lib/data";
import { startSending } from "@/lib/events";
import { restoreReminder } from "@/lib/notify";
import { SessionProvider, useSession } from "@/lib/session";
import { type Mode, ThemeProvider, useTheme } from "@/theme/ThemeProvider";
import type { SchemeName } from "@/theme/schemes";
import { FONT_FILES } from "@/theme/type";

SplashScreen.preventAutoHideAsync();

export default function RootLayout() {
  const [fontsLoaded, fontError] = useFonts(FONT_FILES);
  const [pref, setPref] = useState<ThemePref | null | undefined>(undefined); // undefined: not read yet

  useEffect(() => {
    loadTheme().then(setPref);
  }, []);

  const ready = (fontsLoaded || fontError !== null) && pref !== undefined;
  useEffect(() => {
    if (ready) SplashScreen.hideAsync();
  }, [ready]);

  const onChange = useCallback((scheme: SchemeName, mode: Mode) => {
    setPref({ scheme, mode });
    saveTheme({ scheme, mode });
  }, []);

  if (!ready) return null;
  return (
    <SafeAreaProvider>
      <ThemeProvider scheme={pref?.scheme} mode={pref?.mode} fontsLoaded={fontsLoaded} onChange={onChange}>
        <SessionProvider>
          <Screens />
        </SessionProvider>
      </ThemeProvider>
    </SafeAreaProvider>
  );
}

function Screens() {
  const { colors, dark } = useTheme();
  const session = useSession();
  useEffect(() => {
    if (!session) return;
    startSending(); // the reading queue (lib/events.ts) sends only when signed in
    loadNotifyAt().then(restoreReminder).catch(() => {}); // offline: the reminder already scheduled stays
  }, [session]);
  useEffect(() => {
    SystemUI.setBackgroundColorAsync(colors.paper); // behind the screens, seen during transitions
  }, [colors.paper]);
  if (session === undefined) return null; // still reading the saved session: the splash screen is gone, paper shows
  return (
    <>
      <StatusBar style={dark ? "light" : "dark"} />
      <Stack screenOptions={{ headerShown: false, contentStyle: { backgroundColor: colors.paper } }}>
        <Stack.Protected guard={session !== null}>
          <Stack.Screen name="(tabs)" />
          <Stack.Screen name="read/[id]" options={{ gestureEnabled: true }} />
          <Stack.Screen name="theme" options={{ presentation: "modal" }} />
        </Stack.Protected>
        <Stack.Protected guard={session === null}>
          <Stack.Screen name="sign-in" />
        </Stack.Protected>
      </Stack>
    </>
  );
}
