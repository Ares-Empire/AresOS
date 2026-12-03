# 384a builder report

## Done

Traced the walk-in launch from the saved zone to the client. Stopped at the scope mismatch below as requested. This commit contains the report only.

## Plan gap

Point 6 limits the keyboard wait to gates and walls. A floor logo or a hand-made zone can open the same app through the same packet as a gate or wall.

1. `/aresos logo terminal floor` calls `LogoBuilder.plan` with `floor = true`. The trigger is the space above the floor logo. The wall branch of the same method puts the trigger in front of the wall. Both write an `AppZone` without a `gate` field or a wall/floor field. `/aresos zone set terminal` also writes an `AppZone`, with an empty protected block list. See `LogoBuilder.java` and `ZoneCommands.java`.
2. The Live host walks in from outside. `WalkInZones.tick` detects the new intersection, stores the zone under a new visit number, and sends `ZoneLaunchPayload(current.app(), visit)`. That code runs for all four forms and sends only the app ID and visit number. The saved zone stays on the server.
3. The `AresOsClient` receiver accepts the nonzero visit in Live mode and calls `launch` immediately. It has no field that distinguishes the four forms. A wait on every nonzero visit would delay floors and hand-made zones too. The existing `WalkInLogosClientGameTest` explicitly walks onto a floor logo and expects a launch followed by the normal zone return.
4. The slash-command sender uses the same packet with visit zero. That distinction already keeps command launches separate from all walk-in visits.

## Verified

One attempt with `nice -n 15 mod/dev/build.sh --console=plain`. Compilation reached `runGameTest`, which announced 106 server game tests. The build was interrupted at the scope stop and exited 130. The runner printed 15 completed-test markers before interruption, with no final result. JUnit did not run. Completed verification runs were **0 unit, 0 server, and 0 client**. The build provided no red or green evidence for the gate rules.

Ran `git checkout -- reviews/` before writing this report. `.work/` held no files over 500 MB.

## Not verified

The gate wait, its focus and failure paths, and movement releases in classic, click and edge look still need implementation and testing. Real Terminal focus on labwc remains unverified.

## Judgment call

No launch behavior or saved zone data was changed. The scope distinction affects which walk-in entries still launch immediately, so it needs an explicit decision.

## Open question

Should the wait cover every nonzero walk-in visit, including floor logos and hand-made zones, or should the server send the client a gate-or-wall distinction so those two forms keep their immediate launch?
