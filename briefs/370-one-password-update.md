# B370: one password per update

Design, written 2026-12-02 on main `c9d9a57f` by a Claude agent on Opus 5.5. Made by reading code and git only. No owner tool, `sudo`, ostree, bootc, rpm-ostree or efibootmgr command ran, and no window opened.

`owner.py` means `os/owner-tools/owner.py` on main (tools version 7). `43:` means the branch `origin/pkg/43-aresos-command`, and its design note is `43:reviews/43-aresos-command/DESIGN.md`. "The line" is the new generated line `update-routine` (section 1).

## What the owner does when release 30 comes

1. Claude says AresOS 30 is ready and what it brings. He says go.
2. One window opens: `AresOS owner tools 1a2b3c4d: update to AresOS 30`. He compares the 8 characters with line 1 of his bookmarked page on the phone, as today, and types his password. **That is the only password.**
3. He keeps using the laptop. Claude installs the new tools, checks the system, downloads and verifies the release, prepares it, and saves the records. If anything stops, Claude shows him the line and nothing restarts.
4. Claude asks "AresOS 30 is ready. Restart now?" On his yes the laptop saves Minecraft, shows black for a moment and restarts. There is no window. He can also say "later" and restart from the menu when he likes; that finishes the update just as well.
5. **F12 and "Bazzite"** once, as today, or no key at all if he says yes to call 1.
6. AresOS 30 starts and checks itself within a few minutes. He types nothing. When he opens Claude, Claude reads the result and tells him.

