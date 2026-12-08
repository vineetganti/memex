# Troubleshooting

Symptom, cause, fix. Problems with the daily job itself (a red run in GitHub Actions) are in
[`OPERATIONS.md`](OPERATIONS.md#when-the-run-fails); this page covers the rest. Entries marked **(seen)** happened while
Memex was built.

## Building on the Mac

| Symptom | Cause | Fix |
|---|---|---|
| Xcode: "Personal development teams do not support the Push Notifications capability" | the push entitlement is in the generated project, usually because `ios/` was made before the plugin ran or was edited by hand | `npx expo prebuild -p ios --clean`; check Signing & Capabilities shows no Push Notifications. The plugin is [`withoutPushEntitlement.js`](../app/plugins/withoutPushEntitlement.js), listed *before* `expo-notifications` in `app.config.ts` on purpose (entitlement changes run in reverse order) |
| Xcode: the bundle identifier is not available, or failed to register | another team already uses that id | set another `IOS_BUNDLE_ID` in `app/.env` (`com.<you>.memex2`), prebuild again |
| Build errors about missing modules or pods, `Podfile.lock` out of sync | the `.xcodeproj` was opened instead of the workspace, or pods are stale | open `ios/Memex.xcworkspace`; if it persists, `npx expo prebuild -p ios --clean` (it runs `pod install`) |
| CocoaPods errors about the Ruby or CDN | an old CocoaPods | `brew upgrade cocoapods`, then prebuild with `--clean` |
| "No bundle URL present" on launch | a Debug build, and Metro is not running or not reachable | run `npx expo start` in `app/` first, on the same Wi-Fi; or make a Release build ([`HANDOVER.md`](HANDOVER.md#8-a-build-for-daily-use)) |
| Metro: port 8081 is in use | another Metro is still running | close it, or `npx expo start --port 8082` |
| The iPhone says "Untrusted Developer" | first install from a free Personal Team | iPhone: Settings → General → VPN & Device Management → your Apple ID → Trust |
| Xcode cannot run on the iPhone: Developer Mode is off | iOS 16 and later need it for apps from Xcode | iPhone: Settings → Privacy & Security → Developer Mode, then restart |
| The app stopped opening after a week | a free Personal Team's install lasts 7 days | plug in and build again (step 8 of the handover); data is in Supabase, nothing is lost |
| Xcode: the maximum number of apps for free development profiles has been reached | a free team can have only a few apps installed at once | delete an older app you built yourself from the iPhone, then run again |
| After `npm ci`, `npm run doctor` reports version mismatches | a package was installed with plain `npm install` | `npx expo install --fix` |

## The app

| Symptom | Cause | Fix |
|---|---|---|
| The app says the Supabase URL and key are missing **(seen)** | the JavaScript was built without `app/.env`: an update published with `eas update` on its own, or a build on a machine with no `app/.env` | publish with `npm run publish-update` (it puts the values in and checks the bundle); for a build, create `app/.env` first and build again; for Metro, `npx expo start --clear` after editing `.env` |
| Sign-in says the login is not valid | wrong password, or the user was made without **Auto Confirm User** | Supabase → Authentication → Users: check the user is confirmed; reset the password there if needed |
| Sign-in works but Today is empty, with no error | there are no cards yet: they are picked at 05:00 IST for readers that exist then | wait for the next run, or run **Daily** by hand ([`OPERATIONS.md`](OPERATIONS.md#running-it-by-hand)) |
| An error with "permission denied for table …" | the app reaches a table whose migration did not grant it, or a new table without row-level security policies | add a migration that grants the privilege and adds the policy ([`supabase/README.md`](../supabase/README.md#rules)), then `memex migrate` |
| Fewer than 10 cards | the pool had too few good candidates for a slot; Memex shows fewer rather than pad with weak ones | nothing, by design. The `runs` row's `feed` summary shows the count picked per reader |
| "Updated" shows yesterday or older | the daily run failed or has not run | GitHub → Actions → **Daily**; [`OPERATIONS.md`](OPERATIONS.md#when-the-run-fails) |
| A published update does not show | the app downloads an update when it starts and uses it from the next start | close the app fully (swipe it away) and open it, twice |
| Expo Go: the update link opens nothing new, or an error about the runtime | Expo Go was updated to a newer SDK, or the app's `runtimeVersion` no longer names Expo Go's SDK | upgrade the app's Expo SDK to the one Expo Go runs, then publish again; after the Xcode build, Expo Go is no longer used |
| The Reader shows a blank page | the site refuses to load in an embedded browser, or needs JavaScript the WebView blocks, or is http only (iOS refuses plain http) | the Safari button in the toolbar opens it there. Debug it in Safari's Develop menu ([`HANDOVER.md`](HANDOVER.md#debugging)) |
| Memex view shows the original with a note | Readability found less than 800 characters of article text: a teaser, a login wall, a page of code or charts | expected; the original page is the right view there |
| Memex view looks wrong on one site | Readability picked the wrong part of the page | tap **Aa** to see the original; the choice is kept for that site |
| `npm test` fails in `readerView.test.ts`: the vendored copy differs | `@mozilla/readability` was updated but not copied in | `npm run vendor-readability`, then `npm test` |
| `npm test` fails in `contrast.test.ts` | a colour in `schemes.ts` is too faint for its role | pick a stronger shade ([`DESIGN.md`](DESIGN.md#contrast-rules)) |
| The reminder never comes | notifications are off for the app, or the reminder is off | iPhone Settings → Notifications → Memex; then choose a time again in Memex's Settings |
| Cards say "4 min" whatever their length **(seen)** | the article has no word count: graded before the column existed, graded on an abstract (arXiv, Hugging Face papers), or its page could not be read; the app and the ranker then assume 4 minutes | from `pipeline/`: `python -I scripts/backfill_word_counts.py` (no Claude calls; `--dry-run` first). Papers and unreadable pages keep the default |
| A day did not count for the streak | not every card got a fair look (15 s and about a tenth), or the day's attention stayed under 60% | the rule is in Settings → The streak and in [`HOW-IT-LEARNS.md`](HOW-IT-LEARNS.md#the-reading-streak) |
| Reading seems not to count | the queue sends every 30 s and when the app goes to the background; offline it waits | open the app online once; rows wait on the phone until sent |

## The repository and CI

| Symptom | Cause | Fix |
|---|---|---|
| CI's `docs` job fails | a guide names a file or command that no longer exists, or a source file has no opening comment | the job's log names each one; fix the guide or add the comment ([`scripts/check-docs.mjs`](../scripts/check-docs.mjs)) |
| CI's `app` job fails at expo-doctor | dependency versions drifted from the SDK | `npx expo install --fix` in `app/`, commit the lock file |
| Files show as changed with no visible edit | line endings | `.gitattributes` stores everything as LF; `git add --renormalize .` once |
| The Actions tab says the scheduled workflow is disabled | 60 days without a commit and the keep-alive did not run | **Enable workflow** on the Actions tab ([`OPERATIONS.md`](OPERATIONS.md#keeping-the-schedule-on)) |
| A commit shows your email or a personal path | the git identity or a pasted path | before pushing, `git log --format='%an %ae' -3`; amend unpushed commits. Once pushed, rewriting history is the only fix |
