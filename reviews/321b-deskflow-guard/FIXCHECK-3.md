# 321b fix check 3 (Claude Opus 5.5, high, fresh agent) on `28ce2908`

Codex wrote fix round 3, so this check comes from the other family. It covers `git diff 59bc1776..28ce2908`.

**Verdict:** every FIXES-3 item is done correctly. The guard's 3 s bound sits well above the backend's worst-case exit
time. Nothing found meets B321's harm bar.

## Runs

Both allowed modules ran at 28ce2908, one at a time, with the display, Wayland and D-Bus variables unset:

- `test_aresos_deskflow.py`: Ran 28 tests in 37.327s, OK. It printed five takeover notices.
- `test_deskflow_vm.py`: Ran 34 tests in 0.030s, OK.

One scratch probe, `.work/fixcheck-3/wait_probe.py`, ran the real `wait_for_backend_exit` against a fake `/proc` tree
that holds only stand-in processes. It never looked at the real backend. The worktree stayed clean.

## FIXES-3 items

**Item 1, the wait for a backend that is tearing down: done.**

- **It runs only after a core was really stopped.**
  - `stop_recorded_core` returns `True` only once `exited.poll(2000)` succeeds after its own `pidfd_send_signal`.
    Every other path returns `False`.
  - `take_over` computes `stopped = len(processes) == 2 and stop_recorded_core(...)`. It calls
    `wait_for_backend_exit` only when that is true, after the profile cleanup.
  - `test_launch_without_takeover_does_not_wait_for_backend` shows that a plain launch never calls `select.poll`.
- **Each candidate is pinned before it is checked, and confirmed alive after.**
  - For each numeric `/proc` entry, the code opens a pidfd first. Only then does it check the owner's uid and `exe`
    against `/usr/libexec/aresos-input-portal`.
  - The first `exited.poll(0)` comes after all the `/proc` reads. It drops a candidate that has exited, including
    one whose PID was reused after the pidfd was opened.
  - In the probe, a candidate killed right after its `exe` was read returned in 0.000 s, not after the 3 s bound.
  - Under process churn (793 full scans), `pidfd_open` raised only ESRCH, which is caught. A thread ID gives ENOENT,
    which is caught too. Nothing escaped uncaught.
- **It never signals the backend.** `wait_for_backend_exit` only polls.
  `test_takeover_starts_after_bound_without_signalling_live_backend` shows the only signal sent was SIGTERM to the
  old core, and the backend stayed alive.
- **It is bounded.** `BACKEND_EXIT_TIMEOUT = 3.0` is a named constant, and a comment explains the number. With a
  candidate that stayed, the deadline loop measured 3.004 s. The pidfds are closed in `finally`, and the open-file
  count was the same before and after.
- **No backend running means no wait.** With nothing pending the loop never runs, which
  `test_takeover_without_backend_does_not_wait` covers.
- **The backend path is a parameter.** `main(..., backend=BACKEND)` passes it to `take_over(record, backend)`.

**Item 2, the tests: done.** All four requested cases exist and use real processes:

- a backend that exits once the guard blocks; the test asserts it had exited before the new core's identity was
  published, which happens only after the wait;
- a backend that stays;
- no backend;
- a launch with nothing to take over.

A further test, `test_broken_takeover_stderr_does_not_prevent_launch`, covers a broken stderr.

**Item 3, the two low findings from FIXCHECK-2: done.**

- **The takeover line's `print`** is wrapped in `try`/`except OSError`.
- **`takeover-log`** now checks for the exact line in the whole of `server.log`, unfiltered. It also requires that
  the privacy filter (`LOG_DATA`) wouldn't drop that line. The failure detail still uses the filtered tail of the
  last 24 lines.
- `test_takeover_log_finds_exact_filtered_line_before_the_tail` covers a notice older than the tail. It also rejects
  a different PID, an inexact line and a line the filter would drop.
- `daily_vm.py` asserts `takeover_seen`.

**Item 4, the report: done.** REPORT.md has a "Fix round 3" section with the failed run, the cause, the change, what
was run and what isn't verified.

## Timing: can the wait end before a backend that is tearing down has exited?

In practice, no. Let T0 be the moment the old core dies.

**1. When teardown starts.** The kernel closes the old core's sockets (EIS and D-Bus) before its pidfd turns
readable. So by the time the guard sees the death, both signals are already on their way to the backend, and
teardown starts on whichever arrives first:

- **The EIS connection closing.** The EIS task sends on `closed_tx` (`eis_server.rs:409`). `handle_eis_closed`
  (`portal.rs:2504`) then calls `eis_closed` (`portal.rs:1627-1645`), which calls `stop_worker_if_idle`. This takes
  milliseconds.
- **The frontend closing the session.** xdg-desktop-portal calls the backend's Session `Close` (`portal.rs:2554`),
  which runs `close_session` (`portal.rs:1532-1545`). How the frontend reacts to the core leaving the bus isn't in
  this repo, but upstream it sends `Close` as soon as it notices the peer is gone, again within milliseconds.

The failed run agrees: 20 ms after the new core started, its request was refused because teardown had already begun.

**2. From teardown to exit.**

