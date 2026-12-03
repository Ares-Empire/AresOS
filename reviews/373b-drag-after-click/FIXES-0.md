# 373b, before the review: make the patch small (lead, 2026-12-03)

The patch at `d0e2199d` passes its tests, but it adds about 300 lines to the code that handles all mouse input, for one gesture. Some of
them change behaviour the package isn't about. A fault there is worse than the bug, and every labwc update has to carry the patch along.

**Target:** about 100 added lines at most, in `src/input/cursor.c` (a declaration elsewhere only if it can't be avoided). The harness
and the tests stay as they are, except for checks of behaviour that goes away.

**Take out:**
- The two changes to when `seat->pressed` is saved and cleared. They change every client's button handling.
- The release that the compositor invents for a client when a focus override begins, and the hook in `seat.c` for it.
- `drag_button`: a move that started from a second press ends like any other labwc move.
- The listeners for pointer grabs and for the session, and the rewrite of `is_double_click`. Upstream's function stays.
- The rewrite of the press loop beyond what the gesture needs.

**What is enough:**
- One waiting double-click: the button, the press position, and the target in a `cursor_context_saved`, whose existing listeners already
  clear it when the window or its node is destroyed. A new press of any button replaces or clears it.
- On the second press, double-click bindings don't run. Drag bindings count as pressed, as after a first press. The press is consumed or
  passed on to the client exactly as today.
- On motion, before the drag bindings are looked at: more than 5 px away from the press ends the waiting for good. While it waits, drag
  bindings of that button don't start.
- On release of that button: the double-click's bindings run only if it still waits, the pointer is still on the same window and frame part,
  and labwc is in its normal mode with bindings allowed (the checks that exist: `input_mode`, `seat_bindings_inhibited`). Otherwise nothing.
  That covers menus, moves, the capture layer and a console switch, because a waiting state alone does nothing.
- The session lock and a locked pointer need a line only if the source shows that a double-click could really run there. Say what you found.

If one of these can't work, stop and say which and why, with the source line. Cases that are rarer than the bug itself (two buttons held at
once, a window that is unmapped but not destroyed during a press) may become known limits, as long as labwc can't crash, act on another
window or leave a button stuck. Show those three for each limit.
