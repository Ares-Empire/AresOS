# Review 2c: the first fix round of step 372b

Claude Opus, fresh, 2026-12-03. Focus: rules 1 and 2, which Codex built.

**Commit:** `f52440e3165f429b9c3bab2bab011980cc78dbba`, fixes `3e794bbc..HEAD`. `S` below is `os/config/usr/libexec/aresos-desktop`. Focus: rules 1 and 2.

**What I ran on this commit**
- The five modules are green: sweep 9, guardian 165, prism_start 22, guardian_loop 53, desktop 236 (1 skipped).
- The first reviewers' probes `test_zz_review_states`, `test_zz_372_review` and `test_zz_disk`. What still fails there is the limits below (B1, B3, half of B8), or the probe's own stand-in, which doesn't fit the new code.
- My own brute force, about 535,000 random timelines:
  - **Requests:** one to five of `stop`, `restart`, `logout`, `shutdown`, `retry`, a click in Prism, or a session signal, at 28 moments around Java's end.
  - **Java's end:** quit, crash, kill, SIGTERM from outside, lost or failed hand-off, or each kind of stop.
  - **Around it:** the supervisor dies at any of those moments, the wrapper's word is late, lost or missing, the lock is held longer, the helper is silent, labwc stays, or a new login begins. systemd says yes, no, nothing (2 s each) or changes its answer. Events also arrive in one select batch.
  - **Judged by** the answers, the Prism starts, the timers still due after a turn, and whether `retry` works at the end.
  - **Sensitivity:** on the supervisor of `c8accaee` the same judge finds the C-F1 hang, late answers, lost saves and uncounted crashes. It also catches a mutation of rule 1.

## Findings

| Finding | Result | How I know |
|---|---|---|
| A1 | LIMIT AGREED (not a finding, rule 3) | RUN: the probe. The comment stands in `request_stop()`. |
| A2 | FIXED | RUN: the probe. The refusal survives and the latch is kept. |
| A3 | FIXED | RUN with the real Runner on a real process: unreadable ticks give no fd, no leak and no signal. Other ticks give no signal. Matching ticks work. |
| A4 | FIXED | RUN: the probe shows the `killed` window. The final `retry` worked after changing systemd answers. |
| A5 | FIXED | RUN: the probe and brute force |
| A6 | FIXED | RUN: the probe and brute force |
| A7 | FIXED | RUN: all three paths of the probe |
| A8 | LIMIT AGREED | RUN: the probe |
| A9 | FIXED | RUN: the probe and brute force. The crash counts once. |
| A10 | LIMIT AGREED | READ |
| A11 | FIXED | RUN: both directions |
| A12 | FIXED | RUN: the probe |
| A13 | LIMIT AGREED | RUN: the probe |
| A14 | FIXED | RUN: the probe and full-disk runs |
| A15 | FIXED | RUN: the probe and brute force |
| A16, A17 | LIMIT AGREED | RUN: lock held 70 s, and an unreadable lock. `retry` worked every time once the lock was free or readable. |
| B1 | LIMIT AGREED | RUN: the probe still shows it |
| B2 | FIXED | RUN: the probe with two replacements |
| B3 | LIMIT AGREED | RUN: the probe still shows it |
| B4 | FIXED | RUN: the guardian tests and clicks after changing systemd answers. READ: the door. |
| B5 | FIXED | RUN: as A9 |
| B6 | FIXED | RUN: no answer after 60 s with systemd taking its 2 s each time. The old code had 27 late answers in 7,900 runs. |
| B7 | FIXED | RUN: the probe and brute force |
| B8 | FIXED for close, overrun and withdrawal. LIMIT AGREED for the click. | RUN: the probes |
| B9 | FIXED | RUN: the probe |
| C-F1 | FIXED | RUN: no timer stayed due after a turn in any run. The same check finds `prism_gave_up` on the old code. |
| C-F2 | FIXED | RUN: as A6 |
| C-F3 | FIXED | RUN: the probe |
| C-F4 | FIXED | RUN: the disk probe (login, restart, `retry`) |
| C-F5 | FIXED | RUN: the request waits for the wrapper's lock and hears "Nothing to stop" |

## The known limits

- **B1, AGREE:** it needs a shutdown that is taken back and a refused save in the same seconds, and he is told that it was not saved.
- **B3, AGREE:** reading `/proc` of a live process of his own has to fail exactly once.
- **A8, AGREE:** the home was saved, he asked for the start, and the answer says that the close was not orderly.
- **A10, AGREE:** Prism starts in a session that ends a second later.
- **A13, AGREE:** at worst one more automatic restart.
- **A16, AGREE:** nothing starts and `retry` works. A shutdown asked while the wrapper still holds the lock can record a saved home as `unsaved`, which errs on the safe side.
- **A17, AGREE:** the answer is true, only the window is wrong, and `retry` works.
- **Half of B8, AGREE:** the old `closed` survives on the full disk, so the fault is a start too few, never one against his choice.

## New problems

### N1. A `stop` that waits in `prior` is lost if the supervisor dies before it goes on: KNOWN LIMIT (RUN)

