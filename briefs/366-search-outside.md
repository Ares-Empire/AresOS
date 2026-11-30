# 366: search outside (HOME-OUTSIDE package 6)

Board brief 366. Package 6 of `docs/design/HOME-OUTSIDE.md` (section 10, `:1178`): "The finder as `aresos-search`.
Super's one route. The alive beat. The recovery key's third action. `notice`, and a first `aresos-toast` in look A."
Its must-still-work row is `:1205`. The design is section 8, "Search" and "Super's one route" (`:1047-1075`), the
`aresos-shell/1.3` rows for package 6 (`:407-411`), "Other interfaces" (`:435-436`), and section 12's hung search
(`:1403`). Where this brief and a note disagree, the brief wins; "Where this brief differs from the notes" lists each
case.

**Status:** drafted Monday 2026-11-30 by a fresh Claude Opus agent for `linux-hub`, which leads it. `linux-aresos`'s
answer on 23c's Super step (2026-11-30) is folded in: this package carries that step as its first step. The lead's
answers to the draft's questions are under "Decided by the lead". `linux-aresos` read parts A, C, D and G,
`linux-desktop` parts E and F, and a fresh Claude Opus agent the whole brief (`reviews/366-search-outside/BRIEF-REVIEW-1.md`,
NOT READY with one must-fix); all three are folded in (see "Reads before the build").
**Leads.** `linux-hub` leads the brief and owns the helper's and the view's parts. `linux-desktop` builds the surfaces
(part F, step 4). `linux-aresos` owns `aresos-desktop` and `rc.xml` and reads every diff that touches them before merge.
**Builder:** one fresh builder per step. Codex `gpt-6.2-sol` at `high`, the workhorse, for rules, a small protocol and
tests on well-mapped code: Codex is scarce until Saturday 5 December (about 70% of the week used on 29 November).
Every Codex step runs at `high`: with the way back dropped (BRIEF-REVIEW-1, must-fix 1), no step changes the
helper's focus handling. Step 4 is `linux-desktop`'s, built by a fresh Claude Opus agent.
**Reviews:** one fresh Claude Opus review of this brief, then the build. After the build, a fresh read-only Claude Opus
agent reviews the package against this brief.

**Branch `pkg/366-search-outside`, worktree `~/AresOS-366-search-outside`,** from `main` at `1459c9ad`. Line numbers are
from that commit. If a file has moved since, follow the names.

## What the owner gets

He presses Super and lets go. A search bar opens on his home screen, over whatever is there: the world, a full-screen
app, Prism's sign-in, a recovery window. He types a few letters; Enter opens the app, or brings its window back if it
is open. Nothing is minimized and the world is not touched. Escape gives the keyboard back to the window that had it.
If the native home is gone or stuck, Super still reaches the world's own search, a stuck search ends by itself within
seconds, and Super+Ctrl+Escape always ends it. A short line at the bottom of the screen (a toast) says when the search
had to be restarted or an app could not open. Today Super does nothing at all: no binding exists.

## Scope

**Keeps:**
- **23c's Super step** (part A): labwc's lone-Super binding, `aresos-desktop search`, and the supervisor's SIGUSR1 to
  its live helper in every state, also when only a view is connected (section 8, "For 23c", `:1074-1075`).
- **Super's one route** in the helper (part B): the native search first, then the mod's search, then a log line.
- **The alive beat** (part C) and **the recovery key's third action** (part A).
- **`notice`** from the supervisor to views (part D), and **a first `aresos-toast`** in look A (part F).
- **The search itself:** the typing line's finder (LAPTOP-HOME 2.2) over the helper's catalogue (part E), drawn as
  `aresos-search` in look A (part F).

**Leaves out:**
- The search's style rows: "Start the Minecraft world", "Start anyway", "Home style: Minecraft world" and the home
  styles by name (section 8, `:1056-1058`). They need the setting and OFF: packages 7 and G2.
- Route 3's real outcomes: a sleeping world's wake (package 9) and OFF's message window (G2, 7). In 6, route 3 logs one
  line and does nothing (part B).
- Monitor placement, the pointer warp and moving windows: 23c keeps them. `"screen": "world"` is only recorded.
- `view_ping`, `set_setting`, `wake_world` and every other 1.3 row of later packages.
- Icons in the search's rows, the bar, more than one output, the mod (no Java changes).
- The old laptop home (`aresos-laptop-home`) keeps its typing line unchanged; nothing starts it (B365's Known limits).

## What it needs from earlier packages

- **B361, the helper for the session** (merged): the managed helper, the state packet with its one-second beat and the
  ack (`aresos-shell:78-90`, `aresos-desktop:2095-2169`), the view token.
- **B365, the native home with a black picture** (merged, `649200d8`): `/usr/libexec/aresos-home` in
  `aresos-home.scope`, the view `home` (`aresos_home/helper.py:333-392`), `screens` (`aresos-shell:3995-4029`), and the
  supervisor's home path: `home_ended` (`aresos-desktop:2703-2716`), its ends through `on_home_child` (`:2718-2729`) and
  `on_home_pidfd` (`:2868-2885`), the waits `HOME_RESTART` (`:255`).
- **Package 2, open apps and bring back:** the helper's `apps_state` and `activate_app` on minor 3 (`aresos-shell:47-51`,
  `:4084-4085`, `:3893-3903`) are on main, and so is the mod's side (PR150: `ShellClient.java:50-52` offers both).
  B366 relies only on the helper's `activate_app`, with `open_app` to a helper that did not offer it. It changes
  nothing in the mod; the mod's search stays the fallback as it is.
- **53d's helper half of Super** (on main): `SearchSignal` records SIGUSR1 and wakes the loop (`aresos-shell:5370-5409`),
  `main()` installs it first (`:5656-5658`), the serving loop acts (`Server.step`, `:5483-5497`), and `Helper.search`
  activates the world and sends `shell_search` only for a ready minor-2 desktop that offered it (`:5157-5240`).
- **23c's Super step is not on main:** `rc.xml` binds no lone Super (`rc.xml:17-30`) and `aresos-desktop` has no
  `search` command (`:5392-5394`). Step 1 builds it (`linux-aresos`, 2026-11-30).

## Who owns which file

| File | Change | Owner |
|---|---|---|
| `os/config/usr/share/aresos/labwc/rc.xml` | Super's binding; the recovery key's first action | aresos |
| `os/config/usr/libexec/aresos-desktop` | `search`; SIGUSR1; the state packet's `search`; the beat's end; notices | aresos reads; built here |
| `os/config/usr/libexec/aresos-shell` | the routes, the beat's judgment, notices | hub |
| `os/config/usr/lib/aresos-home/aresos_home/helper.py` | `HomeView` grows | hub |
| `os/config/usr/lib/aresos-home/aresos_home/search.py` | new: the search's model, standard library only | hub |
| `os/config/usr/lib/aresos-home/aresos_home/finder.py` | unchanged, or private (`_`) names only | hub |
| `os/config/usr/libexec/aresos-home` | wiring: the view, the search, the toast, the beat timer | desktop |
| `os/config/usr/lib/aresos-home/aresos_home/surfaces.py` (or a new module only `aresos-home` imports) | `aresos-search`, `aresos-toast`, their painters | desktop |
| `os/config/usr/lib/aresos-home/aresos_home/look.py` | look A's kit values only, private names | desktop |
| `os/ci/image-checks.sh`, `os/ci/overlay/checks.py`, `os/ci/vm.py` (bound) | part G | aresos |
| `mod/src/test/resources/shell-1.3/`, `mod/src/test/resources/search-cases.json` | examples, the ranking cases | hub |
| `os/tests/` | the tests below | as the code they test |

