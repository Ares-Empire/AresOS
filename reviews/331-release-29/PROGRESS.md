# 331 Release 29 progress

## Done · step 1 · 2026-11-21

Added the R29 profile, exact RPM delta, file and unit reasons, and main-source stop in
`os/ci/release_diff.py`. The gate checks the R28 record's source trees and the checked-out
build inputs against the branch's merge base with main. R29 adds `os/labwc/` to the source
list and permits the reviewed jar-pin-only change on the release branch. The historical R27
and R28 profiles keep their own rules.

| Current main change | Image and evidence |
| --- | --- |
| B323 · `6fe289e4` | The x86_64 package lock adds `gtk4-layer-shell-1.3.0-1.fc44.x86_64`. The diff checks the RPM's non-ghost payload against its file records and requires clean RPM verification. The shared library and its GObject typelib are used by the indicator and laptop home. The JetBrains Mono font and licence ship under `/usr/share/fonts/aresos`. Both fontconfig cache formats are rebuilt. The image checks exercise the typelib with its preload and check font selection. The Mesa EGL and Intel Vulkan checks cover existing graphics RPM files and their libraries. |
| 311 and B323 · `67e1e60c`, `6fe289e4` | The package layer installs Fedora's `labwc-0.9.6-1.fc44.x86_64`, then replaces it in the same layer with `labwc-0.9.6-1.fc44.aresos1.x86_64`. The download lock still pins Fedora's RPM as input. The final `packages.txt` records the rebuilt NEVRA, and `labwc.lock.json` records the build inputs. Keeping the swap in one layer preserves the replacement binary when size, mode and mtime coincide. Step 1 stopped pending the payload comparison, which step 2 now provides. |
| B320 · `06883a3d` | Six labwc key rows route brightness up and down, volume up and down, speaker mute and microphone mute through executable `aresos-level`. Volume up also unmutes. Brightness down stops at 1% of the backlight's maximum. Executable `aresos-indicator` and `aresos-settings` use the look JSON and 17 sprites. Jersey 10 and its licence ship with the font cache refresh. |
| 25 and PR136 · `61a66d78`, `5e8f90f9` | The supervisor, Java wrapper, cover and shell coordinate planned-stop saves. The desktop message window adds `restart`. The borderless `aresos.black` window stays on top during a save. The guardian unit, login-scope ordering drop-in and exact graphical-target enable link each have a reason. The guardian asks the game to save and waits within a deadline. The offline updater audit gains the guardian's exact enabled row and commands. Its unit-specific drop-in scan leaves existing rows intact. PR136 adds half a second of slack to the hosted lid timestamp check. The cut still needs both guardian VM receipts. |
| 56, 53c, 53d, 53f and PR134 · `da441546`, `e01cd6a1`, `c576818b`, `3048b221`, `182005e6` | The rebuilt mod jar includes the mouse and hotbar changes, faster flight and world-search support. The installed desktop lock and mod record bind the jar's pin and build revision. The shell helper handles focus and desktop views, invalidates stale home cursors and caps view launch checks. The image carries the native GTK 4 and Cairo laptop-home executable. Laptop-home and Super search launch wiring awaits 23c. B316's portal source is present on main and its image integration belongs to B321. |
| T475, Chrome and Control | T475 records the laptop on R28 with R27 as rollback, corrected stock pinned, R13 retired and owner tools v5 `df89ac33…`. Chrome, Control Part A and its `aresos` CLI already ship in R28. The two images must match the validated Control install and vendor inventory, with only the source revision changing in `control.json`. The existing Control UID and GID are 250. The dispatcher from package 43 remains subject to its cut decision. |

The full bound source delta from the recorded R28 commit to this branch's main base covers
`mod/`, `os/Containerfile`, `os/build.sh`, 34 paths under `os/config/`, six paths under
`os/labwc/` and `os/packages.lock.json`. The named generated paths cover the RPM database,
dnf5 history and repository markers, ldconfig caches and the fontconfig rebuild. The
classifier also checks completeness for unchanged required links, typed Prism inventory,
the pinned Prism list, deterministic compiled schemas and the locked Java alternatives chains.

## Verified locally

| Command | Result |
| --- | --- |
| `python3 -m unittest discover -s os/tests -p test_release29.py` | `Ran 12 tests in 5.400s`, `OK` |
| `python3 -m unittest discover -s os/tests -p test_release28.py` | `Ran 94 tests in 31.710s`, `OK` |
| `python3 -m unittest discover -s os/tests -p test_release27.py` | `Ran 41 tests in 6.836s`, `OK` |
| `git diff --check` | Exit 0 with no output |

The R29 tests used fixture images and stand-ins for image commands. The fixture diff
classified every change except the labwc payload and wrote a stopped result. Regressions
cover missing files and RPM records, incorrect metadata, missing alternatives links and
groups, a missing unit audit, unmasking, source omissions and a changed merge resolution.

## Done · step 1 review fixes · 2026-11-22

REVIEW-1 (`1767cf17`) requested two fixes. R29 now compares canonical updater-audit JSON and
requires exact fields, types and row order. The fixture runs `os/tests/audit.py` against
disposable roots with stand-in unit listings. Near misses cover duplicate, extra and missing
fields, type changes, and reordered commands and rows.

The source guard now includes Git-ignored files under the local OS build inputs. The regression
plants an ignored `os/config/var/log/dnf5.log` in a fixture checkout and verifies that the diff
stops before mounting. An ignored log under `mod/` passes the source guard because the build
reads `mod/` from the committed source.

| Command | Result |
| --- | --- |
| `python3 -m unittest discover -s os/tests -p test_release29.py` | `Ran 14 tests in 9.883s`, `OK` |
| `python3 -m unittest discover -s os/tests -p test_release28.py` | `Ran 94 tests in 38.838s`, `OK` |
| `python3 -m unittest discover -s os/tests -p test_release27.py` | `Ran 41 tests in 7.642s`, `OK` |

## Done · step 2 · 2026-11-22

Addressed both REVIEW-2 should-fixes. The source guard scans Git-ignored paths throughout the
`os/` context for `COPY .` and applies the root-relative exclusions in the checked-in
`os/.containerignore`. Its own stop message lists paths to move or remove before rebuilding.
The regression covers `os/.env`, an ignored config log and a nested `ci/` under `os/tests/`.
Ignored files in the excluded `os/ci/` and `os/manifest/ci/` directories and outside `os/` pass
this scan. The current ignore rules are literal paths. If a later cut adds globs or negation,
the guard conservatively reports all Git-ignored candidates until it can check those patterns.

### Labwc exception for lead review

- R28 must have exactly `labwc-0.9.6-1.fc44.x86_64`. R29 must have exactly the `result.nevra`
  validated by the cut's labwc stage, currently `labwc-0.9.6-1.fc44.aresos1.x86_64`. The complete
  download lock gains exactly `gtk4-layer-shell-1.3.0-1.fc44.x86_64` and keeps each existing
  RPM's pin. The effective installed delta adds that GTK RPM and the pinned rebuild and
  removes Fedora labwc. The shared removal check still requires the same RPM name and architecture.
- Both images must independently pass `rpm -V` for their exact labwc NEVRA. Each expected path
  needs one non-ghost RPM record and an installed entry matching that record. Fedora's exact
  64-path inventory is the 60 fixed paths plus two build-ID symlinks and their two prefix
  directories. The rebuilt RPM must carry those same fixed paths and its own two links.
  Each binary supplies one 20-byte GNU build ID. Its RPM link must use that ID in its name
  and target exactly `../../../../usr/bin/labwc` or `../../../../usr/bin/labnag` as appropriate.
  Each link must be absent from the opposite image. Prefix directories can be added or
  removed only for those links. Two distinct candidate links can share one prefix directory,
  in which case the candidate has 63 paths. A common directory must compare equal.
- The fixed payload must be byte-identical with the same metadata and RPM records except for
  `/usr/bin/labwc` and `/usr/bin/labnag`, which must remain root-owned 0755 regular files.
  The RPM checks reject extended attributes and file capabilities. Each rebuilt binary must
  match both of its SHA-256 pins from the cut lock. The normalizer uses the image's `objcopy`
  and removes exactly `.note.gnu.build-id`, `.gnu_debuglink` and `.gnu_debugdata` from its
  temporary copy. The loaded-image check hashes through the end of the last segment and
  zeroes only `e_shoff` and the GNU build-ID descriptor. The normalized check covers the
  retained sections and the loaded check covers mapped padding and program headers. Bytes
  omitted by both 311 algorithms remain outside those hashes.
- The cut binds the entire `os/labwc/` tree to main. The result records the Git blobs and modes
  of the lock, stage and loaded-image helper. The checker reads and compiles the committed
  sources and requires the installed lock to match the committed bytes. `result.json` records
  the two RPM verification results, both inventories, build IDs, raw executable SHA-256 values
  and the measured pins. B321 can use the same comparison with its reviewed stage, lock pins
  and evidence for its final `aresos2` cut.

The positive fixture reaches `IMAGE_DIFF_PASSED`. Near misses cover missing payload on both
sides, ghost and digest records, changed documentation even with matching RPM metadata,
unexpected xattrs, stale or misdirected links, each incorrect hash pin and loaded padding
that leaves the normalized hash unchanged. Other stops cover a changed download hash, the
wrong replacement release, name or architecture, and absent or changed build sources.

### Verified locally · step 2

| Command | Result |
| --- | --- |
| `python3 -m unittest discover -s os/tests -p test_release29.py` after the source guard | `Ran 14 tests in 9.426s`, `OK` |
| `python3 -m unittest discover -s os/tests -p test_release29.py` with the labwc comparison | `Ran 25 tests in 27.218s`, `OK`. Passing fixtures printed `IMAGE_DIFF_PASSED` for 60, 60, 57 and 62 changes. |
| `python3 -m unittest discover -s os/tests -p test_release28.py` | `Ran 94 tests in 36.779s`, `OK` |
| `python3 -m unittest discover -s os/tests -p test_release27.py` | `Ran 41 tests in 6.905s`, `OK` |
| `git diff --check` | Exit 0 with no output |

