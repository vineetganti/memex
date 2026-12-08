// The root of the app: loads the fonts and the saved theme while the splash screen shows, then wraps every screen in
// the theme. Screens live next to this file (expo-router: one file per route).
import { useFonts } from "expo-font";
import { Stack } from "expo-router";
import * as SplashScreen from "expo-splash-screen";
import { StatusBar } from "expo-status-bar";
import * as SystemUI from "expo-system-ui";
import { useCallback, useEffect, useState } from "react";
import { SafeAreaProvider } from "react-native-safe-area-context";

import { loadTheme, saveTheme, type ThemePref } from "@/lib/prefs";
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
        <Screens />
      </ThemeProvider>
    </SafeAreaProvider>
  );
}

function Screens() {
  const { colors, dark } = useTheme();
  useEffect(() => {
    SystemUI.setBackgroundColorAsync(colors.paper); // behind the screens, seen during transitions
  }, [colors.paper]);
  return (
    <>
      <StatusBar style={dark ? "light" : "dark"} />
      <Stack screenOptions={{ headerShown: false, contentStyle: { backgroundColor: colors.paper } }} />
    </>
  );
}
