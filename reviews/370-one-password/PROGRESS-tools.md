# B370 owner tools progress

## Step 6 — Guide review fixes

- Applied all eight items in `FIXES-GUIDES-1.md`. Black-screen recovery is the first symptom on the emergency card. The phone item is 53 words. Claude has separate restart rules for a staged update and a boot into the earlier release.
- All 21 deliberate breaks in a temporary copy failed their intended assertions. They cover readiness, confirmation, the closing rule and added alternatives, the first-start wait, the box's 10-minute rule, F12 and both step 4 fingerprints.
- Ran `PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s os/tests -p '<module>.py'` one module at a time. Thirteen modules printed `OK` with 276 tests. Owner path (54), guide output (3), entry (4), step limits (4), walk (41), bootstrap (20), checkout sources (10), release 29 (46), GRUB BLS (6), system keyboard (7), stock prepare (7), owner session (16), ways-back probe (58). Owner equality passed 11 of 12. The historical Chrome first-use fixture hit the sandbox's `PermissionError: [Errno 1] Operation not permitted` on both runs. The separate inline command check passed for all seven guide pages.
- Rebinding reported 40 differing bound files and zero removals. `git diff --check` passed. The fenced blocks and owner-tools files match the committed bytes. No files in `.work/` exceed 500 MB. The live phone item, password window and restart remain for the Step 7 rehearsal.

## Step 6 — One password guide

- Step 8 opens with the phone item, password window, restart and automatic check. Claude's rules sit with the byte-equal command blocks. The console and stick route stays below. The emergency card starts with the password-free result reader. The status table holds the new route for the release announcement and rehearsal.
- **PLAN-GAP.** A signature, network or time failure before the update journal leaves no outcome for that attempt. A clean stop during staging can record `stopped-not-applied`. If cleanup fails, the journal remains open. Section 7 now says so. The guide uses the current log when the reader still describes an earlier attempt.
- **PLAN-GAP.** Help's repeat prints `PASS update again`. The update PASS is the last PASS marker, followed by title and diagnostics. The reader's open result and a manual check PASS cannot establish readiness or replace the automatic health result. The guide uses the update log and the specific staged-rerun refusal to decide readiness.
- The release 28 and 29 source revisions both ship the desktop supervisor and their older tools still require Terminal. Only release 29 ships the shutdown guardian of those two releases. The guide keeps manual Minecraft closing for release 28 and keeps physical typing checks for first installs, layout trials and the older release 28 update route.
- Ran `PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s os/tests -p '<module>.py'` one module at a time. Fifteen modules printed `OK` with 329 tests total. Owner path (52), guide output (3), step limits (4), walk (41), bootstrap (20), result (12), entry (3), checkout sources (10), release 28 rehearsal (44), release 29 (46), GRUB BLS (6), system keyboard (7), stock prepare (7), owner session (16), ways-back probe (58).
- Owner equality ran 12 tests with one failure. Release 29 rehearsal ran 44 tests and reported 36 failures and nine errors, including subtests. Both reproduced the historical Chrome or Hub fixture's sandbox `PermissionError: [Errno 1] Operation not permitted`. The real dispatcher fixture passed with `PASS update again`. The standalone inline command check passed for all seven guide pages.
- Rebinding reported 40 differing bound files and zero removals. `git diff --check` passed. No files in `.work/` exceed 500 MB. The expectation that a killed caller leaves a complete log still needs the Step 7 rehearsal, as do the real phone item, password window, restart and automatic first-start check.

## Step 5 fix round

- The reader follows active boot entries to installed deployments, reports a matching post-start health result while the update is open, and carries shutdown finish evidence into the reason. Confirmation exits 0 and the other answers use 10–14.
- Both update routines now end a refusal with `STOP in update: read the line above`. Regenerated the commands and guide blocks with the same version 8 payload fingerprint. Pending bindings list 37 differences and zero removals.
- The regression cases reproduced all five issues before the fixes. Individual `PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s os/tests -p '<module>.py'` runs passed 38 of 41 modules, with 788 tests in the passing modules. Ten of the eleven requested modules passed, including `test_owner_result` (12) and `test_owner_bootstrap` (20).
- The sandbox's socket `EPERM` recurred in `test_owner_equality` (one failure in 12 tests) and `test_release29_rehearsal` (36 failures and nine errors across 44 tests and their subtests). `test_owner_diagnostics` repeated its private-directory fixture error (one error in 10 tests). The ordinary-user reader returned 14 because the sandbox exposed the boot-evidence folder with a UID other than 0. `git diff --check` passed. No files in `.work/` exceed 500 MB.
- **PLAN-GAP.** Step 7 still needs `aresos-after-update` in the rehearsal checkout for the reader, as the review records.

