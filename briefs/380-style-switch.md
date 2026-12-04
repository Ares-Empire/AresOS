# 380: the home style switch (HOME-OUTSIDE package 7)

**Goal.** The owner picks his home himself: the picture home or the Minecraft world. He does it in the AresOS menu, in
Super's search or by a command, and it holds across restarts. The picture is plain black for now. `minecraft` stays the
default, so nothing changes on his laptop until he picks.

**What is there.** Packages 372a to 372g built the closed world, `world off`, `world on`, the waiting start and the VM
pass. Today they answer only with the switch file `/usr/share/aresos/desktop-world-switch`, which no image has.

**Design.** `docs/design/GATE-2-OFF.md` (sections 6, 7, 8, 10, 13, 15) and `docs/design/HOME-OUTSIDE.md` (section 5's
protocol table, section 6 "Home styles", "Details left for the package briefs"). They say what to build. This brief says
in which pieces, and settles what they left open. Where a builder finds the two against each other, or wrong, he writes the
sequence in `reviews/380-style-switch/PROGRESS.md`. If one reading is plainly the safer one for the owner's world, his pick and his way back, he takes it, says so there and goes on. He stops only when every reading could cost the owner something.

**Lead:** `linux-hub`. `linux-aresos` reads every diff in `os/config` and `os/ci` before a merge.

## Settled here

1. **A `home` value that is already stored counts as his pick.** No published image could write one, and the owner's laptop
   has no settings file today. Nothing is migrated or thrown away.
2. **His black stays black.** `picture` becomes a setting with the one value `black`, which is also its default. A pick of
   Picture writes `home = picture` and, if the file has no `picture`, `picture = black` in the same write. When a later
   package adds `plain` and makes it the default, his home stays as he picked it (T626).
3. **No question before the switch.** It saves the world first, is called off if the save is not confirmed, and can be
   turned back the same way. It is how his home feels, so the owner tries the menu screen and the search's rows before step g
   starts. The lead arranges that without touching his running session, and shows him pictures of what can't be tried that way.
4. **The search never starts the world by accident.** With nothing typed, the row about the world is shown first but not
   framed: Super and then Enter does nothing. He presses Down, clicks it, or types a part of its name.
5. **One writer.** Every pick of `home` goes to the supervisor, whoever sends it. The only exception is the keeper's
   terminal after it has given up (step a).
6. **The switch file goes last** (step g), and until then a published image shows nothing new. Only the supervisor and the settings
   command read that file, so the rest hangs on them: the supervisor sends `style` and `waits` only with the switch, the helper
   offers `settings` and `world_power` only after it has received a `style`, and the home and the mod show their rows only with
   those two. The keeper's terminal names `aresos-settings set home` only with the switch. Each step has a test for an image without it.
7. (Its answers are defined anew in 380a, "Revised after two reviews".) **A pick's answer says what became of the pick,** not whether a game runs: `saved`, `pending` (it is applied when Minecraft
   has closed) or `unchanged`, with one line of text. A world that can't start because of an earlier fault is still a saved pick
   of the Minecraft world, with the fault as its text.

## The pieces

| Step | What | Where | Builder |
|---|---|---|---|
| 380a | Settings: one lock for every writer, `set home` through the supervisor, the way out when the keeper gave up, `picture` | `aresos-settings`, `aresos-desktop` (keeper) | Codex Astra |
| 380b | The home must be alive before the world goes: `view_ping`; the style and the wait reach the views | `aresos-desktop`, `aresos-shell`, `aresos_home/` | Codex Astra |
| 380c | What he sees in OFF: the home in place of the quit window, no black screen at shutdown, the notices | `aresos-desktop` | Codex Astra |
| 380d | Outside: `set_setting`, `wake_world` and the search's rows | `aresos-shell`, `aresos_home/` | Codex Sol |
| 380e | In the world: the row in the AresOS menu and the styles in the world's search | `mod/` | Codex Sol |
| 380f | Prism after the world: studied, nothing to build | | done |
| 380g | The switch file goes, the VM pass runs as a published image does, the documents | `os/config`, `os/ci`, `docs/` | Codex Astra |

a, b and c make one pull request, d, e and g the next. Each step gets a fresh Codex reviewer that isn't its builder, and each pull request one fresh
Opus reviewer over the whole of it before its merge, so that the other family has looked once (the Claude week is short until 10 December). Both look for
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