`town.py`, `paint.py`, `pictures.py`, `process.py` and `aresos-laptop-home` do not change.

## What to build

### A. Super's route to the helper (23c's step; `linux-aresos`, with one helper check) — step 1

Its own commits at the start of the branch, `os/` only, so `linux-aresos` can read them alone. Rules from
`briefs/53-laptop-home-build.md:187` (item 9, the fifth bullet of "Agreements carried from STATE", `:180-188`); where
section 8 differs, section 8 wins, as below.

- **The binding.** One new keybind in `rc.xml`'s `<keyboard>`:
  `<keybind key="Super_L" onRelease="yes"><action name="Execute" command="/usr/libexec/aresos-desktop search" /></keybind>`.
  In labwc 0.9.6 a lone Super press makes this binding the current one (`cur_keybind` in `src/input/keyboard.c`), and
  it runs on the next key release while it is still current; the next key press replaces it. So a chord pressed after
  Super (Super+X, Super+Tab, Super+Ctrl+Escape in any order) never opens the search, and the recovery key runs only its
  actions. Two cases do open it, and stay Known limits with no debounce and no labwc patch: releasing a key that was
  already down before Super (possibly twice: on that key's release and on Super's), and Super held through a pointer
  click or drag. **Before building,** the builder confirms this in the pinned labwc (`labwc-0.9.6-1.fc44.aresos1`,
  `os/labwc/labwc.lock.json:153-162`: Fedora's source RPM plus one patch): get the source from the lock's pinned source
  RPM into `.work/366/` and read `cur_keybind`'s handling (about `:45-52`, `:509-516` and `:550` in the extract
  BRIEF-REVIEW-1 read). `os/manifest/ci/13/zero-cost/labwc-src_input_keyboard.c` is an older labwc, not 0.9.6. If
  0.9.6 does not run a lone modifier's `onRelease` binding at all, stop and report to the lead.
- **`aresos-desktop search`.** A new command beside `hide-cover` (`aresos-desktop:5390-5436`): one request
  `{"op": "search"}` to the running supervisor through `request()` (`:5139`) with a timeout of 1 s, not `REQUEST_WAIT`'s
  10 s (`:300`): it gives up after 1 s and exits within 2 s, interpreter start included. It always exits 0 and prints
  nothing, also with no supervisor, no runtime folder, a refused or slow socket, or a malformed reply. It never starts,
  wakes or waits for the world.
- **The supervisor's side.** The socket op `search` (beside `hide_cover`, `:4958-4959`) calls one method that signals and
  returns `{"ok": true}` at once. It signals SIGUSR1:
  - to its own live, unreaped helper child only (`Runner.helper`, `:4247-4265`), through its `Popen.send_signal` (which
    never signals a reaped child) or a pidfd. Never a PID from a file or `pgrep`, never `helper_ending` (`:4294`);
  - only once that helper has shown its handler is in place: after this helper's own first ack, `self.helper_acked >
    0`. `start_helper` resets it (`:2120`), and `helper_ack` counts only seqs this helper was sent. Not
    `helper_first_ack`: `start_helper` does not clear it (`:2106-2121`; only `helper_failed`, `:2203`, and the start,
    `:1622`, do). `main()` installs `SearchSignal` before anything else (`aresos-shell:5656-5658`), so an ack proves it.
    This replaces item 9's "after `desktop_connected`": section 8 needs every state and a session with only a view;
  - in every state, SETUP, STARTING, IN_WORLD, AUTH_REQUIRED, RECOVERY and STOPPING alike. With no helper, or none that
    has acked, it does nothing. One log line per request, saying whether it signalled.
- **SIGUSR1 ignored at the helper's start.** The supervisor starts the helper with SIGUSR1 set to `SIG_IGN` in the child
  before `exec` (in `start_helper`'s `preexec_fn`, beside `die_with_parent`, `:4176-4181`). An ignored signal stays
  ignored across `exec` until `main()` installs its handler, so an early Super cannot end the helper. Only the helper's
  child: the supervisor's own disposition and every other child (Prism, the game, the covers, the home) stay as they
  are.
- **Where Super may go: the state packet's `search` field.** The helper decides the route, but only the supervisor knows
  its state. B361's state packet (`aresos-shell:78-90`; built in `helper_state`, `aresos-desktop:2095-2105`) gains one
  key, part of the snapshot, so a change sends a fresh `seq` (`sync_helper`, `:2124-2135`):
  - `"search": "world"` in IN_WORLD: routes 1 and 2;
  - `"search": "none"` in STOPPING: no route (a planned stop keeps the screens black while saving: the owner,
    2026-11-19, `STATE.md:70`);
  - `"search": "view"` in every other state: route 1 only. In STARTING, RECOVERY, SETUP and AUTH_REQUIRED the helper
    never activates the world's window (`linux-aresos`, 2026-11-30).
- **The helper's check** (`linux-hub` reads it in step 1's diff): `parse_status` (`aresos-shell:416-443`) reads `search`
  as one of the three values; a packet with another value is malformed, a packet without it means `"world"`, so a
  standalone helper and 53d's tests behave as today. `search_blocked` (`:5157-5169`) refuses route 2 unless the last
  applied value is `"world"`. With `"none"`, `Helper.search` logs `Super ignored: AresOS is stopping` and does nothing.
  `apply_session_state` (`:3666-3683`) keeps the value.
- **The recovery key's third action.** First in `W-C-Escape`'s action list (`rc.xml:19`), with that absolute path and
  that exact unit only: `<action name="Execute" command="/usr/bin/systemctl --user kill --signal=SIGKILL
  aresos-home.scope" />`, then the terminal and `hide-cover` in today's order. It needs no supervisor and no helper.
  - Why first and why a kill: labwc keeps the keyboard with an exclusive layer surface (labwc 0.9.6 `src/seat.c`,
    `seat_focus`), so the recovery terminal can get the keyboard only once the search's surface is gone
    (`docs/design/COMPONENTS.md:1204-1208`). labwc starts each `Execute` without waiting, so the terminal opens at once
    either way, and gets the keyboard when the kill lands: labwc then focuses the first window in `server->views`
    (`seat_set_focus_layer(NULL)` → `desktop_focus_topmost_view`, `src/seat.c:853-857`, `src/desktop.c:138-163`). That
    list is ordered by the latest raise, not by drawing layer (`move_to_front`, `src/view.c:2165-2170`), and a window
    that maps is raised even while the exclusive layer refuses it the keyboard (`view_impl_map` →
    `desktop_focus_view`). So the terminal gets the keyboard whether it maps before or after the kill lands.
  - Failure modes, each low harm: no such unit (systemctl prints an error and exits non-zero; the terminal and
    `hide-cover` run as before); the user manager slow or hung (systemctl waits up to its D-Bus timeout; the terminal
    opens but gets the keyboard only when the kill lands, or never if the user manager is gone); the native home
    without a search open (it is killed anyway and restarted after the usual wait: one counted end).
  - **Checks that read "the first action"** must now read the list. Package 23b put the terminal first so that they
    still found it (`os/tests/test_aresos_desktop.py:4467-4468`). Change these deliberately, with `linux-aresos`'s read,
    to assert the whole three-action list (or to find the terminal by its command), and change no other assertion:
    `os/ci/image-checks.sh:686` and `:1090-1094`, `os/tests/test_everyday_account.py:114-116`,
    `os/tests/test_aresos_desktop.py:4457-4460` and `:4466-4478`.
- **Rebind:** `aresos-desktop` is bound (`os/manifest/ci/16/pending-rebind.json:46`). The step that changes it runs
  `python3 reviews/27-first-update-release/rebind.py pending "366 step 1: Super's route and the recovery key's kill"`.
  `rc.xml` is not bound today; `test_checkout_sources` says if that changes.

