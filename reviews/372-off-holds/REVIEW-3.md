# Review 3: the last fix round of step 372b, confirmed

Claude Opus, fresh, 2026-12-03.

**Commit:** `49bd00c818b51798b28af9e84fa55a0821d610ed`. `S` is `os/config/usr/libexec/aresos-desktop`. Its sha256 matches the one in `os/manifest/ci/16/pending-rebind.json`.

All six fixes do what the brief says. The new test kept its judge's meaning. I found no new problem of real harm in this round's change. One older disk-full fault turned up; it is under "New problems of real harm".

## The six fixes

| # | Result | How I know |
|---|---|---|
| 1. `closed` on the disk while a request waits in `prior` | CONFIRMED, RUN | The same 45,000 timelines ran on the supervisor before this round and on this one. Before, 29 started the world after an unanswered stop, logout or shutdown in `prior`; now none do. A `restart` alone writes nothing. If the lock never frees, the stop is called off with the choice still `closed`, and `retry` starts the world (RUN for all four kinds). |
| 2. `conclude()` ends the watch | CONFIRMED, RUN | Without the line, the new guardian test fails. |
| 3. `stuck` only over a launch that is still there | CONFIRMED, RUN | With Java gone and only the lock held, the window is `quit`, whether Java ended before or after the overrun. No timeline ended in `stuck` with nothing live. A restart that overruns this way says "not started again", and `retry` then works. |
| 4. A reported end counts before the pidfd fires | CONFIRMED, RUN and READ | See below. |
| 5. No call-off over a Java that is gone | CONFIRMED, RUN | The stop ends as `overrun`, the record stays open with `closed`, and the accounting closes it. The guardian test fails without the line. |
| 6. One more question to systemd before SIGTERM | CONFIRMED, RUN | See below. |

**Fix 4, the event that comes later.**
- I tried statuses 0, 1 and -9 with all four request kinds. The late `on_jvm_gone()` came after the launch was settled. Where a new launch followed, it also came during that launch's hand-off. Nothing changed, and the new game was accepted and stayed alive.
- READ: `conclude()` clears the PID, so a late event finds nothing to mark. Once a new Java is watched, `Loop.on_jvm` drops the old descriptor's event. The new descriptor is opened before the old one closes, so their numbers can't collide.
- `jvm_status` is set only from the wrapper's `wait()` result, so it can't name a living Java.

**Fix 6, a shutdown that becomes a plain stop in the middle.** I ran it for a shutdown alone, for one that joined a `stop`, `restart` or `logout`, and for one adopted by a replacement.
- The block goes from memory and disk, the lid block and black screen end, and `exit_by` stays empty.
- No SIGTERM is sent. The choice goes back to what it was, and the window is `save_failed`.
- Every caller is told that Minecraft keeps running. The closed record still says kind `shutdown`, but nothing that reads a closed record uses the kind.
- A second, real shutdown right after does everything again: it goes black, sets the block, asks for a save and sends SIGTERM.
- After the call-off, his own quit gives `quit`, and a crash gives the usual restart.
- The guard gets the reply shape it already knows.

## The new test

**The judge kept its meaning.** I compared it line by line with `.work/372/probes/review-2/zz_oracle.py`. It is stricter in one place: a start after an unanswered request in `prior` is now a failure, where the original only noted it. It is looser in four:
- "Nothing to save" counts only over a game that was connected before the request (`os/tests/stop_timelines.py:656`).
- "Minecraft keeps running" has three exceptions for limits 4, 16 and 17.
- A confirmed stop may return failure if it was not recorded.
- The start after an unanswered request is excused after any earlier failed disk write (`:569`).

I put the first three original conditions back and ran 85,934 timelines. The first was never violated. The other two appeared only with a full disk.

**Longer runs on this commit**

| Run | Timelines | Result |
|---|---|---|
| New machinery, ordinary set, seed 9001 | 42,967 | no failure |
| New machinery, extended set, two seeds | 87,967 | about 200 flagged, sorted below |
| New machinery with unreadable locks, failed watches and a mute helper | 32,076 | the ordinary-set cases are all limit 17. Of the extended set I read only the counts and the first examples; they were limits 4 and 17. |
| Original simulator, ordinary set | 71,669 | one, the known small case in REVIEW-2c: a shutdown asked at the very deadline |
| Original simulator, extended set without a full disk | 67,419 | 45, the first two classes below |
| Original simulator, extended set with a full disk | 73,570 | full-disk errors and the classes below |

