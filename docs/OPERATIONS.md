# Running Memex

How the daily job runs, what it needs, and what to do when it stops. The app's side (its Supabase settings, publishing
updates, building on the Mac) is in [`app/README.md`](../app/README.md) and [`HANDOVER.md`](HANDOVER.md).

## The daily job

[`.github/workflows/daily.yml`](../.github/workflows/daily.yml) runs `memex daily` every day at 05:00 IST (23:30 UTC).
GitHub can start a scheduled run some minutes late. The job takes about 5 to 15 minutes: about 2 to read the feeds, and
about 4 seconds for each Claude call, at most 60 calls. What one run does, step by step, is in
[`pipeline/README.md`](../pipeline/README.md#the-daily-job).

Each run adds one row to the `runs` table in Supabase: `ok`, and a `summary` holding the calls made, the articles
admitted and the sources that failed, each with the error's type and HTTP status (`HTTPStatusError 403` means the site
refuses the request, often because it blocks GitHub's servers; `ReadTimeout` means it was slow). A source that fails
with a 403 run after run is parked in `pipeline/src/memex/sources/registry.py`, never worked around. `feed` counts the
readers, the cards picked for each and the cards each learned from ([`HOW-IT-LEARNS.md`](HOW-IT-LEARNS.md)). The
app's "Updated 05:31" line comes from the newest row with `ok = true`.

## Secrets

Set them in GitHub: the repository's **Settings**, then **Secrets and variables**, then **Actions**, then **New
repository secret**.

| Secret | Where it comes from | Needed |
|---|---|---|
| `CLAUDE_CODE_OAUTH_TOKEN` | `claude setup-token`, run once on a computer where you are signed in to Claude Code. It prints a token that lasts one year. | yes |
| `DATABASE_URL` | the Supabase dashboard: **Connect** at the top of the project, then **Session pooler**, with the password filled in | yes |
| `SEC_CONTACT` | a contact the SEC accepts in EDGAR's User-Agent (a name and an email address). It is sent to sec.gov with every EDGAR request. | no: without it EDGAR is skipped and shows as a failed source |

Only `daily.yml` reads these secrets. It runs on the schedule or by hand, never on a pull request. The repository is
public and so are its Actions logs, so the job prints counts, titles and source ids, and never the account behind the
token.

## Running it by hand

- **From GitHub:** the **Actions** tab, then **Daily**, then **Run workflow**. Tick "Dry run" to see what a run would
  grade without calling Claude or writing anything.
- **From a computer** (in `pipeline/`, with `DATABASE_URL` in `pipeline/.env` and Claude Code signed in):
  `memex daily --dry-run`, then `memex daily`.

A missed day needs nothing special: the next run looks at everything from the last 3 days that was not graded yet,
within its usual budget. To catch up sooner, run the workflow by hand. Running it twice in a day spends a second day's budget of calls, but
grades nothing twice.

## When the run fails

A red run in the Actions tab, and an email from GitHub, mean one of these:

| What the log says | Cause | Fix |
|---|---|---|
| `The DATABASE_URL secret is not set` | the secret is missing | add it (see Secrets) |
| `The DATABASE_URL secret is not usable: ...` | the secret holds more than the connection string, for example the `DATABASE_URL=` from a `.env` line | update it with only the part from `postgresql://` on |
| `CLAUDE_CODE_OAUTH_TOKEN is not a setup-token` | the secret holds something else | update it with the `sk-ant-oat01-` token (a line break inside it is fine: the job removes whitespace) |
| `Claude is not ready: Not logged in` | `CLAUDE_CODE_OAUTH_TOKEN` is missing | add it |
| `The run failed: grading stopped, 401: Claude rejected the token` (or 403) | the token is wrong (a piece missing, or a line break or space copied with it), expired or revoked. The `Claude: signed in with oauth_token` line above it does not prove the token works: it only shows that the secret is set | renew it (below), copying the token as one line |
| `The run failed: grading stopped, 429: ... usage limit was reached` | the subscription's usage limit was reached, often by other use the same day | nothing: the next run grades what was missed |
| `The run failed: ... every grading call failed` | each call failed for its own reason, shown in the `model error` lines above | read those lines; a run that fails this way two days running needs a look on a computer |
| `Picking the cards failed: ...` (and an error starting `rank:` in the summary) | a bug or a database problem in the morning's learn-and-pick step; the pool was still graded and stored | run **Daily** again by hand: it grades nothing twice and picks the cards only if today has none; if it repeats, look at the error on a computer |
| `The run failed: no source could be read` | the runner had no network, or the feeds library broke | run it again by hand; if it repeats, run `memex daily --dry-run` on a computer |

In each case the app keeps showing the last good day's cards.

## Renewing the Claude token

The token from `claude setup-token` lasts one year. Write the date you created it here:
**created: 8 December 2026, expires: about 8 December 2027, renew by: 24 November 2027** (two weeks early, so a
missed day is not the first sign).

1. On a computer with Claude Code, signed in to the same account: `claude setup-token`.
2. Copy the token it prints. It is shown only once. It is one long line starting `sk-ant-oat01-`; if the terminal
   wraps it, paste it into a text editor first and join it back into one line with no spaces.
3. In GitHub, open the `CLAUDE_CODE_OAUTH_TOKEN` secret, choose **Update**, paste the token and save.
4. Run **Daily** by hand with "Dry run" unticked, and check that it finishes green.
5. Update the dates above.

## Keeping the schedule on

GitHub turns off a public repository's scheduled workflows after 60 days without a commit.
[`keepalive.yml`](../.github/workflows/keepalive.yml) turns `daily.yml` and itself on again on the 1st of each month.
If the Actions tab ever shows "This scheduled workflow is disabled", choose **Enable workflow** there.

The Supabase free plan pauses a project after a week without use. The daily job uses it every day, so this only
happens if the job has been failing for a week. Restore the project from the Supabase dashboard, then run **Daily** by
hand.

## Tests

[`.github/workflows/ci.yml`](../.github/workflows/ci.yml) runs the pipeline's tests on every push and pull request,
with a throwaway Postgres database. It needs no secrets.
