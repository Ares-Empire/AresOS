# Verdict: gate 2, OFF holds, and one rule for a new supervisor

**Subject:** `docs/design/GATE-2-OFF.md` at `f9203ed2`. **Outcome: corrected.** What is built stays: OFF in three kinds,
the two doors, `world off` and `world on`, a start that needs nothing of Minecraft's. One rule inside it is replaced.
The lead (`linux-hub`, Claude Opus) reconciled the answers on 2026-12-02.

| Seat | Model | Round 1 | Round 2 |
|---|---|---|---|
| Crash states | Codex `gpt-6.2-astra`, xhigh | REDESIGN | CORRECT, with the amended proposal |
| Records and versions | Codex `gpt-6.2-sol`, xhigh | CORRECT | REDESIGN: replace W1 to W4 with an explicit choice, which is what this verdict does |
| Evidence (runs, prototype) | Claude Opus | CORRECT | CORRECT, with five added sentences |
| Goal and skeptic | Claude Opus | CORRECT | CORRECT, in a smaller form |

Each seat's two answers are in this folder.

## What was confirmed

Two seats repeated all four defects of section 2 by their own runs. The evidence seat built a prototype of the corrected
rule on a copy of the supervisor and cut it at every write, call and event, with the successor dying as well: 247
copies, none bad. Today's code had 17 bad ones in the same sweep of `stop`, `restart`, `logout`, a quit and a crash.
Not prototyped: `world on`, `waits`, the pins behind the doors.

## What was wrong

His choice was worked out from what had happened: how a launch ended, which kind the stop had, what had been cleared.
And a record did not say which login it spoke for. Four seats found the same fault in different places: a shutdown that
joins `world off` loses his choice; a late exit undoes a newer `stop`; yesterday's quit gets today's key.

## The correction

**C1. The choice is its own record.** `desktop.json` gets `choice`: the login's key, and `closed` or `waits`. It replaces
W1 and W2.

| Event | What it does to `choice` |
|---|---|
| A stop record is opened, of any kind (`stop`, `restart`, `logout`, shutdown, `world off`) | `closed`, in the same durable write |
| The same with nothing running, except `restart` | `closed`, written alone, before the answer and before a block is published. A failed write is logged and the stop or logout goes on. |
| A stop is called off, the game goes on | removed, in the write that closes the record |
| A quit in the game (exit 0), also one that is explained late | `closed` for the launch's own login, unless he has asked for a start or a stop since. Not during the first setup: there the kept window says what is next. |
| An accepted start: his request, the sampler's admission, an accepted `jvm_start` (today also Prism's own button) | removed. So `waits` is used up once, and a crash afterwards restarts as today. |
| `world on` that is not admitted | `waits`, written before the style |
| `retry` while a Java that had its SIGTERM is still there | nothing: it clears the window, not the choice |
| A `stop` that joins a `restart` | the restart is dropped, and the answer says so |
| Accounting, a crash, a latch, a restart deadline, the guard's record, `begin()` by itself | nothing |

**C2. Every record names its login.** The launch, the stop, an unresolved end, a kept window and a restart deadline carry
the session key they began in. An ending of another login is accounted for and may leave a latch; it never writes a
choice, a window or a deadline. Keys count as the same only when they are equal, null included. W3 and W4 stay for
windows and deadlines.

**C3. `rest()` reads in this order:** positive evidence that the session is ending; a normal style; a latch; a window
that waits for him; the choice of this login; a restart deadline; otherwise a start is owed. Every ending goes through
it, late ones too. An adopted game, or a start whose wrapper is still waited for, comes before it.

**C4. A stop carries the style it is for,** whatever its kind becomes. There is no kind `off`. The style is written once
Java's exit is proven (a failed PID watch proves nothing) and the lock is free, if the save was confirmed; then the
record closes. A shutdown that joins, the 60 s overrun and a second `stop` keep it. The overrun's answer is "Your home
changes when Minecraft has closed."

**C5. A block never makes a session black.** A logout's block is removed at a start. A shutdown's block counts only with
positive evidence; without it a resumed shutdown goes on as a plain stop and ends at *quit*. No timer asks again:
`retry` does. The supervisor that ran the shutdown's own stop keeps STOPPING unless systemd clearly says that the system
is not stopping.

**C6. An answer is a promise.** "Not started again", "Nothing to stop" and "changes when Minecraft has closed" must still
be true when Java ends later. A `stop` on a waiting start says that the waiting start is cancelled.

