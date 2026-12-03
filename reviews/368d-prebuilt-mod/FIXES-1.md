# 368d, fix round 1 (after `REVIEW-1-claude.md`)

All of it before the first fill.

1. **The store carries its identity.** `mod-store.sh build` puts the producer's revision, identity and jar hash into a label of the store
   image. `pull-mod-store.sh` compares that label with the pin before it hands out the jar. The digest then covers the identity, and an
   edited pin is refused by the release itself, naming the part that differs.
2. **The gate fails when a pin lies.** In a throwaway build, an unpinned jar is an error when the lock's `prebuilt` identity equals this
   commit's identity: same recipe, other bytes. With another identity or no `prebuilt` part it stays today's warning. The message in
   `os/build.sh` no longer claims what a release does now.
3. **The identity covers what decides the bytes:** also the text of the `mod-throwaway` stage (without comments) and the root
   `.gitattributes`. A change to either is named like the others.
4. **Tests for the release wiring:** the exact lines of the `mod-release` stage, the selector, and the named context and identity argument
   in `check-build.sh`'s release call. The review's seven broken copies must fail.
5. **Tests for the fill:** drive `mod-store.sh` and `build-mod.sh` with stand-in tools, the way `ScriptTest` in `test_package_store.py`
   does. At least: the second build, equal bytes, the inventory check, the job and branch guards, the privacy check before the push, the
   verified digest and hash, the checkout comparison, the tag with run and attempt, the hidden token.
6. **Commands that work as typed** in the report and in `os/README.md`: one way to get the JSON out of `gh run view --log`, the `jq` step,
   and `grep` instead of `rg`. Try them on a saved log (`gh run view 47016043576 --log` shows the format).
7. **Stale comments** in `os/build.sh` (559, 578, 581), and the two new files for release 30's source list in the report.

Not now: point 8 stays a known limit in the report.

After the fixes, a fresh Claude agent checks these points and what they touch. The lead then merges main, runs the fill and commits the pin.
