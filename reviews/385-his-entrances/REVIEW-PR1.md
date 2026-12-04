# 385: review of the whole package from the other family

A fresh Claude agent (`claude-opus-5-5`), 2026-12-04, at `44f90f09`. It is also the check of the fixes after REVIEW-A1 and REVIEW-B1.

I found no sequence in which the code overwrites, drops, misplaces or forgets a cell of his beyond the brief's rules and the accepted limits. One small fix is worth making before release.

Paths are under `mod/src/main/java/dev/aresos/`.

## The same kind of defect a second time

**REVIEW-B1 finding 5 ("grass became dirt, so the way back is refused") returns one step further on.** The fix covers only the floor under the logo. The rule is wrong, not just a missed line: dirt that Minecraft makes under a block should not count as landscaping that blocks a command.

### SHOULD FIX 1: a block of his on the ground in front of the logo makes `clear` and `swap` refuse
`hub/Town.java:154-163, 194-204`; `hub/TownMoves.java:290-291`

1. He puts a concrete block, stairs or a slab on the ground beside the door. That is the front layer, so it belongs to his entrance.
2. The grass under it turns to dirt within minutes.
3. He types `/aresos hub clear chrome`, swaps that logo, or runs `hub front` when another app should take that place.

- **Why it refuses:** dirt is allowed only where the old logo's grass record has it (`GatePlan.floor()`, depths 0 to 2) and in the doormat. The front layer's other 10 ground cells are in neither.
- **What he sees:** "…cannot stand at … The ground at … isn't untouched grass." Nothing changes and nothing is lost.
- **Why it matters:** `clear` is rule 2's way out. Putting grass back doesn't last while the block stands; he has to take the block away first.
- **Smallest fix:** let `prepareEntrance` and `frontObstruction` accept dirt like grass (`EntranceChange.matGround`) for the whole floor. Those commands write no floor except the mat, whose original ground is recorded. Other ground still refuses.
- **Evidence:** I RAN the game's light rule that decides this. Concrete, wool, log, stairs and slab kill the grass; glass doesn't. I also counted the 10 cells. The refusal path I READ.

The same fix covers a milder case. A place just left by `move` or `front` keeps its dirt, so moving straight back goes one place further on. The ordinary pass can also call that place "blocked by something of yours". In a small simulation of grass spread, a 12 x 3 patch took a median of 9 minutes to grow over, 19 at most. The report's judgment call to leave the dirt is fine by the brief.

## KNOWN LIMITS

