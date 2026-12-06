# Home style switch

## 380a

### Plan before implementation

| Who writes the settings file | What happens under the exclusive flock on the settings directory |
|---|---|
| The supervisor, for either home pick and for replay of an open Picture stop | Try the lock without waiting in the event loop. Read the current file inside it, merge the pick, flush the temporary file, rename and sync the directory before releasing it. Include a missing `picture = black` in the same Picture write. An explicit pick may replace unreadable settings. Replay leaves unreadable settings alone. Contention raises its own error and keeps an owed pick open for the minute retry. With no open stop, tell the owner to pick again. |
| The command, for any ordinary setting | Wait at most five seconds for the same lock, then read the current file, including the missing-file case, merge and replace it under the lock. Release it before showing the indicator. At the deadline report that another change is still being saved, without reading stale values or writing. |
| The command, after the keeper gives up | Ask the supervisor first, holding no lock. Only a failed connection with positive evidence of absence leads to the recovery checks. Revalidate the login note at the write, exclude a listening supervisor and hold the nonblocking game lock through the same locked read, merge, rename and directory sync as an explicit supervisor pick. The keeper must invalidate the note before another supervisor starts. |

| Answer to `set home` | Exit |
|---|---|
| `saved` with the supervisor's line, including a durable Minecraft pick with a latched fault or a memory wait. A running or starting world still needs the requested style on disk. A successful keeper write also reports the pick. | 0 |
| `pending` with the reason a confirmed Picture stop still owes its pick, including a close overrun. | 0 |
| `unchanged` with the refusal or write error. Without an owed retry, tell the owner to repeat the pick. | 1 |
| Could not confirm the change after a connection succeeded but its reply was lost, late or unreadable, or after a failed connection without all three recovery proofs. No local write. | 1 |
| Switch absent or invalid arguments, with the existing unavailable or usage answer. | 2 |

Each recovery proof has a case where it is insufficient alone.

- A keeper can give up while its former supervisor's game still runs. A note can also outlive a login in a kept runtime directory. Match its labwc PID **and start ticks** to this login's live labwc, including its user and runtime directory. A reused PID fails that check.
- A supervisor can die while Java still holds the game lock. A starting supervisor can also lack a listener. A full socket queue, permission error or accepted connection followed by silence gives no proof of absence.
- A supervisor in Picture or still loading Prism can have a free game lock. Take the wrapper's actual lock without waiting, and keep it through the recovery write. A failed lock probe cannot authorize a pick.

### Plan after the brief correction

Keep the writer, exit-code and three-proof tables above. The supervisor takes the directory lock without waiting. Every writer syncs the settings directory before unlocking. Home writes also sync writable ancestors. This changes the older indicator test that required zero directory syncs. The indicator still runs after unlock. The command sends the world request before taking any lock. A refusal or missing socket at connect time alone allows the recovery checks to begin. A missed reply after connecting ends the command with exit 1.

Serialize the keeper's note removal before spawn with the recovery transaction on the runtime directory. Inside recovery, check the note against this login's live labwc, probe the socket without waiting for a reply, and hold the free game lock. Under the settings lock read the open confirmed styled stop from desktop.json. If it names a launch, first sync the newer pick and that ID beside it, then read and merge settings. Replay uses a matching pick even across a crash between those writes. Keep the pick until the close and accounting are durable. A later supervisor home write retires it. An old or malformed pick supplies no authority. The matching keeper choice is itself an explicit pick. Neither command starts a world locally.

The switched command's reply carries the pick outcome as well as the existing world operation status. A refused switch, including one refused while someone else's stop is in flight, is unchanged. The result text fits one line. Keep the published image's usage and recovery terminal as they were. The following conflict is the first builder's history, resolved by the revised brief.

### Stopped at a conflict with Gate 2 replay

1. On a switched image the owner picks Picture. The supervisor durably records the confirmed save and SIGTERM. Java exits and its lock becomes free. The supervisor dies before closing the styled stop in `desktop.json`. This cut is possible even after Picture has reached disk.
2. The remaining supervisor attempts fail before settling that record. After the fifth failure the keeper opens its terminal. The current labwc matches the note, the socket has no listener and the game lock is free.
3. The owner picks Minecraft in the terminal. Under 380a all three proofs hold. The command writes `home = minecraft` durably and answers `saved`. That settings transaction leaves the older confirmed Picture stop open in `desktop.json`.
4. On the next login the supervisor reads Minecraft, finds the open confirmed stop and proves the old game is gone. Gate 2 section 6 explicitly requires replaying Picture for this pair of files. In the code, `settle_left()` reaches `commit_style_end()`, which writes Picture before accounting for the launch and closing the record. The owner gets Picture again.

The same stored values can result from a crash before the first Picture write, without any later keeper pick. Gate 2 requires Picture in that history. Home styles section 6 and the two-way keeper escape require the owner's later Minecraft pick to survive in the other history. The directory flock orders the writes in both histories. None of the three proofs identifies which pick the next login owes. The brief needs a rule for how the keeper's pick supersedes the older style while preserving the confirmed save and launch accounting.

**Verified.** `nice -n 15 bash .work/380/sweep-runner.sh test_aresos_guardian` printed `Ran 315 tests in 3.957s` and `OK`. Its existing `test_power_minecraft_open_confirmed_stop` starts the fake supervisor with that pair, verifies Picture and checks the old launch was accounted for. The keeper interaction above is traced from the proposed rules. The test exercises the replacement's replay only.

**Done and left.** Pre-code plan and conflict recorded. Settle the recovery ordering first, then implement 380a and demonstrate the requested failures and passes. The later build order is 380b, 380c, 380d, 380e and 380g. The brief records 380f as studied. No files over 500 MB in `.work/`.

### 380a implementation

**Done.** All settings writers now lock the settings directory before reading the choices and hold it through the rename and directory sync. The command can wait five seconds. The supervisor makes one nonblocking attempt. An open confirmed stop preserves its pick and retries after a minute. With no debt, a busy writer tells the owner to pick again. An ordinary indicator change shows its plate after unlocking.

On a switched image the command asks the existing world operation. The world reply carries a separate `pick` field. The command's one-line answer starts with `saved`, `pending` or `unchanged`. The latter exits 1. A lost answer also exits 1 and makes no local pick. An already starting or running game keeps its launch and gets a durable Minecraft pick. A repeat during a memory wait checks the stored choice under the lock without taking an extra pressure sample. A Picture pick writes a missing `picture = black` with `home = picture`.

The keeper records its verified labwc identity at its fifth failure and revokes the note before another supervisor start. Recovery checks the live identity again, probes for a listener and holds the game lock through the write. A shared lock on the runtime directory excludes the keeper's exclusive revocation during this transaction. The keeper command only reads the supervisor's accounting. When it finds a confirmed open Picture stop, it syncs the launch-bound pick in the state directory before writing settings. The matching replay completes the accounting once and retires the pick after durable closure.

**Design decisions and gaps.**

- The amended brief settles the older Picture replay in the first builder's example. A matching keeper pick carries the owner's explicit instruction across the crash before the settings write. Ordinary unattended replay still leaves unreadable settings intact.
- A supervisor can die after renaming a closed record but before syncing its directory. A keeper that only reads the visible close could return success for Minecraft, then lose it to the old open stop after power loss. The keeper syncs the state directory before relying on that observation. An unreadable state directory with an I/O error gives an unconfirmed answer.
- The keeper's shell uses the system PATH, which excludes `/usr/libexec`. The image installs the settings command there. Its terminal prints both absolute commands so the owner can type them as shown.
- On a switchless image the command keeps the published `get` output and usage. With the switch it also reports `picture`. Valid stored styles survive ordinary writes on both images. Only home writes sync writable ancestors. Every writer now syncs the settings directory itself, as required by the revised brief.

### Red checks

Each row was exercised in the named settings or guardian module with the same isolated runner as the green run. The temporary changes were confined to the worktree.

| Rule | What made the test red |
|---|---|
| Merge after the preceding writer | Removing the writer's directory flock lost `look` in both the clean-file and missing-file cases of `test_simultaneous_writers_merge_after_a_clean_or_missing_read`. |
| Hold the lock through directory sync | Removing the flock let a second exclusive lock succeed in `test_ordinary_indicator_syncs_only_the_locked_folder_and_unlocks_before_the_plate`. |
| Bounded command wait | Bypassing the lock reached the forbidden read in `test_busy_command_stops_at_five_seconds_without_reading`. |
| Ask the supervisor without holding the lock | Taking it before the socket request prevented the stand-in supervisor from acquiring it in `test_command_sends_one_world_request_over_the_socket`. |
| Immediate supervisor attempt | Allowing a five-second wait hit the forbidden sleep in the busy-folder tests for an owed pick and both no-game picks. |
| Retry schedule | Changing the minute to one second failed the 59-second check. Arming a retry without a debt failed the no-game checks in both directions. |
| Retry a debt, preserve unreadable bytes | Treating contention as an unreadable file closed the confirmed stop in `test_busy_folder_defers_a_confirmed_pick_without_blocking_the_loop`. Removing the actual unreadable-file guard replaced the dangling link in `test_only_an_explicit_pick_can_replace_a_dangling_settings_link`. |
| Published output | Exposing the new field and usage without the switch failed the verbatim image-output and hidden-usage tests. |
| Old settings survive a writer crash | Truncating the target before rename left empty bytes when the child exited at that cut in `test_writer_death_before_rename_leaves_old_settings_and_releases_lock`. |
| Picture stays black | Omitting the black choice failed the exact stored-object assertion for the Picture pick in `test_each_name_and_value_is_saved_alone_and_read_back`. |
| Exit code describes the pick | Reversing the exit mapping failed all six style/outcome combinations in `test_client_asks_without_lock_and_reports_the_pick_even_when_game_status_differs`. |
| A late or lost answer authorizes no local write | Treating post-connect errors as absence saved locally on timeout and reset in `test_connected_but_late_lost_or_invalid_reply_never_uses_the_note`. |
| A latched fault and a close overrun have different pick outcomes | Using `unchanged` for both failed the latch matrix's `saved` assertion and `test_overrun_after_confirmation_is_a_pending_pick`. |
| Repair the stored style while Minecraft starts or runs | Omitting the active-launch write left Picture in `test_preserve_prism_wrapper_and_live_java`. |
| A repeated wait reports a stored choice | Before the repeat checked the file, `test_repeat_during_memory_wait_saves_the_explicit_pick` got `saved` with a missing file and with Picture still on disk. |
| Current keeper note | Bypassing the proof admitted the no-note, other-login, reused-PID and foreign-labwc cases of `test_absence_of_each_proof_old_login_and_reused_pid`. |
| No listening supervisor | Bypassing the second socket probe admitted the listener that appeared after the first connection failed in the same test. |
| Proven free game lock | Bypassing the lock admitted the held-lock and uncheckable-lock cases in the same test. |
| Keeper note and terminal lifecycle | Omitting publication left no note at terminal open. Omitting revocation left one at spawn. Enabling the text unconditionally revealed the commands on a switchless image. All three failed the keeper terminal test. |
| Recovery write order | Writing settings first failed `test_keeper_pick_survives_either_cut_and_closes_only_its_launch` in both directions and at both cuts. The test checks the pick file and directory sync before the settings rename. |
| Match the launch and finish its accounting | Disabling the override lost Minecraft on replacement. Accepting a foreign launch changed the ordinary Picture replay in `test_foreign_or_unreadable_keeper_pick_cannot_change_replay`. |
| Retire the override | Removing it before durable close failed `test_keeper_pick_remains_until_accounting_is_durable`. Omitting retirement left it after close in the two-cut test or after a later supervisor write in `test_preserve_prism_wrapper_and_live_java`. |
| An open stop without a keeper pick still owes Picture | Suppressing the ordinary replay failed `test_power_minecraft_open_confirmed_stop`. |
| A visible closed stop survives the next power cut | Before the state-directory sync, `test_visible_closed_record_must_be_durable_before_the_way_out` got exit 0 despite the injected failure to confirm the close. |