**C7. Taken out.**
- The folder lock in `aresos-settings` moves to package 7.
- Reading a kept RECOVERY (`quit`) as OFF (`quit`) goes: an image changes only at a reboot.
- Row 26 no longer writes the settings file. The game is adopted, and when it ends the home is what his file names.
- If writing the style fails at any point, `waits` stays; the answer says what is uncertain. An unreadable settings file
  is never overwritten by a replay.

**C8. The text.** Step 5's order in `start()` is written out (an ended launch, the stop and its style, the guard's
record, late facts, the block, dropping what a normal style voids). Section 7's table gets the missing routes: the stop's
own step that restarts, late `jvm_failed` and `jvm_exited`, `new_session()`, `forget-hub`, `use-home` and `status`
without pins. The power-loss pairs of the off and on tables are named. `status` keeps its field names and the meaning of
its states; every kind of OFF, and RECOVERY (`quit`) without the switch, counts as healthy for the check after an update,
which asks as the session's user (the socket refuses a root peer). The runtime folder does outlive a quick new login on
the owner's laptop: no linger, and logind waits 10 s (read by the OS lead).

## Disagreements, and how they were settled

- **Defect 3** (a `stop` while Prism loads, and the game starts anyway). The evidence seat would refuse the next
  `jvm_start` once. The other three: that request has no launch ID, so the refusal can hit his own click in Prism and let
  the cancelled launch through. **Known limit until package 7,** when door 2 refuses in every kind of OFF.
- **Waiting for the lock before writing the style.** The goal seat thinks Java's proven exit is enough. The other three
  want the lock too. **With the lock:** the stop waits for it anyway.
- **`forget-hub` and a new supervisor before `retry`.** Two seats wanted a record. **Known limit:** the start it makes is
  the one he was about to ask for.
- **The size.** The goal seat wanted `rest()` left out of the first step, then changed its mind: the endings must pass
  through it.

## Known limits, accepted

1. SIGTERM was recorded and the supervisor died before sending it: the game runs on, the `stuck` window shows after 60 s,
   and a second `stop` works.
2. Defect 3 and `forget-hub`, above.
3. A second supervisor started by hand, beside the keeper's, can read old state before it finds the socket taken.
4. No labwc identity at all: two such logins in a kept runtime folder cannot be told apart.
5. An unreadable pin file becomes a latch that needs `retry`, also after an update has repaired it.

## The tests the sweep needs

- It copies after the world's own events too (Java's exit, its exit record, the lock), and once at rest after the answer.
- It starts each operation also from Prism loading and from a due restart, and it joins requests: a shutdown into each
  stop, a `stop` into a `restart`.
- Whether a start is owed comes from the live run, never from the files.
- The fake has a real labwc identity. New logins in a kept folder are part of it.
- It compares every answer with the final state.
- Reboots at each copy, and release 29 reading each record and back.

## The order

1. The sweep's harness, showing today's defects.
2. C1, C2, C3 and C5 for today's operations. This closes defects 1, 2 and 4 and can ship alone.
3. The pins behind the doors.
4. The style and OFF (`off`).
5. `world off` with C4, and OFF (`quit`).
6. `world on`, the waiting start and `admit()`.
7. The VM pass.

After step 2 the owner notices one thing in normal use: if he quits the world, logs out and signs in again within about
10 s, the world starts. In faults he sees a window instead of a black screen.

## Corrections HOME-OUTSIDE needs with it

Lines at `c9d9a57f`: 440-441 (who writes the file), 484 (the settings lock is package 7's), 560 and 1426 (no sample at
door 2 until gate 3), 859-862 (a waiting start sits under the Minecraft style), 1189 (size L), 1266 (the name `home`
exists in G2), 1836 (bound to the login), 1845 (`screens` shows `waits` with package 7).

For package 7: `set home picture` must work when the keeper has given up and the lock is free, or a world that keeps
killing the supervisor leaves him no way out. `docs/EMERGENCY.md` gets one line: after going back to the previous
release the world starts again.

## After the council

The corrected note was checked twice on 2026-12-03. `CHECK.md` (Claude Opus, fresh, at `8230c39c`): READY, seven passages to
make clearer. `CHECK-2.md` (Codex `gpt-6.2-sol`, high, fresh, on those seven at `db16b15d`): three of them could be read in a way
that does harm. The note now has its sentences, with one addition to C1: a `logout` that joins a `restart` drops the
restart too, as a `stop` does, and is told whether the logout happened.
