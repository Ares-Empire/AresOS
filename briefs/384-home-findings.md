# 384: what the owner found at his home on release 29

384a: a gate stops him before the app opens (the mod). 384b: a click on the world puts his windows away (the helper). 384c: open apps colour their slot (the mod). One pull request, for release 31.

## 384a: a gate stops him first

**What happened** (the owner, on release 29, 2026-12-03). He walked into the Terminal's gate with the walking keys held. The Terminal opened, took the
keyboard, and "wsdaddsadwadsadwdsa" stood in it. In a shell that is more than untidy: stray letters and then Enter run as a command.

**Why.** The server sends `ZoneLaunchPayload` the moment he steps into the zone, and the client asks for the app at once, while he is still walking.
A terminal is there in a fraction of a second, and labwc gives a new window the keyboard. A key held at that moment types nothing; the keys he presses next do.

**The fix, in the mod only.** The app is asked for when he has stopped and let go, not before.

1. **The gate stops him.** When the payload arrives and is accepted, his movement ends: walking, sprinting, jumping and sneaking are released, and further presses of
   those keys do nothing. Looking around stays. No screen opens: the pause on focus loss and the return (`FocusReturn`) look at the current screen and must see what
   they see today.
2. **The line over the hotbar says "Opening Terminal…"** with the app's name, as long as he is stopped.
3. **The app is asked for once no key of the keyboard has been down for 200 ms.** Every key counts, not only those for walking. Mouse buttons don't.
   After 3 s it is asked for anyway: a key that is stuck or rests under a book must not keep the gate shut.
