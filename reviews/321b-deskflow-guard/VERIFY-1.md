# 321b review 1: verification of the Codex finder's unfixed claims (Claude Opus 5.5, high, fresh agent)

The Codex finder (`REVIEW-1-CODEX.md`) called three findings blocking. The lead fixes the third (a PID reused as a
thread, found by both finders). The other two, and its should-fix on start-time identity, went to this fresh
verifier of the other family. It had to refute each one with evidence or let it stand. Head `4f8f0afa`.

**Result:** A stands as a known limit, not a blocker. B and C are refuted.

## Runs and scratch files

- The allowed module run (`test_aresos_deskflow.py`, TMPDIR in the `/proc/self/cwd` form) passed: `Ran 20 tests in
  32.221s`, `OK`.
- `.work/verify-1/windows.py` runs the real guard `main` and the tests' stand-in core in a child process, with
  XDG_RUNTIME_DIR in scratch. It polls the record and `/proc/<core>/exe` in a tight loop, then SIGKILLs the guard.
- `.work/verify-1/pids.py` measures how PIDs are handed out.
- No leftover processes; the scratch roots were removed. Nothing in the repo was edited.

## Claim A: frozen-backend release can overlap a Deskflow launch

**(1) Which interleavings exist.** All four exist in the code. `release.rs` is unchanged by this PR.

- **a. Old snapshot, then a takeover.** Release reads the record about 2 s after the chord. A launch can take the
  lock only once the old guard is gone. That means either the old guard was already dead, or release itself just
  killed the core and the guard (`release.rs:151-161`). The launch then publishes and starts a new core before
  release kills the backend (`release.rs:227`). The second window is at most about 200 ms.
- **b. Guard-only snapshot.** Release sees a launcher line and no core line, so it kills the guard at once
  (`release.rs:157`).
  - Killed before the start token: the shell gets EOF and exits. The `kill-before-token` run showed this: the
    core-line PID disappeared and the stand-in never started.
  - Killed after the token: the core runs on.
  - Measured guard-only window, 3 runs, paired profile: **9 to 16 ms**. It is longer on a first pairing, because
    `ensure_certificate` runs openssl first.
- **c. Both lines, core still the shell.** Release's check wants `exe == /usr/bin/deskflow-core`
  (`release.rs:148-150`), but the core line can still be the `deskflow-start` shell. In the image, `/usr/bin/sh` is
  `/usr/bin/bash`. The check fails, so release kills the guard, and the token is normally already sent.
  - Measured time from record write to exec: **0.19 to 0.25 ms**.
  - In the `measure` run the core outlived the guard's SIGKILL. The record kept both lines, and the recorded start
    time equalled the live process's start time after exec.
- **d. Backend exits during the wait.** If the pinned backend ends by itself within the 2 s, `if pinned.alive()`
  (`release.rs:222`) skips Deskflow cleanup. This is unchanged B321 code. A ForceRelease confirm timeout does not
  make the backend exit; release kills it. So this path needs the backend to crash, labwc to die, or sharing to go
  Off, and Off already stops any re-arm.

**(2) What must coincide, and can the owner cause it?**

- A guarded launch has to land in one of the windows above, measured from the record read 2 s after the chord,
  while the backend is frozen.
- The guard's lock is non-blocking (`aresos-deskflow:387-392`). A launch that starts while the old guard lives exits
  0 and does nothing. So in (a) the launch must start inside the window of at most about 200 ms.
- While the frozen backend holds a capture, the owner cannot start a launch:
  - labwc runs only the two chords;
  - the pointer is locked to the capture surface;
  - Super+Ctrl+Escape kills `aresos-home.scope` (the hub) first;
  - the login hook runs only at login, before any backend exists.
- That leaves two sources:
  - a program running as the owner, which is outside the trust model;
  - the owner clicking Deskflow in the hub within about 2 s of pressing the chord, while the frozen backend holds no
    capture. Deskflow then running is what he just asked for: B321 says it stays stopped "until opened from the
    hub".
- A third route, a takeover already waiting on a slow old core when a capture and a freeze happen to begin, needs
  three independent events at once.

**(3) Is the leftover core recorded and reachable?** Yes, in every case.

- The guard publishes the core line before the token (`aresos-deskflow:372-373`). A core that runs is therefore
  always in the record, and a SIGKILLed guard never removes it (shown by the run).
