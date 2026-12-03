# Package 368d prebuilt mod report

## Done

- `os/mod-build.sh` now owns the exact-commit source fetch and the mod
  build. The throwaway stage still runs the original Gradle task in the pinned
  JDK. It retries twice, after 15 and 30 seconds, using the same Gradle home for
  all attempts in that stage.
- `os/mod_store.py` computes the identity from the commit's `mod/` tree, the
  two build scripts, the digest-pinned builder, the instructions in the
  `mod-throwaway` stage, and the root `.gitattributes`. The hosted release
  path checks the identity before pulling and again before building. The
  release stage checks the supplied revision, its recipe bytes and builder
  reference, the pin, and the jar's hash and inventory. The JDK stage is
  outside the release build graph. The install step retains its own hash
  check.
- `os/ci/mod-store.sh` runs `os/ci/build-mod.sh --twice`, compares the
  two files byte for byte, and checks the scratch image contains exactly
  `/aresos.jar`. The image label binds the producer revision, identity, and
  jar hash to the digest. The push step compares the checked digest and jar hash
  again, checks package privacy, rejects an existing tag, preserves the
  digest on upload, and reads it back. It prints a JSON object with the
  exact fields for the existing jar row. The registry helpers are shared with
  the Fedora store.
- `os/ci/pull-mod-store.sh` verifies the raw registry manifest digest, the
  local Podman digest, the producer label, and the extracted jar. It stages
  the jar in a separate local build context and removes the registry sign-in
  before extraction.
  `os/ci/check-build.sh` checks the exact prebuilt receipt and its installed
  pin, and fails if a release log shows `MOD_JAR_BUILT`. The source check
  fails on a hash mismatch for the same pinned identity.
- The workflow's `mod-store` job uses the same branch and dispatch limits as
  `package-store`, with its own concurrency group. It has read access to
  contents and write access to packages. Only its push step gets the token.
  This step leaves the real lock bytes untouched for the lead's pin commit.
  `mod/` and `.github/workflows/mod.yml` are unchanged in the diff.

### Lock readers and historical routes

I searched tracked references to `desktop.lock.json`, `MOD_JAR_`, and the
release build entry points and read the matching code. The image fetch and
configure steps in `os/build.sh`, the runtime `aresos-desktop` loader,
`os/ci/check-image.sh`, `image-checks.sh`, and the release and VM readers in
`check-resolve.sh`, `release28_walk.py`, `overlay/checks.py` and
`overlay/guardian.py` either use specific fields or copy/compare the whole
lock. The desktop schema stays 1. `aresos-desktop-java` uses the independently
named runtime `desktop.lock` file for process coordination. The package 25 rig in `reviews/25-guardian/rig/check.py` passes the lock
to the desktop world check and copies the full lock. The builder image
tool inventory reader uses the row's `builder`. The build qualifier uses its
version and SHA-256. The release 28 and 29 rules in `release_diff.py` use the
jar SHA-256 and also check the full desktop lock against the reviewed bytes.
Their branch-delta allowance `jar_pin_only` permits replacing only
`sha256`. A release 30 comparator reusing that allowance needs to account for
`prebuilt`. The release 30 image-source list needs `os/mod-build.sh` and
`os/mod_store.py` in addition to the paths in `IMAGE_SOURCES_29`. The
existing runtime and image checks can consume the additional field. The
image's `aresos-mod.json` still records the image source revision,
whose mod tree matches the producer's tree. The producer revision goes in
`prebuilt` and the build receipt.

| Historical ref checked | Mod behavior on that ref |
| --- | --- |
| `pkg/13-keyboard-layout` at `5b0e5bd3` | `os/ci/build_tools.py launch` builds the keyboard overlay. The ref predates the mod stage. |
| `pkg/27-first-update-release` at `be947112` | The ref's own `check-build.sh` and Containerfile build the earlier OS layout without a mod stage. |
| `pkg/42-release-28` at `46b58258` | Publish and dry run use that ref's `check-build.sh build` and source-built, hash-pinned mod stage. |
| `pkg/331-release-29` at `b18343d4` | Publish and dry run use that ref's `check-build.sh build` and source-built, hash-pinned mod stage. |

