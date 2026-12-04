# Fix round 1 for step 2

From the Codex gpt-6.2-astra (high) finder on `0b12aee9`, NOT SAFE: [REVIEW-TOOLS-1-CODEX.md](REVIEW-TOOLS-1-CODEX.md). The design is changed in the same places (`briefs/370-one-password`, section 2).

## Fix

1. **The latest change is kept privately** (finding 1). `last-change.json` in the private records, written with the journal (B2, the record, K1) and always before K2, with the fields of `outcome.json`. `publish()` makes the copy from it whenever they differ. The search for an archive by id, `unknown` from an unreadable archive and what else only served that search go. PLAN-GAP 2 closes with it.
   - A journal of version 7 or 2 that is closed writes it too. Without the file and without a journal nothing is published.
   - The tools install's preflight writes neither.
   - The "Last change" line comes from it, after the last try to renew the copy (the review's nit).
2. **A failed copy is a line, not a STOP** (finding 5). The word's result, its lines and its exit status are as without it. The next word that reads the list tries again.
3. **A failed folder sync counts as a failed copy** (finding 3), so it is written again and not taken as good because the bytes are visible. Test it: today removing the sync passes all 21 tests.
4. **The change's id in the archive's name** (finding 4): `<time>-<change>-outcome-<status>.json`. Check every place that finds archives by name, also in os/ci and in the exports, and that archives of older versions are still read.
5. **No mode change on a folder that exists** (finding 6). One that isn't root's, 0755 and a real folder is left alone, and the copy counts as failed.
6. **The neutral-boot check accepts only the exact dated "Last change" line** (finding 7), and refuses every other "confirmed". The same in its probe test.
7. **`test_owner_equality` says what it covers:** the walk runs version 7's command. Add the missing coverage of version 8's own generated lines where that is possible now, or name the gap in PROGRESS-tools.md for step 5.

## Not fixed, known limits

- **Finding 2,** a refused reorder that later reads `confirmed`: it needs a second root program that reorders the installed systems within the same moment, and a full disk at K1. Nothing on the laptop does that, and only he could start it with his password. Version 7 behaves the same.
- The same for a disk that fails every write: the private journal is on the same disk as the copy, so the word STOPs on the journal first.
