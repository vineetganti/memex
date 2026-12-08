// The docs check, run by CI (.github/workflows/ci.yml, the `docs` job) and by hand: `node scripts/check-docs.mjs` from
// the repository root. The owner works on the Mac without the assistant that built Memex, so the guides must stay true.
// It fails when:
//   - a guide links to a file, or a heading in another guide, that does not exist;
//   - a guide names a repository path in `code` that does not exist (generated and git-ignored paths are allowed);
//   - a guide names an `npm run` script that app/package.json lacks, or a `memex` command that cli.py lacks;
//   - a source file does not open with a comment saying what it does (docs/CODE-MAP.md relies on them).
// Node only, no packages, so it runs the same on Windows and macOS.
import { execFileSync } from "node:child_process";
import { existsSync, readFileSync, statSync } from "node:fs";
import { dirname, join, normalize } from "node:path";
import { fileURLToPath } from "node:url";

const root = join(dirname(fileURLToPath(import.meta.url)), "..");
const tracked = execFileSync("git", ["ls-files"], { cwd: root, encoding: "utf8" }).split("\n").filter(Boolean);
const problems = [];
const say = (file, msg) => problems.push(`${file}: ${msg}`);

// The guides: every Markdown file in the repository, except fixtures.
const guides = tracked.filter((f) => f.endsWith(".md") && !f.includes("/fixtures/"));

// Paths that a guide may name although they are not in the repository: generated, git-ignored or on the phone.
const OLD_PATHS = new Set(["pipeline/docs/sources.md"]);
const ALLOWED = [/^(app\/)?ios\//, /^(app\/)?android\//, /(^|\/)\.env$/, /(^|\/)data\//, /node_modules/, /(^|\/)dist\//,
  /(^|\/)\.venv\//, /Expo\.plist$/, /Memex\.xcworkspace$/, /\.xcodeproj$/];

function githubSlug(heading) {
  return heading.trim().toLowerCase().replace(/`/g, "").replace(/[^\p{L}\p{N} _-]/gu, "").replace(/ /g, "-");
}

const slugCache = new Map();
function slugsOf(file) {
  if (!slugCache.has(file)) {
    const seen = new Map();
    const slugs = new Set();
    let fenced = false;
    for (const line of readFileSync(join(root, file), "utf8").split("\n")) {
      if (/^\s*(```|~~~)/.test(line)) fenced = !fenced;
      const m = !fenced && /^#{1,6}\s+(.*)$/.exec(line);
      if (!m) continue;
      const base = githubSlug(m[1]);
      const n = seen.get(base) ?? 0;
      seen.set(base, n + 1);
      slugs.add(n ? `${base}-${n}` : base);
    }
    slugCache.set(file, slugs);
  }
  return slugCache.get(file);
}

const exists = (p) => existsSync(join(root, p));

// The commands that exist.
const npmScripts = new Set(Object.keys(JSON.parse(readFileSync(join(root, "app/package.json"), "utf8")).scripts ?? {}));
const cli = readFileSync(join(root, "pipeline/src/memex/cli.py"), "utf8");
const memexCommands = new Set([...cli.matchAll(/add_parser\(\s*"([a-z-]+)"/g)].map((m) => m[1]));
const sourcesActions = new Set((/"action",\s*choices=\[([^\]]*)\]/.exec(cli)?.[1] ?? "").match(/[a-z]+/g) ?? []);

