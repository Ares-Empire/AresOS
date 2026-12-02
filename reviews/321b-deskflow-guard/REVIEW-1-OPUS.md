# 321b review 1, Claude finder (Opus 5.5, high) on `4f8f0afa`

I reviewed head `4f8f0afa9e252d82c070bbb09ea9d1d5f5d95c4a` against `origin/main`. I read the brief, `REPORT.md`, the
diff, `os/input-portal/src/release.rs` (`stop_guarded_deskflow`, `deskflow_process`) and `KNOWN-LIMITS.md`.

## Runs

All runs used real processes, and every scratch file stayed under `.work/review-opus/`.

- **The two test modules, with fixes:**
  - `test_aresos_deskflow.py`: `Ran 20 tests`, `OK`.
  - `test_deskflow_vm.py`: `Ran 29 tests`, `OK`.
  - Environment note: with `TMPDIR=$PWD/.work/review-opus`, 12 guard tests fail with `OSError: AF_UNIX path too
    long`. The stand-in core's socket path goes over 108 bytes. This comes from the test fixture, not the change.
    The tests pass with a shorter path that points to the same folder (`TMPDIR=/proc/self/cwd/.work/review-opus`).
    In the image the path is short (`/run/user/UID/aresos-deskflow-XXXXXXXX/deskflow-core`).
- **Test 1 against the merged guard:** I checked that `git diff 6dfdb91a 8bab18a3 --
  os/config/usr/libexec/aresos-deskflow` is empty. Then I put the merged guard next to the new test module in
  scratch and ran it. `test_dead_guard_core_ends_before_next_core_starts` fails with `True is not false : the
  second core started while the first ran`. The other new takeover tests also fail there: live-core refusal, all 7
  malformed-record subtests, profile cleanup and replacement record. They pass on the new guard, so test 1 proves
  what it claims.
- **T686, PySide6 hidden:** `python3 -S` runs the three `LoginTest` tests (`ok`) and skips every Qt test with
  "Deskflow tests need PySide6".
  - A fake `PySide6/__init__.py` that raises `ImportError` makes the module fail with `errors=1`.
  - A fake `PySide6.QtCore` that imports a missing non-PySide module (`ModuleNotFoundError`, name not
    `PySide6*`) also fails with `errors=1`.
- **PID reused as a thread:** I called `stop_recorded_core(TID, start)` for a live non-leader thread ID. It raised
  `FileNotFoundError [Errno 2]`, because `os.pidfd_open(tid)` returns ENOENT on this kernel (7.2). The code at
  line 316 catches only `ProcessLookupError` (finding 1).
- `kernel.pid_max` is `4194304` on this laptop.

## Question 1: can the takeover signal a process that is not the dead launch's core?

**No.** Evidence, in `os/config/usr/libexec/aresos-deskflow`:

- **Order of checks (lines 314–336).** The pidfd is opened first (316). Then the guard reads the start time from
  `/proc/PID/stat` and the euid from `/proc/PID` (323). Then `exited.poll(0)` confirms the pinned process is still
  alive (329). A pidfd that has not turned readable means the process has not exited, so its PID cannot have been
  reused. The `/proc` reads were therefore of the pinned process. A zombie makes the pidfd readable, and the code
  returns without signalling.
- **PID reuse.** The same PID with the same start tick means the same process, because the PID would have to wrap
  within one tick, which is impossible with a 4M `pid_max`. A different start time or user means the recorded core
  is gone, and nothing is signalled. Test 2 shows a live process with a reused PID is left untouched and
  `pidfd_send_signal` is never called.
- **How signals are sent.** Only through the pidfd (333), so the PID is never used to signal.
- **The user check.** The `/proc/PID` directory's owner is the euid even for non-dumpable processes (the kernel's
  `task_dump_owner` makes an exception for the 0555 directory). A same-start-time process cannot appear as another
  user. This matches `release.rs:113–114`.
- **Line 1 (the guard).** It is never signalled (353–354). Test 2's first record has a live line 1 and shows this.
- **The shell wrapper before its exec.** The recorded PID is the `sh` that later execs the core, with the same PID
  and start time. If the guard died before writing `start`, the gate pipe's write end is closed and `read -r ready`
  fails, so `sh` exits without exec. If the guard died after, the takeover SIGTERMs the `sh`. Either way it is the
  recorded process. No program check is made, as the brief allows, and the tests use the same code path as the
  image.
