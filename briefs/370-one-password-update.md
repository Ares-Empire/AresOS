# B370: one password per update

Design, revision 3, 2026-12-02. Revision 2 by a Claude agent on Opus 5.5; revision 3 by the lead after a Codex confirm check of `b4ba5c96`: one truth for a change's record (section 2), and smaller corrections. Revision 1 is commit `532efbcc`, on main `c9d9a57f`. This revision follows the council's verdict of the same day, READY WITH THESE FIXES ([verdict](../reviews/councils/2026-12-02-one-password-update/VERDICT.md), F1 to F11). Made by reading code, git and the laptop's own logs as `ares`. No owner tool, `sudo`, ostree, bootc, rpm-ostree or efibootmgr command ran, and no window opened.

`owner.py` means `os/owner-tools/owner.py` on main (tools version 7). A bare `:1280` is a line in it. `43:` means the branch `origin/pkg/43-aresos-command`. "The line" is the new generated line `update-routine` (section 1). "A change" is one `update`, `previous`, `forward`, `rollback` or `keep-stock`. Its journal is `/var/lib/ares/records/outcome-pending.json` (`OUTCOME`, `:78`).

## What the owner does when release 30 comes

1. Claude says AresOS 30 is ready and what it brings. It also says three things: once the update is prepared, a normal shutdown tries to finish it. AresOS 28 is removed then, and 29 stays. Keep the laptop plugged in, because the screen can stay black for up to 10 minutes. He says go.
2. One item appears on his phone: "AresOS 30 is not confirmed yet", with what to do if Windows or the old version appears. It stays there until the update is confirmed.
3. One window opens: `AresOS owner tools 1a2b3c4d: update to AresOS 30`. He compares the 8 characters with line 1 of his bookmarked page on the phone, as today, and types his password. **That is the only password.**
4. He keeps using the laptop. Claude installs the new tools, checks the system, downloads and verifies the release and prepares it. If anything stops, Claude shows him the line and there is no restart question until Claude has looked at the cause.
5. Claude asks "AresOS 30 is ready. Restart now?" and asks him to save open documents. On his yes the laptop saves Minecraft, shows black for a moment and restarts. There is no window. He can also say "later" and restart from the menu when he likes.
6. **F12 and "Bazzite"** once, as today.
7. AresOS 30 starts and checks itself within a few minutes. He types nothing. When he opens Claude, Claude reads the result, tells him and closes the phone item. **While the item is there, the update is not confirmed.**

Gone compared with today: every password after the first, the text console, the Terminal app that had to stay open, saving Minecraft by hand (R29 has the shutdown guard, `os/config/usr/lib/systemd/system/aresos-guardian.service`), and the typing test after each update.

Still his and typed at the console: a new registry token (`at login`), keyboard layout changes, going back to an older system, the first installation.

## The decisions in short

