# 373: dragging a window by its title bar doesn't maximize it by accident

## Done

**The cause.** Clicking a title bar and then pressing it again to drag, within half a second, is a double-click to labwc. It
maximizes the window on that second press, and the drag then moves nothing. One press never maximizes. That matches what the
owner said about the Terminal: it went big at the press, not at the release. They haven't said whether they clicked the bar
just before.

- `os/config/usr/share/aresos/labwc/rc.xml`:
  - `doubleClickTime` is 350 ms (labwc's default is 500). A press 350 ms or more after a click now drags the window.
  - The outer snapping range is 2 px (default 10). A title bar that touches the top of the screen can now be moved sideways.
- `os/ci/image-checks.sh` and `os/tests/test_aresos_labwc_rc.py` pin both settings. The binding table's pending list has the
  new `rc.xml` and `image-checks.sh`.
- `os/tests/indicator-harness/run.sh drag` is the new test (`title_drag.py`). It starts the real Terminal (foot with the argv
  of `terminal.json`, app id `aresos.terminal`, which the `foot` window rule doesn't match) above a stand-in home. The other
  windows are the test client with the same app id. It records the window's state and rectangle after every event.

**Not solved by settings:** a second press within 350 ms still maximizes. See PLAN-GAP 1.

## What each case does

`evidence/today/results.txt` is the untouched `rc.xml`, `evidence/fixed/results.txt` the new one. Both give every state and
rectangle. Times are from the first press to the second.

| Case | Today | With the fix |
|---|---|---|
| a. One press, hold and drag, unfocused Terminal | floating, moves | the same |
| b. The same, focused Terminal | floating, moves | the same |
| c. Click an unfocused Terminal's bar, then press and hold | 250, 400 and 450 ms: **maximized at the second press**, (615, 320, 1304, 800) to (0, 40, 1920, 1080) | 400 and 450 ms: moves by the drag. 250 ms: still maximized |
| 1. Second press at the same point | as c | as c |
| 2. Second press 100 px further, both on the empty bar | as c | as c |
| 2. First press on the title's text, second on the empty bar | 250 ms: floating, moves | the same |
| 3. Cases 1 and 2 on a window behind another | as c | as c |
| 4. Title bar at the top of the screen, held at y 3 or 9, 160 px sideways | moves, then **maximized at the release** | floating, moves |
| 4. The same place, a click that slips 1 px | **maximized at the release** | floating |
| 5. From there to the middle of the screen | floating, moves | the same |
| 6. A maximized window dragged 15 px / 25, 100, 160 px | stays / comes loose | the same |
| 7. Where a window opens that no rule names | centred, a second one a step lower. The Terminal's bar is at y 280 to 320. Only a window as big as the screen touches the top (y 2 to 42) | the same |

So cases 1 to 4 maximize by accident, and 5 to 7 don't. The top edge can't be what happened to the Terminal where it opens.

**What must stay, and does:** double-clicks of 150, 200, 250 and 300 ms maximize and restore the exact rectangle. A drag
pushed against the top maximizes. The left, right and bottom edges still give half the screen.

## What it costs

- A double-click slower than 350 ms from press to press no longer maximizes. Nothing else happens then, and the maximize
  button and the drag to the top still work.
- A drag snaps at the left, right and bottom only when the pointer is pushed against the edge. 10 px away was enough before.
  labwc has one range for all outer edges. The edge between two screens keeps its 10 px.

## Verified

- `LABWC_IMAGE=localhost/aresos-labwc:321c HARNESS_IMAGE_TAG=373 os/tests/indicator-harness/run.sh image`: built. The
  harness's labwc matches `os/labwc/labwc.lock.json`.
- `run.sh drag` on today's `rc.xml`: 14 checks fail, all in cases c and 1 to 4. The two full runs of these cases gave the same
  verdicts. With the fix: 38 PASS lines, exit 0.
- `run.sh frame` with the fix: all 8 groups pass, exit 0 (`evidence/fixed/frame-results.txt`).
- `python3 -B -m unittest discover -s os/tests -p <module>`, one at a time: `test_aresos_labwc_rc.py` 3 OK,
  `test_everyday_account.py` 37 OK, `test_aresos_shell_guardian.py` 30 OK, `test_release29.py` 46 OK,
  `test_checkout_sources.py` 10 OK. From `test_aresos_desktop.py` 16 tests OK, among them those that read `rc.xml`.
- The `rc.xml` assertions of `image-checks.sh`, run against the checkout's file: pass.

## Not verified

- The owner's own session, mouse and touchpad. Every press came from a virtual pointer in a private headless labwc. How long
  the owner takes between a click and the press to drag is not known, so whether 350 ms is enough for them is open.
- The laptop itself runs `aresos1` of labwc 0.9.6, and the harness the lock's `aresos2`. They differ by patch 0002 (key
  bindings during a Deskflow capture).
- Apps that draw their own title bar. They count double-clicks themselves.
- The image. The hosted regressions were started on the final commit; an image build was not.

## JUDGMENT-CALL

- **350 ms.** 300 would catch more click-then-drag presses, but a normal double-click can take 300. 400 or more leaves more
  accidents. Changing it later is one number in `rc.xml` and its two pins.
- **2 px for every outer edge.** By the source, 1 px misses the right and bottom edge when the pointer stands on the last
  whole pixel (not run). At 2 the title bar of a window at the top starts just below the range, because the window's own
  2 px border is above it.

## PLAN-GAP

1. **A quick click and press needs a change in labwc.** `proposed-labwc.patch` is what I would propose, one file against 0.9.6:
   - **What it does:** the double-click's action waits for the release. If the pointer moves more than 5 px with the button
     down, it is a drag instead.
   - **Why not only a distance check in `is_double_click`:** that is smaller (about 6 lines), but a click and then a press at
     the same point stays a double-click, and that is the likely way to raise a window and then drag it.
   - **Tried in scratch only:** built with our two patches in the 321c image, then the drag mode with every second press
     expected to drag. All passed, with `doubleClickTime` at 350 and at 500. A second press that slips 4 px still maximizes.
     The frame mode was not run on it.
   - **What it costs:** a third locked patch, a new labwc build with new pins in `labwc.lock.json`, and a fresh review of code
     every click goes through. Maximizing by double-click then happens when the button comes up, not when it goes down.
   - **Upstream:** their current code has the same check as 0.9.6. They fixed a related case (labwc issue 1657, the first
     click inside the app). A maintainer there lowers `doubleClickTime` to 200 and says a better solution would be ideal.
     Issue 2687 (a click that slips becomes a drag) is open, with a 1 px snapping range suggested as the way around it.
2. **The brief's 150 px is not for a maximized window.** `unMaximizeThreshold` counts only for a window maximized in one
   direction. A full-size one comes loose after `unSnapThreshold`, 20 px: 15 px held it and 25 px freed it. That doesn't look
   like "it won't let me drag", so nothing changed there.
3. **labwc does look at where the second press lands, a little.** The title's text and the empty bar are two places to it.
4. **The frame mode was broken on main.** It compared with the merge base, which has been the new theme since package 329
   merged, and its groups 5 and 6 failed. It names the commit before 329 now.
5. **The harness's default labwc image (`311e`) is older than the lock.** The README says which one to pass.

## Open questions

- For the lead: is the labwc patch worth a package now, or after the owner has used the new settings for a while?
- For the owner: did you click the Terminal's bar just before you grabbed it?
