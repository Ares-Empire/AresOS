# Round 2: cross-check

The blind round is over. Its answers are `round-1-approval.md` (Codex Astra), `round-1-states.md` and `round-1-boot.md` (Codex Sol) and `round-1-owner.md` (Claude Opus). All four said READY AFTER FIXES. Read the other three.

**Your task, in at most 500 words:**
1. For each lead proposal below: does it close the finding, is it the smallest fix, does it open something new? Answer `agree`, `change to …` or `refuse`, with the evidence (file and line, or a throwaway run).
2. Name any blocking finding of another seat that is wrong, or that is a known limit by the bar in QUESTION.md (real harm times real likelihood on one owner's laptop), and say why.
3. End with `READY WITH THESE FIXES` or what still blocks.

This is not a new hunt. Add a new finding only if a proposal itself causes it.

## The lead's proposals

- **P1, one durable outcome.** The root of most findings (approval 2 and 3, states 2 and 3, boot 1, owner 2) is that the tools say a change's outcome once and then forget it. Tools version 8 writes `last-outcome.json` (change id, kind, target digest, `confirmed`, `not applied` or `unfinished`, boot id, time) by rename, before the journal is archived, wherever the journal is archived (the survey, the title, the tools install). It is replaced only by the next change's outcome. `check` and `title` print it every time.
- **P2, the repeat guard lives in the tools.** `update` refuses when the last outcome for the same target is `not applied`, unless it is called as `update again`. The generated line never says `again`. Help does. This replaces the `grep` in the shell script.
- **P3, one approval, one fingerprint.** Every word after `install` runs through the installed entry of exactly this fingerprint and must still be the current one under the lock. If it is not, STOP.
- **P4, the automatic check stays small.** The one-shot runs `check` only (no `records`), refuses when a tools installation is unfinished instead of settling it, retries only a busy lock, has the keymap unit's shutdown ordering and a hard time limit. Its readable result is a copy of `last-outcome.json` plus this start's `PASS` or `STOP` of the health check, as two separate statements. Claude judges by release digest, not by boot.
- **P5, a desktop that answers.** For the automatic confirmation the supervisor must answer its existing status request. A missed deadline is "not confirmed yet", never PASS.
- **P6, failed finalization.** Before it reports `confirmed`, `check` looks for the previous shutdown's finalization failure (OSTree's failure marker, or the unit's result in the previous boot's journal). Name which of the two is reliable here.
- **P7, export stays local.** The line's `export` never writes to a stick. After any STOP there is no restart question until Claude has looked, with the one exception that the release is ready and only the local copy failed.
- **P8, silence means not confirmed.** At the go, Claude posts an item for the owner's phone that says AresOS 30 is not confirmed yet and what to do if Windows or the old version appears. Only a confirmation, or a failure he has seen, closes it. Before the go Claude also says that any normal shutdown afterwards finishes the update, and which installed release it removes.
- **P9, F12 stays for R30.** No BootNext, no `start-once` word. A separate supervised try on the laptop, with the owner's OK, decides whether it is ever built.
- **P10, the restart.** Claude restarts with the plain unprivileged command after his yes. A refusal (second login, inhibitor) leaves the update staged and is told to him. Approval 5 and states 5 ask whether another owner command could be running: Claude checks for one first, and it would have needed his password.
- **Known limits, not fixed:** approval 6's Git replacement refs and oversized folder (they need a hostile program already running as the owner, which 22d accepted); a typed console word racing the one-shot beyond the existing lock.