| | Decision | Verdict |
|---|---|---|
| D1 | One password approves one fixed root script: verify and install the new tools, `check`, `update`. It stops at the first STOP. It is a generated line like `tools-routine`, not a new program. | stands, F7 |
| D2 | The line runs the rehearsed word `update`, not package 43's `newest`. | stands |
| D3 | One approval covers one fingerprint. Every word after `install` runs from exactly that toolset and refuses if another one is current. | F3 |
| D4 | The restart is a question without a window. Claude runs the ordinary restart as `ares`. | stands, F10 |
| D5 | Every change has an id and a kept outcome that `ares` can read. | F1 |
| D6 | A failed update is repeated only by Help. The guard is in the tools. | F2 |
| D7 | A failed finish at shutdown is never recorded as `confirmed`. | F6 |
| D8 | A root one-shot in the image runs `check` after the restart. It stays due until a good result is published for that change. | F4 |
| D9 | The health result also needs an answer from the desktop. It never changes the change's outcome. | F5 |
| D10 | `check` stops asking for a terminal (package 43's D19). | stands |
| D11 | F12 stays for R30. | F9 |
| D12 | Silence means not confirmed: one phone item from the go until the confirmation. | F8 |
| D13 | Proof is R30's own VM rehearsal walking this route. | stands |

## 1. What the one password approves (D1 to D3)

**The line.** `bootstrap.py` gains `update_routine()` beside `tools_routine()` (`os/owner-tools/bootstrap.py:119`), through the same `routine()` (`bootstrap.py:106`), which starts `sudo -k -A` with the window. Its script is the folder block that exists (`verification()`, `bootstrap.py:63`), then:

```bash
bash ./at install
t=/var/lib/ares/tools-<64 characters>/at
trap "echo STOP after install: check refused, no update was begun" ERR
$t check
trap "echo STOP in update: read the line above" ERR
$t update
```

- **One root shell, not one Python process.** `install` replaces the program that runs, and the new version must do the rest. Each word keeps its own lock, checks, records and STOP (`:2886-2961`).
- **No `title` and no `export`.** `check` and `update` both end in the title's lines and save it (`:2022`, `:1850`). After a pass an export in `/run/ares-records` (`os/owner-tools/media.py:16`) is lost at the restart, and after a STOP it is never reached. The full records stay in `/var/lib/ares/records`. `export-routine` stays for failures.
- **Why `check` before `update`.** It is the last point where an unhealthy system stops the route with nothing staged.
- **Nothing half done at a STOP.** `install` puts the old tools back or finishes (`settle_tools`, `:2484`). `check` changes only records. `update` checks again after verifying the signature (`:1804-1810`), and its stop routine removes exactly its own staged release (`:1852-1917`).
- **Running the line again is safe.** Tools already installed: a no-op (`:2649`). Release already staged: `update` stops with "waits for the restart … nothing changed" (`:1629`). Release already running: PASS, nothing changed (`:1800`). The last attempt was not applied: the guard refuses (section 3).
- **The output goes to a file from the start:** `~/.local/state/aresos/update-30.log`, opened by Claude's shell and not a pipe to Claude. If Claude's session ends, the next one reads the file (F11).

**One approval, one fingerprint (F3).** Today every word ends at `/var/lib/ares/at`, a link to the current toolset (`:2355`). If another approved window installed newer tools between the line's words, the line would go on with those. So the line names its own toolset folder. The check that this folder is still the current one exists (`:2920`), but it runs after `settle_tools()` (`:2906`), which can write. `main()` gets the same check directly after `owner_lock()` as well: the program lies in a `tools-<fingerprint>` folder, the entry names another toolset → the existing STOP, with nothing settled. The later check stays, because `settle_tools()` can itself undo an unfinished install. `install` is exempt: it runs from the private copy in `/run`.

**How the approval stays bound.** He compares 8 characters in the window with `docs/OWNER-TOOLS.md` on `main`, on his phone, from his own bookmark. The script compares all 64 before any bundle code runs. That fingerprint covers `release.json`, which holds the release's digest and signer (`os/owner-tools/bundle.py:12`). `update` verifies the signature for that digest (`:1806`) and refuses another staged one. The known limit stays the one he accepted (`docs/INSTALL.md:288`): the window cannot prove which command is behind it.

**Why `update` and not `newest` (D2).** Take a bad R30, a return to R29 and a repaired R31: `newest` would first switch him back to the bad R30. `update` installs R31 over R29, which is what the window says. The owner decided on 2026-11-14 that `update` may remove a newer installed version if he is told before the restart (`STATE.md:79`).

**Rejected:** a `sudo` ticket for several commands, a `NOPASSWD` rule or a polkit rule for the tools (against "sudo asks every time" and "no passwordless bypass", `STATE.md:36`). A root service that works through a queue of approvals (a permanent root listener for something a ten-line script does). The root script restarting by itself at the end: he could be in the middle of something, and he answered on 2026-11-16 that asking is "the common way".

## 2. The record of a change (D5, F1)

**One truth.** The private journal decides everything. How a change ended is written into it before it is filed, in one atomic save, so a cut never changes how it ended. `outcome.json` is a copy for reading that the tools renew by themselves. No word ever decides by it.

**What is wrong today.** When a change is closed, `archive()` (`:1280-1285`) writes a private copy and deletes the journal. After that nothing shows the result again, and `ares` can never read it. In `title()` the journal is even closed before the refreshed title is saved (`:1551`, `:1560`).

**Two files, one writer each,** in `/var/lib/aresos-change/` (`root:root`, 0755). `/var/lib` is `root:root` 0755, so `ares` can read them but neither change, replace nor rename them. `/var/lib/ares` is 0700 and stays as it is.

| File (0644) | Written by | Holds |
|---|---|---|
| `outcome.json` | the tools only | the latest change: open, or how it ended |
| `health.json` | the image's one-shot only (section 5) | the latest check after a start, for one change and one running release |

`outcome.json`: `schema` (`aresos-change1`), `change` (the id), `word`, `reference`, `digest`, `status`, `made_in` (boot id of the change), `boot` (boot id when this status was written), `time` (UTC), `finish` (section 4, or null). No disk serials and no paths of his.

| `status` | Meaning | Closed at today |
|---|---|---|
| `open` | made or being made, not confirmed | new: written by `intend()`, after `:1359` |
| `confirmed` | a later start runs the target, and its finish was clean | `title()` `:1551` (`check` and `records` end in it, `:2022`, `:1572`); `intend()` `:1350` |
| `confirmed-with-finish-error` | as above, but the finish reported an error (section 4) | new, in the same two places |
| `not-applied` | the list is as before the change. For `update` this is only found after a restart, because its own boot returns earlier (`:1317-1326`) | `outcome()` `:1328` |
| `stopped-not-applied` | the update stopped cleanly in its own boot | `stop_update()` `:1906` |
| `refused-before-change` | a reorder's own checks refused | `start_next()` `:1664` |
| `applied-not-restarted`, `in-place-not-started` | a new change took its place | `intend()` `:1350`, names in `ARCHIVES` `:1343` |

- **These five calls of `archive()` are every place where a journal is closed.** `outcome()` is reached by every word that reads the list: `title` `:1532`, `reboot` `:1976`, `check` `:1989`, `switch` `:1752`, `survey()` `:1605`, `survey_installed()` `:1598`, and the tools install through `system_ready(resolve=True)` (`:2626`, `:2714`). So the change sits in `archive()` and `intend()`, and no caller can forget it.
- **The tools install before publication writes nothing.** It already replaces `archive` with a no-op (`:2624`), so `outcome.json` stays untouched while the old tools could still come back.
- **The writer** is `save()` (`:1398`): temporary file, fsync, rename, folder sync. It gains a mode (0600 stays the default), and a new `publish()` uses it on the public folder the way `refusal_record()` uses it on another one (`:2880`). `publish()` makes the folder if it is missing and refuses one that is a link, not root's or writable by others. `main()` sets umask 077 (`:2887`), so both modes are set explicitly. The folder is a module constant like `LOCK`, and tests replace it where they replace `HOME`.
- **The id** is a new field `change` in the journal, a random `uuid4` hex written by `intend()`. A new change gets a new id. Continuing an interrupted staging in the same boot (`retry`) is the same change: `intend()` writes the fresh intent over the old one in one save and keeps the id and the `again` field. It archives nothing, and `retried` goes. The journal's schema stays `change1`, because `journalled()` (`:766`) ignores extra fields.
- **A journal of tools version 7 (or 2) has no id.** `archive()` then uses `old-` and the first 32 characters of the SHA-256 of the stored journal (canonical JSON, without `finish`). It is stored with the first save that closes the change, so it stays the same after a cut. Version 7 never wrote `outcome.json`, so such a change first shows there when it is closed.
- **Every `check`, `title` and `records` can say it again.** With no journal open they print one line from `outcome.json`, if it is root's: `Last change: update to …: confirmed, written 2026-12-10 19:04 UTC`. The card "Failed or bad update" needs that confirmation, and today a second check cannot show it (`docs/EMERGENCY.md`, "was not applied shows only once"). With a journal open that line is left out.
- **Exports (F7):** the public files lie outside `/var/lib/ares`, which exports copy. `last-change.json` lies inside and changes with every change, so it joins the files that an export may replace on an already used stick (`media.py`).

**Order of writes, and what a power cut leaves.**
- **Begin,** in `intend()`: B1 an older open change is closed (K1, K2). B2 the new journal with its id, one save. Then the copy is renewed. Only then does anything get staged or reordered.
- **Close:** K0 (only `title()`) the refreshed title. K1 the journal is saved once more with a field `closed`: the final status, boot, time and `finish`. Then the copy is renewed from it. K2 the journal file is renamed to its archive `<time>-<change>-outcome-<status>.json` (the id keeps two changes apart whatever the clock says) and the folder is synced. Today's copy-then-delete goes. The copy comes before K2 on purpose: as long as the journal is there, the one-shot is due, so a cut can never leave neither a journal nor a current copy (a journal of version 7 has no copy yet).
- **The first thing every word does with a journal,** in `outcome()` before any other rule: if it carries `closed`, renew the copy, do K2 and go on as without a journal. The status is kept as it was written.
- **K2 stays inside `archive()`,** which the tools install replaces with a no-op before publication (`:2624`). So its preflight reads a `closed` journal as "no journal" and renames nothing.
- **The latest change is kept privately:** `last-change.json` in the tools' records, written by `save()` after the journal at B2 and K1 and always before K2 (the record in between changes none of its fields). It holds the same fields as `outcome.json`. So after K2 the tools still know which change was the last one and how it ended, without a search and without a date (this laptop's clock can be an hour ahead in the first seconds of a start, seen in the log of 2026-12-02).
- **The copy:** `publish()` writes `outcome.json` from `last-change.json`, whenever the two differ: after each of those writes, and when a word reads the list. If it can't be written, the word prints one line that says so and goes on; its own result and its exit status don't change. The next word tries again. It never changes the mode of a folder that exists: one that isn't root's, 0755 and a real folder is left alone, with the same line.

