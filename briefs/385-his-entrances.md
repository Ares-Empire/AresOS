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
- It can happen again without a release: any change of an app's icon, name or short name redraws its logo (`TownKeeper.changed`).

## What must be true afterwards

1. **A redraw never moves a logo.** It is drawn again where it stands, whatever he has put into it or taken out of it.
2. **A redraw never touches what he changed.** In a logo's own space, a cell is *his* when it isn't as the mod left it: a recorded block that is another one now or is gone, or a block where the mod had placed none.
   The redraw leaves these cells exactly as they are, air included, and draws the others. Today's record can't say it: `HubData.forget` drops a cell from `placed` the moment its block changes, so a block he took out leaves no trace.
3. **The town knows which cells are his** and keeps that in the logo's record, so that it still knows after the next redraw, a restart and a new converter. If he puts the mod's own block back, or the new picture has that very block there, the cell is the mod's again.
4. **Nothing comes down that can't go up again.** Everything is checked before the first block changes. If a redraw can't be done (not loaded, or something of his would fall or break), the logo stays as it was and works, and the game says why once. The town tries again later.
5. **Where a logo does move, his changes go with it:** `/aresos app swap` and `move`, and `hub rebuild`. His cells are read before, turned with the logo, put into the new place, and the old place is left as untouched ground. A block that holds something (a chest, a written sign,
   anything with a block entity) is never carried and never destroyed: the command is refused and names it. A redraw leaves such a block alone like any other of his.
6. **An app that goes away** (uninstalled, or out of My apps) takes his changes with it: they are kept with its record and leave the world, and come back with it. With a block that holds something, the logo comes down as today, that block stays, and the game says so.
7. **The ground counts too:** the floor under the logo, the doormat and the layer in front, where the mod placed or recorded something. What he builds around a logo is not part of it and is never touched, as today.
8. **The first visit after the update changes nothing of his.** His blocks stand in logos of today's records, which know nothing of "his" cells: they are found by comparing the world with the record and with the plan it came from: a cell the old plan has (the same picture and converter, or the record's `ground` for the doormat) and the record
   hasn't is his, and so is a block where the old plan has none. Where the old picture is no longer known (the icon changed with the update), any cell in the logo's space that isn't air and isn't recorded is his, and so is any doormat cell that `ground` has and `placed` hasn't.
   What can't be known then is a block he only took out of the picture: say so as a known limit. His world has none. Nothing has to be prepared in his world.
9. **Back to an older release:** release 30's mod reads the new record, ignores what it doesn't know, and his blocks stay in the world. It may then move a logo again: a known limit, said in the report.

**Decided by the owner (2026-12-03: "Yes, for every app"):** the doormat and the back of every doorway take the logo's own colours, as he did by hand at all seven. The back carries the picture on; where the picture has nothing there, it takes
the colour next to it. The doormat carries on the picture's lowest row. This needs a new converter number, so every logo is redrawn once. That redraw is the first real test of points 1 to 4: what he did by hand stays, block for block.

**Decided by the owner (2026-12-03: "Yes, back to the front"):** his seven apps go back to the front rows, with his changes. They stood at N0L0 (Chrome), N0R0 (Discord), N1L0 (LocalSend), S0L0 (Notepad), S0R0 (Lan Mouse), S1L0 (Terminal) and
E0L0 (Lunar Client), and stand now at N1R0, N1L1, N1R1, S1R1, S1R0, S1L1 and E0R0. A new command, `/aresos hub front`, gives every group's apps the nearest free places in the order of a first build (`Assignment` without the saved places), through point 5's move: checked as a
whole first, all or nothing, one line at the end. He types it once after the update; nothing moves by itself. A place with something of his own that belongs to no logo is passed by, as today.

## How

- The redraw is one operation beside `remove` and `build` in `GateBuilder` and `Town`: it takes the standing record and the new plan and works out the changes, checks all of them, then places them through `Placing`. `TownKeeper`'s pass uses it wherever it now takes a standing logo down to renew it in the same place.
  The path "came down to be renewed but cannot stand" goes away with it. So do `refused` places that came only from there, if nothing else uses them.
- The record: one optional field in the logo's record in `town.dat`, with each of his cells by its place in the logo. For points 5 and 6 it also holds the block. The seal (`TownSeal`) covers it like the rest.
- The doorway keeps working: the zone, the exit and the sign stay the mod's. A sign he edited or moved is his, as today.
- `HUB.md` 2.5, 3.2 to 3.4 and the revision notes at the top that tell the old rule are changed with the code.

## Tests

Game tests as `TownGameTests` has them, each red without the code:
- **The release 29 case:** seven logos of an older converter, a changed doorway back in some, one block taken out, one block added in front of nothing, the ground changed in one, then the redraw. Every logo stands where it stood, every cell of his is the same, every other cell is the new picture.
- The same a second time with another converter, and after the world was saved and loaded in between.
- A redraw whose new picture leaves one of his blocks standing alone in the air, one with a torch on a logo's block, one with sand, one with a chest in the doorway; and a place that is half loaded.
- A swap and a move between two directions (the logo turns), with stairs or another block that has a facing. A refusal because of a chest changes nothing at all.
- `hub front` with his seven places of today, changes in every entrance, two logos that take each other's place, and one place in front that is blocked.
- An app that goes and comes back, with the same place free and with it taken.
- A record without the new field (release 29's and 30's), and a crash between the blocks and the record: the next start must not take the mod's new blocks for his.
- One test on a copy of the old record format from a real world, without any of his data in the repository.

**On his world:** the lead runs the finished jar once on a copy of his world (never the live one, and nothing from it goes into the repository) and compares every block before and after: his cells above the ground and in all seven doormats are the same, and no logo moved.

## Steps and rules

| Step | What | Builder |
|---|---|---|
| 385a | Points 1 to 4, 7 and 8, with the record and the tests for them | Codex Astra |
| 385b | Points 5 and 6 | Codex Astra |
| 385c | The doormat and the doorway's back in the logo's colours, and `/aresos hub front` | Codex Sol |

A miss here stays hidden until the next update and costs him what he built by hand. So the plan gets one check by another agent before 385a, each step a fresh Codex review, and the whole of it one Opus review before the merge.
Rules as in `briefs/380-style-switch.md`, "Rules for every step", and `mod/README.md`: build and test only through `mod/dev/build.sh` and `mod/dev/client-test.sh`, one run at a time. No jar with a new converter number reaches a release without 385a.
