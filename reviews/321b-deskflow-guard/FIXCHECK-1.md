# 321b fix check 1 (Claude Opus 5.5, high, fresh agent) on `1f2228bf`

Codex wrote both the package and fix round 1, so this check comes from the other family. It covers
`f01656db..1f2228bf`. Between `4f8f0afa` and `f01656db` only review documents changed, so that range is the whole
code change.

**Verdict:** All seven fixes are done correctly and completely, and nothing they touch has broken. I accept all
six known-limit entries as written, and found nothing new that blocks.

## Runs

Each module was run on its own, with TMPDIR set to `/proc/self/cwd/.work/fixcheck-1` and Qt offscreen.

- `test_aresos_deskflow.py`: `Ran 22 tests in 32.388s`, `OK`. Nothing was skipped, because PySide6 is installed
  here.
- `test_deskflow_vm.py`: `Ran 30 tests in 0.027s`, `OK`.
- For the "before the fix" runs, `.work/fixcheck-1/run_against.py` loads the real test classes but points
  `LAUNCHER` at a scratch copy of the guard. No processes were left running, and the repo is clean apart from
  `.work/fixcheck-1/`.

## Fixes

**Fix 1 (a reused PID that now names a thread): done.**

- `aresos-deskflow:318` now catches `(ProcessLookupError, FileNotFoundError)`, and only around `os.pidfd_open`.
  Every other error still propagates and refuses the launch (EMFILE, ENOMEM and so on). The `/proc` reads, the
  liveness check and the signals that follow are unchanged.
- **The new test uses a real thread.** `test_pid_reused_as_thread_allows_launch_without_signalling` starts a real
  non-leader thread. It reports the thread's ID from `get_native_id()`, and the test asserts `tid != other.pid`.
  The thread's own start time goes in as line 2. The test then checks four things: nothing was signalled, the core
  started, the thread's process still runs, and the thread's identity is unchanged.
- **The test fails before the fix.** Against `git show f01656db:os/config/usr/libexec/aresos-deskflow` it failed
  with `FileNotFoundError: [Errno 2] No such file or directory` at `os.pidfd_open(pid)`, `FAILED (errors=1)`. A copy
  of the head guard with only the ENOENT catch removed also fails.
- **ENOENT means "not a group leader", nothing more.** I ran a process whose main thread had exited while another
  thread still lived (a zombie leader, state `Z`). `pidfd_open` on it succeeded (`.work/fixcheck-1/zleader.py`). So
  a core whose process is still alive is never taken for gone.

**Fix 2 (the ordering test): done.**

