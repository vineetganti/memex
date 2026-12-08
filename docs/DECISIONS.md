# Decisions

Why Memex is built the way it is. Read the entry before changing what it covers: each says what was chosen, why, and
what would change the choice.

## Product

**Personal use only.** Memex serves one reader, its owner. That keeps grading on the owner's own Claude subscription, keeps Memex view fair to publishers (below), and makes Auth one user made by hand. *Would
change if* the app ever serves others: grading moves to the API (one class, the `LLMBackend` seam in
[`summarize/backend.py`](../pipeline/src/memex/summarize/backend.py)), and Memex view needs a second look.

**Strictly 10 articles a day: 6 fresh, 3 back-dated, 1 explore.** A fixed, small number makes each card count and
gives the learning a clean signal: every card is a choice the reader saw. Back-dated slots let old classics compete on
fit alone. The explore slot is the control: personal picks should be read more deeply than it is. Clear hides cards
but never brings replacements, or the limit would mean nothing.

**Learn only from reading, never from ratings.** The old pipeline asked for ratings and got them inconsistently.
Active time and scroll depth come for free. A card scores `c = min(time share, depth)`, so a phone left open (time
without depth) or a flick to the bottom (depth without time) does not count as reading.
[`HOW-IT-LEARNS.md`](HOW-IT-LEARNS.md) has the table.

**No sources to maintain.** Seed sources, hubs and discovery fill the pool; a weekly review retires quiet or blocked
discovered sources. A source that refuses requests (403, 429, a captcha, robots.txt) is parked, never worked around.

**Reset rebuilds from a timestamp.** The profile is worked out from scratch every morning from every signal since
`readers.taste_reset_at`. Reset and Restore only move that time (with a snapshot for 7 days), so no signal is counted
twice and nothing can drift.

**Saved articles guide fresh picks, and outlast Reset.** Up to 3 points from what is still saved give fresh cards
like them a head start (weight 0.15, measured: 0.10 was too weak, 0.20 took cards from the topic being read). A reset
forgets reading, not what the reader chose to keep; unsaving an article removes its pull.

**The streak has fixed bars.** A day counts when every card gets a fair look and the day's attention reaches 60%,
with time measured at the reader's own pace. Bars that adapted to the reader would drift down and could be gamed. A
database trigger refuses impossible readings from the phone.

## The pipeline

**Claude through the subscription, `claude -p`, not the API.** No extra cost. The backend is locked down because
articles are untrusted input: no tools, no settings files, no MCP, a JSON schema for the output, and Pydantic checks.
`ANTHROPIC_API_KEY` is removed from the environment so it can never bill the API by accident. In CI it signs in with a
one-year token from `claude setup-token`.

**Haiku grades.** The model eval on the owner's 94 rated articles gave the same quality AUC for Haiku and Sonnet (0.66
each), and the rule set beforehand said to take Haiku when its AUC is within 0.05 of Sonnet's
([`evals/README.md`](../pipeline/evals/README.md)).

**At most 60 calls a day, shared in turns.** The subscription's usage is shared with everything else the owner does.
Feeds take one call each per round and sources take turns within a feed, so 54 engineering blogs cannot crowd out a
few markets sources. A 401, 403 or 429 stops grading for the day instead of failing 60 times.

**Free checks before Claude.** A small local embedding model (bge-small, CPU) drops headlines outside the owner's
domains and near-duplicates before any fetch or call. Its thresholds were measured on 890 labelled headlines (AUC 0.83;
keeps 97% in-domain).

**Article text is never stored.** Only the title, the summary, the grade and two vectors. The reader opens the
publisher's own page.

**Postgres on Supabase, through the Session pooler.** One database for the job and the app, with Auth and row-level
security included, on a free plan. The direct connection is IPv6 only and GitHub's runners are not, so the job uses the
pooler.

**The job runs on GitHub Actions.** Free for a public repository, a cron schedule, secrets. A keep-alive covers the
60-day rule. If a run fails, the app shows the last good day.

## The app

**Expo with generated native code.** One TypeScript codebase that runs in Expo Go while developing on Windows and in
Xcode on a Mac. `ios/` is generated from `app.config.ts` by prebuild and never committed, so there is one place for
native settings and nothing to merge.

**A WebView, not Safari View Controller.** Safari View Controller hides scroll position and time from the app, which
are the only signals Memex learns from. A small script in the page reports scroll and touches, never the page's
content.

**Memex view: the article in the app's colours, on the phone only.** Mozilla's Readability (Apache-2.0) lays out the
page after the original has loaded from the publisher, so their images load from their site and the visit is theirs.
Rules kept: personal use only; the site's name above the title and a credit line below; the **Aa** button always shows
the original; paywalls and login walls are never bypassed (too little text falls back to the original); the extracted
text never leaves the phone and is not stored.

**Email and password sign-in.** Supabase's built-in mail cannot send one-time codes without the owner's own SMTP
server, and magic links and Sign in with Apple need capabilities a free Apple ID cannot sign. Sign-ups are off; the
one user is made in the dashboard.

**Local notifications only.** The reminder is scheduled on the phone. Push needs an entitlement a free Personal Team
cannot sign, and a server; a plugin keeps the entitlement out.

**EAS Update for JavaScript changes, through a script.** The phone gets new versions without the PC. `eas update`
with `--environment` (required since SDK 55) does not build the local `.env` in, so the first update had no Supabase
settings; `npm run publish-update` passes them and checks the bundle.

**Runtime version `exposdk:58.0.0`, then `appVersion`.** Expo Go opens only updates labelled with its SDK. The Xcode
build switches to the app-version policy ([`HANDOVER.md`](HANDOVER.md#4-switch-the-update-rule-for-a-built-app)).

**Slate & Teal.** Chosen on the phone from three schemes at the design checkpoint; the other two stay in Settings.
Every scheme passes WCAG contrast in light and dark, checked by a test ([`DESIGN.md`](DESIGN.md)).

## The repository

**Public, as a portfolio project.** So the repo must never hold secrets, private data, personal paths or the owner's
email, including in commit metadata. The daily job's logs are public too, so it prints counts and titles only and
never runs on pull requests.

**Guides that check themselves.** The owner works on the Mac without the assistant that built Memex, so the repository
explains itself, and [`scripts/check-docs.mjs`](../scripts/check-docs.mjs) fails CI when a guide names a missing file
or command, or a source file lacks its opening comment.
