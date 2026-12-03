# 372b his closed world stays closed

Built in `os/config/usr/libexec/aresos-desktop`, from `docs/design/GATE-2-OFF.md`. Nothing he can see is added, and no part of
the styles, OFF, `world` or `waits`. The sweep's table went from 865 rows to 21. Eight of those are known limit 6. The
other 13 are in "Open for the lead": I know of no row that is left because the supervisor does the wrong thing.

## Built, per section of the note

**Section 4, the records.**
- `Supervisor.login` is `{instance, labwc}`, taken once in `watch_session()` from the labwc that passed the watch's checks, and
  compared whole. A labwc that could not be told is null.
- `login` is on the launch (runtime file, carried through adoption), the stop record, the unresolved end, the window and the
  restart deadline. The existing `instance` fields stay, because release 29 asks for them.
- `choice` is an optional key of `desktop.json`, `{login, what}`, with `closed` as its one value. Any other value is no choice.
- The block file keeps its form. `End.session` is gone: the launch's login says whose end it was.

**Section 5, the event table.** `choose()` writes `closed` with the act that closes the world: in the open stop's one durable
write, alone and durable when nothing runs, with the accounting of his own quit. `accept_start()` ends the choice, the window
and the deadline in one write, for `retry`, a `restart` and door 2. `withdraw_stop()` closes a called-off record and takes its
choice back in one write. No other place touches `choice`.

**Section 5, the rule.** `rest()` is the table of seven rows. A comment marks row 2's place (a style). `waits` joins `closed` in
row 5. Every ending goes through it: the supervisor's start, a launch's accounting, a late report, the stop's end, a window, a
latch when no game runs. `start()` accounts for the ended launch. `settle_left()` then settles the stale stop, the guard's
record and the unresolved end, in that order and once. With a game or a wrapper still there it waits for that end.

**Section 5, evidence.** `judge_session()` runs in every supervisor but the runtime file's first. A logout's block goes. A
shutdown's block or open stop counts on systemd's `stopping`, goes on its clear no, and is `UNCONFIRMED` without an answer: it
blocks nothing, the world stays closed, and an adopted shutdown ends as a plain stop. `retry`, `restart` and door 2 ask again
(`start_refusal()`). The supervisor that ran the shutdown keeps STOPPING unless systemd clearly says no (`ending()`).

**Section 5, rule step 3 and row 3.** A failed watch or a read error on `/proc` proves no exit. The game is adopted and looked
at again each second. A launch whose Java is gone while its wrapper still holds the lock gets the usual 2 s for the
wrapper's word. A start that is owed while the last wrapper still holds the lock waits up to 20 s for it (`lock_at`), instead of
showing `locked` for a moment that passes.

**Section 6.** `join_stop()`: a stop, a logout or a shutdown drops the restart durably, a restart adds no start. `repeat_stop()`: after
the 60 s the answer comes at once, with the record's save, SIGTERM mark and choice kept. Each caller hears the common result and
what became of his own request (`happened()`, `stop_text()`).

**Section 7.** A click in Prism after *quit* consumes `closed`. The launch goes to the disk first, so that its end is accounted for
whatever became of the choice. `retry` over a game clears the window and nothing else.

**The decisions that are gone:** `restore()`, `schedule_restart()`, `settle_stopped()`, `new_session()`, `session_key()`, the lazy
reading of the block in `blocked()`, `admission_blocked`, and the tails of `start()`, `finish_stop()` and `conclude()`.

## Where today's code did something the note doesn't say

- **The wrapper ends a Java whose PID reply was lost.** A replacement finds that Java alive, adopts it and calls his stop off. A
  moment later the wrapper has ended it. The game did not run on, so his stop stands (`called_off_unheard()`), and the failed
  start counts once. A shutdown in that moment had nothing to save: no home had answered yet.
- **`retry` in the two seconds after Java's end**, or during the hand-off, replaced the launch. Its end was then never accounted
  for. It now says "Type retry again in a moment".