### B. Super's one route in the helper (`linux-hub`)

**Capabilities, within `aresos-shell/1.3`** (named capabilities, no minor bump, as B365 did for `screens`):
- `search_view`: granted only to a 1.3 view named `home` that also asks for `view_alive`. No other view name gets it,
  so a search that holds the keyboard always has a beat the supervisor can act on (part C).
- `view_alive`: granted to a 1.3 view that asks for it. `view_alive` joins `VIEW_OPERATIONS` (`aresos-shell:219`) for a
  view that holds the grant; from any other client it is `invalid_state`, as today's dispatcher answers any view
  operation outside `VIEW_OPERATIONS` (`aresos-shell:3894-3895`).
- `notices`: granted to a 1.3 view that asks for it (part D).
- `search_requested` and `notice` join `VIEW_EVENTS` (`:220`), and `emit_to` (`:3941-3960`) sends each only to a
  connection holding its grant. 1.2 views and the mod get nothing new.

**Super's routes.** `Helper.search` (`:5171`) keeps its coalescing (`SEARCH_COALESCE`, `:255`) and takes the
first route that holds:
1. **The native search.** The view `home` is connected and holds `search_view`, and the state allows it (`search` is
   `world` or `view`). It gets `{"event": "search_requested"}`, and the helper logs `Super: asked the native search`.
   Nothing is activated, minimized or woken. The helper keeps one pending request with a deadline 1 s ahead. If the view
   reports `view_focus` true for `search` before the deadline, the request is done, with the log line `Super: the
   native search has the keyboard` (also for a late answer). Its `view_focus` false for `search` logs `Super: the
   native search closed`. At the deadline (checked in `tick`, `:4803`, at least every 0.5 s) or when the view
   disconnects first, the helper logs `Super: the native search did not answer within 1 s` and goes on to route 2 now,
   with `search_blocked` read again.
2. **The mod's search,** today's code unchanged (`:5171-5240`), now also behind `search == "world"`.
3. **Otherwise** one line, `Super ignored: <why>`, and nothing else. A sleeping world's wake (9) and OFF's message
   window (G2, 7) come later. "Tells the supervisor that the view did not answer" (section 8, `:1066-1067`) also waits
   for package 7, where the supervisor has a use for it: in 6 it is the helper's log line only.

The route code runs from `Server.step`, outside the per-connection `try`/`except`. Guard it the way requests are
guarded: an exception logs one line and never ends the helper.

**While a search is open or asked for:**
- **A second Super closes it.** While the view holds the keyboard for `search`, Super sends `search_requested` again,
  with no deadline and no fallback; the view treats it as "close" (part F). While a request waits for its answer, Super
  does nothing more.
- **A late answer still counts.** A `view_focus` true for `search` after the helper went on to route 2 means the view
  holds the keyboard: the beat applies from then on. The mod's search may be open behind it (Known limits).

**`view_focus` names its surface.** The request (`:4181-4187`) takes an optional `"surface"`: `"search"` (only from a
view holding `search_view`) or `"icons"` (recorded, no behaviour until 3I; icons that hold the keyboard never count as
an open search). Without `surface` it is exactly today's request, as the laptop home sends it
(`aresos_home/helper.py:265`, `:306`). Anything else in this field is `malformed`. As today (`aresos-shell:4181-4188`),
`view_focus` only records the connection's focus: it activates nothing and starts no return.

**After the search, labwc gives the keyboard back; the helper does nothing** (BRIEF-REVIEW-1, must-fix 1).
- While a layer surface holds the keyboard, no window's activated state changes (labwc 0.9.6 `src/seat.c`,
  `handle_focus_change`). When the exclusive surface goes, labwc focuses the first window in `server->views`, which is
  ordered by the latest raise, not by drawing layer (part A's recovery key). Every way the world gets the keyboard
  raises it (`desktop_focus_view(view, raise=true)` → `view_move_to_front`, `src/desktop.c:68-115`): a click
  (`rc.xml` loads `<default />` mousebinds, whose Client Left, Right and Middle presses are Focus then Raise,
  `include/config/default-bindings.h:409-438`; `rc.xml` overrides only title-bar scrolling and bare-desktop presses),
  Alt+Tab (`cycle.c:216`), and a foreign-toplevel activation (`wlr-foreign.c:50`), which is how the helper and route 2
  activate it. So with the world
  holding the keyboard and a part-screen app drawn above it (the world maps `ToggleAlwaysOnBottom`, `rc.xml:53`), the
  world gets the keyboard back. A window raised while the search was open (one that mapped, the recovery terminal, an
  Alt+Tab choice) gets it instead, which is right.
- So the helper adds no focus return and holds back no `shell_focus`. Opening and closing the search over the world
  change no activation, so the desktop hears nothing; Enter's app activation reports as any activation does.
- Step 4's rig and step 5's check confirm it (world at the bottom with a part-screen window above; a window that maps
  while the search is open). If labwc does otherwise, the builder stops and reports to the lead; it never adds a focus
  return of its own.
- **No `shell_focus` reasons `view` and `view_closed` in 6** (decision, see "Differs"). The mod's handling of any
  `shell_focus` frees or grabs its pointer and ends a gate visit (`ShellFocusClient.java:58-71`,
  `AresOsClient.java:151-153`). `HomeScreen.active` already stops the pause on focus loss (`MinecraftFocusMixin`), and
  GLFW releases held keys and its disabled cursor when the game's window loses the keyboard (the laptop check confirms
  it with the real game). Sending them would change what the mod does for no gain.
- `return_to_desktop` already skips a return while any view holds the keyboard (`:5259`); that stays.

**`"screen": "world"` from a view.** `open_or_activate` (`:4288-4304`) accepts the hint from a view holding
`search_view`, as from a minor-2 desktop today. It is recorded with the launch and places nothing until 23c.

**Examples** in `mod/src/test/resources/shell-1.3/`: `search-requested-event.json`, `view-focus-search-request.json`
(with `surface`), `view-alive-request.json`, `notice-event.json`, and a README line each. The helper's tests
read them by name, as `test_aresos_shell_open_apps.py:23` does. No mod code changes.

### C. The alive beat (`linux-hub` with `linux-aresos`)

The path: the native home's drawing loop → the helper (`view_alive`) → a field on the helper's ack → the supervisor ends
the home through B365's end path.

- **The view** sends `{"op": "view_alive"}` once a second while its search surface holds the keyboard, from a GLib
  timeout on the GTK main thread, never from the socket's worker thread (part F). So a hung GTK loop and a hung worker
  both go silent. `view_focus` true counts as a beat. The helper replies `{}`; the view does not wait for the reply.
  When the search loses the keyboard while open (another exclusive surface, such as B321's Deskflow barrier, or a
  session lock), the view closes it as Escape does (part F), so the beat stops only as part of a close, which sends
  `view_focus` false right after.
- **The helper judges** only the connection `view:home` holding `view_alive` whose last `view_focus` was true for
  `search`. The old laptop home reports `view_focus` true without any beat, and the view token lets a holder claim any
  view name, so no other view is ever judged. In `tick`: more than 3 s since that connection's last beat means silent.
  A beat's time is when the helper reads it, and `tick` judges after the round's reads (`Server.step` reads before it
  ticks), so a stall of the helper itself never counts against the view.
  Once per connection: one log line, a counter `home_silent` goes up by one, and the helper sends an extra ack for its
  current `seq` at once (B361 allows a repeated ack, `aresos-shell:87-90`).
