# Package 366 progress

Base `8bd593b229915a44710fafc166c081c9222ebb94` (main at the step 1 pull; main had not moved at step 2a).

## Done

### Step 1 (Codex `gpt-6.2-sol` high; read by `linux-aresos` and `linux-hub`)

1. **Super’s route.** The image binds lone left Super on release. The recovery shortcut dispatches the
   native home scope kill, the recovery terminal, and hide-cover in that order. The five named assertions
   now read the action list or find the terminal by command.
2. `aresos-desktop search` sends one silent, one-second request. The supervisor signals its own current
   live helper in all six states once that child has acknowledged a state. The helper alone inherits ignored
   SIGUSR1 until its handler is installed.
3. State packets carry `search` as `world` in IN_WORLD, `none` in STOPPING, and `view` elsewhere. The
   field participates in sequence changes even if `world` stays awake. The helper accepts legacy packets
   as `world`, allows route 2 only with `world`, and logs `Super ignored: AresOS is stopping` with `none`.
4. Recorded the pending source rebind and added the unit, real-loop and private compositor checks.

### Step 2a (Claude Opus; for `linux-hub`'s read, and `linux-aresos` for the `os/ci` commit)

Commits on top of step 1:
- `daaee947` **The OS lead's should-fix 1** (status order). `Server.handle_status` reads every packet queued on the
  status socket (at most `STATUS_DRAIN_PACKETS` = 1024 per call, as the supervisor's own drain), applies only the
  newest state and acks it once; malformed packets are logged and skipped, legacy `windows` requests are taken in
  order, EOF ends the reads after the newest state is applied. `Server.step` takes the Super flag first and then
  reads the status socket before `Helper.search`, because the supervisor sends a changed state before it signals:
  this also closes the race where the `none` packet and the signal arrive after the round's `select`.
- `0d303aa0` **The OS lead's should-fix 2** (`linux-aresos` reads it). `os/ci/image-checks.sh`'s recovery-key block and
  `test_everyday_account.py` require exactly one keybind on `Super_L`, `onRelease="yes"`, whose one action is
  `Execute '/usr/libexec/aresos-desktop search'`, and no keybind on `Super_R`. The block's pass line names it.
- `6fcfe22f` **Part B, the routes** (`aresos-shell` and its tests).
- `83835e7c` **The examples** in `mod/src/test/resources/shell-1.3/` with a README line each, read by name in
  `test_aresos_shell_open_apps.py`. No mod code changes.

## Verification (step 2a)

Each module ran alone through `.work/366/run-modules.sh` (step 1's runner: `bwrap` with no network, a tmpfs `/run`,
`env -i`, temporary HOME and XDG folders, `/usr/bin/false` in place of `systemctl` and `systemd-run`), with
`python3 -m unittest discover -s os/tests -p '<module>'`, on the final code:

| Module | Result |
| --- | --- |
| `test_aresos_shell_search.py` | `Ran 62 tests` · `OK` |
| `test_aresos_shell_views.py` | `Ran 45 tests` · `OK` |
| `test_aresos_shell_protocol.py` | `Ran 22 tests` · `OK` |
| `test_aresos_shell_open_apps.py` | `Ran 33 tests` · `OK` |
| `test_aresos_shell.py` | `Ran 80 tests` · `OK` |
| `test_aresos_shell_home.py` | `Ran 17 tests` · `OK` |
| `test_aresos_shell_guardian.py` | `Ran 27 tests` · `OK` |
| `test_everyday_account.py` | `Ran 37 tests` · `OK` |

- The two status-order tests (`StatusOrderTest` in the search module, the drain test in the guardian module) failed
  on the helper before `daaee947` and pass after it.
- Three mutations of the new helper code each failed the search module: no deadline check in `tick` (10 failures),
  no `search_requested` gate in `emit_to` (1), no guard around the route (2 errors).
- `bash -n os/ci/image-checks.sh` passed. The changed recovery-key block, pointed at the checkout's `rc.xml`, passed;
  pointed at a copy without `onRelease="yes"` it failed on the Super assertion.
- Not run in 2a: `test_aresos_home.py` (its helper case starts a private labwc rig; its one state packet behaves the
  same under the drain). Step 3 changes the home and runs it.

## What the code doesn’t show (step 2a as built)

**Grants** (`Helper.hello`, recorded in `conn.granted`, the reply's offer). For a view with hello minor 3 or more:
`view_alive` and `notices` when asked; `search_view` only for `view:home` that asks for both `search_view` and
`view_alive`. No window tracking is needed. Desktops and 1.2 views get none of them, whatever they ask; a view that
`requires` one it is not granted is refused with `incompatible_version` as today.

**Wire.** `search_requested` is in `VIEW_EVENTS` and `emit_to` sends it only to a `search_view` holder. `view_alive`
replies `{}` and records `conn.alive_at` (the helper's clock at the read) for step 2b; from a view without the grant
it is the dispatcher's `invalid_state`, from a desktop the handler's `invalid_state`, before hello `hello_required`.
`view_focus`'s `surface` from a 1.3 view: `"search"` (holder only) or `"icons"`, else `malformed`, the state
unchanged. Recorded as `conn.focus_surface`. `"screen": "world"` is accepted from a holder's `open_app` and
`activate_app` and kept in the launch's journal entry, as the desktop's is.

**Route state.** `Helper.native_request` (a `NativeSearchRequest`: the home connection and its deadline, now + 1 s) is
route 1's one pending request. "The search holds the keyboard" is the home connection's `focused` with
`focus_surface == 'search'`. `Helper.search` is now only `guard_super(route_super)`; route 2 is `search_world(now)`,
53d's code unchanged.

**Order in `route_super`:** `none` → `Super ignored: AresOS is stopping` (step 1); coalescing; then
1. a request waits → `Super: the native search was asked already and has not answered yet`, and if its view left,
   route 2 now (once, not again at tick);
2. no `search_view` holder connected (or it is closing) → route 2 or route 3;
3. the holder has the keyboard for search → `Super: asked the native search again, which has the keyboard` and
   `search_requested`, no request, no deadline;
4. else → the request, `Super: asked the native search`, `search_requested`.

**Log lines** (`shell.log`; no query, token or nonce in any of them):
- INFO `Super: asked the native search`
- INFO `Super: the native search has the keyboard`: when the holder's focus becomes true for search on that
  connection (it ends a waiting request, also after route 2 ran).
- WARNING `Super: the native search did not answer within 1 s`: in `tick` (`native_search_due`) once `now >=
  deadline`, or at once when the request's connection is closing or no longer `views['view:home']`; then route 2 runs
  under the guard. The same line for a view that left, as the brief says.
- INFO `Super: the native search closed`: when the holder's focus leaves search (false for search, or a report naming
  another surface) on a connection that had the keyboard for search.
- INFO `Super: asked the native search again, which has the keyboard`;
  INFO `Super: the native search was asked already and has not answered yet`.
- INFO `Super ignored: <why>`: route 3, `search_blocked`'s reasons unchanged from 53d and step 1.
- ERROR `unexpected error in Super's route; the helper keeps serving (<type> at aresos-shell:<line>)`: the guard
  (`guard_super`) around route 1 and 2 from `Server.step` and around the fallback in `tick`. `WaylandError` is
  re-raised, as the per-request guard does: a lost compositor ends the helper for a restart.

**JUDGMENT-CALL** (the brief does not settle these):
1. A 1.2 view's `view_focus` never reads `surface` (exactly today's request, whatever it says) instead of refusing it:
   "1.2 views get nothing new" and nothing changes for them.
2. `"surface": "search"` from a 1.3 view without `search_view` is `malformed`, as the screen hint from a view is.
3. "has the keyboard" and "closed" are logged on transitions of one connection's search focus, not on every report,
   so a reconnecting view that resends its state logs once and a close without an open logs nothing.
4. A view that leaves is noticed in `tick` of the same round (or at the next Super), not inside `disconnected()`:
   route 2 never runs from inside a failing send.
5. Two log lines the brief does not name (the second Super, the press while a request waits).
6. A late answer does not call off route 2's pending world activation (the brief's Known limit: two searches).
7. The status drain applies only the newest state of a read; intermediate states are skipped (they are snapshots).