- **Prism's own end after his stop** opened `prism_failed`, or latched `killed`, over a world he had closed. It says nothing now.
- **A failed write of an accounting** raised out of `conclude()` and left the next state open. It is logged, the supervisor goes
  on, and the runtime file goes on naming the launch, so that a replacement accounts for it again.
- **A block lifted late** (systemd's clear no on `retry`) left the black screen and the lid block to their own limits. They go now.
- **A quick new login in a kept runtime folder** starts the world without the startup cover, as today: the cover goes with a new
  runtime file. He sees Minecraft's own start once. Not changed here.

## Open for the lead

1. **Twelve rows `restart/*` (`D2` and `R8`): the oracle and section 5 disagree on one moment.** The cases are `restart/world`,
   `restart/handoff`, `restart/quit`, `restart/auth` and `restart/setup`. The cut is between the write that consumes his choice (or
   window) for a restart and `start_prism`.
   - The note: "Accept a start he asked for […]: Consume its choice and clear the old window and deadline before launching or
     replying yes." and row 8: "A restart is owed only after its new start was accepted."
   - The code: after that write the disk holds nothing that would keep the world closed, so the replacement starts it (rule 7).
     Before the write it shows *quit*.
   - The oracle sets `restart_accepted` only when `start_prism` was called, so it wants *quit*, `auth` or `setup_closed` there. No order
     of the two steps can give that: one of them has to be first. 372a corrected the same expectation for `restart/due`.
   - What would settle it: set `restart_accepted` at the write of `desktop.json` that has neither a choice nor an open stop.
2. **One row `shutdown/quit/retry-same|named`, `R17-retry`: the sweep counts one start twice.** `continue_with_retry()` enters `observe()`
   a second time on the same fake runner, and `observe()` never takes its wrapper of `start_prism` off again. `starts` says 2, the
   fake runner was asked once. The row was hidden before: today's code refused that `retry`. `test_aresos_guardian` checks the same
   path with one start (`test_a_shutdown_nobody_can_confirm_leaves_the_home_usable_and_the_world_closed`).
3. **`stop/loading/late-wrapper`, two rows `R3` beside the six `D3` ones.** I count them to known limit 6. They are the same start,
   admitted like a click of his own, with its supervisor dying in the hand-off: the start he did not want is then retried after its
   crash delay.

I changed nothing in `expected()`, the cases or the machinery. The table holds these rows with their reason beside it.

## Tests that changed, with the note's sentence

| Test | What it pinned | The note |
|---|---|---|
| `test_aresos_guardian`, `test_the_admission_block_is_bound_to_the_session` (removed) | A block read at every question, under a key taken anew each time, and a logout's block that a second supervisor inherits | "Take the key once from the supervisor's own session"; "Remove this login's logout block." `ClosedTest` has the new form. |
| the same module, `test_a_replacement_supervisor_calls_the_stop_off_or_goes_on_with_it` | A shutdown that goes on as one without any evidence | "A replacement needs positive evidence of its own. […] In either case finish an adopted shutdown as a plain stop." Both cases are in it now. |
| the same module, `test_the_next_start_closes_a_record_whose_launch_is_gone` | STOPPING from the block alone | "Never select STOPPING from the old kind alone." |
| the same module, `test_every_stop_holds_the_lid_block_and_lets_go_when_the_session_goes_on` | The same, for the lid block | the same |
| the same module, `test_the_new_windows_and_the_new_keys_through_r28s_key_list` | One new key | Section 4: `choice` is the second one. |
| `test_aresos_guardian_loop`, `test_a_game_that_ignores_sigterm_is_never_killed_and_no_second_game_starts` | A second wait of 60 s | "After them the close goes on being settled, and the request is answered without another wait." |
| `test_aresos_desktop`, three fixtures (`dead_launch`, the authorized start, the replaced logout) | A launch and a stop without a login | "A record with no login key at all belongs to no current login." They write what this version writes. |

`FakeRunner` in `test_aresos_desktop` got `system_stopping()` (no answer), and its `end()` lost the session.

## The numbers

| The sweep | Before | Now |
|---|---:|---:|
| Baseline rows | 865 | 21 |
| Mismatches in `test_sweep` | 19,798 | 102 |
| Cases, distinct cut images | 80, 1,558 | 80, 1,526 |
| Replay endings judged | 44,848 | 43,745 |
| Distinct endings, distinct state and reason pairs | 156, 13 | 195, 12 |

| Left in the table | Rows | Mismatches | Why |
|---|---:|---:|---|
| `stop/loading/late-wrapper`, `D3` and `R3` | 8 | 60 in the sweep, 1 named | Known limit 6 |
| `restart/*`, `D2` and `R8` | 12 | 42 | Open 1 |
| `shutdown/quit/retry-same`, `R17-retry` | 1 | 1 named | Open 2 |

All runs on commit `3c426536`, one after the other, with `nice -n 15`. The commit that ends the step adds this report and the
pending list, and no code.

| Command | Result |
|---|---|
| `bash .work/372/sweep-runner.sh test_aresos_crash_sweep` | `Ran 9 tests in 28.196s`, `OK` |
| `bash .work/372/run-one.sh test_aresos_guardian` | `Ran 138 tests in 8.899s`, `OK` (110 before) |
| `bash .work/372/run-one.sh test_aresos_guardian_loop` | `Ran 53 tests in 138.388s`, `OK` |
| `bash .work/372/run-one.sh test_aresos_prism_start` | `Ran 22 tests in 12.906s`, `OK` |
| `bash .work/372/run-one.sh test_aresos_desktop` | `Ran 236 tests in 272.917s`, `OK (skipped=1)`, the JVM scope test that needs a user manager |

Nothing ran on a real session, a real Java or a real systemd. The note's 372g does that.

### Mutations of the new lines

36, each in a scratch copy that `ARESOS_SWEEP_DESKTOP` put over the supervisor inside the sandbox. At least one of the two
modules catches every one. "Sweep" is `test_sweep` or a named check of it. In the first pass neither module caught 12, 17 and
22. Each has a test now, and those three and 8 (which only the sweep caught) ran again with the new tests.

| # | Scratch mutation of the supervisor | `test_aresos_guardian` | Sweep |
|---:|---|---|---|
| 1 | The open stop does not write closed | `test_a_request_after_the_overrun_is_answered_at_once_and_keeps_the_close` and 13 more | yes |
| 2 | A stop with nothing running writes no choice | `test_a_choice_that_cannot_be_written_still_holds_and_is_said` and 5 more | yes |
| 3 | The block is published before the choice | `test_with_nothing_running_his_choice_is_durable_before_the_block_and_the_answer` | yes |
| 4 | A start he asks for keeps his choice | `test_a_start_he_asks_for_ends_his_choice_before_anything_is_launched` and 1 more | yes |
| 5 | The deadline outranks his choice | `test_a_choice_that_cannot_be_written_still_holds_and_is_said` and 2 more | yes |
| 6 | A choice is compared by its instance alone | `test_a_login_is_compared_whole` and 2 more | yes |
| 7 | A window is compared by its instance alone | `test_a_login_is_compared_whole` and 1 more | yes |
| 8 | A logout's block is inherited | `test_a_block_that_cannot_be_written_or_removed_holds_and_goes_in_this_supervisor` | yes |
| 9 | A shutdown is inherited without evidence | `test_a_choice_that_cannot_be_written_still_holds_and_is_said` and 5 more | yes |
| 10 | A replacement does not ask systemd | `test_a_block_that_cannot_be_written_or_removed_holds_and_goes_in_this_supervisor` and 7 more | yes |
| 11 | Another login's end decides here | `test_a_record_without_a_login_or_with_an_unknown_choice_is_no_word_of_his` and 1 more | yes |
| 12 | A late end overrides his newer stop | `test_a_late_word_on_an_older_launch_changes_nothing_he_asked_for_since` | no |
| 13 | An unwritten end is forgotten in the runtime file | `test_an_end_that_cannot_be_recorded_is_accounted_for_by_the_next_supervisor` | no |
| 14 | A stop that joins a restart leaves it in place | `test_a_dropped_restart_is_what_every_caller_hears` and 1 more | yes |
| 15 | A request after the overrun begins a new stop | `test_a_request_after_the_overrun_is_answered_at_once_and_keeps_the_close` | yes |
| 16 | A call-off keeps the choice | `test_a_call_off_that_cannot_be_recorded_is_done_again_by_the_next_supervisor` and 4 more | yes |
| 17 | The guard's record is applied over a hand-off | `test_the_guards_record_waits_until_nothing_can_write_any_more` | no |
| 18 | A start does not wait for the wrapper to let go | `test_a_start_that_is_owed_waits_for_the_wrapper_to_let_go_of_the_lock` | yes |
| 19 | A read error proves an end | `test_an_error_while_looking_at_java_proves_no_end` | no |
| 20 | A watch that fails proves an end | `test_an_error_while_looking_at_java_proves_no_end` | no |
| 21 | Retry starts over an end that is not accounted for | `test_retry_waits_for_an_end_that_is_still_being_accounted_for` | no |
| 22 | Prism's end opens a window after his stop | `test_what_prism_does_after_he_closed_the_world_opens_no_window` | no |
| 23 | Door 2 consumes the choice before the launch is on the disk | `test_a_start_he_asks_for_ends_his_choice_before_anything_is_launched` | yes |
| 24 | A lost hand-off undoes his stop | no | yes |
| 25 | The next supervisor does not wait for the wrapper's word | no | yes |
| 26 | A called-off shutdown leaves its reminder | `test_an_unconfirmed_shutdown_whose_save_fails_leaves_an_ordinary_game` | no |
| 27 | An unconfirmed shutdown lets the restart timer run | `test_a_choice_that_cannot_be_written_still_holds_and_is_said` | no |
| 28 | A shutdown's end is not asked about again | `test_a_logout_that_joins_a_stop_hears_whether_it_happened` and 1 more | no |
| 29 | The black screen stays when the shutdown does not go on | `test_the_supervisor_that_ran_the_shutdown_goes_on_only_on_systemds_clear_no` | no |
| 30 | A failed start in a stop is not counted | no | yes |
| 31 | A start in the hand-off that ends in a stop latches unsaved | `test_a_launch_in_hand_off_is_waited_for_and_then_closed` | yes |
| 32 | A repeated stop signals nothing | `test_a_request_after_the_overrun_is_answered_at_once_and_keeps_the_close` | no |
| 33 | A request for an earlier login's stop leaves no choice here | `test_a_stop_of_an_earlier_login_gets_this_logins_choice_only_when_he_asks_here` | no |
| 34 | A restart does not consume closed | `test_a_start_he_asks_for_ends_his_choice_before_anything_is_launched` and 1 more | yes |
| 35 | The window goes with a stop that finds nothing | `test_a_window_that_waits_for_him_outlasts_a_stop_with_nothing_running` | yes |
| 36 | Conclude arms no deadline on the disk | `test_a_choice_that_cannot_be_written_still_holds_and_is_said` and 8 more | yes |

## Left in order

1. The lead's answers to "Open for the lead", then the review.
2. 372c moves the pins behind the two start doors.
3. 372d through 372f add styles and OFF, `world off` and `world on` behind the image switch. A style is row 2 of `rest()`, and its
   settings write belongs before `close_record()` closes a confirmed stop. `waits` is a second value in `chosen()` and row 5.
4. 372g verifies rendered Wayland windows, real Java hand-off and real session teardown in a private VM.

# 372a crash sweep (the state before 372b)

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
