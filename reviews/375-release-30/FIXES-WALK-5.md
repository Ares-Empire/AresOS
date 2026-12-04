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

**Not shown by this run:** everything after that check (stages 5 to 8 of the route from release 29 to 30).
