Verdict: NOT READY

Brief `briefs/366-search-outside.md` at 629f7a91 (base 1459c9ad). Fresh Claude Opus review, read-only. labwc
references are to the 0.9.6 source (Fedora's source RPM, as `os/labwc/labwc.lock.json` pins it), read from a local
extract. That extract carries B321's draft patch, so `keyboard.c` and `seat.c` line numbers may be off by a few.

## Must fix

1. **Part B, "The way back after the search", and Decided 3: the labwc fact behind it is wrong, and as written it takes
   the keyboard away from the recovery terminal.**
   - **What labwc really does.** `desktop_topmost_focusable_view` (`src/desktop.c:138-149`) walks `server->views`
     from the front. That list is the order windows were raised in, not the order they are drawn in.
     `move_to_front` (`src/view.c:2165-2169`) puts the view at the head of the list and raises its scene node only
     inside its own tree. So `ToggleAlwaysOnBottom` (`rc.xml:53`) changes where the world is drawn, not where it sits
     in the list. And every way the world gets the keyboard raises it:
     - a click: the default Client mousebind is Focus then Raise;
     - Alt+Tab: `cycle.c:216`;
     - a foreign-toplevel activate, which is how the helper and Super's route 2 activate it: `wlr-foreign.c:50`.
     
     So with the world active and a part-screen app drawn above it, the world is at the head of the list, and labwc
     gives the keyboard back to the world when the search's surface goes. The brief's "With the world in front and a
     part-screen window above it, that is the other window" is false, and so is Decided 3's "labwc alone would hand
     the keyboard to that app". That was the reason for building the way back, and it does not hold.
   - **When labwc picks a different window.** Only for a window that was raised while the search held the keyboard
     but could not take the keyboard itself. A window that maps is raised and then refused the keyboard under the
     exclusive layer (`view_impl_map` → `desktop_focus_view`, `src/view-impl-common.c:16`; `seat_focus` returns
     early, `src/seat.c:778-784`). The same goes for an Alt+Tab choice made while the search is open, or an
     activation request. In each case labwc's pick is the right one. The recovery terminal is the first such window.
   - **What goes wrong.** A search is open, or hung, over the world, and the user manager is slow (a failure mode the
     brief itself lists in Part A):
     1. He presses Super+Ctrl+Escape.
     2. foot maps first: it is raised but does not get the keyboard.
     3. The kill lands, and labwc focuses foot, because foot is now at the head of the list.
     4. The helper sees `view:home` disconnect "while it holds the keyboard for search". The recorded window is the
        world, which still exists, is not minimized and is not active, so the helper activates the world.
     
     The keyboard ends up with the hidden game behind the maximized recovery terminal, and `retry` is typed into
     Minecraft. The brief says the terminal "gets the keyboard when the kill lands". With the way back it does not. An
     Alt+Tab choice made while the search was open is undone the same way.
   - **Fix.** Before step 2 builds the way back, check labwc's own behaviour in a private labwc (`home_headless.py`'s
     rig): activate an always-on-bottom stand-in world, put a part-screen foot above it, then open and destroy an
     exclusive overlay surface.
     - If the world gets the keyboard back, as the source says it will, drop the way back, `handoff` and the
       `shell_focus` suppression. Escape over the world then changes no activation at all.
     - If any way back stays, it must never take the keyboard from a window that mapped or was raised after the search
       took it. Step 5's recovery row must then include the terminal mapping before the kill lands.

## Should fix

1. **Part E/F: a bring-back would toast as a failure.** `launch_result` (`aresos_home/helper.py:103-112`) accepts
   only `starting`, `focused`, `background` and `closed`. `activate_app` answers `{"state": "activated"}`
   (`aresos-shell:4454`, `:4638-4639`). So Enter on an app that is already open sends `activate_app`, the reply goes
   through `launch_result`, comes out as `failed` / "Could not open the app", and every successful bring-back shows
   an error toast.
   - Fix: accept `activated`, or give the search its own mapping. The old home never gets that state, so it does not
     change. Add a step-3 case for an app that is already open.
