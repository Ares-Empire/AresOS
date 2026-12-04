# 384a walk-in gate keyboard wait

## Done

- Every nonzero walk-in visit stops movement and shows `Opening <app>…` above the hotbar. The request fires after 200 ms with all keyboard keys up, or after 3 s. The movement stop ends when focus leaves for the app, the launch fails, or 5 s after the request. The visit still owns its existing return after the movement timer expires.
- The client releases walking, sprint, jump and sneak on entry, including toggle bindings and a queued auto-jump. A suppressed keyboard press cannot reassert movement through repeat or a mouse regrab. Releases still reach Minecraft in classic, click and edge look.
- Esc consumes the cancellation of a waiting visit and its own repeats. Build mode, death, disconnect, focus loss and a second arrival also decline the outstanding wait. The direct launch paths still request their apps immediately.
- The client regression walks through a built Terminal gate with a stand-in launcher. Each look mode checks the request, movement while stopped and after release, and both focus return and launch failure. The seam fixture waits for expected app requests before the next simulated crossing, then checks the original launch counts and return behavior.

## Verified

- `nice -n 15 mod/dev/build.sh --console=plain -x runGameTest test --tests dev.aresos.zone.GateKeysTest` ran 13 new unit tests with the model stubbed out. All 13 failed. With the rules implemented, all 13 passed. Removing suppression across the stop ended with `14 tests completed, 1 failed` on the held-key regression.
- The same build command, with four method-level `--tests` selectors, printed `4 tests completed, 4 failed` after breaking the release restart, the 3 s and 5 s boundaries, and the next arrival after a request. The production rules were restored.
- A focused `nice -n 15 mod/dev/client-test.sh --console=plain` run temporarily restored immediate walk-in requests. All six scenarios failed with `The app was asked for with W still held`. Restoring the wait gave six passes, with exit 0 on the headless NVIDIA renderer.

| Run | Result |
| --- | --- |
| `nice -n 15 mod/dev/build.sh --console=plain` | `All 106 required tests passed :)` and `BUILD SUCCESSFUL in 3m 5s`. JUnit recorded 374 passed, 6 Windows-only skips and 0 failed out of 380. |
| `nice -n 15 mod/dev/build.sh --console=plain --rerun-tasks` | `All 106 required tests passed :)` and `BUILD SUCCESSFUL in 2m 47s`. JUnit again recorded 374 passed, 6 Windows-only skips and 0 failed out of 380, including all 14 gate-state tests. |
| Full `nice -n 15 mod/dev/client-test.sh --console=plain`, initial attempt | Exit 143 while running the home fixtures, before the suite summary. |
| Full `nice -n 15 mod/dev/client-test.sh --console=plain`, first completed run | `BUILD SUCCESSFUL in 15m 6s`, exit 0. All six 384a scenarios passed. |
| Full `nice -n 15 mod/dev/client-test.sh --console=plain`, second completed run | `BUILD SUCCESSFUL in 15m 11s`, exit 0. All six 384a scenarios passed again. |

Both completed client runs used the 34-entry headless suite on NVIDIA. The existing focus-loss pause, focus-return, gate, slash-name and getting-around checks passed in both. The tests captured the label with a built Terminal gate. [Opening Terminal screenshot](screenshots/0106_384a-opening-terminal.png)

The worktree's `.work/` contains no file over 500 MB.

## Not verified

A real Terminal taking focus on labwc and returning control to the game with the owner’s physical keyboard remains unverified. The client test uses an in-game gate and key callbacks, a stand-in launcher, and simulated focus edges. Native capture checks that require `--session` were outside these runs.

## JUDGMENT-CALL

- Start the quiet period at acceptance when all keys are already up. Counting earlier idle time could launch immediately after a player slid into a zone. The alternative would change only the timer rule and its tests.
- A second arrival during the wait declines both visit numbers. Replacing the first with the second could open an app the owner did not intend to enter. If the first request has already gone out, a later arrival starts its own wait and gets its own request and failure handling. A direct launch cancels a waiting visit so it cannot open an app after the owner's explicit selection. These choices use the existing visit protocol.

