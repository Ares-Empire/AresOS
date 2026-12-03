# Package 368d: a release takes the mod jar that was built and checked before it

Topic desktop, for release 30. Planned by linux-desktop (Claude Opus 5.5) with the release lead. The first plan, a store for the Gradle
dependencies, is dropped: `reviews/368d-prebuilt-mod/PLAN-CHECK-1.md` says why.

## Why

Every image build builds the Minecraft mod with an empty Gradle home. Gradle then fetches itself, Fabric Loom and about 350 library files
from public servers. Maven Central answers a shared GitHub runner with "429 Too Many Requests" now and then. That cost release 29 one of
its two publish attempts and failed hosted build 47007763157 on 2026-12-03.

The jar is ours, 715 KB, reproducible, and a release already accepts only its pinned hash (`os/minecraft/desktop.lock.json`). So a release
doesn't have to build it again. It can take the exact file that a hosted job built twice from the same sources.

## Goal

A release build and its dry run never start Gradle and never contact a Maven server. They take one jar from our private storage and accept
it only if its hash is the pinned one and the release commit has the same sources and the same build recipe the jar was built with.

## Design

1. **Pin** (`os/minecraft/desktop.lock.json`, the `aresos.jar` row). Next to `sha256`, a `prebuilt` part: `image` (the store reference by
   digest), `revision` (the commit it was built from), `run` (the hosted run) and the **identity**, which is everything that decides the
   jar's bytes (release lead's condition):
   - the git tree id of `mod/` (it holds the Gradle, Loom, loader and Fabric API versions);
   - the SHA-256 of the script that builds the jar and of `os/ci/build-mod.sh`;
   - the builder image by digest, which is also the JDK's pin.

   `os/build.sh` changes with nearly every package, so its `source` and `mod` modes move to a small script of their own. Otherwise every
   unrelated edit would need a new fill. One function computes the identity from a checkout, and the fill and the release both use it.
2. **Store:** a data-only image in the existing private package `ghcr.io/ares-empire/aresos`, holding `aresos.jar` and nothing else, under
   a new tag `mod-<first 12 of the hash>-<run>-<attempt>`. No new package, nothing overwritten or deleted, no Mojang or third-party file.
3. **Fill:** a hosted job of its own, `check_build=mod-store`, with the same limits as `package-store` (its choice alone, no release
   branch, `packages: write` and nothing else, the token only in the push step). It runs `os/ci/build-mod.sh --twice`, requires equal
   bytes, pushes, reads the digest back and prints the four values to pin. A 429 here costs a rerun, not a publish attempt.
4. **Pull:** a script like `os/ci/pull-package-store.sh`, with the token in its own step, before the build. It checks the digest and puts
   the jar where the Containerfile's `mod` stage finds it. The build itself gets no token.
5. **Build:** with `ARESOS_BUILD_KIND=release` the `mod` stage takes the prebuilt jar and never starts Gradle. A missing jar, another hash
   or any difference in the identity stops the release with a line that names the part that differs and what to renew. With `throwaway` it builds from source as today, so a
   changed mod is always really built in checks. The hash check in the `configure` step stays.
6. **Log lines** that `os/ci/check-build.sh` requires: for a release `MOD_JAR_PREBUILT <hash> tree <mod tree> from <revision> run <run>` and
   `MOD_JAR_PINNED`, and no `MOD_JAR_BUILT`. For a throwaway build the lines stay as they are.
7. **Throwaway builds** repeat a failed Gradle run up to two times with a pause, in the same Gradle home, so a 429 only has to let the
   missing files through.

## Must stay true

- `os/manifest` records and what they mean: `aresos-mod.json` still names the image's commit, whose `mod/` is the jar's source.
- The jar's bytes. `mod/` is not touched, and neither are `mod.yml` and the visitors' way to build the mod.
- The historical release jobs (13, 27, 28, 29) use their own refs and routes. Some share `os/ci/check-build.sh` and `os/build.sh`; say in
  the report how each of them behaves.
- `os/ci/package_store.py` refuses a Containerfile with two digests of the package. The jar's pin is therefore in the lock, not there.

## Tests

Each of these has a test that fails when its check is removed: wrong hash, each part of the identity changed on its own, missing jar, an extra file in the store,
Gradle started in a release build, a release log without `MOD_JAR_PREBUILT`, the job's limits, the token outside its steps. One test runs
the release path of the `mod` mode with no `gradlew` at all.

## Order and checks

- The builder is Codex, in one step. It pushes and stops; it dispatches nothing.
- A fresh Claude agent reviews it, because it decides which jar a release ships. The release lead reads the `os/` and workflow diff.
- Then, one at a time on the final head: `check_build=mod-store`, the pin commit, `check_build=build`, `checks_only`.
- Release 30's dry run is the first full run of the release path. If the identity changes before the cut, the fill and the pin are repeated.
- **Written gate for every cut** (release lead's condition; in the report's part for release 30 and in `os/README.md`): before a dry run, one
  green `check_build=build` on content with the same identity has built the jar from source and printed `MOD_JAR_PINNED`. So the fill job
  is never the only one that says what the jar is.

## Also list, don't solve

In the report: what else an image build fetches live (labwc's inputs, Debian's snapshot archive and crates.io for the input portal, Python
wheels for Control, Chrome, Prism Launcher and the other downloads in `os/build.sh`, the source archive, the base images), what pins each,
and whether it has a retry or a second source.