**Left in order.** Fresh 380a review, then 380b (view liveness and state), 380c (OFF presentation), the first PR review, 380d (outside controls), 380e (in-world controls) and 380g (switch removal and VM pass). The brief records 380f as studied.

**What the code does not show.** The keeper and labwc failure scenarios ran against stand-ins. Storage cuts use injected failures, a child exiting before rename, and the sweep's durability model. The real keeper terminal, compositor and power-loss behavior on this laptop still need an image-level check. Local Python was 3.14. All four changed Python sources parsed with the 3.12 grammar.

### Verified locally

Each row gives the last unmodified run of that module.

| Command | Result |
|---|---|
| `nice -n 15 bash .work/380/run-one.sh test_aresos_settings` | 39 in 1.469 s, OK (2 skipped) |
| `nice -n 15 bash .work/380/sweep-runner.sh test_aresos_guardian` | 323 in 4.229 s, OK |
| `nice -n 15 bash .work/380/sweep-runner.sh test_aresos_stop_timelines` | 7 in 4.985 s, OK |
| `nice -n 15 bash .work/380/sweep-runner.sh test_aresos_crash_sweep` | 12 in 132.967 s, OK |
| `nice -n 15 bash .work/380/sweep-runner.sh test_aresos_desktop` | 240 in 270.206 s, OK (1 skipped) |

621 tests across five modules, 618 passed. Two indicator integrations require their private namespace. The JVM scope test requires a user systemd manager. The fake-runner crash sweep matched its existing baseline (D3 25, R3 31). It reported 22,456 second world-off replays and 21,884 second world-on replays. An early guardian run caught the PID-less hand-off being described as running. It now reports starting through that hand-off.

Gate 2 limit 12 documents the two-way recovery. Limit 31 is retired. The requested `rebind.py pending` reported `pending: 37 bound files differ from the active bindings, 0 removed`. `git diff --check` passed. No files over 500 MB remained under `.work/`.

## 380b

### Plan before implementation

| Sender and receiver | Message and timing |
|---|---|
| Supervisor to its current helper, private status socket | A fresh switched `world off --style picture` sends `{"op":"view_ping","ping":N}`. One increasing positive integer per question in this supervisor's lifetime. Keep one caller and a monotonic two-second deadline in the selector loop. A concurrent style request gets its own unchanged answer. An ordinary stop or teardown can still run. |
| Helper to the current authenticated 1.3 home holding `search_view` | Event `view_ping` with `ping:N`, once. Bind the question to this connection for one second from dispatch. No search grant or no connection gives a negative answer. |
| That home to the same helper | Request `view_alive` with `ping:N` and an ordinary request ID. Schedule one callback on GTK's drawing loop, then post the write back to the original socket worker without waiting. A replaced peer gets nothing. The existing unnumbered keyboard beat and focus messages cannot answer a question. A numbered reply never refreshes the beat. |
| Helper to supervisor | Status event `view_alive` with `ping:N, alive:true/false`. A positive must match the pending question, current helper socket and both deadlines. On timeout, failed send, loss or replacement, finish unchanged. Clear the question before invoking the caller. Only a fresh successful answer starts the existing styled stop. An accepted open stop, including a retry of its owed write, uses its existing replay path. |
| Supervisor to helper to screens subscribers | With the image switch, add effective `style` and boolean `waits` to each state snapshot, including the first. Change the state sequence when either changes. Carry style to `screens` and include `"waits":"memory"` only during a waiting start. Without the switch both packets keep their existing fields. |

A recent beat, focus, pid, status ack, old number, duplicate answer, replacement view or replacement helper cannot prove that the current drawing loop ran. A helper can still read sockets while GTK is stuck. Conversely, an idle but healthy home need not hold the keyboard or have any search surface open. An old peer, full socket, busy loop or late delivery can cost a healthy home this attempt. It can try again. A process can die immediately after a valid answer. This is a point-in-time check. No timer for this question signals the home, changes focus or keeps GTK busy. The one-second view budget in HOME-OUTSIDE fits inside the brief's two seconds for the whole exchange.

### Implementation

**Done.** The supervisor asks on its private nonblocking helper socket before the first write or save of a fresh Picture request. Its ordinary event deadlines still run. The caller gets one reply, including when a competing stop or helper failure cancels the check. The helper matches the number and the exact search connection. The native home's socket reader posts a one-shot GTK callback, which can answer only on its original connection. A later drawing turn cannot send an old answer through a replacement helper. An unnumbered beat still follows the existing keyboard watchdog.

The switched state includes the effective style and the memory wait at startup, on change and on heartbeat. The wait follows a live waiting choice. It clears when a stop takes over or a storage error prevents admission, even if the state still reads OFF with reason `waits`. A `screens` subscriber gets style even with no named outputs. The two shell 1.3 examples and the HOME-OUTSIDE protocol tables give the wire shapes.

**Design decisions.** Section 5 said “any view” could answer. Such an answer could trade the owner's hotbar for a home with no search. The brief and section 6 require the current authenticated home with `search_view`. Section 6's one-second view deadline fits within the brief's two seconds for the entire exchange. Section 6's notice belongs to 380c. The caller gets the refusal here. Two simultaneous style picks keep the first check and immediately refuse the second. An independent stop or teardown takes precedence over an outstanding check. An already accepted stop can finish after the view disappears.

**Left in order.** Fresh 380b review alongside 380a's review fixes, 380c, review of the first PR, 380d, 380e, then 380g and its VM pass. The brief records 380f as studied.

**What the code does not show.** A drawing turn proves responsiveness at the instant of the answer. A busy but working home can miss a deadline, and a home can exit during the subsequent save. The end-to-end wire test pauses and releases the drawing callback and uses a stand-in game. The owner's actual compositor, game and memory pressure during a switch remain for the later image pass.

### Red checks

Each change below was exercised in an isolated named module, then removed from the production source.

| Rule | What made its test red |
|---|---|
| A fresh pick asks before touching the world | Against the original supervisor the guardian test saw a save request and an open stop before any home ping. |
| No home, or a home without the search | Reporting success on absence changed both expected negative status replies to true in the helper's absence and missing-grant test. |
| A hung home or an old view that ignores the event | Treating expiry as success changed the hung-home test's answers to true, including the late reply read before the timer tick. |
| The current number at both ends | Removing the number comparisons let an older answer authorize the new save in guardian and acknowledge the new question in shell search. |
| The view that received the question | Removing the connection comparison let the replacement view answer its predecessor's question. |
| The same live helper, within two seconds | Keeping the pending check across helper failure allowed the replaced helper's answer. Removing the supervisor's deadline check accepted a reply delivered after two seconds before its next tick. Both failed the guardian test. |
| Only one style request waits | Removing the busy refusal left the second caller waiting when the test expected its immediate unchanged reply. |
| Ordinary stops still work | Removing cancellation at ordinary stop entry let the later ping start a second save after the plain stop had finished. |
| The ping and the keyboard watchdog are independent | Counting a numbered echo as a beat changed the keyboard timestamp. Counting a missed ping as silence incremented `home_silent`. Treating an unnumbered beat as the echo accepted a question just by opening the search. Each change failed the shell search tests. |
| One drawing turn, even without keyboard focus | Answering directly on the socket worker made the end-to-end test time out waiting for the drawing callback. With the callback, the unfocused home carried the request through a confirmed save to Picture on disk. |
| An accepted replay never asks again | Adding a ping before committing a replayed pick produced one question in the power-cut test where it required zero. |
| Published-image packets | Emitting style and waits unconditionally added two keys to the switchless state. Emitting style without a switched state changed the existing screens wire example. |
| Style and memory wait reach subscribers | The original supervisor lacked the switched fields. Removing the helper's memory field suppressed the wait-only screens event. Reporting every OFF (`waits`) as a memory wait failed the storage-error and accepted-logout cases. |
| The state packet fits | Padding the switched state by 4096 bytes made the packet-size assertion measure 4222 bytes. |
| Drawing stays responsive | Returning the worker-post result from the GTK callback returned true. The wire test failed its check that GLib removes the idle source after one turn. |
| A queued GTK answer stays on its original connection | Sending on whichever peer was current put the old ping number on the replacement socket and failed the reconnect test. |
| The supervisor keeps serving while it waits | Sleeping for two seconds after the socket send made the second socket caller miss the in-flight check and broke the existing successful Picture command. |
| A home can answer without the keyboard | Requiring focus before dispatch left the unlocked home's ping event list empty. |
| The helper gets a new sequence for style and wait changes | Comparing only the older snapshot fields left the preceding Picture state on the wire when Minecraft started waiting for memory. |
| Old helper protocol before a style arrives | Dispatching a ping in legacy state added an event. Interpreting an unknown extra field on a legacy keyboard beat rejected a formerly accepted request. Both failed the switchless helper test. |

### Verified locally

Each row gives the last unmodified run of that named module. The runners isolated the session and ran one module at a time.

| Command | Result |
|---|---|
| `nice -n 15 bash .work/380/sweep-runner.sh test_aresos_guardian` | 328 in 4.245 s, OK |
| `nice -n 15 bash .work/380/sweep-runner.sh test_aresos_guardian_loop` | 59 in 147.997 s, OK |
| `nice -n 15 bash .work/380/sweep-runner.sh test_aresos_stop_timelines` | 7 in 5.801 s, OK |
| `nice -n 15 bash .work/380/sweep-runner.sh test_aresos_crash_sweep` | 12 in 132.209 s, OK |
| `nice -n 15 bash .work/380/sweep-runner.sh test_aresos_desktop` | 240 in 261.743 s, OK (skipped=1) |
| `nice -n 15 bash .work/380/run-one.sh test_aresos_shell_guardian` | 31 in 0.152 s, OK |
| `nice -n 15 bash .work/380/run-one.sh test_aresos_shell_search` | 78 in 0.364 s, OK |
| `nice -n 15 bash .work/380/run-one.sh test_aresos_shell_open_apps` | 35 in 3.311 s, OK |
| `nice -n 15 bash .work/380/run-one.sh test_aresos_home` | 60 in 33.919 s, OK |
| `nice -n 15 bash .work/380/run-one.sh test_aresos_shell_home` | 17 in 0.046 s, OK |
| `nice -n 15 bash .work/380/run-one.sh test_aresos_shell_views` | 45 in 1.590 s, OK |
| `nice -n 15 bash .work/380/run-one.sh test_aresos_shell_protocol` | 22 in 0.745 s, OK |

