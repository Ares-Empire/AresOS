# B370 step 1: the check after an update's restart

Branch `pkg/370-after-update`, from main `c9d9a57f`. Design: `briefs/370-one-password-update.md` on the design branch, revision 4 (`3b33c0ab`), section 5. Built by a Claude agent on Opus 5.5. Review 1's fixes 1 to 7 ([FIXES-1.md](FIXES-1.md)) are in, by another agent on Opus 5.5; they follow the design's `81485ca4`. So are the six of fix check 1 ([FIXES-2.md](FIXES-2.md)) and a seventh from step 2's review (the design's `4c5cc08f`): the latest change is read from the tools' private `records/last-change.json`, never from the public copy `outcome.json`.

## Done

- `os/config/usr/libexec/aresos-after-update` (root, Python standard library) and `aresos-after-update.service`.
- Enabled in `os/build.sh`. `os/ci/image-checks.sh` pins the whole unit, its owner and mode, that nothing else names it, and runs the program once in the image ("nothing due").
- `os/policy/updater-allowlist.json` has its row (PLAN-GAP 1). `os/ci/release_diff.py` has the reasons, the enable link and the audit row (PLAN-GAP 2).
- The lead's probe: `os/ci/overlay/after_update_probe.py`, action `after-update-probe`, asked by `os/ci/vm.py` in both VM passes right after the console keymap. Three parts:
  1. The unit's own run at boot: after `graphical.target`, nothing due.
  2. A transient root service with every setting of the shipped unit asks the tools' read-only questions (also `findmnt`, localed, `pgrep`, the boot entries) and the program's own two (the desktop's status as the ordinary user, the guardian). It names what was refused, and fails when SELinux does not enforce.
  3. The shipped unit once more with a change to check: stand-in tools of version 8 and a `last-change.json` of an earlier boot. It must write `health.json` with `pass`, the running digest, root's owner and modes, and none of its processes may be refused anything by SELinux. The desktop is asked once more and judged by the program's own rule. Everything is removed, and the probe checks that, also the `.origin` file's inode and its mounts. Outside the CI guest it refuses before its first change.
- Tests: `os/tests/test_after_update.py`.

## Left, for the lead

- Throwaway build `47004940748` passed the image checks and the shipped unit's boot run. `systemd-run --pipe` then failed with `Connection reset by peer`, before the read-only questions or the due run. The second VM pass did not start. [FIXES-3.md](FIXES-3.md)
- The hosted suite and another throwaway build (`check_build=build`) are pending. The guest checks below need both VM passes.
- If the probe names a command, the design changes before step 2 goes on.

## Fix round 3

- The transient service writes JSON to a `0600` file in a `0700` directory under `/run`. The probe runs `restorecon` on both before startup and removes the directory when finished. `systemd-run --wait` uses the shipped unit settings and null stdin. Failed-unit state stays available long enough to read `ExecMainStatus`. A failure includes the wait command's exit status, output tails, and the unit's journal tail.
- Each external question gets 25 seconds so the probe can ask the remaining questions and the desktop and guardian within the 420-second wait. The due run retains its 420-second start limit and the host retains its 900-second request limit. The question results travel through the file, so a JSON result over journald's message limit is usable.
- Direct execution checks both guest markers. The due run counts AVC denials with `permissive=0` for its process family. It stops recording forks before reading the trace and fails with an incomplete-log reason if the counts disagree, the records are missing, or the main process's fork is absent. Cleanup verifies the original `.origin` inode, bytes, and mount list before deleting the bind source. It retries unmount once and retains the source if verification still fails.

### What only the next throwaway build can show

- PID 1 accepts the transient unit with the shipped settings and no descriptor handoff. Under enforcing SELinux, the CI service can relabel and read the private `/run` path, and the transient service can write the result there. Confirm that the `after-update-probe-result.json` artifact lists every refused question if the checks fail. A service failure should include its status and journal lines.
- Both VM passes complete within the real host and service deadlines. The shipped unit writes a passing `health.json` for the stand-in change. The guest's tracefs supplies a complete fork log, the journal supplies the run's audit records, and the guest removes the bind mount and fixtures.

### Local round 3 checks

Ran one module at a time with `PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s os/tests -p '<module>.py'`.

| Module | Result |
| --- | --- |
| `test_after_update` | 101 tests, OK |
| `test_guardian_vm` | 20 tests, OK |
| `test_control_vm` | 110 tests, three `PermissionError` errors on AF_INET sockets and stdin selector registration. The same three errors reproduced with the original probe loaded. |
| `test_ci_step_environment` | 4 tests, OK |
| `test_checkout_sources` | 10 tests, OK |
| `test_ci_api_permissions` | 4 tests, OK |
| `test_owner_login` | 18 tests, OK |
| `test_release29_workflow` | 31 tests, OK |
| `test_release28` | 94 tests, OK |
| `test_shell_assertions` | 10 tests, OK |

Eight in-memory regressions were caught, covering descriptor handoff, relabeling, refusal aggregation, the direct-entry guard, AVC enforcement, incomplete tracing, the unmount retry, and source retention. `git diff --check` passed. No files over 500 MB were present in `.work/`.

## PLAN-GAPs

1. **The unit's name matches the updater audit's pattern** (`updat`), so the image build would have refused it. The design names no file for that. It got a reviewed row in `os/policy/updater-allowlist.json`, the audit's own way.
2. **There is no release 30 profile in `release_diff.py`.** Classifier29 is bound to release 29's sources. The entries wait as `AFTER_UPDATE_*` beside the profiles; the release branch must use them, also for `updater-allowlist.json`.
3. **`check` needs two more fixed words** than `pass`, `stop`, `busy`: `not-supported` (tools older than 8 or of another form, nothing was called) and `time-limit` (the 4 minutes ran out). Both give `not-yet`.
4. **A first installation is not supported.** Its entry leads to `tools/at`, not `tools-<fingerprint>/at`, and the rule allows only the second form. After a fresh install the result stays `not-yet` until the tools are updated once. The laptop has the second form.
5. **The VM guest's `.origin` file names no digest** (fix 7). bootc-image-builder installs it as `localhost/aresos:vm`, as the recorded `backend.json` of earlier passes shows. So for the due run a copy that names the digest bootc reports lies over it as a bind mount. The deployment is not changed. Without it the result there could only be `not-yet`.

6. **An ended unit's children have no process ids that anything kept** (fix 3 of FIXES-2). So the kernel lists the forks during the run (`sched_process_fork` in a tracefs folder of the probe's own), and the unit's `ExecMainPID` and all it led to are the run's processes. If that folder can't be used in the guest, the probe fails and says so.
7. **The desktop's pauses are not asked again for the deadline** (fix 5 of FIXES-2), only the pause between busy calls. The first check has four minutes to spare after the desktop's five.

