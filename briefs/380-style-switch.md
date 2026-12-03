# 380: the home style switch (HOME-OUTSIDE package 7)

**Goal.** The owner picks his home himself: the picture home or the Minecraft world. He does it in the AresOS menu, in
Super's search or by a command, and it holds across restarts. The picture is plain black for now. `minecraft` stays the
default, so nothing changes on his laptop until he picks.

**What is there.** Packages 372a to 372g built the closed world, `world off`, `world on`, the waiting start and the VM
pass. Today they answer only with the switch file `/usr/share/aresos/desktop-world-switch`, which no image has.

**Design.** `docs/design/GATE-2-OFF.md` (sections 6, 7, 8, 10, 13, 15) and `docs/design/HOME-OUTSIDE.md` (section 5's
protocol table, section 6 "Home styles", "Details left for the package briefs"). They say what to build. This brief says
in which pieces, and settles what they left open. Where a builder finds the two against each other, or wrong, he writes the
sequence in `reviews/380-style-switch/PROGRESS.md` and stops.

**Lead:** `linux-hub`. `linux-aresos` reads every diff in `os/config` and `os/ci` before a merge.

## Settled here

1. **A `home` value that is already stored counts as his pick.** No published image could write one, and the owner's laptop
   has no settings file today. Nothing is migrated or thrown away.
2. **His black stays black.** `picture` becomes a setting with the one value `black`, which is also its default. A pick of
   Picture writes `home = picture` and, if the file has no `picture`, `picture = black` in the same write. When a later
   package adds `plain` and makes it the default, his home stays as he picked it (T626).
3. **No question before the switch.** It saves the world first, is called off if the save is not confirmed, and can be
   turned back the same way.
4. **The search never starts the world by accident.** With nothing typed, the row about the world is shown first but not
   framed: Super and then Enter does nothing. He presses Down, clicks it, or types a part of its name.
5. **One writer.** Every pick of `home` goes to the supervisor, whoever sends it. The only exception is the keeper's
   terminal after it has given up (step a).
6. **The switch file goes last** (step g). Until then every step is dead code on a published image, so each can merge alone.

## The pieces

| Step | What | Where | Builder |
|---|---|---|---|
| 380a | Settings: one lock for every writer, `set home` through the supervisor, the way out when the keeper gave up, `picture` | `aresos-settings`, `aresos-desktop` (keeper) | Codex Astra |
| 380b | The home must be alive before the world goes: `view_ping`; the style and the wait reach the views | `aresos-desktop`, `aresos-shell`, `aresos_home/` | Codex Astra |
| 380c | What he sees in OFF: the home in place of the quit window, no black screen at shutdown, the notices | `aresos-desktop` | Codex Astra |
| 380d | Outside: `set_setting`, `wake_world` and the search's rows | `aresos-shell`, `aresos_home/` | Codex Sol |
| 380e | In the world: the row in the AresOS menu and the styles in the world's search | `mod/` | Codex Sol |
| 380f | Prism after the world: whether it can be closed without costing him his sign-in | a study, then `aresos-desktop` | the lead, then Codex Sol |
| 380g | The switch file goes, the VM pass runs as a published image does, the documents | `os/config`, `os/ci`, `docs/` | Codex Astra |

a, b and c make one pull request, d to g the next. Each step gets one fresh reviewer from another family (Opus). It looks for
harm to the owner's work, a world that starts unasked or can't be started, and a home he can't leave. Rare, harmless cases
become known limits.

## Rules for every step

- One fresh agent per step. Commit small, push, stop. Don't start or wait for hosted checks. `[skip ci]` in every commit
  message. Never amend a pushed commit, never force-push, never merge, never push to `main`.
- Keep `reviews/380-style-switch/PROGRESS.md`: done, left in order, what the code doesn't show.
- The repository is public: no personal names, no home paths, no account names. Say "the owner".
- **Nothing of the running session.** The laptop runs this code. Never start, stop or signal `aresos-desktop`, `aresos-shell`,
  `aresos-home`, Prism or a game; no `systemctl`, `loginctl` or `nmcli`; nothing under `~/.local`, `~/.config` or the real
  `$XDG_RUNTIME_DIR`. Never open Prism's `accounts.json`. Tests use the fake runner and temporary folders.
