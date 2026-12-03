# Confirmation of the last fix round of 372f

Claude Opus 5.5, fresh, 2026-12-03. The builder was a Codex model.

Commit: `8050898f491628f1a8be4ebc221deb73edeae272`, compared with `d22c57ce`. Line numbers are from this commit, in `os/config/usr/libexec/aresos-desktop` unless another file is named.

**In short:** all five fixes do what the order says, and I found no new problem of real harm. Without the switch, 20,000 random histories were identical to `d22c57ce`. One argument in `PROGRESS.md` (why the second removed line was redundant) is not quite right, but nothing starts because of it. A few of this round's lines have no test.

## The nine points

**1. Without the switch, the same as `d22c57ce`: confirmed. RUN.**
- I extended the last reviewer's comparison probe with:
  - a held or unreadable lock without a game;
  - eight pressure values;
  - open app windows;
  - more `retry`, `restart`, `stop` and `logout` after a quit, crash or kill;
  - the startup cover, the message windows and the black screen in the trace.
- 20,000 histories gave 0 differences in writes (file, order, kind, content), answers, `status`, timers and final files. 5,000 of them had open app windows.
- A first raw comparison did differ. The cause was the inode number in `first_home`, which changes from run to run. With it masked, nothing was left.
- The probe is sensitive. It caught all three deliberate changes:
  - calling off a stop over a held or unreadable lock without a waiting start;
  - `retry` looking at open apps;
  - `retry` from the sign-in window being covered.
- READ:
  - The new branch at 4603 needs a cancelled wait, which cannot exist without the switch (2086).
  - `retry()` passes `check_apps=False` there (3701), which is the old call.
  - The pressure sentence is the same string.

**2. S1: confirmed. RUN.** 4289-4292, 3576-3603, 4242-4246.
- **A repeat tries at once:** a repeated `world on` after a failed write takes a fresh sample. At 70% it waits and then samples every 5 s.
- **No unasked start:** in 22,500 random histories with the switch (disk faults, and lock faults in 17,500 of them) nothing started from a full or unreadable sample without `--anyway`, `retry` or `restart`. My probe's few flags were its own labels, a new login (where the old wait has expired), or known limit 29.
- **The sentence is true where it shows:** "AresOS tries again every minute…" is added only in OFF (`waits`) with the minute timer set. In a recovery window the window names only `retry`, and a failed `retry` says only "The start could not be confirmed on disk." Once the disk works, `retry` starts.
- **Nothing spins:** in 10,000 of these histories no timer stayed due after its tick.

**3. S2: confirmed. RUN.** 4281-4288. I tried Picture and Minecraft as home, each with and without `--anyway`.

| systemd says | What happens |
|---|---|
| no answer | "Shutdown could not be confirmed. Repeat world on to ask again." Nothing is written. |
| stopping | Refused. The block becomes a real shutdown block and the home setting stays. Nothing started in the next 70 s. |
| not stopping | The block goes and the normal path follows: a wait at 60%, a start with room or with `--anyway`. |

- **During a real session end it starts nothing.** Only a clear "not stopping" lifts the block, through the same function `retry` uses (4449). An active shutdown or logout is refused earlier, in `request_world()`.
- **The closed circle is gone:** my probe found 10 such ends in 7,500 histories with the old supervisor and none with the new one.

**4. S3: confirmed. RUN.** 4598-4610, 5084, 1596, 1613. I ran a held and an unreadable lock, each with `stop`, `world off`, `logout` and a shutdown, with a working and a failing disk, and then a replacement.
- **Working disk:** `closed` is on the disk before the answer, and no replacement started anything.
- **The words match the write in every case.** This includes an early write that failed and a later one that worked, the reverse, and a `stop` joining a `restart`. "Could not be confirmed" came only when no write was confirmed. Then a replacement can still start the world, and the sentence covers that.
- **A game that should have got its old choice back: none.** The branch needs no live launch and a choice of `waits`. `world on` never makes that choice over a running game. A game the supervisor can't see only loses a wait he had just cancelled.
- **`logout`:** called off, `closed`, no block left, rests in OFF (`quit`).
- **Shutdown:** doesn't take this branch. It writes its record and its block and stays in STOPPING. If systemd says the system isn't stopping, it is a plain stop and takes the branch.

**5. S4: confirmed. RUN.** 3591-3599.
- **Unreadable:** no value, NaN, below 0, above 100, infinite, or a reading that took more than 10 s (the last one by the existing test).
- **Full:** 10.01 to 100. **Admits:** 10.0.
- The sentence changes with each sample in both directions. From every bad value, a later 10.0 started the world once.