## PLAN-GAP

Point 6 settles the earlier scope question. The seam fixture had assumed each teleport into a zone had already resulted in a request by the next crossing. Its timing now follows the new wait. During a disconnect the client sends the decline while the connection can carry it. The server discards the pending visit when the transport has already closed.

## Open questions

- Whether the real Terminal’s focus handoff feels right on the owner’s desktop in all three modes.

# 384b world focus and window minimization

This section records the first implementation. The second review fix round below supersedes its focus policy.

## Focus paths before the change

The foreign-toplevel protocol reports which windows are active. It gives the helper the same state events for a click, a keyboard switch and a compositor-driven focus change. A focus change can also arrive as separate `done` events, with both windows briefly reported active.

| How the world gets focus | Whose choice it is | Existing shell behavior |
| --- | --- | --- |
| Click the visible world, or choose it with the keyboard window switcher | The owner directly chooses the world. | `follow_windows` calls `uncover` on a focus change and minimizes the known same-screen maximized or fullscreen windows. |
| A reviewed foreground app closes its last window | The owner may have chosen to close the app. The helper chooses the world through `return_to_desktop`. | labwc may first choose the world itself or choose another surviving app. The helper requests the world either way. When the activation arrives in a later read, it looks like the same focus change as a click. A surviving part-screen window currently stays. |
| A discovered foreground app closes its last window | The helper chooses the world after the close grace period, if return is still wanted and allowed. labwc can also pick it before the helper acts. | The delayed return uses the same activation request. If labwc goes there first, the world focus cancels the pending return. |
| labwc falls back after a window closes, unmaps or is minimized | labwc chooses the world. This includes a close with a sibling window left, an unowned app, and removing a cover or message window. | The usual `follow_windows` transition can uncover maximized or fullscreen windows. A close with a surviving sibling does not issue a helper return. |
| Super falls back to the in-world search | The owner chooses search. The helper chooses the world to open it. | `search_world` requests activation, and `search_landed` handles it even when the answer comes late or in two reads. Successful search uncovers only covering windows. A cancelled search uncovers nothing. Native search holds focus through a layer surface and can hand it back without a new foreign-toplevel focus edge. |
| The world maps at startup, the helper starts with it already active, or labwc returns focus after startup cover | labwc or session startup chooses the world. | With no preceding active window, the helper minimizes nothing. With a preceding cover or other window, the normal transition can uncover covering windows. |
| A restored world maps and takes focus, or GLFW asks for it again just after the hand-back | The game and labwc choose it. | `keep_foreground` hands focus back to the preceding window; `kept` suppresses uncovering on the immediate second activation. |

The critical boundary is the response to `return_to_desktop`: `returning_until` currently delays background reporting for the compositor's interim pick, but the world-focus branch ignores it and clears it. The minimization decision must remember the helper's request until the focus reply can be classified, including if it arrives after that reporting deadline.

## Done

- A direct switch to the world puts away all visible app windows reporting an output in common with that world. The covers and laptop home are exempt. The supervisor's message follows the covering rule. `shell_covered` still changes only for windows that hide the world.
- The helper remembers the world it asked labwc to activate until that world is the sole active toplevel. This outlasts the close grace used for focus reporting. Super, startup and the restored-world hand-back retain their previous behavior. When a close and the world-focus event arrive separately, a compositor round trip lets the helper check the preceding window before minimizing. Siblings and parents remain visible on a close, including when labwc supplies their relationship or shared app ID for an unregistered app.
- The headless session uses the image's labwc window rules with inert command bindings. Real virtual pointer input clicks beside a Foot stand-in, and `activate_app` restores the same handle at the original painted bounds. The native search check now opens search over a part-screen app directly because the previous setup click puts that app away. Its recovery stand-in matches the current chained command from the image.
- `STATE.md` records the new decision. Section 7 of `HOME-OUTSIDE.md` applies the same rule to the picture when its packages are built. On one screen a video beside the world goes away on the switch. On the other screen it stays up.

