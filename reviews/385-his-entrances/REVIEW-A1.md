# 385a: the first review

A fresh Codex agent (`gpt-6.2-astra`, high), 2026-12-03.

**Commit `8d68b8d91e060ef0d9397bbabac386b401487aee` is not safe to release.** The ordinary town pass preserves the seven reported entrance patterns by inspection. A redraw can still destroy part of a hand-built logo, disable another doorway, or change a block the owner placed.

## BLOCKING

1. **Town and hand-built logos can overwrite each other.** The owner mines a town logo’s edge. `/aresos logo` accepts the resulting air and fills it with another gate. In the reverse direction, a manual wall occupies a transparent town pixel. A redraw to that same colour claims the wall block, and the next colour change repaints it. Check town edit reservations before manual placement and exclude blocks recorded to another logo before adopting matching pixels. **High confidence.** `mod/src/main/java/dev/aresos/zone/GateBuilder.java:246`, `mod/src/main/java/dev/aresos/zone/Entrance.java:69`

2. **A redraw can disable another app’s working doorway.** The owner sets a one-cell trigger in a transparent part of a picture. The next picture fills that cell, making entry impossible. Alternatively, the owner saves a return point on top of a logo, then a redraw removes its supporting pixel. Return teleportation now refuses. Check new solids against other trigger boxes and check support beneath affected exits against the proposed drawing. **High confidence.** `mod/src/main/java/dev/aresos/zone/Entrance.java:117`, `mod/src/main/java/dev/aresos/zone/ZoneData.java:45`

3. **A preserved grass block can turn to dirt because of the redraw.** The owner places grass inside an open part of the picture. The next picture leaves that cell alone but places opaque concrete immediately above it. Preflight accepts grass as ordinary ground, then vanilla’s random tick turns it to dirt. Refuse a write that would kill retained grass below it. **High confidence.** `mod/src/main/java/dev/aresos/zone/Neighbors.java:184`

4. **An unreadable edit list exposes a working town doorway to `/aresos zone remove`.** An invalid position makes the hub refuse the town file and adopt no logos. The command then finds no town owner for the still-working zone and deletes it. Doorway repair remains disabled during refusal. Defer removal of ambiguous town-shaped zones while ownership records are unavailable. **High confidence.** `mod/src/main/java/dev/aresos/hub/HubData.java:259`, `mod/src/main/java/dev/aresos/zone/ZoneCommands.java:104`

5. **Crash recovery depends on which files survived and which icon comes next.** If the new record and seal survive with an older chunk, inspection marks the old pixels as the owner’s and the current picture hash suppresses repair. If a partially redrawn chunk survives with the old record and the icon changes again before restart, the intermediate pixels also become permanent edits. Persist the intended changes before drawing and reconcile them before ownership discovery, retaining them until the chunks and record are durable. **High confidence in both recovery failures. Actual disk-write timing was not measured.** `mod/src/main/java/dev/aresos/zone/Entrance.java:42`, `mod/src/main/java/dev/aresos/hub/TownKeeper.java:568`

6. **A natural block change can leave a permanent hole.** A leaf grows into a transparent pixel and decays. The chunk hook records the position as edited. When the next icon needs a solid there, redraw preserves air despite the owner never mining that pixel. Distinguish removal of a recorded panel from transient occupancy of previously empty space. **High confidence.** `mod/src/main/java/dev/aresos/hub/HubData.java:583`, `mod/src/main/java/dev/aresos/zone/Entrance.java:71`

## SHOULD FIX

- An unloaded standing logo sets the whole town pending even when its app, assignment and picture are unchanged. Every 100 ticks the keeper scans the loaded entrances again. Retry the affected entrance when its chunks load. **High confidence.** `mod/src/main/java/dev/aresos/hub/TownKeeper.java:503`
- For a gate built without a mat, ordinary grass in the unlaid mat cells counts as an edit and can reserve an otherwise untouched entrance after uninstall. Use the original ground record to distinguish an omitted mat from a removed one. **High confidence for records with an omitted mat.** `mod/src/main/java/dev/aresos/zone/Entrance.java:42`

## Eight checks

1. The ordinary pass reserves edited entrances before assignment, including through group changes, uninstall, return and town growth. Same-ID renames and rebuilds redraw in place. Swap and move check removal first. Explicit clear belongs to 385b.
2. Reclaim compares against the **new** picture. Full, dry lights qualify. Dim or waterlogged lights remain edits. Other blocks use block ID, so neighbour-dependent properties alone do not establish ownership.
3. The write guard covers the exact position `Placing` writes. Fresh town builds are indexed afterward, and doorway repair writes only zone data. Natural changes and other logos expose the ownership failures above.
4. Redraw checks loaded chunks and entities, occupied cells, fluids and reactive neighbours before ordinary writes. The checks miss doorway support and grass survival. An unchecked throw after placement begins bypasses the rollback at `Entrance.java:95`.
5. Legacy discovery waits for the entire entrance and infers missing backs, lights and recorded mat cells independently of the new icon. Repeating discovery preserves the list. **KNOWN LIMIT:** a mined legacy picture pixel has no surviving evidence.
6. Release 30 drops the list on decoding, invalidating a seal that included it. Returning forward permits trust and rediscovery. Invalid or out-of-entrance positions refuse adoption. Finding 4 covers the command bypass.
7. Each standing entrance contributes 584 cells per full inspection. The new scan checks chunk availability without requesting loads. Identical redraw refusal messages are suppressed, though the scans repeat.
8. The seven-pattern fixture has meaningful block, place and ownership assertions. Its legacy shape agrees with the parent’s `Logo.without`, which filtered `placed` and retained `ground`. It synthesizes converter 2 and drops the list in memory. The downgrade test uses the old codec.

I added and registered **nine review game tests** in `mod/src/gametest/java/dev/aresos/test/ReviewGameTests.java`. Static checks passed for registration, fixture geometry and whitespace. I did not compile or run the tests, open the owner’s world, run release 30, or reproduce a power cut. The builder’s report records one successful full server build and two successful client runs.

VERDICT: NOT SAFE

## The lead's sorting

By the harm if it ships and how it can happen in the owner's world.

| Finding | Decision |
|---|---|
| 1. A town logo and a hand-built one overlap | Fix: a hand-built logo respects the cells that are his in a town logo, and a block that is recorded to another logo is never taken over. |
| 2. A redraw fills another doorway's trigger or takes the ground from under a return point | Fix, in the checks before the first write: such a redraw is refused like the others and said once. |
| 3. Grass he put inside a picture turns to dirt under a block | Proposed known limit. It is what Minecraft does with any covered grass, the cell stays his, and refusing would keep the whole logo old for it. |
| 4. `/aresos zone remove` while the town file can't be read | Proposed known limit, if it is as on main today: only his own command on a named doorway does it, and a damaged file comes first. |
| 5. A power cut between the chunks and the record | Fix by narrowing: the world is saved completely once after a round that redrew something, as `/sethome` does. No journal. What is left is a cut within that one save, and it keeps too much, never too little; `/aresos hub clear <app>` is the way out. Known limit, written down. |
| 6. A block that stood for a while in an empty cell leaves a hole | Fix, as the brief has it: a cell is his when a recorded block of the mod changed, or while something stands in a cell where the mod placed nothing. Air in a cell where the mod never placed anything is not his. He meets this himself: a block set by mistake and taken away again. |
| An unloaded logo keeps the whole town scanning | Fix. |
| Grass in a doormat that was never laid counts as a change | Fix, from the ground record. |
