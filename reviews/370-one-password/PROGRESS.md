# B370 step 1: the check after an update's restart

Branch `pkg/370-after-update`, from main `c9d9a57f`. Design: `briefs/370-one-password-update.md` on the design branch, revision 4 (`3b33c0ab`), section 5. Built by a Claude agent on Opus 5.5.

## Done

- `os/config/usr/libexec/aresos-after-update` (root, Python standard library) and `aresos-after-update.service`.
- Enabled in `os/build.sh`. `os/ci/image-checks.sh` pins the whole unit, its owner and mode, that nothing else names it, and runs the program once in the image ("nothing due").
- `os/policy/updater-allowlist.json` has its row (PLAN-GAP 1). `os/ci/release_diff.py` has the reasons, the enable link and the audit row (PLAN-GAP 2).
- The lead's probe: `os/ci/overlay/after_update_probe.py`, action `after-update-probe`, asked by `os/ci/vm.py` in both VM passes right after the console keymap. It requires the unit's own run at boot, then starts a transient root service with every setting of the shipped unit and runs the tools' six read-only commands plus the program's own two questions (the desktop's status as the ordinary user, the guardian). It names what was refused, and fails when SELinux does not enforce.
- Tests: `os/tests/test_after_update.py`.

## Left, for the lead

- The hosted suite, then one throwaway build (`check_build=build`). **The probe and the unit have never run on a real system:** on the laptop only their parts ran, with stand-ins.
- If the probe names a command, the design changes before step 2 goes on.

## PLAN-GAPs

1. **The unit's name matches the updater audit's pattern** (`updat`), so the image build would have refused it. The design names no file for that. It got a reviewed row in `os/policy/updater-allowlist.json`, the audit's own way.
2. **There is no release 30 profile in `release_diff.py`.** Classifier29 is bound to release 29's sources. The entries wait as `AFTER_UPDATE_*` beside the profiles; the release branch must use them, also for `updater-allowlist.json`.
3. **`check` needs two more fixed words** than `pass`, `stop`, `busy`: `not-supported` (tools older than 8 or of another form, nothing was called) and `time-limit` (the 4 minutes ran out). Both give `not-yet`.
4. **A first installation is not supported.** Its entry leads to `tools/at`, not `tools-<fingerprint>/at`, and the rule allows only the second form. After a fresh install the result stays `not-yet` until the tools are updated once. The laptop has the second form.

## Decisions the code doesn't show

- **A pass needs more than exit status 0:** also the tools' own line `PASS check after-start`, because an `at` emptied by a power cut ends with 0 too. **Step 4 must keep that line as `main()` prints it today.**
- **No pass** when the change or the running digest is not known, or when the change was made in this same boot (`made_in` is the running boot): an owner command began it after the check. The journal is never overruled: when it exists, the next start is due.
- `unknown` counts like `open`. Other statuses are not listed, so a later tools version can add one.
- "At most 5 times, a minute apart" is read as five calls and four pauses. The longest way is then about 14.5 minutes, under the unit's 15; a test adds it up.
- Exit status of the program: 0 when the result was written, whatever it says; 1 when it could not be written (the unit then shows as failed).
- `lines` are the tools' last 100 lines, 500 characters each, control characters replaced. `check` prints no disk serials today (`records` does); nothing filters them.
- `python3 -I` in the first line, and `PYTHONNOUSERSITE=1` for the status command: no Python module of the ordinary user is loaded.

## Tests run on the laptop (natively, one module at a time)

All passed, 2026-12-02. `checkout_sources` failed once, before `vm.py`'s new bytes were in the pending list, and passes since.

- New: `after_update` (65).
- With the final code: `checkout_sources`, `owner_equality`, `owner_sources`, `release28`, `aresos_guardian`, `labwc_stage`, `keyboard_release`, `console_keymap`, `guardian_vm`, `vm_search_check`, `shell_assertions`, `everyday_account`, `control_vm`, `release28_rehearsal`, `release29_rehearsal`, `keyboard_vm`, `journal_ready`, `input_portal_layers`, `bench_dispatch`, `owner_path`, `toolchain_mirror`, `release29_workflow`, `tools_local_wiring`, `ci_step_environment`, `ci_api_permissions`, `aresos_shell_icons`, `release_squash_binding`.
- Before the probe was added (it changes nothing they read): `audit`, `check_build`, `control_image`, `r29_image`, `release27`, `release28_control`, `release29`, `owner_login`, `aresos_labwc_rc`.
- `aresos_desktop`: only its seven classes about the image, the CI guest and the session files (27 tests).
- `systemd-analyze verify` on the unit with its program replaced by `/usr/bin/true`: no complaint. As the ordinary user on R29, `running_digest()` reads the laptop's real `.origin` file and gives R29's digest.
- Not run: the three forbidden modules, the full ways-back model, the whole suite.
