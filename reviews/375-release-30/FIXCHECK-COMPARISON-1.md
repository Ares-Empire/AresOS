# Fix check of the comparison: Claude Opus 5.5 (2026-12-03, commit d245bde5)

A fresh reviewer. **SAFE for d245bde5**, nothing blocking, all nine points done.

- 44 near misses, each new rule, all refused; the right image passes. Installed release 29 gives the same 2,354 linker mappings as a fresh rebuild, all RPM states `normal`, all four Java alternatives `auto` without a family.
- 19 rules removed one at a time: 14 caught, 5 survive. The rules are there, only tests are missing: the linker listing's length (`zip` for `zip_longest`), the icon cache's old metadata, image links wrong but equal on both sides, the mod pins equal on both sides, Control's build, gh and vendor equality with release 29.
- Releases 27 to 29 are not weakened. Suites 41, 94, 46 and 7 tests.
- Minor: `test_release30.py` pins `dbca7c19`, which is only on 373b's branch: after its squash merge it must name the merged commit. A linker mismatch raises instead of joining `problems`, so the result names only that one.
- **The two proposed limits: accepted.** The RPM database: a changed file digest in a copy of release 29's database makes `rpm` report the header digests and Fedora's signature as BAD and skip the record, so the comparison stops. labwc is unsigned, but its binaries are pinned and its other files must equal release 29's. Trigger: a build step that writes the RPM database other than by installing a verified RPM or importing and removing a key. `packages.toml`, metadata only: builds start from the pinned base, and no step removes packages by install reason.
- Not tested: the two signed images against each other, `ldconfig` in the container, and whether `/` has equal metadata in a pulled and a locally built image; a difference there stops the comparison.
