# After the final review (the lead, 2026-12-04)

Two reviewers read 0cdfe192 side by side while the qualifying rehearsal 47270392161 ran on it: Claude Fable 5.2 (**SAFE**, two material points) and Codex gpt-6.2-astra (**NOT SAFE**, one blocking and two material points). All are about words in the guides. Claude wrote the fixes; Astra checked them: 02dd10f1 NOT SAFE for two leftovers, **6620c861 SAFE**.

| Point | From | Done |
|---|---|---|
| The phone item is there before the password window, but its advice to restart holds only after the restart began | Astra, blocking | The item and the emergency card say first: before Claude asks, leave the laptop on. One wait of 10 minutes after it. |
| A healthy AresOS 30 can stay at `not confirmed yet` for that start, with no next step | both | One more normal start, and when it is right |
| AresOS 30's own check can close the change first; the console then says `Last change: …: confirmed` | Astra | Counts at the three checkpoints; the output test takes the line from the tools |
| Two Chrome folders after going back and forward again | Astra | What each holds, which one goes back, nothing deleted |
| The reader loads `aresos-after-update` from the checkout | Fable | A check at the merge: on main it differs only in `judged()`, which the reader doesn't use (compared at 3abe5597) |
| New token with old tools, a window that stays open, the sentence about a closed world | Astra, limits | Corrected |

**The rehearsal isn't repeated.** It runs the tools payload, the generated lines, `docs/OWNER-TOOLS.md`, the records, the image and the driver; all are byte-equal between 0cdfe192 and 6620c861, and so is every command block in the guides. Astra agrees. The receipt stays with 0cdfe192. Bound files that differ from it, words only: `docs/INSTALL.md`, `docs/EMERGENCY.md`, `os/tests/test_owner_path.py`, `os/tests/test_owner_guide_output.py`. The pin needs green full checks on its final head.