934 tests across 12 modules, 933 passed. The desktop JVM scope test skips without a user systemd manager. The crash sweep matched its existing D3 (25) and R3 (31) baseline, including 22,456 second world-off replays and 21,884 second world-on replays. The initial guardian red run showed the unguarded save. Early helper runs also caught a test method shadowed by a fixture attribute and a test sending the legacy state while expecting a switched one. Both test setups were corrected before the failure injections above.

Local execution used Python 3.14. Parsing all ten changed Python sources and the generated stand-in helper with the Python 3.12 grammar succeeded. The requested `rebind.py pending` reported `pending: 37 bound files differ from the active bindings, 0 removed`. All 37 recorded hashes matched the worktree. `git diff --check` passed. No files over 500 MB remained under `.work/`.

## 380a, after the review

The fix round addresses all seven A1 findings on top of 380b. Each regression below ran against the unfixed
branch before its implementation changed. The guardian run printed `Ran 336 tests in 4.323s` and
`FAILED (failures=11)`. The settings run printed `Ran 41 tests in 3.698s` and `FAILED (failures=2, skipped=2)`.

| A1 finding | Change and test |
|---|---|
| Blocking 1. An older Picture stop reverses a newer keeper pick | The way out binds the keeper pick to an open styled launch before attempting settings, including during an unconfirmed hand-off. `test_keeper_pick_wins_when_replacement_confirms_a_failed_handoff` had a successful Minecraft pick followed by Picture. It now replays Minecraft after the replacement accounts for the wrapper's report that Java never ran. |
| Blocking 2. Busy changes a choice or its timer | No-game changes acquire the settings lock before staging or altering the wait. The reply asks for a repeat and says nothing changed. `test_busy_world_on_from_closed_does_not_start_on_replacement`, `test_busy_repeat_world_on_preserves_the_memory_sampler` and `test_busy_picture_does_not_cancel_the_memory_wait` reproduced the three effects. They now compare the saved bytes and in-memory timers, then drive a replacement or a fresh memory sample. |
| Blocking 3. A memory-only confirmation returns `pending` | `test_unrecorded_handoff_confirmation_is_retried_without_promising_the_pick` used to get `pending` when the save confirmation write failed. It now gets `unchanged` with the minute retry. It checks both the running supervisor's retry and a simulated reboot that uses the bytes from the failed write. |
| Blocking 4. A direct supervisor races the way out | Every supervisor takes the exclusive runtime-directory lock and removes the note before state is loaded. It holds the lock through listener creation. `test_direct_supervisor_start_waits_for_the_way_out_before_loading_state` starts the direct entry at recovery's second probe. Before the fix its stand-in loop loaded Minecraft with the note still present. Now it loads Picture after the recovery write and sees the note removed. |
| Blocking 5. A stop with no launch reverses a keeper pick | The same eligibility rule requires a launch ID when the keeper binds a pick and when the supervisor replays a styled stop. `test_confirmed_stop_without_launch_cannot_reverse_keeper_pick` used to restore Picture after the keeper saved Minecraft. It now closes the damaged stop and preserves Minecraft. |
| Smaller 1. A durable pick is reported as uncertain or still owed | The recovery command reports `pending` when a confirmed pick file survived a failed settings write. The supervisor reports `saved` when the settings write survived and the accounting close failed. `test_keeper_pick_survives_either_cut_and_closes_only_its_launch` failed in both directions before the settings rename, and `test_failure_at_record_close` got `pending`. `test_keeper_write_failure_before_confirmation_only_promises_a_conditional_replay` checks the `unchanged` reply when the save is still unconfirmed. |
| Smaller 2. The write and reply use different keeper reads | The stop resolves the keeper choice once per attempt. `test_picture_repeat_uses_one_keeper_read_for_the_write_and_reply` fails the first read only. It used to write Minecraft and report the Picture request saved. It now writes Picture from the same resolution used for the reply. |

Three adjacent cases came up in the fix round. An unconfirmed stop can now have a keeper file, so an unsaved
close retires it only after accounting reaches disk. A deadline reached while the wrapper still holds the lock
used to describe an unrecorded confirmation as pending in the text even after the status was corrected. The reply
now says what the supervisor is waiting for. The first replay fix also let a conflicting repeat enter `rest()`
and trigger a second read if the background check was due. A conflicting repeat now leaves the scheduled
attempt alone. The extra guardian run printed `Ran 338 tests in 4.825s` and `FAILED (failures=2)` for the
deadline and conflicting-repeat assertions before those fixes.

The 380b liveness check still precedes a fresh Picture attempt. Replays use the accepted stop without asking the
home again. Recovery still relies on the live labwc identity, an absent listener and a free game lock.

### Verified locally

| Command | Result |
|---|---|
| `nice -n 15 bash .work/380/sweep-runner.sh test_aresos_guardian` | 338 in 4.548 s, OK |
| `nice -n 15 bash .work/380/run-one.sh test_aresos_settings` | 41 in 1.764 s, OK (2 skipped) |
| `nice -n 15 bash .work/380/sweep-runner.sh test_aresos_stop_timelines` | 7 in 4.882 s, OK |
| `nice -n 15 bash .work/380/sweep-runner.sh test_aresos_crash_sweep` | 12 in 144.384 s, OK |
| `nice -n 15 bash .work/380/sweep-runner.sh test_aresos_desktop` | 240 in 284.523 s, OK (1 skipped) |
| `nice -n 15 bash .work/380/sweep-runner.sh test_aresos_guardian_loop` | 59 in 149.813 s, OK |

697 tests across six modules, with 694 passes and three skips. The crash sweep matched the existing D3 (25)
and R3 (31) baseline. It covered 22,456 second world-off replays
and 21,884 second world-on replays. The settings module skipped two indicator integrations at their private
namespace prerequisite. The desktop module skipped the test that requires a user systemd manager. It also
printed the same subprocess resource warning as the prior branch run. The PID named by this run was gone
after the module finished. The four changed Python sources parsed with the Python 3.12 grammar.

Gate 2 records the changed rules. The binding update printed
`pending: 37 bound files differ from the active bindings, 0 removed`. All 37 pending hashes verified.
No files over 500 MB remained under `.work/`.

**What still needs a real session check.** The direct-start race used a simulated socket probe and a real
file lock. The storage tests used write failures and replayed the saved bytes. The keeper terminal, a real
login and a physical power cut remain for the image-level check.

**Left in order.** Fresh review of these fixes and 380b, 380c, review of the first PR, 380d, 380e, then 380g
and its VM pass.

## 380b, after the review

| B1 finding | Change and test |
|---|---|
| Blocking. An echo can start a save after the home exits or is told to end | The question belongs to one watched home. Its exit, a termination signal from the supervisor or a new watch ends the check with `unchanged`. The echo must still match an eligible watch whose child or adopted pidfd is live when read. `test_home_exit_cancels_the_pick_before_a_queued_echo` delivers a queued answer after the exit callback. `test_echo_checks_home_exit_before_the_selector_dispatches_it` sends it ahead of that callback. `test_watchdog_cancels_the_pick_while_the_signalled_home_is_still_running` covers SIGKILL before the exit is observed, and `test_a_replacement_process_cannot_answer_the_old_homes_question` covers a new watch. Each used to start a save. |
| Smaller. GTK can echo while the search model is offline | `test_ping_waits_for_the_first_catalogue_to_reach_the_search_model` dispatches the initial ping while the search model is offline. The old view sent a numbered echo. GTK now enables replies for a connection after delivering its first catalogue to the search. A fresh ping then answers without a frame or keyboard focus. The existing reconnect test still dispatches the old GTK callback after the socket has been replaced. |
| Smaller. A refused logout cancels the pending Picture pick | Cancellation now follows refusal checks for a stop that proceeds. `test_refused_logout_leaves_the_picture_check_to_finish` covers open apps, an unknown window count and no watched session. The first refusal used to end the pick. Now the original echo still leads to a confirmed save and Picture on disk. A shutdown request that proceeds as a plain stop on systemd's clear negative still takes precedence. |
| Known limit. A healthy home can miss a ping | A full status socket can drop the one-shot reply. A long paint or Wayland round trip can use up the deadline. The pick stays `unchanged` and can be retried. Gate 2 and HOME-OUTSIDE record the temporary refusal. A home can still exit after a valid answer, including during the save. |

A fresh pick returns `unchanged` immediately if there is no eligible watch, including while a signalled home
still runs. The watchdog regression also checks this repeat. A replacement gets a new identity even if the
kernel reuses its pidfd number. On reconnect the search must receive the new connection's catalogue before
answering for it. A ping that reaches GTK earlier expires, and a fresh pick can retry. The positive fixtures
now provide a watched native home alongside the helper, including for no-game Picture picks. The replays of
already accepted picks still run without a ping. The existing early Picture-style restart refusal also leaves
the check waiting.

### Red checks

Before their fixes, the guardian runner printed `Ran 343 tests in 4.564s` and `FAILED (failures=8)`. Seven
failures let a stale echo start a save across the child, adopted pidfd, watchdog and replacement cases. The
eighth cancelled Picture on a refused logout. The home runner printed `Ran 61 tests in 32.950s` and
`FAILED (failures=1)`. It recorded a numbered echo while the model was offline.

### Verified locally

| Command | Result |
|---|---|
| `nice -n 15 bash .work/380/sweep-runner.sh test_aresos_guardian` | 343 in 4.378 s, OK |
| `nice -n 15 bash .work/380/run-one.sh test_aresos_home` | 61 in 32.840 s, OK |
| `nice -n 15 bash .work/380/sweep-runner.sh test_aresos_stop_timelines` | 7 in 4.528 s, OK |
| `nice -n 15 bash .work/380/sweep-runner.sh test_aresos_crash_sweep` | 12 in 130.174 s, OK |
| `nice -n 15 bash .work/380/sweep-runner.sh test_aresos_desktop` | 240 in 262.492 s, OK (1 skipped) |
| `nice -n 15 bash .work/380/sweep-runner.sh test_aresos_guardian_loop` | 59 in 149.634 s, OK |
| `nice -n 15 bash .work/380/run-one.sh test_aresos_settings` | 41 in 1.962 s, OK (2 skipped) |

763 tests across seven modules, with 760 passes and three skips. The desktop JVM scope test needs a user systemd
manager. Two settings indicator integrations need the private namespace prerequisite. The crash sweep matched
the D3 (25) and R3 (31) baseline. It covered 22,456 second world-off replays and 21,884 second world-on replays.
The five changed Python sources parsed with the Python 3.12 grammar. `git diff --check` passed.
The binding update printed `pending: 37 bound files differ from the active bindings, 0 removed`.
All 37 pending source hashes verified. No files over 500 MB remained under `.work/`.

**What still needs a real session check.** The fixture covers the process and status handoff. Paint and
Wayland round-trip latency on the owner's compositor still need the later image pass.

**Left in order.** Fresh review of the 380b fixes, 380c, review of the first PR, 380d, 380e, then 380g and
its VM pass.

## 380c

### Plan before implementation

