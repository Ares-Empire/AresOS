**Verdict: CORRECT.** The rule holds, and my prototype of it closes defects 1, 2 and 4. Five sentences in the text need fixing, and section 11 as written would miss two wrong builds.

Bare `:n` is `os/config/usr/libexec/aresos-desktop`. "Run" names my probe file. The prototype is `patch.py`: W1, W2, W3, `rest()` and the block rule, without the style.

**Section 2: all four defects repeated, checked** (run, `probe_defects.py`, unchanged supervisor)
1. T645: STOPPING (`session`) after 600 s, with and without a game. No labwc signal, window or native home, and `retry` is refused.
2. `stop`, Java gone, supervisor replaced: a new Prism starts.
3. "Nothing to stop", then `jvm_start` is accepted.
4. His quit holds under a new labwc in a kept runtime folder.

## Findings

**1. A shutdown that joins `world off` loses the style.** Fix in the text, before step 5.
- *Sequence:* he picks Picture, then shuts down while the save or close still runs. `make_final` rewrites the record's kind to `shutdown` (:3783-3791; run on a `stop`, `probe_gaps.py` f). Section 5 writes the style only "for kind `off`", and the note never mentions a join.
- *Cost:* the next boot starts the world he turned off. (Assumed: `off` is not built.)
- *Change:* a confirmed close writes `style` whenever the record carries one, whatever its kind has become. Add this join to the tests.

**2. W1 does not say whose login it writes for.** Fix in the text.
- *Sequence:* a stop record names only the instance (:3762). With an open, saved record, a kept folder and a new labwc, the new login ends at `quit` (run, `probe_gaps.py` b). That is defect 4 again, against row 24.
- Built literally ("for every kind", with the new supervisor's key), power lost after the confirmed save makes the next **boot** stop at `quit` (run, `probe_more.py` i). The sweep and the existing tests I ran pass that build.
- *Change:* put `labwc` in the stop record. W1 writes `quit` only if the record's session key is this one. With that, case b starts the world (run).

**3. W2 makes a full disk block a logout.** Fix in the text.
- *Sequence:* nothing is running and `desktop.json` cannot be written. W2 raises inside `request_stop`, outside the `except OSError` that covers today's write (:4113).
- *Cost:* while Prism loads, the logout ends as "called off". From the `guard` window the next tick raises `AttributeError`, which would end the supervisor. Today's code still asks labwc to end in both cases (run, `probe_more.py` h). This would reach every image with step 1.
- *Change:* W2 logs a failed write and the stop goes on.

**4. Row 6 breaks "STOPPING only with evidence".** Fix in the text.
- *Sequence:* a shutdown's stop is past its SIGTERM record, the supervisor is replaced, and systemd says "running". "`shutdown` stays", so `finish_stop` goes to STOPPING for good (:4095). The design's own sweep fails on 3 copies (run, `sweep.py`).
- *Cost:* a black session, but only in a rare fault.
- *Change:* without evidence, `resume_stop` goes on as a plain `stop`.

**5. W2 on a `restart` while Prism loads leaves `quit` on disk under a start he asked for.** Fix in the text.
- The `starting` answer (:3989) never reaches `begin()`, so a replaced supervisor then rests at `quit` (run, `probe_gaps.py` a).
- *Change:* W2 skips that case, and door 2 reads the state, never the record.

**6. Step 6 contradicts row 3.** Fix in the text.
- "Otherwise from `rest()`" sends a lost hand-off to `begin()`, which shows `locked` (run). An existing test catches it. Add "or a start still waited for".

**7. W3's "that is the instance alone" can be read two ways.** Fix in the text.
- A decision written after labwc ended has `labwc: null`. If null matches any login, defect 4 returns (run, `probe_gaps.py` d). Say "equal, null included".

## Would section 11 catch a wrong build?

| Left out or wrong | Caught by |
|---|---|
| W1 missing, or a second write | The sweep (15 and 3 bad copies) |
| W1 for the wrong login | **Nothing** |
| W2 missing | The sweep or T645 test, only if started while Prism loads or a restart is due. From `quit` it is invisible. |
| W3 missing | Only "The login's end". The sweep is blind. |
| W3 read loosely | **Nothing** |
| Block rule missing | The sweep |
| Shutdown's block always kept | The sweep, only if systemd says "stopping", then "running" |
| `rest()`: ending last | Two existing tests |
| `rest()`: latch after decision | Nothing, and harmless: every latch write I read clears the decision (:1868, :4154, :3264) |

The style's place in `rest()` was not prototyped. By reading, the Latches and Replacement tests cover it.

**The sweep needs five additions:**
- Copy after the world's events too (Java's exit, the exit record, the lock) and once at rest after the reply. As written it copies only after the supervisor's own acts.
- Start each operation from Prism loading and from a due restart.
- Take "is a start owed" from the live run. On disk, a missing W1 looks like a begun restart; my first version passed for that reason.
- Register a labwc in the fake's `processes`. `SessionBase` (`os/tests/test_aresos_guardian.py:1117`) does not, so every key there is null.
- Add joined requests.

