# 385a progress

## Plan before implementation

- TownKeeper.round currently removes unwanted and reassigned logos before building, and removes standing logos again for a changed picture, converter, sign or rebuild. Inspect standing entrances before assignment or saving spots. Reserve edited entrances for their app, including a missing app, and reserve an unreadable entrance until it loads. Keep its original doorway. Redraw a standing logo in one checked operation. A failed redraw keeps the old record and retries.
- Town.build and GateBuilder.prepare/place still check fresh sites. Town.remove, its preflight and the scoped TownMoves swap/move pass must agree before the command saves places. Until 385b supplies carrying and clear, refuse a command that would strand an edit. Doorway repair changes only zones. Walking into a retained unwanted app needs a message even when its catalogue entry is missing.
- Scan only the three picture layers, the single front layer and eight mat cells. The approach, mat surround, decaying grass under the logo and neighbouring builds are outside. Keep original ground for later removal. A mat never laid by the mod has no replaced ground. Preserve its existing ground.
- Compare recorded blocks and planned blocks with Placing.still, including light level and water. Remember a changed recorded cell even when mined to air. Discover unrecorded solids on a loaded visit. Old records identify missing backs, lights and laid mat from geometry and ground. Only old missing picture pixels cannot establish a mined hole. Recognize matching target states, including air, on redraw, even if a crash saved some new blocks with an old record.
- Distinguish the mod's write at a particular position from neighbour changes. Check the entire entrance, sign, write footprint, entities and reactive neighbours before a write. Preserve edited displays, unrelated zones and block entities. Persist positions deterministically in the town codec so the seal covers them. Model release 30 discarding that field, freezing on its shortened fingerprint, and trust followed by discovery on return.

## Red before implementation

- Rule 1, build run 2, Fabric filter `aresos-test:*old_entrance`. The server failed with `Rule 1 moved the edited entrance of edited-0`.
- Rule 2, build run 3, filter `aresos-test:*absent_app`. The server failed with `Rule 2 moved a decorated logo on a group change`.
- Rule 6, build run 1, full selection. The server failed with `Rule 6 did not reclaim the partial drawing in place`.

## Done

The town codec, ownership hooks, loaded-cell discovery, assignment reservations, redraw preflight and walk-in handling are implemented. The converter and picture algorithm are unchanged. Mat targets use the same material planner as fresh builds. A mat never laid by the original build has no replaced-ground record, so redraw leaves its floor alone. The edit list stores sorted world positions, like the gate's placed and ground records. The gate origin and facing determine the local cells.

Build runs 4–7 passed the individual redraw and obstruction regressions, then the expanded town suite. The seven entrance fixtures keep their cells across two redraws and a reload. Both full client runs confirmed the missing-app message on walking into a retained doorway on a reopened world. Run 8 found an old test dismantling an entrance before a redraw reclaimed its cleared front layer. Run 9 passed that test with assertions on ownership before and after the redraw. Full build 10 passed all 110 required server tests. REPORT.md records each selection and its result.

## What remains, in order

The other steps supply the move and clear commands and the new colours. The lead can then compare the seven entrances in a copy of the owner's world before and after the update and the front command.

## What the code cannot show

The tests reconstruct a partial redraw and a release 30 save. They do not measure where a real power cut lands. An old missing picture pixel carries no evidence of whether he mined it. The fixed back, lights and recorded mat do carry that evidence.

## 385b

### Plan before tests and implementation

- Check host and desktop, town rules and trust, dimension, a complete catalogue, the requested standing apps, their pictures and every chosen place. Front uses first-build order within the apps' current groups. An absent app's standing entrance keeps its place. A foreign block in an otherwise vacant place makes front name it and look farther. An unloaded next place or unsafe participating entrance stops the whole command. Clear checks a fresh gate at the same place before clearing a wanted one. Clearing an absent app needs only its standing record.
- Read all source cells and their full states before planning any writes. Check bounds, loaded blocks and entities, ownership, the ground to restore, sign and zone conflicts, and neighbours at both ends. Refuse with the block or entity and position for block entities, occupants, fluids and states whose survival or side effects cannot be proved. The supported dry stairs turn their facing with the entrance. Coordinates are depth along outward, column along clockwise right and height above the corner, including negative depth and height for the mat. Apply the same horizontal quarter turn to the block state. A mined cell stays air. A laid mat uses its recorded original ground at the source. When an unlaid mat has no recorded ground, carry ordinary grass or dirt while leaving that ground in place, and refuse a different state whose underlying ground is unknown.
- For an exchange, capture A and B independently, then check both destinations against the same view with both entrances gone. Overlay A's edits on B's former place and B's edits on A's former place. Validate the final block, sign and doorway sets together. Write the combined difference once, so a partially stripped entrance never becomes another app's source.
- Until preflight passes, blocks, signs, zones, town records and saved places are unchanged. Write a single NBT file containing all affected sources, their app, place, time, records and full entrance states. Sync before any block changes. Snapshot failure leaves the world and records as they were. A stop after the snapshot leaves the old world and its backup. Apply checked block changes with shape updates suppressed and stage new signs, keeping old signs and records. An unexpected write or sign failure or a failed catalogue/places commit restores the original states and discards staged signs. Keep the snapshot. A stop during writes may leave old records with partial chunks, and the snapshot has the original entrances.
- Commit saved places against the checked catalogue, then install the already-validated town and zone records and retire owned old signs. The next ordinary pass handles unrelated apps. Flush a complete save and report save failure with the snapshot still available. A stop between record writes or during the flush can leave chunks and files from different points. The recovery file contains the original cells and the planned places for manual recovery. Keep the latest 20 snapshots.