## Step 5 — Routine lines and result reader

- The three generated lines are quoted byte for byte in `docs/INSTALL.md` and await the R30 rehearsal. They name one installed fingerprint and stop on the first refusal. The bundle still targets R29, so both update labels say AresOS 29. Version 8 and its payload fingerprint stayed the same.
- `result.py` reads the public records and the running deployment as the ordinary user. It loads the boot check’s running-digest and trusted-file readers from the checkout. Tests use the tools’ outcome writer and the one-shot’s health writer. Only confirmation and confirmation with a finish error require health, so an open or failed update can be reported on R29.
- **PLAN-GAP.** A newer install can retire the pinned path before its own entry check runs. Each trap also reports that the pinned entry is unavailable when that happens.
- **PLAN-GAP.** An open change from an earlier boot needs positive evidence about release order and installation. The reader uses the checkout’s release history and root-owned deployment origins. Tagged stock is allowed. Unreadable inventory or unknown release order leaves the answer unconfirmed.
- **PLAN-GAP.** A failed public-copy write can leave a matching outcome and health pass visible while the target still runs and a return is queued. A published `previous` supersedes the confirmation immediately, and a return that has booted is caught by the running digest. The public evidence cannot show an unpublished same-boot return.
- `python3 os/owner-tools/bundle.py --refresh` printed `PASS bundle manifest SHA256 186cfbd7ffc4a61b88b5f7b15a518c29a51ab9f0878469b865984b690a59cd82`. The requested `rebind.py pending` reported 37 differing files and zero removals. The live reader returned exit 5 because the sandbox exposed the boot-evidence folder with a UID other than 0. No files in `.work/` exceed 500 MB.
- Individual `PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s os/tests -p '<module>.py'` runs printed `OK` for 21 modules with 624 tests. The requested passes were `test_owner_bootstrap` (19), `test_owner_path` (51), `test_owner_sources` (13), `test_owner_walk` (41), `test_owner_guide_output` (2), `test_owner_step_limits` (4), `test_checkout_sources` (10), `test_after_update` (101) and `test_owner_result` (9).
- Related passes were `test_owner_change` (62), `test_owner_entry` (3), `test_owner_session` (16), `test_grub_bls` (6), `test_stock_prepare` (7), `test_system_keyboard` (7), `test_tools_local_wiring` (42), `test_ways_back` (56), `test_ways_back_probe` (58), `test_release28_rehearsal` (44) and `test_release29` (46). With `ARESOS_MODEL_SCOPE=slice`, `test_ways_back_model` passed 27 tests and checked 3,190,670 edges across 120,000 processed states.
- The replay and Chrome socket checks repeated step 4’s sandbox `EPERM` failures. `test_owner_equality` had 1 failure in 12 tests, and `test_release29_rehearsal` had 36 failures and 9 errors across 44 tests and their subtests. The standalone guide assertions printed `PASS new routine rehearsal entries and owner guide command equality`. `git diff --check` passed. The password window and the full update route still await the R30 rehearsal.

## Step 4 — Entry and boot check