## The ten claims

**Eight hold, checked:**
- section 2's defects (run)
- `begin` is the only way to `start_launch` and Prism (:2093, :2107)
- quit, crash and kill decide in the accounting's write (:2674-2699)
- the block is bound to labwc, the decision is not (:3646, :1896)
- the pins are read first (:5275-5285)
- today's reader begins on an unknown `OFF` state, with no latch (run)
- `aresos-settings` ignores and drops unknown names (:61-67, :110-116 there)
- without a supervisor the wrapper refuses (`aresos-desktop-java:238-246`)

**Two do not:**
- STOPPING only in rows 17 and 25 (finding 4).
- "Three timers can lead to `begin()`". The stop's own step is a fourth (:3030, :4107, :3993). It is harmless, because `restart` is refused in `off`. Add its row.

"Existing tests pass unchanged" nearly holds. Of 237 state-machine tests, one fails: `test_starting_in_stopping_still_starts_the_helper` (its fake has no `system_stopping`). I did not run `LoopTest` or `WrapperTest`, because they start real programs.

## Tried and could not break

- `stop`, `restart`, `logout`, his quit and a crash, cut at every write, call and event: 0 bad copies on the prototype, 17 on today's code.
- The successor dying too, at each of its own writes and calls: 221 copies, 0 bad.
- Steps 1 and 2 first is the right order.

Not prototyped: the style, `world off`, `world on`, `waits`, and the pins behind the doors.

**A wider problem?** Yes: findings 2, 5 and 7 are one kind, a record written without saying whose login or which request it speaks for, which is section 2's own diagnosis applied to the decision but not yet to the stop record.



# Round 2, the cross-check

**Round 2, evidence seat.** The proposal runs in my prototype (`patch2.py`), and the sweep is clean on it. It holds, but only with five added sentences.

Bare `:n` is the supervisor. "Run" means the fake runner in temporary folders. Today's code was run unchanged.

## 1. The others' `blocks`

| Finding | My view |
|---|---|
| goal 1, a shutdown joins `world off` | **Confirmed.** |
| crash 1, the PID watch fails while Java lives | **Confirmed** (run): today's record closes as `saved` while Java holds the lock. Rare, and the lock rule closes it. |
| crash 2, a stale shutdown block | Confirmed (run). **Known limit**: it needs a supervisor death during a shutdown that never happens. |
| crash 3, a late exit after a newer `stop` | **Confirmed** (run): a late crash, or an earlier login's late exit 0, starts a Prism after his `stop`. It belongs in step 1. |
| crash 4 and records 4, yesterday's quit gets today's key | **Confirmed.** Same as my findings 2 and 7. |
| crash 5, `forget-hub` | Confirmed (run), but he did ask for a fresh home. One line, not a block. |
| records 1, power loss | **Refuted as a block.** Each write is fsynced, folder included, before the next. A power loss at each of 120 copies gave 0 bad. I did not model reordered writes. Add the reboot pairs to the tests. |
| records 2, SIGTERM recorded but never sent | **Known limit.** The half about the lock is closed. |
| records 3, the settings writer | Text only. Move the lock to package 7. |
| records 6, missing routes | The facts are right. Both doors still refuse, so text only. |

