# 321b: one guarded Deskflow core at a time, even after its guard dies

**Goal:** the release chords always stop every guarded Deskflow core. Today, a guard that dies while its core keeps
running (a crash, the OOM killer, a `kill`) leaves that core behind. If the owner then opens Deskflow again, the new
launch overwrites the process record, and the first core is no longer in it. When the backend hangs, emergency
release stops only the core the record names. While sharing is On, the other core can reconnect to a fresh backend
and capture again. After this package a launch first stops a dead launch's core, so at most one guarded core runs,
and it is always the one the record names.

This is B321's known limit 4 (`reviews/321-deskflow-image/KNOWN-LIMITS.md`, "Upstream: Deskflow's two-session
start", entry 4; found in `RECURRENCE-1.md`, finding 2, the "Off/On and duplicate launch" bullet). It must be fixed
before R30 is cut (board T679). It also carries B321's last review's should-fix (`REVIEW-6-FINAL.md`, SHOULD-FIX 1
and NIT 1, board T686), because that changes the same test module.

## How it works today

- `os/config/usr/libexec/aresos-deskflow` (the guard) takes `flock` on `$XDG_RUNTIME_DIR/aresos-deskflow.lock`. A
  second launch while the lock is held exits 0 (hub, login hook) or refuses (`--enroll`).
- Under the lock it writes `$XDG_RUNTIME_DIR/aresos-deskflow.pid`: line 1 is the guard (`PID STARTTIME`), line 2,
  added in `core_start` before the core may exec, is the core. On a normal exit the core is reaped first, then
  `main`'s `finally` removes the record.
- A guard killed with SIGKILL runs no `finally`. Its lock goes with it, the record stays, and the core keeps running.
- `aresos-input-portal --release` (`os/input-portal/src/release.rs`, `stop_guarded_deskflow`): when the backend
  gives no confirmed release within 2 s, it reads the record, kills the recorded core through a pidfd (after
  checking the PID, the start time, the user and `/usr/bin/deskflow-core`), stops the guard, then kills the backend.
  It reaches only what the record names.

## In scope

1. **Takeover at launch** (the guard, `main`). Under the lock, before the guard writes its own record:
   - **Read the old record.** If there is none, go on as today. Otherwise open it with `O_NOFOLLOW` and require
     the same things `--release` requires: a regular file owned by this user with no group or other permission
     bits, at most 128 bytes, and one or two lines, each `PID STARTTIME` in decimal. Anything else refuses the
     launch (below). Since the runtime directory is the user's own and private, only a program of the same user
     can make such a record.
   - **Stop a live recorded core.** For line 2, if there is one: open a pidfd for its PID (`os.pidfd_open`). If
     the process is gone, there is nothing to stop. Then read `/proc/PID/stat` and the owner of `/proc/PID`. The
     start time and the user must match the record, or the PID now belongs to another process and nothing is
     signalled. Then check through the pidfd that it is still alive (the reads are only its own while it lives),
     the way `deskflow_process` in `release.rs` does. If it is the recorded core and alive, send SIGTERM through the
     pidfd (`signal.pidfd_send_signal`), wait up to 2 s for the pidfd to turn readable, then SIGKILL and wait up to
     2 s more. Signal by pidfd only, never by PID.
   - **Never signal line 1.** The lock was free, so that guard is gone (or a same-user program removed the lock
     file; see "Out of scope").
   - **Remove a dead launch's leftover private profile.** After the old core is gone, remove each
     `aresos-deskflow-*` entry in the runtime directory that is a real directory (not a symlink) owned by this
     user. These are `TemporaryDirectory` folders whose guard died before cleaning up. They hold a copy of the
     TLS key and the trust list. Don't follow symlinks, and don't touch any other name.
   - **Refuse when it can't be sure.** A record that fails the checks, or a recorded core still alive after the
     SIGKILL wait: start no core, leave the record as it is, and raise `OSError` or `ValueError`, so the existing
     `__main__` handler shows the error dialog and exits 1. Plain wording, for example: "An earlier Deskflow server
     is still running and could not be stopped. Log out and in again, then open Deskflow." Logging out clears the
     runtime directory.
2. **Remove only its own record.** At exit the guard removes the record only while it still holds exactly what this
   launch wrote last (its own guard and core lines). A record another launch has written since stays.
3. **T686 (REVIEW-6 should-fix 1 and nit 1).** In `os/tests/test_aresos_deskflow.py`, a missing PySide6 skips only
   the tests that need Qt (`PairingTest`, `@unittest.skipUnless`). `LoginTest`, which needs no Qt, then runs in
   the hosted `checks_only` job. Only a `ModuleNotFoundError` whose `name` is `PySide6` or starts with `PySide6.`
   counts as missing, and any other import error fails the module. The new takeover tests need the guard, which
   imports PySide6, so they sit with `PairingTest`, or in their own class with the same skip.
4. **Known limits.** Move entry 4 of "Upstream: Deskflow's two-session start" in
   `reviews/321-deskflow-image/KNOWN-LIMITS.md` to a new section "Closed in 321b", saying how it is closed and
   pointing to this package's report. Add any new limit you find, with its trigger and harm.

## Out of scope

