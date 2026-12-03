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
