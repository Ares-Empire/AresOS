# Package 366 progress

Base `8bd593b229915a44710fafc166c081c9222ebb94` (main at the step 1 pull).

## Done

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

## Verification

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

## What the code doesn’t show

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

## Known limits

- A keyboard with only right Super has no binding. A background click or a held letter can
  still open search because labwc may leave the release binding pending.
- Super can be missed during helper startup or replacement. A supervisor stall can leave a
  queued search to be handled after the CLI has already timed out.
- Recovery also kills an idle native home. If the user manager stalls, the terminal opens and
  keyboard recovery waits for the kill.

## Left in order

1. **2a** Helper routes, view grants, focus surface and deadline, plus examples.
2. **2b** Helper and supervisor alive beat and notices, with the supervisor source rebind.
3. **3** Native home view and finder model.
4. **4** Search and toast surfaces and their private headless proof.
5. **5** End-to-end and VM checks, memory proof, final-head hosted runs, and report. Laptop proof
   still includes the real world, full-screen Chrome, pointer lock and recovery with a stopped supervisor.

Step 1's OS diff goes to `linux-aresos` before step 2a. Merge requires the lead's read and a green
`checks_only` run on the final head. There was no hosted workflow dispatch in step 1. No file
in `.work/` exceeds 500 MB.
