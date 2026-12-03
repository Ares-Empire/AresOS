# 372a crash sweep

## Done

- The sweep judges all four groups from the second-run brief on the switchless image. It uses live request and wrapper events to set the expectations, replays both generations, and compares failure fingerprints in both directions. `open_for_lead()` is gone.
- Added `retry` after an unconfirmed shutdown with all three systemd answers, `retry` while signalled Java is still stuck, and a click in Prism after *quit* followed by a crash and a replacement in the restart wait. Stuck-window retry keeps the open stop and choice while Java lives and settles to *quit* after its exit.
- The fake guard makes its shutdown request one fake second after startup when an adopted game has no final stop to resume. The sweep checks the running game before the guard request, and the guard's save and close answer afterwards. A shutdown already awaiting its save is exercised through the reconnected Java peer. Tests also refuse the save and leave it silent through its deadline.

## Findings from the four groups

| Group | First replacements | Finding |
|---|---:|---|
| Wrapper reply lost | 92 | Before the authorization write, the attempted launch adds no count. After the write, the refusal without a report expects `killed`. After the PID request, the wrapper stops Java and explains the failed start. Today an open stop can turn that failure into `unsaved` and lose the count, and a replacement can carry an old login's backoff. R2, R3 and D4 distinguish a lost choice, hand-off accounting and inherited backoff. |
| `stopping`, Java alive and no signal sent | 191 | The fake guard lets an adopted game close from a confirmed save. When the signal was already recorded, the oracle stops at the teardown boundary with Java alive and forbids another supervisor signal. Today's replacement can show *stuck* instead of respecting current shutdown evidence. R17 covers the evidence error. The signal-resend mutation is caught as limit 5. |
| Shutdown before save, without confirmation from systemd | 54 | With a save answer, today's replacement can close Java and still leave a shutdown block. With a refusal or a timeout it can close Java unsaved and latch, where the plain stop should be called off, clear its choice and leave the game running. R17-save covers these paths. |
| Reboot with a standalone exit file | 117 | Today's code ignores these files, including exit 0. No baseline failures here. The mutation that matches an exit file without a launch identity is caught under R24. |

After an unconfirmed shutdown, today's replacement can hide home and search behind the inherited block. A clear negative at `retry` still refuses the start. With no answer, `retry` fails to explain the uncertainty and leaves home hidden. The named checks file the startup mismatch under R17 and the retry mismatches under R17-retry. The stuck and Prism-click checks pass on the current code.

### First-run oracle correction

The first run could expect *quit* in `restart/due` after the earlier deadline was retired and before Prism was called. Section 5's event table says, “An empty restart accepts or continues the requested start.” The replacement now owes the start at that cut. The old R8 rows for that expectation disappeared.

## Baseline

| Measure | Count |
|---|---:|
| Live sweep cases | 80 |
| Live-run boundaries observed / distinct cut images | 6,908 / 1,558 |
| Replacement boundaries observed / distinct second cuts | 469,055 / 37,521 |
| Replay endings judged, first and second generation | 7,327 + 37,521 = 44,848 |
| Distinct observed endings / distinct state and reason pairs | 156 / 13 |
| Known failing comparisons in the sweep / named checks | 19,798 / 14 |
| Fingerprinted baseline rows | 865 |

| Defect or rule | Sweep mismatches | Named mismatches | What differs |
|---|---:|---:|---|
| D1 | 462 | 2 | An inherited logout block strands the session. |
| D2 | 306 | 1 | A completed stop loses *quit* before it is published. |
| D3 | 25 | 1 | The older Prism request runs Java after “Nothing to stop.” This is section 13 limit 6. |
| D4 | 3,108 | 1 | A quit, waiting window or restart delay carries into a different login. |
| R2 | 12 | 0 | A cancelled or unaccepted start loses the closed choice. |
| R3 | 1,483 | 0 | Wrapper accounting differs or the game lock is still held when the ending is settled. |
| R5 | 24 | 0 | The game is adopted but its cancellable logout's admission block remains. |
| R8 | 521 | 0 | A close or interrupted restart loses the recorded choice. |
| R9 | 44 | 0 | An older exit report starts the world over a newer stop. |
| R17 | 5,384 | 3 | The resting session ignores current shutdown evidence or trusts an inherited shutdown block. |
| R17-save | 505 | 4 | An unconfirmed shutdown is resumed as final. |
| R17-retry | 0 | 2 | Retry ignores a clear negative or fails to explain a timeout and preserve access to home. |
| R28 | 1,638 | 0 | Settlement of an old stop or end obstructs the new login's start. |
| R29 | 5,257 | 0 | An overrun join loses the saved close and leaves false accounting, a false latch or a restart. |
| R30 | 1,029 | 0 | A join keeps a restart or gives the caller the wrong outcome. |

