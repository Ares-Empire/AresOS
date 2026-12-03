# 373b — A drag right after a click moves the window

## Done

- `os/labwc/0003-drag-after-click.patch`, against labwc 0.9.6 with 0001 and 0002 applied: 64 lines added and 3
  removed, all in `src/input/cursor.c`. The patch file is 185 lines with its header and diff context.
- Labwc's own press timer still decides what is a second click. On that press the patch saves the target (with
  labwc's destroy listeners) and the position. The double-click's actions run when the button is released, in the
  same place and with the same checks as labwc's Click bindings, if the pointer is still on the same part of the
  same window. Motion of more than five logical pixels on either axis ends the double-click for good, and from then
  on the press is an ordinary one: its Drag binding starts with the next motion event that labwc handles.
- New pins for `labwc-0.9.6-1.fc44.aresos3.x86_64`: the patch hash and the two `labwc` hashes. The `labnag` hashes
  are the same as in the first version of the patch. The shipped config and the release records keep their values.
- The drag mode of the indicator harness has 78 gestures: nine came in fix round 1 and two in fix round 2.
- The VM pass waits until the game's PID has become Java before it checks it (`os/ci/overlay/checks.py`).

## Fix round 2 (`FIXES-2.md`)

Claude Opus 5.5 made this round. The patch grew from 59 to 64 added lines: the reviewer's two conditions in
`process_release_mousebinding` and nothing else. The resulting `cursor.c` is byte-identical to the one the reviewer
tested. Both faults came with the patch (the aresos2 control passes both new checks), and both need bindings that AresOS
doesn't ship.

1. **Review 2, finding 1: fixed.** When a double-click's action takes the window's frame away, the other bindings of that
   release no longer run. Before, the next one used the freed button.
   - The check: `Iconify/Extra/DoubleClick = SetDecorations none` with `Iconify/Extra/Release = ShowMenu`.
   - With the patch of `ec5933b2` labwc is gone after the release **on a normal build too**, not only with
     AddressSanitizer. The sanitizer build names the reviewer's place: `wlr_scene_node_coords`, called from `show_menu`.
   - With the new patch the frame goes away, no menu opens and labwc goes on.
2. **Review 2, finding 2: fixed.** A release over something labwc has no type for no longer counts as the second half of a
   double-click.
   - The check: the pressed window follows a switch to the other desktop and closes behind the desktop popup, and the
     button is released over the popup.
   - With the patch of `ec5933b2` the window that got the focus is maximized. With the new one it keeps its rectangle.
3. **Review 2, finding 3** is under "Known limits", and the two sentences the reviewer called wrong are corrected (in
   "Known limits" and "Lifetime and input modes").
4. **New pins, runs and evidence** are for this patch and are below. Each new condition was also taken out alone: without
   the first only the popup check fails, without the second only the frame check
   ([the differences and results](evidence/mutations.txt)). The twelve builds of fix round 1 ran again with the two
   conditions in them, and each still fails the check it failed before.

## Fix round 1 (`FIXES-1.md`)

This section describes the patch of commit `ec5933b2`.

Codex (gpt-6.2-sol) began this round and was cut off; Claude Opus 5.5 checked what it left and finished it.

**The patch was 59 added lines after this round. Before it was 115.** Most of that is one change of place, not only
deletions: the actions ran in `cursor_finish_button_release`, after labwc's release handling, and so the patch had to repeat
that handling's checks. They now run in `process_release_mousebinding`, next to Click. Labwc returns before it gets
there when a menu, the window switcher, a move or the capture layer has the input, or when the button was pressed on
another surface. `double_click_allowed`, `keep_drag`, the second pass over the bindings and the saved modifiers are
gone. Review 1 read the old shape; review 2 read this one.

1. **Finding 1, the freed node: fixed.** The target is saved before the loop over the bindings. With the old patch,
   the new check for this sequence ends in AddressSanitizer's `heap-use-after-free` in `cursor_context_save`; with
   the new one the whole drag mode passes without a sanitizer report. A press that no double-click binding takes
   keeps the target only until its release, which clears it in every case. A separate clear after the loop is not
   there, because nothing could make a check for it fail.
2. **Finding 2, the pointer lock: fixed.** The two lines are gone. A window with a persistent lock maximizes on a
   double-click on its title bar, and a click, press and drag moves it by exactly the drag. Both checks fail with the
   old patch.
3. **The clear in `cursor_finish` and the recursive call are gone.** No gesture from the brief fails without the
   recursion. Two checks used a single motion event and now use two: 6 px and then 1 px more (the window moves by
   7 px), and 6 px and then 2 px for the drag that a middle button interrupts. A press that moves 6 px in one single
   event and is then released moves nothing, as in every labwc drag.
