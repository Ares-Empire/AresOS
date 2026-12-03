# Fix round 1 for step 1

Two blind finders on `6cb0f0d5`:
- Codex gpt-6.2-astra (high): NOT SAFE, [REVIEW-1-CODEX.md](REVIEW-1-CODEX.md).
- Claude Opus 5.5: SAFE, no blocking finding, five should-fix. Its report is condensed here by the lead. It broke about 60 single lines in a copy; most were caught, the survivors are in fix 5.

The design is updated in the same places (`briefs/370-one-password`, `81485ca4`). Line numbers are those of `6cb0f0d5`, `os/config/usr/libexec/aresos-after-update`.

## Fix

1. **A crashed first setup counts as healthy** (`:358`; both finders, run). `SETUP` is healthy only with the reason `setup`, `setup_closed` or `setup_cancelled`. `setup_crashed`, `setup_unfinished` and any unknown reason are not. The test row `dict(ok=True, state='SETUP')` changes with it.
2. **The running release by its inode, not by the `ostree=` link** (`:197-218`; both). `/run/ostree-booted` is a GVariant dictionary written once at the start. Its entry `backing-root-device-inode` (type `(tt)`) names the device and inode of the running deployment's folder under `/sysroot/ostree/deploy/default/deploy/`. Exactly one folder must match both; its `.origin` beside it has the digest. Read it without a new dependency if PyGObject is not certain to be in the image; parse strictly (size limit, exact entry, both numbers) and refuse anything else. Seen on the laptop, 2026-12-02: device 39, inode 660601, which is R29's folder. All three installed systems share one kernel folder, which is why the link is wrong after a reorder in the same boot.
3. **`made_in` missing or malformed satisfies the guard "not in this boot"** (`:150`, `:398`; Codex, run). Require a well-formed boot id before it is compared, both for a new result and before an existing health result is accepted. The same for every other field the decision uses.
4. **The status call's time limit can be defeated** (`run()`, `:276-277`; Opus, run: 30.9 s with a 1.2 s limit). A process of `ares` can open the pipe through `/proc/<pid>/fd/1` and take the bytes between `select` and `read`. Make the pipe non-blocking and treat `BlockingIOError` as "nothing yet".
5. **Tests that don't notice a broken program** (both, run):
   - `PASS check after-start` printed, then a failing exit status; printed, then a time-out;
   - the real constants `JOURNAL`, `CHANGES`, `HOME`, `SYSROOT`, `CMDLINE` or what replaces it: assert the unpatched values, and tie the journal's path to `owner.HOME` and `owner.OUTCOME`;
   - the check called as `ares`, or without `PATH` and `HOME`;
   - the toolset not read again after a busy call: decide which is right by the design, which resolves the link once, and pin it.
6. **One monotonic deadline for the whole program** (Codex, simulated: 937 of 900 s). Busy calls, their pauses, the check and the desktop's wait share it, with enough left to write the result.
7. **The VM pass runs the real due path** (both). In the disposable guest only: a root-owned stand-in toolset of version 8 in the installed form, whose `at check after-start` prints the PASS line, and an `outcome.json` of an earlier boot. Start the shipped unit, require `health.json` with that change id, the guest's running digest, `check: pass`, the right owner and modes, and no SELinux refusal. The desktop's answer is whatever the guest's session gives at that point of the pass; require the value that is true there. Remove everything again and prove that it is gone. Compare the unit's start with `graphical.target`'s, so the order after the target is seen on a real boot.
   - Add the commands of `check` that the probe leaves out, as far as they read only: `busctl` to localed, `findmnt`, `pgrep`, the boot entries.

## Known limits, not fixed here

- A program running as `ares` can fake the desktop's answer, and can always force `not-yet` (Codex finding 3). The design's known limit 6: the release, the boot entries and the tools' check don't depend on it, and he sees a broken desktop himself.
- Codex finding 2 (a version 7 journal filed before the first public copy) is fixed in the order of writes of step 2: the copy comes before the rename. Nothing changes here: an existing journal always means due.
- `SETUP` with the reason `setup` is reported before Minecraft has started. Minecraft ending with status 0 before it ever reached the world counts as `quit`.
- `graphical.target` reached late or never delays or prevents the check; the result is then "not confirmed".
- A process of `ares` that ignores SIGTERM can delay a shutdown by about 20 s. While a check is due, systemd says `starting`.
- A tools install that retires the old toolset between reading the link and starting it gives `stop` until the next start.
