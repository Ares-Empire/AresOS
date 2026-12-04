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
- One synced NBT snapshot records the source logos and full states of the source and destination cells before the first block write. The latest 20 stay under `data/aresos/entrance-snapshots/`. Prepared blocks and signs are applied together, the saved places and doorway records follow, and the world gets a full flushed save. The catalogue lock keeps the app list stable through the saved-place write. Failed staged changes restore the old blocks and signs.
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

# 385b — after the review

## Done

- Entrance preflight checks ownership of target cells even when a carried state already matches the block there. The 385a gate check already catches the reported matching-pixel clear case. The new fixture reaches the remaining carry path.
- Swaps carry forward the site's grass record where grass decayed to dirt. Move leaves other standing entrances reserved. Front checks the actual sign at vacant places and saves stale places for stationary apps, including when every logo is already in place.
- An unsuccessful entrance command retains the pending snapshot and the previous history. Pruning to 20 follows a flush that reports success.
- The front snapshot test checks all source and destination positions and full states in the one newly created file. The fixture includes air, a dimmed light and an obstructed mat. The check rejects duplicates, missing cells and wrong states.

## Verified

The single availability wait started at 02:34:46 and released at 02:56:46 Berlin time. It checked the Lunar game and 6.5 GiB of available memory every two minutes.

Every build used `nice -n 15 mod/dev/build.sh`. A selection was passed through `JAVA_TOOL_OPTIONS=-Dfabric-api.gametest.filter=<selection>`.

| Build | Selection and result |
|---|---|
| 1 | Review selection before the fixes. `compileGametestJava` could not resolve `Blocks.RED_CONCRETE`. `BUILD FAILED in 7s`. The fixture now uses the block registry. |
| 2 | Same selection before the fixes. The matching-carried-pixel swap succeeded when it should have refused. The raw assertion stopped the server at the first case. `BUILD FAILED in 18s`. The fixtures now report assertions through the game-test runner. |
| 3 | `aresos-test:entrance_command_review_game_tests*` before the fixes, with 385a in place. `6 required tests failed`. `BUILD FAILED in 49s`. |
| 4 | Same selection with the fixes. `All 6 required tests passed`. `BUILD SUCCESSFUL in 1m 43s`. |
| 5 | Full server build. The older getting-around fixture expected the move to refuse and stopped the run when it correctly moved to the next place. `BUILD FAILED in 3m 26s`. |
| 6 | `aresos-test:*move_sends_alogo_to_another_group` on a fresh game-test save. `All 1 required tests passed`. `BUILD SUCCESSFUL in 27s`. The fixture checks the next place, the standing logo and its torch. Its ordinary newcomer and unloaded-place checks still run. |
| 7 | Final full server build. `All 128 required tests passed`. `BUILD SUCCESSFUL in 3m 58s`. Unit results showed 360 passing cases and six skipped Windows catalogue cases. |

Build 3 showed the matching wall pixel taken over, the reverse swap rejected at dirt, the next pass undoing front, the failed command discarding a recovery file, move stopping at the absent app and front stopping at the actual sign obstruction. Build 4 used the same six assertions. The snapshot change strengthens a test of already-correct output, so it has no pre-fix production failure.

Build 7 ran the seven-entrance fixture through two redraws, saved-record reloads and front. It checked the owner-style edits by their coordinates relative to each logo and the restored vacated cells. It also ran the clean-town fixture for roads, counts, renewal and rebuild. That fixture's test method is unchanged from main, where 385a review build 3 passed it at `a0e0275a`. The 385a review batch and the full source and destination snapshot comparison passed in build 7.

Both client runs used `nice -n 15 mod/dev/client-test.sh` and exited 0 on the headless RTX 4060. Gradle printed `BUILD SUCCESSFUL in 14m 36s` for client run 1 and `BUILD SUCCESSFUL in 14m 38s` for client run 2. Restored 66 tracked screenshots and moved 25 generated untracked images to `.work/385b-review/client-screenshots/`. The stopped build's disposable game-test save was moved to `.work/385b-review/failed-game-test-world/` (349 MiB). The closing check found no files over 500 MiB in `.work/`.

## Known limits

- An earlier failed disk write can leave a chunk clean and unwritten. The entrance command can then flush and report success while an edit in another entrance remains in memory only. Reopening can lose that edit. The earlier failure is logged and the command's snapshot covers the participating entrances. The server home command provides the vanilla flush. The older-write repair used by the desktop supervisor is in the client save path.
- A text display customized through commands can still look like the recorded sign to the ownership check. An entrance change can discard its extra data, which the block snapshot cannot restore. A zero-size display placed exactly at a cell edge can also escape occupancy detection and stay behind. Item frames, paintings and armour stands have a size and are checked as occupants.
- A power cut during an entrance change or its final save can leave the chunks, town records and app places out of step. The synced snapshot holds the pre-command entrance states. Applying it is manual.

## Not verified