4. **What is left, and the check that fails when only that part is taken out** (each was built and run;
   [the differences and results](evidence/mutations.txt)):

   | Part | Check that fails without it |
   |---|---|
   | Motion ends the double-click | 6 px then 1 px, 6 px without a Drag binding, 6 px down and back, and two more |
   | Its limit in x, its limit in y | 6 px sideways; 6 px down and back |
   | The Drag binding waits meanwhile | 4 px is still a double-click |
   | A second press counts for Drag | All four checks in these groups that click, press and drag, the border's too |
   | A new press ends it | Middle pressed and held while left waits |
   | Every release ends it | Two pointers press the same button: the action would run twice |
   | A reload ends it | Reload while a double-click on a client waits |
   | The capture layer ends it (the hook in `cursor_update_focus`) | The capture layer comes and goes while left waits |
   | The release is of the same button | A middle button held since before has its own double-click binding |
   | The release is on the same part | 4 px from the title bar into the client, with a binding for All |
   | The release is on the same window | Another window opens under the pointer |

   What was taken out:
   - **The mode condition.** Labwc's release handling has it. One check that could fail was missing, because the
     window switcher has a return of its own and the old menu check ends with the right press. It is there now: a key
     opens the window menu and the release closes it. It fails on the old patch without its condition. The shipped
     config has no such key.
   - **The session lock.** Labwc covers the screen 100 ms after a lock, and from then on the pointer is on no window.
     In those 100 ms the release still maximizes the window that was pressed before the lock. Observed: released 0 ms
     after the lock it maximized, 200 ms after it did not. From the source, labwc's Click bindings run then too. This
     is a sequence that does reach the condition, so `FIXES-1.md` would also allow keeping it with a check; I left it
     out because nothing is harmed and AresOS sets up no session lock today.
   - **The pointer grab.** A press on a title bar ends an app's popup grab before any binding runs, so only a popup
     that opens during the held second press could matter. Its window would then be maximized, which is what the
     double-click asked for. This is from the source; the test client has no popups.
   - **The comparison with the grabbed window.** The only difference I saw: a window that is unmapped and mapped again
     during the press now maximizes on the release. No other window is touched.
5. **The reviewer's two sequences are checks in the drag mode**: group 8 for the lock, group 9 for the frame that goes
   away (`Border/Left/Press = ToggleDecorations`). The normal run checks what happens on the screen and that labwc
   lives. **For the frame that goes away this is not enough to catch finding 1 again:** the old patch passes that check on
   a normal build, where nothing visible goes wrong. Only the sanitizer build fails there. Its
   recipe and output are in [asan.txt](evidence/asan.txt).
6. **The runs on the final build** are below. Findings 4 and 5 and the known limits have their own sections.
7. **The early check in the VM pass.** `desktop_jvm` waits up to 10 s until `/proc/<pid>/exe` is the lock's Java, and
   only then checks the scope, the memory limit and the environment, unchanged. If the PID never becomes Java, the
   failure names the program it found; if the process is gone, it fails at once. Both sides of the comparison still go
   through `os.path.realpath`, as before (Codex's version had dropped it on one side; the kernel's path has no links
   in it, so on this laptop the two never differed for any process outside a container). The unit test covers Java at
   once, `systemd-run` first, never Java, gone at once, gone while waiting, and one real process.
   - `guardian.py` (line 250) can't be early. It waits for `lifecycle` first, and the supervisor sets that only for a
     `lifecycle_hello` whose sender has the game's own PID (`os/config/usr/libexec/aresos-desktop`, line 3447).
     `systemd-run` never sends one, so by then the program is Java. It is unchanged.
   - Neither file is bound, so `pending-rebind.json` has no row for them: the check refuses a row for an unbound file
     ("Waiting path is not bound"), and `test_checkout_sources` passes as it is.
   - Not shown: that this was the cause in hosted run 47037883480. Only a hosted run can.

## Behaviour that changes beyond the title bar (review 1, finding 4)

A quick second press now also starts drags where there is no double-click binding. Click, press and drag on a window
border resizes the window, and with Super held it moves the window. Before, neither did anything. `FIXES-0.md` asked
for it, and the border has a check.

For a double-click binding on a window's content (`Client`; AresOS ships none) the action now runs just before the
app gets the second release, as with labwc's Click bindings. If the action takes the window away from under the
pointer, the app gets a pointer leave instead of that release.

## What the checks prove (review 1, finding 5)

