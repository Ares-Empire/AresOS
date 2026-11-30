# 366: search outside (HOME-OUTSIDE package 6)

Branch `pkg/366-search-outside`, draft PR #188, from `main` at `8bd593b2` (main did not move through step 5). Six steps:
1 (Codex `gpt-6.2-sol` high), 2a, 2b, 3, 4 and 5 (fresh Claude Opus agents). The leads named in the merge conditions
read steps 1 to 4; step 5's `os/ci` commits wait for `linux-aresos`. The code head is `5d09f1a0`; the commit that
carries this text follows it.

**What the owner gets.** Super, pressed and let go, opens a search bar on his home screen over whatever is there,
without minimizing or activating anything; Escape, a second Super or a click outside it closes it, and the keyboard
goes back to the window that had it. If the native home is gone, Super falls to the world's own search; a stuck search
is ended within about 3 s by its missed beat and the home comes back with a toast that says so; Super+Ctrl+Escape ends
the home first, so the recovery terminal always gets the keyboard.

## Done

### For `linux-aresos` (both supervisor diffs, `rc.xml`, the first-action checks, the Super pin, the VM checks)

- **`rc.xml`** (`51b15acf`): `<keybind key="Super_L" onRelease="yes">` running `/usr/libexec/aresos-desktop search`;
  the recovery key `W-C-Escape` runs `/usr/bin/systemctl --user kill --signal=SIGKILL aresos-home.scope` first, then
  the terminal and `hide-cover` in today's order.
- **`aresos-desktop`, step 1** (`761b8724`): the `search` command (one `{"op": "search"}` request with a 1 s timeout;
  always exits 0 and prints nothing). The socket op signals SIGUSR1 to its own live helper child through
  `Popen.send_signal`, only once `helper_acked > 0` for that child, in all six states, with one log line either way
  (`search (Super): signalled the helper` / `... no live, acknowledged helper could be signalled`). The helper alone
  starts with SIGUSR1 ignored (`preexec_fn`). The state packet carries `search`: `world` in IN_WORLD, `none` in
  STOPPING, `view` elsewhere; a change sends a fresh `seq`.
- **`aresos-desktop`, step 2b** (`2ee3bd43`): `home_silent` read from the current helper's acks (`type(x) is int and
  x >= 0`, else one WARNING, and the ack's `seq` still counts). Each higher value is used once, at the ack that brings
  it: SIGKILL through `home_child` (launched) or `signal_home(home_pidfd)` (adopted), then the notice packet
  `{"op": "notice", "text": "The search stopped responding, so it was restarted."}`; during a query, a kill or a
  rotation, or with no home watched, a log line only. The end lands in `home_ended` with B365's waits. No `systemctl`,
  no wait.
- **The changed first-action checks** (`51b15acf`, the ones the brief names): the recovery key's two blocks in
  `os/ci/image-checks.sh`, `os/tests/test_everyday_account.py` and `os/tests/test_aresos_desktop.py` read the whole
  three-action list or find the terminal by its command. Besides these, only B365's exact-hello assertion changed
  (PLAN-GAP 6). No packet- or seq-count assertion broke because of the `search` field.
- **The Super pin** (`0d303aa0`, your should-fix 2 on step 1): the image check and `test_everyday_account.py` require
  exactly one keybind on `Super_L`, `onRelease="yes"`, whose one action is `Execute '/usr/libexec/aresos-desktop
  search'`, and none on `Super_R`.