## Decisions the code doesn't show

- **A pass needs more than exit status 0:** also the tools' own line `PASS check after-start`, because an `at` emptied by a power cut ends with 0 too. **Step 4 must keep that line as `main()` prints it today.**
- **No pass** when the change or the running digest is not known, or when the change was made in this same boot (`made_in` is the running boot): an owner command began it after the check. The journal is never overruled: when it exists, the next start is due.
- `unknown` counts like `open`. Other statuses are not listed, so a later tools version can add one.
- "At most 5 times, a minute apart" is read as five calls and four pauses, and fewer when a whole check (4 minutes) would no longer end within 13 minutes of the program's start. So no check is cut short by the time others took, and every way ends within 14 of the unit's 15 minutes; a test goes through them.
- The tools' link is followed once, also when the check was busy. If the other command was a tools install, the old toolset has moved away and the result is `stop` until the next start (known limit in FIXES-1.md).
- `desktop` has one more word: `setup-failed`, for `SETUP` with any reason but `setup`, `setup_cancelled` and `setup_closed`.
- **Step 2 must always write `made_in` as a boot id and `status` in lower-case words with hyphens,** and `last-change.json` with the copy's schema `aresos-change1`, readable by root alone. Otherwise it counts as unusable: due, and never a pass.
- `/run/ostree-booted` is read by GVariant's own rules, without PyGObject. The other entries' values are stepped over and not judged, and a key must be plain text. A later ostree that writes another form gives an unknown release, so `not-yet`, and the log says why.
- Exit status of the program: 0 when the result was written, whatever it says; 1 when it could not be written (the unit then shows as failed).
- `lines` are the tools' last 100 lines, 500 characters each, control characters replaced. `check` prints no disk serials today (`records` does); nothing filters them.
- `python3 -I` in the first line, and `PYTHONNOUSERSITE=1` for the status command: no Python module of the ordinary user is loaded.

## Tests run on the laptop (natively, one module at a time)

All passed, 2026-12-02 and 12-03.

- With the fixes: `after_update` (78 tests), `checkout_sources`, `console_keymap`, `guardian_vm`, `vm_search_check`, `everyday_account`, `shell_assertions`, `control_vm`, `journal_ready`, `ci_step_environment`, `ci_api_permissions`, `input_portal_layers`, `release29_workflow`, `release_squash_binding`, `audit`, `owner_sources`, `owner_equality`, `aresos_guardian`, `release29`, `release28`. No bound file changed, so the pending list stays as it is. 73 single lines of the program and the probe were broken in a copy; the tests caught 72, and the last one changes nothing.
- With FIXES-2 and the seventh fix (2026-12-03): `after_update` (91 tests, with GLib as a second reader of the record), `checkout_sources`, `everyday_account`, `shell_assertions`, `ci_step_environment`, `ci_api_permissions`, `bench_release_layers`, `control_vm`, `guardian_vm`, `console_keymap`. No bound file changed. 65 lines or parts of lines were broken in a copy; the tests catch all but one. That one, the check that each end comes after its entry's start, changes nothing alone: a wrong order gives an empty entry, which is refused too.
- As the ordinary user on R29, `running_digest()` reads the laptop's real `/run/ostree-booted` and gives R29's digest.
- By the first builder, before the fixes: `owner_login`, `aresos_labwc_rc`, `labwc_stage`, `keyboard_release`, `keyboard_vm`, `bench_dispatch`, `owner_path`, `toolchain_mirror`, `tools_local_wiring`, `aresos_shell_icons`, `check_build`, `control_image`, `r29_image`, `release27`, `release28_control`, `release28_rehearsal`, `release29_rehearsal`, and of `aresos_desktop` the seven classes about the image, the CI guest and the session files. `systemd-analyze verify` had no complaint about the unit, which has not changed.
- Not run: the three forbidden modules, the full ways-back model, the whole suite.

## Second throwaway build: passed (2026-12-03)

Run 47014508786 on `bd026130` (this branch at `9169271d` with 368b's `7d373e7b`): green, both VM passes. On the enforcing guest:
- the shipped unit's own run at the start said "nothing due", after `graphical.target`;
- every read-only command of the tools was allowed to a root service with the unit's settings;
- the due run with stand-in tools of version 8 wrote `health.json` with `pass`, the desktop `healthy` and the guardian `active`; the owner, modes and clean-up were as required.

Not shown by it: the real tools' `check after-start` (step 4), a real update and its first start, which R30's rehearsal walks (step 7).