The control run with aresos2 fails 45 of 78 gestures: 44 because labwc acts on the press there, and the border because
the second press does nothing. It does not show that each way to end a double-click works. The table above does.

## Known limits

With the shipped config none of them crashes labwc or leaves a button stuck, and no double-click acts on a window other
than the one that was pressed. A drag can, in the first one.

- **The pressed window closes while the button is held, and the pointer moves on: the window underneath is dragged**
  (review 2, finding 3; shipped config). Labwc already does this on an ordinary first press, with and without the patch.
  With the patch a quick second press does it too.
- **Labwc's own crash with a `Click` binding:** if it takes the frame away and a `Release` binding on the same button then
  opens the window menu there, labwc uses the freed button, with and without the patch (the reviewer saw it on both).
  The patch stops this only for double-clicks. AresOS ships no such bindings.
- **Something that begins and ends during the held second press, without motion past 5 px, is not noticed:** a session
  lock or the window being unmapped and mapped again (both seen), and, from the source, a menu opened by a key and
  closed with Esc, or the window switcher. The release then still maximizes the pressed window. The capture layer and
  a reload are noticed.
- **A title text that changes its width during the press can cancel the double-click** (the reviewer, from the source).
- **Two buttons at once:** the press or the release of any other button ends the waiting double-click.

## Checks changed by FIXES-0

- Both group 8 middle-button overlap cases check that the new press cancels the waiting left double-click, regardless
  of release order. They also check a fresh drag.
- The group 8 converted-drag case starts the move before the middle press and checks that the middle release ends it
  at the (8, 8) offset, the ordinary labwc move behavior. It also checks a fresh drag.
- The group 9 cross-window chord checks pointer leave on the original client and no spurious release on the
  destination. It checks both rectangles and a fresh complete click pair on each window. Labwc's ordinary implicit
  press handling takes effect here. The three single-button Client, Frame and All checks still require exact delivery.

## Gestures

Times are press-to-press. Rectangles are complete client boxes in logical output coordinates.
The before column describes the `aresos2` control under the same settings. The after column
describes the final `aresos3` build. The two drag logs record the individual gestures and rectangles.

| Gesture | Before | After |
|---|---|---|
| One held title press and drag, focused or unfocused Terminal | Focuses and moves by the drag | Focuses and moves by the drag |
| Click, then press at 150, 250 or 340 ms at the same spot | Maximizes on the second press | Moves by exactly 160 × 90 px, remains floating |
| Same timings with the second press 100 px further along the empty bar | Maximizes on the second press | Moves by exactly 160 × 90 px, remains floating |
| Same timings on a window behind another, both grip positions | Maximizes on the second press | Raises and moves by exactly 160 × 90 px |
| Second press at 400 or 450 ms, or from title text to blank bar at 250 ms | Moves by the drag | Moves by the drag |
| Double-click at 150, 200, 250 or 300 ms | Maximizes and restores the exact geometry on press | Maximizes and restores the exact geometry on release |
| Second left press slips 4 px on title | Maximizes on press | Holds the original rectangle until release, then maximizes |
| Second left press moves 6 px, then 1 px more | Maximizes on press | Translates precisely 7 px and stays floating |
| No Drag binding, second middle press moves 4 px on same part | Maximizes on press | Maximizes on release |
| No Drag binding, 6 px away, including a return to the press point | Maximizes on press | Remains floating |
| Release 4 px away across the client/title boundary, with a binding for both | Maximizes on press | Remains floating |
| Middle pressed while left waits, then released before or after left | Left already maximized on press | The new press cancels the waiting action. A fresh drag works |
| Middle pressed and released after the converted left drag starts | Left already maximized on press | Middle release ends the move at 8 × 8 px. A fresh drag works |
| Pressed window closes over an underlying window | Pressed window maximizes before closing | Stays floating until closed. The underlying window retains its exact rectangle |
| Another window opens under the pointer before the release | The pressed window has already maximized | Both windows keep their exact rectangles |
| Two pointers press the same button on the title bar | Maximizes on the second press | Maximizes on the first release, once |
| Menu by a right press, capture or config reload starts and ends while left is waiting | Window has already maximized | The waiting action is discarded |
| Menu opened by a key while left is waiting, closed by the release | Window has already maximized | The release only closes the menu |
| Config reload while a double-click on a client is waiting | Window has already maximized | The waiting action is discarded |
| Double-click, or click, press and drag, on the title bar of a window with a persistent pointer lock | Maximizes on press | Maximizes on release; moves by exactly 160 × 90 px |
| Click, then press and drag on the window border | Nothing | Resizes by exactly the drag |
| A Press binding takes the frame away that a double-click was on | Acts on press | Nothing runs on the release, and labwc goes on |
| A double-click takes the frame away, and a Release binding on the same button opens a menu | Frame goes on press, no menu on release | Frame goes on release, no menu, and labwc goes on |
| Pressed window closes behind the desktop popup, release over the popup | The window that gets the focus keeps its rectangle | The same |
| Double-click over a client with a Client binding | Action on press | Client sees both press/release pairs. Action runs on the second release |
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