**What the flagged extended timelines are.** I read an example of each class, not every timeline.
- **A `restart` in a new login that joins the old login's close.** He hears "not started again", then this login's normal start comes. That is the start he wanted.
- **Two supervisors at once.** The simulator starts both when a login and a replacement fall into one batch.
- **A signal that reaches only the supervisor, followed by its death.** The real keeper gets the signal too.
- **A full disk** (limit 4). In the examples I read, a lost choice had been announced as not recorded.
- **One "accepted start never came".** The judge forgets that Prism is already open.

The supervisor before this round shows all of these classes on the same 45,000 timelines, so none is new.

**What it catches**
- The supervisor of `c8accaee` fails `0:1`, `0:2` and `0:3` as reported.
- Of 12 mutations of this round's lines, guardian catches 11 and the timelines 3.
- I also tried the 16 of the second reviewer's 19 mutations that still fit the code. Two of them fail the permanent test. For the other 14, the original judge with 14 s each caught two, and guardian catches both of those.

## The known limits

- **13: AGREE** (RUN, status 137). The home was saved, the answer says not orderly, and the restart comes.
- **14: AGREE** (READ). The first supervisor of a runtime folder doesn't ask systemd, and without a block no start does.
- **15: AGREE** (READ). At worst one more automatic restart.
- **16: AGREE on the harm, but the first sentence is out of date** (RUN). Since fix 3 the window becomes `quit` once the end is accounted for, at most about 2 s later. What is left is the shutdown reported as unconfirmed, and a fresh `stop` during the wait that says "Minecraft keeps running".
- **17: AGREE** (RUN). `retry` worked every time once the lock was readable.
- **18: AGREE** (RUN for the silent click, READ for the rest). The fault is a start too few.
- **19: AGREE** (READ). It can start the world against his choice, but only if reading `/proc` of his own live process fails at that moment.
- **20: AGREE** (RUN). One addition: a crash in that state also restarts by itself, not only through `retry`.
- **21: AGREE** (RUN). In a normal start, not a setup, the same gap ends in the sign-in window. `retry` works there.
- **22: AGREE** (RUN). `retry` brought everything back. The black screen and the lid block also stay, up to their own 90 s limit.

## New problems of real harm

None from this round.

One older fault, which I count under limit 4 (storage fails) and not against this commit:

- **Where:** `S:2184`, `restore_unresolved()`, unchanged here and dating from the first supervisor (`3bff81b6`). RUN, with the same result on the supervisor before this round.
- **Sequence:**
  1. A game ends without any report, so `killed` and an unresolved end are on the disk.
  2. The disk is full while he types `retry` and the new game starts, so the cleared record never reaches the disk.
  3. The supervisor dies before any later write succeeds.
  4. The replacement adopts the running game, then `check_unresolved()` puts the old launch in its place.
- **What he sees:** the recovery window over a running game. A later shutdown doesn't ask that game to save, and it says "not saved", which is true.
- **Why it doesn't block:** it needs a kill without a report, a full disk throughout, and a supervisor death. He is never told something false about the save.
- **Smallest fix, for the next change here:** in `restore_unresolved()`, `if self.live(): return`. I tried it on the probe and on the timeline that showed the fault. The replacement keeps the game in both.

## Small

- `S:4509`: `stop.close != 'overrun'` in the restart branch has no test. Removing it passes guardian and the timelines. The line itself is right.
- The extended set is clean for its fixed seed 61 and its 600 timelines, but about 0.2 % of other timelines trip the judge for the reasons above. Whoever changes the seed, the count or `generate()` will meet them. A comment there would save that search.
- `os/tests/stop_timelines.py`, `failed_handoff()`: when the supervisor refuses a Java, the fake wrapper's connection closes at once. The real wrapper first stops Java and reports. The default sets don't reach it.

## What I ran

- All six modules on this commit are green:

| Module | Tests | Time |
|---|---|---|
| guardian | 178 | 3 s |
| stop timelines | 1 | 3 s |
| crash sweep | 43,469 endings | not timed |
| Prism start | 22 | 13 s |
| guardian loop | 53 | 141 s |
| desktop | 236, 1 skipped | 253 s |

- About 376,000 random timelines on this commit, and 45,000 on the supervisor before this round.
- 28 mutations, and probes for fixes 3, 4 and 6, for limits 13, 16, 18, 20, 21 and 22, and for the older fault.
- All of it ran through `.work/372/run.sh`. My experiment files are removed and the tracked files are unchanged.

**Not checked:** anything with a real systemd, labwc, Prism or Minecraft, and the VM proofs. Limits 14, 15 and 19 were only read. The late pidfd event ran against the supervisor's functions, not through a real `select` with real processes.

VERDICT: SAFE
