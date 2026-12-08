// The current scheme and light/dark mode for every screen. Mode "system" follows the phone. useTheme() gives the
// colour tokens (schemes.ts) and font families (type.ts). Wrapped around the app in app/_layout.tsx; the choice is
// kept on the phone (lib/prefs.ts) and, once signed in, in readers.theme.
import { createContext, type ReactNode, useContext, useMemo } from "react";
import { useColorScheme } from "react-native";

import { DEFAULT_SCHEME, SCHEMES, type SchemeName, type Tokens } from "./schemes";
import { type Families, families } from "./type";

export type Mode = "system" | "light" | "dark";

type Theme = {
  scheme: SchemeName;
  mode: Mode;
  dark: boolean;
  colors: Tokens;
  fonts: Families;
  setScheme: (scheme: SchemeName) => void;
  setMode: (mode: Mode) => void;
};

const ThemeContext = createContext<Theme | null>(null);

export function ThemeProvider(props: {
  scheme?: SchemeName;
  mode?: Mode;
  fontsLoaded: boolean;
  onChange: (scheme: SchemeName, mode: Mode) => void;
  children: ReactNode;
}) {
  const system = useColorScheme();
  const scheme = props.scheme ?? DEFAULT_SCHEME;
  const mode = props.mode ?? "system";
  const dark = mode === "dark" || (mode === "system" && system === "dark");
  const { onChange, fontsLoaded } = props;
  const value = useMemo<Theme>(
    () => ({
      scheme,
      mode,
      dark,
      colors: SCHEMES[scheme][dark ? "dark" : "light"],
      fonts: families(fontsLoaded),
      setScheme: (next) => onChange(next, mode),
      setMode: (next) => onChange(scheme, next),
    }),
    [scheme, mode, dark, fontsLoaded, onChange],
  );
  return <ThemeContext.Provider value={value}>{props.children}</ThemeContext.Provider>;
}

export function useTheme(): Theme {
  const theme = useContext(ThemeContext);
  if (!theme) throw new Error("useTheme() needs a ThemeProvider above it (app/_layout.tsx)");
  return theme;
}
