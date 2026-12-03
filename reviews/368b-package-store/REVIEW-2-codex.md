# 368b step 2, review 2a (Codex gpt-6.2-sol, xhigh, fresh context) on `7d373e7b`

## Findings for PR #205 at `7d373e7b`

1. **Should-fix — Resolve publishes a candidate after DNF rejects it.** `os/ci/check-resolve.sh:264` writes the candidate before the offline transaction preview at `os/ci/check-resolve.sh:274`. The script ignores the preview’s exit status. I reproduced a missing Chrome dependency with a stand-in. The candidate remained available and resolve exited 0. A maintainer can fill and repin the store, then hit the same dependency failure during the build. Validate the candidate with a resolve-only DNF transaction using the **pinned** Chrome RPM and all repositories disabled. Publish the candidate only after that succeeds.

2. **Should-fix — The tests pass with the build’s package guards disconnected.** I removed the RPM verifier at `os/build.sh:354`, the inventory comparison at `os/build.sh:598`, and the layer scan call at `os/ci/check-image.sh:19` in scratch copies. The focused tests still passed. A disconnected release verifier would also drop the Deskflow receipt gate. Add tests through the build and image-check entry points that require a bad RPM or receipt to stop before DNF, a wrong inventory to stop before the labwc swap, and an RPM hidden by a later layer to stop the image check.

3. **Should-fix — The Deskflow renewal instructions omit two required edits.** `os/README.md:91` says to review the receipt in `os/deskflow-stable.json`, while `os/deskflow-rpm.sh:56` only prints it. Updating the shell pin and running stable resolve leaves both the old receipt and the old package lock committed. Filling at that point can rebuild the old store, and the old lock and receipt still pass the release gate. Tell the maintainer to copy the new Deskflow row into `os/packages.lock.json` and commit the reviewed `DESKFLOW_RESOLVED` tuple and run ID into `os/deskflow-stable.json` before filling.

Two low-harm limits surfaced in fixtures:

- **Nit — Same-filename renewal fails closed.** `os/ci/package_store.py:70` reuses the old RPM by filename. An epoch-only change keeps the filename, so the fill selects the old bytes and fails the final hash check without trying the replacement. If this case arises, reuse prior-store files only when their hashes match the new lock.
- **Nit — The transaction check allows side-by-side versions.** `os/locked_rpms.py:157` accepts the expected addition if a different installed version of the same name and architecture remains alongside it. I reproduced that with synthetic inventories. The current RPMs declare no install-only capability. To enforce a single version for these packages, check the final inventory for each added name and architecture.

## Verified

The release verifier accepted all 32 saved RPMs and the real Deskflow receipt with its explicit `0:` epoch. The recorded transaction fixture passed with 33 additions and 11 upgrades. Missing, extra, duplicate, removed, and downgraded package fixtures were refused. The current build installs from the read-only, digest-pinned mount with all DNF repositories disabled. Chrome keeps its separate pin, and gh is verified and extracted. I traced the four full-build modes, both standalone targets, and the historical release refs. The store token is scoped to the pre-pull step.

Twelve test modules and the 12 focused desktop wiring tests passed. The sandbox denied Unix socket creation in the package-store signing fixtures and 44 desktop tests, and denied rootless Podman’s UID mapping. The hosted build and the installed inventory comparison against signed R29 remain pending. Scratch evidence is under `.work/review-s2-codex/`. The tracked worktree is clean.

CHANGES-NEEDED
