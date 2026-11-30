Verdict: SAFE

# 366 search outside: review 1

A fresh Claude Opus reviewer, read-only, on `pkg/366-search-outside` at `ee78242c` against `8bd593b2`. I read the brief,
the report and the whole diff, and checked the labwc claims I relied on in the pinned 0.9.6 source (`.work/366/labwc-0.9.6`).
I ran `test_aresos_shell_search` (73 OK), `test_aresos_desktop.SilentHomeTest` (7 OK) and `test_aresos_desktop.HelperTest`
(14 OK), one at a time, in a bwrap like `.work/366/run-one.sh`'s, with the worktree read-only, `env -i`, temporary
HOME/XDG folders, a tmpfs `/run`, and `/usr/bin/false` standing in for `systemctl` and `systemd-run`. I also ran one
mutation of `aresos-desktop` in a scratch copy (should-fix 2). I ran no rig, VM or hosted run.

## Must fix

None.

## Should fix

1. **`os/tests/test_aresos_cover.py:150` still copies the image's `rc.xml` with its live `Execute`s.**
   - **The problem.** `Headless.setUp` runs `shutil.copy(RC_XML, config / 'rc.xml')` and starts `/usr/bin/labwc -C config`,
     outside bwrap. Since this branch, that copy binds `/usr/bin/systemctl --user kill --signal=SIGKILL aresos-home.scope`
     and `/usr/libexec/aresos-desktop search`. `HeadlessLabwcTest` runs on AresOS (it is skipped on the hosted runner).
   - **Why it is not a must-fix.** It is inert today. The labwc has no input device (`WLR_LIBINPUT_NO_DEVICES=1`, headless
     backend) and no test sends a key. The environment is cleaned to a temporary `XDG_RUNTIME_DIR` with no
     `DBUS_SESSION_BUS_ADDRESS`. So neither `systemctl --user` nor the CLI could reach the owner's user manager or
     supervisor even if a key fired.
   - **Why fix it anyway.** It breaks the brief's rule that every `Execute` in every copy is replaced, in exactly the way
     PLAN-GAP 5 found in `check_aresos_home.py`, which the lead fixed. This sibling was missed.
   - **Fix.** Write `home_headless.rig_rc(self.root)` into `config / 'rc.xml'` (or the same substitution inline). The test
     reads only window rules, which `rig_rc` keeps. No assertion changes.
2. **No test pins `request_search` publishing a changed state before it signals** (`os/config/usr/libexec/aresos-desktop:2190`).
   - **What guards it.** Step 1's JUDGMENT-CALL 1 depends on `self.sync_helper()` running before `signal_helper_search()`,
     so that a stop and a Super in the same supervisor round reach the helper as `none` before the signal.
     `test_an_old_beat_queued_ahead_of_stopping_lets_super_do_nothing` covers only the helper's half.
   - **Evidence.** I deleted that one line in a scratch copy and ran all of `test_aresos_desktop.py`: 0 failures. The 46
     errors were all the scratch copy's environment: AF_UNIX paths too long, and files I had not copied.
     `test_search_signals_only_after_this_helpers_ack_in_every_state` mocks the signal and never looks at the packets.
   - **What a regression would do.** Super pressed in the round a planned stop begins would act on `world`. Route 2 could
     then uncover the world during the stop's save, or route 1 could open the search over the black screen.
   - **Fix.** One FakeRunner case: after the first ack, set `sup.state = STOPPING` without a `tick`, then send the `search`
     op. Assert that the last helper packet has `"search": "none"` and was sent before `signal_helper_search` was called
     (record the order with a `side_effect`).

## Known limits to add

1. **Window keys act on the window behind an open search.**
   - **Cause.** While a layer surface holds the keyboard, labwc 0.9.6 keeps `server->active_view` on the window that had
     it (`src/seat.c:605-607`: a focus change to a non-view surface returns early). Keybind actions without an activator
     use `server->active_view` (`src/action.c:831-846`). The keybind path has no layer exception (`src/input/keyboard.c`).
   - **Effect.** Alt+F4 pressed while the search is open (`rc.xml:21`) closes the app the owner was in, or asks the world
     to save and quit, instead of closing the search.
   - **Why low harm.** It needs Alt+F4 over the search, Escape is the habit, and Alt+F4 does the same over that window
     today.