- The installed fingerprint is checked under the owner lock before recovery and again after ordinary recovery. A superseded toolset leaves the entry, tools and records untouched. `install` can still recover an interrupted tools installation.
- `check after-start` uses the ordinary system checks and records. It skips tools recovery and refuses an unfinished, unreadable or mismatched tools journal before writing any records. The one-shot’s actual reader accepted status 0, the exact PASS line and the private record after a modelled restart. Only contention on the owner lock exits 75. Existing callers either check for any nonzero status or use status 1 for a specific refusal such as sudo cancellation or the stale-entry STOP.
- `check` requires the desktop supervisor on images that ship it and keeps the `foot` check on older images. The physical typing reminder is gone from `check`. `at` resolves its path before changing to `/`. The ways-back ledger and driver map `check after-start` to the existing `check` transition without adding an edge.
- **PLAN-GAP.** The guide walk supplied a synthetic copy of the deleted typing line. The fixture now matches version 8 output. The guides and their physical typing directions still belong to step 6. Only the version 8 fingerprint pins changed in the guides.
- The hosted `test_owner_update.py` fixture now expects the pinned old toolset to refuse after an interrupted entry switch, then follows the live entry to recover. The module was used as a fixture library here. The real-entry test and R30 rehearsal remain for hosted runs.
- Version 8 payload refresh printed `PASS bundle manifest SHA256 186cfbd7ffc4a61b88b5f7b15a518c29a51ab9f0878469b865984b690a59cd82`. Rebinding reported 34 differing files and zero removals. The compatibility fixture uses version 5’s own `at` to preserve its historical bundle. `git diff --check` passed. No files in `.work/` exceed 500 MB.
- Individual discovery with `PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s os/tests -p '<module>.py'` passed 50 modules and 979 tests in those modules. The 62 owner-change, 41 guide-walk, two session-program and one launcher tests passed. With `ARESOS_MODEL_SCOPE=slice`, all 27 model tests passed in 203.819 seconds. The traversal processed 120,000 states, discovered 176,600 and checked 3,190,670 edges.
- Seven modules repeated step 3’s local failures. Python 3.14 and root-only fixtures affected `test_owner_commands` (5 errors), `test_owner_diagnostics` (1 error), `test_owner_export` (1 failure, 2 errors), `test_owner_retained` (1 error) and `test_owner_setup_resume` (6 errors). Sandbox sockets affected `test_owner_equality` (1 failure in 12 tests) and `test_release29_rehearsal` (36 failures and 9 errors across 44 tests and their subtests). `test_inherited_homebrew.py` and `test_sysusers.py` were excluded.

## Step 3 fix round

- The first deployment read probes boot-complete for an open change from an earlier boot. A failed result reaches the private journal before any log read. A second save adds available log text, using this boot’s boot-complete log if the old finalizer log is gone. The deployment list still decides the ending.
- The repeat guard checks closing statuses against archive names and checks legacy references before splitting them. A Help answer for a named unreadable archive carries across release digests. Whitespace is trimmed from systemd properties and an unrecognized result is unknown unless the unit explicitly reports a failed state.
- Added fixtures for both evidence-loss sequences, odd replies, archive damage, cross-release acknowledgement, unavailable reads, both layout recovery commands and every missing private latest-change field.
- **PLAN-GAP.** Tools-install readiness must leave the old tools and their records recoverable until publication. Its read-only preflight probes the unit before reading the deployment list. The published tools save the result and read the optional log in the resolving pass. An install that stops before publication may therefore leave the finish evidence unsaved.
- Version 8 payload refresh printed `PASS bundle manifest SHA256 2a645a85f7a2966b2986be65a2d24faa8782bccf1b4f65c62dd5e152ff478e66`. The current guide and command pins moved with it. `rebind.py pending` reported 32 differing bound files and zero removals. `git diff --check` passed. No files in `.work/` exceed 500 MB.
- Individual discovery with `PYTHONDONTWRITEBYTECODE=1` passed 49 modules and 974 tests in those modules, including all 55 owner-change tests. With `ARESOS_MODEL_SCOPE=slice`, the model passed 26 tests and checked 3,190,670 edges across 120,000 processed states. All seven targeted regression methods failed against the original code.
- The same local fixture failures recurred in `test_owner_commands` (5 errors), `test_owner_setup_resume` (6 errors), `test_owner_retained` (1 error), `test_owner_diagnostics` (1 error) and `test_owner_export` (1 failure, 2 errors). The historical socket fixtures got `EPERM` in `test_owner_equality` (1 of 12 failed) and `test_release29_rehearsal` (36 failures and 9 errors across 44 tests and their subtests). `test_owner_update.py` was unchanged and used only as a fixture library. `test_inherited_homebrew` and `test_sysusers` were excluded.

## Step 3 — Repeat guard and finish errors

### Done

