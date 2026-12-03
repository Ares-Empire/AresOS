# 368d, review 1 (fresh Claude Opus 5.5 agent) on `5fc23f46`

Shortened by the lead. Verdict: CHANGES-NEEDED, nothing blocking.

**What works.** The reviewer ran the branch's own fill, pin, pull and release build in one Ubuntu 24.04 container with the runner's Podman
4.9.3 and skopeo 1.13.3, a stand-in registry inside it, and stand-ins for Bazzite, the JDK, Gradle and the later stages. The release route
never touched the JDK stage. A wrong, extra, missing or stale jar, a missing context and an identity for another revision were all
refused. Moving the code out of `os/build.sh` and `package-store.sh` changed nothing it could find.

**Should-fix**

1. **A hand-edited pin ships an old jar, and the gate run stays green** (`os/ci/check-build.sh:81-83`, `os/mod_store.py:48-61`). The identity
   is only text in the lock. After a change in `mod/`, editing `prebuilt.identity.mod_tree` to the new tree got the old jar through the
   pull, the release build and its log checks. The gate's source build printed `MOD_JAR_UNPINNED` as a warning and went on.
2. **Two things that can change the jar's bytes aren't in the identity** (`os/mod_store.py:41-61`): the other lines of the `mod-throwaway`
   stage (an added `ENV JAVA_TOOL_OPTIONS` was accepted), and the root `.gitattributes`, which the Git archive applies.
3. **No test covers the release stage's wiring** (`os/Containerfile:20-26`, `os/ci/check-build.sh:53,67`). Seven broken copies passed. They
   fail closed, but only at release 30's dry run.

**Nits and known limits**

4. Nothing tests the fill scripts: ten broken copies of `mod-store.sh` and `build-mod.sh` passed.
5. Two commands in the report fail as written: `rg` isn't on the laptop, and `gh run view --log` puts columns before the JSON. `os/README.md`
   says to copy the values but gives no command.
6. `os/build.sh:559`, `:578` and `:581` still say the mod stage built the jar from this commit.
7. Release 30's image-source list needs `os/mod-build.sh` and `os/mod_store.py`; `IMAGE_SOURCES_29` has neither.
8. Known limit: filling and pulling on the same machine fails with a digest message. Hosted runners are separate.

Of 80 broken copies, 52 were caught and 28 missed: the 17 of points 3 and 4, the `ENV` line of point 2 and 10 smaller ones, mostly second
checks behind another check.
