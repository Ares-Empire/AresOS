# 385: his changes to an app's entrance stay with the app

**His words** (2026-12-03, release 29): "in the mc world there were a bunch of random blocks. those were ones that I placed last time inside the apps but apparently the apps moved. I changed the entries
of some of the apps to look a bit nicer. can we save that and make sure the blocks I placed dont show up in random places?"

**What happened,** from the game's log of 2026-12-02 22:05:33 and a copy of his world:
- Release 29 brought a new picture converter, so every logo was due to be redrawn. The town takes a logo down first (`Town.remove`) and then builds it (`Town.build`). A block he had changed stays his, so the build found the
  place "not clear". All seven logos moved to another place, and his blocks stayed behind.
- This is HUB.md 2.5's rule ("a logo with something of his in its place moves one place on"), and the rule is wrong for him: those blocks belong to the app.
- He has since cleared the old places and changed **all seven entrances again** where the logos stand now. His pattern is the same everywhere: the doormat (8 blocks, the group's concrete by the mod) and the black back of the doorway
  (6 blocks, `GatePalette.BLACK` in `GatePlan.of`) get the logo's own colours. Chrome, Discord and Notepad have both; Lan Mouse, Lunar Client and Terminal have a black doormat and keep the black back; LocalSend has no doormat (grass and dirt) and a
  cyan base in its doorway. Above the ground that is 27 blocks.
- It can happen again without a release: a logo is drawn again whenever its rendered picture, the app's name or its main short name changes (`TownKeeper.changed`).

Revision 2 (2026-12-03). The first plan was checked by a fresh Codex agent: NOT READY, nine findings (`reviews/385-his-entrances/PLAN-CHECK.md`). Most came from carrying his blocks around by themselves. Now the town does nothing to an entrance he changed
except drawing around his blocks, and only a command of his moves or clears one.

## The rules

**What belongs to an entrance.** Cells counted from the logo's own corner: the box 12 wide, 12 high and 3 deep, the layer of 12 x 12 in front of it, and the 8 cells of the doormat. Nothing else: not the way to the door, not the ring around the doormat, not the grass under
the logo, whatever it turned into, and nothing he builds beside or behind it.

**Which of these cells are his.** The record gets one optional list: the cells that are his (positions only; what stands there is read from the world). A cell becomes his when a recorded block changes (`HubData.forget` drops it from `placed` today and leaves no trace) and
when something stands in a cell where the mod placed nothing. A cell that holds exactly what the mod would have there (by `Placing.still`, or air where the picture has nothing) is the mod's again at the next redraw. The mod's own writes never mark a cell:
`HubBlockChangeMixin` sees them too, so the operation says that it is the one writing.

1. **A redraw happens in place.** For a logo whose place doesn't change, `Town.remove` and then `Town.build` is replaced by one operation: the new plan is compared with the record, his cells are left as they are (air included), every other cell gets the new picture. All checks come before the first
   change. If it can't be done (not loaded, or something of his would fall or break), the logo stays as it was and works, the game says why once, and the town tries again later. The path "came down to be renewed but cannot stand" goes. `/aresos hub rebuild` is a redraw of every logo that
   stands in its place.
2. **An entrance with cells of his never moves and never comes down by itself.** If its app changes its group, it stays where it is, and that place stays saved with the app. If its app is uninstalled or leaves My apps, the logo stays standing with everything in it. Walking in says that the
   app isn't installed, and the game says once that the logo stays because he built on it, with the command that takes it down. If the app comes back, everything is as it was. An entrance without cells of his does what it does today.
3. **His commands take his cells along.** `/aresos app swap`, `/aresos app move` and the new `/aresos hub front`: his cells are read with their full block states, turned with the logo, and stand in the new place in the same cells. Where he had taken a block out, it is out there too. The old place is left
   as untouched ground, doormat cells included. All of it is checked first, in one tick, all or nothing. A block that holds something (any block entity), and an entity of his in the entrance, refuse the command and are named: nothing of that kind is carried or destroyed.
4. **`/aresos hub clear <app>`** takes a logo down with his cells, by the same checks. It is the way out of rule 2. Asked for an app whose logo should stand, it builds a fresh one afterwards.
5. **Before rules 3 and 4 change a block,** the entrances involved are written to a file of their own beside the world's other AresOS data (app, place, every cell with its full state, the time), synced to the disk; the last 20 stay. After them the world is saved completely (`saveEverything` with flush,
   as `/sethome` does). A power cut within that save can leave blocks and records apart. The file then still has his entrance. Putting it back from there is work for the lead, not a command: a known limit.
