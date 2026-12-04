# 385a — keeping hand-built entrances

## Done

- A standing logo saves an optional, sorted list of his positions in `town.dat`. The placement hook records edits, including air and light state. On a loaded visit the town also checks the actual entrance, including previous releases' missing fixed blocks.
- An automatic pass reserves an edited entrance before assigning or saving any app's place. The same logo, display and doorway can stay through a category change, removal from My apps, uninstall and return. A missing catalogue entry still has a named doorway that explains why it cannot open. An installed program removed only from My apps gets that reason.
- Converter, rendered picture, name, main short name and rebuild use an in-place comparison. The town checks the affected chunks, blocks, neighbours, entities, zones and sign first. A refusal keeps the doorway and schedules a retry. The intended state of an already-drawn cell is recognized without another write. Fresh builds and redraws share their material planner. Converter 3 and the rendered picture are unchanged.
- The seal includes the list through the existing town codec. Release 30 decodes its eight fields and discards the additional field. The shorter fingerprint freezes the town. The compatibility fixture writes that representation back, sees the trust notice in the newer game, trusts it and rediscovers the missing app's entrance.
- The design and tests now cover the new rules. The previous tests' expected loss of a working doorway on renewal has been replaced with assertions about its continued identity, the retry and the eventual outcome.

## Verified

Each build used `nice -n 15 mod/dev/build.sh`. A filter below means `JAVA_TOOL_OPTIONS='-Dfabric-api.gametest.filter=<filter>'` for that run.

| Build run | Selection | Result |
|---|---|---|
| 1 | Full, before implementation | Server failed at rule 6, `Rule 6 did not reclaim the partial drawing in place`. |
| 2 | `aresos-test:*old_entrance`, before implementation | Server failed at rule 1, `Rule 1 moved the edited entrance of edited-0`. |
| 3 | `aresos-test:*absent_app`, before implementation | Server failed at rule 2, `Rule 2 moved a decorated logo on a group change`. |
| 4 | `aresos-test:*old_entrance` | `All 1 required tests passed`. Build successful in 1m 29s. |
| 5 | `aresos-test:town_game_tests*` | `All 10 required tests passed`, including all 48 replacement-table rows. Build successful in 1m 36s. |
| 6 | `aresos-test:*disturb_his_build*` | `All 1 required tests passed`. Sand, torch, filled chest and written sign survived each refusal. Build successful in 1m 17s. |
| 7 | `aresos-test:town_game_tests*` | `All 11 required tests passed`, including all seven entrance fixtures, the 48 deferred-replacement cases and a fresh keeper after restart. Build successful in 2m 29s. |
| 8 | Full | Build failed in 2m 6s during the cleanup of the existing `/go` test. It had cleared its stone from Discord's front layer and called removal before a redraw reclaimed the air. The town refused with `You built on this entrance. Its edits must move with it.` |
| 9 | `aresos-test:getting_around_game_tests*` | `All 4 required tests passed`. The test now checks the cleared cells are still marked, redraws the standing gates and checks that Discord has no edits before taking the fixture down. Build successful in 51s. |
| 10 | Full | `All 110 required tests passed`. `BUILD SUCCESSFUL in 2m 20s`. Gradle reported the unit tests up to date. Their XML reports contain 47 suites, 360 passing cases, six skipped Windows catalogue cases and zero failures or errors. |

Full client runs 1 and 2 used `nice -n 15 mod/dev/client-test.sh`, with 33 registered client tests. Both printed `BUILD SUCCESSFUL in 14m 35s` and returned exit code 0. Both times, after the saved world reopened, the client received the line naming the retained Chrome entrance and its clear command, then `Chrome isn't installed.` when it entered the doorway. The 67 tracked screenshots rewritten by these runs were restored and 25 generated, untracked screenshots were removed.

`find .work -type f -size +500M -print` printed nothing at closeout.

## Not verified

The lead's comparison with a copy of the owner's world is still needed. The crash fixture reconstructs an older record beside partially updated blocks. The downgrade fixture uses the release 30 logo codec and a real sealed test save. Neither test runs a second Minecraft binary or cuts power to a running game.

## JUDGMENT-CALL

- A partly loaded entrance reserves its actual place until the whole entrance can be inspected. During that wait, keep the app's saved preference untouched. Treating an unseen chunk as empty could assign its place to someone else.
- Unknown or reactive neighbours can refuse a redraw even when a particular arrangement would survive in practice. The checked write set is the actual difference. A sign-only change can proceed with a chest in the doorway. Narrowing a refusal later requires proving that the specific neighbour survives the update with its state and contents.
- The existing move and swap preflight refuses to strand an edit. Carrying and explicit clearing belong to 385b. The absence notice already names the agreed clear command for the integrated release.
- A rebuild leaves a retained unavailable entrance standing and marks it for redraw when the app returns. A missing catalogue entry has no current picture. Drawing a fallback over that entrance would change the last picture the owner saw.