## Verified

The two unittest modules ran one at a time with `nice -n 15`, as did both explicit labwc checks.

| Command | Final result |
| --- | --- |
| `nice -n 15 python3 -m unittest discover -s os/tests -p 'test_aresos_shell_home.py'` | `Ran 27 tests`, `OK`. |
| `nice -n 15 python3 -m unittest discover -s os/tests -p 'test_aresos_shell_search.py'` | `Ran 73 tests`, `OK`. |
| `nice -n 15 python3 os/tests/check_aresos_shell_session.py` | Seven `PASS` lines and `HEADLESS_SHELL_SESSION_PASSED`. The app stayed visible on auto-return, disappeared on the click, and returned at pixel bounds `(340, 204, 940, 556)`. |
| `nice -n 15 python3 os/tests/check_aresos_search.py` | Eight scenarios passed, then `SEARCH_CHECK_PASSED`. The part-screen app kept its keyboard and remained visible after search closed. |
| `python3 reviews/27-first-update-release/rebind.py pending '384b: Direct world focus minimizes same-screen app windows and retains automatic close and search behavior.'` | `pending: 37 bound files differ from the active bindings, 0 removed`. |

The first headless session run with focus events enabled on all peers hit a queued event at the old peer's EOF assertion. The rig now requests focus events only on the peer checking the return. The first native search run passed seven scenarios and timed out at the recovery scenario because the existing stand-in mapped the old bare command. With the full current command matched, the original recovery assertions passed.

The red runs used the commands above. All temporary source changes were restored.

| Rule checked | Red result |
| --- | --- |
| Direct focus puts away one or several apps and still works after a search or automatic return | With the original helper, home reported 6 failures in 24 tests and search reported 1 failure in 73. The headless session timed out waiting for the click to minimize the Foot window. |
| Automatic return, compositor close or minimize, startup and Super keep part-screen apps | Applying the wider rule unconditionally gave 7 failures in home and 2 in search. Removing the helper's return marker alone failed both the reviewed and discovered close cases in a 26-test home run. Removing the startup-state guard failed the delayed-map case in a 25-test home run. |
| Restored-world hand-back and sibling or parent preservation | Removing the hand-back guard gave 1 home failure. Removing the covering-sibling exception gave 1. Before retaining the closed window's app ID and parent, both unregistered family subtests failed in the 27-test home run. |
| Screen membership, covers, laptop home and message window | Removing the screen check gave 3 home failures. Including all toplevels as minimization targets gave 1. Both runs had 26 tests. |
| Pause still uses coverage and the slot still restores minimized windows | Making visible app windows count as coverage gave 6 failures in 26 home tests. Refusing activation of minimized windows failed the headless session at the final `activate_app`. |

No file over 500 MB was present in the worktree's `.work/`.

## Not verified

- Physical clicks and keyboard window switching in Minecraft, two real monitors, and restoring an actual video or editor with a live dialog. The headless session used one virtual output. The two-output and dialog checks used synthetic compositor messages.

## JUDGMENT-CALL

- Use labwc's reported membership of the world's output. A connector label is unnecessary once that membership is known. Missing membership leaves the app up. This keeps the current coverage convention and confines the broader minimization to known screens.
- Treat focus without a surviving predecessor, focus during startup before world readiness, and an unanswered helper request as automatic. The alternatives were to guess from a short timer or add a new input signal. The timer could minimize an app still in use after a delayed close. An input signal would need a separate labwc or client integration and tests. The conservative choice can leave a part-screen window up when a deliberate switch is indistinguishable from a pending automatic focus change.

## PLAN-GAP

- Foreign-toplevel records activation and window state. It supplies neither the input origin nor an activation event for a click when the world already has focus. The brief's direct-click rule is applied on a focus transition. Detecting a click on an already-focused world would require a separate input path.
- The brief links to `briefs/380-style-switch.md`, which is absent from this checkout. The explicit 384 rules and this worktree's instructions supplied the working constraints.

## Open questions

