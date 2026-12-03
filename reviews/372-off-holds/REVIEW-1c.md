# Review 1c of step 372b

Claude Opus, fresh, 2026-12-03. Focus: the proof (the crash sweep, its fakes, and mutations).

## 1. Commit reviewed

`c8accaeee194800f177d2122ede28d8a7033c81c`, the change `52fd7729..HEAD`. On it I ran:
- `test_aresos_crash_sweep`: 9 OK
- `test_aresos_guardian`: 138 OK
- `test_aresos_guardian_loop`: 53 OK

## 2. Findings

### F1. A logout while Prism's grace time runs out can hang the supervisor for good: FIX (RUN)

**Where:** `os/config/usr/libexec/aresos-desktop:3203` (the timer), `:1999` `settle()`, `:2020` (`rest()` returns early while a stop runs), `:3239` (`tick()` takes the earliest due item).

**Cause:**
- `prism_gave_up` used to change the state itself, which ended its own condition. It now goes through `settle()` to `rest()`, and `rest()` does nothing while `self.stop` is set.
- A logout with nothing running leaves the state at STARTING (or SETUP) while it waits for the helper's window report and for labwc.
- The timer is therefore due again at once. `tick()` always picks the oldest due item, so every later timer starves. That includes the logout's own 2 s and 60 s limits, the helper's heartbeats and the helper's restart.

**Sequence:**
1. The home is loading and Prism ends without a game (for example, he closes the sign-in).
2. Within 10 s he logs out, and the grace time ends while that logout is still in progress.
3. The helper dies without answering, or labwc does not end.

**What he sees (fakes, about 11 minutes run out):**
- The logout is never answered.
- `retry` says "AresOS is stopping Minecraft right now. Type retry again when that is done." every time.
- A later `stop` is never answered, and the helper gets no packet any more.
- The loop's timeout stays 0.0, with 16 writes of `desktop.json` per turn.
- The screens went black at the start. Only the black program's own limit (90 s) would end that.
- A real shutdown (systemd says `stopping`) still ends it.

**The version before this change,** same experiment: the logout is answered ("Not logged out: …"), the sign-in window opens and `retry` starts the world. So this is a regression.

**How likely:** rare. If labwc ends normally, the loop should only spin until it does, because labwc's exit is an event and not a timer (READ). I still call it FIX for three reasons:
- It is the case the change promises away: a logout that did not go through leaves a dead session that refuses `retry`.
- None of his own commands gets him out of it.
- The fix is one condition.

**Design:** section 5, rows 11 and 12 (rule 4 or 5 after a logout that did not happen), and section 6 (a logout is told whether it happened).

**Smallest fix:** add `self.stop is None and` to the condition above `:3203`. I tried it:
- The logout is answered, he gets *quit*, and `retry` works.
- `test_aresos_guardian` and `test_aresos_crash_sweep` stay green.

It needs its own test: Prism ended, a logout, the grace time over, no helper answer, and the same with labwc staying. The sweep cannot see it, because in its cases Prism never exits during an operation, labwc always ends 1 s after the signal, and the helper always answers.

### F2. A second request in the new wait for the wrapper's word throws away a confirmed save: KNOWN LIMIT (RUN)

**Where:** `aresos-desktop:2160` (the wait, new in this change) and `:4005` (`request_stop` writes a new record over the open one).

**Sequence:**
1. A stop has its save and its recorded SIGTERM.
2. The supervisor dies as Java ends. Its replacement finds Java gone, the lock held and no exit record yet.
3. During that wait `stop` arrives, or the shutdown guard asks again.

**What he sees:** "the home could not be confirmed as saved first", latch `unsaved`, and the next boot shows the recovery window instead of his world. The home was saved. Before this change a plain `stop` latched nothing here.

**Design:** section 6, "the record keeps its style, its save result".

**Why only a limit:** the window is the time from Java's end to the wrapper's fsync (READ), and `retry` opens the home.

**Smallest fix:** when the open record names this launch and has `sigterm`, take over its `save`, `why` and `sigterm`, and join that close.

### F3. `restart` in the window "first setup was cancelled" is answered untruly: KNOWN LIMIT (RUN)

**Where:** `aresos-desktop:4276`, in `start_again`. The condition is the same as before this change.

He closes Prism during the very first setup, gets `setup_cancelled` and types `restart`. The answer is "Minecraft is already starting." with `ok` true, and nothing starts. The window stays and `retry` works.

**Smallest fix:** also require `self.reason in (None, 'setup')`.

### F4. A full disk together with a start that fails its checks: KNOWN LIMIT (RUN)

**Where:** `aresos-desktop:1990`. `latch()` still uses `save()`, not `keep()`. The result is the same before this change.

- At login the supervisor raises, so the keeper would restart it until it gives up (READ).
- After `restart` the state stays STARTING with no window, and the answer says "the AresOS window says why".
- `retry` fails with an internal error.

**Smallest fix:** use `self.keep()` in `latch()`.

### F5. `stop` in the moment after Java's end while its wrapper still holds the lock: KNOWN LIMIT (RUN; already so before)

