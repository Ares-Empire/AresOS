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

### 372a, second run: the four open cases

The first run (`e98a9a04`) left four groups out of the table, because it found no expected ending. The lead's answers,
from the note. Put each group into `expected()` and the table, and take `open_for_lead()` out.

1. **Death inside the wrapper's hand-off** (rows 2, 3 and 7). What the live run knows decides: the moment the supervisor wrote
   the accepted launch into the runtime file.
   - Before that write the launch was never accepted: nothing is counted, and a start is owed if it still was.
   - After it, with no answer to the wrapper: the wrapper refuses and writes no record. That is an end without an
     explanation, as today: it latches `killed`, once.
   - The PID was reported and the answer lost: the wrapper stops its Java and writes why. One failed start, counted once, then
     the rule (a deadline, or `crashes` at the third).
   - With this login's `closed` on disk the choice decides instead of the owed start (rule 5). A latch comes first.
2. **Systemd says `stopping`, Java lives, and no SIGTERM was sent.** Adopting comes before `rest()` (section 5, steps 3 to 6).
   - No open stop: the game is adopted and runs on, IN_WORLD, until the session's end reaches the supervisor. Then the sweep sends
     what the real system sends, the guard's `stop --reason shutdown` with its save answer: Java closes, and the rest
     is STOPPING (`session`), no start, no latch.
   - An open shutdown without the recorded SIGTERM: it goes on as a shutdown and asks for the save. Same ending.
   - An open stop, restart or logout without it: called off (row 5), then as with no open stop.
   - SIGTERM recorded and not delivered: STOPPING with Java alive until the teardown ends it. The reason is not judged
     here; no window, no start, no second signal from the supervisor.
3. **A shutdown's open record before its save answer, systemd says no or nothing** (row 17). It goes on as a **plain stop**: the
   game is asked for the save again. Answered: Java closes, *quit*, and no block. Refused or silent to its save deadline: called
   off, the game runs on, its choice goes with the record, no block. Judge both.
4. **A reboot that finds only the wrapper's exit file** (section 4, `desktop-exit.json`). The launch was known only to the runtime
   file, so nothing can be matched to it: the file is ignored, no count, no latch, and the new login starts as usual.
   This also holds for his quit.

Where today's code ends elsewhere, it is a new row of the table with the fitting rule. Three more checks belong to this run:
- **`retry`** after a shutdown that a replacement could not confirm: with `stopping` it starts nothing, with a clear no it starts
  the world once, with no answer the home stays usable, the world closed, and he is told why.
- **`retry`** on `stuck` while the Java that had its SIGTERM still runs: only the window goes; after Java's exit the rest is *quit*.
- **His own click in Prism** after *quit* (switchless image): accepted, and a crash of that game restarts it, also after a
  replacement in the wait.

**Builder:** a fresh Codex `gpt-6.2-sol`, `high`. Same rules and the same acceptance as 372a.

## 372b: his choice, the login on every record, and one rule for every ending

**What.** Step 2 of the note's section 12, in `os/config/usr/libexec/aresos-desktop`. It closes the note's defects 1, 2 and 4 on
the image the owner gets. Nothing he can see is added. In normal use he notices one thing: if he quits the world, logs out and signs
in again within about 10 s, the world starts.

**Build,** from the note:
- Section 4: the login key (taken once, compared whole), `login` on the launch, the stop, the unresolved end, the kept window and the
  restart deadline, and `choice`, with today's values only: `closed`. Schema 1 stays. Old records are read as section 4 says.
- Section 5: the event table, the settling order in `start()`, `rest()` without its style and `waits` rows (leave their place in
  the order clear to see), and rows 1 to 30 as far as they concern today's operations. Every ending goes through `rest()`: the
  start, the stop's completion, the stale stop, the launch's accounting and the late report. Remove the separate decisions
  it replaces; don't leave both.
- Section 5's evidence rule for a block and for an adopted shutdown, and the check on `retry`.
- Section 6: "A request after SIGTERM was recorded", "A restart overruns, or a plain stop or a logout joins it", and the no-game stop that
  writes `closed` before it answers or blocks. All without a style.
- Section 7: the rows of today's routes, in their switchless form.

**Leave out:** the setting, the style, OFF as a state, `world`, `waits`, `admit()`, the image switch, and the pins behind the doors.
Defect 3 stays (known limit 6): don't refuse an arbitrary next wrapper.

**The sweep is the judge.** At the end its table holds only defect 3's rows and what the note's section 13 lists, each with its number
beside it. The builder doesn't change `expected()`, the cases or the machinery to get there. If he is sure that an expected ending
contradicts the note, he changes nothing in it, writes the case with the note's sentence into `PROGRESS.md`, and goes on; the
lead decides. Deleting resolved rows and renewing the fingerprints of the rows that stay is his job.

**Tests.**
- `test_aresos_guardian` and `test_aresos_desktop` stay green. A test that pins a behaviour this step removes changes in the same commit,
  and the report names each with the note's sentence (the prototype met four).
- New tests in the style of those modules, for what the sweep doesn't judge: the records' form (login key, null labwc, a record without a
  key, an unknown `choice`), one durable write for the open stop with its `closed`, release 29 reading these files and back,
  each answer's words, and a failed write at every new place (log, go on, say what could not be kept).
- At least ten mutations of the new lines, each with the test that catches it.

**Also:** `python3 reviews/27-first-update-release/rebind.py pending "<what changed>"` in the commit that ends the step, and
`reviews/372-off-holds/PROGRESS.md`: what was built per section of the note, what today's code did differently than the note says, the numbers.

**Review (the lead):** full, because a miss is a black session or a world he can't keep closed. Finders from both families on the
diff, refuters for what blocks, then `linux-aresos`'s read of `os/config`, `checks_only` and `check_build=build` with the guardian's
two VM proofs (save, timeout) on the final head. It rides R30 only if it is SAFE by its cut; else R31, and T645 stays a known limit.

**Model:** Claude Opus, fresh, `--effort` as the session's. Not Fable: the rule is settled and the sweep shows a wrong build at
once. If two fix rounds each find the next case one level deeper, the lead stops and looks at the design again.
