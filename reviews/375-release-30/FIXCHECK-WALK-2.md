# Second fix check of the walk: Claude Opus 5.5 (2026-12-03, commit f34700c3)

A fresh reviewer, narrow scope. **SAFE for f34700c3.** No way for a broken update to pass, no stop that surely comes for nothing.

- The sudo signal case was run under real bash with the published body: status -15 and `PASS install`, `PASS check` without STOP at the caller's end, then `PASS update` from the surviving child in the same log.
- The parking unit and all guest writes hold: release 29 skips its copy on return, release 30's copies go in stage 5, release 29's in stage 7 before `forward`.
- The good answers in the model are short forms written by hand; six were compared with the programs' source and agree. The table proves that the verdicts bite, not that the answers are real.
- **Material, fixed by the lead afterwards:** `shape()` runs `rpm-ostree` and `bootc status` at the moment release 30's own check may be running, and that check stops when it sees such a client (`owner.py`, `idle()`). Stage 5 now waits for the check first (120 s for the sample) and asks for the deployments after it. The model test fails with the old order.
- The same holds on the laptop, so `docs/INSTALL.md` tells Claude to run no `rpm-ostree`, `bootc` or `ostree` command after the restart until the new release's own check has finished.
- Not exercised: a virtual machine, real sudo, the guardian or boot-complete in a guest.
