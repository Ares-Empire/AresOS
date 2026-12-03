# 368b step 2, review 2b (fresh Claude Opus 5.5 agent) on `7d373e7b`

Shortened by the lead; findings and results are the reviewer's.

**Nothing blocking.** No wrong byte or package, no token leak and no loosened guard.

## Should-fix

1. **Once Fedora replaces Deskflow 1.27.0, no pin can be renewed through resolve, not even Java** (`os/deskflow-rpm.sh:34-42`,
   `os/ci/check-resolve.sh:251-254`). `resolve_lock.py` succeeds, then the Deskflow part finds no repository for the pin and exits 1,
   so no candidate lock is written. Builds go on, but a Java security renewal would wait for a Deskflow change and its review. The
   reason stands only in `candidate.txt`, not in the job's log. Reproduced with live Fedora data and a pin Fedora doesn't serve.
   *Fix:* in `resolve` mode only, a successful query with an empty answer keeps the lock's Deskflow row and says so. A failed query
   stays a failure, and `resolve-deskflow-stable` stays strict.
2. **The Deskflow steps in `os/README.md:91-96` fail if followed literally.** The lock row is never mentioned. The SHA-256 must be
   known before the resolve, and a wrong one never prints the real digest. Nothing writes `os/deskflow-stable.json`. The tests that pin
   the old Deskflow aren't named (`test_check_resolve`, `test_package_store`, `test_r29_image`; two places in `image-checks.sh`). A new
   base is missing too: rows the new Bazzite already contains must leave the lock before the fill, or the build refuses
   (`os/locked_rpms.py:159`, simulated with util-linux).
3. **No test notices if `os/build.sh` stops calling the checker** (`os/build.sh:354`, `:598`, `os/ci/deskflow/check_layers.py:67`).
   These broken copies passed every module that ran: the file check removed; `"${2:-release}"` replaced by `throwaway`, which switches
   off the Deskflow release gate; the before/after comparison removed; the layer scan called with an empty lock. The receipt line
   prints in both modes, so a switched-off gate would stay invisible in release 30's dry run too.

## For release 30

- Order: the tools step, then `pull-package-store.sh` in a step of its own with the token, then `check-build.sh build` without one.
  A job not named `check-build` builds in `release` mode.
- `test_package_store.py:1040` forbids the pull script in any other job; release 30 changes that line.
- R29's image has `var/lib/dnf/repos/{fedora,updates}-*/countme`. Images built from the store don't, so a copy of R29's image
  comparison (`release_diff.py:2572`) needs a rule for it.
- Its source list must add `os/locked_rpms.py` and `os/deskflow-stable.json`.

## What ran

- **The real package step in `release` mode** in the pinned base, with the 32 saved RPMs and the pinned Chrome, without a network (gh,
  Prism and the labwc swap left out): `LOCKED_RPMS_CHECKED 32 files`, `DESKFLOW_STABLE_RECEIPT run=46495770925`,
  `LOCKED_RPM_TRANSACTION 33 additions (including Chrome), 11 older replacements`, `BUILD EXIT 0 after 37s`. Compared with the
  laptop's `packages.txt` (R29): Deskflow and `libportal` added, labwc still Fedora's because the swap was left out, nothing else.
- **A live resolve with both Java rows listed:** only those two rows change. Without a network: `RESOLVE_REFUSED`.
- **The layer scan** on real overlay storage found a renamed store RPM that a later layer had deleted, and passed a clean image.
- **podman 4.9.3 / buildah 1.33.5**, read in source: `--pull=missing`, the bind mount from a stage and its clean-up behave as used.
- Six modules, all OK. The claim that the historical release jobs can't run again holds for R27, R28 and R29 (GitHub's run lists).

CHANGES-NEEDED
