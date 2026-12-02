VERDICT: SAFE

I found nothing blocking at 8ac3fa47. None of the three fixes would now fail a correct real image or let a broken one pass. Two Chrome limits and some test gaps are below.

**Login dependency probe: checked, correct**
- **Decoding matches systemd exactly for real unit names.** As I recall systemd's source (not re-checked here), `systemctl show` prints each list item with `shell_maybe_quote(str, 0)`. Unit names can only contain letters, digits and `: _ . \ @ -`. Of those, only the backslash triggers quoting, and it is written as `"…\\…"`. `shlex.split` turns `\\` inside double quotes back into one `\`, so the mapping is exact and one-to-one. It cannot merge a missing unit into a loaded one. The live R28 output in PROGRESS shows the same format. Collection (release28_walk.py:572) and validation (release28_walk.py:649, :660) decode the same way, so the graph keys line up.
- **Every earlier hard check is still there.** The Control checks are at release28_walk.py:642 and :648. Masked units behind Requires/Requisite/BindsTo are rejected at :665. Missing required units are rejected at :667-669, and release29_probes.py:154 still turns this strict mode on. After= is still followed through `edges`. The multi-user.target rule works through Control: if multi-user.target is reached, its After=/Wants= on `aresos-toold.service` still stops the walk at :642.

**Terminal: checked, correct**
- The wait is bounded at 20 reads, 0.25 s apart (release29_probes.py:279-293).
- A second child that stays still fails, now after the loop (:295). The test checks all 20 reads were made (test_release29_rehearsal.py:1223-1224).
- A wrong shell still fails (:296, the `wrong-shell` case at test:42). A short-lived second child passes (`temporary-extra-shell`, test:1227).
- One behaviour is unchanged from before: a second child that appears after the shell has matched is not seen.

**Chrome: checked, correct**
- The wait loop is still bounded by the 150 s deadline (release29_chrome_probe.py:85-96). The worst overrun is one 20 s `cli` call, as before.
- A `None` code (an unexpected success or a garbled reply) still stops at once: `None` is not one of the retried codes. A hanging CLI still stops at once too, because the `TimeoutExpired` is not caught (:37).
- After the write, only those two codes are retried. Any other code, or three failures in a row, still fails at :136-137. This adds at most about 42 s in the worst case. I did not check the outer `capture_json` timeout.
- Chrome cannot pass without the exact refusal from the closed settings gate, the four exact refusals (:119) and `ok: true` after the write.

## Findings

1. **Known limit: retries hide transient failures** (release29_chrome_probe.py:89, :129-135). `out['connection']` and `out['after_write']` keep only the last reply. Suppose Control crashes when Chrome first connects, or when it reloads the sites list, and systemd restarts it. The probe sees `transport_error`, then succeeds, and the receipt shows no trace of the crash.
   - **Smallest fix:** append each non-final code, with a timestamp, to a list such as `out['transient']`. Or assert that `aresos-toold`'s `NRestarts` is unchanged at the end.

2. **Known limit: the four closed-gate calls are not retried** (release29_chrome_probe.py:113-119). If Control returns `service_busy` there (for example, a qualification refresh that overlaps the first refusal), a correct image stops at :119. That failure would be loud, and it is unlikely if Control checks settings before busy.
   - **Smallest fix:** record it if it happens. If rehearsal shows it, use the same three-attempt retry, limited to those two codes.

3. **Known limit: decoding adds new parts of the graph** (release28_walk.py:572). Escaped units (slices, `fsck@`, `dev-disk-by\x2duuid` devices) used to be looked up under their quoted literal names. They counted as absent and were never followed. Now their dependencies are walked. The guest's disks differ from the laptop's, so the laptop's 256-unit replay is strong evidence but not the same graph. Any Control edge this reaches stops the walk loudly, which is the correct result.

4. **Nit: test coverage is the happy path only** (test_release29_rehearsal.py:736-741, test at about :1185).
   - The escaped sample is a real `shell_maybe_quote` form: `"system-systemd\\x2dzram\\x2dsetup.slice"`.
   - The check at :740 only matches the old literal lookup, so it guards against the old code coming back.
   - Not covered: an escaped *required* unit that is not-found or masked still stops after decoding; a line mixing quoted and plain names (`a.service "b\\x2dc.slice"`); an escaped After= unit.
   - **Smallest fix:** add one `escaped-missing-requirement` subtest that expects `login requires missing units: system-systemd\x2dzram\x2dsetup.slice`.

5. **Nit: the qualification record cannot affect the verdict, and its absence is silent** (release29_chrome_probe.py:50-59, :163-164).
   - It only adds a diagnostic field. Database errors are caught, the connection is read-only, and the host check at release29_probes.py:369-373 does not require exact keys.
   - Two things I could not confirm: whether the table and field (`kv(k, v)`, `$.result`) match Control's real database (the test builds its own copy), and whether the guest's Python includes `sqlite3`, which the probe now needs to start at all.
   - If the table or field is wrong, the field just disappears, and that looks the same as "no fetch yet".
   - **Smallest fix:** record `qualification_fetch_error` with the exception text, so a missing value can be told apart from a wrong one.

6. **Nit: tests for the Chrome changes are adequate** (test_release29_rehearsal.py:about 1247-1280). They cover both codes in the wait and after the write, other codes stopping at once, running out of time (150 calls) and running out of retries (3). Nothing tests a retryable code during the four closed-gate calls, which matches the current design.