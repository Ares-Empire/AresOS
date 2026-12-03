# Package 368b, step 2

Builder: Codex gpt-6.2-sol. Step 1's first fill and checks are recorded in [PROGRESS.md](PROGRESS.md).
The prior fix-round report is in the first-fill commit. [Step 1 report](https://github.com/Ares-Empire/AresOS/blob/dc4d39cc2186caf069145c155e9582045ea51e3d/reviews/368b-package-store/REPORT.md)

## Done

The image build takes the 32 locked Fedora RPMs from
`ghcr.io/ares-empire/aresos@sha256:25773011c89dfdef95749f830674c7576765d49a6491623d97eba54b33e0519f`.
That is the lead's first verified fill, run [46995015365](https://github.com/Ares-Empire/AresOS/actions/runs/46995015365).

1. The workflow verifies the Bazzite pin. For `build`, `bench`, `control` and `deskflow`, the next step runs
   `os/ci/pull-package-store.sh` with the job's read-only token. The script reads the pin with Step 1's parser,
   uses a temporary auth file outside the checkout, pulls via rootful Podman and checks the local digest. Its
   exit trap removes the sign-in before the pull step reports success. Release 30 can call the same script.
2. The next step, `os/ci/check-build.sh`, receives the mode and checks that the exact digest is already in
   rootful storage. It builds with `--pull=missing`, which also allows fresh public stages to be fetched.
   Bazzite is first in `os/Containerfile`. The `mod` and `labwc` targets have no dependency on the store.
   [Podman 4.9.3 build flags](https://docs.podman.io/en/v4.9.3/markdown/podman-build.1.html)
3. The `packages` stage bind-mounts the store's `/rpms` at `/run/aresos-package-store` read-only.
   `os/locked_rpms.py` checks the exact file set, verifies every SHA-256 before opening an RPM, and checks
   NEVRA and signature with only Fedora 44's primary key in the verification keyring. It also checks
   `os/deskflow-stable.json`, the reviewed receipt from stable `updates`. The real receipt writes epoch
   `0:` and the lock omits it. A release must have a matching receipt. A throwaway without one reports it
   and continues. [Deskflow stable resolve 46495770925](https://github.com/Ares-Empire/AresOS/actions/runs/46495770925)
4. `os/build.sh` installs the mounted files and the pinned Chrome RPM in the original order, with
   `--disable-repo='*' --setopt=install_weak_deps=False --setopt=localpkg_gpgcheck=True install -y`.
   It records the lock with its existing serialization and row order. After the Chrome and gh key
   work, the RPM inventory must show every lock row and Chrome added. A removal must be an older
   version of an added name and architecture, as determined by RPM's EVR comparator. Then the existing
   labwc swap runs in the same `RUN`. [RPM version comparison](https://rpm.org/docs/6.0.x/man/rpm-lua.7)
5. `os/ci/check-image.sh` runs the existing layer scan with the lock, so it detects store RPMs in earlier
   layers even if a later layer hides them. The same check-build path exports the final package inventory,
   checks the image and runs its selected VM checks.

`os/ci/check-resolve.sh` and `os/ci/resolve_lock.py` keep both resolve modes live. They distinguish an exact
match, a successful query with the pin absent and a failed query. `os/ci/renew.txt` is empty and takes exact
current lock rows for deliberate replacements. `os/deskflow-rpm.sh` still supplies the exact Deskflow
pin and keeps the separate stable path. Resolve removes the labwc scratch downloads on early exits so evidence
can upload. `os/README.md` records renewal and lost-store recovery.

### Historical releases

The remote still has all four named release branches. Dispatch selects the workflow and checkout from the
selected ref. The selectors, permissions and guard code were left as reviewed. No historical release job
selects this package branch.

| Release | Selected ref and source read | What happens there |
| --- | --- | --- |
| 13 | `pkg/13-keyboard-layout`, `5b0e5bd3` | `release_13` selects `image`, which builds `os/Containerfile.keyboard` through `build_tools.py`. The earlier publish reached the publish step, so the guard rejects another attempt. [Run 40154642447](https://github.com/Ares-Empire/AresOS/actions/runs/40154642447) |
| 27 | `pkg/27-first-update-release`, `be947112` | `release_27` selects `release-27`, which would build that ref's `os/Containerfile` via its own `check-build.sh`. The five dispatches are spent and a publish succeeded. [Run 42842793096](https://github.com/Ares-Empire/AresOS/actions/runs/42842793096) |
| 28 | `pkg/42-release-28`, `46b58258` | `release_28` and `dry_run_28` select their own jobs and would build that ref's `os/Containerfile`. One publish and all seven dry runs are spent. The rehearsal is a walk of the published image. [Publish 44590446680](https://github.com/Ares-Empire/AresOS/actions/runs/44590446680) |
| 29 | `pkg/331-release-29`, `b18343d4` | `release_29` needs the authorization job and `dry_run_29` has its own guard. Both would use that ref's `os/Containerfile`. Both publish caps are zero and the three dry-run slots are spent. The rehearsals use published baselines and releases. [Publish 46579292436](https://github.com/Ares-Empire/AresOS/actions/runs/46579292436) |

## Verified

The shared verifier read the saved RPMs in place with
`python3 -I -B os/locked_rpms.py os/packages.lock.json .work/rpms release`. It printed 32
`LOCKED_RPM` lines and finished with:

```text
LOCKED_RPMS_CHECKED 32 files, all signed by 36f612dcf27f7d1a48a835e4dbfcf71c6d9f90a6
DESKFLOW_STABLE_RECEIPT run=46495770925 nevra=deskflow-0:1.27.0-1.fc44.x86_64 sha256=21a404d8bd0488fdc7ec635ed26447d623b132dc4ae3d12e5f944991ab76484b
```

In a transaction fixture built from the 11 replaced rows in the recorded candidate preview and today's locks,
`python3 -I -B os/locked_rpms.py transaction os/packages.lock.json os/google-chrome.lock.json .work/step2/preview-before.txt .work/step2/preview-after.txt`
printed `LOCKED_RPM_TRANSACTION 33 additions (including Chrome), 11 older replacements`.
The signed R29 source commit `6731aafe` has the same Chrome pin. Its Fedora lock differs by the two added rows
Deskflow and libportal, and the labwc result pin changes from `aresos1` to `aresos2`. That comparison is of
source inputs. [Recorded transaction preview](../23-minecraft-starts/runs/resolve-43466199049/candidate.txt#L153)

A tiny rootless Podman 5.8.7 fixture in worktree-local vfs storage used a digest-named stage, the same read-only
mount, and `--pull=missing`. It printed `Read-only file system`, `STORE_MOUNT_READ_ONLY` and
`STORE_FILE_ABSENT_AFTER_RUN`. Scanning the saved fixture image printed `FIXTURE_NO_RPM_IN_LAYERS 3 layers`.
After removing the fixture store, a public-only target built with `--pull=never` and printed
`PUBLIC_TARGET_WITHOUT_STORE`. The rootless test used `--cgroup-manager=cgroupfs` after the default
user-session cgroup setup failed. The runner's pinned Podman 4.9.3 remains a hosted check.

`bash -n` on each changed shell script and `git diff --check` exited 0 with no output.
`python3 -B reviews/27-first-update-release/rebind.py pending '368b step 2 pulls the pinned Fedora store before building the image'`
printed `pending: 18 bound files differ from the active bindings, 0 removed`. The step changes the workflow entry in that table.

Ran `python3 -B -m unittest discover -s os/tests -p '<file>'` for each module below, one at a time,
with `TMPDIR=$PWD/.work/step2`. Rows listing a test selection also passed that selection with `-k`.

| File or selection | Output |
| --- | --- |
| `test_package_store.py` | `Ran 53 tests in 14.727s`, `OK`. The store outage fixtures also printed `repository unavailable` four times. |
| `test_check_resolve.py` | `Ran 7 tests in 0.250s`, `OK` |
| `test_r29_image.py` | `Ran 10 tests in 0.011s`, `OK` |
| `test_input_portal_layers.py` | `Ran 4 tests in 0.013s`, `OK` |
| `test_labwc_stage.py` | `Ran 147 tests in 17.828s`, `OK` |
| `test_everyday_account.py` | `Ran 37 tests in 0.092s`, `OK` |
| `test_aresos_desktop.py` | `Ran 233 tests in 280.800s`, `OK (skipped=1)` |
| `test_release28.py` | `Ran 94 tests in 75.128s`, `OK` |
| `test_release29_workflow.py` | `Ran 31 tests in 2.768s`, `OK` |
| `test_release29.py` | `Ran 46 tests in 106.353s`, `OK` on committed code |
| `test_ci_api_permissions.py` | `Ran 4 tests in 9.362s`, `OK` |
| `test_checkout_sources.py` | `Ran 10 tests in 1.232s`, `OK` |
| `test_ways_back_probe.py` | `Ran 57 tests in 153.942s`, `OK` |
| `test_release27.py` | `Ran 41 tests in 7.560s`, `OK` |
| `test_owner_equality.py` | `Ran 12 tests in 94.218s`, `OK` |
| `test_owner_path.py` | `Ran 51 tests in 1.317s`, `OK` |
| `test_owner_step_limits.py` | `Ran 4 tests in 0.014s`, `OK` |
| `test_check_build.py` | `Ran 1 test in 0.010s`, `OK` |
| `test_bench_dispatch.py` | `Ran 7 tests in 0.276s`, `OK` |
| `test_toolchain_mirror.py -k WorkflowShapeTest` | `Ran 5 tests in 0.643s`, `OK` |
| `test_guardian_vm.py -k test_the_check_build_requires_both_guardian_boots` | `Ran 1 test in 0.001s`, `OK` |
| `test_console_keymap.py -k test_vm_and_check_build_require_the_check_before_the_pass_marker` | `Ran 1 test in 0.003s`, `OK` |
| `test_control_vm.py -k test_the_layer_installs_the_chrome_actions_and_the_runner_asks_each_once` | `Ran 1 test in 0.069s`, `OK` |
| `test_control_image.py -k test_image_and_runner_wire_all_chrome_checks -k test_resolve_is_informational_on_success_failure_and_malformed_reply` | `Ran 2 tests in 0.014s`, `OK` |

The first desktop and R28 runs caught assertions that expected the old stage list and token-holder count.
The desktop run printed `FAILED (failures=1, skipped=1)` and the R28 run printed `FAILED (failures=1)`.
The updated assertions require the exact stage order and all three token recipients, and verify that resolve modes
skip the pull. The first R29 image-diff run on uncommitted sources printed
`image sources differ from HEAD in the checkout: os/Containerfile, os/build.sh`. With the code committed, the
historical fixture passed and printed `IMAGE_DIFF_PASSED: 182 changed paths, all explained`.

### Refusals and deliberate breakages

The package-store fixtures refuse a changed byte before RPM opens it, wrong NEVRA, epoch or architecture, an unsigned
RPM, another signer's valid RPM, an extra or missing file, symlinks and hardlinks. The pull fixtures cover a missing
or malformed pin, denied login or pull, a missing local store and a wrong digest. They assert the auth file is gone
even on failure and that only stdin carries the token into Podman's login. The installer refuses a missing or wrong
stable receipt in release mode, unexpected additions, a missing locked RPM or Chrome, and wrong removals. The
resolver refuses an unavailable repo or an invalid renewal entry. The existing dispatch tests hold the writer's
permissions and refuse mixed inputs, tags, forks and release refs.

The scratch harness `python3 -B .work/step2/mutations/run.py` removed one rule at a time from copies of the files.
Each selected regression ran one test and exited 1. The harness exited 0 after detecting all 11 failures.

| Removed rule | Output from the changed code's test |
| --- | --- |
| Refuse hardlinked RPMs | `AssertionError: 0 != 1`, `FAILED (failures=1)` |
| Require Deskflow receipt in release | `AssertionError: 0 != 1`, `FAILED (failures=1)` |
| Require exact additions | The missing package reached the wrong check, and extra or duplicate additions returned success. `FAILED (failures=4)` |
| Restrict removals to older same-arch versions | Unexpected removals produced `LOCKED_RPM_TRANSACTION`. `FAILED (failures=4)` |
| Compare the pulled digest | Wrong digest produced `PACKAGE_STORE_PULLED`. `FAILED (failures=1)` |
| Remove the temporary auth file | The runner temp directory still contained `aresos-package-pull.*`. `FAILED (failures=1)` |
| Check the DNF query exit status | Probe kept querying further pins after a failure. `FAILED (failures=1)` |
| Disable unavailable-repo skipping | Probe kept querying further pins when the stand-in returned a silent empty success. `FAILED (failures=1)` |
| Honor an explicit renewal | Probe still asked for the exact selected old pin. `FAILED (failures=1)` |
| Scan for renamed store RPMs | `AssertionError: ValueError not raised`, `FAILED (failures=1)` |
| Limit the pull step to the four build modes | Resolve and other modes selected the pull step. `FAILED (failures=4)` |

The push hook ran and reported that its local public-terms configuration is missing or empty, so that part of
the hook skipped. The added lines had no home paths in a separate diff search. No files in `.work/` exceeded 500 MB.

## Not verified

The lead's first dispatch on the final head should be:

```bash
gh workflow run os-image.yml --ref pkg/368b-package-store -f check_build=build
```

Record the run ID. In order, read these log lines:

- `PACKAGE_STORE_PULLED ghcr.io/ares-empire/aresos@sha256:25773011c89dfdef95749f830674c7576765d49a6491623d97eba54b33e0519f (temporary registry sign-in removed)`
  in **Pull the pinned Fedora RPM store**. Then read `PACKAGE_STORE_READY` with the same digest and
  `ARESOS_BUILD_KIND throwaway` in the next step.
- All 32 `LOCKED_RPM` lines, followed by `LOCKED_RPMS_CHECKED 32 files`, the
  `DESKFLOW_STABLE_RECEIPT run=46495770925` line and `LOCKED_RPM_TRANSACTION 33 additions (including Chrome)`.
  The earlier preview recorded 11 replacements. Then read `LABWC_INSTALLED` for `aresos2`.
- `LOCKED_RPM_LAYERS_PASSED`, `IMAGE_CHECKS_PASSED`, `CHECK_BUILD_PASSED` and `CHECK_BUILD_VM_PASSED`.

Compare `image/manifest/packages.txt` in `check-build-evidence` with
`/usr/share/aresos/manifest/packages.txt` from the exact signed R29 digest in `os/manifest/releases/29.json`.
After verifying its signature, diff the sorted inventories. Expect two added rows for Deskflow and libportal,
and the one labwc `aresos1` to `aresos2` replacement. Then dispatch `checks_only=true` on the same head and
record its ID. Run one dispatch at a time. Release 30's dry run supplies the hosted full release-mode proof
with the same pull script. No gameplay or screenshots are needed for this source change.

## JUDGMENT-CALL

None affecting the owner's experience or the release layout.

## PLAN-GAP

- The old resolver asked for Java and gtk4-layer-shell by name in addition to the lock requests.
  Both are now in the lock, so the candidate takes them from the lock path. A redundant name request
  could otherwise ask DNF for a newer build even when the exact pin still resolves.
- The historical job definitions on this branch reference the shared build script, but those jobs select
  only their own refs, where they use the older checkout. Wiring a private pull into them would change
  their historical routes. Release 30 is the first release wiring this pull.

## Open questions

None beyond the hosted checks above. This step ran no workflow dispatch, registry sign-in or registry write.

## Fix round 2

1. The resolver fetches Chrome from the reviewed URL and checks its SHA-256. It runs DNF with
   `--disable-repo='*' --setopt=install_weak_deps=False install --downloadonly -y` on that RPM and the downloaded
   Fedora files. A refusal reaches the job log and leaves no candidate file, including on a replay over stale evidence.
2. An empty successful Deskflow query in ordinary resolve carries the existing lock row forward and reports that
   the preview excluded it. Other pins can renew. Stable resolve still requires the exact pin in Fedora `updates`.
   Query, download and verification failures reach the job log.
3. The build verifier's success line includes the build kind. The build driver checks that kind and the lock's
   row count, the transaction line, and the stable receipt line for releases. Tests exercise those log gates,
   pin the two build calls relative to the install and labwc swap, and run the real image-check and layer-scan
   entry points against a hidden RPM and invalid locks.
4. The README gives the Deskflow digest, pin, resolve, lock row, four receipt fields, both image checks, named tests,
   fill and repin steps. Its new-base paragraph explains how to handle already-installed lock rows.

### Scratch Deskflow renewal

Replayed the README with a synthetic older pin in a scratch checkout and the saved Fedora-signed Deskflow RPM as
the replacement. The hosted steps used stand-ins for DNF repository access, the Chrome download and the registry
output. The actual RPM query and SHA-256 provided the reviewed bytes. Stable resolve printed
`DESKFLOW_RESOLVED repo=updates nevra=deskflow-0:1.27.0-1.fc44.x86_64 sha256=21a404d8bd0488fdc7ec635ed26447d623b132dc4ae3d12e5f944991ab76484b`.
The candidate held 32 rows, with only Deskflow replaced. Copying that row kept RPM's implicit epoch 0 in the lock.
The receipt kept the explicit epoch and took the run ID as a string. The walkthrough confirmed the two assertions
to edit in `image-checks.sh` and the pin references in the three named tests. The README now includes the Fedora
query that identifies the full NEVRA and the exact `PACKAGE_STORE_PUSHED` line to use for the final edit.

The real fetch code selected 31 files from the stand-in old store and printed
`PACKAGE_STORE_SOURCE updates deskflow-0:1.27.0-1.fc44.x86_64`. The real verifier printed
`LOCKED_RPMS_CHECKED 32 files, all signed by 36f612dcf27f7d1a48a835e4dbfcf71c6d9f90a6 kind=release`
and `DESKFLOW_STABLE_RECEIPT run=46495770925` with that NEVRA and SHA-256. The store-pin parser read back the
simulated digest from the scratch Containerfile. The temporary fill was removed. Running the verifier directly
on the saved RPMs with `throwaway` printed the same count and signature fingerprint with `kind=throwaway`.

The new-base rehearsal substituted today's `util-linux` into the before inventory. The transaction checker
printed `LOCKED_RPMS_REFUSED install did not add ['util-linux-0:2.41.6-1.fc44.x86_64']; unexpected additions []`.
Removing its row from the scratch lock produced `LOCKED_RPM_TRANSACTION 32 additions (including Chrome), 10 older replacements`.

### Verification

Ran `python3 -B -m unittest discover -s os/tests -p '<module>.py'` one module at a time with a worktree-local
`TMPDIR`. The filtered rows used the listed `-k` selections.

| Module | Output |
| --- | --- |
| `test_check_resolve` | `Ran 9 tests in 1.120s`, `OK` |
| `test_input_portal_layers` | `Ran 6 tests in 0.298s`, `OK` |
| `test_package_store` | `Ran 54 tests in 17.000s`, `OK`. The outage fixtures printed `repository unavailable` four times. |
| `test_r29_image` | `Ran 10 tests in 0.011s`, `OK` |
| `test_check_build` | `Ran 1 test in 0.012s`, `OK` |
| `test_release28` | `Ran 94 tests in 78.347s`, `OK` |
| `test_release29_workflow` | `Ran 31 tests in 2.829s`, `OK` |
| `test_aresos_desktop` | `Ran 233 tests in 284.300s`, `OK (skipped=1)` |
| `test_labwc_stage` | `Ran 147 tests in 20.156s`, `OK` |
| `test_bench_dispatch` | `Ran 7 tests in 0.317s`, `OK` |
| `test_guardian_vm -k test_the_check_build_requires_both_guardian_boots` | `Ran 1 test in 0.001s`, `OK` |
| `test_console_keymap -k test_vm_and_check_build_require_the_check_before_the_pass_marker` | `Ran 1 test in 0.003s`, `OK` |
| `test_control_vm -k test_the_layer_installs_the_chrome_actions_and_the_runner_asks_each_once` | `Ran 1 test in 0.097s`, `OK` |
| `test_control_image -k test_image_and_runner_wire_all_chrome_checks -k test_resolve_is_informational_on_success_failure_and_malformed_reply` | `Ran 2 tests in 0.018s`, `OK` |

After the README replay, the three named modules ran from the scratch checkout too. They printed
`Ran 9 tests in 1.125s`, `Ran 54 tests in 16.491s` and `Ran 10 tests in 0.007s`, each followed by `OK`.
Earlier fixture runs exposed a Deskflow filename that missed the shell glob and a stand-in log assertion
that used the wrong stream. The fixture filename and assertion stream were corrected.

Ran `dnf5 install --downloadonly -y` with disabled repos and a worktree-local installroot against two saved RPMs.
The solvable one exited 0 with `The operation will only download packages for the transaction.` and `Complete!`.
Deskflow exited 1 with `Failed to resolve the transaction:` and `nothing provides /usr/bin/sh needed by deskflow-1.27.0-1.fc44.x86_64 from @commandline`.
The scratch RPM inventory still had 0 rows. The resolve test separately injected
`fixture DNF: nothing provides chrome-dependency` and checked that the error reached the log and no candidate survived.
[DNF5 install command](https://dnf5.readthedocs.io/en/latest/commands/install.8.html)

`bash -n` on each changed shell script and `git diff --check` exited 0 with no output. Comparing changed
paths with the active binding tables printed `Changed files in active bindings: []`. No `.work/` file exceeded 500 MB.

### Deliberate breakages

Ran `python3 -B .work/fix-round-2/scratch.py mutate`. Each copy ran one selected test. The tests all exited 1
and the harness exited 0 after observing these failures.

| Broken copy | Test output |
| --- | --- |
| Remove the verifier call from `build.sh` | `package step is missing python3 -I -B /tmp/aresos/locked_rpms.py` with the store arguments, `FAILED (failures=1)` |
| Force the verifier argument to `throwaway` | The same assertion names the missing `"${2:-release}"` argument, `FAILED (failures=1)` |
| Remove the inventory comparison from `build.sh` | `package step is missing python3 -I -B /tmp/aresos/locked_rpms.py transaction`, `FAILED (failures=1)` |
| Give the layer scanner an empty lock | Both invalid-lock cases reached the next check and gave `AssertionError: 73 != 1`, `FAILED (failures=2)` |
| Remove the layer scan from `check-image.sh` | `AssertionError: 73 != 1 : REACHED_MERGED_IMAGE_CHECK` with the hidden RPM present, `FAILED (failures=1)` |
| Ignore the transaction preview failure | `AssertionError: 0 != 1`, `FAILED (failures=1)` |

### Pending hosted verification

The lead's final `check_build=build` and `checks_only` runs, the signed R29 inventory comparison and release 30's
dry run remain pending. A real stable renewal against Fedora and the private store was rehearsed with stand-ins.
The known same-filename epoch-only renewal still stops at the fill's final hash check. The inventory comparison
still accepts an older version left beside a new version of the same name and architecture.

### For release 30

- Run the tools step, then `pull-package-store.sh` in its own step with the token, then `check-build.sh build`
  without the token. Release 30's job name selects `release`.
- Update the allowlist assertion in `test_package_store.py` when the release job begins calling the pull script.
- Account for the removed `var/lib/dnf/repos/{fedora,updates}-*/countme` paths when adapting R29's image comparison
  in `release_diff.py`.
- Add `os/locked_rpms.py` and `os/deskflow-stable.json` to the release source list.

## Hosted results (lead, 2026-12-03)

Merged as PR 205 from `0232e055`. Runs on that commit:

| Run | Mode | Result |
| --- | --- | --- |
| 47005533589 | `check_build=resolve` | passed |
| 47007763157 | `check_build=build` | failed before the package step: Maven Central answered the mod build with 429 |
| 47008682637 | `checks_only` | 3270 tests, OK (56 skipped) |
| 47016043576 | `check_build=build` | passed, VM included |

The build printed `PACKAGE_STORE_PULLED` and `PACKAGE_STORE_READY` with the pinned digest,
`LOCKED_RPMS_CHECKED 32 files … kind=throwaway`, `DESKFLOW_STABLE_RECEIPT run=46495770925`,
`LOCKED_RPM_TRANSACTION 33 additions (including Chrome), 11 older replacements`, `LOCKED_RPM_LAYERS_PASSED 11 added layers`,
`IMAGE_CHECKS_PASSED`, `CHECK_BUILD_VM_PASSED` and `CHECK_BUILD_PASSED`. An earlier build on `7d373e7b` (47000075937) passed too.

Its `packages.txt` against the one on the owner's laptop, which runs R29: `deskflow` and `libportal` are new, `labwc` goes from aresos1 to
aresos2, nothing else. An anonymous request for the store's digest is refused (HTTP 403, 2026-12-03 03:30).

Still open: release 30's dry run in release mode, and a live renewal, which package 368c starts.