| Cut between | What is there | What the next command does |
|---|---|---|
| B1 and B2 | no journal; nothing changed | `update` starts normally |
| B2 and the copy | journal; the copy shows the older change; nothing staged | after the restart any word closes it as `not-applied` and renews the copy |
| B2 and the finished record | journal (intent) | as today: the deployment list decides (`:1287`). Staged and finished at shutdown: `completion()` (`:1362`) makes the record. Otherwise `not-applied` after the restart |
| K0 and K1 | fresh title; open journal | closes normally; the one-shot is due |
| K1 and the copy | journal with `closed`; the copy says `open`, shows an older change, or is missing | renews the copy and files the journal under the written status, also a clean stop or a refusal |
| the copy and K2 | journal with `closed`; the current copy | files the journal |
| K2 and the health result | closed, no health for this id | the one-shot is due at the next start (section 5) |

**A copy that is out of date can't give a false "confirmed".** The reader asks for one release: the announced digest must be in the copy and in `health.json`, and it must be the one that runs. An older change names another release, and after a failed repeat the old release runs.

When `intend()` closes a confirmed change because a new word begins, there is no K0: the new word's own last step saves the title. If that word stops first, the saved title is stale, and `reboot` already refuses a stale title (`:1977`).

## 3. A failed update is not repeated by itself (D6, F2)

**The rule.** `docs/EMERGENCY.md`, "Failed or bad update", says Help decides each repeat. `update` enforces it under the lock, after `may_stage()` (`:1803`) and before the login and the signature check:
1. Read every `*-outcome-*.json` in the records. Keep the changes with word `update` and this release's digest.
2. A change among them that was closed as `not-applied` is **unanswered** unless a later change names its id in the field `again`. The open journal counts too, and keeps its `again` field when a staging is continued in the same boot.
3. Any unanswered one: `STOP: The last update to … was not applied after a restart. Help decides a repeat; nothing was changed`. An archived record that cannot be read is also a STOP that names the file.

`update again` collects the unanswered ids, writes them into its own journal as `again: [...]` and continues. It also names any unreadable archive there, after Help has looked at it, and then passes it. It waives only this refusal. If that attempt is not applied either, its own id is unanswered, so each yes of Help allows one attempt.
- `previous` or `forward` in between clears nothing, because the archives stay. A clean stop, for example a network failure, is `stopped-not-applied` and needs no Help, as the tools say today (`:1917`).
- The records decide by id, not by the newest file name. The names carry the clock, which two systems set on this laptop. The result is the one the verdict asks for.
- The line's `install` or `check` may be the word that finds `not-applied`. The guard reads the archive, so it does not matter which one did.

