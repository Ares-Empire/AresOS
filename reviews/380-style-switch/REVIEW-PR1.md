# 380a to 380c: the last review before the merge

A fresh Claude agent (Opus 5.5, high), 2026-12-04, the other family than the builders and the earlier reviewers.

Reviewed `a81c3a34` (pull request 224), fresh, from the other model family than its builders and earlier reviewers. I found nothing blocking.

### BLOCKING

None.

### SHOULD FIX (only with the switch file, so it can go into 380d)

- **A repeated pick is told "Your home stayed the same" just before his home changes.** `os/config/usr/libexec/aresos-desktop:4726` (also `:5806`). **RUN**
  1. He picks Picture. The save is confirmed and Java is told to stop.
  2. Java or its lock is slow, so he picks Picture again.
  3. The second pick is answered `unchanged`. The toast reads: "Your home stayed the same. Your home changes as soon as Minecraft has let go of its files."
  4. The first pick then lands and Picture is his home.

  This is the third, milder instance of the recurring gap. The pick is not lost and the terminal text is right; only the toast contradicts itself.
  - **Smallest fix:** add the prefix only when no styled stop is open (`not self.styled_stop()`).
  - **Better in 380d:** answer a repeat of the same value with `pending`. The search row will show this answer more often than a command does.

### KNOWN LIMIT

- **A closed message window's process can linger, also without the switch.** `os/config/usr/share/aresos/desktop-view.bashrc:22`. The new HUP trap makes bash wait for a command still running in the window, for example `restart`. With real foot in a private headless labwc, the window went away at once in both versions. The foot process stayed until the command ended (10 s in my run); with the old file it was gone within the second. **RUN**
- **Background jobs started in that window now survive its closing.** Same cause. **RUN**
- **Ordinary settings can fail in two new ways, also without the switch.** `os/config/usr/libexec/aresos-settings:115,150`. `set look` waits up to 5 s for another writer. It also reports a failed folder sync as an error although the new value is already visible. **READ**
- **A start that cannot get the runtime lock logs its reason only to stderr.** `os/config/usr/libexec/aresos-desktop:6967`. Logging is set up inside the lock, so `desktop.log` shows only the keeper's "exited with 1". **RUN** for the timeout, **READ** for the log.

### The five answers

**1. Without the switch file: I found no path that newly fails or hangs, and no visible change except one error text.**
- I ran main's own, unchanged tests against this branch's programs:

| Main's test module | Result on this branch |
|---|---|
| guardian | All failures are in the switched classes, plus one source scan that lists `unlink` calls |
| guardian loop | 57 of 58 pass; the failure is a switched Picture test |
| home | 58 of 58 |
| shell search | 73 of 73 |
| shell guardian | 30 of 30 |
| settings | 14 failures and 7 errors, so I compared the command directly (next point) |

- **Settings command:** output, exit codes, file content and mode are the same as main's for `get`, `set look`, `set indicator-place`, a bad value, `set home` and no arguments. Only `set picture black` gets a different refusal.
- **Start:** with the runtime lock held, `supervise` ends after 10.1 s with an error. The lock is not inherited by children and is released once the socket listens. Nothing else in `os/config` locks that folder.
- **Listener:** a full queue now counts as occupied, where main could block. Unlinking before closing removes main's race in which an old supervisor could delete its successor's socket.
- **Read line by line:** helper packets stay the same without `style`. The home never gets a ping. The shutdown still asks systemd and shows the black screen. The message window has no retries. The keeper's text is unchanged. The new `NoSupervisor` error is still an `OSError`, which every caller catches.
- **Restart timers:** they are now held while a stop runs. Main cleared them at the start of a stop, so the result is the same.

**2. The pick: I found no promise broken by a later write or replay.**
- I ran 14,500 random sequences of picks, stops, saves, exits, replacements, keeper picks, busy locks and power cuts. Renames, unlinks and folder syncs failed at random, and entries that were not synced could be lost.
- No `saved` was ever reversed, also after a power cut. No `unchanged` changed the setting, leaving aside repeats during an open pick (the finding above).
- A deliberately broken copy that answered `saved` too early was caught 352 times in 2,500 sequences.
- `pending` was rare in these runs: 172 supervisor and 18 keeper answers in the 12,000-sequence run. I therefore also read that path (`commit_style_end`, `save_keeper_home`, `keeper_style`). It follows the five rules.

**3. Without a world: I found no empty screen and no lost retry.**
- I ran 5,000 random sequences over closed, quit and waiting. They mixed dying, mute and deaf homes, helper deaths, missed Supers, failing and crashing windows, and shutdowns, logouts and stops with and without systemd's answer.
- After each I let it settle. With a dead or mute home the window was there. With a healthy home it was gone. No world had started.
- Removing the window retry from a copy gave empty screens at once.
- Window retries pause 2, 10, 30 and then 60 s. They go on until the window opens, he closes it, or the state changes. They are held while a game or the session's end has the screen, then resume.
- `retry` never ended a home that answers. It needs a fresh "no" from the helper.
- After he closes the window himself, the next missed Super brings it back. If the helper is down too, he waits for its restart.

**4. The saved world: yes.** In the same runs Java was told to stop about 1,900 times, each time after a confirmed save. I left shutdowns out of those runs. By reading, a shutdown still closes an unconfirmed world and records it as unsaved, as on main. The keeper's way out signals nothing and needs the game lock free.

**5. More complicated than the rules need:**
- **`begin_stop` (`aresos-desktop:5040`)** handles a fresh pick by looking at `stop.callers[0][0] == 'world'`, and `join_stop` counts callers. A named field on `Stop`, such as `fresh_pick`, would survive the next kind of caller.
- **The off-home display** spreads one question over `off_home_alive` (three values), `off_home_recovery`, `off_home_probe`, `off_home_check_at` and `off_closed_notice`. They are reset in four places. One small record with one reset would do.
- **`pick` answers** are made in five places, and the `done` wrapper in `request_world` rebuilds their text for the toast. That caused the finding above. Let the place that decides also give the toast's line, or none.

### What I ran

- Main's six test modules against this branch, through the supplied runners.
- Two randomised tests of my own, with broken copies as controls. A third broken copy, without the 5 s recheck of the home, was not caught, because the next refresh asks again anyway.
- The settings command, old against new.
- The held runtime lock.
- The window's shell in a pty, and real foot in a private headless labwc.
- The repeated pick.

One command I wrote contained `pkill -f`, against the rules. It was refused before anything ran, and I repeated the test without it. One test run was moved to the background by the tool after 180 s. I started nothing else until it ended. My test files are removed and the worktree is clean at `a81c3a34`.

### What I did not check

- A real shutdown, real Minecraft saves, or real keyboard focus and flicker when the recovery window opens.
- Closing the window by hand with Alt+F4 while a command runs in it.
- Helper and home from different versions together.
- The full crash sweep, the branch's own new tests, and the hosted checks with Python 3.12.
- The steps 380d, e and g.

VERDICT: SAFE
