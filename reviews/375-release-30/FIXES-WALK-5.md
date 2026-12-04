# Walk fix 5: the guardian's fixture was stopped while it was saving

**What happened.** The qualifying run 47270392161 on `0cdfe192` stopped after the restart into release 30: "the guardian did not save and close the fixture world". Everything before it passed: the refusals, the cuts, the repeats, the blocked restart and the restart itself. `ostree-finalize-staged.service` ended cleanly. Release 30 started.

**Cause: the fixture, not the release.**
- The stand-in game runs in a system unit with the home as its working directory. systemd then requires the mounts below that path. In this VM, as on the laptop, `/var/home` is a mount of its own.
- At the shutdown the mount takes the unit down with it. Nothing ordered the unit against the guardian, so both stopped at once. The prior boot's journal shows `Stopping aresos-walk-game.service` and status 143, then the guardian's "the connection to Minecraft closed before it answered".
- The real game lives under the user manager. The guardian is ordered after `user@1001.service`, so the manager stops only after the save.

**Shown on the laptop with harmless user units** (a stand-in mount, game and guard, stopped in one transaction):

| Game unit | When the guard asks for the save | When the guard is done |
|---|---|---|
| as in the walk | already stopped | stopped |
| with `Before=` the guard | running | running, then stopped |

**Fix.** The fixture's unit carries `Before=aresos-guardian.service`, the same order that `session-.scope.d/50-aresos-guardian.conf` gives the real login session. A new test runs the fixture's program and fails without it. `os/ci/overlay/guardian.py` is unchanged: its own full shutdown tests pass.

**Not shown by this run:** everything after that check (stages 5 to 8 of the route from release 29 to 30). It has never run.

## The audit of the rest

Codex gpt-6.2-astra followed the rest of the route step by step at `feb85a5d` and compared it with the releases' code and real journals, never with the unit tests' stand-ins. `Before=` was right, but the next run would have stopped at the same check. Verdict NOT SAFE. Fixed:

1. **The probe read the game's lines from the wrong place.** The JVM runs in a scope of the user manager, so the journal files its lines under `user@1001.service`. The dry run's journal shows it. The probe now asks for the fixture's identifier. A new test answers with that attribution and fails on the old query.
2. **Stage 5 didn't tie the confirmation to the staged update.** It now requires the same change and the same boot that made it.
3. **Stage 7 didn't look at the saved world again.** It compared with a snapshot from before that world existed. It now reads the parked world and compares with the snapshot taken after the guardian's fixture was in place.
4. **Stage 8 accepted half of the reader's answer.** Both starts now need both messages.

**Left as a known limit:** the observer that reads the result while the check after the start runs could in theory come too late, if the whole check ended within about a second. The check waits for the desktop and runs every owner check first. Trigger: an unusually fast check. Harm: the rehearsal stops and has to run again; it can't pass wrongly.

Codex Astra's fix check said **SAFE** for `2377d4ea` on 2026-12-04. [Rehearsal run 47296533828](https://github.com/Ares-Empire/AresOS/actions/runs/47296533828) then passed all eight stages.
