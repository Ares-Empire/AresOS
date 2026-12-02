# Gate 2: OFF holds, and one rule for a new supervisor

**Status.** Design note for brief 372: step G2 of `docs/design/HOME-OUTSIDE.md` (section 10; gate 2 in section 13)
and board item T645. Written 2026-12-02 by one Fable design agent with read-only tools. Nothing here is built. It
waits for a council and the OS lead (`linux-aresos`).

**How to read the references.** A bare `:1951` is a line of `os/config/usr/libexec/aresos-desktop` (the supervisor)
at main `c9d9a57f`. Other files are named. HOME-OUTSIDE's supervisor numbers are older; section 14 maps them. *Run*
marks a claim checked by driving the supervisor's state machine with the tests' fake runner, in temporary folders,
with no process started. Everything else was read in the code. *Not verified* marks what was neither.

## 1. In short

- **OFF is one new state with three reasons.** `off`: his home is a normal style. `quit`: his home is the Minecraft
  world and it is closed for this login. `waits`: he asked for the world and it waits for memory.
- **Two records hold them, and no new file.** The style is `home` in his settings file. The other two are the
  session's decision that `desktop.json` already keeps (`disposition`). `desktop.json` stays schema 1 and gets no new
  top-level key.
- **One rule for a new supervisor.** It adopts what runs, settles what the dead supervisor left, and then one
  function, `rest()`, picks the state from four facts in a fixed order: evidence that the session is ending, the
  style, a latch, this login's decision. Only "none of them" starts a world.
- **That rule is safe only with its other half:** every close of a launch or a stop writes the decision in the same
  write. Today a stopped launch does not, and that is T645 and two more defects (section 2).
- **Off and on have one writer.** The supervisor writes `home` itself, between the world's confirmed close and the
  close of its stop record. A world runs only while the file says `minecraft`.
- **G2 changes nothing he can reach.** OFF, the style and the `world` command work only where the image carries
  one extra file, and no published image does. Three kinds of fault behave better on every image (section 10).

## 2. Today, from the code

Where "should a world run" is decided today:

| Fact | Where | What it does |
|---|---|---|
| The session's decision | `disposition` in `desktop.json`, written by `settle` and `schedule_restart` (`:1876-1891`), bound to the instance | `restore()` brings back a due restart or a window that waits for him (`:1893-1909`) |
| A latch | `latched`, `reason` in `desktop.json` (`:1866`) | RECOVERY at every start, until `retry` (`:1957`) |
| A session that is ending | the admission block, bound to instance and labwc (`:3646-3689`) | STOPPING (`session`): no start, no window, no native home (`:2712`), Super does nothing (`:2120`) |
| Nothing kept | | `begin()`: the world starts (`:1964`) |
| The pins | `supervise()` reads them before anything else and exits without them (`:5275-5285`) | no supervisor, so no helper and no home |

Four things in it do not hold. Each was run, not only read:

1. **T645** (`reviews/331-release-29/PROGRESS.md:1695`). A logout closes the game, the supervisor dies before labwc
   gets its SIGTERM, and the next one finds the logout's block: STOPPING (`session`). It asks labwc for nothing,
   wants no native home and opens no window; after 600 s nothing has changed. The stop's black screen died with
   the old supervisor (`:4634-4638`). What stays is the background, or the black picture of a native home that
   nobody watches, and Super opens nothing. The same happens with no game running.
2. **A `stop` followed by a supervisor's death starts the world again.** `close_record` closes the stop record with
   the accounting (`:4155`), but the decision `quit` is written later, in `finish_stop` (`:4112`), after the lock is
   seen free. A supervisor that dies in between leaves no decision, and its successor begins.
3. **A `stop` while Prism is still loading answers "Nothing to stop", and the game starts a moment later.** The
   launch is not yet accepted and the lock is free (`:3748-3756`); the wrapper's `jvm_start` then passes, because
   the `quit` window is no latch (`:2437-2440`).
4. **His quit holds into the next login** when the runtime folder outlives the session, because the decision is
   bound to the instance alone and the instance lives in that folder (`:1913-1917`). The code's own comment wants
   a new session to start the world (`:1194-1195`), and the admission block already binds to labwc for this
   reason (`:3646-3651`). Whether the owner's laptop keeps the folder across a logout was *not verified*.

Defects 1, 2 and 4 are one fault: a record that a dead supervisor left is trusted or missed because it is written
at the wrong moment or bound to the wrong thing. OFF would inherit all three, so they are fixed first (step 1).

## 3. The kinds of OFF

"A login" below is one labwc: it ends at a logout, a shutdown or a power loss.

| Kind | What it means to him | The record | How long it lives |
|---|---|---|---|
| OFF (`off`) | His home is a normal style. The world, Prism and Java stay closed until he picks the Minecraft world. | `home` in `~/.config/aresos/settings.json` is not `minecraft`. Nothing in the supervisor's own files. | Until he picks the Minecraft world: across supervisors, logins, reboots and updates. |
| OFF (`quit`) | His home is still the Minecraft world, and it is closed for now: he quit it, or a `stop` closed it. | The session's decision: `disposition` in `desktop.json` with `state: OFF, reason: quit`. | This login. The next login starts the world. |
| OFF (`waits`) | He asked for the world while memory was full. It starts once, when there is room. | The same record with `reason: waits`. | Until it is admitted, or one of row 5's ends: `world off`, `stop`, `logout`, a shutdown, the login's end. |
| OFF (`asleep`) | Package 9: a sleeping world was closed. | The same record, one more reason. | Not built in G2 (section 10). |

- **A waiting start always sits under the Minecraft style,** because `world on` writes the style first (section 6).
  So there is one `waits`, not one for each kind of OFF it came from.
