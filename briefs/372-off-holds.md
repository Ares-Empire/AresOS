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

### 372b, first fix round

Three fresh reviewers read `c8accaee`: `reviews/372-off-holds/REVIEW-1a.md` (A), `REVIEW-1b.md` (B), `REVIEW-1c.md` (C). All say NOT SAFE. The lead sorted their
findings by what the owner would lose. Their probes are in `.work/372/probes/` (git-ignored; copy a module into `os/tests` to run it,
and take it out again).

**Reproduce each finding before you fix it.** If you can't, change nothing for it and say so with what you ran. Fix by the rule, not by the
reviewer's one sequence: for each rule below, look for the other paths that break it.

**Rule 1: an end that is known is settled before a request acts on the game** (A5, A6, A9, B5, C-F2, C-F5). Between Java's end and its accounting
(`jvm_ended`, or a replacement that waits for the wrapper's word) no request opens a new record and nothing replaces `self.launch`.
- Door 2: the new wrapper holds the lock, so nothing more comes from the old one. Settle that end now from the report or the exit
  record, then go on with the door's checks (a latch can refuse).
- `stop`, `restart`, `logout` or a shutdown, with an open record that names this launch: the request joins that close. Its save, `why` and SIGTERM mark
  stay, and it gets the answer of that close.
- The same without such a record: the request waits for the end and then runs as one with nothing running. What he asked for stands
  over what the end decided (a deadline, a window's timer).
- The lock held by the wrapper of the launch that just ended is not "a Minecraft that AresOS cannot see". The request waits for it as an
  owed start does (`lock_by`). Only after that is it unseen.
- The wait is part of the request's 60 s. `retry` stays as it is ("in a moment").

**Rule 2: a timer that is due does its work or is not due** (C-F1, a regression). `prism_gave_up` stays due while a stop runs, because `rest()` does
nothing then, and `tick()` takes the earliest: every later timer starves, also the stop's own. Go through **every** item of the timer list
and every callback that ends in `rest()`, `settle()` or `latch()`, and make sure that none stays due after its callback. One test drives each of them
through a logout that waits for the helper and for labwc, with neither answering, and sees the logout answered in its time.

**Rule 3: what the session's end allows is asked anew at every start he asks for, and the state follows the answer** (A4, B4, A7, B2, B6).
- Door 2 passes an existing block through `start_refusal()`. Only a running stop refuses before it.
- When a block goes on systemd's clear no and STOPPING shows, what he sees is decided at that moment, before a later check of `retry`
  can refuse. `retry` still leads to one start, never two.
- A replacement judges the open record and the block together: a shutdown in either counts, also beside a logout's block. The
  reminder survives the next replacement, and a logout that fails leaves it as it was.
- The guard waits 62 s. The answer to a shutdown leaves within the 60 s of the request's arrival, also when systemd never answers: the
  question at the entry is inside the budget, and nothing is asked between the deadline and the answer.
- Not a finding: the guard that asks a replacement again (A1). Its request is a new one, judged as the first was: closing is right unless
  systemd clearly says no. Say so in a comment.

**Rule 4: each caller hears what became of his own request** (A11, A14, A15, B7, B8, B9, C-F3).
- `ok` follows from the common save and close, plus the restart only for who asked for a restart, plus the logout only for who asked for a logout.
- `restart` says `starting` only while something is on its way: a Prism that still runs, or a start that waits for the lock. After a setup that was
  cancelled it starts one.
- If the write that closes, overruns or withdraws the record fails, `recorded` is false, and the next supervisor can still finish that record.

**Rule 5: no claim without evidence** (A2, A3, A12, C-F4).
- "Nothing to save" needs Java that never ran, a worlds folder with nothing in it, or a launch of which this supervisor knows that no world was open
  and that never refused or owed a save answer. Otherwise the save is not confirmed.
- A pidfd that can be signalled belongs to the PID with the recorded start ticks, read after it was opened. An error while reading is "not known
  yet": it is tried again, the launch stays, and nothing is signalled.
- `retry` over a Java that had its SIGTERM clears the window and nothing else, also not a latch that stood before.
- `latch()` survives a full disk as the other writes do.

**Known limits, decided by the lead. Don't build them:** a shutdown taken back by systemd in the seconds between the request and the save's refusal
(B1); `/proc` of a live, watched labwc that can't be read (B3); a restart whose Java was saved and then ended with another status than 143
starts again (A8); a power-off in the first second of a login, before the runtime file's first supervisor wrote it (A10); a crash count that a late
report doesn't correct once another latch or his `retry` came first (A13); a wrapper that holds the lock for a minute after Java's end, or a lock
that can't be read: the window is wrong until the next `stop` (A16, A17); a click in Prism whose consumed choice couldn't be written (half of B8).

**Tests.** Each fixed finding gets a test that fails on `c8accaee`, in `test_aresos_guardian` or beside its nearest relatives. Also the five missing checks from C's
table that concern the supervisor alone: the old window after `accept_start()`, a called-off stop after *quit* with a replacement, an open shutdown record
without its block at `retry`, the third failed start during a stop, the clock moved back. Don't change `crash_sweep.py` or
`test_aresos_crash_sweep.py`: the sweep must stay green as it is. If it doesn't, the fix is wrong, or you say why the sweep is.
At least twelve mutations of the new lines, each with the test that catches it.

**Keep it small.** The supervisor grew by 230 lines in 372b. A rule that lives in one place beats five conditions. If a fix needs a new field, say in
the report which old one it makes unnecessary, or why none.

**End:** the five modules green (sweep, guardian, guardian_loop, prism_start, desktop), `rebind.py pending`, `PROGRESS.md` with a section "372b, first fix round" (per
finding: fixed, not reproduced, or limit; the numbers; what you are least sure about). Commit, push, stop.

**Builder:** a fresh Codex `gpt-6.2-astra`, `high`: the supervisor's order of events is the hard part, and the first version came from the other family.

### 372b, second and last fix round

Two fresh reviewers checked `f52440e3`: `reviews/372-off-holds/REVIEW-2a.md` (Codex, NOT SAFE) and `REVIEW-2c.md` (Claude, SAFE, about 535,000 random timelines). What
is left needs several failures at once or an order of events that a real game can't produce. The lead takes the small, cheap ones and ends the hunt.
After this round only its own diff is confirmed.

**Fix these, as small as they are written:**
1. A `stop`, `logout` or shutdown that waits in `prior` has his choice on the disk from the start of the wait (REVIEW-2c, N1; the tried fix is `close_early()` in
   `.work/372/probes/review-2/fix`). Not for `restart`.
2. `conclude()` ends the watch: `launch.watch_at = None` (2c, small).
3. The `stuck` window only over a launch that is still there: `stop.close == 'overrun' and self.live()` (2c, small).
4. A launch whose end was already reported counts as ended for a request, also before its pidfd fires (2a, second row): the request waits in `prior`.
5. A stop isn't called off over a Java that is gone (2a, third row): "Minecraft keeps running" would be untrue, and his choice would go. At the deadline it
   ends as an overrun, and the record is closed by the accounting.
6. A shutdown whose save is refused asks systemd once more before SIGTERM, if the 2 s fit in the budget and no other evidence of the session's end is
   there. On a clear no the block goes and the stop ends as a plain one that is called off: the game keeps running (2a, B1). No answer or `stopping`: as now.

**Tests** for each, and for the six survivors in 2c's "Missing tests", each failing without its line.

**The timelines become a permanent test.** `.work/372/probes/review-2/zz_sim.py`, `zz_oracle.py` and `test_zz_fuzz2.py` are the second reviewer's simulator, judge and driver. Bring
them in as `os/tests/stop_timelines.py` (machinery, no test class) and `os/tests/test_aresos_stop_timelines.py`:
- Readable code in the style of `crash_sweep.py`, with names that say what they mean. The judge's meaning stays: it judges by answers, by starts, by timers
  that stay due and by whether `retry` works at the end, never by the files. Where a limit of the note's section 13 or of the list below makes an
  exception, the exception is written beside its number.
- Fixed seeds and a fixed number of timelines, together at most 25 s on the laptop. Both the ordinary set and the set with a new login, changing systemd answers,
  a full disk and events in one batch. A failure prints the seed, the number and the events, and one environment variable repeats that one.
- It must catch: the supervisor of `c8accaee` (the Prism timer's hang, a lost save, an uncounted crash) and at least four mutations of rule 1. Show it in the report.

**Known limits** (both reviewers agreed unless noted). Put them into the note's section 13 as rows 13 to 22, each with its trigger and what he can do, in the table's
style: A8; A10, with the moment between systemd's `stopping` and the guard's request; A13; A16; A17; a click in Prism whose consumed choice the disk
didn't take (half of B8; 2a wants the wrapper to say it, but he never sees the wrapper's output); one failed read of a live labwc's or Java's `/proc` entry (B3 and the
first hand-over; 2a disagrees: for his own live process that read does not fail); the reminder of an adopted shutdown, gone with a called-off save while systemd
stays silent; `restart` in the moment between Prism's end and its event; STOPPING without a window after a shutdown that overran, until `retry`.
Rejected, not a limit: a save refused in a hand-off that failed (2a, first row). The wrapper ends that Java within seconds of starting it, so no world was open.

**End** as in the first round: six modules green (the new one too), at least eight mutations, `rebind.py pending`, `PROGRESS.md` (a short chapter "372b, second fix round"
above the first). Commit, push, stop.

**Builder:** a fresh Codex `gpt-6.2-sol`, `high`: small exact changes and a test module after a working model.

## 372c: the pins behind the two doors

**What.** Step 3 of the note's section 12, from its section 9 ("A start that needs nothing of Minecraft's"). The supervisor comes up, shows its
native home and answers without reading the pin file. The pins (`load_lock()`, today read in the program's `main` before the loop starts)
are read at the first start that needs them. What the owner notices on today's image: an unreadable pin file gives one recovery window over a
working home, instead of a supervisor that dies five times and leaves a text terminal.

**Build,** from the note:
- The loop, the socket, the helper, the native home, the labwc watch and the settling of the durable records run first, with no pins loaded.
  `Supervisor` reads them through one place, caches them for its life, and no other code touches the file.
- Door 1 (`begin()`) and door 2 (`on_jvm_start()`) load them behind the checks that come first (a stop, the session's end, the latch,
  `start_refusal()`). A read that fails latches `inputs` with the reason. It needs `retry`, also after an update repaired the file (known limit 10).
- An adopted game passed the doors already. Its pins are restored when its readiness or its save needs the world's name. If that fails, the
  game runs on, and a save that could not be checked is never called confirmed (section 9).
- Section 7's routes that touch the pins: `forget-hub` (refuses without clearing a latch), `use-home` (refuses before it looks at or moves a
  folder), `status` (same fields and types, an empty leftover list, a message that needs no world name; it never loads pins), `save`
  without a game (`no_channel` without looking a world up), `note_first_home` and `log_leftovers` (wait until pins are there).
- `message()` and every text that names the world must work without it.

**Also in this step,** from REVIEW-3 of 372b:
- `restore_unresolved()` returns while a launch is live (`if self.live(): return`). Today an old unexplained end can take an adopted game's place after a
  full disk and one supervisor death; the sequence is in the review ("New problems of real harm"). Write it as a test first and see it fail.
- A test for `stop.close != 'overrun'` in `finish_stop()`'s restart branch.
- `stop_timelines.py`, `failed_handoff()`: a refused Java's wrapper first stops Java and reports, as the real one does.

**Leave out:** the style, OFF, `world`, the image switch. With today's Minecraft style a start follows at once, so in the good case nothing
changes: the same order of guard, lock and check, the same texts, the same startup cover at the same moment.

**Tests.** The note's section 11, rows "Doors and pins" and "Latches", as far as they exist without a style: a missing, an unreadable and a
malformed pin file, at power-on, with a game adopted, and between two starts; a test that fails if `status`, `save` without a game or the
supervisor's start before its doors calls the reader; the sweep green and unchanged; at least eight mutations. `test_aresos_desktop`,
`test_aresos_guardian`, `test_aresos_guardian_loop` and `test_aresos_prism_start` stay green.

**Also:** `rebind.py pending`, and `PROGRESS.md` as before.

**Review (the lead):** one fresh reviewer of the other family (a wrong pin read shows at the first start), then `linux-aresos`'s read of `os/config`.

**Builder:** a fresh Codex `gpt-6.2-sol`, `high`: a restructuring with exact rules and many tests around it. The branch is `pkg/372c-pins`, on top of 372a and 372b (#211).

### 372c, after the first build

The lead's read of `58cda48a`. The build follows the brief and the note. The note was wrong in one place, and it is corrected (section 7, the paragraph after the table): with cold pins the
missing-home window loses the list of dated homes after a reboot and offers only a backup or a new hub, and the commands it names are refused until a `retry`. The owner could
think that his home is gone.

1. **A kept window reads the pins.** In `rest()`, the rows for a latch and for a kept window try `load_pins()` before they show it. A failure is logged and changes nothing else: no latch, the same
   reason and detail. Not for *quit*, not for a session that is ending, not while a game, a stop or a hand-off is there. An `inputs` latch reads too, and stays until `retry` (known limit 10).
2. **A folder command reads the pins itself** when they are cold (`forget-hub`, `use-home`). If that fails it refuses with the read error, changes no latch and looks at no folder. `PINS_RETRY` goes if nothing uses it.
3. **`reset-instance` goes back to the stand-alone command** that main has, with its tests. It must work from a text terminal with no supervisor running. One addition: a pin file that can't be read prints one line and ends with 1.
   Take `reset_instance()` and its socket op out again.
4. **`overran()` also needs `not launch.ready`** (from the OS lead's read of 372b). Today: the supervisor dies after recording SIGTERM and before sending it; the game runs on; `stuck`; he types `retry` and plays; a later shutdown
   then asks for no new save. A game that is still ready never got the signal, so the stop begins afresh and asks. A Java that did get it keeps today's way: joined, no second save. Check the second use, in
   `end_session()`, as well, and what becomes of the old open record when the new stop opens its own: its exit must still be accounted once.
5. **Tests,** each failing without its line:
   - A reboot into `world_missing` with a dated home: the window lists it and its `use-home` line, then `use-home` and `retry` start the world, with no `retry` before. The same with an unreadable pin file: the reason stays
     `world_missing`, the text names no home and doesn't say that none was found.
   - A reboot into `setup_unfinished` and into `instance`: the same text as today, and the first `retry` does what the window says.
   - The whole sequence of point 4 up to the new save, then with that save refused in a shutdown (`unsaved` window), and the variant with a Java that did get its signal.
   - `rest()` doesn't read the pins for *quit*, for STOPPING, or under a live game.
6. Where the two calls of `wrapper_admission_refusal()` and the `cold` and `was_stopping` branches in `on_jvm_start()` can be simpler now without changing what the tests say, make them so. Leave them when not.

**End** as before: six modules green, at least eight mutations of the changed lines, `rebind.py pending`, `PROGRESS.md` (the chapter "372c" brought up to date, its table of pin readers too). Commit, push, stop.

**Builder:** a fresh Codex `gpt-6.2-sol`, `high`. **Then:** one fresh Claude reviewer of the whole step, and the OS lead's read of `os/config`.

### 372c, after the review

`reviews/372-off-holds/REVIEW-C1.md` (a fresh Claude reviewer of `c729640b`): SAFE, three things to fix. All three are taken, with two of the small limits. After this round only its own diff is confirmed.

1. **Who got the signal** (finding 1). The lead's sentence "a game that still reports its home ready never got the signal" is wrong: the mod's heartbeat repeats the last value from its own thread, so a close that hangs early stays ready. The supervisor
   remembers it: `Launch.signalled`, set from `signal_jvm()`'s result in `step_close()`, and `overran()` asks `(launch.signalled or not launch.ready)`. It is not written to the disk: a replacement can't know, and
   asks for a new save (known limit 5 says so). The tried version is `.work/372/probes/review-c1/fixed`. Every other place that sends the signal, `repeat_stop()` among them, sets it too.
   The two fixtures that were changed to stop reporting ready after SIGTERM (`crash_sweep.py`, the `ignore-term` game of `test_aresos_guardian_loop.py`) go back to a Java that stays ready when it hangs.
   If the sweep then has new rows, read them before you touch its table: a row is either this fault or limit 5's, and the report says which.
2. **The `inputs` window after a repair** (finding 2). Its text ends with how to go on: once an update or a rollback has repaired them, type `retry`. `load_pins()` writes the same hint into the latch's detail, short, so that release 29 shows it after a
   rollback. No text says it twice.
3. **Tests** (finding 3) for the three door lines, and one table of broken pin files for `load_lock()`: each check has a file that only it refuses. A deeply nested file (`RecursionError`) and a name with a lone surrogate (refuse it as
   invalid, in `plain_world_name()`'s callers or with one check of the whole text) are rows of it.
4. **An adopted game's windows** (first known limit): `self.load_pins()` before the two `enter()` calls the review names (`:2133`, `:3385`), so the text is the one of today.
5. **Known limits** for section 13: limit 5 corrected; an adopted game with an unreadable pin file shows `slow_start` once over a working game; and that same game's later shutdown can report an old save when the first supervisor died between the
   record and the signal. Each with what he can do.

**End** as before: the six modules, a mutation for each changed line, `rebind.py pending`, `PROGRESS.md`. Commit, push, stop.

**Builder:** a fresh Codex `gpt-6.2-sol`, `high`.

## 372d: the style, the switch and OFF (`off`)

**What.** Step 4 of the note's section 12. With `home = picture` in his settings no world starts, at power-on or later, and the supervisor needs nothing of Minecraft's: no pins, no guard, no Prism
folder, no provisioning. The native home with its black picture is what he sees. There is no way to switch yet (`world off` is 372e, `world on` 372f), so a test sets the file. **On a published image nothing changes:** without the
switch file `/usr/share/aresos/desktop-world-switch` the supervisor doesn't read the style, knows no OFF and behaves as after 372c.

**Build,** from the note:
- **The setting.** `aresos-settings` gets `home` with `minecraft` and `picture`; the default stays `minecraft` (section 4; package 12 changes it). The supervisor reads it through that program's own reader, loaded as a module as
  `aresos-indicator` does, never with a second parser. No file, no key, an unknown value and an unreadable file all mean `minecraft`. It is read once at the supervisor's start, after the login's identity (section 5, rule 2);
  nobody else's write changes a running session. `get`, `set` and the usage text of the program show the new name on every image: the setting is harmless without the switch, and release 29 drops it (section 4's table).
- **OFF (`off`).** A state of its own, `OFF`, with the reason `off`. Row 2 of `rest()`, in the place the code already marks. It comes after the session's end and before a latch.
  Section 5's step 5, last point: a normal style voids this login's waiting window, choice and restart deadline, and keeps the latch and the accounting.
  An adopted game keeps running with his file naming Picture, and its end gives OFF (row 26).
- **The doors** (section 7): door 1 refuses a normal style before the guard, the lock, the pins and provisioning. Door 2 refuses every OFF reason before the pins and the guard, and the wrapper prints which home is chosen. `retry` and `restart`
  refuse before any reset or stop and say how the world comes back; `forget-hub` refuses before it looks at a folder or a latch; `use-home` as in the table; `save` without a game, `stop`, `logout` and the shutdown guard as today with nothing running.
  On entering OFF an unaccepted Prism launch is forgotten, in memory and in the runtime file (section 7, "On entering OFF").
- **A latch under Picture is dormant** (section 8): on the disk, with no window, and `status` shows it. It is never reset by a style.
- **The pins** are read by nothing under Picture: `rest()`'s kept windows (372c) come after row 2, and folder commands refuse first.
- **`status`:** `OFF` with its reason, the same field names and types, the dormant latch. The helper gets `world: off`, which its reader knows (`aresos-shell`). Check every reader of the state: `aresos-shell`, `aresos-home`, `aresos-session`,
  the keeper, the VM checks and `aresos-after-update`.
- **`aresos-after-update`:** `judged()` calls `OFF` healthy with the reasons `off`, `quit` and `waits`, in the same commit as the state, with rows in `os/tests/test_after_update.py` (the OS lead's condition). An unknown reason stays unhealthy.
- **The switch file** is made at boot only for VM pass 3 by the CI overlay's credential-gated service. The image check for the published image fails if it exists.

**Also in this step,** from REVIEW-C2 of 372c, all three small:
- The repair hint for `inputs` goes into `refuse_start()`, so a file that doesn't match its pins carries it to release 29 too.
- The `slow_start` window over an adopted game whose pins can't be read doesn't promise to close by itself, and names `retry`.
- A test for a repeated `stop` whose signal fails when none was delivered before.

**Leave out:** `world`, a style on a stop, OFF (`quit`) and OFF (`waits`) as states (a quit stays today's window in this step, also with the switch), `admit()`, anything a user can press.

**Tests.** Section 11's rows "Doors and pins", "Latches" and "Settings and switch", as far as they exist without `world`:
- Boot into Picture with no pin file, no Prism folder and no guard: the native home and the helper run, the sockets answer, nothing is written in the Minecraft folders. A test fails if the pins reader, the guard or the provisioning is called.
- Every route of section 7's table under OFF (`off`), each with the state before and after and the words he gets.
- Each latch of section 8 under Picture, then back to Minecraft by the file and a new supervisor: hidden, then shown, never lost.
- The switch absent with a valid Picture in the file: exactly 372c's behaviour, shown by running the six modules once with that file present.
- The sweep and the timelines get the style as one more starting condition (Picture at boot, Picture with an adopted game), with the judge's new rule: under Picture no Prism start, whatever dies. The old rows stay as they are.

**End** as before: the modules of 372c and `test_after_update`, `test_aresos_settings`, `test_aresos_indicator`; at least twelve mutations; `rebind.py pending`; `PROGRESS.md`. Commit, push, stop.

**Builder:** a fresh Codex `gpt-6.2-sol`, `high`. **Review (the lead):** one fresh Claude reviewer, with the published image's unchanged behaviour as the first question, then the OS lead's read of `os/config` and of `aresos-after-update`.

### 372d, after the review

`reviews/372-off-holds/REVIEW-D1.md` (a fresh Claude reviewer of `b5e7f133`): NOT SAFE for one line in the image check, no unmeant change without the switch in 36,000 histories, no start under Picture. All findings are taken. After this
round only its own diff is confirmed.

1. **F1:** `os/ci/image-checks.sh` expects `home` in `get`'s answer. Look for every other place outside `os/tests` that compares that answer, or the list of settings, word for word. Add a test that runs the program as the image check does and compares with the string
   taken from `image-checks.sh`, so the next new setting fails here and not in a build.
2. **F2:** the supervisor comes up with the Minecraft home whatever the settings program or its file does: one guard around loading and reading, one log line with the reason. `aresos-settings` also treats every `ValueError` of the parser as a broken file. Tests: missing,
   empty, a syntax error, a program without `home`, the huge number, and a file that is a FIFO (the reader opens it without blocking and calls anything but a regular file unreadable; L4).
3. **F3:** the reviewer's condition in `finish_stop()`, so a called-off stop with nothing running gives OFF under Picture. The caller still hears why.
4. **F4: the note is right and the brief was wrong.** Without the switch `set home …` is refused with "Home styles are not part of this AresOS version yet." and exit 2, and the usage text doesn't offer it: a choice made today must not come alive
   with a later release. `get` shows `home` on every image. A value in the file from elsewhere is kept by other `set`s, as today. The switch path is one name that `aresos-settings` and `aresos-desktop` share (the supervisor already loads that program). Say in the note's section 10 that package 7, which removes the switch,
   has to decide what an old value means.
5. **F5:** one assertion for each of the four lines.
6. **Limits** for section 13: L2 (the sentence about Picture while the session ends) and L3 (a full disk). **L1 goes to package 7** in section 10: under Picture the native home is all he sees, so the state has to say when it never came up, and the check after an update has to read it.

**End** as before: the nine modules, a mutation for each changed line, `rebind.py pending`, `PROGRESS.md`. Commit, push, stop.

**Builder:** a fresh Codex `gpt-6.2-sol`, `high`.

## 372e: `world off`, a style on the stop, and OFF (`quit`)

**What.** Step 5 of the note's section 12. On an image with the switch, `aresos-desktop world off` saves the home, closes Minecraft and makes the picture his home, now and at every login, whatever process dies in between. A quit in the
game gives OFF (`quit`) there: his home with the search, no window. **On a published image nothing changes:** `world` answers "Home styles are not part of this AresOS version yet.", and a quit stays today's window.

**Build,** from the note's section 6 ("Off" and "Off after power loss"), section 5's table (rows 13 to 15, 22, 23, 26 to 28) and section 7:
- **The command and its one socket operation.** `aresos-desktop world off [--style picture]`. `world on` is 372f: until then it is refused on every image with a plain sentence. The supervisor validates the style.
  It refuses a switch while the session is ending or a stop is in flight, and says why.
- **The writer.** The supervisor writes the style through `aresos-settings`' own code, loaded as in `read_home_style()`, with this session's file. File and folder are synced; a folder the writer had to create is made durable in its parent too.
  A file that can't be read as a whole is told apart from one ignored entry (a small change of what the reader returns, its other users unchanged). An explicit pick replaces an unreadable file; a replay never does.
- **The style is a field on an ordinary stop,** not a kind. The five steps of section 6's table in that order: one durable write with the open record, its style and `closed`; the save; the recorded result and mark before SIGTERM; the proof of the exit, then the free lock; the style and the
  folder sync, then `rest()`'s copy; the accounting and the close of the record; the answer. No Picture before all proofs, and no closed record before the style is durable.
- **With nothing running** (no Java, no hand-off, a free lock): `closed` alone, then the style, then the answer, with no stop record.
- **Joins, overruns, replacements, reboots:** every bullet of section 6. The ones a first build gets wrong: a shutdown that joins keeps the style and the deadline; the overrun keeps the pick open and finishes it later with no caller; a request after the 60 s
  joins the same close and never opens a new record over the pick. **372c changed this last point:** a game that is still ready and never got its signal (`overran()`) gets a new save. The new record then takes over the old one's style. While a styled record is open, both doors stay shut.
- **OFF (`quit`)** with the switch: `closed` for this login gives the state `OFF` with the reason `quit`. `retry` and `restart` are his explicit start from there. `aresos-after-update` and the helper know it already (372d).
  Door 2 refuses it and tells him to start the world from home.
- **The answers** are promises (the verdict's C6): write each sentence once, and test that it is still true after the last process has died.

**Leave out:** `world on`, `waits`, `admit()`, the sampler, anything in the mod or the menu, the check that a home view is there (package 7), the settings folder lock (package 7).

**Tests.** Section 11's rows "Style and save", "Style writes" (off only), "Keep the answer", "Replace at rest and in hand-off", and the table "Off after power loss" as one test per pair:
- The sweep gets `world off` as an operation, with a game, without one, from a due restart, and joined by a stop, a logout, a restart and a shutdown, at every cut, with the successor cut too and a reboot at each. The judge's new rules: the style on the disk is
  Picture only with a confirmed save, a proven exit and a free lock; once he was told that his home has changed or will change, every later state leads there; no start after that; the old style and `unsaved` after an unconfirmed close. The old rows stay as they are.
- The timelines get `world off` among the requests.
- Failing writes: before the rename, at the folder sync, at the record's close, each with the words he gets and what a repeated pick does.
- The published image: the six modules once with the switch absent and a styled record on the disk from a test image. It finishes the stop as a plain one and ignores the style, as section 4 says for release 29.

**End** as before: the nine modules; at least fifteen mutations, among them the order of the five steps; `rebind.py pending`; `PROGRESS.md`. Commit, push, stop. If the note leaves a case open, take the reading that keeps the home and the old style, and say so in the report.

**Builder:** a fresh Codex `gpt-6.2-astra`, `high`: records through joins, overruns and deaths, where a miss stays hidden, as in 372b's fix round. **Review (the lead):** together with 372f, two fresh Claude reviewers with different focuses, since both steps are one switch for him and neither reaches a published image.

## 372f: `world on`, the waiting start and `admit()`

**What.** Step 6 of the note's section 12. On an image with the switch, `aresos-desktop world on` makes Minecraft his home again and starts it when the memory has room; until then his picture stays, and the start waits. `--anyway` starts at once.
**On a published image nothing changes:** `world on` keeps the plain refusal of 372e, no `waits` is ever written, and no start is tested against the memory beyond B5's rule of today.

**Build,** from the note's section 6 ("On" and "On after power loss"), section 5's rows about `waits`, and section 8:
- **The four steps of "On" in their order.** `waits` durable first, then the style and the folder sync, then the admission, and the request consumed on the disk before door 1. A failed staging is reported before the style changes. After a failed style write `waits` stays and nothing starts on the error path.
- **One function `admit()`** with two callers, his request and the sampler every 5 s in OFF (`waits`). Fresh means this supervisor's own readable sample, at most 10 s old, at most 10% `some avg10`. Missing, old or unreadable admits nothing. `status`, a helper's message and a second `world on` take no reading.
- **A replacement starts without a sample** and waits for its first one. `--anyway` is never stored: death before the consumption leaves a wait, death after it owes the start once.
- **Cancelled by** `world off`, `stop`, `logout` and a shutdown: `closed` replaces `waits`, and he hears "The waiting start was cancelled." A new login expires both. A retry that only clears a stuck game's window leaves the choice alone.
- **A latch keeps its window** whatever he turned on. Turning on never resets one, and B5's clear minute after a memory kill stays as it is.
- **What already runs stays:** a running world, a launch that loads Prism or waits for the wrapper is said and kept. With no home yet, first setup follows its own path.
- **Both doors refuse in OFF (`waits`)** except through `admit()` or his explicit start. `retry` and `restart` are explicit starts and consume the request. Play in Prism is refused with a sentence that says it waits.

**Leave out:** the toast, the `waits` field for the helper's `screens`, anything in the mod or the menu (all package 7); what door 2 should measure (gate 3).

**Tests.** Section 11's rows "The wait", "Style writes" (the on half), "Replace at rest and in hand-off", and "On after power loss" as one test per pair:
- The sweep gets `world on` at rest in `off`, `quit` and `waits`, with a clear, a high and no sample, with `--anyway`, and followed by each cancellation, at every cut, with the successor cut too and a reboot at each. New rules for the judge: one request gives at most one start; no start without a fresh clear sample or
  `--anyway` of that very request; no wait is lost without an answer; no `waits` outlives its login.
- The timelines get `world on`, `world off` after it, and a crash of the admitted launch: its restart uses its own deadline and never waits for memory again.
- The release 29 round trip: `desktop.json` and `settings.json` written by this image, read by release 29's supervisor and back (section 4's table).
- The health check (`aresos-after-update`) in every OFF state.

**End** as before: the nine modules; at least fifteen mutations, among them the order of the four steps and the sample's age; `rebind.py pending`; `PROGRESS.md`. Commit, push, stop. If the note leaves a case open, take the reading that starts nothing, and say so in the report.
**No repository copies in `/tmp`** (it is memory with a quota): variants go to `.work/372` in the worktree.

**Builder:** a fresh Codex `gpt-6.2-astra`, `high`, after 372e. **Review (the lead):** 372e and 372f together, two fresh Claude reviewers one after the other: the first on durability (every write, every cut, every promise), the second on what he sees and on the published image.

## 372e and 372f, after the review of 372e

A fresh reviewer said SAFE at `5933c7f6` (`reviews/372-off-holds/REVIEW-E1.md`): no order writes the picture too early, and nothing changes without the switch. It found untrue and unhelpful answers, one wrong result and missing tests. One fix round on this branch, over 372f's code.
**Nothing here may change a published image.** After it a fresh reviewer reads 372f and these fixes together.

1. **S1, a pick whose write failed.**
   - While an ended game's pick is still owed (`style_end`), the supervisor tries again by itself every 60 s, as a replay of his pick, until it is written or replaced by a new request. A failing disk gives one log line for each try, and nothing else changes in between.
   - Every place that refuses or describes this state says what is true and what to do: the reply of `world off`, `retry`, the wrapper's refusal, `world on`, the message of OFF and `status`. After a failed write: "Your home change could not be saved yet. AresOS tries again every minute." While only the lock is waited for:
     "Your home changes as soon as Minecraft has let go of its files." Write each sentence once. "Start the Minecraft world from home." is never shown while a start is refused for this reason.
   - `logout` stays refused in this state, now with that sentence and "Try again when it is saved." Declare it as a known limit: the power button and a reboot work, and the next boot finishes the pick.
2. **S2, a pick just after his own quit.** `if waiting and not style:` becomes `if waiting:`. The pick waits for the old end and then takes the way without a game. Test: quit with exit 0, `world off` before the wrapper's report, and the same after a crash.
3. **S3.** The two texts of an overrun with Java gone: "still pending" only for a confirmed save; with the lock still held, the lock sentence of point 1 instead of "when Minecraft has closed".
4. **The small ones that cost a line:** K1 (no "was not changed" while an older pick stands); K2 (a logout that became a stop says why and what to do: "Not logged out: Minecraft had to close first. Log out again."); K3 (`closed` for this login, durable, in that branch);
   K7 (`os.W_OK | os.R_OK`).
5. **K4, K5 and K6 become known limits** in section 13 of the design, one row each, in its style. Limits 22 and 25 name `stop` as the way out.
6. **Tests (S4).** For every one of the fifteen mutations that survived (answer 10, the list is in the review, `mut_e.py` in `.work/372/probes/review-e1`): a test that fails for it, or the line goes because it is proven redundant. First the four the review calls important, and
   "plain close keeps `unresolved`", which is a published image's behaviour. Say for each in `PROGRESS.md` which of the two it was.
7. **372f after these changes:** the same two questions for its own error state (`wait_error`): is every sentence there true and useful after the process has died, and does anything he can still do from there start a game without a durable record? If the same retry every 60 s fits `waits` too, use one mechanism for both. If it doesn't, say why.
8. One line over 120 characters in `repeat_stop()`: wrap it.

**End** as before: the nine modules, the mutations of this round, `rebind.py pending`, a chapter "372e and 372f, after the review" in `PROGRESS.md`, commit, push, stop. **Builder:** a fresh Codex `gpt-6.2-sol`, `high`: small, named fixes with a reviewer's reproductions.

## 372f, after its review

A fresh reviewer said SAFE at `d46695f2` (`reviews/372-off-holds/REVIEW-F1.md`): no game starts before its request is consumed on the disk, one request gives one game, and nothing changes without the switch. Main with 372c and 373b was merged in after it, and the supervisor's bytes didn't change. This is the last fix round of these two steps.
**Nothing here may change a published image.** The reviewer's probes and its trial fixes for S1 to S3 are in `.work/372/probes/review-f1`. Take the smallest form that does what is said here.

1. **S1.** After a disk error a repeated `world on` tries at once and takes a fresh sample, as any `world on` does; `--anyway` stays what skips the memory. The sentence is "AresOS tries again every minute. Repeat world on to try now." In a recovery window this state adds nothing that contradicts the window: there, only the window's own way out is named.
2. **S2.** `world on` over an unconfirmed shutdown asks systemd again, as `retry` does, and goes on when the answer is clear. Without an answer: "Shutdown could not be confirmed. Repeat world on to ask again."
3. **S3.** A request that cancels a wait never brings it back: when it is called off and no game of ours runs, the choice is `closed`. "The waiting start was cancelled." when that was written, "could not be confirmed" only when it wasn't.
4. **S4.** An unreadable memory pressure has its own sentence, in the words `retry` already uses after a memory kill, and it names `world on --anyway`. Write the shared words once.
5. **K3.** `world on` from the sign-in window starts without the cover, as `retry` does. One rule in one place (`begin_requested()` already has it for `restart`).
6. **Known limits** (section 13, one row each, in its style): K1 with the note that package 7 sets the style there too, K4, K5 and K6. Limit 4 names `stop`, then `retry`, for K2.
7. **S5, tests.** Each of the nine survivors that matter (answer 11) gets a test that fails for it. Of the six that look redundant, take the line out where you can prove it is, with the sweep and the timelines green; otherwise write the test. Say in `PROGRESS.md` which it was.

**End** as before: the nine modules, this round's mutations, `rebind.py pending`, a chapter "372f, after its review" in `PROGRESS.md`, commit, push, stop. The laptop has to be quiet from 17:00: if you aren't done by 16:30, commit what stands and stop.
**Builder:** a fresh Codex `gpt-6.2-sol`, `high`. **Check after it (the lead):** one fresh reviewer confirms these fixes only.

## 372g: the VM pass

**What.** Step 7 of the note's section 12, its "VM pass" at the end of section 11. One pass in the throwaway test image (never published, never pushed) shows on a real boot, with the real session, labwc, systemd and the keeper, what the tests show with stand-ins. Nothing under `os/config` changes.
If the pass finds a fault there, stop and report it: the fix is its own small package with its own review.

**The test image** is the one of `check_build=build`. The overlay installs the guardian's stand-in game
(`os/ci/overlay/guardian.py`, `GuardianGame.java`) and a service that adds the switch before greetd on both boots of
pass 3. The guardian's save and hang boots check that the switch is absent. No Microsoft account and no Mojang file is needed or allowed.

**The pass,** a third kind beside the guardian's `save` and `hang`, on a fresh overlay of the same disk:
1. Boot, the session up, the stand-in game IN_WORLD. `aresos-desktop world off` as the session's user. Check: exit 0 and its sentence; the stand-in's own log shows one save and one SIGTERM after it; its PID is gone; the wrapper's lock is free; `settings.json` says picture; `desktop.json` has no open record;
   `status` says OFF (`off`). Count the Prism processes and their memory and write both into the report: package 7 needs the number (the note's open question). No assertion on it.
2. Reboot. The helper and `aresos-home.scope` run, no Prism, no Java, `status` says OFF (`off`), and the search opens with the Super key. `aresos-after-update`'s own judgement of this boot is healthy.
3. Kill the supervisor with SIGKILL. The keeper starts a new one: still OFF (`off`), nothing started.
4. `world on`. With free memory: IN_WORLD, one start, `waits` gone from the disk. Then `world off` again, put the VM under memory pressure with the tool `memory_pressure()` already has, `world on`: OFF (`waits`), its sentence, no start while the pressure lasts, exactly one start after it has gone. The pass requires this proof. If pressure is unavailable, record why and fail after collecting the logout and journal evidence.
5. T645: once Java exits, its close is accounted and the lock is free, stop the supervisor and confirm its process is stopped. Check that the first `logout` is still pending and labwc has yet to be signalled, then kill the stopped supervisor. The home and the search work. After closing search, capture `logout-home.png` and check for a visible frame before a second `logout` ends the session.
6. One ordinary power-off at the end. Neither boot journal shows a failed `aresos-*` unit, `greetd.service` or the session user's systemd manager.

**Rules.** Each wait has a limit and says what it waited for. Evidence goes where the guardian's does: the journal from the disk, `status`, the two files, and home screenshots after the Picture boot and the interrupted logout. Nothing secret is printed. The job's limits (`os-image.yml`) stay: measure the pass, and if it doesn't fit, make it a `check_build` kind of its own instead of raising a limit.
`os/tests` gets the pure parts (parsing, the order of the checks) as the guardian's host side has them. A pass that fails on the runner's speed is worse than none: no assertion on seconds except the limits.

**End:** the tests that bind these files, `rebind.py pending`, a chapter "372g" in `PROGRESS.md`, commit, push, stop. The lead dispatches the hosted run. Expect two or three rounds, one finding each.

**Builder:** a fresh Codex `gpt-6.2-sol`, `high`. **Review:** one fresh Claude reviewer, after the first green run, with one question above all: could this pass be green although the thing it names is broken?