- `update` checks private archives and the open journal under the owner lock, after staging preflight and before login or signature verification. `update again` records the failure IDs and unreadable archive names it answers. A new failed attempt needs a new answer. A clean stop and same-boot continuation keep their existing behavior.
- After a restart, the tools record the boot-complete result and, for staging, the finalizer result. An observed finish failure survives an early `check` refusal. In the boot that observed it, `check`, `title` and `records` save the title and STOP when the target runs. Once a later boot runs the target, or a new change takes its place while it runs, the tools close it as `confirmed-with-finish-error`. The return commands remain available.
- Applied all four items in `DECISION-TOOLS-2.md`. Restored the strict `confirmed` assertion, reported the saved ending during K2 recovery, synced the private tools directory while settling `retire`, and treated an incomplete `last-change.json` as missing.
- The ways-back ledger has one new bit for an unanswered update and checks that it leaves the ways back available. A fixed table covers finish failures with the newest AresOS, the older AresOS and Bazzite running.
- Refreshed the version 8 payload, replaced the current fingerprint in `commands.json` and the guides’ literal command blocks, and regenerated the pending bindings. Historical rehearsal fingerprints remain attached to their own runs.

### Left

- Step 4 adds `check after-start`, exit 75, the early entry and terminal checks, and `cd /`. Step 5 adds the generated lines and reader. Step 6 updates the guides. Step 7 rehearses the sequence on R30.
- The full host-backed model, the hosted OS checks and the VM rehearsal still need to run. The local run uses the model slice and individual test modules.

### Decisions the code doesn't show

- An `again` link is written after its referenced record exists. The guard follows those links even when the clock puts the later archive first by name. A legacy archive without an ID gets a stable ID from its stored content. A named unreadable archive stays answered by that name while it remains unreadable.
- `finish.boot` records the boot that observed the evidence. A failed result stays sticky when the unit is reset within that boot. The later-start decision uses the saved boot ID, and the original evidence goes into the closed result. Recording evidence leaves the original open record’s time and boot intact.
- The finalizer is `complete` when its log has both `Finalized deployment` and `Cleanup complete`. A readable log without both markers is `incomplete`. A missing unit is `unknown`, and an unavailable or empty journal is `no-log`. Only the failed boot-complete unit gates confirmation. If the finalizer supplies no error text, the STOP names the service and its result.

### PLAN-GAPs

- Section 4 lists the result fields and requires different behavior in the failed boot and later boots. `finish.boot` supplies the observation boot even when the unit has been reset or its marker is gone.
- Section 4’s STOP line says the target runs. If a boot-menu choice starts a different deployment, the tools still save the finish evidence and leave the journal open with its existing “in place and has not started yet” result. Replacing it in that state keeps the `in-place-not-started` status and carries the finish evidence into the archive.
- A same-boot reorder that never ran can close as `not-applied`. In that case there was no shutdown of this change to inspect, so `finish` stays null.
- The existing guide-walk tests use the current ledger and expected ordinary staging after a lost finish. The tests now trace the Help refusal and the authorized repeat. The guide wording is still due in step 6.
- The council’s archive finding mentions an `unknown` readable copy. Section 2 sources that copy from the private `last-change.json`. `check` continues using that record, and the repeat guard handles unreadable archives.

### Tests

Ran one module at a time with `PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s os/tests -p '<module>.py'`. Forty-nine modules passed, with 965 tests in those modules.

