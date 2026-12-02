# B370 step 2: the owner tools keep a record of how each change ended

Branch `pkg/370-tools` from main `c0188842`. Design: `briefs/370-one-password-update.md` on `briefs/370-one-password`, revision of `81485ca4`, sections 2 and 9 (F1). This branch is the base for steps 3 to 5 and merges into R30's release branch, never directly into main.

## Done

- `os/owner-tools/owner.py`: the change id, `closed` in the journal (K1), the readable copy, the rename to the archive (K2), all in `archive()`; `outcome()` files a journal that already carries `closed` under its written status; `intend()` keeps the id and `again` of a staging continued in the same boot, and `retried` is gone; `publish()` and `/var/lib/aresos-change/outcome.json`; the title saved before `confirmed` (K0); the line "Last change: …"; `finish` is written as null.
- Tools version 8 in `history.json`, payload refreshed, the fingerprint moved in `commands.json`, `INSTALL.md`, `OWNER-TOOLS.md` and `EMERGENCY.md` (nothing else in the guides), `rebind.py pending` run after the last change.
- `os/tests/test_owner_change.py` (new): the tests the step asks for. `test_ways_back_model.py` also judges the id and the readable copy on every executed edge, and the ledger has the design's added rule: the first check after a start closes the open change or leaves it as it was.

## Left, in order

1. **The hosted run.** `test_owner_update.py` was changed (fixtures, the version pin, one assertion about the new line) and never run here, because it reaches the real updater. The full ways-back model as well.
2. **Step 3.** The finish error goes into the journal's field `finish` and into `closed.finish` (`archive` writes null there today; `public` already copies it). `change_id` already leaves `finish` out. The repeat guard can read `closed.status` and `change` from the archives. `intend` keeps `again` but nothing writes it yet.
3. **Step 5.** Every change of the tools moves the fingerprint again: `bundle.py --refresh`, then replace the old one in the four files above, then `rebind.py pending`.
4. **Step 7.** A VM walk that looks for the bare word "confirmed" must look for "confirmed after the restart": with no change open, `check` and `title` now say again how the last one ended. `os/ci/owner_vm.py` had one such place and is changed.

## Decisions the code doesn't show

- **The copy is renewed when a word reads the list, not only at its end.** The design says "at the end of every word that reads the list". A word that STOPs on its own check never reaches its end, so `publish()` runs in `outcome()` first. A copy that failed is tried once more at the end, before the STOP.
- **K2 also happens when the copy could not be written** ("nothing in the journal depends on it"). The next word then finds the archive by its id, because the copy still says `open`. The exception is below (gap 2).
- **`unknown` is looked up again at each word,** so a copy becomes right when its archive can be read again. It is written once, not every time.
- **An open journal's copy has the boot and time at which the copy was written.** The journal itself holds no time before it is closed. Later writes keep them, since only the other fields are compared.
- **The journal's schema is still checked before `closed`.** A journal of unknown tools is refused with nothing changed, also a closed one.
- **`main` prints the word's own lines before the STOP about the copy,** and the private diagnostic holds them too.

## PLAN-GAPs

1. **A walk in `os/ci/owner_vm.py` refused the new line** (the old `ways-back` rehearsal, after a boot-menu start of plain Bazzite). The design names no CI file for step 2. One word group changed there, and the same in `test_ways_back_probe.py`.
2. **A copy that failed both at B2 and at the close of the same change is not repaired later,** and neither is one for a journal of version 7 whose only copy failed. There is no journal then, and the copy is missing or names an older change, so no word knows an id to look for. The word that closed the change STOPs and says so. The reader then says "not confirmed yet", and the next change writes a new copy. Harm: one look by Help.
3. **`docs/INSTALL-STATUS.md` keeps version 7's fingerprint in package 331's row,** as evidence of what the rehearsal ran. Two tests tied that row to the payload here. They now take it from package 331's own bindings.

4. **`test_owner_equality` walked HEAD as release 29's candidate,** which is version 5's program with new data. That can't hold once the program changes. It now walks version 7 at `c9d9a57f` and compares the lines with only the fingerprint replaced. R30's walk (step 7) replaces this.

## Tests

Run here one module at a time (2026-12-02/03), all with the committed `owner.py` and payload. The last edits after some of them touched only `test_owner_equality`, `test_owner_change` and the waiting list, and those modules, `test_checkout_sources` and `test_ways_back_probe` ran again afterwards:

- **Green:** `test_owner_change` (21), `test_ways_back` (56), `test_ways_back_compatibility` (21), `test_ways_back_reverts` (20), `test_ways_back_probe` (57), `test_owner_sources` (13), `test_owner_equality` (12), `test_checkout_sources` (10), `test_owner_path` (51), `test_owner_walk` (41), `test_release29_rehearsal` (44), `test_release28_rehearsal` (44), `test_tools_local_wiring` (42), `test_release29` (46), `test_release28` (94), and 36 smaller modules that read the tools, the guides or the harness.
- **`test_ways_back_model`, slice: green (26).** 173,130 states found and 3,185,862 edges. The reference ledger alone was also explored in full, without the tools, before and after the change: 967,215 states and 26,519,328 edges both times, and the added rule holds in all of them. The tools over the full model are the hosted run's job.
- **Red here, the same number on main and for the same reasons** (test code against Python 3.14, root-only fixtures): `test_owner_commands` 5, `test_owner_setup_resume` 6, `test_owner_retained` 1, `test_owner_diagnostics` 1, `test_owner_export` 3.
- **21 mutations of the new code** (no K1, K2 without the copy, a lookup by date, modes left to the umask, a preflight that publishes, and so on): `test_owner_change` fails on each.
- **Never run:** `test_owner_update`, `test_inherited_homebrew`, `test_sysusers` (not on this laptop), and the other `os/tests` modules.
