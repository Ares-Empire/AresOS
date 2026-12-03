# Seat: the owner's experience and the smallest plan (Claude Opus 5.5, blind round)

Read code and docs and did a few plain file reads as `ares`. No owner tool ran.

## Gaps, most severe first

**1. A failed or unconfirmed update looks fine until the right Claude session happens to look. Blocking.**
- Scenario: he says "later" and shuts down in the evening, and the finish fails. Next time R29 starts with its normal desktop. R29 has no unit and writes no file. The note waits for "the topic's next session", but he opens Claude for something else or only reads his phone. The last thing he heard was "ready".
- Harm: exactly the bar's "unconfirmed update that looks fine". Known limit 3 covers only "a STOP after the restart", not R29 coming back.
- Fix (text only): before the restart question Claude posts a `board ask` action that stays in "For you" until Claude closes it: "AresOS 30 is not confirmed yet. If Windows appears: restart, F12, Bazzite. Then open Claude and say 'check the update'." Only a confirmation, or a reported failure he has seen, closes it. Step 6 of his story says that no message means not confirmed.
- Check: a guide test for the item and its closing rule; the rehearsal's failed-update stage must leave it open.

**2. The day after a good update the rules ask for a needless second password, and an old PASS can be misread. Blocking.**
- Scenario: R30 confirms itself on its first start and he doesn't open Claude. On the next start the journal is closed, so the unit is skipped (the design's own stage 6). `last.txt` then holds yesterday's boot id. Section 5 says "no `last.txt` for this start: unknown: `check-routine`".
- Reverse case: `/var/lib` is shared between releases. In R31's update, R30's old PASS is still there.
- Harm: a second password in a normal case, or a false "all well".
- Fix: judge by the change, not the boot. The file names the confirmed release digest, and Claude compares it with the running and announced digests.
- Check: reader-rule tests for a second start, an old PASS from an earlier release, and R29 running with R30's file.

**3. "Claude's session ends during the line" is probably described wrongly. Should-fix.**
- Claim: the table says the tools then stop the update themselves.
- Code: the stop routine needs a signal, a failure or the time limit (`owner.py:1822-1841`). A vanished reader is none of these, because `say()` swallows the broken pipe (`:512-517`). From reading, not a run: a dead Claude, as `ares`, also cannot signal the root process. So the update most likely finishes staging with nobody watching.
- Harm: his next ordinary shutdown installs R30 without the restart question. He gets an unexplained long black screen and may force the laptop off.
- Fix: correct the row to "may be ready; look first"; write the output to a file from the start, not through a pipe to Claude; post the board item from gap 1 at the go, not at the end.
- Check: the rehearsal kills the caller during `update` and records what is staged.

**4. "Later" and walking away need two more sentences. Should-fix.**
- "Later": sleep is disabled (`os/ci/polkit-review.json:237`), so an unplugged laptop drains and loses the staged release. Recovery costs two more passwords. Claude should say: "Keep it plugged in. The next shutdown or restart finishes the update and can stay black for up to 10 minutes."
- "Restart when it's ready": without BootNext this lands an absent owner in Windows. Offer it only with BootNext. The restart question should also ask him to save open documents, because only Minecraft is saved for him.

**5. The expired-token cost is understated. Known limit; correct the text.** It is the first window, the recovery login, possibly `sudo -i`, a new token typed at a console, then a second window: four or five secrets. Keep the question about the expiry date before the go.

## Passwords
Normal or "later": 1. Claude dies midway: 1 if staging finished. Battery dies before the restart: 3. R29 returns by itself: 2 to diagnose, 3 to repeat. Expired token: 4 to 5 secrets. The day after, as written: 2, should be 1.

## Is it the right and smallest plan?
- Root one-shot: keep it. Without it Claude can only say which release runs.
- Open points 4 and 6 are answered: as `ares`, plain file reads of `/proc/cmdline`'s `ostree=` link and the deployment's `.origin` show R29 (`c00eda36...`) running, with R28 and stock also installed. So Claude can recognise "R29 came back" with no password. Make this its first look in section 5.
- Package 43: the split is right. Build order: right. Step 4 must not hold R30.

## The three calls
- Call 1 (F12) is his. Ask for one supervised try first: one password, one restart. If the Lenovo ignores it, the new word, the model row and the harness rule are never built.
- Call 2 (restart) is answered: 2026-11-16, "Yes this is the common way" (43's `DESIGN.md:508`).
- Call 3 (window line) isn't worth a question; option A fits his earlier answer (`:480`).

## Claims checked and right
1. Today's `check` requires `foot` (`owner.py:2017`). 2. `check` closes the journal once the target runs (`owner.py:1549-1552`). 3. The image allows `ares` to restart without a password (`os/ci/polkit-review.json:115-118`); whether a phone-started Claude counts as an active session stays open.

## What I would drop
`records` in the one-shot (its output is thrown away, and `check` already verifies the disks and refreshes the title: `owner.py:1567-1572`); calls 2 and 3; step 4 from R30 unless the supervised try works first.

READY AFTER FIXES: the one-password line and the root check are right, but silence must mean "not confirmed", and the result must be judged by release, not by boot.