**The word.** `main()` accepts exactly `update again` (and section 5's `check after-start`) beside `layout`'s extra words (`:2896-2912`). `login` does not ask the guard: Help's repeat can need a new token.

**Help's window.** `update-again-routine`, label `AresOS owner tools 1a2b3c4d: repeat the update to AresOS 30`. The tools are installed already, so its script has no folder block: `$t check`, then `$t update again`, with the traps of the line. A failed update costs two passwords in all, the first go and the repeat.

## 4. A failed finish is not a success (D7, F6)

**What happens at shutdown.** `ostree-finalize-staged.service` writes the new boot entries and then cleans up. If it fails it leaves a marker (`os/manifest/ci/13/zero-cost/ostree-src_libostree_ostree-sysroot-deploy.c:4148-4188`). Early in the next start `ostree-boot-complete.service` reads the marker, deletes it and fails with its text (same file, lines 4227 to 4233). So the new release can run although its finish failed. Seen on the laptop after the real R29 update (2026-12-02, read as `ares`): the unit is loaded and was skipped, `ActiveState=inactive`, because there was no marker. The boot before has "Finalized deployment" and "Cleanup complete".

**The gate.** Before `confirmed` is written, in `title()` and in `intend()`, the tools read `systemctl show ostree-boot-complete.service` (`LoadState`, `ActiveState`, `Result`).
- **Not failed:** `confirmed`.
- **Failed in this start:** the error goes into the journal's field `finish` as soon as `outcome()` finds the change in place after a restart, before any other check can STOP (the keyboard check comes before `title()`, `:1985-2007`). `title()` saves the title (K0) and STOPs: `The update to … runs, but finishing it at the last shutdown reported an error: …; get help`. The journal stays open. The line cannot go on to `update`, because its `check` stops. `previous`, `forward` and `rollback` work as before: a way back is never blocked by this.
- **A later start:** the marker is gone and the unit is clean again. Without memory the tools would now write `confirmed`. Because `finish` is in the journal, the change closes as `confirmed-with-finish-error`. `intend()` uses the same name when a new change takes the place of such a journal, also in the failed start itself.

**What is only recorded.** For a staging change the tools also read what the finalizer said in the boot that made the change: `journalctl -b <boot id> -u ostree-finalize-staged.service -u bootc-finalize-staged.service`. `finish` holds `boot_complete` (`clean`, `failed`, `unknown`), `finalizer` (`complete`, `incomplete`, `no-log`) and at most 500 characters of error text. `not-applied` gets the same field, since it often names the reason. A missing log is noted and blocks nothing. The journal's boot id has dashes, and `journalctl -b` refuses that form ("Invalid argument", tried on the laptop), so they are removed first. An unknown boot exits 1, which is `no-log`.

## 5. The check after the restart (D8 to D10)

**What it is.** Two small files in R30's image:
- `/usr/lib/systemd/system/aresos-after-update.service`, a one-shot wanted by `graphical.target`, after the pattern of `aresos-console-keymap.service:6-9`. `DefaultDependencies=no`, `RequiresMountsFor=/var/lib/ares`, `After=graphical.target aresos-console-keymap.service greetd.service ostree-boot-complete.service`, `Conflicts=shutdown.target`, `Before=shutdown.target`, `TimeoutStartSec=15min`, `TimeoutStopSec=10s`. It runs after the desktop's target, so it can never hold it up, and a shutdown ends it at once.
- `/usr/libexec/aresos-after-update`, a root-owned Python program (0755).

**Whether it is due is decided in the script, not by a systemd condition.** A path condition cannot express "no good result for the latest change", and a skipped unit says nothing. The script starts at every boot, reads three small files, is done in a moment when nothing is due, and writes one line to the system log for every decision:

| Found | Due |
|---|---|
| the journal exists, or the latest change says `open`, cannot be read or is not root's | yes |
| `health.json` has result `pass` for this change id **and** the running digest | no: `nothing due: change … was checked in boot …` |
| a latest change exists, any other `health.json` or none | yes |
| neither journal nor a latest change | no: `no change was ever recorded` |

The latest change is the tools' private `last-change.json`, which only root can read. The copy `outcome.json` is for the reader. So a copy that is out of date can't silence the check.

So a console `title`, a cut or a first start that was too short cannot silence it. The running digest comes from the `.origin` file of the deployment that was started. `/run/ostree-booted`, written once at the start, holds its folder's device and inode (`backing-root-device-inode`); the deployment folder with exactly these two numbers is the running one. Not the `ostree=` link in `/proc/cmdline`: the installed systems share one kernel, so ostree turns that link to another of them when their order changes in the same boot. Plain file reading, which works as `ares` too (tried on the laptop on 2026-12-02: the numbers are R29's folder, and all three systems have the same kernel folder).

**What it does when it is due:**
1. Ask the desktop every 5 seconds until it answers at all, for at most 5 minutes.
2. Run `/usr/bin/bash /var/lib/ares/at check after-start`, whatever step 1 said, with a limit of 4 minutes. Only with tools version 8 or later, read from the `history.json` of the toolset that `/var/lib/ares/at` points to. The script resolves the link once, reads that toolset's `history.json` and starts that toolset's own `at`, never the link again. Version 7 would repair an unfinished tools installation before it refuses the unknown argument. Otherwise it calls nothing and the result is `not-yet`. Only exit status 75 (another owner command is busy) is repeated, at most 5 times, a minute apart. Every other STOP stands until the next start.
3. Go on asking the desktop until it has settled, until 5 minutes after step 1 began, and at least once.
4. Read `last-change.json` again, because the check may have closed the change, and write `health.json` whole by temporary file, fsync and rename.