## Verified

### Jar bytes and offline release stage

Rootless Podman 5.8.7 used worktree-local vfs storage and
`--cgroup-manager=cgroupfs`. The first run with the default cgroup manager
stopped at container creation with `sd-bus call: Process org.freedesktop.systemd1
exited with status 1`. I reran with cgroupfs. Both runs used
`podman build --pull=never --no-cache --layers=false --target mod` with the
same revision arg and separate clean Gradle homes. The old stage was extracted
from `origin/main` at `c1ba31341d0b629948694eb0536e41d2e562a8ee`. The new stage
was extracted from this branch. Both received the same `mod/` from
`git archive d6d66588349fb524a6dda1f95c66ab9ba9496f8f mod` via a scratch
source stage so the large Bazzite base was unnecessary. Both used the same
digest-pinned Temurin image and executed the real Gradle wrapper through
`:jar`.

- Old stage printed `BUILD SUCCESSFUL in 1m 8s` and
  `6 actionable tasks: 6 executed`.
- Moved stage printed `BUILD SUCCESSFUL in 1m 9s` and
  `6 actionable tasks: 6 executed`.
- Both printed `MOD_JAR_BUILT 211711fe8ef066929c616930e27e43492454f41378fcd0fda6d8de8469610583 from d6d66588349fb524a6dda1f95c66ab9ba9496f8f`.
  `cmp` exited 0 and `sha256sum` printed that hash for both jars.
- The existing lock's SHA-256 is `4846c24fbdd5fd69000bd68a4bac26a011aba6e3c6c8f8324852978aba00ab5f`.
  The comparison proves that the move preserves bytes for the tested source
  tree. The lead qualifies that tree and renews the lock after the hosted fill.

A separate `podman build --network=none --pull=never --no-cache --layers=false
--target mod` fixture used the release selector and instructions with a small
Python base standing in for Bazzite. It refused the real unpinned lock and
printed `MOD_STORE_REFUSED desktop.lock.json has no prebuilt pin for aresos.jar.
Run check_build=mod-store and renew the aresos.jar row in os/minecraft/desktop.lock.json.`
With a synthetic pin and the compared jar as the named context, it printed
`MOD_JAR_PREBUILT 211711fe8ef066929c616930e27e43492454f41378fcd0fda6d8de8469610583 tree 49e08cb705ce5d877677cc15d406c023e5963102 from d6d66588349fb524a6dda1f95c66ab9ba9496f8f run 42`.
The log had no Gradle command or `MOD_JAR_BUILT` and `cmp` matched the output
to the source-built jar. The runner's [Podman 4.9.3 documentation](https://docs.podman.io/en/v4.9.3/markdown/podman-build.1.html#build-context-name-value)
specifies the same named-context precedence as this fixture. After aligning
the lock path in both contexts, I repeated the offline build. It again
refused the unpinned lock, and the pinned fixture emitted
`MOD_JAR_PREBUILT 0fc087b2c520735949c45594e020a00d740c36036f3fcf71a5f8aa9d9510f585 tree 49e08cb705ce5d877677cc15d406c023e5963102 from 769a7bb49a0b5b1636de925d54ed16c7eaa65765 run 42`.
The supplied fixture bytes matched the extracted output and the release
log again contained no Gradle command.

### Checkout and regression checks

`python3 -B reviews/27-first-update-release/rebind.py pending '368d adds the source qualification job and the prebuilt release mod path'`
printed `pending: 18 bound files differ from the active bindings, 0 removed`.
The queue records the new workflow bytes. `bash -n` on all changed shell
scripts and `git diff --check` exited 0 with no output. Python AST and YAML
parsing printed `Python sources and workflow parse`. The unpinned checkout
passed through the real identity command and its reference command exited 1
with `MOD_STORE_REFUSED desktop.lock.json has no prebuilt pin for aresos.jar`.
I removed the isolated image stores, downloaded layers and jar fixtures.
`find .work -type f -size +500M` printed no paths.