4. **He can walk again** when the window has taken the focus, when opening failed (with today's message), or 5 s after the app was asked for. A slow app
   still opens then. Keys he presses after these 5 s are his to place: a known limit, as today.
5. **Taken back:** Esc while he is stopped and before the app was asked for calls it off. Nothing opens, he can walk, and the visit ends as after a failed launch
   (`ZoneReturnPayload` with `false`). Esc opens no pause menu in that moment. A second gate's payload, leaving the world, death, a switch to Build mode and a lost focus before the app was asked for
   end it the same way.
6. **Everything he walks into,** every payload with a visit number: gates, walls, floor logos and zones made by hand. The walking keys are held at all of them. The search, the hotbar, `/name` (visit 0) and a click open as today, at once: there he presses one key and may type right after it.

The wait, the stop and the ends are one small class without Minecraft types (like `FocusReturn`), driven by a clock it is given, so that its rules are tested without a client.

**Not here:** a window that lies over the world and has the keyboard when he tries to walk. Nothing can tell walking from typing there, and the owner wants no line about it.
384b is his answer: a click on the world puts the window away.

### Tests

- The class: keys held, released one after the other, pressed again within the 200 ms; the 3 s; the 5 s; each end in point 5; a launch that fails while he is stopped; two
  payloads in a row.
- One client test in the game (`mod/dev/client-test.sh`, one run at a time): he walks into a gate with W held. He stands still, nothing is asked for while W is down, the app
  is asked for after the release, and he walks again after the focus went and came back. The same once with the launch failing. Each must be red without the fix.
- The existing tests for gates, the return and the pause on focus loss stay as they are. If one has to change, say why.

## 384b: a click on the world puts his windows away

**His words** (2026-12-03): "thats normal homescreen behavior. the window should minimize tho". This replaces his answer of 2026-11-21, "Clicking the world leaves part-screen
windows above it". Today the helper's `uncover` minimizes only the windows that hide the whole world (maximized or fullscreen).

1. **When he goes to the world himself** (a click on it, Alt+Tab to it), every app window on the world's screen is minimized, of any size. Windows on another screen stay, and so do
   windows whose screen labwc has not named yet.
2. **When he didn't,** it stays as today, only what hides the whole world: the helper's own return after an app's last window closed, Super's search over the world, a restored
   desktop that takes the focus by itself, the start. Closing one of two windows must never put the other one away.
3. **Never minimized by this:** the covers, the laptop home, and the supervisor's message window unless it hides the whole world, as today.
4. They come back as today: the app's slot, its gate, the search or Alt+Tab.
5. `shell_covered` and the pause stay as they are: they ask whether the world is hidden, not whether a window lies on it.

**Tests:** `os/tests/test_aresos_shell_home.py` and its neighbours: one and several part-screen windows; one on the other screen; one with an unknown screen; each case of point 2, above all an app closing
beside a part-screen one; the message window; a dialog with its parent. The tests that today say a part-screen window stays change with a word why. Against the real labwc in the rig the repository has for it (`WLR_BACKENDS=headless`, a
private runtime folder, never the owner's session): a click on the world beside a part-screen window minimizes it, and the slot's `activate_app` brings it back in its old place and size.

**Documents:** STATE.md's line of 2026-11-21, HOME-OUTSIDE section 7's "A click on the world or on the picture never hides a part-screen app" (the picture follows the same rule when its
packages are built: say so there), and `reviews/27-first-update-release/rebind.py pending`.

**Cost he should know:** on one screen, a video beside the world goes away when he clicks the world to walk. On the monitor it stays.

### Addendum after the review (2026-12-03)

The focus alone can't tell a click on the world from a click on a slot of its hotbar, and a click on a world that already has the focus changes no focus at all. So:

- **The world says it.** On a press of a mouse button that goes to the world (not to a slot that opens an app, no screen or overlay open), and only while the helper's list shows an app window that isn't minimized, the mod sends one new message, `world_picked`. The helper offers it as a capability; an older mod and an older helper stay as they are.
  The helper puts the windows on the world's screen away at once, whether the focus changed or not. This closes the case of a small window that stayed visible after another app was closed.
- **The focus counts only for Alt+Tab.** A focus change to the world that isn't the helper's own waits 250 ms. A request from the desktop in that time to open or show an app, to search, or a new focus elsewhere calls it off. After that it counts as his choice, as now.
- **The helper's own return** is marked by its request and that request's answer from labwc, not by what comes first. It isn't asked for when the world already has the focus, and an unanswered mark ends after a second.

## 384c: open apps colour their slot

**His words** (2026-12-03): "I literally didnt know open windows had indicators until know. I suggest maybe that the inventory slot is colored". He then saw the three states below on a page with the game's own pictures and chose white: "white is best so thats
the default". The marks of release 29 (a bar 2 high under the item) go.

In the world's own hotbar, in GUI pixels on the 16 × 16 inside of a slot, drawn between the hotbar's background and the item:

| The app's windows | The slot | Its edge, 1 px | The item |
|---|---|---|---|
| in front | white, 85 % | white, solid | as it is |
| open, not in front | white, 30 % | white 75 %, solid | as it is |
| all minimized | white, 6 % | white 55 %, dashed: 2 on, 2 off, on all four sides | at 60 % |
| none | nothing | nothing | as it is |

- The selected slot's frame is vanilla's and lies over it. The number of an item stack, the cooldown and the name above the hotbar stay as they are.
- An item can't be drawn half clear: lay the slot's own ground colour over it at 40 % instead, so that it looks the same.
- The colour is one value in one place (white `FFFFFF`; also green `80FF20`, diamond `4AEDD9` and gold `FCCC3C`). Choosing it comes with 380d and 380e, in AresOS's settings, because the bar outside the world will use the same one. Here it is always white.
- Where the world's hotbar shows no AresOS apps (another world, another screen), nothing changes.

**Tests:** one client test with the four states side by side, checked by pixels at GUI scales 2, 3 and 4 (an edge pixel, a pixel inside, a gap of the dashed edge, a pixel of the item), and a picture of it in `reviews/384-home-findings/` with the mod's own drawn test items, no Mojang texture.

## Rules

Where the brief leaves something open or the code says otherwise, take the reading that is safer for what he typed and built, say so in the report and go on. Stop only when every reading could cost him something.

As in `briefs/380-style-switch.md`, "Rules for every step" (nothing of the running session, no names, no home paths, small commits with `[skip ci]`, push and stop, never merge). Restore the tracked
screenshots after client tests (`git checkout -- reviews/`). Builder: Codex Sol, a fresh one for each part. Review: one fresh Codex reviewer over both and, because the Claude week is short, the lead's own
read of the diff. `linux-aresos` reads the part in `os/config`. A miss shows itself at once and is undone easily. The new jar for release 31 carries this and 380e together.