- **Only named test modules, one at a time, with `nice -n 15`:** `bash .work/380/sweep-runner.sh <module>` for guardian, sweep,
  timelines and desktop, `bash .work/380/run-one.sh <module>` for the others. Never `discover` without a pattern, never
  `test_owner_update`. Nothing big in `/tmp`: it is memory.
- The hosted checks run Python 3.12 and Java 17. Code that a test there starts must work with both.
- A test that can't fail proves nothing: for each rule below, show once that the test is red without the code.

## 380a: the settings

- **One lock.** Every writer holds an exclusive `flock` on the settings folder from its read to its folder sync: the command, the
  supervisor's picks and replays, and the write of a new default. It waits at most 5 s, then says that another change is
  still being saved and changes nothing. The supervisor must not stand still for it: it calls the writer where it may wait
  that long, or uses a short limit and its existing retry. Say which, and why, in PROGRESS.
- **`aresos-settings set home picture|minecraft`** asks the supervisor (`world off --style picture`, `world on`) and prints its
  answer. The exit code says whether the pick was accepted. A missed or late reply says that the change could not be
  confirmed, and writes nothing.
- **The way out.** When the keeper has given up after five failures, `set home picture` writes the file itself. It needs all
  three proofs: the keeper's own note for this login that it gave up, no supervisor that accepts a connection, and the game lock
  free. The keeper writes the note when it opens its terminal and removes it before it starts a supervisor again. An old login's
  note counts for nothing. The terminal's text names the command. `set home minecraft` has no such way: the next login needs a
  working supervisor anyway.
- **`picture`** as in "Settled here", 2. A durable `home` write carries both values in one file.
- `get` is unchanged apart from `picture`.
- *Tests:* two writers at once from a clean read and from a missing file, both values land; a held lock; each of the three proofs
  missing, one at a time; a crash between the temporary file and the rename; an unreadable file.

## 380b: the home is alive, and knows the style

- **`view_ping`.** The helper sends the event `view_ping` with a number to the view `home`, and the view answers `view_alive` with that number
  from its drawing loop, whether or not it holds the keyboard. A hung view is an absent one. Both
  get their rows in the protocol table and their examples in `mod/src/test/resources/shell-1.3/`. A missed ping refuses the switch and nothing
  else: it never counts as the keyboard beat's silence and never ends the native home.
- **`world off` asks first.** The supervisor asks the helper over the status socket and waits at most 2 s without standing
  still. Only an answer for this question, from a view `home` that holds `search_view`, lets the stop begin. Otherwise it
  refuses with one line and changes nothing. This holds for the command, the menu and the search alike. It does not hold for a
  replay of a pick that was already accepted.
- **What the views learn.** The state packet gains `style` (`picture` or `minecraft`) and `waits` (true while a start waits for memory).
  `screens` gains `style` and `"waits": "memory"`. An older view ignores them. The packet stays under 4096 bytes.
- *Tests:* no home; a home without the search; a hung home; an answer to an older question; the helper replaced between question and
  answer; a live home without the keyboard, where the switch goes through; a second request while the first waits.

## 380c: what he sees while the world is closed

- **His quit and a plain `stop`** end in the home with its search, with no window, while a view `home` is connected and live. Without one,
  today's window shows. If the home ends later and can't be brought back, the window comes then.
- **A shutdown, a restart or a logout from OFF** keeps the home on the screen. There is nothing to save, so there is no black screen and no wait.
- **Notices,** one line each through the existing `notice` packet: the world is closed and stays closed, or why not; the start waits for memory;
  the style was not changed and why. One notice for one event, and none for what he sees anyway.
- **The four answers of GATE-2-OFF section 15** marked "Yes" read as plain sentences to someone who knows none of the program's words.
- *Tests:* the endings of the state table in HOME-OUTSIDE section 6, with and without a home; a home that dies in OFF; shutdown from each kind of OFF.

## 380d: outside