6. **A crash during a redraw heals itself:** cells that were already drawn equal the new plan and are the mod's again at the next redraw. No cell of his was touched.

**Records of today (release 29 and 30).** They have no list. On the first visit, before anything is drawn, it is made from the world:
- A cell with a block and no record is his.
- The fixed cells of every gate are known without the picture: the doorway's back (6), the two lights, and the doormat (8, from `ground`). One that isn't recorded any more is his, whatever stands there, grass and dirt as well, and is never put back to grass by the redraw.
- A block he only took out of the picture itself leaves no trace in an old record, and the redraw fills it. Known limit. There is none in his world.

**Back to release 30:** its mod drops the new list when it reads the town file, so the seal no longer holds and the town freezes (`TownSeal.trusted`). That is the safe side: a frozen town draws and moves nothing. After an update forward again the town says what `/aresos hub trust` is for, and the list
is made from the world as above. Both are tested and said in the report.

## Decided by the owner (2026-12-03)

- **"Yes, for every app":** the doormat and the back of every doorway take the logo's own colours, as he did by hand. `GatePicture.door` clears the six cells of the opening before the plan sees them, so the picture keeps their colours from before. The back is those six. Where one is
  see-through, it takes the nearest coloured cell of the same row of the picture, the left one of two equally near, then the row above, and black if there is nothing. The doormat's two columns carry on the picture's lowest row of these same six. Back and doormat are part of the picture's hash, and the converter gets a new number, so
  every logo is drawn again once. `/aresos logo` builds its gates the same way.
- **"Yes, back to the front":** his seven apps go back to the front rows with his changes. They stood at N0L0 (Chrome), N0R0 (Discord), N1L0 (LocalSend), S0L0 (Notepad), S0R0 (Lan Mouse), S1L0 (Terminal) and E0L0 (Lunar Client), and stand now at N1R0, N1L1, N1R1, S1R1, S1R0, S1L1 and E0R0.
  `/aresos hub front` gives every group's apps the nearest places in the order of a first build (`Assignment` without the saved places). He types it once after the update. A place with something of his that belongs to no logo is passed by, and the line names the block: in front of E0L0 there are still
  8 blocks of his old black doormat in the ground, at 18 to 21, 63, -10 and -9.

## Tests

Game tests as `TownGameTests` has them, each red without the code, with the records as release 29 writes them:
- **His world's pattern,** built in the test: the doormat and the back changed in the logo's colours, a doormat of another colour with the black back kept, no doormat at all (grass and dirt) with six blocks as a base in the doorway, one single block in the front. Then an older converter and a changed picture.
  Every logo stands where it stood, every cell of his is the same, every other cell is the new picture, and every record has the new converter number.
- The same again with the next converter, and with a save and a load in between. Then through `hub front`: the cells are the same counted from the logo, the old places are untouched ground.
- A redraw that would drop a torch or sand of his; a chest and a written sign in the doorway for rules 1 to 4; a half loaded place; a light he dimmed or put water in, and the same light put back.
- An app that changes its group, one that is uninstalled and comes back after a restart, with and without cells of his.
- A swap and a move that turn the logo, with stairs. `hub front` with two logos that take each other's place and one blocked place. A refusal changes nothing at all.
- A crash after some blocks of a redraw and before the record (the old record with the new blocks). The file of rule 5 is there before the first block changes.
- Release 30's reader and back.

**On his world:** the lead runs the finished jar on a copy (never the live one, and nothing of it goes into the repository) and compares every block before and after the update and before and after `hub front`.

## Steps and rules

| Step | What | Builder |
|---|---|---|
| 385a | The list, rules 1, 2 and 6, records of today, release 30 and back | Codex Astra |
| 385b | Rules 3 to 5 and `hub front` | Codex Astra |
| 385c | The logo's colours in the doormat and the doorway's back | Codex Sol |

Each step changes `docs/design/HUB.md` where it tells the old rule (2.5, 3.2 to 3.4, the revision notes at the top). A miss here stays hidden until the next update and costs him what he built by hand, so each step gets a fresh Codex review and the whole of it one Opus review before the merge.
Rules as in `briefs/380-style-switch.md`, "Rules for every step", and `mod/README.md`: build and test only through `mod/dev/build.sh` and `mod/dev/client-test.sh`, one run at a time. No jar with a new converter number reaches a release without 385a.
