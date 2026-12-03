# Comparison, fix round 1 (the lead, 2026-12-03)

From the two reviews of `f05f106d`. Sorted by harm, not by the reviewers' labels.

## Fix

1. **The six correct paths** (Claude 1): removal of exactly `var/lib/dnf/repos` and its two folders when they were plain folders of root before; `usr/share/deskflow` and `usr/share/deskflow/translations` as new folders of the package; `usr/share/icons/hicolor/icon-theme.cache` with its own reason, accepted only as a plain file of root and only because Deskflow's payload brings files under `hicolor`. The fixture gets the real folder shapes and stops creating what the image won't have.
2. **The linker cache** (Codex, second blocking): metadata alone doesn't show that it fits the libraries. Build a fresh cache from the candidate in scratch space (`ldconfig -C <scratch>` in the same kind of container as the other image commands: no network, read-only, `--pull=never`) and compare the parsed mappings (`ldconfig -p -C`) of both. A difference is a problem. For release 30 only.
3. **DNF's `packages.toml`** (same finding): no effect on the running system, since images are the unit of change. If the parsed state can be compared with the transaction in a few lines, do it; otherwise it stays a known limit with one sentence.
4. **The image's root folder** (Codex): `/` itself is in neither inventory. For release 30 compare its type, owner, mode and xattrs on both sides. Don't change what the old profiles see.
5. **373b's `rc.xml`** (both): the pin belongs to the revision. Accept exactly the two reviewed hashes, each with the labwc lock that goes with it: `9e3dbd8b…` without `0003-drag-after-click.patch`, `367cbc1f2312bc4bf94e0bcd07d888431b4971b8bafa0ec3b4288e5d86021cef` with it.
6. **The installed state of RPM files** (Codex, first blocking, the cheap part): every path that isn't the one net-shared Deskflow entry must have the normal state.
7. **The alternatives record** (Codex, minor): release 30 requires no family.
8. **The signer** (both): the result calls it the expected signer. The comparator doesn't verify signatures; say so where the function starts. `JAVA_REVIEW_30` gets its 40 characters.
9. **Tests** (both): one table of bad images, each refused for its own reason. At least every break that survived in the two reviews: the source list derived from `os/Containerfile` and `os/build.sh` as release 29's test does; a source problem stops `main()` for release 30; a wrong prebuilt identity; Java, Chrome and Deskflow pins; payload left by a removed RPM; an unowned old file replaced by an RPM file; metadata of generated files and of new folders; a kept `countme`; alternatives not in auto mode; only the physical public link wrong; a link that is wrong and equal on both sides; an old Java file that doesn't fit a record fixed on its own; an unmasked unit; a changed gh file; an `rc.xml` row; a changed Control file; a damaged CRX. Afterwards break each rule once and name the test that fails.

## Proposed as a known limit, for the fix check to accept or refuse

**The expected RPM records come from the candidate's own database** (Codex, first blocking). The build checks every RPM file against its SHA-256 and its signature before the install, and the build runs from reviewed files in Git without network or credentials beyond the stores. For this to hide something, a build step would have to change a file and the database record in step. Releases 27 to 29 were compared the same way. Trigger: a build step that rewrites the RPM database. Harm: a changed file of a package that release 30 replaces or adds would pass; unchanged packages are compared byte for byte with release 29.

## Help

`.work/probes/` (not in Git) has the Claude reviewer's scripts and the real RPMs of the locked Deskflow and libportal. Its paths point to its own scratch folder and need adjusting.
