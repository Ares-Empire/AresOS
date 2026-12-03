# 373b, fix round 2 (lead, 2026-12-03)

Review 2 (`REVIEW-2-claude.md`) says CHANGES-NEEDED for `ec5933b2`. Both findings need bindings AresOS doesn't ship. The fix is small, so it
goes in.

1. **Findings 1 and 2:** the reviewer's two conditions in `process_release_mousebinding`, from `.work/review-373b-2/fix.patch`. Nothing else in
   the patch changes.
2. **One check for each sequence** in the drag mode, if the reviewer's scripts give it without new machinery. Finding 1 may only show with
   AddressSanitizer, as in round 1. Then say so.
3. **Finding 3** goes into REPORT.md as a known limit, and the two sentences the reviewer calls wrong are corrected.
4. New pins from two clean builds that agree. Drag and frame on the new build, drag once with AddressSanitizer. Capture and pointer-lock once
   more, because the evidence belongs to the binary that ships.

**After this round** the lead reads the two conditions, and reviewer 2 confirms that the final patch is what it tested. No further broad review:
what else needs a configuration we don't ship becomes a known limit, unless it is a crash, a stuck button or an action on the wrong window.