**`check after-start`** is `check` with one difference, made in `main()` under the lock and before `settle_tools()` (`:2904-2906`). If `tools-update-intent.json` exists, its `phase` must be `complete` and the entry must name its toolset. Otherwise it STOPs: `A tools installation is unfinished; the update line or Help finishes it`. Judged by the phase, because the file stays there after a finished install (`:2739`). So no installed program is ever repaired or switched without a password. `owner_lock()` (`:97`) raises its own kind of STOP for a busy lock, and the program then exits with 75 instead of 1.

**The desktop must answer (F5).** The supervisor refuses every user but its own (`os/config/usr/libexec/aresos-desktop:4950-4954`). So the script runs `/usr/libexec/aresos-desktop status` as `ares` (user, group and a fixed environment with `HOME` and `XDG_RUNTIME_DIR=/run/user/1001`, 15 seconds). Tried on the laptop as `ares` with only that environment: `ok: true`, `IN_WORLD`. That command exits 0 for an error reply too (`aresos-desktop:5534-5536`), so the reply itself is judged:

| Reply | Judgement |
|---|---|
| `ok: true`, state `IN_WORLD` or `AUTH_REQUIRED`, or `SETUP` with the reason `setup`, `setup_closed` or `setup_cancelled` | healthy (account setup counts) |
| `ok: true`, `SETUP` with any other reason (`setup_crashed`, `setup_unfinished`, unknown) | not healthy, ask again until the deadline |
| `ok: true`, `RECOVERY` with reason `quit` | healthy: he closed Minecraft (`aresos-desktop:2681`) |
| `ok: true`, `STARTING` | not settled yet, ask again. A start that hangs becomes `RECOVERY` after 120 seconds (`START_TIMEOUT`, `aresos-desktop:237`) |
| any other `RECOVERY` reason, `STOPPING`, no reply, `ok` not true | not healthy, ask again until the deadline |

`aresos-guardian.service` must be active too. The reply comes from a process of `ares`, so the script compares its words with these fixed lists and copies none of them into the root file.

**`health.json`:** `schema` (`aresos-health1`), `change`, `digest` (the running release), `boot`, `time`, `result`, `check` (`pass`, `stop`, `busy`), `desktop` (`healthy` or one fixed word for what was missing), `guardian`, `lines` (what `check` printed; no disk serials). `pass`: the check passed, the desktop is healthy, the guardian is active. `stop`: the check stopped, and its STOP is in `lines`. `not-yet`: anything else; the change's outcome is untouched by it. If the time limit or a shutdown ends the script there is no new file. That reads as not confirmed, and the unit is due again.

**How Claude reads it.** By change and digest, never by boot (F4). A small reader beside `bootstrap.py`, `os/owner-tools/result.py`, is not in the payload and runs as `ares` from the checkout with the announced digest. It answers one of these, with the release that runs now:

| Answer | Needs |
|---|---|
| confirmed | `outcome.json`: word `update`, the announced digest, `confirmed`. `health.json`: the same change id, the same digest, `pass` |
| runs, but the finish reported an error | the same with `confirmed-with-finish-error`; Help looks, and he is told |
| under way, or waiting for the restart | `open`, and `made_in` is the running boot |
| did not finish | `not-applied`; or `open` from an earlier boot, an older release runs and the new one is not installed |
| stopped before any change | `stopped-not-applied` |
| not confirmed yet | everything else, with what is missing |

So a result from yesterday's start still counts, an old PASS of an earlier release never does, and R29 running beside R30's files is seen at once. Files that are not root's are refused.

**D10, the terminal.** Main's `check` requires a `foot` process of `ares` (`:2017`), so today it fails in the normal desktop. `43:os/owner-tools/owner.py:2158-2165` asks for the desktop's own program where the image has it. That is reviewed and applies unchanged. The line that asks for a typing test (`:2023`) goes: `check` already reads the loaded console keys and every boot entry's keymap (`:1992-2006`). The physical test stays for fresh installs and layout changes.

**Why this does not break "no passwordless bypass".** `ares` cannot start it (`manage-units` asks for the admin password, `os/ci/polkit-review.json:73-76`), create the journal or the two files, or choose what runs. Unit and script are image files, the tools were installed under his password, and the only argument is fixed. It changes the tools' records and the two files, nothing else. A half-finished tools install is refused, not repaired. What his desktop answers decides the health line alone.

**Why in the image and not in the tools.** Tools would have to write a unit into `/etc`, which ostree merges into the new release and leaves in the old one. An image file comes with the release that needs it and leaves with it. The price: it exists only in R30 and later. On R29 after a failed update Claude reads `outcome.json` and the running release without a password. **Rejected:** a second window after the restart (what he asked to lose); `records` in the one-shot (`check` already checks the disks and refreshes the title); `systemd-run` at password time (transient units do not survive a restart).

## 6. The restart and the phone item (D4, D11, D12)

**Before the go (F8).** Claude says what the story's step 1 says, names the release that goes (readable without root from the installed `.origin` files), and asks for the registry token's expiry date.

**At the go, before the window opens,** Claude posts one `board ask` under `aresos`. It is the update's only push: "AresOS 30 is not confirmed yet. If Windows appears: restart, F12, Bazzite. If the old version appears or the screen looks wrong: open Claude and say 'check the update'." Only three things close it: the reader says confirmed, he has seen a failure, or he pressed Cancel in the window. The restart question stays in the chat and repeats the title's lines and the removal that the tools printed (`:1843-1849`).