**6. K3: confirmed within one supervisor. RUN.** 4294, 4952-4959.
- **Not covered from the sign-in window:** directly, or after a wait ended by the sampler, `--anyway`, `retry` or `restart`. Also not after a failed consumption with the minute timer, a failed settings write that was repeated, or a lock held for a moment.
- **Covered as before:** an ordinary `world on`, an ordinary wait, and a start after the wait was stopped.
- **Exception:** a supervisor replaced during such a wait forgets it came from the sign-in window (small point 1).

**7. The two removed lines: neither matters.**
- **The ending check in `admit()`:**
  - RUN: 135,633 admissions, none while the session was ending or beside a stop.
  - READ: labwc's end and the stop follow each other in one step of the loop, and `begin()` checks again before any start.
- **The disarm in `world_on()`:** there is a history where it did something. RUN.
  - The file reads Picture while the supervisor uses Minecraft (limit 29), and a crash restart or a start waiting for the lock is due.
  - Then `world on` fails at the settings write. `rest()` does not disarm here, because it keeps the wait of an unconfirmed pick (2197-2201).
  - The old timer fires once. `begin()` disarms it, sees Picture and the wait, and goes back to rest. Nothing starts and nothing repeats.
  - So the result holds, but not for the reason in `PROGRESS.md` ("Both results … go through `rest()`, which disarms").

**8. The known limits: true.** `docs/design/GATE-2-OFF.md`:519, 546-549.

| Limit | How I checked |
|---|---|
| 4 (`stop`, then `retry`) | RUN, also with a recovery window in between |
| 31 | RUN for the answer, READ for the next login |
| 32 | RUN: `closed` is on the disk, and memory was clear for 20 s without a start |
| 33 | RUN: the builder's test for the minute retry, mine for the explicit pick over a broken file |
| 34 | READ; the last reviewer ran it |

**9. Mutations: 19 in this round's lines, 12 caught. RUN.**
- **Caught:** 10 by the guardian tests. The two about the published `retry` were caught by tests in `test_aresos_desktop`.
- **Survived guardian:** seven. The five S2 and S3 ones also survived the timelines. I did not run the seven against the sweep.
  - After "stopping", `world on` goes on and changes his home setting (it still starts nothing).
  - A shutdown over a waiting start with a held lock is called off.
  - A failed early write of `closed` is not repeated.
  - The rest after the S2 recheck may start by default.
  - The rest after the S2 recheck is missing. This one looks redundant.
  - The sign-in mark is lost when a failed `world on` is repeated.
  - The sign-in mark is lost when `retry` ends the wait.
- My scripted cases ran the situation of each except the default start. The code is right in all of them.

## New problems of real harm

None.

## Small

1. A sign-in wait inherited by a replacement follows the ordinary cover rule (up to 25 s over Prism's sign-in). The builder declared this in `PROGRESS.md`, but section 13 has no row for it.
2. The first two survivors in point 9 deserve a test: a "stopping" answer to `world on`, and a shutdown over a wait with a held lock. Both would fail silently.
3. Sections 5 to 8 of the design still describe the old behaviour: only `retry` rechecks a shutdown, an ordinary repeat never takes a reading, and any missing sample is called full memory. The builder noted it as a PLAN-GAP.
4. In a recovery window after a failed settings write, the window says `retry`, and `retry` answers "Repeat world on." Both lead on, and limit 4's way out works.
5. "Not logged out: Not saved: a Minecraft that AresOS cannot see…" has two colons in a row.
6. A second `stop` over the same unseen lock still says "Minecraft keeps running" and opens the save window, as before this round.

## What I ran

| What | Result |
|---|---|
| `test_aresos_guardian` | 313 OK |
| `test_aresos_stop_timelines` | 7 OK |
| `test_aresos_crash_sweep` | 12 OK, 43,469 endings without the switch |
| 74 tests of `test_aresos_desktop` that touch `retry`, the cover or sign-in | OK |
| Comparison with `d22c57ce` | 20,000 histories, 0 differences |
| Random `world on` histories | 22,500, with part of them repeated on the old supervisor |
| Scripted cases for points 2 to 8 | as described above |

- The recorded digest in `os/manifest/ci/16/pending-rebind.json` matches the supervisor.
- My probes are in `.work/372/probes/review-f2`. No tracked file changed.
- The tool moved one run to the background after 180 s. It finished, and nothing is running now.

## What I did not check

- `test_aresos_guardian_loop`, the rest of `test_aresos_desktop`, and the other four modules. The lead and the builder ran them.
- A real disk fault, real memory pressure, a real shutdown, Prism's real sign-in window, the VM or an image. Clocks, locks, processes and systemd were stand-ins.
- Anything in 372f outside this round's lines, beyond what the random histories touched.

VERDICT: SAFE