### Red before implementation

- Rule 3, build 5. The stair and missing-mat exchange was refused with “You built on this entrance. Its edits must move with it.”
- Rule 4, build 6. The test stopped at “The town cannot clear an entrance.”
- Rule 5, build 7. Both logos were swapped while a regular file blocked the snapshot directory.
- Front, build 4. The test stopped at “The town cannot front an entrance.”

### Done

Swap, move, front and clear use the same checked change. Both sides of an exchange are captured before either is drawn. Stairs keep their full state and turn with the logo. The checked write set restores the vacated mat ground and leaves the surrounding terrain as found. Active fluids, block entities, occupants and unsupported states refuse with a name. The catalogue lock keeps the production app list stable through the places write. A test also simulates a late catalogue change and checks that blocks and records return to their original state.

The sync precedes the first block write. The snapshot contains the pre-command entrances and original destination cells. An unexpected block, sign or apps-file failure rolls back the staged world changes. Success commits the town and doorways, then flushes the complete world. HUB.md describes the command paths and recovery files.

Build 9 passed the four focused command tests. Build 10 passed all 15 town tests, including the seven older entrance patterns moved to the front after two redraws and reloads. Build 14 passed all four getting-around tests on a fresh generated test world. Runs 12–13 found a previous forced save with fixture logos still on disk. The command fixtures now flush their teardown as well. Full build 15 passed all 114 required server tests. Client run 1 passed in 14m 38s.

### Left, in order

A second complete headless client pass is pending. Run 2 reached the swap and refusal checks, then ended mid-suite without Gradle's completion line. Attempts 3–18 returned 75 while the owner was playing, through the end of the 45-minute retry window. The lead can compare the seven entrances in a copy of the owner's world.

### What the code cannot show

A real power cut can leave the saved chunks and records from different points. The recovery file contains the original states, and applying it is manual. The lead's copy-world comparison is still pending. The brief's front-place list includes E0L0 for Lunar Client, where it also reports an old black mat. The blocked-place rule takes priority, so front keeps that mat and chooses the next available place.

## 385a, after the review

| Finding | Change | Check |
|---|---|---|
| 1. Overlapping logos | Fresh placement checks town edit reservations. Redraw skips cells recorded to other logos, even if the material matches. | The mined edge refuses a second gate. A matching wall pixel stays with its wall through two redraws. |
| 2. Other doorways | Check the proposed fills against other trigger boxes and the proposed floor states at their exits. Keep the old logo and say the refusal once. | The one-cell trigger stays clear and the elevated exit keeps its platform. |
| 3. Covered grass | Documented vanilla grass decay as a known limit. | The review's grass test describes the allowed result. |
| 4. Refused town file | Compared current main and the package. Both leave the zone without adopted town ownership when they refuse the town file. Documented the effect of explicit zone removal. | Source comparison of town-file adoption, ownership lookup and the removal command. |
| 5. Redraw save | Reuse the checked 385b full save once after a pass with any successful redraw. Document an interrupted save and recovery through clear. | Two redraws take one flushed save. Its sealed records reopen, and a quiet pass does not save again. |
| 6. Temporary block | Save the loss of a recorded or known fixed block. Find other edits from the blocks currently in the entrance. | A temporary block reserves the entrance while it stands. Removing it lets the next picture fill the cell. |
| Unloaded standing logo | Check the unavailable entrance's chunks without scheduling repeating town passes just for an unchanged logo. | An unchanged unloaded logo stays reserved without keeping the pass pending. |
| Unlaid mat | Use recorded original mat ground to distinguish a removed mat from ordinary grass or dirt. | A redraw leaves an unlaid mat alone and uninstall takes the unedited entrance down. |

Build 1 showed all eight failures before the fixes. Build 2 passed all eight on the branch. Build 3 passed the existing town-renewal fixture on main. Client run 1 completed. Client attempt 2 returned 75 before Gradle.

The wait expired at 02:26 Berlin time with the owner's game still running. A second complete client run and the last unfiltered server build could not start. The seven-entrance pattern and the clean-town comparison still need their final run on this branch. The client run's rewritten screenshots were restored.

