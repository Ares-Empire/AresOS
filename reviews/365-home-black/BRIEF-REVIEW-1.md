# Brief review 1: 365, the native home with a black picture

Fresh Claude reviewer (Opus), read-only, against branch `pkg/365-home-black` at `69a538ec`. Code read on main
(`928eef0f`, this worktree) and on B361's branch (`pkg/361-session-helper`, head `f9322839`, step 2b done). Bar:
decision 24 (`docs/design/CONTROL.md:348`).

**What holds.** Every file:line the brief cites was checked and matches, with one off-by-one (N8). The start command
is sound: `systemd-run --scope` execs into `env` and then into the home, so the Popen PID is the home, and the
preload after `--` never reaches `systemd-run`. The token travels only in the environment: no command line, no
`--setenv`, no unit property. The view token is in the supervisor's `PRIVATE_ENVIRONMENT` (B361 E), so
`session_environment` strips it and the brief adds it back on purpose. `Runner.end_children` and `Loop.close`
leave an unlisted child running. A background layer surface with keyboard mode none, anchored on all four edges with
exclusive zone -1, cannot take keys or lie above a toplevel by protocol. Part A fits the helper. View hellos are
offered capabilities as at `aresos-shell:3714-3727`. Minor-3 envelopes carry `aresos-shell/1.3`
(`protocol(conn.minor)`, `:3604`), which is why `HelperPeer` needs the protocol parameter. The world value defaults
to `off` on B361 (`supervisor_world='off'`). Output names are kept per object (`Windows.output_names`). The example
files are read by name only (`ShellClientTest.java:131`, `test_aresos_shell_open_apps.py:23`), so a new one breaks
no reader. `SHADOW` is `#0d0d10`, and `look.py` imports only `math`.

One behaviour change slips through unnoticed. It is the only blocker.

## BLOCKING

**B1. Connecting the view `home` changes where focus goes when an app closes on two screens.**
- **Evidence.**
  - `os/config/usr/libexec/aresos-shell:4761-4767`: `closed_on_other_screen` reads
    `desktop_outputs = self.windows.desktop_outputs() if self.views else frozenset()`.
  - `:4588`, `:4601` and `:4616` use the result to skip the return to the world.
  - `self.views` holds every connected view, keyed `view:<name>` (`:3745-3746`). Today none is connected on the
    owner's laptop, because nothing starts the laptop home. From 3a the view `home` is connected in every session.
  - The existing test pins both sides: `os/tests/test_aresos_shell_views.py:756-795`. Row `((2,), True, …, False)`:
    a view is connected and the app is on output 2, so there is no return. Row `((2,), False, …, True)`: no view,
    so the world gets the focus back.
  - **The effect.** With the world on the monitor, closing the app in front on the laptop panel no longer
    activates the world, and the mod no longer gets `shell_focus` `app_closed`. With one screen nothing changes.
  - The brief says "While the world is up he sees no change" (`briefs/365-home-black.md:21-22`). Its own harm list
    includes "any change in what … the mod does" (`:390`). HOME-OUTSIDE section 7 (`docs/design/HOME-OUTSIDE.md:949-950`)
    describes this rule as the target. The brief neither adopts it nor keeps it out, and no builder following the
    brief would notice.
- **Fix.** Decide it in the brief.
  - (a) **Keep 3a neutral (recommended, per "If unsure").** In part A, key the rule on the old view only (for
    example `'view:laptop-home' in self.views`). Step 2 gets a test row: with view `home` connected and the app on
    output 2, the world gets the focus back as today. Section 7's rule then lands with 3b2, beside the world.
  - (b) **Take section 7's rule now.** Say so under Why and Scope, give step 2 the same row with the new outcome,
    add it to "Left for a VM or the laptop", and name it for `linux-hub`.

## SHOULD

**S1. Say exactly where in `start()` the home starts, and gate it.**
- **Evidence.**
  - On B361's branch, `start()` calls `start_helper()` at `aresos-desktop:1846`. `watch_session()`, which is what
    sets `labwc_gone` (main `:3479-3497`), only comes at `:1850`.
  - The `labwc_gone or blocked()` path to STOPPING is at `:1865-1870`, and B361 A wants the helper started on that
    path too.
  - So "right after the helper" (`briefs/365-home-black.md:182`) starts the home before `labwc_gone` is known and
    while a shutdown or logout is in progress. That breaks part D's "No start … once its labwc is gone" (`:188`).
  - "On every path that starts the helper" can also be read as inside `start_helper()`. That function runs again
    on every helper restart (`pending()`, `:2574-2575`), so a second `systemd-run` would go out while the home runs.
