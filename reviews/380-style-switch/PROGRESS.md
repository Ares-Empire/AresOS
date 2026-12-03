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