He hears "Minecraft keeps running … holds the desktop lock" although the game is gone. His earlier `closed` survives, so nothing starts after a *quit*. If a start was due instead, it is dropped in this supervisor.

### Gaps in the tests

I wrote 38 mutations of my own and ran each against `test_aresos_guardian` and `test_aresos_crash_sweep`. Ten survive both. Seven of them would harm him. In all seven the code's own line is right.

| Mutation that survives both modules | What he would get | Missing check |
|---|---|---|
| `accept_start()` (`:1972`) keeps the old window. Also survives `test_aresos_desktop`. | After the ordinary sign-in, play and quit, he gets the sign-in window instead of *quit* (RUN) | `quit` and `crash` from the starts `auth` and `setup`, by a click in Prism. I ran these on the real code and found no defect. |
| A called-off stop forgets the choice from before it (`:4359`) | Quit, `stop` while the lock is held, supervisor dies: the world starts against his choice (RUN) | A called-off stop after *quit*, then a replacement |
| A restart consumes `closed` before the lock is free | He is told "not started again" at the overrun, and his choice is gone (RUN) | See the next paragraph |
| An open shutdown record without its block is ignored (`:3874`) | With no answer from systemd, `retry` starts the world without the check | `retry` at every unconfirmed shutdown cut, not only at rest |
| The third failed start during a stop does not latch (`:4483`) | One more automatic start | `third-handoff` with a `stop` |
| The delay has no upper bound (`:2041`) | After the clock moves back he waits in "restarting" | The wall clock moved back, then a replacement |
| The wait for the lock is skipped for an automatic start (`:2240`) | A `locked` window | Lock held at the deadline |

The other three (`withdraw_stop` ignoring the login, a `restart` that also writes `closed` for an earlier login's stop, a stale record left open while the session ends) show nothing that matters.

**The lead's last commit is right.**
- The event table says a start consumes its choice before launching, so the start is owed from that write. `observe()` did count a start twice.
- `record_restart()` (`os/tests/crash_sweep.py:296`) is a little too generous. It accepts any consumption after the record closed, also while the lock is still held, and that hides the third mutation.
- Adding `and not self.runner.lock_held` leaves the sweep green on the real code and catches that mutation (RUN).

**The oracle, against section 5 (READ unless marked):**
- *Expectation from the code's own writes.* Mostly it only notes that a write happened and takes the meaning from the live run, which is sound. The exception is `record_restart()`, which reads the content.
- *Not judged:*
  - the black screen and the lid block
  - the stop record at rest
  - an `ok` that is wrongly false
  - the message text beyond a few words
- *Rows or parts without a case:*
  - Row 4's windows over a live game.
  - Row 7 with a kill, and with a quit or crash of the first setup.
  - Row 12 with a labwc that stays.
  - Row 15, Java dying by itself while the save is asked for. I ran it: `unsaved` each time, as designed.
  - Row 19's `prism_failed`, `setup_cancelled` and `setup_crashed`.
  - Row 20.
  - A lock held past the 60 s. I ran it: `stuck`, then *quit* after a replacement.
- `expected()` drops the failure count when systemd says `stopping` and Java lives (`os/tests/test_aresos_crash_sweep.py:142`). No case it runs today needs it.

**The fakes:**
- A replacement always starts at the very moment of the death. I added gaps of 0.3 to 70 s in which Java, its wrapper and labwc go on alone, in 30,260 replays. I found no defect.
- Prism never exits in the sweep. F1 hides there.
- systemd answers in no time, and the same way throughout a replay. I read the paths with its real 2 s and found no harm.

**Changed and removed tests:** each change I checked follows a sentence of the design, and none was bent to pass. The removed block test is covered by `test_a_login_is_compared_whole`, which caught my mutation of it.

## 3. What I tried to break and could not

- **Requests to a replacement while it settles.** `stop`, `restart`, `logout`, `shutdown` and `retry` at 0, 1.0, 2.2 and 3.6 s after its start, at every cut of 57 cases and for three logins: 58,470 runs.
  - No world started after an accepted `stop` or `logout`.
  - No double start, no start over a held lock, no exception.
  - No STOPPING without evidence.
- **A third supervisor** after those requests, and a replacement that dies too, followed by a new login or a boot (6,542 images). No choice, window or deadline leaked.
- **Prism's end** (0, 1, 2, 137, SIGKILL) after his `stop` or a failed logout: *quit* stays, also after a replacement.
- **Failed writes of `desktop.json`**, one or all from the k-th on, in every live case. The choice held and the answers said what was not recorded. The one exception raised is the first `hub_seen` write in `ready()`, which this change does not touch.
- **A shutdown** whose answer from systemd changes from none or yes to no: only the clear no lets `retry` start, and the black screen and lid block go.

**Not checked:**
- `test_aresos_prism_start`.
- `test_aresos_desktop` on the unchanged file (I ran it only with one surviving mutation: 236 OK).
- Anything with a real systemd, labwc, Java or Prism.

My experiments, the mutation script and the tried fix are in `.work/372/review-c/` of this worktree (git-ignored). To repeat one, copy `test_zz_*.py` and `zz_sweep2.py` into `os/tests`. F1 is `test_zz_spin.py`.

VERDICT: NOT SAFE
