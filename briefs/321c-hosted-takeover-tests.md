# 321c: the hosted checks run Deskflow's takeover tests

**Goal:** the hosted regression job runs the tests that prove a new Deskflow guard stops the old core safely. Today it
skips all of them, so a change that breaks the takeover stays green until someone runs the module on the laptop.

**Source:** `reviews/321b-deskflow-guard/FIXCHECK-1.md`, "New findings", note 2 (board T693).

## What is true today

- `os/tests/test_aresos_deskflow.py` skips `PairingTest` and `TakeoverTest` when PySide6 is missing. The hosted job
  (`.github/workflows/os-image.yml`, "Run regression and syntax checks") installs only `python3-pil` and
  `python3-yaml`.
- The guard (`os/config/usr/libexec/aresos-deskflow`) imports `QSettings, Qt, QTimer` and `QApplication, QMessageBox`
  at the top. A takeover launch shows no dialog, but it does read and write the profile through `QSettings`
  (`prepare_profile`). So moving the tests out of the gated class isn't enough: the import and `QSettings` need a
  stand-in.

## What to build

1. `TakeoverTest` runs without PySide6. Where PySide6 is missing, the test module supplies a small stand-in for exactly
   what the guard uses on this path. It is an ini-backed `QSettings` that really reads and writes the file. Anything a
   takeover launch must never reach (a message box, an application) fails loudly if it is used.
2. Where PySide6 is installed, `TakeoverTest` keeps using the real one, as today.
3. The stand-in is put in place only while the guard is loaded and is removed afterwards, so no other test module sees
   a fake `PySide6` in `sys.modules`.
4. `PairingTest` stays gated. It tests real dialogs.
5. **The kernel.** `test_pid_reused_as_thread_allows_launch_without_signalling` needs `pidfd_open` to answer ENOENT for
   a thread that isn't a group leader. `FIXCHECK-1.md` note 1 says older kernels answer EINVAL, and the hosted runner's
   kernel may be one of them. If so, skip that one test there. Decide it by probing the kernel's real answer in the
   test, not by a version number, and name the reason in the skip message. Any answer other than ENOENT or EINVAL fails
   the test.

## Out of scope

- The guard and every other shipped file stay byte for byte as they are. If a test can only pass with a change to the
  guard, stop and report it as a PLAN-GAP.
- No PySide6, pip package or other new dependency on the runner, and no change to the workflow.
- No test is loosened, and no timeout is raised without a failing run that shows why.

## Acceptance

- On the laptop, the module passes with PySide6 and nothing is skipped.
- On the laptop, the module also passes with PySide6 blocked from import. Every `TakeoverTest` test runs, and only
  `PairingTest` is skipped.
- The tests still catch a broken guard without Qt. Run them with PySide6 blocked against scratch copies of the guard
  (never committed). One copy starts the new core without waiting for the old one. One skips the runtime directory
  check. Each must fail a test, and the report quotes the failure.
- The hosted `checks_only` run on the final head is green, and its log shows the `TakeoverTest` tests as `ok`, or
  skipped only for the kernel reason above. The lead watches the run and records it.
- If a changed file is in the active binding table, run
  `python3 reviews/27-first-update-release/rebind.py pending '<note>'` after the last edit, then the modules that read
  the bound files.
- The report follows `AGENTS.md`. A Claude builder leaves its text in
  `reviews/321c-hosted-takeover-tests/PROGRESS.md`, and the lead commits it as `REPORT.md`.

## If unsure

Keep a test strict and report the problem. A skipped test needs a reason a reader can check.

**Review:** one fresh Codex reviewer. The change is test-only, but a stand-in that hides a broken takeover would stay
green.

**Model:** one fresh Claude agent on Opus 5.5 (tonight's builds go to the Claude week, which ends at midnight).