- **STOPPING (`session`) is not a kind of OFF.** It needs present evidence that the session is ending, and a new
  supervisor checks that evidence itself (section 5).
- **Without the switch file** (every published image until package 7) the supervisor never enters OFF. His quit
  opens today's `quit` window, RECOVERY (`quit`). "*quit*" in the tables below means that window there, and OFF
  (`quit`) where the switch is on. A supervisor with the switch reads a kept `RECOVERY`/`quit` as OFF (`quit`).

## 4. The records

| Record | What matters here | Who writes it, and how | Absent | Old, torn or unknown |
|---|---|---|---|---|
| `~/.config/aresos/settings.json` | `home` | `aresos-settings`, its `set_value`, called by the supervisor for every change to or from `minecraft`. Temporary file, fsync, rename (`aresos-settings:79-96`). G2 adds the folder's fsync, and a lock on the folder across read, merge and write only, which the supervisor waits for 2 s at most. | No file, or no `home`: the default, `minecraft` until package 12. | A value this image does not know: ignored, so the default (`aresos-settings:61-67`). A file that cannot be read: `minecraft` for every reader (HOME-OUTSIDE section 6; known limit 1). Never torn: it is a rename. |
| `~/.local/state/aresos/desktop.json` | `disposition`: `instance`, `launch`, `state`, `reason`, `detail`, `retry_after` (`:1193-1196`), and new: `labwc`, `state: OFF` with `reason: quit` or `waits`. `stop` (`:1201-1205`), and new: `kind: off` with `style`. The latch, `accounted`, `unresolved`: unchanged. | The supervisor alone. `write_atomic` (`:491`); the stop record is `write_durable` (`:511`). A decision needs no fsync: it ends with the login anyway. | A fresh state with no decision. | Unreadable or not schema 1: the latch `state` (`:1217-1222`). A decision of another session key, or with a state this supervisor does not know: no decision (as `:1905-1909` today). |
| `desktop-runtime.json` (runtime folder) | the instance, the view token, the launch, its JVM's PID and start ticks (`:1697-1704`). No new field. | The supervisor, `write_atomic`. | This login's first supervisor: a new instance. | Unreadable: read as empty (`:1966-1972`), so as absent (known limit 3). Gone at a reboot. |
| `desktop-stopping.json` (runtime folder) | `instance`, `labwc`, `kind` (`:3677-3689`). No new field. | The supervisor. | No block. | Unreadable, or of another labwc: no block (`:3666-3672`). **New at a start:** kind `logout` is removed; kind `shutdown` holds only with evidence. |
| `desktop-exit.json` | how Java ended | The wrapper, durably (`aresos-desktop-java:109-128`). Unchanged. | No facts. | Of another launch: ignored (`:2553`). |
| `desktop-guard.json` | the shutdown guard's fallback | The guard's command (`:5442-5446`). Unchanged. | Nothing to apply. | Unreadable: taken as "no answer" (`:3246-3251`). |
| `desktop.lock` (runtime folder) | a lock the wrapper takes and Java inherits | The wrapper. Unchanged. | No game runs. | An error is "unknown", never "free" (`:5380-5391`). |
| `/usr/share/aresos/desktop-world-switch` | whether it exists | The build of a test image. G2 only; package 7 deletes the check. | Styles are not read, `world` refuses, the image behaves as today. | |
| In memory only, by rule | the pressure sample and its time; "Start anyway"; the restart timer | | A new supervisor has none, so it admits nothing before its own first sample. | |

**Image changes.** An image changes only at a reboot (`docs/EMERGENCY.md:30-34`), and the runtime folder is new
after one. So only the durable files cross.

| Direction | Record | Read as |
|---|---|---|
| R29's records, read by the new supervisor after the update | `desktop.json` | The same schema. R29's decisions belong to a login that ended: ignored. An open stop record is closed as today (`:4182`). Latches stay. |
| | `settings.json` | No `home`: `minecraft`. The world starts as on R29. |
| The new records, read by R29's supervisor after `at previous` | `home = picture` | R29 reads no style. Its `aresos-settings` ignores the name and drops it at its next `set` (`aresos-settings:61-67`, `:110-116`). **The world starts at boot, as R29 always does. He has a home.** |
| | `disposition` with `state: OFF` or `labwc` | Of a login that ended. Even if it matched, R29 takes an unknown state as no decision and begins (`:1905-1909`, `:1964`). |
| | `stop` with `kind: off`, `style` | A closed record is only shown by `status`. An open one whose launch is gone is closed by R29's own rule (`:4182`). The style is not applied; the world is on. |
| Both | the schema | `desktop.json` stays schema 1: a higher number would make R29 latch `state` at boot (`:1221`). No top-level key is added, so the frozen key list in `os/tests/test_aresos_guardian.py:33-36` stays true and R29 drops nothing when it saves (`:1233-1241`). |

## 5. One rule for a new supervisor

### The rule

`start()` does these in this order. Steps 1, 3, 4 and 5 are today's, in today's order (`:1913-1950`).

1. **Who am I.** The instance from the runtime file, and with the labwc named in the environment the session key
   (`:3646`).
2. **The style,** read once, and only where the switch file exists.
3. **What runs.** A JVM whose PID and start ticks are alive is adopted (`:1974`). Nothing is ever started beside it:
   the lock, and door 2's "already running" (`:2451-2453`). A live game under a normal style sets
   `home = minecraft` (row 26).
4. **The parts every style needs:** the helper, the watch on labwc, the native home (`:1930-1936`).
5. **Settle what the dead supervisor left, each exactly once.** An ended launch (`:1947`). An open stop record
   whose launch is gone (`:1948`); for kind `off` with a confirmed save the style is written first. The guard's
   record (`:1949`). An unexplained end (`:1950`). And its operations: **a logout's block is removed; a shutdown's
   block is kept only with present evidence** (labwc is gone, or systemd does not clearly say that the system is not
   stopping, the test `request_stop` already uses at `:3723`). A stop on an adopted game is called off before its
   SIGTERM and goes on after it, as today (`:4215`). Last, under a normal style the session's decision is dropped.
