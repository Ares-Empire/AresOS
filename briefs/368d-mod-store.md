# Package 368d: the mod's build dependencies from our own storage

Topic desktop, for release 30. Planned by linux-desktop (Claude Opus 5.5), agreed with the release lead on 2026-12-03. Draft until the plan
check is in.

## Why

Every image build builds the Minecraft mod in the Containerfile's `mod` stage: an empty Gradle home, then `./gradlew jar`. Gradle fetches
itself, the Fabric Loom plugin and about 350 library files from public servers each time. Maven Central answers a shared GitHub runner with
"429 Too Many Requests" now and then. That cost release 29 one of its two publish attempts and failed hosted build 47007763157 on
2026-12-03. Publish attempts are capped, so release 30 must not depend on it.

## Goal

A hosted image build takes every file of the mod build from our private store, except Minecraft's own files. Each file's SHA-256 is pinned
in the repository. The public Maven servers are used only when someone renews the pins. The mod jar's bytes don't change.

## Known facts

- The stage runs in the pinned `eclipse-temurin` JDK image, which has no curl, wget or Python (`os/minecraft/builder-tools.txt`).
- The jar is reproducible, and a release build accepts only its pinned hash (`os/minecraft/desktop.lock.json`). So an unchanged jar hash
  proves that the store changed nothing.
- The Gradle distribution comes from `services.gradle.org` and is pinned by `distributionSha256Sum`.
- On the owner's laptop, Gradle's `modules-2` cache for building and testing the mod is 109 MB. The `jar` task alone needs less.
- Loom fetches Minecraft itself (client, server, version files, some libraries) from Mojang's servers.
- Package 368b solved the same problem for Fedora RPMs. Its parts are the model: `os/ci/package-store.sh` (fill), `os/ci/package_store.py`,
  `os/ci/pull-package-store.sh` (pull with the job token, then build without it), the `locked-packages` stage and a read-only mount.

## Rules

1. **No Mojang file in the store,** neither a game file nor one derived from it (Loom's remapped or merged jars). They stay live downloads
   from Mojang, checked by the hashes in Mojang's own version files. A check refuses a store that contains one.
2. The store is a data-only image in the existing private package `ghcr.io/ares-empire/aresos`, with its own tag prefix, pinned by digest in
   `os/Containerfile`. No new package is ever created, and nothing is overwritten or deleted.
3. The build never gets a token and never falls back to a public Maven server. A missing or wrong file stops the build with a line that
   names it and points to the renewal steps.
4. Historical release jobs keep their routes. A fill job runs alone, as `package-store` does.
5. `mod/dev/build.sh`, `mod.yml` and a visitor who builds the mod from the README keep working without the store.

## Recommended design

- **Hashes:** Gradle's own dependency verification (`mod/gradle/verification-metadata.xml`, SHA-256 for every artifact and metadata file).
  It also protects the builds in rule 5.
- **Files:** a plain Maven folder layout, one file per pinned row, plus the Gradle distribution zip.
- **Use in the build:** the `mod` stage mounts the store read-only and passes a Gradle init script that points every Maven repository
  except Mojang's at that folder, for plugins and for projects. The wrapper takes the Gradle zip from the mount and still checks its hash.
- **Fill:** one hosted job resolves exactly what `jar` needs with an empty Gradle home, writes the folder, checks it against the pins,
  builds the jar once from the new store with the public Maven servers unreachable, compares the jar's hash, then pushes.

Options to weigh against this: `GRADLE_RO_DEP_CACHE` with a copied `modules-2` folder (less code, but the folder's format belongs to
Gradle's version and missing files are fetched live without a word); a public mirror of Maven Central plus the same hashes (no store, but
still someone else's server).

## Step 1: try it out first

Before any workflow change, show on the laptop, in a rootless container of the pinned JDK image:
1. Which hosts and files `./gradlew jar` uses with an empty Gradle home, sorted into "store" and "Mojang".
2. That the jar builds from the folder with only Mojang's hosts reachable, and has the same SHA-256 as the normal build of that commit.
3. That a missing file, a changed file and an unlisted file each stop the build.

If Loom can't be pointed at the folder cleanly, stop and report what it does. Don't patch Loom.

## Step 2

The fill job, the pull, the Containerfile stage, the required log lines in `os/ci/check-build.sh`, tests that fail when a check is
disconnected, and the renewal steps in `os/README.md`.

## Also name, don't solve

An image build still fetches other things from public servers: labwc's inputs (Koji, with Fedora's archive as the second source), Debian's
snapshot archive and crates.io for the input portal, Python wheels for Control, Chrome, Prism Launcher and other pinned downloads in
`os/build.sh`, and the base images. The report lists each with what pins it, whether the build retries or has a second source, and whether
it has failed a run before.

## Checks and review

- Affected `os/tests` modules on the laptop, one at a time; hosted `check_build=build` and `checks_only` on the final head.
- The builder is Codex. The reviewer is a fresh Claude agent, because a wrong file here would end up in the mod jar of a release.
- The release lead reads the `os/` and workflow diff before the merge.