- **One lock.** Whoever writes the file holds an exclusive `flock` on the settings folder from its read to its folder sync. That is
  the supervisor for `home`, and the command for every other setting and for the way out below. The command never holds
  the lock while it asks the supervisor. A writer waits at most 5 s, then raises an error of its own, says that another change is
  still being saved and changes nothing. It never returns false as for an unreadable file: that closes the stop and drops the pick.
- **The supervisor must not stand still for the lock.** Its limit is short. A pick owed by an open stop has its retry every minute. A pick with
  no game and `world on` have none: there he is told to pick again.
- **`aresos-settings set home picture|minecraft`** asks the supervisor (`world off --style picture`, `world on`) and prints its
  answer. The reply carries the result of "Settled here", 7. The exit code is 0 for `saved` and `pending`, otherwise 1. A missed
  or late reply says that the change could not be confirmed, and writes nothing.
- **`world on` while Minecraft already runs or starts** also writes the style when the file names another (GATE-2-OFF's known limit 31, which then goes).
- **The way out.** When the keeper has given up after five failures, `set home` writes the file itself, either value: a supervisor that
  fails in one style only must not hold him there. It needs all
  three proofs: the keeper's own note for this login that it gave up (with labwc's PID and start ticks, checked against the live process),
  no supervisor that accepts a connection, and the game lock free, tested without waiting. The keeper writes the note when it opens
  its terminal and removes it before it starts a supervisor again. An old login's note counts for nothing. The terminal's text
  names both commands.
- **The way out wins over an older stop** (found by the first builder, `reviews/380-style-switch/PROGRESS.md`). `desktop.json` may hold an open, confirmed stop that still owes Picture, and the next supervisor replays it. So the way out first writes a pick of its own beside `desktop.json`, synced like it:
  the value he chose and the launch ID of that open stop (read-only from `desktop.json`; without one there is no such file). Then it writes the settings. A replay for exactly that launch takes this value instead of Picture, also when the settings write never happened, does all its accounting as before, closes the record and
  then removes the file. Any later durable write of `home` by the supervisor removes it too. A file that names another launch, or can't be read, counts for nothing.
- **`picture`** as in "Settled here", 2. A durable `home` write carries both values in one file.
- `get` is unchanged apart from `picture`.
- *Tests:* two writers at once from a clean read and from a missing file, both values land; a held lock; each of the three proofs
  missing, one at a time; a crash between the temporary file and the rename; an unreadable file; the three results, with a latched
  fault, a close that overran after a confirmed save, and a world that runs while the file says Picture; the way out beside an open Picture stop in both directions, with a crash
  before and after the settings write, and the same stop without a way out, which still replays Picture.

**Revised after two reviews (2026-12-03).** Both rounds found the same kind of gap: an answer promised what a power cut would leave, while the pick lives in up to three files that are written one after the other. The answers now promise less, and nothing is ever rolled back.
The second reviewer checked these rules and changed three of them (`reviews/380-style-switch/REVIEW-AB2.md`). They replace what "Settled here", 7 and the points above say otherwise.

1. **An unresolved exit comes first.** While a game has ended and its wrapper's report is outstanding, a pick of the picture puts nothing in place, no `closed` and no changed deadline. The exit is accounted for first, with what it says (his quit, a crash, a restart that is due); then the pick is handled as one without a game.
   A plain stop that joins keeps its own effect. If the settings lock is busy then, the choice and the deadline are what the accounting made of them.
2. **The answers.**
   - `saved`: the settings file holds the pick, synced, and no styled stop is open.
   - `pending`: accepted, and something still has a retry. It is not promised across a power cut. The text says that, and that `home` in `aresos-settings get` shows the setting as it is now.
   - `unchanged`: refused before the first change, or called off with the game still running because its save failed. The text says which.
   `pending` for a pick that is in fact already saved is harmless.
3. **The newest pick wins.** When a running supervisor accepts a pick of his, a keeper's pick that is still there is removed first. If the removal doesn't even begin, the pick is refused; once the file is gone, the pick goes on, also when the sync failed. A repeat that contradicts an open stop is refused as in GATE-2-OFF.md.
4. **The keeper's note holds for its login.** No start of the supervisor removes it, neither the keeper's nor a direct one. The runtime lock, held from before the state is loaded until the socket listens, keeps the way out away during a start, and the listener does while one serves. So a start that fails, at any point, leaves the way out working.
   Another login's note counts for nothing, as before.
