# 373b — A drag right after a click moves the window

## Done

- `os/labwc/0003-drag-after-click.patch` builds after the layer-lock and capture patches. Labwc's
  press-to-press timer still selects a double-click. The binding waits for the second button release
  over the same window and frame part or surface. More than five logical pixels along either axis
  cancels it for the rest of the press, including where there is no drag binding. A matching drag
  starts at the original press coordinates and applies the motion that crossed the threshold.
- The second press has its own saved cursor context. Labwc's scene-node, surface and view destroy
  listeners clear it, and an unmap listener covers a surface that stays alive. The same saved-context
  mechanism tracks the first press. An unrelated button can finish its own binding while the click
  waits. An interactive move that began from the second press is also owned by that button.
- Menu, move/resize and switcher entry share the seat focus override. It cancels the gesture before
  clearing pointer focus. Capture focus, pointer grabs, pointer-lock activation, console activity
  changes and config reload have cancellation points. Button routing keeps the client-facing pair
  together. Frame and All consumption is decided on press, and a forwarded Client release is sent
  before the waiting action can change focus. An implicit client grab survives an unrelated button's
  release. A focus override ends the forwarded second press before sending pointer leave.
- `os/labwc/labwc.lock.json`, the stage, image check and harness defaults now describe
  `labwc-0.9.6-1.fc44.aresos3.x86_64`. Both binary pin methods are unchanged. The shipped
  350 ms setting and 2 px outer snap range keep their values. The XML comment and its pending
  checkout binding now describe the shipped gesture.
- `os/tests/indicator-harness/title_drag.py` tests the geometry and timing with the real Terminal
  and test windows. A custom config adds the no-drag and client-delivery cases. No frozen release
  records or release expectations were changed.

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
| Middle pressed and released while left waits, or still down at left release | Left already maximized on press | Only left release maximizes |
| Middle released while the converted left drag is moving | Left already maximized on press | The drag continues to its exact end rectangle |
| Pressed window closes over an underlying window | Pressed window maximizes before closing | Stays floating until closed. The underlying window retains its exact rectangle |
| Menu, capture or config reload starts and ends while left is waiting | Window has already maximized | The waiting action is discarded |
| Double-click over a client with a Client binding | Action on press | Client sees both press/release pairs. Action follows the second release |
| Double-click over a client with a Frame or All binding | Second click consumed. Action on press | Second click consumed. Action on release |
| Client release over another window after a middle click | Early maximize covers the other window before the release | Original client receives the release. The other receives no button event |
| Right-click title, middle-click empty bar, middle-click maximize control | Window menu, no geometry change, vertical maximize/restore | Window menu, no geometry change, vertical maximize/restore |
| Held drag 160 px sideways at y=3 or 9 | Translates 160 px, stays floating | Translates 160 px, stays floating |
| One held title press slips 1 px at y=3 or 9 | Keeps the original floating rectangle | Keeps the original floating rectangle |
| Held drag from y=3 or 9 into the middle | Translates 250 × 537 px, stays floating | Translates 250 × 537 px, stays floating |
| Push to top, left, right or bottom edge | Maximizes at top and half-tiles at other edges | Maximizes at top and half-tiles at other edges |
| Drop 5 px inside monitor seam or outer left edge | Seam previews and tiles. Outer edge stays floating | Seam previews and tiles. Outer edge stays floating |
| Drag maximized window 15 px, then independent 25, 100 and 160 px trials | 15 holds, the other trials come loose | 15 holds, the other trials come loose |
| Default positions and layout for otherwise unmatched windows | Terminal centred, subsequent window stepped | Terminal centred, subsequent window stepped |

## Verified

The source extracted from Fedora's locked `labwc-0.9.6-1.fc44.src.rpm` matched SHA-256
`75626824211cda457d292b914f1e80a79c300dc3bf234317edb1c302022058de`. The source review
covered cursor, seat, interactive move, visibility/unmap, and wlroots' press/release and grab paths.

Two clean rootless builds ran `podman --cgroup-manager=cgroupfs build --no-cache --layers=false
--jobs=1 --pull=never --network=none --target labwc --format=oci` with separate tags. The scratch
Containerfile used the exact Fedora stage and normal install/build commands from the checkout.
It supplied the cached, locked source and build RPMs from `localhost/aresos-labwc:321c` in place
of running `labwc-inputs` on Bazzite. Installation verified the dependency signatures, and
`stage.py build` verified every input hash and NEVRA and the exact installed build environment.
There was no Bazzite download. Build A printed all four hashes and reported `LABWC_REFUSED`
against the old pins. Build B printed the same four hashes and accepted the manually updated lock.
The exact lines are in [evidence/pins.txt](evidence/pins.txt).

