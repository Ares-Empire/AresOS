# 385: the plan check

A fresh Codex agent (`gpt-6.2-astra`, read-only) checked the first version of the brief, 2026-12-03. The answer to each finding follows its text.

NOT READY

Java paths below are relative to `mod/src/main/java/dev/aresos/`. Test lines refer to `mod/src/gametest/java/dev/aresos/test/TownGameTests.java`.

1. **A crash can leave a valid seal on the wrong blocks.** A chunk saves halfway through a redraw or `hub front`. The old `town.dat`, `level.dat` and seal still agree. On restart, migration can claim the mod’s partial drawing as his, or a move can lose the only copy of his entrance. The seal hashes records and checks `LastPlayed`. It never checks chunks. Require a durable snapshot of all affected entrances before the first write, with restart recovery covering blocks, records, zones and saved places. Interrupt a two-logo exchange after its first removal. `hub/TownSeal.java:140,193`, `hub/TownMoves.java:262–274`.

2. **An automatic move bypasses the proposed protection.** A catalogue refresh changes an app’s group. The ordinary pass removes its logo before checking whether the destination is loaded or its picture available. The brief covers commands and same-place redraws, leaving this path able to strand his blocks and take down a working doorway. Route every wanted app whose assignment changes through the checked move. Keep its source standing until the destination can be committed. Define `rebuild` at an unchanged place as a redraw. `hub/TownKeeper.java:508–516,542–545`, test lines 537–547, 1022–1029.

3. **An absent app has nowhere to keep its entrance.** Removal deletes its `Logo`. Keeping that record as standing instead reserves its place and lets doorway repair recreate its zone. Specify a sealed, world-local collection of absent apps’ edits keyed by app ID, excluded from standing-place, ownership and doorway indexes. Test a restart with the app missing from the catalogue and its old place occupied. `hub/HubData.java:418–425,497–505`, `hub/TownKeeper.java:641–655`.

4. **“Comes down as today” fails for a chest in the doorway.** Removing nearby logo blocks invokes a neighbour check that refuses block entities. Bypassing that check could break a written sign attached to the logo. Specify that removal leaves the block entity and its contents intact, and keeps the whole logo standing if safe removal is impossible. Test uninstall with both a filled chest and an attached sign. `zone/GateBuilder.java:449–450`, `zone/Neighbors.java:111–115,142,158`.

5. **The ownership boundary can swallow landscaping or repaint a missing mat.** `space()` includes the approach out to the exit. The recorded floor includes grass that naturally turns to dirt. Neither is evidence that the player built an entrance there. Conversely, the outer doormat row extends beyond the front layer, and a removed mat can look exactly like ordinary grass and dirt. Specify eligible local coordinates, preserve original ground separately from carried edits, and give missing `placed` entries backed by `ground` precedence over grass restoration. Test the actual seven patterns, including the absent eight-cell mat and cyan doorway base, through redraw **and** `front`. Check all 27 above-ground edits, vacated ground, and that every converter advanced. `zone/GatePlan.java:60,105–112`, `zone/GateBuilder.java:279,472–475`, `briefs/385-his-entrances.md:10–12,49,58`.

6. **A block ID cannot preserve the state the player built.** A dim or waterlogged light matches the new light’s ID. An ID-only comparison can reclaim it. On a move, rebuilding stairs from their ID loses their facing. `Placing` also triggers the same chunk hook as a player edit, so the redraw can record its own writes as his. Require full block states for carried edits and rollback, define equality for reclaiming a cell, and distinguish the operation’s own writes. Replace the old restored-light expectations with tests for both restored and still-edited states. `zone/Placing.java:38–47,61–71`, `mixin/HubBlockChangeMixin.java:20–26`, test lines 818–829.

7. **The converter bump makes legacy holes ambiguous even with the same icon.** The record stores a hash, not the old picture. Requiring the *same converter* sends the first planned redraw down the unknown-picture path. Its air fallback can fill a mined panel, even where the old doorway back or light position was fixed. Specify how to reproduce and verify the legacy plan by hash, recover fixed cells independently, and apply the stated limit only to genuinely unknowable holes. `hub/HubData.java:82–92`, `zone/GatePicture.java:128–133`, `zone/GatePlan.java:55–63`, `briefs/385-his-entrances.md:26–32`.

8. **Downgrade can freeze the town.** Release 30 decodes away the new field, then re-encodes the shortened record for its fingerprint. A seal covering nonempty edits consequently fails. Replace point 9’s predicted behaviour with the freeze and test an old-reader save followed by reopening in the new release, including absent-app edits. `hub/TownSeal.java:129–141,193–195`.

9. **The entrance colours have already been erased when the plan needs them.** `door()` clears the six source pixels before `GatePlan` sees them. Two icons differing only inside the doorway also have the same current hash, so one can change without triggering a redraw. Retain the pre-cut colours, specify fallback search order and ties for transparent pixels, define both mat columns, and hash the resulting back and mat. Correct the claim that *any* icon or short-name change redraws the logo. The comparison uses the rendered hash and the main short name. `zone/GatePicture.java:93,128–130,569–574`, `hub/TownKeeper.java:761–767`.

## The lead's answers (revision 2 of the brief)

1. Accepted in part. A redraw needs no snapshot: it touches no cell of his and heals itself (rule 6). The commands that carry his cells write one first (rule 5). Recovery by a program is a known limit.
2. Accepted, solved by not moving: an entrance with cells of his stays when its app changes its group (rule 2). `rebuild` is a redraw.
3. Gone: the logo of an absent app stays standing when he built on it, so nothing has to be kept elsewhere.
4. Gone with 3. `hub clear` and the moves refuse at a block entity.
5. Accepted: the cells that belong to an entrance are named, and a doormat that is gone stays gone.
6. Accepted: full states are read from the world when they are carried, equality is `Placing.still`, and the mod's own writes don't mark a cell.
7. Accepted, simpler: the fixed cells are known without the old picture. Only a block taken out of the picture itself can't be known from an old record.
8. Accepted: the freeze is the wanted behaviour, and it is tested.
9. Accepted: the colours from before the doorway is cut, the order of the fallback, the hash.
