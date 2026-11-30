# Package 366 progress

Base `8bd593b229915a44710fafc166c081c9222ebb94` (main at the step 1 pull; main had not moved at steps 2a, 2b, 3 and 4: step 4's merge of `origin/main` was already up to date).

## Done

### Step 1 (Codex `gpt-6.2-sol` high; read by `linux-aresos` and `linux-hub`)

1. **Super’s route.** The image binds lone left Super on release. The recovery shortcut dispatches the
   native home scope kill, the recovery terminal, and hide-cover in that order. The five named assertions
   now read the action list or find the terminal by command.
2. `aresos-desktop search` sends one silent, one-second request. The supervisor signals its own current
   live helper in all six states once that child has acknowledged a state. The helper alone inherits ignored
   SIGUSR1 until its handler is installed.
3. State packets carry `search` as `world` in IN_WORLD, `none` in STOPPING, and `view` elsewhere. The
   field participates in sequence changes even if `world` stays awake. The helper accepts legacy packets
   as `world`, allows route 2 only with `world`, and logs `Super ignored: AresOS is stopping` with `none`.
4. Recorded the pending source rebind and added the unit, real-loop and private compositor checks.

### Step 2a (Claude Opus; for `linux-hub`'s read, and `linux-aresos` for the `os/ci` commit)

Commits on top of step 1:
- `daaee947` **The OS lead's should-fix 1** (status order). `Server.handle_status` reads every packet queued on the
  status socket (at most `STATUS_DRAIN_PACKETS` = 1024 per call, as the supervisor's own drain), applies only the
  newest state and acks it once; malformed packets are logged and skipped, legacy `windows` requests are taken in
  order, EOF ends the reads after the newest state is applied. `Server.step` takes the Super flag first and then
  reads the status socket before `Helper.search`, because the supervisor sends a changed state before it signals:
  this also closes the race where the `none` packet and the signal arrive after the round's `select`.
- `0d303aa0` **The OS lead's should-fix 2** (`linux-aresos` reads it). `os/ci/image-checks.sh`'s recovery-key block and
  `test_everyday_account.py` require exactly one keybind on `Super_L`, `onRelease="yes"`, whose one action is
  `Execute '/usr/libexec/aresos-desktop search'`, and no keybind on `Super_R`. The block's pass line names it.
- `6fcfe22f` **Part B, the routes** (`aresos-shell` and its tests).
- `83835e7c` **The examples** in `mod/src/test/resources/shell-1.3/` with a README line each, read by name in
  `test_aresos_shell_open_apps.py`. No mod code changes.

### Step 2b (Claude Opus; the helper's commits for `linux-hub`'s read, the supervisor's for `linux-aresos`'s)

Commits on top of step 2a:
- `7a438c0a` **The helper's half** (`aresos-shell` and its tests): the beat's judgment, `home_silent` on the ack, the
  notice packet and the `notice` event with its 90 s hold, the header docstring lines, and the comment at
  `STATUS_DRAIN_PACKETS` the OS lead asked for (the drain is safe only because `StatusPipe` set `O_NONBLOCK` on the same
  fd before `Server`). Two step 2a route tests give the open search a beat before their tick (their assertions are
  unchanged: with no beat for 5 and 10 s the beat now speaks in that tick).
- `011472ab` **The example** `notice-event.json` with its README line, read by name in `test_aresos_shell_open_apps.py`.
  No mod code.
- `2ee3bd43` **The supervisor's half** (`aresos-desktop`, `linux-aresos` reads it): `home_silent` read from the
  current helper's acks, each higher value used once, the home ended by SIGKILL through its `Popen` or its pidfd,
  the notice packet, the header docstring lines, the `rebind.py pending` row, and the unit and real-loop tests.

### Step 3 (Claude Opus; for `linux-hub`'s read)

Commits on top of step 2b:
- `20bcd042` **The model and the ranking cases**: new `os/config/usr/lib/aresos-home/aresos_home/search.py` (standard
  library only, no GTK, imports only `aresos_home.finder`), `mod/src/test/resources/search-cases.json` (21 apps, 7
  houses, 22 cases), new module `os/tests/test_aresos_home_search.py`.
- `77427792` **HomeView** in `aresos_home/helper.py` and its cases in `os/tests/test_aresos_home.py` (`SearchViewTest`
  against a 1.3 stand-in, `RealHelperTest` against the real helper in process). No new import and no new public name
  in `helper.py` (a test pins the public names); `finder.py` and `look.py` unchanged.
- `c8052f32` **Three existing headless cases** in `test_aresos_home.py` made deterministic (below). No assertion
  changed.

### Step 4 (Claude Opus; for `linux-desktop`'s read)

Commits on top of step 3:
- `104b855d` **The surfaces and look A's kit**: `aresos_home/surfaces.py` gains `home_monitor`, `SearchControl` and
  `ToastControl` (the rules, GTK-free), `Kit` (look A's cells, colours and font), `SearchWindow` (`aresos-search`) and
  `ToastWindow` (`aresos-toast`) with their painters. `look.py` gets `_A_COLOURS`, `_A_PIXELS`, `_A_CELLS` and
  `_A_FONT`, private names only.
- `f7e83243` **The wiring** in `os/config/usr/libexec/aresos-home`: `HomeView` with `apps`, `search_requested` and
  `notice`; `load_gui` adds Pango, PangoCairo and pycairo; `Kit` lays out one line at start.
- `6e8ee2ed` **The tests**: `SurfaceLogicTest` (11, no compositor) and `SearchSurfaceTest` (10, private labwc) in
  `os/tests/test_aresos_home.py`; `os/tests/home_headless.py` gains `surfaces(namespace)`, `log_lines()`, `rig_rc()`
  (the image's `rc.xml` with every `Execute` made a marker file), the `window` and `barrier` ops, and the `barrier`
  program (a second exclusive overlay surface).
- This commit: PROGRESS.md and the evidence pictures.

## Verification (step 4)

Every rig labwc is `HomeHeadless`'s, so it runs inside `laptop_home_headless.start_session`'s isolation (bwrap, a
tmpfs `/run`, its own network namespace, a private `dbus-run-session`). The cases that need the image's window rules
use `rig_rc()`: every `Execute` becomes `/usr/bin/touch <fixture>/executed-N`, and the world case asserts no marker was
written. Each run went through `.work/366/run-modules-layer*.sh` (step 3's) or `.work/366/run-step4.sh` (one test id at
a time, the same isolation; `HOME_TEST_EVIDENCE` copies the grim pictures, `HOME_TEST_TRACE` keeps the home's protocol
trace), one headless run at a time, `/usr/bin/false` for `systemctl` and `systemd-run`.

| Module | Result |
| --- | --- |
| `test_aresos_home.py` (layer, required) | `Ran 58 tests in 31.371s` · `OK` (37 before + 11 unit + 10 headless) |
| `test_aresos_home_search.py` | `Ran 10 tests` · `OK` |
| `test_aresos_laptop_home.py` (layer, required) | `Ran 16 tests` · `OK` (module unchanged) |
| `test_aresos_laptop_home_native.py` (layer, required, `/run` folder) | `Ran 38 tests` · `OK (skipped=2)` (unchanged) |

`SearchSurfaceTest` alone twice more in a row on the final code: `Ran 10 tests` · `OK` both times (18.8 s, 19.0 s).

**The brief's step 4 cases** (`SearchSurfaceTest`, against `SearchHelper`, the 1.3 stand-in, with the world awake on
the output so the picture is gone):
1. **The search surface: passed.** From the trace: namespace `aresos-search`, layer 3 (overlay), keyboard
   interactivity 1 (exclusive), output `HEADLESS-1`, input region the whole surface. Typing reached it while `foot`
   held the keyboard (foot got none of it), and no window's activation changed while it was open. At least two
   `view_alive` between `view_focus` true and false, none after. Escape: `foot` typed the next line. Enter on `web`:
   `view_focus` false for `search` before `activate_app` (`test-web-…`, `"screen": "world"`) on the stand-in's socket,
   then `foot` typed the next line; no log line holds the query. A click outside the box (on a part-screen window,
   proven afterwards: the same point then focuses it) closed the search and focused nothing. Without a keyboard (the
   rig's seat has none until the virtual keyboard binds) the surface was destroyed 950 to 1500 ms after it was made,
   and nothing was sent after the request.
2. **The world at the bottom: passed.** The image's rules, a stand-in world with app id `aresos-desktop` (maximized,
   always on bottom), a part-screen `home-test-part` above it, the world clicked to hold the keyboard. Super, then
   Escape: the world holds the keyboard again (its foreign toplevel is activated, and the next line typed lands in
   it). labwc gave the keyboard nowhere else; no way back was added.
3. **A window that maps while the search is open: passed.** It maps without closing the search, and gets the keyboard
   (and the next line) when Escape closes it.
4. **A second exclusive overlay surface: passed.** The search closed and sent `view_focus` false for `search`, no beat
   after it; the second surface reported the keyboard; the home was still running 1.5 s later.
5. **A composed character: passed with `Gtk.IMContextSimple`** (PLAN-GAP 1): the virtual keyboard's xkb `de` keymap,
   `f`, `dead_circumflex`, `e`, Return opened `test-fete` ("Fête"). With `Gtk.IMMulticontext`, as the brief says, it
   failed: GTK took labwc's `zwp_text_input_v3`, no input method program runs, so nothing composed and Enter found no
   hit. `XKB_DEFAULT_LAYOUT` was not needed: the rig's virtual keyboard carries its own keymap, as a real one does
   through labwc; labwc's own default layout was not tried.
6. **The toast: passed, and recorded over a full-screen window.** Namespace `aresos-toast`, layer 2 (top), keyboard
   interactivity 0, an empty input region, on `HEADLESS-1`. A click on its middle reached the maximized `foot` under
   it (that window became active). Destroyed 4950 to 5600 ms after it was made. **Over a true full-screen window it is
   hidden** (`test_toast_over_a_full_screen_window` asserts it: under 100 plate-face pixels in the bottom band): labwc
   hides the top layer under a full-screen window. It stays the brief's Known limit.
7. **Pictures** (gitignored, added with `-f`): `reviews/366-search-outside/evidence/search-open.png` (the search over
   the black output with `test` typed, eight rows, the frame moved down once, Jersey 10 from the repo's font file),
   `toast.png` (the restart notice over the image's maximized `foot` and a part-screen window),
   `toast-over-full-screen.png` (a full-screen `foot`; no toast).
8. **Unit cases** (`SurfaceLogicTest`, 11): the output choice (also over an awake world, unlike the picture), Enter's
   close order with stand-ins, Enter with no hit, the 1 s deadline sending nothing, the beat only while open with the
   keyboard, each way to close (second Super, keyboard taken, click outside, Escape) in the same order, a second Super
   before the keyboard, `activated` and the other successes never toasting, toast replacement and end, look A's cells
   and colours equal to the look pack's PNGs and `look.json`, and no new public name in `look.py`.
9. The two laptop-home modules stay green unchanged (above).

**Mutations**, each failing `SurfaceLogicTest`: the round trip before the destroy (8 failures), the beat left running
on close (6), no deadline (8 and 1 error), a beat before the keyboard (4), `view_focus` false sent when never held
(2), `activated` toasting (1), a toast not replaced (1), the picture's awake-world rule for the search (1).

`git diff --check` passed. No log line, test output or assertion message carries a token, a nonce, a path or a query.

## What the code doesn't show (step 4 as built)

**`is-active` is the right signal** (the brief asked to confirm it). In the trace `wl_keyboard.enter` on the search's
surface came 0.3 ms after its `get_layer_surface`, and `view_focus` true followed it; `wl_keyboard.leave` came after
its `destroy`. On a seat with no keyboard the window never became active and the deadline closed it; with a second
exclusive surface it went false and the search closed. So `notify::is-active` follows the keyboard on a layer surface,
as the old entry already relied on.

**PLAN-GAP 1, the input method.** The brief names `Gtk.IMMulticontext`. On labwc it picks the Wayland text-input
method, which composes nothing while no input method program runs (case 5). The search uses `Gtk.IMContextSimple`, as
the old laptop home does (`aresos-laptop-home:247-250`): dead keys, compose and the keyboard's layout type right, which
is what the brief asks the input method for. Its cost is a Known limit below. No `HomeView` addition was needed: no
PLAN-GAP for step 3's interface.

**What the wiring adds beyond the brief's words.** `schedule` runs callbacks at `GLib.PRIORITY_DEFAULT`, not idle (step
3's suggestion), so Super's request is not kept behind a paint. The home output is read at each open and each toast.

**JUDGMENT-CALL** (the brief does not settle these; `linux-desktop` reads them):
1. The search closes on a click's release outside the box, any button, so the press and the release both go to the
   search and nothing below sees either. A click inside the box does nothing (no click on a row: the brief has none).
2. Sizes (in GUI units, COMPONENTS section 3): one unit is `height // 360` pixels, 1 to 4 (3 on 1080 lines). The bar
   is 260 wide, a fifth of the way down, centred: a plate (padding 4), the field as a slot (20 high) with a one-unit
   `gold-300` edge while it has the keyboard, then a `stone-500` rule and up to eight 20-unit rows, the framed one on
   `stone-600` with a `gold-300` edge and gold text, then the model's hint in `ink-quiet`. Text is Jersey 10 at 14 pt
   per unit, `ink` with a one-unit `outline` shadow, antialias off; Pango falls back where a letter is missing. A long
   query shows its end.
3. The toast is a plate up to 480 units wide (the restart notice fits on one line; 300 cut it), 28 high, 12 units above
   the bottom, ellipsized at the end. Its exclusive zone is left at 0, so it keeps out of other surfaces' zones (a
   later bar). A newer line replaces the surface rather than redrawing it.
4. A second Super, or the deadline, before the search ever had the keyboard closes it with no `view_focus` false: it
   never sent true.

**Known limits added by step 4** (low harm under decision 24):
- An input method program (ibus, fcitx; Chinese or Japanese input) would not reach the search: it uses GTK's simple
  context. AresOS runs none; the old laptop home has the same limit.
- The toast does not show over a true full-screen window (confirmed; the brief's Known limit).
- A `screens` change while the search is open does not move it; the next open uses the new home output. An output
  unplugged under an open search ends its layer surface, and the search closes through `is-active` (not rig-tested).
- `os/ci/image-checks.sh` now fails on this branch as step 3 foretold: the native home's import check (`:985`) refuses
  `aresos_home.finder`, which `search.py` loads through `surfaces.py` and the entry; the file list (`:916`) lacks
  `search.py`. Both are step 5's (part G).

## Verification (step 3)

Each module ran alone, `python3 -m unittest discover -s os/tests -p '<module>'`, inside `.work/366/run-modules.sh`'s
isolation (bwrap, no network, a tmpfs `/run`, `env -i`, temporary HOME and XDG folders, `/usr/bin/false` for
`systemctl` and `systemd-run`). The headless rigs need gtk4-layer-shell, which the laptop's image lacks: the lock's
`gtk4-layer-shell-1.3.0-1.fc44.x86_64` came from Fedora's mirror, matched the lock's sha256
(`os/packages.lock.json`; koji's unsigned copy does not), and is extracted in `.work/366/layer/` (136 KiB).
`.work/366/run-modules-layer.sh` adds `LAPTOP_HOME_TEST_LAYER_DIR` (absolute) and `LAPTOP_HOME_REQUIRE_HEADLESS=1`;
`run-modules-layer-v.sh` also puts one empty folder in the private `/run` (the native module asserts the host has a
`/run` for its rig to hide) and runs verbose. Step 4 can use both.

| Module | Result |
| --- | --- |
| `test_aresos_home_search.py` | `Ran 10 tests` · `OK` |
| `test_aresos_home.py` (layer, required) | `Ran 37 tests in 12.2s` · `OK`, four runs in a row on the final code |
| `test_aresos_laptop_home.py` (layer, required) | `Ran 16 tests` · `OK` (unchanged module) |
| `test_aresos_laptop_home_native.py` (layer, required, `/run` folder) | `Ran 38 tests` · `OK (skipped=2)`: the two opt-in memory runs (unchanged module) |

- Mutations of `HomeView`, each failing `SearchViewTest`/`RealHelperTest`: no `activated` mapping (2 failures); no
  `view_focus` after the hello (16); beats without the `view_alive` grant (1); events delivered without their grant
  (3); the screen hint without `search_view` (1); `surface` without `search_view` (1); events before the hello's
  check lost (1 error); a change event during a read ignored (1, after the pages case gained that phase); the open
  written in a task instead of in the hop (1, the order case); `activate_app` never used (13); a bad notice ending the
  connection (1 error); no `None` catalogue on a disconnect (2, after `until()` got its own deadline: it had looped on
  reconnect publishes).
- Mutations of the model, each failing `test_aresos_home_search.py`: houses not marked mine (6), the slash kept (2), no
  eight-row cap (2), the frame wrapping (1), controls typed (1), `activated` toasting (1), a moved frame kept after
  typing (1, after the case was tightened).
- No test log holds a token or a nonce (grep of every log above). No query text is logged anywhere: `HomeView` and
  `search.py` print nothing.
- `git diff --check` passed.

**Found while running `test_aresos_home.py` (for `linux-hub`):** since step 2a (`daaee947`) `Server.handle_status`
drains the status socket until `BlockingIOError`. Its existing headless case `test_home_view_receives_screens_from_the_real_helper`
passed a blocking `socketpair` end as `status_fd` without a `StatusPipe`, so it hung in `recv` (2a and 2b did not run
this module). `c8052f32` makes that end non-blocking, as `StatusPipe` does in the program. The helper is right as
used by `startup()`; a `Server` that set `O_NONBLOCK` on `status_fd` itself would not depend on that order
(`linux-hub`'s call, not done here: `aresos-shell` is not step 3's file).

**The other two headless changes in `c8052f32`:** `test_ungranted_screens_keep_fallback` (and in `77427792` the refusal
case) waited for exactly one (two) requests; an accepted hello is now followed at once by `view_focus`, so each waits
for the hello itself. `test_two_outputs_move_the_single_surface` failed 2 of 4 full runs: the fallback picture can
already be on HEADLESS-2 before the hello is answered, so the test's first wait passes early, and a `screens` event
sent then reaches the view before the hello's reply and is replaced by the reply's own newer one (B365's keep-the-newest
rule). A race in the test since B365; it now waits for the `view_focus` that follows an accepted hello.
`test_exact_hello_and_only_write_over_whole_connection` became `test_exact_hello_and_writes_over_whole_connection`:
the new hello, then `view_focus` false (part E changes the hello; B365's "nothing after the hello" ends with it).

## What the code doesn't show (step 3 as built): the interface step 4 builds on

**Construction** (`aresos-home`'s `activate`): `HomeView(socket_path, instance, token, publish, schedule, *, apps=None,
search_requested=None, notice=None)`, then `start()`; `stop()` at exit as today. `schedule(callback, *args)` is called
on the worker thread and must run `callback(*args)` on the GTK thread: `GLib.idle_add` as today. Every callback must
return `None` or `False`, or `GLib.idle_add` runs it again. `idle_add` runs at idle priority, below redraws; if the
first Super's 1 s is tight, step 4 can pass a `schedule` with `priority=GLib.PRIORITY_DEFAULT`.

**Callbacks (GTK thread, through `schedule`):**
- `publish(screens or None)`: unchanged (B365).
- `apps(pair or None)`: `pair = (programs, houses)`, the whole catalogue and home of one consistent read: `programs`
  `[{'id', 'name', 'generic_name' (str or None), 'keywords' (list of str)}]`, `houses` `[{'id', 'short', 'name'}]` (the
  catalogue's name, else the short name). Fresh lists each time. `None` after every connection end or failed attempt
  (repeats while the helper is away). Hand it straight to `Search.set_catalogue`. With `apps=None` (today's entry) the
  catalogue is never read.
- `search_requested()`: no argument. Open the search if none is open, else close it (part F).
- `notice(text)`: 1 to 200 characters with no control character; show it as the toast. Malformed notices never arrive.

**Methods (call on the GTK thread; each hops to the worker with `call_soon_threadsafe` and writes there, so the GTK
call order is the socket order; none blocks):**
- `focus_changed(focused, surface=None)`: `focused` a bool, `surface` `'search'`, `'icons'` or `None`, else
  `ValueError`. Sends `view_focus` at once while connected; kept and sent again after each accepted hello (also
  `False`). Without `search_view`, `'search'` goes as the plain report (no `surface`).
- `alive()`: one `view_alive` beat. **HomeView keeps no timer:** step 4's search surface calls `alive()` once a second
  from a GLib timeout while it holds the keyboard. Dropped while not connected or without the `view_alive` grant; the
  reply is not awaited.
- `open(app_id, callback)`: `activate_app` (or `open_app` to a helper without it), with `"screen": "world"` when
  `search_view` is granted. `callback(result)` on the GTK thread: `{'state': 'activated' | 'starting' | 'focused' |
  'background' | 'closed'}` or `{'state': 'failed', 'message': <helper's words or 'Could not open the app'>}`; while
  not connected (or before `start()`, after `stop()`, or with neither open grant) at once `UNAVAILABLE` ("Opening is
  back in a moment"). A reply that does not come within 5 s gives `UNAVAILABLE` too.
- `granted`: the frozenset the last accepted hello granted (worker's; read-only for diagnostics).

**The model** (`aresos_home/search.py`, `Search()`): `set_catalogue(pair or None)`; `reset()` when the search opens
(query, frame); `add_text(text)` for the IM context's committed text; `key(name)` with `Gdk.keyval_name`'s names
(`BackSpace`, `Up`/`KP_Up`, `Down`/`KP_Down`, `Return`/`KP_Enter`/`ISO_Enter`, `Escape`; others do nothing) returns
`None`, `('open', app_id)` or `search.CLOSE` (`('close', None)`; an app named `close` is still `('open', 'close')`).
After every call: `query`, `ranked` (all ids or `None`), `rows` (up to 8 `{'id', 'name', 'framed'}`), `framed`, `hint`.
`toast(app_id, result)` gives the toast line for an open's result: `None` for every success (`activated` included),
`OFFLINE` alone for `UNAVAILABLE`, else `Couldn't open <name>: <message>`.

**Enter, in part F's close order:** `key('Return')` gives `('open', id)` → stop the beat, destroy the surface,
`Gdk.Display.sync`, `focus_changed(False, 'search')`, `open(id, on_result)`; `on_result` shows `toast(id, result)`
when it is not `None`. The hop keeps `view_focus` ahead of `activate_app` on the socket (tested both ways round).

**JUDGMENT-CALL** (the brief does not settle these):
1. Without `search_view`, a focus report for `'search'` goes without `surface`, and an open goes without the screen
   hint: the helper refuses both from a view that does not hold it, and that would fail every open.
2. On every connection end the view hands `None` to `apps`: the search then shows "Opening is back in a moment" and no
   rows, Enter does nothing, and the query stays. The typing line kept its rows with that hint, but nothing could open
   either way.
3. A malformed notice is dropped and never ends the connection (best effort, and a held one would be resent to every
   reconnect for 90 s). A catalogue row without a string name, a house without a string short name, or a bad home
   revision ends the connection, as a bad `screens` event does.
4. Any committed text appends, not only a letter first (the typing line's rule existed because other keys had other
   meanings in the town); C0 and C1 controls, DEL and lone surrogates are not typed. A leading slash is dropped once,
   as `town.py` does.
5. Up and Down move the frame within the rows shown and stop at the ends (no wrap). A new catalogue keeps a moved frame
   while its row is still shown; typing or Backspace gives the frame back to the best hit (as `set_query`).
6. Rows carry id, name and framed only: part F draws names only.
7. The model makes the toast line for a failed open, in the typing line's words; success states give none.
8. The catalogue is read only when `apps` is given, so today's entry, until step 4 wires it, adds only the longer
   hello and the `view_focus` after it.
9. With neither `open_app` nor `activate_app` granted, an open answers `UNAVAILABLE`.
10. `app_state` is asked for, as the brief lists it; nothing reads it in 6.
11. The ranking cases leave accents out: the finder is accent-sensitive (`é` is not `e`) and LAPTOP-HOME 2.2 does not
    say. Note for the package that joins the mod: `AppSearch.java` ranks by words with no kinds today, so the mod will
    need changes to pass this file (the brief's Known limit "Two rankers").

**Known limits added by step 3** (low harm under decision 24):
- An open whose connection ends before its reply answers `UNAVAILABLE` only after the 5 s request timeout, as
  `HelperView` does; the app may have opened. The search is already closed then, so it is one late toast.
- `os/ci/image-checks.sh:916-917` lists the package's nine files exactly, so an image built from this branch fails that
  check until step 5 adds `search.py` (part G). Once step 4's `aresos-home` imports `search`, the native home's import
  check (`:985`, it refuses `aresos_home.finder`) fails as well until step 5 allows `finder` and `search`. Both are
  part G's planned changes; no hosted build runs before step 5.

## Verification (step 2b)

Each module ran alone through `.work/366/run-modules.sh` (bwrap, no network, a tmpfs `/run`, `env -i`, temporary HOME
and XDG folders, `/usr/bin/false` in place of `systemctl` and `systemd-run`), with `python3 -m unittest discover -s
os/tests -p '<module>'`, on the final code of each half:

| Module | Result |
| --- | --- |
| `test_aresos_shell_search.py` | `Ran 72 tests` · `OK` |
| `test_aresos_shell_guardian.py` | `Ran 30 tests` · `OK` |
| `test_aresos_shell_open_apps.py` | `Ran 34 tests` · `OK` |
| `test_aresos_shell_views.py` | `Ran 45 tests` · `OK` |
| `test_aresos_shell_protocol.py` | `Ran 22 tests` · `OK` |
| `test_aresos_shell.py` | `Ran 80 tests` · `OK` |
| `test_aresos_shell_home.py` | `Ran 17 tests` · `OK` |
| `test_checkout_sources.py` | `Ran 10 tests` · `OK` |
| `test_aresos_guardian.py` | `Ran 110 tests` · `OK` |
| `test_aresos_desktop.py` | `Ran 232 tests in 259.481s` · `OK (skipped=1)` (the existing user-manager probe) |
| `test_aresos_guardian_loop.py` | `Ran 50 tests in 144.416s` · `OK` |

- Mutations of the helper each failed a module: judging at the tick's clock instead of the round's (2 failures),
  no extra ack (2), no `notices` gate in `emit_to` (1), the first-state wait taking a notice for a windows request
  (1 failure, 1 error), no beat from `view_focus` true for search (5), no `focus_surface` check (2), no once-per-
  connection flag (3).
- Mutations of the supervisor each failed `SilentHomeTest`: no reset at `start_helper` (1), a repeated value used
  again (6), a value seen while busy left unused (4), no rotation check (1), no query check (1), the ack's `seq` left
  uncounted (7). The repeated-value mutation also failed the real-loop case.
- `python3 reviews/27-first-update-release/rebind.py pending "366 step 2b: the beat's end and notices"` printed
  `pending: 8 bound files differ from the active bindings, 0 removed`; the recorded hash is the committed file's.
- `git diff --check` passed. No test output, log line or failure message carries a token or a nonce (the real-loop
  case runs under `log()`'s credential check).

## What the code doesn’t show (step 2b as built)

**The beat's states** (`Helper.judge_beat`, called from `tick`). Judged: only `views['view:home']`, not closing, holding
`view_alive`, `focused` with `focus_surface == 'search'`, not judged before (`conn.silent`). Its last beat
(`conn.alive_at`) is the helper's clock when it read a `view_alive` or a `view_focus` true for `search`. Not judged:
the old laptop home (1.2, no grants), any other view name, a home focused for `icons` or with no surface, a search that
closed (`focused` false, with or without `"surface": "search"`). More than `VIEW_SILENT` (3 s) means silent: `conn.silent`
set, `Helper.home_silent` up by one, one WARNING line `the native search held the keyboard with no beat for 3 s; the
supervisor is told (<k>)`. The connection is never judged again; a new connection of the home is judged on its own.

**When it is judged.** `Server.step` reads the clock right after its `select` returns, before the round's reads, and
`tick(read_at)` judges at that time (JUDGMENT-CALL 1 below). A unit test's `helper.tick()` with no argument judges at
the clock.

**The acks.** `Server.ack` puts `home_silent` on every ack once it is at least 1 and records what it sent
(`silent_acked`). After `tick`, a higher count sends an extra ack for the current `seq` at once, only when `seq` is
not 0; with no state yet the first ack (on the first state) carries it.

**The counter's rules as built** (`Supervisor.helper_home_silent`, `end_silent_home`). Read on any ack from the current
helper (the loop reads only `runner.helper_pipe`, and the value is ignored without a line while `helper_running()` is
false, as `helper_ack` does); the ack's `seq` is counted first, whatever `home_silent` is. Not `type(x) is int and
x >= 0`: WARNING `ignored a malformed home_silent from the app helper`, once per such ack. `helper_silent` is the
highest value seen, reset with `helper_acked` in `start_helper`. A value at or below it does nothing. A higher value
is recorded first and then used once:
- `home_step` `query` or `kill`, `home_rotating`, or neither `home_child` nor `home_pidfd`: WARNING `the native search
  went silent; the home is not ended (a scope query runs | a scope kill runs | a rotation runs | no home is watched)`;
- else `home_child.kill()` (the launched home, also during the 10 s `launch` step) or `runner.signal_home(home_pidfd,
  SIGKILL)` (adopted). WARNING `the native search went silent; sent the native home SIGKILL`, or `...; the native home
  had ended already` on `ProcessLookupError`; both then send the notice. Any other error: WARNING `...; SIGKILL to the
  home failed (<type>)`, no notice, the home stays watched.
The end then comes through the loop's `on_home_child` (`the native home ended (signal 9); retry in 2 s`) or
`on_home_pidfd` (`ended (status unknown)`) into `home_ended`. No `systemctl`, no wait, no state check.

**The notice's path and hold.** The supervisor sends `{"op": "notice", "text": HOME_SILENT_NOTICE}` through
`runner.send_helper` (best effort; a failed send is not retried). The helper's `parse_status` returns a `Notice` for
`op` `notice` (other keys are ignored, as in the state packet; text 1 to 200 characters, no Unicode `Cc` or `Cs`;
else `ValueError('invalid notice text')`, logged as a malformed status packet). In the drain it goes to
`Helper.notice` in order, never to the state or the windows request. `wait_first_state(..., notices=list)` keeps
notices as `(Notice, read time)`; `startup` hands the newest to `Helper.notice(text, at)`. `Helper.notice` emits
`notice` at once to each view whose `granted` holds `notices` and keeps `held_notice = (text, at)`, replacing an older
one. After each accepted view hello (after the reply, beside `screens` and `apps_running`), `report_notice` sends the
held text once if the connection holds `notices` and at most `NOTICE_HOLD` (90 s) has passed since `at`; past that it
drops it. The helper logs `a notice from the supervisor went to <n> view(s)`, never the text.

**JUDGMENT-CALL** (the brief does not settle these):
1. The beat is judged at the time the round's `select` returned, not at `tick`'s own clock. The brief's rule (a stall
   of the helper never counts against the view) then also holds for a stall after the round's reads, in the catalogue
   refresh, the Super route or Wayland work, when beats queued meanwhile are still unread.
2. A notice packet's keys other than `text` are ignored, as the state packet's are; "control character" is Unicode
   `Cc` (C0, DEL, C1), and a lone surrogate (`Cs`) is refused too because it could not be sent on to a view.
3. The supervisor sends the notice also when its SIGKILL finds the home already gone: the search was silent and the
   home did end. A signal that fails otherwise sends no notice and keeps the home watched (no second path).
4. Only the newest notice kept by the first-state wait reaches the helper; its 90 s start when it was read.
5. Exactly 90 s after a notice a new connection still gets it; after that it is dropped.

**Known limits added by step 2b** (low harm under decision 24):
- A helper that stops (SIGSTOP, swap) between judging the beat and sending its ack, for longer than the home's restart
  wait but under the supervisor's 10 s recycle, while the silent home ends by other means (the recovery key): its late
  ack ends the next home once. One restart with the notice; it needs a stall at that exact point.
- A failed notice send (helper pipe full) is not repeated: the restarted home shows no notice, the log still says why.

## Verification (step 2a)

Each module ran alone through `.work/366/run-modules.sh` (step 1's runner: `bwrap` with no network, a tmpfs `/run`,
`env -i`, temporary HOME and XDG folders, `/usr/bin/false` in place of `systemctl` and `systemd-run`), with
`python3 -m unittest discover -s os/tests -p '<module>'`, on the final code:

| Module | Result |
| --- | --- |
| `test_aresos_shell_search.py` | `Ran 62 tests` · `OK` |
| `test_aresos_shell_views.py` | `Ran 45 tests` · `OK` |
| `test_aresos_shell_protocol.py` | `Ran 22 tests` · `OK` |
| `test_aresos_shell_open_apps.py` | `Ran 33 tests` · `OK` |
| `test_aresos_shell.py` | `Ran 80 tests` · `OK` |
| `test_aresos_shell_home.py` | `Ran 17 tests` · `OK` |
| `test_aresos_shell_guardian.py` | `Ran 27 tests` · `OK` |
| `test_everyday_account.py` | `Ran 37 tests` · `OK` |

- The two status-order tests (`StatusOrderTest` in the search module, the drain test in the guardian module) failed
  on the helper before `daaee947` and pass after it.
- Three mutations of the new helper code each failed the search module: no deadline check in `tick` (10 failures),
  no `search_requested` gate in `emit_to` (1), no guard around the route (2 errors).
- `bash -n os/ci/image-checks.sh` passed. The changed recovery-key block, pointed at the checkout's `rc.xml`, passed;
  pointed at a copy without `onRelease="yes"` it failed on the Super assertion.
- Not run in 2a: `test_aresos_home.py` (its helper case starts a private labwc rig; its one state packet behaves the
  same under the drain). Step 3 changes the home and runs it.

## What the code doesn’t show (step 2a as built)

**Grants** (`Helper.hello`, recorded in `conn.granted`, the reply's offer). For a view with hello minor 3 or more:
`view_alive` and `notices` when asked; `search_view` only for `view:home` that asks for both `search_view` and
`view_alive`. No window tracking is needed. Desktops and 1.2 views get none of them, whatever they ask; a view that
`requires` one it is not granted is refused with `incompatible_version` as today.

**Wire.** `search_requested` is in `VIEW_EVENTS` and `emit_to` sends it only to a `search_view` holder. `view_alive`
replies `{}` and records `conn.alive_at` (the helper's clock at the read) for step 2b; from a view without the grant
it is the dispatcher's `invalid_state`, from a desktop the handler's `invalid_state`, before hello `hello_required`.
`view_focus`'s `surface` from a 1.3 view: `"search"` (holder only) or `"icons"`, else `malformed`, the state
unchanged. Recorded as `conn.focus_surface`. `"screen": "world"` is accepted from a holder's `open_app` and
`activate_app` and kept in the launch's journal entry, as the desktop's is.

**Route state.** `Helper.native_request` (a `NativeSearchRequest`: the home connection and its deadline, now + 1 s) is
route 1's one pending request. "The search holds the keyboard" is the home connection's `focused` with
`focus_surface == 'search'`. `Helper.search` is now only `guard_super(route_super)`; route 2 is `search_world(now)`,
53d's code unchanged.

**Order in `route_super`:** `none` → `Super ignored: AresOS is stopping` (step 1); coalescing; then
1. a request waits → `Super: the native search was asked already and has not answered yet`, and if its view left,
   route 2 now (once, not again at tick);
2. no `search_view` holder connected (or it is closing) → route 2 or route 3;
3. the holder has the keyboard for search → `Super: asked the native search again, which has the keyboard` and
   `search_requested`, no request, no deadline;
4. else → the request, `Super: asked the native search`, `search_requested`.

**Log lines** (`shell.log`; no query, token or nonce in any of them):
- INFO `Super: asked the native search`
- INFO `Super: the native search has the keyboard`: when the holder's focus becomes true for search on that
  connection (it ends a waiting request, also after route 2 ran).
- WARNING `Super: the native search did not answer within 1 s`: in `tick` (`native_search_due`) once `now >=
  deadline`, or at once when the request's connection is closing or no longer `views['view:home']`; then route 2 runs
  under the guard. The same line for a view that left, as the brief says.
- INFO `Super: the native search closed`: when the holder's focus leaves search (false for search, or a report naming
  another surface) on a connection that had the keyboard for search.
- INFO `Super: asked the native search again, which has the keyboard`;
  INFO `Super: the native search was asked already and has not answered yet`.
- INFO `Super ignored: <why>`: route 3, `search_blocked`'s reasons unchanged from 53d and step 1.
- ERROR `unexpected error in Super's route; the helper keeps serving (<type> at aresos-shell:<line>)`: the guard
  (`guard_super`) around route 1 and 2 from `Server.step` and around the fallback in `tick`. `WaylandError` is
  re-raised, as the per-request guard does: a lost compositor ends the helper for a restart.

**JUDGMENT-CALL** (the brief does not settle these):
1. A 1.2 view's `view_focus` never reads `surface` (exactly today's request, whatever it says) instead of refusing it:
   "1.2 views get nothing new" and nothing changes for them.
2. `"surface": "search"` from a 1.3 view without `search_view` is `malformed`, as the screen hint from a view is.
3. "has the keyboard" and "closed" are logged on transitions of one connection's search focus, not on every report,
   so a reconnecting view that resends its state logs once and a close without an open logs nothing.
4. A view that leaves is noticed in `tick` of the same round (or at the next Super), not inside `disconnected()`:
   route 2 never runs from inside a failing send.
5. Two log lines the brief does not name (the second Super, the press while a request waits).
6. A late answer does not call off route 2's pending world activation (the brief's Known limit: two searches).
7. The status drain applies only the newest state of a read; intermediate states are skipped (they are snapshots).

**Known limits added by step 2a** (low harm under decision 24): none beyond the brief's. The bound of 1024 packets
per read can only split a read if the supervisor writes faster than the helper reads, which it never does (a beat a
second plus changes).

## Known limits (step 1)

- A keyboard with only right Super has no binding. A background click or a held letter can
  still open search because labwc may leave the release binding pending.
- Super can be missed during helper startup or replacement. A supervisor stall can leave a
  queued search to be handled after the CLI has already timed out.
- Recovery also kills an idle native home. If the user manager stalls, the terminal opens and
  keyboard recovery waits for the kill.

## What the code doesn’t show (step 1)

- Before editing, verified the source RPM's locked SHA-256 and extracted it under `.work/366/`.
  The lock's AresOS patch matches its SHA-256 and changes cursor constraints for layer surfaces.
  The rig ran the laptop's Fedora `labwc-0.9.6-1.fc44`.
- In the source RPM's `src/input/keyboard.c:339-358`, matching uses the modifiers from before the
  key event. Lines 495–506 run the current on-release binding on the next key release. Ordinary
  presses replace the binding at lines 533–548, and modifiers have no compositor repeat timer
  at lines 634–642.
- **PLAN-GAP** Part A's recorded-case prediction missed `actions_run` in `src/action.c:1627-1637`.
  It clears the pending binding before dispatching actions, including its own release action. A
  window click or drag with a matching pointer action clears it, an unbound background click
  leaves it pending, and the first release in either held-letter case consumes it. The release
  binding stays as specified. The recovery key runs when Escape is pressed with both modifiers
  down, in either modifier order.
- The signal gate is `helper_acked > 0` for the current child. Starting a replacement clears
  that acknowledgment even when the older `helper_first_ack` timestamp survives. The helper
  installs its signal handler before acknowledging, and the real-loop test read SIGUSR1 in
  `SigIgn` before the stand-in installed its handler.
- **JUDGMENT-CALL** Publish a changed snapshot before signalling when both requests reach the
  supervisor in the same loop round. Waiting for the ordinary tick could leave the helper
  with the old `world` policy at the start of a stop. This uses the existing nonblocking status
  socket and adds no wait.

## Verification (step 1)

Ran each module separately with `env -i`, temporary HOME and XDG directories, a private network and
`/run`, and stand-ins for the absolute systemctl and systemd-run paths. The command inside isolation was
`python3 -m unittest discover -s os/tests -p '<module>.py'`.

| Module | Result |
| --- | --- |
| `test_aresos_desktop.py` | `Ran 225 tests in 257.572s` · `OK (skipped=1)` |
| `test_aresos_guardian_loop.py` | `Ran 49 tests in 138.986s` · `OK` |
| `test_aresos_shell_search.py` | `Ran 36 tests in 0.299s` · `OK` |
| `test_everyday_account.py` | `Ran 36 tests in 0.080s` · `OK` |
| `test_checkout_sources.py` | `Ran 10 tests in 0.895s` · `OK` |

The legacy desktop test for a real JVM scope skipped on its existing user-manager probe.
No unittest module runs the two recovery-key image rows. Both Python blocks in
`os/ci/image-checks.sh` passed when pointed at the checkout's XML and executable paths. The
blocks inspected the kill command as text. `bash -n os/ci/image-checks.sh` and `git diff --check` passed.

`python3 reviews/27-first-update-release/rebind.py pending "366 step 1: Super's route and the recovery key's kill"`
printed `pending: 8 bound files differ from the active bindings, 0 removed`.

`python3 os/tests/check_super_key.py` passed in `laptop_home_headless.start_session`'s isolation.
Every Execute in the copied rc.xml was a marker. The rig used an empty autostart, disabled labwc's
activation-environment updates, and confirmed the stand-in window moved on the drag. An early
fixture attempt invoked the inherited context manager and started a second private compositor. The
final rig uses a single private compositor and the explicit fixture window.

| Must hold | Observed |
| --- | --- |
| Lone left Super tap | No marker on press, one search on release |
| Left Super held for 2 s | No marker while held, one search on release |
| Super+X and Super+Tab | No markers |
| Super, Ctrl, Escape and Ctrl, Super, Escape | Kill home, terminal, hide-cover, in order. No search |
| Four press orders with Escape before both modifiers are down | No markers |

| Recorded case | Search markers |
| --- | --- |
| Super held through a click on the window | 0 |
| Super held through a click on the background | 1 |
| Super held through a window drag | 0 |
| X held across Super's press, X released first | 1 |
| X held across Super's press, Super released first | 1 |

## Left in order

1. **5** End-to-end and VM checks, `os/ci` (`home_files` gains `search.py`; the native home's import check allows
   `finder` and `search`, and its `NATIVE_HOME_IMPORTS` line gains them), memory proof (it now covers Pango,
   PangoCairo, pycairo and the start-up text layout), final-head hosted runs, and the report. Laptop proof still
   includes the real world, full-screen Chrome, pointer lock and recovery with a stopped supervisor; and whether a
   labwc keybind (the second Super) reaches labwc while the search holds the keyboard.

Merge requires the reads in the brief's merge conditions (`linux-aresos`: step 1, 2b's supervisor, step 5's `os/ci`
and 2a's `0d303aa0`; `linux-hub`: 2a, 2b's helper, 3; `linux-desktop`: 4), a green `checks_only` run and a hosted
build and VM run on the final head, the Mod workflow green, and a fresh Opus review that says SAFE. No hosted workflow
was dispatched in steps 1, 2a, 2b, 3 or 4. No file in `.work/` exceeds 500 MB.
