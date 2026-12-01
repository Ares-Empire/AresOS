# 321b Deskflow guard takeover

## Done

- `os/config/usr/libexec/aresos-deskflow` validates the previous private process record under the launch
  lock. It waits for the recorded core to exit before clearing leftover private profiles and publishing the
  new record. An invalid record or a core that survives both waits prevents startup and preserves the record.
  At exit, the guard compares the current record to the exact bytes it last published before removing it.
- `os/tests/test_aresos_deskflow.py` covers the killed guard, signal escalation, a reused PID, an exited
  process, invalid records, a core that stays alive, a replacement record, and profile cleanup around symlinks.
  Only tests that need PySide6 skip when the package or one of its submodules is missing.
- `os/ci/deskflow/actions.py` and `daily_vm.py` add a takeover case immediately before the frozen-backend
  release check. The guest kills the armed core's guard, records whether the original core survived, and
  lets the hub relaunch it. The gate requires one new core whose record names its actual guard, checks both
  process start times and UIDs, reconnects the approved peer and captures again before freezing the backend.
  The existing release and local-key checks then verify that the replacement core and guard are gone.
  `os/tests/test_deskflow_vm.py` checks that the VM rejects an extra core or a stale guard identity.
- B321's duplicate-core limit moved to “Closed in 321b”. [Known limits](../321-deskflow-image/KNOWN-LIMITS.md)

## Verified

Local test commands used `TMPDIR="$PWD/.work/t"` and `QT_QPA_PLATFORM=offscreen`.

- Before editing the guard, `git diff --exit-code 6dfdb91a -- os/config/usr/libexec/aresos-deskflow` exited
  0 with no output. Against that merged version, `python3 -m unittest discover -s os/tests -p
  'test_aresos_deskflow.py' -k test_dead_guard_core_ends_before_next_core_starts -v` ran one test and failed
  with `AssertionError: True is not false : the second core started while the first ran`.
- With the fix, `python3 -m unittest discover -s os/tests -p 'test_aresos_deskflow.py'` printed
  `Ran 20 tests in 31.980s` and `OK`. The real-process takeover regression passed, including SIGKILL
  escalation against a stand-in that ignored SIGTERM.
- `python3 -S -m unittest discover -s os/tests -p 'test_aresos_deskflow.py' -v` printed
  `Ran 20 tests in 0.005s` and `OK (skipped=17)`. All three `LoginTest` cases printed `ok`.
  With `python3 -S -`, a test driver supplied a PySide6 package loader whose `exec_module` raised
  `ImportError('injected PySide6 failure loading libEGL')`. Discovery of the same named module
  printed the injected import error and `FAILED (errors=1)`, and exited 1.
- `python3 -m unittest discover -s os/tests -p 'test_deskflow_vm.py'` printed
  `Ran 29 tests in 0.025s` and `OK`.
- `python3 -m py_compile os/config/usr/libexec/aresos-deskflow os/ci/deskflow/actions.py
  os/ci/deskflow/daily_vm.py os/tests/test_aresos_deskflow.py os/tests/test_deskflow_vm.py` and
  `git diff --check` exited 0 with no output.
- `find .work -type f -size +500000000c -print` printed no files.

