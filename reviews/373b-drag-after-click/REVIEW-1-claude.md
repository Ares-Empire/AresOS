# 373b, review 1 (a fresh Claude Opus 5.5 agent, commit 4cd3239d, 2026-12-03)

Review of package 373b at 4cd3239d (draft PR212). I read the patch against labwc 0.9.6, source RPM sha256 75626824…022058de as locked, with 0001 and 0002 applied.

**Outcome:** no crash, stuck button or action on the wrong window is reachable with the shipped rc.xml. I found one real use-after-free, but it needs a mouse binding AresOS does not ship. I read the bar as "harm the owner's session can reach", so it does not block. If any crash counts for you, whatever the config, treat finding 1 as the fix to make; it moves one line.

The branch has to be touched anyway, because it conflicts with main (finding 3). I would take findings 1 and 2 in the same step.

## Findings

**Blocking:** none.

**1. Should-fix: use-after-free when a Press action removes the frame** (patch line 201, `cursor_context_save(&pending_click.target, ctx)`)
- The target is saved inside the bindings loop, after earlier Press actions have run. `ctx` is an unprotected snapshot from before them. If a Press action destroys the node under the pointer, the save writes a listener into freed memory.
- **Sequence:** `Border/Left/Press = ToggleDecorations` plus any `Border/Left/DoubleClick`.
  - The first press goes from full frame to border only.
  - The second press destroys the frame, and then the save runs on it.
- **Seen:** AddressSanitizer reports `heap-use-after-free` in `wl_signal_add`, called from `cursor_context_save` and `process_press_mousebinding` (src/input/cursor.c:1217). The same gesture without patch 0003 is clean.
- **Not reachable today:**
  - The only double-click binding in our rc.xml plus the defaults is `Title/Left`.
  - The only Press actions before it are Focus and Raise, and neither destroys a node.
  - `aresos-session` starts labwc with `--config-dir /usr/share/aresos/labwc`, so a user rc.xml is never read.
- **Fix:** before the loop, add `if (defer_click) cursor_context_save(&pending_click.target, ctx);` and drop line 201. I built this and it is clean. It must be in before anyone offers the patch upstream.

**2. Should-fix by removing code, otherwise a known limit: the pointer-lock test is too broad** (patch lines 43–44)
- It refuses whenever the focused window has an active lock, even when the pointer is on that window's own title bar and the lock is not holding it.
- **Sequence:** a framed window with a persistent lock loses focus, then its title bar is clicked.
  - Double-click never maximizes. It did without the patch.
  - Click then drag doesn't move the window, which is the bug this package fixes.
  - One ordinary held drag should still work; I read that in the source and did not run it.
- The Minecraft home is frameless and not affected. A windowed game that keeps its lock across a focus change would be.
- **Fix:** delete the two lines. With the shipped config no double-click binding can run inside a locked client anyway. The alternative is to also compare the lock's surface with the pointer's focused surface, as `cursor_locked()` does.
- With both fixes built, both gestures work, and groups 8 and 9 plus my extra cases pass.

**3. Nit, but needed before merge:** `os/manifest/ci/16/pending-rebind.json` conflicts with current origin/main (88328465, package 371). `image-checks.sh` merges by itself.

**4. Nit: the report omits a behaviour change.** A quick second press now also starts drags where there is no double-click binding: click, press, drag on a window border resizes, and with Super held it moves the window. Before, both did nothing. This is an improvement and what FIXES-0 asked for.

**5. Nit: the tests prove less than the control run suggests.**
- All 36 control failures happen because aresos2 acts on the press, so they do not show that each cancel path works. Only one mutation did.
- The "menu" check passes because the right press cancels the waiting click, not because of the menu check.
- No check fails if the `input_mode` condition (line 39) or the reload clear (line 274) is removed.

**Known limits, all harmless:**
- A session lock that comes and goes during the held second press still maximizes on release.
- A title text that changes width during the press can cancel the double-click.

