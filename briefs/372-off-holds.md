# 372: the closed world stays closed (HOME-OUTSIDE step G2)

**Goal.** When the owner closes his world, it stays closed, whatever dies in between: no black session after an
interrupted logout, no world that starts again after a stop, no yesterday's quit in today's login. Later steps add the
part he can't reach yet: OFF, `world off` and `world on`.

**Design:** `docs/design/GATE-2-OFF.md`, decided by a council (`reviews/councils/2026-12-02-gate-2/VERDICT.md`, the
checks beside it). The note says what to build. This brief says in which pieces and what each must show. Where the
two disagree, the note wins; say so in the report. Line numbers in the note are from `6042e67e`; follow the names.

**Lead:** `linux-hub`. `linux-aresos` reads every diff in `os/` before merge. The design is settled: a builder who finds it
wrong stops, writes the sequence in `reviews/372-off-holds/PROGRESS.md` and ends. No new rule is made up in a build.

## The pieces

| Step | What (the note's section 12) | Builder | Merges |
|---|---|---|---|
| 372a | The crash sweep and today's four defects, tests only | Codex | with 372b |
| 372b | His choice and the login on every record, `rest()` on every ending, joins and answers, the evidence rule | Claude Opus, another family than the sweep's | with 372a, on its own |
| 372c | The pins behind the two doors | decided when it starts | |
| 372d to 372f | The style and OFF (`off`); `world off`; `world on` with the waiting start | decided when they start | behind the image switch |
| 372g | The VM pass | the lead | |

372a and 372b come from different builders on purpose: the sweep is the proof of the fix, so its author must not be the
one who needs it green. 372c to 372g get their own section here before they start.

**Branch** `pkg/372-off-holds`, worktree `~/AresOS-372-build`, from the design branch with package 371 merged in (its
supervisor change comes first).

## Rules for every step

- One fresh agent per step. Commit small, push, stop. Don't wait for hosted checks and don't start them. Put `[skip ci]` in
  every commit message. Never amend a pushed commit, never force-push, never merge, never push to `main`.
- Keep `reviews/372-off-holds/PROGRESS.md`: done, left in order, and what the code doesn't show.
- The repository is public: no personal names, no home paths, no account names. Say "the owner".
- **Nothing of the running session.** This is the owner's laptop and his session runs on this code. Never start, stop or
  signal `aresos-desktop`, `aresos-shell`, `aresos-home`, Prism or a game; no `systemctl`, no `loginctl`, no `nmcli`;
  nothing under `~/.local`, `~/.config` or the real `$XDG_RUNTIME_DIR`. Tests use the fake runner and temporary folders.
- **Run only named test modules, one at a time,** through `bash .work/372/run-one.sh <module>` from the worktree root. It has
  no network, no session bus and its own folders. Never run `discover` without a pattern and never `test_owner_update`.
- The sandbox's Python is the system's. No new dependency.

## 372a: the crash sweep

**What it is.** A test that cuts each operation of today's supervisor at every write, call and event, starts a new
supervisor on what is left, and says whether the owner ends where the note says he must. Today's code fails it in known
places. 372b makes those places pass.

**Where.** `os/tests/crash_sweep.py` holds the machinery (no test class in it, so `discover` runs nothing twice).
`os/tests/test_aresos_crash_sweep.py` holds the cases. Don't change `os/config/`. Change `test_aresos_desktop.py` or
`test_aresos_guardian.py` only where the fakes need it, so that every existing test stays as it is.

**Start from the prototype** in `.work/372/prototype` (`sweep.py`, `labwc_fake.py`, `probe_*.py`; git-ignored, local).
It is a seat's sketch: dense, and its `judge()` was shaped beside the fix it tested. Take the idea, write the code
readable, and derive every expected ending from the note's section 5 (the event table, `rest()`, and rows 1 to 30), never
from what a supervisor does.

**What it must do** (the note's section 11, "Crash sweep", for today's operations; everything with a style, `world` or a
wait comes with its step):
1. **Operations:** `stop`, `restart`, `logout`, a shutdown, his quit, a crash. **Starts:** a running game; Prism loading,
   before and after the wrapper was accepted; a restart due; after his quit; a window that waits for him (sign-in, first
   setup); a latch.
2. **Joins:** a shutdown into each kind of stop, a `stop` and a `logout` into a `restart`, a `restart` and a `logout` into a `stop`, a
   second `stop`. Each before the save answer, after the recorded SIGTERM and after the 60 s overrun.
3. **Cuts:** every `write_atomic` (before the rename and after it), every `unlink`, every call to the runner, Java's exit,
   its exit record, the lock's release, and at rest after the answer. The successor dies at its own cuts as well (one
   more level is enough).
4. **What the successor finds:** the same login; another login in the kept runtime folder (another labwc, the same
   instance); a reboot (only the durable files, no process). Systemd's word is part of the case: stopping, clearly not,
   no answer.
5. **Run it out:** drive each successor until nothing more can happen, including Java's late exit, the 60 s and every
   deadline.
6. **Judge** the resting state and reason, the window, the number of starts, the latch, the crash counts, and **the answer
   each caller got** against where he ends up. Whether a start is owed comes from the live run (his request, what was
   accepted, what he was told), never from the files that were copied.
7. **The fake labwc has an identity** (PID and start ticks) besides its watch, as on a real session.

**Today's failures are written down.** The module holds a table of the cases that fail on today's code, each with its cut,
what happens and which defect of the note's section 2 or row of section 5 it is. The test compares the failures it finds
with that table in both directions: a new failure fails the test, and so does an entry that no longer fails. So the
module is green now, and 372b has to empty the table. What stays in it at the end is a known limit of section 13, with
its number. Section 2's four sequences also get a test each, by name, written the same way.

**Check the sweep itself.** It must not pass because it looks at nothing. Show in the report: the number of cases, cuts and
distinct endings; and at least six mutations of `aresos-desktop` in a scratch copy (for example the block's removal left
out, the accounting done twice, the lock ignored, a latch cleared by a stop), each with the cases that catch it. A
mutation nothing catches is a finding: add the missing case or say why it can't show.

**Time and noise.** The whole module within 60 s on the laptop; both clocks are fake, nothing sleeps. A failure prints the
operation, the start, the cut, the ending and what was expected, so that a builder can repeat that one case by name.

**Acceptance:** `test_aresos_crash_sweep`, `test_aresos_guardian` and `test_aresos_desktop` are green; the last two with the same
number of tests as before. `os/config/` is unchanged. The table's entries cover defects 1 to 4.

**Model:** Codex `gpt-6.2-sol`, `xhigh`: a large, exact test job against a written rule.

## 372b: the rule

Its own section is written when 372a's table is there. It builds the note's sections 3 to 5 and the parts of 6, 7 and 8
that concern today's operations (step 2 in section 12). Defect 3 stays a known limit until package 7.
