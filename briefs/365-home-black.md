# 365: the native home with a black picture (package 3a, black only)

Board brief 365. The rest of package 3a in `docs/design/HOME-OUTSIDE.md` (section 10, `:1170`) after its first step,
the module split (B362, merged). Trimmed by the owner's direction for R30 (board T591: "the home without Minecraft,
done properly, no stopgap launcher") to its **black-only** form, as agreed between `linux-desktop`, `linux-hub` and
`linux-aresos`.

**Status:** drafted Sunday 2026-11-29 by a fresh Claude Opus agent for `linux-desktop`. **This brief's review:** one
Claude review, then one Codex review, then the build (`reviews/365-home-black/BRIEF-REVIEW-1.md`, `BRIEF-REVIEW-2.md`).
**Builder:** five steps (below), one fresh builder each. Recommended: Codex `gpt-6.2-sol` at `xhigh`, today's
workhorse, for rules, one small protocol event and tests on well-mapped code. The lead picks the model at launch.
**Package review:** a fresh read-only Codex context against this brief. `linux-aresos` reads every `os/` diff, the
supervisor's first. `linux-hub` reads `aresos_home/helper.py` and the helper's `screens`.

**Branch `pkg/365-home-black`, worktree `~/AresOS-365-home-black`,** from main `928eef0f`. B361 was read on its branch
at `fddfd445` (PR180, draft). Line numbers below are from those commits. If a file has moved since, follow the names.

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
  `linux-aresos` decided this start stays in 3a, as two small supervisor diffs it reads (part D).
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
give is in Questions 2 and 3.

## Who owns which file

`linux-aresos` reads every `os/` change. `linux-hub` owns `helper.py`, `finder.py`, `town.py`, `paint.py` and the
helper's `screens`. `linux-desktop` leads the program.

| File | Change | Owner |
|---|---|---|
| `os/config/usr/libexec/aresos-home` | new entry, git mode `100755` | desktop |
| `os/config/usr/lib/aresos-home/aresos_home/surfaces.py` | new: the picture surface and where it shows | desktop |
| `os/config/usr/lib/aresos-home/aresos_home/process.py` | new: `take_token` and `Allocator`, moved | desktop |
| `os/config/usr/libexec/aresos-laptop-home` | those two definitions replaced by one import line | desktop |
| `os/config/usr/lib/aresos-home/aresos_home/helper.py` | `HomeView`; `HelperPeer`'s protocol as a parameter | hub |
| `os/config/usr/libexec/aresos-shell` | `screens` | hub |
| `os/config/usr/libexec/aresos-desktop` | diffs 1 and 2 | aresos reviews; built here |
| `os/ci/image-checks.sh`, `os/ci/overlay/checks.py` | the checks of part E | aresos |
| `mod/src/test/resources/shell-1.3/` | `screens-event.json` and its README line | hub |
| `os/tests/` | the tests below | as the code they test |

**Unchanged:** `os/config/usr/share/aresos/labwc/rc.xml` (layer surfaces get no window rule, LAPTOP-HOME `:525`;
its bare-desktop clicks, `:40-44`, stay as they are), `os/Containerfile` (its `cp -a` brings the new files in, as in
B362), `os/build.sh`, `os/.containerignore`, `os/packages.lock.json` (`gtk4-layer-shell` is pinned already), units.

## What to build

### A. `screens` in the helper (`linux-hub`'s part)

- **Capability `screens`, in minor 3.** Offered to a desktop or a view that speaks minor 3 and asks for it, and only
  while window tracking runs, as `apps_state` is (`aresos-shell:3725-3726`). A client below minor 3, or one that did
  not ask, gets nothing new.
- **The event,** in section 5's shape (`:399`): `{"world": ..., "screens": [...]}`.
  - `world` is the last state packet's value (B361 B). Before any packet it is `off`.
  - In 3a, `screens` has exactly one entry while a named output is known, and is `[]` otherwise.
  - `name`: the output's `wl_output` name (B361 G).
  - `home`: true.
  - `world`: true only while the top-level `world` is `awake` and the world's window (owner `aresos-desktop`) is
    ready, not minimized and on this output.
  - `covered`: today's rule (`Windows.covering`, `aresos-shell:2921-2945`) applied to this output: a maximized or
    full-screen window on it, not minimized. The covers, the black screen, the laptop home and the world's own window
    never count.
  - `bar`: `"none"`. `reserve`: false. No `waits` (package 7).
