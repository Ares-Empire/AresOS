# 365 brief recheck 1 (Claude Opus, fresh)

Scope: only the folds since `69cf3280`, that is `git diff 69cf3280 735f09ea -- briefs/365-home-black.md`, checked
against `reviews/365-home-black/BRIEF-REVIEW-2.md` and against B361 at `a2e2d592` (branch `pkg/361-session-helper`,
read-only). B361 lines below are from that commit's `os/config/usr/libexec/aresos-desktop` and `aresos-shell`.
Nothing was run. Bar: decision 24 (`docs/design/CONTROL.md`, "The bar").

## Review 2's findings

**BLOCKING 1, a slow attempt stalls the supervisor: closed.** Every step is a child watched by pidfd with a bound in
`pending()`, and nothing on the path calls `subprocess.run`, waits or sleeps (`briefs/365-home-black.md:225-231`). The
first attempt only spawns the query in `start()` and completes in the loop (`:274-279`). The query's result asks the
gate again before acting (`:281-284`). The `systemd-run` handoff has its own 10 s bound and an identity check
(`:286-291`, `:295-299`). The tests hold each of the three steps for the first attempt and for a restart while
`status`, `jvm_start` and readiness go on (`:480-484`). B361's `Loop.run` calls `start()` and then serves
(B361 `aresos-desktop:4394-4403`). Spawning there with `Popen` never blocks, so this holds.

**BLOCKING 2, a temporary stop uses up the last retry: closed.** The gate is `labwc_gone`, `session_over` and STOPPING,
never `blocked()` (`:261-265`). `home_due` is kept through STOPPING, and `pending()` leaves it out while starts are
barred (`:266-269`). The first attempt is issued in `start()` while the state is still None, so a replacement
supervisor whose logout block is on disk no longer skips it (`:262`, `:274-277`). On B361, `resume_stop()` runs
after that point (`:1858`), and `tick()` follows every pass of the loop, so the retry resumes once the state leaves
STOPPING. The known limit records the gap of up to 60 s (`:580-583`). The tests cover the busy-loop check, the
restart in RECOVERY `quit`, and both outcomes of the replacement during a logout (`:486-492`).

**BLOCKING 3, the focus fix changes other views: closed.** The rule now ignores only `view:home` and counts every
other view as today (`:128-139`). The tests cover no view and `home` only, `laptop-home` with and without `home`, and
`bench-health` with and without `home`, and leave the existing test alone (`:453-460`). B361 keys views as
`view:<name>` (`aresos-shell:3980`), and `closed_on_other_screen` reads `if self.views` (`:5061-5067`), as the brief
says.

**BLOCKING 4, `HomeView` misses the only `screens`: closed.** `HomeView` keeps the newest valid `screens` until it has
checked the hello reply. It publishes that one only with the grant, and drops it without (`:153-160`). The claim
about `read` holds: `readline()` returns a line that is already buffered without yielding, and `set_result` only
schedules `sync()` (`aresos_home/helper.py:140-155`). The test sends the reply and the event in one write, once with
the grant and once without (`:424-426`).

**SHOULD, compare credentials when adopting: closed.** The flag is gone. Adoption reads the initial token after the
identity checks, then confirms the pidfd is alive, then compares with `hmac.compare_digest` and rotates on any
mismatch (`:330-344`, `:345-348`). A SIGTERM that finds the process gone gives an ordinary end (`:352-354`).
Decision 3a records the change (`:645-649`). The tests include a supervisor whose own `start()` made no new token
(`:497-499`).

**SHOULD, name the tracker and the owner field: closed.** The grant is gated on `self.windows` only (`:95-98`).
`emit_to` is cited (`:99-100`). The fields come from `self.windows.output_names`, the owner `Windows.SHELL` and the
toplevel's `outputs` (`:101-115`), and the B361 lines check out. The grant without a seat is tested (`:447-448`).

**SHOULD, define read-only: closed.** It now means what the program sends (`:148-149`). The known limit gives the
reason (`:584-586`), and a test checks that `HomeView` writes nothing after its hello (`:418`).

**SHOULD, the VM and memory checks wait for their own evidence: closed.** The VM check gives the home its own wait of
up to 60 s (`:374-376`). The memory run samples 15 s after a frame it saw at the restored mode, and reads `smaps`
directly for the buffers (`:544-551`).

## The lifecycle questions

- **The loop blocking:** no wait on a child or on systemd remains. What is left is reading small `/proc` and cgroup
  files in the handler (`:323-332`, `:289-290`). B361 already does this in the loop (`labwc_problem`,
  `Runner.identify`). Known limit, no change needed: a `/proc/<pid>/cmdline` or `environ` read can stall on a
  process stuck in the kernel with its memory lock held.
- **Two attempts or two homes:** the "exactly one of three" invariant (`:258-260`) allows one attempt per supervisor.
  A late exit after a bound is only reaped, so it cannot start a second action (`:297-298`). Across supervisors the
  fixed unit name decides. Holds, apart from new finding 2.
- **Reused PIDs:** adoption opens the pidfd before it reads and checks the pidfd is alive after (`:323-332`). Kills go
  through the scope or a pidfd. `Popen.kill()` polls before it signals. Holds, apart from new finding 2.
