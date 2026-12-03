# Step 5: review, fixes, and what steps 6 and 7 must cover

A fresh Claude Opus 5.5 reviewed `6fda7a63` and read steps 1 to 5 together: **SAFE**. It ran the three published bodies with stand-ins, 3,000 random histories through the real `owner.py`, the one-shot and the reader (no false "confirmed", no false "did not finish"), and compared every field, status, mode and exit status between the parts. Line numbers are of `6fda7a63`.

## Fix in step 5

1. **The reader counts a leftover folder as an installed release** (`result.py:52-71`). ostree writes a deployment's folder and its `.origin` at staging; only the staged state lies in /run. After a power cut the folder can stay, and the reader then says "the announced release is installed but the earlier release is running". Count only deployments that a boot entry leads to: `/boot/loader/entries/*.conf`, its `ostree=` path, the link under /sysroot. Test with a leftover folder.
2. **With the announced release running and the change still open, the reader reads health.json** (`:106`). If it is for this change: say its result, and for a `stop` that the STOP text is in its `lines`. If there is none yet: "the check after the start hasn't finished yet". The answer stays `not confirmed yet`.
3. **The reader names the finish** (`:122`): whenever `outcome.json` has a `finish` with an error or without a clean end in the old boot's log, its reason line says so (known limit 8 of the design).
4. **Exit statuses that Python itself never uses:** confirmed stays 0; the others start at 10.
5. **The line run again while the update is ready** (`bootstrap.py:156`): `update` says "restart first" and the trap says "do not restart". The trap's text becomes "STOP in update: read the line above". The same in update-again-routine and in the design's section 1.

## Known limits, accepted

- A signal to the root shell ends the line without a STOP line; a running `update` may still finish. The log then has neither PASS nor STOP, and step 6's rule covers it.
- A signature or network failure before the journal leaves no outcome of its own. The design's section 7 row is corrected with step 6.
- After a failed write of the public copy the reader can describe the older state.

## Step 6, the guide, also covers

- `PASS update` as the last PASS in the log is the only "ready" signal. A log with neither PASS nor STOP at its end means the line was cut: look for a running `owner.py` first, then `check-routine`.
- "Under way" from the reader alone never allows the restart question.
- While the line runs, the reader still describes the older change. Use it only when no owner command runs.
- On a rerun, "waits for the restart" means ready, and "already starts next" means nothing to restart for.
- `check-routine` and `update-again-routine` come from the commit whose tools are installed, not from a newer main.
- Create `~/.local/state/aresos` first. How Cancel, no answer and a wrong password look in the log.
- Where a STOP's text is: `lines` in health.json, `finish` in outcome.json.
- Section 7's row for a signature, network or time limit failure (see above).

## Step 7, the rehearsal, also covers

- The guest's stand-in checkout holds only `os/owner-tools`, `release.json` and `OWNER-TOOLS.md` (`release28_walk.py:201-228`). The reader also needs `os/config/usr/libexec/aresos-after-update`.
- Stage 2 with the reset after staging, and one before it.
- The reader at every stage, also between the new release's start and the end of its check, and after stage 8's first start.
- The root shell ended by SIGTERM through the real `sudo` during `update`.
- The line run again while the update is staged.
- No private record after a busy lock or a superseded toolset, so the walk waits for none there.
