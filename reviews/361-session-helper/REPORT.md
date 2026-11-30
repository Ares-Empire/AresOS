# Package 361 report: the helper for the session (HOME-OUTSIDE package 1)

Brief: [briefs/361-session-helper.md](../../briefs/361-session-helper.md). Built by Codex gpt-6.2-sol (xhigh) in four steps (1, 2a, 2b, 3). Reviewed by a fresh Codex context after step 2a ([REVIEW-1.md](REVIEW-1.md), SAFE) and a fresh Claude Opus agent after step 3 ([REVIEW-2.md](REVIEW-2.md), SAFE). The lead folded the builders' handover into this report and added the local mod passes and review 2's two small corrections.

**What the owner gets.** The app helper now lives for the whole session instead of one per game launch. The supervisor keeps it in sync with one state packet and a beat each second, and replaces it if it does not answer within 30 s of starting or goes silent for 10 s, at a pace that never stops for good. No game start waits for the helper. The helper saves the home to disk, learns the screens' names, and the view token is made once per session, kept in the supervisor's 0600 runtime file and handed only to the helper. The mod retries a `not_ready` answer at its normal 0.5 to 10 s pace instead of 30 s. Apps keep opening from the world throughout.

## The two verifications

- **labwc 0.9.6 offers `wl_output` version 4** and sends each output's name (the headless check, step 3). So the helper reads names, and package 3a's `screens` can use them.
- **The refusal before a nonce is `not_ready`, and the mod retries it at its normal pace.** Built in the helper (step 1) and the mod (step 3), with shared examples both sides replay, `ShellClientTest`'s regression, and the headless check.

## What changed

### Step 1

- **A and B.** The helper chooses managed or standalone startup. It applies validated state snapshots, acknowledges from the serving loop after listening, and keeps the legacy window-request barrier. A valid desktop hello receives `not_ready` while the launch is absent. The keep-foreground flag can arm once per nonce for the lifetime of the helper.
- **D.** The Wayland connection and both initial round trips share one 5 s deadline. A separate startup timer covers the work through the first ack attempt.
- **F.** Views receive the helper's revision. An explicitly configured home file is loaded on startup. Complete publishes update memory immediately and queue the unfiltered rows for the writer. The writer coalesces waiting documents, retries with backoff and commits at `os.replace`.
- **G.** The helper binds outputs up to version 4. It records version 4 names by object ID and removes them when the global disappears.
- At the end of step 1 the supervisor still used standalone mode and kept the home in memory. The in-repo development launcher, the documented `hub-try` route, the Tier 1 design and the existing headless rig use the standalone launch contract. The step 1 tests cover that path with a pipe and with no status FD, and exercise state packets on a standalone packet socket.

### Step 2a

- **A.** `Supervisor.start` reads the runtime file, settles the instance and inherited credential, and attempts adoption before starting the managed helper. The supervisor attempts the helper spawn before Prism, including starts that end in recovery or stopping. An adopted JVM is watched before the first packet and runtime rewrite. `automatic` is saved and restored, so the first packet can carry keep-foreground. The helper gets the absolute `Paths.state_dir/home.json` path and the status FD. The supervisor keeps that helper across game launches.
- **B and C.** `helper_state` sends a live launch and world state independently. `sync_helper` sends changes on a new sequence, including the initial packet to each replacement. `beat_helper` sends the latest packet each second. `start_launch` calls `sync_helper` before Prism starts, and `on_jvm_start` calls it before replying to the wrapper. Both sends are non-blocking. The wrapper rig measures the time between that call and the stand-in's ack with one monotonic clock.
- **D.** The loop fences status by socket object, drains to would-block on each wake, and drains again before recycle. Startup timeout, silence, exit and spawn failure each schedule a retry. `Runner.end_helper` closes the status socket and sends SIGTERM. The loop schedules SIGKILL and reaps via the pidfd. The helper also gets SIGKILL on supervisor death. The old six-second wait inside the event loop is gone.
- **E.** The keeper `session` takes its filtered environment and explicitly adds the inherited `ARESOS_VIEW_TOKEN` for `supervise`. `Supervisor.start` removes it from its own environment before any child starts and holds it for explicit delivery to each helper. The wrapper drops any value inherited from Prism. The CI assertion expects a helper started without a launch nonce. The CI raw-text guard checks runtime credentials and the inherited token while the runtime file lacks one. Process assertion details are limited to PIDs and command lines. CI omits both credential fields from exported runtime metadata.