- **Passed the requested tool and recovery checks.** `test_owner_change` (46), `test_ways_back` (56), `test_ways_back_compatibility` (21), `test_ways_back_reverts` (20), `test_ways_back_probe` (58), `test_owner_sources` (13), `test_owner_bootstrap` (14), `test_checkout_sources` (10), `test_owner_path` (51) and `test_owner_walk` (41).
- **Passed related owner-tools checks.** `test_owner_abandon` (6), `test_owner_artifact_class` (2), `test_owner_capabilities` (6), `test_owner_counter_flush` (7), `test_owner_devices` (6), `test_owner_devices_native` (14), `test_owner_entry` (3), `test_owner_finalize` (9), `test_owner_firmware` (11), `test_owner_format_audit` (4), `test_owner_guard` (12), `test_owner_guide_output` (2), `test_owner_hidden` (11), `test_owner_layout_adapter` (5), `test_owner_media` (6), `test_owner_properties` (6), `test_owner_ps2` (18), `test_owner_reset` (5), `test_owner_session` (16), `test_owner_staged_release` (7), `test_owner_step_limits` (4) and `test_owner_tools` (13).
- **Passed related release and image checks.** `test_cosign_log_class` (4), `test_grub_bls` (6), `test_job_accounting` (11), `test_rehearsal_auth` (9), `test_rehearsal_budget` (6), `test_release27` (41), `test_release28` (94), `test_release28_rehearsal` (44), `test_release29` (46), `test_serial_staging` (19), `test_shell_assertions` (10), `test_stock_image` (29), `test_stock_prepare` (7), `test_system_keyboard` (7), `test_toolchain_mirror` (61) and `test_tools_local_wiring` (42).
- **Model slice passed all 26 tests.** With `ARESOS_MODEL_SCOPE=slice`, the model processed 120,000 states, discovered 176,600 and checked 3,190,670 edges in 178.010 seconds. The module took 199.010 seconds. A separate ledger-only traversal using `starts()`, `steps()` and `reduced()` exhausted 1,211,655 states and 33,498,522 edges in 354.4 seconds, including 244,440 unanswered states. That is 1.26 times the prior edge count. The hosted timeout stays at 35 minutes pending the full run against the tools.
- **Reproduced the same local fixture failures on step 2 (`4dd9482e`).** A temporary archive of that revision produced the same failing cases as step 3 in `test_owner_commands` (5), `test_owner_diagnostics` (1), `test_owner_export` (3), `test_owner_retained` (1) and `test_owner_setup_resume` (6). The failures come from Python 3.14 `pathlib` mocks and root-only fixtures.
- **Sandbox socket errors.** `test_owner_equality` passed 11 of 12. Its historical Chrome fixture got `EPERM`. `test_release29_rehearsal` reported 36 failures and 9 errors across its 44 tests and their subtests after the Chrome and Hub socket fixtures got `EPERM`.
- `test_owner_update.py` now supplies the two Host reads to dependent modules, and its lost-update assertions require Help. Its test module remains for hosted CI. `test_inherited_homebrew.py` and `test_sysusers.py` were excluded as requested.
- `python3 os/owner-tools/bundle.py --refresh` reported `PASS bundle manifest SHA256 f04ae4a463375ec13a1c9e309a9a54789f1448c5cceee550d0030c7c0770f304`. The requested `rebind.py pending` command reported 32 differing bound files and zero removals. `git diff --check` passed. `.work/` contains zero files over 500 MB.

## Step 2 — The owner tools keep a record of how each change ended

Branch `pkg/370-tools` from main `c0188842`. Design: `briefs/370-one-password-update.md` on `briefs/370-one-password`, revision of `81485ca4`, sections 2 and 9 (F1). This branch is the base for steps 3 to 5 and merges into R30's release branch, never directly into main.

## Done

- `os/owner-tools/owner.py`: the change id, `closed` in the journal (K1) and the rename to the archive (K2), both in `archive()`; `outcome()` files a journal that already carries `closed` under its written status; `intend()` keeps the id and `again` of a staging continued in the same boot, and `retried` is gone; `publish()` writes `records/last-change.json` from the journal and `/var/lib/aresos-change/outcome.json` from that; the title saved before `confirmed` (K0); the line "Last change: …"; `finish` is written as null.
- Fix round 1 ([list](FIXES-TOOLS-1.md), [review](REVIEW-TOOLS-1-CODEX.md)): all seven, see "Fix round 1" below.
- Tools version 8 in `history.json`, payload refreshed, the fingerprint moved in `commands.json`, `INSTALL.md`, `OWNER-TOOLS.md` and `EMERGENCY.md` (nothing else in the guides), `rebind.py pending` run after the last change.
- `os/tests/test_owner_change.py` (new): the tests the step asks for. `test_ways_back_model.py` also judges the id and the readable copy on every executed edge, and the ledger has the design's added rule: the first check after a start closes the open change or leaves it as it was.

## Left, in order

1. **The hosted run.** `test_owner_update.py` was changed (fixtures, the version pin, one assertion about the new line) and never run here, because it reaches the real updater. The full ways-back model as well.
2. **Step 3.** The finish error goes into the journal's field `finish` and into `closed.finish` (`archive` writes null there today; `public` already copies it into both files). `change_id` already leaves `finish` out. The repeat guard can read `closed.status` and `change` from the archives. `intend` keeps `again` but nothing writes it yet.
3. **Version 8's routine lines on a real machine (gap of fix 7, for steps 5 and 7).** No rehearsal has run them. The published folder and tools lines run in bash over this payload in `test_owner_bootstrap`, with stand-ins for the laptop's paths, `sudo`, the password window and the install. The export line is only compared with the one 22d ran. R30's walk must run all three whole, and then replaces the fingerprint substitution in `test_owner_equality`. Step 5's new lines need the same.
4. **Step 5.** Every change of the tools moves the fingerprint again: `bundle.py --refresh`, then replace the old one in the four files above, then `rebind.py pending`.
5. **Step 7.** With no change open, `check` and `title` say again how the last one ended. A VM walk that refuses the word "confirmed" must allow exactly that dated line: `nothing_confirmed` in `os/ci/owner_vm.py` does, and the one place that needed it uses it.