I searched the affected scripts, workflow and Containerfile references across
`os/tests` and ran each of the following with
`python3 -B -m unittest discover -s os/tests -p '<file>'`, one module at a
time. For `test_ways_back_model.py`, I added
`-k test_hosted_checks_explore_the_slice_and_a_parallel_job_the_full_model_when_selected`
to exercise its workflow parser. The final runs reported 1327 tests across
37 modules with 1 skip.

| Module | Observed output |
| --- | --- |
| `test_mod_store.py` | `Ran 12 tests in 1.887s`, `OK` |
| `test_aresos_desktop.py` | `Ran 233 tests in 264.609s`, `OK (skipped=1)` |
| `test_r29_image.py` | `Ran 10 tests in 0.005s`, `OK` |
| `test_release28.py` | `Ran 94 tests in 78.308s`, `OK` |
| `test_release29_workflow.py` | `Ran 31 tests in 2.822s`, `OK` |
| `test_ci_api_permissions.py` | `Ran 4 tests in 8.879s`, `OK` |
| `test_labwc_stage.py` | `Ran 147 tests in 17.605s`, `OK` |
| `test_package_store.py` | `Ran 54 tests in 15.014s`, `OK` |
| `test_checkout_sources.py` | `Ran 10 tests in 1.068s`, `OK` |
| `test_release29.py` | `Ran 46 tests in 102.642s`, `OK` |
| `test_check_build.py` | `Ran 1 test in 0.009s`, `OK` |
| `test_control_image.py` | `Ran 49 tests in 6.415s`, `OK` |
| `test_console_keymap.py` | `Ran 21 tests in 0.027s`, `OK` |
| `test_guardian_vm.py` | `Ran 20 tests in 0.507s`, `OK` |
| `test_ci_step_environment.py` | `Ran 4 tests in 32.024s`, `OK` |
| `test_owner_guard.py` | `Ran 12 tests in 0.082s`, `OK` |
| `test_bench_dispatch.py` | `Ran 7 tests in 0.282s`, `OK` |
| `test_owner_staged_release.py` | `Ran 7 tests in 0.079s`, `OK` |
| `test_owner_capabilities.py` | `Ran 6 tests in 0.187s`, `OK` |
| `test_owner_login.py` | `Ran 18 tests in 1.477s`, `OK` |
| `test_build_tools.py` | `Ran 6 tests in 0.173s`, `OK` |
| `test_rehearsal_budget.py` | `Ran 6 tests in 0.118s`, `OK` |
| `test_release28_control.py` | `Ran 15 tests in 5.246s`, `OK` |
| `test_rehearsal_auth.py` | `Ran 9 tests in 0.131s`, `OK` |
| `test_owner_devices_native.py` | `Ran 14 tests in 1.874s`, `OK` |
| `test_ways_back_probe.py` | `Ran 57 tests in 142.030s`, `OK` |
| `test_ways_back_model.py` (workflow-selection test) | `Ran 1 test in 0.061s`, `OK` |
| `test_bench_release_layers.py` | `Ran 3 tests in 0.217s`, `OK` |
| `test_toolchain_mirror.py` | `Ran 61 tests in 64.438s`, `OK` |
| `test_owner_path.py` | `Ran 51 tests in 1.849s`, `OK` |
| `test_probe_native.py` | `Ran 4 tests in 0.002s`, `OK` |
| `test_release27.py` | `Ran 41 tests in 7.277s`, `OK` |
| `test_control_vm.py` | `Ran 110 tests in 3.106s`, `OK` |
| `test_input_portal_layers.py` | `Ran 6 tests in 0.299s`, `OK` |
| `test_shell_assertions.py` | `Ran 10 tests in 3.342s`, `OK` |
| `test_everyday_account.py` | `Ran 37 tests in 0.076s`, `OK` |
| `test_aresos_guardian.py` | `Ran 110 tests in 7.632s`, `OK` |

