# 362: the laptop home split into modules (package 3a, first step)

Board brief 362. The first step of package 3a in `docs/design/HOME-OUTSIDE.md`, section 10: "First the laptop home
split into modules: no change in what it does, nothing removed." The owner sees nothing.

**Status:** brief written Sunday 2026-11-29 by `linux-desktop` (a Claude Opus agent). Review 1 (Claude Opus): READY;
its SHOULDs 1–3 and NITs 4–8 and 10 folded in on 2026-11-29. Review 2 (Codex `gpt-6.2-sol`, high): CHANGES-NEEDED on
one ordering gap (dispatch before push) and four SHOULDs, all folded in on 2026-11-29. No further brief round: the gap
is in the step order, not the design (the owner's two-review rule). Next: the build. **This brief's review:** one
Claude review, then one Codex cross-review, then the build (`reviews/362-home-split/BRIEF-REVIEW-1.md`,
`BRIEF-REVIEW-2.md`). **Builder:** Codex, two steps (below). Recommended: `gpt-6.2-sol` at `xhigh`, today's
workhorse, for a mechanical refactor held by tests (`gpt-6.1-sol` is now the previous generation). The lead picks
the model at launch. **Package review:** a fresh read-only Codex context against this brief. `linux-aresos` reads
the `os/ci` change and the new image paths. `linux-hub` reads the hub's module boundaries.

**Branch `pkg/362-home-split`, worktree `~/AresOS-362-home-split`.** The brief was written against main `ebc117e8`.
There the program `os/config/usr/libexec/aresos-laptop-home` is blob `b1f1ed13` (2,636 lines). Every line number
below is from that blob. If main has changed the file since, merge main first and follow the names, not the
numbers.

## Why

Section 4 ("The native home", "Who owns which code") has the program grow into the home for every style. Its
content modules are the hub's. Its surfaces, look kit, status and pictures are the desktop's. Today it is one
file, and two leads in one file would be a merge hazard (section 10, "Who takes the laptop home over"). After this
package `linux-desktop` leads the program and `linux-hub` leads its content modules. Everything 3a adds next
(the view `home`, the supervisor's start, `aresos-picture`, the converter, `screens`) goes into the new modules,
not into a 2,600-line file.

## What stays exactly as it is

- **Behaviour.** Every surface, the hotbar's slots, the typing line, the clock, the battery, the town, the finder,
  the fallback window, the hello (view `laptop-home`, minor 2), the kept town at
  `$XDG_STATE_HOME/aresos/laptop-home/home.json`, every stderr line and every timer. Nothing is removed, renamed
  or reworded. No moved line changes, except the places named below (the painter's `class` line and its
  `__init__`, and the entry's new import lines).
- **The entry point.** Path `/usr/libexec/aresos-laptop-home`, git mode `100755`, shebang `#!/usr/bin/python3`
  (no `-I` added: that would change which environment variables Python honours). It parses no arguments (GTK gets
  `[]`). The environment is handled as today:
  - `take_token` reads `ARESOS_VIEW_TOKEN` and removes it and `LD_PRELOAD`, in Python's and libc's view alike;
  - `run` pops `ARESOS_SHELL_SOCKET`, `ARESOS_DESKTOP_INSTANCE` and `ARESOS_LAUNCH_NONCE`, needs
    `XDG_RUNTIME_DIR` and reads `XDG_STATE_HOME`;
  - `load_gui` sets defaults for `GDK_DISABLE`, `GSK_RENDERER` and `GIO_USE_VFS`.
- **Lines 1-28 stay first and in their order.** The `ssl` entry (line 8) must come before anything imports
  `asyncio`. The package is imported only after line 28, and its `__init__.py` imports nothing.
- **`APP_ID = 'aresos.laptop-home'` stays a line of its own in the entry.** `os/tests/test_aresos_shell_guardian.py`
  (`test_the_names_the_three_programs_share`) reads the entry's text for exactly that line. The helper's
  `LAPTOP_HOME_APP_ID` (`aresos-shell:181`) must match it.
- **The icon sandbox: nothing changes in it** (see "The sandbox").

## Where the modules live

- **In the repository:** `os/config/usr/lib/aresos-home/aresos_home/`. **In the image:**
  `/usr/lib/aresos-home/aresos_home/`. `os/Containerfile`'s `cp -a /tmp/aresos/config/. /` brings them in with
  git's modes. They arrive as root-owned folders at `0755` and files at `0644`, so no `build.sh` change is needed.
  The precedent is Control's code under `/usr/libexec/aresos-control/` and `/usr/lib/aresos-control/vendor`, which
  its launcher puts at the front of `sys.path`.
- **A regular package:** `aresos_home/__init__.py` holds a one-line docstring and nothing else. Being a regular
  package (not a namespace package), it can never merge with another `aresos_home` found elsewhere on `sys.path`.
  `/usr/lib/aresos-home` holds only `aresos_home/`, because it is searched first for every import.
- **How Python finds them: an explicit path, at the front of `sys.path`, computed from the entry's own location.**
  The path does not come from the working directory, from a user's site-packages or from `PYTHONPATH`. Put this
  right after line 28:

  ```python
  # The program's modules: /usr/lib/aresos-home in the image, os/config/usr/lib/aresos-home in the repository.
  # Found from this file's own path. Not __file__: the tests load this file into a bare module without one.
  MODULES = os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(sys._getframe().f_code.co_filename))),
                         'lib', 'aresos-home')
  # Always first, even when PYTHONPATH already lists it behind another folder.
  sys.path[:] = [MODULES, *(p for p in sys.path if p != MODULES)]
  ```

  Not an `if MODULES not in sys.path` guard: with `PYTHONPATH=<decoy>:/usr/lib/aresos-home` the folder is already
  on the path, behind the decoy, and the decoy would win.

  Checked on the laptop's Python 3.14. The tests' `load_program` (`os/tests/laptop_home_headless.py:36`) runs the
  file in a bare `types.ModuleType`, where `__file__`, `__spec__` and `__loader__` are all missing. The code's
  `co_filename` is the loaded path under that loader, under the image checks' `module_from_spec`, under
  `runpy.run_path` and when the file runs as a program. Don't use `inspect`: it imports modules the home does not
  load today, which costs memory.
- **The entry is the program's compatibility surface.** After the path lines it does
  `from aresos_home.<module> import *` (`# noqa: F401,F403`) for each module, in dependency order: `pictures`,
  `look`, `helper`, `finder`, `town`, `paint`. That way every name today's file defines at top level stays
  readable on the loaded entry, bound to the same object the moved code uses. This includes the standard modules
  it imports: the tests use `home.subprocess` and `home.sys`, and the image checks use `home.load_gui`,
  `home.BWRAP` and `home.decode_png`. So:
  - no module gets an `__all__`, and no name gets a leading underscore;
  - inside the package, modules import each other explicitly, by name;
  - hub modules may import the desktop's `look` and `pictures`. The desktop's modules import no hub module. Only
    the entry imports all of them.

## The module map

| Module | Owner | What it receives (today's lines) |
|---|---|---|
| entry `os/config/usr/libexec/aresos-laptop-home` (the core) | desktop | 1-28 imports, unchanged. New: the path lines and the six imports. 30 `APP_ID`; 54 `NO_BATTERY`; 57-63 `take_token`. 553-591 `battery`, `sysfs_battery`, `power_status` (the battery reading). 594-610 `laptop_monitor`, `place_window` (the output and the surface). 2221-2232 the window program's header, `Gui`, `KEY_NAMES`, `ICONS_KEPT`, `SETTLE_MS`, `IDLE_REDRAWS`. 2305-2636 `Allocator`, `load_gui`, `LaptopHome` (the main loop: GTK application, timers, input, redraw and trim), `run`, `__main__`. About 450 lines. |
| `aresos_home/pictures.py` | desktop | 35-36 `MAX_ICON`, `MAX_ICON_SIDE`; 38 `PNG_HEADER`; 56 `FILE_FLAGS`. 70-94 `read_regular`, `read_icon`. 96-278 the decoder: `PNG_DECODER`, `BWRAP`, `MAX_DECODED`, `decoder_runtime`, `decoder_command`, `run_sandboxed`, `decode_png`. 1522-1554 `ICON_SIZE`, `icon_surface`. 2235-2302 `IconWorker`. About 320 lines. |
| `aresos_home/look.py` | desktop | 1483 `SHADOW` (look A's `outline`, "the text's hard shadow", `docs/design/COMPONENTS.md:129`). 1486-1493 `rgb`, `mix`. Class `LookKit`, the painter's drawing tools, with a new `class LookKit:` line and a new one-line docstring: 1561-1569 `__init__` without the town's three caches; 1571-1705 `measure`, `colour`, `fill`, `rounded`, `ring`, `layout`, `style`, `extent`, `show`, `shadow_mask`, `glow`; 1760-1766 `blit`; 2062-2070 `ink_width`. About 170 lines. |
| `aresos_home/helper.py` | hub | 31-34 `PROTOCOL`, `CAPABILITIES`, `MAX_MESSAGE`; 37 `MAX_HOME_APPS`; 39-53 `ID`, `EMPTY_HOME`, `encode_home`, `MAX_HOME_BYTES`; 55 `UNAVAILABLE`; 66-67 `valid_id`. 281-348 `page_home`, `cached_home`, `load_home`, `save_home`, `catalogue`, `launch_result`. 351-550 `HelperPeer`, `HelperView` (the view connection with its token, reconnecting). About 300 lines. |
| `aresos_home/finder.py` | hub | 662-668 `row_columns`; 762-849 `squeeze`, `word_starts`, `score`, `number_weight`, `natural`, `search`, `catalogue_index`. About 100 lines. Pure ranking, with no package imports, so package 6's `aresos-search` can use it without the town. |
| `aresos_home/town.py` | hub | 613-650 the model's header and constants (`LOOK` to `NIGHT_SOLID`, with `OFFLINE`, `HINT`, the bar's `SLOT` and `BAR_*`, the finder's `FINDER_*`, `ROW_HEIGHT`, `LIST_HEAD`). 652-659 `house_name_style`, `estimate_width`. 671-759 `js_round` to `hidden`. 852-1472 `star_field`, `STARS`, `hint_text`, `inside`, `in_polygon`, `inside_rounded`, `logo_shapes`, `frame_band`, `build_scene`, `hover_key`, `ease_out`, `hit_test`, `painted`, `Town`. About 750 lines. |
| `aresos_home/paint.py` | hub | 1475-1482 the painter's header and the town's colours `WALL` to `NIGHT` (section 4: "the town keeps its own painter", laptop home `:1478-1482`). 1496-1519 `shade`, `idle_colour`. Class `Painter(LookKit)`: 1557 `class Painter:` becomes `class Painter(LookKit):`, and 1558-1559 its docstring stays on it unchanged; an `__init__` that calls the kit's and then sets `logos`, `slot_logos` and `icons`; 1707-1758 `logo_surface`, `house_logo`, `slot_logo`; 1768-2060 `paint` to `house_sign`, with `clock` and `battery`; 2072-2218 `pad`, `hotbar`, `hint`, `fades`, `street_ends`, `finder`. About 560 lines. |

Notes on the map:
- **The bar model and the menu rows stay inside `build_scene`.** It builds the streets, the nine slots and the
  finder's rows in one function. Splitting it would change code, not move it. It goes to `town.py` whole, until
  packages 4 and 6 replace the old bar and the typing line.
- **The old view's clock and battery drawing stay in `Painter`,** with its hotbar and typing line. All four leave
  together with packages 4 and 6 (section 4, "What changes in it"), and they draw with the town's colours and
  stage. The battery *reading* is the desktop's, in the core. The desktop's status icons are new code in the bar
  (package 4). See "Decided by the lead" at the end.
- **The core holds the window program, not just a few lines.** `APP_ID` must stay in the entry, and both
  `LaptopHome.run` and `place_window` use it. `run` must stay in the entry, because the headless harness replaces
  `load_gui` on the entry (below). Package 3a's next step reshapes the surfaces anyway (one per output, no
  fallback window).
- Moved comments keep their text. Each module gets a one-line docstring naming what it holds and whose it is
  ("the hub's" or "the desktop's", after section 4). No other edits: no renames, reformatting, style fixes or
  "while I'm here" changes.

## How the tests and checks keep working

How they load the program:
- **Tests:** `load_program` (`laptop_home_headless.py:36`): a `SourceFileLoader` into a bare module, in process
  (`test_aresos_laptop_home*.py`) and in the headless child (`fixture_main`).
- **The image checks:** `SourceFileLoader` plus `module_from_spec`, twice, as `ares` with `env -i`
  (`os/ci/image-checks.sh:909-937`, and the pinned `LAPTOP_HOME_LAYER` block at :953-963, whose text
  `os/tests/test_r29_image.py` checks).
- **The guardian test:** reads the entry's text for the `APP_ID` line.

What they patch on the module, and where the layout above keeps each patch working:

| Patch | Where | Kept by |
|---|---|---|
| `mock.patch.object(home, 'sysfs_battery', ...)`, then `home.power_status(...)` | `test_aresos_laptop_home.py:221` | `power_status` and `sysfs_battery` both stay in the entry, so the patched global is the one `power_status` reads. |
| `program.load_gui = lambda: load_gui()._replace(layer=None)`, then `program.run(...)` | `laptop_home_headless.py:509` | `run` stays in the entry and reads `load_gui` from the entry's globals. |
| `program.LaptopHome.create_area = ...` | `laptop_home_headless.py:538` | A class attribute. `LaptopHome` stays in the entry. |
| `program.Painter.view_mask = ...`, `setattr(program.Painter, part, ...)` | `laptop_home_headless.py:514-516` | Class attributes. `program.Painter` is `paint.Painter`, the class `LaptopHome` makes. |
| `mock.patch.object(home.subprocess, 'Popen', ...)` | `test_aresos_laptop_home.py:84`, `:137` | The standard module object, shared by every module. The entry keeps `import subprocess`. |
| `program.idle_colour = lambda colour, _look: colour` | `laptop_home_headless.py:512` | **Cannot be kept.** See below. |

**The one test line that changes.** `laptop_home_headless.py:512`, the `idle` paint break (driven by
`LAPTOP_HOME_TEST_BROKEN`, `reviews/53f-native-home/REPORT.md`, "Step A's paint breaks"). `house_logo` now reads
`idle_colour` from `paint.py`'s globals, not the entry's. Left as it is, the line would set a name nobody reads, and
the `idle` break would silently stop breaking anything. Replace that one line with:

```python
            sys.modules[program.Painter.__module__].idle_colour = lambda colour, _look: colour
```

Add a short comment that the painter reads `idle_colour` from its own module. This is a harness line, not an
assertion. No test module changes, and no assertion is touched. The `idle` break failing its check again (step 2)
shows the new line works.

**In one test process the program now shares its modules between loads.** `sys.modules` caches `aresos_home.*`, so
a second `load_program` gets a new entry but the same package modules. The hosted suite loads it twice in one
process. The only in-process patches are the entry's `sysfs_battery` and the standard `subprocess.Popen`, both
restored after each test, so nothing leaks between loads. Check this stays true.

## The sandbox

The icon decoder never runs this program. `decoder_command` runs this Python as `python3 -I -S -c PNG_DECODER`,
with `PNG_DECODER` a self-contained string, in bubblewrap. That sandbox binds only the standard library's folders
(`/usr/lib64` on Fedora; `/usr/lib` only where the standard library lives there) and the interpreter, read-only.
So the package needs no bind and must never be imported there. On AresOS, `/usr/lib/aresos-home` is not even
visible inside the sandbox.

`PNG_DECODER`, `decoder_runtime`, `decoder_command` and `run_sandboxed` move to `pictures.py` byte for byte. The
sandbox gains no path, writable or read-only, and no access. `test_aresos_laptop_home.py`'s sandbox probe (its root
listing is at most `usr`, `lib64`, `lib`, `dev` and `tmp`) and the image check's `LAPTOP_HOME_DECODER` line show
it.

## Who starts it

Nothing in the image starts the program today:
- no systemd unit;
- no line in `rc.xml`;
- no start in `aresos-desktop`: the supervisor's start is package 3a's next step, in `aresos-home.scope`;
  `LAPTOP-HOME.md`'s PLAN-GAP gave it to 23c;
- the helper `aresos-shell` only knows its app id (`LAPTOP_HOME_APP_ID`, `:181`, used at `:2859`, `:2900`,
  `:2944`, `:2954`, `:4783`);
- `hub-try` does not reference it.

Its callers are the tests (above), the image checks (above), and a person running it by hand. The entry's contract
(above) is what 3a's next step will start. **No `rc.xml`, helper, unit or supervisor change in this package.**

## The image checks

Add these to `os/ci/image-checks.sh`, beside the package 53f block (:906-937). Leave the pinned
`LAPTOP_HOME_LAYER` heredoc's text as it is.

1. `/usr/lib/aresos-home` holds exactly `aresos_home`. That folder holds exactly the seven files `__init__.py`,
   `finder.py`, `helper.py`, `look.py`, `paint.py`, `pictures.py` and `town.py`.
2. `/usr/lib/aresos-home` itself and everything under it is owned by `root:root`. Folders are `0755`, files `0644`,
   nothing is group- or world-writable. There is no `__pycache__` in `/usr/lib/aresos-home/**` and no
   `/usr/libexec/__pycache__`. The entry `/usr/libexec/aresos-laptop-home` is a regular file, not a symlink, owned by
   `root:root`, mode `0755`: `stat -c '%F %U:%G %a'` (which does not follow a link) prints
   `regular file root:root 755`. The 53f block's `test -x` (`os/ci/image-checks.sh:908`) only asks that it runs.
3. In the 53f block's first Python heredoc (:909-937), after it loads the entry: every loaded `aresos_home` module
   came from `/usr/lib/aresos-home/aresos_home/`, and all six were loaded.
4. **The entry as a program**, as `ares`, from `/`, with
   `env -i HOME=/tmp PATH=/usr/bin PYTHONPATH=<decoy>`:
   - the decoy is a root-made, readable folder holding an `aresos_home/__init__.py` that exits with the text
     `decoy`. `mktemp -d` makes a folder at `0700`, and Python silently skips a folder it can't read, so
     `chmod 0755` it, as the precedent at `os/ci/image-checks.sh:545-550` does;
   - the decoy works: with the same `runuser … env -i … PYTHONPATH=<decoy>`, `python3 -c 'import aresos_home'`
     must print `decoy`;
   - with no `XDG_RUNTIME_DIR`, the entry must exit 1 printing exactly
     `aresos-laptop-home: runtime directory unavailable`, both with `PYTHONPATH=<decoy>` and with
     `PYTHONPATH=<decoy>:/usr/lib/aresos-home`.

   This shows that its imports work from the shebang path, before the working directory, the user site and
   `PYTHONPATH`. Under `set -e`, capture the status explicitly.

Nothing else in the image changes. The release tooling sees the new files as new `os/config` files (bytes equal
the source, checkout modes), so `os/ci/release_diff.py` needs nothing in this package.

## For `linux-aresos` (they ride R30)

- **New:**
  - folders `/usr/lib/aresos-home/` and `/usr/lib/aresos-home/aresos_home/` (`0755 root:root`);
  - files `/usr/lib/aresos-home/aresos_home/{__init__,finder,helper,look,paint,pictures,town}.py`
    (`0644 root:root`).
- **Changed:** `/usr/libexec/aresos-laptop-home` (bytes only; mode `0755` as before), `os/ci/image-checks.sh`
  (the checks above).
- **Unchanged:** `rc.xml`, units, `aresos-shell`, `aresos-desktop`, `build.sh`, `os/.containerignore`, packages.

## For `linux-hub`

- **The hub's modules bring OpenSSL into any other program that imports them.** `helper.py` imports `asyncio` and
  relies on the entry's `ssl` line (today's line 8) to keep OpenSSL out. `town.py` imports `helper` for
  `UNAVAILABLE` (today's `:627`). So any other program that imports `town` or `helper` loads OpenSSL (about 2 MiB).
  `finder.py` stays pure.

## Steps

One fresh Codex agent per step, about 80 tool calls at most. Each step:
- merges `main` in first;
- commits small logical commits with the trailer `Codex-Model: <the model you ran> xhigh`;
- pushes `pkg/362-home-split`;
- keeps `reviews/362-home-split/PROGRESS.md` true: done, left in order, what the code doesn't show, the base
  commit, the numbers;
- stops after its step.

Evidence (script outputs, JSON lines, comparison summaries) goes in `reviews/362-home-split/evidence/`. That folder
is gitignored (`.gitignore:29`), so add its files with `git add -f`. The scripts themselves stay in `.work/362/`,
not committed.

**Step 1: the split.**
1. Record the base commit (the branch head before your first change) in PROGRESS.
2. Export it: `git archive <base> os/tests os/config reviews/44-laptop-home/prototypes/shared/fonts
   reviews/53c-laptop-home/pictures | tar -x -C .work/362/base` (about 10 MB; a full `os/` export is 411 MB).
3. Build the package and the entry as mapped. Slicing today's file by line ranges with a short script is the
   least error-prone way. Then add the imports each module needs, and change the harness line.
4. The three mechanical checks, comparing the base export's entry with the worktree's, each loaded with
   `load_program`:
   - **Names.** Every name today's entry defines (except dunders) is present on the new entry, of the same kind.
     Plain constants compare equal (this covers `MAX_HOME_BYTES`, `STARS`, `GROUPS` and `PNG_DECODER`).
   - **Code.** Every top-level function, and every method reachable as `Class.name` on today's classes (through
     the new MRO), has the same `co_code`, `co_names` and non-code constants, compared recursively through nested
     code objects. Line numbers and file names don't count. The only expected differences are `Painter.__init__`
     and the new `LookKit.__init__`. This proves the code was moved, not changed.
   - **Globals.** Every global name each moved function's code reads (`LOAD_GLOBAL` and `LOAD_NAME`, through
     nested code objects) is defined in that function's own module, or is a builtin. A missing import otherwise
     shows only as a `NameError` on a rare path. A prototype of this check found nothing missing on today's file.
5. Syntax: parse the entry and every module with `ast.parse` (not `py_compile`, which writes bytecode beside the
   entry).
6. Run these, one at a time:
   - `python3 -m unittest discover -s os/tests -p 'test_aresos_laptop_home.py'`
   - `python3 -m unittest discover -s os/tests -p 'test_aresos_laptop_home_native.py'`
   - `python3 -m unittest discover -s os/tests -p 'test_aresos_shell_guardian.py' -k test_the_names_the_three_programs_share`
7. Commit, push, PROGRESS.

**Step 2: the image checks, the evidence, the report.**
1. The image checks above.
   - Run `bash -n os/ci/image-checks.sh`.
   - Compile each changed heredoc's Python with `compile()`, as `test_r29_image.py` does for its blocks.
   - Run `python3 -m unittest discover -s os/tests -p 'test_r29_image.py'`.
   - Run `python3 -m unittest discover -s os/tests -p 'test_shell_assertions.py'`. It rejects a bare `!`,
     `&& false` and `&& exit N` in every `.sh` under `os/` (`os/tests/test_shell_assertions.py:15-19,132-136`),
     and check 4's status capture is exactly where `! runuser …` could slip in.
   - Run the 53f block's Python locally against the worktree, with its two image paths pointed at the worktree's
     entry and module folder, under `env -i HOME=/tmp PATH=/usr/bin`, as 53f did.
2. `docs/design/TEST-BENCH.md`: point lines 60 (`build_scene`) and 585 (`run_sandboxed`) at their new files. Leave
   the line references in `HOME-OUTSIDE.md` and `LAPTOP-HOME.md`: they describe the file as it was when they were
   written. Say so in the report.
3. **The layer library for the headless tests.** The laptop runs R28, which has no `gtk4-layer-shell`.
   - Fetch the lock's exact RPM, `gtk4-layer-shell-1.3.0-1.fc44.x86_64`, for example from
     `https://kojipkgs.fedoraproject.org/packages/gtk4-layer-shell/1.3.0/1.fc44/x86_64/`, into `.work/362/layer/`.
   - Check it against the lock's `sha256` (`os/packages.lock.json`), then extract it with `rpm2cpio | cpio -idm`
     and set `LAPTOP_HOME_TEST_LAYER_DIR` to its `usr/lib64`. This is 53f's method: under 1 MiB, nothing installed.
   - Give `LAPTOP_HOME_TEST_LAYER_DIR` as an absolute path (`"$PWD/.work/362/layer/usr/lib64"`, from the worktree's
     root). Steps 6 and 7 change into the exports, and the harness resolves a relative path against the current
     folder (`os/tests/laptop_home_headless.py:111-113`, `:172-173`).
   - **Without the layer.** If the digest doesn't match or the fetch fails, don't use it. Leave
     `LAPTOP_HOME_TEST_LAYER_DIR` unset, and run step 4 without `LAPTOP_HOME_REQUIRE_HEADLESS`, so the suite's normal
     skips apply: under that setting a missing layer fails its test instead (`os/tests/laptop_home_headless.py:60-75`,
     `os/tests/test_aresos_laptop_home_native.py:1174`). Record which tests skipped, with their reasons. Step 6 then
     compares both exports in fallback mode. Skip step 7: the sampler and the guard both need the layer. Record the
     layer test and memory verification as pending in the report, and go on with the rest.
4. With `LAPTOP_HOME_REQUIRE_HEADLESS=1` and the layer folder set, run both laptop-home modules again, one at a
   time. (Without the layer, see step 3.)
5. **The paint breaks still bite.** Each break must fail its check, as in 53f's table:
   - `LAPTOP_HOME_TEST_BROKEN=<part>` with `-k WindowTest.test_day`, for each of `background`, `plots`, `idle`,
     `gold_door`, `frame`, `view_mask` and `street_ends`;
   - `fades` with `-k WindowTest.test_night`.

   Record which check failed for each part. A break that passes is a failure of this package.
6. **The same pictures.** Export the split commit to `.work/362/split` as in step 1.
   - **Wait out the launch particles first.** A launch's puff particles are random and expire on frame callbacks of
     their own (`os/config/usr/libexec/aresos-laptop-home:1285-1299`, `:1438-1447`). The test waits only for the
     opening flag before the `opened` picture and after the house click that precedes `forty-five`
     (`os/tests/test_aresos_laptop_home_native.py:935`, `:1040-1044`), so a late frame can leave particles in one
     export's picture and not the other's. In both exports' copy of the native test module (in `.work/362/`, never
     the tracked one), add the same wait through the existing test channel at the start of the test's `picture`
     helper (`:804`), for names that don't start with `check-`:
     `self.view.until(lambda scene: not any(house['puff'] for house in houses_of(scene).values()))`.
     Nothing else changes: the test's assertions stay as they are, and the comparison stays exact. Put the patch's
     diff in the evidence.
   - In each export, run `LAPTOP_HOME_TEST_PICTURES=1` with the native module and `-k WindowTest`. Each writes its
     ten pictures under its own `reviews/53f-native-home/pictures/`, so no tracked file is touched.
   - Compare them pair by pair with PIL. The day pictures must be identical.
   - The night pictures may differ only inside the 90 star squares (`STARS`, 2 × 2 px each), whose twinkle is
     random. Any other differing pixel fails.
