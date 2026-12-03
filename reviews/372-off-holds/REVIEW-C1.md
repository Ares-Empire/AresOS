# Review 1 of step 372c

Claude Opus, fresh, 2026-12-03. Commit `c729640b`.


`os/config/usr/libexec/aresos-desktop` is called "the supervisor file" below. "Old" is the supervisor at `7b0ee26c`.

## Findings

### BLOCKING
None.

### SHOULD FIX

**1. A Java that did get its SIGTERM and hangs while it still says "ready" is treated as never signalled. A saved home is then called unsaved.**
Supervisor file `:4533-4538` (`overran()`), used at `request_stop()` and `end_session()`. RUN against a simulated game; the mod's side is READ.

The reason given in the brief and in `docs/design/GATE-2-OFF.md:512` ("A game that still reports its home ready never got the signal") is not true:
- The mod has no signal handler.
- It reports "not ready" only on the client's `DISCONNECT` event or on a client tick without a world (`mod/src/client/java/dev/aresos/client/ShellFocusClient.java:52-53`).
- The 5 s heartbeat comes from its own thread and repeats the last value (`ShellClient.java`, `heartbeat()`).
- So a close that hangs before the player is disconnected, for example a stuck server thread, stays "ready" the whole time. The helper passes the value on unchanged.

What I ran, always after a confirmed save, a sent SIGTERM and 60 s of ready heartbeats:

| Then | Old | This commit |
|---|---|---|
| The same shutdown goes on: the guard is answered `saved`/`overrun` after 60 s, then the session's SIGTERM comes | Answered at once, record stays `saved`, next boot starts the world | The record is replaced with `save=None`. The supervisor waits up to 57 s more. Next boot shows `unsaved`: "What you built in the last minutes … may be missing" |
| As above, but the teardown kills Java after 15 s | Next boot starts the world | Next boot shows `unsaved` ("the connection to Minecraft closed before it answered") |
| He typed `stop`, got `stuck`, then shuts down | Answered at once, `saved` | 60 s, then `unsaved` at the next boot |
| He types `stop` (or `restart`, `logout`) again | Answered at once. A repeated `stop` sends SIGTERM again. | 29-30 s, no new SIGTERM, "Minecraft was not stopped … keeps running and nothing is lost" |
| Java ends with 143 after that second `stop` | `stopped`, 0 failures | Counted as one crash. His world stays closed. |
| He kills the hung Java by hand after that | *quit* window | Latch `killed`, "most likely by the system to free memory" |

- **How bad:** the first row needs one failure (the hang) and nothing from him. No data is lost, so it isn't blocking.
- **Why the tests miss it:** the fixtures were changed to assume the opposite. `crash_sweep.py:571` and the `ignore-term` game in `test_aresos_guardian_loop.py:128` now stop reporting ready after SIGTERM.
- **Smallest fix:** remember in memory that this supervisor sent the signal.
  - Add `signalled: bool = False` to `Launch`.
  - In `step_close()` (`:4406`): `sent = self.launch.signalled = self.runner.signal_jvm()`.
  - In `overran()`: `(launch.signalled or not launch.ready)` in place of `not launch.ready`.
- **Fix tested:** every row above went back to the old result. `test_aresos_guardian` (199, including the new test for the unsent signal), the sweep and the timelines stay green with it.
- **Also needed:** a test with a signalled Java that stays ready, and the sentence in known limit 5 corrected.

**2. After he repaired the image, the `inputs` window says something untrue and no longer names `retry`.**
Supervisor file `:1674`, with the latch from `load_pins()`/`refuse_start()`. RUN.

- **Sequence:** the pin file is unreadable, and the window says "After an AresOS update or rollback repairs them, type retry". He updates or rolls back and reboots. The pins now load, so the other text shows: "This AresOS image's Minecraft files do not match their pins … could not read desktop.lock.json … The next AresOS update or a rollback (at previous) brings them back."
- **What he sees:** a healthy image called broken, with advice to update again, which never helps. `retry` works, but nothing on the screen says so.
- **Compared with old:** it left no latch for an unreadable file, so a rollback started the world by itself. Known limit 10 accepts the latch, not this text.
- **Smallest fix:** end `texts['inputs']` with "Once an update or a rollback has repaired them, type retry".
- **For a rollback to R29:** its text can't be changed any more, but it prints the latch's detail. The hint could go into the detail that `load_pins()` writes.

**3. Four lines at the doors, and the pin file's shape checks, have no test.** RUN.

I removed each of these. All modules stayed green: guardian, prism_start, stop_timelines, desktop (236) and guardian_loop (56). The crash sweep also ran for the three door lines and stayed green.

| Line removed | What happened in my comparison |
|---|---|
| `:2747`, the second admission check after a cold door 2 settled the last launch | After an unexplained end, a click is accepted although `killed` has just been latched. |
| `:2752-2753`, `rest()` after a disproved shutdown and a wrong wrapper | The supervisor stays STOPPING for good. |
| `:2726-2727`, the cold look at a late explanation | A click that old accepts is refused. |
| `load_lock()`'s checks from `instance`/`world` on (`:557` ff.), and `RecursionError` in `load_pins()` | The only incomplete file in the tests is `{"schema": 1}`, which the first check catches, and then the next one does. |

The code is right today. The first two are exactly the kind of miss that stays hidden. Smallest fix: one test each for the first three, and one table of broken files for `load_lock()`.

### KNOWN LIMIT

