# 372a crash sweep

## Done

- `os/tests/crash_sweep.py` runs the real supervisor against the existing fake runner with separate Java, wrapper and labwc events. The live run supplies the request, save, acceptance and reply history. Replays use both fake clocks and copy the state and runtime files, lock and process identities. A quick new login gets different labwc PID and start ticks while keeping the runtime folder. A reboot gets a fresh runtime folder and tests both visible names and the last directory-fsynced names where they differ.
- `os/tests/test_aresos_crash_sweep.py` covers the four stop operations across nine starting states, quit and crash from four starting states, and 27 joins across before the save answer, after SIGTERM and after the 60-second overrun. It includes a late exit file polled after a newer stop, a third crash, and the late Prism wrapper. The named tests reproduce each of the four defects, including T645 with and without Java and a fresh-folder control for the next login.
- The oracle checks the resting state and reason, displayed window, home and search eligibility, starts, lock, latch, crash counts and caller answers. It checks the interval between a labwc signal and the compositor's exit separately. It checks for a start while the writer holds the lock and for a new login to inherit a restart delay.

## What the baseline showed

| Measure | Count |
|---|---:|
| Live cases | 78 |
| Live-run boundaries observed / distinct cut images | 6,725 / 1,526 |
| Replacement boundaries observed / distinct second cuts | 378,852 / 29,193 |
| Replay endings judged, first and second generation | 6,178 + 29,193 = 35,371 |
| Distinct observed endings across all runs / distinct state and reason pairs | 134 / 13 |
| Known failing comparisons in the sweep / named reproductions | 15,687 / 5 |

| Defect | Sweep comparisons | Named reproductions | Observed behavior |
|---|---:|---:|---|
| 1 | 462 | 2 | The replacement used a logout block as teardown evidence. The quit window, home and search were still unavailable after 600 fake seconds. |
| 2 | 206 | 1 | A recorded close lost the owner's choice before the quit window was published. The replacement could report `locked` during the gap or start Prism once the lock was free. |
| 3 | 25 | 1 | The stop said “Nothing to stop.” Prism's subsequent wrapper call was accepted and Java ran. This is section 13 limit 6 on the switchless image. |
| 4 | 3,166 | 1 | The old labwc's quit, waiting window or restart delay carried into a new login in a kept folder. The fresh-folder control started normally. |

Other failures were grouped under the design rows for hand-off or lock settlement (711), a lost request (865), a late report undoing a newer stop (44), shutdown evidence (5,583), old-login settlement (1,698), joins after an overrun (1,968) and join answers (959). The late crash after an empty stop counted once and still started Prism. A join after an overrun could replace a saved close with an `unsaved` latch. A stop or logout that joined a restart could receive a reply promising another start.

The in-module table groups comparisons by case, login and replay depth. It lists every failed cut number as a number or range and fingerprints the exact boundary names and field differences for that group. A new failure, a missing failure or a changed mismatch fails the test. For example, `ARESOS_SWEEP_CASE=stop/world ARESOS_SWEEP_CUT=same:1:13 bash .work/372/sweep-runner.sh test_aresos_crash_sweep` prints the detailed comparison at that cut. Equivalent observations share a replay. The report counts each judged ending once, even when several boundaries leave the same copy.

## Verified

| Command | Result |
|---|---|
| `.work/372/prototype/run.sh "$PWD" .work/372/prototype/sweep.py -v` | Exit 0 in 3.107 s wall time. It reported 34 bad copies with actions and events and 25 with actions alone. |
| `bash .work/372/sweep-runner.sh test_aresos_crash_sweep` | `Ran 5 tests in 19.006s`, `OK`. Repeat `Ran 5 tests in 19.366s`, `OK`, with identical counts. |
| `bash .work/372/run-one.sh test_aresos_guardian` | `Ran 110 tests in 6.751s`, `OK`. |
| `bash .work/372/run-one.sh test_aresos_desktop` | `Ran 236 tests in 263.267s`, `OK (skipped=1)`. The existing real JVM scope test requires a user systemd manager, which is absent in isolation. The fake wrapper printed its expected lost-hand-off messages. |

The sweep runner uses a private tmpfs for fixture I/O and the same stripped environment, disabled systemd commands and isolated network as `run-one.sh`. The committed changes are confined to tests and this report. `.work/` has no files over 500 MB.

### Mutation check

`python3 .work/372/make-mutations.py` created seven single-change supervisor copies. `bash .work/372/check-mutations.sh` tested them serially through the isolated runner with each scratch source mounted read-only. All seven changed the baseline and failed with assertion mismatches in 3.466 s total wall time. Times per row are from unittest.

| Scratch mutation | Catch | Time |
|---|---|---:|
| Keep the logout block | `logout/world`, after the block rename, still reports admission blocked after calling off the stop. | 0.405 s |
| Account for a crash twice | `crash/world`, at rest, has two counts instead of one. | 0.222 s |
| Ignore the lock in `begin()` | `stop/world`, after the accounting write, starts Prism with the lock still held. | 0.318 s |
| Clear a latch on stop | `stop/latch`, live at rest, drops `crashes`. | 0.053 s |
| Skip adopting a verified Java | `stop/world`, at entry, latches `killed` over a live game. | 0.287 s |
| Suppress the message window | `stop/auth`, live at rest, has no sign-in instructions visible. | 0.063 s |
| Drop the last stop caller | `restart/world/stop/after-signal`, at the live answer boundary, omits the joining caller. | 0.352 s |

## Open for the lead

These first-replay combinations are outside the failure table pending an expected ending.

| Case | Combinations | Question |
|---|---:|---|
| Death between the supervisor's write and the wrapper's receipt of authorization or PID acknowledgement, for example `quit/loading` or `stop/handoff` | 74 | What should the replacement account when the record and the wrapper disagree about whether the hand-off was accepted? |
| Positive systemd evidence with live Java and no delivered SIGTERM, for example `shutdown/world` at entry or just after the mark | 137 | What reason and Java lifetime should the sweep require before systemd or labwc actually ends the session? |
| Shutdown downgraded before recording its save, for example `shutdown/world` after the open record with systemd negative or silent | 72 | Is the immediate cancel-and-adopt ending sufficient, or must the replacement try the save as a plain stop and show a save-failure window? |
| Reboot retains a standalone exit file before any durable accounting or unresolved launch identity, for example `crash/world` after the wrapper's rename | 95 | Can the reboot attribute this report without the runtime record, and should it change the crash count? |

## Left in order

1. 372b implements the login-bound records, `rest()`, joins and shutdown evidence. Remove the resolved baseline entries. Keep defect 3 as section 13 limit 6 until package 7.
2. 372c moves the pins behind the two start doors.
3. 372d through 372f add styles and OFF, `world off` and `world on` behind the image switch.
4. 372g verifies the real session in a private VM. The fake sweep observes Prism launch requests and scripted wrapper events. Rendered Wayland windows, real Java hand-off, and the desktop's behavior under real session teardown still need the VM pass.