- After exec the line's PID and start time stay the same, and its exe becomes `/usr/bin/deskflow-core`. The next
  `--release` emergency branch kills it (`release.rs:148-153`), and so does the next launch's takeover (covered by
  `test_dead_guard_core_ends_before_next_core_starts`).
- In (d) the record is untouched and still names the live pair.

**Can it capture without a new crossing?**

- After a confirmed release, no: the cursor is put back inward of the strip (`wayland/mod.rs:81-89`, test at
  520-529).
- After an emergency kill, the cursor stays where it crossed, on the barrier strip, because a kill applies no release
  hint. A re-armed barrier mapped under a still cursor might capture without the owner moving. I could not check
  whether labwc sends a pointer enter when a surface maps under the cursor (no labwc source here), so treat it as
  possible.

**(4) Is it a capture with no way out?** No.

- The new backend is a fresh process. If it is healthy, the chord gives a confirmed release.
- If it is stuck too, the emergency branch kills the now-recorded core and the backend.
- Super+Ctrl+Escape also opens the recovery terminal, where `aresos-input-sharing off` closes every session.
- Worst case: a second chord press.

**Verdict: STANDS-KNOWN-LIMIT.**

- **Trigger:** a Deskflow launch whose startup or takeover lands in a 0.2 ms, 10 to 16 ms, or about 200 ms window
  around release's record read, while the backend is frozen. In practice this needs a program running as the owner,
  or the owner opening Deskflow from the hub within about 2 s of a chord pressed while he still has his input. Path
  (d) needs the backend to exit by itself during the 2 s wait.
- **Harm:** after the frozen backend is killed, a recorded core can re-arm a fresh backend while sharing is On. A new
  capture might start without fresh pointer motion if the cursor is still on the strip. The chord, the recovery
  terminal and Off all still work. No keys or clipboard reach an unverified peer.
- **Wording to add:** the PLAN-GAP and the new KNOWN-LIMITS entry cover (a) and (b). The entry should also name (c),
  the shell before exec failing release's program check, and (d), cleanup skipped when the backend exits early. It
  should also mention the cursor left on the strip after an emergency kill.
- A fix belongs in `release.rs`, which the brief explicitly puts out of scope.

## Claim B: a confirmed release does not stop the core

**What the briefs require.**

- Brief 321b's goal sentence is loosely worded ("always stop every guarded Deskflow core"). Its context is guard
  death and the emergency path ("When the backend hangs, emergency release stops only the core the record names").
  "Out of scope" says `release.rs` stays as it is.
- B321's design: the way out is out of the capture ("The way out must work against a stuck backend").
- ForceRelease is documented as "Drop any active capture… barriers left as they were" (`portal.rs:2456-2467`).
  Taking the barriers down is a separate method, `Disarm`.
- B321 test 5 and laptop test 5 require stopping Deskflow only "against a stopped backend" or in "the fallback".
- The VM even asserts that the same guarded core re-arms after an ordinary backend exit (`daily_vm.py:386`).
  Crossing again after the first chord is designed behaviour.

**Harm.** None by B321's bar. After a confirmed release the cursor is placed clear of the strip, so a new capture
needs a deliberate crossing, and the chord releases it again.

**Verdict: REFUTED.** It reads one loose sentence against both the design and the brief's own scope. At most, a later
brief could word the goal as "the emergency path".

## Claim C: start time is not a unique process identity

**Evidence.**

- `pid_max` is 4194304 (systemd's `50-pid-max.conf`). USER_HZ is 100, so one tick is 10 ms.
- The kernel hands out PIDs cyclically. In `pids.py`, 20,000 fork-exit-reap cycles, each PID freed at once, all got
  distinct PIDs, every one larger than the last (steps of 1 to 2).
- Measured rate: 3374 forks/s, about 34 PIDs per tick. One full cycle takes about 1243 s. Even at a generous 100k
  forks/s it would take about 42 s, thousands of times longer than one 10 ms tick.
- The guard runs in the initial PID namespace (`NSpid` has a single value).
- Picking a specific PID (clone3 `set_tid`, `ns_last_pid`) needs CAP_CHECKPOINT_RESTORE or CAP_SYS_ADMIN in the
  initial user namespace. The owner's programs don't have it, and such programs are outside the trust model anyway.
- The UID check also applies.
- So the same PID cannot come back within one tick in this setting. A pidfs inode would only be extra hardening.

**Verdict: REFUTED.**
