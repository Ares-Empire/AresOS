# 373: dragging a window by its title bar doesn't maximize it by accident

## Done

**The cause.** Clicking a title bar and then pressing it again to drag, within half a second, is a double-click to labwc. It
maximizes the window on that second press, and the drag then moves nothing. One press never maximizes. That matches what the
owner said about the Terminal: it went big at the press, not at the release. They haven't said whether they clicked the bar
just before.

- `os/config/usr/share/aresos/labwc/rc.xml`:
  - `doubleClickTime` is 350 ms (labwc's default is 500). A press 350 ms or more after a click now drags the window.
  - The outer snapping range is 2 px (default 10). A title bar that touches the top of the screen can now be moved sideways.
- `os/ci/image-checks.sh` and `os/tests/test_aresos_labwc_rc.py` check both settings. The image copies the checkout's `rc.xml`
  byte for byte. The active binding table covers `rc.xml`, whose current hash is in the pending list. `image-checks.sh` is
  outside the active binding table.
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
| Drop 5 px inside the monitor seam | preview, then tiles | the same |
| Drop 5 px inside an outer side edge | preview, then tiles | no preview, stays floating |

So cases 1 to 4 maximize by accident, and 5 to 7 don't. The top edge can't be what happened to the Terminal where it opens.

**What must stay, and does:** double-clicks of 150, 200, 250 and 300 ms maximize and restore the exact rectangle. A drag
pushed against the top maximizes. The left, right and bottom edges still give half the screen.

## What it costs

- A deliberate touchpad double-tap 350 to 499 ms apart now leaves the window floating. The maximize button and drag to the
  top still work. A click followed by a press to drag within 350 ms can still maximize on the second press (373b).
- On a touchpad, lifting with the pointer 5 px short of an outer side can leave the window floating without a preview.
  Labwc uses the 2 px range for both preview and drop at all outer edges. The edge between two screens keeps its 10 px range.

## Verified

- `LABWC_IMAGE=localhost/aresos-labwc:321c HARNESS_IMAGE_TAG=373 os/tests/indicator-harness/run.sh image`: built. The
  harness's labwc matches `os/labwc/labwc.lock.json`.
- The original `run.sh drag` checks gave 14 expected failures on the old `rc.xml` and 38 passes with the fix. Fix round 1
  replaces the saved drag logs with the expanded runs below.
- `run.sh frame` with the fix: all 8 groups pass, exit 0 (`evidence/fixed/frame-results.txt`).
- `python3 -B -m unittest discover -s os/tests -p <module>`, one at a time: `test_aresos_labwc_rc.py` 3 OK,
  `test_everyday_account.py` 37 OK, `test_aresos_shell_guardian.py` 30 OK, `test_release29.py` 46 OK,
  `test_checkout_sources.py` 10 OK. From `test_aresos_desktop.py` 16 tests OK, among them those that read `rc.xml`.
- The `rc.xml` assertions of `image-checks.sh`, run against the checkout's file: pass.

## Fix round 1

- The XML tests reject mixed-case duplicate sections and comments inside the two settings' value nodes. The drag harness
  checks the full translated rectangle and labels 250 ms click-then-drag gestures as known gaps. It checks both the preview
  and drop geometry 5 px inside the monitor seam and 5 px inside an outer side. Each drag run records the staged `rc.xml`
  digest and foot RPM version in `versions.txt`.
- The first harness run sampled the seam before labwc drew the preview. The final runs hold the pointer past the 500 ms
  preview delay before releasing. [Labwc 0.9.6 defaults](https://github.com/labwc/labwc/blob/0.9.6/src/config/rcxml.c#L1423-L1428)
- `python3 -B -m unittest discover -s os/tests -p test_aresos_labwc_rc.py -v` printed `Ran 5 tests in 0.007s` and `OK`.
  `test_rejects_comments_inside_values` and `test_rejects_later_case_insensitive_sections` both printed `ok` after checking
  that malformed copies raise the expected assertion.
- `python3 -B -m unittest discover -s os/tests -p test_checkout_sources.py -k test_every_active_source_binding_replays_checkout_including_crlf -v`
  printed `Ran 1 test in 0.687s` and `OK`. The pending `rc.xml` digest still matches the checkout.
- `LABWC_IMAGE=localhost/aresos-labwc:321c HARNESS_IMAGE_TAG=373-fix-1 os/tests/indicator-harness/run.sh image`
  printed `Successfully tagged localhost/aresos-indicator-harness:373-fix-1`. Build and replay verified that labwc's loaded
  SHA-256 `52cd76e644e8cec4922959648e4096e5fbcc4643b0d8db8d8fa335cee709a402` matches the lock.
- With that image tag, `os/tests/indicator-harness/run.sh drag .work/373-fix-1/verified/fixed` gave 40 passes.
  The same harness, staged under `.work/373-fix-1/old/` with `rc.xml` from `17d7e1c5`, ran `drag .work/373-fix-1/verified/today`
  and gave 25 passes and 15 expected failures. Ten were second presses, four were top-edge releases, and the new outer drop
  failed because it showed the preview and tiled. Both runs printed `foot-1.27.0-1.fc44.x86_64` and passed all 25 isolation checks.

  ```text
  indicator harness: evidence in .work/373-fix-1/verified/fixed, exit 0
  PASS 4 drop 5 px inside the monitor seam shows a preview and tiles
  PASS 4 drop 5 px inside the outer left edge shows no preview and stays floating
  indicator harness: evidence in .work/373-fix-1/verified/today, exit 1
  PASS 4 drop 5 px inside the monitor seam shows a preview and tiles
  FAIL 4 drop 5 px inside the outer left edge shows no preview and stays floating
  ```

- The scratch harness ran `drag .work/373-fix-1/verified/narrow-seam` with `<range inner="2" outer="2" />`. It gave 39
  passes and `FAIL 4 drop 5 px inside the monitor seam shows a preview and tiles`, exit 1. The seam drop stayed floating
  with no preview.
- An in-memory change to the recorded rectangle printed `Translated drag rectangle accepted; a 1 px resize at the same top-left rejected.`
- `bash -n os/tests/indicator-harness/in-container.sh`, Python AST parsing of `title_drag.py`, and `git diff --check` all exited 0.
- The build's lowest sampled available memory was `4497 MiB`. Each replay ran in its own rootless container, one at a time.
  `podman image rm --no-prune` removed only the two `373-fix-1` images. The container inventory matched its starting snapshot.
  `find .work -type f -size +500M` returned no files.
- Frame mode's inputs and assertions were untouched in this round. Its saved eight-group result is from the original run.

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
   - **Before adopting it:** associate the pending action with the original mouse button and a lifetime-tracked target.
     Motion past the limit must cancel the action even when there is no drag binding. Only run a still-pending action when
     its own button is released, so releasing another button cannot clear or fire it.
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

## Hosted runs and merging main (by the lead)

- `46979187909` (`checks_only`) on `37bf062c`, before the fix round: success.
- `46992197540` on `ea040299` was cancelled in favour of the next one.
- `46992909724` (`checks_only`) on `46054ede`, the reviewed code with main merged: success. `Ran 3208 tests in 3135.380s`,
  `OK (skipped=56)`.
- The owner tried snapping on R29 and agreed to both settings on 2026-12-03.
- Main was merged afterwards. Only the notes in `os/manifest/ci/16/pending-rebind.json` conflicted, and both sides' notes are
  kept. Each listed hash matches the checkout, and `test_checkout_sources` and `test_aresos_labwc_rc` pass.