The owner-world comparison remains with the lead. The seven-entrance test uses a reconstruction. A real disk failure or power cut, and the command-created display edge cases, were outside this round's runs.

## JUDGMENT-CALL

A snapshot survives a rollback or a reported flush failure along with the prior history. The directory can temporarily exceed 20 files. The next command whose flush reports success restores the limit. Pruning on command entry would remove recovery history even when the new change failed.

## PLAN-GAP

Rule 5 refers to `/sethome` for the complete save. The server command in this branch is `/aresos home set`, which requests the vanilla flushed save and has no repair-and-certification result to share. The lead's known-limit decision applies. The brief also names E0L0 for Lunar Client's original front place while recording a foreign mat there. Front passes it when that obstruction is present.

## Open questions

The lead's comparison on a copy can establish how the owner's actual terrain and entrance contents interact with command preflight.

## 385c

### Done

- `GatePicture` saves the six blocks behind the opening from the original picture. Transparent cells search their row by distance, left first at an equal distance, then each row above. The fallback is black concrete. The hash includes the back and the mat, and the converter is 4.
- `GatePlan` assigns each mat cell the colour of the lowest back cell in its column. The plan carries those assignments through ordinary builds, redraws, explicit entrance changes and `/aresos logo`. The road line keeps its group colour.
- The release 29 fixtures encode the eight-field logo record with its old hash, converter and materials. They model removed `placed` entries for the owner's edits, including a cell that the new plan can own again. The existing ownership check compares the world with the material in the saved record. Geometry and recorded ground identify missing fixed cells.

### Verified

All local builds used `nice -n 15 mod/dev/build.sh`. A focused server run set `JAVA_TOOL_OPTIONS=-Dfabric-api.gametest.filter=<selection>`. Builds 3, 4, 6 and 7 also selected `GateEntranceColoursTest` for JUnit with a local Gradle init script. Baseline runs kept the new tests and restored converter 3's picture hash, black back and group-coloured mat. The baseline client selected the existing gate test.

| Build | Selection and result |
|---|---|
| 1 | Baseline `*entrance*`. Compilation found a stale reference to the old mat field. No tests ran. |
| 2 | Baseline `*entrance*`. All five new colour unit tests failed. The server stopped on a clean-town assertion that escaped the test runner. |
| 3 | Baseline `*entrance*`. The turned mat failed with `Wrong left mat block at depth -2`. The palette failed with `Mat lost the colour of white_concrete`. The clean town failed on its old mat. The overlapping fixture ground then hit the 120-second chunk deadline. Each added migration fixture now has its own environment, home and tickets. |
| 4 | Baseline `*entrance_colours*`. The first-build fixture failed on the old left mat block. Its leftover town prevented the two following fixtures from building. |
| 5 | Converter 4, `*entrance*`. Legacy fixture setup used a duplicate block namespace. The fixture now resolves its saved IDs through the existing block-state reader. |
| 6 | Baseline `*entrance_colours_redraw*` on fresh fixture ground. Both required tests failed on the old fixed cells. All five colour unit tests failed. `BUILD FAILED in 40s`. |
| 7 | Converter 4, `*entrance*` on fresh fixture ground. All five colour unit tests and all 17 required game tests passed. `BUILD SUCCESSFUL in 2m 2s`. |
| 8 | Full build on fresh fixture ground. All 131 required game tests passed. The unit test `theSameIconGivesTheSameBlocksEveryTime` still asserted converter 3. It now asserts converter 4. `BUILD FAILED in 4m 47s`. |
| 9 | Final full build on fresh fixture ground. All 131 required game tests and 365 unit tests passed, with six Windows-only unit tests skipped. The seven-entrance fixture passed, and the clean-town comparison ran last on the server. `BUILD SUCCESSFUL in 4m 51s`. |

Each client run used `nice -n 15 mod/dev/client-test.sh` with headless NVIDIA rendering. Client run 1 failed as expected with `Plain gate is built from [minecraft:black_concrete, minecraft:light, minecraft:yellow_concrete]`. Client run 2 passed the full suite in 14m 34s. Client run 3 reran the gate fixture with its raised camera and passed in 49s. The [screenshot](screenshots/doorway-colours.png) shows four fixture gates. The 67 recreated tracked screenshots were restored.

The single laptop wait began at 03:47 Berlin time and cleared at 03:57 with the owner's game closed and 10,167,248 KiB available.

The local trial saves and logs are in `.work/`. The closing size check found no file there over 500 MB.

### Not verified

The owner-world pattern was tested with reconstructed records and blocks. The lead's comparison on a copy of the owner's world is still pending. The release 30 check uses its record codec and simulates its save before reopening with the current mod.

### Judgment call

Use concrete of the same dye wherever the lowest back cell is wool. Exact wool in the mat would introduce a flammable floor block. Substituting it throughout the picture would change the face and the back. The two materials can differ in shade. Blue ice in a mat keeps its usual slipperiness. Choosing another floor material later would require a converter bump and another redraw.

