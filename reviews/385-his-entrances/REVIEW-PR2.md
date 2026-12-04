# 385: check of the fixes after REVIEW-PR1, at 7ac99ebd

A fresh Claude agent (`claude-opus-5-5`). Paths are under `mod/src/main/java/dev/aresos/`. No blocking or should-fix findings.

## 1. Dirt counts like grass: yes, one rule

- **Paths:** first build, ordinary pass, `move`, `swap`, `front` and `clear` all use `floorObstruction` (`hub/Town.java:192-197`). Mat cells use the same `naturalGround`. `front` no longer picks or skips a place by a different rule than the later check. READ.
- **Other ground still refuses and is named:** air, farmland, path, coarse and rooted dirt, podzol, mycelium, mud, water, stone. RUN.
- **His own dirt:** a logo can now stand on it, but only the mat cells are written, and their original ground is recorded. Dirt on a new site never enters the grass record, so it isn't turned into grass later (`zone/GateBuilder.java:264`, `zone/EntranceChange.java:159-162`). READ.
- **Order:** the floor is now checked before the other checks, and only where it is loaded. An unloaded place still counts as not loaded. READ.

## 2. Shared doorway check: yes

- **Before the first change:** commands run it in `prepare`, before the snapshot and the writes (`zone/EntranceChange.java:239`). Redraws run it before the sign and blocks (`zone/Entrance.java:144`). READ.
- **Right zones left out:** all moving logos' own zones, collected before any target is checked. READ.
- **RUN, the real method on a fake level:**
- 240 places, each fully drawn against the other 239 doorways: 0 refusals. The same with his blocks filling the front layer and the mat dug out.
- 60 random three-logo cycles: 0 wrong refusals. A hand-made trigger and a hand-made return point were caught every time.

## 3. Quiet while not loaded: yes

READ, `hub/TownKeeper.java:545-557`:
- Not loaded says nothing and stays pending, so it is retried every 5 seconds, as before, and drawn once loaded. Rebuild still counts it as waiting.
- A lasting reason is said once. Walking away no longer overwrites the remembered notice, so it isn't repeated on return.

## KNOWN LIMITS (both READ, no block lost)

1. **A hand-made trigger that covers solid logo cells refuses a recolour.** `zone/ZoneData.java:55-60` doesn't ask whether the cell was already solid.
 - Sequence: he makes such a zone on a logo, then swaps it.
 - The refusal names the zone's app; removing that zone is the way out.
2. **The first build in an empty place doesn't use the shared check** (`zone/GateBuilder.java:245`). It can fill a hand-made trigger standing there in the air. This is older than this round and outside its decision.

## Not checked

The running game and the game tests; I only read the new tests. One experiment run was started with `&` inside a single call and waited for there; it has ended. My files are in the worktree's ignored `.work/fixcheck`.

VERDICT: SAFE

The lead accepts both known limits.
