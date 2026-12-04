# Fix check of 372g, the VM pass

Claude Opus 5.5, fresh, 2026-12-03. The builder was a Codex model.

**Commit:** `2c9e7d4cc7624ea8803e98fb791c69c0af52acbc` (range `c4b131eb..HEAD`)

**In short:** each fix does what it says, and I found nothing it broke. G1's three fixes (B1, S1, K4) hold against the reviewer's own breaks. The credential, the labelled bind mount and the memory wait have still never run on a real boot. Only the next hosted run can show them, and each fails red if it doesn't work.

## Findings

### BLOCKING
None.

### SHOULD FIX
None.

### KNOWN LIMIT (to be written down)

- **L1. A late login under Picture can miss the health window for that boot.** RUN
  - **Where:** `os/config/usr/libexec/aresos-after-update:437-438` with `SETTLE` (line 52).
  - **What happens:** a home that starts more than about 235 to 240 s after the program began gives `home-failing`, so this boot's result is `not-yet`. Before this round, OFF was healthy at once. If the tools' check itself runs past the 300 s, a long enough check hides this.
  - **Why it's harmless:** the first login is automatic, so the home normally starts within seconds. `due()` asks again at every later start, so the result is late, never lost.
  - **Smallest fix:** one sentence in `docs/design/GATE-2-OFF.md` section 7.
- **L2. `aresos-settings` still differs from main at a few edges.** RUN. All of them come from earlier steps, not this round.
  - Over a dangling settings link, an ordinary `set` prints one extra line on stderr. The file and exit code are the same (already in `REVIEW-F1.md`).
  - A settings file with a number of 5,000 digits made main stop with a traceback. Now it is replaced like any other broken file.
  - A stored `home` survives an ordinary write. Main dropped it.
  - `get` also prints `home`, even without the switch file. With the switch file, the usage text lists it too.
- **L3. The cut's proof reaches the host as the guest's yes/no answers.** READ
  - **Where:** `os/ci/overlay/world_off.py:476-501`, `os/ci/world_off_host.py:240-243`.
  - The host gets no raw launch ID, admission block or log count to recompute "accounted", "pending" and "unsignalled". It does check the raw close record, the same labwc, and exactly one more labwc signal later.
  - Adding the block's `kind` and the two IDs to the result would be cheap, but isn't needed.
- **L4. If every wait in pass 3 ran to its limit, the pass would take about 90 minutes,** more than the step's 80. RUN (sum of the limits). One hang ends the run, so this needs everything to be slow at once.

## The seven answers

1. **`aresos-settings`: yes, apart from L2.**
   - I ran 800 cases against main's program: 20 file states, 11 commands, with and without the switch file. The `look` and `indicator-place` writes also ran with a full disk, a failing folder sync and a failing rename.
   - For ordinary settings, the file bytes, mode, exit code, output, preview, errors and even the order of syncs match, except for L2. An ordinary write syncs no folder.
   - A `home` write after an ordinary first write syncs `.config`, then the home folder, then the new file, then renames, then syncs `aresos/`.
   - If a parent can't be synced, it fails before the rename and the old file stays. If only the last sync fails, the new value is visible and the write reports failure. The supervisor already words that case correctly.
   - The supervisor's replay gives the same sequence in every case.

2. **`home_healthy()` and `status()`: sound.**
   - **Without the switch file:** `status()` never calls it, so this round changes nothing in the reply. Compared with main, the other difference is the empty `leftovers` in OFF, which such an image never enters.
   - **Raise, block or change state:**
     - Every read error I injected gave `False`, and a call took 0.3 ms.
     - With a real dead child, `status()` collects its exit code first. The loop still wakes, handles the end once and schedules the retry. No other supervisor field changed.
   - **True or false at the right time:**
     - Homes that live 0.5, 5, 30 or 59 s were never healthy over 20 simulated minutes. One that lives 200 s was.
     - An adopted home uses its real age, so a young one is not healthy early.
     - Our own child's clock stops during a suspend and an adopted home's doesn't. Neither makes a good home fail for good. (READ)
   - **`home_adopted_pid`:** it is set and cleared together with the pidfd. If the number were reused, the check that the pidfd is alive comes after the age is read, so the answer is `False`.