6. **The state.** With an adopted game it comes from the game, as today (`:1937-1945`). Otherwise from `rest()`.

`rest()` returns the first of these that holds:

| # | Fact | State |
|---|---|---|
| 1 | The session is ending: labwc is gone, or a block that step 5 kept | STOPPING (`session`) |
| 2 | The style is a normal one | OFF (`off`). Nothing is armed. A latch waits (section 8). |
| 3 | A latch | RECOVERY with its reason |
| 4 | This session key's decision | What it says: a restart at its kept deadline; OFF (`quit`); OFF (`waits`) with the sampler; a window that waits for him |
| 5 | Nothing | A start is owed: `begin()` |

The rule's other half is where decisions are written:

- **W1. With the close.** Every end of a launch writes the decision in the same write as its accounting.
  A quit, a crash and a kill do today (`:2674-2699`). G2 adds the stopped launch: `close_record` (`:4139`) writes
  `quit` with the close, for every kind. Two exceptions: over a latch it writes none, and a confirmed `off` writes
  none because the style holds it.
- **W2. Before the act.** A stop that finds nothing running (`:3751`) first makes sure a decision is on disk. A
  latch or a decision that already waits for him stays. Anything else (nothing, a due restart, a waiting start)
  becomes `quit`. Under a normal style it writes nothing: the style holds it.
- **W3. Bound to the login.** A decision carries the session key, instance and labwc, and counts only for it.
  Where the supervisor cannot identify its labwc (`:3652-3657`), that is the instance alone, as today.
- **W4. Cleared by a start.** `begin()` clears the decision before it checks anything, as today (`:2077`).

So "nothing" in row 5 can mean only two things: this login has not decided yet, or a start was begun and not
finished. Both are a start that is owed.

### The structural change, and its cost

Today four places decide where the session rests, each with its own order: the end of `start()` (`:1951-1964`),
the end of a stop (`:4091-4112`), `settle_stopped` (`:4199-4213`) and the tails of `conclude` (`:2674-2699`). The
rule cannot be stated over four orders, and a normal style would need an exception in each. So `rest()` replaces
the first three, and `conclude`'s tails go through it whenever the style is a normal one. States with a live game
or a stop in flight are not touched. Cost: about 80 changed lines in those four places, and no new state on an
image without the switch. The existing tests must pass unchanged, except any that pin defects 1, 2 and 4.

### Every old state, crossed with every crash point

"Left behind" is what the new supervisor finds. Numbers in the third column are `rest()`'s rows.

| # | The dead supervisor was | Left behind | The new supervisor | Today |
|---|---|---|---|---|
| 1 | starting for the first time in this login, or inside `begin()`'s checks | an instance, no launch, no decision | 5: begins. The start was still owed. | the same |
| 2 | STARTING or SETUP (`setup`): Prism spawned, the wrapper has not asked yet | a launch, not accepted (`:2098`) | 5: begins again. Prism hands the launch to the Prism that runs (`:1124-1125`); the lock allows one game. | the same |
| 3 | in the hand-off: a JVM authorized, none reported | `accepted`, no PID | waits for the wrapper's word while the lock is held, then accounts for the start (`:2008`) | the same |
| 4 | IN_WORLD, STARTING with a JVM, or a window over a running game (`slow_start`, `unready`, `helper`, `save_failed`) | a live JVM | adopts it: STARTING, then IN_WORLD at its next heartbeat; with a latch, RECOVERY | the same |
| 5 | STOPPING, a stop that can be called off (`stop`, `restart`, `logout`, `off`), before SIGTERM | an open stop record, `sigterm` false; for a logout its block | adopts, calls the stop off, removes the block. The game runs and the style is unchanged. | the same for the first three (`:4228`) |
| 6 | STOPPING after SIGTERM with Java still there; also RECOVERY (`stuck`) | an open record, `sigterm` true | adopts; the stop goes on inside what is left of its 60 s. `restart` and `logout` end as a plain stop, `off` stays `off`, `shutdown` stays. | the same (`:4232-4243`) |
| 7 | IN_WORLD, and the game ended while no supervisor ran | a PID that is gone; an exit record, or none | accounts once (`:1992`). His quit: *quit*. A crash: counted, restart at its deadline. SIGKILL or no facts: the latch `killed`. Under a normal style: accounted and counted, then 2. | the same |
| 8 | STOPPING: Java gone, the record not yet closed | an open record, its launch gone | closes it with the decision (W1): *quit*; unsaved: the latch | `stop`, `restart`: the same end (`:4204`). `logout`: row 10. |
| 9 | STOPPING (`stop`, `restart`): record closed, session not yet settled | a closed record, no decision | 4: *quit*, written with the close | **the world starts again** (*run*) |
| 10 | STOPPING (`logout`): the game closed, labwc not yet asked. **T645.** | a closed record, a logout's block | removes the block; 4: *quit*. The home, the search and the window are back, and he can log out again. | **black for good** (*run*) |
| 11 | STOPPING (`logout`) with nothing running | a logout's block; the decision W2 wrote | removes the block; 3 or 4: what was kept, else *quit* | **black for good** (*run*) |
| 12 | a logout: labwc asked, not yet gone | the block; a labwc that is ending | *quit* for that moment, and nothing starts; labwc's end then ends the session (`:4938`) | STOPPING, then the same end |
| 13 | `off`: Java gone on a confirmed save, the style not yet written | an open `off` record, its launch gone | writes the style, closes the record. 2: OFF (`off`). | new |
| 14 | `off`: the style written, the record still open | the same, and `home` already says it | writes the same value again, closes. 2: OFF (`off`). | new |
| 15 | `off`: Java died during the save | an open `off` record, no confirmed save | closes it and latches `unsaved`; the style stays Minecraft. 3: RECOVERY. | new; as a `stop` today |
| 16 | `world on`, at each of its steps | | section 6: OFF (`off`), OFF (`waits`), or row 1 | new |
| 17 | STOPPING (`session`) after a shutdown began | a shutdown's block | with evidence: 1, STOPPING. Without (labwc lives and systemd says it is not stopping): the block is removed, and 3 or 4 decide: *quit* by W1 or W2. | STOPPING whatever the evidence |
| 18 | RECOVERY with a latch | the latch | Minecraft style: 3, the same window. Normal style: 2, and the latch waits. | the same |
| 19 | a window that waits for him: SETUP (`setup_closed`, `setup_cancelled`, `setup_crashed`), AUTH_REQUIRED, RECOVERY (`prism_failed`), *quit* | the decision | 4: the same state | the same within one login |
| 20 | a window that is never kept: RECOVERY (`guard`, `locked`, `lock_unknown`), SETUP (`setup_unfinished`) | nothing | 5: `begin()` runs the same check. The same window, or the start that was owed. | the same |
| 21 | STARTING (`restarting`) | the deadline | Minecraft style: 4, the restart at its deadline, 20 s at most (`:305`, `:1900`). Normal style: dropped in step 5. | the same |
| 22 | OFF (`off`) | the style | 2: OFF (`off`), whatever else is on disk and whatever the clock says | new |
| 23 | OFF (`quit`) or OFF (`waits`) | the decision | 4: the same kind. `waits` samples again and starts on its first fresh, clear sample. | new |
| 24 | anything, and the login then ended: a reboot, or a new login in a runtime folder that was kept | decisions and blocks of another session key | none of them counts. Minecraft style: 5, the login's first start. Normal style: 2. The style and the latches stay, and an open stop record is still settled (rows 8, 13 to 15). | a reboot: the same. A kept folder: **his quit holds into the next login** (*run*). |
| 25 | anything, and labwc is gone | | 1: STOPPING, and the supervisor exits (`:4913`) | the same |
| 26 | running a game while the file names a normal style. The supervisor's own order cannot produce it (section 6); a hand edit can. | a live JVM, `home` not `minecraft` | adopts, sets `home = minecraft`, logs one line. What runs wins: closing his world on the word of an edited file could cost building work. | new |