The Fedora mirror copy matched R28's locked RPM SHA-256
`9438b595a52653540f6d95c83453284c0d99b3f9f6c4df13320b21253916f60b`. A read-only
`rpm -qp --nosignature --qf` query using the classifier's file format returned `64 exact
non-ghost RPM records` in the comparison. `rpm2cpio` and `cpio -idm --quiet
--no-absolute-filenames` extracted only the two executables under `.work/`. Their ELF notes
matched the Fedora links ending in `6e/61cec6435d39a5126a1ec7b1bd109152327f8b` for labwc
and `ec/bdf3ff0423bb879b79912f84b3e5f06f8786fd` for labnag. The download and extracts were
removed. [Fedora release RPM](https://dl.fedoraproject.org/pub/fedora/linux/releases/44/Everything/x86_64/os/Packages/l/labwc-0.9.6-1.fc44.x86_64.rpm)

## Sources and runs

- Approved starting head `1b2b27c790bcd402926dff3a659ee071f3ad5dfa`. Main base
  `a9863055b2987127cd1cd684182deed9ece24ce0`. Step 1 code and test head
  `b17b4daca5eca6f7f0a82f4c2e9047fd7070fb66`.
- Source-guard fix `2b7d25e1`. Step 2 code and test head `4632153bec7bb69af0ad342703ba840a48a9c3d4`.
  The labwc path inventory and normalization contract come from package 311 at
  `67e1e60c746aea6159daeab8a3256fbf582dd5ff` and the Fedora RPM pinned in R28.
- R28 from `os/manifest/releases/28.json`, source
  `7d5fbbf2c7f7c5b4d41dd707a9407e6401a4d062`, signed digest
  `sha256:aa97b2d506a4b48e24869902d78adb7700482a068d9bb5dc371e886a76e5f15d`, base
  `sha256:ed93d2158a1bcba16b226bfb3ab6391446d11466646188c800b982d709435151`.
  [Recorded R28 publish run 44590446680](https://github.com/Ares-Empire/AresOS/actions/runs/44590446680)
- R29 hosted run and run SHA pending. Ledger use is zero dispatches and zero uploads.
  R29's effective `dispatch_caps.publish-29` and `publish_cap` are both zero.
  The hosted ledger wiring belongs to step 5.

## Left in order

1. Review pre-cut step 6b on the draft PR head.
2. Settle B321 under the four cut conditions in the brief, take the named main
   cut and classify any remaining image differences. Apply the brief's decision
   on package 43 at the cut.
3. Resolve the cut, verify the reproducible jar and refresh its pin. Run the
   hosted checks and dry run, and repeat the historical baseline preflight
   using the final bound inputs before private upload.
4. After lead approval, publish privately and record the signed release.
   Prepare the candidate tools and guides, qualify the signed digest in the
   rehearsal and complete the final review and pin.
5. In R30, address REVIEW-13 finding 2 by requiring full branch refs in the
   historical R13, R27 and R28 job conditions and excluding `release_27`
   from R13 selection. Today `os/ci/publish.sh` refuses same-named tags
   before registry operations.

## Limits

The release comparison has run with fixtures and the Fedora path list has been checked
against the pinned RPM. Hosted verification of the complete comparison, including its
normalization command on the final R29 image, remains open. The release jar pin, guardian VM
save and timeout receipts, and R29 rehearsal also remain open. The pointer-lock hardware
check follows the owner's update. There are no downloads over 500 MB in `.work/`.

## Paused 2026-11-21 evening (the lead)

- **Why:** mac-capacity asked all leads to slow Codex down until Monday. R29's cut waits for Deskflow (c) anyway, about 28 Nov.
- **Step 2:** stopped partway, with nothing committed. The partial diff is kept outside the repo at `~/AresOS-331-step2-partial.patch` (764 lines); a fresh step 2 turn may read it or start over.
- **Late-package notes (2026-11-21):**
  - B329 (PR143): the lead's os/ read is clean. Its image-difference list is in its PROGRESS.md under "For linux-aresos". R29's guest walk expects the AresOS theme.
  - For R29's Known limits: after Alt+Tab then Escape, the world keeps its pointer lock but gets no keys until you switch away and back. Main's rc.xml does the same; the frame isn't the cause (linux-desktop).

## Step 2 reviewed 2026-11-22 (the lead)

- **REVIEW-3** (fresh Codex `gpt-6.2-sol` high, at `144fd9ae`): SAFE. It ran on Sol rather than the brief's Astra, under mac-capacity's Codex pace rule.
- **Carried into the next slices:**
  1. Extend the build-context guard to non-ignored untracked files and tracked edits outside `IMAGE_SOURCES_29` that `COPY .` would bring in. The image diff would still catch any resulting image change; this closes the gap earlier. Do it in the next slice that touches the guard.
  2. Give labwc and labnag distinct fixture payloads, add a swap regression, and add direct regressions for an extra RPM path, a duplicate record and a valid but stale installed lock. Do it with step 3 or 4 as a small first item.
  3. Refresh the `aresos2` fixture bindings at the cut, in B321's late-package slice.
- **Next:** step 3, the walk, on Codex when the pace allows (Monday).
- **Merged on main since step 1's baseline (2026-11-21/22):**
  - 18c-b (PR76, `d37ea134`): its release handoff is in `reviews/18c-b-chrome-image/PROGRESS.md`, "For linux-aresos's release brief". Keep C6's first-use half on R29's first boot, before the synthetic list. The CI overlay now sets a static hostname (`e9379346`) to stop Chrome's lock flake.
  - B329, the frame (PR143, `b720da42`).
  - B330, the Prism handler (PR140, `a7fb7cfe`).
  - 327 and 328a, mod/ only (`4dd5288b`, `92cf365a`): the jar pin renews at the cut.
  - The late-package slice merges main and classifies these.

## Done · step 3 historical baseline · 2026-11-22

- `release29_walk.py` and the `owner_vm.py` route for `release-29` reuse the offline
  stock install and correction, the R13 switch with tools v1, the R27 update with tools v2,
  and the tools-local folder and password-window legs for v4 and v5. The R28 helper stages
  the exact signed R28 image and confirms its first boot through `check` and `title`. The
  final snapshot requires R28 running, the same R27 deployment retained, the corrected
  stock deployment pinned and R13 removed. Both bootc slots and the deployment identities
  must agree. The guest reads every installed v5 payload file and checks that the tools
  journal is settled and the deployment transaction and outcome journal are idle. Both
  protected-disk and firmware paths run their existing audits.
- The route checks immutable record hashes for R13, R27 and R28 and the recorded image
  source objects. R13's image inputs match its reviewed squash. The R27 and R28 image inputs
  match their recorded source tree rows. The tools trees, both release-record copies and
  fingerprints come from v1 `17fe261c`, v2 `41b06513`, v4 `634e1237` and v5
  `6ae4da41`. The reconstructed v5 stand-in must equal the published tools tree and
  release blob and match the guide's two fingerprint lines. Its full fingerprint is
  `df89ac336e13db84934505551ba28163cbd60fa5b3b9fb0ec97b9585945896c6`.
- `registry_auth.py baseline <cosign>` checks the exact package 331 branch ref and mode
  and uses the job token to inspect the three private digests. It verifies each record's
  exact Cosign identity and issuer, records the signature hashes and removes the temporary
  auth before the guest starts. `owner_vm.py` checks the same-run registry proof and
  pinned ISO download before starting the route. The offline installer checks the served
  Web UI bundle and source map before installation. The passing baseline receipt records
  those hashes, the confirmed deployment shape and the baseline input hashes. Run
  `release29_walk.py check-receipt <receipt>` against the current checkout. A changed
  baseline input requires a fresh preflight. The active release pointer and candidate
  payload can advance independently of these historical pins.
- Refreshed 12 pending source rows with zero removals. Package 42's receipt and source
  binding tables remain historical.

### Verified locally

These modules ran one at a time from the repo root, with `TMPDIR` inside the worktree.

| Command | Result |
| --- | --- |
| `python3 -m unittest discover -s os/tests -p test_owner_walk.py` | `Ran 40 tests in 634.537s`, `OK`, and `PASS historical R29 baseline through confirmed R28 with tools v5` |
| `python3 -m unittest discover -s os/tests -p test_release29_rehearsal.py` | `Ran 7 tests in 0.834s`, `OK` |
| `python3 -m unittest discover -s os/tests -p test_release28_rehearsal.py` | `Ran 44 tests in 35.970s`, `OK` |
| `python3 -m unittest discover -s os/tests -p test_rehearsal_auth.py` | `Ran 9 tests in 0.079s`, `OK` |
| `python3 -m unittest discover -s os/tests -p test_installer_webui.py` | `Ran 9 tests in 0.003s`, `OK` |
| `python3 -m unittest discover -s os/tests -p test_owner_media.py` | `Ran 6 tests in 0.203s`, `OK` |
| `python3 -m unittest discover -s os/tests -p test_checkout_sources.py` | `Ran 10 tests in 0.937s`, `OK` |
| `python3 -m unittest discover -s os/tests -p test_ci_api_permissions.py` | `Ran 4 tests in 3.396s`, `OK` |
| `python3 -m unittest discover -s os/tests -p test_tools_local_wiring.py` | `Ran 42 tests in 51.372s`, `OK`. The disposable Git fixture printed its default-branch and empty-remote-HEAD notices. |
| `git diff --check` and `git diff --cached --check` | Exit 0 with no output |

The first R28 regression run printed `Ran 44 tests in 35.862s` and `FAILED (failures=1)` because the shared
host-receipt lookup changed the historical branch decision trace. The package 331
lookup moved to its own route and the same module passed. The local failure cases
include wrong branch refs and signatures, changed installer bytes and stale receipts,
lost stock pin, retained R13, changed R27 identity, an active transaction or outcome,
and mismatched installed tools.

### Lead dispatch and receipt

After steps 4 and 5, run `checks_only=true` with the same-head full model, then dispatch
the read-only baseline on the reviewed branch head. The baseline job runs its own native
authorization and uses a job token with package read access. Fetch the recorded image sources and the historical
R13 probe source if the runner checkout lacks those Git objects. Run the registry check
and the existing exact ISO inspection before entering the disposable VM route. Save
`evidence/release-29-baseline.json` from the successful hosted run and retain its
registry, installer and two-disk evidence for review. The publish gate must obtain the
receipt from that successful run and validate the current inputs before private upload.
Record its run ID, attempt and commit. Keep both publish caps at zero during baseline
work.

### Limits

This slice started at `a48c7e91`. The baseline implementation and fixtures are at
`503282d9870c18922b994e7c9db9bce6469bf117`. Verification used local fixtures for the
registry, ISO and guest route. Real job-token access, Cosign, ISO availability, boot and disk audits still need
the hosted preflight. The checkout uses the R28-qualified ISO pin `bd043223…`. A changed
download or installer asset stops the preflight until the inputs are requalified. The
historical preflight ends at confirmed R28. See slice B below for the candidate route.
Hosted workflow and ledger changes remain for step 5. Ledger use is zero
dispatches and uploads, with both R29 publish caps at zero. There are no files over
500 MB in `.work/`.

## Done · step 3 slice A REVIEW-4 fixes · 2026-11-22

Started from review head `c364ea88a721ce9be88bef99ed5d0bf7c5662f0a`. The package 331
owner guest skips the legacy registry auth lookup after preflight removes its temporary
auth. The physical guest login supplies the read-only job token. The regression constructs
the real firmware marker guest with QEMU mocked and verifies that the guest starts without
an auth share. Refreshed the two affected pending source hashes.

The baseline receipt now hashes `os/ci/install-tools.sh`, `os/ci/toolchain.json` and
`os/ci/firmware_contract.py`. It will also hash `os/manifest/ci/331/host-walk.json` when
step 4 adds it. The hosted route and baseline hash check share that path. Adding the host
receipt or changing any of those inputs requires a fresh baseline preflight.

| Command | Result |
| --- | --- |
| `python3 -m unittest discover -s os/tests -p test_release29_rehearsal.py` | `Ran 9 tests in 0.945s`, `OK` |
| `python3 -m unittest discover -s os/tests -p test_two_disk_vm.py` | `Ran 29 tests in 0.170s`, `OK` |
| `python3 -m unittest discover -s os/tests -p test_checkout_sources.py` | `Ran 10 tests in 1.203s`, `OK` |
| `python3 -m unittest discover -s os/tests -p test_rehearsal_auth.py` | `Ran 9 tests in 0.094s`, `OK` |
| `git diff --check` and `git diff --cached --check` | Exit 0 with no output |

The modules ran one at a time from the repo root with `TMPDIR` inside the worktree.
The step 4 host-walk receipt and hosted registry and VM proof remain pending. Ledger
use is zero dispatches and uploads, with both R29 publish caps at zero. There are no
files over 500 MB in `.work/`.

## Done · step 3 slice B · 2026-11-22

Started at `a813c78adbb1db122b09035d110fb4e52a630d9a`. The implementation and
fixtures are at `57206d9b6a460ff4a1706c310add74155461483c`.

- The `release-29` driver with `RELEASE29_PHASE=qualify` checks candidate equality before VM setup. The
  stand-in extends the pinned R28/v5 origin, and the generator produces both release
  and history copies, the bundle manifests, commands and the guide fingerprint. The
  cut must supply a committed R29 record and a matching tools tree, active release
  blob and owner-tools guide. Only a local preparation check of exact v5 bytes can
  defer comparison. The baseline-only route still writes the historical receipt.
- Starting on confirmed R28, the routine runs the folder and password-window lines
  from the stand-in commit. The model checks the guide and dialog fingerprint, the
  three PASS lines, the install receipt and the missing cached sudo ticket. The same
  bundle is a no-op, and a different bundle at the same version and the v5 downgrade
  both STOP. Each replay preserves the installed tools and journal.
- The console stages the exact digest, titles and exports with the stick absent,
  then reboots. The VM's audited one-time BootNext represents F12 → Bazzite. The
  staging and boot snapshots require exact identities, the pinned corrected stock,
  and agreement between the bootc slots and deployment rows. R27 alone retires.
  Update, previous to R28 and forward to R29 each require their own confirmation
  and fresh title. A refused update rechecks the original shape. If R28 boots after
  staging, the card allows one retry after the save gate only when the update is in
  place and the title proves that R28 was a non-default start. A not-applied result
  sends the route to Help and leaves the previous selection alone.
- The model checks the save gate immediately before the initial update restart,
  forward restart and failed-update recovery restart out of R28. It exercises the
  submitted status/close-message reader, home snapshot and Terminal launch scripts
  under the existing fixture interfaces. It compares the planted schema-4 apps and
  both synthetic save files through all boots with the existing Prism allowance and
  image targets required on both releases. Terminal opens before the successful
  check on each of the four boots. The first R29 check also proves the no-foot STOP.
- The route carries forward the stock rewind, exact ISO and served Web UI checks,
  offline stock boot and disk and firmware audits. A failed shutdown retains its
  redacted transcript, and the harness still audits if guest cleanup fails. A live
  login stall retains its transcript for the lead. Requalify a changed ISO or
  installer asset before rerunning.

### Verified locally · slice B

The tests ran one module at a time from the repo root with `TMPDIR` inside the worktree.

| Command | Result |
| --- | --- |
| `python3 -m unittest discover -s os/tests -p test_owner_walk.py` | `Ran 40 tests in 615.645s`, `OK`, and `PASS historical R29 baseline through confirmed R28 with tools v5` |
| `python3 -m unittest discover -s os/tests -p test_release29_rehearsal.py` | `Ran 15 tests in 8.858s`, `OK` |
| `python3 -m unittest discover -s os/tests -p test_two_disk_vm.py` | `Ran 30 tests in 0.172s`, `OK` |
| `python3 -m unittest discover -s os/tests -p test_checkout_sources.py` | `Ran 10 tests in 0.999s`, `OK` |
| `python3 -m unittest discover -s os/tests -p test_release28_rehearsal.py` | `Ran 44 tests in 34.292s`, `OK` |
| `python3 -m unittest discover -s os/tests -p test_tools_local_wiring.py` | `Ran 42 tests in 57.636s`, `OK`. The disposable Git fixture printed its default-branch and empty-remote-HEAD notices. |
| `git diff --check` and `git diff --cached --check` | Exit 0 with no output |

The first R29 run printed `Ran 15 tests in 2.874s` and `FAILED (errors=17)` because the
fixture unpacked three fields from the historical model's four-field factory. The
fixture now takes the factory's snapshot function. Two R28 runs each reported
`FAILED (failures=1)` in the job-gate scan. The first exposed the shared CLI argument
change, which moved to a package 331 environment selector. The second isolated a
pre-existing REVIEW-4 regression at `a813c78a`. The static scan could not see the
legacy registry check through the constructor's conditional expression. The explicit
package 331 branch preserves guest login without a legacy auth share and makes the
historical registry check visible to that scan again. Rebinding refreshed three existing hashes
in the 12 pending rows, with zero removals.

### Next and lead dispatches

1. Review this deployment walk. Step 4 builds the remaining session, home and game
   probes, the eleven Control checks and Chrome first-use and rollback checks. Bind
   the checker and settings in `os/manifest/ci/331/host-walk.json`. Carry the labwc
   fixture follow-ups from REVIEW-3 into that slice.
2. Step 5 adds authorization, budgets and receipt wiring for the separate read-only
   baseline and qualifying routes, with both publish caps closed. The lead dispatches
   same-head `checks_only=true` and the full model, then the read-only baseline. Retain
   its run ID, attempt and SHA and recheck the baseline receipt before private upload.
3. The lead settles the late-package cut and dispatches resolve and dry run on the
   reviewed cut. After permission and review the lead dispatches the one private
   publish, closes the caps and hands over the signed record. Step 10 prepares the
   real tools and guides. After same-head checks the lead dispatches the qualifying
   rehearsal, then reviews the receipts before the final pin.

### Limits

The local candidate uses a synthetic record and v5's executable bytes with an
explicit fixture version. Step 10 chooses the next free version and incorporates
package 43's reviewed tools and route if it rides. Local model evidence covers route
ordering, stop conditions and fixture persistence. The actual Alt+F4 close, message
and world save on R28 still require a manual check. Terminal with the world open and
the physical F12 menu also need live evidence. The signed R29 image, registry access,
hosted VM and physical disk proofs remain pending. Step 4 still owns the session probes,
end-of-walk game scope and Control checks. Both publish caps remain zero and ledger
use is zero dispatches and uploads. `.work/` contains no files over 500 MB.

## Done · step 3 REVIEW-5 fixes · 2026-11-22

Started at `696aa59f`.

- The R29 deployment receipt records the first unattended boot digest after the
  update restart and one-time Bazzite selection. Only a first boot into R29 can
  qualify. If R28 starts, the documented recovery still allows one retry after
  the save gate. Even if the retry reaches R29 and the rest of the walk completes,
  the receipt remains `not-qualifying` and the run stops with a failure. The model
  covers a successful recovery, a second R28 start and a clean first boot.
- The Windows marker attempts the offline protected-disk and firmware audit in
  nested cleanup after closing the guest. The fixture verifies that order after
  a shutdown timeout, a marker assertion failure and a close error.
- On both R28 and R29, the daily user exclusively creates a disposable file
  beside the planted `level.dat`, reads its bytes back and removes it. The
  model verifies the write on each normal boot and rejects read-only saves on
  either release. Package 331 opts in to the write probe.
- Refreshed the two affected pending source hashes. The historical baseline
  receipt binds the changed harness inputs, so a fresh preflight is required.

### Verified locally

The modules ran one at a time from the repo root with `TMPDIR` in `.work/`.

| Command | Result |
| --- | --- |
| `python3 -m unittest discover -s os/tests -p test_release29_rehearsal.py` | `Ran 17 tests in 9.955s`, `OK` |
| `python3 -m unittest discover -s os/tests -p test_two_disk_vm.py` | `Ran 31 tests in 0.181s`, `OK` |
| `python3 -m unittest discover -s os/tests -p test_release28_rehearsal.py` | `Ran 44 tests in 33.597s`, `OK` |
| `python3 -m unittest discover -s os/tests -p test_checkout_sources.py` | `Ran 10 tests in 1.200s`, `OK` |
| `git diff --check` and `git diff --cached --check` | Exit 0 with no output |

The lead's review of this fix round comes before step 4. Real VM boots, firmware
and disk comparisons, and the owner's live save and close are still pending.
Both R29 publish caps are zero, with zero dispatches and uploads used. There
are no files over 500 MB in `.work/`.

## Done · step 4 · 2026-11-22

Started at `028cc315` on draft PR144. Merged `origin/main` at
`d37ea134f036a770f5d60ab76d3c6f06ec7a0e3e` in `a5dbff3f`. Resolved the
pending-rebind conflict by keeping both sides' notes and recomputing the files
with `rebind.py pending`. After the probe changes it reported 14 pending rows
and zero removals. The active package 42 binding tables stay historical.

- **Carried item 2** · `cd393cfd`. The labwc and labnag fixtures now have
  distinct normalized and loaded-image payloads. The swap regression keeps
  each expected build ID and refreshes the RPM records so it reaches the
  per-executable hash check. Extra paths, duplicate records and a well-formed
  stale installed lock each have a direct refusal case. The step 1 and 2 fixture
  comparison uses the reviewed pre-merge head until the late rules are added.
- **Guest and Control probes** · `9d6455e1`. The four confirming boots check
  the running labwc theme, fontconfig, runtime privilege, polkit and the PATH
  read inside the reopened Terminal. R28 expects Ares-Crown and Space Grotesk.
  R29 expects B329's AresOS theme and also checks Jersey 10 and JetBrains Mono.
  The exact Terminal app starts from the supervisor's Wayland environment in
  the daily user's home on tty1. Each try records the PID and log. Only the
  missing-monitor message permits another try, with five attempts available.
  The first R29 confirmation still exercises the no-foot STOP. The home and
  save checks continue on all four boots. The last R29 boot measures the paused
  JVM in its game scope with `memory.high=2684354560`.
- The bound 18c-b stdin checker receives the five service checks on R28 and all
  eleven checks on R29. The harness saves its output before querying the login
  graph. The service account and private state use UID/GID 250. A masked
  non-root unit can appear as an ordering reference and is still traversed.
  Required masked units and any dependency on Control stop the walk.
- Starting R28 stages the synthetic format-1 list in a separate root-owned file
  under `/var/lib`, checks that the live path is absent and records an independent
  root `sha256sum` of the staged bytes. On the first R29 boot the C1 check requires
  the exact format-0 placeholder and root:aresos-tools 0640. C6 waits for the
  policy-installed native host in a disposable normal Chrome profile, observes
  settings refusal for tabs, read, open and take_tab, and checks zero requests
  against a loopback server with a positive counter check. Root then feeds the
  staged bytes to `tee`, and tabs succeeds. Both R29 boots compare the checker
  line `CONTROL_CHROME_SITES_SHA256` and the live metadata to the pre-update hash
  and package contract. After `previous`, R28 runs the five service checks and
  independently reads the live hash as root. Only synthetic values enter evidence.

### Handoff to the late-package profile slice

| Main merge | Exact deltas to classify at the cut |
| --- | --- |
| 18c-b · `d37ea134` | Inventory the new Control tree and locked vendor results against R28's install. Bind `chrome_build`, `chrome_extension`, `gh`, the expanded `links` and installed file records in `control.json`. Validate the signed per-build bundle `extension.crx`, `native-host.json`, `policy.json` and `update.xml` under `/usr/share/aresos/chrome/` with matching IDs. Cover the managed policy and native-host links under `/etc/opt/chrome/` and their image copies, `/usr/libexec/aresos-control/chrome/{host,native_host.py}` and the qualification and build records, the Chrome polkit action and tmpfiles rule. The live sites file is guest state. Bind `os/gh.lock.json` and `os/keys/github-cli-rpm.pub` to the source. Classify `/usr/bin/gh`, its licence and installed `gh.lock.json`. The signature-checked RPM has 240 paths and contributes only the binary outside the installed RPM set. Keep `-B` in the Python child calls and the help check as nobody. The check-build overlay's static hostname and its Control fixture pieces belong to the harness. [18c-b handoff](../18c-b-chrome-image/PROGRESS.md#for-linux-aresoss-release-brief) |
| B329 · `b720da42` | Add 37 AresOS labwc theme files, 36 look pack frame cells and the changed `look.json`. Compare the exact theme, switcher, Shift+Alt+Tab, title-bar scrolling and root press rows of `rc.xml`. Keep the Crown pin. The guest now expects AresOS on R29. If B321 rides, check the merged bindings together. [B329 handoff](../329-window-frame/PROGRESS.md#for-linux-aresos) |
| B330 · `a7fb7cfe` | Add the hidden `org.prismlauncher.PrismLauncher.desktop` entry and change `aresos-mimeapps.list` to register the callback. Keep existing cache generation. Live Microsoft sign-in is still open. [B330 report](../330-prism-handler/REPORT.md#expected-r29-image-changes) |
| 327 and 328a · `4dd5288b`, `92cf365a` | The mod tree now includes the home try-out and Terminal look changes plus the pointer capture work. Renew the jar pin from two clean hosted builds of the final source. |

### Verified locally

Ran these modules one at a time from the repository root, with `TMPDIR` in
`.work/`.

| Command | Result |
| --- | --- |
| `python3 -m unittest discover -s os/tests -p test_release29.py` | `Ran 29 tests in 30.729s`, `OK`. The positive fixture diffs printed `IMAGE_DIFF_PASSED` for 60, 60, 57 and 62 paths. |
| `python3 -m unittest discover -s os/tests -p test_release28.py` | `Ran 94 tests in 58.132s`, `OK` |
| `python3 -m unittest discover -s os/tests -p test_release27.py` | `Ran 41 tests in 6.646s`, `OK` |
| `python3 -m unittest discover -s os/tests -p test_two_disk_vm.py` | `Ran 31 tests in 0.173s`, `OK` |
| `python3 -m unittest discover -s os/tests -p test_release28_rehearsal.py` | `Ran 44 tests in 34.708s`, `OK` |
| `python3 -m unittest discover -s os/tests -p test_checkout_sources.py` | `Ran 10 tests in 0.962s`, `OK` |
| `python3 -m unittest discover -s os/tests -p test_owner_walk.py` | `Ran 40 tests in 623.113s`, `OK`, and `PASS historical R29 baseline through confirmed R28 with tools v5` |
| `python3 -m unittest discover -s os/tests -p test_release29_rehearsal.py` | `Ran 22 tests in 26.362s`, `OK`, and the C1, C6 first-use and C6 reboot PASS markers |
| `python3 -m py_compile os/ci/*.py os/ci/overlay/*.py os/owner-tools/*.py reviews/331-release-29/walk-host.py` | Exit 0 with no output |
| `python3 reviews/331-release-29/walk-host.py` | `PASS package 331 synthetic baseline and candidate host walk with 314 sources` |
| `git diff --check` and `git diff --cached --check` | Exit 0 with no output |

The post-merge image fixture first reached the main-source stop because its Git
queries still read the merged head. It now tests the pre-late-package profile
against its reviewed source. The historical R27 scans also exposed the step 3
mode-list change and a package lookup hidden behind a local alias. The reviewed
route exception names R29 and the legacy lookup is again visible to the scan.
The first rehearsal fixture runs exposed missing VT and process details. In the
PID replacement case the fake now changes the PID after the submitted code has
observed the launch.

The local receipt binds the checker, probe sources and settings. Its 314 source
hashes match both the raw checkout bytes and the checkout replay. The diagnostics
retain 36 passing observations and 12 refusals, including missing display, wrong cwd and wrong VT, PID replacement,
monitor exhaustion, a rewritten, missing or reset sites list, a missing Control
check, a page hit during the closed gate and login dependency refusals. Mapped
fixture paths are recorded as guest paths. [Host receipt](../../os/manifest/ci/331/host-walk.json) ·
[Probe diagnostics](diagnostics/step4-probes.json)

### Limits and next

The Chrome profile, root reads, session checks and JVM are exercised locally
through submitted guest code with stand-in services and fixture state. The
fixture uses a real signed synthetic CRX with OpenSSL verification and a real
loopback counter. Hosted evidence must exercise the shipped browser and signed
candidate, the real service, desktop and scope, and the disk and firmware audits.
The owner's live save and close, Terminal with the world open and physical menu
checks are still open. C8 and 28b's combined profile proof retain their separate
live gates. The hosted baseline must be fresh because the harness and its receipt
are bound inputs.

Step 5 owns hosted selectors, permissions and the ledger and rehearsal receipts.
Step 6 owns the late image rules and final cut. B321's final contract, the
`aresos2` fixture binding and the build-context guard follow-up from REVIEW-3
remain for their applicable slices. Both effective R29 publish caps are zero.
Dispatches and uploads used by this slice are zero. There are no files over
500 MB in `.work/`.

## Done · step 5 first slice · 2026-11-22

Started at `e6ee98fe` on draft PR144. The REVIEW-7 fixes are at
`a08cf01b95bd9d66d87ca4c6b52f2d9a11439277`. The workflow and ledger changes
are at `851804260011aee0ab87510687f0a2b87e055500`.

- The login graph queries and traverses `Wants=` edges. The guest fixture adds
  `Wants=aresos-toold.service` to `greetd.service` and the walk stops.
  The existing hard-requirement checks still apply to their own edge types.
- The host receipt generator and validator share the complete expected source
  list, including `release29_walk.py`, the checker, probes, settings inputs
  and inherited rows. The test removes each of the 314 rows in turn and
  requires a refusal. Refreshed the existing local receipt's source hashes
  and the pending rebind record. The pending record has 19 changed files and
  zero removals.
- The exact `refs/heads/pkg/331-release-29` ref selects three jobs for
  `dry_run_29=true`, `release_29=true` and `rehearsal=release-29`.
  Colliding inputs and a same-named tag select no R29 route. The existing
  checks and resolve jobs call the guard on the same branch. Only the R29
  publish job receives package write and OIDC permissions. The dry run and
  rehearsal have read access.
- The package 331 guard counts dispatches from the first one, including
  failures and cancellations before any job starts. A collision with
  `release_29=true` keeps the publish title so the attempt spends that
  dispatch. Closing both publish caps preserves the historical dispatch and
  upload in the ledger. Fixtures give checks and rehearsal their own
  allowances while both publish caps are zero and prove that another
  release dispatch is refused. Both publish caps must open for a first
  publish and a prior upload attempt prevents another.

### Verified locally

Ran the following from the repository root, one module at a time, with
`TMPDIR` in `.work/`. The test command was
`python3 -m unittest discover -s os/tests -p <module>.py`.

| Module | Final result |
| --- | --- |
| `test_release29_workflow` | `Ran 8 tests in 0.062s`, `OK` |
| `test_build_tools` | `Ran 4 tests in 0.114s`, `OK` |
| `test_release29_rehearsal` | `Ran 22 tests in 30.459s`, `OK`. Printed `CONTROL_CHROME_FILES_PASS`, `CONTROL_CHROME_SITES_FIRST_USE_PASS` and `CONTROL_CHROME_SITES_REBOOT_PASS`. |
| `test_release28` | `Ran 94 tests in 55.099s`, `OK` |
| `test_release27` | `Ran 41 tests in 7.018s`, `OK` |
| `test_release28_rehearsal` | `Ran 44 tests in 34.817s`, `OK` |
| `test_rehearsal_budget` | `Ran 6 tests in 0.077s`, `OK` |
| `test_owner_staged_release` | `Ran 7 tests in 0.056s`, `OK` |
| `test_ci_api_permissions` | `Ran 4 tests in 4.256s`, `OK` |
| `test_ci_step_environment` | `Ran 4 tests in 21.504s`, `OK` |
| `test_checkout_sources` | `Ran 10 tests in 1.097s`, `OK` |
| `test_ways_back_model` with `-k test_hosted_checks_explore_the_slice_and_a_parallel_job_the_full_model_when_selected` | `Ran 1 test in 0.038s`, `OK` |

`python3 -m py_compile` on the changed CI and walk Python modules and the
new workflow test, plus `git diff --check` and `git diff --cached --check`,
exited 0 with no output. The source replay and raw byte comparison reported
`Validated 314 host receipt source rows`. The first test run exposed two
older assertions that pinned the pre-R29 mode table and title expression.
The final assertions check the extended table and R28's rendered title.
The permission audit caught the model guard's transitive package-read
requirement. The source replay passed after the final hashes were refreshed.

### Limits and next

The three new R29 jobs stop after their dispatch guard pending the next slice.
That slice owns registry targets, runner allowlists, hosted receipts and the
budget values. The lead then runs the same-head hosted checks and read-only
historical baseline preflight. Real signed-image VM evidence and the owner's
live checks remain open.

Hosted dispatches and uploads used by this slice are zero. No hosted run ID or
SHA was issued. `dispatch_caps.publish-29`, `publish_cap` and the qualifying
`dispatch_caps.release-29` are all zero. There are no files over 500 MB in
`.work/`.

## Done · step 5 slice A REVIEW-8 fixes · 2026-11-22

Started at `d9862df5` on `pkg/331-release-29`.

- The read-only `release-29-authorize` job checks the full branch ref
  case-sensitively and requires both publish caps. The separate `release-29`
  stub needs its success and has only `contents: read`. That downstream job
  is where the future publish steps and their package write and OIDC
  permissions belong. Fixtures reject a case-variant branch even with both
  caps open and keep the stub gated on failures, skips and cancellations.
- `checks-29-authorize` reserves 95 minutes once for the 60-minute regressions
  job and the 35-minute model job. Both jobs require its success on package
  331. A fixture with 60 minutes available refuses the dispatch. The
  historical R28 checks guard still reserves 60 minutes.
- Rejected package 331 input combinations use the default `OS image` title.
  The ledger counts that title and other unrecognized titles under
  `dispatch_counts.rejected`, while charging any measured job time. A
  collision with `release_29=true` still counts as a publish dispatch.
- The package 331 walk opts into `Wants=` queries and validation on both
  R28 and both R29 Control-checked boots. The historical R28 rehearsal keeps
  its original edge set. The guest fixtures exercise both routes.
- Refreshed the affected host receipt hashes and pending source bindings.
  The pending record has 18 changed files and zero removals.

### Verified locally

Ran `python3 -m unittest discover -s os/tests -p <module>.py` from the
repository root, one module at a time, with `TMPDIR` in `.work/tmp`.

| Module | Final result |
| --- | --- |
| `test_release29_workflow` | `Ran 12 tests in 0.082s`, `OK` |
| `test_release29_rehearsal` | `Ran 23 tests in 32.175s`, `OK`. Printed `CONTROL_CHROME_FILES_PASS`, `CONTROL_CHROME_SITES_FIRST_USE_PASS` and `CONTROL_CHROME_SITES_REBOOT_PASS`. |
| `test_release28_rehearsal` | `Ran 44 tests in 31.683s`, `OK` |
| `test_release28` | `Ran 94 tests in 58.714s`, `OK` |
| `test_release27` | `Ran 41 tests in 7.109s`, `OK` |
| `test_rehearsal_budget` | `Ran 6 tests in 0.076s`, `OK` |
| `test_owner_staged_release` | `Ran 7 tests in 0.056s`, `OK` |
| `test_checkout_sources` | `Ran 10 tests in 1.052s`, `OK` |
| `test_ci_api_permissions` | `Ran 4 tests in 4.055s`, `OK` |
| `test_ci_step_environment` | `Ran 4 tests in 19.888s`, `OK` |
| `test_ways_back_model` with `-k test_hosted_checks_explore_the_slice_and_a_parallel_job_the_full_model_when_selected` | `Ran 1 test in 0.039s`, `OK` |

The first workflow fixture run found a missing step name in the synthetic
timed job. The first budget test run found an assertion that still expected the
R29 clause in the R28 guard. The final runs include the corrected fixture
and the restored R28-only assertion.

The source comparison validated all 314 host receipt rows. Python compilation
of the edited modules, YAML parsing and `bash -n` on 94 workflow shell steps
with expressions replaced by fixture values passed. `git diff --check`
passed.

### Limits and next

REVIEW-8 known limit 5 stays with the next budget slice. A cancelled job row
without usable timestamps still stops the R29 ledger because the committed
settings supply no fallback bound. A cancelled dispatch with no job rows
still counts. The next slice owns the bound and hosted wiring.

All nine package 331 caps are zero. This round used zero hosted dispatches
and uploads. All evidence above is local. There are no files over 500 MB
in `.work/`.

## Done · step 5 second slice · 2026-11-22

Started at `5da3b3da96f75b370b2622b773ec2955dc59ce73` on draft PR144.
Implementation and fixture head `13b169d0611e23a8ab4516d694adb001e027e860`.

- The read-only `release-29-baseline` selector has its own dispatch count.
  It requires successful regressions and the full model on the exact head.
  The hosted runner checks its native capabilities, fetches missing pinned Git
  objects and verifies R13, R27 and R28 with the scoped job token and each
  immutable record's exact digest, Cosign identity and issuer. It removes the
  temporary auth before booting the disposable disks. The pinned ISO check and
  served Web UI bundle and source map checks gate the walk through confirmed
  R28 and tools v5. The separate qualifying dispatch also verifies the
  successful R29 publish job, recorded source trees and exact signed candidate
  before running the candidate route.
- The baseline artifact `release-29-baseline-receipt` retains
  `release-29-baseline.json` with the commit, run ID, attempt, registry proof,
  inputs, installer hashes and final audit facts. A passing qualification
  retains `release-29-qualifying-receipt` with the same-run registries, candidate
  equality and deployment result and `331-bound-sources.json`. Bounded
  diagnostics use `release-29-baseline-evidence` and `release-29-evidence`.
  Checks authorization has its own `331-checks-authorization` artifact.
- The R29 build modes use the immutable R28 target even when the active
  release pointer changes. The R29 publish entry checks the exact hosted
  branch, job, mode and ledger before its prospective shipment stop.
  The workflow publish stub is read-only and still needs authorization.
  The dry-run stub stays in place for step 7.
- REVIEW-8 limit 5 is covered by committed bounds. The ledger retains failed
  and cancelled dispatches. An unusable job interval falls back to the
  job's committed ceiling, with 360 minutes for an unrecognized hosted job.
  The checks reservation includes all 100 minutes across authorization and
  both workers. The ledger records the actual spend and preserves prior
  publish dispatches and uploads when both publish caps close.
- All ten effective caps remain zero in `os/ci/rehearsal-331-caps.json`.
  The separate file lets the lead change allowances without changing the
  hashed walk and policy inputs. The guard and its bounds remain bound.
  Refreshed the 314 host receipt rows and 23 pending rows with zero removals.

### Reviewed budget to open in later steps

| Mode | Initial dispatch allowance after review | Reservation per dispatch |
| --- | --- | --- |
| Same-head checks with full model | Separately reviewed, propose one now | 100 minutes, including 5 for authorization |
| Historical baseline preflight | Separately reviewed, propose one now | 345 minutes |
| Resolve | Separately reviewed on the cut | 120 minutes |
| Dry run | Two | 180 minutes |
| Private publish | One, with both publish caps open | 185 minutes, including 5 for authorization |
| Qualifying rehearsal | Up to three | 345 minutes |

The 345-minute ceiling covers each VM job from setup through evidence upload.
Measure the longer qualifying route before setting a separate VM-step limit.
Retry allowances require separate review. The first pair requires a 445-minute
cumulative cap with an empty ledger. Account for any previously charged minutes
before setting it.

### Lead dispatches in order

After reviewing this slice, commit the allowance for `checks: 1`,
`release-29-baseline: 1` and the reviewed minute cap. Keep the other caps closed.
Run both commands on that same pushed head. Wait for the checks and full model
to pass before dispatching the baseline.

```bash
gh workflow run "OS image" --ref pkg/331-release-29 -f checks_only=true -f full_model=true
gh workflow run "OS image" --ref pkg/331-release-29 -f rehearsal=release-29-baseline
```

Watch each run with `gh run watch <run-id> --exit-status --interval 60`. Record
both run IDs, attempts and head SHAs. Preserve the passing baseline artifact and
its bounded diagnostics for review. Before private upload, verify the passing
run identity and use `python3 os/ci/release29_walk.py check-receipt <receipt>`
against the intended checkout. A change to a bound baseline input requires a
fresh reviewed preflight. Steps 6 and 7 settle the cut, late-package rules,
resolve and dry run.

### Verified locally

Ran `python3 -m unittest discover -s os/tests -p <module>.py` from the
repository root, one module at a time, with `TMPDIR` in `.work/tmp`.

| Module | Result |
| --- | --- |
| `test_release29_workflow` | `Ran 15 tests in 0.122s`, `OK` |
| `test_build_tools` | `Ran 6 tests in 0.128s`, `OK` |
| `test_release29_rehearsal` | `Ran 26 tests in 30.902s`, `OK`. Printed the three Control Chrome PASS markers from fixtures. |
| `test_ci_api_permissions` | `Ran 4 tests in 4.138s`, `OK` |
| `test_ci_step_environment` | `Ran 4 tests in 20.909s`, `OK` |
| `test_owner_capabilities` | `Ran 6 tests in 0.180s`, `OK` |
| `test_owner_devices_native` | `Ran 14 tests in 2.203s`, `OK` |
| `test_owner_counter_flush` | `Ran 7 tests in 0.045s`, `OK` |
| `test_rehearsal_budget` | `Ran 6 tests in 0.083s`, `OK` |
| `test_owner_staged_release` | `Ran 7 tests in 0.058s`, `OK` |
| `test_rehearsal_auth` | `Ran 9 tests in 0.108s`, `OK` |
| `test_checkout_sources` | `Ran 10 tests in 1.063s`, `OK` |
| `test_release28_rehearsal` | `Ran 44 tests in 34.952s`, `OK` |
| `test_release28` | `Ran 94 tests in 56.248s`, `OK` |
| `test_release27` | `Ran 41 tests in 7.015s`, `OK` |
| `test_tools_local_wiring` | `Ran 42 tests in 57.257s`, `OK`. The disposable Git fixture printed the default-branch and empty-remote-HEAD notices. |
| `test_ways_back_model` with `-k test_hosted_checks_explore_the_slice_and_a_parallel_job_the_full_model_when_selected` | `Ran 1 test in 0.044s`, `OK` |

The first workflow fixture caught the new baseline selector reaching the
legacy rehearsal on another branch. The legacy selector now excludes it.
The environment audit originally expected a single device-proof caller and
now checks both callers. The historical decision scan flagged two R29
predicates it could not evaluate. The registry predicate now puts the
literal package check first, and the driver compares the receipt with a
separately constructed dispatch identity. The final runs passed.

YAML parsing and `bash -n` passed for all 102 workflow shell steps with
expressions rendered as fixture values. `bash -n os/ci/publish.sh`,
`python3 -m py_compile` on the edited Python files and `git diff --check`
passed. Source replay and raw-byte checks validated all 314 host receipt
rows. There are no files over 500 MB in `.work/`.

### Limits

This slice used zero hosted dispatches and zero uploads, so it has no hosted
run ID, attempt or SHA. Live job-token access, Cosign and ISO availability,
the served installer assets, disposable VM boot and protected disk audits
remain for the hosted baseline. Qualification still needs the real R29
record and exact candidate payload after publishing. The owner's live
world close and save, Terminal with the world open and physical boot menu
remain manual checks. All effective caps are zero at handoff.

## Done · step 5 slice B REVIEW-10 fixes · 2026-11-22

Started at `3a7bd3a665250f2740bb9d5618fbdb24d99268b4` on `pkg/331-release-29`.

- After authorization, the qualifying job validates the publish URL in the
  checked-in R29 record and passes its exact run ID and the job token to the
  pinned artifact download action. It uses the `os-image-evidence` name and
  root `release.json` path used by prior publishes. The verifier compares the
  artifact's digest and full record against the candidate before the native
  checks, signature checks and VM walk. Fixtures accept the matching record
  and refuse a missing artifact, a wrong run ID and a different digest with
  the same signing identity.
- Both R29 walk mode names now reach the exact package 331 guard through
  `owner_media.require_runner()`, including the capability, device and kernel
  counter entry points. Fixtures accept the exact dispatch context for both
  modes and refuse a package 14 context before reaching any native probe.
- Refreshed five hashes in the 314-row host receipt and the affected pending
  bindings. The pending list has 23 files and zero removals.

### Verified locally

Ran `python3 -m unittest discover -s os/tests -p <module>.py` from the
repository root, one module at a time, with `TMPDIR` in `.work/tmp`.

| Module | Result |
| --- | --- |
| `test_release29_workflow.py` | `Ran 15 tests in 0.132s`, `OK` |
| `test_release29_rehearsal.py` | `Ran 26 tests in 30.959s`, `OK`, with the three Control Chrome PASS markers from fixtures |
| `test_owner_media.py` | `Ran 6 tests in 0.213s`, `OK` |
| `test_owner_capabilities.py` | `Ran 6 tests in 0.180s`, `OK` |
| `test_owner_devices_native.py` | `Ran 14 tests in 1.807s`, `OK` |
| `test_owner_counter_flush.py` | `Ran 7 tests in 0.048s`, `OK`, with `COUNTER_KERNEL_PROOF guest-required guest-before-hidden-input` from the fixture |
| `test_ci_api_permissions.py` | `Ran 4 tests in 4.030s`, `OK` |
| `test_ci_step_environment.py` | `Ran 4 tests in 20.748s`, `OK` |
| `test_checkout_sources.py` | `Ran 10 tests in 1.046s`, `OK` |
| `test_release27.py` | `Ran 41 tests in 6.739s`, `OK` |
| `test_release28_rehearsal.py` | `Ran 44 tests in 36.171s`, `OK` |

YAML parsing and `bash -n` passed for all 103 workflow shell steps with
expressions rendered as fixture values. Six local cases exercised the actual
run-ID step, including refusal of an absent ID, an attempt URL, another
repository and a preexisting download directory. Source replay and raw-byte
checks validated all 314 host receipt rows. `git diff --check` passed. There
are no files over 500 MB in `.work/`.

### Limits and next

All ten caps are zero, and the publish stub stays read-only behind
authorization. Ledger use for this round is zero dispatches and uploads.
After recheck, the lead still owns the same-head checks and baseline preflight
in the order above. Later qualification needs the real publish run's retained
artifact and the exact candidate payload. Hosted artifact access and VM boot
remain unverified.

## Hosted checks fix for a fresh evidence directory · 2026-11-22

All three rejected reset cases in hosted checks run 45065464450 raised
`FileNotFoundError` while saving shutdown diagnostics. The shutdown console
writer now creates its parent directory and reports filesystem errors as a
warning. Shutdown event validation and the final write-counter audit still
determine the shutdown result.
[Hosted checks run](https://github.com/Ares-Empire/AresOS/actions/runs/45065464450)

The shared JSON writer used by `release29_probes.py` and `owner_vm.py` now
creates its parent directory. The separate baseline receipt in
`release29_walk.py` does the same. Required receipts still fail if they
cannot be saved. Refreshed four hashes in the 314-row host receipt and
updated the pending source bindings, which now contain 24 files and zero
removals.

The reset test now discovers on its own. Each rejected event starts with a
fresh temporary evidence path and checks both the rejection reason and the
saved console file. A file collision fixture checks that an evidence write
error preserves both accepted and rejected reset results. The JSON writer
and baseline fixtures also use missing parent directories.

### Verified locally

Ran `python3 -m unittest discover -s os/tests -p <module>.py` from the
repository root, one module at a time. Moved the existing `evidence/` folder
aside for the runs and restored it afterward. Before the fix, the isolated
reset module reproduced the three `FileNotFoundError` cases and raised an
`IsADirectoryError` in the new collision fixture.

| Module | Result |
| --- | --- |
| `test_owner_reset.py` | `Ran 5 tests in 0.013s`, `OK` |
| `test_two_disk_vm.py` | `Ran 32 tests in 0.173s`, `OK` |
| `test_release29_rehearsal.py` | `Ran 26 tests in 31.115s`, `OK`, with the three Control Chrome PASS markers from fixtures |
| `test_owner_walk.py` | `Ran 40 tests in 623.299s`, `OK`, with `PASS historical R29 baseline through confirmed R28 with tools v5` |
| `test_checkout_sources.py` | `Ran 10 tests in 1.050s`, `OK` |
| `test_stock_image.py` | `Ran 29 tests in 0.122s`, `OK`, with three stock-rewind free-space messages from fixtures |

Source replay and raw-byte checks verified all 314 host receipt rows.
`git diff --check` passed. There are no files over 500 MB in `.work/`.
Verification covered local fixtures. The hosted rerun and live VM remain
unverified.

## Hosted proof after step 5 (the lead, 2026-11-22/23)

- **Checks 1:** run 45065464450 at `f4a33f85` FAILED. `test_owner_reset` raised FileNotFoundError writing `evidence/two-disk/…-shutdown-console.txt` on a fresh runner. It was fixed in `492fdf82` (evidence folders are created before writing).
- **Checks 2:** run 45070065335 at `1ac63562` PASSED: the regressions (2642 tests) and the full ways-back model.
- **Historical baseline preflight:** run 45073317069 at `1ac63562`, attempt 1, PASSED in about 2 h. Its artifacts are `release-29-baseline-receipt` and `release-29-baseline-evidence` (about 22 MB). The receipt must be checked with `release29_walk.py check-receipt` before the private upload, and redone if a bound baseline input changes.
- **Ledger:** checks 2 of 2 and release-29-baseline 1 of 1 are spent, within the minute cap of 545. The publish caps stay 0.
- **Next:** late-package slices for what is already on main (18c-b, B329, B330, the mod changes 327, 328a and 328), then the cut once B321 meets its conditions.

## Step 6 · late packages through 328 · 2026-11-23

Started at `c01a5660` on draft PR144. Merged `origin/main` at
`17211fb1203a53d64653e49429a7fdecee39a69b` in `a78a6574`. The previous
merge `a5dbff3f` already contained 18c-b, B329, B330, 327 and 328a. The new
main commits carried no pending-rebind edits, so the clean merge preserved
all earlier notes. Recomputed the pending file list with `rebind.py pending`.
Package 334's design and review files also arrived in this merge.

### Image profile

- **18c-b · `d37ea134`.** Replays each side's `control-tree` install
  map and wheel lock from that image's committed inputs. The two images
  have the same wheel and vendor records, and the classifier checks every
  recorded file, directory, and link in both installs. The reviewed
  runtime delta is `aresos_control/chrome/exclusions.py` for the new
  first-boot gate, computed `chrome/build-id.json`, the two native relay
  files, the polkit action and the tmpfiles rule. The shared `control.json`
  binds the source revision, Chrome build, bundle and gh fields, and
  the two additional links. The bundle check holds the directory to four
  files, verifies the CRX signature and committed payload, and compares
  policy, update XML and native-host metadata with the rendered
  templates and signed extension ID. The image has two root policy and
  host links under `/etc/opt/chrome`. The guest checker compares them with
  the deployed copies under `/usr/etc`. The sites list is created in
  guest state on first boot. [Control proof 44936830501](https://github.com/Ares-Empire/AresOS/actions/runs/44936830501)
- **18c-b gh.** Binds `os/gh.lock.json` and its signing-key file and mode
  to the source. The build verifies the signature, RPM SHA-256 and all
  240 RPM payload paths. The profile requires the binary, the licence and
  the installed byte-for-byte lock. It refuses another RPM payload file
  or an installed gh RPM, including when present on both sides. Both R29
  confirming boots require the pinned gh version in the Control result.
  C6 still observes the closed first-use gate before the synthetic list
  is installed. [18c-b handoff](../18c-b-chrome-image/PROGRESS.md#for-linux-aresoss-release-brief)
- **B329 · `b720da42`.** Checks the 37 new files in
  `/usr/share/themes/AresOS/labwc/`, the 36 native look pack frame cells,
  their directories and the expanded look manifest. Compares both
  complete inventories with the image-check pins. The B329 XML delta
  replaces the theme and switcher rows and adds `A-S-Tab` and three
  mouse rows. The mouse rows retain `<default />` first, disable both
  TitleBar scroll directions and clear the Left, Right and Middle Root
  presses. The diff compares exact XML bytes and keeps the Crown pin.
  The guest uses AresOS on both R29 boots and Ares-Crown on both R28 boots.
  [B329 handoff](../329-window-frame/PROGRESS.md#for-linux-aresos) ·
  [Hosted build 44942183654](https://github.com/Ares-Empire/AresOS/actions/runs/44942183654)
- **B330 · `a7fb7cfe`.** Checks the hidden
  `org.prismlauncher.PrismLauncher.desktop` entry and the Prism scheme
  default in `aresos-mimeapps.list` against the source files. The
  classifier has no MIME cache exception for B330. The two R29 guest
  boots query the scheme as the daily account with the AresOS session
  environment. Live Microsoft sign-in is open. [B330 report](../330-prism-handler/REPORT.md) ·
  [Hosted build 44938296580](https://github.com/Ares-Empire/AresOS/actions/runs/44938296580)
- **Mod · `4dd5288b`, `92cf365a`, `17211fb1`.** 327 adds home
  onboarding, Live protection, menu access, New home and Terminal artwork.
  328a keeps the pointer in the active world and prevents clicks reaching
  apps beneath it. 328 adds click-to-look and edge-turn prototypes. The
  image carries these through the existing jar and its records. The
  desktop lock still has its previous jar pin. Renew only that pin when
  two clean hosted builds reproduce the final cut's jar. B332, B334 and
  the intervening brief and status commits have no mounted image delta.
  The 18c-b static CI hostname and B329's frame harness are test inputs.

The context guard now checks ordinary untracked files, Git-ignored files
and tracked edits anywhere under the local `os/` context, including
staged edits. It honors literal root exclusions from `os/.containerignore`.
Fixtures cover copied files with names containing spaces, exclusions,
nested look-alike paths and an ignored file outside `os/`. The classifier
also exercises reordered XML, missing and wrong-mode frame files, an
unhidden Prism entry, a wrong default and a cache change, a forged CRX
signature, a wrong Chrome link, vendor drift, preplanted guest state, and
changed gh bytes and extra RPM payload.

### Summary for the owner

- Chrome shows the AresOS extension's A button and a managed-browser notice.
  Chrome tools stay off until the owner writes the never-list.
- Windows use the new pixel frame. Shift+Alt+Tab cycles backward, and
  scrolling on the title bar no longer shades or unshades a window.
- The browser can send Prism's Microsoft sign-in callback to Prism Launcher.

### Historical baseline and next cut

Downloaded the receipt artifact from run 45073317069 and compared its 73
input hashes against Git blobs at `1ac63562` and at merge `a78a6574`.
All 73 matched at both commits. The merge by itself changed zero
baseline-bound inputs. This slice changes `os/ci/release29_probes.py`,
`os/ci/release29_walk.py` and the local receipt
`os/manifest/ci/331/host-walk.json`, which the hosted baseline also binds.
**The lead must rerun the historical baseline preflight before the private
upload.** [Run 45073317069](https://github.com/Ares-Empire/AresOS/actions/runs/45073317069)

The final cut, Deskflow decision, reproducible jar evidence, hosted checks
and dry run remain open. Live OAuth and the owner's world and hardware
checks remain open. The existing Alt+Tab then Escape issue persists in
both frame configurations. Switching away and back restores keys to the
world. This slice used zero dispatches and zero uploads.


### Verified locally

Ran `python3 -m unittest discover -s os/tests -p <module>.py` from the
repository root, one module at a time, with `TMPDIR` in `.work/tmp` and
`PYTHONDONTWRITEBYTECODE=1`. The final results total 712 tests over
31 modules, including the separately listed filters.

| Module | Result |
| --- | --- |
| `test_release29.py` | `Ran 35 tests in 59.128s`, `OK` |
| `test_release28.py` | `Ran 94 tests in 63.927s`, `OK` |
| `test_release27.py` | `Ran 41 tests in 7.029s`, `OK` |
| `test_owner_walk.py` | `Ran 40 tests in 622.476s`, `OK` |
| `test_release29_rehearsal.py` | `Ran 26 tests in 32.418s`, `OK` |
| `test_release29_workflow.py` | `Ran 15 tests in 0.131s`, `OK` |
| `test_checkout_sources.py` | `Ran 10 tests in 1.064s`, `OK` |
| `test_release28_rehearsal.py` | `Ran 44 tests in 34.731s`, `OK` |
| `test_two_disk_vm.py` | `Ran 32 tests in 0.177s`, `OK` |
| `test_rehearsal_auth.py` | `Ran 9 tests in 0.093s`, `OK` |
| `test_installer_webui.py` | `Ran 9 tests in 0.004s`, `OK` |
| `test_owner_media.py` | `Ran 6 tests in 0.195s`, `OK` |
| `test_ci_api_permissions.py` | `Ran 4 tests in 4.101s`, `OK` |
| `test_tools_local_wiring.py` | `Ran 42 tests in 57.467s`, `OK` |
| `test_build_tools.py` | `Ran 6 tests in 0.139s`, `OK` |
| `test_rehearsal_budget.py` | `Ran 6 tests in 0.084s`, `OK` |
| `test_owner_staged_release.py` | `Ran 7 tests in 0.059s`, `OK` |
| `test_ci_step_environment.py` | `Ran 4 tests in 20.641s`, `OK` |
| `test_owner_capabilities.py` | `Ran 6 tests in 0.177s`, `OK` |
| `test_owner_devices_native.py` | `Ran 14 tests in 1.779s`, `OK` |
| `test_owner_counter_flush.py` | `Ran 7 tests in 0.051s`, `OK` |
| `test_owner_reset.py` | `Ran 5 tests in 0.013s`, `OK` |
| `test_stock_image.py` | `Ran 29 tests in 0.118s`, `OK` |
| `test_aresos_labwc_rc.py` | `Ran 2 tests in 0.005s`, `OK` |
| `test_aresos_labwc_theme.py` | `Ran 3 tests in 0.093s`, `OK` |
| `test_aresos_look_pack.py` | `Ran 1 test in 0.098s`, `OK` |
| `test_aresos_shell_discovery.py` | `Ran 37 tests in 0.114s`, `OK` |
| `test_everyday_account.py` | `Ran 36 tests in 0.113s`, `OK` |
| `test_control_vm.py` | `Ran 103 tests in 2.705s`, `OK` |
| `test_control_image.py` with `-k InstallMapTest -k ChromeImageTest -k ChromePrivateScanTest -k GhImageTest` | `Ran 38 tests in 2.555s`, `OK` |
| `test_ways_back_model.py` with `-k test_hosted_checks_explore_the_slice_and_a_parallel_job_the_full_model_when_selected` | `Ran 1 test in 0.042s`, `OK` |

The first merged-profile run found that its R28 fixture omitted the
existing polkit action directories and that its stale labwc test was
reading the patched fixture hash. Corrected the fixture to include the
base policy on both sides and read the unpatched lock from Git. The final
fixture run printed `IMAGE_DIFF_PASSED` for 160, 160, 157 and 162 changed
paths. The historical walk printed `PASS historical R29 baseline through
confirmed R28 with tools v5`. The R29 rehearsal printed the three
Chrome first-use and reboot PASS markers.

`python3 reviews/331-release-29/walk-host.py` printed
`PASS package 331 synthetic baseline and candidate host walk with 319 sources`.
All 319 rows matched the raw checkout SHA-256 and Git checkout replay.
The diagnostics retain 38 passing observations and 15 refusals. The
pending table has 24 changed rows and zero removals. The branch's source
guard passed on the exact main merge base after 54 generated Python
cache files were moved aside to `.work/331-context-cache/`.

`python3 -B os/ci/release29_walk.py check-receipt .work/331-baseline/release-29-baseline.json`
exited 1 with `STOP: rerun the historical R29 baseline preflight on the current inputs`.
The incoming B334 design note has a whitespace-only line. The post-merge
slice passed `git diff --check a78a6574`. The cap file matches
`1ac63562` byte for byte. There are no files over 500 MB in `.work/`.

## Late-package slice reviewed 2026-11-23 (the lead)

- **REVIEW-12** (fresh Codex `gpt-6.2-sol` high, at `0f8b6870`): SAFE. 18c-b, B329, B330 and the mod changes of 327, 328a and 328 are classified.
- **Waiting for the cut:** B321 (Deskflow (c)) under item 6's four conditions, and any later merges such as B334a (bench) and further mod changes. Then the cut slice, the resolve, the dry run, the rerun of the baseline preflight (3 of its 73 inputs changed in this slice), and the publish gate.
- **Chrome 28 and 28a (linux-tools, PR72 and PR116):** they may ride R29 if both are on main by end of Wednesday 25 Nov (the lead, 2026-11-23; the owner wants the Chrome tools improved before R29). They are control/ code only, and CONTROL_CHROME_BUILD changes; the gate stays closed. linux-tools hands over the image differences, any new Control checks, any release gate in their own handoffs, and an owner-summary line. If they miss Wednesday, they wait for R30.
- **B334a, the bench (PR168, `7e161ebc`), merged 2026-11-23:** it changes os-image.yml, check-build.sh, .containerignore and pending-rebind.json. B331's next main merge resolves the os-image.yml conflicts and keeps both sides' pending notes. Bench refuses ledger-managed refs (taken from rehearsal-packages.json). A stray bench run on pkg/331-release-29 would be counted as rejected and charged; deleting one is the lead's decision.
- **B321's os/ read 1 (2026-11-23):** FINDINGS, in `B321-LEAD-READ-1.md` (a Codex Sol read for the lead, at `9b01df80`). linux-desktop fixes items 1, 2, 4 and 5 and makes the resolve prove a stable `updates` source. For B331's cut slice (item 3): the Deskflow and libportal inventory, the desktop-entry exception, the merged rc.xml pin, source bindings for `os/input-portal/`, `os/manifest/input-portal.sha256` and `os/deskflow-rpm.sh`, the host-receipt rows for `os/ci/toolchain.json` and rc.xml, and a fresh baseline preflight. B321 stays off main until stable.
- **28a renames Chrome tools (linux-tools, 2026-11-23):** `take_tab` becomes `take`, and the tabs and read replies change shape. If 28a rides R29, the late-package slice updates C6's first-use refusal set in `release29_probes.py`, `release29_walk.py` and their tests from linux-tools' old-to-new map. The Control check names and PASS lines stay the same.
- **28a's tool map, main to 28a (linux-tools, 2026-11-23; the chrome_ prefix dropped):**
  - take_tab becomes take (it takes the `seen` token from tabs); release_tab becomes release; close_tab becomes close; navigate becomes go;
  - downloads, bookmarks and history become library with `kind`;
  - click, fill, fill_form, select, check, press, scroll, dialog and wait become do (steps; wait becomes `until`);
  - find and read_form become read (`find`, `ref`, `full`); show is new;
  - unchanged: tabs, read, open, drop, operation_status, notices, notice_ack, upload, submit, submit_trusted, read_typed_fields and prepare_read_typed_fields.
  - Replies: tabs gives `seen`, `total` and a rendered list (no `data.items`); read gives the outline (no `untrusted_content.tree`).
  - C6's first-use refusal set is tabs, read, open and take, with the exact `chrome_settings_unavailable` and zero page-server arrivals; the PASS names are unchanged. The lead's read of 28a's os/ part: clean (chrome_actions.py, sessions.py, test_control_vm.py).
- **B321's os/ read 2 (2026-11-23): CLEAN at `52c99893`** (`B321-LEAD-READ-2.md`). B321 merges after two dispatches on its final head: `check_build=resolve-deskflow-stable` for the stable `updates` receipt, and `check_build=deskflow` for the VM that gives the corrected portal binary (`29e4b8ff`) its hosted relogin proof (corrected by read 3, 2026-11-29). Any later os/ change comes back to the lead.
- **Chrome profile lock and the guest hostname (linux-tools, 2026-11-23):** a guest without a static hostname gets renamed by NetworkManager after boot. Chrome's profile lock then names the old host, and every later Chrome start fails ("profile in use … on another computer"). The CI overlay fix (`8f3053a1`, NetworkManager `hostname-mode=none`) doesn't reach R29's rehearsal, which installs the real images. **For the cut slice:** the baseline leg sets a static hostname in the guest (as the owner's laptop has /etc/hostname) before any Chrome start, with a probe that the name is unchanged across reboots. This keeps the Chrome checks on both R29 boots and after `previous`/`forward` from flaking.
  - linux-tools confirms that 18c-b's checks read no hostname (C7 matches journal lines by unit and process; the C11 records name no host). Set the name at runtime in the guest (`hostnamectl set-hostname`, or a real file written outside any build RUN step) before Chrome first runs in that boot.
- **Chrome 28 and 28a merged on main (2026-11-23):** 28 is `11d22cd4` (PR72), 28a is `db7ad4bf` (PR116). linux-tools' handoff for the late-package slice:
  - **Control's installed code:** under `/usr/libexec/aresos-control/aresos_control/chrome/`, 28's view modules (view, nodes, references, address) and 28a's tool list and adapter (open, go, read, do, take, release, close, show, library and upload; submit and submit_trusted unchanged). The generated catalogue and MCP instructions change with them. `control/settings/ask-rules.json` is byte-identical.
  - **Extension bundle:** under `/usr/share/aresos/chrome/`, new extension code (reader.js, background.js). So CONTROL_CHROME_BUILD, control.json's `chrome_build` and `chrome_extension`, and the per-build extension ID change.
  - **Ledger:** the release's `record_build.py add` row is for the new CONTROL_CHROME_BUILD.
  - **Not shipped:** os/ changes are CI only (the overlay's NetworkManager drop-in, os/ci/control, os/tests).
  - **Checks:** no new Control check or guest probe, and the PASS names are unchanged. C6's first-use refusal set is tabs, read, open and take. C8 is stricter, but the rehearsal doesn't run it.
  - **Gates:** neither package gates the release beyond the owner's live sitting (C8 before his never-list). 28b isn't in R29.
  - **Owner-summary line:** "Chrome: Claude's Chrome tools get faster and leaner. Pages come as a compact outline with short references, and one call can do several steps and report only what changed. They stay off until you write your never-list in a short sitting with Claude."
  - **Known CI flakes:** C11's GitHub rate limit (control pass only; retry in R30), and board T527 (prism_failed once in control-ordinary).

## Done · step 6b · 2026-11-26

- Merged main through `9b07a957` and kept R29's guarded workflow modes
  alongside B334a's bench. The bench reads the shared release ledger and
  refuses managed refs before tools or image work. Kept both parents' pending
  notes and recomputed the file hashes. Cherry-picked the
  [T527 investigation](T527-PRISM-CHECK.md) from `4d3d375d`.
- Bound Chrome 28 (`11d22cd4`) and 28a (`db7ad4bf`) in the R29 image
  comparison. It requires the exact installed Python modules, regenerated
  catalogue, MCP instructions and CLI help, the reviewed
  `CONTROL_CHROME_BUILD`, and the CRX payload and manifests with one
  per-build extension ID. The install-map and bundle checks verify the
  image bytes and metadata. The comparison also checks
  `control/settings/ask-rules.json` against the pre-28 source byte for byte.
- B334a and B334b add no installed image paths. The source tests account for
  the separate bench layer, the release context exclusions and the release
  build's cleanup of its staging directory. The context guard accepts the
  exact new bench test exclusion and still catches neighbouring paths.
- C6 now checks `tabs`, `read`, `open` and `take`. The deployment receipt
  records all four `chrome_settings_unavailable` replies and zero page
  requests. The three Chrome PASS names stay the same.
- The guest sets `aresos-rehearsal` at the first authenticated installed
  stock boot, before enabling the network or opening Chrome. Each later
  boot reads `/etc/hostname` and checks its static and transient names,
  including the first R29 boot, the return to R28 and the forward boot.
  A mismatch stops the walk before any hostname repair.
- On unexpected desktop recovery, the walk retains bounded `explain`,
  `desktop.log`, current-boot daily-user journal and Prism log output
  before stopping. The recovery decision remains with the lead. The
  Control check saves the first `prism_failed` explanation in its ordinary
  evidence and keeps its existing verdict.

**Owner summary.** Chrome: Claude's Chrome tools get faster and leaner. Pages come as a compact outline with short references, and one call can do several steps and report only what changed. They stay off until you write your never-list in a short sitting with Claude.

### Historical baseline

Compared the 73 input hashes from run 45073317069 at `1ac63562` with the
recorded Git checkout and this slice. Six bound paths changed.

- `.github/workflows/os-image.yml`
- `os/ci/owner_vm.py`
- `os/ci/release28_walk.py`
- `os/ci/release29_probes.py`
- `os/ci/release29_walk.py`
- `os/manifest/ci/331/host-walk.json`

The lead needs a fresh historical baseline preflight on the final cut before
private upload. [Run 45073317069](https://github.com/Ares-Empire/AresOS/actions/runs/45073317069)

### Verified locally

Ran `python3 -m unittest discover -s os/tests -p <module>.py` from the
repository root, one affected module at a time, with temporary files under
`.work/331-step6b/tmp` and bytecode writes disabled. The latest runs total
667 passing tests across 30 modules.

| Module | Result |
| --- | --- |
| `test_bench_dispatch.py` | `Ran 7 tests in 0.246s`, `OK` |
| `test_bench_evidence.py` | `Ran 7 tests in 0.036s`, `OK` |
| `test_bench_release_layers.py` | `Ran 3 tests in 0.169s`, `OK` |
| `test_bench_script.py` | `Ran 3 tests in 0.027s`, `OK` |
| `test_build_tools.py` | `Ran 6 tests in 0.160s`, `OK` |
| `test_checkout_sources.py` | `Ran 10 tests in 1.115s`, `OK` |
| `test_ci_api_permissions.py` | `Ran 4 tests in 5.038s`, `OK` |
| `test_ci_step_environment.py` | `Ran 4 tests in 25.666s`, `OK` |
| `test_control_image.py` with `-k InstallMapTest -k ChromeImageTest -k ChromePrivateScanTest -k GhImageTest` | `Ran 38 tests in 2.689s`, `OK` |
| `test_control_vm.py` | `Ran 110 tests in 3.206s`, `OK` |
| `test_installer_webui.py` | `Ran 9 tests in 0.005s`, `OK` |
| `test_owner_capabilities.py` | `Ran 6 tests in 0.183s`, `OK` |
| `test_owner_counter_flush.py` | `Ran 7 tests in 0.053s`, `OK` |
| `test_owner_devices_native.py` | `Ran 14 tests in 2.125s`, `OK` |
| `test_owner_media.py` | `Ran 6 tests in 0.384s`, `OK` |
| `test_owner_reset.py` | `Ran 5 tests in 0.015s`, `OK` |
| `test_owner_staged_release.py` | `Ran 7 tests in 0.067s`, `OK` |
| `test_owner_walk.py` | `Ran 40 tests in 638.806s`, `OK` |
| `test_rehearsal_auth.py` | `Ran 9 tests in 0.189s`, `OK` |
| `test_rehearsal_budget.py` | `Ran 6 tests in 0.128s`, `OK` |
| `test_release27.py` | `Ran 41 tests in 6.891s`, `OK` |
| `test_release28.py` | `Ran 94 tests in 65.896s`, `OK` |
| `test_release28_rehearsal.py` | `Ran 44 tests in 36.492s`, `OK` |
| `test_release29.py` | `Ran 39 tests in 65.784s`, `OK` |
| `test_release29_rehearsal.py` | `Ran 29 tests in 41.428s`, `OK` |
| `test_release29_workflow.py` | `Ran 15 tests in 0.136s`, `OK` |
| `test_stock_image.py` | `Ran 29 tests in 0.165s`, `OK` |
| `test_tools_local_wiring.py` | `Ran 42 tests in 58.741s`, `OK` |
| `test_two_disk_vm.py` | `Ran 32 tests in 0.193s`, `OK` |
| `test_ways_back_model.py` with `-k test_hosted_checks_explore_the_slice_and_a_parallel_job_the_full_model_when_selected` | `Ran 1 test in 0.043s`, `OK` |

The first image-profile run after the merge exposed the unrecognised B334a
ignore pattern. The first combined run exposed a misplaced assertion in the
new bench fixture. The final image-profile run passed and printed
`IMAGE_DIFF_PASSED` for 182, 182, 179 and 184 paths. The historical model
printed `PASS historical R29 baseline through confirmed R28 with tools v5`.
The R29 rehearsal model printed `CONTROL_CHROME_FILES_PASS`,
`CONTROL_CHROME_SITES_FIRST_USE_PASS` and `CONTROL_CHROME_SITES_REBOOT_PASS`.

`python3 reviews/331-release-29/walk-host.py` printed
`PASS package 331 synthetic baseline and candidate host walk with 319 sources`.
The source rows match the raw checkout and Git checkout replay. The
[fixture diagnostics](diagnostics/step4-probes.json) retain 47 passing
observations and 20 refusals. Recomputing pending bindings found 24 changed
rows and zero removals. The R29 source guard passed against main at
`9b07a957`. The rehearsal cap and dispatch ledger compare byte for byte
with the pre-slice branch.

`python3 -B os/ci/release29_walk.py check-receipt .work/331-baseline/release-29-baseline.json`
exited 1 with `STOP: rerun the historical R29 baseline preflight on the current inputs`.

### Limits

The local tests use fixtures. The signed image comparison, hostname
persistence through real VM boots, and Prism failure capture in a hosted
guest still need hosted proof. B321 and the remaining cut changes are
scheduled at the cut. This slice used zero dispatches and zero uploads.
There are no files over 500 MB in `.work/`.

## Done · step 6b fix · 2026-11-26

For REVIEW-13 finding 1, the R29 walk checks desktop health immediately
before rebooting into `previous` and on the forward boot just before the
game-scope probe. That probe deliberately kills its JVM and already checks
the resulting recovery.
At either new checkpoint, unexpected recovery saves bounded `explain`,
`desktop.log`, the current-boot daily-user journal and the Prism log before
stopping without a retry. The fixtures check the order and cover both
`prism_failed` and `jvm_failed`.

The refreshed local host receipt binds the walk and test changes. The two
historical baseline inputs changed again since `f93fe4de` are
`os/ci/release29_walk.py` and `os/manifest/ci/331/host-walk.json`. The same
six paths still differ from run 45073317069. Running
`python3 -B os/ci/release29_walk.py check-receipt .work/331-baseline/release-29-baseline.json`
exited 1 with `STOP: rerun the historical R29 baseline preflight on the current inputs`.

Ran `python3 -m unittest discover -s os/tests -p <module>.py` from the repo
root, one module at a time, with temporary files under `.work/331-step6b-fix/tmp`.

| Module | Result |
| --- | --- |
| `test_release29.py` | `Ran 39 tests in 69.620s`, `OK` |
| `test_release29_rehearsal.py` | `Ran 29 tests in 42.565s`, `OK` after correcting the test's evidence lookup |
| `test_release29_workflow.py` | `Ran 15 tests in 0.134s`, `OK` |
| `test_owner_walk.py` | `Ran 40 tests in 619.480s`, `OK` |

`python3 reviews/331-release-29/walk-host.py` printed
`PASS package 331 synthetic baseline and candidate host walk with 319 sources`.
All 319 hashes matched the raw files and Git checkout replay. The two new
status records appear in the [fixture diagnostics](diagnostics/step4-probes.json).
Real-boot proof remains with the hosted rehearsal. There are no files over
500 MB in `.work/`.

## Live ISO requalified 2026-11-26

The R29 baseline preflight at `5fd70c8c` stopped in **Inspect the exact
pinned live ISO** with `Official checksum changed: STOP`. Bazzite replaced
`bazzite-nvidia-open-stable-live-amd64.iso` on 2026-11-25 at 16:56 GMT.
[Run 45882047120](https://github.com/Ares-Empire/AresOS/actions/runs/45882047120)

The first download with `curl --continue-at -` matched Bazzite's
`Content-Length` of **9102135296 bytes** and SHA-256
`062c93ac13838557e9e8cdff01940aa4a65186049ae6f0179cf5111411fa1396`.
The legacy publisher checksum also matched its existing pin.
[Live publisher checksum](https://download.bazzite.gg/bazzite-nvidia-open-stable-live-amd64.iso-CHECKSUM)
[Legacy publisher checksum](https://download.bazzite.gg/bazzite-nvidia-open-stable-amd64.iso-CHECKSUM)

`7z x -so -tIso` extracted `LiveOS/squashfs.img` from the verified ISO.
`unsquashfs -p 1 -strict-errors -cat` read
`var/lib/containers/storage/overlay-images/images.json` from that
SquashFS 4.0 image in user space. The following is the output of
`stock_image.embedded_rows`. `stock_image.check_embedded` accepted it
against the refreshed pin.

```json
[
  {
    "names": ["ghcr.io/ublue-os/bazzite-nvidia-open:stable"],
    "digest": "sha256:98a6a6a31670cbfa005866c6d6de2e768409dd7cb9db25f324b20cc55294fb89"
  }
]
```

The stock image fixture now uses fields from the observed index.

**Lead correction (2026-11-26):** this step first also added the live
ISO's checksum to `docs/INSTALL-REFERENCE.md` and loosened
`test_owner_equality.py` to allow it, following the lead's prompt, which
pointed at R28's older requalification (3ae3716a). Since R28 (6ae4da41)
the live ISO is rehearsal-only and must stay out of the owner's guide,
reference and card, which
`test_rehearsal_iso_is_absent_from_the_owner_route_and_the_install_hold_precedes_the_erase`
enforces. The lead restored both files to their `5fd70c8c` bytes, set
their pending and host-receipt hashes back, and reran
`rebind.py pending` (unchanged), `test_owner_equality.py` and
`test_stock_image.py` (both `OK`). All 319 host-receipt hashes match
the checkout. A requalification changes only
`os/manifest/installer-isos.json`, its stock fixture and the bindings.

### Baseline inputs

Two of the 73 input hashes changed from `5fd70c8c`.

- `os/manifest/installer-isos.json`
- `os/manifest/ci/331/host-walk.json`

`python3 reviews/27-first-update-release/rebind.py pending` reported
`pending: 25 bound files differ from the active bindings, 0 removed`.
`python3 reviews/331-release-29/walk-host.py` printed
`PASS package 331 synthetic baseline and candidate host walk with 319 sources`.
All 319 hashes matched the raw checkout and Git checkout replay. The earlier
baseline receipt was refused with
`STOP: rerun the historical R29 baseline preflight on the current inputs`.

### Local verification

Ran `python3 -m unittest discover -s os/tests -p <module>.py` from the repo
root, one module at a time. Temporary files were under `.work/` and
Python bytecode writes were disabled.
All 278 tests across 11 modules passed.

| Module | Result |
| --- | --- |
| `test_stock_image.py` | `Ran 29 tests in 0.136s`, `OK` |
| `test_installer_download.py` | `Ran 12 tests in 0.320s`, `OK` |
| `test_installer_webui.py` | `Ran 9 tests in 0.005s`, `OK` |
| `test_two_disk_vm.py` | `Ran 32 tests in 0.183s`, `OK` |
| `test_checkout_sources.py` | `Ran 10 tests in 1.058s`, `OK` |
| `test_owner_equality.py` | `Ran 12 tests in 104.123s`, `OK` |
| `test_owner_path.py` | `Ran 51 tests in 1.752s`, `OK` |
| `test_release29.py` | `Ran 39 tests in 66.675s`, `OK` |
| `test_release29_rehearsal.py` | `Ran 29 tests in 41.674s`, `OK` |
| `test_release29_workflow.py` | `Ran 15 tests in 0.133s`, `OK` |
| `test_owner_walk.py` | `Ran 40 tests in 623.625s`, `OK` |

The served Web UI and historical install and boot still need hosted proof.
This step used zero workflow dispatches. The ISO, the SquashFS and every
other temporary file from this step were removed. There are no files over
500 MB in `.work/`.

## Hosted proof after the ISO requalification (the lead, 2026-11-26)

- **Checks 5:** run 45887122194 at `2dd94cd4` PASSED: the regressions and the full ways-back model.
- **Historical baseline preflight:** run 45891398742 at `2dd94cd4`, attempt 1, PASSED in about 98 minutes with the requalified live ISO (`062c93ac…`, 9102135296 bytes). `python3 os/ci/release29_walk.py check-receipt` on its `release-29-baseline-receipt` printed `PASS recorded historical R29 baseline matches the current inputs`. The receipt artifact expires 2026-12-26 and the evidence artifact (about 22 MB) on 2026-11-29.
- **Ledger:** checks 5 of 5 and release-29-baseline 3 of 3 are spent, within the minute cap of 990. The publish caps stay 0.
- **Next:** this proves everything R29 can test before B321. The cut slice merges main (B333 `4038b149`, B343 `70364fa9` and B321 once Deskflow is stable), which changes bound baseline inputs, so the cut needs one more checks run and one more baseline preflight before the private upload. If Fedora is late, the fallback cut does the same without B321.

## R29 change and test lists (the lead, 2026-11-27)

The owner asked, via mac-capacity, for two lists while R29 waits for Deskflow: `R29-CHANGES.md` (what R29 changes since R28, in plain words, with the R28 try-out findings) and `R29-TEST-LIST.md` (89 tests a fresh session works through on the laptop after install, writing findings only to `~/AresOS-R29-FINDINGS.md`). A Codex Astra writer drafted them in `78be6316`. A read-only Codex Sol review found 19 fixes, and `19d87273` applied them with the lead's four decisions. **At the cut:** update both files for B321 in or out and for the final signed digest and jar pin.

## Done · step 6 cut slice A · 2026-11-29

Draft PR144 started this slice at `e43fb215bc309e272473deddd5cb085bde8251aa`.
`git fetch origin` showed main at the named cut,
`ebc117e8aeb09de1dc6a79eaf5ceadc0a32a4c9e`, with no later commits.
`git merge --no-ff --no-commit ebc117e8` merged it cleanly in
`46fced9ee82ee87af00503164f956004dfb34f5c`. The image profile is in `40ed8056` and the jar pin is in `942cf8ae`.
Both parents' pending notes
are present. Replaying the merge's 319 existing host hashes found zero
changes. B321 is off main, awaiting Fedora stable, and the owner chose
the fallback cut.

### Image profile

- **B333 · `4038b149`.** The jar brings back open windows and marks open
  apps in the hotbar. The installed helper implements `aresos-shell/1.3`
  with `apps_state`, `activate_app` and `open_app`. Admission counts
  registered systemd app scopes. The OS lead read the helper delta CLEAN.
  [Hub handoff](../../docs/HUB-HANDOFF.md#resume-here) ·
  [B333 OS lead read](B333-LEAD-READ.md) ·
  [Mod proof 45875785253 on `ef2a77da`](https://github.com/Ares-Empire/AresOS/actions/runs/45875785253)
- **B343 · `70364fa9`.** The jar lets Up and Down tilt the view in edge
  look. The helper's `ADMISSION_SCOPE_TIMEOUT` limits the scope listing
  to one second for launch admission. The watcher and startup
  reconciliation keep their five-second timeout. The OS lead read the
  delta CLEAN at `d308bde6`.
  [Hub handoff](../../docs/HUB-HANDOFF.md#resume-here) ·
  [B343 review](../343-edge-tilt/REVIEW-1.md) ·
  [Mod proof 45883148352 on `a62fde34`](https://github.com/Ares-Empire/AresOS/actions/runs/45883148352) ·
  [Main Mod proof 45884009751 on `70364fa9`](https://github.com/Ares-Empire/AresOS/actions/runs/45884009751)
- **Design note 332 and docs.** `84d7ca4c`, `ae0b7498` and `ebc117e8`
  have no mounted image delta.

Both hub packages affect the installed jar and `/usr/libexec/aresos-shell`
plus the jar's lock and manifest. The labwc bindings, autostart, supervisor
and app listing keep their existing expectations. The classifier compares
the helper's regular-file type, root:root ownership, 0755 mode, empty
xattrs and exact Git bytes with each image's source. The cut helper hashes
to `179a332530bfbf42d181ec428e4b37f406647e7adc93db045fc588d77e077255`.
The image fixture refuses B333-only bytes, a one-byte edit, mode 0744 and
a neighbouring file. Both R29 guest boots read the installed helper's
bytes and metadata. The local walk binds the probe settings and source,
and the stand-in guest retains evidence when different bytes stop the
walk. The existing guest `--list` probe has no protocol pin. The laptop
home and bench fixtures still exercise the supported 1.2 clients. The
laptop test list now checks the cut helper bytes and the two hub changes.

### Jar pin and fallback labwc

`gh run view 45884009751 --json databaseId,headSha,conclusion,status,name,url`
reported the completed Mod run as `success` at
`70364fa9bcf5b591bc23121c640e6f80f43fe643`. Filtering
`gh run view 45884009751 --log` with `grep -E` confirmed both clean builds
printed `BUILD SUCCESSFUL in 1m 45s` and `BUILD SUCCESSFUL in 1m 42s`.
The compare step printed the same SHA-256 for both jars before comparing
the jars byte for byte. `gh run download 45884009751 -D .work/331-cut-a/jar`
and `find .work/331-cut-a/jar -type f -name '*.jar' -exec sha256sum {} +`
confirmed the uploaded jar has that SHA-256 too.

```text
4846c24fbdd5fd69000bd68a4bac26a011aba6e3c6c8f8324852978aba00ab5f
```

`git diff --exit-code 70364fa9 ebc117e8 -- mod` exited 0 with an empty
diff. Only the AresOS jar's SHA-256 changed in `os/minecraft/desktop.lock.json`.
The lock has no source revision field. The built image's `aresos-mod.json`
records the image build revision and both hashes. Its revision remains
tied to the signed release record. The R29 image fixture uses the verified
pin for the jar, lock and manifest and T11 compares all three. The lead's
resolve on the pushed cut will check for `MOD_JAR_PINNED`.

`git diff --exit-code f91aad16 HEAD -- os/labwc/labwc.lock.json os/Containerfile`
exited 0 with an empty diff. R29's release classifier, labwc stage lock,
Containerfile swap and image NEVRA check still expect 311's
`labwc-0.9.6-1.fc44.aresos1.x86_64`.

### Summary for the owner

- **B333.** The hotbar now marks which apps are open and which is in front; a left click on an app brings its window back instead of opening a new one, and a right click opens a new window.
- **B343.** In the edge look prototype, the Up and Down arrows now tilt the view, so you can look back down after looking up; a stalled system can no longer hold up the home for five seconds per app launch.

### Verified locally

Ran `python3 -m unittest discover -s os/tests -p <module>.py` from
the repository root, one module at a time, with `TMPDIR` set to
`.work/331-cut-a/tmp` and bytecode writes disabled. All 298 tests
passed.

| Module | Result |
| --- | --- |
| `test_release29.py` | `Ran 40 tests in 72.798s`, `OK` |
| `test_release29_rehearsal.py` | `Ran 29 tests in 40.663s`, `OK` |
| `test_release29_workflow.py` | `Ran 15 tests in 0.141s`, `OK` |
| `test_owner_walk.py` | `Ran 40 tests in 624.802s`, `OK` |
| `test_release28.py` | `Ran 94 tests in 75.646s`, `OK` |
| `test_r29_image.py` | `Ran 10 tests in 0.005s`, `OK` |
| `test_aresos_shell_open_apps.py` | `Ran 27 tests in 3.135s`, `OK` |
| `test_aresos_shell_views.py` | `Ran 35 tests in 1.330s`, `OK` |
| `test_aresos_desktop.py` with `-k ModJarPinTest` | `Ran 7 tests in 1.255s`, `OK` |
| `test_everyday_account.py` with `-k test_app_helper_and_its_apps_run_absolute_commands` | `Ran 1 test in 0.001s`, `OK` |

The R29 image fixtures printed `IMAGE_DIFF_PASSED` for 182, 182, 179
and 184 paths, all explained. The rehearsal fixtures printed
`CONTROL_CHROME_FILES_PASS`, `CONTROL_CHROME_SITES_FIRST_USE_PASS`
and `CONTROL_CHROME_SITES_REBOOT_PASS`.

`python3 -m py_compile os/ci/*.py os/ci/overlay/*.py os/owner-tools/*.py reviews/331-release-29/walk-host.py`
exited 0 with its cache under `.work/331-cut-a/tmp`.
`python3 reviews/331-release-29/walk-host.py` printed
`PASS historical R29 baseline through confirmed R28 with tools v5` and
`PASS package 331 synthetic baseline and candidate host walk with 320 sources`.
All 320 source hashes matched the raw files and Git checkout replay.
The [fixture diagnostics](diagnostics/step4-probes.json) retain 51 passing
observations and 21 refusals. Five existing observations regenerated with
a new synthetic Chrome ID and were otherwise identical. Their earlier
IDs are retained to keep the changes focused on the helper.

Both pending recomputations reported
`pending: 25 bound files differ from the active bindings, 0 removed`.

```sh
python3 reviews/27-first-update-release/rebind.py pending '331 step 6 cut slice A: merge main through ebc117e8 with B333 and B343.'
python3 reviews/27-first-update-release/rebind.py pending '331 step 6 cut slice A: bind the B333 and B343 helper checks and refresh the R29 host walk.'
```

`git diff --check 46fced9e HEAD` passed for the slice edits. The merged
B333 analysis already contains whitespace-only lines. The cap file
matched the starting branch byte for byte. The R29 source guard passed
with only the AresOS jar SHA-256 differing from main after five old
Python cache files were moved to `.work/331-cut-a/context-cache/`.
There are no files over 500 MB in `.work/`.

### Historical baseline

`gh run download 45891398742 -n release-29-baseline-receipt -D .work/331-cut-a/previous-baseline`
downloaded the last passing receipt. Three of its 73 inputs now differ.

- `os/ci/release29_probes.py`
- `os/ci/release29_walk.py`
- `os/manifest/ci/331/host-walk.json`

Both checks below exited 1 with
`AssertionError: STOP: rerun the historical R29 baseline preflight on the current inputs`.

```sh
python3 -B os/ci/release29_walk.py check-receipt .work/331-baseline/release-29-baseline.json
python3 -B os/ci/release29_walk.py check-receipt .work/331-cut-a/previous-baseline/release-29-baseline.json
```

### Left in order

1. Include B321 in its own later slice only if it lands before hosted
   checks and all four cut conditions hold. These are the final reviewed
   handoff with the OS lead's clean read, a green VM run on the final
   B321 head, the reviewed NEVRA and SHA-256 resolved from Fedora stable
   updates, and VM unplug/replug evidence or the separately approved
   laptop proof. Otherwise proceed with the fallback cut.
2. The lead raises the reviewed checks, baseline and build allowances.
3. Run hosted cut checks, including the full ways-back model.
4. Rerun the historical baseline preflight and verify its new receipt.
5. Resolve on the cut head and check `MOD_JAR_PINNED`.
6. Dry-run the image and review the image diff and gate evidence.
7. The lead reviews and opens the publish gate for the single private upload.

### Limits

- B333 counts scopes after they register. A burst can briefly exceed
  the cap. Since B343, a stalled listing can hold the helper loop for
  up to one second per launch.
- With B343 a listing slower than one second refuses the view launch with
  `journal_full`. The desktop launch still goes ahead. A retry works
  after the listing recovers.
- Hosted image and real-boot proof, the signed digest and live checks for
  the owner remain open. This slice used zero workflow dispatches.

## Cut allowances and B321 read 3 (the lead, 2026-11-29)

- **The owner's decision (via mac-capacity, 2026-11-29):** R29 doesn't wait for Deskflow. B321 rides only if all four cut conditions hold before the cut's hosted checks are dispatched. Otherwise it moves to R30, and R29 keeps the `aresos1` labwc pin that slice A confirmed.
- **Allowances for the cut:** slice A (`46fced9e`..`bf29aadc`) goes to a read-only Astra review. Meanwhile the lead opens resolve 0 → 1, checks 5 → 6, release-29-baseline 3 → 4 and dry-run-29 0 → 2. The minute cap rises from 990 to 1405: 480 minutes spent across 17 branch runs (the guard's GET-only `budget(0)`), plus 120 + 100 + 345 + 180 + 180 reserved. Both publish caps stay 0. Order: resolve on the cut head first, because drift can force pin renewals and a recut; after the review come the checks, the baseline preflight rerun and the dry run.
- **B321 read 3** at `bc4c1034` ([B321-LEAD-READ-3.md](B321-LEAD-READ-3.md)): the clipboard fix 2 delta is clean. Its one finding is that B321 needs two dispatches before merge, and the lead approves the extra one. The stable re-resolve changes no code or lock. linux-desktop merged main `ebc117e8` into B321 as `dbe76a84`. The only aresos-shell change against main is B321's own `ScopeLauncher.unit()` hunk, byte-identical to its earlier diff (checked by the lead). `43582d72` skips the Deskflow window tests where the hosted job has no PySide6 (tests only, a known limit; the image check still requires PySide6).

## Cut slice A reviewed and resolved (the lead, 2026-11-29)

- **REVIEW-15 (Codex gpt-6.2-astra high, read-only at `eca0352b`): SAFE** ([REVIEW-15.md](REVIEW-15.md)). Both parents' pending notes survived, the pending list regenerated byte for byte, and all 320 host-walk hashes matched. The classifier rejects altered helper bytes and metadata, an extra file, a wrong jar and mismatched mod records. Both publish guard modes refuse with the committed caps. The lead applied both nits: the B333 reason now says aresos-shell/1.3 adds `apps_state` and `activate_app` while retaining `open_app`, and on the fallback the test list runs T80 with a strict absence check (`test ! -e` and `test ! -L`) and skips T81–T90. Neither file is a bound path. `rebind.py pending` still reports 25 bound files and 0 removed. Locally `test_release29.py` ran 40 tests, OK, and `walk-host.py` printed `PASS package 331 synthetic baseline and candidate host walk with 320 sources`.
- **Resolve 1 of 1:** [run 46291209977](https://github.com/Ares-Empire/AresOS/actions/runs/46291209977) on `eca0352b` passed. Its evidence `resolve/candidate-packages.lock.json` matches `os/packages.lock.json` exactly: 30 packages with the same NEVRA and SHA-256, none added or missing. The base signature names `ghcr.io/ublue-os/bazzite-nvidia-open@sha256:ed93d2158a1bcba16b226bfb3ab6391446d11466646188c800b982d709435151`, R28's base. Both clean mod builds print `MOD_JAR_REPRODUCIBLE 4846c24f… (pinned: 4846c24f…)`. The informational gh line is `newest=v2.106.0 pinned=gh-2.103.3-1.x86_64`. The pinned RPM still resolves, so the gh pin stays. No pin needs renewing and there is no labwc or wlroots drift. The evidence artifact expires on 2026-12-02.
- **Next on this head:** checks 6, then the baseline preflight rerun (4) and its receipt check, then dry run 1. B321 isn't on main, so this is the R29 cut without Deskflow.


## Done · step 7 wiring · 2026-11-30

Started at `83ce002e` on draft PR144. The wiring is `4bb7a0f8`, the
rebind and host walk refresh `3ad02cd7`. This slice used zero
dispatches and zero uploads. Both publish caps and every other cap in
`os/ci/rehearsal-331-caps.json` are unchanged.

### Why dry run 1 stopped

[Run 46317607463](https://github.com/Ares-Empire/AresOS/actions/runs/46317607463)
on `83ce002e` (`dry_run_29=true`) passed its authorization and stopped
about a minute later at "Require completed R29 workflow wiring"
(`echo 'STOP: R29 workflow wiring is incomplete'; exit 1`). Step 5 left
that placeholder in both `release-29-dry-run` and `release-29` until the
job steps were reviewed, and `os/ci/publish.sh` also stopped R29 before
credentials. Nothing tracked either stop. The dispatch counts:
dry-run-29 is 1 of 2 spent.

### The two jobs

Both jobs mirror R28's `release-28-dry-run` and `release-28`. Steps in
order, the same in both jobs unless the row says otherwise:

| Step | Gate it serves |
| --- | --- |
| Checkout with full history, no stored credentials | The image diff reads main's merge base and R28's source commit |
| Dry run only: Authorize R29 dry-run-29 dispatch (`rehearsal_guard.py ci 180`) | Exact ref, dispatch cap, reviewed limit and the 180-minute reservation. `release-29` keeps its `release-29-authorize` dependency (`ci 185`), which also requires both publish caps |
| Free runner space, install pinned tools, install cosign | R28's tools |
| Verify pinned upstream image | Base signature and the Containerfile's `FROM` |
| Resolve all privileged host tools before credentials | Resolve guard |
| Build with the reviewed check build, run the image checks and both guardian VM passes (`check-build.sh build`, 90 minutes) | Release build kind, `MOD_JAR_PINNED`, on-job image and Control checks, guardian boot 1 (save) and boot 2 (hang) on fresh overlays |
| Require both guardian boot receipts (`release29_gates.py guardian`) | Both `guardian.json` receipts carry the fields `guardian_host.check` writes only after its scenario passed, the recorded stop, a clean power-off and the power-off bound |
| Prove the release excludes the CI layer and keeps both passwords locked | R28's list, plus the CI layer's shadow-path unit and greetd link, the profile probe and R29's NetworkManager hostname drop-in |
| Prepare job-token credentials for release 28 | The scoped job token for the immutable R28 record |
| Verify release 28 and fail closed on the complete image diff (60 minutes) | R28's signature and record hash, the source guard and the complete diff against R28 |
| Remove release 28 credentials (always) | No credential outlives the diff |
| Dry-run the release record and the Chrome shipment on a ledger copy (`release29_gates.py prospective`) | Source trees and a clean checkout at the run SHA, equal Control manifests from the checked and the diffed image, verify_release.py's R29 record rules, `record_build.py add` on a temporary ledger copy requiring this SHA's row with the checked build, and `record_build.py check` with R29 as the active record. A refusal or another commit's row stops the job |
| `release-29` only: Publish the tested private release and sign with GitHub OIDC (`publish.sh`) | The `publish-ci` guard (both caps, no prior attempt), a passed diff, `prospective` again, the immutable `29-<sha>` tag in private GHCR, the keyless signature with `os-image.yml@refs/heads/pkg/331-release-29`, then `release29_gates.py record` |
| Bound evidence (always) | 180 MB |
| Upload | Dry run: `release-29-dry-run-evidence`, 3 days. Release: `os-image-evidence`, 30 days |

- **Permissions.** The dry run has `contents`, `packages` and `actions`
  read. Only `release-29` adds `packages: write` and `id-token: write`.
  No other R29 job has a write permission or a publish step.
- **Selectors.** `release-29`'s `if` now repeats its authorization's
  exact selector before requiring that job's success. Tag refs select no
  R29 job and the two release jobs never run together.
- **Budgets.** The dry run's 180 minutes equal its reservation. The
  release job's 180 minutes plus the authorization's 5 equal publish-29's
  185. The ledger's job bounds equal both timeouts.
- **Record after signing.** `release29_gates.py record` checks the
  publish.sh record against the job's checked evidence, the uploaded
  digest, the signing identity and the job-token read. It adds the
  checked `control.source_revision` and `chrome_build`, the source trees
  and `daily_wheel: true`. It records the shipment with
  `record_build.py add` in `evidence/chrome-builds.json`, with the row
  in `evidence/chrome-shipment.json` for the pinning PR. The test feeds
  that completed record to verify_release.py's R29 route as artifact and
  `29.json`, and the route qualifies it.

### Verified locally

Ran `python3 -m unittest discover -s os/tests -p <module>.py` from the
repository root, one module at a time, with `TMPDIR` in
`.work/331-wiring/tmp` and the bytecode cache under `.work/`. All 440
tests passed. `test_ways_back_probe.py` ran after the rebind and before
the host walk refresh, which changed only the R29 receipt. The other
modules ran on the committed state.

| Module | Result |
| --- | --- |
| `test_release29_workflow.py` | `Ran 31 tests in 2.725s`, `OK` |
| `test_release29.py` | `Ran 40 tests in 70.958s`, `OK` |
| `test_release29_rehearsal.py` | `Ran 29 tests in 40.368s`, `OK` |
| `test_build_tools.py` | `Ran 6 tests in 0.169s`, `OK` |
| `test_checkout_sources.py` | `Ran 10 tests in 1.058s`, `OK` |
| `test_release28.py` | `Ran 94 tests in 71.271s`, `OK` |
| `test_release28_rehearsal.py` | `Ran 44 tests in 34.462s`, `OK` |
| `test_release28_control.py` | `Ran 15 tests in 4.898s`, `OK` |
| `test_release27.py` | `Ran 41 tests in 6.830s`, `OK` |
| `test_ci_api_permissions.py` | `Ran 4 tests in 4.497s`, `OK` |
| `test_ci_step_environment.py` | `Ran 4 tests in 26.887s`, `OK` |
| `test_owner_staged_release.py` | `Ran 7 tests in 0.068s`, `OK` |
| `test_rehearsal_auth.py` | `Ran 9 tests in 0.115s`, `OK` |
| `test_bench_dispatch.py` | `Ran 7 tests in 0.241s`, `OK` |
| `test_tools_local_wiring.py` | `Ran 42 tests in 56.862s`, `OK` |
| `test_ways_back_probe.py` | `Ran 57 tests in 149.723s`, `OK` |

- The new workflow tests check that no placeholder remains, the gate
  order and that a failed gate stops the rest. They check that the dry
  run equals the release job without its publish step, can't publish or
  write, and that only `release-29` publishes, after both cap guards and
  every gate. They also check the budgets, exclusive selectors and tag
  refusal, each step's environment against the scripts it runs, and the
  release build kind for both jobs.
- The ledger tests close each publish cap in turn and require both the
  authorization and publish.sh's own guard to refuse. With both caps
  closed after a spent publish, checks, the rehearsal and a dry run
  still pass and another release dispatch is refused.
- The gate tests use the real HEAD, its real Chrome build hash and the
  real `record_build.py`. They reject a missing or failed guardian
  receipt, the other job's mode, a tag ref, another server, a checkout
  away from the run SHA or with changed image sources, differing
  manifests, another Control revision, an incomplete manifest, a wrong
  build (a ledger refusal), a newer row for another commit with the same
  build, a stopped or incomplete diff, another previous release and
  another base. After signing they reject another identity, digest,
  tag, diff, an extra field, another job-token read and an existing
  shipment ledger. The checkout's ledger stays unchanged in every case.
- publish.sh in a PATH of stand-ins stops before any command for six
  wrong contexts. A refused guard, a stopped diff or a refused
  prospective gate stops it before credentials. With all three passing,
  the next command prepares the credential folder.
- `python3 -m py_compile os/ci/*.py`, `bash -n os/ci/publish.sh`,
  `bash -n` on all 127 workflow shell steps with expressions replaced and
  `git diff --check` passed.
- `test_ways_back_probe.py` first failed twice with `Host walk is stale`
  because the workflow's pending row still held the old hash.
  `python3 reviews/27-first-update-release/rebind.py pending '331 step 7: wire the R29 dry-run and release jobs.'`
  printed `pending: 25 bound files differ from the active bindings, 0 removed`.
  Only the workflow row changed, and the rerun passed.
- `python3 reviews/331-release-29/walk-host.py` printed
  `PASS historical R29 baseline through confirmed R28 with tools v5` and
  `PASS package 331 synthetic baseline and candidate host walk with 320 sources`.
  Only the workflow's hash changed in the receipt. The regenerated
  diagnostics were restored with `git checkout`.
- There are no files over 500 MB in `.work/`.

### Left in order

1. The lead's review of this slice.
2. The lead raises the reviewed checks, baseline and minute allowances.
3. Hosted checks with the full model on the reviewed head.
4. Rerun the historical baseline preflight. The workflow is one of its
   bound inputs. Then verify the new receipt with
   `python3 -B os/ci/release29_walk.py check-receipt <receipt>`.
5. Dry run 2 of 2 on the reviewed head. Review the image diff, both
   guardian receipts, `release-29-prospective.json` and the evidence size.
6. The publish gate: the lead opens both publish caps after review and
   dispatches `release_29=true` once.

### Limits

- All evidence is local. The hosted build, both guardian boots on the
  final image, the R28 job-token read, the image diff and the two R29
  gates first run on real evidence in dry run 2.
- The guardian gate rereads receipts that `check-build.sh` already
  requires to pass. It binds the release to them and doesn't replace
  the boots.
- `record` runs after the upload. If it failed there, the publish step
  would fail after uploading, which counts as an attempt and blocks
  another. `prospective` runs the same ledger add and record checks
  seconds before, on the same commit and ledger.
- The qualifying rehearsal needs the publish run's `os-image-evidence`
  artifact. It is uploaded only within the 180 MB evidence bound and
  kept for 30 days. Dry run 2 shows the size first.
- The new isolation paths assume the current CI overlay. A new overlay
  file still needs its own line, and the complete image diff remains
  the backstop.

## Step 7 wiring reviewed (the lead, 2026-11-30)

- **Hosted results on the cut head `83ce002e`:**
  - Checks 6: [run 46303032193](https://github.com/Ares-Empire/AresOS/actions/runs/46303032193) PASSED, `Ran 2777 tests`, `OK (skipped=24)`, with the full ways-back model.
  - Baseline preflight 4: [run 46306373733](https://github.com/Ares-Empire/AresOS/actions/runs/46306373733) PASSED in about 118 minutes. `check-receipt` printed `PASS recorded historical R29 baseline matches the current inputs`.
  - Dry run 1: [run 46317607463](https://github.com/Ares-Empire/AresOS/actions/runs/46317607463) stopped at the unwired placeholder. The dispatch counts.
- **B321** is off this cut. The cut checks were dispatched at 20:50 CET on 2026-11-29 with Fedora's update still in testing, so under the owner's decision B321 moves to R30.
- **The wiring** (`4bb7a0f8`, `3ad02cd7`, `b4429dfd`, built by a Claude Opus agent) is reviewed SAFE by a read-only Claude Fable agent in [REVIEW-16.md](REVIEW-16.md). The lead takes its NITs and known limits as checks on dry run 2's evidence.
- **Allowances:** checks 6 → 7 and release-29-baseline 4 → 5, because the workflow is a bound baseline input. The minute cap stays 1405, which covers the 678 minutes spent plus 100 + 345 + 180 reserved. Both publish caps stay 0, and dry run 2 of 2 remains. R28's source `7d5fbbf2` is reachable through `origin/pkg/42-release-28`.
- **Known limit for R29:** a supervisor crash mid-logout, after the game closed and before labwc's SIGTERM, leaves the successor in STOPPING 'session' (`aresos-desktop` start(), the `blocked()` branch). The session stays black until the power button or the recovery chord. It is rare and puts no data at risk; the R30 fix is on the board.
- **Next on this head:** checks 7, the baseline preflight rerun 5 with its receipt check, then dry run 2 with REVIEW-16's evidence list.
- **Checks 7** ([run 46323800693](https://github.com/Ares-Empire/AresOS/actions/runs/46323800693) on `d75daf2f`): the full ways-back model passed. The regressions failed on one test of 2,793. `test_aresos_desktop.ModJarPinTest.test_a_release_is_the_default_and_only_the_job_that_cannot_publish_throws_away` still listed only R28's release jobs among the callers of `check-build.sh`. The lead added `release-29` and `release-29-dry-run`, so both build as releases, as R28's do. Locally the test class ran 7 tests, OK, and `walk-host.py` printed PASS with 320 sources. Checks 7 → 8. The minute cap of 1405 still covers the 748 spent plus 100 + 345 + 180 reserved.
- **Checks 8** ([run 46328720082](https://github.com/Ares-Empire/AresOS/actions/runs/46328720082) on `926dc459`) PASSED, with the full model.
- **Baseline preflight 5** ([run 46332468136](https://github.com/Ares-Empire/AresOS/actions/runs/46332468136) on `926dc459`) FAILED on runner timing, not on R29's code. During the stock install, the live ISO guest didn't show `login:` within 360 s (`two_disk_vm.py:179`), and the cleanup's shutdown then timed out. The guest's console shows boot stalled for about 357 s before the first message after the initrd. It reached `localhost-live login:` at 361 s. The same message came at 21.8 s in the passing run 46306373733, with the same `-accel kvm -cpu host`. No R29 change touches the live ISO boot. Checks 8 → 9 and release-29-baseline 5 → 6, because the cap commit is a new head that needs same-head checks before the baseline. The minute cap rises from 1405 to 1480: 852 spent plus 100 + 345 + 180 reserved. Both publish caps stay 0.


## Step 7c: the B367 port

The R29 cut now fetches the signed tool mirror immediately before installing pinned tools in
all ten consumer jobs. The fetch step is byte-for-byte from B367 at `4f0532c2`.
It gets the job token for the five-minute, best-effort artifact lookup. The install step
verifies the three pinned InRelease hashes and uses apt's Ubuntu keyring and hash chain.
The artifact name is
`toolchain-mirror-v2-a6b1d2aa456ec2bb65930b3d60dd42a3b1181731d6f25e705b8f96c98b7a6d4a`.
The ten fetch steps are the entire workflow diff.

- Copied `os/ci/install-tools.sh`, `toolchain_mirror.py`, `toolchain.json` and
  `toolchain-fill.sh` byte for byte from `4f0532c2`. The local tests need
  `toolchain-fill.sh` for the fill, renewal and proof cases with stand-ins.
  The consumer install uses `toolchain_mirror.py` directly.
- Ported `test_toolchain_mirror.py` from the same commit. Its workflow checks
  cover all ten R29 consumers and require the cut to have no fill mode, fill
  job, mirror upload or renewal workflow. It still tests renewal artifacts
  as valid fetch candidates and keeps the standalone fill-script tests.
- Ported B367's API audit, R27 apt-option check and R28 token-scope check.
  R29's release-job test counts the fetch step, checks its scoped token and
  tests the dry-run and publish jobs for step equality after their original
  authorization, publication and evidence differences are accounted for.

### Bindings and allowances

The historical baseline now binds both new scripts, for 75 inputs. The
synthetic host walk passed with 322 sources. Its receipt was regenerated
and all rows match the checkout. The existing probe diagnostics were
restored after the walk because the synthetic Chrome ID varies per run.

`python3 reviews/27-first-update-release/rebind.py pending '331 step 7c: B367 tool mirror port'`
printed `pending: 26 bound files differ from the active bindings, 0 removed`.
An independent check matched all 26 rows. This step added the
`os/tests/test_ci_api_permissions.py` row and refreshed the
`.github/workflows/os-image.yml` and `os/ci/rehearsal-packages.json` rows.
[Pending rebind](../../os/manifest/ci/16/pending-rebind.json)

The final caps commit raises checks from 9 to 11, baseline preflights from
6 to 7, the minute cap from 1,480 to 1,680, and dry runs from 2 to 3 in both
the caps file and the ledger's `initial_dispatch_limits`. Both publish
caps are 0. The guard reads the numeric limits directly. The ledger's
budget note records the lead's reason for the spare dry run. The same
commit carries the generated binding rows for the ledger and the updated
limit assertion.

### Local verification

Each module ran separately with `python3 -B -m unittest discover -s os/tests -p '<module>.py'`
under Python 3.14.8. The module list includes the named checks and the readers located
with `rg -l` across the OS tests.

| Module | Tests | Result |
| --- | ---: | --- |
| `test_toolchain_mirror` | 41 | `OK` |
| `test_release27` | 41 | `OK` |
| `test_release28` | 94 | `OK` |
| `test_release29` | 40 | `OK` |
| `test_release29_workflow` | 31 | `OK` |
| `test_release29_rehearsal` | 29 | `OK` |
| `test_r29_image` | 10 | `OK` |
| `test_ci_api_permissions` | 4 | `OK` |
| `test_aresos_desktop` | 189 | `OK (skipped=1)` |
| `test_aresos_level` | 25 | `OK` |
| `test_bench_dispatch` | 7 | `OK` |
| `test_bench_release_layers` | 3 | `OK` |
| `test_build_tools` | 6 | `OK` |
| `test_checkout_sources` | 10 | `OK` |
| `test_ci_step_environment` | 4 | `OK` |
| `test_installer_webui` | 9 | `OK` |
| `test_owner_capabilities` | 6 | `OK` |
| `test_owner_devices_native` | 14 | `OK` |
| `test_owner_guard` | 12 | `OK` |
| `test_owner_login` | 18 | `OK` |
| `test_owner_staged_release` | 7 | `OK` |
| `test_owner_walk` | 40 | `OK` |
| `test_probe_native` | 4 | `OK` |
| `test_rehearsal_auth` | 9 | `OK` |
| `test_rehearsal_budget` | 6 | `OK` |
| `test_release28_control` | 15 | `OK` |
| `test_release28_rehearsal` | 44 | `OK` |
| `test_release_squash_binding` | 7 | `OK` |
| `test_tools_local_wiring` | 42 | `OK` |
| `test_ways_back_model` | 26 | `OK` |
| `test_ways_back_probe` | 57 | `OK` |
| `test_job_accounting` | 11 | `OK` |
| `test_keyboard_release` | 5 | `OK` |
| `test_organization_budget` | 19 | `OK` |
| `test_owner_step_limits` | 4 | `OK` |
| `test_rehearsal_history` | 9 | `OK` |
| `test_rehearsal_retry` | 7 | `OK` |

Total across 37 modules was 905 tests with 1 skip.

The first `test_ways_back_model` run exhausted the full model at 967,215
states and 26,519,328 edges. It reported one failure in the separate Git
discovery case because its scratch repo lived inside this worktree. Once
that fixture renamed its own `.git`, Git discovered the parent worktree.
The 26-test rerun above set `GIT_CEILING_DIRECTORIES="$TMPDIR"` and used
`ARESOS_MODEL_SCOPE=slice`, the hosted regression setting.

`bash -n` passed for both ported shell scripts and all 137 workflow run
steps with Actions expressions replaced. PyYAML parsed `os-image.yml`.
The four toolchain files match `4f0532c2` byte for byte. Removing the ten
exact fetch steps from the workflow recovered the original workflow bytes.
`git diff --check` and the manual privacy scan of the added lines passed.
There were no files over 500 MB in `.work/`.

Hosted artifact lookup, apt installation and baseline preflight remain for
the lead's hosted runs. The local toolchain tests use stand-ins.
B367b remains a separate follow-up.

## Step 7d: the image-diff rules

Dry run 2 passed both VM runs, then `Classifier29.extra()` reported nine
problems. The new-directory rule expected `session-.scope.d` to be absent in
R28, but both inventories contain it as root:root 0755 with the recovery
drop-in. The account rule expected baked-in `aresos-tools` rows in four files
on each side. In both images, `passwd` and `group` and their backups have
identical bytes and omit the Control rows. Both images ship the same 89-byte
sysusers declaration, and systemd-sysusers creates UID/GID 250 at boot.
[Dry run 2](https://github.com/Ares-Empire/AresOS/actions/runs/46518609072) · [sysusers.d](https://www.freedesktop.org/software/systemd/man/latest/sysusers.d.html)

The diff now requires the existing session drop-in directory to be plain
root:root 0755 on both sides. The guardian drop-in still has its own exact
config rule. Each image must supply the reviewed Control declaration as a
plain root:root 0644 file and have no conflicting sysusers declaration or
`/etc` override. The scanner accepts the literal `u`, `u!`, `g` and `m`
forms in the images and fails closed on syntax it cannot resolve, including
path-based IDs and specifiers in account names or IDs. Every account file and
its backup must either omit the Control row or contain exactly the expected
row, with no other account claiming UID/GID 250. The existing account diff
comparisons retain their rules.

`git show origin/main:os/ci/release_diff.py` at `c9bf0172` showed that
`main` ends at `Classifier28`. It has the historical `control_accounts`
comparison for R28 file changes. Both R29 checks that stopped dry run 2
are specific to the release branch.

The R29 walk's baseline and host-walk path lists and
`os/manifest/ci/16/pending-rebind.json` exclude both edited Python files.
The archived result also lists two unexplained paths under
`var/cache/libdnf5/@commandline-f1fcf1ce45c07955`. Those are separate from
the nine problems covered here.

### Local verification

The full diff fixture passes with the recovery drop-in and no Control
account rows on either side. A second passing fixture uses the exact baked-in
rows and changed shadow creation dates. Refusal cases cover a different
declaration name or ID, conflicting sysusers records, malformed sysusers
syntax, a vendor declaration override, UID/GID collisions including in
backups, wrong or duplicate Control rows, and directory mode or ownership
changes.

Each module ran separately with
`python3 -B -m unittest discover -s os/tests -p '<module>.py'` on Python
3.14.8.

| Module | Tests | Result |
| --- | ---: | --- |
| `test_release29` | 45 | `OK` |
| `test_release29_workflow` | 31 | `OK` |
| `test_release28` | 94 | `OK` |
| `test_aresos_guardian` | 110 | `OK` |
| `test_guardian_vm` | 20 | `OK` |
| `test_release28_control` | 15 | `OK` |

All 315 tests passed across the six modules. The 45-test R29 module passed
again after the final parser checks. Verification used local fixtures and
the archived inventory data. A hosted run remains outstanding.

An isolated Python check read both archived inventories as data. For each
inventory it verified the session directory metadata, matched and parsed all
50 sysusers configs by SHA-256 using the installed copies, and matched the
four readable shipped passwd and group files and backups. None of those
four account files contained a Control row or a collision. The shipped
shadow and gshadow files and backups were unreadable without elevated
permissions, so their contents were verified only through fixtures.
`git diff --check` passed. `.work/` contained no files over 500 MB.

## The runs to dry run 3 (the lead, 2026-11-30 to 2026-12-01)

All on `pkg/331-release-29`. Every install step took `route=mirror` (B367's signed tool mirror, v2 artifact
`toolchain-mirror-v2-a6b1d2aa…`), while snapshot.ubuntu.com was refusing runners.

| Run | Head | Result |
|---|---|---|
| Checks 9, 46336656274 | 94eb5a35 | Passed. |
| Baseline 6, 46340228277 | 94eb5a35 | Passed, receipt PASS. Its install took 26 min on the network route. |
| Checks 10, 46479802112 | 6fbaf0e5 (step 7c) | Passed. |
| Baseline 7, 46486760229 | 6fbaf0e5 | **Failed, transient.** See below. |
| Baseline 8, 46502226331 | 6fbaf0e5 | Passed, receipt `PASS recorded historical R29 baseline matches the current inputs`. |
| Dry run 2, 46518609072 | 6fbaf0e5 | **Failed at the R28 image diff.** The build and both VM passes were fine (step 7d). |
| Checks 11, 46533514875 | 049542f1 (step 7d) | Passed. |
| Dry run 3, 46539124776 | 049542f1 | **Passed** (23:43–00:58 UTC). |

**Baseline 7's failure.** The walk's R27→R28 update failed once at the owner tool's registry check: "Registry login
missing, expired or unreachable". The same job-token login had passed the R13→R27 update minutes before, and
githubstatus showed no Packages incident. Baseline 6 had passed that same update 95 minutes into its walk and 2 hours
into its job, so a lifetime limit is ruled out. Baseline 8 passed on the same head.

**Dry run 3, checked against REVIEW-16:**
1. `image-diff/result.json`: passed, 0 problems, 0 unexplained. It survives `jq -c .` unchanged, with no surrogate
   escapes.
2. The prospective step ended at 00:58:24 UTC, 105 minutes before the 180-minute limit.
3. Permissions as reviewed.
4. **Freeze from the publish dispatch.**
5. `7d5fbbf2` is reachable through `origin/pkg/42-release-28` (`merge-base --is-ancestor`, 2026-12-01).
6. The evidence artifact measures 62,154,949 bytes. It expires 2026-12-04, and it is downloaded to
   `.work/331-dryrun-46539124776/`.
7. As reviewed.
8. Read `expires_at` after publishing.
9. The `Id` in `image-inspect.json` equals the config digest in `image-oci-manifest.json`:
   `sha256:165ef4af98ae9b74db5421bbdf3ff5c3a4544b460ed4496b7b8ffb7a68960b9e`.
10. The gate tests passed in checks 11 on the dispatched head.

`release-29-prospective.json` and `release-29-guardian-receipts.json` show `passed`, and both VM passes print "UEFI VM
checks passed".

**Allowances spent:** checks 11 of 11, baselines 8 of 8, dry runs 3 of 3. Publish caps are still 0.

## Published (the lead, 2026-12-01)

**R29 is published privately and signed.**
- Reference: `ghcr.io/ares-empire/aresos@sha256:c00eda36a96459f8528ea47df9b26c372ca0f23c445a28e2f6b0d3d914949ebb`.
- Tag: `29-6731aafe4ddda2ff8e6a832e7c089517b4d673c6`.
- Source: `6731aafe`.
- Signature: cosign keyless, identity `os-image.yml@refs/heads/pkg/331-release-29`.
- Run: [46579292436](https://github.com/Ares-Empire/AresOS/actions/runs/46579292436), 05:56–06:32 CET.
- Image diff: passed against R28 `aa97b2d5…`; 199 changed paths, all classified.
- Evidence artifact `os-image-evidence`: 62,232,349 bytes, expires 2026-12-31 (REVIEW-16 item 8: 30 days, as asked). A copy is at `.work/331-publish-46579292436/` on the laptop.

**The runs that led to it:**

| Run | Head | Result |
|---|---|---|
| Publish attempt 1, 46550380423 | 5ded2776 | **Failed in its build step.** Maven Central answered 429 to the mod's Gradle resolution. The publish step was skipped, so nothing reached publishing. |
| Spare publish, 7884ca28 | | The ledger's publish-29 1→2 was reviewed by Codex: SAFE. |
| Checks 12, 46552150187 | 7884ca28 | **Failed.** That commit lacked the ledger's rebind row (`test_checkout_sources`, `test_ways_back_probe`). The row was fixed in 6731aafe, and a Codex fix check said SAFE for 6731aafe. |
| Checks 13, 46561208261 | 6731aafe | Passed. |
| Baseline 9, 46567708016 | 6731aafe | Passed, receipt PASS. |
| Publish 2, 46579292436 | 6731aafe | **Passed.** |

**The publish caps are now closed:** `publish_cap` 0 and `publish-29` 0. The ledger keeps the spent dispatches.

## Resume here (for the next session)

The branch is `pkg/331-release-29`, at this commit. Read the lead's notes in `~/AresOS-331-reads/R29-CUT-NOTES.md` (laptop only) for tonight's details. Left, in order, from brief 331's steps:

1. **Step 9, the rest.** Reconcile the Chrome ledger with the artifact and the published commit, using `chrome-shipment.json` and `chrome-builds.json` in the publish evidence. Leave the active pin for step 12.
2. **Step 10.**
   - First the candidate tools and guides: the branch-only payload, the guide edits and the final host receipt. Refresh R29-CHANGES and R29-TEST-LIST for "Deskflow in R30" and the final digest.
   - Then a caps commit for the qualifying rehearsal: `release-29` above 0, one more `checks` (13 of 13 are spent), and minutes (345 plus 100). After any ledger edit, run `rebind.py pending` and `walk-host.py` (the lesson of 2026-12-01).
   - Then `checks_only=true full_model=true`, then `rehearsal=release-29`, on the same head.
3. **Step 11: the final laptop-facing review.** It runs as a **Fable** review, headless on the API credit (`claude-api --bare -p … --model claude-fable-5-2`, read-only tools, `--max-budget-usd`). The owner confirmed December's credit. Tell mac-capacity when it starts and ends, and report `total_cost_usd`.
4. **Step 12:** the pinning PR and `reviews/331-release-29/REPORT.md`. Its known limits include the mid-logout limit T645, and its R30 items are listed in the lead's notes. The owner installs.

**Rules from tonight:**
- Never chain publish retries after a 429; wait 1–2 hours and tell mac-capacity before raising caps.
- A Codex SAFE must cover the exact head published.
- Every fix check comes from the other model family than the code's author.

## Step 9: release record

Commit `9d8aa34c51686b7ef9c5f8e63e3502c146f5298f` copies the signed R29 record and
the single Chrome shipment row from run [46579292436](https://github.com/Ares-Empire/AresOS/actions/runs/46579292436)
on `6731aafe4ddda2ff8e6a832e7c089517b4d673c6`. R28 remains active. The publish
gate tests use a fresh fixture ledger so the real shipment does not alter
their first-shipment and rejection cases.

- The Python preflight passed `release29_gates.check_record` and matched all
  `expected_record` fields. The registry manifest matched the signed digest
  `c00eda36…`, the local manifest matched `0fd61fe0…`, and their config
  descriptors matched at `3c75dc96…`.
- `record_build.py add` with the published commit, build and shipment time
  printed `record_build: recorded` on a temporary ledger.
  `cmp` confirmed byte equality with both published JSON artifacts.
  `python3 -B control/chrome/record_build.py check` passed on R28 and
  `release29_gates.record_check` passed with R29 active in a temporary root.
  `git diff 6731aafe -- control/` showed only the new shipment row.
- `python3 -B reviews/27-first-update-release/rebind.py pending "331 step 9 records the published R29 image and Chrome shipment."`
  reported 26 differing bound files and 0 removed. `python3 -B reviews/331-release-29/walk-host.py`
  passed with 322 sources and reproduced the receipt. The existing diagnostic
  copy was kept after confirming the only difference was a synthetic extension ID.
- Local discovery ran one module at a time with
  `python3 -m unittest discover -s os/tests -p '<module>.py'`.
  `test_checkout_sources` ran 10 tests, `test_ways_back_probe` ran 57, and
  `test_release29_workflow` ran 31. All printed `OK`.
  `python3 -m unittest discover -s control/chrome/ci/records -p 'test_record_build.py'`
  ran 23 tests, `OK`. `git diff --check` passed.

Step 10 prepares the candidate tools and guides and runs the qualifying
rehearsal. Step 12 carries the active pin and owner review.

## Step 10a: candidate payload

Commit `59ba346c08951a2d519867ee30af9da64cc1281f` carries tools version **7**,
fingerprint `4b35243c8390b275fb94a7648d81fecb2078b54213d7e28ebfe7c81def3999c8`.
The published R28 tools are v5. The lead confirmed v7 because the unmerged
package 43 branch already has a distinct v6 bundle (`f66fd694…` at `f86fdd2b`).
The brief lets package 43 renumber when it ships after R29. The executable
tools come from v5.

`release29_walk.announced()` wrote the two history files, the payload's release
record and two checksum manifests, `commands.json`, the branch's active release
pin and lines 1 and 3 of `docs/OWNER-TOOLS.md`. Both release copies match the
committed R29 record byte for byte. Main still pins R28.

Commit `0f67678314d5c978b933b42e0dd5676daba1bdf4` refreshes the pending hashes
and 331 host receipt and moves these test pins:

- `test_owner_update.py` checks current v7 lineage and the complete ordered
  receipt, including R28 as a historical row.
- `test_owner_sources.py` checks the current bundle's version in install,
  receipt and resume assertions. Its older installed bundles stay pinned.
- `test_ways_back_compatibility.py` checks the R29 target, append-only lineage
  and current install and recovery outputs. The staged-state tests also
  reconstruct and verify the exact v5 fingerprint.
- `test_owner_walk.py` takes the R28 fixture's head from the published v5 commit.
- `test_owner_path.py` takes the laptop's R28 reference from its historical
  record, independently of the active pin.

**Baseline limit.** With R27 already staged, the v5 installer refuses with
`Unexpected staged switch` or `Unexpected staged update`. The two staged-state
tests in `test_ways_back_compatibility.py` compare both deployment views, the
installed entry, bundles, journal and records and require zero host mutations.

**Local verification.** `PYTHONPATH=os/ci python3 -B -` called
`announced(record, 7)` against the committed record. `python3 -B
os/owner-tools/bundle.py --refresh` printed the fingerprint above and
`cmp` confirmed an identical binary diff before and after the refresh.
The same inline Python command ran `prepare_candidate()` on both commits.
Its `candidate_equality()` returned `equal=True` without deferral for the
tools tree, active pin and owner-tools guide. Every generated file also matched
the default `announced()` bytes. `git diff --check` passed.

`python3 -B reviews/27-first-update-release/rebind.py pending "331 step 10a
generates the exact R29 candidate tools payload."` reported 34 differing bound
files and 0 removed. `python3 -B reviews/331-release-29/walk-host.py` reported
`PASS package 331 synthetic baseline and candidate host walk with 322 sources`.
The existing synthetic diagnostic copy was retained after checking that the
refresh changed only the generated extension ID.

Local discovery used `python3 -m unittest discover -s os/tests -p '<module>.py'`
one module at a time with a worktree-local `TMPDIR`.

| Module | Result |
| --- | --- |
| test_checkout_sources | 10 tests, OK |
| test_ways_back_probe | 57 tests, OK |
| test_release29_rehearsal | 29 tests, OK |
| test_release29_workflow | 31 tests, OK |
| test_owner_guide_output | 2 tests, OK |
| test_owner_sources | 13 tests, OK |
| test_ways_back_compatibility | 21 tests, OK |
| test_owner_walk | 40 tests, OK |
| test_release28_rehearsal | 44 tests, OK |
| test_owner_path -k historical_results_cannot_be_read_as_current_release_qualification | 1 test, OK |
| test_owner_equality (initial run) | 12 tests, 5 failures |

The initial owner-equality run reported `Old path-to-hash map` for the
signed record's Labwc evidence and four guide failures. The lead confirmed
that the Labwc evidence must retain the published shape. Commit
`c9525cc440548fbbc7083df08bdcea0e000f4362` requires the payload's
`release.json` to equal `os/manifest/releases/29.json` byte for byte before
excluding only its `image_diff` subtree from the hash-manifest test.
The same test still checks every other key and file. `verify_release.py`
requires the candidate record to equal the publish artifact.

The follow-up ran `python3 -B reviews/27-first-update-release/rebind.py pending
"331 step 10a scopes the hash manifest check to preserve the signed R29 record."`
and `python3 -B reviews/331-release-29/walk-host.py`. The rebind reported
34 differing files and 0 removed. The host walk passed with 322 sources.
The synthetic diagnostic copy differed only in an extension ID and was retained.

| Follow-up module | Result |
| --- | --- |
| test_owner_equality -k package_hash_manifests_put_hashes_before_paths | 1 test, OK |
| test_owner_path | 51 tests, 2 failures for the missing v7 folder command and Windows checksum line in `INSTALL.md` |
| test_checkout_sources | 10 tests, OK |
| test_ways_back_probe | 57 tests, OK |
| test_release29_rehearsal | 29 tests, OK |
| test_owner_equality | 12 tests, only the four slice B guide failures below |

**Slice B starts with these four owner-equality failures in `INSTALL.md`:**

1. `test_bootstrap_is_byte_equal_to_the_block_exercised_by_package_14_tamper_tests` rejects the v5 stick bootstrap blocks.
2. `test_every_generated_line_is_quoted_once_byte_equal_and_any_changed_copy_refuses` requires the v7 bootstrap, folder and routine quotes.
3. `test_every_owner_command_equals_the_command_physically_typed_by_ci` is missing the current v7 install command in the guide.
4. `test_reviewed_windows_payload_is_exact_generated_ci_payload` is missing the full v7 fingerprint in the guide.

Rerun the strict owner-equality and owner-path suites with the guide edits.
Slice B also has the emergency guide, the INSTALL-STATUS summary and
signed-update row, the final host receipt, R29-CHANGES and R29-TEST-LIST.
`test_owner_update` remains hosted-only.

## Step 10b: guides and receipt

- `88e032c1ebb2ca78ec9a86e165fe1eb4bb612e7b` moves `INSTALL.md` and
  `EMERGENCY.md` to the exact v7 quotes and signed R29 target. The update,
  forward and recovery routes use the R28 save gate. R28 returns to its
  Minecraft desktop. The guides keep Terminal open through PASS on R28
  and R29. The host walk also binds the changed `INSTALL-REFERENCE.md`
  and `INSTALL-PROCEDURES.md` because those pages carry route instructions.
  `R29-CHANGES.md` and `R29-TEST-LIST.md` record the full signed digest
  and tag, Deskflow's move to R30, and R29's labwc `0.9.6-1.fc44.aresos1`.
- `8caa326912127a672acf767289cc28f431b33de4` refreshes
  `os/manifest/ci/16/pending-rebind.json` and `os/manifest/ci/331/host-walk.json`.
  The synthetic probe refresh changed only the generated Chrome extension
  ID, so the existing diagnostic copy was retained.

The first equality rerun still compared the v7 folder and routine quotes
to the historical R28 caller and rejected the v5 fingerprint in the
package 42 status row. The test now runs the committed R29 candidate
in the caller model. It accepts v5 only in that exact R28 evidence row
and still rejects stale copies elsewhere. Owner path now expects the R28
desktop after `previous`. The R27 console keymap recovery remains available
if a failed update leaves R27 bootable. The first path rerun caught an
omitted return instruction in the Terminal reference. It is restored.

`python3 -B reviews/27-first-update-release/rebind.py pending "331 step 10b binds the R29 candidate guides and exact route checks."`
reported 36 differing bound files and 0 removed.
`python3 -B reviews/331-release-29/walk-host.py` printed
`PASS package 331 synthetic baseline and candidate host walk with 324 sources`.

Local discovery used `python3 -m unittest discover -s os/tests -p '<module>.py'`
one module at a time with a worktree-local `TMPDIR`.

| Module | Result |
| --- | --- |
| test_owner_equality.py | 12 tests, OK after rebind |
| test_owner_path.py | 51 tests, OK |
| test_owner_guide_output.py | 2 tests, OK |
| test_owner_walk.py | 40 tests, OK |
| test_release29_rehearsal.py | 29 tests, OK |
| test_release29_workflow.py | 31 tests, OK |
| test_checkout_sources.py | 10 tests, OK |
| test_ways_back_probe.py | 57 tests, OK |
| test_owner_step_limits.py | 4 tests, OK |
| test_owner_walk.py with `-k Release29BaselineTest` | 2 tests, OK after rebind |

`PYTHONPATH=os/ci python3 -B -` ran `prepare_candidate()` and
`candidate_equality()` on the receipt commit. It returned `equal=True`
for v7 fingerprint `4b35243c8390b275fb94a7648d81fecb2078b54213d7e28ebfe7c81def3999c8`.
All 324 host receipt hashes matched. `git diff --check` passed.

The lead owns the caps commit, the rebind and receipt refresh after that
edit, and the same-head hosted checks with the full model followed by the
qualifying rehearsal. `INSTALL-STATUS.md` moves after the passing run.
The live R28 Minecraft close and save still need the owner's manual check.

## Lead: review of steps 9-10 and the rehearsal caps (2026-12-01)

- **REVIEW-17** (Opus, headless on the API credit, read-only; $3.53, 7.9 min): **SAFE for `c304275e`**. Builders were
  Codex gpt-6.2-sol (other family). Two known limits, three nits, no fix round:
  - Known limit 1: `test_owner_path` no longer ties `INSTALL-STATUS.md` to the active pin, and INSTALL-STATUS still
    links R28 as the current manifest. Step 11 moves INSTALL-STATUS (point R28 at `releases/28.json`) and adds a
    status-page assertion on the `release.json` reference.
  - Known limit 2: the Terminal test loop doesn't cover the `**Check:**` box or "return to the older AresOS"; both
    texts are right today (`INSTALL.md:385`, `:435`). A miss would give a refused `at check` that changes nothing.
    Fold into the next guide or test change (R30 at the latest).
  - Nits: `INSTALL-PROCEDURES.md:83` and `:114` say "release 28" where others say "28 or 29"; the v5 fingerprint
    exemption in `test_owner_equality.py:111-114` becomes dead after step 11; `R29-TEST-LIST.md:9` wording, T80.
  - Its questions, answered: `c304275e` touches only PROGRESS; B321 merged to main as `6dfdb91a` (2026-12-01 02:29)
    and is not in `6731aafe`; the hosted full-model checks run `test_owner_update`; step 12 must not add
    `owner_review` to 29.json (verify_release.py requires the record to equal the publish artifact).
- **Tools version 7, not 6** (lead's decision): package 43's unmerged branch holds a different v6 bundle; the brief
  lets 43 renumber when it ships after R29.
- **Baseline rerun needed:** step 10's host receipt and one line of `release29_walk.py` are bound baseline inputs, so
  `check-receipt` on baseline 9's receipt now says "rerun the historical R29 baseline preflight". The resume plan's
  caps missed this.
- **Caps** (reviewed by the lead; mac-capacity OK 08:5x): `release-29` 0 → 1, `checks` 13 → 14,
  `release-29-baseline` 9 → 10, `minute_cap` 2720 → 3345 (100 checks + 180 baseline + 345 rehearsal). Both publish
  caps stay 0. The caps file is not bound (not in pending-rebind or the host walk), so no rebind; `test_rehearsal_budget`,
  `test_release29_workflow` and `test_checkout_sources` pass.
- **Order, one head:** `checks_only=true full_model=true` → baseline 10 → `check-receipt` → `rehearsal=release-29`.

## Rehearsal 1 failed: the Terminal probe

The first qualifying `release-29` run on `18e16353` stopped after 116 minutes
on R28 just before `at check`. The Terminal receipt shows exit 0, the same
foot PID (13837) at start and after the survival wait, `tty1`, cwd `/`, and
`Terminal did not start in the daily home`. All 13 protected-disk receipts
in `.work/331-rehearsal-46629629442/two-disk/` are identical.
[Run 46629629442](https://github.com/Ares-Empire/AresOS/actions/runs/46629629442)

In foot 1.27.0, `slave_spawn()` calls `chdir(cwd)` in the child at
`slave.c:393–402` and execs the shell at lines 526–528. The parent calls
`(void)!!chdir("/");` at line 539. Its comment at line 535 reads
“Don't stay in CWD, since it may be an ephemeral path”.
[foot 1.27.0 slave.c](https://codeberg.org/dnkl/foot/src/tag/1.27.0/slave.c#L393)

Commit `27d574f4812a6ca81a09072fb9931c6fead856cf` preserves the app argv,
`working_directory: "~"`, the single surviving foot PID, and the `tty1`
checks. It allows about five seconds for foot's direct child to appear and
exec Bash, requires exactly one child with the app's shell executable,
and checks the shell's working directory. The receipt records both working
directories. The fixture now models foot at `/` and Bash at the daily
home, including a delayed child. It refuses Bash at `/`, a missing child,
two children, and the wrong executable.

**First-contact scan.** The Terminal cwd mismatch was the only confirmed probe defect.

- **Boot, hostname, confirmations, previous and forward.** The model supplies
  deployment slots and identities, hostname persistence, installed tools
  files and exact confirmation text. The failed run's staged and booted R28
  evidence supports the slot format and hostname checks, and the v7 owner
  tools define the journal, receipt and confirmation text. R29's real
  first boot and both reorders remain to be exercised.
- **Session.** The model supplies labwc's process name, argv, session cgroup
  and fontconfig answers, and the desktop keeper's Python argv and
  environment. The R28 Terminal launch reached its live supervisor and
  Wayland session. The published R29 session, autostart, theme, helper and
  Prism MIME files support the remaining assumptions. Real font selection,
  MIME precedence, local VT focus and polkit results still depend on the
  booted session.
- **Home and save gate.** The model pre-populates the Prism instance and
  supplies its SETUP or normal-close status. The shipped provisioner creates
  the required paths and links, and the walk itself plants the app config
  and save data. A real Prism start can affect timing and file comparisons.
- **Game.** The model supplies the wrapper-reported PID, runtime JSON and
  cgroup path. The shipped wrapper and supervisor own those interfaces, and
  the overlay's real-JVM check uses the same paused startup and scope.
  It remains to be exercised at the end of the deployment walk.
- **Control and Chrome.** The submitted checker runs against synthetic
  systemd, `/proc`, policy, package and state data in the model. The real
  image supplies those files and creates the first-use list with tmpfiles.
  The broader login dependency graph including Wants, Chrome's disposable
  profile and scope, and the policy-installed native host's connection and
  settings gate still depend on the real guest.

**Local verification.** The worktree-local `TMPDIR` was used for the host
walk and one-module-at-a-time tests.

- `python3 -B reviews/27-first-update-release/rebind.py pending "331 rehearsal fix checks the Terminal shell working directory."`
  printed `pending: 36 bound files differ from the active bindings, 0 removed`.
- `python3 -B reviews/331-release-29/walk-host.py` printed
  `PASS historical R29 baseline through confirmed R28 with tools v5` and
  `PASS package 331 synthetic baseline and candidate host walk with 324 sources`.
  All 324 hashes matched. The diagnostics changed only in Terminal rows
  after retaining the recorded synthetic Chrome extension ID.
- Inline `python3 -B -` checked a disposable parent and Bash child via
  `pgrep -P` and real Linux `/proc`. After correcting the inline script's
  quoting, it reported one direct Bash child in the launch directory and
  the parent's cwd at `/`.
- `PYTHONPATH=os/ci python3 -B -` ran `prepare_candidate()` and
  `candidate_equality()` on the fix commit. It returned `equal=True` with
  v7 fingerprint `4b35243c8390b275fb94a7648d81fecb2078b54213d7e28ebfe7c81def3999c8`.
- `git diff --check 18e16353` passed. The diff against that head was empty
  for owner tools, the release manifests, Control, the guides and both
  rehearsal ledgers. `find .work -type f -size +500M` returned no paths.

`python3 -m unittest discover -s os/tests -p '<module>.py'` results follow.

| Module | Result |
| --- | --- |
| `test_release29_rehearsal.py` with `-k terminal` | 2 tests, OK |
| `test_release29_rehearsal.py` | 30 tests, OK |
| `test_release29_workflow.py` | 31 tests, OK |
| `test_checkout_sources.py` | 10 tests, OK |
| `test_ways_back_probe.py` | 57 tests, OK |
| `test_owner_equality.py` | 12 tests, OK |
| `test_owner_step_limits.py` | 4 tests, OK |
| `test_owner_walk.py` | 40 tests, OK |

**Open question.** The real qualifying walk still needs to get past the R28
check and prove the R29 boot and return/forward route. The Terminal probe and
host receipt are baseline inputs, so the baseline receipt must cover the new
bytes. This fix was verified locally.

## Before rehearsal 2: live R28 pass and probe fixes

Live reads ran as the daily user on R28 before editing the probes. Raw
observations, both login graphs and the list of skipped operations are under
`.work/331-live-r28/`.

| Probe | Assertion | Live R28 and result |
| --- | --- | --- |
| Session, Terminal and PATH | One labwc and one supervisor, active local tty1, Wayland and daily home, R28 theme and fonts, system PATH, exact Terminal argv and cwd | Matched. One labwc 0.9.6 and one supervisor, active seat0/VT1, `Ares-Crown` theme and themerc, both font patterns resolved to Space Grotesk, and the Terminal app specifies Bash with the shipped rcfile from `~`. No foot was running to sample. |
| Release rules and polkit | Wheel membership, executable shell helper, browser/notepad/terminal available, active local labwc session scope | Matched the permitted reads. All three registry executables were present, Chrome RPM was 157.0.8103.50, and labwc was in the active local session scope. |
| Control service | Exclusive UID/GID 250, enabled running unit, exact managed Claude Code files and daily/state folder contract | Account, unit and managed-file assertions matched. Installed Control config and tmpfiles declare the asserted owners and modes. The state and daily trees and the service PID's credentials were outside the read scope. |
| Control login | The graph from greetd and systemd-user-sessions has no hard missing or masked dependency and reaches neither Control nor multi-user.target | Probe mismatch fixed. `systemctl show` quoted names containing backslashes, which the probe passed back as literal names. It reported four loaded units missing. With names decoded, all 256 units pass, including `local-fs.target Wants=systemd-remount-fs.service` (masked) and `nfs-server.service Wants=rpc-svcgssd.service` (missing). The narrower graph passes with 225 units. |
| Hostname and deployment | The guest keeps its seeded hostname, exact deployments, installed tools and archived outcomes | The laptop's static and transient hostname reads worked and reflect its own settings. The rehearsal hostname, deployment and owner-tools assertions need the guest. |
| Desktop health, home, save gate and game scope | Healthy supervisor, stable and writable synthetic save, paused JVM in its scope with a 2560 MiB memory high limit | The supervisor, Java 25 lock and executable, and user slices were visible. Runtime health, Prism, saved-world files and per-launch scope need the guest. |
| R29 session, Chrome and guardian | New theme/fonts, exact shell helper, Prism default, Chrome Control delivery and first-use gate | R28 had no Prism callback, the new guardian, or Chrome Control links. R29 config supplies the theme, fonts, helper, Prism MIME association, and guardian. Isolated `fc-match` and `xdg-mime` reads resolved the R29 fonts and Prism handler from `os/config`. The Chrome packaging declares the closed placeholder and policy links, and the gh lock pins 2.103.3. |

The laptop pass skipped owner tools, deployment and boot reads outside the
allowed paths, sudo and shadow, the polkit action sweep, VT switches and
typing, app launches and cleanup, Control runtime files, Prism, saved
worlds and profiles. The guest still needs to exercise those assertions.

- Login graph collection and validation decode the dependency names the
  same way. Optional `Wants=` edges already pass. Hard-edge requirements,
  `After=` traversal and the guard against Control through
  `multi-user.target` retain their existing rules. The R29 guardian is
  pulled by graphical.target and ordered after greetd and each login
  scope. It adds no edge from the login roots to the guardian.
- Chrome waits up to the existing 150 s to start another poll. It retries
  `transport_error` and `service_busy` during that wait and allows up to
  three `tabs` attempts after writing the sites list. Other replies retain
  their immediate checks. The C6 receipt includes the last
  `chrome:qualification_fetch` result when the guest can read it from
  Control's SQLite store in read-only mode.
- Terminal waits out a transient extra child and still rejects multiple
  children after the existing poll. The typed PATH probe still depends on
  the hub Terminal retaining focus after the VT switch. A refreshed SETUP
  message window can take focus before the command or its retry.

**Local verification**

- The final read-only replay ran `release28_walk.login_graph()` and
  `validate_login(strict_requirements=True)` with and without `Wants=`.
  Both passed. The R29 publish guardian receipts from run 46579292436 show
  the guard active/exited at arming on both boots.
- `python3 -B reviews/27-first-update-release/rebind.py pending "331 rehearsal fix decodes login dependencies and tolerates transient Chrome first-use replies."`
  printed `pending: 36 bound files differ from the active bindings, 0 removed`.
- `python3 -B reviews/331-release-29/walk-host.py` printed
  `PASS historical R29 baseline through confirmed R28 with tools v5`
  and `PASS package 331 synthetic baseline and candidate host walk with 324 sources`.
  Replayed all 324 Git checkout hashes. The generated diagnostics differed
  only in the synthetic CRX ID, so the recorded copy was retained.
- Inline `PYTHONPATH=os/ci python3 -B -` ran `prepare_candidate()` and
  `candidate_equality()`. It returned `equal=True` with v7 fingerprint
  `4b35243c8390b275fb94a7648d81fecb2078b54213d7e28ebfe7c81def3999c8`.
- `git diff --check b707a722` passed. The protected-path diff was empty for
  owner tools, release manifests, Control, guides, image config and both
  rehearsal ledgers. `find .work -type f -size +500M` printed no paths.

Ran `python3 -m unittest discover -s os/tests -p '<module>.py'` one module
at a time with a worktree-local `TMPDIR`. The two initial R29 rehearsal
test runs surfaced missing hostname and VT setup in the new standalone
Chrome fixtures. The fixtures now supply both, and the final module
results follow.

| Module | Result |
| --- | --- |
| `test_release29_rehearsal.py` | 33 tests in 47.566s, OK |
| `test_release29_workflow.py` | 31 tests in 2.649s, OK |
| `test_checkout_sources.py` | 10 tests in 1.198s, OK |
| `test_ways_back_probe.py` | 57 tests in 150.110s, OK |
| `test_release28_rehearsal.py` | 44 tests in 34.935s, OK |
| `test_release29.py` | 46 tests in 100.756s, OK |
| `test_owner_equality.py` | 12 tests in 91.582s, OK |
| `test_owner_step_limits.py` | 4 tests in 0.007s, OK |
| `test_tools_local_wiring.py` | 42 tests in 57.714s, OK |
| `test_owner_walk.py` | 40 tests in 628.122s, OK |

The probe and source receipt commit is `ad57314b578bd109ea6f4182db387c26921c10a9`,
based on `b707a722`. Verification was local. The previous hosted baseline
receipt (run 46611602636) binds older bytes for `release28_walk.py`,
`release29_probes.py` and the host-walk receipt. The next qualifying walk
requires a baseline receipt for the refreshed inputs.

**Open questions.** The next qualifying guest still needs to get past the
R28 `at check` and prove the R29 first boot, Chrome's native connection
and qualification refresh, and the previous/forward route. The guardian's
state at the supervisor's first query on that installed boot remains to
be observed.

## Lead: fix checks and the retry caps (2026-12-01)

- **Fix check 1** (FIXCHECK-REHEARSAL-1.md; Opus, headless on the API credit, targeted round): **SAFE** for the
  Terminal fix at `b707a722`. It hunted for the same kind of fixture-only assumption and named Chrome first use
  and the strict login dependency check as risks. $8.28 (it hit the $8 cap with no report; a 1-turn resume wrote it).
- **Live R28 pass and fixes** (`ad57314b`, `8ac3fa47`; a fresh Codex Sol job): read-only on the laptop's live R28. It
  found a third fixture-only defect: `systemctl show` quotes escaped unit names, so the login probe saw four real
  units as missing. Fixed. Also fixed: the Chrome first-use retries and the Terminal wait.
- **Fix check 2** (FIXCHECK-REHEARSAL-2.md; Opus, API credit, $1.10): **SAFE** for `8ac3fa47`. Known limits:
  - Chrome retries keep only the last reply, so a Control restart in the wait leaves no trace (R30: record
    transient codes or `NRestarts`).
  - The four closed-gate calls aren't retried on `service_busy` (loud if hit).
  - Decoding now walks escaped units the laptop replay can't fully match (loud if hit).
  - Nits: escaped-missing-requirement test; record `qualification_fetch_error`.
  - The lead checked its open points: R28's `/usr/bin/python3` (3.14.8, python3-libs) imports `sqlite3`; R29 has
    the same base. Control's table is `kv(k, v)` (control/aresos_control/storage.py:189).
- **Retry caps** (mac-capacity OK 13:46): `release-29` 1 → 2, `checks` 14 → 15, `release-29-baseline` 10 → 11,
  `minute_cap` 3345 → 3970. The probe files are bound baseline inputs, so baseline 11 comes first. Publish caps
  stay 0.
- **Order, one head:** `checks_only=true full_model=true` → baseline 11 → `check-receipt` → `rehearsal=release-29`.

## Rehearsal 2 failed: the Terminal's login uid

**Run and stop.** The second qualifying `release-29` run on `f119537b` passed R28's `at check`. It then stopped
while staging the candidate from R28: `release29_walk.py:669 rehearsal → :472 stage_candidate → :372 install →
:350 routine('r29-tools','announced') → tools_local.py:520 result`, `STOP: the caller is not ares in his session`.
The tools themselves verified and installed. The recorded caller (`.work/331-rehearsal-46692312313/two-disk/r29-tools-caller.json`)
had uid 1001 and login uid `"1000"`, Wayland and `/run/user/1001`, and no terminal.
[Run 46692312313](https://github.com/Ares-Empire/AresOS/actions/runs/46692312313)

**Cause.** The caller is typed into a foot of ares and inherits that foot's audit login uid. In the R29 walk the
only foot was the one `open_terminal()` started with `runuser -u ares` from the serial root shell. That shell
logged in as ares-recovery (uid 1000) and keeps login uid 1000 through sudo and runuser. On the laptop's live R28
(read-only, 2026-12-01) labwc, both `aresos-desktop` processes and the app helper `aresos-shell` have login uid 1001
and audit session 1, in `session-1.scope`. The owner's Terminal, opened from the hub, has login uid 1001, audit
session 1 and `user@1001.service/app.slice/app-aresos-terminal-<16 hex>.scope`, and so has its child. The
supervisor, the helper and that Terminal hold equal `WAYLAND_DISPLAY`, `XDG_RUNTIME_DIR` and `DBUS_SESSION_BUS_ADDRESS`. A
`systemd-run --user` unit gets login uid 1001 but the user manager's audit session and a `run-*.service` cgroup
(the lead's live check), so it is not the owner's route either.

**Fix: the hub's own launch path.** R28's and R29's app helper (`aresos-shell`, at 28.json's `source_commit`
`7d5fbbf2` and in `os/config`) starts an app for the desktop's `open_app` with `systemd-run --user --scope
--slice=app.slice --unit=app-aresos-<id>-<launch>.scope` from the helper itself, in the home folder. The helper is
a child of the supervisor in his greetd session. No mod runs in the VM, so the walk stands in for it on the
helper's socket. As ares (the helper checks only the peer uid), it sends hello with protocol 1.0 and the desktop
instance and launch nonce read as root from the helper's environment (on stdin, never in argv or evidence), then
`open_app terminal`. 1.0 keeps the helper's window tracking as it was; the launch code is the same for every
minor. `open_terminal` keeps tty1, the app's argv and `working_directory`, no earlier foot, one surviving foot,
exactly one Bash child with cwd = home and the bounded waits. It adds: exactly one helper, no running game
(the walk never takes over a live desktop connection), the request id per attempt, and the route in the probe
output. The host then requires foot and its shell to have login uid 1001, labwc's audit session (labwc and the
supervisor must agree), the cgroup `…/user@1001.service/app.slice/app-aresos-terminal-<launch_id>.scope` from the
helper's reply, and the supervisor's three session variables. The helper sends foot's output to /dev/null, so
an early exit can no longer be told from rehearsal 7's late monitor; any early exit is tried again within the
same five launches. A replaced or second foot still stops at once.
`tools_local.CALLER` now also records its audit session, cgroup and the three variables. `CandidateWalk.routine`
checks them after each result (`probes.caller_in_session`): the one foot must be in an app-aresos-terminal scope
in his session, and the caller must share its login uid, audit session, cgroup and environment.

**Scan: what the R29 walk starts from the serial root shell** (from the R28 boot on; route now taken).

| Step | Route | Relies on |
| --- | --- | --- |
| Terminal open (release-28, release-29 after no-foot, previous-28, final-29) | hub `open_app` (fixed) | login uid, audit session, app scope, session env, focus |
| Tools caller, 4 stages | typed in the hub Terminal; identity checked (fixed) | login uid (tools receipt `login_uid`), session env |
| Terminal PATH probe (`owner_vm.terminal_path`) | typed in the hub Terminal | PATH only; inherits the checked shell |
| Password into the ksshaskpass window | keys from the harness | focus; window uid and parent checked |
| Prism handler (`xdg-mime` via `daily()`) | runuser, harness read | environment; `daily()` does not pass the session's `XDG_DATA_DIRS` (open question) |
| Chrome C6: Chrome via `systemd-run --user --scope`, `aresos chrome` calls | runuser, not an owner step | uid only (Control `daemon.py:197`). A disposable profile and flags need arguments `open_app` cannot take |
| fontconfig, desktop status/explain, log tails, home plant/reads | runuser, harness reads | uid and files; the supervisor socket checks uid only (`aresos-desktop:4277`) |
| Game scope (`r28.game_scope`) | runuser, harness (check-build method) | the user manager places the JVM in the game scope whoever asks; login uid unchecked |
| Package 21 rules (`sudo -n`, headless Chrome, `aresos-shell --list`) | runuser, harness reads | uid |
| Stand-in origin and checkout git (`setup`, `advance_origin`, fetch, checkout) | runuser, fixture | files only |
| polkit sweep | root; subject is labwc's PID | his real session |
| end_foot, hostname, sites stage/tee, Control checker | root, harness | root |
| Console `at` commands | ares-recovery login + sudo (recovery route, unchanged) | owner.py requires login uid 1000 and the console's audit session (`owner.py:2080-2106`) |

Not changed: the historical route before R28 (`r28.stage_update`). Its callers are typed into the SETUP message
window's foot, which the supervisor starts inside his session. They have login uid 1001 and his audit session, and
their cgroup is the session scope, not an app scope. That route is bound by the baseline and passed. Release-28
mode's own `r28.open_terminal` (runuser) is not used by the R29 walk.

**Tests.** The fixture models reality: labwc, supervisor and helper share login uid 1001 and session 3; the walk's
own shell is login uid 1000, session 7. The hub launch writes foot's and Bash's identity. `HubClientTest` runs
`HUB_CLIENT` against the real `Helper` and `Server` of R28 (its source commit) and R29: hello 1.0, `open_app
terminal`, a 16-hex `launch_id`, one `systemd-run --user --scope --slice=app.slice --unit=app-aresos-terminal-<id>.scope`
with the Terminal argv, cwd = home and the three variables, no nonce in the app's environment; a wrong nonce
opens nothing. New faults: `serial-terminal` (login uid 1000), `user-manager-terminal` (session 2, `run-*.service`),
`session-env`, `hub-refused`, `no-helper`, and `serial-caller` (rehearsal 2's caller) all stop with clear messages.

**Local verification** (worktree `TMPDIR`):

- `python3 -B reviews/27-first-update-release/rebind.py pending "331 rehearsal fix opens the Terminal through the hub's launch path and checks session identity."`
  printed `pending: 36 bound files differ from the active bindings, 0 removed`.
- `python3 -B reviews/331-release-29/walk-host.py` printed `PASS historical R29 baseline through confirmed R28 with tools v5`
  and `PASS package 331 synthetic baseline and candidate host walk with 324 sources`. The diagnostics gained the
  hub Terminal rows and the new refusals; the new synthetic CRX ID was replaced by the recorded one.
- `git diff f119537b --stat` was empty for `os/owner-tools`, `os/manifest/release.json`, `os/manifest/releases`,
  `control/`, `docs/` and both rehearsal ledgers. `git diff --check f119537b` passed. No file in `.work` is over 500 MB.

`python3 -m unittest discover -s os/tests -p '<module>.py'`, one at a time:

| Module | Result |
| --- | --- |
| `test_release29_rehearsal.py` | 37 tests in 53.0s, OK |
| `test_release29_workflow.py` | 31 tests in 2.9s, OK |
| `test_checkout_sources.py` | 10 tests in 1.3s, OK |
| `test_tools_local_wiring.py` | 42 tests in 57.1s, OK |
| `test_release28_rehearsal.py` | 44 tests in 34.7s, OK |
| `test_ways_back_compatibility.py` | 21 tests in 69.4s, OK |
| `test_ways_back_probe.py` | 57 tests in 152.7s, OK |
| `test_owner_equality.py` | 12 tests in 92.5s, OK |
| `test_owner_walk.py` | 40 tests in 623.3s, OK |

The fix commit is `38bc1f95`, based on `f119537b`. It changes `release29_probes.py`, `release29_walk.py` and
`tools_local.py`, which are bound baseline inputs, so a new baseline receipt comes before the next qualifying walk.

**Open questions.**
- The guest has not yet run the hub route. The fixture and the real R28/R29 helper code agree. It assumes the
  helper runs in SETUP: the supervisor starts it with every launch, setup included, and keeps it until the next
  launch or its own stop.
- `daily()` passes a subset of the session environment; the live session also has `XDG_DATA_DIRS`, which the
  Prism handler read does not get.

## Fix check 3: readiness and the Chrome tab

**Findings.** The Codex fix check of `22bc296b` (`AresOS-331-fixcheck-r3.last.md`, outside the repo) found the hub
launch route correct on both images and said **NOT SAFE** for two blocking problems:
1. **Terminal readiness race.** The seat turns active before the supervisor has run its preflight and started the
   app helper. The walk ended the SETUP foot and then looked for the helper and its socket once, so a healthy late
   helper stopped the walk. A foot that came up after the 10 s look but before the 3 s survival sample failed as
   "did not survive".
2. **C6 passed with zero tabs.** Chrome started on `about:blank`, and any `ok` reply to `tabs` after the write
   passed; the fixture answered `total: 0`. The original C6 (`os/ci/control/chrome_actions.py`, `tabs_listed`)
   requires a populated list.

**Fixes** (`7cd88f81, based on 22bc296b`):
- **Wait for the desktop first** (`probes.hub_ready`: `HUB_READY`, `HUB_PING`). Before the walk ends the SETUP
  foot, in `terminal()` and in the no-foot route of `boot_console`, it waits up to 300 s (one poll a second) for
  `aresos-desktop status` = `SETUP`, exactly one app helper with its desktop credentials, and a connection as ares
  to the helper's socket (connect and close; nothing is asked or opened). Each poll's observation is kept; the
  helper's identity is recorded, and recovery evidence if the last state was a recovery. A desktop that never
  gets ready stops with its last observation before anything is ended or opened. Order in the supervisor (R28's
  `7d5fbbf2` and R29): start the helper, enter SETUP, open the SETUP foot, so SETUP plus a listening helper means
  the SETUP foot is up too.
- **Watch a late foot from when it appears** (`TERMINAL`). After the helper's reply it waits up to 30 s for the
  foot; the 3 s survival sample starts at its first appearance. Before every launch no foot may run, so a foot that
  turns up after its launch's wait cannot pass as the next launch's. A second or replaced foot stops at once and
  says what it saw ("expected one Terminal foot that stays; started …, after 3 s …"). Every earlier check is kept:
  tty1, the app's argv and cwd, no game, one helper, a request id per attempt, five tries only for an early exit,
  one Bash child with cwd = home; on the host login uid 1001, labwc's audit session, the
  `app-aresos-terminal-<launch_id>.scope` from the reply and the three session variables.
- **A known tab for C6** (`release29_chrome_probe.py`). A second root page server (`page_server()`, same `Page`)
  serves `/r29-start`, and the disposable Chrome starts on it instead of `about:blank`. The gate's own page
  server is separate and must still see no request at all. After the write, the transient replies
  (`transport_error`, `service_busy`) are retried as before (two retries); then, within 60 s, the `tabs` reply
  must have `seen`, a total of at least 1 and a row showing that address (the row format C6 parses). The host
  also requires `start_tab`; `start_page_hits` is recorded. Control lists every tab of normal windows, and its
  network rules apply only to tabs Claude controls, so the owner's start tab is listed and loads.
- **Fixture buses** (known limit 4 of the fix check). The desktop's session bus is now a `/tmp/dbus-…` address, as
  on the laptop's R28 (2026-12-01, read-only: labwc, the supervisor and the helper hold
  `unix:path=/tmp/dbus-…`, the user manager `unix:path=/run/user/1001/bus`). The user-manager fault gets the
  manager's bus.

Not changed: what the probes require of the images. Every Terminal stage already needed SETUP with the helper
running (rehearsal 2's R28 reported `SETUP`/`setup` at `r29-starting-28`), and the original C6 already requires
the same image to list the owner's tabs. Only the walk's timing and the strength of its checks change.

**Tests** (`test_release29_rehearsal.py`, 37 → 42):
- `late-helper`: the supervisor answers after 5 s, the helper starts after 10 s and listens after 20 s; every stage
  passes after 21 polls, and `-hub-ready` comes before `-end-foot` and `-terminal`.
- `no-helper` and `helper-never-listens`: STOP within the bound (301 polls), with the last observation in the
  message, no `-end-foot` and no launch.
- `late-foot`: the foot shows 12 s after the reply (beyond the old 10 s look); it passes in one attempt.
- Chrome: the start tab listed passes (one call); listed on the second call passes; `total: 0` and a different tab
  only (`about:blank` and `/other`) both stop after the 60 s wait, with the staged list kept. The fixture lists
  tabs with Control's own `tablist.render`.
- `HubClientTest`: the readiness ping connects to the real R28 and R29 helpers, which then still open the Terminal;
  it fails on a missing socket and on a bound socket that is not listening.
- `replacement-pid` now expects the new message. Against `22bc296b`'s probes, `late-helper` and `late-foot` fail
  exactly as the fix check described ("expected the hub's one app helper … found 0"; started `[]`, survived
  `['50']`, "did not survive").

**Local verification** (worktree `TMPDIR`):
- `python3 -B reviews/27-first-update-release/rebind.py pending "331 rehearsal fix waits for SETUP and a listening app helper, watches a late foot from its first appearance, and requires the Chrome start tab in C6."`
  printed `pending: 36 bound files differ from the active bindings, 0 removed`.
- `python3 -B reviews/331-release-29/walk-host.py` printed `PASS historical R29 baseline through confirmed R28 with tools v5`
  and `PASS package 331 synthetic baseline and candidate host walk with 324 sources` (probe count 68 → 72). The
  diagnostics gained the readiness rows, the start page and the new refusals; the new synthetic CRX ID was
  replaced by the recorded one.
- `git diff 22bc296b --stat` was empty for `os/owner-tools`, `os/manifest/release.json`, `os/manifest/releases`,
  `control`, `docs` and both rehearsal ledgers. `git diff --check 22bc296b` passed. No file in `.work` is over 500 MB.

`python3 -m unittest discover -s os/tests -p '<module>.py'`, one at a time:

| Module | Result |
| --- | --- |
| `test_release29_rehearsal.py` | 42 tests in 85.3s, OK |
| `test_release29_workflow.py` | 31 tests in 2.8s, OK |
| `test_checkout_sources.py` | 10 tests in 1.5s, OK |
| `test_tools_local_wiring.py` | 42 tests in 61.7s, OK |
| `test_ways_back_compatibility.py` | 21 tests in 62.7s, OK |
| `test_owner_equality.py` | 12 tests in 99.1s, OK |
| `test_ways_back_probe.py` | 57 tests in 163.5s, OK |
| `test_owner_walk.py` | 40 tests in 621.8s, OK |

**Known limits** (fix check 3, items 3 and 4, not changed):
- `daily()` drops the session's XDG lookup variables, so `xdg-mime` can resolve the Prism handler through fallback
  directories while the desktop resolves another; the fixture reads the packaged MIME file directly.
- Before the password goes in, the walk checks the active VT and a changed screen, not the focused window.

The fix changes `release29_probes.py`, `release29_walk.py` and `release29_chrome_probe.py`, bound baseline
inputs, so a new baseline receipt comes before the third qualifying walk.

## Lead: rehearsal 2, the recurrence round and the last caps (2026-12-01 evening)

- **Rehearsal 2** (46692312313, `f119537b`) passed R28's `at check` and stopped staging the candidate: the tools
  caller had loginuid 1000. This is the fourth defect of one kind: the harness differs from the owner's real
  session. mac-capacity and the lead treated it as a design problem.
- **Fix:** every owner step now starts through the hub's launch path (`38bc1f95`, Opus). The lead's live R28
  evidence: the hub Terminal has loginuid 1001, sessionid 1 and app-aresos-terminal-*.scope; a `systemd-run --user`
  unit gets sessionid 2 and a run-*.service; the serial shell has loginuid 1000 (ares-recovery). Both supervisors
  start the helper before SETUP (R28 7d5fbbf2 start_launch, R29 aresos-desktop:1982).
- **Recurrence round** (FIXCHECK-REHEARSAL-3.md; Codex Sol, read-only): NOT SAFE for `22bc296b`. It listed every
  serial-shell step and confirmed the launch route. Two blocking findings: the Terminal readiness race, and C6
  accepting an empty tab list. Both fixed in `7cd88f81` (Opus).
- **Fix check** (FIXCHECK-REHEARSAL-4.md; Codex Sol, read-only): **SAFE for `3e330119`**. Known limits: final calls
  can overrun their deadlines (bounded by subprocess timeouts); SETUP doesn't prove the setup window survived; C6
  samples gate traffic and doesn't require a start-page hit. Its sandbox couldn't run the tests; the lead ran
  `test_release29_rehearsal` on `3e330119`: 42 tests OK.
- **Caps** (mac-capacity OK 19:3x): `release-29` 2 → 3 (the brief's limit of three qualifying rehearsals),
  `checks` 15 → 16, `release-29-baseline` 11 → 12, `minute_cap` 3970 → 4595. Publish caps stay 0. If rehearsal 3
  fails, stop and tell mac-capacity before any cap change; the choice goes to the owner.

## Rehearsal 3 failed: the receipt reader's paths (2026-12-02)

- **Run** 46757068402 on `7791009e`, the third and last qualifying rehearsal the brief allows. It got further than
  any before: R28's `at check` passed, and the tools routine ran in the owner's session through the hub's Terminal
  and printed `Tools updated from version 5 to 7`.
- **Stop:** `os/ci/release29_walk.py:375`, the tools receipt read, with the guest's
  `AssertionError: Ambiguous owner command records` (`owner_vm.diagnostic_reader`). Evidence:
  `.work/331-rehearsal-46757068402/two-disk/` (`r29-before-tools-state.json`, `owner-record-list.json`,
  `r29-tools-receipt.txt`).
- **Cause** (the lead checked it): `install()` handed the reader `state()`'s records, names relative to
  `/var/lib/ares` (`records/20261201T232508.996251Z-tools-update.json`), while the reader compares `str(p)` of its
  own absolute paths (`/var/lib/ares/records/…`). Nothing matched, so the three earlier tools-update receipts (v1 to
  v2 on the laptop route, then R27's v2 to v4 and v4 to v5) counted as new beside the R29 one. The fifth defect of
  one kind: R29's walk differing from R28's proven walk (`release28_walk.stage_update` takes
  `vm.diagnostic_reader()`'s own listing; so do `tools_local.py` and `owner_vm.Console.run`). Rehearsal 3's own
  `r28-v4-records.json` shows that form, `/var/lib/ares/records/20261201T233645.388027Z-tools-update.json` (v2 to
  v4), and its `r28-tools-receipt` passed.
- **Fix** (`404d7fca`): `install()` takes the reader's own listing right after `r29-before-tools`
  (`r29-before-tools-records`) and passes it to the receipt read, as R28 does. The receipt assertions and
  `owner_vm.diagnostic_reader` are unchanged.
- **Tests** (`test_release29_rehearsal.py`, 42 → 44). The route model's record folders are now real files (root,
  0700 and 0600) read by the real reader text: the three earlier tools-update receipts, other records, a stopped
  login's diagnostics and a `.new` temporary file; each routine writes its own check and title records, and the
  install its receipt. `state()` answers relative names, the reader its absolute paths. Before, the model returned a
  canned receipt for any reader text, so both sides agreed when the guest's didn't.
  - `test_the_tools_receipt_is_the_one_new_record_after_three_earlier_updates`: the listing is absolute, holds the
    three earlier receipts, exactly one tools-update record is new, and the receipt is it (5 → 7, v5 → candidate).
  - `test_the_receipt_read_gets_the_readers_own_listing_never_state_names`: the reader is called with no listing,
    then with that listing and `tools-update`; the same reader given `state()`'s names stops with rehearsal 3's
    message.
  - Against `7791009e`'s walk both new tests and `test_full_route_preserves_home_and_audits_every_start` fail with
    `Ambiguous owner command records`.

**Scan** of the walk from `install()` on, against R28's walk and the shared helpers (the lead's sharpened item 3:
every step R29 does differently from R28, or a helper fed another form). Real data from rehearsal 3 checked
offline where it exists.

| Step | Difference from R28 | Outcome |
| --- | --- | --- |
| Receipt listing | `state()` names instead of the reader's own | Fixed: R28's call pattern |
| Receipt fields | none (R28's `r28-tools-receipt` passed in the same run) | Same |
| Routine output | exact line `Tools updated from version 5 to 7` instead of a substring | Kept: owner.py prints it as its own line; passed in rehearsal 3 |
| Guide line 1 | own check in `routine()` instead of `r28.Walk.compare` | Kept: `compare` is fixed to v4 and version 5, so it cannot name the v7, mismatch or v5 bundles; passed in rehearsal 3 |
| Deployment reads | `shape()` wraps `vm.deployment_shape` and adds bootc slot, reference and pin checks | Kept: run against rehearsal 3's `release-28-confirmed` and `r28-update-staged` snapshots, it passes |
| First R29 start | `vm.sw.booted_digest(snapshot['bootc'])` before the order is known | Kept: R28 still running is the failed-update card; the same `sha256:<hex>` form as rpm-ostree's digest |
| Title | `title()` parses pin, INVALID and boot menu lines | Kept: passes on rehearsal 3's `release-28-title` and `r28-update-title` results |
| Update lines | also requires the rollback, retirement and pin lines | Kept: the formats of rehearsal 3's `r28-update` result and owner.py:1841-1846 |
| Boot confirmation | the no-foot STOP check runs before the confirming check (R28 ran it after) | Kept: in v5's `check()` only its final `title()` archives the confirmation, after the foot read that stops it, so the next check confirms |
| previous, forward | none: same commands, lines and queued shapes | Same |
| Reboots | `save_gate` and `desktop_health` before some reboots | Kept: R29-only gates |
| Console commands | the candidate's commands.json after the tools update | Kept: the owner words are the same `/var/lib/ares/at <word>` lines |
| Home | `prism_started=True` at every later start (R28 only at final-28) | Kept: R28's strict compare was for R27, which has no desktop; every later R29-walk start runs Prism |
| Terminal, session, Control, sites | hub launch; R28's SESSION, CHECK_CONTROL and validators with stricter options | Kept: rehearsal 2's fix; all ran on R28 at `r29-starting-28` in rehearsal 3 |

R29-only steps read against v5's owner.py and v4's bootstrap (the candidate's code): the replays' folder line needs
the commit on `origin/main` and the checkout at it (the walk detaches there); the refusals print
`STOP: Installed tools are version 7; refusing version 7 (downgrade or same version)` on stdout; the identical
bundle prints `Tools already installed; nothing changed` and its `manifest SHA256` line; the export line is
media.py:116's; both sites hashes are hex (`sha256sum` and the checker), the checker's owner `[0, 250]` is the fixed
`aresos-tools` gid. No further defect found.

Left as they are:
- `test_owner_walk.Release28Local` answers `r28-v4-records` with `state()`'s relative names and the R28 receipt
  without reading the listing: the same agreeing fixture, in R28's tests. R28's call pattern is proven
  (`r28-tools-receipt` passed in rehearsal 3) and the R29 model no longer uses these answers.
- Not checkable before a rehearsal: everything on an R29 start (session '29', first use, Control with sites) and the
  queued shapes of previous and forward, for which no real snapshot exists yet.

**Local verification:**
- `python3 -B reviews/27-first-update-release/rebind.py pending "331 rehearsal fix reads the R29 tools receipt against the reader's own record listing, as R28's walk does."`
  printed `pending: 36 bound files differ from the active bindings, 0 removed`.
- `python3 -B reviews/331-release-29/walk-host.py` printed `PASS historical R29 baseline through confirmed R28 with tools v5`
  and `PASS package 331 synthetic baseline and candidate host walk with 324 sources`; `host-walk.json` changed only in
  the hashes of `release29_walk.py` and `test_release29_rehearsal.py`. `step4-probes.json` differed only in synthetic
  request IDs, ports and the CRX ID (35 lines, equal once those are masked) and was restored.
- `git diff 7791009e --stat` was empty for `os/owner-tools`, `os/manifest/release.json`, `os/manifest/releases`,
  `control`, `docs` and both rehearsal ledgers. `git diff --check 7791009e` passed. No file in `.work` is over 500 MB.
- No hosted dispatch.

`python3 -m unittest discover -s os/tests -p '<module>.py'`, one at a time:

| Module | Result |
| --- | --- |
| `test_release29_rehearsal.py` | 44 tests in 89.5s, OK |
| `test_release29_workflow.py` | 31 tests in 3.0s, OK |
| `test_checkout_sources.py` | 10 tests in 1.4s, OK |
| `test_ways_back_probe.py` | 57 tests in 167.7s, OK |
| `test_tools_local_wiring.py` | 42 tests in 62.4s, OK |
| `test_release28_rehearsal.py` | 44 tests in 38.6s, OK |
| `test_ways_back_compatibility.py` | 21 tests in 64.8s, OK |
| `test_owner_equality.py` | 12 tests in 100.3s, OK |
| `test_owner_walk.py` | 40 tests in 679.2s, OK |

The fix changes `release29_walk.py`, a bound baseline input, so a new baseline receipt comes before any further
qualifying walk. Rehearsal 3 was the brief's last allowed qualifying rehearsal: whether there is a fourth (and its
caps) is the owner's decision; nothing was dispatched and no cap or ledger changed.

## Lead: rehearsal 3, the owner's answer and rehearsal 4's caps (2026-12-02)

- **Rehearsal 3** (46757068402, `7791009e`), the brief's last allowed, got furthest: R28's `at check`; the tools
  routine in the owner's session (loginuid 1001, sessionid 1, the hub's app scope) with "Tools updated from version
  5 to 7". It stopped at the receipt read: relative vs absolute record paths. Fixed in `404d7fca` (Opus), R28's
  way.
- **The owner's answer** (board T703, in the owner's own tab, relayed by mac-capacity 2026-12-02): "Yes, up to two
  more". Rehearsals 4 and 5 may run. If a run fails on the image or the tools themselves (not the harness), stop
  and tell mac-capacity.
- **Fix check** (FIXCHECK-REHEARSAL-5.md; Codex Sol, read-only): **SAFE for `91f51692`**. It checked the reader
  offline against rehearsal 3's real record names. Known limits:
  - The final game-scope probe can pass without observing `RECOVERY/killed`; placement and `memory.high` still
    hold. R30: poll for it.
  - The R29 boot and return legs still need a real run.
- **Caps for rehearsal 4 only:** `release-29` 3 → 4, `checks` 16 → 17, `release-29-baseline` 12 → 13,
  `minute_cap` 4595 → 5220. Rehearsal 5 stays in reserve for a further harness fix, with its own caps commit.
  Publish caps stay 0.

## Lead: rehearsal 4's refused dispatch and the ledger limit (2026-12-02)

- **Rehearsal 4's dispatch** (46800521633, `f6af78e8`) never walked. Its authorize step refused after 2 min:
  "STOP: reviewed release-29 limit exceeded". Package 331 has two limits, the caps file and the ledger's
  `initial_dispatch_limits` (os/ci/rehearsal-packages.json), and the lead's caps commits raised only the first. The
  refused dispatch still counts. Checks 17 (46780143319) and baseline 13 (46787737186) passed on `f6af78e8`, but the
  ledger is a bound baseline input, so they rerun.
- **Change:** the ledger's `release-29` limit 3 → 6. That is the brief's three, plus the owner's T703 "up to two
  more" real rehearsals (mac-capacity confirmed a refused dispatch isn't one), plus the refused dispatch.
  `test_release29_workflow`'s pin moves with it. The caps file allows 5 (this run only): `release-29` 4 → 5,
  `checks` 17 → 18, `release-29-baseline` 13 → 14, `minute_cap` 5220 → 5845. A further rehearsal after this needs
  only a caps commit. Publish caps stay 0.
- **No review:** a mechanical limit change the owner's answer authorizes. `test_rehearsal_budget`,
  `test_release29_workflow`, `test_checkout_sources`, `test_ways_back_probe` and `test_release29_rehearsal` pass
  after `rebind.py pending` and `walk-host.py`.
- **Lesson:** raising a qualifying allowance on package 331 means raising both the caps file and the ledger's
  `initial_dispatch_limits`.

## Lead: rehearsal 4 stopped on a live-ISO shutdown; rehearsal 5's caps (2026-12-02)

- **Rehearsal 4** (46819084393, `685d8de0`) stopped after 12 minutes of walking. Where: the first step, stock
  Bazzite's live-ISO install (release28_walk.stage_update → owner_vm.laptop_update → two_disk_vm.install →
  cleanup_live → poweroff). The error: "Guest console did not reach login" / "Guest did not shut down before its
  deadline". This is shared R28 code that baseline 14 (46806981887) passed on the same head two hours earlier. Not
  the R29 image, not the tools, not the R29 harness: a runner flake. Checks 18 (46802458489) and baseline 14 passed
  on `685d8de0`.
- **Rehearsal 5** (the owner's second and last extra real rehearsal, T703): caps only, which aren't bound
  (rehearsal_guard.py:18). `release-29` 5 → 6, `checks` 18 → 19, `minute_cap` 5845 → 6290. The ledger is already
  at 6. Baseline 14's receipt stays valid (`check-receipt` is input-based), and the guard needs same-head checks
  only.

## Step 11: the passing walk recorded

[Rehearsal 5](https://github.com/Ares-Empire/AresOS/actions/runs/46826867735) completed successfully on
`e271e63576e60eae147f10cc0ec0b83e36897700`, branch `pkg/331-release-29`, with `rehearsal=release-29`.
It qualified the signed R29 reference `ghcr.io/ares-empire/aresos@sha256:c00eda36a96459f8528ea47df9b26c372ca0f23c445a28e2f6b0d3d914949ebb`
with tools v7, fingerprint `4b35243c8390b275fb94a7648d81fecb2078b54213d7e28ebfe7c81def3999c8`.
The laptop still runs R28.

**Hosted evidence checked.** `gh run view` confirmed `status`, `conclusion`, `headSha`, `headBranch`, `event` and the successful
qualifying job and its authorization, publish verification, native safeguards, signature, ISO and VM steps.
`gh run download 46826867735 --repo Ares-Empire/AresOS --name release-29-qualifying-receipt --name release-29-evidence --dir "$record_work"`
put both artifacts in a fresh ignored directory under `.work/`. In the table, guest files are under the full artifact's `two-disk/`.

| File and fields checked | Result |
| --- | --- |
| `release-29-qualification.json` and `331-bound-sources.json` from both artifacts. Qualification `status`, `commit`, `run_id`, `attempt`, `equality.head`, `equal`, `bound`, `fingerprint` and binding `package`, `commit`, `tables`. | Both copies agreed byte for byte. `status=passed` and real-commit `equality.equal=true` are the R29 qualification fields. The tools tree, active pin and owner-tools guide Git object IDs matched the qualified head, and the fingerprint matched `SHA256SUMS`. |
| `release-29-deployment-walk.json` and the qualification's `deployment`. `status`, `equality`, `tools`, `staged`, `first_booted`, `booted`, `retired`, `confirmations`, `home_preserved` and `protected_disk_audits`. `r29-tools-walk.json` and `r29-tools-receipt.json` `receipt`, `dialogs`, `status`, `previous_version`, `tools_version`, `manifest`, `releases[-1].reference`, `source`, `finished_from`. | R29 staged and booted on its first start, R27 retired, and update, return to R28 and forward to R29 confirmed. The tools folder route recorded 5 → 7 and agreed with `os/manifest/releases/29.json`. All four prompts settled. `r29-candidate-tools.json`, `release-29-tools.json`, `previous-28-tools.json` and `final-29-tools.json` had the fingerprint in `entry`, `phase=complete` and `pending=false`. |
| `331-dispatch-authorization.json` `allowance`, `dispatch`, `native`, `model` and qualification `checks`. `14-host-capabilities.json`, `14-native-owner-devices.json` and `14-counter-kernel.json` `status`, `sha`, capability and device `checks`, native `all_fixture_mounts_unmounted_and_loops_detached`, `protected_fixture_unchanged`, and counter `skipped`, `real_kernel`. | Native and full-model gates passed on the same head. [Checks 19](https://github.com/Ares-Empire/AresOS/actions/runs/46821784298) completed successfully, including regression/syntax and the full ways-back model. The same-run native proofs passed. The [baseline 14](https://github.com/Ares-Empire/AresOS/actions/runs/46806981887) `release-29-baseline.json` passed the existing `check_receipt()` on the qualified inputs before the local receipt refresh. |
| `release-29-candidate-registry.json` and `release-29-baseline-registry.json` `status`, `commit`, `run_id`, `attempt`, `visibility`, `auth_kind`, `owner_token_used` and the exact `reference`, `source_commit`, `identity`, `issuer`, `signature_sha256` for R29 and each historical target. Historical rows also had `record_sha256` and `registry_digest`. `private-owner-login-owner-result.json` and `r29-update-owner-result.json` `status`, `result`, update `trace[].script` and `returncode`. `r29-update-staged-bootc-status.json` `status.staged.image`. | The repo's registry validators matched R13, R27, R28 and R29. The signed private pull staged the exact R29 digest. R29's registry preflight removes its temporary runner auth directory before emitting either passing receipt. The guest login kept the token out of diagnostics and the artifact had no runner credential-share mount. |
| `stock-rewind.json` `status`, `iso`, `substituted.digest`, `substituted.credentials`, `booted.digest`, `booted.checksum`, `stock_commit`, `installer_files_changed`, `installed_system_online`. `installer/iso-download.json` `status`, `filename`, `url`, `bytes`, `pinned_bytes`, `sha256`, `downloaded_sha256` and `official_sha256`. `completion-selector-source.json` `sources[].url` and `sha256`. | Pinned live ISO and served Web UI bundle and map matched. The unchanged installer booted the exact rewound stock offline, with the recorded stock commit. |
| All 18 `*-protected.json` (`sha256`, `gpt`, `efi_files`, `offline`) and all 18 `*-bootnext-audit.json` (`status`, `present`). For `release-28`, `release-29`, `previous-28`, `final-29`, `final-unattended-windows` and `final-detached-windows`, also `*-nvram.json` `Boot0000`, `BootNext`, `*-nvram-diff.json` `rule`, `order_after` and audit `windows_default`. Both final `*-marker.txt` files supplied `BootCurrent` and `MARKER_BOOT_COMPLETE`. | All protected-disk receipts equalled `baseline-firmware-protected.json`. BootNext was absent at all 18 audited checkpoints. The Windows entry matched `baseline-firmware-nvram.json` and remained first under the 11f rule at the six release and final Windows checkpoints. Windows completed both attached and detached boots. |
| `release-29-no-foot-check-owner-result.json` `status`, `error`, `manifest`, `trace[].mutation`, `release-29-end-foot.json` `left`, `release-29-terminal.json` `vt`, `release-29-check-owner-result.json` `status`, and `r29-update-export-owner-result.json` `status`, `result`. | The expected foot STOP made zero mutations. The Terminal reopened on tty1, check passed, and the no-stick export reported SHA-256 readback. |
| `r29-starting-28-home.json`, `release-29-home.json`, `previous-28-home.json`, `final-29-home.json`. Initial `planted`, `apps_config.schemaVersion`, and cross-boot `apps`, `stable`, `worlds`, shared mutable metadata and `accessible` apps/worlds/write proof. | Schema-4 apps, stable instance metadata and simulated `level.dat` and region data matched across all boots, with saved-world writes verified as the daily user. |
| At those same four stages, the `*-control.json` `status`, `stdout`, per-check `ok`, Chrome `signature_verified`, sites metadata and pinned gh version, and `*-control-login.json` `graph`, `roots`. `r29-starting-28-sites-stage.json`, `release-29-sites-placeholder.json`, `release-29-sites-hash.json` and `previous-28-sites-hash.json` `sha256`, `regular`, `owner`, `mode` and `placeholder` where present. `release-29-chrome-first-use.json` `first_use`, `refusals`, `page_server_hits`, `after_write.reply`, `cleanup.status`. | Five Control service checks passed on both R28 legs and all eleven passed on both R29 legs. The login graph passed. Chrome refused tabs, read, open and take with the placeholder and zero page hits, then returned a nonempty tab result after writing the sites file. The staged and restored sites hashes matched across rollback. |
| `final-29-game-scope.json` `in_scope`, `memory_high`, `wrapper_exit`, `state_after.state`, `state_after.reason`. Both `vm-pass-1/shortcut-result.json` and `vm-pass-2/shortcut-result.json` from the [R29 publish run](https://github.com/Ares-Empire/AresOS/actions/runs/46579292436) `returncode`, `game_scope.memory_high`, `wrapper_exit` and `after.state`, `reason`, `latched`. | The walk observed scope placement, `memory.high=2684354560`, exit 137 and `RECOVERY/killed`. Both publish VM passes independently observed latched killed recovery. The walk's assertion can pass without observing the recovery state, as FIXCHECK-REHEARSAL-5 describes. |

The `-protected.json` and `-bootnext-audit.json` pairs covered `baseline-firmware`, `boot-3-pre-login-reset`,
`corrected-stock`, `final-29`, `final-detached-windows`, `final-unattended-windows`, `offline-first-stock`,
`offline-roundtrip-detached-windows`, `offline-roundtrip-unattended-windows`, `prepared-unattended-windows`,
`previous-28`, `protected-second-install`, `release-13`, `release-27`, `release-28`, `release-29`,
`stock-initialization-0` and `tools-stock`.

**Record.** `checkout_sources.verify_git()` replayed all 324 unique checkout paths at the qualified head.
On an archive of that head, `rebind.py rebind` recorded the six exact tables in `os/manifest/ci/331/source-bindings.json`,
activated package 331 and moved 36 inherited waiting files and zero removed paths to the rebind history in
`os/manifest/ci/16/pending-rebind.json`. `changes`, `files` and `removed` were empty immediately after that record.
R28's record commit `ed67c6ca1f407c63281c0fa59197c3a77fe0dd85` likewise ended with zero pending files.
Its selector already recognized package 42 on the qualifying head. The following merge and status check
refilled the list with three later edits by `46b582589aacc2cf874c288072de230033a5c45c`, and the merged
release `6ae4da41934821e5bcfda855ce057bc355900161` still had those three rows.

R29 needed its selector entry in `os/ci/checkout_sources.py` after qualification to activate package 331.
The binding-directory test in `os/tests/test_checkout_sources.py` and the status test in
`os/tests/test_owner_path.py` also came after qualification. All three are in the original hosted tables.
Following R28's sequence, `rebind.py pending` listed their current hashes after the inherited list was cleared.
Leaving these three rows out would fail the checkout binding check. The hosted tables retain the exact qualified
hashes. The new list has zero removals and no owner tools, release scripts or guide paths.

The safe `runs/release-29-46826867735/release-29-qualification.json` is the exact hosted qualification receipt.
`docs/INSTALL-STATUS.md` records the R29 qualification, keeps the R28 laptop history, and links R28 to its own release record.
The tests check the active reference on the line with the current-manifest link, the rehearsal run and tools fingerprint
in the status evidence, and reject a package 42 record under the package 331 directory.

**Local verification.** `python3 -m unittest discover -s os/tests -p "<module>.py"` ran one module at a time.
The first owner-path run found a punctuation-dependent assertion. The lead kept both status links and
the assertion now checks the manifest link, exact reference, run URL and full fingerprint.

| Module | Result |
| --- | --- |
| `test_checkout_sources.py` | 10 tests in 0.945s, `OK` |
| `test_ways_back_probe.py` | 57 tests in 155.910s, `OK` |
| `test_owner_path.py` | 51 tests in 1.293s, `OK` |
| `test_owner_equality.py` | 12 tests in 93.439s, `OK` |
| `test_owner_guide_output.py` | 2 tests in 0.184s, `OK` |
| `test_release29_rehearsal.py` | 44 tests in 84.796s, `OK` |
| `test_release29_workflow.py` | 31 tests in 2.665s, `OK` |
| `test_owner_step_limits.py` | 4 tests in 0.013s, `OK` |
| `test_owner_walk.py` | 40 tests in 632.195s, `OK` |

The equality and rehearsal fixture modules printed the Control file, first-use and reboot PASS markers.
The owner-walk module printed `PASS historical R29 baseline through confirmed R28 with tools v5`.

`python3 -B reviews/331-release-29/walk-host.py` printed both the historical baseline PASS and
`PASS package 331 synthetic baseline and candidate host walk with 324 sources`. The current
`os/manifest/ci/331/host-walk.json` changed only the three pending source hashes. The regenerated
`diagnostics/step4-probes.json` differed only in synthetic request IDs, loopback ports and the generated
Chrome extension ID, so the existing diagnostic copy was retained. Focused discovery reruns
of `test_host_receipt_rejects_changed_settings_or_each_omitted_source` in `test_release29_rehearsal.py`
and `test_the_probe_reads_package_22cs_host_walk_and_refuses_a_stale_one` in `test_ways_back_probe.py`
each ran one test, `OK`.

The exact qualification receipt and six hosted source tables matched the downloaded artifacts.
`candidate_equality()` returned `equal=True` and the qualified v7 fingerprint on the record commit.
`git diff --exit-code e271e63576e60eae147f10cc0ec0b83e36897700 -- os/owner-tools os/manifest/release.json os/manifest/releases docs/OWNER-TOOLS.md docs/INSTALL.md docs/EMERGENCY.md docs/INSTALL-REFERENCE.md docs/INSTALL-PROCEDURES.md control/ os/ci/rehearsal-331-caps.json os/ci/rehearsal-packages.json`
was empty. `git diff --check` passed. No file in `.work/` exceeded 500 MB. No hosted dispatch ran.

The bindings, status, tests, local host receipt and safe qualification receipt were committed in `745fb48d566cc438f022fa61ae104ca79aa30eaf`.
The progress-only commit carries this section.

The live R28 Minecraft close and save still need the owner's manual check. The lead's final laptop-facing review and step 12
remain open.

## Lead: the step 11 final review (2026-12-02)

A full review on `5bbad38b` (qualified head `e271e635` plus the step 11 record):
- **Fable finder** (claude-fable-5-2, headless on the API credit, read-only; $3.85; FINAL-REVIEW-FABLE.md): **SAFE**,
  conditional on the pre-merge equality check at the pin. Known limits:
  - the R28 save gate is the one route step with no rehearsal (it fails safe);
  - game-scope recovery was proven in the publishing job's VM passes, not on the pulled digest;
  - an R29 desktop failure sends the owner to Help;
  - R29's expected black screens (save cover) should be named in the announcement.
- **Codex Sol finder** (read-only, high; FINAL-REVIEW-CODEX.md): NOT SAFE on one blocking claim. The failed-update
  card's "does not start → restart once" (docs/EMERGENCY.md:20) overlaps "old AresOS returns → stay" (:22).
  Known limits: the walk's weaker game-scope probe; T645.
- **Verifier** (a fresh Opus, the other family, API credit, $0.57; FINAL-REVIEW-VERIFY.md): **KNOWN-LIMIT**.
  - Trigger: R28 on screen after the update restart, and the owner restarts once before `at check`.
  - Harm: usually none, since it lands on R28 again and "was not applied" survives. If R29 had become the default,
    one extra failed R29 start, ending at Windows → Help, with no data loss.
  - The two paragraphs are unchanged from R28's card on main. Reword in R30: changing EMERGENCY.md now would need
    requalification.
- **The lead's identity checks** (git, not a file reader) for Fable's questions:
  - The tools tree is `f8bff81e` at both `e271e635` and `5bbad38b`.
  - `os/manifest/release.json` and `releases/29.json` are the same blob `d5b56d8d`.
  - `OWNER-TOOLS.md`, the four guides and `control/chrome/builds.json` are identical blobs at both heads.
  - The step 11 diff is exactly 9 files.
- **Verdict:** SAFE for `5bbad38b`, with the limits above (all for REPORT.md). Conditions for step 12:
  - the pre-merge equality check of the merge tree against `e271e635`;
  - hosted checks on the pin PR's final head;
  - the announcement names the save cover and the save gate (T421's line).

## Lead: merge check and the last checks allowance (2026-12-02)

- MERGE-CHECK.md (Opus, API credit, $1.58): **SAFE for `b0721d6c`**. Every R29 guard, selector, permission and cap
  still applies; main's tool-mirror job is excluded from the R29 routes. Known limits and R30 items are in
  REPORT.md's addendum.
- Caps: `checks` 19 → 20, `minute_cap` 6290 → 6390, for the pin PR's final-head checks. Publish caps stay 0.