2. **Part C: the supervisor compares with "the last value it acted on".** Suppose `home_silent` 1 arrives while a
   query, a kill or a rotation runs, or while no home is watched. The supervisor only logs it, and its "last acted"
   stays 0. Every later ack carries `home_silent` 1 again, so the next home it watches is SIGKILLed although no beat
   was missed. That is real harm under the bar ("the native home being killed for anything but a silent keyboard
   beat"). It is rare, but the brief's wording makes it the rule.
   - Fix: keep the highest value seen, whether or not the supervisor acted on it. Test that a value seen during a
     query, kill or rotation never ends the next home.
3. **Step 1's key rig will hit cases the brief calls failures and cannot be fixed in scope.** In labwc 0.9.6 the
   matched on-release binding (`cur_keybind`, `src/input/keyboard.c:45-52`) is replaced only when the next key press
   goes through matching (`:550`). It runs on any key release (`:509-516`). Apart from that it is cleared only on
   reconfigure. Two consequences:
   - Super held through a pointer click or drag, then released, runs the search. `rc.xml` loads the `<default />`
     mousebinds, and W-Left drag moves a window.
   - A key held from before Super and released while Super is down runs the search on its own release, and again on
     Super's release.
   
   The brief says "Anything but the lone tap that runs the search marker is a failure" and gives no next step, so
   the builder will stop or start patching labwc.
   - Fix: write down the expected outcomes. Both cases above fire. Key chords pressed after Super (Super+X,
     Super+Tab, Super+Ctrl+Escape in any order) do not, and stay hard failures. Add both cases to Known limits. A
     labwc patch that clears the binding on a pointer press would be the lead's separate call.
4. **Rules for this package: rig isolation is not stated where it matters.**
   - **Why it matters.** `check_aresos_home.py:169` copies the image's `rc.xml` as it is, and after step 1 that copy
     holds the real `systemctl --user kill ... aresos-home.scope`. It is harmless there only because
     `laptop_home_headless.start_session` (`:198-211`) runs everything in bwrap, with a tmpfs `/run`, its own network
     namespace and a private `dbus-run-session`.
   - **The gap.** If `$XDG_RUNTIME_DIR/systemd/private` is missing, `systemctl --user` falls back to
     `DBUS_SESSION_BUS_ADDRESS`. Step 1's rig scrubs only `WAYLAND_DISPLAY`, `DISPLAY` and `LABWC_PID`. If it misses
     one replacement while that variable is inherited, the command can reach the owner's user manager. Step 5's
     check replaces only "the recovery key's first action".
   - Fix: three rules.
     - Every rig that runs a labwc runs inside `laptop_home_headless`'s isolation.
     - Every `Execute` in every copy of `rc.xml` is replaced, in steps 1, 4 and 5.
     - `aresos-desktop search` runs only with a private `XDG_RUNTIME_DIR`. Once 366 is installed on the laptop, the
       real one would open the owner's search.
5. **Merge conditions and step 5: `os/ci/vm.py` is a bound file.** It is in the active source bindings and in
   `os/manifest/ci/16/pending-rebind.json:42`. Step 5 changes it (QMP `meta_l`), but neither step 5 nor the merge
   conditions mention a rebind for it.
   - Fix: step 5 runs `rebind.py pending` after its last change to `vm.py`. The merge condition reads "for every
     bound file changed (`aresos-desktop`, `vm.py`)".
6. **Step 2 is too big for one builder.** It carries parts B, C and D across the helper and the supervisor, about 25
   test cases in five modules, at `xhigh`, within about 80 tool calls.
   - Fix: split it in two, matching the two reads:
     - 2a: the grants, the routes, the deadline, `view_focus`'s `surface` and the examples. Helper only; `linux-hub`
       reads it.
     - 2b: the beat, `home_silent` and notices, helper and supervisor; `linux-aresos` reads the supervisor half.
     
     Both get smaller if the way back goes.
7. **Part E: HomeView should send its focus again after each reconnect.** `HelperView` does this after every hello
   (`helper.py:265`), but the brief's HomeView does not. After a helper restart with the search still open, the new
   helper never hears `view_focus` true for `search`. It then never judges the beat, so a hang needs the recovery
   key, and it takes the next Super as "open".
   - Fix: send the current `view_focus`, with its `surface`, right after each accepted hello, and test it.
8. **Part C/F: the beat's rule doesn't match the helper's rule.** The view beats "while its search surface holds the
   keyboard". The helper judges by the last `view_focus` true for `search`. If GTK reports the keyboard gone while
   the surface is still open, the beat stops but no `view_focus` false is sent, and a healthy home is killed after
   3 s. That can happen when another exclusive layer takes the keyboard, for example B321's Deskflow barrier
   (`aresos-input-barrier`, exclusive) once it lands, or a session lock.
   - Fix: the view sends `view_focus` false for `search` whenever `is-active` turns false while the search is open,
     and true again when it comes back. It beats for as long as its last report was true.
9. **Step 5's VM check reads lines that don't exist or can't be read.**
   - The check expects the helper's `Super: the native search` line, but Part B defines only the line for no answer.
   - It expects "the home's open line", but the home writes that line to stderr. In the VM the session runs greetd →
     `aresos-session` → `dbus-run-session` → labwc (`os/config/usr/bin/aresos-session`), and the overlay checks read
     only `~/.local/state/aresos/*.log` (`logged`, `os/ci/overlay/checks.py:104-110`).
   - Fix: define route 1's log lines in Part B (sent, and answered). Read `desktop.log` and `shell.log`, and confirm
     the open through the helper's line for `view_focus` true for `search`.
10. **Step 2: the beat's end is tested only against the fake runner.** The supervisor tests use `FakeRunner`, so the
    real path is never run: SIGKILL through `home_child` once `systemd-run` and `env` have exec'd the home
    (`home_command`, `aresos-desktop:1138-1143`).
    - Fix: add one `test_aresos_guardian_loop.py` case. A stand-in helper sends an ack with `home_silent` 1. The
      stand-in home, started through the stand-in `systemd-run`, gets SIGKILL once, and its end goes through
      `home_ended` with the 2 s wait. A repeated value does nothing.
11. **Part E: `look.py` needs the same naming rule as `helper.py` and `finder.py`.** The old entry star-imports
    `look.py` too (`aresos-laptop-home:39`), and step 4 adds to it, but Part E's "no new public name" rule covers
    only `helper.py` and `finder.py`.
    - Fix: extend the rule to `look.py`, or ask for private names there.

## Known limits to add

- **Super with the pointer or a held key** opens the search (should-fix 3): Super held through a click or a
  window drag, or a key still held from before Super and released while Super is down. Low harm: Escape closes it.
- **A home that is hung at rest** (not holding the keyboard) is never ended. In IN_WORLD every Super waits route 1's
  1 s deadline before the mod's search; in other states Super does nothing. If that home wakes later, it opens a
  search for the request it missed.
- **A home that hangs on every open** holds the keyboard about 3.5 s on each Super until the beat ends it. Only
  `HOME_RESTART`'s backoff limits it.
- **Super does nothing while the helper restarts** or before its first ack: both routes need the helper (53d's
  limit too).
- **Supers pressed while the supervisor is stalled** wait on its socket. When it resumes, one search opens late
  (the helper coalesces them).
- **The notice is lost if the home's restart waits more than 10 s:** a second end within a minute waits 10, 30 or
  60 s.

## Nits

- `briefs/53-laptop-home-build.md` "item 9" is the fifth bullet (`:187`), and the section runs `:180-188`.
- "Exits 0 within 1 s" can't hold against a socket that never answers: the 1 s timeout plus interpreter start-up
  comes to about 1.2 s. Say "gives up after 1 s and exits within 2 s".
- `view_alive` from a view without the grant: today's dispatcher answers `invalid_state` for any view operation
  outside `VIEW_OPERATIONS` (`aresos-shell:3894-3895`), but the brief says `unknown_operation`. Pick one.
- The `image-checks.sh` pass line says "the nine package files". With `search.py` it is ten.
- Check that `home_silent` is a non-negative int before the supervisor uses it.
- Point step 3 at `town.py:247-250`: the typing line marks the houses `mine` before `catalogue_index`, so
  `search.py` must do the same.
- The rule "change no existing assertion except part A's" may meet a packet- or seq-count assertion. `search` adds a
  state packet on entering STOPPING (`world` stays `awake`). Say what the builder does then: report it, and
  `linux-aresos` reads it.
- The VM Super check should close the search (Escape) and see the keyboard back before the later VM steps send
  keys.
- Step 5's SIGSTOP row: "the next Super reaches `shell_search`" holds only before the restarted home connects. Let
  the stand-in supervisor hold the restart, or say "within the restart wait".
- The beat's time is when the helper reads it, and the judging happens in `tick` after that round's reads
  (`Server.step` already reads before it ticks). Say so, so that a stall of the helper never counts against the view.
- The route code runs from `Server.step`, outside the per-connection `try`/`except`, so an exception there ends the
  helper. Guard it the way requests are guarded.
- Merge conditions should also list `linux-hub`'s and `linux-desktop`'s reads, the JUDGMENT-CALLs that go to the
  owner (Escape closes instead of clearing; a second Super closes), and the mod workflow passing on the pull
  request, since it touches `mod/`.

## Checked and fine

- **Line references in `aresos-desktop`:**
  - `helper_state` 2095, `start_helper` 2107, `sync_helper` 2124, `helper_ack` and `helper_first_ack` 2162-2169,
    `on_helper_status` 2220;
  - `home_ended` 2703, `on_home_child` 2718, `on_home_pidfd` 2868;
  - `Runner.start_helper` 4247, `helper_ending` 4294, `signal_home` 4393, `die_with_parent` 4176;
  - the `hide_cover` op 4958, `request` 5139, the command list 5392;
  - `REQUEST_WAIT` 300, `HOME_RESTART` 255.
- **Line references in `aresos-shell`:** `parse_status` 416, `wait_first_state` 458, `apply_session_state` 3666,
  `emit_to` 3941, `view_focus` 4181, `open_or_activate` 4289, `tick` 4803, `uncover` 4916, `search_blocked` 5157,
  `search` 5171, `return_to_desktop` 5255/5259, `SearchSignal` 5370, `Server.step` 5483, `main` 5656.
- **The signal reaches only the live helper child.**
  - `Popen.send_signal` polls first, and the loop's `on_helper` reaps the child and clears `runner.helper`.
  - `helper_failed` resets `helper_first_ack`, and the supervisor reads only the current helper's pipe.
  - SIG_IGN set in `preexec_fn` survives `exec`, and installing the handler is `main()`'s first line.
- **The kill paths and state sync.** `home_child` becomes the home itself once `systemd-run --scope` and `env` exec.
  An adopted home is reached through its pidfd. Both ends land in `home_ended`. `tick()` calls `sync_helper()` every
  round, so a change of `search` goes out at once.
- **labwc 0.9.6:**
  - `onRelease` on a lone `Super_L` works, and key chords never fire it.
  - Super+Ctrl+Escape, in any order and including `vm.py:123`'s ctrl, meta_l, esc, runs only the recovery actions.
  - A layer surface taking the keyboard changes no window's activation (`handle_focus_change`).
  - An exclusive layer blocks every other focus change; Alt+Tab and menus cannot take the keyboard from it.
  - Without the way back, the recovery terminal gets the keyboard whichever lands first, the kill or its map.
- **Reaching the user manager.** `systemctl --user` from labwc's `Execute` reaches it through
  `$XDG_RUNTIME_DIR/systemd/private` (labwc runs under `dbus-run-session`), the same way the supervisor's own
  `SYSTEMCTL` calls do.
- **The VM sequence.** In `vm.py`'s shortcut sequence, the home end caused by the key lands before `desktop_session`
  counts ends, and the restart fits its 60 s wait.
- **Part A's first-action checks are the complete set:** `image-checks.sh` 686 and 1090-1094,
  `test_everyday_account.py` 114-116, `test_aresos_desktop.py` 4457-4478. `test_aresos_labwc_rc.py` compares only
  329's rows.
- **The mod.** `HomeScreen.active` already stops the pause on focus loss (`MinecraftFocusMixin`), so sending no
  `shell_focus` when the search opens fits what the mod does. No mod test reads `shell-1.3` by folder.
- **The guardian loop tests** already run each supervisor under `env -i`, with stand-in `systemctl`, `systemd-run`
  and home.
- **Image checks.** The native home's import block, the `home_files` list and the old entry's star imports are as
  Part G describes.