- **Step 5's `os/ci`** (two commits for your read):
  - `4b984f12`, `os/ci/image-checks.sh`: `home_files` gains `search.py` (the pass line says ten files). The native
    home's import block asserts the exact set it loads (`aresos_home` with `finder`, `helper`, `look`, `pictures`,
    `process`, `search`, `surfaces`; JUDGMENT-CALL 5.2) and still refuses `town` and `paint`; its pass line names the
    finder and the search. The laptop home's `expected` set is unchanged.
  - `84618013`, `os/ci/vm.py` and `os/ci/overlay/checks.py`: before any key, the new action `native-home` waits (up to
    120 s) for one native home as uid 1001 in `aresos-home.scope` that stays the same process for `HOME_STEADY` (5 s)
    with no end logged. Then the VM check of Super: QMP `meta_l` alone; `super-open` waits for the supervisor's
    `search (Super): signalled the helper` (`desktop.log`) and the helper's `Super: asked the native search` and
    `Super: the native search has the keyboard` (`shell.log`); a screenshot `aresos-search.png`; QMP `esc`;
    `super-closed` waits for `Super: the native search closed` and checks the home is still the same process. Only then
    Super+Ctrl+Escape, and the `shortcut` action waits (up to 60 s) for a new `the native home …; retry in` line in
    `desktop.log` (the real `systemctl` kill ran) before `desktop_session`'s home wait and steady check. Every line is
    read where it lands; failures carry log tails through `checked_excerpt` (no credential). The host presses Super
    again (up to five times, 3 s apart) only while the supervisor had no acknowledged helper or the helper had no native
    search to ask (route 3's `Super ignored`); a search that was asked and never takes the keyboard fails
    (JUDGMENT-CALL 5.1). `rebind.py pending` recorded for `vm.py`. New `os/tests/test_vm_search_check.py` (11 cases: the
    line counting, the three answers to a Super, the close, the home-end wait, no credential in a failure, the host's
    order).
- **Rebind rows** in `os/manifest/ci/16/pending-rebind.json`: `366 step 1: Super's route and the recovery key's kill`
  and `366 step 2b: the beat's end and notices` (`aresos-desktop`), `366 step 5: the VM's Super check and the recovery
  key's wait` (`os/ci/vm.py`).

### For `linux-hub` (routes, beat, notices, the status drain and its guard, `HomeView`, `search.py`)

- **The status drain** (`daaee947`, the OS lead's should-fix 1): `Server.handle_status` reads everything queued (at
  most `STATUS_DRAIN_PACKETS` = 1024), applies only the newest state and acks it once; `Server.step` takes the Super
  flag, reads the status socket, then runs `Helper.search`, so a STOPPING `none` sent before the signal always counts.
- **Its guard** (`79a05f72`, step 5, your decision on step 3's finding): `Server` sets the status fd non-blocking
  itself where it registers it, so the drain can never block, also with a blocking socket and no `StatusPipe`; the
  comment at `STATUS_DRAIN_PACKETS` says so. A new case hands `Server` a blocking SEQPACKET socket: the empty drain
  returns (in a thread joined within 5 s) and a later state is applied and acked. With the guard removed it fails.
- **The routes** (`6fcfe22f`): `search_view` (only `view:home` that also asks for `view_alive`), `view_alive` and
  `notices` within 1.3; `search_requested` and `notice` go only to holders. Route 1 (`search_requested`, a 1 s
  deadline, the log lines), route 2 (53d's code, behind `search == "world"`), route 3 (`Super ignored: <why>`). A
  second Super while the search holds the keyboard sends `search_requested` again; Super while a request waits does
  nothing; a late answer counts; `view_focus` takes `surface` (`search`, `icons`); the route code has its own guard.
  The examples (`83835e7c`, `011472ab`) are read by name.
- **The beat and notices** (`7a438c0a`): only `view:home` holding `view_alive` with its last focus true for `search` is
  judged; more than 3 s since its last beat (its read time, judged at the round's `select` time) means silent, once per
  connection: one WARNING, `home_silent` up by one, an extra ack at once, and `home_silent` on every ack after. The
  notice packet is parsed beside the state (also before the first state), sent to holders of `notices`, and held 90 s
  for the first connections that gain `notices` after it, once each.
- **`HomeView`** (`77427792`, `c8052f32`): the hello asks for the search's grants and requires `views` only; each grant
  turns on only what needs it; `view_focus` (with `surface`) follows every accepted hello; the catalogue and the home
  are read as one pair with `HelperView`'s page rules; `focus_changed`, `alive` and `open` hop to the worker in call
  order; `activate_app` (or `open_app`) with `"screen": "world"`; `activated` is a success. No new import or public name.
- **`search.py`** (`20bcd042`): standard library only; ranks with `finder.search` over `catalogue_index` (houses marked
  mine first); the query (128 characters, a leading slash dropped), up to eight rows, the frame, the hint; the keys.
  The ranking cases are in `mod/src/test/resources/search-cases.json` (21 apps, 7 houses, 22 cases).

### For `linux-desktop` (surfaces, look, memory)

- **Surfaces** (`104b855d`, `f7e83243`, `6e8ee2ed`): `aresos-search` (overlay, exclusive keyboard while open, all four
  edges of the home output, exclusive zone -1, input region the whole output, made on open and destroyed on close) and
  `aresos-toast` (top layer, keyboard none, empty input region, bottom centre, 5 s, a newer line replaces it), drawn
  from look A's kit (`look.py` private names only). `load_gui` adds Pango, PangoCairo and pycairo and lays out one line
  at start. One stderr line per open and close, never a query.
- **Memory** (step 5, `5d09f1a0`): `os/tests/home_memory.py` now opens the search once in each native run (a virtual
  keyboard on the rig's seat, as a real session has, and a 1.3 stand-in that grants the search), samples it open after
  15 s, closes it with Escape and takes the at-rest sample B365's bound uses 15 s later. Numbers under Verified.

## Reads before merge

- **`linux-aresos` (the OS lead):**
  - step 1, the supervisor and `rc.xml` (2026-11-30 08:40): CLEAN, with two should-fixes, both closed in step 2a (the
    status drain, `daaee947`, and the Super pin, `0d303aa0`);
  - both of those commits (08:58): CLEAN, with one optional comment, added in `7a438c0a`;
  - step 2b's supervisor commit `2ee3bd43`: CLEAN, agreeing with its judgment calls and the frozen-helper limit;
  - step 5's `os/ci` commits (`4b984f12`, `84618013`), the `vm.py` rebind row, the status socket guard (`79a05f72`)
    and the lead's `check_aresos_home.py` fix (11:08): CLEAN, with two notes kept as known limits and the IN_WORLD
    plan gap accepted, subject to the review's confirmation (given).
- **`linux-hub` (the lead):** step 1's helper check, step 2a's routes, step 2b's helper commits and step 3's `HomeView`:
  CLEAN. The lead decided that `Server` guards its own status socket (step 5, `79a05f72`).
- **`linux-desktop`:** step 4, the surfaces: CLEAN, accepting the `IMContextSimple` plan gap.
- **REVIEW-1**, a fresh Claude Opus agent, the whole package at `ee78242c`: **SAFE**, no must-fix. Its two
  should-fixes are closed by the lead: `test_aresos_cover.py` writes `rig_rc` instead of the real `rc.xml`, and a new
  `test_search_sends_a_changed_state_before_it_signals` fails when `request_search`'s `sync_helper()` is removed
  (checked by the lead). Its nit is closed too: the supervisor-to-helper cross test now checks the parsed `search`
  value. Its two known limits are added below.

## Verified

Each module ran alone, `python3 -m unittest discover -s os/tests -p '<module>'`, inside `.work/366`'s runners (bwrap,
no network, a tmpfs `/run`, `env -i`, temporary HOME and XDG folders, `/usr/bin/false` for `systemctl` and
`systemd-run`; the layer library from `.work/366/layer/` for the rigs), one headless run at a time. The two explicit
scripts ran through `.work/366/run-check.sh` (the same isolation).

**Step 5's runs, on the final code:**

| Module or check | Result |
| --- | --- |
| `test_vm_search_check.py` (new) | `Ran 11 tests` · `OK` |
| `test_guardian_vm.py` (reads `vm.py`'s order) | `Ran 20 tests` · `OK` |
| `test_control_vm.py`, `test_console_keymap.py` (dispatch through `checks.check`) | `Ran 109 tests` · `OK`; `Ran 21 tests` · `OK` |
| `test_checkout_sources.py` (after the rebind, and again at the end) | `Ran 10 tests` · `OK` |
| `test_aresos_shell_search.py` | `Ran 73 tests` · `OK` (72 and the guard's case) |
| `test_aresos_shell.py` | `Ran 80 tests` · `OK` |
| `test_aresos_shell_guardian.py` | `Ran 30 tests` · `OK` |
| `test_aresos_home.py` (layer, required) | `Ran 58 tests in 31.3s` · `OK` |
| `test_everyday_account.py` | `Ran 37 tests` · `OK` |
| `os/tests/check_aresos_search.py` (new, explicit) | `SEARCH_CHECK_PASSED`, three runs in a row |
| `os/tests/home_memory.py` (explicit) | exit 0, `"passed": true` |

- **The image-check blocks against the checkout** (paths swapped for the checkout's, as step 1 did): the file list
  equals the package's tracked files; the native home block printed `NATIVE_HOME_IMPORTS aresos_home
  aresos_home.finder aresos_home.helper aresos_home.look aresos_home.pictures aresos_home.process aresos_home.search
  aresos_home.surfaces` and `NATIVE_HOME_GTK 4 22 cairo gtk4-layer-shell 1 3 0` (exit 0); the laptop home block printed
  its unchanged set (exit 0); the native block with `import aresos_home.town` added failed. `bash -n
  os/ci/image-checks.sh` and `python3 -m py_compile os/ci/vm.py os/ci/overlay/checks.py` passed.
- **`rebind.py pending`** printed `pending: 8 bound files differ from the active bindings, 0 removed`.
- **The end-to-end check** `python3 os/tests/check_aresos_search.py` (new; explicit, never imported by discovery):
  three runs in a row, each `SEARCH_CHECK_PASSED` with about 21 s of rows. Its isolation is
  `HomeHeadless.start_session` (bwrap, a tmpfs `/run`, its own network namespace, a private `dbus-run-session`) inside
  the runner's bwrap. Its labwc runs a copy of the image's `rc.xml` in which every `Execute` is a stand-in script in the
  fixture folder: Super runs the real `aresos-desktop search` from the checkout with the fixture's `XDG_RUNTIME_DIR`;
  the recovery key's kill SIGKILLs the fixture's home only (a PID file and the fixture's marker in that process's
  environment, never a name: bwrap shares the PID namespace with the owner's session); the terminal is
  `foot --app-id recovery`; `hide-cover` and the level keys are markers. The real helper runs under a stand-in
  supervisor (state packets and acks; SIGUSR1 after the first ack, with SIGUSR1 ignored at the helper's start; the home
  started, and restarted 2 s after each end; each higher `home_silent` used once, by SIGKILL through the home's `Popen`,
  then the notice; frozen, it does nothing). The real native home; a stand-in world (`foot --app-id aresos-desktop`,
  maximized and at the bottom by the copied rules); a stand-in desktop client (minor 2, `shell_search`, world ready).
  The rows, as printed:
  1. Super opens the native search over the world (overlay, exclusive keyboard); no window is minimized or activated;
     Escape gives the world the keyboard back (letters typed while it was open never reached the world).
  2. **labwc runs the lone-Super binding while the search holds the exclusive keyboard; the second Super closes it**
     (the helper's `Super: asked the native search again, which has the keyboard`, then `closed`). Not a known limit.
  3. Over the world with a part-screen window (its own app id) above it: nothing minimized; Escape gives the world, not
     the window above, the keyboard.
  4. Over a maximized `foot` (the image's `foot` rule): nothing minimized; Escape gives that `foot` the keyboard back.
  5. The home killed: Super reaches the stand-in desktop's `shell_search` (route 2; `Super: the search over the world`).
  6. The home stopped (SIGSTOP) while the search holds the keyboard: the home gone after 3.0 s and the keyboard back with
     the world after 3.1 s (bound 6 s), in all three runs; a Super within the held restart reaches `shell_search`; the
     restarted home shows the notice as an `aresos-toast` surface.
  7. The GTK thread alone hung (SIGUSR2 to the check's copy, the real program with that one hook): the same, 3.0 s and
     3.1 s; the restarted home shows the notice.
  8. The recovery key with the home stopped and the stand-in supervisor stopped (RECOVERY: route 1 only, the picture
     showing): the terminal gets the keyboard, once with the kill at once and once with the kill landing 3 s after the
     terminal mapped (asserted: the home was still alive when it mapped); the three actions ran, never the Super
     binding; after the supervisor resumes and the home restarts with its picture, the terminal still holds the keyboard.
  No log of the run holds the token or the nonce. Mutation: the helper's `VIEW_SILENT` raised to 30 s fails row 6 (rows
  1 to 5 pass). Evidence: `reviews/366-search-outside/evidence/search-over-the-world.png` (gitignored, added with `-f`).
- **Memory** (`os/tests/home_memory.py`, five alternating native and laptop-home pairs; the client-test lock free and
  no Gradle running before and after; KiB; `reviews/366-search-outside/evidence/home-memory.jsonl`):

  | Pair | Search open `Pss_Anon` | At rest after it `Pss_Anon` | Awake `Pss_Anon` | Laptop home `Pss_Anon` | Open / at rest / laptop `Pss` |
  | --- | --- | --- | --- | --- | --- |
  | 1 | 22,948 | 22,956 | 22,932 | 30,932 | 53,915 / 49,875 / 66,116 |
  | 2 | 22,940 | 22,948 | 22,924 | 30,952 | 53,885 / 49,844 / 66,432 |
  | 3 | 22,948 | 22,956 | 22,932 | 30,944 | 53,841 / 49,800 / 66,192 |
  | 4 | 22,940 | 22,948 | 22,924 | 30,936 | 53,699 / 49,657 / 66,443 |
  | 5 | 22,940 | 22,948 | 22,928 | 30,948 | 53,780 / 49,739 / 66,347 |

  **B365's bound holds:** the at-rest median `Pss_Anon` is **22,948 KiB** against the laptop home's **30,944 KiB**
  (margin 7,996 KiB; B365 measured 21,740 against 30,788, so the search, Pango, PangoCairo, pycairo and the start-up
  layout add about 1.2 MiB at rest). The search open: median 22,940 KiB `Pss_Anon`; its extra `Pss` (about 4 MB) is
  its shared buffers. No GPU driver was mapped (the sampler refuses one), and the awake samples had no `gdk-wayland`
  mapping left.
- `git diff --check` passed on every step-5 commit; no committed text holds a token, a nonce or the owner's name.

**Steps 1 to 4** (their full records are in PROGRESS.md's step sections):
- step 1: `test_aresos_desktop.py` 225 OK (skipped 1), `test_aresos_guardian_loop.py` 49 OK, `test_aresos_shell_search.py`
  36 OK, `test_everyday_account.py` 36 OK, `test_checkout_sources.py` 10 OK. `check_super_key.py` in the rig: a lone tap
  and a 2 s hold run the search once; Super+X and Super+Tab never; Super+Ctrl+Escape in either modifier order runs the
  three recovery actions in order and no search.
- step 2a: search 62, views 45, protocol 22, open_apps 33, shell 80, shell_home 17, shell_guardian 27, everyday 37, all
  OK; three mutations failed.
- step 2b: search 72, guardian 30, open_apps 34, views 45, protocol 22, shell 80, shell_home 17, checkout 10,
  aresos_guardian 110, desktop 232 (skipped 1), guardian_loop 50, all OK; the helper's and the supervisor's mutations
  failed.
- step 3: home_search 10, home 37 (four runs), laptop_home 16, laptop_home_native 38 (skipped 2), all OK; mutations
  failed.
- step 4: home 58, home_search 10, laptop_home 16, laptop_home_native 38 (skipped 2), all OK; `SearchSurfaceTest`
  twice more in a row; mutations failed; pictures `search-open.png`, `toast.png`, `toast-over-full-screen.png`.

**Hosted runs** (dispatched by the lead, 2026-11-30):
- On the code head `47d83f7a`: `checks_only` run 46400653438 **success**, with the pull request's Mod workflow and
  home-paths. An earlier `checks_only` on `ee78242c` (46396673282) was cancelled as superseded. `check_build=build` run
  46401042924 **failed outside the package** at "Install pinned tools on disposable runner" (11:15:47 to 11:26:43 UTC,
  exit 100): `snapshot.ubuntu.com` answered 503 Service Unavailable on several index files, and the build and VM steps
  were skipped.
- Main (B367, the signed tool cache, `4f0532c2`) was merged in as `2aa8f0b9`. The only conflict was the notes list in
  `os/manifest/ci/16/pending-rebind.json` (both sides kept); every bound file still matches its recorded bytes.
- On the final code head `2aa8f0b9`: `checks_only` run 46468361197 **success**; the pull request's Mod workflow and
  home-paths pass. `check_build=build` run 46468433336 **success** (17:50 to 18:54 UTC): the tools came from the signed
  mirror in 35 s (`route=mirror artifact=15393207203 run=46439147359`), and both UEFI VM passes printed "UEFI VM checks
  passed: session, updater/sleep policy, Super and the native search, recovery shortcut, ...". In each pass Super
  opened the native search with the keyboard (signalled 1, asked 1, keyboard 1) and Escape closed it with the same home
  still running (`home_ends` 0). The recovery key then ended the home once (`home_ends` 0 to 1). The search picture is
  in the run's `check-build-evidence` artifact (`vm-pass-*/aresos-search.png`).

## Not verified

- **The VM checks** (`native-home`, `super-open`, `super-closed`, the recovery key's home end) ran in the hosted build's
  two UEFI VM passes (run 46468433336, above) and passed; they are verified in the VM, not on the laptop.
- **Left for the laptop** (a person at the real session):
  - Super over the real world and over full-screen Chrome;
  - the real game's pointer lock (whether the search gets keys, and clicks, while the game holds a locked pointer);
  - the recovery key with the real supervisor stopped (section 12's release check, `:1629-1631`).
- The end-to-end check's pointer-lock row (PLAN-GAP 3).

## JUDGMENT-CALL

The brief does not settle these; each is cheap to change.

**Step 5**
1. The VM presses Super again (up to five times, 3 s apart) only while the supervisor logged no acknowledged helper or
   the helper logged route 3's `Super ignored`: a home seen steady for 5 s may still be before its hello on a slow VM.
   An asked search that never reports the keyboard within 30 s fails at once. Rejected: one press after a long sleep
   (slower, and still a guess).
2. The native home's import block asserts the exact module set rather than only refusing `town` and `paint`: a new
   import (an icon decoder, the town) then fails the image check. Going back is one line.
3. The end-to-end check is a new file, `check_aresos_search.py`, beside `check_aresos_home.py` (the brief allows
   either): its stand-in supervisor, desktop client and `rc.xml` stand-ins differ from B365's, which stays as it was.
4. The VM check keeps a screenshot of the open search (`aresos-search.png`) as evidence; nothing asserts on it.
5. The check's stand-in kill finds the home by a PID file and the fixture's marker in `/proc/<pid>/environ`, never
   `pkill` or a name: bwrap here shares the PID namespace with the owner's session.
6. The memory run opens the search with a virtual keyboard on the rig's seat (without one the search closes itself
   within 1 s) and samples it after 15 s open; the at-rest sample comes 15 s after Escape.
7. The check spaces its Super presses 0.5 s apart: the helper takes two Supers closer than `SEARCH_COALESCE` (0.3 s)
   as one press, by design (53d).

**Step 4** (`linux-desktop`)
1. The search closes on a click's release outside the box, any button; the press and the release both go to the
   search. A click inside the box does nothing.
2. Sizes in GUI units (one unit is `height // 360`, 1 to 4): the bar 260 wide, a fifth of the way down, centred; the
   field a slot 20 high with a `gold-300` edge while it has the keyboard; up to eight 20-unit rows, the framed one on
   `stone-600` with gold; the hint in `ink-quiet`; Jersey 10 at 14 pt per unit, antialias off.
3. The toast is a plate up to 480 units wide, 28 high, 12 above the bottom, ellipsized; exclusive zone 0; a newer line
   replaces the surface.
4. A second Super, or the deadline, before the search ever had the keyboard closes it with no `view_focus` false.

**Step 3** (`linux-hub`)
1. Without `search_view`, a focus report for `search` goes without `surface` and an open without the screen hint.
2. Every connection end hands `None` to the catalogue: "Opening is back in a moment", no rows, the query stays.
3. A malformed notice is dropped and never ends the connection; a bad catalogue row, house or home revision does.
4. Any committed text appends (controls, DEL and lone surrogates are not typed); a leading slash is dropped once.
5. Up and Down stop at the ends; a new catalogue keeps a moved frame while its row is shown; typing gives the frame back.
6. Rows carry id, name and framed only.
7. The model makes the toast line for a failed open, in the typing line's words.
8. The catalogue is read only when `apps` is given.
9. With neither `open_app` nor `activate_app` granted, an open answers `UNAVAILABLE`.
10. `app_state` is asked for; nothing reads it in 6.
11. The ranking cases leave accents out (the finder is accent-sensitive); the mod's `AppSearch.java` will need changes
    to pass the file.

**Step 2b** (`linux-hub`, `linux-aresos`)
1. The beat is judged at the time the round's `select` returned.
2. A notice's other keys are ignored; "control character" is Unicode `Cc`, and a lone surrogate is refused too.
3. The supervisor sends the notice also when its SIGKILL finds the home already gone; any other failure sends none and
   keeps the home watched.
4. Only the newest notice kept by the first-state wait reaches the helper; its 90 s start when it was read.
5. Exactly 90 s after a notice, a new connection still gets it.

**Step 2a** (`linux-hub`)
1. A 1.2 view's `view_focus` never reads `surface`.
2. `"surface": "search"` from a 1.3 view without `search_view` is `malformed`.
3. "has the keyboard" and "closed" are logged on transitions of one connection's search focus.
4. A view that leaves is noticed in `tick` of the same round or at the next Super, never inside `disconnected()`.
5. Two log lines the brief does not name (the second Super, the press while a request waits).
6. A late answer does not call off route 2's pending world activation.
7. The status drain applies only the newest state of a read.

**Step 1** (`linux-aresos`)
1. A changed snapshot is published before signalling when both reach the supervisor in the same loop round, so the
   helper never acts on the old `world` policy at the start of a stop.

**The lead's calls, for the owner** (Decided 7): Escape closes the search, and a second Super closes it (now confirmed
in labwc 0.9.6 by the end-to-end check's row 2).

## PLAN-GAP

1. **Step 1:** part A's recorded-case prediction missed labwc's `actions_run` (`src/action.c:1627-1637`), which clears
   the pending binding before it runs actions. Observed: Super held through a click on a window or a window drag runs
   no search; through a click on the background, one; a letter held across Super's press, one in either release order.
2. **Step 4: `Gtk.IMContextSimple` instead of `Gtk.IMMulticontext`.** On labwc the multicontext takes the Wayland
   text-input path and composes nothing without an input method daemon (the rig's composed character failed with it);
   the simple context handles dead keys, compose and the keyboard's layout itself, as `aresos-laptop-home:247-250`
   does. Known limit: an input method daemon (ibus, fcitx) does not reach the search; AresOS runs none.
3. **Step 5, the pointer-lock row: not built.** Nothing on the laptop can lock a pointer in the rig (no weston clients,
   no pywayland, and GTK 4 has no pointer lock), and a raw xdg-shell, `wl_shm` and pointer-constraints client was
   outside the step. The real game's pointer lock stays on the laptop list. From the source: labwc runs keybinds in
   `keyboard.c` apart from pointer constraints, and the search takes keys through its exclusive keyboard, so keys
   should reach it; whether clicks reach it under a lock is unknown.
4. **Step 5, the IN_WORLD VM check: not built.** The guardian rig's stand-in game (`os/ci/overlay/GuardianGame.java`)
   speaks only the supervisor's lifecycle protocol. IN_WORLD needs the helper's `world_ready` from a desktop client
   holding the launch nonce, a minor-2 hello offering `shell_search`, and a window with app id `aresos-desktop` for the
   helper to activate: a Wayland client in the guest. The guardian scenarios also require no app window before the power
   key, and both VM passes end in a power-off, so it needs a scenario or a third pass of its own: not cheap. Route 2
   is covered by the end-to-end check's rows 5 to 7 against the real helper, and by 53d's tests.
5. **Step 5, found; fixed by the lead:** B365's `os/tests/check_aresos_home.py` copied the image's `rc.xml` with its
   real `Execute`s, now including the recovery key's `systemctl --user kill`. It sends no key and its labwc has no input
   device (`WLR_LIBINPUT_NO_DEVICES=1`), so nothing could run, but it broke this package's rule that every `Execute` in
   every copy is replaced. The lead changed it to write `home_headless.rig_rc(path)`. The check passed after the
   change in `.work/366/run-check.sh`'s isolation (2026-11-30 11:04, all seven rows), and B365's tracked evidence was
   unchanged. REVIEW-1 found the same in `os/tests/test_aresos_cover.py`, whose labwc runs outside bwrap; the lead
   changed it to `rig_rc` as well.
6. **B365's exact-hello assertion changed** (step 3, REVIEW-1's nit): part E has HomeView ask for thirteen capabilities,
   so `test_aresos_home.py`'s check of the hello's exact capability list follows it. The brief's "change no existing
   assertion" did not foresee it; the change is what part E specifies.

## Known limits

Low harm under decision 24 (`docs/design/CONTROL.md:348`), each with its reason.

**From the brief:**
- A late answer can leave two searches open (the native one with the keyboard, the world's behind it): Escape twice;
  only after the native search took over a second to show.
- A hung helper ends the beat's judgment: only the recovery key or a helper recycle helps.
- Every press of the recovery key restarts the native home, search open or not: one counted end, the picture gone for
  about 2 s.
- With the user manager hung, the recovery terminal opens but gets the keyboard only when the kill lands.
- Only `Super_L` is bound.
- Super with the pointer or a held key can open the search (labwc's on-release rule; PLAN-GAP 1 has the real cases);
  Escape closes it.
- A home hung at rest is never ended by the beat; in IN_WORLD each Super then waits route 1's 1 s before the mod's
  search.
- A home that hangs on every open holds the keyboard about 3.5 s on each Super until the beat ends it (the check
  measured 3.0 s to its end and 3.1 s to the keyboard).
- A home that goes silent while the supervisor's query runs is not ended by that beat.
- Super does nothing while the helper restarts or before its first ack.
- Supers pressed while the supervisor is stalled wait on its socket; when it resumes, one search opens late.
- During the start-up cover, an app opened from the search maps under the cover until it ends.
- A search left open when a stop begins stays over the black screen until he closes it.
- A launch that fails after it started shows no toast.
- The rows show names only, no icons.
- Two rankers, the mod's and the finder.
- A toast on the top layer is hidden by a true full-screen window (step 4's rig confirmed it).
- The fallback still minimizes: route 2 uncovers the world as today.
- Until 23c places windows, the chosen app opens where labwc puts it with two screens.
- Each Super starts one short Python process (`aresos-desktop search`).

**Added by the steps:**
- (1) Super can be missed during the helper's start or replacement; a supervisor stall can leave a queued search to be
  handled after the CLI has already timed out.
- (2b) A helper that stops between judging the beat and sending its ack, for longer than the home's restart wait but
  under the supervisor's 10 s recycle, while the silent home ends otherwise, ends the next home once with its late ack.
- (2b) A failed notice send is not repeated: the restarted home shows no notice; the log still says why.
- (3) An open whose connection ends before its reply answers `UNAVAILABLE` only after the 5 s timeout; the app may
  have opened.
- (4) An input method program (ibus, fcitx) does not reach the search (PLAN-GAP 2).
- (4) A `screens` change while the search is open does not move it; an output unplugged under it ends its surface, and
  the search closes through `is-active` (not rig-tested).
- (5) Two Supers closer than 0.3 s are one press (53d's `SEARCH_COALESCE`), also when the first opened the search and
  the second was meant to close it.
- (5) The VM checks Super only in SETUP (PLAN-GAP 4). REVIEW-1 confirmed that the unit tests, the real-loop CLI test
  in IN_WORLD, the end-to-end check's route-2 row and the SETUP VM check cover the world's route together; no test drives
  the real helper's fallback from the real supervisor's IN_WORLD packet in one run.
- (REVIEW-1) While the search is open, labwc keeps the window behind it as its active window (`seat.c:605-607`,
  `action.c:831-846`), so Alt+F4 over the search closes that app, or asks the world to save and quit, instead of
  closing the search.
- (REVIEW-1) A search that already holds the keyboard but reports it after route 1's 1 s deadline: the fallback raises
  the world, and Escape then gives the keyboard to the world rather than the window that had it. Nothing else opens.
- (OS lead's read of step 5) The VM's Super retries overwrite `super-open-result.json`, so the evidence keeps only the
  last attempt; and the recovery-key check would also accept a home that crashed on its own between Escape and the
  key, a window of milliseconds after the identity check.

## Open questions

None. `linux-aresos` read step 5's two `os/ci` commits (`4b984f12`, `84618013`) as CLEAN on 2026-11-30.

## Left in `.work/366/`

About 5.6 MB in all, nothing over 500 MB: the labwc 0.9.6 source RPM (560 KiB) and its extracts (`labwc-0.9.6/`, 2.9
MB; `srpm/`, 548 KiB), the layer library (`layer/`, 136 KiB, which every rig run needs), the runner scripts (`run-*.sh`,
`run-check.sh`), the steps' logs, `aresos-shell.bak` (284 KiB, an earlier step's copy), `rig-debug.log` and one
mutation folder from an earlier step. Step 5 removed 104 empty per-run scratch folders.

---
