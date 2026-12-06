# 403: the world takes the mouse after startup without a first click

One small package in the mod, for release 31 (with B380).

## What happened

The owner, at his first start on release 30 (2026-12-06, via linux-aresos, board T875): "once the home world has loaded, he has to click it
before he can move. He asks whether it can work without that first click." His look setting is the default, classic: the world holds the mouse
and steers the camera whenever it has the focus and no app is in front (`LookMode.CLASSIC`).

## Why (read from the code; confirm it before you fix it)

1. The supervisor shows the startup cover (`/usr/libexec/aresos-cover`, an always-on-top fullscreen window from labwc's rule) before Prism
   starts, and ends it only when its state leaves `STARTING` (`enter()` in `os/config/usr/libexec/aresos-desktop`). It reaches `IN_WORLD`
   when the mod reports the world ready (`ShellFocusClient.readyWorld`), and that is after loading has ended with `setScreen(null)`.
2. That `setScreen(null)` is Minecraft's one call to `MouseHandler.grabMouse()` for the world join. In a desktop world the mod refuses it
   unless the compositor has given the world the focus and the pointer is over the world's window (package 328a's safe fallback:
   `MouseAppInputMixin.aresos$keepPointerFree`, `WorldCapture.allowed`, `PointerRules.mayCapture`, GLFW's `GLFW_HOVERED`). During the join
   the pointer is over the cover, so the grab is refused.
3. The cover ends a moment later. Nothing asks for the grab again. The comment there says it: "The pointer stays free until a click on the
   world." So his first click is what captures.

On his boot of 2026-12-06 the game ran from 20:28:46, the world was ready at 20:29:06.6 and the supervisor entered `IN_WORLD` at
20:29:06.615 (`~/.local/state/aresos/desktop.log`, read only). Confirm the order in the rig before you change anything (see Tests).

## The fix, in the mod only

1. **A refused join grab is owed.** When the world-join grab (or any `grabMouse` while the world is in front, no screen is open and no app
   is in front) is refused only by 328a's rule (`WorldCapture.allowed` false), the mod remembers that the world owes him the mouse.
   Refusals by `HomeScreen.freePointer` (an app in front) or by the look mode owe nothing.
2. **It is taken as soon as the same rule allows it.** Each client tick while it is owed: if the look mode is classic, no screen is open, no
   app is in front, the window is active (`isWindowActive`) and `WorldCapture.allowed` is true, call `grabMouse()` once. 328a's rule stays
   the only judge: no new path around it, no change to `PointerRules.mayCapture`.
3. **It is dropped**, with nothing taken, on any of these: a screen opens (the AresOS menu, the search, chat, the pause menu, a Home style
   screen), an app comes in front, the world loses the focus, the mouse is released for any reason, the world is left, the look mode is not
   classic, or a successful capture by any path. So a pointer he set free on purpose is never taken back.
4. **Only the start's moment.** This package covers the grab owed from a world join (the session's first start, a restart with `--again`, a
   start after world-off, a home switch). Whether a world that got the focus back by Alt+Tab while the pointer rests on another screen should
   also take the mouse without a click is a different question for the owner; leave it as today and say so in the PR.
5. Change the comment "The pointer stays free until a click on the world" to what is true after this.

Find out in the rig whether labwc tells Xwayland that the pointer is over the world when the cover ends, without any motion. If it does, the world
takes the mouse right after the cover ends. If not, the first pointer motion over the world takes it (still no click). Write down which, with
the evidence.

## Tests

- **The rule** (no client): owed, taken, dropped. Each of point 3's drops, and that a refusal by the free pointer or by click/edge look owes
  nothing. Put the decision in a small class without Minecraft types, as `PointerRules` and `FocusReturn` are, so a unit test drives it.
- **One client game test** (`mod/dev/client-test.sh`, never `./gradlew`; one run at a time): join a desktop world with the pointer reported
  outside the world (`WorldCapture.forTests`), check nothing is captured, then report it over the world and check the world captures within
  a few ticks without a click. Also: open the AresOS menu while owed, close it, and check nothing is captured. Both must be red without the
  fix.
- **In the rig with a real labwc** (`mod/dev/client-test.sh --session`, the way `WorldKeepsPointerClientGameTest` does it, with the rig's
  virtual pointer): a window kept on top over the world during the join stands in for the cover; it goes away; the world must capture
  without a click (with or without one pointer motion, see above), and the rig's inert probe app must count nothing. If the rig cannot do
  this without a large change, say so and skip it rather than build a new rig.
- The existing capture, focus and look tests (`WorldKeepsPointerClientGameTest`, `ShellFocusClientGameTest`, `FreePointerClientGameTest`,
  `ClickToLookClientGameTest`) stay green unchanged. If one has to change, say why.
- `mod/dev/build.sh` green.

## Not here

- Nothing under `os/`. The cover, the supervisor's order and labwc's rules stay as they are.
- Board T486 (after Alt+Tab then Escape the world keeps the pointer lock but gets no keys) is related but separate.
