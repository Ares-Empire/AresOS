# Review 2 of step 372c: its fix round, confirmed

Claude Opus, fresh, 2026-12-03.


Commit `09f76b6ee4d4c7a7a759178cb19fc676777b9509`. "The supervisor" is `os/config/usr/libexec/aresos-desktop`. "main" is the supervisor at `7b0ee26c`, and "before" is the one at `3b53f87a`.

## The six points

**1. `signalled`: confirmed (RUN, and READ for the pidfd).**
- **The table:** I ran the first reviewer's probes (`test_zz_c1`, `c2`, `c5`) against main and this commit. The six rows of finding 1 give the same result as main. That covers the shutdown that goes on, the teardown that kills Java, stop then shutdown, the repeated stop, restart and logout, exit 143 afterwards, and a kill by hand.
- **Recorded but never sent:** I let the supervisor die exactly between the record and the signal, then kept the game ready for an hour. A `stop`, `shutdown`, session end or `restart` then asks for one new save and reuses nothing. The same holds when the send fails without a death.
- **Never true for the wrong Java:** I ran 6,000 random histories with failed sends, replacements, crashes, retries and 337 further games. After each step, `launch.signalled` was true exactly when this supervisor's `signal_jvm()` had succeeded for that launch. There were 0 exceptions.
- **By reading:** every new game gets a new `Launch` with `False`. `signal_jvm()` (`:5088`) only uses the watched pidfd and returns `False` without one. Both places that send are covered (`:4265`, `:4413`), and `|=` keeps an earlier delivery when a resend fails.

**2. The `inputs` window: confirmed, with one small gap under release 29 (RUN).** I rendered every case.

| Case | `retry` named | Text true |
|---|---|---|
| Unreadable pins, five kinds, door 1; one kind at door 2 | once | yes |
| A file that doesn't match its pins, also after a failed `retry` | once | yes |
| Repaired image at the next login, both kinds | once, and `retry` starts the game | yes ("at the last start attempt") |
| Latch written by release 29's own code | once, and `retry` starts the game | yes |
| This version's unreadable-pins latch, shown by release 29's `message()` | once | release 29's own first sentence can't be changed; the hint is there |
| This version's mismatch latch, shown by release 29's `message()` | **never** | as on main (see "small") |

A missing, empty or numeric `detail` in the state file doesn't break the window.

**3. `load_pins(for_start=True)` and the reads before a window: confirmed (RUN).**
- The first reviewer's 4,800 door-2 cases give identical results before and now.
- I repeated them with the pin file broken from the replacement on. Again 4,800 of 4,800 were identical in answers, states, latches, number of starts and windows, apart from the hint in the detail. 2,016 of them involve `inputs`.
- The probe for adopted games with unreadable pins (`c4`) is identical too.
- This round adds two reads before a window, not three: `:2136` (an adopted game's latch) and `:3393` (`slow_start`). The reads in `rest()` were there before. Both new reads ignore a failure, and the same window opens over the running game.

**4. The UTF-8 check: confirmed (RUN).**
- `os/minecraft/desktop.lock.json` passes.
- Of 1,558 damaged files, 954 were refused and 604 accepted. None raised an error out of the loader, the start, the status or a click. The first review had 4 that did.
- By reading: `UnicodeEncodeError` is a `ValueError`, and a `RecursionError` from `json.dumps` is caught as well. `reset_instance()` catches the same errors.

**5. Tests fail without their lines: confirmed, with one small exception (RUN).**
- I ran 28 mutations against `test_aresos_guardian`, and 27 were killed. 18 of them were on this round's lines, and the rest were on the door lines and `load_lock()` checks from finding 3.
- The survivor is `repeat_stop()` setting `signalled = True` although the send failed and none had succeeded before. The code is right, and my random test checks that rule.
- The two fixtures are back to a Java that stays ready when it hangs. The sweep still reports D3 25 and R3 31, the numbers `PROGRESS.md` calls the unchanged baseline.

**6. Known limits: AGREE for all three (RUN).**
- **5:** each sentence is true. He gets `stuck` after the 60 s and nothing is resent. A ready game gets a new save, and otherwise a repeated `stop` sends SIGTERM on the existing close. The harm is small: it needs a supervisor death and, for the untrue "unsaved", a hung Java too.
- **23:** true. One window came after 120 s. `retry` cleared it, and it didn't return in the next 400 s. The game ran on.
- **24:** true. An hour later, a `stop`, `shutdown` or session end reports the old save as `saved` and asks for none. The harm is small because it needs three failures together. `stop` and `shutdown` also really send SIGTERM then, and a session end leaves that to the system's teardown, so a Java that closes normally should still save itself (my knowledge of Minecraft, not observed). The advice in the row works.

## New problems of real harm

None.

## Small

- **Mismatch latch after a rollback to release 29:** that window says the next update or a rollback brings the files back, and doesn't name `retry`. Main does the same, and `retry` works. Adding the hint in `refuse_start()` for `inputs`, instead of in `load_pins()`, would cover this case too.
- **The `slow_start` window of limit 23:** it says it closes by itself when the hub opens. With unreadable pins it doesn't, and it doesn't name `retry`. The limit covers the case, but its row doesn't mention this sentence.
- **Missing test:** a repeated `stop` whose signal fails when none was delivered before (the surviving mutation).

## What I ran

- **At this commit, all OK:** `test_aresos_guardian` (209), `test_aresos_stop_timelines` (3), `test_aresos_prism_start` (22), `test_aresos_crash_sweep`, `test_aresos_guardian_loop` (56) and `test_aresos_desktop` (236, 1 skipped). The harness moved the last one to the background after 180 s. I waited for it and ran nothing beside it.
- **The first reviewer's probes:** `c1`, `c2`, `c3` and `c5` against main, before and this commit; `c4` against before and this commit.
- **My own:** `test_zz_d1` to `d4` and `mut.py`, now in `.work/372/mine` and `.work/372/mut.py` of the review worktree. Its tracked files are unchanged.
- **The binding:** the supervisor's hash matches its row in `os/manifest/ci/16/pending-rebind.json`.

## What I did not check

- A real Minecraft, a real hang after SIGTERM, the window on a real screen, or a VM.
- Release 29's supervisor booting with this version's latch. I ran its `Persisted.load()` and `message()`, but not its `retry`.
- `rebind.py pending` itself, the other bound files and the hosted CI.
- Anything outside this round's diff.

VERDICT: SAFE