- **Which output** the entry names: Question 1. Until the lead answers, the default is the output the world's window
  is on, else the first whose name starts with `eDP`, else the first the compositor announced.
- **Sent** once after hello and whenever the payload changes, at most once per pass of the serving loop, as
  `apps_state`. It carries no path, nonce or token. A name over 64 characters or with a control character is left
  out.
- **Example:** `mod/src/test/resources/shell-1.3/screens-event.json`, with a line in that folder's `README.md`. The
  helper's test checks that it sends that shape. No mod code changes.

### B. The view `home` (`aresos_home/helper.py`, the hub's module)

- **`HomeView`, beside `HelperView`** (`helper.py:186-312`). Hello: `major` 1, `minor` 3, `role` `view`, `view`
  `home`, the instance and token, `capabilities` `['views', 'screens']`, `requires` `['views']`. Then it only reads:
  each valid `screens` goes to the GTK thread through the scheduler, as `HelperView` publishes. No `get_home`,
  `list_apps`, `open_app` or `view_focus`, and no home file.
- **Checks on `screens`:** `world` is a string; `screens` is a list of at most 16 objects; `name` has 1 to 64
  characters; `home`, `world`, `covered` and `reserve` are booleans; `bar` is a string. A message that fails ends the
  connection, as any invalid message does in `HelperPeer.read` (`helper.py:140-155`). A `world` value it does not
  know counts as not awake (section 5, `:399`).
- **Reconnects** with `HelperView`'s delays (`helper.py:222`). A lost connection, a refused hello or a helper that did
  not grant `screens` tells the GTK thread "no live screens".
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
  - Without the layer library, without Wayland, or without a layer-shell protocol (`is_supported()`; version 1 has
    all it uses, as in `aresos-indicator:383-386`), it prints one line, draws nothing and exits 1.
- **The application:** `Gtk.Application`, `NON_UNIQUE`, application ID `aresos.home`. It calls `hold()`, so it lives
  on with no surface. SIGTERM quits it with status 0 (as `aresos-laptop-home:430`).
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
    hides anything (Question 6).
  - At most one surface. A move to another monitor destroys the window and makes a new one. With no monitor at all
    there is no surface, and the program waits.
  - The `Allocator`'s trim runs once, 2 s after each surface change (as the old `SETTLE_MS`, `:126`).
  - One stderr line per surface change, naming the output. Never a token or a path.

### D. The supervisor's start (`aresos-desktop`; `linux-aresos` reads both diffs)

On top of B361's `Supervisor.start` and `start_helper`. Every `os/tests` test stands in for `systemd-run` and
`systemctl`, as `test_aresos_guardian_loop.py:48` and `:62` do.

**Diff 1: start and restart.**
- **The command,** in the form of Prism's scope (`aresos-desktop:1036-1044`):
  `systemd-run --user --scope --quiet --collect --slice=aresos.slice --unit=aresos-home.scope
  --property=MemoryHigh=640M -- /usr/bin/env LD_PRELOAD=/usr/lib64/libgtk4-layer-shell.so.0 /usr/libexec/aresos-home`.
  - `MemoryHigh` is LAPTOP-HOME's (`:319`), and the preload too (`:293-296`). It sits after `--`, so `systemd-run`
    never loads it, and is left out when the file is missing, as `aresos-level:138` does.
  - `--collect`, so an ended scope never blocks the name. The fixed unit name keeps a second home from starting.
- **The environment:** `session_environment` (`:1081-1085`) plus `ARESOS_DESKTOP_INSTANCE`, `ARESOS_VIEW_TOKEN` (B361's
  runtime token) and LAPTOP-HOME's two vendor pins (`:313-318`; the values are in
  `os/tests/laptop_home_headless.py:28-31`). Never the nonce, the status FD or the home file. The token never goes on
  a command line or into `--setenv`.
- **The process:** stdin and stdout to `/dev/null`; stderr inherited, as the helper's is; `cwd` his home;
  `start_new_session=True` and no parent-death signal, because it outlives the supervisor (section 4, `:267`). It is
  watched by pidfd (`Loop.watch_child`, `:4186-4189`).
- **When:** in `Supervisor.start`, right after the helper and on every path that starts the helper, before anything of
  Minecraft's (section 6, `:492`). It needs no pin file and no instance, so G2 can move the pin check behind it later
  (section 13, `:1822`, `:1837`).