**My own findings:** 2, 3, 5 and 7 fall away if the proposal is built. I withdraw "an aborted shutdown ends in *quit*": he did not choose to close, so the world may start again.

## 2. The proposal

**a. Closed, all run:**
- Defects 1, 2 and 4.
- My probes b, d, h and i. Probe f, the joined shutdown, now gives OFF at the next boot.
- All three crash-seat sequences.
- `world off` cut at 13 points, its 60 s overrun, and power loss.
- The successor dying as well: 247 copies, 0 bad.

**Left open:** SIGTERM recorded but never sent, and defect 3 (see c).

**New sequences it breaks:**
1. `restart` overruns and he is told "not started again". Java exits later and **the world starts** (run; today: *quit*). An overrun restart must write `closed`.
2. `stop` overruns, he types `retry` in the `stuck` window, then Java ends: **the world starts** (run). An existing test pins *quit* (`os/tests/test_aresos_guardian.py:914`). While a Java that had its SIGTERM is still there, `retry` clears the window, not the choice.
3. Exit 0 during setup, or `stop` at the sign-in window: a new supervisor shows *quit* instead of the window that waits (run, read literally). `closed` should decide *whether* to start, and a kept window *what he sees*. Exit 0 in setup writes nothing.
4. *Quit*, then Prism's own button on today's image, then a crash: no automatic restart (run, read literally). An accepted `jvm_start` is his act and removes the choice.
5. A `stop` that joins a `restart` is swallowed and the world starts. Today does this too (run). A joined `stop` must write `closed`.

With repairs 1, 2 and 5 switched on, and 3 and 4 built in from the start, the sweep and all these probes pass.

**b. Fewer rules about his choice.** W1's exceptions, W2 and the kind `off` go.
- **W3 and W4 stay** for windows and restart deadlines, which need the login too.
- **New:** the write-back after a called-off stop, and a wait for the lock outside a stop.
- **Unnecessary:** rechecking an unclear shutdown on a timer. It needs a new state (mine was STARTING `held`), and each question can stall the loop for 2 s (:4599). Show *quit* and let `retry` ask again (assumed, not built).
- **Size:** 188 added lines against 82 for round 1's rule, which has no style or `world off`.

**c. Yes, about ten lines** (run). A `stop` marks the launch that is still loading, and the first `jvm_start` is refused once. Prism's button then works.
- The mark must expire. I ended it 10 s after Prism exits. Add about two minutes after the `stop`, because an open Prism never exits.
- A supervisor replaced in between still lets that launch through (run): known limit.
- How Prism shows the refusal is not verified.

**d. First:**
- The sweep, showing today's defects.
- Then one step: `choice`; the login on launch, stop, unresolved end and kept window; `rest()` for every tail, late exits included; a logout's block removed at a start; a shutdown's block only with evidence; and c.

The style on the stop record follows with `world off`.

**Existing tests:** 4 of 236 fail on the repaired version. Two pin "unclear means ending", one fake lacks `system_stopping`, and one writes a logout record by hand without a choice. I did not run the hand-off model, loop or wrapper tests on it.

## 3. Verdict

**CORRECT**, with the proposal and the five sentences in place of W1 and W2.

**What everyone missed:** an answer already given is also a record. "Not started again" and "recovery is cleared" must still hold when Java ends later, so the sweep should check each reply against the final state.

A leftover test loop of mine was still running. I stopped it, and nothing of mine runs now.


