# 321c The hosted checks run Deskflow's takeover tests

Built by a Claude agent on Opus 5.5. The lead made fix round 1 (last section).

## Done

- **`os/tests/deskflow_guard.py` (new):** `load_guard` loads the guard for the tests. Where PySide6 is missing, it puts
  a stand-in into `sys.modules` while the guard loads, then puts back whatever was there before.
  - Its `QSettings` has only the calls a takeover launch makes. It reads and writes the real ini file. It has no Qt
    escaping, so any name or value that Qt might quote, escape or split raises an `AssertionError`.
  - `Qt`, `QTimer`, `QApplication` and `QMessageBox` can be imported. Using one raises an `AssertionError` that names it.
- **`os/tests/test_aresos_deskflow.py`:**
  - `TakeoverTest` no longer needs PySide6. With PySide6 installed it still uses the real one. `PairingTest` stays gated.
  - The takeover tests start the first guard in a process of its own. That process loads its guard the same way, with
    the same choice of Qt.
  - `test_pid_reused_as_thread_allows_launch_without_signalling` first asks the kernel what `pidfd_open` answers for its
    thread. EINVAL skips the test and names the reason. Any answer except EINVAL and ENOENT fails it.
  - Three new tests:
    - One takeover test compares the new core's settings line by line. It expects the same lines from the real
      `QSettings` and from the stand-in, so it shows that the stand-in really reads and writes the file.
    - Two tests of the stand-in: it is gone from `sys.modules` after a load that worked and one that failed, and a
      dialog on it fails.
- The guard, every other shipped file and the workflow are unchanged. No test was loosened and no timeout changed.

## Verified

All on the laptop (kernel 7.2.9, Python 3.14.8, PySide6 6.11.2), with Qt offscreen and stand-in cores.

- **With PySide6:** `python3 -m unittest discover -s os/tests -p 'test_aresos_deskflow.py' -v`, twice. Nothing skipped.
  - `Ran 31 tests in 36.572s`, `OK`
  - `Ran 31 tests in 36.827s`, `OK`
- **With PySide6 blocked from import**, by an import hook in a scratch runner, twice. All 15 `TakeoverTest` tests printed
  `ok`. The 11 skipped tests are the 11 in `PairingTest`, each with `skipped 'Deskflow tests need PySide6'`.
  - `Ran 31 tests in 11.397s`, `OK (skipped=11)`
  - `Ran 31 tests in 11.427s`, `OK (skipped=11)`
- **The same without a scratch runner:** `python3 -S -m unittest discover -s os/tests -p 'test_aresos_deskflow.py' -v`
  printed `Ran 31 tests in 11.394s`, `OK (skipped=11)`.
- **With PySide6 hidden from every process**, the first guard's included: the normal command in a private mount namespace
  (`bwrap`, an empty folder over PySide6) printed `Ran 31 tests in 11.395s`, `OK (skipped=11)`.
- **Broken guards.** Scratch copies of the guard, never committed, run with PySide6 blocked:
  - **Starts the new core without waiting for the old one** (`if exited.poll(2000):` became `if True:`):
    `FAILED (failures=2, skipped=11)`.
    - `test_dead_guard_core_ends_before_next_core_starts`: `AssertionError: [] is not true : the replacement published
      its core before the old core exited`
    - `test_live_core_after_both_signals_refuses_launch`: `AssertionError: OSError not raised`
  - **Skips the runtime directory check** (`private_runtime_dir()` became `Path(os.environ['XDG_RUNTIME_DIR'])`):
    `FAILED (failures=8, skipped=11)`, all in `test_bad_runtime_directory_refuses_before_locking`. The seven bad
    directories each fail, and so does the check for a leftover lock file.
    - The public, linked, relative, unset and foreign ones: `AssertionError: (<class 'OSError'>, <class 'ValueError'>)
      not raised`
    - The regular file: `AssertionError: "Deskflow needs a private runtime directory" does not match "[Errno 20] Not a
      directory: ..."`. The missing one fails the same way with `[Errno 2]`.
  - **Five more copies**, to test the stand-in itself. Each failed:
    - without the ENOENT catch: the thread test, `FAILED (errors=1, skipped=11)`;
    - with `poll(0)` instead of the wait: `FAILED (failures=4, skipped=11)`;
    - with a message box during the takeover: `AssertionError: the guard used QMessageBox.warning, which a takeover
      launch must never reach`, `FAILED (failures=15, skipped=11)`;
    - without `tlsEnabled`: the new settings test, `FAILED (failures=1, skipped=11)`;
    - without `profile.sync()`: `FAILED (failures=13, skipped=11)`.