### Step 2b

- **E.** `Supervisor.start` makes the view token with `secrets.token_urlsafe(32)` when it creates the session instance. It atomically writes those two fields before attempting adoption or starting any child, preserving the other fields it read. A restarted supervisor reads the saved token and keeps it when it matches the helper's 43-character format. A missing or malformed token is replaced under the same instance, and a running game is adopted with its existing launch identity.
- The session file is `aresos/desktop-runtime.json` relative to the runtime directory. It has mode `0600`. After launch or adoption, its fields are `instance`, `view_token`, `nonce`, `launch`, `mode`, `accepted`, `reported`, `failed`, `automatic`, `jvm_pid` and `jvm_ticks`. An initial write without a launch can contain only the session fields. Every normal runtime rewrite keeps `view_token` through game starts and retries.
- The keeper filters its environment before starting `supervise`. The supervisor takes the token from the runtime file and explicitly passes it as `ARESOS_VIEW_TOKEN` to each helper, including replacements. Prism, Java, message windows, covers, inhibitors and `systemctl` calls receive filtered environments. The token stays out of status and logs.
- CI compares the helper's token and home path against their expected values, verifies the runtime file mode, and checks Prism and Java for token absence. The credential guard reads the nonce and token from the runtime file and checks raw supervisor and Prism logs, wrapper output and status. Both credentials are omitted from the runtime export. The bench starts the keeper with a filtered environment, authenticates its probe from the runtime file and checks that file's credentials before exporting journal output. The bench's token sidecar has been removed.
- **Review 1.** The guardian-loop rig drops the first ack for a new nonce and sends readiness ahead of the ack. A subsequent window report shows that the supervisor processed the early readiness while the stand-in holds the ack. The next beat repeats the same sequence. After the ack, the supervisor accepts a new readiness report from the same helper PID.

### Step 3

- The mod treats a `not_ready` hello as an unavailable helper. The regression receives the shared refusal on its first connection and checks the normal retry, the accepted second hello and a completed open. The helper's example test replays both new fixtures and checks that it closes the refused connection.
- `PYTHONDONTWRITEBYTECODE=1 python3 os/tests/check_aresos_shell_session.py` reached `HEADLESS_SHELL_SESSION_PASSED` twice. Labwc 0.9.6 offered `wl_output` version 4 and sent the output's name. The check covered the serving ack, a view and desktop hello, `not_ready`, nonce handover, read-only home publish and beats, the same-state helper restart and app launch, focus return to the app, `SIGUSR1` and managed status EOF.
- **JUDGMENT-CALL, 3.** The headless rig uses a stand-in launcher at the helper's systemd command boundary. Its scope listing runs the real `systemctl --user list-units` inside the rig's private runtime and bus, where it fails, so every launch's scope reads as unknown (review 2; an earlier no-op override of `SYSTEMCTL` was removed, since `LIST_SCOPES` is built at import). The real helper starts Foot and observes its real window, while the compositor and bus stay private. Using the real user manager would require linking the session's manager socket into the rig. Checking scope creation here would require a separate manager or a VM. The hosted VM checks cover the real manager.
- The helper and supervisor docstrings describe the two-way status protocol and the saved home. HOME-OUTSIDE, LAPTOP-HOME and TEST-BENCH reflect the implemented handover, retry and credential rules. Starting the laptop and native homes remains package 3a's work.

Package 3a starts the laptop and native homes with the token and handles the laptop home's restart when the token changes.

## Mod build and client tests

Step 3's builder found the owner's game running and about 3.3 GiB free against the 6 GiB rule, six times, so it started neither dev script. The lead ran them once the game had closed, with a shell loop that retried every five minutes on exit 75 (never `--force`):

| Pass | `mod/dev/build.sh` | `mod/dev/client-test.sh --session` |
|---|---|---|
| 1 | `BUILD SUCCESSFUL in 3m 1s`, `All 106 required tests passed` | `BUILD SUCCESSFUL in 16m 44s` |
| 2 | `BUILD SUCCESSFUL in 1m 52s`, `All 106 required tests passed` | `BUILD SUCCESSFUL in 16m 41s` |

