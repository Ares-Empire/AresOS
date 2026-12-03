# B375 step 3 qualifying walk fixes

- **Stage 4.** A saved home could mask a failed or timed-out close. Require matching save IDs and the complete acknowledgement, `Stopped: the home was saved first; Minecraft closed.` The model runs release 29's own `stop_text()` from `6731aafe` for all three closes.
- **Stage 5.** The serial probe could miss an active-desktop grant. The verified Terminal caller starts with `--no-ask-password --no-block`. Require an authorization denial and check for a password window. Redacted trial 4 rows exercise the real session verifier. Serial probes cover file permissions.
- **Stage 8 injection.** Trial 4's release 29 console shows the target ext4 boot partition mounting read-only. Verify the disposable target and take the marker path from the installed unit. Write exclusively in a private mount namespace, restoring the superblock mode when remounted. Read back the exact bytes and compare both sets of mount options from outside the namespace.
- **Stage 8 recovery.** The retained first error could hide a second failure. The unit requires the OSTree kernel argument and either the failure stamp or the soft-reboot marker. Per `systemd.unit(5)`, unmet conditions skip activation. Require `loaded/inactive/dead` with `Result=success` and an absent failure stamp. The unit's `RemainAfterExit=yes` would keep a completed run active.

**Verified.** `walk-host.py` passed 32 tests and bound 339 sources. `test_checkout_sources` passed 10. `test_release29_rehearsal` ran 44 with 36 failures and 9 errors across subtests, matching untouched `bb5aa8fe` under socket restrictions. Outside the builder's sandbox the lead ran the same 44: all pass. Pending rebind reports 63 changed, zero removed. All six historical binding files match the base.

**Deliberate breaks.** `VerdictTest` caught the save-only reply. `WalkRouteTest` caught omitted session verification, leaked mount options, a second unit failure or active exit, and a lingering stamp. `BootObserverTest` caught the direct read-only write.

**Trial.** Base and fixed driver produced the same 151 modeled events for stages 1, 2, 3, 4 and 7. Source comparison confined the shared verifier edit to its guardian arm.

**PLAN-GAP.** Only signed R30 qualification can verify the four VM boundaries end to end. Review, lead commit and push, then hosted qualification remain.