- **The kernel probe.** I made `os.pidfd_open` answer differently for the thread. EINVAL printed `skipped "pidfd_open
  answers EINVAL on this kernel for a thread that is not a group leader; the guard expects ENOENT, as the image's kernel
  answers"`. ESRCH, EPERM and a successful open each failed the test. The laptop's own answer is ENOENT, and there the
  test runs.
- **Bindings:** neither test file is in the active binding table, so there was nothing to rebind.
- The runs left no test processes behind. `.work/` holds under 1 MB.

## Not verified

- **The hosted run.** The lead watches the `checks_only` run on the final head and records it. I don't know which answer
  the runner's kernel gives, so the thread test may be skipped there for the reason above.
- **Python 3.12**, which the runner should have. Both files parse under its grammar, but they ran only on 3.14.

## JUDGMENT-CALL

None.

## PLAN-GAP

None. The tests pass without a change to the guard.

## Open questions

None.

## Fix round 1 (the lead, after `REVIEW-1.md`)

All three findings were right and are fixed. Only `os/tests/test_aresos_deskflow.py` changed.

1. **Blocking, the lock.** The held-lock test moved from `PairingTest` to `TakeoverTest`
   (`test_a_second_guarded_launch_does_not_touch_the_running_core`), so it runs without PySide6. It now also checks that
   neither a normal launch nor `--enroll` reaches `take_over` while another guard holds the lock.
2. **Should-fix, the settings.** The settings test compares the new core's settings by section. It also checks that the
   new core starts with the saved Mac in its trust list.
3. **Nit, QtTest.** The stand-in now depends only on what the guard itself imports. A missing `PySide6.QtTest` skips the
   pairing tests and nothing else.

**Run on the laptop:**

- With PySide6: `Ran 31 tests in 36.733s`, `OK`, nothing skipped.
- With `python3 -S` (no PySide6): `Ran 31 tests in 11.527s`, `OK (skipped=10)`. The 10 are `PairingTest`, which lost one
  test to `TakeoverTest`.
- After these two runs, one more assertion went into the lock test, so a missing lock fails with a clear message. After
  that, `TakeoverTest` ran without PySide6 (16 tests, no failure), and the lock test alone ran with PySide6 (`OK`).
- Three broken copies of the guard, without PySide6, each failed exactly one test:
  - no `flock`: `test_a_second_guarded_launch_does_not_touch_the_running_core`, because `take_over` was called;
  - `checkPeerFingerprints` written to `[core]`: `test_takeover_protects_the_settings_of_the_new_core`;
  - the saved Mac not copied: the same test, `None != 'v2:sha256:efef…'`.

## Hosted runs (watched by the lead)

- `46974680590` on `55781bad`, before the fix round: success. `Ran 3205 tests in 2254.304s`, `OK (skipped=57)`. All 15
  takeover tests ran. The thread test ran too, so this runner's kernel answers ENOENT.
- `46976512915` on `8d615a0d`, the reviewed code: success. `Ran 3205 tests in 2221.792s`, `OK (skipped=56)`. All 16 takeover
  tests ran, and the 10 pairing tests were skipped for the missing PySide6.

After `8d615a0d` only files in `reviews/` changed.
