# Review of 372g, the VM pass

Claude Opus 5.5, fresh, 2026-12-03. The builder was a Codex model.

**Commit:** `3c06006f06d8638aca922e2b67503045b363df61`

**In short:** the pass is well built. I replayed run 1's real evidence through the host side and broke one thing at a time. Of 29 breaks, 26 went red. The three that stayed green:
- a memory source that never ran (B1);
- a failed `greetd.service` and a failed `user@1001.service` (K4).

One more gap came from reading: nothing looks at the screen after the interrupted logout (S1). Passes 1 and 2 lost no check.

## Findings

### BLOCKING

**B1. The memory wait can be missing altogether and the pass is still green.** RUN
- **Where:** `os/ci/world_off_host.py:188` accepts `unavailable`, and lines 200-203 then do an ordinary `world on`. `os/ci/overlay/world_off.py:362-365` returns `unavailable` whenever the source dies or never builds pressure.
- **What happens:**
  - I ran the guest's real `pressure_wait()` against fake supervisors and gave its answer to the real host walk.
  - With a source that dies at once, the pass is green for a supervisor that starts in spite of full memory, and for one whose wait never ends.
  - With a working source, both go red.
- **It has already happened:** run 1 was green and printed `WORLD_OFF_VM_PASSED` without showing the wait. PSI was at 92%, and the cause was the test's own condition.
- **The receipt misleads:** a source that failed to start gives the same reason, "did not establish PSI avg10 above 10". Its exit code and output are thrown away.
- **Why requiring it should be safe on a slow runner:** the source is throttled by its own cgroup limit, not by the runner's speed. The brief allowed dropping this half only if the pressure can't be held. Run 1's samples rose without a drop for 30 s.
- **Smallest fix:**
  - After `world-off.json` is written and before `WORLD_OFF_VM_PASSED` (`world_off_host.py:246-247`), add `assert receipt['pressure'] == 'passed', receipt['pressure_note']`. There, a red still keeps T645's evidence and both journals.
  - Put the source's return code and last output line into `why`.
  - Two tests that expect `unavailable` to be green (`os/tests/test_world_off_vm.py:144-152`) must then expect the failure.
- **If the second run says `passed`:** the wait is shown once for that run's commit. Later runs could still drop it silently, so the fix is still needed.

### SHOULD FIX

**S1. A black screen after the interrupted logout would not be noticed.** READ
- **Where:** `os/ci/world_off_host.py:219-224`. The only screenshot of the pass is `picture-home.png`, taken before the cut.
- **What happens:**
  - The first logout puts up a black fullscreen window that is always on top, with its own limit of 90 s. The new supervisor relies on it having died with the old one.
  - If it stayed, the home (background layer) would be hidden. The search (overlay layer, exclusive keyboard) would still report that it has the keyboard.
  - `status`, the home scope and the search would all pass. In run 1 the second logout came about 7 s after the cut, well inside those 90 s.
- **Why not blocking:** the black window has a parent-death signal, and I found nothing wrong with it by reading.
- **Smallest fix:**
  - Add `screenshot('logout-home.png')` after line 223. `picture_frame` already refuses a black frame: the black screen is `(0,0,0)`, the home `(13,13,16)`.
  - Reword its message (`os/ci/vm.py:244`), which says "Picture home".
  - Add the new frame to the expected order in `test_orders_the_two_boots_both_searches_the_cut_and_poweroff`.

### KNOWN LIMIT (to be written down)

- **K1. Durability.** The reboot is orderly, so it shows the files are on the disk after a clean shutdown, not that they were fsynced before the reply. Killing QEMU right after the reply would show that. The tests cover it today. READ
- **K2. The stand-ins.**
  - The launcher replaces Prism from its executable on: account, sign-in window, instance settings, Prism's hand-off to the wrapper, and a Prism that outlives the game.
  - The game replaces Minecraft. The save is a real exchange of messages, but no world is written.
  - The first game comes in by hand through the wrapper, not through `world on`. READ
- **K3. `picture-home.png` proves "not black", nothing more.** Run 1's frame is one single colour, `(13,13,16)`. The home's scope, steady process and search carry that step. RUN
- **K4. Failed units are only those named `aresos-*`.** A failed `greetd.service` or `user@1001.service` stays green. In run 1 only the base image's `nvidia-cdi-refresh` units failed, in both boots, so adding those two names would have been safe there. RUN
- **K5. Right after a live `world off`** the pass checks status, files, lock and starts, but not the home's scope, the search or the screen. Those are checked after the reboot. READ
- **K6. The power key is pressed at the greeter,** after the second logout, with no supervisor running. Shutting down from Picture with a live supervisor is shown by the reboot instead. A new login after the logout is not shown. READ
- **K7. A red pass leaves thin evidence.** `desktop.log` and `shell.log` are not exported. The disk journal is only read after the power-off, so an earlier failure leaves the serial log and the guest's traceback. READ

