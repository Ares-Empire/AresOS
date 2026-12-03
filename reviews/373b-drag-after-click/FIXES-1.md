# 373b, fix round 1 (lead, 2026-12-03)

Review 1 (`REVIEW-1-claude.md`) says SAFE for `4cd3239d`. These fixes are small, and the pins have to be renewed only once for all of them.

## The patch

1. **Finding 1, the freed node.** Save the target before the loop over the bindings, not inside it, so that a Press action that removes the
   frame clears it. If no double-click binding takes the press, don't keep a target.
2. **Finding 2, the pointer lock.** Delete the two lines about a locked pointer in `double_click_allowed`.
3. **Code that isn't needed goes:** the clear in `cursor_finish`, and the recursive call in `cursor_process_motion` with `start_drag`. One
   motion event of lag is what every ordinary drag has. If a gesture from the brief fails without the recursion, keep it and say which.
4. **Every remaining condition earns its place.** For the mode condition, the clear on reload, the session lock, the pointer grab and the
   capture hook, have one check that fails when just that part is taken out. If no sequence of events can make one fail, remove that part and
   say why it can't be reached. If a sequence exists but the harness can't produce it, keep the part and name the sequence.

## Checks and report

5. The reviewer's two sequences (finding 1 with `Border/Left/Press = ToggleDecorations` in a test `rc.xml`, finding 2 with a persistent lock and
   a title bar) become checks in the harness.
   Finding 1 needs a build with AddressSanitizer to show the fault. Run it once, keep the output as evidence, and don't make the normal run
   depend on it. Such builds and the reviewer's scripts are in `.work/review-373b/`.
6. The drag, frame, capture and pointer-lock runs again on the new build; REPORT.md gets findings 4 and 5 and the two known limits.

## The early check in the VM pass (found in package 368d's build, agreed with the release lead)

7. `desktop_jvm` in `os/ci/overlay/checks.py` compares `/proc/<jvm>/exe` with the lock's Java right after the supervisor knows the PID. At
   that moment the process can still be `systemd-run`, which becomes Java in the scope a moment later. On a slow runner the check probably
   looked too early (hosted run 47037883480).
   - Wait up to 10 s until the program is the lock's Java, **before** the scope, the memory limit and the environment are checked. Those stay as
     strict as today and are checked on the process that is Java by then. Only the program's name is waited for.
   - If it never becomes Java, fail and print the program that was found.
   - The comparison in `os/ci/overlay/guardian.py` (line 250) gets the same wait if it can be early too. Otherwise say why not.
   - The wrapper and the supervisor don't change: the PID and its start time stay the same when the program changes.
   - A unit test covers: Java at once, `systemd-run` first and then Java, never Java, and the process gone.
   - `os/ci/overlay/checks.py` and `guardian.py` may be bound files. Record their new hashes in `os/manifest/ci/16/pending-rebind.json` as
     `test_checkout_sources` asks, with one note. Don't merge main: the lead does that after package 368d.