### Plan gap

The original palette includes flammable wool. The floor check now covers every possible mat material. The brief's expected front order names E0L0, where it also describes a foreign mat. If that mat is still there, the blocked-place rule sends the logo to the next available place and leaves the foreign blocks.

### Open questions

The copied-world comparison will establish the exact surviving edits and final places in the owner's town.

## After the review of the whole package

| Point | Fix | Check |
|---|---|---|
| 1. Entrance ground | The ordinary town pass, entrance command preflight and front's vacant-place check accept grass and dirt across the full floor. Preflight names other ground by block and position, including air in a hole. Commands still leave the surrounding floor as found and preserve each mat cell's original ground. | Clear removes concrete over dirt. Swap and front carry it when another logo takes that place. An ordinary first build and front use dirt at a vacant place. A move goes straight back to the dirt it left. A hole and stone each refuse clear and are named. |
| 2. Other doorways | The same check protects trigger boxes and return floors for redraws and explicit commands before their first write. It names the doorway when a command refuses. | One swap would fill a manual trigger in a transparent cell. Another would take away a return platform. Both refuse while blocks, zones, logos, saved places and snapshots stay as they were. The existing redraw checks also passed. |
| 3. Loading chat | Ordinary redraw retries stay quiet while unloaded. Rebuild still reports its waiting count, move and swap report an unloaded entrance that stops the command, and a lasting refusal keeps its one notice across unload and reload. | The first-visit fixture delays three standing logos. Two load and say one renewal each. The third names its sign obstruction once when loaded. The fixture checks rebuild and swap during the wait. |
| 4. Design and recovery | HUB.md explains both ground and doorway checks, quiet ordinary retries, why to leave the town frozen in release 30 and update forward before trusting, and how to unblock a redraw by moving the nearby block that would be disturbed. | The full build checks the release 30 codec's freeze and forward recovery and a supported torch that preserves the old doorway until removed. The release 30 trust hazard is from source inspection. |

### Verified

The availability check cleared on its first check at 05:08 Berlin time with the game closed and 10,183,192 KiB available. Each build used `nice -n 15 mod/dev/build.sh --console=plain`. Focused builds set `JAVA_TOOL_OPTIONS=-Dfabric-api.gametest.filter=<selection>`.

| Build | Selection and result |
|---|---|
| 1 | Baseline `aresos-test:*entrance_review*`. The server refused to register a missing test environment. `BUILD FAILED in 12s` before any test ran. |
| 2 | Same baseline with the environments registered. All eight required tests failed on their intended assertions. `BUILD FAILED in 1m 1s`. |
| 3 | Baseline `aresos-test:*entrance_review_moves_straight_back_to_dirt`. The app moved one place farther on instead of returning to its vacated site. One required test failed. `BUILD FAILED in 24s`. |
| 4 | `aresos-test:*entrance_review*` with the fixes. All nine required tests passed. `BUILD SUCCESSFUL in 2m 1s`. |
| 5 | Full build after merge. One older arrival fixture still expected the loading notice. `BUILD FAILED in 4m 53s`. The fixture now checks silence, the original sign and zone, and the eventual renewal. |
| 6 | Full build after the fixture update. All 140 required server tests passed. Unit results had 365 passes, six Windows-only skips and no failures or errors. `BUILD SUCCESSFUL in 6m 4s`. |
| 7 | Final seven-entrance check, `aresos-test:*the_picture_changes_around_the_old_entrance`. All edited cells kept their states and positions relative to each logo through two redraws, saved-record reload and `hub front`. One required test passed. `BUILD SUCCESSFUL in 26s`. |
| 8 | Final clean-town check, `aresos-test:*entrance_colours_redraw_clean_town_exactly_like_first_build`. The redrawn town matched its first-build blocks and ownership. One required test passed. `BUILD SUCCESSFUL in 22s`. |

The merge into the package branch created `ac0a5937`. The pending-rebind manifest matched `origin/main`. `cd os/tests && python3 -m unittest test_checkout_sources` passed all ten tests.

Client run 1 used `nice -n 15 mod/dev/client-test.sh --console=plain` after build 6 and before the two final checks. The full headless suite with 33 registered client fixtures printed `BUILD SUCCESSFUL in 14m 42s` and exited 0 on the RTX 4060. Restored 67 tracked screenshots and moved 25 generated screenshots to `.work/385-pr1-client-screenshots/`. `find .work -type f -size +500M -print` printed no paths.

### Not verified

This round uses a reconstruction of the seven entrances and controls chunk readiness in the loading fixture. The review records the earlier check on a copy of the owner's save. The rollback fixture uses the release 30 record format in the current game. Running the release 30 jar and measuring actual first-visit chat timing on the owner's save remain unverified in this round.

### Plan gap

The expected front places in the brief include `E0L0` for Lunar Client. The foreign mat the brief records there blocks the site until it is cleared. The copied-world check in the review confirms that front skips it and names the concrete.