7. **Memory.**
   - Delete every `__pycache__` under both exports' `os/config`. The headless child cannot write there, so both
     compile from source, as the image does.
   - Then alternate base and split, three runs each, in one sitting:
     `cd .work/362/<tree>/os/tests && python3 laptop_home_memory.py --runs 1`.
   - Pass: the split's median `Pss` is at most 512 KiB over the base's.
   - Then delete every `__pycache__` under the worktree's `os/config` too: steps 1 and 2 wrote bytecode there,
     and the child would load it instead of compiling from source like the image.
   - Then `LAPTOP_HOME_MEMORY_GUARD=1 python3 -B -m unittest discover -s os/tests -p 'test_aresos_laptop_home_native.py' -k MemoryGuardTest`
     in the worktree. `-B` matters: the native module loads the program when it is imported
     (`os/tests/test_aresos_laptop_home_native.py:15`), before `-k` picks the test. Without `-B` that import writes
     the package's bytecode straight back into `os/config`, and the read-only child loads it. The base-versus-split
     sampler does not load the program in the parent.
   - If the bound fails, stop and report the numbers and the largest mappings. Don't tune code to meet it.
8. **Commit and push, then the hosted runs.**
   - First commit everything so far (the image checks, `TEST-BENCH.md`, the evidence, PROGRESS) and push. Record
     the pushed head (`git rev-parse HEAD`, equal to `origin/pkg/362-home-split`) in PROGRESS. The image job checks
     out the dispatched revision and runs that checkout's `image-checks.sh` (`.github/workflows/os-image.yml:203`,
     `os/ci/check-build.sh:54`, `:68`), so a run dispatched before this push would test step 1's commit, without the
     new checks.
   - Then dispatch `gh workflow run "OS image" --ref pkg/362-home-split -f checks_only=true` (the full suite) and
     `-f check_build=build` (a throwaway image with `image-checks.sh`; never published, so no OK is needed). Push
     nothing between the push and the second dispatch.
   - Record each run's ID and head SHA (`gh run view <id> --json headSha`). Both must equal the pushed head; a run
     on any other commit doesn't count.
   - Both share the concurrency group `os-image-<ref>` with `cancel-in-progress: false`
     (`.github/workflows/os-image.yml:60-64`), so the second waits for the first: watch them one after the other,
     each with `gh run watch <id> --exit-status --interval 60`, or leave the IDs and head SHAs in PROGRESS for the
     lead. At most two dispatches of each kind; the lead raises that.
   - After the runs only the report, PROGRESS and the evidence change. If code, a test or a check changes after
     them, push it and dispatch again, within that cap.