## PLAN-GAP

A fresh gate can omit its mat if the surrounding floor is unsuitable. Only entries in its replaced-ground record establish that it actually laid mat there. Redraw keeps the original ground record and leaves an originally unlaid floor alone. A solid in an unlaid mat cell can therefore reserve the entrance even if it is natural ground. An old missing picture pixel cannot distinguish a mined hole from transparent artwork. A modern mined pixel has a saved position.

The brief refers to `briefs/380-style-switch.md`, which is absent from this checkout. The direct instructions and the Linux scripts supplied the build and verification rules.

## Open questions

The copy-world check is the remaining acceptance evidence for the actual seven builds.


# 385b — carrying and clearing entrances

## Done

- Swap, move and front carry the full states of entrance edits, including holes. Stair facing rotates with the entrance. Front uses pinned-first catalogue order per group and names unowned blocks that block vacant places. An absent app's standing entrance keeps its reservation.
- Clear accepts the ID of an absent app's standing entrance. A wanted app gets a fresh entrance in its current place. Block entities, entities in the entrance and unsafe states refuse the commands with their names.
- One synced NBT snapshot records the source logos and full states of the source and destination cells before the first block write. The latest 20 stay under `data/aresos/entrance-snapshots/`. Prepared blocks and signs are applied together, the saved places and doorway records follow, and the world gets a full flushed save. Failed staged changes restore the old blocks and signs.
- HUB.md documents the checked writes, assignment order and recovery. The tests use legacy records and cover seven hand-edited entrances after redraw and load, an exchange, rotated stairs, a missing mat, vacancies and refusals.

## Verified

Each build used `nice -n 15 mod/dev/build.sh`. A filter was passed through `JAVA_TOOL_OPTIONS=-Dfabric-api.gametest.filter=<selection>`.

| Build run | Selection | Result |
|---|---|---|
| 1–2 | Command tests | The memory guard returned 75 before Gradle. |
| 3 | Command tests, baseline | The test fixture used concrete constants these mappings expose through the registry. Fixed the fixture before measuring the baseline. |
| 4 | Command tests, baseline | Four selected. The server stopped at the missing front entry point. |
| 5 | Carry, baseline | The server refused the edited swap with “You built on this entrance. Its edits must move with it.” |
| 6 | Clear, baseline | The server stopped at the missing clear entry point. |
| 7 | Backup, baseline | The swap succeeded with an unwritable snapshot directory. |
| 8 | Command tests | Compilation caught a package-private loaded-chunk check. |
| 9 | Command tests | All 4 required tests passed. Build successful in 1m 38s. |
| 10 | Town tests | All 15 required tests passed. Build successful in 2m 43s. |
| 11 | Getting-around tests | The server test host fixture had registered only the app command tree. Added its hub command tree. |
| 12–13 | Getting-around tests | A reused game-test save held checkpointed logos from the earlier fixture. The fresh fixture's first build refused the previous town file. |
| 14 | Getting-around tests, fresh generated world | All 4 required tests passed. Build successful in 1m 41s. |
| 15 | Full build, fresh generated world | All 114 required server game tests passed. Build successful in 2m 46s. The unit results contain 360 passing cases and six skipped Windows catalogue cases. |

Client run 1 used `nice -n 15 mod/dev/client-test.sh` and exited 0 after 14 min 40 s on the RTX 4060. Gradle printed `BUILD SUCCESSFUL in 14m 38s`. The client exchanged two logos across groups and then named the torch that refused a second swap.

Client run 2 reached the same swap and refusal checks. The script reported exit 0 after 9 min 58 s, while the log ended during the home tests without Gradle's completion line. It is an incomplete run. Attempts 3–18 returned 75 because the owner's game was running. They were checked every three minutes across the 45-minute retry window, ending at 00:17 Berlin time. One complete client pass is confirmed.

Restored 67 tracked screenshots and removed 25 generated untracked images after the client runs. Two generated game-test saves were moved aside under `.work/` (431 MiB and 29 MiB). `find .work -type f -size +500M -print` printed no paths.

## Not verified

A second complete headless client run and the lead's check against a copy of the owner's seven real entrances remain. A real power cut during block writes or the flushed save was outside the test runs. The backup test forces an unwritable snapshot path, compares records, then checks that a successful command retains the newest 20. The front test reads the old full states from the snapshots and reopens the sealed town records.

## JUDGMENT-CALL

