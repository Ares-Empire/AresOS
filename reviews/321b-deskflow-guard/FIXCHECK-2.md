# 321b fix check 2 (Claude Opus 5.5, high, fresh agent) on `1a07ceb5`

Codex wrote fix round 2, so this check is from the other family. It covers `git diff 3349daed..1a07ceb5`.

**Verdict:** all five items in FIXES-2 are done correctly. Nothing new blocks the merge.

## How I checked

- Both permitted test modules, one at a time, with display, Wayland and bus variables unset and a scratch runtime
  directory:
  - `test_aresos_deskflow.py`: 23 tests OK. The two stand-in takeovers print the new line.
  - `test_deskflow_vm.py`: 33 tests OK.
- A scratch script (`.work/fixcheck-2/paths.py`) loaded the guard's `stop_recorded_core` and ran it on five cases:

| Case | Result | Takeover line |
|---|---|---|
| Missing PID | returns | none |
| Live process with the wrong start time | returns, not signalled | none |
| Process already ended (zombie) | returns | none |
| Stops on SIGTERM | returns | printed |
| Ignores SIGTERM, stops on SIGKILL | returns | printed |

- The failed run's `operations.jsonl` (operations 356–364).

## Per item

**1. Wait before `armed`: done.**

- **The wait.** `wait-takeover` (actions.py:917-925) takes the pidfd that `kill-guard` saved. It waits up to 15 s for
  the pidfd to turn readable and closes it in `finally`. A comment says why 15 s: the hub start plus the guard's two
  2 s waits.
- **On timeout** it raises `TimeoutError('the old core survived the hub relaunch\nHub server.log tail:\n…')` with
  the filtered tail of the log. The traceback text reaches `operations.jsonl`. `attempt()` keeps the last 1800
  characters, and the tail is at most 1200 of them.
- **The order** in daily_vm.py:350-355 is `kill-guard`, `hub`, `wait-takeover`, then `armed`. The unit test asserts
  exactly this order.
- **Checks kept.** The core must be the armed PID and not the old core, and the guard must be new. Both samples
  (`core_outlived_guard`, `old_core_alive_before_hub`) stay in the check.
- **`armed` can no longer return the old session.** Two things stop it:
  - `armed_inventory` (actions.py:865-868) rejects the session path that `kill-guard` returned.
  - The two-session branch of `deskflow_session` (actions.py:543-547) needs both sessions to come from one sender,
    the single live core. An old session next to a new one gives `None`, so the wait goes on.
- **Defence in depth.** `pid, = core_pids()` runs only after the old core's pidfd turned readable. A zombie fails
  `readlink(exe)`, so it isn't counted.
- **Other callers are unchanged.** `restart_pair` and the reboot-on boot pass no `previous_session`, so they behave
  as before.
- **Nothing was loosened.** The old zero-timeout liveness check in `recorded-pair` became the bounded wait before
  `armed`, which is the intended change.

**2. Guard output when `armed` or `recorded-pair` fails: done.**

- In daily_vm.py:356-363, any exception in `armed`, `recorded-pair` or the two identity checks calls
  `takeover-log`. It re-raises as an `AssertionError` that carries the log tail and chains the original error.
- The filter is the same expression as the existing safe tail at actions.py:1617: the last 24 lines, minus lines
  matching `LOG_DATA`.
- The tests cover both failing operations.

**3. A pass proves the takeover happened: done.**

- **When the guard prints its line.** Only at aresos-deskflow:339, inside `if exited.poll(2000)`, after a signal it
  sent. So the line appears only once the recorded core, with a verified start time, has really exited. No "nothing
  to stop" path prints it (scratch runs above).
- **What the line holds.** It goes to stderr and holds only the PID: no input, no clipboard content. It doesn't match
  `LOG_DATA`, so neither the tail filter nor the final log-privacy check (actions.py:1519-1533) removes or flags it.
- **What a pass needs.** daily_vm.py:365-370 needs the exact line for the old PID in the tail before it records the
  pass, and it reports the line as `takeover_line`.
- **The line can't come from elsewhere.** `start_probe` opens `server.log` with `'w'`, so each `hub` truncates it,
  and only the guard writes this text. `hub_launch` execs `systemd-run --scope` from the probe, so the guard inherits
  the probe's stderr.
