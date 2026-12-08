// Opening an article in the Reader, from Today, Saved and Past days.
import { router } from "expo-router";

export function openArticle(id: number) {
  router.push({ pathname: "/read/[id]", params: { id: String(id) } });
}
