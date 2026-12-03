# Package 373b: a drag right after a click moves the window

Topic desktop, for release 30 (board T720, T721). Planned by linux-desktop (Claude Opus 5.5).

## Why

Click a window's title bar, press it again and drag: if the second press comes within 350 ms, the window goes full size instead of moving.
Package 373 shortened the double-click time from 500 to 350 ms, which is as far as settings go. The rest is in labwc: it acts on the second
**press** of a double-click, before it can know whether a drag begins.

## Goal

- A second press that is followed by a movement of more than 5 px is a drag. The window moves and never goes full size.
- A real double-click still maximizes and restores. It now acts when the button is **released** the second time.
- Everything else with the mouse stays as it is.

## What to build

A third patch for our labwc, `os/labwc/0003-drag-after-click.patch`, next to the two that are there. The draft is
`reviews/373-title-drag/proposed-labwc.patch`, and its review is the last section of `reviews/373-title-drag/REVIEW-1.md`. Keep the draft's
idea and fix what the review found:

1. **The waiting double-click belongs to one press:** one button and one target (window and part of the frame). Another button, pressed or
   released, doesn't end or trigger it.
2. **Movement cancels it by itself,** also where no drag binding exists for that button and place. On release it acts only if it is still
   waiting and the pointer is still on the same target.
3. **The target can disappear.** A window that closes, is unmapped or loses its frame between press and release must leave no dangling
   pointer and no action on another window. Follow how labwc itself cleans up (`seat->pressed`, `cursor_context_save_clear` and their
   relatives in 0.9.6).
4. **No state survives what it shouldn't:** a lost grab, an interactive move, a menu, a pointer lock or our capture layer (patch 0002), a
   console switch, a reload of the configuration.
5. **The client still sees consistent events:** no press without its release and none the other way round, for bindings in the frame and
   for those in `Client` and `All` contexts.

Keep it small: only `src/input/cursor.c` and what it really needs. Write it the way labwc's code looks, so that it could be offered
upstream later. Nobody offers it without the owner's word.

## Pins

Follow packages 311, 311d and 311e (`briefs/` and `reviews/311-labwc-pointer-lock/`) and how patch 0002 was added: the patch's hash in
`os/labwc/labwc.lock.json`, the release suffix `aresos3`, and the normalized and loaded hashes of `labwc` and `labnag` from **two** clean
builds of the locked stage that agree. Every place that names `aresos2` as the current build follows; release records and the tests of
frozen releases stay. If `labnag` changes too, say why.

## Tests

- The indicator harness (`os/tests/indicator-harness/run.sh drag`, `title_drag.py`): the gestures that 373 lists as known gaps become real
  checks. A click, then a press within 150, 250 and 340 ms and a drag moves the window by exactly the drag, focused and unfocused, at the
  same point and 100 px further. Double-clicks at 150, 200, 250 and 300 ms maximize and restore the exact rectangle.
- New cases: 4 px of movement still counts as a double-click; 6 px doesn't; out and back within one press doesn't; another button in
  between; the window closes between press and release; a double-click binding in a place without a drag binding (a test `rc.xml`); a
  right-click and middle-click on the bar as before.
- Each new check fails on today's labwc or on a patch with that part taken out. Show it.
- `run.sh frame` passes as before, and so do the pointer lock and capture checks of packages 311 and 321 that can run here.
- Affected `os/tests` modules (at least `test_labwc_stage`, `test_aresos_labwc_rc`, `test_input_portal_layers`, `test_checkout_sources`,
  `test_release29`), one at a time.

## Order

Codex builds it in one step, pushes and stops. A fresh Claude agent reviews it. The release lead reads the `os/` diff. Then the hosted
`check_build=build` and `checks_only` on the final head, one at a time. The owner tries the gesture in release 30's live tests.