- An explicit command leaves grass or dirt outside the eight mat cells as found. The existing grass record cannot distinguish natural decay from a later hand replacement. Restoring it could change landscaping that the brief places outside an entrance. An originally unlaid mat with an unknown substrate refuses if a different block now stands there.
- Move and clear refuse unstable or unfamiliar states, including waterlogged blocks. Dry stairs, slabs, pillars and ordinary non-reactive blocks can carry their full states. Wider support needs a check that those blocks and neighbouring builds survive in the destination.
- A wanted clear rebuilds at the actual standing place. If the assigned group had changed while edits held it there, the clear saves the actual place and its group so the fresh entrance stays there. The owner can move it later with the existing command.
- Linux forces both the snapshot file and its directory entries. The file is forced and atomically renamed on the non-POSIX path. Filesystem durability on that path has no test evidence.

## PLAN-GAP

The brief gives E0L0 as Lunar Client's original front place and also identifies an old black mat there. Front follows the instruction to preserve foreign blocks and uses the next available place. The regression uses that obstruction and expects E0R0.

## Open questions

The copy-world check can establish how the owner's current landscaping and loaded chunks interact with the checks before moving his actual entrances.

# 385a — after the review

## Done

The redraw checks other doorways' triggers and exit support, and leaves blocks recorded to other logos in their records. Manual placement respects edited town cells. An unchanged unloaded entrance waits for its own chunks. Grass and dirt in an unlaid mat are ordinary ground. An unrecorded block counts while it stands. The existing position list still preserves a recorded block mined to air. The 385b full-save path also flushes a pass that redrew one or more logos.

## Verified

Every build used `nice -n 15 mod/dev/build.sh`. The selection was passed through `JAVA_TOOL_OPTIONS=-Dfabric-api.gametest.filter=<selection>`.

| Build | Selection | Result |
|---|---|---|
| 1 | `aresos-test:review_game_tests*`, before the fixes | The tests compiled. The runner reported `8 required tests failed` in 46s. |
| 2 | `aresos-test:review_game_tests*`, with the fixes | `All 8 required tests passed`. `BUILD SUCCESSFUL in 1m 38s`. |
| 3 | `aresos-test:*roads_counts_renewals*`, on main at `a0e0275a` | `All 1 required tests passed`. `BUILD SUCCESSFUL in 1m 20s`. This is the comparison for an unedited town's placement, roads, counts and renewal. |

Build 1 failed on the eight intended assertions. Another gate filled the mined corner. The town claimed the manual wall pixel. A redraw buried the one-cell trigger and a separate redraw removed an exit platform. Two redraws triggered zero flushed saves. A removed temporary block left a hole. An unchanged unloaded logo kept the town pending. Grass in an unlaid mat kept an unedited entrance standing.

Full client run 1 used `nice -n 15 mod/dev/client-test.sh` and returned 0 on the RTX 4060. Gradle printed `BUILD SUCCESSFUL in 14m 46s`. Client attempt 2 returned 75 because the owner's game was running. It did not start Gradle.

Build 2 also reported 360 unit tests passed and six Windows catalogue tests skipped. The headless run rewrote 66 tracked screenshots, which were restored. Its 25 new untracked screenshots were removed. The closing check found no files over 500 MB in `.work/`.

## Not verified

The remaining laptop wait ended at 02:26 Berlin time with the owner's game running and 3,152,336 KiB available. The gate checked every two minutes and required the game to be closed and 6.5 GiB available. Client run 3 and unfiltered branch build 4 never started. As a result, the final branch runs of the seven-entrance fixture across two redraws and reload, the clean-town comparison fixture, and the rest of the full server suite are still pending.

The lead's check against a copy of the owner's world and a real interruption during the flushed save remain outside the observed runs.

## Known limits

- A redraw can put an opaque pixel over grass placed inside a picture. A vanilla random tick can turn it to dirt. The cell remains an edit.
- After the town refuses an unreadable or invalid town file, `/aresos zone remove` can delete a matching town doorway. The logo stays and the doorway cannot be repaired while the file is refused. Current main has the same behavior when ownership records are unavailable.
- Power loss during the single flush after a redraw can leave the chunks and records from different points. A stale or intermediate picture can then leave extra retained cells. His edits stay. `/aresos hub clear <app>` deliberately clears the entrance with the existing checks and snapshot.

## JUDGMENT-CALL

The list still uses the same optional positions field. New saves need it for changes to recorded or known fixed blocks. Current occupation of a previously empty cell is read from the world, including after reload. A saved position from an earlier package build remains reserved if its origin is ambiguous. Dropping such a position could fill a genuinely mined picture hole.

## PLAN-GAP

The brief's crash rule assumes that the next picture matches the interrupted redraw and the older record survives. The review found mismatches in both directions. The full save narrows the exposure while leaving the interrupted-save case documented.
