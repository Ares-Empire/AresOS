# 321b fix round 2: the VM takeover step doesn't wait for the takeover

The Deskflow VM gate on `1f2228bf` failed: run 46597885255, job "Deskflow DRM output gate". Everything up to the
new step passed. The real core did outlive its guard (`core_outlived_guard: true`, guard 4988, core 5008), and
`old_core_alive_before_hub` was `true`. Then:

- **`armed` (operation 359) returned the old core.** It returned pid 5008, its old scope
  `app-aresos-org.deskflow.deskflow-5fcdc236dc14fbf2.scope` and its old session `1_221`. `armed` waits for "one
  armed Deskflow session", and the old core's session was still armed. So it returned at once, before the new guard
  had even started, and `core_pids()` still saw only the old core.
- **`recorded-pair` (operation 360) failed straight after:** `AssertionError: the old core survived the hub
  relaunch`.
- **The fixture restart that followed also failed:** `server and guarded profile stopped: False`. `stop` kills the
  cores it finds once, then waits. The new guard's takeover was most likely still running. It then started its own
  core and profile, which `stop` never killed.

The new guard's output (the hub probe's `server.log`) is not in the evidence, so we can't see from this run whether
the takeover itself worked. The unit tests show it does with the stand-in core.

## Fix

1. **Wait for the takeover before checking the replacement.** In `os/ci/deskflow/actions.py` and `daily_vm.py`,
   after `hub` and before `armed`, wait, bounded, until the old core's pidfd (kept since `kill-guard`) turns
   readable.
   - **Timeout:** about 15 s covers the guard's start, its 2 s SIGTERM wait and its 2 s SIGKILL wait. Say in a
     comment why that bound was picked.
   - **On timeout,** fail with the hub probe's output, the tail of `server.log`, in the error. If the guard refused,
     the gate then shows why.
   - **Then `armed`,** which must now find the replacement. Keep `daily_vm.py`'s check that the armed core is the
     recorded one and is not the old core, and keep both samples in the reported check.
   - Don't loosen any existing check.
2. **Show the guard's output when the step fails.** Also put the tail of the hub probe's log into the failure detail
   when `armed` or `recorded-pair` fails in this step. Keep the logs' privacy filters as they are: the gate already
   checks that no log carries input or clipboard markers.
3. **A pass must prove the takeover happened in the image** (mac-capacity, 2026-12-01). A pass shouldn't only
   mean that nothing failed.
   - **The guard says what it did.** When the guard stops an earlier core, it writes one line to stderr, for
     example `aresos-deskflow: stopped an earlier Deskflow server (pid N) left by a guard that ended`. It goes to
     stderr only, with no input or clipboard content, so the journal shows it too.
   - **The step always keeps the guard's output.** It saves the hub probe's output (the tail of `server.log`, filtered
     the same way the other logs are) into the evidence on every run, not only on failure. The step's operation
     result is enough, since `operations.jsonl` goes into the evidence.
   - **A pass needs that line.** The step asserts that the line names the old core's PID, and reports it in the
     check.
   - Add a unit test for the guard's line in `test_aresos_deskflow.py`.
4. **Tests.** Update `os/tests/test_deskflow_vm.py` for the new order, including a timeout case whose error carries
   the probe log.
5. **Report.** Add a "Fix round 2" section to `REPORT.md`: the failed run, the cause, the change, and what you ran.

Nothing else changes. The guard changes only by the line in fix 3, and `release.rs` stays as it is.

## Hosted runs

**Don't dispatch any.** The lead dispatches them on the final head.