2. **A late answer after the surface has the keyboard.** This refines the brief's "late answer" limit.
   - **What happens.** The search's surface already holds the keyboard, but its `view_focus` true reaches the helper after
     route 1's 1 s. Route 2 then asks labwc to activate the world (`aresos-shell:5467`). labwc raises it but cannot give
     it the keyboard, so the handoff expires and nothing is uncovered.
   - **What the owner sees.** Escape then gives the keyboard to the world, which was raised last, not to the window that
     had it. No second search opens.

## Nits

1. **The report says too little about changed assertions.** `reviews/366-search-outside/REPORT.md:35` says "No other
   assertion changed". Outside part A's list, B365's `test_exact_hello_and_writes_over_whole_connection`
   (`os/tests/test_aresos_home.py:78-95`) changed its request count from 1 to 2 and its capability list. Part E requires
   both changes (the new grants, and `view_focus` after every hello), but the brief's rule says to record it: a line
   under PLAN-GAP.
2. **The cross test does not check `search`.** `os/tests/test_aresos_desktop.py:2832` parses the real supervisor's
   packet with the real helper's `parse_status`, but checks only `world` and the nonce. Adding
   `self.assertEqual(parsed.search, …)` per state would bind the supervisor's `search` value and the helper's reading of
   it in one place (see the IN_WORLD answer below).

## Checked and fine

- **The lead's question, the IN_WORLD VM check: confirmed, with one small residual gap.** Together, these stand in for
  it:
  - `test_search_field_sends_a_new_seq_even_when_the_world_stays_awake`: IN_WORLD gives `world`.
  - The helper's parse tests and route 2 behind `world`: `test_view_and_stopping_block_route_two_with_a_ready_world`
    and NativeRouteTest's fall to route 2.
  - The real-loop CLI test: `game_ready` requires `state == 'IN_WORLD'` before it runs `aresos-desktop search` and finds
    exactly one SIGUSR1 at the stand-in helper.
  - `check_aresos_search.py` row 5. Its stand-in supervisor sends `('awake', 'world')`, the shape of IN_WORLD, and runs
    the real CLI, the real helper and labwc's real foreign-toplevel activation of a stand-in world, ending at
    `shell_search`.
  - The SETUP VM check: it proves the image's wiring (binding, CLI, socket, signal, helper, home) on real bytes.

  What none of them covers: the real supervisor's IN_WORLD packet driving the real helper's route 2 in one run (nit 2
  closes most of that), and the real mod's answer to `shell_search` (53d's code, unchanged here). The only seam I found
  untested is should-fix 2, and it matters at STOPPING, not IN_WORLD.
- **Supervisor.**
  - **The signal.** It goes only through `Runner.helper.send_signal`. That Popen is the current one: `end_helper` and
    `on_helper` set it to None, reaping is only through Popen, and `send_signal` polls before it signals. It is gated on
    `helper_acked > 0`, which `start_helper` resets before any loop round, in all six states. `prepare_child` ignores
    SIGUSR1 in the helper only; Prism and the home step are unchanged.
  - **The socket op.** It replies `{"ok": true}` at once.
  - **The CLI.** It has a 1 s deadline over connect, send and receive. It catches `SystemExit` from
    `Paths.from_environ`, `OSError` (timeouts included), `ValueError` and `RecursionError`, and returns 0 before any
    logging is set up.
- **`home_silent`.**
  - **Reading it.** It is read only from the current helper's pipe, through the pipe-identity check in
    `Loop.on_helper_status`, and only while `helper_running()`. It must be `type(x) is int` and non-negative, so `True`
    and `1.0` are refused. The ack's `seq` counts first.
  - **Using it once.** Each value is used once, through `value <= helper_silent`.
  - **The busy steps.** Every state in which `home_child` holds `systemctl` is `home_step` `query` or `kill`: they are
    set together in `start_home_step`, cleared together in `on_home_child` and `home_step_timeout`, and a spawn that
    failed leaves `query` with no child. The `launch` step's child is `systemd-run`, which execs into the home. Rotation
    and "no home" only log.
  - **The kill path.** Both kills (Popen, pidfd) land in `on_home_child` or `on_home_pidfd`, then in `home_ended`.
  - **No waiting.** There is no `systemctl` and no wait, and the notice goes out on the non-blocking pipe.
