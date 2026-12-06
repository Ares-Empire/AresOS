# 403 First click

The checkout has the 328a progress notes in Git history (`b7f8129a`). The existing grab guard refuses capture when the compositor focus or GLFW hover check fails and does not remember the refusal. The supervisor removes the cover on leaving `STARTING` after the mod reports readiness. The owner's log shows the game starting at 20:28:46 and `IN_WORLD` at 20:29:06.615. The isolated rig will check the refusal and the order before the production fix.

## Plan

- Remember one refused classic grab at the loading-to-world transition. Identify that transition at its call site so a later refused menu close, explicit click or focus return cannot create new debt. The brief's broad wording about any grab conflicts with its startup-only limit and its menu test. Keep the existing 328a guard and native capture path.
- At the end of each client tick, consume the pending grab once the same world is playable, the window is active and the existing guard allows capture. The tick calls the normal mouse grab method.
- Drop it when a screen opens, an app comes in front, the world loses focus, any mouse release runs, the world is left or replaced, the mode leaves classic, or any capture succeeds. A home switch can owe a new grab after its own join. Click and edge look never owe one.
- Use the existing headless labwc rig to observe the join with a cover and sample hover after it closes, before sending any input. If needed, send one motion and check again. Count leaked input at the probe.

## Before the fix

- Client run 1 (`--session`, only the new entrypoint) reproduced the simulated miss. The cover fixture initially mapped on the other output. The corrected fixture parks the pointer on the world output before mapping the cover, then moves out and back onto it.
- Client run 2 (`--session`, only the new entrypoint) confirmed the ready world had keyboard focus, GLFW hover was false, the mouse was free and the inert probe received zero buttons, scroll events or keys. Removing the cover restored GLFW hover with no motion, but the mouse stayed free even after a virtual move. The simulated re-hover and the rig assertions failed as expected (`BUILD FAILED in 33s`, exit 1). The menu stayed free on the baseline, which had no debt to cancel. Its cancellation control will keep the retry enabled and remove the release hook.
- The 26.2 client bytecode shows `LevelLoadingScreen.tick` closing the loading screen, `Screen.onClose` calling `Gui.setScreen(null)`, and `Gui.setScreen` calling `MouseHandler.grabMouse` when no screen remains. Every non-null screen through `Gui.setScreen` calls `releaseMouse`, even while the mouse is free.

## Implementation and client controls

`WorldJoinCapture` recognizes the first loading-screen close of a play connection. `JoinCapture` remembers the specific client level and lets the client tick consume the retry once. The existing grab guard still decides. The mouse hooks cancel it on every release and on a successful capture. Opening a screen and putting an app in front already call release. The native focus callback cancels before a focus return can arrive. Leaving the world clears the level and the connection's loading marker. Both other look modes are ineligible.

- Client run 3 (`--session`, only the new entrypoint) passed with `BUILD SUCCESSFUL in 28s`. The simulated world captured on hover, the menu case stayed free, and labwc restored GLFW hover and capture with zero pointer motion after the cover closed.
- Client run 4 (only the new entrypoint) kept the retry and temporarily removed the cancellation from `MouseHandler.releaseMouse`. The hover case still passed and the menu case failed with `The world later captured after the AresOS menu closed` (`BUILD FAILED in 22s`, exit 1). The hook was restored immediately.

## Rule controls

Build 1 compiled separate copies of the rule with one condition or action removed from each. Only the matching unit cases ran against those copies. The server suite passed all 140 required tests and the unit task reported `14 tests completed, 14 failed` (`BUILD FAILED in 5m 3s`, exit 1). The mutations were confined to the ignored `mod/build/` directory.

| Rule | What made its test fail |
| --- | --- |
| A refusal is remembered | Disabled recording the owed world. |
| The retry runs once | Removed consumption of the debt on take. |
| The 328a guard still decides | Removed the capture-allowed check on take. |
| The window must be active | Removed the active-window check on take. |
| A free pointer owes nothing | Removed the free-pointer check when recording. |
| Click and edge owe nothing | Removed the classic check when recording. Both mode cases failed. |
| Opening a screen drops it | Removed the screen check on take. Client run 4 also failed with only the release hook removed. |
| An app coming in front drops it | Removed the app-in-front check on take. |
| Leaving the world drops it | Removed the world identity check on take. |
| A replacement world needs its own debt | The world identity control also failed on replacement. |
| Changing away from classic drops it | Removed the classic check on take. Both mode cases failed. |
| Focus loss, release and capture by another path drop it | Made their shared immediate cancellation do nothing. |

## Verification (lead, 2026-12-06/07, at the builder's head 9590bfcb)

The builder was stopped at 20:59 when the owner started his own game, after its commits were pushed. The lead ran the remaining checks
once the game was closed, one run at a time with `nice -n 15`:

- `mod/dev/build.sh`: `BUILD SUCCESSFUL in 6m 19s`, all 140 required game tests passed, `JoinCaptureTest` green.
- `mod/dev/client-test.sh`: `BUILD SUCCESSFUL in 15m 33s` (the whole client suite, `FirstClickClientGameTest` included).
- `mod/dev/client-test.sh --session`: `BUILD SUCCESSFUL in 17m 34s`. The rig lines:
  `403 rig: world ready with cover mapped, GLFW hover=false, capture=false, probe input=0`, then
  `403 rig: cover removed, no motion: GLFW hover=true, active=true, capture=true`, and the probe counted nothing while the world got
  the click and scroll. The existing 328a and free-pointer checks in the same run stayed green.

So in the rig labwc tells Xwayland the pointer is over the world as soon as the cover goes, with no motion: the world takes the mouse
right after the cover ends.

## What the code and the rig don't show

- The real cover (`aresos-cover`, GTK4) and the owner's real labwc: the rig uses a stand-in window kept on top. His next start on
  release 31 is the real test.
- Only the join's grab is owed (the brief's "any grab" read as startup-only, the safer reading). A world that gets the focus back by
  Alt+Tab while the pointer rests on another screen still waits for the next click on the world, as before (328a's record; corrected
  by the review).

## Review (fresh Opus reviewer, SAFE for aa60ceee)

No finding at fix level. Known limits, with trigger and harm:

1. **A layer surface that takes the keyboard does not drop the debt.** Trigger: the debt is pending because the pointer was on the
   laptop screen when the cover ended, he clicks the laptop home (keyboard on demand), then moves onto the world. Harm: the world
   captures without the compositor's keyboard focus, so labwc does not hold the hidden pointer (328a's keyboard leak). Not reachable
   today: nothing starts the laptop home yet (awaiting 23c). Re-check when 23c wires it.
2. **The debt has no time limit and is recorded even when the window is not active.** Trigger: the world lacks GLFW focus at the join
   with no app reported in front, and later gets it back by Alt+Tab with the pointer elsewhere. Harm: it captures on hover without a
   click, classic behaviour; rare at a real start (labwc activates the game under the cover).
3. **A resource reload at the join drops the debt.** Trigger: an icon-pack reload overlay open when the loading screen closes. Harm: that
   start needs one click, as before.
4. **One tick between the hover read and the grab.** Trigger: an unfocused app window over a focused world at startup and the pointer
   crossing a thin strip of world in one tick. Harm: the lock may only confine the pointer; the same race exists on the other grab paths.

Behaviour note: vanilla consumes the click that captures. With the world already holding the mouse, his habitual first click after
startup reaches the world (an attack or a use).
