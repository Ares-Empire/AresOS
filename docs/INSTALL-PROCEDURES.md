# Later owner procedures

These are separate from initial installation. Use the [current gate/status table](INSTALL-STATUS.md#current-gates); no physical action is released by this page. Keep the private record and the step number you came from. Any missing check → **STOP → [Help](INSTALL-REFERENCE.md#help)**. Nothing here authorizes authentication/switching; that always returns through [step 5](INSTALL.md#5-prove-windows-and-corrected-stock).

## Later layout

Backup Bazzite keeps the installer’s **German** layout. AresOS's later settings affect only its own deployment, not stock. Record old and proven new profiles before invoking finish. **Begin and revert change only the running console map. Only finish persists the console/greeter setting.** Begin and revert leave the last confirmed layout saved. On release 27, the [console keymap STOP](INSTALL-REFERENCE.md#release-27-console-keys) can occur after a restart. An interrupted finish may already have persisted the proven new console map; use [abandoned-trial recovery](#abandoned-layout-trial), not an assumed old map. Qualification 21 includes a reset during a pending begin trial; direct US-to-stock rollback remains outside the stated runtime scope (see status table). **Each installed system keeps its own layout** (its own `/etc`): after an update a trial changes only the AresOS it runs on, never the other AresOS or plain Bazzite. With the current tools a trial begins on a running AresOS that starts next. On plain Bazzite it refuses with nothing changed (**Plain Bazzite keeps the installer's German layout: no layout trial here**); on an AresOS that does not start next it refuses and names forward or previous first. With the tools from before package 22c, a trial after an update STOPs with **Expected exact stock/AresOS pair**: install the current tools first ([update route](INSTALL.md#update-aresos-to-a-new-release)), or get [Help](INSTALL-REFERENCE.md#help).

Use the [console entry/exit reference](INSTALL-REFERENCE.md#console). **Return to this procedure** after entry. Keep the original **tty3 ares-recovery → sudo -i** session **OPEN** throughout; do not reboot or change the password to bypass failed typing. The unchanged password, made only of lowercase a–x and top-row digits 0–9, stays typeable in German, US International and plain US. The public `yz-/!ü` proof exercises the layout difference. In AresOS, begin US International:

```bash
sudo /var/lib/ares/at layout begin us-intl
```

Require `PASS layout begin us-intl` and **Console-only trial; system/greeter layout stays finished until layout finish**. Go to **Ctrl+Alt+F4 (Ctrl = Strg)** or **Ctrl+Alt+Fn+F4 (Ctrl = Strg)** → expect **login:** → fresh `ares-recovery` password login in US International. No inherited login/sudo cache:

```bash
sudo -k; sudo /var/lib/ares/at layout proof
```

Enter the unchanged password for sudo. Look for **Physically type yz-/!ü then Return:**. Type the text and press Enter (**AltGr+y** for ü in US International). Require `PASS layout proof` and **Fresh second-console login and physical typing passed**. Exit tty4 entirely to **login:**; return **Ctrl+Alt+F3 (Ctrl = Strg)** or **Ctrl+Alt+Fn+F3 (Ctrl = Strg)** to original root session:

```bash
sudo /var/lib/ares/at layout finish
```

Require `PASS layout finish` and **Layout trial completed; fresh login/typing proof saved**. Save the refreshed title. Go to [layout completion](#layout-completion) to check this layout after restart. To select German later, repeat that exact second-console proof/finish sequence starting with:

```bash
sudo /var/lib/ares/at layout begin de
```

Require `PASS layout begin de`, then complete that proof/finish sequence. After finishing your chosen layout, go to [layout completion](#layout-completion).

The plain-US failure/revert trial uses the same session precautions, beginning with:

```bash
sudo /var/lib/ares/at layout begin us
```

Require `PASS layout begin us` before the second-console trial. Do this deliberate failure only in the supervised layout gate: the unchanged password stays typeable, but plain US cannot type the ü in the public `yz-/!ü` proof. Keep the original tty3 root session open; on login/typing failure, use [Layout revert](#layout-revert) below. Reboot must refuse unfinished proof; never test refusal by forcing a restart.

### Layout revert

Any second login/typing error → return to original **open tty3 root session**, then:

```bash
sudo /var/lib/ares/at layout revert
```

Require `PASS layout revert` and **Old console/X11 settings restored; no reboot**; the saved console/greeter setting has stayed unchanged. If begin STOPs with **Layout change failed; old settings restored. Keep this session open; do not reboot**, use this same revert/proof route; retain the first session. After `PASS layout revert`, continue to [fresh-login proof and finish](#layout-recovery-proof). Missing original session → [abandoned-trial recovery](#abandoned-layout-trial); failed restoration → **STOP → [Help](INSTALL-REFERENCE.md#help)**, no restart; password symptom is on the [card](EMERGENCY.md#password-not-accepted).

### Layout recovery proof

**On AresOS after `PASS layout revert`:** keep original tty3 root open. Log tty4 out completely; make a **fresh tty4 ares-recovery password login using the old layout**, then:

```bash
sudo -k; sudo /var/lib/ares/at layout proof
```

Enter the unchanged password for sudo and physically type `yz-/!ü` when prompted; require `PASS layout proof`. Log tty4 out to **login:**. Return to original tty3 root with **Ctrl+Alt+F3 (Ctrl = Strg)** or **Ctrl+Alt+Fn+F3 (Ctrl = Strg)**:

```bash
sudo /var/lib/ares/at layout finish
```

Require `PASS layout finish` and **Layout trial completed; fresh login/typing proof saved**. Save the refreshed title. Only after both PASS results, [continue to layout completion](#layout-completion), then Return to step 8. Any failure → **STOP → [Help](INSTALL-REFERENCE.md#help)** with the original session retained; no restart, stock-proof detour or password change.

### Layout completion

After `PASS layout finish`, run:

```bash
sudo /var/lib/ares/at title
```

Require `PASS title`. Save the title and invalidate earlier titles. Export and unplug ARESTOOLS if attached. On release 28, [save and close the Minecraft home](INSTALL.md#save-the-minecraft-home-before-restarting) before restarting.

```bash
sudo /var/lib/ares/at reboot
```

Expect `PASS reboot` and `Reboot requested; Windows stays default; F12 then Linux for one Linux start`. Press **F12** (or **Fn+F12**) → **Bazzite**, then leave GRUB alone. If release 28 starts, open the [**Terminal** app or recovery terminal](INSTALL-REFERENCE.md#terminal-for-at-check) and keep it open until the PASS lines appear. [Run the boot check](INSTALL.md#run-at-check) with a fresh recovery login. Require `PASS check` and **System console …; X11 … variant …** for the finished layout. Type `yz-/!ü` without executing it in the console and the terminal. Clear it with **Ctrl+U (Ctrl = Strg)**. Prove fresh password sudo with `sudo -k`, then `sudo -v` from the recovery-user prompt.

For the supervised rollback trial, first restore German with the same fresh-second-login proof and finish. Require `PASS layout finish` again. Repeat this section from the title command through the second boot and check. **On release 28, save and close Minecraft again before that second restart.** Require `PASS check` with the German setting before [rollback](#rollback-from-running-aresos). Keep stock German.

**Record:** old/new maps, both fresh password/text proofs, finish/revert result, title and post-boot check. **STOP → [Help](INSTALL-REFERENCE.md#help)**. **Return to step 8:** [everyday use](INSTALL.md#8-everyday-boot-and-recovery).

## Abandoned layout trial

**Already cleared:** if you recorded `PASS layout abandon`, go directly to [abandon completion](#abandon-completion), without another invocation. If you accidentally repeated it and received `No layout trial and no half-written layout to abandon on this system; nothing changed`, that same route applies **only with the prior recorded PASS**. Every other refusal, or no evidence of that PASS, → **STOP → [Help](INSTALL-REFERENCE.md#help)**.

For a still-pending trial, identify the interrupted action and booted OS from your record:

- **Begin/revert interrupted by a restart:** try the **last confirmed layout once**; a failed login → Help. These actions did not persist the trial map.
- **Finish invoked, but no `PASS layout finish`:** the console may already use the recorded, proven new map. Try the last confirmed layout **once**. Only if that login fails, try the proven new layout **once**. Two failed logins → **STOP → [Help](INSTALL-REFERENCE.md#help)**, no third attempt.
- **Retained stock:** use its own installer German; never apply AresOS's new profile to stock.
- **Original session lost without restart:** the running console may still use the trial map. If its current map is uncertain, stop at Help instead of guessing.

This is a **two-failed-login total limit for the incident**, not per tty or restart. Any earlier failures before starting this route, unknown old/new profile, changed/unknown authentication policy or lockout warning → Help before attempting. [Lockout settings and counting precautions](INSTALL-REFERENCE.md#layout-recovery-login-limit). No forced restart, password change or counter-reset command.

Use the bounded route above for a **fresh physical tty3 ares-recovery password login**, following [TTY entry/exit](INSTALL-REFERENCE.md#console) only as far as the login prompt before choosing the map; **Return to this procedure** for the password attempt. Once that login succeeds, run `sudo -i` in that same session using the successful map. If sudo rejects the password, stop at Help without a retry. The old inherited administrator session cannot abandon its own trial. On either AresOS or retained stock, invoke once:

```bash
sudo /var/lib/ares/at layout abandon
```

Require `PASS layout abandon`. For a pending trial, expect **Last finished console layout restored; abandoned trial cleared** and **Last finished persistent layout verified; stock settings preserved**. For a half-written layout alone, expect **This system's half-written layout is restored to the settings before its trial**. Save the refreshed title, state and time. Invalidate old titles. This clears the shared pending trial after identity checks; stock retains its own confirmed setting. If it also says **The trial began on another system and its finish had started**, finish this boot’s checks first. When you are ready to start that AresOS, [save and close the Minecraft home](INSTALL.md#save-the-minecraft-home-before-restarting) if you are on release 28. Boot that AresOS using the saved row and run abandon there once from a fresh recovery login. Expect **This system's half-written layout is restored to the settings before its trial**. Until then layout begin and update refuse on that system and name layout abandon.

### Abandon completion

Enter here after the recorded `PASS layout abandon`, including an already-cleared trial or an accidental repeat's `No layout trial and no half-written layout to abandon on this system; nothing changed` **only after that PASS**. Do not invoke abandon again: the successful command deleted the pending record. No prior PASS or any other refusal → **STOP → [Help](INSTALL-REFERENCE.md#help)**; preserve the screen/session and [export diagnostics](EMERGENCY.md#a-tools-command-stopped), no guessed retry.

**Return by booted OS:** on release 28, open the [**Terminal** app or recovery terminal](INSTALL-REFERENCE.md#terminal-for-at-check) and keep it open until the PASS lines appear. On **AresOS**, [run the boot check](INSTALL.md#run-at-check) and require `PASS check`, prove confirmed-layout password/text typing, then [Return to step 8](INSTALL.md#8-everyday-boot-and-recovery). On **retained stock**, [return to keep-stock](#keep-stock), complete its guarded restart/second stock boot and records, then Return to step 8. Do not go through layout proof/finish for an abandoned trial, or through the initial switch steps. **Record:** booted OS, confirmed map, fresh login, abandon result/title and completion route.

## Recovery menu

A failed **first** switch boot, or a stale/missing title before AresOS has ever started, always means **F12** (or **Fn+F12**) → **Windows → Help**. Do not use the provisional switch title for recovery.

After your own first successful AresOS boot/final-pair check, with the current tools, use the saved title. If restarting from release 28, [save and close the Minecraft home](INSTALL.md#save-the-minecraft-home-before-restarting) first. At power-on: **F12** (or **Fn+F12**) → recorded Linux entry (**Bazzite**) → GRUB. If hidden, **Esc** once, then **↓**. Every row reads **Bazzite (ostree:N)**: two rows before the first update, **three rows after it, which differ only in `(ostree:N)`**. Your latest saved title's line **Boot menu at the next start:** names each row and its system, for example `(ostree:0) newer AresOS …, starts next; (ostree:1) older AresOS …; (ostree:2) plain Bazzite …`. **Take the row the last title named** for the system you want. A wrong choice is harmless: that system starts, `sudo /var/lib/ares/at check` says what runs and what starts next (**… runs; … starts next; this start was not the default**). On release 28 or 29, open the [**Terminal** app or recovery terminal](INSTALL-REFERENCE.md#terminal-for-at-check) and keep it open until the PASS lines appear. After a boot-menu choice, [run the boot check](INSTALL.md#run-at-check) before acting. Require `PASS check`: **Update to … was not applied** means the update did not finish at shutdown, and previous would then go one release further back; follow the [failed-update card](EMERGENCY.md#failed-or-bad-update) with that check's result (it shows only once). A missing row or a row that is not **Bazzite (ostree:N)** → **STOP → [Help](INSTALL-REFERENCE.md#help)** via Windows.

With the tools from before package 22c, do not use this menu after an [update](INSTALL.md#update-aresos-to-a-new-release): on another row the commands STOP (**Expected exact stock/AresOS pair** or another refusal). Use [Help](INSTALL-REFERENCE.md#help) before restarting. Install the current tools first.

On **plain Bazzite**: rendered stock greeter → `ares-recovery`, **installer German** password → [tty3 administrator entry](INSTALL-REFERENCE.md#console). **Return to this recovery procedure**. To keep it as the next start, run [keep-stock](#keep-stock); to go back, [Back to AresOS from stock](#back-to-aresos-from-stock). Never rollback from plain Bazzite: it refuses with **Plain Bazzite runs here: use … keep-stock**, nothing changed. On an **AresOS**, the update route's previous and forward boxes choose between the two releases. **Return to step 8** ([everyday use](INSTALL.md#8-everyday-boot-and-recovery)) after the chosen procedure's check passes. What differs on each system: [what you notice](#what-you-notice-on-each-system).

## Rollback from running AresOS

On the newer or older AresOS, [run the boot check](INSTALL.md#run-at-check) first. Require `PASS check`. If an update did not apply, follow the [failed-update card](EMERGENCY.md#failed-or-bad-update) first. In tty3 **ares-recovery with current AresOS layout → sudo -i**:

```bash
sudo /var/lib/ares/at rollback
sudo /var/lib/ares/at title
```

Require `PASS rollback` with **Saved stock rollback queued**, and `PASS title` with **… runs; plain Bazzite … starts next, after the restart**: idle before the change, exact saved stock checksum/serial/stateroot, origin/digest/pin, and every AresOS still installed (rollback only changes which system starts next). Invalidate all old titles immediately, including before reboot; save the resolved new title/state/time. A change that waits for the restart, pending work or a changed identity means STOP with nothing changed. If plain Bazzite starts next already (an AresOS taken in the boot menu), rollback says **Plain Bazzite … already starts next; nothing changed** and **It does not run yet: it starts at the next restart**: nothing was recorded, so after the restart below no confirmation line is needed, and `PASS check` with **plain Bazzite … runs and starts next** completes it. On plain Bazzite rollback refuses with **Plain Bazzite runs here: use … keep-stock**, nothing changed. With the tools from before package 22c, rollback after an update STOPs with **Expected exact stock/AresOS pair**: install the current tools first.

Export and unplug ARESTOOLS if attached. On release 28, [save and close the Minecraft home](INSTALL.md#save-the-minecraft-home-before-restarting) before restarting.

```bash
sudo /var/lib/ares/at reboot
```

Require `PASS reboot` / `Reboot requested; Windows stays default; F12 then Linux for one Linux start` (screen may disappear); all sticks absent → **F12** (or **Fn+F12**) → **Bazzite**, then leave GRUB alone. Rendered greeter → `ares-recovery` **installer German** → fresh tty3 password login/`sudo -i`:

```bash
sudo /var/lib/ares/at check
sudo /var/lib/ares/at title
```

Require `PASS check` and `PASS title`. After a queued rollback, look for **Rollback to … confirmed after the restart** in the check (after nothing changed, no confirmation is needed: the title's **plain Bazzite … runs and starts next**), corrected pinned stock booted, every AresOS retained, loaded German, full current record. Windows remains firmware default; do not enable stock automatic updates. To go back: [Back to AresOS from stock](#back-to-aresos-from-stock). **Record:** queued/booted identity/title and typing/login results. **STOP → [Help](INSTALL-REFERENCE.md#help)**. **Return to step 8:** [everyday use](INSTALL.md#8-everyday-boot-and-recovery).

## Keep stock

After GRUB recovery/normal rollback, on **booted corrected stock**, `ares-recovery` German → tty3 → `sudo -i`:

```bash
sudo /var/lib/ares/at keep-stock
sudo /var/lib/ares/at title
```

Require `PASS keep-stock`, `PASS title`, exact saved corrected identity/pin, no pending work and stock first; every AresOS stays installed. When a boot-menu choice started nondefault stock, it prints **Saved stock is default** and the title **plain Bazzite … runs and now starts next; no restart is waiting**. Check this boot first. Require `PASS check` and that same result. Then do the second stock boot below to prove the default. After a rollback stock is first already: **Plain Bazzite … already starts next; nothing changed** and **It runs now**. While one of Bazzite's own updaters is on, keep-stock STOPs with nothing changed (**Bazzite must not update while AresOS is installed**): go [back to AresOS](#back-to-aresos-from-stock), then Help. With the tools from before package 22c, keep-stock after an update STOPs with **Expected exact stock/AresOS pair**: install the current tools first. Mark old title INVALID. Save the new title, state and time. Export and unplug ARESTOOLS if attached. Then:

```bash
sudo /var/lib/ares/at reboot
```

Require `PASS reboot` / `Reboot requested; Windows stays default; F12 then Linux for one Linux start` (screen may disappear). All sticks absent → **F12** (or **Fn+F12**) → **Bazzite**, then leave GRUB alone. Require stock again (second Linux default boot), rendered greeter → `ares-recovery` installer German → fresh tty3 password login → `sudo -i` → `sudo /var/lib/ares/at check` and `sudo /var/lib/ares/at title`, expecting `PASS check` (after a boot-menu choice with **Change to … confirmed after the restart**) and `PASS title`. Prove physical typing/password sudo as step 5. Leave stock updaters paused. **Never start a Bazzite update while AresOS is installed: it deletes both AresOS versions at the next shutdown.** A title or check line **WARNING: … Bazzite must not update while AresOS is installed** means an updater is on: go [back to AresOS](#back-to-aresos-from-stock), then Help. A STOP **A Bazzite update is waiting. Do not restart** → **STOP → [Help](INSTALL-REFERENCE.md#help)**, no restart. Choosing plain Bazzite for good is [step 9](INSTALL.md#9-retire-access-and-return-to-windows).

For diagnostics, insert ARESTOOLS only after Linux sign-in; `sudo /var/lib/ares/at export` must print `PASS export` and **SAFE TO REMOVE ARESTOOLS; unplug before every shutdown/restart**. Unplug. To compare Windows afterward, use `sudo /var/lib/ares/at reboot`, expecting `PASS reboot` / `Reboot requested; Windows stays default; F12 then Linux for one Linux start` (screen may disappear); press nothing for Windows. Run [record B](INSTALL-RECORD.md#b-compare-windows-after-each-stage), stage **after-aresos**, but write **calling procedure: keep-stock** beside it. The stage is a filename label; the selected Linux default is stock. If C/D is separately required while this caller is retained, keep that same caller for its return too. After records, [return to keep-stock completion](#keep-stock-records-complete).

### Keep-stock records complete

Require the Windows-unchanged PASS and the recorded keep-stock second Linux default boot. Keep diagnostics private. **Record:** persistent stock selection/second default boot/title and Windows PASS. **STOP → [Help](INSTALL-REFERENCE.md#help)**; resume at this completion checkpoint after resolution. **Return to step 8:** [everyday use](INSTALL.md#8-everyday-boot-and-recovery). Permanent abandonment still requires [step 9 token retirement](INSTALL.md#9-retire-access-and-return-to-windows).

## Back to AresOS from stock

On **plain Bazzite**, with the current tools, one command makes an AresOS the next start again: **forward** the newest AresOS, **previous** the older one. Neither installs a release, and neither needs a stick, login or network. Sign in as `ares-recovery` with the installer's German layout, [tty3 → sudo -i](INSTALL-REFERENCE.md#console), then use the box **Forward again, or back from plain Bazzite** at the end of the [update route](INSTALL.md#update-aresos-to-a-new-release); its gate holds with STEP 5 COMPLETE and step 7's record. Use its check for the selected release. It gives separate results for the same boot and the next boot. To select the older release, use [return to the older AresOS](INSTALL.md#return-to-the-older-aresos).

**Never start a Bazzite update while AresOS is installed: it deletes both AresOS versions at the next shutdown.** A STOP **A Bazzite update is waiting. Do not restart** → **STOP → [Help](INSTALL-REFERENCE.md#help)**, no restart; a **WARNING:** line on Bazzite → go back to AresOS this way, then Help. With the tools from before package 22c, get Help before restarting, then install the current tools. **Return to step 8:** [everyday use](INSTALL.md#8-everyday-boot-and-recovery), after the box's check passes.

## What you notice on each system

After an update three systems are installed. **Your files in your home folder stay**, whichever system runs. Each system keeps **its own passwords, Wi-Fi and keyboard layout** (its own `/etc`): a change on one does not reach the others.

- **Plain Bazzite** has no `ares` account: sign in as `ares-recovery`, always with the installer's **German** layout.
- **The AresOS from before your first update** (release 13) has no `ares` password and no administrator rights for `ares`: the password was set with `sudo passwd ares` on the newer release. Administrator work there uses `ares-recovery`. A later update starts the new release with the settings of the system it runs on, that password included.
- **Your app list:** once releases carry My apps (packages 34 and 35), an older release's game cannot read the newer app list file: after going back to it, the list stays empty until you go forward again (**forward**). Nothing is lost.
- **Never start a Bazzite update while AresOS is installed: it deletes both AresOS versions at the next shutdown.**

**Return to the calling procedure**: [recovery menu](#recovery-menu), [keep-stock](#keep-stock), [back to AresOS](#back-to-aresos-from-stock) or the [update route](INSTALL.md#update-aresos-to-a-new-release); otherwise [Return to step 8](INSTALL.md#8-everyday-boot-and-recovery). Anything else differs → **STOP → [Help](INSTALL-REFERENCE.md#help)**.

## Optional removal or erasure

Default undo needs neither: leave Crucial installed. First complete [step 9 token retirement and independent Windows proof](INSTALL.md#9-retire-access-and-return-to-windows), even when Linux cannot boot. Export Linux data and verify independent copies. Immediately before removal/reuse repeat direct Windows and record B **before-undo**: original Micron EFI/Microsoft target mandatory; login alone is insufficient. Changed/unreadable boot target → **STOP → [Help](INSTALL-REFERENCE.md#help)**, remove/erase nothing. No C: expansion or Micron changes.

**Removal:** repeat the [full fitting/safety checkpoint](INSTALL-REFERENCE.md#fitting), including external battery inspection and immediate inspection after lifting cover. **Return to this removal procedure** after reading it; do only Lenovo Figure 9's Crucial removal after safe battery disconnection. Any battery warning → stop before connector work, no handling/reconnection/power, Lenovo/qualified repairer. Retain Crucial's screw, reconnect only if safe, close and boot Windows; repeat B **after-undo**. Removal preserves recoverable data; store the SSD safely.

**STOP before writing the installer stick or erasing Crucial.** Leave both as they are while the [install hold](INSTALL-STATUS.md#current-gates) is in place.

**Erasure for reuse:** when the hold is lifted, use the pinned [GParted Live 1.8.1-6 amd64 ISO](https://downloads.sourceforge.net/project/gparted/gparted-live-stable/1.8.1-6/gparted-live-1.8.1-6-amd64.iso), SHA-256 `d789c38779f0d6f7026c12f44c2c52a04f66e28a1aea7d51f3045ad1bbf28411`. Require full downloaded file and fresh [official checksum](https://gparted.org/gparted-live/stable/CHECKSUMS.TXT) to match the pin in [media-tools.json](../os/manifest/media-tools.json); missing/mutable version → STOP for maintainer qualification. Write only **ARESOS INSTALLER — ERASE OK** with [the pinned ISO-file writer route](INSTALL-REFERENCE.md#writer-labels), never recovery. This overwrites tools/exports: preserve their independent copies first. **Return to this erasure procedure** after writer success.

**F12** (or **Fn+F12**) → GParted USB; choose German keyboard/English interface. Physically test `y z / - " $` in text editor before Terminal. Repeat [record C](INSTALL-RECORD.md#c-identify-both-drives-in-live-linux) and [record D](INSTALL-RECORD.md#d-before-erasing-crucial-from-live-media); **Return to this erasure procedure** only with PASS, same-session identity/GUID/bounds map, neither internal drive mounted, every Crucial partition disposable and original Windows target proved. In GParted match Crucial in selector → **Device → Create Partition Table → gpt**. Immediately before **Apply**, confirm the install hold has been lifted. Recheck the whole-disk path and all checks. Apply **writes immediately**, not a queued action ([manual](https://gparted.org/display-doc.php?name=help-manual)). This clears layout; **it does not securely sanitise data**. Any Micron action/unknown partition/unclear identity → cancel, help.

Shut down, remove USB, Windows → record B **after-undo**. Cancel Windows initialise/format prompts until separately choosing reuse. Leave stale Linux firmware entries for reviewed cleanup; never delete one to hide a difference.

**Record:** retired token, backups, before/after Windows proof, optional procedure performed. **STOP → [Help](INSTALL-REFERENCE.md#help)**; **Return to step 9:** [final Windows confirmation](INSTALL.md#9-retire-access-and-return-to-windows). Starting over is [Return to step 1](INSTALL.md#1-backups-recovery-and-windows-preparation).