## The ten answers

1. **`world off`: yes, it would notice.**
   - Red in the replay: no save request, no answer, no SIGTERM, two SIGTERMs, two saves, an unsaved record, the lock held, the old setting, and an open record after the reboot.
   - The journal check is tied to the PID of the game that was seen running.
   - A real power loss is not shown (K1).
2. **The reboot is real.**
   - QEMU reported `guest-reset`, and a new QEMU process booted the same overlay. The kernel boot IDs differ, and both are in the one journal on that disk.
   - The start counts from boot 1 are read again from the disk in boot 2. The same boot ID goes red.
   - labwc, keeper, supervisor and helper must each exist exactly once.
3. **The killed supervisor is the keeper's new one.** It must be a child of the same keeper, with the same labwc and login scope. The home must be steady for at least 5 s before the check. A start or a changed home goes red. A later start is caught by the next step's "before" count.
4. **`world on`: exactly one start.**
   - It is counted in the supervisor's log, by the launcher's journal line and by the game's own line.
   - The launcher reads both files itself and refuses to go on unless the setting is `minecraft` and the choice is gone. "On the disk" here means readable, not fsynced.
   - The wrapper, helper and `aresos-prism-start` are the real ones. What is replaced is in K2.
5. **The wait: the pressure is real, and the supervisor reads the same kernel file.**
   - Zero starts is measured by a cumulative count every 0.25 s for 6 s, which is longer than the supervisor's 5 s sample, and then until PSI is at or below 10.
   - Starting too early, twice or never goes red.
   - `unavailable` hides all of that. Yes, it should fail the run now (B1).
6. **The cut is where the pass says.**
   - At the cut: Java gone, record closed as saved, lock free, the logout still in flight, labwc alive and not signalled.
   - An ended session, a stuck STOPPING, a stopped home scope and a dead search all go red.
   - A black screen does not (S1).
7. **Power-off and journals.** A failed `aresos-*` unit goes red in either boot, system or user. Other units do not (K4).
8. **Passes 1 and 2: nothing lost.**
   - I compared `vm.py` with the old version, ignoring whitespace. Every request, assertion, screenshot and key is still there in the same order, with the same 900 s default.
   - Failures still propagate. The cleanup's last wait after a kill now has a limit of 15 s instead of none, and running into it is an error.
9. **False reds: none likely.**
   - The tightest point is the cut, which must land within 2 s of the close. In run 1 the status call began about 0.03 s after the game's scope ended, and the whole cut took about 0.17 s.
   - The other limits are well above what run 1 needed. The whole pass took 187 s.
   - Without KVM, the 180 s boot limit would probably fail. Run 1 had KVM.
10. **Published image and secrets: nothing found.**
    - The new files are only in the VM overlay. The publish job checks that `/usr/libexec/aresos-ci` is absent, and the image check refuses the switch file.
    - I found no nonce, instance value or `setenv` in run 1's journals or serial logs. The two "token" hits in each serial log are kernel lines.

## What I ran

- `test_world_off_vm` (23), `test_offline_journal` (21), `test_guardian_vm` (21) and `test_check_build` (1): all OK.
- A throwaway replay of run 1's evidence: green unchanged, then the 29 breaks above.
- A throwaway test of the memory wait: eight combinations of source and supervisor.
- A trial of both fixes, with B1's assertion at line 188 instead of the place I recommend. All three dead-source cases went red and the good case stayed green. Three existing tests failed as expected: the two `unavailable` ones and the order test.
- Screenshot pixels, journal timings and failed units of run 1.
- All experiments are removed and the tree is clean at this commit. I left `os/manifest/ci/16/pending-rebind.json` alone, as the lead asked.

## What I did not check

- The second hosted run: I had no evidence from it. The positive path of the memory wait has therefore only run against my fakes.
- No VM, podman or QEMU. The black-screen gap (S1) comes from reading the layers and checks, not from a live screen.
- The code under `os/config`, beyond what the pass relies on.
- The Java fixture was read, not compiled. The merges of main were not reviewed beyond `vm.py`.
- `test_checkout_sources` and the pending bindings.

VERDICT: NOT SAFE
