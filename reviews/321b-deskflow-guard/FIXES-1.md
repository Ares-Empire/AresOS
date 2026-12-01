# 321b fix round 1

This follows the full review of `4f8f0afa`: `REVIEW-1-CODEX.md`, `REVIEW-1-OPUS.md`, and `VERIFY-1.md` (the
verification of the Codex finder's unfixed claims). Fix what is listed here, on this branch. The brief
(`briefs/321b-deskflow-guard-takeover.md`) still holds. In particular, `release.rs` stays out of scope.

## Fix

1. **A PID reused as a thread ID locks Deskflow out until logout** (both finders; reproduced on kernel 7.2).
   - **The bug:** `stop_recorded_core` catches only `ProcessLookupError` from `os.pidfd_open`. When the recorded
     PID now names a non-leader thread, the kernel returns ENOENT, and every launch refuses.
   - **The fix:** treat `FileNotFoundError` (ENOENT) from `pidfd_open` as "the recorded process is gone, nothing to
     stop". The recorded core was a thread-group leader, so ENOENT means it is gone. Any other error still refuses.
   - **Test:** add a real-process test. Record a live non-leader thread's ID, with its own start time, as line 2. The
     launch goes ahead, nothing is signalled, and the thread's process keeps running.
2. **Test 1's ordering proof** (Codex finding 5). Today the test checks only after the replacement core has execed.
   Make it check at the replacement's own start instead: when the new launch publishes its core line (or opens its
   start gate), the old core must already have exited (its pidfd readable). An implementation that signals and then
   starts without waiting must fail the test.
3. **What the VM step shows** (Opus finding 2, Codex finding 5).
   - **The gap:** the "core outlived its guard" sample is taken right after the guard dies. The core can still die
     later, for example from SIGPIPE when `peer('stop')` makes it log, so the sample doesn't show whether the
     takeover ran in the image.
   - **The fix:** keep the old core's identity (its pidfd, or PID and start time) from `kill-guard`. Right before
     the hub launch, sample it again and record `old_core_alive_before_hub`. After the relaunch, assert that it is
     gone. Report both samples in the check.
   - **The pass condition stays as it is.** The evidence just has to show which path ran.
4. **Runtime directory** (Codex finding 6). Before it takes the lock, the guard checks `XDG_RUNTIME_DIR` the way
   `release.rs` does: absolute, a real directory (`lstat`, not a symlink), owned by this user, and no group or other
   permission bits. Otherwise it refuses with a plain message. Add a test.
5. **Refusal messages** (Opus nit 3). Every refusal from the takeover tells the owner the way forward ("Log out and
   in again, then open Deskflow."), including the record checks and raw `OSError`s, while keeping the cause.
6. **Known limits** (`reviews/321-deskflow-image/KNOWN-LIMITS.md`, the entries this package added):
   - **The overlap entry:** name all four interleavings from `VERIFY-1.md`, claim A:
     - (a) the old snapshot, then a takeover;
     - (b) the guard-only snapshot;
     - (c) the core line that is still the `deskflow-start` shell, which fails release's program check;
     - (d) Deskflow cleanup skipped when the backend exits by itself during the 2 s wait.

     Also give the cursor left on the barrier strip after an emergency kill, and the trigger and harm as the
     verifier states them. Say that the leftover core is always recorded, so the next release and the next launch's
     takeover both reach it.
   - **Add these limits, each with its trigger and harm:**
     - a same-user program that deletes the lock file or writes the record (outside the trust model);
     - a second session (SSH) that keeps the runtime directory, so "log out and in again" helps only once the last
       session ends;
     - the `aresos-deskflow-*` names in the runtime directory are reserved;
     - identity by PID, start time and user (the same PID can't return within one 10 ms tick, given cyclic
       allocation and `pid_max` 4194304; a pidfs inode would be later hardening).
7. **Report:** add a "Fix round 1" section to `reviews/321b-deskflow-guard/REPORT.md`. Give what changed, what you
   ran and what it printed, and confirm that the new thread test fails before fix 1.

## Not fixed (decided)

- **Codex claim B** (a confirmed release leaves the core armed): refuted, because that is B321's design.
- **Codex claim C** (start-time uniqueness): refuted; listed as a limit under fix 6.
- **Codex claim A** (the overlap): a known limit, documented under fix 6.
- **Opus nit 7** (a test with the shell before exec as line 2): optional, and not needed.

## Hosted runs

**Don't dispatch any.** The lead dispatches them on the final head, because the OS image workflow keeps only one
pending run per branch.
