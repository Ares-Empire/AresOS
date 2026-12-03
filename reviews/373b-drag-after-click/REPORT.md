# 373b — A drag right after a click moves the window

## Done

- Rewrote patch 0003 against labwc 0.9.6 with 0001 and 0002 applied. It adds 115 lines and
  removes 11 in `src/input/cursor.c`, down from 298 additions in three files. The patch
  file is 285 lines including its header and diff context.
- Labwc's existing press timer selects the second click. One saved cursor context tracks
  its target via labwc's node, surface and view destroy listeners. The binding runs on the
  second button's release over the same window and frame part or surface. More than five
  logical pixels on either axis cancels it for that press even without a Drag binding. A
  matching drag uses the original press anchor and includes the motion that crossed the
  threshold.
- Renewed the patch hash and the two `labwc` hashes for `labwc-0.9.6-1.fc44.aresos3.x86_64`.
  The `labnag` hashes matched the previous aresos3 build. The shipped config and release
  records keep their existing values.

## Checks changed by FIXES-0

- Both group 8 middle-button overlap cases now check that the new press cancels the
  waiting left double-click, regardless of release order. They also check a fresh drag.
- The group 8 converted-drag case starts the move before the middle press and checks that
  middle release ends it at the first (8, 8) offset, the ordinary labwc move behavior.
  It also checks a fresh drag.
- The group 9 cross-window chord checks pointer leave on the original client and no
  spurious release on the destination. It checks both rectangles and a fresh complete
  click pair on each window. Labwc's ordinary implicit press handling takes effect here.
  The three single-button Client, Frame and All checks still require exact delivery.

## Gestures

Times are press-to-press. Rectangles are complete client boxes in logical output coordinates.
The before column describes the `aresos2` control under the same settings. The after column
describes `aresos3`. The two drag logs record the individual gestures and rectangles.

| Gesture | Before | After |
|---|---|---|
| One held title press and drag, focused or unfocused Terminal | Focuses and moves by the drag | Focuses and moves by the drag |
| Click, then press at 150, 250 or 340 ms at the same spot | Maximizes on the second press | Moves by exactly 160 × 90 px, remains floating |
| Same timings with the second press 100 px further along the empty bar | Maximizes on the second press | Moves by exactly 160 × 90 px, remains floating |
| Same timings on a window behind another, both grip positions | Maximizes on the second press | Raises and moves by exactly 160 × 90 px |
| Second press at 400 or 450 ms, or from title text to blank bar at 250 ms | Moves by the drag | Moves by the drag |
| Double-click at 150, 200, 250 or 300 ms | Maximizes and restores the exact geometry on press | Maximizes and restores the exact geometry on release |
| Second left press slips 4 px on title | Maximizes on press | Holds the original rectangle until release, then maximizes |
| Second left press moves 6 px in one motion | Maximizes on press | Translates precisely 6 px and stays floating |
| No Drag binding, second middle press moves 4 px on same part | Maximizes on press | Maximizes on release |
| No Drag binding, 6 px away, including a return to the press point | Maximizes on press | Remains floating |
| No Drag binding, release 4 px away across the client/title boundary | Maximizes on press | Remains floating |
| Middle pressed while left waits, then released before or after left | Left already maximized on press | The new press cancels the waiting action. A fresh drag works |
| Middle pressed and released after the converted left drag starts | Left already maximized on press | Middle release ends the move at 8 × 8 px. A fresh drag works |
| Pressed window closes over an underlying window | Pressed window maximizes before closing | Stays floating until closed. The underlying window retains its exact rectangle |
| Menu, capture or config reload starts and ends while left is waiting | Window has already maximized | The waiting action is discarded |
| Double-click over a client with a Client binding | Action on press | Client sees both press/release pairs. Action follows the second release |
| Double-click over a client with a Frame or All binding | Second click consumed. Action on press | Second click consumed. Action on release |
| Client release over another window after a middle click | Early maximize covers the other window before the release | The original receives pointer leave. The other receives no spurious release. Both accept fresh click pairs |
| Right-click title, middle-click empty bar, middle-click maximize control | Window menu, no geometry change, vertical maximize/restore | Window menu, no geometry change, vertical maximize/restore |
| Held drag 160 px sideways at y=3 or 9 | Translates 160 px, stays floating | Translates 160 px, stays floating |
| One held title press slips 1 px at y=3 or 9 | Keeps the original floating rectangle | Keeps the original floating rectangle |
| Held drag from y=3 or 9 into the middle | Translates 250 × 537 px, stays floating | Translates 250 × 537 px, stays floating |
| Push to top, left, right or bottom edge | Maximizes at top and half-tiles at other edges | Maximizes at top and half-tiles at other edges |
| Drop 5 px inside monitor seam or outer left edge | Seam previews and tiles. Outer edge stays floating | Seam previews and tiles. Outer edge stays floating |
| Drag maximized window 15 px, then independent 25, 100 and 160 px trials | 15 holds, the other trials come loose | 15 holds, the other trials come loose |
| Default positions and layout for otherwise unmatched windows | Terminal centred, subsequent window stepped | Terminal centred, subsequent window stepped |

