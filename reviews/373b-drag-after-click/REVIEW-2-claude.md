# 373b, review 2 (a fresh Claude Opus 5.5 agent, commit ec5933b2, 2026-12-03)

With the shipped config I found no crash, stuck button or double-click on a wrong window. Two sequences that need bindings AresOS doesn't ship break your bar; the patch causes both. Six added lines fix both.

## Findings

**Blocking:** none.

**1. Should-fix: labwc crashes when a double-click's action removes the frame** (patch lines 79–92, loop in `process_release_mousebinding`)
- **Cause:** DoubleClick actions now run in the same loop as Release bindings, with the same unprotected `ctx`. If the action frees the frame, a later binding uses the freed `ctx->node`.
- **Sequence:** `Iconify/Side/DoubleClick = SetDecorations none`, then `Iconify/Side/Release = ShowMenu client-menu atCursor=no`. Double-click that button.
- **Seen:** segfault in `wlr_scene_node_coords`, called from `show_menu` (`src/action.c:775`) and `process_release_mousebinding`. This was the AddressSanitizer build, set to overwrite freed memory. Without that setting wlroots reads the freed node unnoticed.
- **Base (0001 and 0002 only):** survives this pair, but crashes the same way with `Click` instead of `DoubleClick`. That part is labwc's own bug and can stay.

**2. Should-fix: a double-click can act on another window after the pressed one closes** (patch lines 79–81)
- **Cause:** the destroy listener resets the target to type `NONE` and window `NULL`, but `button` stays set. Over a surface labwc has no type for, such as the desktop-switch popup, the release also has `NONE` and `NULL`, so it matches. With no window given, labwc uses the active one.
- **Sequence:** `All/Left/DoubleClick = ToggleMaximize` and two desktops.
  - Press A's title bar twice and hold.
  - Switch desktop by key; A comes along and the popup covers the pointer.
  - A closes and B gets the focus. Release.
- **Seen:** B is maximized. On the base it is not.
- REPORT.md lines 107 and 245 ("nothing matches it on the release") are wrong here.

**Fix for both**, in `.work/review-373b-2/fix.patch` (on top of 0003):
- Add `&& ctx->type != LAB_NODE_NONE` to `double_click`.
- After `actions_run` in that loop: `if (double_click && pending_click.target.ctx.type == LAB_NODE_NONE) return;`

Both sequences then pass, and so does the whole drag mode under AddressSanitizer. The pins need renewing.

**3. Nit, known limit to record:** shipped config. Click and press a title bar, the window closes while held, and the pointer moves on: the window underneath is dragged. labwc already does this on an ordinary first press (same result on the base); the second press now does too. Line 107 should say so.

**4. Nit, before merge:** `pending-rebind.json` still conflicts with main, as REPORT.md says.

## Your questions

1. **Crash:** finding 1 only. Target listeners, reload and shutdown are sound. The new hook in `cursor_update_focus` is safe, because labwc clears `focused_layer` before the layer is freed.
2. **Buttons:** none stuck or lost. A second press that starts a drag on a client gives it press, then leave, as a first press on a `Client` Drag binding does.
3. **Target:** finding 2 only. If Super is pressed or let go between press and release, nothing happens.
4. **Unchanged behaviour:** holds, except the border and Super drags REPORT.md names.
5. **Removed conditions:** labwc covers mode, grab, grabbed window and pointer lock as REPORT.md says. The session-lock limit is harmless: only the pressed window is maximized.
6. **`wait_for_java`:** correct. It stops after 10 s, names the program it found and fails at once if the process is gone. The other checks are unchanged.
7. **Pins:** patch hashes, suffix and every place naming the build agree. The RPM's loaded hashes match the lock. Release records and the release 29 tests are untouched.

## What I ran

- **Normal build:** `run.sh drag` exit 0, same verdict lines as the committed evidence. I used the builder's RPM (2e12fba5…).
- **AddressSanitizer build from my own tree,** byte-identical to the builder's (7f071929…):
  - Drag mode: all pass, no report.
  - Review 1's gestures plus lock and SIGTERM cases: only the two unmap-and-remap cases fail, as documented.
  - Random input, 3 new seeds of 40 s: no report, no unpaired button event.
  - The same with 14 extra bindings that close, undecorate, reload and lower windows, 4 seeds: also clean.
- **My own cases:** findings 1–3, nine double-click actions that change mode or frame, and Super changes.
- **`os/tests`:** `labwc_stage` 147, `aresos_labwc_rc` 5, `input_portal_layers` 6, `checkout_sources` 10, `release29` 46, `DesktopJvmCheckTest` 1, all OK.

## Not checked

- A clean build of the locked stage; normalized hashes were compared only with the builder's log.
- `run.sh frame`, the package 311 probe and the package 321 replay.
- Real mouse or touchpad, touch, tablet, XWayland, a console switch, popups opened during the press, and the Java wait in a VM.

No tracked file changed. My images are removed; `321c` and `311e` remain.

CHANGES-NEEDED
