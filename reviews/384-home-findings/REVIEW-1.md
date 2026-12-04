# 384: the review

A fresh Codex agent (`gpt-6.2-sol`, high), 2026-12-03, over all three parts.

## Review of `bd4b4cf5b72a1e8f2d84b5ee2076f21da457c53f`

### BLOCKING

- **An app shortcut can put away unrelated windows. RUN.** `os/config/usr/libexec/aresos-shell:5122`, `mod/src/client/java/dev/aresos/client/HomePointer.java:47`. With Terminal and an editor visible, clicking the editor’s hotbar slot first focuses Minecraft. If the helper’s compositor round trip finishes before the slot request arrives, it minimizes both windows. The slot can restore the editor, leaving Terminal hidden. Require a positive home-selection signal for broad minimization, using the existing pointer distinction for clicks and a compositor signal for Alt+Tab.
- **Walking letters can still reach Terminal during launch. READ, with timer confirmed by RUN.** `mod/src/main/java/dev/aresos/zone/GateKeys.java:58`, `mod/src/client/java/dev/aresos/client/AresOsClient.java:188`. Release W for 200 ms, then resume walking during a slow activation that takes less than five seconds. Minecraft blocks movement, but once Terminal takes focus, the next walking press goes there. The three-second override can also dispatch while the owner is still walking. Defer keyboard transfer until a fresh quiet check at activation and make the forced path require explicit confirmation where typed input matters.

### SHOULD FIX

- **A click can report a return before an app takes focus. READ.** `mod/src/client/java/dev/aresos/client/HomePointer.java:91`, `mod/src/client/java/dev/aresos/client/AresOsClient.java:155`. In Click look, let the pointer become free during a slow gate launch and click the world. That sends a successful return and can teleport the owner even if the launch subsequently fails. Require a matching foreground handoff before accepting a return.
- **Build or death during dispatch can leave movement stopped. RUN for the model.** `mod/src/main/java/dev/aresos/zone/GateKeys.java:58`. Switch mode or die after the request but before focus changes. The requested branch ignores the Live/alive predicate and keeps the stop for up to five seconds. Clear the stop and retire the return visit on either transition.
- **An automatic return can be mistaken for a later manual switch, in either direction. RUN.** `os/config/usr/libexec/aresos-shell:5128`, `os/config/usr/libexec/aresos-shell:5602`. If a return never lands, its marker exempts the next genuine click. If the world was already focused at close, the helper sends a redundant activation and clears its marker immediately. An intervening app focus can then make the redundant reply minimize that app. Skip redundant activations and tie the marker to the request’s compositor acknowledgement.
- **Hotbar tint can show behind an open Minecraft screen. READ.** `mod/src/client/java/dev/aresos/client/HotbarAppMarks.java:21`. Open inventory or chat in Live while an app is open. Vanilla still extracts the HUD, and the tint has no screen or overlay guard. Add both guards and a pixel assertion.

### KNOWN LIMIT

- **A deliberate refocus can be ignored just after a restart. READ.** `os/config/usr/libexec/aresos-shell:5271`. Click the world within the restored-world hand-back interval while the same app is still the predecessor. The click matches the automatic refocus exemption. Use the same explicit home-selection signal as above, including for a click when the world already has focus.

### Eight answers

1. **Keys.** The model suppresses repeats and regrabs while stopped, and a fresh press clears suppression even after a release elsewhere. Escape before dispatch, failure, focus loss and disconnect have release paths. Native focus and regrab are unverified. A screen opened just before the payload can already have saved toggle sneak or sprint for restoration, while the gate clears only the current bit. Clear that saved state on entry too. `mod/src/client/java/dev/aresos/client/WalkInClient.java:102`
2. **Visits.** Escape before dispatch prevents the request. A second waiting gate declines both, while a second arrival after dispatch replaces the server’s pending visit and can lose the first app’s return teleport even if the second is cancelled. Each request fires once per wait and the server consumes only its current matching answer. Keep the requested visit until it ends, or serialize entries. READ. `mod/src/main/java/dev/aresos/zone/WalkInZones.java:125`
3. **Letters and shortcuts.** The handoff gap is above. Search, `/name`, hotbar use and clicks dispatch immediately and cancel an existing wait. Their input can reach the app as before.
4. **Focus.** Click and Alt+Tab use the broad path. Helper return, compositor fallback after close or minimize, startup and in-world Super use coverage rules when applicable. Cancelled or native search and restored-world hand-back can skip uncovering. Known same-screen fullscreen games can be minimized even on coverage-only paths. Other-output and unplaced windows stay. A closing dialog or password window protects a surviving family only when the helper sees the close and can link it.
5. **Restore.** The helper sends minimize without checking drag, modality or dirty state, and sends no close or save request. Gate, slot and search restore the most recently active matching handle. An unidentified window can be minimized too and has only Alt+Tab unless it inherits an owner. Modal-family restoration needs a compositor check.
6. **Hotbar.** Extraction runs tray, tint, vanilla selection, item, veil, cooldown, count. The helper groups recognized app IDs across outputs. Any active window wins and all minimized means dashed. Opening, closing and minimizing appear on the next extraction after the updated snapshot arrives. Each frame reads one snapshot and checks at most nine slots. F1, Build and ordinary worlds suppress marks.
7. **Mixins.** Client-only. Cached bytecode matches the selection-field and decoration-call anchors. Missing required anchors fail loudly. A replacement renderer, early cancellation, or direct key-state writes can bypass intact hooks.
8. **Tests.** Assertions can fail. The gate fixture drives callbacks and a stand-in launcher, the hotbar fixture checks actual pixels against fake helper state, and the helper fixtures inject compositor events. They miss native keyboard transfer, shortcut/compositor ordering, and live drag and modal restoration.

**Ran.** `git diff --check` passed. Eight plain-Java checks and four traces in `os/tests/test_zz_384_focus_review.py` passed. The supplied runner failed at `NETLINK_ROUTE`. Retrying under `unshare` hit permission errors in home (27 tests, 27 errors) and search (73 tests, 12 errors). Inspected cached bytecode with `javap`.

**Unchecked.** Gradle, patched game tests and screenshots, real labwc, physical input and two monitors.

VERDICT: NOT SAFE

## The lead's sorting

| Finding | Decision |
|---|---|
| A slot's click puts the other windows away | Fix, with the addendum to 384b in the brief: the world says that he clicked it. |
| Letters when he walks on during a slow start, or after the 3 s | Known limit. He stands still and reads "Opening Terminal…", the window is there in a fraction of a second as a rule, and holding back the keyboard from a window that is open would be worse. He tries it on the laptop. |
| A click that reports a return before the app has the focus | Fix. |
| Build mode or death after the request leaves him standing up to 5 s | Fix. |
| The helper's own return mistaken for his choice, and the other way round | Fix. |
| Colour behind an open inventory or chat | No change: the hotbar is still drawn there, and its slots keep the same look. |
| A refocus right after a restart | Closed by the addendum for a click; Alt+Tab in that second stays a known limit. |
| Toggled sneak or sprint saved by a screen that had just opened (answer 1) | Fix. |
| A second gate after the request loses the first visit's return (answer 2) | Known limit: he stands still for these 5 s, so the first app must have failed to open. |