9. Write `reviews/362-home-split/REPORT.md` (AGENTS.md's format):
   - the map as built;
   - every check above, with what it printed;
   - the pushed step 2 head, and both hosted runs with their IDs, head SHAs and results;
   - Known limits;
   - "For linux-aresos" (the paths above) and "For linux-hub" (the hub's modules and their boundaries, with the
     note above).
10. Delete PROGRESS.md, list what is left in `.work/362/`, then commit the report and push. The lead opened the
    branch's PR. If none exists, open one into `main`.

## Rules for this package

- `AGENTS.md` in full. Never merge, never push to `main`, never `--no-verify`, never force-push.
- The owner's real session runs on this laptop. Never touch:
  - it, `~/.local/state/aresos`, the running `aresos-desktop` or `aresos-shell`;
  - `~/AresOS-try` or `hub-try`.

  Never set `WAYLAND_DISPLAY=wayland-0` or `DISPLAY=:0`. The headless harness runs its own labwc in bubblewrap.
- Only the named `os/tests` modules, one at a time. Never `discover -s os/tests` without a pattern, and never
  `test_owner_update.py`. No Minecraft client test and no mod build: `mod/` is not touched.
- One headless run at a time. Take the memory runs while no Gradle build or client test runs
  (`~/.cache/aresos-dev/client-test.lock` free).
- **Out of scope:**
  - everything of 3a after this step: the view `home`, the supervisor's start, more than one output,
    `aresos-picture`, the converter, the settings, removing the fallback window;
  - precompiled bytecode, `-I` in the shebang, `.containerignore`, release tooling;
  - any rename or rewording.

  Ideas go in the report.

## If unsure

Keep today's behaviour and today's names. Prefer moving a thing whole over splitting it, and record it under
PLAN-GAP. If a test cannot pass unchanged other than through the one harness line above, stop and report: never
change an assertion.

## The bar for review

Decision 24 (`docs/design/CONTROL.md`, "The bar"): fix real harm. Low-harm edge cases go under Known limits with
the reason. For this package, real harm includes:
- any behaviour difference;
- a name the tests, image checks or bench read that is no longer on the entry;
- a module found anywhere but the image's folder;
- a sandbox that sees more.

## Known limits

- **A local build from a used checkout fails image check 2.** A checkout where the tests ran carries `__pycache__`
  folders under `os/config`, because `os/.containerignore:7` drops only `tests/__pycache__/`. Check 2 then fails
  loudly. Hosted builds start from fresh checkouts. Carry this into the report's Known limits.

## Decided by the lead (2026-11-29)

1. **The old clock and battery drawing** stay in the hub's `Painter` until package 4 removes them. Moving them now
   would also move the town's colours and stage constants they draw with, for code that leaves soon after.
2. **The folder and package name** are `aresos-home` and `aresos_home`, matching the program's coming scope
   (`aresos-home.scope`) and view (`home`). The entry keeps its path `/usr/libexec/aresos-laptop-home` in this
   package; renaming it belongs to the step that starts the program.
3. **The hand-over is on record.** `linux-hub` agreed on 2026-11-29 that `linux-desktop` makes the split and leads the
   program, with the hub leading its content modules; `linux-hub` confirms the module map above before the build.
   `linux-laptop-home` is paused (board T531) and was told by board T625; no open branch edits
   `os/config/usr/libexec/aresos-laptop-home` (53c and 53f merged, 53e closed). `linux-aresos` reads the `os/ci`
   change and the new image paths before the merge, which waits for the R29 cut.

## After the merge

The lead (not the builder) updates the records that disagree with decision 3 and the harness line:
`docs/design/HOME-OUTSIDE.md:1197` and `:1254`, and `docs/HUB-HANDOFF.md:120` (the `linux-laptop-home` owner line,
at `:118` on main `ebc117e8`).
