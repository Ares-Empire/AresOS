# 384: review from the other family, and check of the last fix round

A fresh Claude agent (`claude-opus-5-5`), 2026-12-04, at `18d2abef6ef4e97801f7b621d34a116b2b7bf720` against `origin/main` (`3abe5597`).

**The rule is right.** The review looked for a third recurrence of "windows he didn't mean are put away". It found one small real case (a middle click on a slot) and one that needs a stalled helper. Neither goes back to guessing from the focus. Nothing is blocking.

## Should fix

**A middle or side-button press on an app's slot puts every window on that screen away.** `mod/src/client/java/dev/aresos/client/HomePointer.java:59` and `mixin/MouseAppInputMixin.java:46`.
- Sequence: a part-screen app is in front, so the pointer is free. He middle-clicks Chrome's slot, a common habit for "new window". `PointerRules.click` answers `ENTER_WORLD`, and with `look = edge` and the world in front `VANILLA`. Both paths send `world_picked`.
- On main the same press only enters the world. The brief says "not on a slot that opens an app".
- Harm: all his windows on that screen are minimized. Their slots bring them back and nothing is lost.
- Fix: `hoveredSlot(client) < 0` in `canPickWorld` covers both paths. One assertion with the middle button in `FreePointerClientGameTest`.
- RAN the `PointerRules` answers, READ the callers.

## Known limits

- **A world click and then a slot click, both read in one helper round** (`os/config/usr/libexec/aresos-shell:4548`, `:4565`). The helper activates the slot's app and then minimizes it with the rest. Both clicks must arrive while the helper is stalled, for example in a launch check (up to 0.2 s). Harm: he clicks the slot again. RAN.
- **A gate can stay shut without a word after a slot's app failed or is slow** (`WalkInClient.java:51`). A slot click leaves `appInFront` true until the app takes the focus or he clicks the world, as on main. If he walks into a gate with W in that state, the visit is declined with no message, where main opened the app. A click on the world clears it. READ.
- **No world click counts while an app he asked for hasn't shown a window the helper recognizes**, for at most 45 s (`ShellClient.java:293`). The windows stay, as on main. READ.
- **A click is dropped if the helper still reads the old app as active.** The next click works. RAN.

## What it tried to break

**1. Orders of `world_picked`.** RAN against the real `Helper`, with its compositor side over the wire:

| Order | Result |
|---|---|
| Click, then a second desktop connection, a disconnect, another world, or the world's window closing | Nothing minimized |
| A click from the old connection, or from a new one before `world_ready` | `invalid_state` |
| Click during Super's handoff | Search opens, no part-screen window goes |
| Click while nothing is active after a close, then the world gets the focus | The remaining window goes, as intended |
| The world gets the focus again later | The click isn't replayed |

A restart drops the request: the helper keeps it only in memory, and the mod ties it to one connection and world (READ). In the mod, screens, overlays, gate stops, Build switches, keyboard Use and held-button repeats send nothing (READ).

**2. Same as main without a click.** RAN a comparison of main's helper with this one over 1,300 random sequences: windows, focus changes also half read, closes, Super, reconnects, `world_ready`, minors 0 to 3, with and without the new capability offered. Requests to the compositor, messages to the mod and the end state were identical (924 activations and 1,878 minimizations). READ: `returnedFromApp` and `FocusReturn` are main's. An older mod is never granted the capability; an older helper never offers it, so this mod sends nothing.

**3. Gates.** RAN 20,000 random runs of `GateKeys`, with lost releases, focus loss, Esc, failures and second gates. No visit was asked for twice, asked for after being declined, or declined twice. A fresh press always moved him again once the stop was over. READ: death, Build mode, a relog, focus loss and toggled sneak or sprint all end the stop. Every wait has a time limit.

**4. Hotbar** (READ, and looked at the committed picture). Slot positions use the same arithmetic as the game's at any GUI scale. An offhand item falls outside the veil's range on either side. Spectator, Build and a hidden HUD draw nothing. White is one constant; the choice comes with 380d and 380e, as the brief says.

**5. The merge of main.** The helper's diff to main is only this package's, so B380's changes are intact. HOME-OUTSIDE's table has both the new `world_picked` row and main's newer `screens` row. The helper's hash in `pending-rebind.json` matches the file.

Test modules run at this commit, all green: `test_aresos_shell_home` 30, `_search` 83, `_protocol` 23, `_windows` 33, `_open_apps` 35, `_guardian` 31, `test_checkout_sources` 10.

## Not checked

- Gradle, the game tests and the game itself, as instructed, and the private labwc check after the merge.
- **Physical input under Xwayland:** a slot press reaching the game more than about two frames after labwc's focus event. Main already takes such a press for a world click; now it would also put the windows away. Worth a few quick slot clicks on the laptop beside two small windows.
- Two real monitors, and typing into a real Terminal at its gate.

VERDICT: SAFE

## The lead's decision

- **The middle click is fixed** with the proposed line in `canPickWorld`. `FreePointerClientGameTest` presses the middle button on an app's slot: red without the line ("A middle click on an app slot reported choosing the world"), green with it.
- **The whole client suite** ran at `18d2abef` on the laptop: everything passed except the last class, `HotbarAppMarksClientGameTest`, at "Attack indicator did not render". That was the test's fault. It sampled the empty top row of the indicator's picture and had passed on small changes of the sky. It now samples the black tip of the sword one row below. With both changes `FreePointer`, `EdgeTurn`, `OpenApps`, `GateKeys` and `HotbarAppMarks` pass in one run.
- **The four known limits are accepted** as written. Each shows at once, costs one more click and loses nothing.
- **The quick slot clicks beside two small windows** go on the list for the release on the laptop, together with the stop at a gate in front of the real Terminal.
