# Package 375 comparison

- Done: release 30 compares against the pinned R29 record and its signed source revision. It checks the full path and RPM deltas, exact home and portal files, Java alternatives, both labwc rebuilds, jar pins, the after-update unit and audit, and Control and Chrome on both sides. The R30 fixture explained all 74 changed paths and its 13 tests passed. R27, R28 and R29 passed 41, 94 and 46 tests, respectively. Both source and prebuilt jar pins and all three labwc locks were also read from Git and checked locally. Pending rebinding reported 40 changed files and zero removals. The six historical tables are byte-identical.
- Interface for step 1: use `release_diff.previous_release30()` before Cosign and the pull. Pass its `reference`, `signature.identity` and `signature.issuer` to the existing verification and read path, then call `release_diff.main(tools, release='30', evidence=...)`. The comparator expects verified R29 and the candidate and base already in local image storage. The candidate `source_trees` are in `result.json` under `main` for the release record.
- Left, in order: combine with the release jobs, verify the final jar and locks, then compare the hosted candidate against signed R29. The cut requires a renewed mod pin.
- Decisions: the signed R29 image supplies the unchanged paths. The image build verifies the pinned input RPMs. The comparator checks the installed RPM records and `rpm -V` on both sides, with the single Deskflow override checked against Git. AresOS labwc build numbers come from each revision's lock and validator.
- PLAN-GAP: the first signed-image comparison must settle the actual generated path set, including DNF cache and transaction files and any desktop/icon caches. Unrecognized paths stop.

## Build-input audit

`git diff --name-status 6731aafe HEAD -- <IMAGE_SOURCES_30>` lists 69 changes before the cut.

- `os/config` (29) is covered by the individual config rules. `os/policy/updater-allowlist.json` is checked as an installed copy and paired with the B370 audit row and enable link.
- `mod` (12) contains `ShellClient.java` and eleven unit-test and protocol fixture changes. Its image outputs are the jar, pin and revision record. The 368d recipe, validator, attributes and source qualifier are included when checking the prebuilt identity.
- `os/input-portal` (13 archived inputs) covers the Rust code, Cargo files, build script and allowlist. The portal output rule checks the pin and every copied file. `UPSTREAM.md` and the harness are outside the build archive.
- `os/labwc` (3) is the capture-layer patch, stage and lock. The package checks bind the patch, binaries, build-ID links, remaining RPM payload and installed lock. 373b can advance the lock to aresos3.
- `os/packages.lock.json` and `os/ci/release28-alternatives.json` account for Deskflow/libportal and the two Java renewals. `os/deskflow-rpm.sh`, `os/deskflow-stable.json`, `os/locked_rpms.py`, the Fedora key and the package-store stage in `os/Containerfile` govern which RPMs are selected and accepted. The package inventory and exact DNF records show the resulting transaction.
- `os/.containerignore`, `os/Containerfile` and `os/build.sh` govern staging, the store, the portal install and the after-update setup. `os/manifest/input-portal.sha256` pins the executable. `control/chrome/builds.json` is shipment bookkeeping and outside Chrome's runtime build hash. The Control manifest carries the candidate image revision.
