// The app's native settings: name, bundle id, icons, splash screen, plugins. `npx expo prebuild` turns this file into
// the ios/ project that Xcode opens (ios/ is generated, never committed), so native changes go here, never in Xcode.
// Read by Expo CLI, prebuild and EAS. docs/HANDOVER.md has the steps on the Mac.
import type { ExpoConfig } from "expo/config";

// Xcode's free Personal Team needs a bundle id no one else uses: set IOS_BUNDLE_ID in .env (com.<you>.memex).
const bundleId = process.env.IOS_BUNDLE_ID ?? "com.vineetganti.memex";

const config: ExpoConfig = {
  name: "Memex",
  slug: "memex",
  scheme: "memex",
  version: "0.1.0",
  orientation: "portrait",
  icon: "./assets/icon.png",
  userInterfaceStyle: "automatic", // light and dark follow the phone, unless Settings picks one
  ios: {
    supportsTablet: false,
    bundleIdentifier: bundleId,
  },
  android: {
    package: bundleId,
    adaptiveIcon: {
      backgroundColor: "#f3f5f8",
      foregroundImage: "./assets/android-icon-foreground.png",
      backgroundImage: "./assets/android-icon-background.png",
      monochromeImage: "./assets/android-icon-monochrome.png",
    },
    predictiveBackGestureEnabled: false,
  },
  web: {
    favicon: "./assets/favicon.png",
  },
  plugins: [
    "expo-router",
    "expo-font",
    [
      "expo-splash-screen",
      {
        image: "./assets/splash-icon.png",
        imageWidth: 160,
        backgroundColor: "#f3f5f8", // the default scheme's paper (Slate & Teal), light and dark
        dark: { backgroundColor: "#0f1419" },
      },
    ],
    "expo-system-ui",
  ],
  experiments: {
    typedRoutes: true,
  },
};

export default config;
