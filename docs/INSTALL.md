# Install AresOS on its own SSD

Read on your phone and save the [emergency card](EMERGENCY.md) there. **STOP for a fresh install or reinstall.** Bazzite no longer publishes the installer this guide was checked with. Wait until a new installer has been checked. There is nothing to download or try now. Leave the installer stick and Crucial as they are.

Follow the numbered steps in order when the [current gate/status table](INSTALL-STATUS.md#current-gates) and the installer check allow it. Stage A was checked on 2026-11-05 and Stage B on 2026-11-07. Stage C was released for the checked installer. Send each stage's records at its boundary. During C, send each step's record to the maintainer before continuing.

The maintainer (Claude) runs the Windows-side commands itself. Before an impactful action, it explains what changes and what could go wrong, and obtains the owner's OK. Read-only checks need no OK. The owner does F2/F12 and every firmware screen, types every passphrase or token himself, and types the offline Linux commands with a guiding session. Codex does not run disk or boot tools on the real laptop.

This route is for Lenovo LOQ 15IRH8 (82XV), German Windows 11 Home and Crucial P310 500 GB (`CT500P310SSD801`; screens show its model as `CT500P310SSD8`). Crucial is the target; Micron `MTFDKCD512TFK…` 512 GB is **Windows — KEEP**. Expected sizes 465/477 GiB are estimates, never identification. Use model + serial + GUIDs. No C: resizing, shared Windows EFI or Linux mounts/writes on Micron. Ordinary Windows records still write ordinary files. The same-drive route is archived, not a fallback.

Keep a private checklist and [record](INSTALL-RECORD.md) off-device. At each step write its number, time and PASS/FAIL. Every blank or unclear check means **STOP → go to [Help](INSTALL-REFERENCE.md#help)** with that number; resume only at the named return step after resolution. Never photograph passwords, tokens or recovery keys. **Ctrl = Strg**. F12/F2 at power-on have **Fn+F12/Fn+F2** alternatives; [console entry/exit](INSTALL-REFERENCE.md#console) supplies both FnLock cases.

## 1. Backups, recovery and Windows preparation

**Stage A — checked 2026-11-05.** Step 2 is now on hold. Leave the installer stick as it is. At the end of step 2, **stop here and send your records to the maintainer**.

- [ ] Finish Windows updates/restarts. Back up files, photos, schoolwork and game saves independently of both SSDs; open several copies. Disconnect the backup device.
- [ ] Label two distinct sticks **WINDOWS RECOVERY — KEEP** and **ARESOS INSTALLER — ERASE OK** (ordered 2 × 64 GB). Recovery excludes personal-file backups; its wizard's capacity requirement wins. Search **Wiederherstellungslaufwerk** (`recoverydrive.exe`) → approve → **Systemdateien auf das Wiederherstellungslaufwerk sichern → Weiter**. Connect only the recovery stick; recheck identity → **Weiter → Erstellen**. Finish, safely eject.
- [ ] In `msinfo32`, require **BIOS-Modus: UEFI**, **Sicherer Startzustand: Aus**. Right-click Start → **Terminal (Administrator) → Windows PowerShell**:

```powershell
manage-bde -status C:
```

Require **Vollständig entschlüsselt**, **0,0%**, protection off. Suspended/unknown encryption stops for an owner-reviewed plan and independently saved matching recovery key; do not improvise decryption.

- [ ] Save work, then:

```powershell
powercfg /hibernate off
powercfg /a
```

First command normally prints nothing; second must show **Ruhezustand / Schnellstart** unavailable because hibernation is disabled. Restart Windows; leave both disabled throughout dual boot.
- [ ] Power on → repeatedly **F12** (or **Fn+F12**) → recovery stick's UEFI entry. Expect language/keyboard or **Option auswählen**; choose **PC ausschalten**, never repair/reset/reinstall. Unplug and preserve it.
- [ ] **F12** (or **Fn+F12**) → **Windows Boot Manager**, both sticks absent. Complete [record A](INSTALL-RECORD.md#a-save-the-windows-baseline); copy off-device. Require the original Micron EFI/Microsoft loader target, disk GUID and every partition GUID/type/boundary. Never replace this baseline.

**Record:** backup-open test, recovery boot/date/label, UEFI/encryption/power outputs, record A location. **STOP → go to [Help](INSTALL-REFERENCE.md#help)** on any difference. After that detour, **Return to step 1** here; all boxes PASS → [step 2](#2-prepare-and-test-the-installer-stick).

## 2. Prepare and test the installer stick

**STOP.** Bazzite no longer publishes the installer this guide was checked with. A fresh install or reinstall waits until a new installer has been checked. There is nothing to download or try now. See [Media checksums](INSTALL-REFERENCE.md#media-checksums).

- [ ] Once a new installer has been checked, compare the complete installer and **Fedora Media Writer Windows x64 5.3.2** against both repository pins and fresh publisher checksums. **Return to step 2** here after that checkpoint.
- [ ] Disconnect recovery/backup devices. Connect only **ARESOS INSTALLER — ERASE OK**. Media Writer: **.iso-Datei auswählen → Weiter → Auswählen...** → checked ISO. Under **Ausgewählte Datei**, check the filename; under **USB-Laufwerk**, match the labelled stick's name/capacity.
- [ ] **STOP until a new installer has been checked.** **Schreiben** opens **Löschbestätigung**: the entire device will be erased. Recheck the target before its second **Schreiben**. Wrong/unclear target → **Abbrechen**, no write. Expect **<ISO name> erfolgreich geschrieben** after writing/verification → **Fertig**. [Exact warning and cancellation reference](INSTALL-REFERENCE.md#writer-labels); **Return to step 2** here. Safely eject; cancel Windows format prompts.
- [ ] **F12** (or **Fn+F12**) → UEFI installer USB. Expect Bazzite boot menu then live desktop; do not install. Shut down through the desktop; unplug and return to Windows. A hung shutdown uses the [wait and recovery rule](INSTALL-REFERENCE.md#hung-shutdown-or-restart); **Return to step 2** after resolution. Both sticks must boot successfully before fitting.

**Record:** filenames/versions/full hashes, exact stick identity, erase-dialog cancellation trial and successful boot. **STOP → go to [Help](INSTALL-REFERENCE.md#help)** on any mismatch/error. Return to step 2 after resolution; **End of Stage A: stop here and send your records to the maintainer**. Continue to [step 3](#3-fit-and-identify-both-drives) only after the maintainer has checked A and released B.

## 3. Fit and identify both drives

**Stage B — done 2026-11-07; the maintainer checked its records the same day.** Owner fitting uses the checkpoint below. At the end, **stop here and send your records to the maintainer**: seating and battery photos, firmware showing both drives, and record B after-fit. Target about **2026-11-09**, the SSD return deadline. Battery warning: qualified repairer first.

- [ ] Open the [model-specific fitting and battery checkpoint](INSTALL-REFERENCE.md#fitting). **Return to step 3** here only after its entire sequence passes. Battery warning signs require Lenovo/qualified repairer, with no connector work or reconnection. Occupied slot, missing parts, poor seating, resistance, damaged clips or unclear thermal pieces mean stop without powering on. Never use the screw to pull the SSD into place; leave Micron alone.
- [ ] After closing, reconnect AC. Power on → **F2** (or **Fn+F2**) → **More Settings** → storage/device information. Require **both Micron and Crucial**, model/serial where available; the boot list alone cannot identify an empty SSD. Exit without other changes.
- [ ] Windows: cancel Crucial initialise/format prompts. Direct **F12** (or **Fn+F12**) → Windows with both USBs absent; run [record B](INSTALL-RECORD.md#b-compare-windows-after-each-stage), stage **after-fit**. Require its full Windows-unchanged PASS line. **Return to step 3** here.

**Record:** private Crucial-label photo, fitting/seating result, firmware both-drive screen, timestamped after-fit comparison. **STOP → go to [Help](INSTALL-REFERENCE.md#help)**; battery warnings → qualified repairer first. Return to step 3 after resolution; **End of Stage B: stop here and send your records to the maintainer**. Continue to [step 4](#4-install-and-prepare-corrected-stock) only when the status table releases C.

## 4. Install and prepare corrected stock

**STOP for a fresh install or reinstall.** Bazzite no longer publishes the installer this guide was checked with. Wait until a new installer has been checked. There is nothing to download or try now. Leave Crucial as it is.

**Stage C — released 2026-11-07 for the checked installer.** The [status table](INSTALL-STATUS.md#current-gates) records that release. At the end of **each step, stop here and send your records to the maintainer** before continuing.

**Reinstall only once a new installer has been checked and only after a failed first install, before the tools are installed.** Preserve the failure and resolve it with the guiding session. Check the keyboard layout if a password was rejected. If choosing to reinstall after the hold is lifted, **Return to step 4, box 1** below. Replace only the Crucial-empty check. Crucial must hold **only the failed install's EFI, boot and system partitions, nothing else**. Match them to the saved plan/records. Micron must still be unchanged/unmounted. Anything else on Crucial, missing evidence or uncertain identity → **STOP → [Help](INSTALL-REFERENCE.md#help)**. Then repeat every box and use **Use entire disk** on **Crucial only**. After tools installation or for a later reinstall, get Help.

- [ ] Before leaving Windows, have the maintainer save the [printed Micron serial and its link to record A](INSTALL-RECORD.md#windows-printed-serial-checkpoint); **Return to step 4, box 1** with that private reading. AC connected, lid open. **Offline from this live boot until prepare passes:** no Wi-Fi profile or Ethernet. The installer copies network profiles. Disconnect backup/recovery devices. **F12** (or **Fn+F12**) → UEFI installer USB.
- [ ] Open **Konsole** and type `sudo localectl set-x11-keymap de`. While US is active on the German keyboard: each `-` uses the key labelled **ß** (right of **0**); `y` uses **Z** (between **T** and **U**); space uses the spacebar. No Shift/AltGr; check the displayed command before Enter. Then, in a text editor, physically type `y z / - " $ ä ö ü`. **PASS** only if every character matches; otherwise **STOP → [Help](INSTALL-REFERENCE.md#help)**. System Settings alone did not change live Wayland typing on this laptop. Repeat after every live boot. [Checked key positions](INSTALL-REFERENCE.md#live-keyboard-source).

  Continue with [record C](INSTALL-RECORD.md#live-linux-identification). Match Micron to A using the **printed serial linked to A's EUI-64**, and Crucial to its label, never disk number/size alone. Require Micron unchanged/unmounted and Crucial empty (no partitions, signatures, mounts or prior data), except for the bounded reinstall above. **PASS → [Return to step 4, box 3](#installer-keyboard-and-destination)** with this same-session mapping, without rebooting.

<a id="installer-keyboard-and-destination"></a>

- [ ] Installer **English (United States) → Welcome → Change system keyboard layout**: add German, remove US, **Save**; summary contains only **de**. **Date and time**: automatic timezone off → **Europe → Berlin**.
- [ ] **STOP until a new installer has been checked.** Then in **Installation method → Change destination**, match the current whole-disk path in record C. Select only Crucial → **Use entire disk**. Do not use alongside/reclaim/manual. **Storage configuration**: **Encrypt my data** unchecked for this disposable trial. Personal use/encryption is a later decision.
- [ ] **Create Account**: **Use local account** checked, administrator access stated. Enter **ares-recovery** as User name first, then full name. For **every install**, use a long, unique passphrase made only of **lowercase letters a–x and top-row digits 0–9**; for example, several randomly chosen words joined together, all within that alphabet. No y/z, capitals, spaces, umlauts or punctuation. These allowed characters type the same in US and German. Enter it twice yourself; never send it to the guiding session. Do not create daily `ares` or enable root. Keep the passphrase securely off-device.
- [ ] **Review and install**: record C installer-plan PASS requires every storage row on Crucial, its own **new EFI at /boot/efi**, boot/system/data, no Micron mount/write/EFI reuse. Join every path to this session's identity map. Save the entire summary privately. Any unclear/shared Windows EFI → **Quit**. **Erase data and install** requires a newly checked installer and all PASS results.
- [ ] On success, reboot/remove installer; press nothing. **Linux is initially default**, including stock's one-time local hardware setup/possible automatic reboot. One expected exception: the blue shim **Perform MOK management** menu → select **Continue boot**, Enter; never enroll or change keys. [Screen/source check](INSTALL-REFERENCE.md#mok-screen), then **Return to step 4** here. Any other signature, enrollment or error screen → **STOP → [Help](INSTALL-REFERENCE.md#help)**. Stay offline through sign-in as **ares-recovery**, German layout. Rejected password → Help and the bounded reinstall route above. Hung shutdown/restart → [wait and recovery rule](INSTALL-REFERENCE.md#hung-shutdown-or-restart), then return here only after resolution.
- [ ] Shut down normally offline, installer absent. **F2** (or **Fn+F2**) → **More Settings → Boot → UEFI**: recorded **Windows Boot Manager first → Save and Exit**. Press nothing; require unattended Windows. Windows remains first thereafter. In Windows plug in only the former installer stick.
- [ ] **STOP until a new installer has been checked.** Leave the installer stick as it is. When the hold is lifted, use Media Writer 5.3.2: **<stick name> wiederherstellen → Weiter** → **Laufwerk <stick name> wiederherstellen**. Recheck identity and the warning that live system/all saved data will be deleted → **Wiederherstellen**. Require **Das Laufwerk wurde erfolgreich wiederhergestellt! → Fertig**. This makes exFAT. [Restore details](INSTALL-REFERENCE.md#writer-labels), then **Return to step 4** here. On error stop; no diskpart/Format/third-stick fallback.
- [ ] PowerShell 7 in the reviewed repository used for record A; replace `T` with the restored stick's actual D–Z letter checked in Explorer, never C:

```powershell
Import-Module ./docs/install-tools/OwnerTools.psm1 -Force
Copy-AresOwnerTools -Source ./os/owner-tools/payload -DriveLetter T
```

Require `PASS tools manifest SHA256 0d02eb40a2be3e3b735514e507fb105d971086a3e694ab2428bf85cfdca139b9` and `PASS ARESTOOLS ready; safely eject and unplug before shutdown/restart or record B.` The Windows helper checks both SHA256.json and SHA256SUMS. Safely eject/unplug. Do not use WINDOWS RECOVERY. Run record B **after-bazzite**, both sticks absent; **Return to step 4** here with PASS.
- [ ] **F12** (or **Fn+F12**) → **Bazzite** (the installer's recorded Linux entry; [step 8 explains Fedora](#8-everyday-boot-and-recovery)) → **ares-recovery** sign-in. [Enter tty3 and become administrator](INSTALL-REFERENCE.md#console); **Return to step 4** here, keeping that session open. Only now insert ARESTOOLS. If text covers the prompt, press Enter. Type this entire 13-line block exactly; the continuation prompt is expected until the final quote:

```bash
sudo bash -c 'set -euo pipefail
export PATH=/usr/sbin:/usr/bin:/sbin:/bin; umask 077
trap "echo STOP bootstrap: verification or install refused" ERR
p=$(mktemp -d /run/ares-bootstrap.XXXXXX); mkdir "$p/m"
mount -o ro,nodev,nosuid,noexec LABEL=ARESTOOLS "$p/m"; trap "umount $p/m" EXIT
cd "$p"; cp -R --no-preserve=mode,ownership m/ares-tools .; test ! -L ares-tools; cd ares-tools
test -z "$(find . ! -type d ! -type f -print -quit)"
echo "0d02eb40a2be3e3b735514e507fb105d971086a3e694ab2428bf85cfdca139b9  SHA256SUMS" | sha256sum -c --strict
cmp -s \
  <(find . -type f -printf "%P\n" | sort) \
  <({ cut -c67- SHA256SUMS; echo SHA256SUMS; } | sort)
sha256sum -c --strict SHA256SUMS
bash ./at install'
```

The trusted system tools copy into a fresh private directory and check the literal SHA256SUMS fingerprint, exact file list and every hash **before any stick code executes**. Require `SHA256SUMS: OK` and every listed file's OK result before the serial prompts. Look for **Photographed Crucial serial:**. Enter the printed label serial. Look for **Windows baseline Micron serial:**. Enter the **printed Micron serial**: on Windows read `(Get-PhysicalDisk | Where-Object FriendlyName -like 'Micron*').AdapterSerialNumber`, take the part before `_`, trimmed. Record C first ties that device to record A by **SerialNumber = Disk.Serial** (the EUI-64) and the matching disk GUID; do not enter the EUI-64 here. Require `PASS install` and **manifest SHA256 …** with the same fingerprint. It stages root-only shared tools and publishes atomically; the bootstrap unmounts even on STOP. After an interruption, preserve the screen and [export/get help](EMERGENCY.md#a-tools-command-stopped). Only after help resolves it, **Return to step 4** and repeat this exact block: installation resumes only an exactly matching interrupted operation. In the same root shell you may recall the block with Up instead of retyping: display it first, compare all 13 lines and especially **line 8** with this guide before Enter. Never delete a partial installation/journal or try another mount path.

```bash
sudo /var/lib/ares/at prepare
```

Require `PASS prepare`, exact corrected stock checksum/serial/stateroot and `pin yes; pending none; updaters paused`. This journals intent before mutations, pauses reviewed OS updaters, establishes idle, handles only permitted leftover work, repairs only booted stock and pins it. After interruption it resumes only an exactly matching recorded operation; another state STOPs. Preserve diagnostics/get help before returning here; never delete the intent or unpin to bypass it. One/two stock serials are permitted; leave the old unpinned serial alone. A five-minute wait STOP names the blocker; keep session open and get help, without reboot/network/guessed repair. Run the **same prepare command again**; require `Already prepared; no OS mutations` and `PASS prepare`.
- [ ] Now enable networking using stock's controls. Leave NVIDIA Flatpak sync enabled: offline notifications/unfinished app-runtime retry are expected, distinct from OS deployment work. Then:

```bash
sudo /var/lib/ares/at title
sudo /var/lib/ares/at records
sudo /var/lib/ares/at export
```

Require `PASS title`, `PASS records`, `PASS export` and **SAFE TO REMOVE ARESTOOLS; unplug before every shutdown/restart**; unplug. Title verifies entire prepared list/pins/pending/BLS unchanged after network. Compare installed disk/EFI identities with record C/A. Save corrected stock identity, resolved title, state/time; mark older titles INVALID. Records remain in `/var/lib/ares/records`; STOP diagnostics persist privately in `/var/lib/ares/diagnostics`. Export copies both to `ares-records` on the stick (STOP files have a `diagnostic-` prefix), checks SHA256 readback and unmounts. Keep exported diagnostics private. Never pull a busy/mounted stick.

**Record:** live mapping, installer plan/account/layout, firmware order, Windows comparison, both prepare results, title/records/export. **STOP → go to [Help](INSTALL-REFERENCE.md#help)**, preserving this session and screen. Return to step 4 after resolution. With all boxes PASS → [step 5](#5-prove-windows-and-corrected-stock). No authentication yet.

## 5. Prove Windows and corrected stock

- [ ] All sticks absent, latest title saved:

```bash
sudo /var/lib/ares/at reboot
```

Require `PASS reboot` / `Reboot requested; Windows stays default; F12 then Linux for one Linux start` (screen may disappear on restart). **Press nothing:** Windows must start unattended, without USB. Then direct **F12** (or **Fn+F12**) → Windows and [record B](INSTALL-RECORD.md#b-compare-windows-after-each-stage), stage **after-bazzite**. Require `PASS: Administrator terminal.` and `PASS: Windows disk identity, all partition GUIDs/types/boundaries and original Windows boot target match.` Copy records off-device. ARESTOOLS may be inserted in running Windows just to copy exports; eject/unplug before comparisons/restart. **Return to step 5** here.
- [ ] **F12** (or **Fn+F12**) → **Bazzite** → stock greeter → **ares-recovery**, German password. [Fresh tty3 login → sudo -i](INSTALL-REFERENCE.md#console), then **Return to step 5** here:

```bash
sudo /var/lib/ares/at check
sudo /var/lib/ares/at title
sudo /var/lib/ares/at records
```

Require `PASS check`, `PASS title`, `PASS records`, loaded **de**/override-free corrected stock and exact saved pin/identity. Physically type `yz-/!ü` as public text (do not execute it); clear the line with **Ctrl+U (Ctrl = Strg)**. Type `exit` once to leave root for the recovery-user prompt; run `sudo -k`, then `sudo -v`, and enter the unchanged password to prove fresh password sudo. Return with `sudo -i`. Check rendered stock greeter/network/hardware. Linux mounts/EFI GUID must map only to Crucial; Micron must match original A. No stale-title or missing record exception.

**Record:** unattended no-key/no-USB Windows time, successful B filename, installed C/EFI comparison, physical password/text and exact stock title/state/time. **STOP → go to [Help](INSTALL-REFERENCE.md#help)** on any missing proof; **Return to step 5** after resolution. All checks PASS: write **STEP 5 COMPLETE** with those evidence locations in your private checklist. This marker is invalid if any check failed or its evidence is missing. Continue to [step 6](#6-switch-to-aresos).

## 6. Switch to AresOS

**Entry gate: require STEP 5 COMPLETE and its evidence before authentication or switching. If absent, STOP → [Return to step 5](#5-prove-windows-and-corrected-stock).** Recheck the marker immediately before each login or switch invocation, including a return from any detour. Tools do not enforce this physical Windows proof.

- [ ] Stock **ares-recovery UID1000 in wheel** is administrator; daily **ares UID1001 without wheel** must not yet exist. The following commands recheck accounts, saved stock state, idle/paused updaters and disk identities. Never repair accounts to bypass STOP. Keep German for this initial path.
- [ ] In the open tty3 administrator session, with step 5 evidence present:

```bash
sudo /var/lib/ares/at login
sudo /var/lib/ares/at verify
```

Look for **GitHub username:**. Enter your GitHub username. Look for **Read-only token (hidden):**. Enter the approved unexpired **read:packages-only** token. Record its identifying note/expiry privately for retirement, never the secret. Require `PASS login` and `PASS verify` for the exact release/signature:
`ghcr.io/ares-empire/aresos@sha256:c0a7b4fbc2eceb3654880f70877f79b58e65f93f582e3404c92f23b6ca14cd22`.
Credentials are root-owned mode0600 in `/etc/ostree/auth.json`; no token in commands/photos/chat/records. Failed checks → help, never public-image/signature bypass.
- [ ] Step 5 marker still valid, verify PASS:

```bash
sudo /var/lib/ares/at switch
```

Then refresh the title:

```bash
sudo /var/lib/ares/at title
```

Require `PASS switch`, `PASS title`, exact signed staged release and saved corrected pin. **Every reorder invalidates every old title**, including this staged switch. Save the new identity-resolved title as **provisional**, with checksum/serial/stateroot, pin, pending/transaction state and time. No recovery by provisional row.
- [ ] All sticks absent, title saved:

```bash
sudo /var/lib/ares/at reboot
```

Expect `PASS reboot` / `Reboot requested; Windows stays default; F12 then Linux for one Linux start` (screen may disappear). **Wait for shutdown finalization**; a hang uses the [10-minute rule](INSTALL-REFERENCE.md#hung-shutdown-or-restart), never an immediate power hold. **F12** (or **Fn+F12**) → **Bazzite**. A failed first boot, including stock returning instead of AresOS, means **F12 → Windows → help**, never a guessed GRUB title or repeated switch. Successful boot → [step 7](#7-check-the-first-aresos-session).

**Record:** token note/expiry only, signature/digest PASS, staged identity/title/time. **STOP → go to [Help](INSTALL-REFERENCE.md#help)**. Return to step 6 only with step 5 proof rechecked; permanently abandoning → [step 9](#9-retire-access-and-return-to-windows).

## 7. Check the first AresOS session

- [ ] With older tools on release 28 or 29, [open Terminal for the check](INSTALL-REFERENCE.md#terminal-for-at-check). Earlier releases normally open a terminal at sign-in. Stock KDE returning after the switch → **STOP → [Help](INSTALL-REFERENCE.md#help)**, even if a check prints PASS; that does not prove AresOS booted. Enter [tty3 as ares-recovery → sudo -i](INSTALL-REFERENCE.md#console) using German; **Return to step 7** here:

```bash
sudo /var/lib/ares/at check
sudo /var/lib/ares/at title
sudo /var/lib/ares/at records
```

Require `PASS check`, `PASS title` and `PASS records`. Check for the exact AresOS and corrected pinned Bazzite, with no extra deployment. Expect `Loaded y/z map, cmdline and all retained BLS maps passed`. The check also verifies the daily account and the running desktop. Save refreshed stock title before trusting recovery; staged title is now INVALID. Prove console `yz-/!ü` and fresh password sudo as step 5; return to desktop using the console-exit instructions. Test the same public text in foot without executing it.
- [ ] Stay on AC, lid open. Check RTX4060 with `nvidia-smi`, display/brightness, audible sound, network after reboot and touchpad. Test **Super+Ctrl+Escape (Ctrl = Strg)**, fresh recovery login/logout/desktop return. Before a release 28 restart or shutdown, [save and close the Minecraft home](#save-the-minecraft-home-before-restarting). For restarts: recovery account → `sudo /var/lib/ares/at reboot`; expect `PASS reboot` / `Reboot requested; Windows stays default; F12 then Linux for one Linux start` (screen may disappear), all sticks absent → **F12** (or **Fn+F12**) → **Bazzite**. Require a second Linux boot. Hung shutdown/restart → [wait and recovery rule](INSTALL-REFERENCE.md#hung-shutdown-or-restart), then Return to step 7 after resolution.
- [ ] Log out the recovery console to its login prompt. On release 28, [save and close the Minecraft home](#save-the-minecraft-home-before-restarting) again. From the desktop briefly press physical power; require clean shutdown. Boot **F12 → Bazzite** again, recovery tty3 → `sudo -i`:

```bash
sudo /var/lib/ares/at logs
```

Require `PASS logs` (collection only); inspect saved previous logind/full journal for the actual button event and orderly shutdown. Missing evidence leaves the physical gate unmet. After sign-in, [export diagnostics and unplug](EMERGENCY.md#a-tools-command-stopped).
- [ ] Before restarting to Windows from release 28, [save and close the Minecraft home](#save-the-minecraft-home-before-restarting). Direct Windows, first with USB absent. The separately supervised USB-present hardware trial uses **WINDOWS RECOVERY**, never ARESTOOLS; select Windows explicitly, then remove recovery without using its repair options. Check files/sound/network and [record B](INSTALL-RECORD.md#b-compare-windows-after-each-stage), **after-aresos**, USBs absent for B; require full PASS. **Return to step 7** here.

**Record:** final pair/title, console/foot/password results, hardware/button/journal/second-boot and Windows comparisons. **STOP → go to [Help](INSTALL-REFERENCE.md#help)**, return to step 7 after resolution. Minecraft/app/save/restore, battery use and suspend are later milestones. PASS → [step 8](#8-everyday-boot-and-recovery).

## 8. Everyday boot and recovery

Windows stays default after step 5 (first set during step 4's round trip). **F12** (or **Fn+F12**) picks the recorded Linux entry for one start: **Bazzite**, made by the installer. Lenovo's firmware also lists its own **Fedora** entry for the same Crucial EFI partition and re-adds it at every start, so deleting it does not last; leave it, and the tools accept exactly one such entry beside Bazzite. Never make Linux first to avoid this.

Before changing boot order, stop on these anomalies:

- **Secure Boot changed** from the recorded off state → **STOP → [Help](INSTALL-REFERENCE.md#help)**; after resolution, [Return to step 8](#8-everyday-boot-and-recovery).
- **Windows recovery prompt** instead of normal Windows startup → **STOP → [Help](INSTALL-REFERENCE.md#help)**; after resolution, [Return to step 8](#8-everyday-boot-and-recovery). Do not use repair/reset options.
- **Missing internal boot entry while its SSD is attached** (Windows Boot Manager or the recorded Linux entry) → **STOP → [Help](INSTALL-REFERENCE.md#help)**; after resolution, [Return to step 8](#8-everyday-boot-and-recovery). An unplugged USB entry disappearing is different.

If order changes: on release 28, [save and close the Minecraft home](#save-the-minecraft-home-before-restarting) before restarting. Repeat step 1's encryption check, **F2** (or **Fn+F2**) → **More Settings → Boot → UEFI → Windows Boot Manager first → Save and Exit**; require unattended no-USB Windows and [record B](INSTALL-RECORD.md#b-compare-windows-after-each-stage), with calling context **everyday boot-order restoration**.

Tools stick: insert only after Linux is up and you are signed in; [export and unplug](EMERGENCY.md#a-tools-command-stopped) before every shutdown/restart. If forgotten at power-on, do not select it; unplug and continue. Text over prompt → Enter. Backup stock keeps **German**, even after a later AresOS layout change.

Later work is outside this installation path: [update to a new release](#update-aresos-to-a-new-release), [layout trial](INSTALL-PROCEDURES.md#later-layout), [rollback/keep-stock and recovery menu](INSTALL-PROCEDURES.md#recovery-menu), [back to AresOS from plain Bazzite](INSTALL-PROCEDURES.md#back-to-aresos-from-stock), [optional removal/erasure](INSTALL-PROCEDURES.md#optional-removal-or-erasure). Each has its own checks and return destination; **Return to step 8** after a completed later procedure. No guessed GRUB positions, firmware resets, TPM clear, entry deletion or boot repair.

**Record:** current boot order, latest stock title, future procedure result. **STOP → go to the [symptom card](EMERGENCY.md)**, then [Help](INSTALL-REFERENCE.md#help) if unresolved; return to step 8 after resolution. When permanently leaving AresOS, continue to [step 9](#9-retire-access-and-return-to-windows).

### Save the Minecraft home before restarting

If the Minecraft home is open on release 28, focus it. Click it or use **Alt+Tab** if another window covers it. Press **Alt+F4** (or **Alt+Fn+F4**). Wait for **Minecraft was closed. Nothing is wrong.** The game saves as it closes. Leave that screen open. It stays there until you choose to retry Minecraft. If it does not appear after you try to close the home, stop and get [Help](INSTALL-REFERENCE.md#help) before restarting.

If you were already in tty3, use **Ctrl+Alt+F1** (or **Ctrl+Alt+Fn+F1**, Ctrl = Strg) to reach the desktop. Try F2 in place of F1 if you see the sign-in screen. After Minecraft closes, go back to the same tty3 session. Before every restart or shutdown out of release 28, do this again if Minecraft has reopened.

### Update AresOS to a new release

**Update gate: require STEP 5 COMPLETE and a checked running AresOS before authentication or updating.** Step 7's record is that check; it also covers the last box, **Forward again, or back from plain Bazzite**, and [return to the older AresOS](#return-to-the-older-aresos). These need no announcement, stick, login or network. New tools or a new release need the maintainer's announcement, and this guide must carry their tools fingerprint. For new tools the announcement is the maintainer's board note for you with the full commit hash and the tools fingerprint: the **announced commit**. Claude installs only that commit, never the newest one on GitHub by itself. If the marker, step 7's record or a needed announcement is missing, STOP → [Help](INSTALL-REFERENCE.md#help).

An update keeps Windows first. It keeps the AresOS you are using as the way back and keeps plain Bazzite. If a second AresOS is installed, that other release is removed when the update finishes at shutdown. To choose a system you already have, use **forward** for the newest AresOS, **previous** for the older one, and **rollback** or **keep-stock** for plain Bazzite. These choices keep all installed systems. Use the saved title for the boot menu. With older tools, **Expected exact stock/AresOS pair** after an update means **install the current tools first**. Run one owner command at a time. If you see **Another owner command is running**, let the first finish. [Boot menu and plain Bazzite](INSTALL-PROCEDURES.md#recovery-menu) · [What each system looks like](INSTALL-PROCEDURES.md#what-you-notice-on-each-system)

- [ ] **One password (the usual way)**. Use this from release 29 or later, with Claude in your AresOS desktop session at the laptop, when the maintainer announces a release for this route. Follow the [current gate](INSTALL-STATUS.md#current-gates). This update takes you from AresOS 29 to AresOS 30. AresOS 29 stays as your way back. AresOS 28 is removed when the update finishes.

  1. Before you say go, Claude tells you what the new release brings, which AresOS will go and which will stay. Once the release is prepared, an ordinary shutdown tries to finish it. Plug in the laptop and leave the lid open. The screen can stay black for up to 10 minutes. Tell Claude when your registry token expires. Keep the token itself private.
  2. Say go. Before the password window opens, one item appears on your phone.

     > AresOS 30 is not confirmed yet. Claude hasn't asked to restart? Leave the laptop on. Open Claude or get Help. After the restart: Windows opened? Restart, F12, Bazzite. Old AresOS? Tell Claude 'check the update'. Black for 10 minutes? Restart normally once, F12 (or Fn+F12), Bazzite. Leave GRUB alone. Still bad? F12, Windows Boot Manager, Help from your phone.

  3. On the laptop, the window title is **Enter SSH Credentials**. Inside it says **AresOS owner tools 0d02eb40: update to AresOS 30**, with **Password:**, **OK** and **Cancel**. Type your password only if you just told Claude to go, the label says **AresOS owner tools** and names the update you agreed to, and its 8 characters match line 1 of your phone bookmark, `github.com/Ares-Empire/AresOS/blob/main/docs/OWNER-TOOLS.md`. Check that the page says `main`. Open it from your own bookmark. If anything differs, press **Cancel**. An unanswered window closes after 10 minutes. The update never started. If the window is still there after that, press **Cancel**. Your password gives the program administrator access. The label cannot verify the command. Use the stick route if you prefer to type the checked lines yourself.
  4. Keep using the laptop. Claude tells you as the tools are installed, the system is checked, and the release is verified and prepared. If a step stops, Claude shows you the exact STOP. Leave the laptop on while Claude looks at the cause.
  5. When the update is ready, Claude asks “AresOS 30 is ready. Restart now?” That question is your record that the update was ready. Save any open documents. Say yes to restart, or say **later** and restart from the menu when ready. On release 29 and later, AresOS handles saving and closing the Minecraft home during a normal restart. There is no password window for the restart. If the restart hangs, use the [10-minute rule](INSTALL-REFERENCE.md#hung-shutdown-or-restart).
  6. At power-on press **F12** (or **Fn+F12**) → **Bazzite**. Leave GRUB alone. If Windows opens, use a normal restart and pick **Bazzite**.
  7. The new release checks itself on its first start. Give it a few minutes. Open Claude and say “check the update”. Claude reads the result and tells you what happened. It can do that without a password. For anything unusual, use [Failed or bad update](EMERGENCY.md#failed-or-bad-update).

  While the item is open, treat the update as unconfirmed. **Claude closes the phone item only when the reader says confirmed, you have seen a failure, or you pressed Cancel in the update window.** Silence leaves it open.

#### For Claude

- **Before the go.** Read the installed releases and name the one that will be removed, if any. Review the [current gate](INSTALL-STATUS.md#current-gates), the announcement, the saved installation proof, and the registry token's expiry date. If a new token is needed, the owner uses the console login in the stage box below. That login needs the announced tools: with older ones it stops, so install them first with **tools-routine** on its own go. Read any earlier attempt's result before a new go, when no owner command is running. If the first-start check (`aresos-after-update.service`) is queued or running, wait for it to finish before starting a new go. Keep other Claude sessions from running owner commands during the update.
- **Copy the Chrome profile before AresOS 30.** It brings Chrome 158, and Chrome 157 on AresOS 29 may not read everything in a profile that 158 has used. Ask the owner to close Chrome, check that it is closed, and copy `~/.config/google-chrome` to `~/.config/google-chrome.before-30`. After a return to AresOS 29, with Chrome closed, move the newer folder aside and put the copy in its place. Before Chrome opens on AresOS 30 again, with Chrome closed, put the newer folder back and keep the other one. Each holds what was done in Chrome while its release ran. Tell the owner what each one has, and delete neither until the owner agrees.
- **Source and phone item.** Bring the checkout to the announced commit by fast-forward only. Keep other sessions' work. Take **tools-folder**, **update-routine** and **export-routine** from that commit's `os/owner-tools/commands.json` using `git show <commit>:os/owner-tools/commands.json`. Use the full announced hash for the folder line. It checks the commit against origin/main, the checkout and this guide's fingerprint. On the owner's go, post the single phone item with `board ask` under `aresos` before the window opens. Keep the restart question in chat. Leave a note for the next Claude session with the announcement, digest, log and open item.
- **Use `board done` to close the phone item only on reader exit 0, after the owner has seen a failure, or after the owner has pressed Cancel in the update window.** Ignore the board's reminder to close this item after answering.
- **Log the whole run.** Create `~/.local/state/aresos` first. Use `~/.local/state/aresos/update-30.log` with the announced number. Keep the log private. Save any earlier attempt's log before starting a new one. From the start, redirect stdout and stderr to the file in the calling shell, without a pipe to Claude. Run the folder line as the desktop user. Require `SHA256SUMS: OK` before the window line. A `STOP tools folder` opens no window and needs no export.
- **Read the password result.** Cancel and an unanswered window both give `sudo: no password was provided` and exit 1. Ask the owner whether they pressed Cancel if you need to tell the two cases apart. After 10 minutes with no answer, stop only the password helper you opened, with the matching label. If the owner already answered or you cannot identify that one helper, leave the processes alone and wait for the result. A wrong password prints `Sorry, try again.` and the same window comes back if attempts remain. If all attempts fail, sudo exits without running the script. Ask for a new go before opening another update window.
- **Decide readiness from this attempt's log.** Report `PASS install`, `PASS check` and the update result as they arrive. Once the line ends, read the whole result. Use readiness from this boot only. For a new staging, the last PASS marker must be `PASS update` (or `PASS update again` for Help's repeat), with the announced release staged and its saved title. Check for `Signed exact release staged …` or `Interrupted update recorded: …`. The output can have title and diagnostics lines after the PASS. If it says `… already starts next; nothing changed` and `It runs now`, report that it already runs. There is no restart to ask for.
- **If the log ends early.** First look for the whole line still running. Check for a `sudo` process with **AresOS owner tools** in its label, its password window, or an `owner.py` process. Wait while any of them runs, then read the log again. A finished caller's log with neither a final update PASS nor a STOP, after ruling out a password refusal, means the line was cut. Then, on the owner's go, use **check-routine** to learn what is staged. If the installed commit has no such line, get Help for the console check. If the check shows the announced release staged, save its title. On a new go, run the update line again.
- **If the log shows a STOP.** For any STOP, copy every STOP line exactly. After a rerun, a STOP that says `waits for the restart: restart first` means ready only in this boot, when it names this update and the saved title shows the announced release staged. Read the cause before asking. A recovery check explains what happened. It cannot replace either readiness signal. For any other STOP, do not ask for a restart. Use only **export-routine** on a separate go while Help looks at the cause.
- **Ask to restart once staging is ready.** Repeat the removal and the saved title's lines about what runs, what starts next and the expected boot menu. Save the lines in chat and with `board leave aresos`. Keep private records out of the notes. Split the lines across notes if needed to fit 400 characters per note. Ask “AresOS … is ready. Restart now?” with the announced number.
- **Make the normal restart after yes.** Check again as the desktop user that the update line and any owner command have finished, no other Claude session is in the middle of work, and `lsblk -o LABEL` shows no ARESTOOLS. Then run `/usr/bin/systemctl --no-ask-password reboot` as the desktop user. If it refuses, tell the owner what blocked it. The owner can restart from the menu after it is resolved. At power-on, choose **F12** (or **Fn+F12**) → **Bazzite** and leave GRUB alone.
- **Read the result only when no owner command is running.** After the restart, run no `rpm-ostree`, `bootc` or `ostree` command until the new release's own check has finished: that check stops when it meets one. The reader is safe at any time. Run `python3 os/owner-tools/result.py <announced-digest>` as the desktop user, from the checked checkout with `os/config/usr/libexec/aresos-after-update` present. For AresOS 30, pass `sha256:c0a7b4fbc2eceb3654880f70877f79b58e65f93f582e3404c92f23b6ca14cd22`. Use the answer and its reason together. Exit 0 means `confirmed`. Exit 10 means `runs, but the finish reported an error`. Exit 11 means `under way, or waiting for the restart`. Exit 12 means `did not finish`. Exit 13 means `stopped before any change`. Exit 14 means `not confirmed yet`. If preparation stopped before writing a new outcome, the reader can still report an earlier attempt. Use the current log for that STOP. In particular, exit 11 can describe a change still under way. Report confirmation only on exit 0, when the running release and matching outcome and health pass agree. If Windows is running, follow the phone item to get back to Linux before reading.
- **If the earlier release started.** When the current update's result says `not confirmed yet` with the reason `the announced release is installed but the earlier release is running`, tell the owner the new release is already installed. Ask for a normal restart and wait for yes. This restart needs no readiness signal. Follow the normal restart rule above, then read the result after the new start. For other answers, use the result to explain what happened. Only the update log can establish readiness to finish staging.
- **Find the reason and get Help.** If the reader says `health.json reports stop`, tell the owner the check stopped. Its STOP text is in `lines` in `/var/lib/aresos-change/health.json` for this change. A shutdown finish error is in `finish` in `/var/lib/aresos-change/outcome.json`. Read it even if the answer is `not confirmed yet` or `did not finish`. If the new release is running and health is missing, give the automatic check up to 15 minutes after start. If it is done or has timed out, Help can ask for **check-routine** on the owner's go. Its PASS cannot stand in for the reader's confirmation. If health says `not-yet`, or `stop` with a cause that is gone, and AresOS 30 works normally, the check needs one more start. It runs once per start. On the owner's yes, make a normal restart, **F12** → **Bazzite**, let the Minecraft home open by itself, and read again. Release 29 has no automatic check after a failed update or a return. Read the result there without a password. Ask before a full check.
- **Get approval for a repeat.** Update [Help](INSTALL-REFERENCE.md#help) is the AresOS maintainer session (`linux-aresos`). Give it the current log and `/var/lib/aresos-change/outcome.json`. Say if the outcome file is missing. A failed attempt after a restart needs Help's approval for each repeat. The session that ran the update cannot approve its own repeat. If that session is `linux-aresos`, tell the owner the cause in plain words and ask the owner to approve the repeat. The owner's yes is the approval.
- **Use the installed tools for recovery.** Take **check-routine** and **update-again-routine** from the commit whose tools are actually installed, from that commit's `os/owner-tools/commands.json`. Use the full `manifest SHA256` from the last successful tools install in the log to match the installed bundle to its commit, or use the session note that records the installed commit and fingerprint. Record that pair in the session note after a successful install. If neither source identifies the installed commit, ask Help. The installed tools directory needs administrator access. The installed bundle must target the same announced release. Use the repeat line on a new go, with the same phone item if it is still open, or post the phone item again before the repeat window. Its window says **AresOS owner tools 0d02eb40: repeat the update to AresOS 30** in this example. The check window says **AresOS owner tools 0d02eb40: check the system**. The same password rule applies. A clean stop before a change can be tried on a new go once its cause is resolved. An interrupted update in the same start can need Help at the console.

**Folder line (before the window)**

```bash
/usr/bin/bash -c 'set -euo pipefail
export PATH=/usr/bin:/bin
trap "echo STOP tools folder: refused, nothing was installed" ERR
c=${1:-}; [[ $c =~ ^[0-9a-f]{40}$ ]] || { echo "STOP tools folder: give the full commit hash"; exit 1; }
cd /var/home/ares/AresOS
git fetch --quiet origin +refs/heads/main:refs/remotes/origin/main
git merge-base --is-ancestor "$c" refs/remotes/origin/main || { echo "STOP tools folder: $c is not on origin/main"; exit 1; }
git diff --quiet "$c" -- os/owner-tools || { echo "STOP tools folder: this checkout differs from $c in os/owner-tools"; exit 1; }
[[ $(git show "$c":os/owner-tools/payload/SHA256SUMS | sha256sum) == "0d02eb40a2be3e3b735514e507fb105d971086a3e694ab2428bf85cfdca139b9  -" ]] || { echo "STOP tools folder: $c holds other tools than 0d02eb40"; exit 1; }
rm -rf /var/home/ares/ares-tools; mkdir /var/home/ares/ares-tools
git archive "$c":os/owner-tools/payload | tar -x -C /var/home/ares/ares-tools
cd /var/home/ares/ares-tools; echo "0d02eb40a2be3e3b735514e507fb105d971086a3e694ab2428bf85cfdca139b9  SHA256SUMS" | sha256sum -c --strict' tools-folder
```

**Update line**

```bash
SUDO_ASKPASS=/usr/bin/ksshaskpass SSH_ASKPASS_PROMPT= /usr/bin/sudo -k -A -p 'AresOS owner tools 0d02eb40: update to AresOS 30' /usr/bin/bash -c 'set -euo pipefail
export PATH=/usr/sbin:/usr/bin:/sbin:/bin; umask 077
trap "echo STOP bootstrap: verification or install refused" ERR
p=$(mktemp -d /run/ares-bootstrap.XXXXXX)
cd "$p"; cp -R --no-preserve=mode,ownership /var/home/ares/ares-tools .; test ! -L ares-tools; cd ares-tools
test -z "$(find . ! -type d ! -type f -print -quit)"
echo "0d02eb40a2be3e3b735514e507fb105d971086a3e694ab2428bf85cfdca139b9  SHA256SUMS" | sha256sum -c --strict
cmp -s \
  <(find . -type f -printf "%P\n" | sort) \
  <({ cut -c67- SHA256SUMS; echo SHA256SUMS; } | sort)
sha256sum -c --strict SHA256SUMS
bash ./at install
t=/var/lib/ares/tools-0d02eb40a2be3e3b735514e507fb105d971086a3e694ab2428bf85cfdca139b9/at
trap "test -x \"\$t\" || echo STOP: These tools are not the installed entry; echo STOP after install: check refused, no update was begun" ERR
"$t" check
trap "test -x \"\$t\" || echo STOP: These tools are not the installed entry; echo STOP in update: read the line above" ERR
"$t" update'
```

**Help's repeat line**

```bash
SUDO_ASKPASS=/usr/bin/ksshaskpass SSH_ASKPASS_PROMPT= /usr/bin/sudo -k -A -p 'AresOS owner tools 0d02eb40: repeat the update to AresOS 30' /usr/bin/bash -c 'set -euo pipefail
t=/var/lib/ares/tools-0d02eb40a2be3e3b735514e507fb105d971086a3e694ab2428bf85cfdca139b9/at
trap "test -x \"\$t\" || echo STOP: These tools are not the installed entry; echo STOP after install: check refused, no update was begun" ERR
"$t" check
trap "test -x \"\$t\" || echo STOP: These tools are not the installed entry; echo STOP in update: read the line above" ERR
"$t" update again'
```

**Check line**

```bash
SUDO_ASKPASS=/usr/bin/ksshaskpass SSH_ASKPASS_PROMPT= /usr/bin/sudo -k -A -p 'AresOS owner tools 0d02eb40: check the system' /usr/bin/bash -c 'set -euo pipefail
t=/var/lib/ares/tools-0d02eb40a2be3e3b735514e507fb105d971086a3e694ab2428bf85cfdca139b9/at
trap "test -x \"\$t\" || echo STOP: These tools are not the installed entry; echo STOP in check: read the STOP above" ERR
"$t" check'
```

**Export line**

The window says **AresOS owner tools 0d02eb40: export the records**. Use the [routine STOP card](EMERGENCY.md#a-routine-tools-command-stopped) for what to keep and when to unplug.

```bash
SUDO_ASKPASS=/usr/bin/ksshaskpass SSH_ASKPASS_PROMPT= /usr/bin/sudo -k -A -p 'AresOS owner tools 0d02eb40: export the records' /usr/bin/bash -c '/var/lib/ares/at export'
```

**New tools from Claude's terminal**. For a tools-only announcement on release 27 or later, use the same verified folder line. On earlier releases, use the stick route. Get the owner's go for **tools-routine** from the announced commit. The window says **AresOS owner tools 0d02eb40: install these tools, then check and title**. Use the same password rule. Require `PASS install`, `PASS check` and `PASS title`. Save the new title. Earlier titles are INVALID. Put the title's boot choices on the board without private records. [Return to step 8](#8-everyday-boot-and-recovery).

```bash
SUDO_ASKPASS=/usr/bin/ksshaskpass SSH_ASKPASS_PROMPT= /usr/bin/sudo -k -A -p 'AresOS owner tools 0d02eb40: install these tools, then check and title' /usr/bin/bash -c 'set -euo pipefail
export PATH=/usr/sbin:/usr/bin:/sbin:/bin; umask 077
trap "echo STOP bootstrap: verification or install refused" ERR
p=$(mktemp -d /run/ares-bootstrap.XXXXXX)
cd "$p"; cp -R --no-preserve=mode,ownership /var/home/ares/ares-tools .; test ! -L ares-tools; cd ares-tools
test -z "$(find . ! -type d ! -type f -print -quit)"
echo "0d02eb40a2be3e3b735514e507fb105d971086a3e694ab2428bf85cfdca139b9  SHA256SUMS" | sha256sum -c --strict
cmp -s \
  <(find . -type f -printf "%P\n" | sort) \
  <({ cut -c67- SHA256SUMS; echo SHA256SUMS; } | sort)
sha256sum -c --strict SHA256SUMS
bash ./at install
trap "echo STOP after install: check or title refused" ERR
/var/lib/ares/at check
/var/lib/ares/at title'
```

#### Update without Claude

Use these boxes if Claude is unavailable, you prefer the stick, or the announcement calls for the console route. If the current tools are already installed, [enter tty3 and become administrator](INSTALL-REFERENCE.md#console) and start at **Stage the new release**. For new tools, start at **Windows side**. Use the [failed-update card](EMERGENCY.md#failed-or-bad-update) if you are recovering an earlier attempt.

- [ ] **Windows side** (new tools on the stick). Before restarting from release 28 to reach Windows, [save and close the Minecraft home](#save-the-minecraft-home-before-restarting). The maintainer runs it in PowerShell 7 in the reviewed repository at the announced commit, only ARESTOOLS connected; replace `T` with its actual D–Z letter, never C:. The first line keeps the old bundle under a dated name (skip it on a stick without `ares-tools`):

```powershell
Rename-Item -LiteralPath T:\ares-tools -NewName ('ares-tools-replaced-' + (Get-Date -Format yyyyMMdd-HHmm))
Import-Module ./docs/install-tools/OwnerTools.psm1 -Force
Copy-AresOwnerTools -Source ./os/owner-tools/payload -DriveLetter T
```

Require `PASS tools manifest SHA256 0d02eb40a2be3e3b735514e507fb105d971086a3e694ab2428bf85cfdca139b9` and `PASS ARESTOOLS ready; safely eject and unplug before shutdown/restart or record B.` Safely eject and unplug. Another fingerprint or any STOP → **STOP → [Help](INSTALL-REFERENCE.md#help)**; Return to this update route after resolution.

- [ ] **AresOS, tools first:** all sticks absent, **F12** (or **Fn+F12**) → **Bazzite** → AresOS desktop. [Enter tty3 and become administrator](INSTALL-REFERENCE.md#console), then Return to this update route, keeping that session open. Only now insert ARESTOOLS. Type this entire 13-line block exactly, as in step 4; compare **line 8** with this guide before Enter:

```bash
sudo bash -c 'set -euo pipefail
export PATH=/usr/sbin:/usr/bin:/sbin:/bin; umask 077
trap "echo STOP bootstrap: verification or install refused" ERR
p=$(mktemp -d /run/ares-bootstrap.XXXXXX); mkdir "$p/m"
mount -o ro,nodev,nosuid,noexec LABEL=ARESTOOLS "$p/m"; trap "umount $p/m" EXIT
cd "$p"; cp -R --no-preserve=mode,ownership m/ares-tools .; test ! -L ares-tools; cd ares-tools
test -z "$(find . ! -type d ! -type f -print -quit)"
echo "0d02eb40a2be3e3b735514e507fb105d971086a3e694ab2428bf85cfdca139b9  SHA256SUMS" | sha256sum -c --strict
cmp -s \
  <(find . -type f -printf "%P\n" | sort) \
  <({ cut -c67- SHA256SUMS; echo SHA256SUMS; } | sort)
sha256sum -c --strict SHA256SUMS
bash ./at install'
```

Require `SHA256SUMS: OK`, every listed file's OK and `PASS install` with **Tools updated from version** and **manifest SHA256 …** with the same fingerprint (a repeat says **Tools already installed; nothing changed**). It asks no serials, keeps every record, keeps the replaced tools privately and refuses older tools (a downgrade) with nothing changed. Keep every other console idle: it STOPs while anything uses the installed tools, and for a moment the owner commands are unavailable; a STOP always leaves working tools in place. Any STOP → [A tools command stopped](EMERGENCY.md#a-tools-command-stopped); Return to this update route only after Help.

- [ ] **Tools only** (the announcement brings new tools and no new release): finish in the same tty3 root session. For older tools, see [when to open Terminal](INSTALL-REFERENCE.md#terminal-for-at-check). If release 27 stops at the keymap check, [recover this boot](INSTALL-REFERENCE.md#release-27-console-keys) before running title:

```bash
sudo /var/lib/ares/at check
sudo /var/lib/ares/at title
```

Require `PASS check` and `PASS title`. The title's first line names what runs and what starts next, normally **newer AresOS … runs and starts next**; its line **Boot menu at the next start:** names each boot-menu row by its number `(ostree:N)` and its system. Save that title; older titles are INVALID. The block has already unmounted ARESTOOLS: unplug it. Nothing else changes: no stage, no restart. **Record:** the fingerprint and both PASS lines; then [Return to step 8](#8-everyday-boot-and-recovery). A STOP → [A tools command stopped](EMERGENCY.md#a-tools-command-stopped). For a new release, go on with the next box instead.

- [ ] **Stage the new release:** only on the AresOS that runs and starts next (its title says **… runs and starts next**).

```bash
sudo /var/lib/ares/at update
```

Require `PASS update` and **Signed exact release staged** with the announced release. Check **Running release stays as rollback** and **pin yes; transaction idle**. If the interrupted update had already staged the release, expect **Interrupted update recorded:** with the announced release instead. Both staging results go to the title and export box.

If there are two installed AresOS releases, look for **… is removed when the update finishes at shutdown**. This is the AresOS you did not boot. If you started on the older one, also look for **The new release starts with this system's settings (Wi-Fi, passwords, layout), not …'s**. Your home files stay.

- **… already starts next; nothing changed**, with **It runs now** and `PASS update`. The announced release is already running. Save the current title and return to step 8 after [checking this boot](#run-at-check). Skip the staged boxes.
- **Update installs a new release only from a running AresOS that starts next** or **The release of these tools is installed already**. If a stick is attached, export and unplug it. Use the last box, **Forward again, or back from plain Bazzite**. Come back to stage only if the announced release still needs installing.
- If the STOP contains **was stopped safely**, the deployment list stayed as it was. Resolve the cause before trying later. If it says **interrupted before its result was recorded; do not reboot**, get Help before continuing at the console. If it says **Help decides a repeat; nothing was changed**, get Help before repeating.
- If it STOPs with `Registry login missing, expired or unreachable`: make a new **read:packages-only** token as in step 6. Save its note and expiry privately.

```bash
sudo /var/lib/ares/at login
```

Look for **GitHub username:**. Enter your GitHub username. Look for **Read-only token (hidden):**. Enter the token. Require `PASS login` and **Private registry login succeeded; token excluded from diagnostics** before retrying the same stage command once. Read its result from the start of the stage box. Any other STOP → **STOP → [Help](INSTALL-REFERENCE.md#help)**. Keep the session open.

- [ ] **Title and export:**

```bash
sudo /var/lib/ares/at title
sudo /var/lib/ares/at export
```

Require `PASS title` and `PASS export`. Then look for the line that matches your route:

  - **With ARESTOOLS:** `SAFE TO REMOVE ARESTOOLS; unplug before every shutdown/restart`. Unplug the stick.
  - **Without ARESTOOLS:** `Tools stick absent: records copied to /run/ares-records with SHA256 readback`. A restart deletes this local copy.

Save the new title off the laptop as **provisional**, with its state and time. Every older title is INVALID. Save the **Boot menu after the update finishes at shutdown (expected):** line too. Then go to the restart box.

- [ ] **Restart into the new release:** on release 28, [save and close the Minecraft home](#save-the-minecraft-home-before-restarting) first.

```bash
sudo /var/lib/ares/at reboot
```

Require `PASS reboot` / `Reboot requested; Windows stays default; F12 then Linux for one Linux start` (screen may disappear). The update finishes during shutdown: a hang uses the [10-minute rule](INSTALL-REFERENCE.md#hung-shutdown-or-restart), never an immediate power hold. At power-on **F12** (or **Fn+F12**) → **Bazzite**. Leave GRUB alone. If the new AresOS fails to start, or the old one or stock returns, use [Failed or bad update](EMERGENCY.md#failed-or-bad-update). Never repeat the update without Help.

#### Check the update at the console

- [ ] **Check:** if you already have this boot's passing check, use it. Otherwise [run the boot check](#run-at-check) on whichever Linux system started. If AresOS 30 started, first give its own check up to 15 minutes after the start. Keep the whole result and read it after `PASS check`. If it STOPs, get [Help](INSTALL-REFERENCE.md#help).

  - **Update to … confirmed after the restart**. If AresOS 30's own check was first, the console says **Last change: update to …: confirmed** instead. That counts the same when it names the new release. Check **newer AresOS … runs and starts next** and the **Boot menu at the next start:** line for the new release, the prior AresOS and plain Bazzite. Require **pin yes; transaction idle**. [Save the checked title and records](#save-the-checked-title-and-records).
  - **Update to … was not applied: the deployments are as before it, and nothing is waiting**. Do **not** run previous (it would go one release further back). Keep the check result. If it says **this start was not the default**, save the title, export and unplug ARESTOOLS if attached, and use the restart box above. Check again. If the AresOS from before the update now runs and starts next, stay there. Get [Help](INSTALL-REFERENCE.md#help) before repeating. Tools version 8 can repeat the ending in **Last change:**.
  - **Update to … is in place and has not started yet**, with **this start was not the default**. If you still want to try the new release, save the checked title. [Save and close Minecraft](#save-the-minecraft-home-before-restarting) if on release 28. Unplug the stick after export if attached. Run `sudo /var/lib/ares/at reboot`. Expect `PASS reboot` and `Reboot requested; Windows stays default; F12 then Linux for one Linux start`. Press **F12** (or **Fn+F12**) → **Bazzite**, then leave GRUB alone. Check again. To go back instead, [return to the older AresOS](#return-to-the-older-aresos).
  - **Update to … is not finished until the restart**. You are still in the boot that staged the update. Finish the title, export and restart boxes above.
  - **Update to …: confirmed-with-finish-error**. The update runs. Get [Help](INSTALL-REFERENCE.md#help) about the finish error.
  - A STOP containing **did not finish as recorded** or **interrupted before its result was recorded**, or any other STOP → [Help](INSTALL-REFERENCE.md#help). Keep the result. Wait for Help before trying again. For any other result, see [Failed or bad update](EMERGENCY.md#failed-or-bad-update).

- [ ] **Administrator password, once:** on the first update to a release whose announcement says `ares` is an administrator, set its password in this root session with `sudo passwd ares`. Type a long, unique passphrase twice yourself, by the every-install rule: only **lowercase a–x and top-row digits 0–9**, so it types the same in German, US International and US. Require the line ending **updated successfully**. Never photograph, record or send it; keep it private. Then in foot as `ares`, run `sudo -v` and require that password to be accepted.

- [ ] **If the new release misbehaves** but starts, [run the boot check](#run-at-check) first. Require `PASS check`. Use **previous** if the result shows **Update to … confirmed after the restart** or **Last change: update to …: confirmed** for this release. On a later day, require that confirmation in your saved record and **newer AresOS … runs and starts next** in the check. If the check says **was not applied** or the release is uncertain, use the [failed-update card](EMERGENCY.md#failed-or-bad-update) with this result. To go back, [return to the older AresOS](#return-to-the-older-aresos).

- [ ] **Forward again, or back from plain Bazzite** (no new release). Use this after **previous**, from plain Bazzite, or from any system GRUB started. Enter [tty3 as ares-recovery → sudo -i](INSTALL-REFERENCE.md#console). Use installer German on plain Bazzite. This box runs **forward**. It selects the newest installed AresOS without a stick, login or network.

```bash
sudo /var/lib/ares/at forward
sudo /var/lib/ares/at title
```

Require `PASS forward` and `PASS title`. Save the title. Export and unplug ARESTOOLS if attached. Older titles are INVALID.

  - **Newest installed AresOS starts next**. If the title says **… runs and now starts next; no restart is waiting**, check this boot. If it says **… starts next, after the restart**, [save and close the Minecraft home](#save-the-minecraft-home-before-restarting) on release 28 before `sudo /var/lib/ares/at reboot`. Expect `PASS reboot` and `Reboot requested; Windows stays default; F12 then Linux for one Linux start`. Press **F12** (or **Fn+F12**) → **Bazzite**, then leave GRUB alone. [Run the boot check](#run-at-check). Require `PASS check` with **Forward to … confirmed after the restart** after a restart, or **Last change: forward to …: confirmed** if AresOS 30's own check was first. On the same boot require `PASS check` with **… runs and now starts next; no restart is waiting**.
  - **… already starts next; nothing changed**. With **It runs now**, check this boot. With **It does not run yet: it starts at the next restart**, restart as above. Require `PASS check` with the newest AresOS running and starting next. This command wrote no new confirmation.

  [Save the checked title and records](#save-the-checked-title-and-records).

From plain Bazzite, choose [return to the older AresOS](#return-to-the-older-aresos) if you want the older release. Any STOP → [A tools command stopped](EMERGENCY.md#a-tools-command-stopped). Return to this update route after Help.

**Record:** tools fingerprint, every PASS line, staged and booted release, titles with times, whether the password was set (never the password). **STOP → go to [Help](INSTALL-REFERENCE.md#help)**; Return to this update route after resolution. When the check passes, [Return to step 8](#8-everyday-boot-and-recovery).

### Return to the older AresOS

To go back after a bad update, use the reader's confirmation on the [failed-update card](EMERGENCY.md#failed-or-bad-update) or a passing console check in the update route. You can also use this procedure from plain Bazzite to start the older of two installed AresOS releases. In [tty3 as ares-recovery → sudo -i](INSTALL-REFERENCE.md#console):

```bash
sudo /var/lib/ares/at previous
sudo /var/lib/ares/at title
```

Require `PASS previous` and `PASS title`. Save the title. Older titles are INVALID.

- **Previous AresOS queued for the next start**. If the title says **… runs and now starts next; no restart is waiting**, check this boot. If it says **… runs; older AresOS … starts next, after the restart**, restart as below.
- **… already starts next; nothing changed**. With **It runs now**, check this boot. With **It does not run yet: it starts at the next restart**, restart as below. This command wrote no new confirmation.

If restarting, unplug ARESTOOLS after export if attached. On release 28, [save and close the Minecraft home](#save-the-minecraft-home-before-restarting). Run `sudo /var/lib/ares/at reboot`. Expect `PASS reboot` and `Reboot requested; Windows stays default; F12 then Linux for one Linux start`. Press **F12** (or **Fn+F12**) → **Bazzite**, then leave GRUB alone.

After updating to AresOS 30, the older AresOS is release 29. The older AresOS opens the Minecraft desktop with your home files. After going back to AresOS 29, leave Chrome closed until Claude puts back the copy from before the update or AresOS 30 runs again. Your profile is safe if you leave its files in place. If you go forward to AresOS 30 later, ask Claude about the two Chrome folders before you open Chrome.

[Run the boot check](#run-at-check). For the exact German keymap STOP on release 27, [recover this boot](INSTALL-REFERENCE.md#release-27-console-keys), then continue here. Require `PASS check` before acting on any result.

- After a queued return and a restart, require **Return to … confirmed after the restart** and **older AresOS … runs and starts next**.
- After a selection that made the running older AresOS first, require **older AresOS … runs and now starts next; no restart is waiting**.
- If **previous** changed nothing, require the older AresOS running and starting next. It may confirm an earlier selection.

[Save the checked title and records](#save-the-checked-title-and-records). Tell the maintainer. To go **forward again**, use the last box of the [update route](#update-aresos-to-a-new-release). If the older release misbehaves too, [roll back to plain Bazzite](INSTALL-PROCEDURES.md#rollback-from-running-aresos). Any STOP → [Help](INSTALL-REFERENCE.md#help). If Linux will not start, **F12** → **Windows Boot Manager** → Help.

### Run at check

With older tools on release 28 or 29, [open Terminal for the check](INSTALL-REFERENCE.md#terminal-for-at-check). Then enter [tty3 as ares-recovery → sudo -i](INSTALL-REFERENCE.md#console):

```bash
sudo /var/lib/ares/at check
```

Save the whole result, including any **was not applied** line. Require `PASS check` before acting on a deployment result. If release 27 shows **STOP: Loaded console keys differ from system layout; get help**, [recover the console keys on this boot](INSTALL-REFERENCE.md#release-27-console-keys), then check again. Keep the first result too. Other STOPs or unexpected releases → [A tools command stopped](EMERGENCY.md#a-tools-command-stopped). Return to the route that sent you here to read its expected result.

### Save the checked title and records

After `PASS check` and the result expected for your route, run these one at a time:

```bash
sudo /var/lib/ares/at title
sudo /var/lib/ares/at records
```

Require `PASS title` and `PASS records`. Keep the confirmation from the check. Tools version 8 can repeat the ending in **Last change:**. Save the refreshed title off the laptop. The provisional title is INVALID. For the release 28 route with older tools, prove console and terminal typing of `yz-/!ü` and fresh password sudo as in [step 7](#7-check-the-first-aresos-session). Keep the physical typing proof for a first install or a layout change. Any STOP → [Help](INSTALL-REFERENCE.md#help). Return to your route.

## 9. Retire access and return to Windows

**Required on permanent abandonment**, whether Crucial stays installed, is removed or erased, including when Linux cannot boot:

- [ ] In Windows or on your phone, sign in to GitHub → profile picture → **Settings → Developer settings → Personal access tokens → Tokens (classic)** → **Delete** to the right of the dedicated installation token (identify by the private note/expiry). Complete GitHub's confirmation if shown. Require that token to disappear from the list. Labels checked **2026-10-26** in [GitHub's current documentation](https://docs.github.com/en/authentication/keeping-your-account-and-data-secure/managing-your-personal-access-tokens#deleting-a-personal-access-token). Revoke the installation token even if the SSD is inaccessible. If no token was ever issued/used, record that instead; uncertainty → help.
- [ ] Record **revoked**, date/time and token note, never the secret. Local deletion is optional; this route uses no deletion command. Partition clearing/removal does not retire credentials.
- [ ] **Owner revocation check:** the [physical retirement gate](INSTALL-STATUS.md#current-gates) requires fresh authentication/private pull with the retired disposable token to fail, while retained deployments still boot offline. The existing login helper requires prepared stock; it cannot cover broken Linux or an already-switched machine. Have the maintainer supervise that gate on disposable credentials; do not return to authentication/switching here or claim list disappearance proves the negative test.
- [ ] Default undo leaves Crucial installed. If restarting from release 28, [save and close Minecraft](#save-the-minecraft-home-before-restarting) first. Direct **F12** (or **Fn+F12**) → Windows, both USBs absent → [record B](INSTALL-RECORD.md#b-compare-windows-after-each-stage) **before-undo**. Require original Micron EFI/Microsoft target. **Return to step 9** here. Windows first via step 8's setup path, restart without keys/USB → require Windows → repeat B **after-undo**. Copy records off-device; leave Linux updaters paused. No case opening/erase needed.

**Record:** revocation/no-token result, outstanding supervised test if not performed, before/after-undo PASS and unattended boot. **STOP → go to [Help](INSTALL-REFERENCE.md#help)** if GitHub retirement or Windows proof fails; return to step 9 after resolution, remove/erase nothing. If explicitly choosing physical removal/reuse later, complete the [separate procedure](INSTALL-PROCEDURES.md#optional-removal-or-erasure), then **Return to step 9** to confirm Windows again. New installation trial: [Return to step 1](#1-backups-recovery-and-windows-preparation).