The client suite's own checks passed in both passes, among them the hotbar, gates, `/name`, the mod's search, the 328 focus races and 333's open-app checks. The screenshots the suite rewrote in other packages' `reviews/` folders were restored.

## Reviews

- **[REVIEW-1.md](REVIEW-1.md)**, fresh Codex (gpt-6.2-sol xhigh, read-only), steps 1 and 2a at `fddfd445`: SAFE. Its should-fix, a dropped-ack loop test, was added in step 2b. Its known limit is below.
- **[REVIEW-2.md](REVIEW-2.md)**, fresh Claude Opus agent (read-only), steps 2b and 3 and the whole package at `b6e65dad`: SAFE. Its should-fix, that the mod change had never been compiled and tested, is closed by the two passes above and by the Mod workflow on the pull request. Its known limit in the headless check was corrected by the lead: the no-op `SYSTEMCTL` override is gone (a one-line removal with no change in behaviour, since `LIST_SCOPES` is built at import), and the step 3 JUDGMENT-CALL now says what the check really does.

## Reads before merge

- **The OS lead (`linux-aresos`), 2026-11-30:** a fresh read-only Claude Opus agent read `git diff ebc117e8..74e3b82e -- os/` and ran `test_aresos_desktop.py` (201 OK), `test_aresos_guardian_loop.py` (38 OK, sync to ack 0.013 s) and `test_aresos_guardian.py` (110 OK). Verdict CLEAN. It confirmed, with code: no loop step blocks on the helper; no save or stop path reads the helper's socket, and a recycle during a logout ends in `apps_unknown` within the stop's bounds; `start()` starts the helper once before every branch and retries never end; after `stop` the helper gets `launch: null` and `world: off`; the token is made once, written 0600 atomically before any child, reaches only the helper and shows in no status, log or CI message, and the same holds for the nonce; adoption restores `automatic`. Three NITs:
  1. The supervisor drained the helper's status socket with no limit, so a runaway helper writing as fast as it was read could hold the loop. **Fixed by the lead:** `HELPER_DRAIN_PACKETS` (1024) caps one wake; the level-triggered selector wakes again. The helper's send buffer holds a few hundred packets at most, so the drain before a recycle still reads every backlog. `test_a_flooding_helper_cannot_hold_the_loop_and_a_full_backlog_still_drains` shows both.
  2. `keep_foreground` is worked out per packet, so it can turn true mid-launch when a leftover startup cover goes. A known limit (below).
  3. The runtime file's mode check was outside a try, so a file gone in between would have crashed the supervisor. **Fixed by the lead:** a missing file counts as needing the rewrite, which keeps the token. `test_a_runtime_file_gone_before_its_mode_check_is_rewritten_with_its_token` shows it.

## After merge

- **The full OS regressions were not dispatched before merge.** The PR's checks run no `os/tests` module, and the named modules above did not include `test_checkout_sources.py` or `test_aresos_shell_followups.py`. `linux-desktop` found the gap on 2026-11-30 through B365's run 46337842636 (`checks_only`, 4 failures of 2,789) and reproduced it on main at `3bf739c9`:
  1. `test_checkout_sources`: aresos-desktop's waiting row in `os/manifest/ci/16/pending-rebind.json` still held `6b1b82f6`'s bytes. `rebind.py pending` now records main's bytes for the next rehearsal (R30).
  2. Three `HomeCursorTest` tests in `test_aresos_shell_followups.py` still expected the publisher's revision. The helper owns the view revision (above, step 1), so they now expect `'1'` and `'2'`, as the views tests already did.
- Both are fixed on `fix/361-regressions`. Before merging a package that changes `os/`, dispatch `gh workflow run "OS image" --ref <branch> -f checks_only=true` and wait for it, as B362's brief did.

## Supervisor transitions and bounds

