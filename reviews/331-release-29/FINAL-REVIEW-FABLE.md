VERDICT: SAFE — head 5bbad38b, conditional on finding 1 and with the limit that I had a file reader only (no git, cmp, sha256sum or tests), so identities are checked against recorded blob IDs and hashes, not recomputed.

## Confirmed

- **Rehearsed bytes.** The receipt binds `os/manifest/release.json` to blob `d5b56d8d` and `docs/OWNER-TOOLS.md` to `5fe3d769` (`release-29-qualification.json:65-67`). `owner-facing.patch:321,333` shows the same blobs at 5bbad38b.
- **Guides.** The 331 bindings carry the guide hashes (`os/manifest/ci/331/source-bindings.json:107-120`). The pending list now holds three harness and test files only (`os/manifest/ci/16/pending-rebind.json:8-22`).
- **After e271e635.** `step11-record.patch` touches nine files: INSTALL-STATUS, `checkout_sources.py`, the two tests, `pending-rebind.json`, the two 331 manifests, PROGRESS and the receipt. None is installed or followed by the owner except the status page.
- **Fingerprint and version.** The full `4b35243c…99c8` is identical in `os/owner-tools/commands.json:2-5`, `docs/INSTALL.md:255,258,272,311,323`, `docs/OWNER-TOOLS.md:1,3`, `docs/EMERGENCY.md:74`, `docs/INSTALL-STATUS.md:30` and the receipt (`:69`). Version 7 agrees in `INSTALL.md:263`, `OWNER-TOOLS.md:1` and `history.json:2`.
- **Commands.** The four guide blocks (`INSTALL.md:247-258, 266-280, 295, 316-328`) match `commands.json:2-5`. Every bare command the owner types is in `commands.json:6-20`. The executables keep their v5 hashes; only `history.json`, `release.json` and `SHA256.json` changed (`owner-facing.patch:1831-1846`).
- **Save gate out of R28.** Present at `INSTALL.md:220, 303, 377, 389, 408, 431`, `EMERGENCY.md:8, 13, 20, 30, 34`, `INSTALL-REFERENCE.md:11` and `INSTALL-PROCEDURES.md:137`.
- **Terminal before check.** Present at `INSTALL.md:242, 333, 385, 406, 435, 445`, `EMERGENCY.md:24` and `INSTALL-REFERENCE.md:30`. Only `check` needs foot (`os/owner-tools/owner.py:2016-2017`), so closing Minecraft before `at reboot` is fine.
- **Failed-update card.** "Was not applied → do not run previous" is right, because R27 is still the older release then (`EMERGENCY.md:30`). After a confirmed update the older release is R28 (`EMERGENCY.md:34`, `INSTALL.md:433`).
- **Record.** Digest, source 6731aafe, run 46579292436 and identity agree across `29.json:2-12`, `release.json:2-12`, `history.json` and the receipt (`:14-16, 96-99`). `29.json:721-724` equals the `control/chrome/builds.json` row. INSTALL-STATUS says "The laptop still runs R28" at `:11` and `:30`, with "NOT ON THE LAPTOP".

## Findings

1. **Known limit, must hold at the pin: the merge result, not this head, is what the owner gets.**
   - Main has moved past the merge base; B321 merged after the cut (`reviews/331-release-29/R29-CHANGES.md:4`).
   - The tools-folder line takes `os/owner-tools/payload` from the announced commit on origin/main (`INSTALL.md:253-257`), and he reads main's guides.
   - Failure: a main-side edit to a guide or to `os/owner-tools` would merge into bytes nobody rehearsed.
   - Smallest fix: the brief's pre-merge check (`briefs/331-release-29.md:192`), run on the prospective merge tree against e271e635 for `os/owner-tools`, `release.json`, `releases/29.json`, `OWNER-TOOLS.md` and the four guides, plus `test_checkout_sources` on that tree.