**No row ends badly.**

- *A black or dead session.* STOPPING (`session`) is reached only in rows 17 and 25, each with present evidence
  that the session is ending. Every other row has the helper and the native home (step 4) and a state that shows
  a window or the home.
- *A second game.* Rows 2, 3, 4 and 26 meet a game or a start that may still arrive. Each adopts or waits; the lock
  and door 2 refuse a second JVM.
- *A world nobody asked for.* Rows 1, 2, 20, 21 and 24 start one. Each is the login's first start in the Minecraft
  style, a start he began, or a restart that was due. Row 9, the one that was not, is closed by W1.
- *B371's wait for the network* lengthens the Prism phase of row 2 by up to 10 s. No row depends on its length.

## 6. Off and on: one writer, and the order (row 4)

**The supervisor writes `home`.** Every change of `home` to or from `minecraft` is one request to the supervisor:
socket op `world`, as `aresos-desktop world off [--style picture]` and `aresos-desktop world on [--anyway]`. The
supervisor calls `set_value` of `aresos-settings`, loaded as a module as the indicator loads it
(`aresos-indicator:402`), with the file's path from its own `Paths` (`aresos-settings:110`). From package 7,
`aresos-settings set home …` is a client of the same request and never writes the file itself. With no
supervisor answering, the change is refused: no helper and no home run then either.

**The invariant.** A world is started only while the file says `minecraft`. The file names a normal style only
after the world is closed on a confirmed save, or was not running.

**Off: the stop first, then the write.**

| Step | A crash after it settles to |
|---|---|
| 0. Refused, and nothing changes: no switch file; the session is ending; a stop runs; from package 7, no live view `home` with the search | |
| 1. The stop record is opened durably: `kind: off`, `style`, the launch (`:3762`) | row 5: called off. World on, style Minecraft. |
| 2. The save is confirmed. The record says `sigterm`, then Java gets SIGTERM (`:3906-3914`) | row 6: the stop goes on as `off` |
| 3. Java has exited | row 13: the style is written, the record closed |
| 4. `home = <style>`, file and folder fsynced | row 14: written again, closed |
| 5. One write closes the record, accounts for the launch and clears the decision | row 22: OFF (`off`) |
| 6. The lock is free: OFF (`off`), and the caller hears it | |

- **Nothing running** (lock free, `:3751`): only step 4, then OFF (`off`). No record is needed: before the write
  nothing happened, after it the switch is done.
- **The save is not confirmed:** the stop is called off as today (`:3891-3899`). The game runs, the style stays, and
  the window says "Your home style was not changed" with today's reason.
- **The stop overruns its 60 s** (`:4066`): the record's kind becomes `stop` in the same write, and the caller hears
  "not changed". When Java ends later, that is a plain stop: *quit*. An answer once given stays true.
- **`home` cannot be written** in step 4: the record closes with the decision `quit`. The world is closed for this
  login, and the reply says why the style is unchanged (known limit 5).
- A `stop` of kind `off` is added to the kinds that can be called off (`:332`), never goes black (`:377`), and holds
  the lid block like every stop (`:3742`).

**On: the request first, then the write, then the start.**