- Whether a click immediately after an automatic return feels right when focus is already on the world and a part-screen app remains visible.

# 384c open apps colour their slot

## Done

- The nine Live hotbar slots draw a white 16 × 16 mark for an app with windows. A foreground app has an 85% fill and a solid white rim. A background app has a 30% fill and a 75% rim. An app with every window minimized has a 6% fill, a 55% rim with two pixels on and two off, and a 40% ground-colour veil over the interior of its icon. Closed apps and regular items use Minecraft’s slot drawing. The mark colour lives in one constant.
- The first hotbar injection is after the vanilla tray and before the vanilla selected-slot frame. The marks use the same integer GUI coordinates as the vanilla icons. The second injection is after each icon and its pickup transform and before vanilla draws the count and cooldown. It uses the minimized slots from the same immutable helper snapshot as the background, so a close during extraction takes effect on the next frame. The offhand coordinates are outside those nine positions. Vanilla draws the attack indicator afterward, and its F1 check surrounds both injections.
- The client fixture checks foreground with two windows, an open background app, two minimized windows, and a closed app. It checks all four sides of the dashed rim, the vanilla frame, offhand and attack indicator, stack count and cooldown, F1, a Build inventory carrying app items, and an ordinary save. A fake helper closes the minimized app during its item extraction, and the fixture checks both that frame and the next one.

## Verified

- `nice -n 15 mod/dev/client-test.sh --console=plain`, with only the new entrypoint selected for the run, finished against the original renderer with `BUILD FAILED in 27s` and exit 1 on the private NVIDIA client. The one fixture reached scales 2, 3 and 4 and reported 202 failed assertions. The fills, rims and veil were absent, the old stripes were visible below the slots, the Build inventory still had stripes, and closing the last window did not change the icon. The full entrypoint list was restored afterward.
- The same focused command with the patch returned 75 because the owner's game was running. The runner and its retries reported 23 refusals over the 20-minute wait. Compilation of the patch, the full build and both full client runs are pending.
- `git diff --check` passed. Tracked reviews were restored after the runs. The worktree's `.work/` contained no files over 500 MB.

## Not verified

- The passing pixel comparisons and the review screenshot are pending. The client fixture writes the crop after the three scale comparisons pass.

- Physical switching between live labwc apps on the owner's monitors and third-party resource-pack hotbars.

## JUDGMENT-CALL

- Limit the marks to Live in the desktop world with the helper connected. A stray app item in Build should look like a building inventory item. The old mark's home check alone allowed a stripe there. This is one mode predicate if Build ever needs its own indicators.
- Use the stock hotbar's dark interior, mixed with the 6% fill, as the veil colour and keep the rim clear. The existing icon converter fits generated icons inside that 14 × 14 area. Extending the flat rectangle over all 16 pixels would fade the dashed edge. The current inset can leave the outermost pixels of a full-bleed icon at full brightness, and the fixed ground can look different on a transparent or retextured bar. Matching arbitrary icon and backdrop pixels would need a separate item compositing change.

## PLAN-GAP

- The brief specifies a flat veil and independent edge opacity. The stock slot is textured and translucent, so a flat ground colour can only approximate true icon opacity. The adopted fit and its limitation are recorded above.

## Open questions

- How the minimized treatment reads on a full-bleed icon in the owner's everyday resource pack.

# 384 review fix round

This section records the first review fixes. The second review fix round below supersedes the helper focus and gate-return changes here.

## Done

- The desktop sends a negotiated `world_picked` request for a mouse press delivered to the world while the helper reports a visible app window. The helper applies same-output minimization immediately, including when the world already has focus. Free-pointer app shortcuts and captured app-item use follow their existing app request paths.
- A compositor-only switch to the world uses a short delay. A desktop app request, Super or a newer focus elsewhere cancels it. Closing an app skips activating a world that already has focus. A requested return keeps its marker until labwc acknowledges the request and its focus lands, with a one-second expiry. This also covers a return that lands and loses focus within one compositor read.
- A tracked walk-in visit needs a matching app focus before a click or helper focus event can return it. Build mode and death end the visit and release its movement stop even after dispatch. Gate entry clears saved toggle state as well as current movement. The client keeps its native focus path when no helper tracks windows.
- The hotbar keeps its marks behind inventory and chat as the lead decided. The scale-4 review crop uses the actual framebuffer bounds at non-divisible window sizes.

