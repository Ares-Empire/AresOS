# 368b progress

## Done

### Step 1 and the first fill

The reviewed store job filled the existing private release package `ghcr.io/ares-empire/aresos` in run
`46995015365`. The lead checked its visibility, anonymous refusal and digest. The fill details are below.

- `os/locked_rpms.py`: the check of the locked files. It stands alone, so the image build can call it:
  `python3 -I locked_rpms.py packages.lock.json <folder>`. Fedora 44's key file lies next to it in `os/keys/`.
- `os/ci/package_store.py`: reads which store `os/Containerfile` pins, and collects the files from the sources in the
  brief's order. It runs inside the pinned base, whose dnf5 and repo files it uses.
- `os/ci/package-store.sh`: the job's steps `pull`, `build`, `push` and `sign-out`.
- `.github/workflows/os-image.yml`: the choice `check_build=package-store` and its job.
- `os/tests/test_package_store.py`, and the tests that list the workflow's writers, API calls and inputs.

### Step 2 and local verification

- The full check build pulls the pinned digest into rootful Podman in its own workflow step. The sign-in is
  removed before the build. The packages stage verifies the mounted RPMs, installs them with Chrome and
  checks the transaction before the labwc swap. The layer scan checks for store RPMs, including in intermediate
  layers. A release also needs the Deskflow stable receipt from run `46495770925`.
- Both resolve modes still use live Fedora data. The lock probe refuses a repository failure. `os/ci/renew.txt`
  can name pins that are still available and should be renewed.
- The saved 32 RPMs passed the shared checker in release mode. Commands, deliberate breakages and historical
  release behavior are in [REPORT.md](REPORT.md).

## Left, in order

1. Review step 2 and have the OS lead read the image and workflow changes.
2. The lead dispatches `gh workflow run os-image.yml --ref pkg/368b-package-store -f check_build=build`
   on the final head. Record the run ID and inspect the pull, RPM, transaction, layer and VM lines in the report.
   Compare the exported `image/manifest/packages.txt` with that from the exact signed R29 image.
3. Then dispatch `checks_only=true` on the same head, record its ID and check the result. Dispatch one at a time.
4. Release 30 wires its dry-run and release jobs to the same pull script and passes the hosted dry run before publication.

## What only the hosted run can show

- The read-only job can pull this private digest, and the build can use it in the same rootful storage after sign-out.
- The hosted runner's Podman 4.9.3 mounts the store read-only and completes the full install, labwc swap, layer scan and VM.
- The installed package comparison with signed R29 has only the reviewed differences.
- Release 30's dry run exercises the receipt gate inside the full release build.

## What the code doesn't show

- **The pinned base skips a repo it can't read.** Its `dnf.conf` has `skip_if_unavailable=1`. `dnf5 repoquery` on an
  unreachable repo then exits 0 with no rows, exactly like "not there". With
  `--setopt=<repo>.skip_if_unavailable=False` it exits 1. Step 2 needs the same for the probe in `check-resolve.sh`.
- `repoquery` and `rpm` write epoch 0 as `0:`, the lock leaves it out, file names have no epoch. `full_nevra()` in
  `os/locked_rpms.py` writes it out; step 2 can use it for the Deskflow receipt.
- In the store image the files are under `/rpms`.
- `package-store.sh pull` checks the release package even when the Containerfile names no store. Once that check passes,
  a fill with no pin gets its files from Fedora. The image build's own pull stops at a missing pin.
- **Two RPM versions read the signature.** In the image build and the store job it is rpm 6 in the base, which prints the
  whole fingerprint. The hosted tests run with Ubuntu's rpm 4.18, which prints only its last 8 digits. What decides is the
  keyring with only Fedora 44's key and the exit code of rpmkeys. The printed line is a second look.
- **Three pins had no second source before the first fill:** the 32-bit `libblkid`, `libmount` and `libuuid`. Fedora's
  updates archive has no 32-bit packages (asked on 2026-12-02: 404 for all three, 200 for the 64-bit `libblkid`), so it
  isn't asked for them. If Fedora replaces one before a store holds it, the job stops and names it.
- A file in the old store that has a locked file's name but other bytes stops the job at the check. It isn't fetched again
  from Fedora: the store would be damaged, and somebody should look.
- The job has no artifact upload and no cleanup action. An action can read the job token without being given it, and this
  token can write packages. The log has the digest and each file's source.
- A run on the laptop with the real sources on 2026-12-02: 13 files from `fedora`, 17 from `updates`, the 2 replaced Java
  files from the archive, all byte-identical to the 32 checked files. With that image mounted as the old store and no
  network, all 32 came from the store.

## Fix round 1