- **Expired deadlines:** `home_due` is listed only while wanted, and `home_attempt()` clears it. Each bound and
  `home_kill_at` end in their own action (`:267-268`, `:295-299`, `:350`). Holds.
- **No retry for good outside STOPPING:** none. RECOVERY (also `quit`), SETUP and AUTH_REQUIRED pass the gate. Only
  STOPPING bars, and a session that lives on inside STOPPING is new finding 4.
- **A home after labwc:** the attempt and the query's result check `labwc_gone`. The query's bound does not (new
  finding 1).
- **The token:** it reaches the home only by environment. The query and the kill get `session_environment`, which
  strips `ARESOS_VIEW_TOKEN` (B361 `aresos-desktop:182-185`, `:1089-1093`). It is never on a command line or in a
  unit property, and is compared only (`:243-246`, `:345-348`). No log line, command line or error message carries
  it, and a test checks the log (`:509`). Holds.

## New findings

1. **SHOULD: a timed-out query starts a home without asking the gate.** Only the query's *result* asks the gate again
   (`:281-284`). The brief says that is the only place (`:293-294`). But the query's bound also leads to a plain
   start (`:299`, `:319-320`). A `systemctl` that is slow while labwc ends or a stop begins (likely at logout) can
   send `systemd-run` out after labwc is gone, while `session_over` is set, or in STOPPING. That home exits at once
   without a display. Or it lands in a quick next login on the same socket name, where the next supervisor rotates
   it (check 4 passes, the token differs). Low harm, but it is the one path the gate misses. **Fix:** the gate is
   asked before every further action: the query's result and the query's bound. Add a test with the query held
   past its bound while `session_over` is set, labwc is gone, and the state is STOPPING. No `systemd-run` may go
   out, and `home_due` must be now.

2. **SHOULD: the home's end during `systemd-run`'s 10 s must end the launch step.** The home is watched from the spawn
   (`:286`), and its end is an end (`:300-301`). But the brief never says that this end also clears `home_step` and
   `home_step_by`. The common case is `systemd-run` exiting at once because the unit name is taken. If the bound
   stays, it fires later and counts a second end. That breaks "exactly one of three" (`:258-260`). It also reads
   `/proc/<pid>/cmdline` and `cgroup` of a child `on_home_exit` already reaped, a PID that can be reused
   (`:289-291`). **Fix:** say that `on_home_exit` in the `launch` step ends the step and its bound. Say that the
   bound's `/proc` reads run only on the unreaped child, before anything polls or kills it. Add a test where
   `systemd-run` exits non-zero at once: one end, counted once, no `home_step_by` left in `pending()`, and no
   `/proc` read at 10 s.

3. **SHOULD: test the restart in SETUP and AUTH_REQUIRED.** These are the states "where the home matters most"
   (`:263-265`), but only RECOVERY `quit` gets a restart test (`:487-489`). The VM check sees only the first attempt,
   which runs before any state is set (`:262`, `:373-376`), so it proves nothing about the gate in SETUP. **Fix:**
   one `FakeRunner` row. The home ends in SETUP, in AUTH_REQUIRED and in RECOVERY with a latch, and comes back at
   its wait each time. That keeps `held()`, `blocked()` or a game-admission check out of `home_wanted()`.

4. **NIT, a known limit to add: STOPPING `session` can outlast a living session.**
   - The claim "a real logout or shutdown never leaves STOPPING" (`:270`) holds for the game, but B361 has states
     where the session lives on there:
     - a supervisor that gets SIGTERM, SIGHUP or SIGINT alone writes a shutdown block (`end_session` →
       `request_stop('shutdown')` → `block_admission`, B361 `aresos-desktop:3641`, `:3337`), and a supervisor the
       keeper starts next sits in STOPPING `session` (`:1865-1869`);
     - a replacement supervisor that finds a logout's block after the game ended (no adoption, so no
       `resume_stop()`) does the same (`:1865-1869`).
   - B361 starts no game there either. The home that runs keeps running, but one that ends is not restarted until
     the session ends.
   - The reverse case is harmless: a logout with no game never enters STOPPING. `request_stop` returns through
     `after_close()` before `enter(STOPPING)` (`:3343`, `:3361`), so the gate allows an attempt during that logout,
     and the home ends with labwc.
   - **Fix:** one known-limit line, and say "STOPPING" rather than "a real logout" at `:270`.

5. **NIT: keep the unchecked `screens` per connection.** `:156` keeps "the newest valid `screens`" until the reply is
   checked, but does not say the kept one belongs to that connection. If a connection drops between the event and
   the check, a stale entry could be published on the next grant, until the new connection's first `screens`
   replaces it in the same read. **Fix:** "per connection", reset when each connection starts.

6. **NIT: name the `ActiveState` values.** `:321-322` covers "not loaded or inactive" and "active". `activating`,
   `deactivating` and `failed` are left to guess. Every reading ends safely, because the unit name stops a second
   home. **Fix:** "any `ActiveState` but `active`: a plain start".

READY