for (const guide of guides) {
  const text = readFileSync(join(root, guide), "utf8");
  const dir = dirname(guide);
  // Code (fenced blocks and inline spans) for the path and command checks; the rest for links.
  const blocks = [...text.matchAll(/^\s*(```|~~~)[^\n]*\n([\s\S]*?)^\s*\1/gm)].map((m) => m[2]);
  const prose = text.replace(/^\s*(```|~~~)[^\n]*\n[\s\S]*?^\s*\1/gm, "");
  const spans = [...prose.matchAll(/`([^`\n]+)`/g)].map((m) => m[1]);

  // 1. Links: [text](target), with one level of parentheses allowed inside the target, such as (tabs).
  for (const m of prose.matchAll(/\]\(((?:[^()\s]|\([^()\s]*\))+)\)/g)) {
    const target = m[1];
    if (/^[a-z]+:/i.test(target)) continue; // https:, mailto:, exp:
    const [path, anchor] = target.split("#");
    const file = path ? normalize(join(dir, decodeURI(path))).replace(/\\/g, "/") : guide;
    if (path && !exists(file)) {
      say(guide, `links to ${target}, which does not exist`);
      continue;
    }
    if (anchor && file.endsWith(".md") && !slugsOf(file).has(anchor)) say(guide, `links to #${anchor} in ${file}, which has no such heading`);
  }

  // 2. Paths in code spans: a token with a slash and a file extension or a trailing slash, resolved from the places
  //    guides write paths from (the repository root, the guide's folder, and the two halves' source roots).
  //    Only a token whose first folder exists from one of those places counts as a path, so model names
  //    (BAAI/bge-small-en-v1.5) and web addresses without a scheme are left alone. pipeline/docs/sources.md is research
  //    notes that name the old website's files, so only its links are checked.
  const bases = ["", dir, "pipeline", "pipeline/src/memex", "app", "app/src", "app/src/app"];
  if (OLD_PATHS.has(guide)) spans.length = 0;
  for (const span of spans) {
    for (const token of span.split(/\s+/)) {
      let p = token.replace(/^["'[]+|["',.:;\]]+$/g, "");
      if (p.startsWith("(") && !p.includes(")")) p = p.slice(1);
      if (p.endsWith(")") && !p.includes("(")) p = p.slice(0, -1);
      if (!p.includes("/") || /[<>*{}$…]|:\/\/|^[/@~.]{1,2}\/?$|^@|^\//.test(p)) continue;
      if (!/\.[a-z0-9]+$/i.test(p) && !p.endsWith("/")) continue;
      if (ALLOWED.some((re) => re.test(p))) continue;
      const clean = p.replace(/^\.\//, "");
      const first = clean.split("/")[0];
      if (!bases.some((b) => exists(join(b, first)))) continue;
      const found = bases.some((b) => {
        const full = normalize(join(b, clean)).replace(/\\/g, "/");
        return exists(full) || (clean.endsWith("/") && exists(full.replace(/\/$/, "")) && statSync(join(root, full)).isDirectory());
      });
      if (!found) say(guide, `names \`${p}\`, which is not in the repository`);
    }
  }

  // 3. Commands, in code only.
  for (const code of [...spans, ...blocks]) {
    for (const m of code.matchAll(/\bnpm run ([\w:-]+)/g)) {
      if (!npmScripts.has(m[1])) say(guide, `names \`npm run ${m[1]}\`, which app/package.json does not have`);
    }
    for (const m of code.matchAll(/(?:^|[\s`])memex ([a-z-]+)(?: ([a-z|]+))?/gm)) {
      if (!memexCommands.has(m[1])) say(guide, `names \`memex ${m[1]}\`, which pipeline/src/memex/cli.py does not have`);
      else if (m[1] === "sources" && m[2]) {
        for (const action of m[2].split("|")) {
          if (!sourcesActions.has(action)) say(guide, `names \`memex sources ${action}\`, which cli.py does not have`);
        }
      }
    }
  }
}

// 4. Every source file opens with a comment.
const SOURCE = /^(pipeline\/(src|tests|evals|scripts)\/|app\/(src|scripts|plugins)\/|app\/app\.config\.ts$|supabase\/migrations\/|\.github\/workflows\/|scripts\/)/;
const OPENS = { py: /^(#!.*\n)?\s*("""|#)/, ts: /^\s*(\/\/|\/\*)/, sql: /^\s*--/, yml: /^\s*#/ };
OPENS.tsx = OPENS.js = OPENS.mjs = OPENS.ts;
OPENS.yaml = OPENS.yml;
for (const file of tracked) {
  const ext = file.split(".").pop();
  if (!SOURCE.test(file) || !OPENS[ext] || file.includes("/fixtures/")) continue;
  const text = readFileSync(join(root, file), "utf8");
  if (!text.trim()) continue; // an empty __init__.py
  if (!OPENS[ext].test(text)) say(file, "does not open with a comment saying what it does");
}

if (problems.length) {
  console.error(`The docs check found ${problems.length} problem(s):\n` + problems.map((p) => `  ${p}`).join("\n"));
  process.exit(1);
}
console.log(`Docs check passed: ${guides.length} guides, every link, path and command found; every source file opens with a comment.`);
