// The four tabs once signed in: Today, Saved, Past days and Settings. The Reader and the Theme preview open above them
// (app/_layout.tsx).
import Ionicons from "@expo/vector-icons/Ionicons";
import { Tabs } from "expo-router";
import type { ComponentProps } from "react";

import { useTheme } from "@/theme/ThemeProvider";

type Icon = ComponentProps<typeof Ionicons>["name"];

const TABS: { name: string; title: string; icon: Icon; active: Icon }[] = [
  { name: "index", title: "Today", icon: "newspaper-outline", active: "newspaper" },
  { name: "saved", title: "Saved", icon: "bookmark-outline", active: "bookmark" },
  { name: "past", title: "Past days", icon: "time-outline", active: "time" },
  { name: "settings", title: "Settings", icon: "settings-outline", active: "settings" },
];

export default function TabsLayout() {
  const { colors, fonts } = useTheme();
  return (
    <Tabs
      screenOptions={{
        headerShown: false,
        tabBarActiveTintColor: colors.accent,
        tabBarInactiveTintColor: colors.muted,
        tabBarStyle: { backgroundColor: colors.card, borderTopColor: colors.rule },
        tabBarLabelStyle: { fontFamily: fonts.textBold },
        sceneStyle: { backgroundColor: colors.paper },
      }}
    >
      {TABS.map((t) => (
        <Tabs.Screen
          key={t.name}
          name={t.name}
          options={{
            title: t.title,
            tabBarIcon: ({ color, focused, size }) => <Ionicons name={focused ? t.active : t.icon} size={size} color={String(color)} />,
          }}
        />
      ))}
    </Tabs>
  );
}
