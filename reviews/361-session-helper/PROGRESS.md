# Package 361 progress

## Done in step 1

- **A and B.** The helper chooses managed or standalone startup. It applies validated state snapshots, acknowledges from the serving loop after listening, and keeps the legacy window-request barrier. A valid desktop hello receives `not_ready` while the launch is absent. The keep-foreground flag can arm once per nonce for the lifetime of the helper.
- **D.** The Wayland connection and both initial round trips share one 5 s deadline. A separate startup timer covers the work through the first ack attempt.
- **F.** Views receive the helper's revision. An explicitly configured home file is loaded on startup. Complete publishes update memory immediately and queue the unfiltered rows for the writer. The writer coalesces waiting documents, retries with backoff and commits at `os.replace`.
- **G.** The helper binds outputs up to version 4. It records version 4 names by object ID and removes them when the global disappears.
- The current supervisor supplies a nonce, so it starts the standalone path. The in-repo development launcher, the documented `hub-try` route, the Tier 1 design and the existing headless rig use the standalone launch contract. The step 1 tests cover that path with a pipe and with no status FD, and exercise state packets on a standalone packet socket. The current supervisor supplies no home-file path, so its home remains in memory.

## Left, in order

1. **2a.** The OS lead reads the brief. Implement the supervisor's managed helper start, snapshots, beats, ack fencing, launch synchronization and recycle. Add the credential guards and inherited-token handoff, the CI assertion for the helper's launch environment, the supervisor and wrapper rig changes, and the startup-budget test. The budget test can use the helper's `STARTUP_TIMEOUT` of 20 s against the supervisor's 30 s first-ack limit.
2. **2b.** Make and persist the session token in the supervisor. Hand it only to the helper and switch CI and bench to the runtime file.
3. **3.** Implement and test the mod's fast retry on `not_ready`. Run the real managed helper in the isolated labwc rig, including the version of `wl_output` it offers. Run the hosted image and bench checks and the mod passes from the brief. Update the protocol examples and notes, fold this file into `REPORT.md`, and record the laptop or VM checks still due.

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

## Judgment calls

- **JUDGMENT-CALL.** Use a 20 s kernel startup timer for local operations that can block in file I/O or logging. An individual timer per file operation would add complexity and could not reliably interrupt a blocked syscall. This keeps the existing startup order, including completing the home load before serving. A local startup stall ends the helper for retry, with the 30 s supervisor limit providing extra margin. Adjusting the cap later takes a constant change and an update to the 2a budget test.
- **JUDGMENT-CALL.** At the largest legal saved view revision, the next publish wraps to zero. This keeps the stored revision in range and accepts the publish. The case requires a seeded file or roughly nine quadrillion publishes. A different overflow policy would require changing the counter and its test.
- **JUDGMENT-CALL.** Keep the latest legacy window request if several arrive during the initial wait, matching the serving loop's existing single pending request. The supervisor uses one outstanding request. Supporting several would need a queue and a compositor barrier per request.
- **JUDGMENT-CALL.** Read only a regular home file. Open without following a symlink and without waiting on a FIFO. Invalid entries go through the same quarantine path as malformed JSON, so a bad entry cannot redirect a helper's read. Allowing symlinks later would require defining which destinations the helper may read.
