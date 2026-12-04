### 1. Recorded outcome

The write order is sound once K1 is durable. A new intent precedes staging or reordering, a same-boot retry preserves the ID, and recording the applied change preserves that ID. Confirmation saves the title first. K1 then fixes the status before the private summary, public copy and archive rename. The cut tests passed across those writes. [owner.py:1330](os/owner-tools/owner.py:1330) · [owner.py:1480](os/owner-tools/owner.py:1480)

**High — a failed update can be confirmed, and a clean stop can become a failure.** If the update step fails after staging and cleanup fails, the journal remains an ordinary intent. If already-unmasked finalizers subsequently boot that stage, `title` confirms it. Conversely, if cleanup succeeds but K1 fails, a same-boot check treats the stop as interrupted and a restart files it as `not-applied`, which would trigger the planned repeat guard. I reproduced both with fault injection. Persist a stopping phase before cleanup, with storage reserved when creating the intent, and resolve that phase before inferring success from the deployment list. [owner.py:1449](os/owner-tools/owner.py:1449) · [owner.py:2037](os/owner-tools/owner.py:2037)

### 2. Compatibility and recovery

**Medium — the new summary write can block recovery.** With K1 intact and `ENOSPC` limited to `last-change.json`, I reproduced `check` and all four ways back stopping before their own checks. Version 7 could file the same journal. Use the durable closed record for recovery and defer summary repair when space is short. Ordinary v2/v7 journal and empty-store cases passed. A disk that rejects every private write already blocks v7. [owner.py:1342](os/owner-tools/owner.py:1342) · [owner.py:1361](os/owner-tools/owner.py:1361)

**Medium — restoring v7 can leave v8 displaying the wrong change.** Booting an older release normally keeps the installed tools. When I explicitly gave v7 the shared fixture records, it filed a durable clean stop under `not-applied`, and v8 subsequently republished `open`. A later failed update filed by v7 also left an earlier confirmation visible to v8. File pending closures before a tools downgrade and reconcile the latest record with archives written by legacy tools on return. [owner.py:1361](os/owner-tools/owner.py:1361) · [owner.py:1440](os/owner-tools/owner.py:1440)

### 3. Publication

**Medium — a retry can write change records before publication is durable.** Both preflights suppress the new record writes. I injected an error after the tools journal was renamed to `retire` but before its directory sync. The retry wrote the private and public change records before syncing the tools directory. A cut in that interval can restore `publish` and undo the install while leaving the new records. Sync `HOME` when settling `retire`, before allowing change writes. [owner.py:2679](os/owner-tools/owner.py:2679) · [owner.py:2855](os/owner-tools/owner.py:2855)

### 4. Fixes and test strength

Fix 1 repairs stale copies during normal v8 recovery. Tests passed for fixes 2–5, covering warning-only copy failures, sync retries, unique archive names and existing folder modes. Fix 6 restricts the neutral-boot exception to the dated line. Fix 7 accurately labels the v7 walk and adds v8 bootstrap coverage.

**Minor — an existing assertion is weaker.** The third boot-menu check now accepts `Plain Bazzite confirmed` while the journal is open. Restore its original rejection of any confirmation. [test_ways_back.py:687](os/tests/test_ways_back.py:687)

**Minor — v7 export can reject a used stick.** Its immutable-file check rejects differing `last-change.json` copies. Backport the mutable-file exception if v7 export is required after a tools downgrade. [media.py:147](os/owner-tools/media.py:147)

Temporary-copy verification passed `test_owner_change` (31), `test_ways_back` (56), `test_ways_back_probe` (58), `test_owner_bootstrap` (14), six additional fault probes and the model slice (26 tests, 3,185,862 edges). `test_owner_equality` passed 11 of 12, with `EPERM` in the Chrome fixture. `test_owner_update.py` was reviewed read-only. The worktree is clean.

**NOT SAFE for `5e8d3093`.**