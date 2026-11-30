Verdict: READY

Narrow recheck of the fold of BRIEF-REVIEW-1 and the two peer reads: `briefs/366-search-outside.md` at 60b90a82 against
629f7a91. Fresh Claude Opus agent, read-only. labwc references are to the 0.9.6 source extract used by
BRIEF-REVIEW-1. It carries B321's barrier patch, not the pinned `0001-allow-constraints-for-layer-surfaces.patch`, so
`seat.c` and `keyboard.c` line numbers may be off by a few. Code references are at `1459c9ad`.

## Must fix

None. The way back is gone, and labwc's own focus choice covers every case the must-fix raised (see Checked).

## Should fix

1. **"Who owns which file", the `aresos-shell` row: the way back is still listed.** It reads "the routes, the beat's
   judgment, notices, the focus return". This is the only remnant of the dropped way back. Part B says a builder
   "never adds a focus return of its own".
   - Fix: change the cell to "the routes, the beat's judgment, notices".
2. **Part G, "A VM check of Super": it waits for a line nothing writes.** After Escape the check "waits for the
   helper's `view_focus` false". Today `view_focus` records the focus and logs nothing (`aresos-shell:4181-4188`).
   Part B defines lines only for the request, the answer, the deadline and `Super ignored`. The home's own close line
   goes to stderr, which the VM cannot read (part G's "Where the lines are").
   - Fix: in part B, have the helper log one line when `view:home` reports `view_focus` false for `search` (for example
     `Super: the native search closed`). Test it in step 2a. The VM check waits for that line in `shell.log`.
3. **Part G, the `shortcut` action's wait for the home's end line can fail.**
   - Nothing before `os/ci/vm.py:123` waits for the native home. `:117-122` are policy, keymap and power-events
     requests.
   - `desktop_session` itself notes that the home launch can still be in `systemd-run` when the rest is ready
     (`os/ci/overlay/checks.py:166`).
   - If Super+Ctrl+Escape lands before the home is in `aresos-home.scope`, `systemctl --user kill` finds no unit and no
     `; retry in` line ever comes. The new wait then fails the VM run.
   - Fix: before `keys(['ctrl', 'meta_l', 'esc'])`, add a small check request that waits for one native home in
     `aresos-home.scope`, as `desktop_session`'s loop does (`checks.py:166-180`). Then the key always finds a home to
     end.

## Nits

- **Line references.**
  - Part G cites `checks.py:620` for the steady-home check. That check is `os/ci/overlay/checks.py:230-235`; `:620` is
    the `shortcut` action.
  - Part A cites `src/view.c:2163-2168` for `move_to_front`. In the extract it is `:2165-2170`.
- **"The bar for review" contradicts part B.** "Escape leaving the keyboard somewhere it was not" now conflicts with
  part B, where a window raised while the search was open gets the keyboard, "which is right". Say "somewhere other than
  the window that had it or one raised while the search was open", so the package review does not flag the intended
  behaviour.
- **Part C's "so a beat never stops while the helper still counts the search open".** Part F's close stops the beat
  first, then destroys the surface, syncs and sends `view_focus` false. Say "so the helper never counts a search open
  for long without a beat".
- **Step 1's key rig, the must-hold row "Super held from before the rig's first key, then released, runs it once".**
  - In 629f7a91 this was item 9's "pre-held key" case, expected not to run.
  - If it means a press labwc never saw, 0.9.6 runs nothing: `cur_keybind` is set only at a matched press,
    `src/input/keyboard.c:550`. That would turn a correct labwc into a "stop and report".
  - Say "Super pressed alone, held about 2 s, then released".
- **Part A, Known limits and the key rig: the "held key" case has a second order.** A letter held, Super tapped, then
  the letter released *after* Super also runs the search twice: on Super's release, then on the letter's.
  `cur_keybind` stays current after it runs (`keyboard.c:509-516`).
  - Widen "released while Super is down" to "released after Super was pressed".
  - Record both orders in the rig.
- **Steps 4 and 5: the "part-screen `foot`" would not be part-screen.** `rc.xml:47` maximizes every window with app id
  `foot` when it first maps. The rig's part-screen window needs its own app id, for example `foot --app-id part`.
- **Step 5 changes a bound file it does not name.** Part G's header docstring change to `aresos-desktop` falls in
  step 5, and `aresos-desktop` is bound. Step 5's text names only `vm.py`'s rebind, and the merge conditions give
  `linux-aresos` only step 5's `os/ci` changes. Either move those docstrings into steps 1 and 2b, or name the
  `aresos-desktop` rebind and `linux-aresos`'s read in step 5.
- **Merge conditions: one read is missing.** They leave out `linux-hub`'s read of step 1's helper check, which part A
  asks for.
- **Step 2b: the close path is untested.** Add one case: after `view_focus` false for `search`, a connection that sends
  no beats is never judged. This is part C's rule.
- **For the notes, for 3I.** When an exclusive layer goes, labwc looks only for another *exclusive* layer and then for
  a toplevel (`src/layers.c:143-187`). An on-demand layer surface that had the keyboard does not get it back after
  Escape. There is none in 6, but 3I's icons would be one.

## Checked

- **The must-fix is closed.**
  - The fold removed every `handoff`, every held-back `shell_focus` and the helper's focus return from parts B, E and F,
    Decided 3, Differs 7, the Status line, the examples, the step tests, the report sections and "After the merge".
  - The only remnant is should-fix 1.
- **labwc 0.9.6, every claim the fold added.**
  - `desktop_focus_topmost_view` focuses the first unminimized view in `server->views` (`desktop.c:137-163`).
  - `move_to_front` puts a view at the head of that list whatever its layer.
  - `desktop_focus_view` raises before `set_or_offer_focus`. So a window that maps (`view-impl-common.c:16`) or is
    chosen under the exclusive layer is raised and then refused the keyboard (`seat_focus`'s early return).
  - Foreign-toplevel activation (`foreign-toplevel/wlr-foreign.c:50`), Alt+Tab (`cycle/cycle.c:216`) and the default
    Client mousebinds (Focus, then Raise) all raise.
  - The paths that focus without raising do not apply to the world: the title-bar scroll is set to None at
    `rc.xml:36-39`, `desktop_focus_output` is not bound, and AresOS has no session lock.
  - `seat_focus_override_begin` (Alt+Tab, move, menu) cannot clear an exclusive layer's focus.
  - `handle_focus_change` leaves activation alone for layer surfaces.
  - When the layer is unmapped or destroyed, labwc tries another exclusive layer, then `seat_set_focus_layer(NULL)`,
    then the topmost view (`layers.c:143-187`, `:309-381`; `seat.c:852-862`).
- **Scenarios, each without a real-harm hole:**
  - Escape over the world, or over a part-screen or full-screen app: the keyboard goes back to the view raised last.
  - Enter: close, then `activate_app`. The world gets the keyboard back briefly, then the app's activation reports as
    usual.
  - A click outside the box closes the search.
  - Another exclusive overlay takes the keyboard: the search closes on `is-active` false and the other surface keeps
    the keyboard. When that surface goes, the keyboard goes to the topmost view.
  - A session lock.
  - A killed home, and a hung home (the beat leads to the kill, then the same path).
  - The recovery terminal, whether it maps before or after the kill.
  - The terminal keeps the keyboard when the restarted picture maps, because the picture's keyboard mode is none.
- **BRIEF-REVIEW-1's should-fixes, all in place:**
  - 1: `activated`, in part E and step 3;
  - 2: the highest value, each used once, in part C and step 2b;
  - 3: the on-release outcomes, in part A, the rig and Known limits;
  - 4: rig isolation, in Tests and Rules, matching `laptop_home_headless.py:197-211`;
  - 5: `vm.py`'s rebind, in part G, step 5 and the merge conditions;
  - 6: the 2a/2b split;
  - 7: `view_focus` sent again after a reconnect, in part E and step 3;
  - 8: the search closes on keyboard loss, in parts C and F, step 4 and Differs 13;
  - 9: the log lines, apart from should-fix 2;
  - 10: the real-loop beat test;
  - 11: `look.py`'s names.
- **The rest of the fold is in place:** the Known limits, the nits and every point listed under "Reads before the
  build" (`linux-aresos` and `linux-desktop`).
- **Consistency:**
  - Steps 1, 2a, 2b, 3, 4 and 5 match across Steps, Tests, the merge conditions, Decided, Differs 15 and the part
    headings.
  - Every Codex step is at `high`, and step 4 is a Claude Opus builder.
  - `home_silent` is the same in part C and step 2b, and the notice hold is the same in part D and step 2b.
  - The key rig matches part A and Known limits, apart from the two key-rig nits.
- **Code references the fold added are right:**
  - `aresos-desktop`: `:1622`, `:2106-2121`, `:2120`, `:2203`, `:2220`;
  - `aresos-shell`: `:219-220`, `:3894-3895`, `:4181-4188`, `:4453-4454`, `:4638-4639`;
  - `helper.py`: `:38`, `:103-112`, `:265`;
  - `aresos-laptop-home:37-43`, `town.py:247-250`;
  - `pending-rebind.json:42` and `:46`, `labwc.lock.json:153-162`;
  - `laptop_home_headless.py:274`, `checks.py:104-110`.
  
  The exceptions are in the nits.
- **The view's `is-active` already works on a layer-shell window:** the laptop home uses it (`aresos-laptop-home:374`).
