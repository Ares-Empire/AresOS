1. **P1 — change to recording the change ID at intent creation.** An open intent must supersede any displayed verdict from an earlier attempt. Reuse the fsynced writer before archival, preserve the ID across retries, and support existing journals. Add `last-outcome.json` to the USB exporter’s mutable-file list or the second emergency export can refuse. [Intent](os/owner-tools/owner.py:1359) · [Writer](os/owner-tools/owner.py:1398) · [Export](os/owner-tools/media.py:147)

2. **P2 — change to consulting the latest update attempt for that digest.** An intervening `previous` or `forward` can replace the single latest outcome and erase the guard. Use the existing archives under the lock. `update again` should waive only this refusal. [Archival](os/owner-tools/owner.py:1280) · [Help rule](docs/EMERGENCY.md:30)

3. **P3 — agree.** The fingerprint-specific entry and existing under-lock current-entry check close the tools-swap race without a second lock. [Entry check](os/owner-tools/owner.py:2920)

4. **P4 — change to matching the change ID and running digest.** Keep the health check’s boot ID so yesterday’s PASS can describe yesterday accurately. Recover a missing readable result after a cut between archival and publication. Check for unfinished installation under the lock *before* `settle_tools()`. Dropping `records` and retrying only lock contention are sound. [Archive order](os/owner-tools/owner.py:1549) · [Dispatch](os/owner-tools/owner.py:2904)

5. **P5 — change to probing as `ares`.** The supervisor rejects root peers. Its status CLI returns zero even for an error reply. Require `ok: true` and a supported session state, allow account setup, and pass only the verdict back to root. Check guardian activity independently. [Peer check](os/config/usr/libexec/aresos-desktop:4950) · [CLI result](os/config/usr/libexec/aresos-desktop:5534)

6. **P6 — change to requiring a recorded finalizer result from the staging boot.** The journal can provide positive evidence. The marker write can fail, and boot completion consumes it. Missing evidence leaves finalization unconfirmed. Apply this gate wherever confirmation can be archived, including `title`. [Marker handling](os/manifest/ci/13/zero-cost/ostree-src_libostree_ostree-sysroot-deploy.c:4178) · [Consumption](os/manifest/ci/13/zero-cost/ostree-src_libostree_ostree-sysroot-deploy.c:4231)

7. **P7 — agree**, provided the exception identifies a local-copy failure after verified staging and a saved recovery title. A generic export STOP cannot establish that. [Local export](os/owner-tools/media.py:82)

8. **P8 — agree.** Post before staging and name the release shutdown removes. This covers a lost Claude session before the restart question. [Removal point](os/owner-tools/owner.py:1814)

9. **P9 — agree.** F12 removes the firmware write from R30’s approval. The existing VM evidence uses a host-written choice. [Harness](os/ci/two_disk_vm.py:66)

10. **P10 — agree.** Recheck activity and attached media after his yes. Report refusal and leave staging intact. A second login alone need not cause refusal. [Reboot checks](os/owner-tools/owner.py:1979) · [Policy](os/ci/polkit-review.json:238)

**Cross-seat judgment.** Owner 2’s needless password alone is a known limit. Its stale-success case remains blocking. I accept the stated Git, folder-size and separately authenticated console-race limits for R30.

**READY WITH THESE FIXES**