- **Fix.**
  - One call in `start()`, right after `watch_session()`, on both the adopted and the fresh path. That is still
    before `resume_stop()`, `account_for()` and anything of Prism's. Never inside `start_helper()`.
  - Skip the start when `labwc_gone`, `blocked()` or `session_over` is set. The restart deadline checks the same
    three at the moment it spawns.
  - Tests: a supervisor started after its labwc ended starts no home, and a recycled helper starts no home.

**S2. Adopt the home by its identity, not "a process".**
- **Evidence.**
  - Diff 2 adopts "a process" listed in the scope's `cgroup.procs` (`:197-198`), and the rotation sends that
    process SIGTERM and SIGKILL (`:201-203`).
  - The loop rig has no real scope, so the builder must invent a stand-in for the cgroup. The game's check is simply
    skipped there (`aresos-desktop:2247`, `if self.runner.real and not game_cgroup_matches`).
  - A rig that reports the test's own cgroup would adopt, and could kill, the wrong process. A later package that
    runs a child inside the scope (the converter) would adopt the child.
- **Fix.**
  - Adopt only when the scope lists exactly one process, and only when that process's `/proc/<pid>/cmdline` (read
    after the pidfd is open) is the home's command, `/usr/bin/python3 /usr/libexec/aresos-home`. Otherwise start as
    in diff 1.
  - Name the seam the loop rig replaces (the cgroup folder's root and the command to match), as `Runner.real` does
    for the game.

**S3. Catch every error on the start and adoption path.**
- **Evidence.**
  - The brief covers a failed spawn (`:186`) and a failed query (`:199`), but not the other failures:
    - reading `cgroup.procs`;
    - `pidfd_open` (`ProcessLookupError`);
    - `/proc/<pid>/cgroup` (`FileNotFoundError`);
    - parsing `ControlGroup`;
    - the restart callback in `tick()`.
  - An exception that escapes `start()` or `tick()` ends the supervisor. The keeper gives up after five ends in ten
    minutes (`aresos-desktop:4612-4627`), and then no world starts. That is the harm the bar names (`:389`).
- **Fix.**
  - `start_home` and `adopt_home` catch `OSError`, `ValueError` and `SubprocessError`, log one line, and fall back.
    No adoption means a plain start; a failed spawn counts as an end.
  - Step 3 adds a FakeRunner that raises at each of those points, and Prism still starts.

**S4. A layer library loaded too late must not give a normal window.**
- **Evidence.**
  - Part C relies on `is_supported()` (`:140-141`).
  - LAPTOP-HOME says that without the preload "the layer surface silently does not happen"
    (`docs/design/LAPTOP-HOME.md:293-295`).
  - Take an image or test host with the typelib installed, and a home started without the preload: by hand, or in
    step 1's "no layer library" case, which uses the harness's `libm.so.6` preload. There, `is_supported()` may
    still answer true and `init_for_window` may leave an ordinary toplevel.
  - Such a window takes the keyboard, shows in Alt+Tab, and counts as an app window
    (`aresos-shell:2947-2955`). That count ends the black screen early.
  - In the image both files come from one verified package (`os/ci/image-checks.sh:993-997`), so the supervisor's
    own start is safe. The risk is a start by hand or a test.
- **Fix.**
  - The program also exits 1 unless the library was preloaded: it reads `LD_PRELOAD` before `take_token` removes
    it, or checks `/proc/self/maps`.
  - Step 1 tests both "no typelib" and "typelib, no preload", and asserts that no toplevel appears at all, not only
    that no layer surface does.

**S5. Settle what `HomeView` does when the helper did not grant `screens`.**
- **Evidence.**
  - "Reconnects …; a lost connection, a refused hello or a helper that did not grant `screens` tells the GTK thread
    'no live screens'" (`:119-120`). It does not say whether a hello without the grant closes and retries.
  - A helper's window tracking is fixed for its whole life (`aresos-shell:5213-5220`), so retrying every 2 s only
    churns connections.
- **Fix.** Without the grant the view stays connected, reads and ignores events, and shows the fallback until the
  connection ends. Only a lost connection or a refused hello reconnects.

**S6. Test that the picture lies under windows, including the world's.**
- **Evidence.**
  - The step 1 and step 4 cases (`:262-271`, `:304-313`) check the surface's properties and the keyboard, but never
    the stacking.
  - Both headless harnesses run labwc without the image's window rules (`os/tests/laptop_home_headless.py:139`,
    `os/tests/check_aresos_shell_headless.py:130`), so the world's `ToggleAlwaysOnBottom` (`rc.xml:53`) is never
    exercised.
  - HOME-OUTSIDE still lists the stacking under "things to verify" (`docs/design/HOME-OUTSIDE.md:1577-1578`).