- **Restarts:** after an end, wait 2, 10 or 30 s for the first three, then 60 s each time, forever (section 4, `:271`).
  A start that has run 60 s resets the count (Question 5). A spawn that fails counts as an end. Each wait is one
  deadline in the supervisor's tick, never a sleep.
- **No start or restart** once its labwc is gone (`labwc_gone`) or the supervisor is exiting.
- **Never part of readiness:** no state, window, latch or readiness line follows from it (section 12, `:1385`). One
  log line per start and per end, with the status and the next wait.
- **It outlives the supervisor:** `Runner.end_children` (`:4061-4099`) leaves it running. The session's end ends it
  with labwc.

**Diff 2: adoption and the token.**
- **Before each start** the supervisor asks systemd once, with a 2 s timeout:
  `systemctl --user show aresos-home.scope --property=ActiveState --property=ControlGroup`.
  - If the scope is active and its `cgroup.procs` lists a process, it opens a pidfd, checks that the process is still
    in that cgroup (as `game_cgroup_matches` does, `:1063-1066`), and watches it instead of starting another.
  - If the query fails, it starts as in diff 1. The unit name still stops a second home.
  - An adopted home counts as one that has run 60 s.
- **The token's rotation** (B361 E `:255-256`; LAPTOP-HOME `:379-381`): a supervisor that made a new view token ends
  an adopted home and starts a fresh one as soon as it is gone, not counted as an end. It ends it with SIGTERM through
  the pidfd, then SIGKILL 1 s later, as covers end (`end_later`, `:3990-3996`; `kill_covers`, `:4036-4047`).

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
- exactly one process `/usr/bin/python3 /usr/libexec/aresos-home`, as uid 1001, in `/aresos.slice/aresos-home.scope`;
- its initial environment has `ARESOS_DESKTOP_INSTANCE` and `ARESOS_VIEW_TOKEN` equal to the runtime file's
  `instance` and `view_token`, and `LD_PRELOAD` naming the layer library, but no `ARESOS_LAUNCH_NONCE`;
- the token is compared, never shown. Failure messages show PIDs and command lines only (B361 E).

## Steps

One fresh builder per step, about 80 tool calls at most. Each step:
- merges `main` in first;
- commits small logical commits with the trailer `Codex-Model: <the model you ran> xhigh` (a Claude builder uses its
  own attribution lines);
- pushes `pkg/365-home-black`;
- keeps `reviews/365-home-black/PROGRESS.md` true: done, left in order, what the code doesn't show, the base commit,
  the numbers;
- stops after its step.

Evidence goes in `reviews/365-home-black/evidence/`. That folder is gitignored (`.gitignore:29`), so add its files
with `git add -f`. Scripts stay in `.work/365/`.

1. **The program.** Parts B and C, with their tests (below). It needs nothing of B361. Get the layer library as B362's
   step 2.3 did (`briefs/362-home-split.md:287-300`), into `.work/365/layer/`.
