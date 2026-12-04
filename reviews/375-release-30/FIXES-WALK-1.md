# Walk, fix round 1 (the lead, 2026-12-03)

From REVIEW-WALK-CLAUDE.md. Do all of it; the numbers are the review's.

1. **Two signal cases instead of one.**
   - SIGTERM to `sudo` (the root shell dies, `owner.py` goes on): the log ends without a final PASS and without a STOP. The walk waits until no `owner.py` runs, as the guide tells Claude to, and then expects the release staged and the reader's status 11. It leaves the release staged, so it runs from a restored copy of stage 2's checkpoint, as the last case there.
   - SIGTERM to the watched `owner.py` itself: "was stopped safely", the list unchanged, the reader's status 13. It stays in stage 3.
   - The stand-in behaves like the real process tree: a shell that dies, a child that goes on. It prints no line that the real programs print.
2. **The home is gone before release 30's first session starts.** It must exist until the shutdown, because the save's answer names it. Move it aside on that start before the greeter, with a unit armed like the reader's observer, and remove that unit afterwards. The saved copy is compared later as today. The walk never writes the check's result.
3. **Arm the guardian's game directly before the restart that goes through,** after the blocked one and its inhibitor are gone.
4. **Disk copies:** 1800 s each; allocated and free bytes into the evidence before each copy, with a STOP in words when they don't fit; no first restore; sparse copies. If the space may not be enough for a whole second target disk, use a qcow2 overlay over the powered-off disk instead and say why it proves the same.
5. **A model test that runs `UpdateWalk.run()` for both routes** with a recording guest, as `RouteModel` does for release 29: the order of calls, one injected failure per stage, and each of the review's eight removals turns it red. The receipt's `stages` come from what really ran, and `check` refuses a receipt with a stage missing for its route.
6. The inhibitor and the lock holder live 600 s. The baseline's entry moves into `release_baseline.py`, so that its inputs bind what runs without binding the candidate; `current_release.py` is bound by what the baseline uses of it. The baseline checks its own receipt before it ends. At the restart of stage 4 the walk looks once that no password window is open.

Afterwards: the host walk and its receipt, `rebind.py pending`, the modules test_release_walk, test_release29_rehearsal, test_release28_rehearsal, test_tools_local_wiring, test_release27 (selection VmStepDecisionsTest), test_checkout_sources. Some of them open sockets, which your sandbox refuses: say which, and the lead runs them.
