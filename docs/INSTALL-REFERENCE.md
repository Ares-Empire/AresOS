# Owner references

These checkpoints support the numbered checklist. Record your calling step before opening a reference. Each checkpoint below has explicit return links; do not use browser Back. Release permission comes only from the [current gate/status table](INSTALL-STATUS.md#current-gates).

## Help

**STOP:** stop typing privileged commands. Keep an available administrator session open; do not reboot a pending layout trial. Never reset firmware/TPM, delete boot entries/deployments, widen an erase selection or run boot repair to get past a check. Battery warning signs: Lenovo/qualified repairer first, no power reconnection.

Photograph the entire error/result privately **only with secrets off-screen**. Keep step number, command name, time, booted OS/layout and exported diagnostics. Do not photograph passwords, tokens or recovery keys; do not put serials, personal data or photos in Git/issues/PRs. If uncertain what is visible, describe the error without sending a photo. For a STOP at the console, if Linux is responsive and export is safe, follow [the tools-STOP card entry](EMERGENCY.md#a-tools-command-stopped): `sudo /var/lib/ares/at export`, require `PASS export` and **SAFE TO REMOVE ARESTOOLS; unplug before every shutdown/restart**, then unplug. It includes persistent `/var/lib/ares/diagnostics` as well as records, with hash readback. Otherwise preserve the screen; no repair/retry/restart after an unknown STOP. Never interrupt a deployment command or retype it just because text appeared over the prompt. Press Enter once for a covered idle prompt; uncertain completion → help.

For an update, Help is the AresOS maintainer session (`linux-aresos`). If you can open Claude on the laptop, ask it to check the update. Give the maintainer the update log and `outcome.json` when you can reach them. Keep the exact STOP text. The session that ran the update cannot approve its own repeat. If the maintainer ran it, the maintainer explains the cause in plain words and asks for your approval. [Routine STOP and export](EMERGENCY.md#a-routine-tools-command-stopped)

If you are restarting from release 28, [save and close Minecraft](INSTALL.md#save-the-minecraft-home-before-restarting) first. Use Windows with **F12** (or **Fn+F12**) → **Windows Boot Manager** when safe; if Windows cannot start, use your phone. Open your existing Claude conversation/app and describe the result. Keep the two sticks, original baseline and recovery password independently accessible. Once the cause is resolved, **Return to step N**, where N is the failed step recorded in your checklist: [step 1](INSTALL.md#1-backups-recovery-and-windows-preparation), [2](INSTALL.md#2-prepare-and-test-the-installer-stick), [3](INSTALL.md#3-fit-and-identify-both-drives), [4](INSTALL.md#4-install-and-prepare-corrected-stock), [5](INSTALL.md#5-prove-windows-and-corrected-stock), [6](INSTALL.md#6-switch-to-aresos), [7](INSTALL.md#7-check-the-first-aresos-session), [8](INSTALL.md#8-everyday-boot-and-recovery), [9](INSTALL.md#9-retire-access-and-return-to-windows). Step 6 always requires the step 5 completion proof, even on return.

## Console

For the usual one-password update, stay in the desktop. Use the console for a new registry token, first installation, layout changes or the manual recovery steps. [One password per update](INSTALL.md#update-aresos-to-a-new-release)

**Ctrl = Strg**, Super = Windows-logo key. Lenovo's [LOQ FnLock documentation](https://download.lenovo.com/pccbbs/pubs/loq_15_16/html_en/EN/intro_fnlock.html), checked **2026-10-26**, says **Fn+Esc** changes FnLock; its Esc LED shows status. Off uses the top-row primary function, on the secondary; Fn reverses that choice. Use the alternative below if the plain F-key combination gives a hotkey instead. This is source verification; both states still need the laptop trial.

1. **Ctrl+Alt+F3 (Ctrl = Strg)**, alternative **Ctrl+Alt+Fn+F3 (Ctrl = Strg)** → expect a text screen ending **login:**. Enter `ares-recovery`, then its password at **Password:** (nothing echoed). AresOS uses its current layout; stock always the installer German layout.
2. Expect the recovery user's shell prompt. Run `sudo -i`; enter the same password if requested → root prompt ending **#**. Use the recovery account for these console steps. Keep this session open during preparation/layout trials.
3. To leave: `exit` from root → recovery-user prompt, `sudo -k`, then `exit` → wait for **login:**. Return with **Ctrl+Alt+F1 (Ctrl = Strg)** or **Ctrl+Alt+Fn+F1 (Ctrl = Strg)**. If F1 shows the greeter rather than the existing desktop, try **Ctrl+Alt+F2 (Ctrl = Strg)** or **Ctrl+Alt+Fn+F2 (Ctrl = Strg)**. A fresh greeter on stock requires `ares-recovery`; never log in as root. No desktop/prompt or rejected password → [Help](#help).
4. A later trial's second console uses **Ctrl+Alt+F4 (Ctrl = Strg)** or **Ctrl+Alt+Fn+F4 (Ctrl = Strg)**, same **login:/Password:** sequence. Log it out completely before returning to the retained tty3 session.

**Black screen during a console switch:** the display may turn off for a few seconds, especially after networking. Wait **one minute** for it to recover; do not reboot or hold power. Still blank → **STOP → [Help](#help)** on your phone.

**tty3 stops accepting input after an accidental dead key:** use **Ctrl+Alt+F4 (Ctrl = Strg)** or **Ctrl+Alt+Fn+F4 (Ctrl = Strg)** → tty4, same `ares-recovery` login and `sudo -i`. **PASS** means a responsive prompt; **STOP → [Help](#help)** if absent. Do not repeat a command whose result is unknown. During a layout trial, preserve the original administrator session and use its recovery route; tty4 does not replace that retained session or reset the failed-login budget.

**Return to step 4** after initial entry: [step 4](INSTALL.md#4-install-and-prepare-corrected-stock). At the later checks, **Return to step 5** ([stock proof](INSTALL.md#5-prove-windows-and-corrected-stock)) or **Return to step 7** ([AresOS check](INSTALL.md#7-check-the-first-aresos-session)), according to your calling step. If called by a later procedure, return directly to its named section: [update](INSTALL.md#update-aresos-to-a-new-release), [layout](INSTALL-PROCEDURES.md#later-layout), [recovery menu](INSTALL-PROCEDURES.md#recovery-menu), [rollback](INSTALL-PROCEDURES.md#rollback-from-running-aresos), [keep-stock](INSTALL-PROCEDURES.md#keep-stock) or [back to AresOS from stock](INSTALL-PROCEDURES.md#back-to-aresos-from-stock), then [Return to step 8](INSTALL.md#8-everyday-boot-and-recovery) when that procedure finishes. Any STOP → [Help](#help).

## Terminal for at check

On release 28 or later, tools version 8 and newer check the desktop itself. You can leave Terminal closed. AresOS 30 checks itself on its first start. AresOS 29 needs a manual check after a return.

On release 28 or 29 with tools version 7 or earlier, open **Terminal** before the check. If Terminal cannot open, press **Super+Ctrl+Esc (Ctrl = Strg)**. Super is the Windows-logo key. If an AresOS terminal is already on screen, leave it open. Keep it open until the PASS lines appear. For a console check, enter [tty3](#console) with Terminal still open. Return to the check you were following. If you cannot get a terminal, get [Help](#help).

## Release 27 console keys

If release 27's check prints **STOP: Loaded console keys differ from system layout; get help**, keep the whole result and stay in tty3. German can be saved while the console is still using US keys.

With the maintainer, confirm this release's saved console map is `de` using `localectl status`. Continue only if the saved map is German and there is no interrupted layout trial. On the German keyboard with US keys loaded, type each `-` with the **ß** key, each `/` with the **-** key to the right of **.**, and `y` with the **Z** key. Check the whole command on screen before pressing Enter. At the same root prompt run:

```bash
loadkeys -C /dev/tty3 -- de
```

This restores German for this boot. If the command shows an error, stop and get [Help](#help). Otherwise run `sudo /var/lib/ares/at check` again. Require `PASS check` and **System console de; X11 … variant …**. Then prove the keys by typing `yz-/!ü` without pressing Enter. Clear the line with **Ctrl+U (Ctrl = Strg)**.

Keep the first result. A **was not applied** line may have appeared before the STOP and may be gone from the passing check. Use it only after `PASS check` on this boot. Return to the [older AresOS check](INSTALL.md#return-to-the-older-aresos) or the [failed-update card](EMERGENCY.md#failed-or-bad-update), whichever sent you here. A different map, a different STOP or a second failure → [Help](#help). If the STOP names **layout abandon**, follow [abandoned layout trial](INSTALL-PROCEDURES.md#abandoned-layout-trial) instead.

## Live keyboard source

Checked **2026-11-08** against the retained ISO-derived [German map](../os/manifest/ci/14/keyboard-sources/de.map), [US map](../os/manifest/ci/14/keyboard-sources/us.map) and [source hashes](../os/manifest/ci/14/keyboard-sources/index.json): physical key 12 is German ß / US minus, key 21 German z / US y, key 57 space in both. Lowercase a–x and unshifted top-row digits occupy the same positions. This verifies the positions for `sudo localectl set-x11-keymap de`, not a new live-session trial.

[systemd's localectl documentation, v259](https://github.com/systemd/systemd/blob/v259/man/localectl.xml) describes setting the default X11 map and converting it for the console. The owner observed live Wayland following it on 2026-11-08; the physical typing test is still required on each boot. **Return to step 4** ([live keyboard check](INSTALL.md#4-install-and-prepare-corrected-stock)), or **Return to the calling record C** ([disk mapping](INSTALL-RECORD.md#c-identify-both-drives-in-live-linux)); failed typing → **STOP → [Help](#help)**.

## MOK screen

The expected screen is a **blue text menu**, headed **Perform MOK management**, with **Continue boot** as its first choice. Select that choice with the arrow keys if necessary, then Enter. Never enroll, reset/delete keys or change Secure Boot. **PASS** means normal stock boot continues; a different signature/enrollment/error screen, password request or return to the menu → **STOP → [Help](#help)**.

Checked **2026-11-08**: the retained [package inventory](../os/manifest/ci/packages.txt) lists shim **16.1-7**. [shim 16.1 MokManager source](https://github.com/rhboot/shim/blob/16.1/MokManager.c) gives that heading and first choice; the `MOK_BOOT` branch exits the menu without calling enrollment. The blue appearance and successful stock boot are the owner's install-night observation recorded in [brief 15g](../briefs/15g-install-night-guide-fixes.md), not a new screenshot or trial. **Return to step 4** ([first stock boot](INSTALL.md#4-install-and-prepare-corrected-stock)) after PASS.

## Hung shutdown or restart

1. Keep AC connected and the lid open. After requesting a normal shutdown/restart, wait **at least 10 minutes**, including after `sudo /var/lib/ares/at switch` and its checked reboot. If messages/progress still change, keep waiting. A few seconds of black display during console switching uses [Console](#console), not this power-off route.
2. **Force-off is a last resort only** if shutdown/restart has made no visible progress for those 10 minutes and the installer or tools command finished successfully before the shutdown request. **Idle-live-session exception:** no successful install/tool command is required for an idle live session after requesting desktop shutdown. In either case, no firmware/BIOS update, media write/export or layout trial may be in progress. If completion is unknown, an error is visible or any condition fails → **STOP → [Help](#help)** on your phone; do not force off. After a switch, require the recorded switch/title PASS and checked reboot request first. After a console update, require the recorded update/title PASS. For the one-password route, Claude's question “AresOS … is ready. Restart now?” is the record that the update was ready.
3. If all those conditions hold, hold the physical power button until off once. Unsaved data or an unfinished deployment can be lost; elapsed time does not prove writes finished. Turn on → **F12** (or **Fn+F12**) → **Windows Boot Manager**, get Help and preserve the failure/time privately. **Do not repeat the switch, choose a provisional GRUB title or repair/delete deployments.** A forced shutdown does not pass the clean power-button gate.

**Why the switch restart needs time:** [OSTree's staged-deployment documentation](https://ostreedev.github.io/ostree/deployment/#staged-deployments) defers the configuration merge and bootloader update until shutdown; failure may boot the old system again. The [2026.4 service](https://github.com/ostreedev/ostree/blob/v2026.4/src/boot/ostree-finalize-staged.service) allows five minutes for finalization alone. Our 10-minute wait is a conservative recovery policy, not a guarantee against power-loss damage.

The retained [OSTree 2026.4 finalizer](../os/manifest/ci/13/zero-cost/ostree-src_libostree_ostree-sysroot-deploy.c) removes staged state before the merge, then writes the bootable deployment and cleans up. An interruption before the boot change can leave the old stock bootable and an unfinished deployment directory, without a resumable staged entry. A later interruption may leave the new deployment bootable but cleanup unfinished. A handled failure attempts to save a failure marker under `/boot`; sudden power loss need not leave that marker. These are source-based possibilities, not a tested power-cut recovery promise.

**After Help permits a Linux diagnostic boot:** use **F12 → Bazzite**. For the one-password route, open Claude and say “check the update”. For a console check, follow [Run at check](INSTALL.md#run-at-check). After `PASS check`, run `sudo /var/lib/ares/at records` and require `PASS records`. Preserve/export the results. The [current check implementation](../os/owner-tools/owner.py) can print `PASS check` on unchanged prepared stock as well as on AresOS. Changed lists may instead STOP with `Unexpected prepared deployment list/pending state` or, beside an installed AresOS, `Unknown deployment beside AresOS and the saved stock; get help` (other refusals are possible). It does not certify shutdown finalization. **Stock KDE after a switch is STOP even with PASS**: step 7 requires the exact AresOS boot and final pair. No automatic retry.

**Return to the calling step only after Help resolves the failure:** [step 2](INSTALL.md#2-prepare-and-test-the-installer-stick), [4](INSTALL.md#4-install-and-prepare-corrected-stock), [5](INSTALL.md#5-prove-windows-and-corrected-stock) or [7](INSTALL.md#7-check-the-first-aresos-session). After the first switch, **Return to step 6** ([switch checkpoint](INSTALL.md#6-switch-to-aresos)) only with the step 5 proof rechecked; successful AresOS boot then goes to step 7. After an update, return to the [update route](INSTALL.md#update-aresos-to-a-new-release) with its log or console result. Later procedures return to their recorded caller through [Help](#help).

## Layout recovery login limit

The [retained image-source policy files and hashes](../reviews/15-owner-path/15e-login-policy/index.json) come from the public base pinned by [release.json](../os/manifest/release.json). Its shipped `faillock.conf` has **default `deny = 3`**, **`fail_interval = 900` seconds** and **`unlock_time = 600` seconds**, with no active overrides. The generated **local** authselect login/sudo stack does **not enable `pam_faillock`**. Thus 3 is the shipped module's default threshold, not a claim that this baseline currently enforces an account lock after three failures. The AresOS build sources do not replace this policy; this source inspection does not certify a particular installed `/etc` after installer/owner changes.

Use the stricter recovery budget: **at most two failed login submissions total for the incident**, below the shipped threshold of 3. Start only with no failed authentication attempts before this route or lockout warning and with the recorded old/new profiles known. During an interrupted finish: old profile once, then proven new profile once only if needed; after two failures get Help. Count failures across ttys, greeter and sudo for this account; changing console or restarting does not grant a new budget. After a successful login, a sudo rejection means stop immediately, without following its retry prompts. Failures before starting this route, changed/unknown policy or uncertainty → **STOP → [Help](#help)** before trying. Do not reset counters, change passwords or wait and loop through more guesses.

**Return to the calling recovery:** [abandoned layout trial](INSTALL-PROCEDURES.md#abandoned-layout-trial). If abandon already passed, [Return to its completion](INSTALL-PROCEDURES.md#abandon-completion) without executing it again, then follow the booted-OS return to step 8.

## Media checksums

**STOP for a fresh install or reinstall.** Bazzite no longer publishes the installer this guide was checked with. Its replacement installs a newer Bazzite. The AresOS tools refuse it after the drive is already written. Wait until a new installer has been checked. There is nothing to download or try now.

The repository's current installer record is for rehearsals only. The [media tools record](../os/manifest/media-tools.json) gives the writer's details.

| File | Download / fresh publisher check | Pinned SHA-256 |
| --- | --- | --- |
| `FedoraMediaWriter-win64-5.3.2.exe` | [EXE](https://github.com/FedoraQt/MediaWriter/releases/download/5.3.2/FedoraMediaWriter-win64-5.3.2.exe), [release API assets[].digest](https://api.github.com/repos/FedoraQt/MediaWriter/releases/tags/5.3.2) | `f53e0c1108f83a99ad0d7a9aee846822093b1afe595c78f13b22ba779d9f4bd4` |

On install day require the filename and **all 64 hash characters** to match both pin and fresh official source. `stable` is mutable. Missing version/source or any difference → [Help](#help) for maintainer requalification; never replace a pin yourself. Hash each complete download before running/writing:

```powershell
Get-FileHash -Algorithm SHA256 -LiteralPath (Read-Host 'Full path to the downloaded file')
```

**Return to step 2:** [installer preparation](INSTALL.md#2-prepare-and-test-the-installer-stick).

## Writer labels

**STOP while the [install hold](INSTALL-STATUS.md#current-gates) is in place.** Leave the installer stick as it is. Wait before writing any ISO, including GParted, or using **Wiederherstellen**.

Verified **2026-10-26** from **5.3.2**, not main: [German translation](https://github.com/FedoraQt/MediaWriter/blob/5.3.2/po/mediawriter_de.po), [MainPage](https://github.com/FedoraQt/MediaWriter/blob/5.3.2/src/app/qml/MainPage.qml), [DrivePage](https://github.com/FedoraQt/MediaWriter/blob/5.3.2/src/app/qml/DrivePage.qml), [warning](https://github.com/FedoraQt/MediaWriter/blob/5.3.2/src/app/qml/DeviceWarningDialog.qml), [cancel dialog](https://github.com/FedoraQt/MediaWriter/blob/5.3.2/src/app/qml/CancelDialog.qml), [DownloadPage](https://github.com/FedoraQt/MediaWriter/blob/5.3.2/src/app/qml/DownloadPage.qml), [RestorePage](https://github.com/FedoraQt/MediaWriter/blob/5.3.2/src/app/qml/RestorePage.qml). `%1` below is the displayed filename/device/capacity. These are source strings, not claimed Windows screenshots.

| English source | German 5.3.2 control/result |
| --- | --- |
| Select .iso file / Next | .iso-Datei auswählen / Weiter |
| Selected file / Select... | Ausgewählte Datei / Auswählen... |
| USB Drive / Write | USB-Laufwerk / Schreiben |
| Erase confirmation / Cancel / Write | Löschbestätigung / Abbrechen / Schreiben |
| %1 Successfully Written / Finish | %1 erfolgreich geschrieben / Fertig |
| Restore <device> | <device> wiederherstellen |
| Restore Drive <device> / Restore | Laufwerk <device> wiederherstellen / Wiederherstellen |
| Your drive was successfully restored! / Finish | Das Laufwerk wurde erfolgreich wiederhergestellt! / Fertig |

When the hold is lifted, after the first **Schreiben**, **Löschbestätigung** says: “Das gesamte Gerät (alles aus %1) wird gelöscht und das ausgewählte Abbild darauf geschrieben. Wollen Sie fortfahren?” (`%1` is capacity). Recheck name/capacity on the preceding screen and this warning: only the labelled disposable installer is allowed. Choose **Abbrechen** on mismatch/doubt; choose the dialog's **Schreiben** only on a match. If already writing, **Abbrechen** opens **Schreibvorgang abbrechen?**; its **Weiter** continues writing and **Schreibvorgang abbrechen** aborts (media will need restoration). During verification the dialog is **Überprüfung abbrechen?**, with **Überprüfung abbrechen** to abort. Never treat cancellation as a successful verified stick. Cancelled/failed write → [Help](#help), no boot/install from it.

**STOP before restore while the install hold is in place.** Restore erases the installer partitions and all saved data. Keep only that stick connected. The main page with one restorable drive shows **<name> wiederherstellen**; with several it uses **Restore a USB drive (%1 available)**, untranslated in this tag. The selector caption **Select a drive to restore** also has no German translation. Stop if multiple candidates are present; unplug others before retrying selection. Select that restore option, then **Weiter**. The selected restore-page heading must name the exact stick. The restore warning includes “Das Live-System und alle gespeicherten Daten werden gelöscht.” and asks about return to factory capacity; **Zurück** cancels before **Wiederherstellen** starts it. Restore has no second erase dialog: pressing **Wiederherstellen** starts restoration. Wait for the exact success sentence above before **Fertig**. On an error, ignore upstream's suggestion to use system tools; [Help](#help), no Format/diskpart fallback.

Writing checkpoint: **Return to step 2** ([write/boot test](INSTALL.md#2-prepare-and-test-the-installer-stick)). Windows round trip: **Return to step 4** ([restore/copy](INSTALL.md#4-install-and-prepare-corrected-stock)). Optional undo-media write: [Return to the removal/erasure procedure](INSTALL-PROCEDURES.md#optional-removal-or-erasure), then Return to step 9.

## Fitting

Keep [Lenovo LOQ HMM March 2023](https://download.lenovo.com/consumer/mobiles_pub/lenovo_loq_hmm.pdf) open: explicitly **15IRH8 / 82XV**. Cover/battery: printed pp.30–32, PDF pp.36–38; 2280 SSD: printed pp.34–35, PDF pp.40–41, Figure 9. [PSREF](https://psref.lenovo.com/syspool/Sys/PDF/LOQ/LOQ_15IRH8/LOQ_15IRH8_Spec.pdf) specifies one 2242 and one 2280 slot, not occupancy. Photograph Crucial's label/serial privately. If beyond your experience, have a qualified repairer fit it.

**Battery stop rule, fitting and removal:** inspect for external bulging/raised case, keyboard or touchpad before opening, and swelling, cracks, dents or leakage immediately after lifting the cover. Unusual heat/smell or doubt also stops work. Do not touch to test. Stop **before connector/SSD work**; do not press, handle/remove a damaged battery, reconnect disconnected battery/AC, charge or power on. Contact Lenovo/qualified repairer. For a running/charging laptop, stop use and safely disconnect external power before the already-open-case rules; see the [LOQ-linked safety sources](#battery-safety-sources). No further use/fitting before service clearance.

1. Start from Windows. Save/close work → `shutdown /s /t 0`; wait for fans/power to stop, unplug AC/peripherals. Prepare Phillips driver, plastic opening tool and screw organiser; grounded ESD strap or Lenovo's [grounded-metal precaution](https://pcsupport.lenovo.com/lt/en/products/laptops-and-netbooks/gaming-series/loq-15irh8/82xv/selfrepair/removalsreplacements). Handle SSD edges only.
2. Battery external inspection first. Upside down: rear deco cover's four **M2 × L8** screws, slide as Figure 3. Lower cover: five **M2 × L8**, four **M2 × L4**, retain positions/lengths. Release rear/sides/front clips in Figures 4–5; lift, **inspect battery before any connector**.
3. Disconnect battery **cable**, fingernail on connector in the pictured direction; never pull wires. No battery-pack removal or guessed BIOS battery-disable.
4. Figure 9's 2280 location is beside the left fan above Wi-Fi in the drawing. Confirm vacancy, standoff and **M2 × L3** screw. Leave Micron 2242 untouched. Preserve thermal/insulating pieces; missing/unclear arrangement requires Lenovo's unit-specific parts. No guessed pads/thickness, tall heatsink or cooler removal.
5. Align keyed connector; insert about **20–30°** without force ([SSD-maker guidance](https://www.kingston.com/en/blog/personal-storage/install-m2-ssd)). **Before tightening:** PASS means evenly engaged connector, gold contacts barely visible, fixing notch centred on standoff, lowered board flat without bending. Broad/uneven contacts, missed standoff, resistance or forced bending → FAIL, do not tighten. Never use the screw to draw it into place; secure gently without overtightening. Missing parts/damaged clips/occupied slot → stop without power-on.
6. Check seating/loose parts, reconnect battery only if safe, refit cover/trim in reverse order with original screw positions. A cover that will not sit flush stops power-on.

**Record:** fit/seating/parts and safety results. **STOP → Lenovo/qualified repairer and [Help](#help)**. **Return to step 3** ([firmware/Windows checks](INSTALL.md#3-fit-and-identify-both-drives)) only after every fitting check passes. Removal uses the same safety sequence; [return to its procedure](INSTALL-PROCEDURES.md#optional-removal-or-erasure), then Return to step 9.

## Battery safety sources

Checked **2026-10-26**: the [LOQ 15/16 guide, Read this first](https://download.lenovo.com/pccbbs/pubs/loq_15_16/html_en/EN/read_first.html) requires Lenovo's [Generic Safety and Compliance Notices](https://download.lenovo.com/pccbbs/pubs/safety_compliance_notices/generic_notices_class_b_en.pdf): printed pp.3–4 (PDF pp.7–8), immediate action/service; pp.8–9 (PDF pp.12–13), battery/built-in battery; p.11 (PDF p.15), heat and flammables. They direct stopping use, unplugging power on signs of danger and obtaining service guidance. The [LOQ HMM](https://download.lenovo.com/consumer/mobiles_pub/lenovo_loq_hmm.pdf#page=9), printed p.3, requires power off/unplugged inspection and checking cracked/bulging batteries. This model manual plus its linked generic notices are the sources used here; the T490 page is not used for the revised action.

Disconnect the external charger or move the laptop only if safe without touching a hot/swollen case. If moving it is unsafe, keep clear and move nearby flammables away only if safe. These safe-access conditions and the no-battery-handling/service-clearance stop are conservative project instructions, not an instruction to move a dangerously hot product. If already open with the battery disconnected, leave it that way; no connector work or reconnection. **STOP → [Help](#help)** after Lenovo/qualified service. **Return to step 3** ([fitting](INSTALL.md#3-fit-and-identify-both-drives)) only with service clearance.

## Dated sources and limits

New label/Fn/token checks are dated **2026-10-26** above and in step 9. Hardware/source reasoning inherited from packages 10–14 retains its original dates in their reports. Source inspection never closes physical/followability gates. [Dated source review and inherited catalogue](../reviews/15-owner-path/SOURCES.md) retains the full source catalogue and earlier limitations. [Record API sources](INSTALL-RECORD.md#sources-and-limits) cover inventory comparisons. [Current status/evidence](INSTALL-STATUS.md#current-gates) links the qualification reports. **Return to step 1** ([start checklist](INSTALL.md#1-backups-recovery-and-windows-preparation)).