The first desktop run printed `Ran 233 tests in 274.328s` and
`FAILED (failures=1, skipped=1)` because a test expected two scoped build
kind defaults. The assertion now requires the global selector and both
existing stage defaults to be release. The first Control image run printed
`Ran 49 tests in 6.628s` and `FAILED (errors=1)` because its source-mode test
still looked in `os/build.sh`. The repaired test inspects the moved recipe
and retains the extraction assertions.

The historical R29 fixture printed `IMAGE_DIFF_PASSED: 182 changed paths,
all explained`. The repo privacy script printed
`No file holds a home path with a real user name.`

## Not verified and known limits

The hosted fill, private GHCR authorization and readback, and the complete
release image and VM run remain open. No workflow was dispatched. The local
comparison substituted the Git archive for the Bazzite source stage. The
desktop regressions exercise the extraction command with a network stand-in.
The release fixture used Podman 5.8.7. The pinned hosted runner uses Podman
4.9.3. No in-game testing was needed for the byte comparison, and no client
tests or screenshots were produced for this OS build change.

## JUDGMENT-CALL

- Use a separate Podman build context for the pulled jar. This keeps it out
  of the main `COPY .` package layer and keeps a second digest for the private
  package out of the Containerfile. The release stage uses the host's
  checkout-derived identity and independently verifies its recipe and
  builder reference. Changing the context wiring later takes a change to
  the pull/build interface and the release tests.
- Require an exact producer revision and a numeric run ID encoded as a JSON
  string. The run is provenance and the revision may differ from the image
  commit when the identity fields match.

## PLAN-GAP and open questions

The brief's goal says the release never contacts a Maven server. The mod jar
path removes Gradle and its Maven dependency downloads, including Maven
Central. The existing image package step still fetches seven pinned Fabric
Loader runtime libraries from `maven.fabricmc.net`. Those downloads are part
of the live-input list and the mod store contains the AresOS jar alone.

The release 30 publish and dry-run jobs have no selector in the current
workflow. The brief leaves those jobs for the release cut. Their wiring
needs both authenticated pulls before the token-free build, a release
guard, and review of the new lock shape in the release diff. The frozen
release refs continue to use their existing entry points. Add the new cut
ref to the store-job denylist when it is defined.

## Also list, don't solve