## Verified

| Run | Result |
| --- | --- |
| New helper tests before implementation, one module at a time with `nice -n 15` | Home ran 32 tests with 10 failures. Search ran 74 with 2 failures. Protocol ran 23 with 1 failure. |
| Coalesced return regression before the follow-up | Home ran 33 tests with 1 failure. |
| `nice -n 15 python3 -m unittest discover -s os/tests -p 'test_aresos_shell_home.py'` | 33 passed. |
| Same command for `test_aresos_shell_search.py` and `test_aresos_shell_protocol.py` | 74 and 23 passed respectively. |
| Same command for `test_aresos_shell.py`, `test_aresos_shell_windows.py` and `test_aresos_shell_views.py` | 81, 33 and 45 passed respectively. |
| Same command for `test_aresos_shell_review_fixes.py`, `test_aresos_shell_review_fixes_2.py` and `test_aresos_shell_review_fixes_3.py` | 31, 16 and 12 passed respectively. |
| `nice -n 15 python3 os/tests/check_aresos_shell_session.py` | Eight PASS lines and `HEADLESS_SHELL_SESSION_PASSED`. The app stayed visible on automatic return, the slot request cancelled the click-induced focus choice, and a click on the already-focused world took the app offscreen. `activate_app` restored the same window at `(340, 204, 940, 556)`. |
| `nice -n 15 python3 os/tests/check_aresos_search.py` | Eight scenarios passed and `SEARCH_CHECK_PASSED`. The private rig completed in 21 s. |
| `python3 reviews/27-first-update-release/rebind.py pending '384b review: distinguish world clicks from app shortcuts and bound the compositor acknowledgement of an automatic return.'` | `pending: 37 bound files differ from the active bindings, 0 removed`. |

Both labwc checks used private runtime directories and headless outputs.

The wait command found the game absent after 44 minutes with 9,849,784 KiB available. The mod checks ran at `nice -n 15` on the private runner.

| Run | Result |
| --- | --- |
| `mod/dev/build.sh --console=plain` | All 106 required server game tests passed. JUnit ran 383 tests with 2 failures and 6 skips. Both failures were exact hello fixtures that still expected 15 capabilities. |
| `mod/dev/build.sh --console=plain -x runGameTest` | After the fixture expectations included `world_picked`, JUnit recorded 377 passed, 6 Windows-only skips and 0 failures. `BUILD SUCCESSFUL in 55s`. |
| `mod/dev/client-test.sh --console=plain` with only the 384a entrypoint | Six scenarios passed across Classic, Click and Edge, including the early world click before the failed launch. `BUILD SUCCESSFUL in 38s`. |
| `mod/dev/client-test.sh --console=plain` with only the 384c entrypoint | The four states passed their rendered pixel checks at GUI scales 2, 3 and 4, including window closure and the HUD guards. `BUILD SUCCESSFUL in 24s`. |
| Full `mod/dev/client-test.sh --console=plain` | Queued for the shared lock for about 15 minutes. The wrapper returned 75 after acquiring the lock because the game had reopened. No client tests started. Checks resumed within the original two-hour window, which expired without another opening. |

The 328 × 85 review image shows foreground, open, minimized and closed from left to right with the fixture's own art. [Hotbar review screenshot](screenshots/384c-hotbar-app-slots.png)

Tracked review screenshots were restored with `git checkout`. The focused 384c capture is the screenshot added by this round. No file in `.work/` was over 500 MB.

## Not verified and known limits

- The full 35-entry client suite did not run in this round. That includes the new world-click and app-slot assertions in the FreePointer client fixture. The wire behavior passed the unit tests and the helper's private labwc check.