3. **`judged()`: right.**
   - Over 8,800 replies, the only change from the version before is OFF going from healthy to `home-failing`, and only when the helper or the field isn't exactly `true`.
   - A good update in Picture can't stay unhealthy for good (L1).
   - Nothing reads the word as a closed set. `health.json` is read only by this program, which looks at `result`, `change`, `digest` and `boot`.

4. **The switch file only in pass 3: the wiring is right, but not yet shown on a boot.**
   - **Both boots:** `boot()` passes the credential to each QEMU start of pass 3. The unit runs before greetd, and the check channel waits for it.
   - **The script:** I ran it in a private namespace. The file is there with mode 644, the rest of the tree is the same, and the mount is read-only. SELinux was off there, so the label commands ran only as read.
   - **If it fails:** the guest check goes red right after boot, and a failed `aresos-ci-world-switch.service` goes red in the journal.
   - **Passes 1 and 2:** they ask for absence and fail even on a dangling link.
   - **Release image:** it can't get any of it. The files are only in the `vm` layer, the release is the `ci` tag below it, and both the image check and the publish job refuse them.

5. **The logout cut: I could not make it pass when missed, and it leaves nothing stopped.**
   - I ran the real `logout_cut()` with real processes and signals. The good case was green.
   - Nine bad cases went red:
     - the close not accounted, or not saved;
     - the block missing, or a shutdown's;
     - labwc already signalled, or dead;
     - the logout already ended, or the caller already answered;
     - the helper running again.
   - In each, the supervisor and the helper were running again afterwards.
   - The host still requires every part of "closed and accounted, not yet signalled". Each answer set to false or left out goes red (see L3).

6. **The limits: fine.**
   - Each host limit is above the guest's own longest wait. I added them up against the code.
   - The longest single hang in pass 3 is 555 s. The last run needed about 27 minutes for the whole job, and the healthy-home wait adds about one more. One hang still ends at around 40 minutes, against 80 for the step and 120 for the job.
   - Passes 1 and 2 keep their 900 s default per request.
   - `prepare-poweroff` at 30 s per command is no real risk: in run 1 all seven commands together took about half a second in each pass. Too slow would be a loud red, also in a release run.

7. **G1's three fixes hold** (run 1's real evidence, adapted only where the shape changed).
   - **B1:** run 1's own `unavailable` wait is now red, after the receipt is written and without `WORLD_OFF_VM_PASSED`. Four broken sources (dies with a message, dies silently, never reports its scope, gives no pressure) are red, each with its real reason.
   - **S1:** a black `logout-home.png` is red after 3 s, and so is a black `picture-home.png`.
   - **K4:** a failed `greetd.service` or `user@1001.service` is red in either boot. Run 1's real journals stay green with these names added, so no false red from what ran there.

## What I ran

- `test_aresos_settings` (30, 2 skipped), `test_after_update` (102), `test_world_off_vm` (32), `test_guardian_vm` (21), `test_vm_search_check` (11), `test_aresos_guardian` (315), `test_checkout_sources` (10), `test_check_build` (1): all OK.
- From `test_aresos_desktop`, only the native home and image build classes (25): OK.
- Throwaway experiments: the settings comparison, the sync order, `home_healthy()` with real processes and restart loops, the verdict and settle simulations, the replay of run 1, the logout cut with real processes, and the switch script in a namespace.
- `test_checkout_sources` first failed under `run.sh`, which mounts the worktree read-only. It passes under `run-one.sh`.
- All experiments are removed and the tree is clean at this commit.

## What I did not check

- No VM. Still open for the hosted run:
  - the credential import and the labelled mount on both boots;
  - both guardian passes without the switch;
  - the frozen cut and the second frame;
  - the healthy Picture verdict;
  - the memory wait actually passing. In my replay, the passed wait was made up from run 1's other stages.
- The rest of `test_aresos_desktop` (about four minutes) and the Java fixture.
- SELinux labels under enforcement. I read the script and compared it with the CI service beside it that starts the same way.
- The code outside the fixes, beyond what they touch.

VERDICT: SAFE