2. **`screens` in the helper.** Part A, once B361 is on main and `linux-hub` has confirmed part A's text (Question 7).
3. **The supervisor.** Part D, once B361 is on main with its token step.
4. **The checks and the whole path.** Part E, the end-to-end check, and the header docstrings of `aresos-shell`
   (`screens` in minor 3) and `aresos-desktop` (the native home's start).
5. **Memory, hosted runs, the report.** Write `reviews/365-home-black/REPORT.md` in `AGENTS.md`'s format, with a
   section for `linux-aresos` (new image paths, both diffs) and one for `linux-hub` (`HomeView`, `screens`). Delete
   PROGRESS.md and list what is left in `.work/365/`. A Claude builder cannot create `REPORT.md`: it leaves the text in
   PROGRESS.md, and the lead commits it. The lead opens the PR. If none exists by then, open one into `main`.

## Tests and proof

Run each module alone: `python3 -m unittest discover -s os/tests -p '<module>'`.

**Step 1.**
- **New `os/tests/test_aresos_home.py`,** and a harness `os/tests/home_headless.py` beside the old one:
  - units: the hello `HomeView` sends; each `screens` check; "no live screens" after a drop, a refusal or a missing
    grant; the rule of part C as a pure function (live `screens` or none, monitor connectors, which monitor or none);
    the environment (token and `LD_PRELOAD` gone in Python's and libc's view, as the old harness checks at
    `laptop_home_headless.py:496-501`, the nonce popped); no layer library means one line and status 1.
  - headless, in a private labwc with `LAPTOP_HOME_REQUIRE_HEADLESS=1`, the layer library and a stand-in helper that
    speaks minor 3. Reuse the old harness's isolation (`laptop_home_headless.py:128-228`) without changing what it does
    for the laptop home:
    - the surface: background layer, keyboard mode none, all four anchors, exclusive zone -1, namespace
      `aresos-picture`, on the named output. A `grim` screenshot taken from inside the fixture has `#0d0d10` in every
      pixel;
    - `screens` with the world awake on that output: no surface and no `gdk-wayland` buffer mapped. The world off
      again: the surface is back;
    - no helper, a lost helper, and `screens` not granted: the picture is up on the fallback output;
    - two outputs (`WLR_HEADLESS_OUTPUTS=2`): one surface, on the entry's output;
    - a click on the picture while a `foot` window has the keyboard: `foot` keeps it;
    - no layer library (the harness's `libm.so.6` preload): exit 1, no surface;
    - SIGTERM: status 0.
- **Unchanged and green:** `test_aresos_laptop_home.py`, `test_aresos_laptop_home_native.py` (with the layer library and
  `LAPTOP_HOME_REQUIRE_HEADLESS=1`), and `test_aresos_shell_guardian.py -k test_the_names_the_three_programs_share`.

**Step 2.** In the helper's closest modules (for example `test_aresos_shell_windows.py`, `test_aresos_shell_views.py`
and `test_aresos_shell_open_apps.py`, which reads the 1.3 examples):
- offered only at minor 3, on request, with tracking;
- each field's rule, also with no named output (`[]`), with the world's window minimized, with a maximized app, and
  with the covers, the black screen, the laptop home and the world itself not covering;
- sent after hello and on change, never resent unchanged;
- `world` is `off` before any packet;
- 1.2 views and the mod get nothing new;
- the example matches;
- `HomeView` against the real helper in process gets `screens`.

**Step 3.** In `test_aresos_desktop.py` (its `FakeRunner`) and `test_aresos_guardian_loop.py` (the real loop, a
stand-in home, shortened numbers):
- the order: helper, then home, before Prism;
- the command, the environment (token and instance; no nonce, status FD or home file) and the preload after `--`;
- the waits 2, 10, 30, 60, 60, and the reset after 60 s;
- no start once labwc is gone or while exiting;
- `end_children` leaves the home running;
- adoption: an active scope means no second start, and its end restarts;
- a failed query means a plain start;
- the rotation: end, a fresh start, not counted;
- the token in no log line;
- in the loop: kill the stand-in home and it is back 2 s later; replace the supervisor and the new one adopts it and
  starts no second one.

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
  - the `wl_output` version labwc offers.

**Step 5.**
- **Memory, in anonymous memory.** Total `Pss` moves with shared-library accounting on a live desktop (board T639), so
  it is reported, not judged.
  - Sampler `os/tests/home_memory.py`, reusing `laptop_home_memory.sample()` with `Pss_Shmem` added to its `FIELDS`
    (`os/tests/laptop_home_memory.py:27`). The set-up is that sampler's: a private 1920 × 1080 headless labwc with
    `/dev` masked.
  - First delete every `__pycache__` under `os/config`, for B362's reason (`briefs/362-home-split.md:326-337`).
  - In one sitting, alternate three runs of `aresos-home` and three of the laptop home
    (`python3 laptop_home_memory.py --runs 1`). For `aresos-home`, a stand-in helper sends one entry with `world`
    false, and the sample is taken 15 s after the first frame.
  - **Pass:** `aresos-home`'s median `Pss_Anon` is at most the laptop home's median `Pss_Anon`.
  - Then, in each `aresos-home` run, the stand-in sends the world awake on that output. Report `Pss`, `Pss_Anon` and
    `Pss_Shmem` 15 s later, with no `gdk-wayland` buffer mapped. That is the new resting cost in the Minecraft style.
  - No GPU driver may be mapped (`sample()` refuses one).
  - If the bound fails, stop and report the numbers and the largest mappings. Don't tune code to meet it.
  - The old laptop home's guard (T639) is not changed here.
- **Hosted runs,** as B362's step 2.8 (`briefs/362-home-split.md:339-355`):
  - commit and push everything first, and record the pushed head;
  - then dispatch `gh workflow run "OS image" --ref pkg/365-home-black -f checks_only=true` and `-f check_build=build`.
    The build is a throwaway image, never published, and runs part E's image and VM checks;
  - both runs' head SHAs must equal the pushed head. Watch them one after the other with
    `gh run watch <id> --exit-status --interval 60`;
  - at most two dispatches of each kind.

**Left for a VM or the laptop,** listed in the report: the picture behind Prism's real sign-in window; a supervisor
restart under a real session (the home adopted, not doubled); the home killed in a real session and back after 2 s.

## Known limits

Low harm under the bar. Copy each into the report with its reason.
- **One output.** With a monitor plugged in, only the entry's output gets the picture. The other stays as today, as
  section 12 accepts until 3b1 (`:1508`).
- **The picture comes back after the world leaves, not before** (section 7, `:914`). For a moment the compositor's
  bare background can show. Showing it first needs the supervisor to say so before a stop (packages 7 and 8).
- **A home that cannot draw** (no layer library) exits and is tried again every 60 s for the session, with one log
  line each time.
- **A home whose scope did not end** (stuck in the kernel) keeps the unit name. Every start then fails, and the tries
  go on at 60 s.
- **A home that holds an old token** gets `not_authorized` on every reconnect until the supervisor restarts it. It
  still draws: with no live `screens` the picture is up.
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
- a second home, or one that is never restarted;
- a supervisor loop that waits on the home or on systemd without a bound;
- the token reaching any child but the helper and the home, or a log, a command line or a unit property;
- `LD_PRELOAD` reaching `systemd-run` or any other child;
- the home taking the keyboard, or covering a window;
- its failure touching readiness, a latch or the world;
- any change in what the old laptop home, a 1.2 view or the mod does.

## Decided by the lead (2026-11-29)

The answers to the questions below. Where a question waits on another lead, it says so; the builder follows what
is recorded here when its step starts.

1. **Which output:** the interim rule as written in part A (the world's window's output, else `eDP`, else the first).
   23c and 3b2 replace it.
2. **`wl_output` below version 4:** go ahead. `screens` is `[]` and the picture stays on the panel. If B361's step 3
   reports a version below 4, the lead tells `linux-hub` and `linux-aresos` before step 2 starts.
3. **B361's gaps:** (a) the "this start made a new token" flag: if B361's token step on main exposes one, step 3 uses
   it; otherwise step 3 adds it in the supervisor, and `linux-aresos` reads it with diff 2. (b) `world` before any
   state packet is `off` (`linux-hub` confirms with part A). (c) Step 1 may run before B361 merges.
4. **A new entry:** yes, `/usr/libexec/aresos-home`, with `take_token` and `Allocator` moved to `process.py`, never
   copied. Black needs none of the old entry's town, finder, decoder or fallback, and reshaping it would break B362's
   compatibility surface for code that leaves anyway. Section 4's "the program grows out of the laptop home" still
   holds at the level of the package: both entries use the same modules. The old entry and the helper's
   `LAPTOP_HOME_APP_ID` retire together once packages 4 and 6 replace its hotbar and typing line.
5. **The restart reset:** after 60 s of running, as B361's helper does.
6. **The picture when unsure:** yes, it shows.
7. **Part A's builder:** waits on `linux-hub` (asked 2026-11-29). Recommended: this package's builder, with
   `linux-hub` confirming part A's text before step 2 and reading its diff.
8. **The scope's form:** waits on `linux-aresos` (asked 2026-11-29), at the latest in its read of diff 1.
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
   - The rotation needs to know whether this start made a new token. B361 E makes it, but does not say how
     `Supervisor.start` tells. *Recommended:* B361's token step keeps a flag the start can read, or 3a's step 3 adds it.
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
   `:886`).

## After the merge

The lead, not the builder, updates the notes where this brief differs from them:
- HOME-OUTSIDE section 10's 3a row: black only, and the dropped parts go to a later picture package;
- section 4's restarts: the reset;
- section 5's `screens` row: one entry in 3a, `bar` `"none"`;
- LAPTOP-HOME section 5's PLAN-GAP (`:394`): the rotation's half is done for `aresos-home`;
- LAPTOP-HOME section 6's start, stop and "then no more in this session" (`:562-572`): superseded by HOME-OUTSIDE
  section 4.