**The restart (F10).** After his yes Claude looks once more, without root: no process of `/var/lib/ares/…/owner.py` runs, and no disk is labelled ARESTOOLS (`lsblk`). Then `/usr/bin/systemctl --no-ask-password reboot` as `ares`. The image allows this without a password (`os/ci/polkit-review.json:115-118`). A refusal (something blocks the shutdown) is told to him in words. The update stays staged, and he restarts from the menu when it is resolved. `reboot()` in the tools (`:1971-1983`) also compares the saved title and the disks. The line has just done both, and only root can change them. There is no receipt and no second window: any restart finishes a staged update, the menu's as much as Claude's.

**After any STOP** there is no restart question until Claude has looked at the cause. He has already heard that an ordinary shutdown tries to finish a staged update.

**F12 stays (F9).** R30 writes no boot setting. Telling the firmware "AresOS once" (BootNext) is the known idea, and nobody has tried it on this Lenovo: the VM harness writes it from outside (`os/ci/two_disk_vm.py:59-94`). After R30, one supervised try on the laptop with his OK decides whether it is ever built. Linux first in the boot order stays ruled out by the owner.

## 7. If something goes wrong

After a STOP Claude copies every line to him, asks for his go, then runs only the export line, and nothing restarts. The phone item closes in three cases only, as in section 6: confirmed, a failure he has seen, or Cancel.

| Where | State of the laptop | What he sees | What Claude may do next |
|---|---|---|---|
| Cancel, no answer for 10 minutes, wrong password | nothing ran | window gone; a wrong password brings it back first | Cancel closes the item; ask again on a new go |
| The folder step (no window) stops, or a fingerprint or file differs | nothing installed | "STOP tools folder" or "STOP bootstrap" | find out why, then a new go; Help |
| Power loss during the tools install | old or new tools, whole | R29 after F12 | the same line; it continues or repeats |
| Other tools became current during the line | the line's word stops, nothing settled or staged | "not the installed entry" | find out which go was newer |
| `check` stops | new tools; nothing staged | "STOP after install" | export line; Help |
| Registry login missing or expired | new tools; nothing staged | the tools' login message | he types `at login` at the console; then the line |
| Signature, network or time limit | Before the update journal is written, nothing is staged and this attempt has no outcome of its own. During staging, a verified clean stop leaves nothing staged and records `stopped-not-applied`. If cleanup fails, the journal stays open. | The STOP line in the update log. The reader may still show an earlier change. | Resolve the STOP before a new go. If cleanup failed, Help looks before any restart or retry. |
| Saving the record or title fails after staging | the release is staged, the change is open | "STOP in update" | no restart question; Help looks first. He knows what a shutdown does |
| Claude's session ends during the line | **the update may be ready with nobody watching.** The output goes to a file, and a lost reader stops nothing (`say()`, `:512`). If the whole desktop session ends, a signal may reach the tools, and then they stop the update themselves (`:1822-1841`) | the item on his phone | the next session reads the log file and `outcome.json`, then asks the restart question or reports the STOP |
| The update process is killed hard, same start | journal open; `check` stops with "was interrupted" | that STOP | Help; `update` at the console continues it (`:1319-1324`) |
| Power loss before the restart, or an empty battery | R29, nothing staged, `open` until a word runs | R29 after F12 | the reader says "did not finish"; Help decides; then `update-again-routine`. The plain line would stop at `update` |
| Shutdown hangs | finishing the update | black screen | the 10-minute rule, unchanged |
| Power loss while it shuts down | the old or the new system starts (`docs/INSTALL-REFERENCE.md:66`) | either one | the reader's answer decides |
| The finish fails before the new boot entries | R29 starts; `not-applied` with the error text | R29 | Help, with the text from `outcome.json` |
| The finish fails after them | R30 runs; the check STOPs; the change stays open | nothing on the screen; Claude tells him | Help looks. The next start closes it as `confirmed-with-finish-error` |
| Windows starts instead, or R30 does not start | finished or not; nothing lost; R29 and Bazzite still in the menu | the item says what to do; card "Failed or bad update" | restart, F12 → Bazzite; the title's lines are in the chat and on the board |
| R30 runs, the check stops | change open or closed, health `stop`; checked again at each start | nothing on the screen; Claude tells him | export line on his go; Help |
| R30 runs, the desktop does not answer | change `confirmed`, health `not-yet`; checked again at each start | the recovery window, if there is one | look at the desktop; the deployment is fine |
| R30 runs, no health for this change | not confirmed yet | the item | wait 15 minutes after the start, then `check-routine` |
| R29 comes back by itself | `open`, R30 missing or not running | R29's desktop; the item | the reader, without a password; the card decides |

**Claude's duties in the guide:** the item before the window; the output file; no other session in the middle of work at the restart; a note for the topic's next session; the reader before any new go, and no new go while the one-shot still runs.

## 8. Package 43

Since 43 branched (`89801940`), main has not changed `owner.py`, `at`, `media.py`, `bootstrap.py`, `bundle.py` or `os/release/`, so its hunks there still apply. Only its payload, history, pins, guides and some tests conflict.

| Part of 43 | Now | Why |
|---|---|---|
| D19, `check` without a terminal, with its test | **take** | section 5 needs it |
| D18, root steps never read the caller's folder | **take one line**, `cd /` in `at`, with its test | `check-routine` starts in Claude's folder. The other two layers change six release scripts and wait |
| `check-routine` (step 5a) | **take** | the window for failure cases |
| `reboot-routine`, "one window per word", a window for the restart | **drop** | the owner, 2026-12-02: one password for the whole go |
| `newest`, the `aresos` command, its helper, Control's moved wrapper, its VM run | after R30, as its own package | nothing in an update needs them |