**Where:** `S:4033`, `S:4044` and `S:4093`. Nothing is written until `begin_stop()` goes on.

**Sequence:**
1. Java crashes.
2. Before that end is settled, or while the wrapper still holds the lock, he types `stop` or `logout`.
3. The supervisor dies in that wait.
4. The replacement finds only the crash's restart deadline and starts the world.

**What he sees:** the command says "Not stopped: the AresOS desktop supervisor did not answer", and some seconds later the world starts.

**Compared with before:**
- In the exit wait, `c8accaee` kept the world closed, because it had opened a record. This is a small regression.
- In the lock wait, the old code started the world even after it had answered.

**Why only a limit:**
- He was told that it did not happen. The design ties `closed` to an accepted request.
- Nothing is lost, and a second `stop` works.
- READ: with a wrapper that reports, the wait is a fraction of a second. It is 2 s if the wrapper is gone too, and up to about 20 s only after an earlier supervisor death in the hand-off.
- It needs a crash, his request and a supervisor death together.

**Smallest fix, if the lead wants the promise literally:** write his choice when the wait begins, called at those three places.
```python
def close_early(self, kind):
    if kind != 'restart' and self.chosen() != CLOSED:
        self.choose(CLOSED)
        self.keep(durable=True)
```
I tried it together with the two one-line fixes under "Small". Guardian and the sweep stay green. 27,000 timelines had no start after an unanswered request, where the same seed on HEAD has many. I recommend taking it with the next change here.

**Same cause:** a session signal that reaches only the supervisor during `prior`, followed by its death. READ: the keeper gets the signal too and starts no replacement.

I found nothing else of real harm.

## Small

- **`S:2845`, crash once (RUN):** door 2 can settle an adopted Java whose watch had failed, and `conclude()` leaves `launch.watch_at` set. If the click is then refused, `watch_again()` calls `pidfd_open(None)` and the supervisor dies with a `TypeError`. Its replacement is fine. It needs a failed watch, and Java's end and a click within one second. Fix: `launch.watch_at = None` in `conclude()`.
- **`S:4489`, wrong window (RUN, new in this round):** a `stop` between the end of an overrun Java and its accounting leaves the `stuck` window ("still running") with nothing running. `retry` works. Fix: `elif stop.close == 'overrun' and self.live()`, so that `rest()` decides otherwise.
- **`S:2005` and `S:4481`, STOPPING without a window (RUN, new in this round):** a shutdown that overruns while systemd is silent, and then does not go on, stays in STOPPING without the home after Java's end. `retry` asks systemd again and works. The old code asked by itself. This follows from rule 3's budget and fits "no timer asks again".
- **`S:4005` (RUN):** a `shutdown` that arrives at the very deadline of a running stop is not checked with systemd and leaves STOPPING. `retry` works. The real guard asks only while the system stops.
- **A crash and a request in the same select batch (RUN):** if the request is read first, it opens a record over the dead Java and the end reads `unsaved`. That is row 15 as designed.
- **Missing tests (RUN):** 12 of my 18 mutations survive guardian and the sweep; the code's own lines are right. Worth a test each:
  - A `stop` that joins a `restart` in `prior` (`S:4093`). With the mutation the world starts against his choice.
  - A `shutdown` that joins in `prior`.
  - No SIGTERM record while Java is unwatched (`S:4265`).
  - `resume_stop(ended=True)` on a record without SIGTERM.
  - A called-off plain stop keeps the shutdown reminder (`S:4437`).
  - Door 2 reads the exit record of an unresolved end (`S:2652`).

## What I tried to break and could not

- **Two to five requests in every order** during the exit wait, the hand-off wait and the lock wait. Each was answered once, within 60 s, with what became of his own request.
- **Starts:** none after an answered `stop` or `logout` without a newer act (on a full disk the answer says that it could not be recorded). None over a held lock, none twice, and every accepted `retry` or `restart` led to its start.
- **The supervisor dying** at each of those moments, also twice. The only loss is N1.
- **The save:** no save was claimed that had not happened. A saved close was never reported as unsaved, apart from a wrapper that holds the lock for a minute (A16).
- **A silent helper with labwc staying:** the logout is answered, the black screen and the lid block go, and `retry` works.
- **A new login** over the kept runtime folder, with Java, its wrapper or a stop left from the old one. Its start comes once, and the old choice doesn't count.
- **The old pidfd event** after a new admission. It touches only the old launch.

**Not checked:**
- Anything with a real systemd, labwc, Prism or Minecraft, and the VM proofs.
- A partly written or damaged `desktop.json`.
- Errors that an older `save()` still raises on a full disk (`ready()`, `retry()` over a game, `reconcile()`). They were there before this round.

My simulator, its judge, the mutation script and the tried fix are in `.work/372/` of this worktree (git-ignored): `zz_sim.py`, `zz_oracle.py`, `test_zz_fuzz2.py`, `test_zz_point.py`, `mut.py`, `fix`. To repeat a run, copy the `zz_*` and `test_zz_*` files into `os/tests`. The tracked files are unchanged.

VERDICT: SAFE