- `begin_teardown` (`portal.rs:623-643`) sets its deadline to now plus `CONFIRM_TIMEOUT`, which is 1 s
  (`portal.rs:80`). Whether labwc confirms in time or not, `request_stop` runs no later than that deadline. On the
  unconfirmed path it first logs "did not confirm … within a second".
- `wait_for_stop` (`portal.rs:1619`) then wakes `serve`. In `main.rs`, `serve` logs "shutting down", calls
  `release_everything`, waits `SHUTDOWN_GRACE` (150 ms, `main.rs:30`) and returns.
- **Nothing slows the exit after that:**
  - the crate never uses `spawn_blocking` (checked with grep);
  - the Wayland thread is a plain thread that isn't joined;
  - `WaylandHandle::drop` only sends `Shutdown` (`wayland/mod.rs:252-256`);
  - no async task does a long blocking call.

  So dropping the runtime and the process exit take milliseconds.

**3. The worst case.** The backend is gone about 1.15 to 1.2 s after teardown starts, which is milliseconds after T0
when it starts promptly.

**4. Against the bound.** The guard's deadline starts only after it has seen T0 through the pidfd and finished the
cleanup and the `/proc` scan. So the 3 s bound ends at least 3.0 s after T0, which leaves about 1.8 s of margin. The
probe agrees: a backend that exits at 1.2 s releases the wait at 1.202 s.

**The only way for the wait to end too early.** Teardown would have to start more than about 1.85 s after T0, and
the new core's `CreateSession` would still have to arrive during it. That needs no EIS connection, so that only the
frontend's close can start the teardown, and a frontend stalled for about 2 s. The other late cases cost a delay,
not a failure:

- If teardown starts after the new session has been admitted, `stop_worker_if_idle` sees a session and doesn't tear
  down.
- If `begin_teardown` returns early because no worker runs, the backend admits the new session after the 3 s bound.

**The VM step's own timeouts leave room.**

- `wait-takeover` allows 15 s for the old core's death. That covers the guard's two 2 s waits after TERM and KILL,
  and the backend wait comes after it.
- `armed` then uses `wait_for` with 30 s. That covers the 3 s bound, the core's startup, the D-Bus start of a fresh
  backend and up to 8 s of worker startup (`WORKER_START_TIMEOUT`).

## What the changes touch

- **A normal launch with nothing to take over:** no `/proc` scan and no added delay (shown by the test).
- **`--enroll`:** it goes through the same `take_over`, so it waits only after a real takeover. Its pairing window is
  measured from the core's start, so the wait doesn't shorten it.
- **The login hook:** it runs in the background from autostart and hands over to the guard inside a scope. Nothing
  blocks on the wait.
- **The hub:** it already tolerated up to 4 s of TERM and KILL waits, and it only tracks the scope's state.
- **`--release` racing the wait.** During the wait, at most 3 s, the guard holds its lock but hasn't published its
  own record yet.
  - The record still names the dead guard and core, so `stop_guarded_deskflow` (`release.rs:118-158`) finds no live
    identity to kill and signals nothing it can't prove.
  - The old capture already ended with the old core's teardown, so the pointer comes back anyway.
  - The new core then starts unarmed, and pressing the release key again works on the new record.
  - This window existed before, at millisecond length. Low harm: a known limit.
- **The VM step's other checks:**
  - `armed` still proves the replacement works: a new session path, its clipboard grant, the scope, one Wayland
    connection, and that the `CreateSession2` sender is the recorded core.
  - `recorded-pair` is unchanged, and the notice check is stricter than before.
  - The gate can't pass without a working replacement.
- **What else the scan matches.** The same executable also runs as the CLI tools (`--release`, `--status`,
  `--revoke`, `--disarm`), and the same user might have a backend in another login. The scan waits on those too. At
  most that costs up to 3 s on the takeover path, and no signal is sent.

## New findings

All three are low, and none blocks.

1. **Low: the gate proves the result, not that the wait ran** (`daily_vm.py:353-374`).
   - A pass on 28ce2908 shows the replacement armed. It doesn't show that the scan matched the real backend in the
     image, for example that `/proc/PID/exe` reads back as `/usr/libexec/aresos-input-portal` on the image's root.
   - If it didn't match, the most likely effect is the gate failing again, not a false pass.
   - Optional fix: have `armed` report the backend's owner before and after the takeover, and require them to
     differ.
2. **Low, pre-existing and outside the brief:** a relaunch within about 1.2 s of a core that died on its own, or of a
   normal guard exit, gets no wait, because `stop_recorded_core` returns `False`. The backend refuses the new
   session, and the owner's next click works.
3. **Low, depends on code outside this repo: when the frontend sees the old backend leave.** xdg-desktop-portal must
   see the old backend leave the bus before it sends the new `CreateSession`. The core's startup gives tens of
   milliseconds of margin. Nothing to change.

SAFE for commit 28ce2908.

## Lead's note

The three low findings are known limits for this package: none can leave a capture with no way out, signal an
unproven process, or make the gate pass falsely. The VM run on 28ce2908 (46643325448) is the evidence for finding 1:
if the scan didn't match the image's backend, the takeover step fails again with the guard's log in the detail.