| Live input | Pin or verification | Retry or other source |
| --- | --- | --- |
| GitHub source archive for the mod, Control and input portal | Full source commit in the codeload URL. The response SHA-256 is logged in `MOD_SOURCE`. The release's mod tree identity comes from Git. | curl `--retry 3`. One source. |
| labwc SRPM and build dependencies | `os/labwc/labwc.lock.json` pins the SRPM SHA-256, RPM NEVRAs and hashes, the builder base, patches and result. | curl `--retry 3`. Dependency requests fall back to Fedora's updates archive for the handled Koji miss. The SRPM has one URL. |
| Input portal's Debian packages | Signed Debian snapshot and exact package versions in `os/input-portal/toolchain.env`. | APT `Acquire::Retries=3`. One snapshot archive. |
| Input portal's Rust crates | `cargo fetch --locked` uses `Cargo.lock` and its checksums. The release also checks the built portal against `os/manifest/input-portal.sha256`. | Cargo's own network retry behavior, no added retry or second source. The build and tests are offline after fetch. |
| Control Python wheels | `control/requirements.lock` pins versions and allowed hashes. Pip uses `--require-hashes` and wheels only. | Pip's own retry behavior, no alternate configured index. |
| Chrome RPM | `os/google-chrome.lock.json` pins URL, NEVRA and SHA-256, plus the signing key hash and fingerprint. | curl `--retry 3`. One Google URL. |
| GitHub CLI RPM | `os/gh.lock.json` pins URL, NEVRA, RPM, signing key, binary and licence hashes. The build extracts the verified binary. | curl `--retry 3`. One GitHub release URL. |
| Prism, Fabric Loader libraries, Fabric API, and Prism's Minecraft and LWJGL component metadata | `os/minecraft/desktop.lock.json` pins URL, SHA-256 and size for each. Minecraft itself is downloaded at first use, outside the image build. | curl `--retry 3` per file. One URL per pin. |
| Bazzite, Fedora labwc builder, Rust portal builder, Temurin mod builder and bootc VM disk builder | OCI digests in `os/Containerfile` and `os/manifest/base.json`, with builder references cross-checked against the appropriate locks. The hosted build verifies Bazzite's pinned signing key. Temurin is only used on source build and qualification paths. | Podman's normal pulls and local image storage. No independent registry fallback is configured. |
| Private Fedora and mod stores | Fedora's OCI digest is in the Containerfile and each RPM is signed and hashed. The mod digest and jar hash are in the desktop lock. | A miss stops the build. Store renewal uses a separate fill. |
| Gradle wrapper, Loom, Minecraft build inputs and Maven libraries | Source check and fill only. Versions and the Gradle wrapper distribution checksum are in `mod/`. Repositories are configured in the mod build and by Loom. | Two whole-invocation retries share the same Gradle home. No project dependency mirror. |
| Hosted runner tools, separate from the image inputs | The runner tool lock and signed Ubuntu snapshot in `os/ci/install-tools.sh`. | The existing signed tool mirror can supply that snapshot. The workflow falls back to the snapshot route. |

## For release 30

**Written gate for every cut.** Before the dry run, require one green
`check_build=build` run on content with the same mod build identity as the
cut. Its build log must have both `MOD_JAR_BUILT` and `MOD_JAR_PINNED` with the
reviewed jar hash. A green fill by itself does not satisfy the gate.

After the independent review and the lead's workflow diff review, run these
in order. Use the reviewed integration branch before cutting the release
branch. Run one job at a time and wait for success before the next step.

1. Dispatch the fill and wait for its receipt.

   ```bash
   branch=$(git branch --show-current)
   gh workflow run os-image.yml --ref "$branch" -f check_build=mod-store
   gh run list --workflow os-image.yml --branch "$branch" --limit 5
   read -r -p 'Fill run ID? ' fill_run
   mkdir -p .work
   gh run watch "$fill_run" --exit-status --interval 60 &&
     gh run view "$fill_run" --log > .work/mod-fill.log &&
     jq -eRn '[inputs | split("\t")[2] // "" | sub("^[^ ]+ "; "") | fromjson? |
               objects | select(has("sha256") and has("prebuilt"))] |
              if length == 1 then .[0] else error("expected one mod store pin") end' \
       .work/mod-fill.log > .work/mod-pin.json
   ```

2. Commit the pin in the single lock row and push it.

   ```bash
   lock=os/minecraft/desktop.lock.json
   jq -e --slurpfile pin .work/mod-pin.json \
      '(.mods[] | select(.file == "aresos.jar")) |= (. + ($pin[0] // error("missing mod store pin")))' \
      "$lock" > .work/desktop.lock.json &&
     mv .work/desktop.lock.json "$lock"
   python3 -I -B os/mod_store.py reference "$(git rev-parse HEAD)"
   git diff -- "$lock"
   git add -- "$lock"
   git commit -m 'Pin the qualified AresOS mod jar for release 30' -- "$lock"
   git push origin "$branch"
   ```