| No world runs | Live home with search | No home | Hung home | Home comes back |
|---|---|---|---|---|
| OFF (`off`), Picture | Picture and Super. A completed switch that closed a running world gets one closure notice. A Picture login gets none. | The existing spaced starts run. The third failed start or unanswered Super opens the command window once. | Super's unanswered request opens the same window. No kill from the new report. | A drawing-loop answer from the currently watched home closes the command window. |
| OFF (`quit`), his quit or plain stop | Home and Super. One notice when a running world closes. | Today's quit window. After three failures or an unanswered Super it offers both commands. | Give the watched home a bounded drawing-loop check before showing the quit window. An unanswered Super offers both commands. | The supervisor closes either window on the current home's answer. |
| OFF (`waits`), his requested start | Home and Super. One memory notice when the request actually waits. | The same backoff and command window as Picture. The accepted memory wait keeps its sampler. | Super can open the command window independently of the sampler and keyboard watchdog. | The supervisor closes the window on the current home's answer. An admitted start takes over through its existing start path. |
| Closing the session from OFF (shutdown, system restart or logout) | Keep the home visible until the session ends. | Keep whichever OFF window is already showing until teardown. No cover or save wait for an absent game. | Keep the last display. No new home or world work during teardown. | Teardown owns the display. If the session stays up, return to its closed state and resume OFF presentation. |
| Failed start or latched world fault | Today's fault window explains the failure over the home. | Same fault window. | Same fault window. | Keep the fault window until its existing recovery route resolves it. |

The switched OFF presentation leaves world admission and earlier fault windows in charge. The legacy quit window retains its world retry. The two-command window's `retry` only brings forward a scheduled home attempt. With one already running or launching, it leaves it alone. Failed retries keep their backoff. `world on` goes through the existing stop, shutdown, fault and memory checks. Shutdown still needs proof there is no game, and logout still checks the owner's open apps before asking the compositor to end. Without the switch the helper and supervisor keep today's windows, commands and notices.

### Built

- **OFF windows.** The supervisor uses the existing drawing-loop exchange to check the watched home at a quit,
  after a completed close, and while an OFF window is up. A quit without an answer uses the existing quit
  window. The third failed home start or a missed Super search opens the two-command window. Its contents stay
  the same through failed checks and spaced start attempts. A fresh echo from the current home closes it. A new
  Super press can reopen a window the owner closed himself.
- **Commands and teardown.** The two-command window's `retry` brings forward the next home attempt. The
  same command can end a watched, unresponsive home and bring forward its replacement once it exits. It
  leaves a replacement that is already starting alone. The command stays home-only even if the request arrives
  after the window has closed. `world on` goes through
  the same world admission checks as before. Once OFF and a free game lock establish an empty shutdown, the
  supervisor cancels the memory wait, answers directly and leaves the display alone. App checks and the
  compositor's exit still govern logout.
- **Helper and notices.** The private ack has a separate `home_search_missed` count. Missing or hung search
  triggers it, including a search that does not release the keyboard after a second Super. Its report signals
  no home. The existing keyboard watchdog and legacy notices keep their old route. The new closure, wait and
  style-refusal notices go to connected views once. The existing message window explains world faults.
- **Designs.** HOME-OUTSIDE and GATE-2-OFF record the switched display, recovery commands and shutdown rules.
  Gate 2's four shipping answers now use the words the owner will see.

### Decisions and design gaps

- HOME-OUTSIDE's state table listed OFF (`quit`) but omitted the memory wait, and described every STOPPING
  display as black or apps. The same OFF rules now cover `waits`, and the game lock must be free before an
  OFF shutdown uses the immediate path. An unreadable or held lock still goes through the existing stop checks.
- Gate 2 used `retry` for starting Minecraft or bypassing the memory wait and refused it in Picture.
  The two-command window gives it a different job. It uses a distinct request, so typing it just as the home
  returns cannot start Minecraft. An older supervisor only sees an unknown request. The legacy quit window and world fault windows keep the original
  retry. Closing a fault still follows its own recovery checks.
- HOME-OUTSIDE originally gave Super no fallback after asking a focused search to close. In switched OFF,
  this can strand the owner when that search is hung. The same bounded wait now covers that press. The
  keyboard beat still decides independently whether to end the home.
- The original table allowed the hung process to recover by itself. That option remains. Leaving it alone
  after an explicit `retry` would leave that command with nothing to do. The command now uses the same
  watched-process path as the keyboard watchdog and only starts again after the old process has exited.
  A missed Super by itself still sends no signal.
- A shutdown from proven OFF skips the system-state round trip as well as the game wait. If teardown was
  cancelled, a later command rechecks the system before doing anything. This keeps the wait cancelled and
  lets either command recover the display when the system confirms that the session is staying up.
- The old notice packet retained its latest line across reconnects. The closure and wait describe a moment
  that may already be over when a home reconnects. The new notices opt out of retention. Current views receive
  the existing event shape, and older helpers keep their existing retention behavior.

### Red checks

The old supervisor and helper were run with the new tests in the isolated runners. When the old code lacked
the whole path, a second check removed only the named behavior from the new supervisor.

| Rule | What failed without it |
|---|---|
| Quit or plain stop with no home | The old supervisor showed no quit window in the no-home cases of `test_quit_and_stop_use_a_live_home_or_todays_quit_window`. |
| Live home after quit or plain stop | Forcing the numbered check negative showed the old quit window over the live home. The same test also lost the closure notice. |
| Missed Super, whether the home is absent or hung | The old helper emitted no `home_search_missed` ack in `MissedSearchTest`. With the keyboard held it did not even check an unanswered press. |
| Third failure in each OFF state | The old supervisor opened no recovery window on the third failure in `test_three_failed_starts_in_each_kind_of_off_including_login`. |
| One window per outage, a new Super can reopen a dismissed one | Counting a repeated ack as a new press reopened the dismissed window in `test_only_a_new_super_reopens_a_dismissed_window`. |
| Close for a fresh live home | Forcing the liveness check negative left the recovery window up for both a replacement home and the original home after it recovered. |
| Retry a failed home immediately | Removing the home retry branch made Picture refuse and Minecraft take the world retry path in the three-failure test. |
| Retry a hung home once | Removing the watched-home retry left it running without an attempted restart. Removing the readiness guard killed the replacement while it was starting. Leaving the immediate retry armed brought forward the replacement's next failed start too. |
| A late retry stays home-only | Routing the new request through ordinary retry started Minecraft after the window closed in the quit and memory-wait cases. |
| Explicit world start from the escape window | The old supervisor never opened the two-command window in `test_super_with_no_home_and_an_explicit_world_start`. The current test also checks that only the explicit request starts Prism. |
| World start fault keeps its own window | Keeping the escape window on entry to `RECOVERY` hid the saved Minecraft pick's fault in `test_a_failed_world_start_keeps_the_fault_window_with_or_without_home`. |
| No black or game wait on teardown | The old supervisor queried system state on OFF shutdown and started the black cover for shutdown on a session signal or logout. The test matrix exercises all three OFF reasons. |
| Keep the home until teardown | Removing the OFF shutdown guard from the keyboard watchdog let a queued ack signal the watched home while the session was ending. |
| An explicit start after a cancelled shutdown | Removing the recheck left `world on` refused even after the system said the session was staying up, in `test_world_on_rechecks_a_shutdown_that_did_not_go_ahead`. |
| One wait notice, one refusal notice | The old code sent no wait notice. Sending one from the sampler repeated it. Removing the style notice also lost the refusal line for an unavailable search and for an unconfirmed save. |
| A transition notice is for current views | The old helper held and replayed the notice in `test_off_transition_notice_is_never_replayed_to_a_reconnected_view`. |
| Switchless image | Forcing the switch on replaced the published quit state and window in `test_published_quit_and_shutdown_keep_their_legacy_windows_and_notices`. The helper test checks that a switchless ack has no new field. |

### Verified locally

Each module ran alone at `nice -n 15` using the worktree runner shown. The tests used fake windows, isolated sockets
and stand-in processes.

| Command | Result |
|---|---|
| `nice -n 15 bash .work/380/sweep-runner.sh test_aresos_guardian` | 361 in 4.676 s, OK |
| `nice -n 15 bash .work/380/run-one.sh test_aresos_shell_search` | 82 in 0.351 s, OK |
| `nice -n 15 bash .work/380/run-one.sh test_aresos_shell_guardian` | 31 in 0.154 s, OK |
| `nice -n 15 bash .work/380/run-one.sh test_aresos_shell_views` | 45 in 1.620 s, OK |
| `nice -n 15 bash .work/380/run-one.sh test_aresos_shell_protocol` | 22 in 0.749 s, OK |
| `nice -n 15 bash .work/380/run-one.sh test_aresos_shell_home` | 17 in 0.053 s, OK |
| `nice -n 15 bash .work/380/run-one.sh test_aresos_home` | 61 in 33.357 s, OK |
| `nice -n 15 bash .work/380/sweep-runner.sh test_aresos_stop_timelines` | 7 in 5.840 s, OK |
| `nice -n 15 bash .work/380/sweep-runner.sh test_aresos_crash_sweep` | 12 in 135.264 s, OK |
| `nice -n 15 bash .work/380/sweep-runner.sh test_aresos_desktop` | 240 in 267.137 s, OK (1 skipped) |
| `nice -n 15 bash .work/380/sweep-runner.sh test_aresos_guardian_loop` | 59 in 150.865 s, OK |

937 tests across 11 modules, with 936 passes and one skip. The skipped desktop JVM scope test needs a user
systemd manager. The desktop rerun caught seven assertions about the watchdog's logging call format after
the stop path was shared with home retry. The implementation restored the original format. The final rerun
also printed the module's subprocess resource warning. The stand-in PID was gone at the end.

The crash sweep matched its D3 (25) and R3 (31) baselines. It covered 22,456 second world-off replays and
21,584 second world-on replays. The world-on count differs from 380b's 21,884. The sweep deduplicates cuts
by observed state and time, and its admission and replay assertions still passed.

The local Python was 3.14. All four changed Python sources parsed with the 3.12 grammar.
`bash -n os/config/usr/share/aresos/desktop-view.bashrc` and `git diff --check` passed.
The binding update printed `pending: 37 bound files differ from the active bindings, 0 removed`.
All 37 hashes matched. No files over 500 MB remained under `.work/`.

**What the code does not show.** The stand-ins verify which window the supervisor chooses, when it closes,
and which commands run. Actual Wayland focus, whether the notices fit at the owner's display scale, and
the last screen before a physical shutdown still need the later image pass. Existing view protocols were
tested locally. A session combining old and new binaries was not run.

**Left in order.** Fresh 380c review, the first PR review, 380d for the outside controls, 380e for the
in-world controls, and 380g for the published-image and VM check. The brief records 380f as studied.

## 380a, the revised rules

