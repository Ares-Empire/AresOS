# 373: dragging a window by its title bar doesn't maximize it by accident

**Goal:** the owner grabs a window by its title bar and moves it. It becomes full size only when they mean it: a real
double-click, the maximize button, or a drag up against the top of the screen.

**Why now:** the owner's first minutes on R29 (2026-12-02): "I cant hold the top of an app menu to drag it (it makes
instant full screen)". Nobody has reproduced it yet. `linux-hub` is asking which app it was.

## What the source says (labwc 0.9.6; the lead read it, nothing has been run)

`os/config/usr/share/aresos/labwc/rc.xml` sets no `doubleClickTime`, `snapping`, `resistance` or `placement`, so the
defaults apply.

- **Two presses (most likely).** `is_double_click` (`src/input/cursor.c:1028`) counts a second press of the same button
  on the same title bar within 500 ms as a double-click. It never looks at how far the pointer moved. The default
  binding runs `ToggleMaximize` on that press, so "click the window to bring it forward, then press and hold to drag"
  maximizes at once. Windows also requires the second press to land within a few pixels of the first.
- **Top edge.** A move released with the pointer within 10 px of the screen's top maximizes (`src/interactive.c:196` and
  `:281`, `snap_top_maximize`). For a window whose title bar touches the top, the drag starts inside that range, and a
  short sideways drag also ends there.
- **Leaving full size.** A maximized window only comes loose after a 150 px drag (`unmaximize_threshold`). Check whether
  this can look like "it won't let me drag".

## Step 1: reproduce it, before any fix

Use the window test harness (`os/tests/indicator-harness/`, its README and `frame.py`; package 329 used it for plain title
drags). Run real pointer events against the image's own `rc.xml`. For each case, record the window's state and box after
every press, move and release:

1. press, release, then press and hold within 500 ms at the same point, then drag;
2. the same with the second press 100 px further along the title bar;
3. the same on a window that was behind another one, so the first click raises it;
4. a drag that starts in the top 10 px and is released there after a sideways move;
5. a drag from the top 10 px to the middle of the screen;
6. a short drag of a maximized window, below and above 150 px;
7. the default position of a newly opened window that no window rule names: where is its title bar?

Commit the test and what it showed on today's settings.

## Step 2: the smallest fix

Keep these: a real double-click on the title bar still maximizes and restores, and dragging a window to the top of the
screen still maximizes it.

- **If settings are enough, change `rc.xml` only.** Candidates are a shorter `doubleClickTime` and a smaller `snapping`
  range. Say what each one costs: too short a double-click time makes a normal double-click fail. A typical one takes
  150 to 300 ms between presses.
- **If cases 2 or 3 can't be fixed by settings without hurting real double-clicks, don't patch labwc in this run.** Stop
  after the settings that do help. Write the smallest labwc patch you would propose (a distance check in
  `is_double_click`, for example) into the report as a PLAN-GAP, with what it costs: a new locked patch in `os/labwc/`,
  labwc's binary pins, and upstream's view if you can find it. The lead decides.

## Out of scope

- Key bindings, window rules, the theme, remembering window sizes (T638) and the bar.
- The owner's own session: never open a window there, send input to it, reload its labwc or read its windows.

## Acceptance

- The new harness cases fail on today's `rc.xml` where the problem is real, and pass with the fix. The existing frame
  checks still pass.
- Every place that checks `rc.xml`'s content (`os/ci/image-checks.sh`, `os/ci/release_diff.py`, `os/tests/`) still passes
  or is updated in the same commit. Run the affected modules by name, one at a time.
- If a changed file is in the active binding table, run
  `python3 reviews/27-first-update-release/rebind.py pending '<note>'` after the last edit.
- Report: `reviews/373-title-drag/PROGRESS.md`, in `AGENTS.md`'s format. The lead commits it as `REPORT.md`.

**Review:** one fresh Codex reviewer, and `linux-aresos` reads the `os/` diff before the merge.

**Model:** one fresh Claude agent on Opus 5.5 (tonight's builds go to the Claude week, which ends at midnight).