## 385b, after the review

| Finding | Change | Check |
|---|---|---|
| 1. Matching block owned by another logo | Check every target cell against other builds' recorded cells, including carried cells that need no block write. The 385a gate check already protects the review's fresh-picture clear case. | Swap refuses to claim a matching carried block in a manual logo and leaves both world and records intact. |
| 2. An older failed chunk write | Documented the known limit. The server's `/aresos home set` calls the vanilla flush. The older-write repair shown in the review lives in the client supervisor save. | Source comparison of the home command, town flush and client save. |
| 3. Customized or edge-aligned text display | Documented the trigger and possible loss or leftover display. | Source inspection of display ownership and occupancy, as sorted by the lead. |
| 4. Snapshot history pruned on refusal | Preserve the new snapshot and previous history through rollback or save failure. Prune after a successful flush. | A failing spots write restores the world and keeps all 21 files. A subsequent success prunes to 20. |
| 5. Swap over decayed grass | Keep the site's recorded grass when the current state is dirt. Leave the block itself in place. | Two swaps return every entrance and floor cell to its pre-command state. |
| 6. Front leaves stale places | Save stationary apps' actual places, in the same commit as changed placements or on their own when nothing moves. | Front corrects a stale far-row preference and the ordinary pass keeps the standing logo. The moving-front case checks both saved places. |
| Move stops at a standing absent app | Reserve standing nonparticipants before finding a place. | Move passes the edited entrance of an absent app and leaves it intact. |
| Front checks the placeholder sign | Check vacant places with the incoming app's actual sign. | A high obstruction is named and skipped without touching it. |
| Snapshot test checks too little | Compare every position and full block state in the newly created file, for all sources and destinations. | The three-entrance front fixture includes air, a dimmed light and a blocked vacant mat. The comparison rejects missing, mismatched and duplicate cells. |

Build 3 failed all six new command regressions on their intended assertions before the fixes. Build 4 passed all six with the fixes. Build 5 found an older getting-around assertion that still expected a move to refuse at the occupied place. It now checks the next place, the original logo and the torch. Build 6 passed that test on its own. Both headless client runs passed. Final build 7 passed all 128 required server tests, including the seven-entrance redraw, reload and front fixture, the clean-town comparison fixture, and the 385a review cases. REPORT.md records the fixture retries and the exact results.

## 385c

Converter 4 keeps the six doorway colours before the cut and starts each mat column from its own lowest back cell. Transparent cells look sideways in their original row, with the left cell winning a tie, then repeat the search in each higher row. Black concrete fills the back when there is no colour to use. The face, back and mat all contribute to the hash. Town builds, redraws, explicit moves and hand-built gates get their materials from the same plan. The line on the road still identifies the group.

The release 29 fixtures use black backs, group-coloured mats, recorded original mat ground and no edited-cell list. They omit the placed IDs for changed blocks, as release 29 did. Redraw checks the recorded IDs before claiming a cell for the new plan. Untouched fixed cells redraw, edits that differ from the new blocks stay, and a matching edit is recorded as the mod's again. The release 30 save and return use the existing seal and trust rules.

### Tests

Builds 2, 3, 4 and 6 recorded the converter 3 failures for colour selection, the hash, first build, a turned mat, and release 29 fixed cells. Client run 1 found the old black back in a plain gate built by command. Build 7 passed all five colour unit tests and 17 server tests, including both release 29 fixtures, the second quiet pass, a turned swap, the seven entrances through two redraws, reload and front, and the clean-town comparison. The palette test checked every block used by the mat for falling, emitted light, flammability and survival over air.

Client run 2 passed the full headless suite in 14m 34s. Client run 3 passed the gate fixture with the raised camera in 49s. Its [four made-up gates](screenshots/doorway-colours.png) show the mats and doorway backs.

Final build 9 passed 365 unit tests and all 131 required server tests, with six Windows-only unit tests skipped on Linux. It reran the seven-entrance redraw, reload and front fixture. The clean-town comparison was the last server fixture. [REPORT.md](REPORT.md#385c) has the full run history.

### Known limits

- Wool in the bottom back row uses concrete of the same dye in the mat because wool can burn. The different material can make the floor shade differ from the back. Blue ice keeps its usual slipperiness if the picture supplies it.
- A release 29 or 30 record can omit a mined ordinary picture cell without any evidence it was mined. A redraw can fill that hole. The fixed back, lights and recorded mat ground let the mod detect those missing cells after an older save.
- Redraw still needs loaded chunks and a safe write set. When a change would disturb the owner's build, the old colours stay while the town retries. A release 30 save that drops edit positions breaks the seal, which freezes redraw and relocation until the town is trusted again.
- The seven-entrance test uses a reconstruction. The copied-world comparison for the owner's actual terrain and edits remains with the lead. The brief already reports a foreign black mat at E0L0. If it is still there, front passes that place and leaves the old mat.