## Verified

The Fedora source RPM SHA-256 was
`75626824211cda457d292b914f1e80a79c300dc3bf234317edb1c302022058de`.
The applied source diff passed `git diff --check`. The harness Python parsed and its
shell entry points passed `bash -n`.

Builds A and B ran `podman --cgroup-manager=cgroupfs build --no-cache --layers=false
--jobs=1 --pull=never --network=none --target labwc --format=oci` with separate tags.
The scratch Containerfile used the checkout's digest-pinned Fedora `labwc` stage and
its regular install and build commands. As in the previous replay, it supplied the
locked source RPM and signed build RPMs from `localhost/aresos-labwc:321c` in place
of fetching them in the Bazzite stage. This exercised signature checks, exact input
hashes and NEVRAs, and the locked build environment with no Bazzite download. Both
builds printed the same four hashes and exited 1 with `LABWC_REFUSED` against the
previous pins. A third clean build accepted the renewed lock and printed
`LABWC_BUILT labwc-0.9.6-1.fc44.aresos3.x86_64` and RPM SHA-256
`675264ac0a65ae379238fbc4f4589c9b725097d6ed35f436bbef783160d03a50`.
[Build receipts](evidence/pins.txt)

| File | Normalized SHA-256 | Loaded SHA-256 |
|---|---|---|
| `/usr/bin/labwc` | `11b952637eec89368e6a363bacfa56f721eb5c352b7c3da92984f52c66364a74` | `7289068b4baa084a0fac1c674be686c8f3647681ee75a9b39678bf40a62de482` |
| `/usr/bin/labnag` | `a8c18c6edcaa732af984c715a4938181cb90051b8230f652f7842030c925ef86` | `346cd84b192a84da8f53ae1b12c99cb116fc82b3f2556d498c2f51918a7d23e9` |

Comparing the installed versions' RPMs found the same 64 paths after normalizing build-ID
paths. Between aresos2 and aresos3, `labnag` has the new release in Fedora's `.note.package`
metadata. Its code was byte-identical and the other differing sections were
`.note.gnu.build-id`, `.gnu_debuglink` and `.gnu_debugdata`.
[RPM comparison](evidence/rpm-comparison.txt)

- `os/tests/indicator-harness/run.sh image` built the clients and indicator images
  with the accepted RPM. `run.sh drag .work/373b-small/drag` returned 0 with 68 PASS
  lines (67 gestures and the private-bus check) and 25 isolation passes. After a 340 ms second press the unfocused Terminal
  stayed floating and moved from `(615, 320, 1304, 800)` to `(775, 410, 1464, 890)`.
  The 4 px slip maximized at release. The single 6 px motion moved `(300, 400, 880, 660)`
  to `(306, 400, 886, 660)`. [Drag evidence](evidence/drag/results.txt)
- `os/tests/indicator-harness/run.sh frame .work/373b-small/frame` returned 0 with
  `PASS group 1` through `PASS group 8`. A pointer-locked window logged `CLOSE` and
  exited 0. [Frame results](evidence/frame/results.txt) · [Double-click maximize](evidence/frame/03-maximize-double-click.png) · [Title menu](evidence/frame/04-title-menu.png)
- The package 311 pointer-lock probe ran `bash /probe/in-container.sh /opt/harness/rpm/labwc-*.rpm /probe`
  in the verified clients image with its redundant DNF install omitted. It printed `RESULT layer PASSED` and `RESULT window PASSED`,
  both exit 0. Each saw 20 relative events totaling (200, 100), zero absolute moves while
  locked, a working hinted unlock and confinement at the expected edge.
  [Probe output](evidence/pointer-lock.txt)
- `os/input-portal/dev/container.sh build .work/373b-small/backend` with two Cargo jobs
  printed `105 passed; 0 failed` and produced the pinned backend, SHA-256
  `81bdc5c1abd1e97e1a02c1ec4edd4c37745c022e6670abce1d332508452b0fda`.
  [Build output](evidence/input-portal-build.txt)
- The package 321 capture replay ran the `run .work/373b-small/backend .work/373b-small/capture`
  mode of `os/input-portal/harness/run.sh` in the verified clients image. The scratch driver
  omitted the name-based clipboard cleanup and let
  the disposable container end its own children. It printed `SUMMARY 137 passed, 0 failed, exit 0`,
  including all 28 test10 shortcut checks. The output-cycle diagnostic repeated package 321's
  known wlroots `head_send_state` assertion on re-enable with a listener. The harness counts
  that diagnostic separately from the capture checks. [Capture evidence](evidence/capture/results.txt)

The following commands ran from the repo root, one module at a time.