**How R30 gets there from R29:** the line comes from the announced commit's `os/owner-tools/commands.json`, as `tools-routine` does (`bootstrap.py:44`). Its first word installs tools version 8 over version 7, and version 8 does the rest. R30's image brings the one-shot for its own first start.

## 9. Proof (D13)

**Unit tests**
- *Record (F1):* each of the five closing paths leaves the right `status`, id and boot. A cut after every one of B1, B2, K0 to K2 and the copy, for each final status, with the next word's result as in section 2's table; a clean stop and a refusal keep their status. A staging continued in the same boot keeps its id and `again`. Journals of version 7 (code taken from `c9d9a57f`) and version 2, open in each state, close with a stable `old-` id. Folder and file modes under umask 077. A linked, foreign or writable folder refuses. A stick used before still takes an export after a closed change.
- *Guard (F2):* not applied then `update`; with `previous`, `forward` or a tools install in between; a clean stop; `again` not applied, then `update`; `again` stopped cleanly, then `update`; an unreadable archive; another digest.
- *Finish (F6):* unit failed, skipped, missing; the second start; `previous` as the next change; no log; dashes removed.
- *Entry (F3):* tools 9 published between the line's `check` and `update` → STOP with the tools folders, the entry and the journal byte-equal. `check after-start` with the tools journal at each phase → the same. Exit 75 only for a busy lock.
- *Lines:* exact text, label rule and length. The real script body in a scratch folder with a stand-in `at`: a STOP at each word runs no later word and prints the right message.
- *One-shot:* every row of the due table and of the reply table, with stand-ins for `at` and `status`; a keeper whose supervisor never answers; a slow start that answers in time; busy then pass; tools version 7 is never called; killed while writing keeps the old file; a reply with strange or huge text leaves none of it in `health.json`.
- *Reader:* a second start the next day, an old PASS of an earlier release, R29 running with R30's files, an update under way, files not owned by root.
- *Image:* the unit's lines, enabled, nothing waits for it; the form of the guard's rows in `os/ci/image-checks.sh:55-67`.

**The ways-back model** (`os/tests/ways_back_ledger.py`).
- **The outcome record is not a new state.** `outcome.json`, the id and `health.json` follow from the journal and the archives, and no word decides by them. `check after-start` is the word `check`, which the model already tries in every state. Added: at the first start after any change `check` closes the journal or leaves it as it was.
- **The guard is a new state:** one yes/no in the ledger and its key `reduced()`, "this bundle's last update is unanswered". `update` then refuses, the new word `update again` clears it, and no other word reads it. The invariant added: every way back works the same with it set.
- **The finish error is not added to it.** It only changes how a change closes. A fixed table test covers it for a running newest AresOS, a running older one and running stock: `check`, `title` and `records` stop after saving the title, and every other word behaves as without it.
- The full model has 967,215 states and takes 12 to 21 of its 35 minutes on hosted runners (`.github/workflows/os-image.yml`, the model job). The yes/no applies only where the bundle is not installed, so it should stay under double. Step 3 measures it and raises the limit if needed. If it more than doubles, the guard gets its own small exploration instead.

**One throwaway image build** (`check_build=build`, no OK needed) for the unit and script.

**R30's rehearsal** starts from the laptop's state (R29 by tools version 7, R28 older, Bazzite pinned) and extends R29's walk and 22d's window driver (`os/ci/release29_walk.py:329-366`, `os/ci/tools_local.py`).