| Entry or continuation | Decision |
|---|---|
| Settings command | Send one world request without the settings lock. Forward the supervisor's answer. A lost or invalid reply is unconfirmed. Only positive connection-level absence opens the keeper path. |
| Fresh Picture | Check the switch, arguments, session, competing stop and current watched search. Refusal, cancellation or a late echo leaves the pick alone. An admitted live launch or hand-off needs its own confirmed save before a Picture close can signal Java. |
| Prior exit or lingering wrapper lock | Wait for accounting and proof of release. His quit, a crash deadline, latch, and a joining plain stop each keep their effect. Handle Picture under the no-game lock once the prior launch is settled. |
| No-game Picture | Lock settings before changing his choice or timers. Close this login and write Picture with black. A busy writer asks him to repeat. |
| Minecraft | Check closing Java and session admission. Lock settings for the current launch, a new staged wait, or a repeated wait. Write the style even if the game already runs. Admission, pressure, the existing wait and faults decide the game outcome independently. |
| New supervisor pick | Before accepting, remove any old keeper pick. A failed unlink refuses. A failed directory sync after unlink leaves the new pick going ahead. |
| Open stop | Refuse a conflicting request. A matching explicit retry of a proven end can write immediately. Save refusal while running calls off the switch. Ordinary stop, logout, shutdown, takeover and overrun keep their existing save and accounting paths. |
| Settlement | Live exit, lock-release timer, minute retry, replacement and reboot all settle the open launch. Automatic replay uses the matching keeper choice and preserves unreadable settings without explicit permission. Report pending while accepted work has a retry, including when only accounting remains. |
| Keeper | Its terminal checks this login's labwc, an absent listener and a free game lock. Bind a pick to the open launch before writing settings. Startup excludes recovery from state load through listen. Failed starts leave the login note usable. |

### Findings and regressions

The first red guardian run against 92f52843 printed `Ran 371 tests in 4.984s` and
`FAILED (failures=17)`. Settings printed `Ran 44 tests in 2.032s` and
`FAILED (failures=7, skipped=2)`. The tests adapt the AB2 sequences to the revised answers.

| Finding | What failed red | Fix and test |
|---|---|---|
| A1.2, contention during the previous exit | Picture wrote `closed` before the quit or crash could decide the launch. A pick during the wrapper-lock wait also cleared an armed deadline. | Defer both admission and settings locking until the previous exit is accounted for. A plain stop that joins can still choose `closed`. The two `test_busy_picture_after_*` cases, `test_busy_after_prior_lock_keeps_original_deadline` and `test_plain_stop_joining_deferred_picture_keeps_closed` cover quit, crash, replacement, and contention at release. |
| A1.3, unreadable settings and a busy writer | The pending reply omitted what a power cut can lose. | `test_busy_unreadable_picture_pending_can_expire_at_reboot` checks the reply and reboots with the original broken bytes. Automatic replay preserves them. Every pending answer names the power-cut limit and where to read the current setting. |
| A1.7, a later replay reverses the repeat | A failed keeper read followed by a failed accounting close returned `saved` with the old keeper choice still present. | `test_one_failed_keeper_read_cannot_reverse_accepted_repeat` now gets `pending`, finds the keeper file gone and gets Picture on reboot. A readable conflict retains its original retry. `test_unlink_failure_refuses_before_save_and_settings` and `test_failed_sync_after_keeper_unlink_continues_the_live_pick` exercise the two sides of unlink. |
| Failed direct start disables recovery | The terminal's next command failed after either listener setup or signal-watch setup failed. The keeper also removed its note at spawn. | Both start routes preserve the note. `test_failed_start_before_or_after_listen_keeps_recovery_working` makes an actual recovery pick after each failure. The keeper spawn and direct-start serialization tests check the same note. |
| A1.6, synced settings with an open accounting retry | The first answer claimed `saved` and the repeat got `pending`. | `test_repeat_for_synced_picture_with_open_accounting_is_pending` checks both answers and the actual settings. Accounting publishes its new state only after its write succeeds, so a failed close retries without double-counting the launch. The keeper also returns `pending` for an open styled stop, including when settings synced. |
| Failed overrun write changes the answer | With a confirmed save on disk, a failed overrun write returned `unchanged` and reboot then applied Picture. | `test_failed_overrun_write_keeps_confirmed_pick_pending` checks the reply, the open confirmation and the reboot. The in-memory hand-off confirmation and overrun tests also require `pending` while the supervisor can still finish. The reply no longer needs a last-durable-stop flag. |
| Unbounded startup and listener probe | The exclusive flock was blocking and a duplicate connected without setting nonblocking mode. | `test_runtime_lock_deadline_precedes_loading_supervisor_state` exhausts ten seconds of simulated contention. `test_full_listener_queue_is_occupied_under_startup_lock` checks the probe mode and lock scope, then verifies that refusal left the socket and login note intact and released the lock. |

### Further paths found in the audit

- A Picture request can beat dispatch of the Java pidfd after the process is already gone. The request now checks the watched process identity and waits for accounting. An already unobservable game can also hold the game lock during a memory wait. Refusing Picture there used to cancel the wait. The additional guardian red run showed both failures in `test_picture_arriving_before_pidfd_dispatch_still_accounts_quit` and `test_picture_refused_by_unseen_game_keeps_memory_wait`. Minecraft's active-launch path also checks the observed process before answering that it is already running.
- A keeper rename can take effect before the directory sync fails. The keeper now reports the outstanding replay and leaves settings alone at this cut. `test_keeper_rename_with_failed_directory_sync_has_a_replay` previously got exit 1 despite the replayable file.
- A no-game write may fail after staging a choice or renaming settings. It has no scheduled retry. Use the command's existing unconfirmed outcome (exit 1), with the reason and the request to repeat. The two Minecraft settings-rename cases previously claimed `unchanged`. `test_unconfirmed_write_forwards_the_reason_without_recovery` previously lost the supervisor's explanation. The settings audit run printed `Ran 46 tests in 2.229s`, `FAILED (failures=2, skipped=2)` before these last two settings fixes.
- The reviewer's private GLib main-context case joins the existing full wire tests. An empty catalogue enables a fresh ping only on its own peer. The keeper-cut, missing-launch and hand-off cases already run in guardian with real isolated sockets. The updated keeper-cut tests check both directions, settings and replay at each cut.
- The listener is also the proof that excludes recovery while a supervisor serves. Closing it before unlink used to let a successor bind the path, then lose the path to its predecessor's unlink. `test_a_closing_listener_cannot_unlink_its_successor` published a replacement on a real private Unix socket at that boundary. The loop run printed `Ran 60 tests in 150.766s`, `FAILED (failures=1)`; the final probe found no listener. The old supervisor now unlinks before closing. A starter also tolerates the old path disappearing during its probe.

The settings lock covers the no-game read, staging and merge. During an open live-game stop the supervisor still waits for the game's confirmed save before sending its Picture SIGTERM. A real shutdown that joins has its existing independent save and close rules. Waiting-start admission still confirms its own settings directory sync before launching. The revised answers remove the separate durability flag for a stop and the need to undo a choice made during someone else's exit.

Two assertions at the retry itself exposed a remaining split. After a failed first write of a hand-off confirmation, memory already contained the new save result. The next retry could skip that write. The retry now publishes the confirmation in memory only after saving it. The existing hand-off test checks the actual on-disk confirmation at the next settings rename as well as both reboot outcomes. The two Minecraft write-failure tests also check that the current home receives the unconfirmed reply as its notice. The pre-fix run printed `Ran 373 tests in 4.931s`, `FAILED (failures=1, errors=2)`.

The same `saved` rule matters during an active launch. A fresh styled stop can fail its state-directory sync after renaming an open record into place. The supervisor refused that stop in memory. An explicit Minecraft pick during the hand-off then reported `saved`; a replacement learned that Java never ran, replayed the visible stop and wrote Picture. `test_saved_minecraft_handoff_supersedes_an_unconfirmed_stop_rename` reproduced this reversal. The active-launch pick now syncs the current stop state before saving Minecraft, as the no-game picks do when staging a new choice. A failed state write gives an unconfirmed answer and asks for a repeat. No durability flag or reverse settings write is needed.

The prior-exit cases also check the lid inhibitor. A deferred Picture pick now takes it only upon admission. A joining plain stop takes its own block at once. The guardian run with the supervisor from b3722796 printed `Ran 374 tests in 5.062s`, `FAILED (failures=4)` for the three premature inhibitors and the saved hand-off reversal.

### Verification on the final code

| Command, run one at a time | Result |
|---|---|
| `nice -n 15 bash .work/380/sweep-runner.sh test_aresos_guardian` | 374 in 4.916 s, OK |
| `nice -n 15 bash .work/380/run-one.sh test_aresos_settings` | 46 in 2.088 s, OK (2 skipped) |
| `nice -n 15 bash .work/380/sweep-runner.sh test_aresos_stop_timelines` | 7 in 4.998 s, OK |
| `nice -n 15 bash .work/380/sweep-runner.sh test_aresos_crash_sweep` | 12 in 131.851 s, OK |
| `nice -n 15 bash .work/380/sweep-runner.sh test_aresos_guardian_loop` | 60 in 150.384 s, OK |
| `nice -n 15 bash .work/380/sweep-runner.sh test_aresos_desktop` | 240 in 268.908 s, OK (1 skipped) |
| `nice -n 15 bash .work/380/run-one.sh test_aresos_home` | 62 in 33.137 s, OK |

798 passed and 3 skipped. The skips cover two indicator integrations that require their own private
sandbox and the desktop JVM scope test that requires a user systemd manager. The crash sweep matched
the recorded D3 (25) and R3 (31) baseline. It checked 22,579 second world-off replays and 21,584 second
world-on replays. The native-home tests emitted GLib and asyncio deprecation warnings. The fixture
process named in the desktop resource warning had exited when checked after the run.

`python3 reviews/27-first-update-release/rebind.py pending` recorded the changed bindings.
It printed `pending: 37 bound files differ from the active bindings, 0 removed`. All 37 hashes matched.
The two programs and four changed test modules parsed with the Python 3.12 grammar. The suite ran
under Python 3.14. No files over 500 MB remained under `.work/`.

**What still needs the image pass.** The tests cut writes at rename and directory sync and replace
the supervisor. What the physical SSD preserves on power loss and what the owner sees on the real
compositor during a failed start remain unverified. Fresh review of 380a–c comes next.

## 380c, after the review

| C1 finding | Fix and regression |
|---|---|
| 1. Failed recovery window leaves a blank screen | A failed spawn or abnormal Foot exit keeps the message due, using pauses of 2, 10, 30 and then 60 seconds. A clean close stays dismissed until a new event. `test_failed_window_spawn_retries_with_growing_delays` fails two spawns, then checks the window on the third. `test_abnormal_window_exit_reopens_and_normal_close_waits_for_a_new_press` drives both exits through the loop. `test_message_shell_reports_a_deliberate_close_after_a_failed_command` checks the shell's status on Exit and HUP. |
| 2. A missed Super and Retry can kill a home that can answer | The helper clears its queued miss on a late search focus report. The supervisor asks a watched home before opening for a miss. Retry asks a fresh numbered question of its own. Only a timely negative reply from the current helper for that watch can end it. `test_a_late_search_answer_clears_the_queued_miss` covers the late open and close. `test_missed_super_checks_a_live_home_before_opening_a_window` checks the mapped window. `test_home_that_recovered_after_a_failed_probe_survives_retry` recovers between the two questions. The hung-home retry test now answers the new question, checks one signal and waits for exit before the replacement. |
| 3. A repeat shutdown can cover an empty home | Repeat guard requests and a later session signal use the first empty-shutdown answer after checking again for a live launch and a free lock. The reply retains the wait-cancellation line where applicable. `test_repeated_empty_shutdown_and_session_signal_keep_the_same_answer` covers both sequences in all three OFF states. `test_a_repeat_shutdown_rechecks_the_lock_and_a_live_launch` exercises both reasons to abandon the earlier result. |
| 4. A refused shutdown can suspend home recovery | The guard reply comes before a timed systemd query. A clear negative restores the prior OFF presentation, including its memory wait in the same supervisor. Recovery can continue while the query is pending. `test_refused_shutdown_resumes_home_and_the_previous_off_state_by_itself` compares the displayed window and reason in all three OFF states. `test_refused_shutdown_with_no_window_resumes_a_home_that_exited` covers the blank-screen sequence. `test_empty_shutdown_replies_while_its_system_check_is_held` holds the stand-in system query and checks that the real event loop answers the repeat and continues serving status. |
| 5. The save-refusal toast repeats the window | The refused Picture request keeps its `unchanged` answer. If the save-failure window opened, it carries the explanation. `test_refused_save_shows_why_picture_did_not_take_effect` checks the reply, the window and the absence of the duplicate toast. |
| 6. The quit and plain-stop notice overpromises | Both say “for this sign-in”. The completed Picture pick still describes the saved style. `test_closure_notice_distinguishes_quit_and_plain_stop_from_picture` checks all three exits. |