- **Helper routes.**
  - **Grants.** `search_view` goes only to `view:home` that asks for both it and `view_alive`.
  - **Events.** `emit_to` filters `search_requested` and `notice` by grant. `view_alive` is `invalid_state` for anyone
    without the grant.
  - **The `surface` field.** It is read only from minor 3, so a 1.2 `view_focus` is byte for byte today's.
  - **Route 1.** It activates nothing. A pending request goes on to route 2 at its deadline in `tick`, when its view
    leaves, or at the next Super.
  - **Route 2.** `search_blocked` reads `supervisor_search` at the call and again in `search_landed`, so route 2 never
    acts in `view` or `none`.
  - **Guarding.** `guard_super` re-raises `WaylandError` and logs anything else.
- **The beat.**
  - **Who is judged.** Only `view:home` holding `view_alive` with its last focus `search` and not already judged.
  - **When.** It is judged at `read_at`, taken after `select` and before the reads, so a stall of the helper never
    counts against the view.
  - **The extra ack.** It goes at once when `seq > 0`, and every later ack carries the count.
- **The status drain and its guard.** `Server` sets the fd non-blocking itself. The drain ends at `BlockingIOError` or
  EOF, applies and acks only the newest state, and handles notices and windows requests in order. The Super path drains
  before `Helper.search`. The supervisor queues the state before `os.kill`, so the packet is always there first.
- **Notices.** Parsed before the state check: 1 to 200 characters, no `Cc` or `Cs`, kept from `wait_first_state` with
  their read time, held 90 s, sent once per new connection (hello runs once per connection). A malformed notice is
  dropped and never ends the connection.
- **HomeView threading.**
  - **Worker-only state.** `peer`, `granted` and `focus` are touched only on the worker. GTK calls hop through
    `call_soon_threadsafe`, so their order on the socket is GTK's order.
  - **Opens.** An open registers its future before the reader can see the reply. `activated` maps to success through
    `_open_result`; `launch_result` is unchanged for the old home.
  - **Idle callbacks.** Every idle callback returns None, so none repeats.
  - **Imports and names.** No new import or public name in `helper.py` or `look.py`, and `finder.py` is untouched.
- **The surfaces.**
  - **The beat's source.** Only a GLib timeout on the GTK thread.
  - **The close order.** Beat, deadline, destroy (which disconnects `notify::is-active` first), `display.sync`, focus
    false, then the open. A late `is-active` finds `surface is None`. With no keyboard within 1 s, it closes silently.
  - **The toast.** Keyboard none, `focusable=False`, an empty input region set on `realize`.
- **Rigs.**
  - **Executes replaced.** `rig_rc`, `stand_ins` and `marker_config` each replace every `Execute`, and count it.
  - **Isolation.** Every labwc rig of this package runs in `start_session`'s bwrap: tmpfs `/run`, its own network
    namespace, a private D-Bus.
  - **The stand-in kill.** It checks the fixture's marker in `/proc/<pid>/environ` before it kills.
  - **The CLI in tests.** Guardian-loop CLI runs use only temporary runtimes.
  - **`.work/366/run-one.sh`.** It isolates the same way.
  - **The indicator harness.** Its `rc.xml` copy runs inside a podman container and presses no Super or recovery keys.
- **Tests are real.**
  - **The beat.** The beat, stall and once-per-connection cases fail on the wrong timing: `read_at` versus `now` is
    exercised by `test_a_stall_after_the_rounds_reads_never_counts_against_the_view`.
  - **The supervisor's kill.** The `SilentHomeTest` cases assert the kill path, the busy log lines, the reuse rule and
    the next home's wait.
  - **The close order.** `SurfaceLogicTest` asserts the close order entry by entry.
- **The VM checks.** `native-home` comes before any key. Super is retried only on `not signalled` or `Super ignored`.
  `super-closed` checks that the same home process still runs. The `shortcut` action waits for a new home-end line
  before `desktop_session`.
- **Image checks.** The ten package files; the native home's exact import set, with `town` and `paint` refused; the
  three-action recovery key; exactly one `Super_L` binding, on release, and no `Super_R`.
- **Bound files.** The `pending-rebind.json` rows match the committed bytes, by sha256 of `git show HEAD:`:
  `aresos-desktop` `c6979aad…`, `os/ci/vm.py` `01cf9b52…`. Every other row still matches, and no other bound file
  changed.
- **Privacy and the mod.** No personal name, home path or token in the committed diff, and no token or nonce in the
  evidence. `mod/` gets only resources, and no Java reads `shell-1.3/` or `search-cases.json`.