| Step | A crash after it settles to |
|---|---|
| 0. Refused, and nothing changes: no switch file; the session is ending; a stop runs. With a game that already runs or starts there is nothing to do, and the reply says so. | |
| 1. The decision `waits` is written | the style is still a normal one: OFF (`off`), and step 5 of the rule drops the decision. Nothing happened. |
| 2. `home = minecraft`, file and folder fsynced | row 23: OFF (`waits`). The first fresh, clear sample starts the world, through both doors. |
| 3. Admission at this moment (section 8), or `--anyway`. Admitted: `begin()` clears the decision (`:2077`) and goes through door 1. | before Prism: row 1. After: row 2. Either way the start he asked for goes on, once. |
| 3'. Not admitted: OFF (`waits`). The reply and, from package 7, a toast say: "Memory is nearly full. The world starts when there is room." | row 23 |

- **With a latch,** step 1 is left out. The style is written and `rest()` gives RECOVERY: the latch's window opens
  and waits for `retry` (row 7 of the gate).
- **From OFF (`quit`)** the style is already `minecraft`: steps 1 and 3.
- **`home` cannot be written** in step 2: the decision is removed again, and the reply says that nothing changed.
- **The start itself is `restart`'s** (`start_again`, `:3983-3995`): the start-up cover with no app window open,
  otherwise the world's window waits below the app in front. SETUP on a laptop without a home is today's
  (`:2053`); package 12 adds the way back out.

So every crash point ends in one of gate 2's two states: the world closed and the style a normal one, or the style
the Minecraft world and the start on its way through the doors.

## 7. The two doors, and every timer (rows 1 and 2)

**Door 1 is `begin()`** (`:2067`). It is the only caller of `start_launch`, which is the only place Prism is
spawned (`:2093`, `:2107`). It refuses in a normal style, whoever calls. **Door 2 is `on_jvm_start`** (`:2435`),
which every JVM passes because the managed instance runs Java only through the wrapper. It refuses in every kind
of OFF, before the guard is asked or the pins are read. With no supervisor at all, the wrapper refuses by itself
(`aresos-desktop-java:238-246`).

**Entering OFF forgets the launch.** A launch whose Prism still runs and has not handed over is dropped from the
supervisor's memory and the runtime file. Its later events (Prism's exit and the `killed` latch a SIGKILL would
bring, `:2417-2431`; `prism_gave_up`; the cover's wait) then decide nothing, and its wrapper meets door 2.

| What could start a world | In OFF (`off`) | In OFF (`quit`) and OFF (`waits`) | He is told |
|---|---|---|---|
| The login's first start, and "nothing kept" (`:1964`) | `rest()` row 2 comes first; door 1 behind it | not reached: a decision is kept | nothing |
| The automatic restart after a crash: the timer `retry_at` (`:3002`) and a kept deadline (`restore`, `:1893`) | never armed: step 5 dropped the decision, and `rest()` arms it only in row 4. Door 1 behind it. | none exists: a quit and a waiting start keep no deadline | nothing |
| `retry` (`:3096`) | refused before anything is reset, so a latch stays | starts the world, as today from the `quit` window. In `waits` it is "Start anyway" (question 4). | "Your home style is Picture, so the Minecraft world is not started. Pick the Minecraft world to start it." |
| `restart` (`:3715`) | refused the same way, before a stop begins | as today with nothing running: starts | the same line |
| `stop`, `logout`, a shutdown | work as today with nothing running; nothing starts | the same; a waiting start ends (W2) | today's replies |
| Prism's own window, or a Prism left from before | door 2 | door 2 | In Prism's log, from the wrapper (`aresos-desktop-java:247-250`): "Minecraft is not started: your home style is Picture. Pick the Minecraft world to start it." In `quit` and `waits`: "… your home style is the Minecraft world, and it is closed for now. Start it from the home." |
| A late exit record that turns a `killed` latch into a crash (`check_unresolved`, `:3019`; `reconcile`, `:2561`) | accounted and counted; `conclude`'s tails go through `rest()`, so no restart is armed | cannot occur: it needs the latch, and a latch outranks the decision | nothing |
| The waiting start's sampler | does not exist | only in `waits`, armed by the record alone | the toast above |
| A wake signal (package 9) | G2 has no such op: an unknown op is refused (`:5058`). Package 9's op is logged and dropped here, as HOME-OUTSIDE section 6 says. | the same; what a wake does from OFF (`asleep`) is package 9's | |
| Readiness and heartbeats (`:2312`), the hub's start timeout, the hand-off timers, `finish_jvm` | each needs a launch; OFF has none | the same | |
| Helper and native home restarts, the beat's end, the `killed` latch's pressure sampler (`:3016`) | run in every state and start no game | the same | |

`pending()` (`:2970-3034`) is the full list of timers. Three of them can lead to `begin()`: `retry_at`, the check
for an unexplained end (through `conclude`), and the new sampler. Each has its row above.

## 8. The waiting start, admission and the latches (rows 5, 6 and 7)

**One record.** A waiting start is the session's decision with `reason: waits`: one field in the one record the
supervisor already keeps. Nothing else stores it: no timer on disk, no runtime field, no flag in the helper.

- **Made** only in step 1 of `world on`.
- **Kept** across a new supervisor (row 23).
- **Tested** once by the request that made it, then only by the sampler: `sample_pressure` every 5 s (`:301`,
  `:3062`), armed while the decision says `waits`. A second `world on`, a helper message or `status` tests nothing.
- **Starts once.** `begin()` clears the record before anything is checked or spawned. If door 1's checks then
  refuse (the guard, the lock, the pins), a window says why and nothing waits any more.
- **Ended** by `world off` (the style becomes normal and the decision is dropped), by `stop`, `logout` and a
  shutdown (W2 replaces it with `quit`), and by the login's end (W3: the next login has another session key).
- **Shown** in G2 by `status`: `state: OFF, reason: waits`. The helper's state packet keeps `world: off`: today's
  helper refuses any other value (`aresos-shell:519`), so `waits` in `screens` is package 7's, with the hub.