## Decisions the code doesn't show

- **The order is always journal, `last-change.json`, copy,** and K2 only after the first two hold the final status. If `last-change.json` can't be written, the word STOPs like it does without its journal, and the journal stays. If the copy can't be written, the word prints one line more and goes on.
- **A cut between the journal and `last-change.json`** leaves `last-change.json` and the copy one step behind, and the journal there.
  - After B2 they name the older change, or are missing. The new change is open in the journal and nothing has been staged or reordered. The next word that reads the list (`check`, `title`, `records`, `reboot`, `prepare`, `switch`, `update`, `previous`, `forward`, `rollback`, `keep-stock` or `layout`) first writes both as `open`. Then it does what it does after any cut intent: it closes the change as `not-applied`, or, in the boot that began an update, `update` continues it under the same id and every other word STOPs and names `update`.
  - After K1 they still say `open`. For a journal of version 7 they name an older change or are missing. The journal carries `closed`. The same words write the final status into both, with the boot and time of K1, and file the journal. The tools install does it too, after publication.
  - Until then the one-shot of step 1 is due because the journal is there, so nothing is skipped.
- **The record writes nothing new:** turning the intent into the record changes none of the fields of `last-change.json`, so it has no write of its own there. Every word that makes a record has read the list or begun the change before, so the file is already right.
- **`publish()` runs in `outcome()`, before a word's own checks can STOP it.** The design says "when a word reads the list"; a word that STOPs on its own check never reaches its end.
- **The copy has mode 0444 until both folder syncs have passed, then 0644.** New bytes can be read before the sync and still be lost in a power cut. The next word compares the content and the mode, so it writes such a copy again, also after the process was killed in between. `ares` can read it all the time.
- **The folder gets 0755 in the `mkdir` itself** (the umask is opened for that one call). A `chmod` afterwards could be cut off, and a folder of another mode is never changed and never used.
- **A damaged `last-change.json` counts as none.** An open change writes it again at once. Without a journal nothing is shown until the next change; the one-shot says in the log that it can't be used.
- **An open change has the boot and time at which `last-change.json` first said so.** The journal itself holds no time before it is closed. Later writes keep them, since only the other fields are compared.
- **The journal's schema is still checked before `closed`.** A journal of unknown tools is refused with nothing changed, also a closed one.

## PLAN-GAPs

1. **A walk in `os/ci/owner_vm.py` refused the new line** (the old `ways-back` rehearsal, after a boot-menu start of plain Bazzite). The design names no CI file for step 2. One word group changed there, and the same in `test_ways_back_probe.py`.
2. **Closed by fix 1.** A copy that failed throughout a change is now made from `last-change.json` by the next word that reads the list, also for a journal of version 7.
3. **`docs/INSTALL-STATUS.md` keeps version 7's fingerprint in package 331's row,** as evidence of what the rehearsal ran. Two tests tied that row to the payload here. They now take it from package 331's own bindings.

4. **`test_owner_equality` walked HEAD as release 29's candidate,** which is version 5's program with new data. That can't hold once the program changes. It now walks version 7 at `c9d9a57f` and compares the lines with only the fingerprint replaced. R30's walk (step 7) replaces this.

5. **An export to a used stick refused the new private file.** The design says that exports need no change, which held while the new files lay outside the records. `last-change.json` lies in them and changes with every change, so it joined the short list of records that an export may replace (`os/owner-tools/media.py`, one name). `test_owner_change` exports three times to one stick. This also moved `media.py` in the payload, so `test_ways_back_compatibility` takes it from version 5 when it rebuilds that bundle.

## Fix round 1

