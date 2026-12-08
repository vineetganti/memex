// Publishes the app's JavaScript to EAS Update (channel and branch "production"), so the phone opens the newest
// version without this computer: `npm run publish-update`, or `npm run publish-update -- "what changed"`. The message
// defaults to the last commit's subject. Node, not a shell script, so it runs the same on Windows and macOS.
//
// The Supabase URL and publishable key come from app/.env. `eas update --environment production` does not build the
// local .env into the update, so this script reads app/.env and hands its EXPO_PUBLIC_* values to the build itself,
// then checks that the published bundle really contains them (without printing them).
import { execFileSync, spawnSync } from "node:child_process";
import { existsSync, readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { parseEnv } from "node:util";

const NEEDED = ["EXPO_PUBLIC_SUPABASE_URL", "EXPO_PUBLIC_SUPABASE_KEY"];

const dotenv = existsSync(".env") ? parseEnv(readFileSync(".env", "utf8")) : {};
const publicVars = Object.fromEntries(
  Object.entries({ ...dotenv, ...process.env }).filter(([k, v]) => k.startsWith("EXPO_PUBLIC_") && v?.trim()).map(([k, v]) => [k, v.trim()]),
);
const missing = NEEDED.filter((k) => !publicVars[k]);
if (missing.length) {
  console.error(`Not publishing: ${missing.join(" and ")} missing. Copy .env.example to .env and fill it in.`);
  process.exit(1);
}

const message = process.argv[2] ?? execFileSync("git", ["log", "-1", "--pretty=%s"], { encoding: "utf8" }).trim();
const args = ["eas-cli@latest", "update", "--branch", "production", "--environment", "production", "--platform", "ios",
  "--message", process.platform === "win32" ? JSON.stringify(message) : message, "--non-interactive"];
const result = spawnSync("npx", args, {
  stdio: "inherit",
  shell: process.platform === "win32",
  env: { ...process.env, ...publicVars },
});
if (result.status !== 0) process.exit(result.status ?? 1);

// The check: every needed value is inside the bundle that was just uploaded.
const dir = join("dist", "_expo", "static", "js", "ios");
const bundles = existsSync(dir) ? readdirSync(dir).filter((f) => f.endsWith(".hbc") || f.endsWith(".js")) : [];
const ok = bundles.length > 0 && bundles.every((f) => {
  const bytes = readFileSync(join(dir, f));
  return NEEDED.every((k) => bytes.includes(Buffer.from(publicVars[k])));
});
if (!ok) {
  console.error("Published, but the bundle does not contain the Supabase settings from .env. The app will say it has none.");
  process.exit(1);
}
console.log("Checked: the published bundle contains the Supabase URL and key from .env.");