- **Fix.** In the end-to-end check, run labwc with the image's window rules. With the state `starting` (picture up)
  and the stand-in world maximized, a `grim` shot shows the stand-in's pixels, not `#0d0d10`. The same holds for a
  plain `foot` window.

## NIT or known limit

- **N1. The rotation's fresh start can race the old scope.**
  - "As soon as it is gone" (`:202`) can call `systemd-run` before systemd has collected the old
    `aresos-home.scope`. The start then fails ("unit already exists"), counts as an end, and the home is back 2 s
    later.
  - Add it to Known limits, or let the fresh start go out on the first wait.
- **N2. Spell out what the home inherits, since it outlives the supervisor.**
  - The home outlives the supervisor, so an inherited descriptor would outlive it too. One example is the helper's
    status socket, whose end of file B361 makes the helper exit on.
  - Popen's default `close_fds=True` is right. Write it in diff 1, and assert in the loop test that the stand-in home
    holds only 0 to 2.
- **N3. A hung home outlives its labwc.**
  - A home whose main loop hangs does not notice that its labwc ended. It stays in its scope, and a quick re-login
    on the same user manager would adopt it.
  - Cheap fix: on `labwc_gone`, the supervisor sends SIGTERM to the home it watches, within the session-end
    deadline. Otherwise list it as a known limit.
- **N4. No exit status for an adopted home.** A non-child gives none through its pidfd. Say the end line reads
  "status unknown" (`:190`).
- **N5. Say how `HomeView` receives `screens`.**
  - `HelperPeer.read` drops events it does not know (`helper.py:147-154`).
  - Say whether it is a subclass or an event callback: `helper.py` is `linux-hub`'s, and the file table lists only
    the protocol parameter.
  - Log the GDK connector, never the helper's name text.
- **N6. Pin down the memory sampler.**
  - "`Pss_Shmem` added to its `FIELDS`" (`:318`) edits the old sampler's module. Better: `home_memory.py` passes
    its own field list.
  - The laptop home is sampled after a redraw (`os/tests/laptop_home_memory.py:6-10`), and `aresos-home` after its
    first frame. Record both methods in the report.
- **N7. Pick an answer for the interim rule's edge cases.**
  - The world's window on two outputs, or with no output yet.
  - The chosen output's name failing the 64-character or control-character filter: does the helper send `[]`, or
    take the next output?
  - `covered` for a window with no outputs yet.
  - Suggested answers: the first output in announcement order, and `[]`.
- **N8. One citation is off by one.** The absolute guard "once package 7 measures all four programs" cites
  HOME-OUTSIDE `:886`. The line is `:885`.
- **N9. Question 3(a) is settled by now.**
  - B361's token step on its branch keeps `new_view_token` local to `start()` (`aresos-desktop:1839`, branch
    `f9322839`).
  - So step 3 adds the flag, and `linux-aresos` reads it with diff 2.
- **N10. Widen the known limit "A home that holds an old token".**
  - It also fills the helper's rotated 512 KiB log with one refusal line every 2 s (`aresos-shell:3693`).
  - The same limit applies to a home that ignored the rotation's signals while a supervisor crashed: no later
    supervisor rotates it.
- **N11. Check that no other process gets the token.** In `checks.py` `desktop_session`, also assert that among
  ares's processes only the helper and the home carry `ARESOS_VIEW_TOKEN`. Compare only, as the bar's first token
  rule (`:386`) asks.
- **N12. List the adoption query's wait as a known limit.**
  - The query blocks the loop for up to 2 s at boot and before each restart. A synchronous call has a precedent
    (`scope_result`, `timeout=5`, `aresos-desktop:3851-3862`), but it belongs under Known limits.
- **N13. Say how the picture moves on two screens.**
  - With the world on the monitor, the interim rule moves the picture to the panel while the world restarts, and
    back once its window returns.
  - Say this in the "One output" known limit (`:345-346`).

## Against the notes

- **HOME-OUTSIDE.** The brief states every difference: black only, no settings watch, the picture back after the
  world leaves, the reset after 60 s, a new entry instead of a reshaped one. "After the merge" carries them, apart
  from B1.
- **B361.** No contradiction. The brief follows its `start()` order, the token's single source and the helper's
  pace.
- **Memory gate.** Steps, tests and the memory gate are complete enough to build from, once B1 and S1 to S3 are
  written in.

CHANGES-NEEDED