2. **Going back to release 30 and typing trust there repeats the original incident.**
 - Release 30 freezes, as intended, but its own chat line tells him to type `/aresos hub trust`.
 - If he does, it sees converter 4 instead of 3, takes each logo down and builds it again (`main`'s `TownKeeper.java:548-551`). His blocks stay behind and the logos move.
 - This package can't change release 30. `HUB.md` and the rollback note should say: don't trust the town in release 30; go forward first. READ.
3. **REVIEW-A1 finding 2 is closed for redraws only.**
 - `Entrance.java:145-155` protects other zones' triggers and the floor under their return points. `EntranceChange.checkWrites` (`:216-240`) has no such check.
 - So a swap can fill a hand-made trigger in a see-through part of a picture, or take away a logo's top under a return point.
 - It needs a hand-made zone inside or on a town logo, plus his own command, and no block is lost.
 - Fix when convenient: share that loop.
4. **A stair, slab, pane, torch or door of his within two cells of a change keeps that logo in its old picture.** It stays so until he moves the block, and the town retries every 5 seconds (`Neighbors.java:101-127`). It is said once, and the logo and its doorway keep working.

By the brief's rule, not a defect: where his blocks already equal converter 4's new colours, they become the mod's again and follow the next icon change.

## What I tried to break and couldn't

- **First visit, releases 29 and 30.**
- `Entrance.inspect` judges a recorded cell against the block ID in its own record, never against the new plan. Untouched black backs and group-coloured mats are therefore redrawn.
- `main`'s `Logo.without` drops changed cells from `placed` but keeps `ground`. Missing back, light and mat cells are therefore his, grass and dirt included.
- An edit made before the first inspection doesn't hide the others.
- **The mod's writes against his.**
- Every town write goes through `Placing`, and the guard covers one exact position, so neighbour changes still count as his.
- Mining, `/fill`, pistons and explosions reach the chunk hook. Missed changes are found by inspection.
- `/aresos logo`, both kinds, refuses his cells, holes included.
- **All or nothing.**
- Checks, snapshot, writes, apps file and records run in one tick. Old signs and records stay until the apps file is saved.
- The later record steps repeat checks that already passed against the same zones and logos. Rollback restores exact states.
- Snapshots are pruned only after a successful flush.
- **Redraw.** A half-drawn logo heals at the next redraw. His cells are never in the write set, and neither are blocks recorded to another logo.
- **Commands.** In a cycle every occupant of a target place is itself moving or reserved. Absent apps keep their place. `front` saves stale places also when nothing moves.
- **Town file refused at load.** Entrances don't overlap each other, and `PlaceTest` keeps them off the pad and roads. The edit list can't trip `HubData.check`.
- **The other review fixes:** closed as sorted.

## What I ran

Plain Java with the builder's compiled classes for this same commit and the game's registries; no Gradle, no game.

- **240 places:** 584 entrance cells each, no overlap, no planned block outside its entrance.
- **Carrying cells** between all 16 pairs of directions: 0 mismatches.
- **Left and right** of back and mat: correct for all four directions.
- **The colour rule** against my own reading of the brief, 20,000 random sparse pictures: 0 mismatches. The hash changed every time only a cut cell changed the back.
- **Palette:** all 60 are full blocks; none falls, ticks or glows. Wool becomes concrete in the mat.

## What I did not check

- The running game, the game tests (their results are the report's claim) and the copy of his real world.
- A real power cut or disk failure.
- Release 30's actual jar; I read `main`.
- Whether the old front places in his world have holes or dirt where he cleared them. `hub front` would pass such a place by and name the block; the copy test will show it.

VERDICT: SAFE

## The lead's decision

| Point | Decision |
|---|---|
| Should fix 1, dirt on the ground | **Fix** as proposed, as a rule: dirt counts like grass for the whole floor of an entrance, in `prepareEntrance`, `frontObstruction` and the ordinary pass. Any other ground still refuses. |
| Known limit 2, trust in release 30 | Written into HUB.md where it tells the way back: don't trust the town in release 30, go forward first. The release's rollback note comes from the release's session. |
| Known limit 3, triggers and return points in commands | **Fix**, because it is the same defect as REVIEW-A1's second finding on the other path: one shared check for redraws and commands. |
| Known limit 4, his stair or torch beside a change | Accepted, written into HUB.md. |

## On a copy of his world (2026-12-04, at `44f90f09`)

A fresh Codex agent (`gpt-6.2-sol`, high) opened a copy of his world, saved on release 29, in the test game and compared every block of every saved chunk.

- **After the update** all seven logos stood where they stood, with converter 4. All 87 cells he had changed held exactly what they held, 4 of them air. Everything else that differed was a logo, a doorway's back or a tick of grass. Opened again, only grass ticked.
- **`/aresos hub front`** moved six apps to the front rows with his cells in the same places of the logo, left their old places as untouched ground, and named the black concrete at 18, 63, -10 that blocks E0L0. With those eight blocks dug out and filled with grass it moved all seven.
- **Main's mod on the same copy** left 49 of his cells behind at four old places. That is what this package is for.
- **Not shown:** the real artwork of four apps, whose icons the test couldn't read. It used a made-up picture for them.
- **One more fix from it:** on the first visit the chat says "stays as it was: The entrance isn't loaded ... retry" for logos that are renewed seconds later. A place that is only not loaded yet is no news: the ordinary pass says nothing about it.