The Fedora source RPM SHA-256 was `75626824211cda457d292b914f1e80a79c300dc3bf234317edb1c302022058de`. The patch
applies with `git apply`, compiles without a warning in `cursor.c`, and labwc's own `checkpatch.pl` finds only the
missing sign-off. The numbers below are from fix round 2, on the committed patch, where nothing else is said.

Builds a and b ran `podman --cgroup-manager=cgroupfs build --no-cache --layers=false --jobs=1 --pull=never
--network=none --target labwc --format=oci`. The scratch Containerfile used the checkout's digest-pinned Fedora
`labwc` stage and its install and build commands, and took the locked source RPM and the signed build RPMs from
`localhost/aresos-labwc:321c` in place of the Bazzite stage that fetches them. Both printed the same four hashes and
exited 1 with `LABWC_REFUSED` against the previous pins. A third clean build accepted the renewed lock and printed
`LABWC_BUILT labwc-0.9.6-1.fc44.aresos3.x86_64` and RPM SHA-256
`9db656df201ce53e7160f9b408487ffc5b6f9665f278100e78001ce064a595c0`. [Build receipts](evidence/pins.txt)

| File | Normalized SHA-256 | Loaded SHA-256 |
|---|---|---|
| `/usr/bin/labwc` | `83036a097ce07f776fed82bcc1e637cb92940aae7e2937dc3b2e0dbe3bc8e0dd` | `31954649d3143f0604de84c7308bcf506bc396a19a7ed70411c0ea05c69ce804` |
| `/usr/bin/labnag` | `a8c18c6edcaa732af984c715a4938181cb90051b8230f652f7842030c925ef86` | `346cd84b192a84da8f53ae1b12c99cb116fc82b3f2556d498c2f51918a7d23e9` |

Compared with the aresos2 RPM, the file lists have the same 64 paths after normalizing build-ID paths. `labnag` has the
new release in Fedora's `.note.package` metadata; its code is byte-identical, and the other differing sections are
`.note.gnu.build-id`, `.gnu_debuglink` and `.gnu_debugdata`. [RPM comparison](evidence/rpm-comparison.txt)

- `os/tests/indicator-harness/run.sh drag`: exit 0, all 78 gestures and 25 isolation checks pass. After a 340 ms second
  press the unfocused Terminal stayed floating and moved from `(615, 320, 1304, 800)` to `(775, 410, 1464, 890)`.
  [Drag evidence](evidence/drag/results.txt)
- `os/tests/indicator-harness/run.sh frame`: exit 0, `PASS group 1` through `PASS group 8`.
  [Frame results](evidence/frame/results.txt) · [Double-click maximize](evidence/frame/03-maximize-double-click.png) ·
  [Title menu](evidence/frame/04-title-menu.png)
- The package 311 pointer-lock probe, in the clients image with its own DNF install left out: `RESULT layer PASSED` and
  `RESULT window PASSED`, both exit 0. [Probe output](evidence/pointer-lock.txt)
- The package 321 capture replay (`os/input-portal/harness/run.sh run`, driver without its name-based clipboard
  cleanup): `SUMMARY 137 passed, 0 failed, exit 0`. It used the backend that was built for the previous evidence from
  the same source, SHA-256 `81bdc5c1abd1e97e1a02c1ec4edd4c37745c022e6670abce1d332508452b0fda`
  ([its build output](evidence/input-portal-build.txt)). The output-cycle diagnostic repeats package 321's known wlroots
  `head_send_state` assertion, which the harness counts separately. [Capture evidence](evidence/capture/results.txt)