- `release.rs` and the record's format. With the takeover there is only ever one guarded core and it is the
  recorded one, so `--release` stays as it is. If you find that the guarantee needs a change there, stop and
  record it as a PLAN-GAP instead of changing it.
- `PR_SET_PDEATHSIG` (the core dying with its guard). The record already lets `--release` reach a dead guard's
  core, and the takeover closes the relaunch. Changing the core's lifetime is a separate decision. Mention it in the
  report only if you find a case that the takeover doesn't cover.
- Limits 1 to 3 of the same section (upstream Deskflow's two-session start, clipboard races, restarts).
- A same-user program that deletes the lock file or writes the record. Programs of the same user are outside the
  trust model (316's limits). Point 2 is cheap hardening, not a defence against them.
- The hub, the login hook, the sharing switch and the backend.

## Already decided

- **Takeover instead of a list of every core.** A record that lists every core would need `--release` to stop many
  and the record to grow. Refusing a launch while an unrecorded core lives would leave the owner stuck until he
  logs out. Stopping a dead launch's core keeps one core, one record and `--release` unchanged. The owner's next
  click on Deskflow just works.
- **Identity.** PID, start time and user, through a pidfd opened before the checks and confirmed alive after them.
  A program check (`/usr/bin/deskflow-core`) is optional: the recorded process may still be the `deskflow-start`
  shell before its exec, and the tests' stand-in core is a Python script. If you add one, it must accept both,
  and the tests must exercise the same code path the image uses. Say in the report which you chose.
- **Fail closed.** When the guard can't prove that no other guarded core is running, it refuses to start one.
- Keep the guard's style: small functions, comments that say why, no new dependencies (stdlib `os`, `signal` and
  `select` are enough).

## Acceptance

- **Unit tests** in `os/tests/test_aresos_deskflow.py`, using real processes and the existing stand-in core:
  1. A guard killed with SIGKILL while its core runs, then a second launch: the first core is stopped (it has
     ended before the second core starts), and the record names only the second launch and its core. Show in the
     report that this test fails on the merged guard (`6dfdb91a`) and passes after the change.
  2. A record whose core has ended, or whose PID now belongs to another live process with a different start time:
     nothing is signalled, the other process keeps running, and the launch goes ahead.
  3. A record that isn't private or doesn't parse (a symlink, mode 0644, over 128 bytes, three lines, not
     numbers): the launch refuses, starts no core, and leaves the record unchanged.
  4. A recorded core that is still alive after the SIGKILL wait (inject the wait or the signal so that it reports
     no exit): the launch refuses and starts no core.
  5. A launch that exits after another launch replaced the record leaves that record in place.
  6. Leftover `aresos-deskflow-*` directories are removed on takeover, and a symlink with that name is neither
     followed nor its target removed.
  7. T686: run the module once with PySide6 hidden (for example `python3 -S -m unittest ...`, or a `sys.modules`
     block in a small driver) and show that the three `LoginTest` tests run while the Qt tests skip. Show that a
     broken PySide6 (an `ImportError` from inside it) fails instead of skipping.
- **Local runs:** `python3 -m unittest discover -s os/tests -p 'test_aresos_deskflow.py'`, and the same for every
  other module you change. Follow `AGENTS.md` for `os/tests` on the laptop: named modules only, one at a time.
- **VM gate:** add one step to the daily Deskflow gate (`os/ci/deskflow/daily_vm.py` and `actions.py`), before the
  existing `freeze` step in `idle_and_restart`:
  1. With a core armed, kill its guard with SIGKILL.
  2. Record whether the core outlived its guard.
  3. Launch from the hub. Exactly one core then runs, it is not the first, and the record names it and its guard.
  The existing `freeze` and `frozen-exited` checks then show that the release chord leaves no core. Keep every
  existing check as strict as it is. If the first core turns out to die with its guard in the VM (the stand-in
  tests then carry the takeover), say so in the report. Don't loosen the step to hide it.
- **Hosted runs:** push, then dispatch `gh workflow run "OS image" --ref pkg/321b-deskflow-guard -f checks_only=true`
  and `gh workflow run "OS image" --ref pkg/321b-deskflow-guard -f check_build=deskflow` on the final head. Note both
  run ids and the head SHA in the report, then stop. The lead watches the runs (don't `gh run watch` inside your
  turn).
- **Report:** `reviews/321b-deskflow-guard/REPORT.md` in the `AGENTS.md` format, including which identity check
  you chose and what the VM step will show.

## If unsure

Refuse the launch rather than start a core that `--release` can't reach. Never signal a process whose identity
isn't proven. Ask through PLAN-GAP rather than widen the scope.

## Review

Full review (`~/aresync/global-CLAUDE.md`, "Reviews"). This is the escape route, a miss would stay hidden until
the moment the owner needs it, and it ships in R30. Finders come from both families: a fresh Claude agent on Opus
and a fresh Codex context. Each blocking or material finding is checked by a fresh agent of the other family than
its finder. The bar is B321's: fix real harm (a capture with no way out, keys or clipboard reaching a program that
shouldn't get them), and list low-harm edge cases as known limits.

**Model:** Codex `gpt-6.2-sol`, `xhigh`. The change is small and tightly specified, and Sol is the workhorse.
Codex is at 82% of its week, and builds stop at 85%. Astra would use the allowance about three times faster.