- **Records from an older or newer launch.** The format is unchanged. Under the lock no other guarded launch can
  write. A record from a guard of another version is the same format.
- **Races with `--release`.** Both sides pin by pidfd and check identity, so the worst case is that both signal the
  same verified core.
- **Races with a second launch.** The second launch hits the `flock` and exits 0 (or refuses with `--enroll`). The
  lock fd is `O_CLOEXEC`, and `Popen` closes fds, so a core never holds the lock.

## Question 2: does every case the guard cannot prove fail closed?

**Yes, with one over-closed case (finding 1).**

- **A record that fails the checks.** These all raise before `publish()`, so no core starts and the record is
  untouched:
  - symlink: `ELOOP` from `O_NOFOLLOW`
  - FIFO: `O_NONBLOCK`, then `S_ISREG`
  - directory, wrong owner or group/other bits, over 128 bytes
  - empty, more than two lines, non-numeric, PID 0 or ≥ 2³¹, start ≥ 2⁶⁴
- **`/proc` unreadable while the process is alive (323–327).** It raises, so the launch refuses.
- **A short `stat` line.** `ValueError`, so the launch refuses.
- **A core that survives SIGTERM and SIGKILL (338).** `OSError` with the brief's wording. Test 4 checks this.
- **`rmtree` failing (359).** `OSError`, so no core starts.
- **`write_private` failing.** It is atomic, so the old record stays.
- **A publish failure inside `core_start`.** The gate closes without `start`, so `sh` exits.
- **Every refusal** reaches the `__main__` handler, which shows the kdialog and exits 1.
- **Removing its own record (408–415)** happens only on an exact byte match with the last record this launch
  published. Errors leave the record in place.
- **The core is always reaped before the record goes:** `Popen.__exit__` waits even after `stop_core`'s `kill()`.

## Findings, by harm

### 1. Should-fix: a PID reused as a thread ID refuses Deskflow until logout

- **Where:** `os/config/usr/libexec/aresos-deskflow:315–318`.
- **Scenario:**
  1. A guard dies without its `finally` (SIGKILL or OOM) and leaves a two-line record.
  2. Its core ends too, for example from SIGPIPE on its next stdout write.
  3. Later the core's PID is reused as the thread ID of a non-leader thread of any process.
  4. `os.pidfd_open(pid)` raises `FileNotFoundError` (ENOENT on kernel 7.2, verified above; older kernels give
     EINVAL). Only `ProcessLookupError` is caught.
  5. Every launch then refuses with "Could not start Deskflow. [Errno 2] No such file or directory". This lasts
     until logout or until that thread ends.
- **Harm and likelihood:** this is the brief's "locked out short of logging out" category, and the message gives no
  way out. It is rare, because it needs a PID wrap through 4,194,304 between the crash and the next launch.
- **Why the fix is safe:** the recorded PID was a thread-group leader. Without `PIDFD_THREAD`, ENOENT or EINVAL
  means the PID is no longer a thread-group leader, so the recorded process is gone.
- **Fix:** treat `FileNotFoundError` from `pidfd_open` as "nothing to stop", the way `ProcessLookupError` is
  treated, and keep raising for anything else. If you want to cover older kernels, also accept `errno.EINVAL`. Add
  a real-process test that records a live thread's ID as line 2 and checks the launch goes ahead with nothing
  signalled.

### 2. Should-fix: the VM's "core outlived its guard" reading cannot tell whether the takeover ran

- **Where:** `os/ci/deskflow/actions.py:884–897`, `os/ci/deskflow/daily_vm.py:357–365`.
- **What happens:** `outlived` is read with a zero timeout right after the guard is gone. A core that dies of
  SIGPIPE does so on its next stdout write, not when its guard dies. The next step, `peer('stop')`, makes the core
  log a disconnect, so it can die after `outlived=True` was recorded and before the hub launch.
- **Why it matters:** if that happens, the step still passes (one new core, a different PID, recorded with its
  guard). The evidence would say the core outlived its guard while the takeover never ran in the image. That is
  exactly what the report's open question and the brief ("don't loosen the step to hide it") need answered.