- **Adopted game, windows with less in them** (`:2133`, `:3385`). RUN.
  - After a supervisor death, a latch over the running game shows before the pins are read. `world_damaged` then says "leaves the home folder exactly as it is" without its path.
  - `crashes`, and `slow_start` when the hub never becomes ready, list only `desktop.log`. Old listed Minecraft's logs too.
  - It needs a supervisor death plus a second fault, and nothing in the text is false. One `self.load_pins()` before each of the two `enter()` calls would restore the old text.
- **Adopted game with an unreadable pin file: `slow_start` after 120 s over a game that works** ("The hub did not open"). RUN. It needs a supervisor death and a broken file. `retry` closes the window and it doesn't come back.
- **Supervisor dies between the record and SIGTERM, the pins are unreadable afterwards, and he plays on.** RUN. A shutdown an hour later reports the old save as `saved` and asks for none, because the game never counts as ready. Three failures at once, and old had the same result whenever the helper was down.
- **SIGTERM really sent, the supervisor dies, and Java hangs while still ready.** READ. The replacement can't know and asks for a new save. It needs two failures, and the fix in finding 1 leaves it.
- **A pin file whose names hold a lone surrogate** raises `UnicodeEncodeError` at the start. RUN, 4 cases out of 1,558 damaged files. The file comes from our own build.

## The seven answers

1. **`begin()` and `rest()`: no endless calls, no lost start.** RUN and READ.
   - I called `begin()` in every combination of block, latch, session end, choice, kept window, deadline, lock, guard and unresolved end. The deepest nesting was 2.
   - `rest()` only reaches `begin()` without a latch and without UNCONFIRMED, so `begin()` can't send it back.
   - Callers are `rest()`, the two timers, `retry()` and `start_again()`. The last two ask `start_refusal()` first. The timers are disarmed by every path that can set a latch. UNCONFIRMED is only set in `judge_session()`, before any timer exists.
   - So the new branch is a safety net. If it ever ran, the deadline would stay on the disk.
2. **Door 2: no request is accepted by one version and refused by the other.** RUN.
   - I ran 4,800 cases with old, new with warm pins and new with cold pins. They cover 25 histories (including crash, quit, adopted, just ended, lost hand-off, unresolved with and without a late record, unconfirmed shutdown, latch and guard), systemd's answers, a new login, right and wrong wrappers, and three delays.
   - Differences: a wrong wrapper over a running game now hears "already running" first. A refused click during a real shutdown leaves the ended launch to its timer. An old unresolved end no longer replaces an accepted launch, which is the intended fix.
3. **`overran()`.** RUN against the simulation, READ for the mod and helper.
   - `ready` ends when the client has been disconnected, not at SIGTERM. It also ends after 20 s without heartbeats, or when the helper fails for good.
   - So yes, a signalled and hung Java can stay ready, and its saved home is then reported as unsaved (finding 1).
   - The guard is answered within 60 s, and it waits 62 s. The exit is accounted once, but after a called-off second stop it is counted as a crash.
   - The case the change is for, a signal that was never sent, works.
4. **`load_lock()`.** RUN.
   - `os/minecraft/desktop.lock.json`, all 10 committed versions I found (the Release 28 and Release 29 commits among them) and the laptop's installed file pass.
   - The image build changes only the mod jar's hash, so the next release's file passes too. A file that worked before is not refused.
   - In the damaged-file run, everything the loader refused was an error `load_pins()` catches.
5. **Adopted game with unreadable pins.** RUN.
   - The game runs on. `stop`, `restart` and `logout` ask for a flush and are then called off with the reason.
   - He can quit in the game, which ends in the *quit* window. A crash ends in one `inputs` window.
   - A shutdown closes the game and latches `unsaved`, which is honest because the save couldn't be checked. The folder commands refuse without touching anything.
   - The one save that isn't honest is the third known limit.
6. **Windows after a reboot.** RUN.
   - The text, the state, the list of leftovers and the result of the first `retry` are identical for 8 latches and 5 kept windows, with and without a dated home.
   - The repository's tests cover `use-home` then `retry`, `reset-instance` then `retry`, and `setup_unfinished`. They are green.
   - The one bad text is the new `inputs` latch after a repair (finding 2).
7. **Mutations.** RUN, 24 of my own. 12 were killed by `test_aresos_guardian`. The other 12 survived, and finding 3 has the ones that matter. The rest are a safety net or nearly equivalent: the latch check in `begin()`, the extra first-home look in `ready()`, the leftover log line, and `active_world()` without a game.

## What I ran

- **At this commit:** `test_aresos_guardian` (199), `test_aresos_stop_timelines` (3), `test_aresos_prism_start` (22) and `test_aresos_crash_sweep` (9), all OK.
- **With the 12 surviving mutations together:** `test_aresos_desktop` (236, 1 skipped) and `test_aresos_guardian_loop` (56), both OK. I didn't run these two on the unchanged file.
- **The random simulator with cold pins:** 41,639 runs, two kinds of complaint.
  - "Start against choice": a `restart` he asked for in a new login. I judge that correct.
  - "Accepted start never came": old reported the same case.
- **My experiments:** `os/tests/test_zz_c1.py` to `test_zz_c5.py`, and the tried fix as `.work/372/fixed`, both in the review worktree. Its supervisor file is back to this commit.

## What I did not check

- A real Minecraft closing after SIGTERM. That it disconnects the player only after the server thread has begun its stop is my knowledge of the vanilla code, not something I observed. How often a close hangs that early is unknown.
- The recovery window on a real screen, the VM pass, and R29's own code with an `inputs` latch from this version.
- The hosted CI and the binding files in `os/manifest`, beyond reading the diff.

VERDICT: SAFE