## What can go (question 5)
- **Lines 43–44:** see finding 2.
- **Line 282 (clear in `cursor_finish`):** not needed. The listeners unlink themselves, and SIGTERM during the wait was clean without it.
- **Line 274 (clear on reload):** not needed for title bars, because the reload destroys the node. It only matters for Client bindings.
- **Lines 123–126 (hook in `cursor_update_focus`):** only for a capture that starts and ends with no pointer event in between. Without it the pressed window itself maximizes. Dropping it means changing the capture check.
- **Lines 74, 80 and 110–114 (the recursive call):** only saves one motion event of lag. Ordinary drags have that lag too.

Nothing FIXES-0 asks for is missing. The patch adds 115 lines against a target of about 100.

## Answers to your questions
1. **Crash or recursion:**
   - The recursion is one level deep. The waiting click is cleared first, and the inner call returns at once in move or resize mode.
   - A reload arrives as SIGHUP through the event loop, so the binding list is never freed while it is walked.
   - The deferred loop rechecks the target before each binding.
   - Shutdown with a waiting click is safe.
2. **Stuck buttons:** none found. `bound_buttons` and what clients receive are decided as before, and every press and release path clears the flags. Tablet and touch use the same paired functions (source only).
3. **Wrong target, twice or never:** type, window, surface and grabbed window must all match on release. The only "never" case is finding 2.
4. **Ordinary clicks:** the non-deferred release path behaves the same as upstream. Two to six fast clicks toggle exactly as without the patch.

## What I ran
Everything was headless and rootless, one container at a time, with `nice` and the displays unset.
- **Clean build of the locked stage:** `LABWC_BUILT labwc-0.9.6-1.fc44.aresos3.x86_64`. All four binary hashes match the lock.
- **`run.sh drag`:** exit 0, 68 PASS, same verdict lines as the committed evidence.
- **`run.sh frame`:** exit 0, groups 1–8 PASS.
- **labwc built with AddressSanitizer and UBSan** (only labwc, not wlroots):
  - The full drag suite gave 68 PASS and no sanitizer report.
  - My 21 extra gestures on the shipped config gave no report. They cover unmap and remap, a killed client, two pointers, reload, session lock, window switcher, capture layer and maximized drag. Finding 2 comes from this set.
  - Double-click bindings that close, kill or undecorate the window, and SIGTERM during the wait, were clean.
  - Random input, 6 seeds of 40 s, gave 342,657 operations over about 9,700 windows with about 1,050 maximizes. There was no report and no unpaired button event at any client. A fresh drag and click worked after each seed.
  - The only sanitizer report in any run is finding 1.
- **Same extra cases without patch 0003:** finding 1 does not occur there. The window in finding 2 maximizes there.
- **Mutations:**
  - Without the capture hook, the capture check fails as it should.
  - Without the reload and finish clears, nothing new fails.
  - Without the mode condition, nothing fails. One earlier run of that build failed two of my cases because a harness reading was 17 ms late; the rerun passed all.
- **`os/tests` modules, one at a time:** `test_labwc_stage` 147, `test_aresos_labwc_rc` 5, `test_input_portal_layers` 6, `test_checkout_sources` 10, `test_release29` 46, all OK.
- **Pins:** patch hash, suffix, NEVRA in `stage.py`, `image-checks.sh`, the tests and the harness defaults all agree. The lock changed only in `patches` and `result`. Release records and the frozen release 29 tests are untouched (they still name aresos1).

## Not checked
- A real mouse or touchpad, a real console switch, unplugging a device, XWayland windows, and tablet or touch input beyond the source.
- I did not rerun the package 311 pointer-lock probe or the full package 321 capture replay. I read the builder's pointer-lock and capture results only in REPORT.md.
- The full AresOS image.

I changed no tracked file and removed my three images; `321c` and `311e` are still there. My scripts, the two-part fix (`mut/fix.patch`, a diff on top of patch 0003) and the logs are in `.work/review-373b/` (11 MB).

SAFE for commit 4cd3239d
