# Verdict: one password per update (B370)

Council of 2026-12-02: approval (Codex Astra), states and boot (Codex Sol), owner (Claude Opus 5.5). Blind round, then a cross-check. All four ended with **READY WITH THESE FIXES**. The lead settled the differences below. The design takes these decisions before anything is built.

## What stands

One password for tools, check and update. The line is a generated one like `tools-routine`. The restart is a question without a window. The check after the restart is a root one-shot in the image. Package 43 gives only D19, `cd /` in `at`, and `check-routine`.

## Fixes the design takes

- **F1. A change's outcome is kept.**
  - Each change gets an id when its intent is written. When a journal is closed, on every path (survey, title, tools install), the tools first write the outcome with the existing fsynced writer, then remove the journal. The refreshed title is saved before `confirmed` is recorded.
  - The outcome holds change id, kind, target digest, status, boot id and time. It is readable by `ares`, so it lives outside `/var/lib/ares` (mode 0700), in a root-owned folder `ares` cannot change.
  - `not applied` (found after a restart) stays apart from a clean stop (`stopped-not-applied`) and a refusal before any change. An open change replaces the display of an older outcome. Older ones print with their date.
  - Journals that tools version 7 wrote have no id and must still close correctly.
- **F2. The repeat guard is in the tools, not in shell.** Under the lock, after the survey and before staging, `update` looks at the latest update attempt for its own digest in the archives. If that was `not applied` after a restart, it refuses. `previous` or `forward` in between does not clear this. Help's repeat is a generated window line with its own label; it waives only this refusal. A clean stop, such as a network failure, needs no Help. The `grep` goes.
- **F3. One approval, one fingerprint.** Every word after `install` is called by the installed entry of exactly this fingerprint. The existing check that it is still the current one runs before anything is settled or started.
- **F4. The one-shot.**
  - It runs `check` only. It stays due while a journal is open or the latest change has no published health result, so a cut or a console `title` cannot silence it.
  - Its health result names the change id and the running digest, and the boot it was seen in. Claude judges by change and digest, not by boot.
  - An unfinished tools installation is recognised by its journal's phase, under the lock and before `settle_tools`, and refused. It retries only a busy lock.
  - It has the keymap unit's shutdown conflict and ordering, and a hard time limit.
- **F5. The desktop must answer.** The supervisor's status is asked as `ares` (it refuses other users). `ok: true`, not in failure recovery, and an active guardian are required. Account setup counts as healthy. Minecraft being open is not required. A missed deadline makes the health "not confirmed yet" and does not touch the deployment outcome.
- **F6. A failed finalization is not a success.** `ostree-boot-complete.service` reads and deletes the failure marker early in the next start, and fails when there was one. Before any path records `confirmed`, the tools require that this unit has not failed in the current boot.
  - Seen on the laptop after the real R29 update: the unit was skipped because no marker existed, and the previous boot's journal holds "Finalized deployment" and "Cleanup complete".
  - The tools also record what the previous boot's finalizer said. A missing journal is noted, not treated as a failure. Two seats wanted missing evidence to leave the update unconfirmed. The running digest is already the positive proof; what a missing log leaves open is leftover cleanup, which is low harm.
- **F7. No `export` in the line.** After a pass its copy in `/run` is lost at the restart, and after a STOP it is never reached. The full records stay inside, and `export-routine` stays for failures. This removes the stick disclosure and the exception for the restart question. The new outcome file must not make a later export to an already used stick refuse.
- **F8. Silence means not confirmed.** At the go, before staging, Claude posts one item for the owner's phone: not confirmed yet, and what to do if Windows or the old version appears. Only a confirmation, a failure he has seen, or Cancel closes it. The message that asks for his go says three things: a normal shutdown after this tries to finish the update, which installed release that removes, and to keep the laptop plugged in because the screen can stay black for up to 10 minutes.
- **F9. F12 stays for R30.** No BootNext and no `start-once`. Whether it is ever built depends on one supervised try on the laptop, with the owner's OK, after R30.
- **F10. The restart.** After his yes Claude looks again for a running owner command and a tools stick, then restarts with the plain command. A refusal is told to him and the update stays staged. After any STOP there is no restart question until Claude has looked at the cause.
- **F11. "Claude's session ends during the line"** means the update may be ready with nobody watching. The line's output goes to a file from the start.

## Known limits, accepted by the lead

- Git replacement refs and an oversized tools folder: both need a hostile program already running as the owner (accepted in 22d).
- An owner command started at an open root console while the restart question waits. It needs a second person or his own hands. No shutdown inhibitor is built.
- The removal Claude announced is not compared again under the staging lock. Only another approved change could alter it in those minutes, and the tools print the real one.
- Automatic cleanup when saving the title fails after staging. The STOP blocks the restart question, and F8 has told him what a shutdown does.
- An expired registry token costs a console visit and several passwords. Claude asks for its expiry date before the go.

## The owner's calls

- F12: no question now (F9).
- Ask before the restart: he answered on 2026-11-16 ("Yes this is the common way"). It stays a question.
- The window's line: `AresOS owner tools <8 characters>: update to AresOS 30`, after his own wish for plain "update" and version numbers. He is shown it before the rehearsal.

## The lead's answers to revision 2's open points (2026-12-02)

1. **`confirmed-with-finish-error` is right.** The running digest proves the release, and the finish error stays on record and STOPs in the start that saw it. A later start may close it under that name. It must never read as plain `confirmed`.
2. The smaller readings are accepted: F2 links attempts by change id; `update again` has its own window line; F4 is `check after-start` with its own status for a busy lock; in F5 `STARTING` counts only once it has settled, and `RECOVERY` only with the reason `quit`.
3. **Add a probe to build step 1.** Its throwaway build's VM pass runs the tools' read-only commands (`rpm-ostree status --json`, `bootc status --json`, `dumpkeys`, `sfdisk --json`, `efibootmgr -v`, `lsblk`) from a root service with the one-shot's settings, on the enforcing system. A refusal there would change the design, so it must show before step 2 is far along.
4. Restarting from a Claude started on the phone: the menu's restart is enough as the fallback.

## After confirm check 2: the design is READY (the lead's decision, 2026-12-02)

Confirm check 2 (Codex gpt-6.2-sol xhigh, on `387613fd`) said CHANGES-NEEDED with six findings, again about cuts between two steps. A third round would go one level deeper into code that does not exist yet, so the lead settled them by harm, and the steps' own reviews (both model families, with the code and the cut tests) are the next check.

| Finding | Decision |
|---|---|
| `previous` cut before the copy is renewed: the copy still says R30 confirmed | No harm: R30 was confirmed, it runs, and the return never happened. |
| A wrong clock picks the wrong archive | Taken: the copy finds the archive by the change's id, never by date. |
| A cut during the cleanup after a clean stop | Known limit 8: one more yes from Help. |
| An unreadable archive stops `check` before `update again` | Taken: it is skipped, and the copy says `unknown`. Archives of version 7 need no id here: the guard asks only for this bundle's own release, which version 7 never installed. |
| The one-shot reads one toolset and starts another | Taken: the link is resolved once, and that toolset's own `at` is started. The version number in between steps 2 and 4 exists only on the branch. |
| A finish error is lost if the first check stops early | Taken: it is stored before any other check. |
| K2 in the tools install's preflight | Taken: K2 stays inside `archive()`, which the preflight already replaces. |

For every review of steps 1 to 5: look hardest at these places, and at each pair of writes in the table of section 2.