3. Run the independent source build on the pinned head and require the source
   and pinned markers.

   ```bash
   gh workflow run os-image.yml --ref "$branch" -f check_build=build
   gh run list --workflow os-image.yml --branch "$branch" --limit 5
   read -r -p 'Source build run ID? ' build_run
   gh run watch "$build_run" --exit-status --interval 60 &&
     gh run view "$build_run" --log > .work/mod-source-build.log &&
     jar_hash=$(jq -er '.mods[] | select(.file == "aresos.jar") | .sha256' "$lock") &&
     grep -F "MOD_JAR_BUILT $jar_hash from " .work/mod-source-build.log &&
     grep -F "MOD_JAR_PINNED $jar_hash" .work/mod-source-build.log &&
     python3 -I -B os/mod_store.py identity "$(git rev-parse HEAD)"
   ```

4. Run checks on the final head.

   ```bash
   gh workflow run os-image.yml --ref "$branch" -f checks_only=true
   gh run list --workflow os-image.yml --branch "$branch" --limit 5
   read -r -p 'Checks run ID? ' checks_run
   gh run watch "$checks_run" --exit-status --interval 60
   ```

5. At the release 30 cut, verify the identity still matches the green source
   check, then use the release 30 dry-run dispatch once its selector exists.
   Its runner executes the following commands in separate steps. Give the
   first two steps packages-read authentication through `GH_TOKEN`.
   Run the final step without a registry token.

   ```bash
   bash os/ci/pull-package-store.sh
   bash os/ci/pull-mod-store.sh
   bash os/ci/check-build.sh build
   ```

   Expect a prebuilt receipt and the matching `MOD_JAR_PINNED` line. If any
   identity field has changed, renew on an integration branch and repeat the
   gate before using a dry-run attempt.

## Fix round 1

The store image now carries an `io.aresos.mod` JSON label with the producer
revision, identity, and jar SHA-256. The release pull verifies it against the
pin before mounting the image. The checkout and store use the same identity
comparison. The same checkout identity with different jar bytes now fails the
source build gate. A different identity or a missing prebuilt pin still
produces the warning. The identity also covers the uncommented
`mod-throwaway` instructions and the root `.gitattributes`.

The tests cover the release stage and the arguments handed to Podman, and
drive both fill scripts through local stand-ins. The README and release 30
instructions extract the compact receipt from a GitHub job log, update the jar
row with `jq`, and find the required source and pin markers with `grep`.
The configure messages describe installing a store jar on the release path.
The font-cache test locates configure by its mod install command.
The release 30 source list above records the two new image files.

### Broken copies and branch results

I ran each code mutation separately under `.work/fix-368d/` using
`python3 -B -m unittest discover -s os/tests -p 'test_mod_store.py' -k <test>`.
All 25 runs ended with `FAILED` from the intended assertions. The same tests
passed together on the branch. The scratch logs are under
`.work/fix-368d/mutations/`.

| Point | Broken copy and observed failure | Branch check |
| --- | --- | --- |
| 1. Producer label | Removing the build label gave `'' != 'io.aresos.mod'`. Skipping the pull comparison accepted an edited revision with exit 0 and `MOD_STORE_PULLED`. An edited hash reached the mounted jar hash check. | The label matched the producer and jar. A missing label or a mismatch in revision, hash, or mod tree stopped the pull before mount. |
| 2. Source gate | Without the gate call, the same-identity case printed the warning and reached the image-check stand-in, exiting 3 where the test expected 1. | The same-identity case exited 1 with `MOD_JAR_UNPINNED for the pinned build identity`. The two warning cases reached the stand-in. |
| 3. Identity inputs | Ignoring the stage's `ENV JAVA_TOOL_OPTIONS` or the root attributes let the old pin through with exit 0. Including comments changed the identity on a comment-only edit. | The changed instruction and changed attributes were refused with `identity stage_sha256 differs` and `identity attributes_sha256 differs`. A comment-only edit kept the identity. |
| 4. Release wiring | The five Containerfile copies failed exact-line assertions for the throwaway command, copy from the Gradle stage, missing context copy, missing identity ARG, and throwaway default. Two further copies failed the Podman argument assertion for a missing named context or checkout argument. Dropping the whole argument array also failed. | Both the release stage and the actual argument vector passed. |
| 5. Fill | The eleven broken copies and their failures are below. | The scripts qualified two builds, staged one jar, printed the checked digest and compact pin, and kept the fixture token out of child environments except for the required authentication. |
| 6. Commands | The two old docs failed the receipt-extraction check. Passing the prefixed log to `jq` directly exited 5 with a parse error. On the system PATH, `rg` exited 127 with `command not found`. | Both documented command sequences extracted one receipt and updated only the scratch jar row. Their `grep` checks exited 1 without the pin marker and 0 with it. |
| 7. Configure text and source list | The old files failed with `configure comment still describes the release jar as source-built` and `both release 30 image-source paths must be listed`. | The configure text names the pinned store and the report lists `os/mod-build.sh` and `os/mod_store.py`. |