Gone compared with today: every password after the first, the text console, the Terminal app that had to stay open, saving Minecraft by hand (that was for leaving R28; R29 has the shutdown guard, `os/config/usr/lib/systemd/system/aresos-guardian.service:29` at R29's source commit `6731aafe`), and the typing test after each update.

Still his and typed at the console: a new registry token (`at login`), keyboard layout changes, going back to an older system, the first installation.

## The decisions in short

| | Decision |
|---|---|
| D1 | One password approves one fixed root script: verify the new tools, install them, `check`, `update`, `export`. It stops at the first STOP. It is a generated line like `tools-routine`, not a new program. |
| D2 | The line runs the rehearsed word `update`, not package 43's `newest`. The password then has one meaning: install the release these tools carry. |
| D3 | The approval stays bound by the tools fingerprint: 8 characters in the window, 64 in the script, and the tools carry the release's exact digest and signer. |
| D4 | The restart is a question without a password. Claude runs the ordinary restart as `ares`. No receipt and no new word. |
| D5 | The check after the restart is a root-owned one-shot in the image. It runs only while the tools' own change journal is open and writes a result `ares` can read. |
| D6 | That does not break "no passwordless bypass": `ares` can neither start it nor choose what it does, and it changes nothing but the tools' records. |
| D7 | `check` stops asking for a terminal (package 43's D19). Without it D5 cannot work. |
| D8 | A one-time start (BootNext) is sound and recommended, as a last, separable step. It is the owner's call. |
| D9 | From package 43 only D19, one line of D18 and the generated `check-routine` ride now. The `aresos` command waits until after R30. |
| D10 | Proof is R30's own VM rehearsal walking exactly this route, with a cut during the update and refused passwords. No separate VM run. |

## 1. What the one password approves (D1 to D3)

**The line.** `bootstrap.py` gains `update_routine()` beside `tools_routine()` (`os/owner-tools/bootstrap.py:119`), through the same `routine()` (`:106`), which starts `sudo -k -A` with the window. Its script is the folder block that exists (`verification()`, `:63`), then:

```bash
bash ./at install
trap "echo STOP after install: check refused, no update was begun" ERR
/var/lib/ares/at check | tee "$p/checked"
if grep -q "Update to .* was not applied" "$p/checked"; then
  echo "STOP after check: the last update did not finish, nothing was begun, get Help"; exit 1; fi
trap "echo STOP in update: read the STOP above, do not restart" ERR
/var/lib/ares/at update
trap "echo STOP after update: the release is ready, the records were not copied" ERR
/var/lib/ares/at export
```

`install`, `check` and `title` in one window is what `tools-routine` does and what passed in 22d's and R29's rehearsals (`os/ci/release29_walk.py:339-366`). This adds two words that were rehearsed at the console.

- **Can one root process do it all?** One root shell can. One Python process cannot: `install` replaces the program that runs, and the new version must do the rest. Each word keeps its own lock, checks, records and STOP (`owner.py:2886-2961`).
- **No separate `title`.** `check` and `update` both end in the title's lines and save it (`:2022`, `:1850`). Fewer steps, same output.
- **Nothing half done at a STOP.** `install` puts the old tools back or finishes (`settle_tools`, `:2484`). `check` changes only records. `update` makes every check before it stages, checks again after verifying the signature (`:1804-1810`), and its stop routine removes exactly its own staged release (`:1852-1917`).
- **Why `check` before `update`.** It is the last point where an unhealthy system stops the route with nothing staged.
- **The `grep`.** `was not applied` shows once, in the first word that runs (`:1327-1330`), and "Help decides each repeat" (`docs/EMERGENCY.md`, "Failed or bad update"). Without the guard the line would read that message in `check` and repeat the failed update seconds later. With it the first run stops and tells. A later go repeats it on purpose. From R30 on the automatic check usually shows the message first, so Claude reads its result before proposing a go (section 5). A unit test holds the pattern equal to the tools' text.
- **Running the line again is safe.** Tools already installed: a no-op (`:2649`). Release already staged: `update` stops with "waits for the restart … nothing changed" (`:1629`). Release already running: PASS, nothing changed (`:1800`).

**Why `update` and not `newest` (D2).** `newest` picks between installing and going forward by the state it finds (`43:DESIGN.md`, D2). Take a bad R30, a return to R29, and a repaired R31: `newest` would first switch him back to the bad R30 and need a second go, while `update` installs R31 over R29. Behind a window that says "update to AresOS 31", only the second is what he approved. The owner decided on 2026-11-14 that `update` may do this if he is told before the restart (`STATE.md:79`). The tools print the removal (`owner.py:1843-1849`), and Claude must repeat it in the restart question. `update` has also been walked in every release rehearsal; `newest` has never run in a VM.

**How the approval stays bound (D3).**
1. He compares 8 characters in the window with `docs/OWNER-TOOLS.md` on `main`, on his phone, from his own bookmark. Unchanged.
2. The script compares all 64 characters of the same fingerprint before any bundle code runs.
3. That fingerprint covers `release.json`, which holds the release's digest and signer (`os/owner-tools/bundle.py:12`). `update` verifies the signature for that digest (`owner.py:1806`) and refuses another staged one.

So the one compare covers tools and release. The known limit stays the one he already accepted (`docs/INSTALL.md:288`): the window cannot prove which command is behind it.

**Rejected:**
- Reusing a password for several commands (a `sudo` ticket): against "sudo asks every time" (`STATE.md:36`).
- A `NOPASSWD` or polkit rule for the tools: a passwordless bypass by definition.
- A new tools word that does check, update and export in one process: a second composite beside 43's, a new state for the model, and it still could not contain `install`.
- A root service that takes one approval and works through a queue: a permanent root listener for something a ten-line script does.

## 2. The restart without a second password (D4)

**The inner `reboot` needs no replacement.** Of everything `reboot()` verifies (`owner.py:1971-1983`), the line has just verified all but one:

| `reboot()` checks | In the line |
|---|---|
| no layout trial, tools idle, deployment list as journalled | `may_stage` before staging; `qualified_state` and the list compare after it |
| saved title fresh | `update` saves it as its last step (`:1850`) |
| disks and firmware entry | `disk_record` in `may_change` and in `check` |
| no tools stick attached (`:1980`) | **not covered** |

Claude covers the last one without root: it reads the disk labels with `lsblk` before it asks, and asks him to unplug a stick called ARESTOOLS.

**The command** is `/usr/bin/systemctl --no-ask-password reboot`, as `ares`, in his desktop session. `os/ci/polkit-review.json:115-118` pins that the image allows `ares` this without a password. With `--no-ask-password` it fails instead of opening a surprise window, and then he restarts from the menu.

**Why no receipt.** The line's last PASS and the open journal (`records/outcome-pending.json`, with the staged list in it) already are one. A second file would repeat them and bind nothing, because any restart finishes a staged update, the menu's as much as Claude's. `reboot()` never guarded that.

**What can change between the two:**
- *The deployment list, the title, a layout trial:* only root can, with a new password. `ares` is refused rpm-ostree's actions even with one (`os/config/usr/share/polkit-1/rules.d/00-aresos-maintenance.rules:6-11`).
- *A stick plugged in afterwards:* possible. The tools stick holds only data; the guide already says what to do if one is forgotten (`docs/INSTALL.md`, section 8).
- *Hours pass, or the laptop sleeps:* no effect; the staged release waits.
- *Power is lost:* the staged release is gone and R29 starts (section 5).

None of these needs a password to guard against it.

**Rejected:** a second window (what he asked to lose); the root script restarting by itself at the end (the tools allow an hour for the work, so he could be in the middle of something; offered as call 2); a root timer that restarts later (a new mechanism, the same surprise).

**Package 43's call 5** ("the restart is a step of its own") keeps its point: it stays a question and needs his yes. It loses only its window.

## 3. The check after the restart (D5 to D7)

**What it is.** Two small files in R30's image:
- `aresos-after-update.service`: a one-shot, enabled, with `ConditionPathExists=/var/lib/ares/records/outcome-pending.json`. It starts after `graphical.target`, the console keymap unit and greetd, with `DefaultDependencies=no`, the pattern of `aresos-console-keymap.service:6-7`, so it can never hold up the desktop.
- `/usr/libexec/aresos-after-update`: a short root-owned script. It waits up to 5 minutes for the session's program (`pgrep -u ares -x aresos-desktop`; the session logs in by itself, `os/config/etc/greetd/config.toml:4`), then runs `/usr/bin/bash /var/lib/ares/at check`. After a pass it runs `records`. After a STOP it waits a minute and runs `check` once more, in case another owner command or a deployment tool was busy. It writes boot id, time, the output of every `check` and only PASS or STOP of `records` to `/var/lib/aresos-after-update/last.txt` (root-owned, readable, written whole by rename).

**Why the journal is the trigger.** `update`, `previous`, `forward` and `rollback` open it before they change anything (`intend`, `owner.py:1345`). `check` closes it once the target runs (`:1549-1552`). So the unit runs on the first start after a change, runs again on later starts only while the change is unconfirmed, and is otherwise skipped without starting a process. There is no marker to write, expire or clean up, and it serves every later change too.

**Why this does not break "no passwordless bypass" (D6).** The decision protects against root doing something because a program of his asked. Here:
- `ares` cannot start it: `manage-units` asks for the admin password (`os/ci/polkit-review.json:73-76`), and only root can create the journal.
- `ares` cannot choose what runs. The unit and script are image files, the tools are root-only files installed under his password, and the script passes no argument or path from outside.
- It changes no system state. `check` and `records` write the tools' private records and nothing else.
- The only influence `ares` has is the one it has in a window too: whether a process of his called `aresos-desktop` runs.
- It opens nothing: the file holds release names, deployment ids and PASS or STOP. Disk serials stay out, because `records` prints them (`:1571`) and its output is dropped.

It runs because of the change he approved, not because of a stored approval. No password, ticket or token outlives the line.

**Why in the image and not in the tools.** Tools would have to write a unit into `/etc`, which ostree merges into the new release and leaves in the old one: a new kind of write to both systems, with its own cleanup. An image file comes with the release that needs it, is compared file by file in the release diff, and leaves with it. The price: the unit exists only in R30 and later. If R29 comes back after a failed update, Claude uses the `check-routine` window (a second password, in the failure case only).

**Why a script of the image starts the tools.** SELinux is enforcing on the laptop. A unit that executes a file under `/var/lib` directly is the classic refusal; a program in `/usr/libexec` that lets bash read `at` avoids it. The VM must show it (section 7).

**D7, the terminal.** Main's `check` requires a `foot` process of `ares` (`owner.py:2017`), so today it fails in the normal desktop. `43:os/owner-tools/owner.py:2158-2165` asks for the desktop's own program where the image has it. That is reviewed, it applies unchanged (section 6), and the unit cannot pass without it.

**The typing test goes.** `check`'s last line and the guide ask him to type `yz-/!ü` in the console and the terminal after each update. `check` already reads the loaded console keys and every boot entry's keymap (`:1992-2007`). The physical test stays for fresh installs and layout changes, where it proves something new.

**Rejected:**
- *A second window after the restart:* a command or go from him after each update, which is what he asked to lose.
- *Only what `ares` can read:* it would show which release runs. It cannot refresh the saved boot-menu title, read the boot entries and console keys, or close the journal. Claude may use it as a quick first look.
- *Leaving it to the next update's `check`:* the tools allow it, but his emergency title would stay provisional for weeks.
- *`systemd-run` at password time:* transient units do not survive a restart.

## 4. F12 (D8, the owner's call 1)

**What it would do.** After everything else has passed, a new tools word `start-once` tells the firmware "start this entry next time, once" (BootNext). The normal order is not touched and Windows stays first. This is a new kind of write to boot settings, so it needs his yes (`CLAUDE.md`, "Owner decides"; `STATE.md:30`). It respects "never make Linux first" (`docs/INSTALL.md:212`) and the polkit rule that the next boot changes only by the release route or an explicit `sudo`.

**Evidence for it:**
- The VM harness starts every installed Linux this way. It writes the same 2-byte BootNext while Windows stays first (`os/ci/two_disk_vm.py:59-94`) and then requires that the firmware used it up and changed nothing else (`os/ci/disk_audit.py:294-312`). 11n and qualification 21 passed those audits (`docs/INSTALL-STATUS.md:37`, `:40`), as has every release rehearsal since.
- The tools already find the right entry by its device path on each run, not by a name or a remembered number. They set aside Lenovo's own `Fedora` entry and require exactly one other, the installer's `Bazzite` (`owner.py:1087-1137`). Their reader already accepts a `BootNext` line (`:1111`), so no other word trips over it.
- On this laptop efibootmgr has changed boot entries before, with his OK. Deleting Lenovo's `Fedora` entry on 2026-11-08 worked, and the firmware made it again at the next start (`briefs/15f-lenovo-firmware-entry.md`).

**Evidence that is missing:** nobody has used BootNext on this Lenovo. The VM's firmware is another one with a single Linux entry, and the harness writes the value from outside, not from Linux.

**What happens if it goes wrong:**

| Case | Result |
|---|---|
| The firmware ignores it | Windows starts. The update is finished already. Restart, F12 → Bazzite, as today |
| AresOS does not start | By the UEFI rules the firmware deletes BootNext before it starts the entry, so the next power-on is Windows |
| Power is lost before the restart | The next power-on goes to AresOS once, in the old release (the staged one is gone) |
| He says "later" and shuts down | The next power-on finishes into AresOS, once, instead of Windows |
| The firmware never uses it up | AresOS would keep starting. `check` prints a warning when a BootNext is still set, and Help removes it |

**The word.** It requires a change that waits for the restart and no stick, takes the number from `firmware_entry` in the same run, sets BootNext, reads the firmware back and requires that nothing but BootNext changed. If it cannot set it, it says `press F12` and passes, because the update itself is fine. If anything else changed it stops for Help.

**Recommendation: yes, in R30.** The update's restart is the cheapest possible first try, because every failure in the first two rows ends where he is today. It stays build step 4 and drops out without touching the rest. **Rejected:** Linux first in the order (the owner's decision); `kexec` (skips the firmware, unproven with the NVIDIA driver and the shutdown step that finishes the update); systemd's "next boot" choices (they need another boot loader).

## 5. If something goes wrong

The journal, the stop routine and the cards stay the authority. The general rule stays too: after a STOP Claude copies every line to him, asks for his go, then runs only the export line, and nothing restarts.

| Where | State of the laptop | What he sees | What Claude may do next |
|---|---|---|---|
| Folder step (no window) stops | nothing changed | "STOP tools folder" | find out why; a new go |
| Cancel, no answer for 10 minutes, wrong password | nothing ran | window gone; a wrong password brings it back first | ask again on a new go |
| Fingerprint or file differs | nothing installed | "STOP bootstrap" | Help |
| Cut or power loss during the tools install | old or new tools, whole | restart → R29 | the same line; it continues or repeats |
| `check` stops | new tools; nothing staged | "STOP after install" | export line; Help |
| Registry login missing or expired | new tools; nothing staged | the tools' login message | he types `at login` with a new token at the console; then the line |
| Signature, network or time limit | nothing staged, or "stopped safely" | the STOP line | the line again later, on a new go |
| Claude's session or the desktop ends during the line | before staging: nothing staged. During it: the tools stop the update themselves (`owner.py:1822-1841`) | R29 as before | `check-routine`, then the line on a new go |
| The update process is killed hard, same boot | journal open; `check` stops with "was interrupted" | that STOP | Help; `update` by itself at the console continues it (`owner.py:1319-1324`) |
| Power loss before the restart | R29, nothing staged | R29 after F12 | the line stops once with "the last update did not finish"; Help decides the repeat |
| `export` stops | release ready | "STOP after update" | tell him; the restart question still applies, since the copy is only for Help |
| Shutdown hangs | finishing the update | black screen | the 10-minute rule, unchanged |
| Power is lost while it shuts down | the old or the new system starts; the journal tells which (`docs/INSTALL-REFERENCE.md:66`) | either one | the check's result decides; anything but a confirmation is the card |
| Windows starts instead | update finished or not; nothing lost | Windows | restart, F12 → Bazzite |
| R30 does not start | R29 and Bazzite still in the menu | card "Failed or bad update" | his phone has the title Claude posted before the restart |
| R30 starts, the check stops | R30 runs; journal open; the check repeats at each start | nothing on the screen; Claude tells him | read `last.txt`; export line on his go; Help |
| R30 starts, no `last.txt` for this start | unknown | nothing | `check-routine`: a second password |
| R29 comes back by itself | "was not applied" or "in place and has not started" | R29's desktop | `check-routine`; the card decides |

**Claude's own duties in the guide:** keep the line's output in a file, so that another session can pick up; post the title's lines and "AresOS 30 is waiting for a restart" to the board before the restart question (`docs/INSTALL.md:290` already asks for the title); check that no other session is in the middle of work; leave a note for the topic's next session to read `last.txt`; read `last.txt` before proposing any new go.

## 6. Package 43

**Fact that decides the route:** since 43 branched (`89801940`), main has not changed `owner.py`, `at`, `media.py`, `bootstrap.py`, `bundle.py` or `os/release/`. 43's hunks in them apply as they are. Only its payload, history, pins, guides and some tests conflict.

| Part of 43 | Now | Why |
|---|---|---|
| D19, `check` without a terminal, with its test | **take** | needed by section 3; reviewed |
| D18, root steps never read the caller's folder | **take one line**: `cd /` in `at`, with its own test | `check-routine` starts in Claude's folder; the child steps inherit `/`. The line itself runs in its root-only copy. The other two layers change six release scripts and wait |
| `check-routine` (step 5a) | **take** | the window for the failure cases in section 5 |
| `reboot-routine` (step 5a) | **drop** | section 2 |
| `newest`, `newest-routine`, release numbers, the model's new word | later | D2; the window's number comes from `release.json`'s `tag` (`29-…`), which main has |
| D7, one window per word | **changed**: true for single words; an update is one window for the whole go | the owner, 2026-12-02 |
| Call 5, the restart | **changed**: still a question, no window | the owner, 2026-12-02 |
| The `aresos` command, its helper, Control's moved wrapper, guide box | after R30, as its own package | nothing in an update needs it. Until the in-image updater (`STATE.md:101`) every release brings new tools and so needs the fingerprint window anyway |
| 43's own VM run (its step 6) | later, with `newest` | R30's rehearsal covers what rides now |

**How R30 gets there from R29:** R29 has no `aresos` update command and needs none. The line comes from the announced commit's `os/owner-tools/commands.json`, as `tools-routine` does (`bootstrap.py:44`), and installs tools version 8 with the fixed `check` first. R30's image brings the unit that checks its first start.

**If R30 must be cut sooner than this can be built:** steps 1 and 3 alone already give one password up to the restart and one more for the check after it.

## 7. Proof (D10)

**Unit tests**
- *The line:* its exact text, label rule and length (`os/tests/test_owner_bootstrap.py`). The real script body run in a scratch folder with a stand-in `at`: for a STOP at each of the four words no later word runs and the right message shows; the `was not applied` guard; a rerun. The guard's pattern equals the tools' text.
- *D19 and `at`:* 43's `test_owner_session_program.py`, and the `at`-alone test of `test_owner_cwd.py`.
- *The image script,* with stand-ins for `at` and `pgrep`: pass; STOP then pass; STOP twice; no session after 5 minutes; a cut while writing keeps the old file; no text of `records` in the file.
- *The unit:* its condition names the file the tools write (`OUTCOME`), it is enabled, and nothing waits for it. Same form as the guard's rows in `os/ci/image-checks.sh:55-67`.
- *`start-once`:* the installer's entry beside Lenovo's; two candidates; a write that fails; a readback with a changed order; nothing waiting.

**The ways-back model** needs no new state. The automatic check is the word `check`, which the model already tries in every state, including right after each restart (`os/tests/ways_back_ledger.py:308`). Added: at the first start after any change, `check` either closes the journal or leaves it as it was. The line is a sequence of existing words. `start-once` is one more word that leaves every deployment and journal unchanged. The sources change, so the hosted full model must pass on the same head.

**One throwaway image build** (`check_build=build`, no OK needed) for the two image files.

**R30's rehearsal** starts from the laptop's state (R29 by tools version 7, R28 older, Bazzite pinned) and extends R29's walk and 22d's window driver (`os/ci/release29_walk.py`, `os/ci/tools_local.py`). R29's whole run took about 2 hours, so there is room.

| Stage | What | Must show |
|---|---|---|
| 1 | The line, refused three ways: Cancel, no answer, three wrong passwords | nothing ran, tools and list unchanged |
| 2 | The line with the password, then a hard reset while `update` has its journal open and no record yet (the cut watcher's idea, `os/ci/owner_vm.py:1841`) | R29 starts, nothing staged; the next run of the line stops once with "the last update did not finish" |
| 3 | The line again, whole | one window, `PASS install`, `check`, `update`, `export`; no terminal was looked for; `sudo -n true` refuses afterwards; not restarted |
| 4 | The restart command as `ares` from his session | no window; the guard saved; Windows still first |
| 5 | First start of R30, nobody types | `last.txt` carries this boot's id, `PASS check` and "confirmed after the restart"; the journal is closed; no `sudo` in the log; `ares` cannot start the unit or write the file |
| 6 | One more start | the unit is skipped, `last.txt` unchanged |
| 7 | `previous` at the console; on R29 `check-routine` in the window; `forward`; R30 again | "Return … confirmed" on R29 by the window; "Forward … confirmed" on R30 by itself |
| 8 | If call 1 is yes: the starts of stages 5 and 7 use the BootNext that Linux wrote | the harness writes none there, accepts only the tools' value, sees it used up; the closing Windows starts are unattended as today |

On the laptop, R30's update is the first real use. Lenovo's BootNext, the length of the download and the window above his real game are seen only there.

## JUDGMENT-CALLs for the owner

**1. No F12 at the restart of an update?**
- **A (recommended):** AresOS tells the laptop once per update "start AresOS next time". After that one start Windows is the default again. If your Lenovo ignores it, Windows appears and you press F12 as today; nothing is lost. If you say "later" and shut down, the next power-on goes to AresOS once.
- **B:** keep pressing F12 and choosing Bazzite.
- It is a small change to the laptop's boot settings, made each time inside the window you approve. It has never been tried on your laptop, only in the test machine.

**2. Restart: ask first, or go by itself?**
- **A (recommended):** Claude asks "Restart now?" when the update is ready, which can be well after your go. If you said "and restart when it's ready" with your go, it does not ask again.
- **B:** always restart by itself when ready. Fewer words, but it can close what you are doing.

**3. The line in the window.**
- **A (recommended):** `AresOS owner tools 1a2b3c4d: update to AresOS 30`
- **B:** `AresOS owner tools 1a2b3c4d: install these tools, then update AresOS`
- Your rule stays the same: compare the 8 characters with your phone. A change after the test run costs a new test run, so please say now.

## Build steps

Each is sized for one fresh agent (about 250k tokens). Steps 1, 3, 4 and 5 live on R30's release branch. The payload's fingerprint is pinned in `docs/OWNER-TOOLS.md`, and `main`'s copy is what he sees on his phone, so it must not change before R30 is announced. Step 2 merges to `main` before R30's cut.

| Step | What | Needs |
|---|---|---|
| 0 | The lead: move R29's row in `docs/INSTALL-STATUS.md` to "on the laptop". While a row says "VM REHEARSAL PASSED; NOT ON THE LAPTOP", a test refuses waiting tools and guide changes (`os/tests/test_checkout_sources.py:26`). Put the three calls to the owner | — |
| 1 | Tools version 8: D19 and `cd /` from 43; `update-routine` and `check-routine` in `bootstrap.py`; `commands.json`; payload, pins and waiting list; the line's tests | 0, call 3 |
| 2 | The image's unit and script, enabled in `os/build.sh`; image checks, release-diff reasons, tests; one throwaway build | — |
| 3 | Guides: one new first box in step 8 of `docs/INSTALL.md` (go, window, question, result), the old boxes kept as the emergency way; the cards in `docs/EMERGENCY.md`; the terminal and R28 save reminders that no longer apply; `docs/INSTALL-STATUS.md`; their tests | 1, 2 |
| 4 | `start-once`: the word, its tests, the last line of `update-routine`, the warning in `check`, the model's row, the harness rule for a BootNext that Linux wrote | call 1 is yes; 1 |
| 5 | R30's rehearsal walk with the stages above, its host walk and receipts | 1 to 4 |
| then | R30 as R29 went: cut, private upload, the payload with R30's digest, checks and full model on one head, the rehearsal, final review, pin, announcement | |

**Order:** 2 first, since it can merge now and is useful from any route. Then 1, 3, 4, 5 on the release branch. Package 43's remainder follows R30.

**Review:** updates and boot are the high-stakes kind: several finders across both model families, and a refuter per blocking finding, for steps 1, 2 and 4 together. Step 3 gets one fresh reviewer. Step 5 gets one, with the rehearsal as its evidence.

## Known limits, with their harm

1. **The window cannot prove the command behind it.** Unchanged and accepted in 22d. One password now covers more words, but a tricked Claude could already do anything with it.
2. **An expired registry token shows only after the password.** Harm: new tools, no update, one console visit and a second password. Claude asks for the token's expiry date before the go.
3. **The result waits until a Claude session reads it.** Harm: a STOP after the restart can go unnoticed for a while; the laptop still runs. A message on the desktop is a later piece.
4. **No automatic check on R29** after a failed update or a return. Harm: one more window, only then.
5. **A hard-killed staging in the same boot** is continued at the console or with Help, not by the line. Harm: rare, one typed command.
6. **The console keyboard is no longer typed after each update.** Harm: a fault that `check` cannot see would show only when the console is needed. The rehearsal types on the same image's console, and F12 → Windows stays.
7. **A stick plugged in between Claude's look and the restart.** Harm: at most the firmware lists it once more.

## Open points for the lead

1. **SELinux and a root service.** That `rpm-ostree`, `bootc`, `dumpkeys` and `sfdisk` answer a system service as they answer `sudo` follows from reading, not from a run. The throwaway build or the VM must show it before step 5 relies on it.
2. **The Lenovo and BootNext** (section 4): only the laptop can tell.
3. **Claude's session and polkit.** Restart without a password holds for an active local session. Whether a Claude started through phone Remote Control, or while the text console is in front, counts as one is not shown by the repository. The fallback is the menu's restart.
4. **What `ares` can read without root** about the deployments (for a quick look before `last.txt`) was not tried.
5. **How long the line takes on the laptop** is unknown; the tools allow 30 minutes each for verifying and staging (`owner.py:82`).
6. **R29's state on the laptop** comes from the lead's brief for this design; `STATE.md` and `docs/INSTALL-STATUS.md` on main still say R28.
7. **Who reviews this design.** It changes the approved update route and adds a root service. The owner's rule sends a changed system design to a council; the lead decides whether the usual pair (one Claude and one Codex review) is enough here.