- **It always reaches the evidence:**
  - on a pass, through the `takeover-log` result in `operations.jsonl`;
  - on a timeout, in the traceback;
  - on an `armed` or `recorded-pair` failure, through the recorded `takeover-log` operation.
- **Unit test.** `test_takeover_reports_the_stopped_core_on_stderr` checks the exact stderr text with a real
  stand-in PID.

**4. Tests: done.** The tests cover:

- the new order and the 15 s wait;
- a timeout whose error carries the filtered tail, with input and clipboard markers and older lines dropped;
- a missing line, and a line that names the wrong PID (both fail);
- the log tail when `armed` or `recorded-pair` fails;
- the stale-session filter in `DeskflowSessionTest`.

**5. Report: done.** REPORT.md has a "Fix round 2" section with the failed run, the cause, the change, the test runs
and the hosted run left to the lead.

## What the changes touch

- **The guard:** only the one stderr line. How it decides and how it signals are unchanged.
- **`freeze` and `frozen-exited`:** unchanged. They now act on the replacement pair. `recorded-pair` has already
  shown it is the recorded guard and core, the same kind of pair a normal hub launch makes.
- **`restart_pair`:** unchanged. It uses `hook`, not `hub`, and passes no `previous_session`.
- **The failed run's `stop` race (operation 364, core 5253 alive after `stop`):** much less likely now, because a
  failure after `wait-takeover` comes only once the takeover has finished. A guard still mid-takeover when
  `wait-takeover` times out can still race `stop`. That can only fail the gate, never pass it.
- **The log-privacy check:** the server runs gain only one line, which carries nothing sensitive.
- **`kill-guard`:** now also returns `session`. The key only ends up in the case-5 check.

## Does it settle the failed run?

- **It addresses the failure.** Operation 359 returned the old session `1_221` and the old PID 5008. The path filter
  and the pidfd wait now stop both.
- **A refusal in the image would show clearly:**
  - A refusal before signalling (an invalid or non-private record) leaves the old core running. `wait-takeover`
    times out after 15 s, and the tail shows "Could not start Deskflow. …". stderr is line-buffered and the message
    is printed before `kdialog`, so it is in `server.log` in time.
  - A refusal after the stop shows as the `armed` timeout plus the tail.
- **It can't pass without the takeover.** A pass needs the old core's pidfd to turn readable, the guard's own line
  after the exit for that PID in this launch's log, and the armed core to be the newly recorded one. If the core
  died on its own, the gate fails, never passes.

## New findings (none blocking)

- **Low: a false fail is possible from the tail window** (daily_vm.py:365-368, actions.py:773-775).
  - The line is searched only in the last 24 lines of `server.log`, read after `armed`. If the new core logged more
    than 23 lines before then, the gate would fail even though the takeover worked. It can never pass falsely.
  - It's unlikely: in the failed run the whole probe `server.log` had 16 lines at the `log` step, client traffic
    included (operation 352).
  - The fix, if it ever shows up: search the whole filtered log for the line.
- **Low: a broken stderr pipe can turn a finished takeover into an error** (aresos-deskflow:339).
  - If the guard's stderr is a pipe whose reader has gone, the `print` raises `BrokenPipeError` after the old core
    was stopped. The launch then fails with an error, and the error handler's own `print` fails too.
  - The owner is not locked out: the next launch finds the core gone and starts normally. Hub launches send stderr
    to `/dev/null`, so they aren't affected.
  - The fix: wrap the print in `try/except OSError: pass`, as `relay_core_output` already does.
- **Info: the journal doesn't always get the line.** FIXES-2 says the journal shows it too. That holds for
  login-hook launches. Hub launches send stderr to `/dev/null` (aresos-shell:2706-2710), so there only the VM's
  direct launch sees it. This doesn't weaken the gate.
- **Info:** a pass now also needs the core to outlive its guard until the new guard runs. That is the intended
  tightening.

Scratch files are only under `.work/fixcheck-2/`. Nothing in the repo was edited, and the hosted runs were left to
the lead.

SAFE for commit 1a07ceb5.

## Lead's note on the two low findings

Both stay as known limits for this package: neither can make the gate pass falsely or leave a capture with no way out,
and the checker rates both low. Each would also be cheap to fix along the way in a later Deskflow change: search the
whole filtered log, and guard the print.