| Condition | Transition |
|---|---|
| Start or retry | Send a fresh sequence and clear the running helper's ack history. Allow 30 s from spawn for its first ack, at least 1.5 times the shared 20 s helper startup budget. |
| First counted ack | Record when the helper began serving. The next packet send or attempted send starts the 10 s silence clock. A counted ack clears that clock. |
| State change or one-second beat | Each successful send makes that sequence eligible to count for this socket. A launch identity change advances `nonce_seq`, including a change to or from null. Only an ack at or above `nonce_seq` admits readiness and heartbeat lines. |
| First ack or silence deadline expires | Drain queued lines, including acks behind window reports, and check the deadline again. If it still expired, close the socket, clear the window count, send SIGTERM and schedule SIGKILL for 1 s later. A reclaimed process counts once as a recycle. A later pidfd reap only collects its exit. |
| Failure and next spawn | Retry after 2 s, including when no game runs. The fifth failure in a rolling 60 s switches to 30 s and uses the helper recovery view when the JVM, latch and hold rules allow it. |
| Helper serves for 60 s | Clear the failure history and restore the 2 s pace. A valid hub-ready report closes the helper recovery view through `ready`. |

`helper_state` uses a nonfailed launch that is accepted or whose Prism has yet to exit. A ready tracked JVM gives `awake`. An accepted launch or a live launch in `STARTING` gives `starting`. All other cases give `off`, including an open setup Prism before JVM authorization. When the launch ends, the packet clears the launch and sets the world off.

## R29 stop behavior

1. `request_save` and `send_save` use `lifecycle_peer`, the game's accepted connection, and `on_lifecycle_message` handles the answer. `active_world` uses the last checked world or the locked hub. The silent-helper loop test confirms a save while the helper is down.
2. The helper socket's stop command is the separate `request_windows` query in `after_close`. Recycle clears `windows` and keeps the existing `stop.windows_by`. `step_stop` returns `apps_unknown` by the earlier of that deadline and the stop deadline. The loop test verifies the recycle happened before this reply, with the save confirmed and the stand-in compositor still running.
3. The desktop model, wrapper and guardian loop run with acking stand-ins. The keeper integration test also checks that a successful desktop stop leaves the same helper serving `launch: null` and `world: off` while the supervisor is at the quit recovery view.

## State on a different nonce or `launch: null`

| Action | State | Reason |
|---|---|---|
| Reset | Desktop connection and its per-peer authentication, readiness, focus, capability and event state | The prior launch's desktop can no longer issue requests or hear events. The next desktop negotiates a fresh hello. |
| Reset | `publishing`, `search_handoff`, `search_at` | An unfinished publish and Super's activation and coalescing belong to the old desktop. |
| Reset | `handoff`, `returning_until`, return flags in `discovered_closing` | A pending automatic return must not target a later world. The close deadlines and compositor picks still keep app launch accounting correct. |
| Reset | Local `world` and `last_heartbeat` | The new desktop reports its own readiness. The supervisor's independent `starting`, `awake` or `off` snapshot is applied on every new sequence. |
| Reset | `kept`, `desktop_appeared`, the live keep-foreground flag | Timing and focus suppression belong to one desktop appearance. The new launch can arm its own flag when the packet calls for it. |
| Kept | History of which nonces armed keep-foreground | A nonce that returns after `launch: null` still has one opportunity per helper lifetime. |
| Kept | Views and their peer state, the instance and view credential, cursor key, completed home, view revision, deferred filter and writer queue | These belong to the helper or account and are needed across game launches. |
| Kept | Window and catalogue trackers, output names, `window_minor`, `active_handle`, `active_owner`, `keep_target`, `shell`, `foreground_app`, pending window refresh and the last window report | The compositor and current apps survive the handover. `keep_target` identifies the app that should get the focus back. |
| Kept | Launch journal, tracked launches, pending app checks and activations, scope watcher and app/icon catalogue | App operations and replay protection outlive the desktop connection. Replies still require a connected peer. |
| Kept | Status socket, applied sequence, window-report requests and their compositor callbacks, and the signal wakeup | They belong to the supervisor or serving loop and are independent of the launch. |

## Startup bounds

