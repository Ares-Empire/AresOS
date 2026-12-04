# AresOS emergency card

Keep this on your phone. Pick the symptom below. **Ctrl = Strg**; Super = Windows-logo key.

## Failed or bad update

**Can't open Claude on the laptop (black or broken screen)?** If Claude had not asked “Restart now?” yet, leave the laptop on, plugged in, and get [Help](INSTALL-REFERENCE.md#help). After the restart began, the screen can stay black for a while. Wait 10 minutes. Restart normally once. Press **F12** (or **Fn+F12**) → **Bazzite**. Leave GRUB alone. Still bad? Restart normally and choose **F12** → **Windows Boot Manager**, then get [Help](INSTALL-REFERENCE.md#help) from your phone. If you can't restart normally, get Help from your phone.

**Windows opened?** Restart normally once. Press **F12** (or **Fn+F12**) → **Bazzite**. Leave GRUB alone. If the restart hangs, use the [10-minute rule](INSTALL-REFERENCE.md#hung-shutdown-or-restart).

**Open Claude and say “check the update”.** Reading the result needs no password.

- **`under way, or waiting for the restart`.** Leave the laptop on. Wait for Claude to tell you what finished.
- **`stopped before any change`.** The update stopped. Keep the STOP text and get [Help](INSTALL-REFERENCE.md#help).
- **`did not finish`.** Stay on the AresOS that started. Going to the older AresOS now can take you back one release too far. Get [Help](INSTALL-REFERENCE.md#help) before trying the update again.
- **`runs, but the finish reported an error`.** Stay on this AresOS and get [Help](INSTALL-REFERENCE.md#help). The new release can start even when shutdown reported an error.
- **`not confirmed yet` and Claude says the new release is installed but the earlier release is running.** Say yes if you're ready for a normal restart. Press **F12** (or **Fn+F12**) → **Bazzite**. Leave GRUB alone. Ask Claude to check again.
- **Other `not confirmed yet` results.** Keep the phone item open. If the new AresOS just started, give its check up to 15 minutes. Ask Claude what is missing. If Claude says this update's check ended without a pass, although everything works and no cause is left, restart normally once. Press **F12** → **Bazzite**, let Minecraft open by itself, and ask Claude to check again. If Claude says the check stopped, keep the STOP text and get [Help](INSTALL-REFERENCE.md#help).
- **`confirmed`, but AresOS 30 misbehaves.** [Return to AresOS 29](INSTALL.md#return-to-the-older-aresos). After going back to AresOS 29, leave Chrome closed until Claude puts back the copy from before the update or AresOS 30 runs again. Your profile is safe if you leave its files in place.

For an update, [Help](INSTALL-REFERENCE.md#help) is the AresOS maintainer session (`linux-aresos`). Claude gives it the log and `outcome.json`. If Help approves a repeat, say go again. If Help ran the update, it explains the cause and asks you to approve the repeat. The new window says **repeat the update to AresOS**. Check the release number and [the same 8 characters](INSTALL.md#update-aresos-to-a-new-release).

**Without Claude**, keep any check result you already have. [Check the update at the console](INSTALL.md#check-the-update-at-the-console). If release 28 needs a restart, [save and close Minecraft](INSTALL.md#save-the-minecraft-home-before-restarting) first.

## Frozen laptop

**Action:** try **Super+Ctrl+Esc (Ctrl = Strg)** for a normal-user terminal.
For a black screen just after a console switch, wait **one minute**, do not reboot; [console fallback](INSTALL-REFERENCE.md#console). If otherwise frozen, on release 28 [save and close Minecraft](INSTALL.md#save-the-minecraft-home-before-restarting) first. If it will not close, get Help before restarting. Request normal shutdown with a brief power press only when no command/write or layout trial is running. Wait **at least 10 minutes** without progress; force off only under the [hung-shutdown conditions](INSTALL-REFERENCE.md#hung-shutdown-or-restart), then **F12** (or **Fn+F12**) → **Windows Boot Manager** → Help. Never force off during a firmware/BIOS update; unknown command completion also needs Help.
**STOP → go to [Help](INSTALL-REFERENCE.md#help)** if Windows is missing or will not start. Return to [step 7](INSTALL.md#7-check-the-first-aresos-session) only after help clears the failure.

## Failed first switch boot

**Action:** on release 28, [save and close Minecraft](INSTALL.md#save-the-minecraft-home-before-restarting) if its home opened. Use normal restart → **F12** (or **Fn+F12**) → **Windows Boot Manager** → get help. A hung restart uses the [10-minute wait and force-off conditions](INSTALL-REFERENCE.md#hung-shutdown-or-restart); never immediately hold power after switching.
The staged stock title is provisional. Do not try a GRUB row, repeat the switch or repair boot files.
Stock KDE returning instead of AresOS also fails: `PASS check` can describe valid stock and does not prove the switch finished.
**STOP → go to [Help](INSTALL-REFERENCE.md#help)**; return to [step 6](INSTALL.md#6-switch-to-aresos) only after help and the step 5 proof are complete.

## Blue MOK menu on first stock boot

**Action:** only on **Perform MOK management**, select **Continue boot**, Enter. Never enroll or change keys. [Expected screen](INSTALL-REFERENCE.md#mok-screen).
Normal stock boot continues → Return to [step 4](INSTALL.md#4-install-and-prepare-corrected-stock). Any other signature/enrollment/error screen, password request or repeated menu → **STOP → go to [Help](INSTALL-REFERENCE.md#help)**.

## Shutdown or restart hangs

**Action:** keep AC/lid open; wait **at least 10 minutes** with no progress, including after a switch. Keep waiting if progress changes. Force off only after a successful completed install/tool command and normal shutdown request. **Idle-live-session exception:** no successful install/tool command is required for an idle live session after requesting desktop shutdown. In either case, no firmware/BIOS update, media write/export or layout trial may be in progress. Unknown completion or an error → Help; do not force off. After a switch, require the recorded switch/title PASS and the checked reboot request first. After an update with Claude, “AresOS … is ready. Restart now?” is your readiness record. For a console update, use the recorded update/title PASS. [Full conditions and interrupted-switch outcome](INSTALL-REFERENCE.md#hung-shutdown-or-restart).
If those conditions permit a power hold, do it once until off → **F12 → Windows Boot Manager**. **STOP → go to [Help](INSTALL-REFERENCE.md#help)** before resuming; no switch retry or provisional GRUB title. Return to [step 4](INSTALL.md#4-install-and-prepare-corrected-stock) or the recorded calling step only after resolution; after a switch, Return to [step 6](INSTALL.md#6-switch-to-aresos) with step 5 proof rechecked. After an update, return to the [update route](INSTALL.md#update-aresos-to-a-new-release).

## Stale or missing stock title

**Action:** do not choose a GRUB row. Use **F12** (or **Fn+F12**) → Windows → help.
Every deployment reorder invalidates old titles, even before reboot. Both entries can say Bazzite; position and checksum alone do not identify stock. This holds until AresOS has started once; after that, with the current tools, the [boot menu](INSTALL-PROCEDURES.md#recovery-menu) explains why any row is safe.
**STOP → go to [Help](INSTALL-REFERENCE.md#help)**. Return to [step 5](INSTALL.md#5-prove-windows-and-corrected-stock) before any authentication or switching.

## Password not accepted

**Action:** during a layout trial, return to the original open tty3 administrator session with **Ctrl+Alt+F3 (Ctrl = Strg)** or **Ctrl+Alt+Fn+F3 (Ctrl = Strg)** and [revert the trial](INSTALL-PROCEDURES.md#layout-revert).
**STOP before reinstalling.** Bazzite no longer publishes the installer this guide was checked with. Wait until a new installer has been checked. There is nothing to download or try now. Leave Crucial as it is.

For a **failed first install before tools installation**, resolve the layout with the guiding session. Once a new installer has been checked, [return to step 4, box 1](INSTALL.md#4-install-and-prepare-corrected-stock) if you choose to reinstall. Crucial must hold only that failed install's EFI, boot and system partitions, nothing else. Match them to the saved plan/records. Micron must be unchanged/unmounted. Anything else or uncertain → **STOP → go to [Help](INSTALL-REFERENCE.md#help)**. Reinstall with **Use entire disk** on **Crucial only**, using the Create Account passphrase rule.
Otherwise use **F12** (or **Fn+F12**) → Windows → help. AresOS uses its current layout; backup stock always uses the installer’s German layout. Do not change the password to guess your way through.
**After `PASS layout revert` on AresOS:** [complete fresh-login proof and finish](INSTALL-PROCEDURES.md#layout-recovery-proof), then [layout completion](INSTALL-PROCEDURES.md#layout-completion) and Return to [step 8](INSTALL.md#8-everyday-boot-and-recovery). If the original session was lost, use [abandoned-trial recovery](INSTALL-PROCEDURES.md#abandoned-layout-trial). **STOP → go to [Help](INSTALL-REFERENCE.md#help)** if login/proof fails; no forced restart or password change. Do not resume the initial stock checks for this layout recovery.

## Crashed or restarted during a keyboard layout trial

**Action:** identify the interrupted action from your record. **Begin/revert:** after restart, try the **last confirmed layout once**; a failed login → Help. **Finish invoked, but no `PASS layout finish`:** the console may already use the proven new layout. Try the last confirmed layout **once**; only if login fails, try the recorded, proven new layout **once**. After two failed logins, **STOP → go to [Help](INSTALL-REFERENCE.md#help)**. Failed attempts before this route, unknown profiles/policy or any lockout warning → Help before starting. [Attempt-limit source and precautions](INSTALL-REFERENCE.md#layout-recovery-login-limit). Retained stock uses its own installer German.
Use a **fresh physical tty3 ares-recovery password login** for that bounded route ([TTY entry/exit](INSTALL-REFERENCE.md#console)); after that one successful login, run `sudo -i` in the same session using the successful map. If sudo rejects the password, stop at Help without a retry. Run `sudo /var/lib/ares/at layout abandon` once (require `PASS layout abandon`) and save the refreshed title.
**After `PASS layout abandon`:** [Finish abandoned-trial recovery](INSTALL-PROCEDURES.md#abandon-completion); do not run abandon again. If an accidental repeat says `No layout trial and no half-written layout to abandon on this system; nothing changed` **and you already recorded that PASS**, use the same completion link. Every other refusal → **STOP → go to [Help](INSTALL-REFERENCE.md#help)**. On AresOS, check and Return to [step 8](INSTALL.md#8-everyday-boot-and-recovery); on retained stock, complete [keep-stock](INSTALL-PROCEDURES.md#keep-stock) before that return. Do not force a reset to test this route.

## A tools command stopped

**Action:** keep the entire screen and available administrator session open. If Linux is responsive, the installed tools are available and exporting is safe, insert ARESTOOLS after sign-in and run `sudo /var/lib/ares/at export`; require `PASS export` and **SAFE TO REMOVE ARESTOOLS; unplug before every shutdown/restart**, then unplug. After new tools from Claude's terminal the stick still holds older tools: it still takes records, adding `The stick holds tools this laptop installed before (SHA256 …), not the installed ones`, but cannot bring the current tools until Claude writes it again.
Export includes private records and persistent STOP diagnostics from `/var/lib/ares/diagnostics`, copied as `diagnostic-` files with hash readback. Preserve them off-device; share no secrets. Without the stick, require `PASS export` and **Tools stick absent: records copied to /run/ares-records with SHA256 readback**. The tools say **This copy is on this laptop, not off it**: a restart deletes that copy, and only **SAFE TO REMOVE ARESTOOLS** means a copy off the laptop. If the tools are unavailable (including bootstrap failure), export STOPs, or safe removal is absent, keep the error/photo privately and get help without pulling a mounted stick. **STOP → go to [Help](INSTALL-REFERENCE.md#help)**; Return to the failed recorded step only after resolution ([step 4](INSTALL.md#4-install-and-prepare-corrected-stock) for install/prepare, [step 8](INSTALL.md#8-everyday-boot-and-recovery) for later recovery). Never delete journals, retry another target or restart to clear a STOP.

## A routine tools command stopped

Claude copies every STOP line to you. Keep the log. **No second try. Do not restart.** On a separate go Claude may run the [export line in step 8](INSTALL.md#update-aresos-to-a-new-release) while Help looks at the cause. The window says **AresOS owner tools 0d02eb40: export the records**. Use the same password rule. A `STOP tools folder` opens no window and needs no export. Cancel means the line in that window never ran.

If the tools say **Keep the current administrator session open**, leave any open console session in place. Follow **do not reboot** while Help checks the cause. Without the stick, the export is in `/run/ares-records` and a restart deletes it. Require `PASS export`. If a stick is attached, wait for **SAFE TO REMOVE ARESTOOLS** before unplugging. Claude keeps the records private.

If `PASS install` appeared and release 27 then printed **STOP: Loaded console keys differ from system layout; get help**, use [the one-boot keymap recovery](INSTALL-REFERENCE.md#release-27-console-keys) with the maintainer. After `PASS check`, run `sudo /var/lib/ares/at title` and require `PASS title`. Save the title.

For other STOPs, get [Help](INSTALL-REFERENCE.md#help). Return to the [update route](INSTALL.md#update-aresos-to-a-new-release) after Help looks at the cause.

## Text covers the prompt after stick hotplug or removal

**Action:** press **Enter** once to get the prompt back. Do not retype a running command.
If no prompt returns or a command prints STOP, preserve the screen and keep the session open.
**STOP → go to [Help](INSTALL-REFERENCE.md#help)**. Return to [step 4](INSTALL.md#4-install-and-prepare-corrected-stock), or your recorded later step, only after the command’s result is known.

## Forgotten tools stick at power-on

**Action:** do not select the stick in F12. Unplug it and continue to the recorded internal boot entry.
Plug ARESTOOLS in again only after Linux is up and you are signed in. Export/unmount and unplug before every restart.
**STOP → go to [Help](INSTALL-REFERENCE.md#help)** on an unfamiliar boot screen. Return to [step 5](INSTALL.md#5-prove-windows-and-corrected-stock) to verify the Windows proof before continuing.

## Battery warning sign

**Action:** stop using the laptop. If running or charging, disconnect the **external charger only if safe without touching a hot or swollen case**. Move it away from anything flammable only if safe; otherwise keep clear and move nearby flammable items away if safe.
**Already open, battery disconnected:** leave battery and internal connectors untouched; keep charger/battery disconnected. Do not press, handle, remove, reconnect or charge a damaged battery, or power on. Bulging, swelling, cracks, dents, leakage, unusual heat/smell or doubt requires Lenovo or a qualified repairer; no further use or fitting until service clearance. [Lenovo safety source used](INSTALL-REFERENCE.md#battery-safety-sources).
**STOP → go to Lenovo/qualified repairer, then [Help](INSTALL-REFERENCE.md#help)**. Return to [step 3](INSTALL.md#3-fit-and-identify-both-drives) only after repair clearance.

## Windows missing or not starting

**Action:** stop; get help on your phone. Do not reset firmware/TPM, delete entries, format or run boot repair.
Keep WINDOWS RECOVERY preserved; use its repair options only with help.
**STOP → go to [Help](INSTALL-REFERENCE.md#help)**. Return to [step 1](INSTALL.md#1-backups-recovery-and-windows-preparation) after resolution.

## Leaving AresOS permanently

**Action:** revoke the private-pull token from Windows or your phone, even if Linux cannot boot.
Use [step 9](INSTALL.md#9-retire-access-and-return-to-windows), whether leaving Crucial installed, removing it or erasing it. Deleting local files or partitions does not revoke access.
**STOP → go to [Help](INSTALL-REFERENCE.md#help)** if the token cannot be identified/deleted. Return to [step 9](INSTALL.md#9-retire-access-and-return-to-windows).

## References and preparation

The sole [current gate/status table](INSTALL-STATUS.md#current-gates) governs release. [Console entry/exit and FnLock](INSTALL-REFERENCE.md#console), [checked recovery menu and rollback](INSTALL-PROCEDURES.md#recovery-menu), [stock preparation](INSTALL.md#4-install-and-prepare-corrected-stock), and [private records](INSTALL-RECORD.md) contain the longer procedures. Preparation and evidence are outside this card’s symptom actions. Return to [step 1](INSTALL.md#1-backups-recovery-and-windows-preparation) for a new trial.