- Walking again during a slow launch can still place letters in Terminal after it takes focus. The three-second override can also request the app while a key remains down. The laptop check still needs the owner's physical keyboard. After five seconds from dispatch a slow app may open after movement has resumed.
- Keyboard window switching during the restored world's immediate hand-back interval can still leave the apps up. A world press with the negotiated capability goes through the explicit request. A slot request delayed past the focus delay can arrive after broad minimization.
- A second gate after dispatch can replace the server's pending visit and lose the first return. The movement stop makes this unlikely during the five seconds after dispatch.
- Physical input on both monitors, and the behavior of an actual app with a modal dialog, remain unverified. A tracked visit that never gets a matching app-focus report leaves the player where they are. Native focus on platforms without helper window tracking remains the signal there.

## Judgment calls

- If the app request reaches the helper before its matching compositor focus event, the same delay suppresses that event. A deliberate keyboard switch in that narrow interval can leave apps visible. Removing the grace in that order would bring back the slot race.
- Captured use input is classified once vanilla has applied queued hotbar selections. The alternative would read the previous slot and could put unrelated windows away on an app launch.

## Plan gap

- Section 5 of `HOME-OUTSIDE.md` did not yet include `world_picked`. The capability, request and success envelope are now documented there and in the 1.3 protocol examples.

## Open questions

- How the launch handoff feels when the owner's Terminal is slow and walking starts again before it opens.

# 384b second review fix round

## Done

- The helper uses main's focus, search and automatic-return paths. Only a negotiated `world_picked` request can put away the smaller windows. It checks for the world alone active after the round's compositor reads. It waits up to 500 ms when labwc reports no active window and drops the press if another window takes focus. Windows on the world's reported output are eligible, with the cover, laptop home and message rules from the brief.
- The mod distinguishes mouse presses from keyboard Use and checks them against the app-shortcut, screen, overlay, gate-stop and pending-launch guards. A stale app slot still gives the unknown-app message. Main's `FocusReturn` and `returnedFromApp` decide when a gate visit returns. The gate's movement stop, its first-review cleanup and the hotbar rendering stay in place.
- The protocol table, window behavior and state note describe the click rule. The pending release bindings were refreshed.

## Verified

| Command | Result |
| --- | --- |
| `nice -n 15 python3 -m unittest discover -s os/tests -p 'test_aresos_shell_home.py'` | 30 passed. Includes late-click rejection, same-round activation, split and coalesced focus updates, the wait bound, reload, two outputs, unknown output, covers, laptop home, message windows, dialog and sibling close. |
| Same command for `test_aresos_shell_search.py` and `test_aresos_shell_protocol.py` | 73 and 23 passed respectively. |
| Same command for `test_aresos_shell.py`, `test_aresos_shell_windows.py`, `test_aresos_shell_open_apps.py` and `test_aresos_shell_views.py` | 81, 33, 34 and 45 passed respectively. |
| Same command for `test_aresos_shell_review_fixes.py` and variants 2, 3 and 4 | 31, 16, 12 and 11 passed respectively. |
| Same command for `test_aresos_laptop_home.py` | 16 passed. |
| `nice -n 15 python3 os/tests/check_aresos_shell_session.py` | Nine PASS lines and `HEADLESS_SHELL_SESSION_PASSED`. A stale click left both apps up, closing one left its neighbor in place, and the keyboard switch left the small window painted. The next click put it away. The slot restored the same window at `(340, 204, 940, 556)`. |
| `nice -n 15 python3 os/tests/check_aresos_search.py` | Eight scenarios passed and `SEARCH_CHECK_PASSED` in 21 s. |
| `python3 reviews/27-first-update-release/rebind.py pending '384b revised: Explicit world clicks minimize apps on the active world output and discard a stale click. Focus and gate returns use the main behavior.'` | `pending: 37 bound files differ from the active bindings, 0 removed`. |
| `git diff --check` | Exit 0. |

