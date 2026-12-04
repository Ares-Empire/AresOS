# Fix round for step 3

Two finders on `ecd1823b`, blind to each other:
- Claude Opus 5.5: SAFE. 2,050 random sequences against the guard, 2,600 against step 2's code for the ways back, 33 deliberate breaks. Minor points only, taken below.
- Codex gpt-6.2-astra (high): NOT SAFE, [REVIEW-TOOLS-3-CODEX.md](REVIEW-TOOLS-3-CODEX.md).

## Fix

1. **The finish error is kept before anything else can fail** (Codex 2, reproduced). For an open journal of an earlier boot, the first thing a word that reads the list does is ask `ostree-boot-complete.service`. If it failed, that fact is saved in the journal at once, before the deployment list is read and before any log is fetched. The log text is added in a second save. Whether the change is in place, and how it closes, is still decided by the deployment list alone. Kept evidence of a change that turns out `not-applied` stays in its archive, as today.
2. **Archives are checked before they are used** (Codex 1). A closing status that differs from the file's name, or an old record whose `reference` is not a text, counts as an unreadable archive: plain `update` refuses and names the file, `update again` answers it.
3. **An answer for an unreadable archive holds for every later release** (Opus). Collect the `again` entries of all update records before looking at the release.
4. **Odd replies** (Codex minor): strip white space. A result that is neither success nor a known failure is `unknown`.
5. **The error text** (Opus): when the old start's finalizer log is gone, take the text from this start's log of `ostree-boot-complete.service`.
6. **Tests that are missing:** `layout finish` and `layout abandon` with a finish error (they must not stop on it); a `systemctl` read that raises Stop and a `journalctl` that times out, in every word and every way back; each missing field of `last-change.json`; both sequences of fix 1.

Not taken: paths in the error text. ostree names system paths there, and the same text is in the system log.