| `python3 -B -m unittest discover -s os/tests -p` | Observed |
|---|---|
| `test_labwc_stage.py` | `Ran 147 tests in 17.341s`, `OK` |
| `test_aresos_labwc_rc.py` | `Ran 5 tests in 0.007s`, `OK` |
| `test_input_portal_layers.py` | `Ran 6 tests in 0.265s`, `OK` |
| `test_checkout_sources.py` | `Ran 10 tests in 1.065s`, `OK` |
| `test_release29.py` | `Ran 46 tests in 97.154s`, `OK` |
| `test_shell_assertions.py` | `Ran 10 tests in 3.429s`, `OK` |
| `test_aresos_desktop.py -k ImageBuildTest` | `Ran 5 tests in 0.068s`, `OK` |

The checkout binding check found 18 pending bound files and zero removals. The first
scratch pointer-lock wrapper exited 2 with `UNUSABLE test tools did not install` from a
leftover DNF continuation. The first comparison wrapper exited 127 on its stale gate path.
Both wrappers were corrected and rerun.

All containers ran rootless, one at a time and with `nice`. The lowest available
memory recorded before a container was 10,042 MiB. Cleanup removed the six images
tagged for this run and recovered the starting image inventory. The existing
`311e` and `321c` image IDs matched their starting values.
`find .work -type f -size +500M` printed no paths.

## Checks that fail without the patch

The control ran the full `run.sh drag` replay with the same test clients, tools, driver
and config. It downgraded only the labwc RPM to the cached aresos2 build and verified that
RPM against its original lock. It returned 1 with 32 PASS lines (31 gestures and
the private-bus check), 36 expected failures and 25 isolation passes.

- All 15 quick click-then-drag cases maximized on the 150, 250 or 340 ms press.
- All four deliberate double-click checks caught maximize and restore on the press.
- All nine threshold, multi-button, close and takeover regressions in group 8 caught the
  early action. The right- and middle-click preservation check passed on both RPMs.
- All eight custom binding checks in group 9 caught an early action. The early maximize
  covers the destination window in the cross-window control.
- The ordinary drags, slow second presses, edge checks, maximized-window drags and window
  placement checks passed. [Unpatched evidence](evidence/control/results.txt)

The targeted scratch build skipped motion cancellation for the middle button and kept
the release checks. Its installed binaries were checked against a separate lock from
its measured hashes. Group 9 returned 1 with seven passes and one failure. The 6 px
out-and-back gesture incorrectly maximized on release. The straight 6 px move still
canceled on release, so the failure specifically demonstrates cancellation during the
press. [Mutation evidence](evidence/mutation/results.txt)

## Lifetime and input modes

- A view that unmaps goes through `view_impl_unmap` and `view_update_visibility`
  (`src/view-impl-common.c:45`, `src/view.c:2373`). Hiding it cancels its interactive
  grab, clearing `grabbed_view` (`src/interactive.c:344`). The waiting context has its own
  destroy listeners, and a release requires the same target and the original grab view.
  The close replay exercised compositor survival and the underlying window's exact rectangle.
  Unmap uses the same ordinary press and release routing throughout.
- With overlapping presses, both title tests kept the original rectangle and completed a
  fresh drag. In the client chord, wlroots resets its held-button list on pointer focus
  change and drops a release absent from that list
  (`types/seat/wlr_seat_pointer.c:439`, `:471`). The trace shows pointer leave, no button
  event on the other client, both rectangles intact and a full click pair on each client
  afterwards.
- In the 0.9.6 source with 0001 and 0002, the pointer constraint check in
  `src/input/cursor.c:900` filters motion. The button path in `src/input/cursor.c:1343`
  still reaches mousebindings with a locked pointer. Likewise, `src/desktop.c:319` treats
  a session-lock surface as a Client context. The deferred action checks both locks as
  well as ordinary input mode, the active pointer grab and capture-layer binding inhibition.
  Capture can also cancel the waiting click when the layer's map updates cursor focus.

## Not verified

- Physical mouse or touchpad feel, a real VT change, device hot-unplug and XWayland. The
  harness used private Wayland and D-Bus sockets, virtual input and a headless compositor.
- A client unmapping and remapping its live toplevel within one press was checked by source
  review. The headless replay exercised actual window destruction.
- The full AresOS image and a booted release 30.

## JUDGMENT-CALL

- Kept the draft's five logical pixels per axis measured from the second press. A radial
  threshold would tighten diagonal tolerance. Changing the allowance later takes a
  threshold edit, pin renewal and a geometry replay.
- Kept the original press-time modifiers and target and applied the threshold-crossing
  motion at the original anchor. Comparing only the two press positions would still miss
  the same-point drag. Deferring the action delays feedback by the length of the second hold.
- Used ordinary labwc behavior once the move starts or a second button takes over. Preserving
  a private grab across those cases would expand the patch into ordinary press and release
  routing and require wider regression coverage.

## PLAN-GAP

The compositor has one shared ordinary press context and upstream input modes can change
between pointer events. This version checks current mode at release and during pending
motion. An override or console switch that starts and ends between input events has no
general cancellation listener. Config reload and capture map are observed through existing
cursor functions. A window whose title bar is drawn by the app implements its own double-click.

## Open questions

- Does the owner prefer the five-pixel allowance on the touchpad in release 30?
- Independent review and hosted checks are pending. No workflow was dispatched.