| Stage | What | Must show |
|---|---|---|
| 1 | The line, refused three ways: Cancel, no answer, three wrong passwords | nothing ran; tools and list unchanged; no public files |
| 2 | The line with the password, then a hard reset while `update` has its journal open (the cut watcher's idea, `os/ci/owner_vm.py:1841`) | `outcome.json` is `open`; R29 starts, nothing staged; the reader says "did not finish" without root; the line again stops at `update` with Help's message and nothing staged |
| 3 | `update-again-routine`, its caller killed during staging | one window; the output file is complete; expected: the update finishes and waits. If it stops cleanly instead, section 7's row changes before the pin and the line runs again |
| 4 | The restart as `ares` from his session, first with a blocking inhibitor, then without | refused in words and still staged; then no window, the world saved, "Finalized deployment" and "Cleanup complete" in the log, Windows still first |
| 5 | First start of R30, nobody types | `confirmed` and health `pass` with one change id and R30's digest; journal closed; the reader says confirmed; no `sudo` in the log; `ares` can neither start the unit nor write, replace or rename the files; no SELinux refusal |
| 6 | One more start | "nothing due" in the log; both files unchanged |
| 7 | `previous` at the console; on R29 `check-routine` in the window | "Return … confirmed"; `outcome.json` names R29 |
| 8 | `forward`; the harness writes ostree's failure marker before the restart; R30 starts; one more start | first start: the unit failed, the check STOPs, health `stop`, the journal open with the error. Second start: `confirmed-with-finish-error`, health `pass`. The same for the word `update`, and the reader's answer to it, are table and unit tests, because a second whole update would cost the run another restore |

The marker in stage 8 is made by the harness, so it proves the tools' reaction, not a real failed finish. On the laptop, R30's update is the first real use.

## Build steps

Each is one fresh agent (about 250k tokens). `docs/OWNER-TOOLS.md` on `main` is what he sees on his phone, and tests tie it to the payload (`os/tests/test_owner_equality.py:244`). So every change of the tools lives on R30's release branch until the announcement. Until that branch exists, steps 2 to 5 stack on `pkg/370-tools` and merge into it. Each of them ends with the payload and pins regenerated and its test modules green. The fingerprint is final only at the cut. A changed file that a rehearsal has bound goes through `rebind.py pending`, as for every `os/` change.

| Step | Branch | What and files | Must prove | Needs |
|---|---|---|---|---|
| 0 | main | The lead: merge PR 200 (R29 is on the laptop). Until then a test refuses waiting tools and guide changes (`os/tests/test_checkout_sources.py:26`) | — | — |
| 1 | **main, before the cut** | The one-shot: unit, `/usr/libexec/aresos-after-update`, `os/build.sh`, `os/ci/image-checks.sh`, reasons in `os/ci/release_diff.py`, its tests. Interfaces as fixed here: folder, fields, `check after-start`, exit 75 | due table, reply table, cuts; a throwaway build whose VM pass also runs the tools' read-only commands (`rpm-ostree status --json`, `bootc status --json`, `dumpkeys`, `sfdisk --json`, `efibootmgr -v`, `lsblk`) from a root service with the unit's settings, on the enforcing system | — |
| 2 | release | The record of a change: `save`, `publish`, `archive`, `intend`, the order in `title`, the "Last change" line in `owner.py`; version 8 in `history.json`; compatibility tests | F1: every closing path, every cut, old journals; the full model with unchanged counts | 0 |
| 3 | release | The two gates: `update again` and the finish error in `owner.py`; the model's new yes/no; the table test | F2 and F6; the full model within its time | 2 |
| 4 | release | Entry and check: the early entry check, `check after-start`, exit 75, D19, the typing line, `cd /` in `at` | F3 and the tools side of F4: nothing settled or switched | 3 |
| 5 | release | The lines: `update-routine`, `update-again-routine`, `check-routine` in `bootstrap.py`; `commands.json`; `result.py`; their literal blocks in the guide, which an existing test holds equal (`os/tests/test_owner_equality.py:219`) | exact lines and labels, stops at each word, the reader's table; the folder and field names equal step 1's | 1, 4 |
| 6 | release | Guides: one new first box in step 8 of `docs/INSTALL.md`, the old boxes kept as the emergency way; the cards in `docs/EMERGENCY.md`; reminders that no longer apply; `docs/INSTALL-STATUS.md`; tests for the phone item and its closing rule | every quoted line equals the generated one | 5 |
| 7 | release | R30's rehearsal walk with the stages above, its host walk and receipts (`os/ci/`) | host walk green; then the rehearsal | 1, 5, 6 |
| then | release | R30 as R29 went: cut, private upload, the payload with R30's digest, checks and full model on one head, the rehearsal, final review, pin, announcement | | 7 |

**Order:** 1 and 2 can run side by side. 3, 4 and 5 follow one after the other, because they change the same file and payload. The owner is shown the window's line before the rehearsal (he is not asked).

**Review:** steps 1 to 5 are the high-stakes kind, each reviewed alone: finders from both model families and a refuter per blocking finding. Then one read of steps 1 to 5 together, for the interfaces. Step 6 gets one fresh reviewer, step 7 one, with the rehearsal as its evidence.

**Steps 1 to 5 belong together.** Without step 1 nothing writes the health result that the reader needs. If R30 must be cut before they are ready, R30 goes out by today's route.

## Known limits, with their harm

1. **The window cannot prove the command behind it.** Accepted in 22d. Git replacement refs and an oversized tools folder belong here too: both need a hostile program that already runs as the owner.
2. **An expired registry token** shows only after the password. Harm: a console visit, a new token and several passwords. Claude asks for its expiry date before the go.
3. **The result waits until a Claude session reads it.** Harm: none silent, because the phone item stays until then.
4. **No automatic check on R29** after a failed update or a return. The reader needs no password there; a full check costs one window.
5. **Accepted by the lead:** an owner command started at an open root console while the restart question waits (needs a second person or his own hands; no shutdown inhibitor is built). The removal Claude announced is not compared again under the staging lock (only another approved change could alter it, and the tools print the real one). No automatic cleanup when saving the title fails after staging (the STOP blocks the restart question, and he knows what a shutdown does).
6. **The desktop's answer comes from a process of `ares`.** A program running as him could fake it. Harm: a broken desktop, which he sees himself, counts as checked; the release, the boot entries and the tools' check don't depend on it.
7. **A hard-killed staging in the same start** is continued at the console or with Help, not by the line.
8. **A finish error is missed** if R30's first start is cut before any check ran, since ostree deletes its marker at once. `finish` then still says that the old boot's log shows no clean end, and the reader prints that. Harm: leftover files in `/boot`.
9. **Power lost while the tools clean up after a clean stop** (a network failure) and before they have written that down: the next start calls the update `not-applied`. Harm: Help has to say yes to the repeat, one more window.
10. **The console keyboard is no longer typed after each update.** A fault that `check` cannot see would show only when the console is needed. The rehearsal types on the same image's console.
11. **A go in the first minutes after a start** can meet the one-shot's lock and stop. Harm: a second password. Claude waits for the one-shot first.

## Settled by the lead

Revision 2's open points are answered in the [verdict](../reviews/councils/2026-12-02-one-password-update/VERDICT.md), last section. Still unknown until tried: how the tools' commands answer a root service under SELinux (step 1's VM probe), whether a killed caller leaves the update running (rehearsal stage 3), whether a Claude started from the phone may restart (fallback: the menu), and how long the line takes on the laptop.