2. **Known limit: the R28 save gate is the one route step with no rehearsal.**
   - The walk stayed in SETUP with no world open (`PROGRESS.md:2830`, `briefs/331-release-29.md:112`).
   - He meets it on the first restart out of R28 (`INSTALL.md:377` → `:230`).
   - The text fails safe: no "Minecraft was closed. Nothing is wrong." means Help before restarting. The harm, only if he restarts anyway, is world changes since the last autosave.
   - Smallest fix: no byte change. Say so in the announcement, or have him try Alt+F4 once on R28 before update day.

3. **Known limit: game-scope recovery was proven in the publishing job, on the same build, not on the pulled digest.**
   - The release-29 job runs `check-build.sh build` (`.github/workflows/os-image.yml:990-992`) and requires both guardian receipts (`:993-996`) before publishing (`:1050-1054`).
   - `os/ci/check-build.sh:55-57` builds the image, `:79-80` tags it `:ci` and layers the test overlay as `:vm`, and `:98-101` boots that twice.
   - `desktop_jvm()` asserts what you quote: 2560 MiB (`os/ci/overlay/checks.py:192`), exit 137 (`:202`), RECOVERY/killed latched (`:208`), still so after 12 s with no JVM (`:211`).
   - So the walk's weaker probe (`FIXCHECK-REHEARSAL-5.md:5`) is not the only proof, as far as the workflow shows.
   - Not traced: that `vm.py` calls `desktop_jvm()` in both passes, that `publish.sh` pushes `:ci`, and the run's artifacts.

4. **Known limit: a desktop that fails on R29 sends him to Help, not to previous.**
   - `at check` needs labwc and foot (`owner.py:2016-2017`), and the card requires `PASS check` before acting (`EMERGENCY.md:26, 32`).
   - The rebuilt labwc has no real-hardware run yet (`briefs/331-release-29.md:19`).
   - He can still get back: tty3, the saved title's boot-menu row (`INSTALL-PROCEDURES.md:120`) and Windows. This is the same tools code as on R28.
   - Smallest fix: none. Be reachable on update day.

5. **Known limit: black screens on R29.**
   - I could not find T645's text and judged it from your description. It needs a supervisor crash at logout, and the route never asks him to log out. It is rare and low harm.
   - R29 also adds expected black screens: the save cover on planned stops and the world-off state (`R29-CHANGES.md:36, 38`). The Frozen-laptop card does not name them (`EMERGENCY.md:8`).
   - Failure: he reads the save cover as a freeze. The card's 10-minute rule still prevents a force-off.
   - Smallest fix: keep the `R29-CHANGES.md:36` sentence in the announcement summary. Changing the guide now would need requalification.

6. **Nit.** `reviews/331-release-29/R29-TEST-LIST.md:9` still says the announcement "supplies the image digest when available"; line 7 already gives it.

I found nothing blocking: no wrong fingerprint, version, digest or command, and no contradiction on the update, recovery or rollback route.

## Questions

1. **Identity checks I could not run.**
   - Is the `os/owner-tools` tree at 5bbad38b `f8bff81e`?
   - Do the four guides hash to the bound values?
   - Is `29.json` byte-equal to the pin beyond the lines I read (1-40, 690-788)? `owner-facing.patch` omits `29.json` as well as `payload/release.json`.
   - Is `step11-record.patch` the complete e271e635..5bbad38b diff?
   - `PROGRESS.md:2824` records the empty `git diff --exit-code e271e635 -- …` at 745fb48d. Was it rerun at 5bbad38b?
2. **Tools version 6.** History goes 5 → 7, and the generator only requires a version above 5 (`os/ci/release29_walk.py:202`). Who holds 6, and can it reach main or the laptop around the pin?
3. **Hosted checks.** Checks run 46821784298 was on e271e635. Three bound files changed after it (`checkout_sources.py`, `test_checkout_sources.py`, `test_owner_path.py`), and `test_owner_update` is hosted-only. Will hosted checks run on 5bbad38b or on the merge result before the pin?
4. **Rollback with a real world.** The walk compared planted files only (`release-29-qualification.json:117`). Has R28's jar opened a world last saved by R29's jar? Only the AresOS jar pin changed, so I expect yes. If untested, it is a known limit, since the files are preserved either way.
5. **T645.** Where is it written? Has the owner seen it, or is it listed for REPORT.md's known limits?