- A labwc with AddressSanitizer and UndefinedBehaviorSanitizer (labwc only, not wlroots). [Output](evidence/asan.txt)
  - The committed patch, the whole drag mode, with the sequences of both reviews in it: 78 pass, no report.
  - The patch of `ec5933b2`, groups 8 and 9: both new checks fail, the frame check with the fault in
    `wlr_scene_node_coords`.
  - From fix round 1, not run again on the committed patch:
    - The patch of `ec5933b2` with review 1's scripts: its extra gestures on the shipped config, its double-click actions
      that close, kill and undecorate the window, SIGTERM while a double-click waits, and random input (6 seeds of 40 s,
      343,051 operations, 9,717 windows). No report, no unpaired button event at a client. Two of its 24 gestures fail its
      script's expectation: the window that is unmapped and mapped again is maximized (known limits).
    - The patch of `ec5933b2`, SIGTERM with the capture layer up, with the button held and with the layer's output
      switched off: exit 0, no report.
    - The patch that review 1 read, groups 8 and 9: `heap-use-after-free` in `cursor_context_save` at review 1's finding 1,
      and both pointer-lock checks fail.

The following commands ran from the repo root, one module at a time.

| `python3 -B -m unittest discover -s os/tests -p` | Observed |
|---|---|
| `test_labwc_stage.py` | `Ran 147 tests`, `OK` |
| `test_aresos_labwc_rc.py` | `Ran 5 tests`, `OK` |
| `test_input_portal_layers.py` | `Ran 6 tests`, `OK` |
| `test_checkout_sources.py` | `Ran 10 tests`, `OK` |
| `test_release29.py` | `Ran 46 tests`, `OK`, on the committed image sources |
| `test_aresos_desktop.py -k DesktopJvmCheckTest` | `Ran 1 test`, `OK` |

All containers ran rootless, one at a time and with `nice`. The lowest available memory recorded before a container was
10,806 MiB. The four images tagged for these runs are removed, the `311e` and `321c` images are still there, and `.work/`
holds no file over 100 MB.

## Checks that fail without the patch

The control ran the whole drag mode with the same clients, tools, driver and config, and only the labwc RPM downgraded
to the cached aresos2 build, verified against its own lock. It returned 1 with 33 passes and 45 expected failures.
[Unpatched evidence](evidence/control/results.txt)

- All 15 quick click-then-drag cases maximized on the 150, 250 or 340 ms press, and all four deliberate double-clicks
  acted on the press.
- 14 of the 15 checks in group 8 and 12 of the 14 in group 9 failed. The right- and middle-click check passed on both, and
  so did the two checks of fix round 2, because the patch had caused those faults.
- The ordinary drags, slow second presses, edge checks, maximized-window drags and window placement checks passed.

The parts of the patch, one by one, are in the table under "Fix round 1".

## Lifetime and input modes

- The saved target has labwc's own listeners for its node, surface and window. When one of them goes away the target is
  cleared to no type and no window. A release over something without a type would match that, so the patch refuses it
  (fix round 2). The replays close the pressed window over another one, take its frame
  away, and reload the config, which rebuilds the frame.
- With overlapping presses, both title tests kept the original rectangle and completed a fresh drag. In the client
  chord, wlroots resets its held-button list on pointer focus change and drops a release absent from that list
  (`types/seat/wlr_seat_pointer.c:439`, `:471`). The trace shows pointer leave, no button event on the other client,
  both rectangles intact and a full click pair on each client afterwards.
- A locked pointer filters motion only (`cursor_locked` in `src/input/cursor.c`). Button events reach the bindings with
  or without the patch, and no shipped double-click binding is on a window's content.

## Not verified

- Physical mouse or touchpad feel, a real VT change, device hot-unplug, XWayland, and touch or tablet input. The harness
  used private Wayland and D-Bus sockets, virtual input and a headless compositor.
- A popup grab that begins during the held second press, and a title text that changes its width then.
- The new wait in the VM pass on a slow runner, and whether it was the cause in run 47037883480.
- The full AresOS image and a booted release 30. Hosted checks: none was started by these rounds.

## JUDGMENT-CALL

- Kept the draft's five logical pixels per axis measured from the second press. A radial threshold would tighten
  diagonal tolerance. Changing the allowance later takes a threshold edit, pin renewal and a geometry replay.
- The actions run in labwc's release handling like Click bindings, with the modifiers held at the release. The previous
  shape ran them after it, with the modifiers of the press. That gave an app its release before the action, at the
  price of repeating labwc's checks, for bindings that AresOS does not ship.
- Used ordinary labwc behavior once the move starts or a second button takes over. Preserving a private grab across
  those cases would expand the patch into ordinary press and release routing and require wider regression coverage.

## PLAN-GAP

None left. A window whose title bar is drawn by the app implements its own double-click.

## Open questions

- Does the owner prefer the five-pixel allowance on the touchpad in release 30?
- Reviewer 2's confirmation of the final patch and the hosted checks are pending. `pending-rebind.json` still conflicts with main
  (review 1, finding 3); the lead merges main after package 368d.
