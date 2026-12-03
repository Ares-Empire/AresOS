# Walk, fix round 2 (the lead, 2026-12-03)

From FIXCHECK-WALK-1.md. Do all three.

1. **The log after SIGTERM to sudo,** as the fix check says. The stand-in runs the published body with a child that keeps the log open and prints what `owner.py` really prints when it ends; take the lines from `os/owner-tools/owner.py`, not from the walk.
2. **The parking unit** with the condition. Then go through everything else the harness writes into a guest (units, drop-ins, files under `/etc`, `/run`, `/var`, the home) and ask for each: on which boots of which release does it still exist, and does it change what that boot does? Release 29 and release 30 each have their own `/etc`; `/var` and the homes are shared. Clean up on the boot where it lives, or make it harmless there. Put the list with one line each into PROGRESS-walk.md.
3. **One wrong guest answer per verdict,** as a table: every `verify_*`, every reader verdict, the staged and the booted shape, both home comparisons, the denials, the early refusals, the finalizer, the guardian, the health record, the finish error. Each row stops the run with its own message. `target_override` is asserted at each boot of the model. Remove each verdict once and name the row that catches it. The fix check's removals are in `.work/fc3-mut.py`.

Also, from the same question as in 2: `verify_stop` and every other check of an output compares with lines that the real program prints in that situation. For each expected text in the walk, name the place in `os/owner-tools`, `os/config` or the guide it comes from, in a comment only where it isn't obvious, and correct what you find.