| Fix | Where | Test that fails without it (`test_owner_change` unless named) |
|---|---|---|
| 1. The latest change is kept privately | `publish`, `latest`, `last_change` | the cut tests of `ClosingTest`, `BeginTest` and `OldJournalTest`; `test_without_last_change_json_*`; `test_a_later_change_is_shown_also_when_every_one_of_its_copies_failed` (both cases of the review); `LatestTest`; `AfterUpdateTest` (step 1's own reading functions) |
| 2. A failed copy is a line | `publish`, `main`, `update_tools` | `test_main_passes_and_prints_one_line_more`, `test_a_failed_copy_is_one_line_and_the_next_command_writes_it`, `test_a_copy_that_cannot_be_written_is_a_line_of_an_install_that_passes` |
| 3. A failed folder sync is a failed copy | `show` | `test_a_copy_whose_folder_could_not_be_synced_is_written_again`, `test_a_new_folder_whose_own_name_could_not_be_synced_*` |
| 4. The id in the archive's name | `archive` | `test_two_changes_filed_in_the_same_microsecond_keep_both_archives`, the export test (old and new names) |
| 5. No mode change on an existing folder | `public_folder` | `test_any_other_folder_is_left_alone_*`, `test_the_folder_has_its_mode_from_the_first_moment_*` |
| 6. The neutral boot | `nothing_confirmed` in `os/ci/owner_vm.py` | `test_ways_back_probe`: `test_a_neutral_boot_may_hold_only_the_dated_line_about_the_last_change` |
| 7. What the equality test covers | its name and docstring | `test_owner_bootstrap`: `test_the_published_tools_line_accepts_exactly_this_payload`, and the folder line's test runs the published line |

**Places that find an archive by name (fix 4):** in the tools none is left, since the search went. The exports copy every `*.json` of the records, whatever its name. `os/ci` reads only `outcome-pending.json`; its reader of command records looks for names ending in `-<word>.json`, which no archive has. The tests split at `-outcome-`, which both forms have.

**`AfterUpdateTest` runs step 1's program,** not a copy of it: from this tree once it is here, until then from git at `2128ce01` (branch `pkg/370-after-update`, which the hosted run fetches with all others).

## Tests

Run here one module at a time on 2026-12-03, with the committed code, payload and bindings of fix round 1:

- **Green:** `test_owner_change` (31), `test_ways_back` (56), `test_ways_back_compatibility` (21), `test_ways_back_reverts` (20), `test_ways_back_probe` (58), `test_owner_sources` (13), `test_owner_equality` (12), `test_owner_bootstrap` (14), `test_checkout_sources` (10), `test_owner_path` (51), `test_owner_walk` (41), `test_release29_rehearsal` (44), `test_release28_rehearsal` (44), `test_tools_local_wiring` (42), `test_release29` (46), `test_release28` (94), `test_release27` (41), and 31 smaller modules that read the tools, the guides or the harness.
- **`test_ways_back_model`, slice: green (26).** 173,130 states found and 3,185,862 edges, as before the fixes. The tools over the full model are the hosted run's job.
- **Red here, and the same tests red without the fixes** (test code against Python 3.14, root-only fixtures): `test_owner_commands` 5, `test_owner_setup_resume` 6, `test_owner_retained` 1, `test_owner_diagnostics` 1, `test_owner_export` 3.
- **Mutations in a temporary copy, all caught:** 22 of `owner.py` and `media.py` by `test_owner_change` (among them the copy before `last-change.json`, K2 before it, no folder sync in the writer, no id in the name), 3 of `os/ci/owner_vm.py` by `test_ways_back_probe`, 2 of the published lines by `test_owner_bootstrap`.
- **Never run:** `test_owner_update` (changed here only in one comment since the review), `test_inherited_homebrew`, `test_sysusers` (not on this laptop), and the other `os/tests` modules.

## Reviews of steps 3 and 4

- Step 3, first version `ecd1823b`: Claude Opus 5.5 SAFE, Codex gpt-6.2-astra NOT SAFE; fixes in FIXES-TOOLS-3.md, built by Codex.
- Those fixes and step 4 (`849c7874`, `f11dd7cb`, head `357a434e`): a fresh Claude Opus 5.5, SAFE. It ran 1,800 random histories against `ecd1823b` with no unintended difference, 100 states of an unfinished tools install through `check after-start` with the tools byte-equal, and 28 deliberate breaks, all caught.
- Known limits from it: a finish error is not saved while a tools install is unfinished; a link to a missing toolset is refused rather than repaired when a folder is started directly; a busy lock and a superseded toolset leave no private record, so step 7's walk must not wait for one; an unreadable systemd in the failed start counts as `unknown`, as the design says.
- The laptop, 2026-12-03, step 5's reader as the ordinary user: `not confirmed yet`, "outcome.json is missing", with R29's digest. Right: R29's update was made by version 7, which writes no outcome.