| File | Normalized SHA-256, A and B | Loaded SHA-256, A and B |
|---|---|---|
| `/usr/bin/labwc` | `eddb6be66f6c0d01c5789146359039e812f8cf17165480dc6c7a04dcc48235f9` | `813b24300d255286f13d18304ca4e49a48ccfdb0f72aec9ad59e38b30f726c3e` |
| `/usr/bin/labnag` | `a8c18c6edcaa732af984c715a4938181cb90051b8230f652f7842030c925ef86` | `346cd84b192a84da8f53ae1b12c99cb116fc82b3f2556d498c2f51918a7d23e9` |

`labnag` has the new release in Fedora's embedded `.note.package` metadata. Comparing the two
real RPMs found the same 64 paths after normalizing build-ID paths, and byte-identical `labnag`
code. Its differing sections were `.note.package`, `.note.gnu.build-id`, `.gnu_debuglink` and
`.gnu_debugdata`. The accepting build's raw RPM SHA-256 was
`64d24004bc5d09084403fa8b2bc9ba8a8e219820de5f501b8e749285c3502f30`.
[evidence/rpm-comparison.txt](evidence/rpm-comparison.txt)

The following commands ran from the repo root, one module at a time. Full discovery and
`test_owner_update` were excluded. The first release-29 run saw a dirty checkout and its
source verifier refused it. The same module passed after the image-source commit.

| `python3 -B -m unittest discover -s os/tests -p` | Observed |
|---|---|
| `test_labwc_stage.py` | `Ran 147 tests in 17.788s`, `OK` |
| `test_aresos_labwc_rc.py` | `Ran 5 tests in 0.007s`, `OK` |
| `test_input_portal_layers.py` | `Ran 6 tests in 0.240s`, `OK` |
| `test_checkout_sources.py` | `Ran 10 tests in 1.137s`, `OK` |
| `test_release29.py` | `Ran 46 tests in 99.077s`, `OK` |
| `test_shell_assertions.py` | `Ran 10 tests in 3.436s`, `OK` |
| `test_r29_image.py` | `Ran 10 tests in 0.005s`, `OK` |
| `test_aresos_desktop.py -k ImageBuildTest -k SessionFilesTest` | `Ran 12 tests in 0.077s`, `OK` |

`rebind.py pending` reported `18 bound files differ from the active bindings, 0 removed`.
The title-drag Python parsed, the edited shell scripts passed `bash -n`, and the applied labwc
source diff passed its whitespace check.

All containers ran rootless, sequentially and under `nice`. The lowest available memory
recorded before a container was 9,717 MiB. Cleanup removed the package's tagged images and
four intermediate images. The `321c` and `311e` image IDs were verified afterwards.
`find .work -type f -size +500M` printed no paths.

- `os/tests/indicator-harness/run.sh image` built the 373b clients and indicator images.
  `run.sh frame` returned 0, with `PASS group 1` through `PASS group 8`, including a locked
  window that closed normally. [Results](evidence/frame/results.txt) · [Double-click maximize](evidence/frame/03-maximize-double-click.png) · [Title menu](evidence/frame/04-title-menu.png)
- The package 311 pointer-lock probe ran on the installed 373b harness RPM and tools, with
  its redundant DNF install omitted. It printed `RESULT layer PASSED`, `RESULT window PASSED`
  and exit 0 for each. Both modes saw 20 relative events totaling (200, 100), zero absolute
  moves while locked, a working hinted unlock and confinement at the expected edge.
  [Probe output](evidence/pointer-lock.txt)
- `os/input-portal/dev/container.sh build .work/373b/backend` printed `105 passed; 0 failed`
  and produced the checkout's pinned backend, SHA-256
  `81bdc5c1abd1e97e1a02c1ec4edd4c37745c022e6670abce1d332508452b0fda`.
  [Build output](evidence/input-portal-build.txt)
- `os/input-portal/harness/run.sh run .work/373b/backend .work/373b/capture` used the verified
  373b clients image. A scratch copy omitted the driver’s name-based clipboard cleanup and let
  the disposable container end its own children. The final line was `SUMMARY 137 passed, 0 failed, exit 0`,
  including all 28 test10 shortcut checks. The output-cycle diagnostic repeated package 321’s
  known wlroots `head_send_state` assertion on re-enable with a listener. The harness counts
  that separately from the capture checks. [Capture evidence](evidence/capture/results.txt)
