# Memex handoff: where things stand on 2026-12-09

Paste or attach this file at the start of a Claude Code session opened in `<repo>`.
The full plan is in `PLAN.md` next to this file. The whole conversation (user messages, Claude's replies, one line per tool call, and the context summaries) is in `memex-chat-history.md`. Search that file when you need a detail this summary leaves out.

## What Memex is
- A personal iPhone app, kept as a portfolio project in the **public** repo `github.com/vineetganti/memex` (local copy `<repo>`).
- `pipeline/` is Python (CLI `memex`). A GitHub Actions job (`daily.yml`, 23:30 UTC) grades new articles with `claude -p` on Haiku (`claude-haiku-5-5`, using the setup-token secret), learns from yesterday's reading and picks exactly 10 cards (6 fresh, 3 back-dated, 1 explore).
- `supabase/` holds migrations for Postgres 17 + pgvector, reached through the Session pooler.
- `app/` is Expo SDK 58 (expo-router), shipped to the phone with EAS Update (`npm run publish-update`, channel `production`). It uses the Slate & Teal theme by default.
- `docs/` holds HANDOVER, ARCHITECTURE, CODE-MAP, DECISIONS, TROUBLESHOOTING, HOW-IT-LEARNS, DESIGN and OPERATIONS. `scripts/check-docs.mjs` runs in CI.

## Done
- **Phases 0–4.** Pool, grading, sources, daily job, ranker, Clear/Reset, the app, the Memex reader view, saved memory, a fair reading streak, and email + password sign-in (sign-ups off).
- **Handover docs** (ca43e5d).
- **Word-count backfill** (205f5d4, `pipeline/scripts/backfill_word_counts.py`). 63 of 75 admitted articles now have counts. The other 12 are paper abstracts, PDFs or pages that refused the fetch.
- **Blog series "Building Memex"** (4 parts) and the Memex project card. They're on the portfolio site (my-portfolio commit 2094d4f, live at vineetganti.com/blog/series/building-memex). The memex repo has no blog files. The website-style commit subjects in its history came from `git subtree split` and touch only pipeline files.

## Open
1. **The user sets the `SEC_CONTACT` GitHub secret** (and the same line in `pipeline/.env`). EDGAR has no API key: the SEC only asks for a User-Agent with a name and contact email, at no more than 10 requests per second. Until it's set, EDGAR logs a feed error and sends nothing.
2. **Phase 5.** Two weeks of daily use on the iPhone, then tune the bounce, idle and weight values and the 6/3/1 split, and take README screenshots.
3. **Phase 7.**
   - EAS Simulator build.
   - `npx expo prebuild -p ios --no-install` check: bundle id, and no `aps-environment`.
   - Rehearse the handover on a fresh clone.
   - Tag `v1.0-handover`.
4. **Watch the daily runs.** Park any source that gets HTTP 403 run after run on Actions (bs-markets, flightglobal, rtx are suspects).
5. **Phase 6 (website detach)** is done from the my-portfolio window, not here.
6. **Optional.** Parts 3–4 of the blog still say "4 min" on every card. That could be updated now the counts exist; it's a my-portfolio change.

## Rules that stay in force
- **Nothing private in the public repo, including commit metadata:** no secrets, no private SQLite, no Windows paths, no email.
  - The global git `user.name` is the user's Gmail address. The memex repo has a local `user.name vineetganti` and a no-reply email.
  - Before every push, check `git log --format='%an %cn %ae %ce'`.
- **Never print secrets:** `DATABASE_URL`, the Supabase key or URL, or the setup token. Never use the service_role or secret key. Never print `claude auth status` or raw `claude -p` output in Actions logs (they're public).
- **Never commit** `app/.env` or `.github/modernize/` (a VS Code extension's folder).
- **Don't get around 403s or firewalls.** Park the source instead.
- **Pushing:** commit and push per milestone. Commit messages end with `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`. Force-push is blocked for Claude, so the user runs it.
- **The user's terminal is MSYS2 UCRT64 bash.** Give one-line commands. Anything longer goes in a script file with `set -euo pipefail` and absolute paths, run as `bash <path>`.
- **Postgres tests:** container `memex-test-pg` on 127.0.0.1:55433, `TEST_DATABASE_URL=postgresql://postgres:memex@127.0.0.1:55433/postgres` (226 tests pass).
- **Windows:** Python `write_text` writes CRLF here, so pass `newline="\n"`.