- **Fix:**
  - Keep the old core's pidfd in `daily_state` from `kill-guard`.
  - Just before `self.server('hub')`, record `old_core_alive_before_hub` (pidfd still not readable).
  - In `recorded-pair`, assert the old pidfd is now readable.
  - Report both values in the check.
  - The pass condition need not change. The evidence just has to show which path ran.

### 3. Nit: some refusal messages give no way forward

- **Where:** lines 286, 302, 304, 308.
- **What happens:** "not private", "too large" and "Could not read the Deskflow process start time." reach the
  dialog without the "Log out and in again, then open Deskflow." advice. Raw `OSError`s (errno text) do the same.
  The brief wants plain wording.
- **Fix:** add the same advice to these messages, or wrap `take_over` failures in one plain message that keeps the
  cause.

### 4. Nit: the overlap entry in the known limits should say the late core is recorded and reachable

- **Where:** `reviews/321-deskflow-image/KNOWN-LIMITS.md:222`.
- **Fix:** add that the late core is the recorded one, so the next release reaches it, and that it can capture
  again only when the owner moves the pointer across the edge (see the ruling below).

### 5. Known limit, agreed: a same-user program that deletes the lock file or rewrites the record

With the lock gone, a live guard's core could be taken over, or a forged record could point the takeover at another
of the owner's own processes. This is outside the trust model (316's limits), as the brief says.

### 6. Known limit: an SSH or second session keeps the runtime directory

"Log out and in again" clears `$XDG_RUNTIME_DIR` only when no other session of the user is open (no linger is
configured in the image). This is low harm and only matters together with a refusal.

### 7. Nit, test coverage

No test records the `deskflow-start` shell before its exec as line 2. The code path is the same as for the core,
and this is low value; optional.

## Ruling on the PLAN-GAP (release reads one snapshot of the record)

**It is a known limit, and I agree with it.** I traced every interleaving through `release.rs:119–163, 220–229`:

- **Window before the backend kill.** `stop_guarded_deskflow` kills the recorded core, waits at most 200 ms for the
  guard, and the backend is killed right after. A new guard can only take the lock once the old guard has exited,
  so it has to land in that short window.
- **Guard-only record.** If release reads a record naming only the new guard (G2), it SIGKILLs G2:
  - If G2 had not written `start`, its `sh` cannot exec.
  - If it had, the new core (C2) runs orphaned, but the record still names G2 and C2.
- **Record read before G2 publishes.** C2 starts against the frozen backend, its call hangs until the backend is
  killed, then it reconnects to a fresh backend.
- **In every case the leftover core is the recorded one.** The next release reaches it through its ForceRelease
  call, or the record kill if the fresh backend freezes too. This package's takeover also stops it at the next
  launch.
- **No capture is left without a way out.** A Deskflow server core can only capture when the owner's pointer crosses
  the edge. Both release chords keep working, and Off blocks arming.

Trigger and harm for the record: a hub click or login-hook launch lands within about 200 ms of an emergency release
on a frozen backend. A reachable, recorded core is then armed again while sharing is On, the same as if the owner
had reopened Deskflow a moment later. No change to `release.rs` is needed in this package.

## Other checks, no finding

- **Profile cleanup (355–359):** only entries named `aresos-deskflow-*` that are real directories
  (`is_dir(follow_symlinks=False)`) owned by this user are removed. `rmtree` does not follow symlinks inside them,
  and test 6 covers both. No other `aresos-deskflow-*` name exists in the runtime directory (only
  `aresos-deskflow.pid` and `.lock`, which don't match). `write_private`'s leftover temp files start with `.` and
  are left alone.
- **Takeover order:** it runs under the lock, before this launch's own `TemporaryDirectory` or record exists.
- **VM `guarded_processes`:** it now also checks start times, user and that the core's parent is the guard. This is
  stricter for `freeze`, which is allowed. `stop_probe` is skipped for the server probe that already exited, so the
  orphan core is not killed by the process-group kill.
- **T686:** the skip is exactly as the brief asks. `LoginTest` needs no Qt and now runs in the hosted `os/tests`
  discovery.
- **Not verified by me:** the hosted runs 46594473898 and 46594508118, and the VM step itself (it cannot run here).

CHANGES-NEEDED (two small should-fixes, 1 and 2; nothing blocking, and the takeover's identity proof and fail-closed
paths hold)