`test_no_world_keeps_a_display_or_a_recovery_attempt_through_one_failure` checks the common rule with no
world running. It walks Picture, quit, memory wait and the existing setup, sign-in and fault windows. It injects
a window failure, a home failure, a helper failure and, for the OFF states, a refused shutdown. The test checks
the terminal the stand-in actually opened and then checks that a current home which answers clears the OFF
window without receiving a signal. It also checks that no new world starts.

Related cases came from checking these transitions. In switched OFF, a delayed keyboard-watchdog report
can also reach a recovered home. It now asks a fresh question. Silence, malformed answers and answers arriving
after the deadline leave the watched process alone. A shutdown can arrive while a missed-Super check is in
flight, so its passive screen check carries on during the system query. A separate plain stop while shutdown
is pending owns the cancellation of the memory wait even if the shutdown is called off.

Foot closes its terminal by sending the shell a hangup and can return the shell's exit status. The message shell
now exits cleanly on hangup or normal shell exit, including after a failed command. Foot's own failure still
reaches the supervisor. [Foot's window-close handler](https://codegraph.jelmer.uk/foot/1.27.0-1/wayland.c#L973),
[Foot's shutdown and shell-status handling](https://codegraph.jelmer.uk/foot/1.27.0-1/terminal.c#L1745).

**Known limit.** With mixed binaries an older home can still open and close Super search via focus reports
without sending the numbered echo the supervisor needs to remove the quit window. Check this in the image
pass. The tests use stand-in windows and processes. Actual Wayland focus, Foot's close behavior under the
compositor, and the final screen during physical shutdown remain for the image pass.

### Red checks

The supervisor regressions ran against the original branch tip using
`nice -n 15 bash .work/380/sweep-runner.sh test_aresos_guardian`. The run printed
`Ran 385 tests in 5.003s` and `FAILED (failures=30)`. The failures covered the missing window retries, mapping
before a fresh answer, signaling on Retry, the repeated shutdown cover and answer, missing OFF restoration,
the duplicated save message and the missing sign-in wording. The helper regression ran using
`nice -n 15 bash .work/380/run-one.sh test_aresos_shell_search` and printed
`Ran 83 tests in 0.370s` and `FAILED (failures=2)` for the late search open and close.

The guardian rerun with the supervisor from before the follow-up fixes and the original message shell printed
`Ran 390 tests in 5.145s` and `FAILED (failures=6)`. It caught a restored wait after a plain stop, a dropped
screen check during shutdown, two nonzero deliberate shell closes and two signals after malformed or late replies.
The next run with that supervisor and the corrected shell printed `Ran 391 tests in 5.131s` and
`FAILED (failures=4, errors=1)`. The new error showed a child setup failure escaping the window-launch path.
The runner now reports that failure to the supervisor for the same spaced retry.

### Verified locally

The named modules ran one at a time at `nice -n 15` in the worktree's isolated runners.

| Command | Result |
|---|---|
| `nice -n 15 bash .work/380/sweep-runner.sh test_aresos_guardian` | 391 in 5.942 s, OK |
| `nice -n 15 bash .work/380/sweep-runner.sh test_aresos_stop_timelines` | 7 in 4.877 s, OK |
| `nice -n 15 bash .work/380/sweep-runner.sh test_aresos_guardian_loop` | 61 in 151.490 s, OK |
| `nice -n 15 bash .work/380/sweep-runner.sh test_aresos_crash_sweep` | 12 in 130.796 s, OK |
| `nice -n 15 bash .work/380/sweep-runner.sh test_aresos_desktop` | 240 in 273.534 s, OK (1 skipped) |
| `nice -n 15 bash .work/380/run-one.sh test_aresos_shell_search` | 83 in 0.359 s, OK |
| `nice -n 15 bash .work/380/run-one.sh test_aresos_shell_guardian` | 31 in 0.175 s, OK |
| `nice -n 15 bash .work/380/run-one.sh test_aresos_shell_views` | 45 in 1.467 s, OK |
| `nice -n 15 bash .work/380/run-one.sh test_aresos_shell_protocol` | 22 in 0.704 s, OK |
| `nice -n 15 bash .work/380/run-one.sh test_aresos_shell_home` | 17 in 0.057 s, OK |
| `nice -n 15 bash .work/380/run-one.sh test_aresos_shell_open_apps` | 35 in 3.203 s, OK |
| `nice -n 15 bash .work/380/run-one.sh test_aresos_home` | 62 in 33.832 s, OK |
| `nice -n 15 bash .work/380/run-one.sh test_aresos_settings` | 46 in 2.244 s, OK (2 skipped) |

1,052 tests in 13 modules, with 1,049 passes and three skips. The desktop skip requires a user systemd
manager. The settings skips require a private indicator test environment. The desktop module again printed
its subprocess resource warning. The fixture PID had exited by the check after the module.

The first crash sweep ran 12 tests in 135.262 s and hit the iteration limit in `shutdown/picture`. Its
unchanged system reply was driving the simulated clock past the harness's cap. The harness now lets
those repeated polls run on normal ticks. A negative answer still drives the transition and the replay
assertions and baselines stayed in place. The rerun matched D3 (25) and R3 (31), with 3,410 second Picture
replays, 22,579 second world-off replays and 21,584 second world-on replays.

`bash -n os/config/usr/share/aresos/desktop-view.bashrc`, Python 3.12 grammar checks for the six changed
Python sources and `git diff --check` passed. The binding update printed
`pending: 37 bound files differ from the active bindings, 0 removed`. All 37 hashes matched.
There were no files larger than 500 MB under `.work/`.

## 380d

### Plan before implementation

A connection must complete hello and negotiate 1.3 `settings` for `set_setting` (desktop or view) or `world_power` for `wake_world` (views only). The helper gets those grants from the supervisor's switched state. Allow only `home` with `picture` or `minecraft`, `open-apps` with `white`, `green`, `diamond` or `gold`, and wake reason `anyway`. Refuse unknown fields, paths and a second change. Reply immediately with `state: accepted` on dispatch. The supervisor owns the in-flight change through helper replacement. Its answer arrives as `setting_result` with the originating request ID, name, `saved`, `pending` or `unchanged`, and one line. The line becomes a notice if the original connection is gone. A replacement learns the outcome without replaying the pick. Existing command and recovery routes keep their supervisor checks.

| Supervisor presentation | Empty search on the switched image | Typed search, after matching apps |
|---|---|---|
| Picture | Home style: Minecraft world | Home style: Minecraft world |
| Minecraft closed for this sign-in | Start the Minecraft world | Start the Minecraft world, Home style: Picture |
| Minecraft waiting for memory | Start the Minecraft world anyway | Start the Minecraft world anyway, Home style: Picture |
| Minecraft starting, running, in setup/sign-in, at a fault, or stopping | No action row | Home style: Picture |

Without the switch, every row above is absent, including with typed text. Empty search starts unframed. Down, a row click, or a typed match selects an action. Search actions carry the state they came from. A stale or repeated start must pass the supervisor's current admission checks and cannot become a fresh start for a different state. App names and action identities are independent. Picture is searchable even during recovery. The supervisor keeps the watched-home check before it closes the world.

Before the fixes, reproduce the repeat while a styled stop is open, the logout/shutdown order, the stale shutdown answer and the runtime-lock log. Move style answers and toast text to the same decision, name the fresh pick on the stop and give the OFF display one record. Verify new and mixed protocol versions with stand-ins, using the supplied runners one module at a time.

### Built

- The helper negotiates settings with today's authenticated desktop and views. It queues a fixed choice on the supervisor's private socket, replies immediately, and sends the eventual line only to the asker or as a notice. The supervisor owns one in-flight choice across helper replacement. It publishes the open-app colour after a write and checks for command-line changes on the helper beat.
- The native search shows the switched home actions alongside its existing app catalogue. Empty-query actions are unframed. A painted row cannot act after it disappears or changes, and a start ID becomes invalid when the supervisor moves through a different home state. The supervisor still checks memory and the home view itself.
- A repeated Picture choice in a styled stop answers pending. Each supervisor decision supplies its reply and any command toast. A fresh pick is named on the stop and the OFF display's live check has one record. A called-off shutdown preserves a wait only when the shutdown was what cancelled it, and newer stopping evidence retires an older check. A runtime-lock timeout reaches the desktop log.

### Decisions and design gaps

- The old `screens` packet called every no-game state `off`. That included the closed world, setup and faults. The supervisor now supplies the specific start row and its state ID. A fault leaves Picture searchable and offers no automatic start row. A stale memory override cannot become a fresh start.
- The three result words in 380d cannot describe a settings rename followed by a failed folder sync. The revised 380a rules reserve `unchanged` for a proven refusal and `pending` for an actual retry. The event carries a null result and the line explaining missing confirmation in this case, as the command already does without promising a result.
- The command in this checkout is `os/config/usr/libexec/aresos-settings`. The open-app colour is an ordinary locked write and is hidden from the published command's help and output while the image switch is absent. A valid stored colour survives other writes.
- Protocol examples are in HOME-OUTSIDE alongside the table. The in-world client and its fixtures belong to 380e.

### Red checks

| Rule | What failed with the earlier code |
|---|---|
| Runtime lock timeout reaches the log | The guardian fixture saw no desktop log after the timeout. |
| Logout, then a called-off shutdown | The guardian reported OFF with `waits`, `closed` on disk and a live sample timer. |
| Later stopping beats older running | The earlier answer lifted the block and the guardian returned to OFF instead of STOPPING. |
| Repeat of a confirmed Picture stop | The repeated pick returned `unchanged` instead of `pending`. |
| Fresh pick has a named origin | The prior-lock regression found no `fresh_pick` on the stop whose callbacks it reorders. |
| OFF display question has one reset | The guardian found no display record to reset while it held a probe. |
| A cancelled memory wait or stale row cannot start | The guardian received no explicit refusal from the old helper-to-supervisor route. |
| Replacement in a confirmed stop and a second change | The old supervisor never began the helper's requested save. |
| Current hello, grants and immediate acceptance | The old helper offered no `settings` or `world_power` and could not accept either request. |
| Result stays with the asker and falls back on replacement | The old helper had no result route for a queued change or its replacement. |
| The four rows, explicit selection and app names | The old search model had no home state or independent action identity. |
| Ordinary open-app colour | The settings command refused each new colour, including with the switch. |

The initial red runs used the supplied named runners. Guardian ran 399 tests with five failures and three errors. Shell search ran 86 with two failures and two errors. Home search ran 13 with ten errors. Settings ran 47 with 15 failures and two skips. The errors in the new paths include the missing model and state entry points.

The same tests also ran against targeted reversions of the guards, with the working files restored before the passing runs.

| Rule | What the targeted reversion broke |
|---|---|
| A switchless image has no settings controls | The helper advertised grants and the model showed a start row. |
| A request carries only allowed names, values and fields | The helper accepted a request with an extra path. |
| Only one change runs at a time | A second request was accepted instead of receiving `busy`. |
| An absent asker receives a notice | The disconnect and replacement cases both lost the result line. |
| Super then Enter and a stale frame | Bare Enter selected a start, and an old typed frame selected the replacement row. |
| An app with the same name stays an app | Putting actions ahead of app hits sent the same-name query to the wrong target. |
| Typing Picture never starts Minecraft | The prefix `pic` found a memory override when that row shared the Picture keyword. |
| One explicit override applies to one wait | Ignoring the requested override kept the world waiting and launched no Prism. |
| A failed sync cannot promise unchanged | Replacing the null outcome with `unchanged` made that false claim. |

The mutations produced ten failures in 14 home-search tests, five failures in 88 shell-search tests and two failures in 402 guardian tests.


| Rule | What failed before the last fixes |
|---|---|
| A disconnect cannot hide the next listener's update | The listener skipped during broadcast still had the old colour. |
| A published command still treats open-app colour as unknown | It returned the new home-style refusal instead of the published unknown-setting error. |

The broadcast check ran 89 tests with one failure. The command check ran 47 tests with one failure and two skips.

### Verified locally

| Command | Result |
|---|---|
| `nice -n 15 bash .work/380/sweep-runner.sh test_aresos_guardian` | 402 in 5.113 s, OK |
| `nice -n 15 bash .work/380/sweep-runner.sh test_aresos_guardian_loop` | 61 in 152.552 s, OK |
| `nice -n 15 bash .work/380/sweep-runner.sh test_aresos_stop_timelines` | 7 in 5.092 s, OK |
| `nice -n 15 bash .work/380/sweep-runner.sh test_aresos_crash_sweep` | 12 in 128.172 s, OK |
| `nice -n 15 bash .work/380/sweep-runner.sh test_aresos_desktop` | 240 in 272.343 s, OK (skipped=1) |
| `nice -n 15 bash .work/380/run-one.sh test_aresos_home` | 64 in 35.636 s, OK |
| `nice -n 15 bash .work/380/run-one.sh test_aresos_home_search` | 14 in 0.094 s, OK |
| `nice -n 15 bash .work/380/run-one.sh test_aresos_settings` | 47 in 2.228 s, OK (skipped=2) |
| `nice -n 15 bash .work/380/run-one.sh test_aresos_shell` | 81 in 27.019 s, OK |
| `nice -n 15 bash .work/380/run-one.sh test_aresos_shell_search` | 89 in 0.389 s, OK |
| `nice -n 15 bash .work/380/run-one.sh test_aresos_shell_guardian` | 31 in 0.164 s, OK |
| `nice -n 15 bash .work/380/run-one.sh test_aresos_shell_views` | 45 in 1.973 s, OK |
| `nice -n 15 bash .work/380/run-one.sh test_aresos_shell_protocol` | 23 in 0.670 s, OK |
| `nice -n 15 bash .work/380/run-one.sh test_aresos_shell_open_apps` | 35 in 4.475 s, OK |
| `nice -n 15 bash .work/380/run-one.sh test_aresos_shell_home` | 30 in 0.060 s, OK |
| `nice -n 15 bash .work/380/run-one.sh test_checkout_sources` | 10 in 1.308 s, OK |

1,191 tests in 16 modules, with 1,188 passes and 3 skips. The desktop skip requires
a user systemd manager. The two settings skips require a private indicator test environment. The headless home
suite exercised bare Enter, Down and Enter, a refused choice's toast, and clicking the memory override.

The crash sweep matched D3 (25) and R3 (31), with 3,410 second Picture replays, 22,579 second world-off replays,
and 21,584 second world-on replays. The rebind reported ten changed bound files, zero removed, and all ten source
hashes matched. Python 3.12 grammar accepted all 13 changed Python sources. The protocol examples parsed as JSON,
and `git diff --check` passed. No files over 500 MB remained under `.work/`.

### Fixes after REVIEW-D1

| What the review found | Fix | Red on the reviewed code |
|---|---|---|
| Super opened search without style rows when window tracking was unavailable. | Switched views can negotiate `screens` alongside `settings` and get an empty output list with the current style, wait and start fields before a same-round Super. | The untracked helper declined `screens` at hello, leaving Super without state for the rows. |
| An old view's unnumbered `wake_world` could start a later memory wait. | The helper requires the current memory wait's ID, forwards the view's ID and lets the supervisor validate it again. | The helper attached the new sequence to an ID-less request, and the supervisor accepted that request and started stand-in Prism under pressure. |
| A first open-app colour could report `saved` while the new settings directory entry was still unsynced. | `open-apps` uses the existing ancestor sync for durable writes. | On the first successful write, the sync trace contained the settings directory but omitted the config directory that names it. |
| A colour written before child-watch failure could be reported `unchanged`. | A failed spawn still refuses the write. A child-watch failure after spawn reports `result: null` with the uncertainty line and refreshes the colour from disk. | The watch failure published the written green colour while reporting `unchanged`. |

HOME-OUTSIDE records the required memory wait ID on both protocol hops and the known limit when an asker disconnects
after a result is queued. The owner can miss the confirmation in that case. The write and the world are unaffected.

| Command | Result |
|---|---|
| `nice -n 15 bash .work/380/run-one.sh test_aresos_shell_search` | 91 in 0.401 s, OK |
| `nice -n 15 bash .work/380/sweep-runner.sh test_aresos_guardian` | 404 in 5.172 s, OK |
| `nice -n 15 bash .work/380/run-one.sh test_aresos_settings` | 48 in 2.332 s, OK (skipped=2) |
| `nice -n 15 bash .work/380/run-one.sh test_aresos_shell_open_apps` | 35 in 4.606 s, OK |
| `nice -n 15 bash .work/380/run-one.sh test_aresos_shell_guardian` | 31 in 0.162 s, OK |
| `nice -n 15 bash .work/380/run-one.sh test_aresos_shell_views` | 45 in 1.952 s, OK |
| `nice -n 15 bash .work/380/run-one.sh test_aresos_shell_protocol` | 23 in 0.693 s, OK |
| `nice -n 15 bash .work/380/run-one.sh test_aresos_home_search` | 14 in 0.094 s, OK |
| `nice -n 15 bash .work/380/run-one.sh test_aresos_home` | 64 in 35.835 s, OK |
| `nice -n 15 bash .work/380/run-one.sh test_aresos_shell` | 81 in 27.968 s, OK |
| `nice -n 15 bash .work/380/run-one.sh test_checkout_sources` | 10 in 1.408 s, OK |

844 passed and two indicator tests skipped. The headless home test selected the closed-world and memory rows with an empty
output list. Rebind reported ten changed bound files and zero removed, and all ten hashes matched. The Python 3.12 grammar
accepted 18 sources and fixtures. Local execution used Python 3.14. All six protocol examples parsed as JSON and
`git diff --check` passed. No files in `.work/` exceeded 500 MB. The settings test traces directory syncs, so durability
across a physical power cut remains unverified.

### What remains

1. Review this 380d fix round, then build 380e's in-world menu, search and protocol reader.
2. Let the owner try the controls before 380g.
3. In 380g, remove the switch, run the image pass and update the release-facing instructions. Observe Prism's
   lifetime and memory with the owner after the release, as 380f and 380g describe.

### What these runs cannot show

The tests use stand-in games, a private headless compositor and isolated settings. They show the native input,
the protocol replies, and the supervisor's decision to save before closing. They do not show a real Minecraft
save and close, the focus handoff to or from a real game, or a physical shutdown on the owner's laptop. The
Python 3.12 check covers grammar. The local test interpreter was Python 3.14.

## 380e

### Plan before implementation

Show Home style… directly under Settings…, then Open apps, only when this connection grants `settings`. The two home options show Minecraft world as the running home and offer Picture, with the brief's explanation below. The search offers Home style: Picture only with matching typed text, after matching apps. Its action uses the same screen and sends the same one pick. Empty search and Enter send nothing.

| While the Home style screen is open | What it shows |
|---|---|
| Before a pick | “Your world is saved and closed. Pick Minecraft world again to come back.” |
| Pick sent, including after immediate acceptance | “Saving your world…” until an outcome, loss of confirmation, or the game closes. Picture waits while the request is outstanding. |
| `saved` | The helper's line. Saving the choice alone does not establish that the game will close. |
| `pending` | The helper's line about the accepted change and its retry. The screen does not keep claiming there is a save in progress. |
| `unchanged` | The helper's line. A new pick requires a new action. |
| `result: null` | The helper's uncertainty line. An explicit repeat can send a new request with a fresh ID. |
| No result by 90 s, or helper gone or replaced while waiting | “The change could not be confirmed.” Never replay on reconnect. An explicit repeat needs a currently negotiated helper. |
| Esc | Return to the menu or search. The request keeps running and reopening shows its current status without sending again. |

Open apps cycles White, Green, Diamond, Gold, White. A click asks for the next colour from the latest reported value. Suppress further clicks while the request is active and, after success, while its colour update is still outstanding. Only a recognized `settings` value changes the slot marks or the displayed colour. Keep the last recognized value on that connection when a value is unknown, with White as the initial display. An older or switchless helper shows neither menu row and no style action in search.

### Built

- Esc's AresOS menu puts Home style… under Settings… and shows Open apps beneath it when the helper grants `settings`. The current Minecraft world is marked. Picture sends the one helper request. Esc returns to the parent screen and the last answer stays available on reopening.
- The world search finds Home style: Picture by home, style, world, Minecraft and picture, with the native search's partial matching. Matching apps come first. The action opens the same status screen and sends the same request.
- The mod offers and reads the 1.3 `settings` capability. It checks the ID and name of the outcome, waits up to 90 seconds and retires a request with its connection. An explicitly repeated unconfirmed pick gets a fresh ID. The helper and supervisor make changes. This mod path sends only the protocol request.
- Open apps uses the four choices in order. White uses the existing tint. Green, Diamond and Gold use Minecraft's green, aqua and gold colours. The slot marks keep their existing fill, edge and minimized treatment. The menu and hotbar take their colour from a recognized `settings` snapshot. Each hotbar frame uses windows and colour from one connection.

### Decisions and design gaps

- “Settled here”, 6 groups `settings` and `world_power` together. The table gives `world_power` to views and 380e calls for `settings` in the mod, so the mod requires its own grant.
- The 380e sentence about “Saving your world…” could leave it showing after an accepted choice that still has work to do. The revised 380a result describes the pick. The mod shows the helper's line for every recognized result, including a null result. The initial implementation kept Picture unavailable after `saved` or `pending`. Review E1 changes the `pending` case below. `unchanged`, null, loss and timeout permit a fresh explicit pick once the helper reports Minecraft.
- The protocol table now gives the result text's existing 400-character limit. The mod keeps the whole line and can wrap it on narrow windows.
- An unknown home value disables Picture. An unknown colour leaves the last recognized colour in view and pauses cycling until a valid colour arrives. White is the initial colour. An accepted colour write releases its cycle when the matching snapshot and outcome have both arrived, in either order. The deadline releases the request if the snapshot never arrives.

### Red checks

| Rule | What failed |
|---|---|
| One explicit Picture request | Removing the in-flight guard let the second click queue a second pick in `helloAndOnePictureRequestMatchTheProtocol`. |
| Acceptance keeps the wait visible | Clearing the saving flag at the immediate accepted reply failed the wire test before any result arrived. |
| `saved` shows the helper's result | Leaving the saving flag set for `saved` failed the saved case of `homeShowsTheHelperLineAndOnlyAnExplicitRepeatCanSend`. |
| `pending` shows the helper's result | The same mutation kept “Saving your world…” for a pending choice and failed the pending case. |
| `unchanged` shows its reason | Dropping this result's text replaced the specific refusal with the generic uncertainty line. |
| `result: null` shows its reason | Dropping the null result's text lost the helper's uncertainty line. |
| A late result cannot finish a fresh explicit retry | Removing the request-ID check let the first response end the second wait after null and unchanged. |
| A result names the right setting | Removing the name check let an open-app result end the home wait. |
| A missed answer times out | Removing deadline completion left the shortened test request saving until the assertion timed out. |
| A lost helper leaves an unconfirmed pick | Removing connection cleanup left both sent and queued requests without the uncertainty line when a replacement connected. |
| A switchless connection has no settings controls | Ignoring the grant exposed a settings view to a helper that declined it. |
| The full result line reaches the mod | The earlier 200-character reader dropped a valid 400-character line. |
| The colour cycle wraps in the four-colour order | Replacing the next-colour rule with Green sent Green for the second click, where the fixture expected Diamond. |
| A new tint needs a reported value | Updating the colour on dispatch showed green while the last report was white. |
| An unknown colour is safe | Resetting to White on an unknown snapshot lost the last reported Gold. |
| The old helper's menu has neither new row | Without the menu's grant check, the client test found the new rows on the old connection. |
| The reported colour reaches the actual hotbar | With a fixed white renderer, the first reported green edge stayed white in the framebuffer. |
| Esc returns to the previous screen | Closing straight to the world timed out waiting for the parent menu. The restored test reopens while the original request is active and counts the requests across the retry and reconnect. |
| In-world search recognizes the style words | Removing the Minecraft keyword left no style row for that query. |
| Empty search and Enter send nothing | Making the style row a blank-query match let Enter send Picture from an empty search. |
| A matching app keeps its own action | Forcing the style action ahead of a same-named app let Enter choose Picture instead of reaching the app's fake launcher. |

The focused client mutations temporarily listed only the 380e client fixture. The full runs used the complete restored registry.

### Verified locally

All build invocations used `nice -n 15 mod/dev/build.sh`. The three focused mutation builds added
`test --tests dev.aresos.shell.ShellSettingsTest -x runGameTest`. The first two builds found a Java variable shadowing error
and a fixture import error, with Gradle exits 1 after 12 s and 9 s. The next build passed all 140 server game tests and
reported 401 unit tests with one failure and six skips. That failure used the earlier compiled 200-character reader.
The wire-guard, correlation and acceptance/colour-cycle mutations each ran 13 settings tests, with 12, 3 and 6 failures
in 15 s, 10 s and 9 s.

All client invocations used `nice -n 15 mod/dev/client-test.sh --keep-screenshots .work/380e/<run>-screenshots`.
The focused unmutated run printed `BUILD SUCCESSFUL in 32s`. The six client mutations exited 1 in the order shown above,
with Gradle timings of 25 s, 24 s, 35 s, 28 s, 27 s and 42 s. Their test failures are recorded in Red checks.

| Full run | Result |
|---|---|
| Build 6 | `All 140 required tests passed :)` and `BUILD SUCCESSFUL in 5m 56s`. Unit tests passed 395 of 401, including all 13 settings cases, with six Windows-only skips. |
| Client 8 | Full 36-entrypoint suite. `380e home style, search and reported hotbar colours passed`. `BUILD SUCCESSFUL in 15m 31s`. Exit 0 on the headless NVIDIA renderer. |
| Client 9 | Full 36-entrypoint suite. `380e home style, search and reported hotbar colours passed`. `BUILD SUCCESSFUL in 15m 30s`. Exit 0 on the headless NVIDIA renderer. |
| Build 8, `--rerun-tasks` | `All 140 required tests passed :)` and `BUILD SUCCESSFUL in 6m 11s`. Unit tests again passed 395 of 401, including all 13 settings cases, with six Windows-only skips. |

The full runs produced the same five new screenshot numbers, 0107 through 0111, for the menu, gold hotbar mark,
style choices, saving state and typed search. The images are in the two full client runs' saved screenshots under
`.work/380e/`. The tracked screenshots were restored after each client run. The eight build and nine client invocation logs are in `.work/380e/`. No file under `.work/` exceeded 500 MB.

### What these runs cannot show

The headless client tests use a private socket and a stand-in helper. They cover the controls, the outgoing choice, the incoming result and rendered hotbar pixels. The shortened timeout test exercises expiry and checks the production duration of 90 seconds. The native pointer subchecks are opt-in through `--session`. The tests leave the real supervisor handoff, the native home taking focus and the return to Minecraft for the owner's tryout. A real game may have already closed when the supervisor's line is ready.

### What remains

1. Review the 380e fixes and the branch's 380d fixes.
2. Let the owner try the menu and search before 380g, in a disposable session. The lead can use the captured screens for cases that are hard to stage.
3. Build the new mod jar for the store and finish 380g's image pass and release instructions. After the release, check the handoff, Prism's lifetime and memory with the owner.

### Review E1 fixes

The held-key, search framing and `pending` findings blocked the in-world switch. The review also found that losing the settings grant before the first pick left the save-and-close instructions over disabled buttons.

- The keyboard hook drops confirmation repeats for Picture in the style screen and search, and for the focused Open apps button. A fresh confirmation press or click can send the setting, including after a refusal.
- The lead chose the safer reading of “Settled here”, rule 4 for the action that closes the world. Typing can find Picture, and Down frames it when it comes into view. A click can pick it directly. Every results rebuild clears its frame, even when Picture becomes the only match. Apps keep their usual automatic best hit until the owner frames Picture.
- An outstanding request still holds the settings slot. A `pending` answer keeps the helper's line, releases the slot, and waits for a new snapshot that reports Minecraft before accepting an explicit Picture pick. A replacement helper can supply that snapshot. The supervisor decides what happens to the new request.
- The style screen says “Home style settings are unavailable.” when the grant is gone and there is no request outcome to show. The design records that a pick already accepted before connection loss can still finish, with uncertainty in the mod and a possible notice outside the game.

#### Red checks

| Fix | What failed when removed |
|---|---|
| Held confirmation | Client 2 let the Enter repeat that followed opening Home style pick Picture. |
| Explicit Picture frame | Client 3 framed a sole match when automatic framing was restored. Client 4 kept an explicitly framed Picture after the matching app vanished when the rebuild reset was removed. |
| Retry after `pending` | Build 1 restored the permanent latch. Both the same-helper and replacement-helper cases failed to allow an explicit retry after a fresh Minecraft report. |
| Settings unavailable | Client 5 left the save-and-close instructions in place after the grant disappeared before any pick. |

#### Verification

Builds used `nice -n 15 mod/dev/build.sh`. The focused red build added `test --tests dev.aresos.shell.ShellSettingsTest -x runGameTest` and ran 15 tests with two failures (`BUILD FAILED in 11s`, exit 1). The final build added `--rerun-tasks`.

Clients used `nice -n 15 mod/dev/client-test.sh --keep-screenshots .work/380e-review/<run>-screenshots`. Client 1 passed the focused fixture in 37 s. Clients 2–5 failed at the assertions above in 29 s, 29 s, 30 s and 23 s, each with exit 1. Client 6 passed the restored focused fixture in 32 s. The full runs used the complete 36-entrypoint registry and the headless NVIDIA renderer.

| Full run | Result |
|---|---|
| Build 2 | `All 140 required tests passed :)` and `BUILD SUCCESSFUL in 5m 59s`. Of 403 unit tests, 397 passed and six Windows-only cases skipped. All 15 settings cases passed. |
| Client 7 | All 36 entrypoints, including `380e home style, search and reported hotbar colours passed`. `BUILD SUCCESSFUL in 15m 37s`. Exit 0. |
| Build 3 | `All 140 required tests passed :)` and `BUILD SUCCESSFUL in 6m 9s`. Of 403 unit tests, 397 passed and six Windows-only cases skipped. All 15 settings cases passed. |
| Client 8 | The command running the suite exited 143 before the final fixture completed. The screenshots in `reviews/` were restored and the full suite was rerun separately. |
| Client 9 | All 36 entrypoints, including `380e home style, search and reported hotbar colours passed`. `BUILD SUCCESSFUL in 15m 39s`. Exit 0. |

Logs and screenshots are in `.work/380e-review/`. Client runs 7 and 9 saved screenshots 0107 through 0111, including the sole Picture match without a frame or Enter hint. After each client attempt the generated files in `reviews/` were restored or cleaned. `git diff --check` passed. No file in `.work/` exceeded 500 MB.

The headless fixtures use private sockets and stand-in helpers. The real supervisor save and close, the handoff to native home, and delivery of a notice outside the game after the mod loses its connection remain unverified.

## 380e, after the review over both steps

The Opus review of 0fd74ddd (REVIEW-PR2.md) found two of REVIEW-E1's blockers only partly fixed. The lead fixed both:

| What the review found | Fix | Red on 0fd74ddd |
|---|---|---|
| A held Space got past the repeat filter: buttons answer `isSelection()` (Enter, keypad Enter, Space), the filter checked only `isConfirmation()`. | `repeatsSettingAction` drops a repeat of every selection key. The client test holds Space on Picture and on "Open apps" too. | Client run with the old filter: "Repeated Space stepped the colour". |
| After `pending`, the mod waited for a `settings` event that the same helper never sends when a stop is called off, so Picture stayed greyed out. | `pending` frees the slot and keeps the reported style; an explicit retry goes to the supervisor, which answers `pending` again while the stop runs or starts a fresh stop after a call-off. | `ShellSettingsTest.pendingAllowsAnExplicitRetryWithoutANewSnapshot`, same-helper case. |

Known limit, written down rather than fixed (native search, `search.py`): with a typed query, Picture can become the
framed first row when the matching app leaves the app list mid-search. Enter then closes the world after its save is
confirmed. Rare, and typing may frame a row outside the game by the brief.
