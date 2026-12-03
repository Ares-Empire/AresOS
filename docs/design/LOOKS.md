# The looks of AresOS, as the owner chose them

**Status:** settled with the owner on 2026-12-03 in a design sitting, on pages they could click through. Nothing here is
built yet. Where this differs from [COMPONENTS.md](COMPONENTS.md) (a study from November), this document wins.

The clickable pages stay on the lead's laptop (`linux-desktop`, `.work/design-sitting/`, git-ignored). They contain
Minecraft's own images and a marble head that isn't ours, so they never go into this repo or an image.

## For every look

- AresOS has several complete looks. Each is one clean world with its own home, dock or bar, window frames and pop-ups.
  A piece never mixes two worlds.
- The crown pieces (window frame, volume and brightness plates, Alt+Tab switcher) are a mix of Minecraft and Ares and fit
  neither. They go from both looks once their replacements are built.
- What is commonly a setting, or easy to make one, becomes a setting with a good default, unless it is far more work.
- Volume and brightness appear in the same place.
- The dock or bar shows which apps are open, and a preview when the mouse rests on one. labwc 0.9.6 can't hand out a
  picture of a single window, so previews come later and are promised for no release.

## The Minecraft look

- **Window frames** are made of blocks, stone first (deepslate tiles). Other blocks can become settings. This needs a labwc
  change. Until then, a plain stone-grey frame with the game's stone buttons can replace the crown frame.
- **Volume and brightness** are the XP bar right above the hotbar, with a small icon and the percentage: volume green with
  a speaker, brightness yellow with a sun. Settings: the name instead of the icon, and the place at the top.
- **Open apps in the hotbar** have their whole slot coloured, white by default. Green, diamond blue and gold are settings.
- The local version uses the game's real textures, read at run time. A public version needs textures we draw ourselves.

## The Ares look (dark)

Modern, minimal and crisp: black, white and one sharp subject. The owner on the seventh page: "Its very clean, this is the
basic for sure."

**Not wanted:** marble or metal surfaces, gold as an accent, warm greys, ambient light by default, callout lines from the
head, a head that moves with the mouse.

### Pieces and defaults

| Piece | Default | Settings |
|---|---|---|
| Background | Pure black, the marble head at the left edge, cut by it, full screen height | Brightness of the head; a soft white light below or behind it |
| Dock | Dark glass, centred at the bottom, nearly the colour of the background | Glass dark or normal (lighter); how visible it is, down to nothing but the icons; edge shine; bending |
| When the dock shows | Always | Hides as on macOS; hides only while an app is open |
| Icons | Drawn by us after each app's original, white lines | The app's own colours; one colour; the real icons |
| Icon movement | Each drawing moves a little, once the mouse rests on it | Off |
| Under the mouse | Icons grow and rise, the row keeps its width, the name stands above | A glass drop that enlarges them; nothing |
| Open apps | A small dot, a short line for the one in front | |
| Time and status | Bottom right without a box: Wi-Fi, sound, battery with percentage, time, date | As a top line, in glass or in the dock |
| Windows | Black, title bar and content as one sheet, a hair-thin light edge, brighter in front | See-through with blur |
| Colours | White text (#fff), cool grey for side text (#8d929c), white accent | Any accent colour. Red (#ff3b30) is only for what needs attention |
| Volume and brightness | A small glass pill right above the dock | |
| Start after login | See below | Off |

A drawing that moves while the mouse only passes feels laggy: start it after the mouse has rested on the icon for about
0.1 seconds.

### Apps on the home screen and the search

Similar to macOS (the owner, 2026-12-03):

- **Home screen:** the owner puts on it what they want, wherever they want. Placing on a grid is optional. The ring with
  apps is optional too.
- **Colours:** the icon choices (white, the app's own colours, one colour, real) apply on the home screen as well. The
  dock, the ring and the grid can each be coloured as a group, apart from the others.
- **Search:** like Spotlight. The search bar appears as part of the background, and the apps show up below it without a
  box around them, fading out towards the bottom. Super opens it, as decided on 2026-11-16.

### The start

About four seconds after login, all in one flow of dots:

1. A loose cloud of small white dots gathers.
2. The dots form the Ares logo (the line mark of the Ares Empire), which stands for about half a second.
3. They fly apart to the marble head, the icons, the edge of the dock and the clock, and take the colour of the place they
   land on. Then the sharp picture fades in under them.

### Motion is what makes it unique

Wherever it fits, AresOS uses motion like the start: dots that gather into things, or scenes made in Blender. Pieces may
be designed around such a motion (the owner, 2026-12-03). Every one of them can be turned off in the settings.

Ideas so far:

- **Opening an app for the first time:** its logo stands in the middle and spreads into the window. This can play while the
  app loads, so it hides the wait instead of adding one.
- **Minimizing:** the window breaks into dots that fly to its icon in the dock.
- Others to look at: login, lock, shutdown, all apps, search.

Advice for building:

- Rare moments may take seconds. What happens many times a day stays under about 0.3 seconds and never holds up a click.
- Dots are drawn live, so they can use the real logo, colours and places. Blender scenes are rendered beforehand and played
  as pictures, so they fit fixed moments (login, shutdown) and not a window of any size.
- Motion around a window needs to know where the window is, and minimizing also needs its picture. labwc 0.9.6 gives
  our programs neither. The first version can cover apps that open full, where the place is known. The rest needs a labwc change.
- Nothing of it runs while a game is in front.

### The glass

- A wide edge (about 12 px) that bends what is behind it, a thin bright line around it and two sharp lights on opposite
  corners. The icons shine into the glass a little. The lights follow the mouse slightly.
- On black there is nothing to bend, so the edge, the two lights and the shine of the icons make it glass.
- Draw it with a shader, and only for the dock's part of the screen. The page that did it for the whole screen lagged.

### What can be built how

- Our own programs, no labwc change: background, start, dock, time, volume and brightness, quick settings.
- Our themes: the colours of the frame, and of Qt and GTK apps. Chrome, Discord and Lunar draw their own top bars.
- A labwc change: see-through windows with blur, the light edge with a gradient, round bottom corners, windows that open
  and close softly. Without it, a frame in one colour is close enough to start with.

### Still open

- The specifics of apps on the home screen and of the search (below), when we get there.
- The missing pieces in this style: all apps, quick settings, notifications, login and lock screen, power menu (there is no
  visible Shut down, Restart and Log out yet), Alt+Tab, password window.
- A marble head of our own in the same style for anything public. The current one is for the owner's laptop only.
- The light look.