- **The report is a field on the ack**, not a new channel (`linux-aresos`'s preference): `{"event": "ack", "seq": n,
  "home_silent": k}`, on every ack once `k` is at least 1, and absent while it is 0. A helper with no state yet (`seq`
  0) sends it with its first ack. A counter rather than a flag: a repeated ack never ends a second home.
- **The supervisor** reads it in `on_helper_status` (`aresos-desktop:2220-2233`) for the current helper only, and
  accepts it only as `type(x) is int and x >= 0`; anything else is ignored with one log line, and the ack's `seq` still
  counts. It keeps the highest value it has seen from the current helper (reset to 0 at each `start_helper`, `:2107`).
  **Each higher value is used once,** at the ack that brings it, whether the supervisor kills or only logs: a value seen
  while it could not act is never acted on later, so it can never end the next home (such as the fresh home after a
  rotation). On a higher value it ends the home it watches, through what it already holds and never through a second
  kill path:
  - a launched home: SIGKILL through its `Popen` (`home_child`), which is the home itself after `systemd-run --scope`
    execs it (B365 D);
  - an adopted home: SIGKILL through its pidfd (`Runner.signal_home`, `:4393`);
  - while a query, a kill or a rotation runs, or no home is watched: nothing but a log line (a kill or a rotation ends
    that home anyway; a home that went silent during a query is a Known limit).

  The end then arrives where every end arrives (`on_home_child`, `on_home_pidfd`) and lands in `home_ended`: counted,
  with the waits 2, 10, 30 and 60 s and the reset after 60 s of running. No `systemctl`, no wait, no sleep in the loop.
  It applies in every state; in STOPPING the restart waits, as B365's gate says.
- **Only the keyboard beat ends the home.** A missed `search_requested` (route 1's deadline) never does, and neither will
  package 7's missed `view_ping` (section 12, `:1495-1499`).
- **If the helper is dead or hung,** nobody judges the beat. The recovery key is the way out (Known limits).

### D. Notices (`linux-aresos` and `linux-hub`)

- **The packet,** supervisor to helper on the status socket, separate from the state packet, at most 4096 bytes like
  every packet there: `{"op": "notice", "text": "..."}`. No `seq`, no ack: a notice is best effort. The text is 1 to 200
  characters with no control character. The supervisor sends only fixed texts of its own.
- **The helper** parses it in `parse_status` beside the state and the legacy `windows` request. A notice that arrives
  before the first state (`wait_first_state`, `:458-484`) is kept for the loop, never taken for a `windows` request.
  A malformed one is logged and dropped. Each view holding `notices` gets `{"event": "notice", "text": "..."}` at once.
  The helper also keeps the newest notice and sends it to the first view connections that gain `notices` after it,
  once per connection, for at most 90 s: longer than `HOME_RESTART`'s longest wait (60 s, `aresos-desktop:255`) plus a
  start, so a home that restarts after its third end within a minute still shows why.
- **The notices in 6.** One, from the supervisor right after it ends the home for a silent beat: "The search stopped
  responding, so it was restarted." Package 7 adds its own (section 10, `:1253-1255`).
- **Not on the wire:** a failed launch from the search. Its reply already comes to the view, which shows the helper's
  words in the toast itself (part F), as the laptop home's typing line did (LAPTOP-HOME 2.2).

### E. The view and the search's model (`linux-hub`: `helper.py`, `search.py`)

- **`HomeView`'s hello** (`aresos_home/helper.py:369-373`) asks for `views`, `screens`, `search_view`, `view_alive`,
  `notices`, `list_apps`, `list_paging`, `app_details`, `apps_changed`, `home_state`, `open_app`, `app_state` and
  `activate_app`, and requires `views` only. Each grant is read from the reply; a missing one turns off only what needs it.
  The first-`screens` rule of B365 B stays. Right after each accepted hello it sends its current `view_focus` (with its
  `surface`), as `HelperView` does (`helper.py:265`), so a new helper judges a search that is still open and does not
  take the next Super for "open".
- **It reads** the catalogue (`list_apps` pages with details: `name`, `generic_name`, `keywords`) and the home
  (`get_home` pages: short names and "My apps"), again on `apps_changed` and `home_changed`, with `HelperView`'s rules for
  pages that move (`helper.py:259-292`). Each complete pair goes to the GTK thread. `search_requested` and `notice` go to
  callbacks on the GTK thread, as `screens` does.
- **It sends** `view_focus` with `surface`, `view_alive`, and `activate_app` (or `open_app` to a helper that did not
  grant it) with `"screen": "world"`. Every call from the GTK thread hops to the worker by
  `call_soon_threadsafe`, so the order the GTK thread calls in is the order on the socket. A request made while the view
  is not connected answers "Opening is back in a moment" (`UNAVAILABLE`, `helper.py:38`), and a beat is dropped.
- **The open's reply.** `launch_result` (`helper.py:103-112`) knows only `starting`, `focused`, `background` and
  `closed`; `activate_app` answers `{"state": "activated"}` (`aresos-shell:4454`, `:4638-4639`), which it would turn into
  "Could not open the app". The search reads `activated` as success, through its own mapping or a `launch_result` that
  learns it in a way the old home never sees, so a bring-back never toasts as a failure.
- **No new import in `helper.py`**, and no new public name in `helper.py`, `finder.py` or `look.py`: the old entry
  star-imports all three (`aresos-laptop-home:37-43`), so a new name could shadow one of its own.
- **The model, new `aresos_home/search.py`,** standard library only, no GTK, imported by `aresos-home` and never by the old
  entry. It ranks with `finder.search` and `finder.catalogue_index` (`finder.py:86-103`), so it finds exactly as the
  typing line does: the seven kinds of hits, My apps first within a kind, then by name (LAPTOP-HOME 2.2,
  `:118-140`). Like the typing line, it marks the home's houses `mine` before `catalogue_index` (`town.py:247-250`). It holds the query (at most 128 characters, a leading slash ignored, as `town.py:626-632`), the ranked
  ids, up to eight rows, the framed row (the best hit until an arrow key moves it) and the hint ("Enter opens Notepad",
  "Nothing with that name", "Type a name to find an app", or "Opening is back in a moment" while no catalogue is
  there). Keys: text appends, Backspace deletes, Up and Down move the frame, Enter gives the framed app's id, Escape
  gives "close". The painter draws what it hands over and decides nothing.
- **The ranking cases,** new `mod/src/test/resources/search-cases.json`: queries with their expected order over a small
  catalogue. The model's test reads it. The mod's `AppsScreen` test joins it in the next package that builds the mod
  (section 5, `:331-332`).

### F. The surfaces (`linux-desktop`: `aresos-home`, `surfaces.py`, `look.py`) — step 4

- **Which output.** The home output: the `screens` entry with `home` true when its name is a GDK monitor's connector,
  else the first `eDP`, else the first monitor. Unlike the picture's rule (`surfaces.py:8-15`) the search and the toast
  show also while the world is awake there.
- **`aresos-search`:** a layer surface on the overlay layer, namespace `aresos-search` (never `aresos-input-barrier`),
  keyboard mode exclusive while open, anchored on all four edges of the home output, exclusive zone -1 (section 12,
  `:1672`). It is see-through outside its box, and its input region is the whole output, so a click outside the box
  reaches it and closes it; that click goes nowhere else. Made on open and destroyed on close, so it costs nothing at
  rest.
- **Open:** on `search_requested` with no search open. When GTK reports the keyboard on it (the window's `is-active`;
  the builder confirms the signal in the rig), it sends `view_focus` true for `search` and starts the beat. If it has
  not got the keyboard within 1 s, it closes itself and sends nothing, as the helper's deadline expects.
- **Typing.** Text comes from the committed text of a `Gtk.IMMulticontext` set on the key controller
  (`EventControllerKey.set_im_context`, its `commit` signal), not from `keyval_to_unicode`, so dead keys, compose and
  other layouts type right. Backspace, the arrows, Enter and Escape stay keys.
- **Close,** in COMPONENTS 4.5's order (section 5, `:425-426`): stop the beat, destroy the surface, one Wayland round trip
  (`Gdk.Display.sync`), then `view_focus` false for `search`, then the app request when Enter chose one. Escape, a click outside, a second `search_requested`, and the keyboard going elsewhere while open
  (`is-active` false: another exclusive surface such as B321's Deskflow barrier, or a session lock) close it. Enter
  closes it and then sends the framed app's id. Enter with no hit does nothing.
- **A failed open** (the reply's state `failed`, through `launch_result`, `helper.py:103-112`) shows the helper's words as
  a toast.
- **`aresos-toast`:** a layer surface on the top layer, namespace `aresos-toast`, keyboard mode none, an empty input
  region so clicks pass through (section 12, `:1673`), anchored at the bottom centre of the home output with a margin.
  One line, ellipsized, for 5 s; a newer line replaces the one shown. Destroyed when it ends. labwc may draw a
  full-screen window above the top layer: step 4's rig checks it, and if so it stays a Known limit (section 12 chose
  top).
- **Look A,** from `look.py`'s kit: the search drawn as a bar, the Bar look the owner chose for the search (board #382,
  `STATE.md:61`), and the toast as one plate, both in the frame package's A colours and cells. Names only in the rows, no
  icons (Known limits). Nothing of Mojang's. A screenshot of each goes to the evidence folder for `linux-desktop`'s read.
- **`load_gui`** may add Pango, PangoCairo and pycairo for text, loaded at start so the first Super is not slowed. Still
  Cairo only, no GPU driver. It also lays out one line of text off screen at start, so font loading does not eat the
  first Super's 1 s. The memory check of part G covers the cost.
- **Where the code goes.** The painters go in `surfaces.py` or a new module that only `aresos-home` imports. `look.py`
  keeps kit values only, with no new public name (part E).
- **Logs:** one stderr line per open and close naming the connector, never a query, a token or a path.

### G. Checks and the whole path (`linux-aresos` for `os/ci`) — step 5

- `os/ci/image-checks.sh`: `home_files` (`:915`) gains `search.py`; the native home's import block (`:984`) allows
  `aresos_home.finder` and `aresos_home.search` and still refuses `town` and `paint`; the pass line's "nine package
  files" becomes ten; the laptop home's `expected` set (`:938-939`) stays as it is; the recovery key's checks as in
  part A.
- `os/ci/vm.py:123` already presses Super+Ctrl+Escape before `shortcut`: from now on that also ends `aresos-home.scope`.
  labwc starts the kill without waiting, so on a slow VM `desktop_session`'s steady-home check (called at
  `checks.py:620`; the check at `:230-236`: the same PID and start time 5 s after the home is seen, no new `; retry in`
  line) could see the old home just before the kill lands. So `vm.py` first waits for the native home to be up before it
  sends the keys (nothing before `vm.py:123` waits for it, and with no home there is nothing to kill), and the
  `shortcut` action then waits for the home's end line (`the native home …; retry in`) in `desktop.log` before
  `desktop_session`'s home wait (B365 E, up to 60 s). That also proves the real `systemctl` ran.
- `os/ci/vm.py` is bound (`os/manifest/ci/16/pending-rebind.json:42`): step 5 runs `rebind.py pending` after its last
  change to it.
- **Where the lines are.** The supervisor writes `desktop.log` and the journal (stderr, `aresos-desktop:3560`); the
  helper writes `~/.local/state/aresos/shell.log`; the home's stderr is not readable in the VM (the session runs greetd →
  `aresos-session` → `dbus-run-session` → labwc, and the overlay checks read only `~/.local/state/aresos/*.log`,
  `os/ci/overlay/checks.py:104-110`). Every VM check reads each line where it lands.
- **A VM check of Super** in the booted VM (fresh, in SETUP): QMP sends `meta_l` alone; `desktop.log` then has the
  supervisor's `search` line, and `shell.log` the helper's `Super: asked the native search` and `Super: the native
  search has the keyboard`. Then Escape, and the check waits for `Super: the native search closed` in `shell.log` before
  any later VM step sends keys. If the guardian rig's
  stand-in game can be made a ready desktop cheaply (a hello with the runtime file's nonce, `world_ready`,
  `shell_search`, a stand-in `aresos-desktop` window), also run `aresos-desktop search` in IN_WORLD with the native home
  stopped and find `Super: the search over the world` (`linux-aresos`'s ask). If that does not fit the step, record why
  under PLAN-GAP.
- Header docstrings, each in the step that changes the code, so step 5 does not touch a bound file for them:
  `aresos-desktop`'s (`search`, SIGUSR1, the state packet's `search`) in step 1 and (the beat's end, notices) in step 2b;
  `aresos-shell`'s (the three capabilities, the routes) in step 2a and (`home_silent`, the notice packet) in step 2b.

## Where this brief differs from the notes

1. **23c's Super step is carried here** (section 10 lists it as a need, `:1178`; `:1258-1259`). `linux-aresos` chose it.
2. **The signal goes after the helper's own first ack, in every state** (item 9 said after `desktop_connected` and
   nothing outside IN_WORLD). Section 8 needs every state and a view-only session.
3. **The state packet gains `search`** (`world`, `view`, `none`): the helper needs the supervisor's state to keep route
   2 to IN_WORLD. Not in section 5.
4. **In STOPPING Super does nothing,** route 1 included: the search would show over the black screen while saving.
5. **Route 3 is one log line.** Its wake and its message window wait for 9, G2 and 7. "Tells the supervisor that the view
   did not answer" waits for package 7.
6. **No `shell_focus` reasons `view` and `view_closed`** (section 5, `:409`). The mod gains nothing from them, and its
   default handling of a new reason would change what it does today.
7. **No focus return in the helper.** labwc already gives the keyboard to the window raised last when the search's
   surface goes (part B). The first draft added one; BRIEF-REVIEW-1 showed it would take the keyboard from a recovery
   terminal that mapped during the search.
8. **`search_view` only for the view `home`, and only with `view_alive`;** the beat is judged only for `home`.
9. **The beat's report is `home_silent` on the ack;** the supervisor ends the home by signalling the process it watches,
   so the end counts in `home_ended` (section 12 says "ends the native home's scope", `:1403`).
10. **The notice packet's form, its hold (the first connections after it, 90 s at most), and the first notice** (the
    beat's end) are new.
11. **A second Super closes the search.** The notes do not say.
12. **Escape always closes** (the typing line's Escape cleared the query, LAPTOP-HOME 2.2).
13. **The search closes when it loses the keyboard** (`linux-desktop`'s read): another exclusive surface must never leave
    a search counted open without a beat.
14. **The old laptop home keeps its typing line.** Section 4 (`:284-285`) has it leave with the search; nothing starts the
    old program, and changing it would only risk its tests. It retires with the old entry.
15. **Size: six steps,** not M: the package now carries 23c's step and two supervisor diffs.
16. **The checks that read the recovery key's first action change,** because the kill now comes first.

## Steps

One fresh builder per step, about 80 tool calls at most. Each step merges `main` in first; commits small logical commits
with the trailer `Codex-Model: <model and effort>` (a Claude builder uses its own attribution lines); pushes
`pkg/366-search-outside`; keeps `reviews/366-search-outside/PROGRESS.md` true (done, left in order, what the code doesn't
show, the base commit); and stops. Evidence goes in `reviews/366-search-outside/evidence/` (gitignored: `git add -f`).
Scripts stay in `.work/366/`.

- **Step 1, Super's route** (part A), `os/` only, its own commits first on the branch. Confirm labwc's `onRelease` first.
   `linux-aresos` reads this step's commits before step 2a starts. Codex `gpt-6.2-sol` `high`.
- **Step 2a, the routes** (part B): the grants, the routes and their log lines, the deadline, `view_focus`'s `surface`, the
   guard, the examples. Helper only; `linux-hub` reads it. Codex `gpt-6.2-sol` `high`.
- **Step 2b, the beat and the notices** (parts C and D), the helper's half and the supervisor's half in separate commits,
   with `rebind.py pending` for `aresos-desktop`. `linux-hub` reads the helper's, `linux-aresos` the supervisor's.
   Codex `gpt-6.2-sol` `high`.
- **Step 3, the view and the model** (part E). Codex `gpt-6.2-sol` `high`.
- **Step 4, the surfaces** (part F), launched by `linux-desktop` with a fresh Claude Opus builder once step 3 is pushed. It
   starts on a stand-in view only if step 3 stalls. `linux-desktop` reads it.
- **Step 5, checks, the whole path, memory, hosted runs, the report** (part G and the end-to-end check), with `rebind.py
   pending` after its last change to `os/ci/vm.py`. Write `reviews/366-search-outside/REPORT.md` in `AGENTS.md`'s
   format, with a section each for `linux-aresos` (both supervisor diffs, `rc.xml`, the changed first-action checks, the
   VM checks), `linux-hub` (routes, beat, notices) and `linux-desktop` (surfaces, look, memory). Delete PROGRESS.md and
   list what is left in `.work/366/`. A Claude builder leaves the report's text in PROGRESS.md for the lead. Codex
   `gpt-6.2-sol` `high`.

## Tests and proof

Run each module alone: `python3 -m unittest discover -s os/tests -p '<module>'`, with `env -i` and temporary HOME and
XDG folders. **Every rig that runs a labwc** (steps 1, 4 and 5) runs inside `laptop_home_headless.start_session`'s
isolation (`os/tests/laptop_home_headless.py:198-211`: bwrap, a tmpfs `/run`, its own network namespace, a private
`dbus-run-session`), and **every `Execute` in every copy of `rc.xml`** is replaced by a marker or a stand-in, so no copy
can reach the laptop's user manager. `aresos-desktop search` runs in tests only with a private `XDG_RUNTIME_DIR`.

**Step 1.**
- `test_aresos_desktop.py` (`FakeRunner`): the `search` op signals SIGUSR1 to the helper after its first ack in each of
  the six states; never before the first ack, with no helper, to `helper_ending`, or after the helper's exit; a replaced
  helper is never signalled before its own first ack; the reply is always ok and nothing waits. The helper's start sets
  SIGUSR1 ignored, Prism's and the home's do not. The state packet's `search` per state, with a fresh `seq` when it
  changes. The rewritten first-action tests.
- `test_aresos_guardian_loop.py` (the real loop): `aresos-desktop search` gives up after 1 s and exits 0 within 2 s,
  printing nothing, with a supervisor, with none, and with a supervisor whose socket never answers; a stand-in helper
  records the signal and, read from `/proc/<pid>/status` before it installs a handler, has SIGUSR1 in `SigIgn`.
- `test_aresos_shell_search.py`: `search` parsed (three values; another value malformed; absent means `world`); route 2
  refused with `view` and `none`; 53d's tests unchanged and green.
- **The key rig,** new `os/tests/check_super_key.py` (explicit, never imported by discovery): a private labwc on a config
  folder holding a copy of the image's `rc.xml` in which every `Execute` command is replaced, in place, by a marker
  command; keys from labwc's virtual keyboard (`laptop_home_headless.py:274`). Never the real autostart, supervisor or
  `systemctl`. Expected outcomes:
  - must hold: a lone tap runs the search marker once; Super pressed, held 2 s with no other key, then released, runs
    it once; chords pressed after Super (Super+X, Super+Tab, and Super+Ctrl+Escape in any key order) never run it;
    Super+Ctrl+Escape runs the three recovery markers in order. A miss here is a failure: stop and report;
  - recorded, Known limits: Super held through a pointer click or drag, then released; a letter held, Super pressed,
    then the two released in each order (record how many times the marker runs in each: 0.9.6's real outcome).

**Step 2a.** In `test_aresos_shell_search.py`, `test_aresos_shell_views.py`, `test_aresos_shell_protocol.py` and
`test_aresos_shell_open_apps.py` (for the examples):
- grants: `search_view` only to `home` with `view_alive`; 1.2 views and the mod get nothing new; `view_alive` without
  the grant is `invalid_state`;
- route 1: `search_requested` and its log line, nothing activated; `view_focus` true in time ends it with its line; no
  answer for 1 s, and a disconnect, each fall to route 2 (world ready) or route 3 (not), with one log line; a late answer
  counts; a second Super while open sends `search_requested` with no deadline; Super while a request waits does nothing;
- `view_focus` with and without `surface`; a `view_focus` false for `search` logs its line, activates nothing and
  starts no return;
- an exception in the route code logs and leaves the helper serving.

**Step 2b.** The helper's modules above and `test_aresos_desktop.py`:
- the beat: silent after 3 s, once per connection, `home_silent` on the extra ack and on later ones; a beat every second
  keeps it quiet; a helper stalled for 5 s with beats queued does not judge the view silent; a laptop-home view focused
  for minutes is never judged; a view named otherwise is never judged; a connection whose search closed (`view_focus`
  false for `search`) is never judged;
- the supervisor: a higher `home_silent` ends a launched home through its `Popen` and an adopted one through its pidfd,
  once; a repeated value does nothing; a value seen during a query, a kill or a rotation only logs and never ends the
  next home; a malformed value logs once and the ack's `seq` still counts; the end goes through `home_ended` with the
  next wait; the counter resets with a new helper; the notice packet goes out;
- one `test_aresos_guardian_loop.py` case on the real path: a stand-in helper sends an ack with `home_silent` 1; the
  stand-in home, started through the stand-in `systemd-run`, gets SIGKILL once, and its end goes through `home_ended`
  with the 2 s wait; a repeated value does nothing;
- notices: parsed, before and after the first state; malformed ones dropped; sent to views holding `notices`; held for
  the first connections after it, once per connection, and gone after 90 s.

**Step 3.** New cases in `test_aresos_home.py`: the hello; each grant missing in turn; `view_focus` sent again after a
reconnect while the search is open; pages that move; the order of `view_focus` and `activate_app` on the socket;
`open_app` to a helper without `activate_app`; an app that is already open (`activated`) shows no failure; beats dropped
while offline; `UNAVAILABLE` while offline. `search.py`: every case in `search-cases.json` (with My apps marked as
`town.py:247-250` does), the hint texts, the keys. `HomeView` against the real helper in process: `search_requested`,
`notice`, an open.

**Step 4.** Headless, in `home_headless.py`'s private labwc with the layer library:
- the overlay's layer, namespace, keyboard mode and output; typing reaches it while a `foot` window had the keyboard;
  Escape gives `foot` the keyboard back; Enter on a stand-in app; a click outside closes it and does not reach `foot`;
  it closes itself without the keyboard within 1 s;
- **the world at the bottom:** a stand-in world with app id `aresos-desktop` (so the copied `rc.xml`'s
  `ToggleAlwaysOnBottom`, `:53`, applies), a part-screen `foot` with an app id of its own (the `foot` rule, `rc.xml:47`,
  would maximize it) drawn above it, the world holding the keyboard; Super,
  then Escape: the world holds the keyboard again;
- a window that maps while the search is open gets the keyboard when the search closes;
- a second exclusive overlay surface takes the keyboard while the search is open: the search closes, sends `view_focus`
  false, and the home is not ended;
- one composed character through the input method, if the headless labwc takes `XKB_DEFAULT_LAYOUT`;
- the toast's layer, empty input region (a click passes to `foot`) and 5 s; whether it shows over a full-screen window;
- screenshots of both in look A for `linux-desktop`'s read;
- `test_aresos_laptop_home.py` and `test_aresos_laptop_home_native.py` stay green unchanged.

**Step 5.**
- **The end-to-end check:** extend `os/tests/check_aresos_home.py` (or a new `check_aresos_search.py` beside it): its own
  labwc on a copy of the image's `rc.xml` with every `Execute` replaced, the recovery key's first action by a stand-in
  that SIGKILLs the check's home; the real helper under a stand-in supervisor end that does what part C's supervisor
  does; the real `aresos-home`; a stand-in world (`foot --app-id aresos-desktop`, maximized, at the bottom) and a
  stand-in desktop client. Rows, which are the must-still-work row (`:1205`) and more:
  - Super opens the native search over the world, over a maximized `foot` and over the world with a part-screen `foot`
    above it (its own app id, so `rc.xml:47` does not maximize it); nothing is minimized; Escape returns the keyboard to
    where it was;
  - the home killed: Super reaches the stand-in desktop's `shell_search`;
  - the home stopped (SIGSTOP) while the search holds the keyboard: within 6 s the keyboard is back and the home is gone;
    a Super within the restart wait reaches `shell_search` (or the stand-in supervisor holds the restart); the restarted
    home shows the notice;
  - the home stopped while the search holds the keyboard and the stand-in supervisor stopped too: the recovery key gives
    the stand-in recovery terminal (`foot --app-id recovery`) the keyboard, also when the terminal maps before the kill
    lands, and the terminal still holds it after the home restarts and its picture maps again;
  - the GTK thread alone hung (a test hook in the check's copy only) while the search is open: the beat stops, the same
    outcome;
  - the game's pointer lock: a stand-in client with a locked pointer, then Super: the search gets keys, and record whether
    clicks reach it.
- **Memory:** 365's sampler (`os/tests/home_memory.py`) at rest after the search was opened and closed once: B365's
  relative bound (median `Pss_Anon` of five runs at most the laptop home's) still holds. Report the search open as well.
  No GPU driver mapped.
- **Hosted runs,** as B365's step 5: push everything; dispatch `gh workflow run "OS image" --ref pkg/366-search-outside -f
  checks_only=true` and `-f check_build=build` (a throwaway image with the VM checks, never published); both runs' head
  equal the pushed head; write the run ids and head into the report as pending; push; stop. At most two dispatches of
  each kind.

**Left for the laptop,** listed in the report: Super over the real world and over full-screen Chrome; the real game's
pointer lock; the recovery key with the real supervisor stopped (section 12's release check, `:1629-1631`).

## Known limits

Low harm under the bar. Copy each into the report with its reason.
- **A late answer can leave two searches open:** the native one, which has the keyboard, and the world's behind it. He
  presses Escape twice. Only after the native search took over a second to show.
- **A hung helper ends the beat's judgment.** With the helper stopped and the search hung, only the recovery key or a
  helper recycle (10 s, then the hung home holds the keyboard until the recovery key) helps.
- **Every press of the recovery key restarts the native home,** search open or not: one counted end, the picture gone
  for about 2 s.
- **With the user manager hung,** the recovery terminal opens but gets the keyboard only when the kill lands.
- **Only `Super_L`** is bound. A keyboard with only a right Super gets no search.
- **Super with the pointer or a held key** opens the search: Super held through a click or a window drag, or a key held
  across Super's press and released before or after Super (possibly twice, which opens and closes it). labwc's on-release
  rule; Escape closes it. No debounce: the gap between the two releases can be any length.
- **A home hung at rest** (not holding the keyboard) is never ended by the beat. In IN_WORLD each Super waits route 1's
  1 s before the mod's search; in other states Super does nothing. If that home wakes later, it opens a search for the
  request it missed.
- **A home that hangs on every open** holds the keyboard about 3.5 s on each Super until the beat ends it; only
  `HOME_RESTART`'s waits space it out.
- **A home that goes silent while the supervisor's query runs** is not ended by that beat. The recovery key ends it; a
  kill or a rotation ends it anyway.
- **Super does nothing while the helper restarts** or before its first ack: both routes need the helper (53d's limit
  too).
- **Supers pressed while the supervisor is stalled** wait on its socket; when it resumes, one search opens late (the
  helper coalesces them).
- **During the start-up cover,** an app opened from the search maps under the cover until it ends (the hub ready, or 25 s).
- **A search left open when a stop begins** stays over the black screen until he closes it or the session ends.
- **A launch that fails after it started** shows no toast; only a failed reply does. The helper logs the rest.
- **The rows show names only, no icons.** The icon decoder is pure Python and slow (section 4, `:292-296`).
- **Two rankers,** the mod's and the finder; the cases file is read by one side until the mod joins.
- **A toast on the top layer** is hidden by a true full-screen window if step 4's rig confirms labwc draws it above
  (section 12, `:1523`).
- **The fallback still minimizes:** when route 1 does not hold, the mod's search uncovers the world as today.
- **Until 23c places windows,** the chosen app opens where labwc puts it with two screens (section 12, `:1531`).
- **Each Super starts one short Python process** (`aresos-desktop search`), so the search opens a little later than a
  key in a running program would.

## Rules for this package

- `AGENTS.md` in full. Never merge, never push to `main`, never `--no-verify`, never force-push, no amend after a push
  (a follow-up commit instead).
- The owner's real session runs on this laptop. Never touch it, `~/.local/state/aresos`, the running `aresos-desktop`,
  `aresos-shell` or `aresos-home`, `~/AresOS-try` or `hub-try`. Never set `WAYLAND_DISPLAY=wayland-0` or `DISPLAY=:0`.
  Every labwc is private. One headless run at a time.
- **No unit in the laptop's user manager.** `systemd-run` and `systemctl` are stand-ins in every test and check. No test
  ever runs the real `systemctl --user kill ... aresos-home.scope`: on this laptop it would end the owner's home. The
  real command runs only in the VM.
- **Rig isolation** ("Tests and proof"): every labwc rig inside `laptop_home_headless`'s isolation; every `Execute` in
  every copy of `rc.xml` replaced, in steps 1, 4 and 5; `aresos-desktop search` only with a private `XDG_RUNTIME_DIR`
  (once B366 is on the laptop, the real one would open the owner's search).
- Only the named `os/tests` modules, one at a time, with `env -i` and temporary HOME and XDG folders. Never `discover -s
  os/tests` without a pattern, never `test_owner_update.py`. Take the memory runs while no Gradle build or client test
  runs (`~/.cache/aresos-dev/client-test.lock` free).
- `mod/` gets only the examples, their README lines and `search-cases.json`: no mod build and no client test. If `mod/`
  code changes after all, use `mod/dev/build.sh` and `mod/dev/client-test.sh`, one client test at a time, never `--force`.
- Any program that imports `aresos_home.helper` sets `sys.modules.setdefault('ssl', None)` before anything imports
  `asyncio` (`aresos-home:6-7`). `finder.py` and `search.py` stay standard library only.
- **Bound files:** every change to `aresos-desktop`, `os/ci/vm.py`, or any other file in
  `os/manifest/ci/16/pending-rebind.json` or the active source bindings, runs `python3
  reviews/27-first-update-release/rebind.py pending "<note>"` in the same step.
- **Codex builders push and stop:** a builder never watches hosted CI inside its turn. It dispatches, writes the run ids
  and the head SHA into PROGRESS.md, and stops; the lead watches from a shell.
- In anything committed, write `the owner`, never his name. Repo-relative paths; home paths with `owner`.
- No token or nonce in a log, report, test output or assertion message. No query text in a log.
- **If unsure:** keep the mod, the old laptop home and every 1.2 view exactly as they are; let Super fall to the mod's
  search rather than do nothing; record the call under PLAN-GAP. Change no existing assertion except part A's named ones.
  If a packet- or seq-count assertion breaks because `search` adds a state packet (on entering STOPPING, `world` stays
  `awake`), report it in PROGRESS.md instead of changing it; `linux-aresos` reads it and decides.
- **Merge conditions** (the lead merges, nobody else):
  - `linux-aresos` has read step 1's commits, step 2b's supervisor commits and step 5's `os/ci` changes; `linux-hub`
    step 1's helper check, steps 2a, 2b (helper) and 3; `linux-desktop` step 4;
  - a green `checks_only` run on the final head before any `os/` merge: `gh workflow run "OS image" --ref
    pkg/366-search-outside -f checks_only=true`. The PR's own checks run no `os/tests` module; B361 merged with four
    regressions because of that;
  - `rebind.py pending` recorded for every bound file changed (`aresos-desktop`, `os/ci/vm.py`) in each step that
    changed it;
  - a hosted build and VM run (`-f check_build=build`) on the final head;
  - the Mod workflow green on the pull request (it touches `mod/src/test/resources`);
  - a fresh Opus review says SAFE.

## The bar for review

Decision 24 (`docs/design/CONTROL.md:348`, "The bar"): fix real harm. Low-harm edge cases go under Known limits with the
reason. For this package, real harm is:
- Super taking the keyboard and never giving it back: a search that cannot be closed, or one the beat and the recovery
  key cannot end;
- the supervisor's loop waiting on the home, the helper, `systemctl` or the CLI; a signal to anything but its own live
  helper child; a second kill path that skips `home_ended`;
- Super doing nothing over an awake world when the native search is absent, silent or hung;
- the search minimizing, activating or waking anything on open; Escape leaving the keyboard anywhere but the window
  that had it or a window raised while the search was open;
- the helper ending, or the native home being killed, for anything but a silent keyboard beat or the recovery key;
- a chord, Super+Ctrl+Escape included, opening the search; the recovery key no longer opening the terminal;
- any change to what the mod's search, the old laptop home or a 1.2 or 1.3 view does today;
- a test that touches the laptop's user manager or the owner's session.

## Decided by the lead (2026-11-30)

The draft's six questions, answered by `linux-hub` after checking the two claims they rest on.

1. **The state packet's `search` field, and no route in STOPPING: yes, as written** (part A; differs 3 and 4). The
   existing `world` field cannot carry it: `helper_state` reports `awake` while the game runs and is ready
   (`aresos-desktop:2099-2100`), and that holds through a planned stop's save. `linux-aresos` confirms both in its read
   of step 1.
2. **No `shell_focus` reasons `view` and `view_closed` in 6: leave them out** (differs 6). They come back with a package
   that changes the mod and tests its reaction.
3. **The way back after Escape: dropped** (part B; differs 7). The draft built it on a misread of labwc. labwc focuses
   the window raised last, and the world is raised whenever it gets the keyboard, so Escape over the world already
   gives it back; a helper return would take the keyboard from a recovery terminal that mapped during the search
   (BRIEF-REVIEW-1, must-fix 1; checked by the lead and by `linux-desktop` against the pinned source RPM:
   `desktop.c:138-163`, `view.c:2165-2170`, `seat.c:853-857`). Step
   4's rig and step 5's check confirm it; if labwc does otherwise, the builder stops and reports.
4. **The first notice, the beat's end: keep it** (part D).
5. **The look of the search and the toast:** `linux-desktop` draws both from the frame package's A kit in step 4, with
   screenshots for its own read, and writes the COMPONENTS rows with package 4's bar piece. Its builder is a fresh
   Claude Opus agent (`linux-desktop`'s call: the existing A kit gives clear style rules, so no Fable).
6. **The VM check in IN_WORLD: try it in step 5** within the step's budget. The SETUP check with a real Super key is the
   one that must pass; a missed IN_WORLD check goes under PLAN-GAP with the reason.

7. **Escape closes the search, and a second Super closes it** (differs 11 and 12). Both are what other systems do (the
   Start menu, Spotlight), so they are the lead's calls, not the owner's; the report tells the owner.

**Codex's allowance.** Steps 1, 2a, 2b, 3 and 5 are Codex's at the efforts above while the allowance lasts (it must reach
Saturday 5 December). If the lead sees it run short, a step goes to a fresh Claude Opus builder with the same brief and
step text instead; the step's PROGRESS.md and commits make the switch clean.

## Reads before the build

- **`linux-aresos`, parts A, C, D and G (2026-11-30, at `629f7a91`):** nothing blocks; the `search` field and no route
  in STOPPING confirmed; six should-fixes, all folded: the on-release rule as labwc really has it, with its rig case and
  Known limit; the signal gated on `helper_acked > 0`; each `home_silent` value used once; the notice held for the
  first connections after it, up to 90 s; the VM shortcut waits for the home's end line; each line read where it lands.
  Two nits folded (the value's check; the terminal keeps the keyboard after the home restarts).
- **`linux-desktop`, parts E and F (2026-11-30, at `629f7a91`):** the split and the wire suit it; two should-fixes
  folded (the search closes when it loses the keyboard; text through an input method); nits folded (`look.py`'s names,
  the full-screen toast check, text laid out at start, the stand-in world's app id, a Claude Opus builder for step 4,
  step 4 from step 3's push).
- **BRIEF-REVIEW-1, a fresh Claude Opus agent, the whole brief (at `629f7a91`): NOT READY**, one must-fix (the way
  back, dropped: Decided 3), eleven should-fixes, all folded (several were the same as the two reads above; step 2 split
  into 2a and 2b; `vm.py` rebound; the real-loop beat test; the `activated` reply; `view_focus` resent after a
  reconnect; rig isolation), six Known limits added, the nits folded.
- **BRIEF-RECHECK-1, a fresh Claude Opus agent, the fold (at `60b90a82`): READY.** The must-fix is closed and every
  labwc claim matches 0.9.6. Its three should-fixes (a remnant in the file table, a log line for the search's close, the
  VM's wait for the home before the keys) and its nits are folded. `linux-desktop` checked the dropped way back against
  the pinned source RPM too.

## After the merge

The lead, not the builder, updates the notes:
- HOME-OUTSIDE section 5: the 1.3 rows (`search_view` only for `home` with `view_alive`; `view_focus`'s `surface`; no
  `view` reasons yet), the state packet's `search`, the ack's `home_silent`, the notice packet; section 8: route 3 in 6,
  a second Super closes, "tells the supervisor" moves to 7; section 10: package 6's size and that it carried 23c's step;
  section 4: the typing line stays in the old entry until it retires.
- Stale references found while writing this brief: HOME-OUTSIDE cites `STATE.md:143` and `STATE.md:207` (`:1059`,
  `:1075`), which moved to `STATE.md:61` and `briefs/53-laptop-home-build.md:187` after PR169; section 3's
  `WorldSearchScreen.java:125-127` is now `:320-325`.
- `briefs/53-laptop-home-build.md` item 9: superseded by part A for the signal's timing and states.
- LAPTOP-HOME section 6: Super opens the native search first; the world's search is the fallback.
- For package 3I's brief (`linux-desktop`): an on-demand layer surface does not get the keyboard back after Escape
  (BRIEF-RECHECK-1).