**Known limits added by step 2a** (low harm under decision 24): none beyond the brief's. The bound of 1024 packets
per read can only split a read if the supervisor writes faster than the helper reads, which it never does (a beat a
second plus changes).

## Known limits (step 1)

- A keyboard with only right Super has no binding. A background click or a held letter can
  still open search because labwc may leave the release binding pending.
- Super can be missed during helper startup or replacement. A supervisor stall can leave a
  queued search to be handled after the CLI has already timed out.
- Recovery also kills an idle native home. If the user manager stalls, the terminal opens and
  keyboard recovery waits for the kill.

## What the code doesn’t show (step 1)

- Before editing, verified the source RPM's locked SHA-256 and extracted it under `.work/366/`.
  The lock's AresOS patch matches its SHA-256 and changes cursor constraints for layer surfaces.
  The rig ran the laptop's Fedora `labwc-0.9.6-1.fc44`.
- In the source RPM's `src/input/keyboard.c:339-358`, matching uses the modifiers from before the
  key event. Lines 495–506 run the current on-release binding on the next key release. Ordinary
  presses replace the binding at lines 533–548, and modifiers have no compositor repeat timer
  at lines 634–642.
- **PLAN-GAP** Part A's recorded-case prediction missed `actions_run` in `src/action.c:1627-1637`.
  It clears the pending binding before dispatching actions, including its own release action. A
  window click or drag with a matching pointer action clears it, an unbound background click
  leaves it pending, and the first release in either held-letter case consumes it. The release
  binding stays as specified. The recovery key runs when Escape is pressed with both modifiers
  down, in either modifier order.