**Admission** is one function, `admit()`. It admits only on a sample that this supervisor took itself, that could
be read, that is at most `PRESSURE_GAP` old (10 s, `:303`), and whose value is at most `PRESSURE_CLEAR` (`:299`):
package 7's form from HOME-OUTSIDE section 12. `world on` takes one sample at that moment. A new supervisor has no
sample, so it admits nothing until its own first one. "Start anyway" is an argument of one request and of one
`begin()`. It is never written down, so a supervisor that dies before acting on it leaves a start that waits.
Gate 3 replaces what `admit()` measures, not where it is called.

**Door 2 takes no sample of its own** until gate 3 says what to measure. It enforces the state: a start that waits
is OFF, so Prism's own button cannot pass it. An admitted start has left OFF, and its JVM passes as today.

**Latches.** Turning the world on resets nothing: `world on` never calls `reset()` (`:1251`), and `retry` is
refused in OFF (`off`) before it could. In a normal style every latch is kept on disk, opens no window, and shows
the moment the style is the Minecraft world (`rest()` row 3). Under the Minecraft style a latch outranks `quit`
and `waits`: its window opens at once, as today.

| Latch | Made by | Can a start make it before any launch? |
|---|---|---|
| `state` | `Persisted.load`: `desktop.json` unreadable (`:1217-1222`) | yes, at load |
| `killed`, with `unresolved` | a SIGKILL or an end nobody explains (`:2661-2671`); Prism killed (`:2427`) | yes: accounting for a game that ended while no supervisor ran (`:1947`) |
| `crashes` | the third counted failure (`:2692`) | yes, the same way, or by a late exit record (`:2561`) |
| `unsaved` | a stop record that closes without a confirmed save (`:4150-4154`); the guard's record (`:3263`) | yes: a stale stop record (`:1948`), the guard's record (`:1949`) |
| `inputs`, `instance`, `world_missing`, `world_damaged` | the checks behind door 1 (`:2089`, `:3224`) and door 2 (`:2457`); a ready report of a damaged home (`:2383`) | no. In OFF no door is passed and no game runs, so OFF cannot make them (row 8). |

## 9. A start that needs nothing of Minecraft's (row 8)

**The pins become a start's business.** Today `supervise()` reads them and exits without them (`:5275-5285`), so
the keeper tries five times and gives up into a terminal (`:309`, `:5303-5336`). G2 builds the loop without them.
`Supervisor.pins()` reads them at the first use behind a door and keeps them. A failure there is the latch `inputs`
with the reason in its window. `message()`, `status()` and the leftover list work without pins.

| Step of today's start | Runs in OFF (`off`)? | Order, and what changes |
|---|---|---|
| Read the pins (`:5278`) | no | moved behind the doors |
| Load `desktop.json` (`:1630`) | yes | 1 |
| Runtime file, instance, view token (`:1914-1928`) | yes | 2 |
| Read the style | yes, new | 3; his settings file, nothing of Minecraft's |
| Adopt a live JVM (`:1929`) | yes | 4; reads `/proc` only |
| Start the helper (`:1930`) | yes | 5 |
| Log the leftover homes (`:1933`) | no | it needs the pins; it runs with the first `begin()` |
| Watch labwc (`:1934`), start the native home (`:1936`) | yes | 6, 7 |
| Account for an ended launch, a stale stop, the guard's record, an unexplained end (`:1947-1950`) | yes | 8; accounting only. `note_first_home` (`:3170`) is skipped while no pins are loaded. |
| `rest()` | yes | 9: OFF (`off`) |
| `begin()`: the guard (`:2080`), the lock (`:2082`), verify the inputs, make the instance, check the home (`:2089`), the cover, Prism (`:2107`) | no | only behind door 1 |

So with the pin file gone and no Prism folder, the helper and the native home are up and the supervisor stays.
`world on` then writes the style, `begin()` fails at the pins, and the reply and the window give the reason
(question 1). In the Minecraft style the same fault now shows one window over a running home, not the keeper's
terminal.

## 10. What G2 builds, and what it leaves

**Builds, in the supervisor and `aresos-settings`:** W1 to W3 and step 5's rule for blocks; `rest()`; the pins behind
the doors; the name `home` (`minecraft`, `picture`; default `minecraft`) with its reader and its durable, locked
write; the state OFF with `off`, `quit` and `waits`; both doors; the op `world` and its command; the stop kind
`off`; the waiting start and `admit()`; the tests and the VM pass.

**Reachable only with the switch file.** Without `/usr/share/aresos/desktop-world-switch` the supervisor never
reads the style, never enters OFF, and answers `world` with "Home styles are not part of this AresOS version yet."
`aresos-settings set home` is refused by the command itself until package 7. `/usr` cannot be written on the
laptop, so only an image built with the file has the switch.

**What changes on every image.** In faults: rows 9, 10, 11 and 17 (no black session, no world after a `stop`), and
an unreadable pin file shows a window over a running home. In plain use, only where the runtime folder outlives
a logout (row 24): a login after his quit then starts the world, as a login after a reboot does today.

| Left to | What | Why not in G2 |
|---|---|---|
| Package 7 | `set home` as a client of `world`; the menu and search rows; the check for a live view `home`; stopping Prism's scopes; `waits` in the state packet and `screens`; notices and toasts; the home in place of the `quit` window; no black screen at a shutdown in a normal style; the memory readings; deleting the switch check and RECOVERY (`quit`) | Each is something he sees, or needs the hub's helper. Gate 2 needs none of them. |
| Package 3V | the value `video` and `aresos-desktop video`; what an older image makes of `home = video` after a rollback (an unknown value reads as the default) | no world change |
| Package 9 | OFF (`asleep`) as a fourth reason of the same record under the same `rest()`; the `wake` op, dropped in `off` and `quit`; whether a wake signal may make a waiting start (gate 2 says only his request does; gates 1 and 3 decide) | needs the sleeping states |
| Package 12 | the default `picture`; "a laptop that has a home keeps it"; no first start at boot; the way back out of SETUP | needs the flip |
| Gate 3 | what `admit()` measures; a sample at door 2; admission for today's starts | the study's call |

