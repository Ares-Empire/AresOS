# 365: the native home with a black picture (package 3a, black only)

Board brief 365. The rest of package 3a in `docs/design/HOME-OUTSIDE.md` (section 10, `:1170`) after its first step,
the module split (B362, merged). Trimmed by the owner's direction for R30 (board T591: "the home without Minecraft,
done properly, no stopgap launcher") to its **black-only** form, as agreed between `linux-desktop`, `linux-hub` and
`linux-aresos`.

**Status:** drafted Sunday 2026-11-29 by a fresh Claude Opus agent for `linux-desktop`. Review 1 (Claude) is folded
in, with the answers of `linux-hub` and `linux-aresos`. Review 2 (Codex, CHANGES-NEEDED) was folded in on 2026-11-29
by a Claude Fable agent, with the lead's decisions on it: Fable, because it is the second round on the same
supervisor lifecycle and the start attempt's design changed. A fresh Opus recheck (`BRIEF-RECHECK-1.md`) said READY on 2026-11-29; the lead folded in its three SHOULDs and
three NITs. The brief is final; the build starts with step 1. **This brief's reviews:** `reviews/365-home-black/BRIEF-REVIEW-1.md`, `BRIEF-REVIEW-2.md`.
**Builder:** five steps (below), one fresh builder each: Codex `gpt-6.2-sol` at `high`, today's workhorse, for rules,
one small protocol event and tests on well-mapped code. `high`, not `xhigh`: the owner's Codex allowance is tight
this week. A step goes to `xhigh` only if the lead says so at launch.
**Package review:** after the build, a fresh read-only Claude Opus agent against this brief. `linux-aresos` reads
every `os/` diff, the supervisor's first. `linux-hub` reads `aresos_home/helper.py` and the helper's `screens` and
two-screen return rule.

**Branch `pkg/365-home-black`, worktree `~/AresOS-365-home-black`,** from main `928eef0f`. B361 was read on its branch
at `a2e2d592` (PR180, draft; its brief is unchanged since `fddfd445`). Line numbers below are from main unless they say
"B361's branch", which means that commit: its later commits move lines. If a file has moved since, follow the names.

## Why

Wherever no Minecraft world shows, his screen shows a calm near-black picture instead of the compositor's bare
background: behind Prism's sign-in window, while a game restarts, under a recovery window. A click there lands on
the home and does nothing. While the world is up he sees no change: the picture lies under it and is taken away to
save memory. What matters is what it starts: one native home program that the supervisor keeps running for the
whole session and restarts whenever it ends. Package 6's search and package 7's style switch (offering black only,
T591) build on it. The cost is one resting program in every style, which this package measures.

## Scope

**Keeps:**
- **The native home program, started by the supervisor as `aresos-home.scope`** (section 4, `:267-271`). Restarts
  after 2, 10 and 30 seconds, then every 60, forever. It runs in every world state and is never part of readiness.
  `linux-aresos` decided this start stays in 3a, as two supervisor diffs it reads (part D).
- **The view `home`** and its connection to the helper (part B).
- **`aresos-picture`, black only:** `#0d0d10` (section 6, `:583`). It is a real surface, never takes keys, and there
  is no fallback window (section 4, `:286`).
- **`screens` from the helper,** `linux-hub`'s part, in its full wire shape (section 5, `:399`). In 3a it names one
  output, with `bar` `"none"` and `reserve` false (part A).

**Drops, to a later picture package:** the `plain` picture, `file` and the converter (section 4, `:290`), `town`, the
setting `picture`, and watching the settings file. The program reads no setting. Package 7 writes `picture=black`
explicitly (T626).

**Also out:** more than one output (3b1), the bar (4), icons (3I), the keyboard on a click (3I), OFF and its message
window (G2, 7), the mod: it does not ask for `screens` yet.

## What it needs from B361

