# 385a progress

## Plan before implementation

- TownKeeper.round currently removes unwanted and reassigned logos before building, and removes standing logos again for a changed picture, converter, sign or rebuild. Inspect standing entrances before assignment or saving spots. Reserve edited entrances for their app, including a missing app, and reserve an unreadable entrance until it loads. Keep its original doorway. Redraw a standing logo in one checked operation. A failed redraw keeps the old record and retries.
- Town.build and GateBuilder.prepare/place still check fresh sites. Town.remove, its preflight and the scoped TownMoves swap/move pass must agree before the command saves places. Until 385b supplies carrying and clear, refuse a command that would strand an edit. Doorway repair changes only zones. Walking into a retained unwanted app needs a message even when its catalogue entry is missing.
- Scan only the three picture layers, the single front layer and eight mat cells. The approach, mat surround, decaying grass under the logo and neighbouring builds are outside. Keep original ground for later removal. A mat never laid by the mod has no replaced ground. Preserve its existing ground.
- Compare recorded blocks and planned blocks with Placing.still, including light level and water. Remember a changed recorded cell even when mined to air. Discover unrecorded solids on a loaded visit. Old records identify missing backs, lights and laid mat from geometry and ground. Only old missing picture pixels cannot establish a mined hole. Recognize matching target states, including air, on redraw, even if a crash saved some new blocks with an old record.
- Distinguish the mod's write at a particular position from neighbour changes. Check the entire entrance, sign, write footprint, entities and reactive neighbours before a write. Preserve edited displays, unrelated zones and block entities. Persist positions deterministically in the town codec so the seal covers them. Model release 30 discarding that field, freezing on its shortened fingerprint, and trust followed by discovery on return.

## Work remaining, in order

Write game regressions and record their failures against the old implementation. Implement ownership, redraw and reservation. Update HUB.md, verify through the laptop scripts, record limits and push.

The real seven entrances and the visual result on the owner's world are for the lead's copy-world comparison. Rules 3–5 and the converter are separate steps.