**Left out on purpose.**

- *A written "start owed" mark,* so that row 5 of `rest()` could fail closed. It costs a write in every start,
  and a supervisor that dies once at boot would leave the world closed until he asks. W1 and W2 remove every known
  way to reach row 5 without an owed start, and the crash sweep (section 11) checks it at every write.
- *A second, supervisor-owned record of OFF (`off`).* Two records for one fact need a rule for when they differ;
  that rule would be row 4 all over again.
- *The session's style in the runtime file,* to survive an unreadable settings file within one login (question 6).

## 11. Tests

All are plain tests on the supervisor with the tests' fake runner and clock (`os/tests/test_aresos_desktop.py:148`,
`:336-361`). A new supervisor is a second `Supervisor` on the same folders, as
`os/tests/test_aresos_guardian.py:987` does. A new login is another labwc identity in the same runtime folder. A
reboot removes the runtime files (`test_aresos_guardian.py:589`).

| Test | Rows | What it shows |
|---|---|---|
| **Crash sweep** | 1 to 17 | Each operation runs once to its end: `stop`, `restart`, `logout`, a shutdown, `world off` with and without a game, `world on`, `world on --anyway`, `world on` under a latch, his quit, a crash. After every file write and every call into the runner, the folders and the fake's live processes are copied. A new supervisor starts on each copy. Never: STOPPING without evidence, a Prism that the row does not owe, a second JVM accepted. Each copy ends in the row's state. |
| Replacement | 21, 22, 23 | In `off`, `quit` and `waits`: a new supervisor, the clock moved past every deadline in `pending()`. No Prism, the same kind. With a kept restart deadline under a normal style: dropped. |
| Doors | section 7 | `jvm_start` is refused in each kind with a line that names the style, and the guard and the pins were not asked. `retry` and `restart` in `off` are refused and the latch stays. A late exit record in `off` arms nothing. |
| T645 | 10, 11, 12 | The logout cut at each point, with and without a game, with and without the switch: the block is gone, the home is wanted, the search route is `view`, the state is *quit*. |
| The login's end | 24 | `quit` and `waits` under a new labwc in a kept runtime folder: void; the Minecraft style begins. |
| Evidence | 17, 25 | A shutdown's block with systemd "stopping", with no clear answer, and with "running" and a live labwc. |
| Off | 13, 14, 15; section 6 | Each step's crash; the failed save; the overrun; the failed write. |
| On and the waiting start | 16, 23; rows 5 and 6 of the gate | Made only by `world on`. Survives a new supervisor. Starts once on the first clear sample. An unreadable sample, a sample older than `PRESSURE_GAP` and a new supervisor's missing sample admit nothing. Gone after `world off`, `stop`, `logout`, a shutdown and a new login. `--anyway` leaves nothing on disk. |
| Latches | 18; row 7 of the gate | Each latch of section 8 under a normal style: no window, kept, shown after `world on`, cleared only by `retry`. |
| Without Minecraft | row 8 of the gate | No pin file and no Prism folder; the pins' reader fails if called. In `off`: the helper and the home are started, the supervisor stays, the guard was not asked. `world on` answers with the reason and spawns nothing. |
| What runs wins | 26 | A live JVM under `home = picture`: adopted, and the file says `minecraft`. |
| No switch | section 10 | `world` is refused; a file that says `picture` is not read and the world starts; his quit is RECOVERY (`quit`). |
| Image changes | section 4 | R29's frozen loader (the pattern of `test_aresos_guardian.py:33-48`) reads every new record without a latch. R29's `chosen()` on a file with `home` gives its own defaults. The new supervisor on R29's records begins. |
| Settings | section 4 | `home` is read; an unknown value is the default; `set home` is refused by the command; two writers at once lose no value; the folder is fsynced. |

**The VM pass,** on a test image that differs from the build by the switch file alone and is never published:
boot into the world; `aresos-desktop world off`; `settings.json` says `picture` and no Prism or Java process runs;
reboot; the helper and `aresos-home.scope` run, no Prism, no Java, and `status` says OFF (`off`); kill the
supervisor and wait for the keeper's next one: the same; `world on`: the world starts and `status` reaches
IN_WORLD. The pass also repeats T645 once for real: `logout` with the supervisor killed after Java's exit, and the
session shows the home and takes a second `logout`.

## 12. Build steps

One fresh agent each. Main works after each: steps 1 to 3 are fixes to today's states with their own tests, and
steps 4 to 6 do nothing without the switch file. Every step runs the whole supervisor suite.

| Step | What | Size | Seen on a published image |
|---|---|---|---|
| 1 | **Decisions with their close.** W1, W2, W3; a logout's block removed at a start; a shutdown's block only with evidence. The crash sweep's harness, for today's operations. | M | rows 9, 10, 11 and 17 in faults, and row 24. T645 is closed here. |
| 2 | **`rest()`.** The three tails and `start()` on one function. No behaviour change: the sweep and the suite pass as after step 1. | S | nothing |
| 3 | **The pins behind the doors.** | S | an unreadable pin file: one window, not the keeper's terminal |
| 4 | **The style and OFF (`off`).** `home` in `aresos-settings`, the switch file's check, `rest()` row 2, both doors, the forgotten launch, `conclude`'s tails, `status`. Entered only by a file that says `picture`. | M | nothing |
| 5 | **`world off` and OFF (`quit`).** The op and the command, the stop kind `off`, section 6's off table. | M | nothing |
| 6 | **`world on`, the waiting start, `admit()`.** | M | nothing |
| 7 | **The VM pass** and its report. | S | nothing |