| Work through the first ack attempt | Bound |
|---|---|
| Signal setup in `main`, argument and environment checks, status FD inspection, logging setup, log file open, runtime directory and live-socket check | One shared 20 s kernel timer for startup. Each live-socket probe has a 1 s timeout within that cap. |
| First managed state | 5 s on one monotonic cutoff. Parsing takes at most 8192 bytes per read. Startup logs one line per fault kind after the wait. |
| First discovery worker wait | 3 s. The reviewed registry, starter availability, catalogue setup and thread setup are within the shared startup timer. |
| Wayland connect, registry round trip, bindings, and initial window listing | 5 s total. Each socket read and write gets only the remaining time. Startup continues with tracking off if this fails. |
| Home file open, read, validation, quarantine and catalogue filter, plus icon worker setup | Shared timer. Reads are limited to 512 KiB plus one byte for the size check. |
| Helper and journal construction, journal read, launch reconciliation, initial window/focus and status reports, journal writes, and the scope worker start | Shared timer. The initial systemd scope listing has its own 5 s timeout. Status output is non-blocking. |
| Signal pipe, second socket check, bind, permissions, listen, selector registrations, stop handlers, post-listen serving log, and the initial ack from `Server.run()` | Shared timer through the non-blocking ack attempt. It is disarmed before the first serving step. A dropped ack can be answered by the next beat. |

The local named waits add up to 18 s. The shared 20 s cap leaves 2 s if all three startup phases and the first-state wait use their full allowances. Other phases can use time saved by any of those waits.

## Verification

Ran these `python3 -m unittest discover -s os/tests -p <module>.py` invocations serially with separate temporary home, runtime, config, state, cache and data directories and an empty inherited session environment.

| Module | Result |
|---|---|
| `test_aresos_shell_guardian.py` | `Ran 26 tests in 0.147s` · `OK` |
| `test_aresos_shell_home.py` | `Ran 17 tests in 0.146s` · `OK` |
| `test_aresos_shell_views.py` | `Ran 43 tests in 1.558s` · `OK` |
| `test_aresos_shell.py` | `Ran 80 tests in 21.289s` · `OK`. Existing tests emitted 391 unclosed-socket `ResourceWarning` lines. |

`test_aresos_shell_views.py` changed the expected revisions in `test_bad_parts_discard_only_the_incomplete_revision`, `test_bounds_and_field_shapes`, `test_deferred_filter_notifies_views_even_when_catalogue_revision_is_unchanged` and `test_real_wire_limit_paginates_large_unicode_home_with_palette_on_every_page` to the helper count. The exact fixture replay in `test_every_example_matches_the_helper` starts the counter at 16 for the two revisions in the existing examples.

The real helper under labwc, labwc's offered output version, hosted workflows and the real-game handovers are step 3 evidence. The fake compositor covers offers below, at and above version 4. There are no test screenshots or downloads from step 1. No files over 500 MB remain in `.work/`.

### Step 2a

Ran the named modules serially with `python3 -m unittest discover -s os/tests -p <module>.py` in isolated temporary home, runtime, config, state, cache and data directories. The test namespace masks `/run/user`, gives the tests a private process table and has no inherited display or session variables.

| Module | Result |
|---|---|
| `test_aresos_guardian_loop.py` | `Ran 36 tests in 93.982s` · `OK` · `External gate sync to ack: 0.018 s` |
| `test_aresos_guardian.py` | `Ran 110 tests in 5.844s` · `OK` |
| `test_aresos_desktop.py` | `Ran 198 tests in 244.823s` · `OK (skipped=1)` |

The JVM scope test took its existing skip because the isolated namespace has no user systemd manager. The desktop run emitted the expected wrapper diagnostics for lost handoffs. After tightening assertion diagnostics to avoid dumping credential values on failure, the selected desktop cases returned `Ran 4 tests in 0.038s` · `OK`, and the keeper handoff case returned `Ran 1 test in 0.695s` · `OK`.

The model uses the full 30 s first-ack, 10 s silence, 1 s kill wait and retry bounds. The loop rig measures a real 20 s delayed ack and uses shortened failure deadlines for the other helper loss cases. It checks the replacement's first packet after a helper exit, a recycle and supervisor adoption. Its stop and save tests use the real supervisor and wrapper with stand-in children.

In `test_aresos_desktop.py`, tests that expected a helper per launch now inspect the one helper's state packets, including the automatic-restart foreground flag. The former restart-cutoff test checks indefinite recovery and the return to the fast pace. Cover and stop deadline tests still check their original actions alongside the new beat. The guardian restart test now expects the same tracked window count, and its helper recovery message test expects the new automatic retry text. The wrapper and CI check tests are in `test_aresos_desktop.py`.

Step 2a leaves no scratch directories or files over 500 MB in `.work/`.

### Step 2b

