CLAIM: KNOWN-LIMIT

**Not blocking.** The two paragraphs do overlap if read literally, but following paragraph 1 when R28 is on screen costs at most one extra restart. No data is at risk and every boot can be recovered from.

**1. Which system a later normal restart boots**
- The update only stages R29: `bootc switch --retain` (`os/owner-tools/payload/release/update.sh:72`). At shutdown, finalize puts R29 first in the boot list: R29, then the system that ran, then stock (`owner.py:1366-1368, 1379`).
- `at reboot` is a plain `systemctl reboot` (`owner.py:1982`). Its message "for one Linux start" (`:1983`) means the one-time F12 menu. Nothing makes R29 a one-try boot (no BootNext, no grub-reboot, no boot counting).
- So once finalize has run, R29 is the default before it has ever started successfully.
- "this start was not the default" is printed when the first row is not the running system (`owner.py:1505-1512`). Together with "in place and has not started yet" (`'elsewhere'`, `:1305-1306, :1341, :1555-1557`) it means: R29 is the default, but R28 is running.
- If finalize did not happen, the list is unchanged and nothing is waiting. That gives "was not applied" (`:1327-1329`), and R28 stays the default.

**2. What happens if he restarts once instead of staying**
- **Finalize never ran ("was not applied"):** this is the only way the tools leave R28 as the default. The restart lands on R28 again. The "was not applied" line is only produced when a command reads the records (`:1310-1329`), so the restart doesn't use it up: the next `at check` still prints it. Then paragraph 2 and the check path apply. I could only read files, so I could not search for a boot-time unit that runs `at` by itself; none of the code I read does.
- **R29 finalized as default, R28 started anyway:** the tools never cause this. It needs a GRUB row picked by hand, or some firmware/GRUB fallback the repository doesn't show. Here the restart (F12 → Bazzite) does boot the failing R29 again. Paragraph 1 says "once" and ends that path with "If Linux still cannot start, F12 → Windows Boot Manager → Help" (`EMERGENCY.md:20`).
  - The update guide's answer for this exact check result offers the same restart as its "try again" option (`INSTALL.md:389`).
- **Data:** paragraph 1 has him save and close the Minecraft home first. A hung restart uses the 10-minute rule. Nothing deletes anything: R28 and stock stay in the list (`owner.py:1379`).
- **Getting back:** Windows stays the firmware default (`:1983`), and R28 stays a GRUB row.
- **The cost:** in that second case, one more failed R29 boot, after which he goes to Help instead of running the check and `previous` himself.

**3. Is a reader likely to be in both cases at once?**
- Paragraph 2 names his situation directly: "the old AresOS returns by itself" (`EMERGENCY.md:22`). Paragraph 1 ("does not start") fits it only if read literally.
- The update guide separates the two as well: "If the new AresOS fails to start, or the old one or stock returns" (`INSTALL.md:383`).
- R28 is easy to recognise: it opens the Minecraft desktop (`EMERGENCY.md:34`).
- A rushed reader could still match paragraph 1, so the overlap is real but narrow.

**Limit to write down:**
- **Trigger:** after the update restart R28 is on screen, and the owner follows "does not start" and restarts once before running `at check`.
- **Harm:** usually none; it lands on R28 again and the "was not applied" result is still there. Only if R29 had already become the default does it mean one extra failed R29 start, ending at Windows → Help with no data loss.

This limit can be recorded without changing the bytes of `EMERGENCY.md`, so no new rehearsal is needed.