1. Both pull and push require the Packages API to show the existing private release package. HTTP 404 stops the job,
   including when there is no pin. The push probes the exact tag and proceeds on the single `manifest unknown` diagnostic.
   The test fixture uses the runner version's non-terminal skopeo log format. [Skopeo inspect](https://github.com/containers/skopeo/blob/v1.13.3/cmd/skopeo/inspect.go#L89-L105) · [Manifest lookup](https://github.com/containers/image/blob/v5.26.2/docker/docker_client.go#L821-L834)
2. The script keeps the token in an unexported variable. Only `gh api` gets it in the environment, and `podman login`
   receives it on stdin. The tests inspect subprocesses on entry, including the stand-in for `sudo`.
3. Store fills use `os-package-store-{ref}`. The workflow test pins the bench, tool mirror and image queue names too.
4. The fill keeps its files in `.work/package-store` and the auth file in the runner's temporary directory. The exit trap
   and final sign-out still cover cleanup.
5. The hosted checks and the plan for keeping the copy are recorded above.

### Commands and output

- `python3 reviews/27-first-update-release/rebind.py pending '368b fix round 1: use the private release package and give store fills their own queue'`
  printed `pending: 18 bound files differ from the active bindings, 0 removed`.
- `bash -n os/ci/package-store.sh` and `git diff --check` exited 0 with no output.

Ran `python3 -m unittest discover -s os/tests -p '<file>'` for each file below, one at a time, with `TMPDIR` set to the
worktree's `.work/`.

| File | Output |
| --- | --- |
| `test_package_store.py` | `Ran 47 tests in 13.379s`, `OK` |
| `test_ci_api_permissions.py` | `Ran 4 tests in 8.795s`, `OK` |
| `test_owner_staged_release.py` | `Ran 7 tests in 0.079s`, `OK` |
| `test_release27.py` | `Ran 41 tests in 7.610s`, `OK` |
| `test_release29_workflow.py` | `Ran 31 tests in 2.728s`, `OK` |
| `test_toolchain_mirror.py` | `Ran 61 tests in 66.434s`, `OK` |
| `test_checkout_sources.py` | `Ran 10 tests in 1.164s`, `OK` |
| `test_ways_back_probe.py` | `Ran 57 tests in 149.316s`, `OK` |
| `test_release28.py` | `Ran 94 tests in 68.920s`, `OK` |
| `test_bench_dispatch.py` | `Ran 7 tests in 0.263s`, `OK` |

The package-store repository-failure fixtures also printed `repository unavailable` four times.

### Regression proof

The scratch harness copied the unmodified `38295d53:os/ci/package-store.sh` into each test's stand-in checkout. This
command exited 1 with `Ran 4 tests in 6.247s` and `FAILED (failures=10)`.

```bash
PYTHONPATH=os/tests python3 .work/fixes-368b/old-script-tests.py \
  ScriptTest.test_push_refuses_package_404_even_when_the_registry_has_the_tag \
  ScriptTest.test_pull_requires_a_visible_private_package_with_or_without_a_pin \
  ScriptTest.test_every_answer_but_a_free_tag_in_a_private_package_stops_before_the_push \
  ScriptTest.test_only_gh_gets_the_token_in_its_environment_at_program_entry
```

- After a package 404, the test reported `'skopeo copy' unexpectedly found`.
- The old pull returned 0 for 404 and public responses. It printed `PACKAGE_STORE_NONE` without a pin and
  `PACKAGE_STORE_PULLED` with a pin.
- Both `name unknown` and the ambiguous `denied: manifest unknown` produced `PACKAGE_STORE_PUSHED`.
- The subprocess entry assertion saw `('python3', ['GH_TOKEN'])` on pull and `('sudo', ['GH_TOKEN'])` on push.

`PYTHONPATH=os/tests python3 .work/fixes-368b/old-workflow-test.py WorkflowShapeTest.test_the_new_mode_runs_its_own_job_in_its_own_queue`
loaded the unmodified workflow from the same commit, found `os-image-R` where `os-package-store-R` was expected, and
exited 1 with `Ran 1 test in 0.022s` and `FAILED (failures=1)`.

## The first fill (2026-12-03, dispatched and checked by the lead)

Run `46995015365` on the reviewed commit `3291567b`: success in about four minutes.

- `PACKAGE_STORE_SOURCE`: 13 files from `fedora`, 17 from `updates`, the two Java files from `archive`, none from testing.
- `LOCKED_RPMS_CHECKED 32 files, all signed by 36f612dcf27f7d1a48a835e4dbfcf71c6d9f90a6`
- `PACKAGE_STORE_BUILT` and `PACKAGE_STORE_PUSHED` name the same digest:
  `ghcr.io/ares-empire/aresos@sha256:25773011c89dfdef95749f830674c7576765d49a6491623d97eba54b33e0519f`
  (tag `lock-62f7d0f57b88-46995015365-1`).
- The script found the package private before and after the push. An anonymous token request afterwards answered
  `UNAUTHORIZED`.
- 108 GB were free after "Make room".

Step 2 pins this digest in `os/Containerfile`.
