# 384: the fix check

A fresh Codex agent (`gpt-6.2-sol`, high), 2026-12-04, at e7c0b5d5.

Reviewed `e7c0b5d5955db4a1dbae80e00c4532462ac122f3`.

## Fixed findings

- **OPEN · BLOCKING · Slot click hides other windows.** RUN confirmed that `open_app` and `activate_app` cancel minimization in either order within 250 ms. READ found that a stale pinned slot returns “Unknown AresOS app” before sending either request. Its focus change can still minimize unrelated windows. Send shortcut intent before resolving the app. `mod/src/client/java/dev/aresos/client/AresOsClient.java:191`
- **OPEN · SHOULD FIX · Gate return before app focus.** READ: a plain world click now waits for matching helper focus. The native fallback still accepts focus loss to any window. RUN: the helper omits matching focus when app identity arrives late or when focus and return share one read. Either can lose the return teleport. Classic, Click and Edge share this check. Fast and slow apps return when the matching report arrives, including after the five-second movement timeout. Track the launch’s actual handoff and preserve it across batched focus changes. `mod/src/client/java/dev/aresos/client/AresOsClient.java:150`, `os/config/usr/libexec/aresos-shell:5353`
- **CLOSED · Build or death leaves movement stopped.** RUN for the gate model and READ for client wiring. Both clear the stop and decline the visit after dispatch. `mod/src/client/java/dev/aresos/client/WalkInClient.java:43`
- **OPEN · BLOCKING · Automatic and manual returns are confused.** RUN: an acknowledged request that never lands masks Alt+Tab within one second. A return landing after expiry minimizes the intervening app. Two outstanding returns overwrite the first acknowledgement. A new process nonce or replaced window clears the old marker, but a world reload in the same window retains it and can retain a pending minimization. Bind each return to its compositor processing boundary, coalesce duplicate requests, and clear world-scoped state on readiness loss. Skipping activation when the world already has focus is fixed. `os/config/usr/libexec/aresos-shell:5158`, `:5325`, `:5654`, `:4883`
- **CLOSED · Saved sneak or sprint resumes on screen close.** READ: gate entry consumes the saved toggle and clears the current state and queued presses. `mod/src/client/java/dev/aresos/client/WalkInClient.java:109`

## New findings

- **BLOCKING · A queued world click can hide an app that just opened.** RUN: deliver `world_picked` after the new app takes focus and it is minimized too. `world_picked` minimizes the windows present at receipt, even with another app active. Reject obsolete presses and limit their targets to windows present at the selection. `os/config/usr/libexec/aresos-shell:4481`
- **BLOCKING · The grace period misses native search and new windows.** RUN: Super first, world focus second, native search confirms keyboard, then the timer still minimizes. A background window mapping on either side of the focus event is also minimized. World search cancels in both orders. READ: `/name` and gates cancel once their launch reaches the helper. Gate entry itself sends nothing during the key wait. Cancel on native search intent or acknowledgement and on new app mapping. RUN found no timer waiting indefinitely for an event. An already-due choice can wait for the next 500 ms poll. `os/config/usr/libexec/aresos-shell:5171`, `:5485`, `:5891`
- **SHOULD FIX · Input classification.** READ: swings, middle presses and pointer-grab clicks can each send once per press. Pointer release itself sends nothing. Ordinary use sends once through item use or the end-of-tick fallback. Captured app use is excluded when consumed, but the fallback can send for an ignored shortcut or rebound keyboard Use. Gate stops and Build mode still allow requests. Screens and overlays suppress the message, but refocusing to click a menu can still trigger the Alt+Tab heuristic. Preserve the input source and classify menu clicks explicitly. `mod/src/client/java/dev/aresos/client/AppInput.java:34`, `mod/src/client/java/dev/aresos/client/HomePointer.java:64`
- **SHOULD FIX · Mixed versions.** READ: neither pairing exchanges `world_picked`. The new helper still changes the older mod’s focus timing and suppression. The new mod retains the old helper’s minimization but changes gate returns independently of negotiation. Gate the focus-policy change on the capability. `os/config/usr/libexec/aresos-shell:4245`, `:5325`, `mod/src/main/java/dev/aresos/shell/ShellClient.java:293`
- **KNOWN LIMIT.** Slow-launch typing, the three-second override, a second gate replacing a dispatched visit, and restart Alt+Tab remain as accepted. A restart click bypasses the exemption when the mod sees a visible catalogue app. Inventory and chat tint stays by decision.

**Ran:** `git diff --check`, four plain-Java gate traces and 12 in-process helper traces passed. Both supplied runners failed at `NETLINK_ROUTE`. Under `unshare`, home ran 33 tests with 36 Unix-socket errors and search ran 74 with 12.

**Unchecked:** Gradle, Minecraft, live labwc, physical input and two monitors.

VERDICT: NOT SAFE

## The lead's decision

The same weakness came back one step further on: the helper guesses from the focus what he wanted. That is the rule's fault, not the code's. The owner asked for "a click on the world puts the window away", and the mod can say exactly that. So the guessing goes (the brief's 384b, "Revised after the second review"): focus changes do what they do on main, and only `world_picked` puts away windows of any size. The change to the gate's return goes too: main's rule stays, with the early return after a click during a slow launch as a known limit (he is set down in front of the gate a moment early).