GitHub accepted both dispatches on branch `pkg/321b-deskflow-guard` at code head
`701264c27ded51adf35477554a78d6cd8cfc2b5d`. [PR #196](https://github.com/Ares-Empire/AresOS/pull/196)

- `gh workflow run "OS image" --ref pkg/321b-deskflow-guard -f checks_only=true`
  returned run [46594473898](https://github.com/Ares-Empire/AresOS/actions/runs/46594473898).
- `gh workflow run "OS image" --ref pkg/321b-deskflow-guard -f check_build=deskflow`
  returned run [46594508118](https://github.com/Ares-Empire/AresOS/actions/runs/46594508118).

## Not verified

The hosted results, whether the pinned Deskflow core outlives its guard in the VM, and the physical
keyboard, pointer and Mac rehearsal are pending. The local Qt tests used the existing offscreen platform.

## JUDGMENT-CALL

Takeover checks PID, Linux start time, and UID through `/proc`, with a pidfd opened before the checks
and tested for exit afterward. It signals only the second record line through that fd. An executable
check would have to allow the startup shell between registration and exec as well as the real core and
the test stand-in. Adding that check later would require defining those accepted forms and covering
each in the image and the fixture. The private runtime and the documented same-user trust boundary
are the basis for using the process identity alone.

## PLAN-GAP

The one-core invariant covers relaunch after a guard crash. The frozen-backend release itself reads
one snapshot of the record. A launch that publishes a new core after the read can leave that core
starting while release drops the frozen backend's grab. The new core can reconnect while sharing is On.
The same window exists when release reads a guard-only record just before that guard publishes and starts
its core. Serializing release with core startup would also require coordination in the release path,
which the brief puts out of scope. [Known limits](../321-deskflow-image/KNOWN-LIMITS.md#login-release-and-logging-step-4)

## Open questions

- Does `core_outlived_guard` report true for the pinned Deskflow binary in the hosted guest? If it reports
  false, the guest still checks the hub replacement and emergency release, and the real-process stand-in
  exercises takeover of a surviving core.
- Does R30 also require the emergency release to cover overlapping launches?

## Fix round 1

### Done

- The guard treats `ENOENT` from `pidfd_open` as a gone core. The regression records a live non-leader
  thread with its own start time and verifies the replacement starts without signalling the thread.
- The guard checks that `XDG_RUNTIME_DIR` is absolute, private, owned by the user, and a real directory
  before taking the launch lock. Takeover refusals tell the owner to log out and in again, then open
  Deskflow. The original error remains attached as the cause.
- The ordering test now checks the old core's pidfd at the replacement's two-line record write. The
  fixture defers delivery of the final signal until the guard starts its blocking poll, so an exit that
  happens to run ahead of startup cannot hide a missing wait.
- The VM keeps the old core's pidfd through the hub launch. The replacement check reports both
  `core_outlived_guard` and `old_core_alive_before_hub`, and requires the old pidfd to show exit. Both
  values of the pre-hub sample can pass when the old core is gone and the replacement meets the existing checks.
- The known limits now cover all four release interleavings, the cursor left on the barrier strip, the
  same-user trust boundary, a second login keeping the runtime directory, reserved profile names, and
  PID identity. [Known limits](../321-deskflow-image/KNOWN-LIMITS.md#login-release-and-logging-step-4)

### Verified

Local runs used `TMPDIR=/proc/self/cwd/.work/t`, `XDG_RUNTIME_DIR=/proc/self/cwd/.work/t`, and
`QT_QPA_PLATFORM=offscreen`, with `DISPLAY` and `WAYLAND_DISPLAY` unset. The test modules ran sequentially.

- Before fix 1, `python3 -m unittest discover -s os/tests -p 'test_aresos_deskflow.py' -k
  test_pid_reused_as_thread_allows_launch_without_signalling -v` on the `f01656db` guard printed
  `FileNotFoundError: [Errno 2] No such file or directory` at `os.pidfd_open(pid)`, followed by
  `Ran 1 test in 0.026s` and `FAILED (errors=1)`. It exited 1.
- A `python3 -` driver ran `test_aresos_deskflow.TakeoverTest.test_dead_guard_core_ends_before_next_core_starts`
  against a scratch copy of the guard with the post-SIGKILL wait bypassed. It printed
  `AssertionError: [] is not true : the replacement published its core before the old core exited`,
  `Ran 1 test in 2.215s`, and `FAILED (failures=1)`. It exited 1. The scratch copy was removed.
- `python3 -m unittest discover -s os/tests -p 'test_aresos_deskflow.py'` printed
  `Ran 22 tests in 32.114s` and `OK`, including the thread reuse and ordering regressions.
- `python3 -m unittest discover -s os/tests -p 'test_deskflow_vm.py'` printed `Ran 30 tests in 0.027s`
  and `OK`. The new case checks the two pre-hub outcomes and rejects a surviving old core.
- `python3 -S -m unittest discover -s os/tests -p 'test_aresos_deskflow.py' -v` printed
  `Ran 22 tests in 0.005s` and `OK (skipped=19)`. Each of the three `LoginTest` cases printed `ok`.
- `git diff --check` exited 0 with no output. `find .work -type f -size +500000000c -print` printed no files.

### Not verified

The hosted VM still needs to show whether the pinned Deskflow core survives to the hub sample. The physical
keyboard, pointer and Mac rehearsal remains pending.

## Fix round 2

### Done

- The Deskflow DRM output gate in run `46597885255` on `1f2228bf` found core `5008` alive both after its
  guard died and just before the hub launch. `armed` returned the old core's still-armed session before the
  new guard could take over. `recorded-pair` then failed with `the old core survived the hub relaunch`, and
  the fixture restart timed out waiting for the server and profile to stop. See [FIXES-2.md](FIXES-2.md).
- The VM now waits up to 15 seconds for the old core's pidfd after launching from the hub. `armed` waits for
  a different session because the backend can still be closing the old one after its process exits. The gate
  still checks that the armed core and its replacement guard match the record and reports both survival samples.
- The guard logs the stopped core's PID to stderr. The gate saves the hub probe's filtered `server.log` tail
  in the operation evidence and requires the exact line for the old PID before reporting a pass. A timeout,
  an `armed` failure, or a `recorded-pair` failure includes the filtered tail in its error.

### Verified

The two named modules ran sequentially with `TMPDIR=/proc/self/cwd/.work/t`,
`XDG_RUNTIME_DIR=/proc/self/cwd/.work/t`, and `QT_QPA_PLATFORM=offscreen`. `DISPLAY`, `WAYLAND_DISPLAY`,
and `DBUS_SESSION_BUS_ADDRESS` were unset.

- `python3 -m unittest discover -s os/tests -p 'test_aresos_deskflow.py'` printed two takeover notices from
  the stand-in cores, `Ran 23 tests in 32.870s`, and `OK`. The new test checks the exact stderr line against
  the PID of a real stand-in process.
- `python3 -m unittest discover -s os/tests -p 'test_deskflow_vm.py'` printed `Ran 33 tests in 0.030s` and
  `OK`. The tests cover the wait order, the stale session, the missing and wrong-PID notices, and the log
  tail on timeout, `armed` failure, and `recorded-pair` failure. The timeout fixture verifies log filtering.
- `git diff --check` and `git diff 3349daed..HEAD --check` exited 0 with no output. After removing the empty
  test scratch directory, `find .work -type f -size +500000000c -print` printed no files.

### Not verified

The updated gate still needs a hosted image run on the final head. The lead handles that run.

## Fix round 3

### Done

- The Deskflow VM gate on `1a07ceb5` stopped the old core, then the replacement exited 20 ms after startup
  with `AccessDenied` and “sharing is off.” The old core's disconnect closed its last portal session and
  began backend teardown. The replacement reached that backend while it was refusing new sessions and before
  D-Bus could activate a fresh one. [Failed run 46619150712](https://github.com/Ares-Empire/AresOS/actions/runs/46619150712)
- After stopping a recorded core, the guard pins candidates with pidfds and checks the user's UID and the
  executable path `/usr/libexec/aresos-input-portal`. It waits for the matching processes to exit without
  signalling them, using a shared three-second budget to allow for labwc's one-second confirmation and
  process exit. The guard proceeds immediately when no backend matches or no old core was stopped. A
  backend that survives the wait and a broken stderr pipe both allow startup to proceed.
- The VM requires the exact notice for the old PID anywhere in the filtered `server.log`. Failure details
  still use the filtered tail of the last 24 lines. The guard and VM code are at `424d1057`.

### Verified

Both named modules ran sequentially with `TMPDIR=/proc/self/cwd/.work/t`,
`XDG_RUNTIME_DIR=/proc/self/cwd/.work/t`, `XDG_CONFIG_HOME=/proc/self/cwd/.work/t/config`, and
`QT_QPA_PLATFORM=offscreen`. `DISPLAY`, `WAYLAND_DISPLAY`, `DBUS_SESSION_BUS_ADDRESS`, and `XAUTHORITY`
were unset. The guard tests limited backend discovery to their own fixture processes.

- The first `python3 -m unittest discover -s os/tests -p 'test_aresos_deskflow.py'` printed
  `Ran 28 tests in 33.839s` and `FAILED (failures=2)`. The fixture supplied a `/proc/self/cwd` alias for
  the stand-in executable, while `/proc/PID/exe` reported the resolved path. The fixture now supplies the
  resolved path.
- The rerun of `python3 -m unittest discover -s os/tests -p 'test_aresos_deskflow.py'` printed five takeover
  notices, `Ran 28 tests in 37.307s`, and `OK`. The new cases cover backend exit before core startup, startup
  after the timeout with the backend still alive and unsignalled, no matching backend, a launch without
  takeover, and broken stderr.
- `python3 -m unittest discover -s os/tests -p 'test_deskflow_vm.py'` printed `Ran 34 tests in 0.030s`
  and `OK`. The new case finds a notice older than the tail and rejects a different PID, an inexact line,
  and a line removed by the privacy filter.
- `git diff --check` and `git diff 59bc1776..HEAD --check` exited 0 with no output.
  `find .work -type f -size +500000000c -print` printed no files.

### Not verified

The final head still needs the hosted Deskflow VM gate. The lead handles the hosted runs.
