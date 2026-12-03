# 380: the check of the brief

**NOT READY** for commit `45d03f24252131563c1d44aa470b6ab0a05f1e43`. Read only, nothing was run.

Abbreviations: B = `briefs/380-style-switch.md`, G = `docs/design/GATE-2-OFF.md`, H = `docs/design/HOME-OUTSIDE.md`, D = `os/config/usr/libexec/aresos-desktop`, S = `os/config/usr/libexec/aresos-shell`.

## Findings, worst first

**1. A Picture home that dies or hangs leaves a dead black session (380c).**
- Design: in OFF, "after the native home's third failed start, and whenever Super finds no view and no awake world, the supervisor opens its message window" (H:1412). H:1072 and H:1076-1079 leave the Super part to package 7.
- Brief: the window is promised only under "His quit and a plain `stop`" (B:99-100). OFF (`off`), a hung home and Super's route 3 are missing.
- Code: `home_ended` only logs and retries (D:3279-3292). `enter` opens windows only for SETUP, AUTH_REQUIRED and RECOVERY (D:1930). Super ends in a log line (S:5466-5468).
- Sequence: he picks Picture and reboots, and the home fails at each start. He gets black, no bar, no window, and Super does nothing. Only the recovery key helps, and nothing on screen names it. This repeats at every login.
- Fix: in 380c, for all three OFF reasons, open the window after the third failed start and when the helper reports that Super got no answer. Name `world on` in it. `retry` is refused in Picture today.

**2. From outside he can't pick Picture while the Minecraft world isn't running (380d).**
- Brief: "Home style: Picture" appears only in the row "Minecraft, running" (B:115-120). Closed and waiting offer only a start. Starting and recovery have no row.
- Design: the search "finds the home styles by name" (H:525, H:1059). "He can pick Picture again" after a failed check (G:576). "Picking Picture cancels the wait" (G:577).
- Sequence: he picks Minecraft and the start latches (crashes, missing world, inputs). With no launch the helper gets `world: off` (D:2526-2536). The only row is "Start the Minecraft world", which answers with the latch's message (D:4340-4341). The AresOS menu needs a running world. Only a typed command gets him back.
- Fix: in every Minecraft state, typed text also finds "Home style: Picture". Add rows for starting and recovery.

**3. Ending Prism's scope can kill his other programs (380f).**
- Brief: the only question is his sign-in (B:141). Then "the supervisor ends every `aresos-desktop-*.scope`" (B:145).
- Code: only the managed game gets its own scope (D:1212-1226). Everything else Prism starts inherits Prism's scope (D:1190-1198). Prism's browser sign-in opens Chrome (`briefs/330-prism-sign-in-handler.md:9`).
- Sequence: he signs in, and Prism opens Chrome as the first Chrome process. He works in it. Later he picks Picture, and the scope's SIGTERM also reaches Chrome. The same goes for another Minecraft instance started from Prism's window.
- Unconfirmed: whether Chrome moves itself to another scope.
- Fix: the study must also ask what else is in the scope. End Prism only when its scope holds nothing but Prism. Otherwise leave it.

**4. The mod has no path for "the reason it stayed" (380e).**
- Brief: the screen says "Saving your world…" until the world closes, "or shows the reason it stayed" (B:129-130). `set_setting` answers `accepted` at once, and the outcome comes in `screens` or as a notice (B:110-111).
- Code: notices go only to views (S:4221-4222, S:4079). The mod offers neither `notices` nor `screens` (`mod/src/main/java/dev/aresos/shell/ShellClient.java:50-52`). `screens` would not help, because `world` stays `awake` through a refused stop (D:2531-2532).
- Sequence: the native home is dead, so 380b refuses the switch. The toast belongs to that dead home. His screen says "Saving your world…" forever.
- Fix: 380d defines a result event to the connection that sent `set_setting` (changed, pending, or refused with one line), with a protocol row and examples. 380e uses it.

**5. `set home` has no correct source for "The exit code says whether the pick was accepted" (380a, B:70).** The supervisor's `ok` means something else:
- **World running or starting while the file reads Picture:** `world on` returns true and writes nothing (D:4292-4302). The next login is Picture. The design gives this to package 7: "Package 7 sets the style in this case too" (G:551, limit 31). The brief omits it.
- **Latched fault:** Minecraft is already written, but the reply is false (D:4336-4341).
- **Overrun after a confirmed save:** the pick stays pending, but `ok` is false (D:5131-5134).
- Fix: the reply carries the pick's own result (saved, pending, unchanged). `world on` also writes the style when the game already runs. Add both to 380a's tests.

**6. "Until then every step is dead code … so each can merge alone" (B:30) is false.**
- Only the settings command and the supervisor read the switch file. The helper, home and mod don't.
- 380a's terminal text would tell him to type `aresos-settings set home picture`. A switchless image answers that home styles aren't part of this version (`aresos-settings:167-171`). A release cut between the two pull requests ships that to someone already in recovery.
- 380d and 380e would show rows that always fail.
- Fix: until 380g, tie the terminal text to the switch. The helper offers `settings` and `world_power` only when the supervisor sends `style`, and the supervisor sends it only with the switch.

**7. The keeper's way out works in one direction only (B:75-76).**
- The reason given, that the next login needs a working supervisor, is equally true for Picture.
- If the supervisor fails only in Picture, every login ends in the terminal. `set home minecraft` finds no supervisor, and only a rollback or a hand edit remains.
- The design asks only for Picture (G §10, limit 12), so this is a gap in both.
- Fix: the same three proofs allow either value.

## Checked and fine

- **Liveness check:** `view_ping` has a path both ways (status socket, then the view's connection). `set_setting` → command → supervisor → helper → view doesn't deadlock if the helper runs the command off its loop, as written.
- **Three proofs:** all can be had.
  - The note can carry labwc's PID and start ticks, which the command checks against the live process.
  - A dead supervisor refuses the connection. A hung one still accepts it.
  - The lock can be tested without waiting.
- **380g, first boot after the update: safe.** A missing settings file means Minecraft. Old choices are bound to their login (D:2080-2088).
- **380g, rollback: safe.** A switchless image of this code ignores the style and drops an old wait (D:2277-2297), so the world starts. The brief tells him so.

## Small, one line each

- B:65 lists "the command" as a lock holder. Say that it never holds the lock while it asks the supervisor, or every pick times out.
- A lock timeout must raise. Returning false, as an unreadable file does, closes the stop and drops the pick (D:5271).
- The "existing retry" (B:68) covers only a pick owed by an open stop. A pick with no game (D:4899-4905) and `world on` (D:4275) have none, so he must be told to repeat it.
- G:581 wants the unreadable settings file in the recovery instructions. B:157-158 lists only two other lines.

## What became of it (lead, 2026-12-03)

All seven findings and the four small ones are in the brief, as proposed, with these choices: `retry` in the new window
starts the home again, the keeper's way out takes either style, and Prism is ended by its own process, never by its scope.
