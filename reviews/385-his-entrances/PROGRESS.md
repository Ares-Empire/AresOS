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

Plan recorded before editing tests or implementation.

### Left, in order

Run the new regressions against 385a, implement the commands and snapshots, update HUB.md, then run narrow checks and the final full build.

### What the code cannot show

The lead's check on a copy of the owner's world and recovery after an actual power cut remain separate.
