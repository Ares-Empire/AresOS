# Release 30 pin

Release 30 adds one-password updates with an automatic first-start check, Deskflow, native home and search outside Minecraft, faster startup, and easier title bars. A closed world stays closed until reopened, a new sign-in, or a restart. The signed image keeps Bazzite and ships Chrome 158, renewed Java 25, locked RPMs, and the prebuilt mod. R29 and pinned Bazzite stay. R28 retires. The laptop runs R29. [Release changes](R30-CHANGES.md)

## Proof

Baseline `47147576907`, trial `47202011876`, dry run `47223861962`, and cut checks `47230684664` passed. Private signed publish `47251254052` accounted for all 259 changed paths. The first qualifying run `47270392161` on `0cdfe192` stopped when the walk's game fixture was shut down while saving. Astra rated the fix SAFE. Qualifying run `47296533828` and full checks `47290326171` passed on `2377d4ea`. The guard recorded both runs at attempt 1, including regressions and the full ways-back model. [Publish evidence](PUBLISH.md), [fixture fix](FIXES-WALK-5.md), [qualification](release-30-qualification.json)

## Rehearsal on 2026-12-04

09:19–11:30 Berlin time. The VM replayed stock → 13 → 27 → 28 → 29 before the eight stages. Windows disk audits stayed unchanged.

| Time | What passed |
|---|---|
| 10:55–10:59 | 1. Cancel, no answer, and wrong passwords left tools and deployments untouched. |
| 10:59–11:11 | 2. Cuts before and after staging, and a signal to sudo, produced their expected recovery states. |
| 11:12–11:15 | 3. Refusals and repeat worked. Staging completed after the caller was killed. |
| 11:15–11:17 | 4. An inhibitor blocked restart. Once released, the guardian saved and closed the fixture world before shutdown finalized R30. |
| 11:17–11:18 | 5. The password-free reader said `not confirmed yet` while the first-start check ran, then `confirmed`. |
| 11:19 | 6. The next start left the public records unchanged. |
| 11:19–11:23 | 7. Returned to 29 and confirmed manually. The world parked on R30's first start was byte-equal. |
| 11:23–11:28 | 8. Went forward to 30. An injected finish error kept the reader at `not confirmed yet` over both starts. |

## Known limits

- An expired token needs v8 installed first. A lost calling session can leave the password window open. Concurrent deployment clients or unreadable older archives can stop the attempt and require recovery. A delayed desktop can leave confirmation pending until a normal restart. Chrome profiles diverge after using both releases. The guide covers preserving both. [Final reviews](FINAL-REVIEW-FIXES.md)
- A check finishing within about a second can outrun the VM observer and force a rerun. [Walk review](FIXES-WALK-5.md)
- A compromised publish helper could reach job credentials. A compromised walk helper could read the private image. [Job review](FIXES-JOBS-1.md)
- An out-of-band RPM database edit can undermine metadata comparisons. A content-only DNF install-reason change can escape its metadata check. [Comparison review](FIXCHECK-COMPARISON-1.md)

## Laptop and handoff

Laptop checks still cover the password window, physical F12 boot, real world save, first-start result and timing, home recovery, title bars, Chrome profiles, and Deskflow with the Mac. The lead checks merge equality, runs full checks on the pin head, and sends the announcement. [Laptop checks](R30-TEST-LIST.md)

## Local verification

One module at a time, outside the builder's sandbox where it needed one: `test_checkout_sources` (10), `test_owner_path` (55), `test_owner_guide_output` (3), `test_owner_equality` (12), `test_release_walk` (34), `test_release29_rehearsal` (44), `test_release29_workflow` (37) and `test_ways_back_compatibility` (21) passed. `walk-host.py` passed 34 tests and refreshed 339 sources.

**Left for release 31.** The older equality test knows walks only by what they typed, so `pending-rebind.json` still lists three routine lines under `unwalked_commands`, although this walk's desktop caller ran all three with tools version 8.
