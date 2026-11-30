# Review 1 of PR183 (B365, the native home with a black picture), head 712581b2

## BLOCKING

None.

## SHOULD-FIX

**1. The VM check can pass while the home keeps crashing.**
- **Evidence:** `os/ci/overlay/checks.py:143-158` waits until one `/usr/bin/python3 /usr/libexec/aresos-home` process has been seen once. Nothing afterwards checks that the same process is still running, or that the supervisor never logged an end. The supervisor log is already read at `:202`, but nothing checks it for the home.
- **Why it matters:** the throwaway image's VM session is the only place where the real home runs under the real supervisor and the image's own labwc before the laptop. Suppose a home fails only in the image, for example a missing typelib or a GTK or Wayland problem the worktree probes don't reproduce. It would exit within about 0.3 s, and the supervisor restarts it after 2, 10, 30 and 60 s. The wait loop polls about once a second, so it may or may not see one of those short lives. The hosted gate would then pass or fail by chance, while the owner sees the bare background as before. That is a check that passes while the session behaves wrong.
- **Fix:** after the environment assertions, read `/proc/<pid>/cmdline` again for the same PID and require the same command line. In `supervisor_log`, require exactly one `started the native home scope` and no `the native home … retry in` line. Optionally, require that the helper's log has no `refused a view hello`, which shows the home's hello was accepted with the real token and instance.

## NIT

**1. A retry is logged that never comes.**
- **Evidence:** `os/config/usr/libexec/aresos-desktop:2703-2712` (`home_ended`) always logs `retry in N s`, even while `home_wanted()` is false.
- **Why it matters:** at every logout the home ends with labwc. If the supervisor is still in its stop routine, it logs a retry that never happens, which is misleading when someone reads `desktop.log` after a problem. The behaviour itself is correct, because `pending()` gates `home_due`.
- **Fix:** while the gate is closed, log "no retry while the session ends or stops" instead of the wait.

**2. The home scope has no stop timeout.**
- **Evidence:** `os/config/usr/libexec/aresos-desktop:1138-1142`.
- **Why it matters:** the known limit "A hung home outlives its labwc" says the user manager's own end takes it. But a home whose main loop hangs also ignores SIGTERM, because `GLib.unix_signal_add` only acts when the main loop runs. When the user manager stops at shutdown, it waits the default stop timeout for `aresos-home.scope` before SIGKILL. The game scope sets `TimeoutStopSec` for exactly this reason (`GAME_STOP_TIMEOUT`, `:339`).
- **Fix:** the brief fixes the command word for word, so either add this cost to that known limit, or let a later package add `--property=TimeoutStopSec=5s`. It is rare and bounded.

**3. A successful hello with a minor other than 3 is treated as a refusal.**
- **Evidence:** `os/config/usr/lib/aresos-home/aresos_home/helper.py:379`.
- **Why it matters:** with that reply, `HomeView` reconnects every 2 s. Part B says a reply that doesn't grant `screens` keeps the view connected. This can't happen with the shipped helper: it always answers a minor-3 hello with minor 3, and a 1.2 helper's reply already fails `HelperPeer`'s protocol check. So this is recorded only and needs no change.

## Checked and found sound

**Supervisor (`aresos-desktop`).** I traced the attempt state machine by hand.
- From `start()` on, exactly one of these holds at any time: a pending `home_due`, a running query or kill, or a watched home (launch child or adopted pidfd).
- Every bound clears its step in its own action, so no expired deadline stays in `pending()`. A late exit only reaches the stale-child return. While the gate is closed, `home_due` is left out of `pending()`, so nothing spins in STOPPING or after the session ends.
- Every error type a step can raise (`OSError`, `ValueError`, `SubprocessError`, including `UnicodeDecodeError`, the malformed `systemctl` output and the `IndexError` → `ValueError` in `home_ticks`) is caught inside the handlers. `Popen` with `preexec_fn`, the non-blocking `os.read` and small `/proc` reads are the only work done in the loop, so nothing waits.
- **No second home:** the fixed unit name stops one in every race I tried. These were a supervisor replaced mid-launch, two supervisors adopting, a failed query followed by a plain start, and a rotation racing scope collection.
- **Adoption** follows the brief's six steps in order. A PID reused between reading `cgroup.procs` and opening the pidfd only ever leads to a kill by unit name, never a signal to a PID.
- **Rotation** signals only through the pidfd. A rotation's end is not counted, and failed signals keep backing off.
- **Token and nonce:**
  - The token reaches only `systemd-run`, which execs into the home; never argv, `--setenv`, the query or the kill.
  - `LD_PRELOAD` is stripped from all three children and placed after `--`.
  - Logs carry only exception type names and exit statuses.
- **The supervisor's exit:** `end_children` and `Loop.close` leave the home and an in-flight `systemd-run` running.
- `Popen.kill` polls before it signals, so a killed step child can't hit a reused PID.

**Helper (`aresos-shell`).**
- The `screens` grant and per-connection delivery match part A.
- Output choice, the name filter, `world` and `covered` match too. `covering()` without `output` behaves exactly as before.
- The two-screen return ignores only `view:home`. I found no other helper behaviour keyed on connected views that the home changes: `view.focused` stays false, and there are no idle timeouts. The home uses one of the four view slots for good, which is harmless.

**HomeView and the program.**
- `HomeView` sends only its hello. It keeps the newest `screens` until it has checked its grant, drops events when not granted, ends the connection on an invalid event, and publishes "no live screens" on every drop.
- **Old laptop home:** it is unchanged apart from the `process` import. The names `helper.py` now exports don't clash with it, and `HelperPeer`'s defaults keep its 1.2 behaviour.
- **The picture:**
  - It is one background-layer surface with keyboard mode none, anchored on all four edges with exclusive zone -1, in the colour `SHADOW`.
  - The preload check before GTK prevents a toplevel fallback. The labwc root mouse bindings it now covers were already set to do nothing.

**Image and VM checks.** These do what part E asks, apart from SHOULD-FIX 1. `$layer` is defined before the new image block, and the decoy expectations are right for both entries.

**Memory evidence.** It is sound:
- The picture's buffers are shared memory, so `Pss_Anon` being the same shown and hidden is plausible.
- After the hide, `Pss_Shmem` drops to 0.
- `smaps` is read directly for `gdk-wayland` mappings, which none of the five hidden samples had.
- Native median 21,740 KiB against a bound of 30,788 KiB.

**Changes to existing tests are justified and don't weaken anything:**
- `os/tests/test_aresos_guardian.py:1567` raises the `pidfd_send_signal(` count from 2 to 3. The brief's rotation needs it, and the new assertion ties the third use to `signal_home`.
- `os/tests/test_aresos_guardian_loop.py:1113` waits for a stricter ready condition.
- The added `adopt_running_home` setup lines only take the home's timers out of tests that assert an exact `pending()` list.

I agree with every known limit in `REPORT.md`, including the unreadable-environ rotation.

**Tests I ran, each alone, all OK:**
- `test_aresos_home.py`: 21 tests, 11 headless ones skipped without the layer library.
- `test_aresos_shell_views.py`: 44.
- `test_aresos_shell_open_apps.py`: 32.
- `test_aresos_desktop.py -k NativeHomeTest`: 17.

SAFE
