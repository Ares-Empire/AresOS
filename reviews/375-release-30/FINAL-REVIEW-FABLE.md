# Final review of release 30: Claude Fable 5.2 (2026-12-04, commit 0cdfe192)



No blocking finding, and nothing here is worth stopping rehearsal 47270392161. I followed the code in the named files; main, the rehearsal's evidence and release 29's sources were not available to me.

## Blocking

None.

## Material

**M1. "Not yet" on a healthy system has no next step in the guide.**
- **Where:** `os/config/usr/libexec/aresos-after-update:52,298-320,438-440,465-479`; its unit `:20-22`; `os/owner-tools/result.py:178-179`; `docs/INSTALL.md:253,270`; `docs/EMERGENCY.md:18`.
- **Situation:** first start on 30. The home is not in the world within 5 minutes of the service's start. Examples: Minecraft shows a recovery window such as `unsaved` after the shutdown from 29, or the owner opens Claude before answering it. The tools' check passes and closes the update as confirmed, but `health.json` says `not-yet`. A check that stopped on a passing cause ends the same way.
- **Effect:** the service runs once per start. The reader says `not confirmed yet` for the rest of that start, the check line's PASS cannot change it, and the phone item stays open. No sentence tells the owner what to do. System, data and way back are untouched.
- **What works, from the code:** any result other than pass is due again at the next start. With the home open, a normal restart gives pass and `confirmed`.
- **Smallest fix:** one sentence at `docs/INSTALL.md:270` and `docs/EMERGENCY.md:18`: "For `not-yet`, or a stop whose cause is gone: open the home, restart normally, F12 → Bazzite, read again."
- **Stop the rehearsal:** no. Put the sentence in the announcement and session note for this sitting; edit the guide with the next guide change.

**M2. The reader runs a file the folder line does not pin.**
- **Where:** `os/owner-tools/result.py:14,29-34`; `docs/INSTALL.md:284`; `docs/design/GATE-2-OFF.md:357-360`.
- **Situation:** main is merged and the checkout is at the announced commit. `result.py` executes the checkout's `aresos-after-update`, while the folder line compares only `os/owner-tools`. The design for release 31 requires new healthy states in that file's `judged()`.
- **Effect:** a change in `judged()` alone is harmless, because the reader does not use it. A change to schemas, field forms or `running_digest` would misread release 30's records, most likely as a lasting "not confirmed yet".
- **Smallest fix:** a merge check, no code. Diff the announced commit against 0cdfe192 for the files in answer 5 and name the result in the announcement.
- **Stop the rehearsal:** no.

## Limits

- **Status commands during the line:** an `rpm-ostree` or `bootc` status command from any session can stop it with "client active" (`os/owner-tools/owner.py:602-604`). After staging, the rerun's `waits for the restart` covers it (`docs/INSTALL.md:265`).
- **Signals during staging:** a closed Terminal or a tool time limit ends as "stopped safely" and needs a new go (`owner.py:499-520,2134-2199`). Run the line detached.
- **Old archives:** version 8 reads every archived change of versions 2 to 7 for the first time on the laptop. An unreadable one stops before any change (`owner.py:2024-2053,2083`), and Help's repeat line passes it.
- **Earlier release running:** that exact answer needs the boot entries readable by the desktop user (`result.py:65-89`). Otherwise it degrades to a generic "not confirmed yet" and Help.
- **Saving at restart:** release 29's own save has no laptop record (`docs/INSTALL-STATUS.md:32`). Ask for Save and Quit before "yes"; an unconfirmed save shows itself at the next start.
- **Black screen:** "Restart normally" is not reachable by the power key on this laptop (`docs/INSTALL-STATUS.md:54`). `docs/EMERGENCY.md:7` falls back to Help by phone.
- **What is new in 30:** "What you notice" names nothing of it (`docs/INSTALL-PROCEDURES.md:181-188`). The announcement must carry Deskflow off and the closed world.

## Answers

1. **The line on version 7.**
   - Install is journalled, switches the entry by one rename and keeps version 7 in `retired-tools`.
   - The check writes a title. The update writes the journal and the first public `outcome.json`, and stages release 30.
   - The boot menu changes only at shutdown.
   - Cancel, an unanswered window or wrong passwords: nothing ran.
   - Network loss stops before any change or as "stopped safely".
   - A power cut loses the staging; 29 starts, the reader says `did not finish`, and a repeat needs Help.
   - A cut install is settled by the next command.
   - The guide's instructions for each are right and reachable.
2. **First start.**
   - The desktop logs in by itself (`os/config/etc/greetd/config.toml:4-6`), so the check does not wait for the owner.
   - The limits of 5, 4, 13 and 15 minutes fit together.
   - Slow F12 only starts Windows.
   - The older row is named by the reader, and a restart fixes it.
   - A restart during the check makes it due again.
   - "Not yet" or a stop on a healthy system is M1.
3. **Way back.**
   - `previous` only reorders.
   - Release 29 runs the version 8 tools from `/var` and needs a manual check.
   - A second update there refuses with "installed already" and names forward (`docs/INSTALL.md:415`).
   - Release 29 reading release 30's desktop state rests on the design (`GATE-2-OFF.md:89-90`); I did not verify it.
4. **Every start and sign-out.** Nothing found at the seams. The guardian's unit and the session ordering agree with the check, and a closed world reads as healthy. I did not re-read the body of `aresos-desktop`.
5. **Announcement and pin.** On main at the pull:
   - the announced commit holds payload 0d02eb40 and this `commands.json`;
   - `docs/OWNER-TOOLS.md` line 1 says 0d02eb40;
   - the gate at `docs/INSTALL-STATUS.md:31` no longer says WAIT;
   - the checkout fast-forwards to that hash, not to newer main.

   Byte-equal to 0cdfe192:
   - `os/owner-tools/**`
   - `docs/OWNER-TOOLS.md`
   - the update, "For Claude" and return sections of `docs/INSTALL.md`
   - `docs/EMERGENCY.md`
   - `os/manifest/release.json` and `os/manifest/releases/30.json`
   - `aresos-after-update`, except `judged()`

   If tests go red on newer image sources, they must not be answered by re-recording release 30.

## Could not check

- Main, B380 and B384.
- The files in `reviews/370-one-password/` (I had no listing tool), so a limit above may already be listed there.
- Release 29's sources.
- The rehearsal's evidence.
- How Claude's shell tool ends a long line.
- File permissions on the real laptop.

VERDICT: SAFE for 0cdfe192