- **What the test now checks:** when the replacement guard writes its two-line record (`check_publication`, patched
  into the guard's globals), the old core's pidfd must already be readable. That means the old core has exited.
- **How it catches a guard that doesn't wait:** the SIGKILL is held back until the guard calls `poll` with a
  positive timeout. A guard that never waits never gets the kill delivered.
- **Two broken versions fail it.** I tried a scratch copy of the head guard that signals and then starts at once,
  and one that only calls `poll(0)`. Both failed with `AssertionError: [] is not true : the replacement published
  its core before the old core exited`, `FAILED (failures=1)`. The real head guard passes the same test (2.6 s).

**Fix 3 (what the VM step shows): done, and no existing check was loosened.**

- **`kill-guard`** keeps the old core's pidfd (`actions.py:893-904`).
- **`hub`** samples `old_core_alive_before_hub` from that pidfd before `start_probe` (`actions.py:844-848`). The
  unit test enforces the order with `poll.call_count == 2` at `start_probe`.
- **`recorded-pair`** asserts "the old core survived the hub relaunch", then still runs `guarded_processes()`
  (`actions.py:905-912`).
- **`daily_vm.py:360-367`** keeps both checks on the replacement and reports `core_outlived_guard` and
  `old_core_alive_before_hub`. The single-core check in `armed` is untouched.
- **The new VM unit test** covers three cases: the old core still alive and then exited, gone before the hub
  launch, and surviving the relaunch. In every case it asserts the pidfd is closed once and the state key is
  removed.

**Fix 4 (the runtime directory): done, and it matches `release.rs`.**

- **The check:** `private_runtime_dir()` (`aresos-deskflow:363-374`) requires an absolute path, checked with
  `lstat`, that is a real directory owned by this user with `mode & 0o077 == 0`. That is the same as
  `release.rs:126-127`.
- **When it runs:** at line 396 of `main`, before the lock is opened and before `sharing_on` is loaded.
- **The test** covers seven cases: unset, relative, a symlink, mode 0755, a regular file, missing, and the wrong
  owner. It asserts that `flock` is never called and no lock file is created.
- **One difference from release:** release returns Ok when the variable is unset, but the guard refuses with a
  dialog. That is stricter than release, and better than the old `KeyError` traceback.
- **It won't break the real session or the VM.** Release's identical check already passes in the VM:
  `frozen-exited` needs release to get past it to read the record. So the guard's check passes on the same
  `/run/user/<uid>`.

**Fix 5 (refusal messages): done.**

- Every refusal from `take_over` is re-raised at `main:409-412` as `type(error)(f'{error} {REOPEN_ADVICE}') from
  error`, so the original cause is kept.
- The old advice inside both inner messages was removed, so it is never printed twice.
- Only `OSError` and `ValueError`, both with ordinary constructors, can come out of `take_over`. A
  `UnicodeDecodeError` can't, because everything stays bytes.
- The tests assert that the message ends with `Log out and in again, then open Deskflow.` and that `__cause__` is
  set.

**Fix 6 (known limits): done.** Each entry is checked under "Known limits" below.

**Fix 7 (the report): done.** The "Fix round 1" section lists what changed, what was run and what it printed, and
that the thread test failed before the fix. My runs above reproduce its claims.

## What the fixes touch

- **A normal launch and exit:** the whole guard module passes (`TakeoverTest`, `PairingTest`).
- **A second launch while the lock is held, and a refused `--enroll` (lines 293-297):** both pass. The only new
  step before the lock is the directory check.
- **The login hook:** its file is unchanged, and its three `LoginTest` cases pass.
- **The takeover's identity proof:** the order is still pidfd first, then the `/proc` start time and owner, then the
  liveness poll. Only the ENOENT branch is new.
- **The VM gate's other steps:**
  - `hook`, `stop` and the other operations still return `{'returncode': 0}`.
  - Before the sample, `hub` calls `stop_probe('server')`. The `runuser` probe has already been reaped in
    `kill-guard`, so `stop_probe` sends no `killpg` that could hit the orphan core.
  - If `kill-guard` fails, its cleanup still closes the pidfd.

## Known limits (`reviews/321-deskflow-image/KNOWN-LIMITS.md`)

- **Closed in 321b (the former entry 4, T679):** accepted. It describes the code accurately.
- **A launch can overlap the frozen-backend release:** accepted as written.
  - It names all four paths with VERIFY-1's measured windows: about 200 ms, 9-16 ms, 0.19-0.25 ms, and the backend
    exiting during the 2 s wait.
  - It gives VERIFY-1's trigger, including the slow-takeover coincidence.
  - It states the harm: a capture can be armed again while sharing is On, and the cursor stays on the barrier strip.
  - It says the core is always recorded and reachable. It also has the right qualifier: the next launch's takeover
    reaches it "if its guard has exited".
  - It says the chords, the recovery terminal and Off still work, and that keys and clipboard stay with the
    verified peer. This matches VERIFY-1's claim A.
- **Same-user changes to the lock or the record:** accepted. It gives the trigger and harm, and says this is outside
  the trust model.
- **A second session (SSH) keeps a failed takeover's record:** accepted. The image enables no lingering, so the last
  logout clears `/run/user`.
- **The `aresos-deskflow-*` names are reserved:** accepted, and accurate: the cleanup runs only after a valid record
  and a completed stop.
- **Identity by PID, start time and user:** accepted. It matches VERIFY-1's claim C (cyclic PID allocation,
  `pid_max` 4194304, a 10 ms tick).

## New findings

None that block. Two notes for information:

1. **Fix 1 depends on the kernel's error code.** On kernel 7.2.9, `pidfd_open` returns ENOENT for a thread that
   isn't a group leader; I saw it here. As I recall, kernels before about 6.15 return EINVAL instead. On such a
   kernel the lockout would come back: a reused PID would have to land on a thread, and logging out would still be
   the way back. The image ships a 7.x kernel, so nothing needs doing now. A one-line known limit or a code comment
   is optional.
2. **Hosted CI doesn't run the takeover tests.** `TakeoverTest` (the thread, ordering and runtime-directory tests)
   is skipped where PySide6 is missing, and the hosted regression job installs only `python3-pil` and
   `python3-yaml`. So these tests run only on the laptop. That was already true at `4f8f0afa`. A later package could
   move them out of the Qt-gated class.

SAFE for commit 1f2228bf.