5. **No start waits without an end:** ten seconds for the runtime lock, then it ends with an error as any failed start does. The look for another supervisor doesn't block; a full queue counts as occupied.

Known limits, for GATE-2-OFF.md: a power cut or a failing disk between acceptance and `saved` can leave the older style, and so can an unreadable settings file together with a busy lock. He sees the home he got and picks again. Java is only told to stop after a confirmed save, as always, and there is always a home or the terminal.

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
  today's window shows.
- **A home that can't come back never leaves him on an empty screen.** In every kind of OFF (`off`, `quit`, `waits`) the supervisor opens its
  message window after the home's third failed start in a row, and when the helper reports that Super got no answer from a home
  and there is no awake world (HOME-OUTSIDE section 12's chain, link 3, and route 3 of the search). The report needs its own field on the helper's ack. The window says two
  things he can type: `retry` tries the home again, and `world on` starts the Minecraft world. `retry` in this window starts the home at once,
  also in Picture, where it is refused today. The window starts nothing by itself and closes when a live home is back.
- **A shutdown, a restart or a logout from OFF** keeps the home on the screen. There is nothing to save, so there is no black screen and no wait.
- **Notices,** one line each through the existing `notice` packet: the world is closed and stays closed, or why not; the start waits for memory;
  the style was not changed and why. One notice for one event, and none for what he sees anyway.
- **The four answers of GATE-2-OFF section 15** marked "Yes" read as plain sentences to someone who knows none of the program's words.
- *Tests:* the endings of the state table in HOME-OUTSIDE section 6, with and without a home; a home that fails three times in each kind
  of OFF, after a login too; a hung home and Super; a home that comes back while the window is open; shutdown from each kind of OFF.

## 380d: outside

- **`set_setting`** (`home` and `open-apps`, in this package) for the views and the desktop, and **`wake_world`** with `{"reason": "anyway"}` for the
  views. The helper starts the fixed command `aresos-settings set home <value>` or asks the supervisor, off its loop, and replies
  `accepted` at once. It refuses every other name, every path and a second
  change while one runs. Only a connection that has passed today's hello may ask.
- **`open-apps`** = `white` (default), `green`, `diamond` or `gold`: the colour of the slots of open apps (the owner, 2026-12-03; B384c draws them). An ordinary setting of `aresos-settings`. The helper tells the desktop and the views its value with the capability `settings`, after the hello and when it changes.
- **The outcome goes back to whoever asked,** as the event `setting_result`: the name, `saved`, `pending` or `unchanged`, and one line of
  text. The mod gets no notices and no `screens`, so it has no other way to learn that the world stays open. It gets its row in the protocol table and its
  examples. If the asker is gone by then, the line goes out as a notice.
- **The search's rows.** They are not apps and never reach `open_app`.

  | The home | First row, also with nothing typed | Found only by typing |
  |---|---|---|
  | Picture | "Home style: Minecraft world" | |
  | Minecraft, closed for now | "Start the Minecraft world" | "Home style: Picture" |
  | Minecraft, waiting for memory | "Start the Minecraft world anyway" | "Home style: Picture" |
  | Minecraft, starting, running, or stopped by a fault | | "Home style: Picture" |

  So from every state of the Minecraft style he can get to the picture without typing a command. A row that stands first with nothing typed is not framed. Typed text finds
  the rows by the words home, style, world, minecraft and picture. Apps that match come first.
- *Tests:* each line of the table; Super and then Enter does nothing; an app called like the row; a refused request; the helper replaced while a change runs.

**From the last review of the first half** (`reviews/380-style-switch/REVIEW-PR1.md`), to do in this step, because the search row shows these answers far more often than a command does:
- A repeat of the value that is being finished is answered with `pending`, not `unchanged`, and the toast never says "Your home stayed the same" while a styled stop is open. The place that decides the answer also gives the toast's line, or none.
- `begin_stop` knows a fresh pick by a named field on the stop, not by the order of its callers.
- The off-home display keeps its question in one small record with one reset.

## 380e: in the world

- **The AresOS menu** gets the row "Home style…" under "Settings…". It opens a small screen: "Minecraft world" (marked as the one he has) and "Picture", with one
  line under it: "Your world is saved and closed. Pick Minecraft world again to come back." Picture sends `set_setting`. The screen then
  says "Saving your world…" until the world closes, or shows the line from `setting_result` when it stayed. With no result after
  90 s it says that the change could not be confirmed. Esc goes back and cancels nothing.
- A second row, "Open apps: White", steps through the four colours with each click and sends `set_setting`. The hotbar's slots change when the helper reports the new value.
- Without a helper that offers `settings`, neither row is there.
- **The world's search** finds "Home style: Picture" by the same words as outside.
- The mod never runs a program and never writes the settings file.
- Build and test through `mod/dev/build.sh` and `mod/dev/client-test.sh` only, one run at a time. Restore the tracked screenshots afterwards.
  The next release needs a new jar in the store; `linux-aresos` makes it.

## 380f: Prism (studied, nothing to build)

The question was whether Prism stays in memory after `world off` and can be closed without costing the owner his sign-in. It closes by itself, so the
supervisor never signals it. From the source of the packaged version, 11.1.1 (`launcher/Application.cpp`, `LaunchController.cpp`, `launch/LaunchTask.cpp`,
`minecraft/launch/LauncherPartLaunch.cpp`), read by the lead on 2026-12-03:

- AresOS starts it with `--launch` and without `--show-window`, so `performMainStartupAction` returns before a main window is made.
  `instance_config` keeps the console window off, after an error too.
- When the wrapper's process ends, whatever its exit code, the launch finishes and `controllerFinished` runs. With no instance running and no
  window open it calls `exit()`, which saves the instance's state first. That is Prism's ordinary end.
- It stays only with a window of its own open: one he opened himself, or the sign-in it is waiting in. Those are his, and stay. The 66 MiB
  measured in the VM were such a sign-in window: the stand-in game there isn't started by Prism.
- `accounts.json` is written through `QSaveFile`, so a write that is cut off leaves the old file.

So neither a signal nor `QuitAfterGameStop` (which would also close a window he has open) is needed, and what else lives in Prism's scope no longer matters.
**Not observed yet:** no run has shown Prism ending after a real game. The lead looks at it on the laptop after the owner's first `world off`
(step g's last point). If Prism is still there without a window, this section opens again.

## 380g: the switch goes

- `image-checks.sh` refuses the switch file in the base image today. That check stays until the file's last reader is gone, and
  both go in the same commit.
- Remove `WORLD_SWITCH` from both programs, `image-checks.sh`, the overlay (`world-switch.service`, `world-switch.sh`, the
  credential in `vm.py`) and the tests. `world` and `set home` answer on every image. The two sentences "not part of this
  AresOS version yet" go.
- **The status field `home_healthy` and the after-update check stay.**
- **The VM.** Passes 1 and 2 (the guardian's) run in the Minecraft style and show that nothing starts in Picture by itself. Pass 3 picks
  Picture through `aresos-settings set home picture`, the way he would by command. Everything it shows today stays.
- **Documents:** HOME-OUTSIDE and GATE-2-OFF say what is built, and known limit 11 (Prism stays open) says what 380f found. `docs/EMERGENCY.md` gets short additions: how to get a home back from the keeper's
  terminal, and that a return to the previous release starts the world again. Its recovery part also says that an unreadable settings file means
  the Minecraft world until he picks again. Don't touch `docs/EMERGENCY.md`, `docs/INSTALL.md`,
  `docs/OWNER-TOOLS.md`, `os/owner-tools/` or `os/manifest/release*` before `linux-aresos` has said that release 30 is pinned.
- **On the laptop, with the owner, after the release that carries it:** the lead measures the memory of the helper, the supervisor and the native home in both styles, and looks whether Prism has ended by itself.

## Tell the owner when it ships

In plain words, a few lines: where the switch is, that his world is saved first, that a nearly full memory makes the world wait and how to start it
anyway, that Prism's own Launch button does not start a closed world, and that going back to the older release starts the world again. If he changes any setting there, his pick is gone and he has to pick
Picture again after the update (release 30 drops names it doesn't know; GATE-2-OFF, known limit 2).
