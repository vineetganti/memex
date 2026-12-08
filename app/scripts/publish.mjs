// Publishes the app's JavaScript to EAS Update (channel and branch "production"), so the phone opens the newest
// version without this computer: `npm run publish-update`, or `npm run publish-update -- "what changed"`. The message
// defaults to the last commit's subject. EXPO_PUBLIC_* values come from app/.env and are built into the update. Node, not a shell script,
// so it runs the same on Windows and macOS.
import { execFileSync, spawnSync } from "node:child_process";

const message = process.argv[2] ?? execFileSync("git", ["log", "-1", "--pretty=%s"], { encoding: "utf8" }).trim();
const args = ["eas-cli@latest", "update", "--branch", "production", "--environment", "production", "--platform", "ios",
  "--message", message, "--non-interactive"];
const result = spawnSync("npx", args, { stdio: "inherit", shell: process.platform === "win32" });
process.exit(result.status ?? 1);
