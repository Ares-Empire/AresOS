# 373 fix round 1

Source: `REVIEW-1.md`. The two settings in `rc.xml` stay as they are (`doubleClickTime` 350, `range outer="2"`). This round
only changes tests, the harness and the report.

1. **The unit test reads `rc.xml` as labwc does** (`os/tests/test_aresos_labwc_rc.py`). It fails if a top-level section
   appears twice (labwc compares names without case, and the later one wins), or if an element that should hold only a value
   also holds a comment. Show both cases from the review failing, on copies in the test. Leave `image-checks.sh` as it is: the
   image copies this file byte for byte, so checking the source is enough.
2. **Two more drops in `title_drag.py`:**
   - 5 px inside the seam between two screens still snaps (the inner range stays 10);
   - 5 px inside an outer side edge stays floating, and no snap preview shows.
3. **Stricter drag verdicts in `title_drag.py`:** compare the whole rectangle (moved, same size), not only its corner. The
   same-point 250 ms cases that hold the second press and drag are known gaps: label them so. The separate
   press-and-release tests already cover a real double-click.
4. **Evidence:** `versions.txt` of each drag run also names the sha256 of the staged `rc.xml` and foot's version. Run the drag
   mode again on the old and the new settings and replace the saved evidence. Frame mode needs no rerun if its files are
   untouched. Say so in the report.
5. **Report:**
   - Correct the claim about `os/ci/image-checks.sh`: it isn't in the active binding table.
   - Add the known limits: on a touchpad, lifting 5 px short of an outer edge no longer snaps; a double-tap of 350 to 499 ms
     no longer maximizes; a click and press faster than 350 ms still does (373b). The owner's own gestures are untested.
   - Add to the section on the proposed labwc patch what the review found: the pending flag must belong to one button and one
     target, and movement must cancel it even where no drag binding exists.

Acceptance: the unit modules and the drag mode pass with the fix, and the new cases fail where they should (old settings, or a
broken copy). Add "Fix round 1" to `REPORT.md` with the commands and their output. Push, dispatch `checks_only`, note the run
id, and stop. Don't merge.