- The signal gate is `helper_acked > 0` for the current child. Starting a replacement clears
  that acknowledgment even when the older `helper_first_ack` timestamp survives. The helper
  installs its signal handler before acknowledging, and the real-loop test read SIGUSR1 in
  `SigIgn` before the stand-in installed its handler.
- **JUDGMENT-CALL** Publish a changed snapshot before signalling when both requests reach the
  supervisor in the same loop round. Waiting for the ordinary tick could leave the helper
  with the old `world` policy at the start of a stop. This uses the existing nonblocking status
  socket and adds no wait.

## Verification (step 1)

Ran each module separately with `env -i`, temporary HOME and XDG directories, a private network and
`/run`, and stand-ins for the absolute systemctl and systemd-run paths. The command inside isolation was
`python3 -m unittest discover -s os/tests -p '<module>.py'`.

| Module | Result |
| --- | --- |
| `test_aresos_desktop.py` | `Ran 225 tests in 257.572s` · `OK (skipped=1)` |
| `test_aresos_guardian_loop.py` | `Ran 49 tests in 138.986s` · `OK` |
| `test_aresos_shell_search.py` | `Ran 36 tests in 0.299s` · `OK` |
| `test_everyday_account.py` | `Ran 36 tests in 0.080s` · `OK` |
| `test_checkout_sources.py` | `Ran 10 tests in 0.895s` · `OK` |

The legacy desktop test for a real JVM scope skipped on its existing user-manager probe.
No unittest module runs the two recovery-key image rows. Both Python blocks in
`os/ci/image-checks.sh` passed when pointed at the checkout's XML and executable paths. The
blocks inspected the kill command as text. `bash -n os/ci/image-checks.sh` and `git diff --check` passed.

`python3 reviews/27-first-update-release/rebind.py pending "366 step 1: Super's route and the recovery key's kill"`
printed `pending: 8 bound files differ from the active bindings, 0 removed`.

`python3 os/tests/check_super_key.py` passed in `laptop_home_headless.start_session`'s isolation.
Every Execute in the copied rc.xml was a marker. The rig used an empty autostart, disabled labwc's
activation-environment updates, and confirmed the stand-in window moved on the drag. An early
fixture attempt invoked the inherited context manager and started a second private compositor. The
final rig uses a single private compositor and the explicit fixture window.

| Must hold | Observed |
| --- | --- |
| Lone left Super tap | No marker on press, one search on release |
| Left Super held for 2 s | No marker while held, one search on release |
| Super+X and Super+Tab | No markers |
| Super, Ctrl, Escape and Ctrl, Super, Escape | Kill home, terminal, hide-cover, in order. No search |
| Four press orders with Escape before both modifiers are down | No markers |

| Recorded case | Search markers |
| --- | --- |
| Super held through a click on the window | 0 |
| Super held through a click on the background | 1 |
| Super held through a window drag | 0 |
| X held across Super's press, X released first | 1 |
| X held across Super's press, Super released first | 1 |

## Left in order

1. **2b** The beat's judgment and `home_silent` on the ack, the notice packet and `notice` event (`notices` holders,
   the 90 s hold, `notice-event.json`), the supervisor's half with `rebind.py pending` for `aresos-desktop`, the
   header docstrings for `home_silent` and the notice packet. Step 2a leaves `conn.alive_at` and `conn.focus_surface`
   for the judgment: only `view:home` holding `view_alive` with its last focus true for `search`.
2. **3** Native home view and finder model; runs `test_aresos_home.py` too.
3. **4** Search and toast surfaces and their private headless proof.
4. **5** End-to-end and VM checks, memory proof, final-head hosted runs, and report. Laptop proof
   still includes the real world, full-screen Chrome, pointer lock and recovery with a stopped supervisor.

Merge requires the reads in the brief's merge conditions (`linux-aresos`: step 1, 2b's supervisor, step 5's `os/ci`
and 2a's `0d303aa0`; `linux-hub`: 2a, 2b's helper, 3; `linux-desktop`: 4), a green `checks_only` run and a hosted
build and VM run on the final head, and a fresh Opus review that says SAFE. No hosted workflow was dispatched in
steps 1 or 2a. No file in `.work/` exceeds 500 MB.