G2 is L, not HOME-OUTSIDE's M. Steps 1 and 2 are T645's fault and were not in its estimate.

## 13. Known limits

| # | Trigger | Harm |
|---|---|---|
| 1 | `settings.json` cannot be read (a hand edit, a damaged disk) when a supervisor starts | It reads as `minecraft` (HOME-OUTSIDE section 6), so a normal home becomes the world at that start. Nothing is lost; his next `set` of any setting repairs the file. |
| 2 | He goes back to R29 and changes a setting there | R29 drops `home`. The next update starts in the Minecraft style and he picks his style again. |
| 3 | The runtime file is damaged or removed during a login | A new instance: this login's `quit` or `waits` is void and the Minecraft style begins. A game that still runs holds the lock, so the window `locked` shows and no second game starts (`:2083-2087`). |
| 4 | The supervisor is replaced in the middle of a switch | The command's caller gets "did not answer", though the switch settles by rows 5, 6, 13 and 14. He sees the result, not a reply. |
| 5 | `home` cannot be written after the world closed (a full disk) | The world is closed for this login and starts at the next one. The reply says so. |
| 6 | Until package 7: a `stop` while Prism is still loading (defect 3) | The game starts after "Nothing to stop". OFF (`quit`) with door 2 ends it; without the switch it stays as today. |
| 7 | Until package 7: Prism is not closed by `world off`. Whether it stays open after the game exits is HOME-OUTSIDE's assumption (`:1642` there), *not verified* here. | If it stays: about 418 MiB, and its Launch button is refused at door 2. |
| 8 | The keeper gives up after five failed supervisors in ten minutes (`:309`) | No supervisor, so no helper and no search, in any style; its terminal says to log in again. As today. |

## 14. Where this note departs from HOME-OUTSIDE

1. **"With no setting"** (section 10, order notes). G2 adds the name `home`, read by the supervisor and closed to
   the command. The settings file is OFF (`off`)'s only durable record; without the name G2 would need a record of
   its own that package 7 must then keep in step or move.
2. **Who writes the file** (section 5's rows for the commands and the settings; "ends in one supervisor request").
   There the settings program writes and then asks, and `world off` names no style. Here the supervisor is the only
   writer of a change to or from `minecraft`, and `world off` carries the style. A design in which the program writes
   needs the supervisor to write anyway when a save fails, and a client that dies between its two steps leaves a
   state that only it could repair.
3. **A waiting start under OFF (`off`)** (section 6's table "OFF with a pending start"). Here the style is written
   before the start is tried, so a start always waits under the Minecraft style. If the login ends while it waits,
   the next login starts the world as any login in that style does.
4. **"`screens` shows it as `waits`"** (gate 2, row 5). In G2 only `status` does (section 8).
5. **"A memory test at both doors"** (section 12, rule 2). Door 2 enforces the state and takes no sample until
   gate 3 (section 8).
6. **"As today's quit is"** (gate 2, row 3). Today's quit is bound to the instance and holds into the next login
   when the runtime folder is kept (*run*). Here it is bound to the login.
7. **Disagreement with the code:** HOME-OUTSIDE says a plain `stop` opens the `quit` window. During Prism's loading
   it does, and the game then starts anyway (defect 3).

HOME-OUTSIDE's supervisor references, by name: `:1786-1812` is `restore` (`:1893`); `:1982-1995` is `begin`
(`:2067`); `:2182-2236` is `on_jvm_start` (`:2435`); `:1828-1830` is the accounting in `start` (`:1947-1949`);
`:1838-1840` is the latch at a start (`:1957`); `:1967` is `guard_armed` in `begin` (`:2080`); `:4568-4578` is
`supervise` (`:5275`); `:2421-2428` and `:3590-3591` are the two `quit` settles (`:2681`, `:4112`).

## 15. Open questions

Marked **(he sees it)** where the answer changes what the owner sees or does.

1. **(he sees it) `world on` when door 1's checks fail** (the pins, the instance, a missing or damaged home). The
   style becomes the Minecraft world and the recovery window says why; picking his normal style again brings his
   home back. The other way is to check first and stay on the normal home. *Recommendation: the first.* It is what a
   boot in that style does, and most of those faults need the window's instructions anyway.
2. **(he sees it) While a start waits for memory, his home is already the Minecraft style:** the picture and the
   bar, no icons (departure 3). Writing the style only at admission would keep his normal home until then, at the
   price of a waiting start under every kind of OFF and a pick that a reboot forgets. *Recommendation: the style
   first.*
3. **(he sees it, from package 7) Prism's own Launch button after his quit is refused.** Gate 2's row 1 asks for
   it; today it starts the game. *Recommendation: keep the gate's rule,* because a start that waits for memory is
   the same state and must not be passed there. Tell him with package 7.
4. **(he sees it, rarely) `retry` while a start waits** starts the world at once, like "Start anyway".
   *Recommendation: yes.* It is his act, and it is what `retry` does from the `quit` window.
5. **Door 2 without a sample of its own** until gate 3. *Recommendation: yes;* a refusal there can only show as a
   failed launch in Prism.
6. **(he sees it, in a fault) An unreadable settings file reads as `minecraft`** also for a supervisor replaced
   within a login (known limit 1). Keeping the login's style in the runtime file would hold a normal home until the
   next login. *Recommendation: leave it a known limit;* it is one more record for a file that only a hand edit breaks.
7. **Steps 1 and 2 ahead of the rest.** They fix three defects of today's image and need nothing of OFF.
   *Recommendation: build and release them first;* steps 3 to 7 follow on a supervisor that already has one rule.
