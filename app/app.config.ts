// The app's native settings: name, bundle id, icons, splash screen, plugins. `npx expo prebuild` turns this file into
// the ios/ project that Xcode opens (ios/ is generated, never committed), so native changes go here, never in Xcode.
// Read by Expo CLI, prebuild and EAS. docs/HANDOVER.md has the steps on the Mac.
import type { ExpoConfig } from "expo/config";

// The Expo project (expo.dev) that EAS Update publishes to. Not a secret.
const projectId = "8bcf3b2a-a230-4ddf-8b5a-56e1f56d9016";

// Expo Go opens published updates whose runtime version names its SDK ("exposdk:58.0.0"), so until the app is built
// in Xcode the runtime version follows the installed expo package. The Xcode build switches to { policy: "appVersion" }
// (docs/HANDOVER.md), so its updates match the app version instead.
const sdkMajor = (require("expo/package.json") as { version: string }).version.split(".")[0];

// Xcode's free Personal Team needs a bundle id no one else uses: set IOS_BUNDLE_ID in .env (com.<you>.memex).
const bundleId = process.env.IOS_BUNDLE_ID?.trim() || "com.vineetganti.memex"; // an empty value counts as unset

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
    // Removes the push entitlement expo-notifications adds. Listed before it on purpose: entitlement mods run in reverse
    // order, so this one runs after expo-notifications' (checked with `npx expo config --type introspect`).
    "./plugins/withoutPushEntitlement.js",
    ["expo-notifications", { enableBackgroundRemoteNotifications: false }], // local notifications only (src/lib/notify.ts)
  ],
  runtimeVersion: `exposdk:${sdkMajor}.0.0`,
  // The channel header tells EAS Update which channel a build made in Xcode follows; prebuild writes it into
  // ios/Expo.plist. Expo Go ignores it (the update link names the channel instead).
  updates: { url: `https://u.expo.dev/${projectId}`, requestHeaders: { "expo-channel-name": "production" } },
  extra: { eas: { projectId } },
  experiments: {
    typedRoutes: true,
  },
};

export default config;