- `os/tests/indicator-harness/run.sh drag .work/373b/drag-final` returned 0 with 68 passes
  and all 25 isolation checks. For example, after a 340 ms second press the unfocused Terminal
  stayed floating and went from `(615, 320, 1304, 800)` to `(775, 410, 1464, 890)`. The 4 px
  slip maximized at release. The single 6 px motion moved `(300, 400, 880, 660)` to
  `(306, 400, 886, 660)`. The initial replay showed a one-pixel absolute-coordinate conversion
  error in the middle-button drag assertion and stale events from a prior client in a reused log.
  Relative motion and a per-gesture log offset fixed those harness readings. [Drag evidence](evidence/drag/results.txt)

## Checks that fail without the patch

The final control ran `run.sh drag` using the same installed test clients, tools, driver and
config as the shipping replay. The only installed RPM changed was labwc, downgraded from the
cached `321c` build and checked against its original lock. An earlier control attempt used
cached clients that lacked the current window flags, so it was discarded. The final control
returned 1 with **32 passes and 36 expected failures**, and passed all 25 isolation checks.

- All 15 quick click-then-drag cases maximized on the 150, 250 or 340 ms press instead of
  following the pointer.
- All four deliberate double-click checks caught the early maximize and restore. Both actions
  still produced the right rectangles in the control, at the press.
- All nine new threshold, multi-button, close and takeover regressions in group 8 caught the
  early action. The right- and middle-click preservation check passed on both RPMs.
- All eight custom binding checks in group 9 caught an early action. The traces also record
  which button events each client received. The early maximize covers the destination window
  in the cross-window control, so that replay alone cannot demonstrate a misrouted release.
- The ordinary drags, slow second presses, edge checks, maximized-window drags and window
  placement checks still passed.

[Unpatched evidence](evidence/control/results.txt)

A targeted scratch build left the action deferred but removed movement cancellation and made
an unrelated release clear the waiting action. Its separate RPM was checked against its own
measured hashes. Replaying only groups 8 and 9 gave exit 1, **15 gesture passes and 3 failures**.
The original left release did nothing after a middle release. With no Drag binding, the 6 px
move and the 6 px out-and-back both incorrectly maximized on release. The other checks in those
groups passed, including the 4 px slip and the release onto a different frame part.
[Mutation evidence](evidence/mutation/results.txt)

## Not verified

- Physical mouse or touchpad feel, a real VT change, device hot-unplug and XWayland. The VT guard
  reads wlroots session activity and invalidates on its activity signal. The headless backend has
  no DRM session. No test used the owner's desktop, sockets or hardware input.
- The full AresOS image and a booted release 30. The hosted checks and the owner's live gesture
  test are still open. No workflow was dispatched.
- Apps that draw their own title bars implement their own double-click behavior.

## Known limits

- Labwc still uses the configured press interval and its existing frame-part distinction between
  text and empty title bar. The five-pixel allowance begins at the second press, so there is no
  spatial limit between the two presses when they land on the same part.
- The pointer is measured in compositor logical coordinates. A motion event that never changes
  the logical cursor position does not consume the allowance. The seat tracks one waiting
  second press at a time.
- A compositor-level cancel ends the waiting action. A wlroots button release has no field that
  identifies a synthetic release emitted during device destruction, so physical hot-unplug is
  separate from a cancelled compositor grab.

## JUDGMENT-CALL

- Kept the draft's five logical pixels on each axis. A radius would change how much diagonal motion
  a double-click can tolerate. Changing this later is a threshold edit, pin renewal and rerun of
  the headless geometry checks.
- Kept normal press actions and selected the double-click binding with the second press's
  modifiers. Comparing only the two press positions would still maximize on a same-point
  click-then-drag. Running the action on release makes deliberate double-click feedback later
  by the length of the second press.
- Reused the current interaction model for frame/client routing and limited the owned move to a
  drag converted from a second press. Making all labwc moves multi-button-aware would change
  behaviors outside this package.

## PLAN-GAP

The compositor uses one shared implicit press context for ordinary buttons. Deferring a binding
there would let another button overwrite the target. An independently saved context plus the
existing client-delivery decision is needed. The seat hooks invalidate the context at transitions
that can start and end between pointer events.

## Open questions

- Does the owner prefer the feel of waiting through five logical pixels on the touchpad in release 30?
- The independent review and hosted checks are pending.
