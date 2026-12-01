# 321b fix round 3: the replacement core races the backend's teardown

The Deskflow VM gate on `1a07ceb5` failed in the takeover step (run 46619150712). The takeover itself worked in the
image: the guard logged `aresos-deskflow: stopped an earlier Deskflow server (pid 5044) left by a guard that ended`.

**What went wrong.** Then the new core started, and 20 ms later it quit:

```
ERROR: failed to initialize input capture session, quitting: GDBus.Error:org.freedesktop.DBus.Error.AccessDenied:
… sharing is off
```

`armed` then timed out (`one armed Deskflow session: None`). Sharing was On.

**Cause.** The input portal backend refuses every call once its teardown has begun. `switch_locked`
(`os/input-portal/src/portal.rs:757-759`) returns false while `inner.teardown` is set, and `with_sharing` answers
"sharing is off".

1. The old core's death closes its portal session.
2. Its last session closing starts the backend's teardown (`stop_worker_if_idle`, `begin_teardown`: up to a second
   for labwc's confirmation, then the process exits).
3. The guard starts the new core straight after the old one exits. Its `CreateSession` reaches the backend that is
   tearing down and is refused.

D-Bus activates a fresh backend only once the old one has exited. In normal use this means the owner's first click
on Deskflow after a guard crash would leave Deskflow not running, which defeats the takeover's "the next click just
works".

## Fix

1. **Wait for a backend that is tearing down.** In the guard, only on the path where the takeover actually stopped
   an earlier core (where it prints its line):
   - Before starting the new core, wait, bounded, for this user's running input portal backend to exit.
   - **Finding it:** `/usr/libexec/aresos-input-portal`, the same path `release.rs` treats as the installed
     backend, run by this user. Pin each candidate with a pidfd before checking it, and check that it is still alive
     after the checks, the same proof the takeover uses.
   - **Never signal it.** Only wait.
   - **The bound:** about 3 s. The backend gives labwc 1 s (`CONFIRM_TIMEOUT`) and then exits, so name the constant
     and say why in a comment.
   - **If it doesn't exit within the bound,** carry on: it isn't tearing down, so it will admit the new session.
   - **If none is running,** carry on at once.
   - Make the backend path a parameter, so tests can use a stand-in.
2. **Tests** (`os/tests/test_aresos_deskflow.py`, real processes):
   - A stand-in backend that exits shortly after the old core is stopped: the new core starts only after it exits.
   - A backend that stays: the launch goes ahead after the bound, and the backend was never signalled.
   - No backend: no wait.
   - A launch with nothing to take over: no wait.
3. **Two low findings from `FIXCHECK-2.md`, fixed while we're here:**
   - The guard's takeover line ignores an `OSError` from a broken stderr, as `relay_core_output` already does.
   - The VM step searches the whole filtered `server.log` for the takeover line, not only its last 24 lines. The
     failure detail still uses the tail.
4. **Report:** add a "Fix round 3" section to `REPORT.md` with the failed run, the cause, the change and what you
   ran.

Nothing else changes. `release.rs` and the backend stay as they are. The VM step keeps every check it has.

## Hosted runs

**Don't dispatch any.** The lead dispatches them on the final head.