Rows came from `ARESOS_SWEEP_BASELINE=1 bash .work/372/sweep-runner.sh test_aresos_crash_sweep`. The generation run reported baseline mismatches in three tests against the previous table. The regenerated table was compared against two full runs. To print a comparison by case, login and cut, set `ARESOS_SWEEP_CASE=stop/world ARESOS_SWEEP_CUT=same:1:13` when running the sweep module. A named check can also be selected by its case, for example `ARESOS_SWEEP_CASE=shutdown/quit/retry-unknown`.

## Verified

| Command | Result |
|---|---|
| `bash .work/372/sweep-runner.sh test_aresos_crash_sweep` | `Ran 9 tests in 28.295s`, `OK`. Repeat `Ran 9 tests in 28.566s`, `OK`, with identical counts. |
| `bash .work/372/run-one.sh test_aresos_guardian` | `Ran 110 tests in 6.312s`, `OK`. |
| `bash .work/372/run-one.sh test_aresos_desktop` | `Ran 236 tests in 274.597s`, `OK (skipped=1)`. The existing real JVM scope test requires a user systemd manager. The fake wrapper printed its expected lost-hand-off messages. |

The tests ran serially through the isolated runners. The diff is confined to the two sweep files and this report. `.work/` contains no files over 500 MB.

### Mutation checks

The seven original scratch mutations and seven new ones all changed the baseline, with an assertion mismatch for each. The runs used the sweep runner with one scratch supervisor mounted per run. The two batches took 4.966 s and 4.376 s wall time. Individual times are from unittest.

| Scratch mutation | Catch | Time |
|---|---|---:|
| Keep the logout block | `logout/world` keeps the block after the cancellable logout. | 0.545 s |
| Account for a crash twice | `crash/world` counts two at rest. | 0.345 s |
| Ignore the lock | `stop/world` starts Prism at the accounting write while the wrapper still holds the lock. | 0.609 s |
| Clear a latch on stop | `stop/latch` drops `crashes`. | 0.129 s |
| Skip adopting a verified Java | `stop/world` latches `killed` over a live game. | 0.562 s |
| Suppress the message window | `stop/auth` loses the sign-in instructions. | 0.148 s |
| Drop the last stop caller | `restart/world/stop/after-signal` loses the joining caller. | 0.673 s |
| Forget the accepted wrapper | `crash/loading` starts again after the authorization rename and the lost reply instead of latching `killed`. | 0.420 s |
| Match a standalone exit | `quit/world` latches after reboot from an exit file without a launch identity. | 0.218 s |
| Resend recorded SIGTERM | `stop/world` sends an extra signal and loses the live-Java ending, including with systemd `stopping`. | 0.623 s |
| Skip the resumed shutdown's save | `shutdown/world` leaves Java running after replacement despite positive shutdown evidence. | 0.515 s |
| Admit retry during shutdown | `shutdown/quit/retry-stopping` starts Prism after systemd confirms shutdown. | 0.102 s |
| Discard the stuck stop when retry clears its window | `restart/world/stop/overrun/retry-stuck` loses the confirmed open record. | 0.102 s |
| Lose the deadline on replacement | `crash/quit/prism-click` starts immediately on replacement during the wait. | 0.469 s |

## Left in order

1. 372b implements the login-bound records, `rest()`, joins and shutdown evidence. Remove the resolved baseline entries. Keep defect 3 as section 13 limit 6 until package 7.
2. 372c moves the pins behind the two start doors.
3. 372d through 372f add styles and OFF, `world off` and `world on` behind the image switch.
4. 372g verifies rendered Wayland windows, real Java hand-off and real session teardown in a private VM.