Ran each module with `python3 -m unittest discover -s os/tests -p <module>.py`, one at a time. Each run had an empty inherited environment, private process and network namespaces, a masked session directory, and separate temporary home, runtime, config, state, cache and data directories.

| Module | Result |
|---|---|
| `test_bench_agent.py` | `Ran 5 tests in 0.024s` · `OK` |
| `test_aresos_guardian.py` | `Ran 110 tests in 2.264s` · `OK` |
| `test_aresos_guardian_loop.py` | `Ran 38 tests in 98.570s` · `OK` · `External gate sync to ack: 0.008 s` |
| `test_aresos_desktop.py` | `Ran 202 tests in 221.320s` · `OK (skipped=1)` |
| `test_aresos_shell_views.py` | `Ran 43 tests in 0.396s` · `OK` |

The desktop suite emitted its expected lost-handoff diagnostics. Its JVM scope test took the existing skip because the test namespace has no user systemd manager. The keeper test and CI status guard now check the runtime token. The bench probe checks both a credential mismatch and successful authentication against the same live helper.

`git diff --check` and the Repo privacy pattern passed. Step 2b leaves no scratch directories or files over 500 MB in `.work/`.

### Step 3

Ran `python3 -m unittest discover -s os/tests -p <module>.py` serially with temporary home, runtime, config, state, cache and data paths, a masked `/run/user`, private process and network namespaces, and an empty inherited session environment.

| Module | Result |
|---|---|
| `test_aresos_shell.py` | `Ran 80 tests in 22.195s` · `OK`. Existing tests emitted 392 unclosed-socket warnings. |
| `test_aresos_shell_protocol.py` | `Ran 21 tests in 0.717s` · `OK` |
| `test_aresos_shell_views.py` | `Ran 43 tests in 1.450s` · `OK` |
| `test_aresos_desktop.py` | `Ran 202 tests in 247.930s` · `OK (skipped=1)` |

The initial desktop run was stopped after its namespace denied subprocess access to `/dev/null`. The rerun used a private device mount and workspace-backed temporary directories. The desktop suite took its existing JVM scope skip because the namespace has no user systemd manager.

`git diff --check` and the Repo privacy pattern passed. No files over 500 MB are in `.work/`.

### Step 3 hosted checks

Waited for the R29 two-disk baseline rehearsal, run `46306373733`, to finish. Before each dispatch, `gh run list --limit 15` showed no active bench or two-disk rehearsal from another branch. Confirmed both workflow heads matched the pushed `3cba76766097484fc7728828ced42ace265816f9` and watched the build and then the bench with `gh run watch <id> --interval 60 --compact`.