The old helper failed 11 assertions in the initial 29-test home run and one in the 73-test search run. Its private labwc run failed when keyboard switching put away the part-screen window. With the new click action disabled, the private labwc check timed out waiting for the small window to minimize. Setting the new wait to zero failed the arrival-within-the-bound test at 490 ms. Extending it to 600 ms failed the expiry test at 500 ms. Removing output membership, the special-window exclusions or readiness invalidation each failed its home test. Each of these Python mutations ran one test and produced one failure. The final 405 Python tests also passed with their temporary files in the worktree. Both headless rigs used private runtime directories and reserved the owner's usual Wayland socket name.

The two-minute availability checks found the laptop free after 1,201 s with 10,098,208 KiB available.

| Run | Result |
| --- | --- |
| `nice -n 15 mod/dev/build.sh --console=plain` | All 106 required server game tests passed. JUnit ran 383 tests with 1 failure, 6 skips and 376 passes. Gradle ended with `BUILD FAILED in 2m 43s`. The failing click test exposed a race between launch completion and removing the completed launch from the pending map. The guard now checks for unfinished launch futures. |
| Isolated JUnit Platform rerun of `ShellClientTest` at `nice -n 15` using the rebuilt classes | 30 passed, 0 failed. With the unfinished-launch guard removed, the one focused test failed because a click reached the helper during a pending launch. |
| `nice -n 15 mod/dev/client-test.sh --console=plain` with only `GateKeysClientGameTest` | Six scenarios passed across Classic, Click and Edge. The Click scenario verifies main's return during a still-pending launch. `BUILD SUCCESSFUL in 36s`. |
| Same command with only `FreePointerClientGameTest` | One entrypoint passed, including the unknown slot, menu and overlay, keyboard Use, gate stop and captured mouse Use checks. `BUILD SUCCESSFUL in 55s`. |
| The same focused commands with four individual client mutations | Each returned exit 1. Treating keyboard Use as a mouse press, allowing a click during the gate stop, and sending a click from an unknown slot each failed the corresponding FreePointer assertion. Requiring the gate to stop waiting before a click could return it made the Click scenario time out at the early return. The mutations were restored. |

Focused runs produced two newly numbered screenshots. Both were removed after verification so the prior review screenshots are the retained evidence.

## Not verified

- The full build ran once. After the launch-completion fix, both focused client runs and the affected JUnit class passed. The full client suite belongs to the lead after merging with main.
- Physical input on two monitors and the slow real-Terminal return remain unverified. No file in the worktree's `.work/` was over 500 MB.

## JUDGMENT-CALL

- Discard a click when any other toplevel is reported active, including a split update that still reports both windows active. Waiting through that case could minimize an app that just got the keyboard. With this choice a press can be missed while labwc is still reporting the previous app. A second press on the world works when focus has settled. Changing this would require a compositor input or focus sequence that can identify the press.
- The helper ties a waiting press to the reported world window and clears it on a desktop or readiness change. When no world window has been identified, it drops the press. Carrying it forward could apply it to a replacement world.
- The commit author follows the earlier Codex commits on the package branch. The current main history has no commits with Codex in the author field.

## PLAN-GAP

- Main already accepts a world click as a gate return during a slow launch. The first review's contrary assertion was replaced with a check for main's accepted early return. The movement stop still ends on focus loss, failure or its timeout.
- The revised click rule matches main for part-screen windows on ordinary focus. Main still uncovers maximized or fullscreen windows during ordinary focus changes, including after a close. The surviving-window checks use part-screen windows.
- The linked `briefs/380-style-switch.md` is absent from this checkout.

## Open questions

- How often a physical press arrives before the helper learns that the previous app lost focus.

From the review by the other family (`REVIEW-PR1.md`), accepted by the lead:

- A click on the world and then on a slot, both read by a stalled helper in one go: the app comes and goes down with the rest. He clicks the slot again.
- A gate can decline a visit without a word while an app from a slot failed or is slow to show its window. A click on the world clears it.
- While an app he asked for hasn't shown a window yet, for at most 45 s, a click on the world puts nothing away.
- A click is dropped if the helper still reads the old app as active. The next one works.
