Read-only recheck of B321 at `bc4c1034` (clipboard fix 2 since read 2 at `52c99893`), Codex gpt-6.2-sol high, 2026-11-29.

Lead: the delta is clean. Finding 1 is B321's dispatch accounting, not a code fault: the lead approves one more B321 dispatch so both `resolve-deskflow-stable` and `deskflow` run on B321's final head before merge.

FINDINGS

1. `reviews/321-deskflow-image/REVIEW-5-CLIPBOARD-RECHECK.md:13` assigns both merge proofs to dispatch 16. `check_build=resolve-deskflow-stable` only resolves inputs, and the Deskflow VM runs only under `check_build=deskflow`. The recorded B321 budget has one dispatch left. **Fix:** Have the lead approve one additional B321 dispatch. Run both modes on the final B321 head and record the stable `updates` receipt and the green VM result, including relogin and monitor unplug/replug, before merge. Correct the same one-dispatch instruction in `reviews/331-release-29/PROGRESS.md:1075`. Keep the R29 caps and selectors in place.

The portal delta preserves the frontend sender check, the app allow-list, and the sharing switch checks, including the recheck before returning a clipboard read descriptor. The 250 ms lookup fails closed. The Cargo changes enable test features on existing crates for the queue regression. The lock adds one dependency edge and no crate or version. `os/input-portal/src/portal.rs:676`, `os/input-portal/src/portal.rs:1060`, `os/input-portal/src/portal.rs:1521`, `os/input-portal/Cargo.toml:24`

The pinned builder and installed-binary hash checks agree with the saved `81bdc5c1…` build records. I verified all 10 pending hashes against the checkout and checked that the delta touches none of the 270 active binding paths or the 319 R29 host-receipt paths. The built binaries were absent from this worktree. I did not rerun builds or VMs. The delta leaves the guarded modes, job markers, and caps intact. R29 still needs its planned B321 classifier and source-binding updates at the cut. `os/Containerfile:34`, `os/ci/check-build.sh:78`, `os/ci/check-image.sh:37`, `os/manifest/ci/16/pending-rebind.json:26`, `os/ci/release_diff.py:2056` on R29

### Stable re-resolve

- **Required code or lock changes: none.** `os/deskflow-rpm.sh:7` enables `updates-testing` for the exact RPM only when a throwaway resolve or build cannot find it in the stable repos. The existing stable mode requires `updates` and checks the downloaded NEVRA and SHA-256 before emitting the receipt. The Deskflow row in `os/packages.lock.json:4` keeps the same bytes.
- **B321 evidence record:** Update `reviews/321-deskflow-image/PROGRESS.md` with the hosted run and its `DESKFLOW_RESOLVED repo=updates` receipt for `deskflow-0:1.27.0-1.fc44.x86_64`, SHA-256 `21a404d8bd0488fdc7ec635ed26447d623b132dc4ae3d12e5f944991ab76484b`.