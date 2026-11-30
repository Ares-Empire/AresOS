# Review 2 of PR183 (B365, the native home with a black picture), head 0a6c0e02

This is a recheck of review 1's findings and of what the fix touched (`git diff 712581b2 0a6c0e02 -- os/ reviews/365-home-black/REPORT.md`), not a new review of the package.

- **SHOULD-FIX 1 (the VM check can pass while the home keeps crashing): fixed.**
  - `os/ci/overlay/checks.py:182-185` records the home's identity when it is first seen: its command line plus its start time from `/proc/<pid>/stat`. The parse matches `process_ticks`, and the `rsplit(')')` copes with a `)` in the process name.
  - At the same moment it records two counts: lines in `desktop.log` holding both `the native home ` and `; retry in `, and lines in `shell.log` holding `refused a view hello`.
  - `:230-236` then waits until 5 s after that sighting. It requires the same identity, and that neither count has changed.
  - Five seconds is longer than the first 2 s restart wait, so a home that dies soon after starting can no longer pass by being caught between two restarts.
  - Counting new lines instead of requiring "exactly one start" is right, since the VM may reuse its log files.
  - Both log paths are correct: the helper writes `~/.local/state/aresos/shell.log` (`aresos-shell:355-359`), and the check runs as root, so it can read that private file.
  - The rotation line `…; retry now` does not match the pattern, and the new gate-closed line has no `retry in`.
  - One small leftover: both logs rotate at 512 KiB, and a rotation inside the 5 s window would lower a count and fail `==` by mistake. That cannot happen in a fresh VM, so nothing needs changing.
- **NIT 1 (a retry logged that never comes): fixed.**
  - `os/config/usr/libexec/aresos-desktop:2712-2716` now logs the "retry in" warning only while `home_wanted()` is true. Otherwise it logs at info `…; no retry while the session stops or ends`.
  - `home_due` and the waits are unchanged, so only the log line differs.
  - `test_home_death_during_stop_defers_the_retry_to_the_quit_window` now checks both lines. On the old code it gets `(1, 0)` where it expects `(0, 1)`, so it would fail there.
  - The other readers still match: `os/tests/test_aresos_guardian_loop.py:707` counts `the native home ended` in a case where the gate is open, and `:747` reads the rotation line, which did not change.
- **NIT 2 (no stop timeout on the home scope): recorded as intended.** It is in REPORT.md's hung-home known limit, with the reason (the brief fixes the command) and the later fix (`TimeoutStopSec=5s`, as the game scope has). I agree.
- **NIT 3 (a successful hello with minor other than 3): recorded only, no change.** I agree: the shipped helper can't send that reply.

**Other changes in the fix:**
- REPORT's JUDGMENT-CALL section now says "None for the owner". The reason holds:
  - The separate entry is the brief's decision 4.
  - The output rule is decision 1.
  - CSS against a drawing area was a measured tie, and switching later only touches `surfaces.py`.
- Nothing else in `os/` changed.

**Tests I ran:** `test_aresos_desktop.py -k NativeHomeTest` (17 OK). `os/ci/overlay/checks.py` parses. The VM part only runs in the hosted build.

SAFE