| Fill mutation | Observed failure |
| --- | --- |
| Skip build 2 and copy jar 1 to both paths | The stand-in recorded only `localhost/aresos-mod:1`. The test expected both build tags. |
| Skip the equal-bytes check | Different jar bytes yielded exit 0 and `MOD_STORE_BUILT`. |
| Skip the image inventory check | A store containing an extra file yielded exit 0 and `MOD_STORE_BUILT`. |
| Bypass the job, event, repository and ref guard | Disallowed inputs reached the fake push and printed `MOD_STORE_PUSHED`. |
| Bypass the historical branch guard | Historical refs reached the fake push and printed `MOD_STORE_PUSHED`. |
| Remove the privacy check before push | The public-package case reached the stand-in `podman login` and `skopeo copy`. |
| Skip comparison of the qualified digest and hash | Changing the digest and changing both jar copies each yielded exit 0 and `MOD_STORE_PUSHED`. |
| Skip the checkout comparison | A commit after qualification reached the fake push and printed `MOD_STORE_PUSHED`. |
| Drop run and attempt from the tag | The receipt had `MOD_STORE_TAG mod-4bb7f60526ad` where the test expected `mod-4bb7f60526ad-42-3`. |
| Export the token | The build stand-in stopped with `AssertionError: exported fixture token`. |
| Skip the registry digest readback comparison | The wrong manifest yielded exit 0 and `MOD_STORE_PUSHED`. |

For point 6 I saved the output of `gh run view 47016043576 --log` and appended
a synthetic receipt with the same job, step, and timestamp prefix. I used the
saved run's `MOD_JAR_BUILT` marker and added a matching synthetic
`MOD_JAR_PINNED` marker for the passing case. The documentation checks used
scratch copies of the lock and a stand-in for `gh` that returned those saved
logs.

I ran the affected modules one at a time from the repo root with
`python3 -B -m unittest discover -s os/tests -p '<file>'`.

| Module | Observed output |
| --- | --- |
| `test_check_build.py` | `Ran 1 test in 0.010s`, `OK` |
| `test_mod_store.py` | `Ran 26 tests in 9.623s`, `OK` |
| `test_aresos_desktop.py` | `Ran 233 tests in 239.612s`, `FAILED (errors=1, skipped=1)` |

The desktop run found one error in the font-cache ordering test. It looked up
the old configure comment and raised `ValueError: substring not found`. I
switched the test to the same configure command used by the jar-pin tests.
An isolated AST-based check of the actual test method reproduced the old
error and printed `Configure command anchor: font-cache order assertions passed`
with the fix. The full desktop module ran once as requested.

`bash -n` on all four changed shell scripts and `git diff --check` exited 0.
The repo privacy check printed `No file holds a home path with a real user name.`
No changed file was in the active source bindings, so the pending-rebind record
needed no refresh. `find .work -type f -size +500M` printed no paths.

### Still open

The first hosted fill, real OCI label and digest round trip through the private
registry, real pin commit, independent source gate on that pin, and the release
30 dry run and VM remain open. The same-machine fill and pull digest refusal
from review point 8 remains a known limit. The hosted steps run on separate
runners. The corrected font-cache assertion passed in isolation and the
desktop result above is the only full-module run.