B361 ("the helper for the session", HOME-OUTSIDE package 1, `linux-hub`'s, brief READY, being built) is not on main.
Build on its brief (`briefs/361-session-helper.md` on `pkg/361-session-helper`) as written:
- **A** (`:51-91`): one managed helper per supervisor, started in `Supervisor.start`, which this package's start
  follows.
- **B** (`:96-101`): the state packet's `world` (`starting`, `awake` or `off`), which "`screens` (package 3a) is its
  first reader".
- **E** (`:221-256`): the session's view token in the runtime file. "Starting the laptop home or the native home with
  the token is 3a's. So is the laptop home's half of the token's rotation."
- **G** (`:305-313`): output names at `wl_output` version 4, kept per output object, gone with the output.

So steps 2 and 3 start only once B361 is merged into main, token step included. What 3a needs that B361 does not
give is settled in decisions 2 and 3.

## Who owns which file

`linux-aresos` reads every `os/` change. `linux-hub` owns `helper.py`, `finder.py`, `town.py`, `paint.py` and the
helper's `screens` and two-screen return rule. `linux-desktop` leads the program.

| File | Change | Owner |
|---|---|---|
| `os/config/usr/libexec/aresos-home` | new entry, git mode `100755` | desktop |
| `os/config/usr/lib/aresos-home/aresos_home/surfaces.py` | new: the picture surface and where it shows | desktop |
| `os/config/usr/lib/aresos-home/aresos_home/process.py` | new: `take_token` and `Allocator`, moved | desktop |
| `os/config/usr/libexec/aresos-laptop-home` | those two definitions replaced by one import line | desktop |
| `os/config/usr/lib/aresos-home/aresos_home/helper.py` | `HomeView`; `HelperPeer` parameters: protocol, event callbacks | hub |
| `os/config/usr/libexec/aresos-shell` | `screens`; the two-screen return ignores the view `home` | hub |
| `os/config/usr/libexec/aresos-desktop` | diffs 1 and 2 | aresos reviews; built here |
| `os/ci/image-checks.sh`, `os/ci/overlay/checks.py` | the checks of part E | aresos |
| `mod/src/test/resources/shell-1.3/` | `screens-event.json` and its README line | hub |
| `os/tests/` | the tests below | as the code they test |

**Unchanged:** `os/config/usr/share/aresos/labwc/rc.xml` (layer surfaces get no window rule, LAPTOP-HOME `:525`;
its bare-desktop clicks, `:40-44`, stay as they are), `os/Containerfile` (its `cp -a` brings the new files in, as in
B362), `os/build.sh`, `os/.containerignore`, `os/packages.lock.json` (`gtk4-layer-shell` is pinned already), units.

## What to build

### A. `screens` in the helper (`linux-hub`'s part)

- **Capability `screens`, a named capability within `aresos-shell/1.3`.** Capabilities are negotiated by name, so it
  needs no minor bump: the helper stays at minor 3, and a reviewer should not ask for 1.4.
  - **The grant:** a desktop or a view whose hello says minor 3 and asks for it gets it when the helper tracks
    windows (`self.windows is not None`). Tracking is its only gate. `apps_state`'s gate also needs window
    activation (`self.activate_window`; `aresos-shell:3725-3726`, `:4017-4018` on B361's branch), which `screens`
    never uses. A client below minor 3, or one that did not ask, gets nothing new.
  - **Who gets the event:** only a connection that holds the grant, as `report_app_windows` filters its listeners.
    `emit_to` lets `screens` through to views as it lets `apps_state` (`:3631`; `:3922` on B361's branch).
- **The event,** in section 5's shape (`:399`): `{"world": ..., "screens": [...]}`. Everything in it is read from
  the primary tracker, `self.windows`. The catalogue's observer (`catalogue_windows`) holds no output names.
  - `world` is the last state packet's value (B361 B). Before any packet it is `off`: on B361's branch
    `supervisor_world` defaults to `'off'` (`aresos-shell:3543`, `:5550`, `:5644`), every new `seq` overwrites it
    (`:3638`), and a standalone helper stays `off`.
  - In 3a, `screens` has exactly one entry while a named output is known, and is `[]` otherwise.
  - `name`: the output's `wl_output` name (B361 G), from `self.windows.output_names`. On B361's branch the name
    event fills it (`:3301-3303`) and `Windows.output_gone` drops it (`:2913-2915`).
  - `home`: true.
  - `world`: true only while the top-level `world` is `awake` and the world's window is ready, not minimized and on
    this output. The world's window is a toplevel whose `owner` is `Windows.SHELL` (`self.windows.of(Windows.SHELL)`;
    `:2834`, `:2963-2967` on B361's branch). `aresos-desktop` is its app ID, not its owner. Its outputs are the
    toplevel's `outputs`, which `Windows.output` keeps from the compositor's `output_enter` and `output_leave`
    (`:2903-2911`, called at `:3318-3320` on B361's branch). A world's window with no output yet is not on this
    output, so `world` is false and the picture shows.
  - `covered`: today's rule (`Windows.covering`, `aresos-shell:3026` on B361's branch) applied to this output: a
    maximized or full-screen window on it, not minimized. A window whose outputs are not known yet counts as on it,
    as `covering` treats it. The covers, the black screen, the laptop home and the world's own window never count.
  - `bar`: `"none"`. `reserve`: false. No `waits` (package 7).
- **Which output** the entry names (decision 1, the interim rule): the output the world's window is on, else the first
  whose name starts with `eDP`, else the first the compositor announced. Only outputs with a known name count. A world's
  window on two outputs names the first of them in announcement order. If the chosen output's name is over 64
  characters or holds a control character, `screens` is `[]`: the helper never falls through to another output, and
  the home shows the picture on its own fallback.
- **Sent** after hello and whenever the payload changes: checked on hello and once per pass of the serving loop,
  sent only when it differs from what that connection last got (`conn.screens`, as `apps_state` keeps
  `conn.app_windows`). No per-pass set: a change between hello and the pass may send twice, the newer last
  (`linux-hub`, 2026-11-30). The first one goes out right behind the hello's reply, so a client can read both at once (part B).
  It carries no path, nonce or token.
- **The two-screen return ignores only the new home.** `closed_on_other_screen` (`aresos-shell:4761-4767`;
  `:5061-5067` on B361's branch) reads the world's outputs only `if self.views`, so any connected view stops the
  world's return when the app closed on another screen (used at `:4588`, `:4601`, `:4616`). From 3a the view `home` is
  connected in every session, so on two screens the world would no longer get the focus back.
  - The rule keeps counting every connected view except `home`. One constant beside `LAPTOP_HOME_APP_ID` (`:181`)
    names the views it ignores, today only `home`.
  - `self.views` is keyed `view:<name>` (`hello_client`, `:3692`; `:3980` on B361's branch), so the rule compares
    that key. A bare `'home' in self.views` never matches.
  - With only `home` connected, the world does what it does with no view. `laptop-home`
    (`aresos_home/helper.py:254`), the bench's `bench-health` (`os/ci/bench/agent.py:152`) and any other named view
    count as today, with or without `home` beside them.
  - 3b2 takes `home` out of the constant once the picture shows beside the world.
- **Example:** `mod/src/test/resources/shell-1.3/screens-event.json`, with a line in that folder's `README.md`. The
  helper's test checks that it sends that shape. No mod code changes.

### B. The view `home` (`aresos_home/helper.py`, the hub's module)

- **`HomeView`, beside `HelperView`** (`helper.py:186-312`). Hello: `major` 1, `minor` 3, `role` `view`, `view`
  `home`, the instance and token, `capabilities` `['views', 'screens']`, `requires` `['views']`. Then it only reads:
  each valid `screens` goes to the GTK thread through the scheduler, as `HelperView` publishes. No home file.
- **Read-only means what the program sends:** its hello and nothing after it. No `get_home`, `list_apps`, `open_app`
  or `view_focus`. The helper restricts nothing for the view `home` (Known limits).
- **How it gets `screens`:** `HelperPeer.read` drops events it does not know (`helper.py:147-154`). `HelperPeer` takes
  an optional mapping of event names to callbacks; `read` hands a named event to its callback, after the framing and
  protocol checks. With no mapping it behaves exactly as today. `HomeView` passes `{'screens': ...}`. No subclass.
- **The first `screens` is never lost.** The helper sends it right behind the hello's reply, so both can arrive in one
  read. `read` then resolves the hello's future and takes the next line without yielding (`helper.py:141-154`), so
  the callback runs before `HomeView` has looked at the reply.
  - Until it has checked the reply, `HomeView` keeps the newest valid `screens` and publishes nothing. That kept
    event belongs to this connection only: a new connection starts with none.
  - When it checks the reply: with the grant (`ok`, `minor` 3, and `screens` among the reply's `capabilities`) the
    kept one goes to the GTK thread at once. Without the grant it is dropped.
  - After the check each `screens` goes straight through, or is dropped when there is no grant.
  - The callback and the check run on the view's one worker loop, so they need no lock.
- **Checks on `screens`:** `world` is a string; `screens` is a list of at most 16 objects; `name` has 1 to 64
  characters; `home`, `world`, `covered` and `reserve` are booleans; `bar` is a string. A message that fails ends the
  connection, as any invalid message does in `HelperPeer.read` (`helper.py:140-155`). A `world` value it does not
  know counts as not awake (section 5, `:399`).
- **Reconnects** with `HelperView`'s delays (`helper.py:222`), only when the connection drops. A refused hello closes
  the connection, so it reconnects too. Each drop tells the GTK thread "no live screens".
- **No grant:** a hello whose reply does not grant `screens` keeps the view connected. It tells the GTK thread "no live
  screens", drops any `screens` it is sent, and keeps that until the connection drops. A helper's window tracking is
  fixed for its life (`aresos-shell:5213-5220`), so retrying would only churn connections.
- **`HelperPeer` takes its protocol string as a parameter** (today the constant `PROTOCOL`, `helper.py:16`, checked at
  `:145-146`). Its default stays `aresos-shell/1.2`. `HelperView` and the old laptop home behave exactly as before.

### C. The program (`linux-desktop`)

- **New entry `/usr/libexec/aresos-home`**, `#!/usr/bin/python3`, the program the supervisor starts. It sets the
  `ssl` entry before anything imports `asyncio`, and finds its modules with the old entry's path lines
  (`aresos-laptop-home:6-8`, `:30-35`). Its docstring says it is the desktop's native home.
- **Environment,** as the old entry handles it:
  - `take_token` reads `ARESOS_VIEW_TOKEN` and removes it and `LD_PRELOAD` (`aresos-laptop-home:48-54`);
  - `run` needs `XDG_RUNTIME_DIR`, else it prints exactly `aresos-home: runtime directory unavailable` and exits 1;
  - it pops `ARESOS_SHELL_SOCKET` (default `$XDG_RUNTIME_DIR/aresos/shell.sock`), `ARESOS_DESKTOP_INSTANCE` and
    `ARESOS_LAUNCH_NONCE` (`:441-448`), and parses no arguments.
- **Moved, not copied:** `take_token` and `Allocator` (`aresos-laptop-home:48-54`, `:131-151`) move byte for byte to
  `aresos_home/process.py`. The old entry imports it with `from aresos_home.process import *  # noqa: F401,F403`,
  first of its module imports, and defines neither any more. Nothing else in the old entry changes. The names stay
  readable on it, so `fixture_main`'s `program.take_token()` (`os/tests/laptop_home_headless.py:500`) keeps working.
- **Its own `load_gui`,** Cairo only, with the old one's defaults for `GDK_DISABLE`, `GSK_RENDERER` and `GIO_USE_VFS`
  (`:154-159`). It loads GTK 4, GDK, GLib, Gio and the layer library, and nothing for text or the town.
  - **The preload first.** Before it imports GTK (the first thing `load_gui()` does), it checks `/proc/self/maps` for
    `libgtk4-layer-shell.so`: the library must already be loaded by the preload. A library loaded after GTK may leave
    an ordinary toplevel (LAPTOP-HOME `:293-295`), which would take keys, show in Alt+Tab and count as an app window
    (`aresos-shell:2947-2955`). Without it, it prints one line, draws nothing and exits 1.
  - Then, without the layer library, without Wayland, or without a layer-shell protocol (`is_supported()`; version 1
    has all it uses, as in `aresos-indicator:383-386`), it prints one line, draws nothing and exits 1.
- **The application:** `Gtk.Application`, `NON_UNIQUE`, application ID `aresos.home`. It calls `hold()`, so it lives
  on with no surface. SIGTERM quits it with status 0 (as `aresos-laptop-home:430`).
- **Its end is labwc's end.** When its Wayland connection ends, it exits: GTK ends the process on a lost display, and
  the program neither catches that nor outlives it. That is its normal end at logout; the supervisor never ends it
  first (part D).
- **The picture surface** (`aresos_home/surfaces.py`):
  - one `GtkWindow` as a layer surface: namespace `aresos-picture`, layer background, anchored on all four edges,
    exclusive zone -1, keyboard mode none, undecorated (section 12, `:1648`);
  - its input region is the whole surface (GTK's default), so a click lands on it and does nothing;
  - it shows one flat colour, `#0d0d10`, look A's outline: `look.py`'s `SHADOW`, not a second constant. A flat colour
    needs no pycairo. Use a CSS background or a drawing area, whichever measures less `Pss_Anon`.
- **Where it shows, 3a's rule.** Worked out again on every `screens`, on every "no live screens", and on every change
  of GDK's monitor list:
  - With live `screens` and an entry (the first with `home` true, else the first) whose `name` is a GDK monitor's
    connector, the picture is on that monitor. There is no surface while the top-level `world` is `awake` and the
    entry's `world` is true (section 7, `:914-918`).
  - In every other case the picture is on the fallback monitor: the first whose connector starts with `eDP`, else the
    first in GDK's list. Reason: the picture lies under every window, so showing it when unsure costs memory and never
    hides anything (decision 6).
  - At most one surface. A move to another monitor destroys the window and makes a new one. With no monitor at all
    there is no surface, and the program waits.
  - The `Allocator`'s trim runs once, 2 s after each surface change (as the old `SETTLE_MS`, `:126`).
  - One stderr line per surface change, naming the GDK monitor's connector, never text from the helper. Never a token
    or a path.

### D. The supervisor's start (`aresos-desktop`; `linux-aresos` reads both diffs)

On top of B361's `Supervisor.start` and `start_helper`. Every `os/tests` test stands in for `systemd-run` and
`systemctl`, as `test_aresos_guardian_loop.py:48` and `:62` do.

**One path for every attempt, the first included, and no part of it waits in the loop** (B361's rule 5). An attempt
is a chain of child processes: the query, the kill when it is needed, then `systemd-run`. The serving loop watches
each by pidfd (`Loop.watch_child`, `:4186-4189`), and each has a bound in `pending()`. Nothing on this path calls
`subprocess.run`, waits for a child or sleeps: not in `start()`, not in `tick()`, not in a handler. `scope_result`'s
blocking call (`:3851-3862`) is no precedent for it. While a step is held, the loop goes on answering `status`, the
wrapper's `jvm_start` (`on_jvm_start`; the wrapper waits 10 s for it, `aresos-desktop-java:85`), the helper's acks
and the session's end.

**Diff 1: the attempt.**
- **The command,** in the form of Prism's scope (`aresos-desktop:1036-1044`):
  `systemd-run --user --scope --quiet --collect --slice=aresos.slice --unit=aresos-home.scope
  --property=MemoryHigh=640M -- /usr/bin/env LD_PRELOAD=/usr/lib64/libgtk4-layer-shell.so.0 /usr/libexec/aresos-home`.
  - The slice, `--collect` and `MemoryHigh=640M` match the desktop and game scopes (`:1038`, `:1059`) and LAPTOP-HOME
    (`:319`), as `linux-aresos` confirmed (decision 8). In `--scope` mode the child keeps the caller's environment, so
    the token travels by environment.
  - The preload is LAPTOP-HOME's (`:293-296`). It sits after `--`, so `systemd-run` never loads it, and is left out
    when the file is missing, as `aresos-level:138` does (the home then exits 1, part C).
  - `--collect`, so an ended scope never blocks the name. The fixed unit name keeps a second home from starting.
- **The environment:** `session_environment` (`:1081-1085`) plus `ARESOS_DESKTOP_INSTANCE`, `ARESOS_VIEW_TOKEN` (B361's
  runtime token) and LAPTOP-HOME's two vendor pins (`:313-318`; the values are in
  `os/tests/laptop_home_headless.py:28-31`). Never the nonce, the status FD or the home file. The token never goes on
  a command line or into `--setenv`. The query and the kill get `session_environment` alone.
- **The process:** stdin and stdout to `/dev/null`; stderr inherited, as the helper's is; `cwd` his home;
  `close_fds=True` (Popen's default, written out), so it holds only descriptors 0 to 2 and never keeps the helper's
  status socket open past the supervisor; `start_new_session=True` and no parent-death signal, because it outlives the
  supervisor (section 4, `:267`). The query and the kill die with the supervisor instead (parent-death signal
  SIGKILL, as B361 gives the helper).
- **What the supervisor keeps** (the names may change, the shape may not):
  - `home_due`: when the next attempt is due;
  - `home_step`: `query`, `kill` or `launch` while that step's child runs, with `home_step_by`, its bound;
  - the home it watches (its own child, or an adopted pidfd), when that started, and the count of ends;
  - `home_kill_at`: the rotation's SIGKILL (diff 2).

  From `start()` on, exactly one of three holds: `home_due` is set; a `query` or a `kill` runs; a home is watched
  (still in `launch`, running, or being rotated). So at most one attempt is in flight, adoption included, and an
  adoption can never race a fresh start.
- **The home's own gate** (`home_wanted()`): labwc is there (`labwc_gone` is not set), the session is not ending
  (`session_over` is None), and the state is not STOPPING. In `start()` the state is still None, which bars nothing.
  - It is not the game's admission, and `blocked()` is never asked. The game's admission stays closed in RECOVERY
    (also `quit`, after `aresos-desktop stop`, with the world `off`), SETUP and AUTH_REQUIRED. Those are the states
    where the home matters most: there it keeps running and keeps being restarted, as in every world state.
  - STOPPING also covers an ordinary `stop` or `restart` and a logout that is called off. So a missing home stays
    eligible: `home_due` is kept through STOPPING and only left out of `pending()`. While starts are barred,
    `pending()` holds no `home_due`, so no expired deadline spins the loop. The retry resumes at the first `tick()`
    after the supervisor leaves STOPPING, for any state.
  - A real logout or shutdown never leaves STOPPING: the session ends, and the home ends with labwc.
- **An attempt, step by step.**
  1. **It begins** in `home_attempt()`, which does nothing unless `home_due` is set and a start is wanted. It clears
     `home_due` and spawns the query (diff 2). It has two callers:
     - `start()`, once, right after `watch_session()` (on B361's branch `start_helper()` is at `aresos-desktop:1846`,
       `watch_session()` at `:1850`): it sets `home_due` to now and calls `home_attempt()`. So the first attempt is
       issued on both the adopted and the fresh path, before `resume_stop()`, `account_for()` and anything of Prism's
       (section 6, `:492`), and it completes after `start()` has returned. Never inside `start_helper()`: that runs
       again on every helper restart, and a helper restart never starts a home. It needs no pin file and no
       instance, so G2 can move the pin check behind it later (section 13, `:1822`, `:1837`);
     - `tick()`: `pending()` lists `(home_due, home_attempt)`, and only while a start is wanted.
  2. **The query's result** comes through the loop's watch on its child (`on_home_query`). The gate is asked again
     first, whatever the result. If no start is wanted any more, the attempt is dropped: nothing is adopted,
     signalled or started, nothing is counted, and `home_due` is now. Otherwise diff 2 decides: adopt, rotate, kill,
     or start.
  3. **The kill's result** (`on_home_kill`, through its watch): whatever its status, one log line and a failed start.
  4. **`systemd-run`** is spawned with the command above, and its child is watched as the home from the spawn.
     `systemd-run --scope` waits for the scope's job before it execs the home, so a living child proves nothing yet.
     Its bound is 10 s after the spawn, as the wrapper's `SCOPE_WAIT` for the game's scope
     (`aresos-desktop-java:53`, `:299-304`). Then one check, with diff 2's reads and its rig seam: the child's
     `/proc/<pid>/cmdline` is the home's and its `/proc/<pid>/cgroup` names `aresos-home.scope`. If so, the step is
     over and the home runs. If not, a failed start. If the watched child ends before the bound (`systemd-run`
     failing at once, for example because the unit name is taken, or the home ending early), that end closes the
     step: one counted end, `home_step_by` is cleared, and nothing reads `/proc` of the reaped child (recheck 1,
     SHOULD 2).

  The gate is asked again before every further action: on the query's result, and before a plain start that
  follows a failed or timed-out query (recheck 1, SHOULD 1). A kill's result and a `systemd-run` bound only count an
  end, and the gate holds back the retry.
- **Each step's bound.** `pending()` lists `home_step_by`: 2 s for the query and for the kill, 10 s for
  `systemd-run`. A query or a kill still running then gets SIGKILL, and so does a `systemd-run` child that is not
  the home. The step ends there, in the deadline's own action, so no expired deadline stays in `pending()`. An exit
  that arrives later is only reaped, as `Loop.on_helper` does for a helper that was ending. A timed-out kill or
  `systemd-run` is a failed start. A timed-out query is a failed query: a plain start follows if the gate still allows one, not a counted end.
- **Ends and waits.** A failed start and the end of the watched home (`on_home_exit`, through the loop's watch) are
  both an end: one log line with the status and the next wait, and `home_due` is set that far ahead. The waits are
  2, 10 and 30 s after the first three ends, then 60 s each time, forever (section 4, `:271`). A home that ran 60 s
  resets the count before its end is counted (decision 5). The first attempt waits for nothing. The wait is
  `home_due`, never a sleep. The waits and the bounds are module constants, so the loop rig can shorten them.
- **Errors:** every error on this path (`OSError`, `ValueError`, `subprocess.SubprocessError`) is caught and logged
  in one line. It counts as an end, unless diff 2 names another outcome: a failed query leads to a plain start, and
  an environ that cannot be read leads to the rotation. Nothing escapes `start()`, `tick()` or a loop handler to end
  the supervisor: the keeper's limit of five ends in ten minutes (`aresos-desktop:4612-4627`) would then stop every
  world.
- **Never part of readiness:** no state, window, latch or readiness line follows from it (section 12, `:1385`). One
  log line per start and per end, with the status and the next wait.
- **It outlives the supervisor:** `Runner.end_children` (`:4061-4099`) leaves the home running, also one still
  inside `systemd-run`. At a logout or shutdown the supervisor neither ends it nor restarts it: labwc's end closes
  its Wayland connection and it exits (part C).

**Diff 2: the query, adoption and the token.**
- **The query,** one child: `systemctl --user show aresos-home.scope --property=ActiveState --property=ControlGroup`.
  Its output is read once, after it has exited, from a non-blocking pipe (at most 4096 bytes).
  - It fails (it cannot be spawned, a non-zero status, output that cannot be parsed, or its bound): one log line,
    then a plain start (the attempt's step 4), not a counted end. The unit name still stops a second home.
  - No scope: any `ActiveState` other than `active` (not loaded, inactive, failed, activating, deactivating) means a
    plain start. If the name is still taken, `systemd-run` fails at once and that is a counted end.
  - An active scope: the adoption check.
- **The adoption check** reads small files only, in the handler, in this order:
  1. the scope's `cgroup.procs` lists exactly one PID;
  2. a pidfd opens on it;
  3. `/proc/<pid>/cgroup` names that scope (as `game_cgroup_matches` does, `:1063-1066`), and `/proc/<pid>/cmdline`
     is exactly `/usr/bin/python3 /usr/libexec/aresos-home`;
  4. it started after this session's labwc: its start ticks are later than labwc's, read from `LABWC_PID` as
     `session_key` does (`aresos-desktop:3238-3250` on B361's branch). Skipped when that names no live process;
  5. only now is its initial `ARESOS_VIEW_TOKEN` read from `/proc/<pid>/environ`, and not compared yet;
  6. after all reads the pidfd still shows a living process, as `Runner.watch_labwc` checks (`:4044-4065` on B361's
     branch). So every read was about the process the pidfd names, and a reused PID is never compared or signalled.
- **What it finds,** the first that applies:
  - **Gone.** The process or its scope ended during the check: a file is missing or the process is not found
    (`FileNotFoundError`, `ProcessLookupError`), or 6 fails. An ordinary end: one log line, counted, the next wait.
    No kill, no rotation, and never a token match.
  - **Present but not adoptable.** 1, 3 or 4 does not hold, or any other error in 1 to 4. The kill:
    `systemctl --user kill --signal=SIGKILL aresos-home.scope`, then a failed start (the attempt's step 3). A hung
    home left from an earlier session ends this way.
  - **The home with this session's token** (equal to `self.view_token`, the runtime file's, by
    `hmac.compare_digest`): adopted. Its pidfd is watched instead of starting another, and it counts as one that
    has run 60 s.
  - **The home with another token:** a different value, none, or an environ that cannot be read while the process
    lives. The rotation.
- **The comparison is the only test for an old token** (decision 3a). The supervisor keeps no new-token flag:
  B361's `start()` writes a new token to the runtime file before it starts anything (`aresos-desktop:1839-1844` on
  B361's branch), so a supervisor that dies right after leaves an old home that only the comparison finds. The token
  is compared only: never shown, never logged, never put in an assertion message.
- **The rotation** (B361 E `:255-256`; LAPTOP-HOME `:379-381`): the supervisor watches the adopted pidfd only to end
  it. SIGTERM through the pidfd, then SIGKILL 1 s later from `home_kill_at` in `pending()`: a signal through the
  pidfd, no subprocess (as `helper_kill_at` and `kill_helper`; covers end the same way, `end_later`, `:3990-3996`,
  and `kill_covers`, `:4036-4047`). Its end sets `home_due` to now and is not counted. A signal that finds the
  process gone (`ProcessLookupError`) is no error. If the SIGTERM itself found it gone, nothing was rotated and its
  end is an ordinary end.
- **The rig's seam.** The loop rig has no real scope. Two `Runner` attributes are its seam: the cgroup root
  (`/sys/fs/cgroup`) and the command to match. The rig points them at its own folder and stand-in home. The
  `/proc/<pid>/cgroup` checks (here and at `systemd-run`'s bound) run only when `Runner.real`, as the game's does
  (`:2247`).

### E. The checks (`linux-aresos`)

`os/ci/image-checks.sh`, beside B362's blocks:
- the 362 block (`:906-922`): `home_files` gains `process.py` and `surfaces.py`, and `/usr/libexec/aresos-home` is
  `regular file root:root 755`;
- the 53f block's import check (`:926-941`): the old entry's `expected` set gains `aresos_home.process`;
- a new block: `/usr/libexec/aresos-home` loaded as `ares` with `env -i HOME=/tmp PATH=/usr/bin`. Every loaded
  `aresos_home` module comes from `/usr/lib/aresos-home/aresos_home/`, and none of `town`, `paint` or `finder` is
  loaded. Its `load_gui()` gives GTK 4 with the Cairo renderer, and with the preload it has the layer library;
- the decoy loop (`:965-983`) also runs `aresos-home`, which must print exactly
  `aresos-home: runtime directory unavailable` and exit 1;
- the pinned `LAPTOP_HOME_LAYER` heredoc (`:998-1008`) keeps its text (`os/tests/test_r29_image.py:57-58` reads it).

`os/ci/overlay/checks.py`, `desktop_session` (`:85-148`; a fresh VM in SETUP):
- **the home's own wait.** The function's loop ends once `status` answers and Prism is there (`:87-95`), which can be
  while the home is still inside `systemd-run`. So the home gets a wait of its own, whatever the session's state:
  up to 60 s, on a fresh process list each try, until the next line holds. Then the other lines are checked;
- exactly one process `/usr/bin/python3 /usr/libexec/aresos-home`, as uid 1001, in `/aresos.slice/aresos-home.scope`;
- its initial environment has `ARESOS_DESKTOP_INSTANCE` and `ARESOS_VIEW_TOKEN` equal to the runtime file's
  `instance` and `view_token`, and `LD_PRELOAD` naming the layer library, but no `ARESOS_LAUNCH_NONCE`;
- among uid 1001's processes, only the helper and the home have `ARESOS_VIEW_TOKEN` in their initial environment;
- the token is compared, never shown. Failure messages show PIDs and command lines only (B361 E).

## Steps

One fresh builder per step, about 80 tool calls at most. Each step:
- merges `main` in first;
- commits small logical commits with the trailer `Codex-Model: <the model and effort you ran>`, for example
  `gpt-6.2-sol high` (a Claude builder uses its own attribution lines);
- pushes `pkg/365-home-black`;
- keeps `reviews/365-home-black/PROGRESS.md` true: done, left in order, what the code doesn't show, the base commit,
  the numbers;
- stops after its step.

Evidence goes in `reviews/365-home-black/evidence/`. That folder is gitignored (`.gitignore:29`), so add its files
with `git add -f`. Scripts stay in `.work/365/`.

1. **The program.** Parts B and C, with their tests (below). It needs nothing of B361. Get the layer library as B362's
   step 2.3 did (`briefs/362-home-split.md:287-300`), into `.work/365/layer/`.
2. **`screens` and the return rule in the helper.** Part A, once B361 is on main. `linux-hub` confirmed part A's text
   (decision 7) and reads this step's diff before step 3 starts.
3. **The supervisor.** Part D, once B361 is on main with its token step. It is the largest step. If it does not fit
   one run, stop once the supervisor's code and the `FakeRunner` tests are green and pushed, and list the loop tests
   as left in PROGRESS.md for the next fresh builder.
4. **The checks and the whole path.** Part E, the end-to-end check, and the header docstrings of `aresos-shell`
   (`screens` within 1.3) and `aresos-desktop` (the native home's start).
5. **Memory, hosted runs, the report.** Write `reviews/365-home-black/REPORT.md` in `AGENTS.md`'s format, with a
   section for `linux-aresos` (new image paths, both diffs) and one for `linux-hub` (`HomeView`, `screens`, the
   return rule). Delete PROGRESS.md and list what is left in `.work/365/`. A Claude builder cannot create `REPORT.md`:
   it leaves the text in PROGRESS.md, and the lead commits it. The lead opens the PR. If none exists by then, open one
   into `main`.

## Tests and proof

Run each module alone: `python3 -m unittest discover -s os/tests -p '<module>'`.

**Step 1.**
- **New `os/tests/test_aresos_home.py`,** and a harness `os/tests/home_headless.py` beside the old one:
  - units: the hello `HomeView` sends, and that it writes nothing else over a whole connection; each `screens` check;
    `HelperPeer` with no event mapping unchanged; "no live screens" after a drop or a refusal, each followed by a
    reconnect, and after a hello without the grant, which stays connected and does not reconnect; the rule of part C
    as a pure function (live `screens` or none, monitor connectors, which monitor or none); the environment (token and
    `LD_PRELOAD` gone in Python's and libc's view, as the old harness checks at `laptop_home_headless.py:496-501`,
    the nonce popped); no layer library means one line and status 1.
  - the first `screens`: the hello's reply and the event in one socket write, with no later update. With the grant
    that `screens` reaches the GTK side. With a reply that lacks the grant, the same write leaves "no live screens"
    and the event is never published.
  - headless, in a private labwc with `LAPTOP_HOME_REQUIRE_HEADLESS=1`, the layer library and a stand-in helper that
    speaks 1.3. Reuse the old harness's isolation (`laptop_home_headless.py:128-228`) without changing what it does
    for the laptop home:
    - the surface: background layer, keyboard mode none, all four anchors, exclusive zone -1, namespace
      `aresos-picture`, on the named output. A `grim` screenshot taken from inside the fixture has `#0d0d10` in every
      pixel;
    - `screens` with the world awake on that output: no surface, and no `gdk-wayland` mapping left in the home's
      `/proc/<pid>/smaps`, read directly. The world off again: the surface is back;
    - no helper, a lost helper, and `screens` not granted: the picture is up on the fallback output;
    - two outputs (`WLR_HEADLESS_OUTPUTS=2`): one surface, on the entry's output;
    - a click on the picture while a `foot` window has the keyboard: `foot` keeps it;
    - no preload, and the harness's `libm.so.6` preload instead of the layer library: one line, exit 1, and no window
      of any kind appears (no toplevel in the compositor's window list, no layer surface);
    - SIGTERM: status 0;
    - the private labwc ended: the program exits within 5 s.
- **Unchanged and green:** `test_aresos_laptop_home.py`, `test_aresos_laptop_home_native.py` (with the layer library and
  `LAPTOP_HOME_REQUIRE_HEADLESS=1`), and `test_aresos_shell_guardian.py -k test_the_names_the_three_programs_share`.

**Step 2.** In the helper's closest modules (for example `test_aresos_shell_windows.py`, `test_aresos_shell_views.py`
and `test_aresos_shell_open_apps.py`, which reads the 1.3 examples):
- granted only to a 1.3 hello that asks for it, with tracking. Granted with tracking but no window activation (no
  seat), where `apps_state` is not;
- each field's rule, also with no named output (`[]`), with the world's window minimized, with a maximized app, and
  with the covers, the black screen, the laptop home and the world itself not covering;
- the interim rule's edge cases: the world's window on two outputs or on none yet, a chosen name that fails the
  filter (`[]`), and `covered` for a window with no outputs yet;
- the two-screen return: a new test beside `test_last_window_output_controls_return_for_reviewed_and_discovered_apps`
  (`os/tests/test_aresos_shell_views.py:756-795`) runs its rows with each set of views:
  - no view, and `home` only: the no-view outcomes;
  - `laptop-home`, with and without `home`: today's outcomes with a view;
  - a named 1.2 view that is not the laptop home (`bench-health`), with and without `home`: today's outcomes with a
    view.

  The existing test and its assertions stay as they are;
- sent after hello and on change, never resent unchanged;
- `world` is `off` before any packet;
- 1.2 views and the mod get nothing new;
- the example matches;
- `HomeView` against the real helper in process gets `screens`.

**Step 3.** In `test_aresos_desktop.py` (its `FakeRunner`; each step's result is fed by hand) and
`test_aresos_guardian_loop.py` (the real loop; stand-ins for `systemctl`, `systemd-run` and the home; shortened
numbers):
- the order: the helper, then the home's query (right after `watch_session()`), then Prism. `systemd-run` goes out
  only when the query has answered;
- the command, the environment (token and instance; no nonce, status FD or home file) and the preload after `--`.
  The query and the kill carry no token;
- one attempt at a time: while a step runs, a home is watched or one is being rotated, `pending()` holds no
  `home_due`, and nothing begins a second attempt (a helper restart, `retry`, a change of state);
- the waits 2, 10, 30, 60, 60, and the reset after 60 s;
- each bound. A query still running after 2 s gets SIGKILL, and a plain start follows, not counted. A kill still
  running after 2 s gets SIGKILL and counts. A `systemd-run` child that is not the home after 10 s gets SIGKILL and
  counts; one that is the home runs on. A late exit is only reaped, and no expired deadline stays in `pending()`;
- **held steps, in the loop:** the stand-in `systemctl` held in the query, then in the kill, and the stand-in
  `systemd-run` held; each once for the first attempt and once for a restart, and each held longer than the test
  waits. While the held child still runs, `status` answers, the stand-in game is admitted (`jvm_start` answered
  inside the wrapper's 10 s) and its world becomes ready. This is `linux-aresos`'s test of a restart stalled in
  `systemctl`, for all three steps. Then the bound ends the step as above;
- the gate:
  - no attempt when `start()` finds labwc gone, and a recycled helper begins none;
  - a home that ends during `aresos-desktop stop`: while the supervisor is in STOPPING, `pending()` holds no
    `home_due` over repeated `tick()`s (no busy loop). Once it settles in RECOVERY `quit`, the attempt begins, and
    later ends there are restarted too;
  - a supervisor that replaces one during a logout, with the logout's admission block still on disk: the query goes
    out in `start()`. When `resume_stop()` calls the logout off, the home is adopted or started. When the stop goes
    on instead, the query's result is dropped, and the attempt begins again once the state leaves STOPPING;
  - a session that ends (`session_over` set, or labwc gone): a result is dropped and nothing begins again;
  - a query that times out while labwc is gone, the session is ending or the state is STOPPING: nothing is started
    (recheck 1, SHOULD 1);
  - a home that ends in SETUP, and one that ends in AUTH_REQUIRED, is restarted at the normal wait (recheck 1,
    SHOULD 3);
  - a `systemd-run` child that exits at once (the unit name taken): one counted end, the bound cleared, no later
    second end and no `/proc` read of the reaped PID (recheck 1, SHOULD 2);
- `end_children` leaves the home running;
- adoption: exactly one process with the home's command line and this session's token means no second start, and
  its end restarts with "status unknown";
- the rotation: another token, no token, or an environ that cannot be read while the process lives means SIGTERM,
  SIGKILL 1 s later from `tick()`, and a fresh start, not counted. The same in a supervisor whose own `start()`
  made no new token (the one before it wrote a new token and died). No rotation for an equal token;
- gone: a process or scope that vanishes at each read of the check, or whose pidfd shows the end after the reads,
  is an ordinary end: no kill, no rotation, and no signal to a PID. The same when the rotation's SIGTERM finds the
  process gone;
- present but not adoptable (two processes, another command line, started before this session's labwc): one
  `systemctl kill --signal=SIGKILL`, counted as an end, and an attempt at the next wait;
- a failed query (it cannot be spawned, a non-zero status, output that cannot be parsed) means a plain start;
- a `FakeRunner` that raises at each other point of the path (the kill's and `systemd-run`'s spawns, each read of
  the adoption check, the check at `systemd-run`'s bound, each signal, each deadline's action): one log line, the
  outcome part D names for it, and Prism still starts. Nothing escapes `start()`, `tick()` or a handler;
- the token in no log line;
- in the loop: kill the stand-in home and it is back 2 s later; replace the supervisor and the new one adopts it and
  starts no second one; replace it after the runtime file's token was changed to another valid one, and the home is
  rotated; the stand-in home holds only descriptors 0 to 2.

**Step 4.**
- **Shell checks:** `bash -n os/ci/image-checks.sh`. Compile each changed heredoc with `compile()`, as
  `test_r29_image.py` does. Then `test_r29_image.py` and `test_shell_assertions.py`: a capture of an expected failure
  is where a bare `!` slips in (`os/tests/test_shell_assertions.py:15-19`).
- **The end-to-end check:** new `os/tests/check_aresos_home.py`, explicit and never imported by discovery, in the
  style of `check_aresos_shell_headless.py`: its own labwc, runtime, HOME and session bus. It runs the real helper
  under a stand-in supervisor end (B361's socket pair) and the real `aresos-home`, started directly with the check's
  token and the layer library, never through `systemd-run`. Cases:
  - state `world: off`: a `grim` screenshot is `#0d0d10` in every pixel;
  - a stand-in world (`foot --app-id aresos-desktop`, maximized) with state `awake`: the home logs that the surface
    left, and its `gdk-wayland` buffers leave its `smaps`;
  - state `off`, or the stand-in closed: the picture is back;
  - the helper killed: the picture stays. Once a new helper is up, `screens` arrives again;
  - the `wl_output` version labwc offers;
  - the stacking, with labwc run on a config folder holding a copy of the image's `rc.xml`, so its window rules apply
    (the other harnesses run without them; the world's `ToggleAlwaysOnBottom` is at `rc.xml:53`). State `starting`
    (the picture up): the stand-in world maximized, and then a plain `foot` window, each show their own pixels in a
    `grim` shot, not `#0d0d10`.

**Step 5.**
- **Memory, in anonymous memory.** Total `Pss` moves with shared-library accounting on a live desktop (board T639), so
  it is reported, not judged.
  - Sampler `os/tests/home_memory.py`. The figure is `Pss_Anon` from `/proc/<pid>/smaps_rollup`, at rest after a
    redraw. It reuses `laptop_home_memory.sample()` unchanged and reads `Pss_Shmem` from the same `smaps_rollup`
    itself; the old sampler's module is not edited. The set-up is that sampler's: a private 1920 × 1080 headless labwc
    with `/dev` masked.
  - First delete every `__pycache__` under `os/config`, for B362's reason (`briefs/362-home-split.md:326-337`).
  - In one sitting, alternate five runs of `aresos-home` and five of the laptop home
    (`python3 laptop_home_memory.py --runs 1`, which samples 15 s after one redraw, `laptop_home_memory.py:6-10`). For
    `aresos-home`, a stand-in helper sends one entry with `world` false; after the first frame the harness switches its
    private output to another mode and back with `wlr-randr`, so the picture redraws. Two mode requests can finish
    before the home commits a frame, so the harness first observes a frame the home drew at the restored mode
    (through its fixture, never by sleeping), and samples 15 s after that frame. Record both methods in the report.
  - **Pass:** `aresos-home`'s median `Pss_Anon` over its five runs is at most the laptop home's median over its five.
  - Then, in each `aresos-home` run, the stand-in sends the world awake on that output. Report `Pss`, `Pss_Anon` and
    `Pss_Shmem` 15 s later, and check then that no `gdk-wayland` mapping is left in `/proc/<pid>/smaps`, read
    directly: `sample()`'s `buffers` counts only mappings with a non-zero `Pss` (`laptop_home_memory.py:49`). That
    is the new resting cost in the Minecraft style.
  - No GPU driver may be mapped (`sample()` refuses one).
  - If the bound fails, stop and report the numbers and the largest mappings. Don't tune code to meet it.
  - The old laptop home's guard (T639) is not changed here.
- **Hosted runs,** as B362's step 2.8 (`briefs/362-home-split.md:339-355`):
  - commit and push everything first, and record the pushed head;
  - then dispatch `gh workflow run "OS image" --ref pkg/365-home-black -f checks_only=true` and `-f check_build=build`.
    The build is a throwaway image, never published, and runs part E's image and VM checks;
  - both runs' head SHAs must equal the pushed head. Write both run ids and the head into the report, marked
    pending, push that, and stop. Don't watch the runs inside the turn: each poll rereads the whole context, and
    Codex is scarce (`mac-capacity`, 2026-11-30). The lead watches them from a shell loop and records the results;
    a fresh short run fixes a failure;
  - at most two dispatches of each kind.

**Left for a VM or the laptop,** listed in the report: the picture behind Prism's real sign-in window; a supervisor
restart under a real session (the home adopted, not doubled); the home killed in a real session and back after 2 s.

## Known limits

Low harm under the bar. Copy each into the report with its reason.
- **One output.** With a monitor plugged in, only the entry's output gets the picture. The other stays as today, as
  section 12 accepts until 3b1 (`:1508`). With the world on the monitor, the picture shows on the panel while the
  world restarts, moves to the monitor when the world's window returns there, and leaves once the world is awake:
  the interim rule follows the world's window.
- **The picture comes back after the world leaves, not before** (section 7, `:914`). For a moment the compositor's
  bare background can show. Showing it first needs the supervisor to say so before a stop (packages 7 and 8).
- **A home that cannot draw** (no layer library) exits and is tried again every 60 s for the session, with one log
  line each time.
- **A home whose scope did not end** (stuck in the kernel) keeps the unit name. Every attempt finds it present and
  not adoptable, SIGKILL cannot end it, and the attempts go on at 60 s, one log line each. Nothing else can be done
  from user space.
- **A stop defers the home's restart.** A home that ends while a `stop`, a `restart` or a logout that is called off
  runs comes back only when the supervisor has left STOPPING, at most the stop's 60 s later (`STOP_BUDGET`). Until
  then the bare background can show where the game has closed. One gate for every kind of stop keeps the rule
  simple, and a home rarely ends in just those seconds.
- **STOPPING can outlast a stop.** B361's supervisor can stay in STOPPING `session` while the session lives on: a
  SIGTERM to the supervisor alone, or a replacement that finds a logout block after the game ended (`linux-aresos`
  fixes the second for R30). A home that ends there is not restarted until the state changes, but no game starts
  there either, and the power button or the recovery key gets out (recheck 1, NIT 4).
- **The helper does not hold the view `home` to reading.** "Read-only" is what `aresos-home` sends: its hello and
  nothing more. The helper accepts `open_app` and `view_focus` from every authenticated view, and the session's one
  view token lets its holder claim any view name. Refusing them for `home` would stop nobody, so nothing is added.
- **A `systemd-run` still waiting for its scope when the supervisor ends is left behind:** no bound outlives the
  supervisor. If systemd answers later, it becomes the home and the next supervisor adopts it, or it fails on the
  unit name and exits.
- **The rotation's fresh start can race the old scope.** It can go out before systemd has collected the old
  `aresos-home.scope`. That attempt finds the scope present and not adoptable, kills nothing that runs, counts as an
  end, and the home is back 2 s later. A 2 s bare background at most, once per rotation, which is rare.
- **A hung home outlives its labwc.** A home whose main loop hangs does not see its Wayland connection end, and the
  supervisor does not end it at logout (part D). It stays in its scope, using memory only. The next session's first
  attempt finds it present and not adoptable (it started before that session's labwc) and kills it; otherwise the
  user manager's own end takes it.
- **An adopted home has no exit status.** A pidfd on a process that is not the supervisor's child gives none, so its
  end line says "status unknown". Only the log loses the status; the restart is the same.
- **A new resting cost in every style:** the home runs with no surface while the world is up. This package measures
  it; section 6 estimated about 60 MiB (`:875`).
- **The picture costs about 8 MiB per 1920 × 1080 output** while it shows, and GTK may keep two (section 6, `:882`).
- **Clicks on the picture do nothing,** and labwc's bare-desktop rules (package 329) no longer see them where it lies.
- **The interim home output** of part A is not 23c's rule.
- **The old laptop home** stays as it is and nothing starts it, as today. Its view `laptop-home` on minor 2 keeps
  working (section 4, `:288`).

## Rules for this package

- `AGENTS.md` in full. Never merge, never push to `main`, never `--no-verify`, never force-push.
- Laptop safety as in `briefs/362-home-split.md:369-377`. The owner's real session runs on this laptop. Never touch
  it, `~/.local/state/aresos`, the running `aresos-desktop` or `aresos-shell`, `~/AresOS-try` or `hub-try`. Never set
  `WAYLAND_DISPLAY=wayland-0` or `DISPLAY=:0`. Every labwc is private.
- No test or check starts a unit in the laptop's user manager. `systemd-run` and `systemctl` are stand-ins in tests.
  The end-to-end check starts the home directly.
- Only the named `os/tests` modules, one at a time. Never `discover -s os/tests` without a pattern, and never
  `test_owner_update.py`. One headless run at a time. Take the memory runs while no Gradle build or client test runs
  (`~/.cache/aresos-dev/client-test.lock` free).
- `mod/` gets only the example and its README line. No mod build and no Minecraft client test.
- In anything committed, write `the owner`, never his name. Paths are repo-relative, home paths `owner`.
- The token and the nonce never appear in a log, a report, a test's output or an assertion message.
- **If unsure:** keep the old laptop home and every 1.2 view exactly as they are. Show the picture rather than leave
  the screen bare. Record the call under PLAN-GAP. Never change an assertion of an existing test.

## The bar for review

Decision 24 (`docs/design/CONTROL.md:348`, "The bar"): fix real harm. Low-harm edge cases go under Known limits with
the reason. For this package, real harm includes:
- a second home, or one that is never restarted: also after a stop, or a logout that did not end the session;
- a supervisor loop that waits on the home or on systemd at all, or that spins on an expired deadline;
- the token reaching any child but the helper and the home, or a log, a command line or a unit property;
- `LD_PRELOAD` reaching `systemd-run` or any other child;
- the home taking the keyboard, or covering a window;
- its failure touching readiness, a latch or the world;
- any change in what the old laptop home, a 1.2 view or the mod does.

## Decided by the lead (2026-11-29)

The answers to the questions below, with `linux-hub`'s and `linux-aresos`'s answers (2026-11-29). The builder follows
what is recorded here. The lead's decisions on review 2 are written into the parts, tests and known limits above.

1. **Which output:** the interim rule as written in part A (the world's window's output, else `eDP`, else the first).
   23c and 3b2 replace it.
2. **`wl_output` below version 4:** go ahead. `screens` is `[]` and the picture stays on the panel. If B361's step 3
   reports a version below 4, the lead tells `linux-hub` and `linux-aresos` before step 2 starts.
3. **B361's gaps:** (a) settled, and changed by review 2: no new-token flag, neither in B361 nor here. Adoption
   compares the adopted home's initial `ARESOS_VIEW_TOKEN` with the runtime file's token and rotates on a mismatch
   (part D, diff 2). That also covers a supervisor that died after it wrote a new token, which a flag kept in
   `start()` loses. `linux-hub` has been told, and B361 changes nothing. A restarted supervisor always starts a new
   helper, so the home reconnects on every supervisor restart, and is restarted only when its token no longer
   matches. (b) `world` before any state packet is `off`, as B361's code does (`linux-hub` confirmed; part A).
   (c) Step 1 may run before B361 merges.
4. **A new entry:** yes, `/usr/libexec/aresos-home`, with `take_token` and `Allocator` moved to `process.py`, never
   copied. Black needs none of the old entry's town, finder, decoder or fallback, and reshaping it would break B362's
   compatibility surface for code that leaves anyway. Section 4's "the program grows out of the laptop home" still
   holds at the level of the package: both entries use the same modules. The old entry and the helper's
   `LAPTOP_HOME_APP_ID` retire together once packages 4 and 6 replace its hotbar and typing line.
5. **The restart reset:** after 60 s of running, as B361's helper does.
6. **The picture when unsure:** yes, it shows.
7. **Part A's builder:** settled: this package's builder builds part A. `linux-hub` confirmed part A's text and reads
   step 2's diff before step 3. `HomeView` and `HelperPeer`'s protocol parameter are fine in its module.
8. **The scope's form:** settled: `linux-aresos` confirmed `aresos.slice`, `--collect` and `MemoryHigh=640M`, matching
   the supervisor's desktop and game scopes (`aresos-desktop:1038`, `:1059`). In `--scope` mode the child keeps the
   caller's environment, so the token by environment works as written.
9. **The memory gate:** relative to the laptop home in the same sitting is enough for 3a. An absolute guard follows
   with package 7's measurement on the laptop.

## Questions for the lead

1. **Which output does 3a's one entry name?** 23c's rule (any screen but the panel, the larger of two, a closed lid)
   needs sizes and the lid, which B361 does not read: its part G reads names only. *Recommended:* the interim rule of
   part A (the world's window's output, else `eDP`, else the first). It matches where the world shows today, and draws
   nothing new beside the world. 23c and 3b2 replace it.
2. **If labwc 0.9.6 offers `wl_output` below version 4,** B361 reads no names (its step 3 checks). *Recommended:* go
   ahead. `screens` is then `[]`, and the home falls back to the panel with the picture always up. That is safe and
   costs memory under the world. Decide before step 2 if B361 reports less than 4.
3. **Gaps in B361 for 3a.**
   - The rotation needs to know whether a running home holds this session's token. B361 E makes the token, but does
     not say how `Supervisor.start` tells. *Recommended then:* a flag. Decision 3(a) compares the tokens instead.
   - `world` before any state packet (a standalone helper, the first seconds of a managed one). *Recommended:* `off`.
   - Steps 2 and 3 need B361 on main. *Recommended:* step 1 can run now.
4. **A new entry, not a reshaped one.** B362's decision 2 left the rename to this step, and section 4 has the program
   grow out of the laptop home. *Recommended:* a new `/usr/libexec/aresos-home` beside the old entry. Black needs none
   of the old entry's town, finder, decoder or fallback. Reshaping it would break B362's compatibility surface and its
   tests for code that leaves anyway. The two shared helpers move to `process.py` rather than being copied. The old
   entry, and the helper's `LAPTOP_HOME_APP_ID` (`aresos-shell:181`), go together once packages 4 and 6 replace its
   hotbar and typing line.
5. **When do the restarts start over at 2 s?** Section 4 gives the waits, not a reset. *Recommended:* after a run of
   60 s, as B361's helper does (`HELPER_HEALTHY`). Otherwise four crashes a day leave a 60 s gap for the rest of the
   session.
6. **The picture when unsure.** With no live `screens`, the picture shows. *Recommended:* yes. It lies under every
   window, and the only cost is its buffers while the helper is away.
7. **Who builds part A?** *Recommended:* this package's builder, from part A as written. `linux-hub` confirms part A's
   text before step 2 and reads the step's diff before step 3.
8. **The scope's form** (`aresos.slice`, `MemoryHigh=640M`, `--collect`). It follows Prism's and the game's scopes and
   LAPTOP-HOME. *Recommended:* `linux-aresos` confirms in its read of diff 1. Gate 3's study reads the slices.
9. **The memory gate is relative:** no more anonymous memory than the laptop home in the same sitting. *Recommended:*
   enough for 3a. An absolute guard follows once package 7 measures all four programs on the laptop (section 6,
   `:885`).

## After the merge

The lead, not the builder, updates the notes where this brief differs from them:
- HOME-OUTSIDE section 10's 3a row: black only, and the dropped parts go to a later picture package;
- section 4's restarts: the reset;
- section 5's `screens` row: one entry in 3a, `bar` `"none"`;
- LAPTOP-HOME section 5's PLAN-GAP (`:394`): the rotation's half is done for `aresos-home`;
- LAPTOP-HOME section 6's start, stop and "then no more in this session" (`:562-572`): superseded by HOME-OUTSIDE
  section 4;
- HOME-OUTSIDE 3b2's row in section 10 (`:1181`) or section 7 (`:949-950`): until 3b2 the two-screen return rule
  ignores the view `home`. 3b2 lets it count like every other view, once the picture shows beside the world.