| Dispatch | Run | Head SHA | Result |
|---|---|---|---|
| `gh workflow run "OS image" --ref pkg/361-session-helper -f check_build=build` | [46317542598](https://github.com/Ares-Empire/AresOS/actions/runs/46317542598) | `3cba76766097484fc7728828ced42ace265816f9` | Success in 27m56s. `CHECK_BUILD_VM_PASSED`, including the supervisor credential checks and a real JVM through the wrapper gate. |
| `gh workflow run "OS image" --ref pkg/361-session-helper -f check_build=bench -f bench_script=reviews/334a-bench-hosted/bench/session-health.json` | [46317575396](https://github.com/Ares-Empire/AresOS/actions/runs/46317575396) | `3cba76766097484fc7728828ced42ace265816f9` | Success in 53m7s. All six steps passed, including both `helper_health` checks with the runtime credential and the reboot between them. |

## Judgment calls

- **JUDGMENT-CALL, 2b.** If the runtime file has a valid token and a mode other than `0600`, rewrite it atomically with the existing data and mode `0600` before starting the helper. This repairs the file while keeping the session credential inside the private runtime directory. Rotating for a mode error would invalidate the valid token. Dropping the repair later would take one condition and its test case.
- **JUDGMENT-CALL, 2a.** An immediate state send starts the next one-second beat interval. This gives the latest snapshot a full interval to be read, including when a socket write would block. A fixed-phase beat would send some packets twice in close succession. Changing the phase later affects only the beat scheduling and its tests.
- **JUDGMENT-CALL, 2a.** A recycle leaves a pending logout window check on its existing deadline. The old socket cannot answer, and a replacement's unsolicited window report cannot satisfy the request. An immediate refusal would add a special stop transition. The existing timeout already bounds the wait to `LOGOUT_WINDOWS_WAIT` (2 s or the remaining stop budget).
- **JUDGMENT-CALL.** Use a 20 s kernel startup timer for local operations that can block in file I/O or logging. An individual timer per file operation would add complexity and could not reliably interrupt a blocked syscall. This keeps the existing startup order, including completing the home load before serving. A local startup stall ends the helper for retry, with the 30 s supervisor limit providing extra margin. Adjusting the cap later takes a constant change and an update to the 2a budget test.
- **JUDGMENT-CALL.** At the largest legal saved view revision, the next publish wraps to zero. This keeps the stored revision in range and accepts the publish. The case requires a seeded file or roughly nine quadrillion publishes. A different overflow policy would require changing the counter and its test.
- **JUDGMENT-CALL.** Keep the latest legacy window request if several arrive during the initial wait, matching the serving loop's existing single pending request. The supervisor uses one outstanding request. Supporting several would need a queue and a compositor barrier per request.
- **JUDGMENT-CALL.** Read only a regular home file. Open without following a symlink and without waiting on a FIFO. Invalid entries go through the same quarantine path as malformed JSON, so a bad entry cannot redirect a helper's read. Allowing symlinks later would require defining which destinations the helper may read.

## Left for the owner's laptop or a VM pass

The owner or a VM with the real game still needs to check each of these routes.

- Kill the helper under a running world. The real mod's next hello is accepted and a hotbar click opens an app.
- Stop the helper with SIGSTOP under a running world. Its replacement accepts the real mod's next hello and a hotbar click opens an app.
- Replace the supervisor under a running world. The new helper accepts the real mod's next hello and a hotbar click opens an app.
- Start the game from Prism's own window. The real mod's next hello is accepted and a hotbar click opens an app.
- Crash the game while an app is in front. The automatic restart gives focus back to the app after the real game window appears.
- The local mod and OS rigs cover the mod side and helper side separately. A launched game in the real session still needs to exercise the hotbar, gates, `/name`, and the mod's search and Super route against the replacement helper with the actual key binding. Package 3a owns starting the laptop and native homes and restarting the laptop home on token rotation.

## Known limits

- No game start waits for a helper ack. A hello that arrives early can time out or receive `not_ready`, both retried at the normal pace, or receive `not_authorized` while an older nonce is still held and wait 30 s. A hung helper is recycled after 30 s from startup or 10 s after an unanswered packet once it has served. The next helper gets the current nonce and apps open once the mod reconnects. The game can start throughout.
- A helper that needs over 30 s to serve is recycled. The startup timer bounds normal pre-listen work to 20 s. A kernel-level hang such as a stuck state folder can still keep a process from returning.
- A helper frozen for 10 s after it starts serving can be recycled even if it would have thawed. The replacement reloads the home and journal and existing apps keep running.
- **Review 1.** A helper that SIGKILL cannot end can hold the socket. Replacement attempts refuse to take a live socket and continue at the slow pace. The game can still start and there is still only one helper on the socket.
- The file can lag the home by one write or throughout a disk failure. On restart without a game the helper serves the last saved home until the mod publishes again. A revision can repeat after a restart or return to 1 after a broken file. Views fetch the whole home after every hello and cursors die with their helper, so a view cannot mix pages from two homes.
- **Review 2 (test only).** The "incorrect mode" subtest in `ViewTokenTest` cannot tell the mode repair before the helper starts apart from adoption's later 0600 write. The code repairs it in the right place.
- **OS lead's read, NIT 2.** `keep_foreground` is worked out per packet (`launch.automatic and not self.cover`), so it can turn true mid-launch when a leftover startup cover goes; at `ebc117e8` it was fixed when the launch's helper started. The helper arms keep-foreground once per nonce and holds it for at most its 3 s keep window, so the cost is at most one 3 s focus hold on an automatic restart. Storing the flag on the launch in `start_launch` and `adopt` would restore the old behaviour if it ever shows.
- If the initial state missed the 5 s cutoff, keep-foreground starts with the first packet containing that flag. A desktop that took focus before it is already in front.

Apps still open from the world because the launch sends its nonce before Prism starts or the wrapper answers, the beat repeats it, and the view token is used by the helper for view authentication.