- **`set_setting`** (`home` only, in this package) for the views and the desktop, and **`wake_world`** with `{"reason": "anyway"}` for the
  views. The helper starts the fixed command `aresos-settings set home <value>` or asks the supervisor, off its loop, and replies
  `accepted` at once. The outcome shows in `screens` or comes as a notice. It refuses every other name, every path and a second
  change while one runs. Only a connection that has passed today's hello may ask.
- **The search's rows.** They are not apps and never reach `open_app`.

  | The home | The row | Enter or a click |
  |---|---|---|
  | Picture | "Home style: Minecraft world" | picks the Minecraft world |
  | Minecraft, closed for now | "Start the Minecraft world" | starts it |
  | Minecraft, waiting for memory | "Start the Minecraft world anyway" | starts it now |
  | Minecraft, running | "Home style: Picture" | closes the world and shows the picture |

  With nothing typed the row stands first, not framed, except in the last line of the table: there it shows only when he types. Typed text finds it
  by the words home, style, world, minecraft and picture. Apps that match come first.
- *Tests:* each line of the table; Super and then Enter does nothing; an app called like the row; a refused request; the helper replaced while a change runs.

## 380e: in the world

- **The AresOS menu** gets the row "Home style…" under "Settings…". It opens a small screen: "Minecraft world" (marked as the one he has) and "Picture", with one
  line under it: "Your world is saved and closed. Pick Minecraft world again to come back." Picture sends `set_setting`. The screen then
  says "Saving your world…" until the world closes, or shows the reason it stayed. Esc goes back and cancels nothing.
- Without a helper that offers `settings`, the row is not there.
- **The world's search** finds "Home style: Picture" by the same words as outside.
- The mod never runs a program and never writes the settings file.
- Build and test through `mod/dev/build.sh` and `mod/dev/client-test.sh` only, one run at a time. Restore the tracked screenshots afterwards.
  The next release needs a new jar in the store; `linux-aresos` makes it.

## 380f: Prism

After `world off` Prism stays in memory: about 418 MiB on the laptop while the game ran, 66 MiB for its sign-in window in the VM.

- **The question:** does SIGTERM to an idle Prism, after Java has gone and the lock is free, ever cost him his sign-in or leave a broken file?
  The lead answers it from Prism's source at the packaged version (how and when `accounts.json` and the instance files are written,
  what a token refresh does meanwhile) and from what the hosted VM can show without an account. `QuitAfterGameStop`
  is the other candidate: Prism then ends by itself.
- **If it is safe:** after a world off, a quit and a plain stop, the supervisor ends every `aresos-desktop-*.scope` of this session once Java has gone and the lock is
  free. Not after a restart, not during setup or sign-in, not in recovery.
- **If it isn't, or it can't be shown:** Prism stays, and that is a known limit with its size. Nothing is guessed about his account.

## 380g: the switch goes

- Remove `WORLD_SWITCH` from both programs, `image-checks.sh`, the overlay (`world-switch.service`, `world-switch.sh`, the
  credential in `vm.py`) and the tests. `world` and `set home` answer on every image. The two sentences "not part of this
  AresOS version yet" go.
- **The status field `home_healthy` and the after-update check stay.**
- **The VM.** Passes 1 and 2 (the guardian's) run in the Minecraft style and show that nothing starts in Picture by itself. Pass 3 picks
  Picture through `aresos-settings set home picture`, the way he would by command. Everything it shows today stays.
- **Documents:** HOME-OUTSIDE and GATE-2-OFF say what is built. `docs/EMERGENCY.md` gets two lines: how to get a home back from the keeper's
  terminal, and that a return to the previous release starts the world again. Don't touch `docs/EMERGENCY.md`, `docs/INSTALL.md`,
  `docs/OWNER-TOOLS.md`, `os/owner-tools/` or `os/manifest/release*` before `linux-aresos` has said that release 30 is pinned.
- **On the laptop, with the owner, after the release that carries it:** the lead measures the memory of the helper, the supervisor, the native home and Prism in both styles.

## Tell the owner when it ships

In plain words, a few lines: where the switch is, that his world is saved first, that a nearly full memory makes the world wait and how to start it
anyway, that Prism's own Launch button does not start a closed world, and that going back to the older release starts the world again.
