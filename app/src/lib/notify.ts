// The daily reminder: one local notification a day at the reader's time (readers.notify_at, 07:30 unless changed). It
// is scheduled on the phone, so no push server is involved and the app needs no push entitlement
// (plugins/withoutPushEntitlement.js). It fires whether or not the morning run worked; Today then shows the last good
// day's cards with their "Updated" time. On or off is kept on the phone. Used by app/_layout.tsx, Today and Settings.
import AsyncStorage from "@react-native-async-storage/async-storage";
import * as Notifications from "expo-notifications";

const ID = "memex-daily";
const KEY = "memex.reminder"; // "on" | "off" | missing (never asked)

export const TIMES = ["06:30", "07:30", "08:30", "12:30", "18:30", "21:00"] as const;

Notifications.setNotificationHandler({
  handleNotification: async () => ({ shouldShowBanner: true, shouldShowList: true, shouldPlaySound: false, shouldSetBadge: false }),
});

export type Reminder = "on" | "off" | "unasked";

export async function reminderState(): Promise<Reminder> {
  const v = await AsyncStorage.getItem(KEY).catch(() => null);
  return v === "on" || v === "off" ? v : "unasked";
}

/** "07:30:00" or "07:30" → "07:30". */
export function hhmm(time: string): string {
  return time.slice(0, 5);
}

async function allowed(ask: boolean): Promise<boolean> {
  const now = await Notifications.getPermissionsAsync();
  if (now.granted) return true;
  if (!ask || !now.canAskAgain) return false;
  return (await Notifications.requestPermissionsAsync({ ios: { allowAlert: true, allowSound: false, allowBadge: false } })).granted;
}

/** Turn the reminder on at `time` (asking for permission if needed); false if notifications are not allowed. */
export async function remindAt(time: string, ask = true): Promise<boolean> {
  await Notifications.cancelScheduledNotificationAsync(ID).catch(() => {});
  if (!(await allowed(ask))) return false;
  const [hour, minute] = hhmm(time).split(":").map(Number);
  await Notifications.scheduleNotificationAsync({
    identifier: ID,
    content: { title: "Memex", body: "Today's 10 are ready." },
    trigger: { type: Notifications.SchedulableTriggerInputTypes.DAILY, hour, minute },
  });
  await AsyncStorage.setItem(KEY, "on");
  return true;
}

export async function reminderOff(): Promise<void> {
  await Notifications.cancelScheduledNotificationAsync(ID).catch(() => {});
  await AsyncStorage.setItem(KEY, "off");
}

/** At start: if the reminder is on, schedule it again at the saved time (without asking for permission). */
export async function restoreReminder(time: string): Promise<void> {
  if ((await reminderState()) === "on") await remindAt(time, false);
}
