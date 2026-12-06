# 380d and 380e: the review over both steps (Opus, the other family)

Commit 0fd74ddd (`git diff 45090db1..0fd74ddd`). Codex (gpt-6.2-sol) built both steps; two Codex step reviews
(REVIEW-D1, REVIEW-E1) and their fix rounds came first. Reviewer: a fresh Claude Opus 5.5 agent, 42 tool calls.
The lead wrote this record from its report.

## The five earlier blockers

1. D1, Super without window tracking: **fixed.** Switched views negotiate `screens` with `settings` and get
   `"screens":[]` with the style, `start` and `start_id`, also in the same round as a Super press.
2. D1, an unnumbered or old `wake_world`: **fixed at both ends.** The helper refuses `anyway` unless the
   `start_id` is the current wait's; the supervisor checks it again after its own sync.
3. E1, a held key closes the world: **partly fixed.** Enter and keypad Enter were covered; a held Space was not.
4. E1, the world's search frames Picture by itself: **fixed.** A rebuild clears the frame; only Down or a click
   picks Picture.
5. E1, `pending` disables Picture: **fixed only across a helper replacement,** not with the same helper.

## Findings

**BLOCKING 1, a held Space key gets past the repeat filter.** `mod/src/client/java/dev/aresos/client/AresOsClient.java`
(`repeatsSettingAction`). The filter dropped a repeat only for `isConfirmation()` (Enter, keypad Enter), but buttons
answer `isSelection()`, which includes Space (checked with `javap` on the 26.2 client jar). He moves to
"Home style…" with Tab and holds Space: the press opens the screen, its focus lands on Picture, and the repeat
presses it, so his world is saved and closed. The same repeat resent Picture after a fast `unchanged` and stepped
several colours. Fix: `isSelection()`, and Space in the held-key client test. READ.

**BLOCKING 2, after `pending` the mod waits for a `settings` event the same helper never sends.**
`mod/src/main/java/dev/aresos/shell/ShellClient.java` set `homeStyle = null` on `pending`; only a new `settings`
event set it again, and the helper sends `settings` only when the snapshot changes. During a styled stop and after
it is called off, the supervisor's style stays `minecraft`, so no event follows: Picture stays greyed out under a
stale line for the rest of that connection while his world keeps running. Trigger: two Picture picks at once
(command and menu) plus a save that isn't confirmed. The Java test fed a `picture`/`minecraft` pair the real helper
doesn't send. Fix: keep the style on `pending` and only free the slot; the supervisor answers a repeat (`pending`
again while the stop runs, a fresh stop after a call-off). RUN for the helper side (exactly `settings`, then
`setting_result`, then no further `settings`), READ for the Java side.

**KNOWN LIMIT, the native search can frame Picture after an app disappears.**
`os/config/usr/lib/aresos-home/aresos_home/search.py` (`frame_actions`). With a typed query the frame stays on
action rows when the app list is rebuilt; if the matching app leaves the list while the query stays, Picture
becomes the first row and is framed, and Enter on it closes the world (in the starting state, as it starts).
Low harm: the brief lets typing frame a row outside the game, the trigger is an app vanishing mid-search, and the
save is still confirmed first. Fix when this file changes next: no frame on action rows after an app-list update
while a query is typed.

## Checked and fine

- The mod reads every result the helper can send: `saved`, `pending`, `unchanged`, `null`, a missing or unknown
  result (shown as "could not be confirmed"), and an error reply's `message`. The helper gives up at 80 s, before
  the mod's 90 s.
- The mod never resends by itself: no replay on reconnect, no retry on `null`.
- The capability checks agree on both sides; the desktop never gets `world_power`, and old mods and views get no new
  events.
- The hotbar colour stays white without the switch, and the per-frame lock does no input or output.
- A double click on "Home style…" can't land on Picture.

Ran: `test_aresos_shell_search` (91), `test_aresos_home_search` (14), `test_aresos_guardian` (404), all OK; one helper
experiment for finding 2 (removed afterwards); `javap -c` on the client jar. Not checked: Gradle and the client
tests, a real save and close, the three supervisor fixes beyond the guardian suite, D1's two colour durability items,
`test_aresos_settings`, `test_aresos_home`, `test_aresos_shell_open_apps`.

VERDICT: NOT SAFE (for 0fd74ddd; both blockers fixed by the lead afterwards, see PROGRESS.md "380e, after the review over both steps")
