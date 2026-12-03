# B370 step 2: the owner tools keep a record of how each change ended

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
