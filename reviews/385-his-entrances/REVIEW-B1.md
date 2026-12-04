# 385b: the first review

A fresh Codex agent (`gpt-6.2-astra`, high), 2026-12-04.

Commit `c5f772cd3875e87c9b0b2e78ade3eed9ac3c1e36` can lose a block from the owner’s hand-built wall and report a complete save while an entrance edit is missing on disk.

Production paths below are relative to `mod/src/main/java/dev/aresos/`.

### BLOCKING

1. **`clear` can take ownership of another build’s block.** Mine one red picture pixel, then put a matching pixel there with a hand-built wall. Clear the wanted app. The pixel already matches the fresh picture, so it escapes the foreign-ownership check, which examines only physical changes. The new town record claims it. Uninstall the app and town removal deletes the wall pixel. Check foreign ownership for every cell a target will claim. High confidence. `zone/EntranceChange.java:153`, `zone/EntranceChange.java:223`.

2. **The save can silently omit an earlier edit.** An autosave of entrance B fails after its chunk loses its dirty flag. Clear A. The flush can skip B, and the command sees no *new* failure revision. Its snapshot covers A, leaving B’s edit recoverable only while it remains in memory. Use the existing complete-save repair and failure-accounting path, including rewriting retained failed chunks and reporting unrecoverable writes. High confidence. `hub/TownMoves.java:387`; compare `mod/src/client/java/dev/aresos/client/WorldSaves.java:142`.

3. **A customized display can be destroyed or left behind.** Give the standing display a custom name while leaving its shown text and position alone. Clear discards it, and the snapshot lacks its custom data. Separately, move an edited display to integer coordinates inside the entrance and swap. Its zero-sized bounding box misses every strict per-cell intersection, so the exchange can leave it behind. Check customized display data before discard, and include entity anchor positions in occupancy checks. High confidence, including the intersection behavior in the cached game classes. `zone/EntranceChange.java:79`, `zone/EntranceChange.java:183`, `zone/GateBuilder.java:354`, `zone/Neighbors.java:193`.

4. **An unsuccessful command can erase recovery history.** With 20 snapshots, start a swap and let the apps-file write fail. The blocks roll back, but the oldest snapshot has already been deleted. It may be the only copy of a previously cleared entrance. Keep the pending snapshot through rollback, and prune committed history only after success. High confidence. `hub/TownMoves.java:349`, `hub/TownMoves.java:357`.

5. **A successful swap can prevent its own reversal.** Let recorded grass beneath a logo decay to dirt. The first swap accepts that dirt using the departing record. The arriving record remembers only currently green grass. Swap back immediately and the same floor now fails the untouched-ground check. Preserve the site’s recorded grass positions through an exchange without changing the owner’s landscaping. High confidence. `hub/TownMoves.java:278`, `zone/EntranceChange.java:156`, `hub/Town.java:185`.

6. **`front` can report success just before a logo disappears.** An unedited logo stands at `N0L0`, but its shared app preference names an unloaded far row. `front` selects `N0L0` and skips saving because the logo already stands there. The next ordinary pass removes it and waits for the far destination. Persist first-build assignments for stationary apps with stale preferences, including on the no-move path. High confidence. `hub/TownMoves.java:185`, `hub/TownMoves.java:191`.

### SHOULD FIX

- A retained absent app can occupy `move`’s first candidate. The command stops even with the next place free. Reserve standing nonparticipants during assignment. `front` also checks vacant sign space using `"?"`, so a block higher in the actual sign space aborts the arrangement instead of being named and skipped. Check the actual sign during selection. High confidence. `hub/TownMoves.java:143`, `hub/Town.java:152`.
- The snapshot test accepts the expected cell count and one red block anywhere. Duplicated positions or wrong properties elsewhere pass. Compare the newly created file’s complete position-to-state map against the pre-command world. High confidence. `mod/src/gametest/java/dev/aresos/test/TownGameTests.java:2003`.

### Eight checks

1. Preflight and application run synchronously. Block placement, sign insertion and the apps-file commit can still fail after writing starts. Rollback covers staged blocks and signs. Record installation and road updates follow the apps commit outside that handler.
2. Each source reads 584 live states, including air, the front layer and eight mat cells. Fluids, waterlogged blocks, door or tall-plant halves, beds, pistons, leaves and attached decorations refuse before movement.
3. Local depth, rightward column and height are preserved. Accepted stairs, slabs and pillars receive one vanilla rotation. Walls, fences, panes, buttons, levers, torches and carpets refuse. Signs, banners and heads refuse as block entities.
4. Both sides of an exchange and all sources of a three-logo cycle are captured before overlay. Unloaded participating destinations refuse. Finding 1 is the exception for unchanged foreign cells.
5. The old mat returns to recorded ground. Surrounding floor stays as found. Writes suppress shape updates and drops, and preflight rejects reactive neighbours. Finding 5 affects reuse of that ground.
6. Timestamp-and-UUID NBT files under `data/aresos/entrance-snapshots/` contain source records and full source and destination cell states. Linux forces the file and directories before mutation. A snapshot-write failure stops the command. **KNOWN LIMIT:** power loss during the final save can require manual recovery. `hub/EntranceSnapshots.java:70`, `hub/TownMoves.java:373`.
7. `front` uses pinned-first catalogue order, reserves absent standing apps, includes newcomers and refuses an exhausted group. Frozen or unreadable towns refuse. `clear` rebuilds wanted apps, removes unwanted ones, accepts unedited entrances and refuses unknown or ambiguous names.
8. Detected flush failures name the snapshot. Findings 2, 4 and 6 make some success or refusal messages misleading. Existing tests can fail, but they do not compare every destination and snapshot cell after rearrangement.

I added seven regression cases in `mod/src/gametest/java/dev/aresos/test/ReviewGameTests.java` and registered them in the Fabric game-test manifest. I checked registration and whitespace. The tests were neither compiled nor run. The owner’s world, power-loss behavior and a second complete client run remain unverified.

VERDICT: NOT SAFE

## The lead's sorting

By the harm if it ships and how it can happen in the owner's world.

| Finding | Decision |
|---|---|
| 1. A block of another logo that looks like the picture is taken over | Fix, with the same rule as in 385a's review: a cell that is recorded to another logo is never claimed, changed or not. |
| 2. The save after the command can leave out an older failed write | Fix only by using the complete save that `/sethome` uses, with its answer. If the server side has nothing to reuse there, it is a known limit: it needs a disk that failed a moment before, and the log says that. |
| 3. A display entity with data of its own, or at an edge | Known limit: such entities exist only through commands he types for that. Item frames, paintings and armour stands have a size and are found. |
| 4. The oldest snapshot goes before the command has succeeded | Fix: prune after success. |
| 5. After a swap the way back is refused because the grass under the logo became dirt | Fix. He meets this himself. |
| 6. `front` says that a logo stands right, and the next round moves it away | Fix: after `front` the saved places and what stands agree for every app, also for those that didn't move. |
| `move` stops at a place that is taken although the next one is free; `front` looks for the sign's space under a wrong name | Fix both. |
| The snapshot test compares too little | Fix: every cell. |
