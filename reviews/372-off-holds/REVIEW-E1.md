# Review 1 of step 372e: durability and promises

Claude Opus, fresh, 2026-12-03. The builder was Codex `gpt-6.2-astra`.

Commit: `5933c7f651d75178a682e593549ee7b7aa860e27`, compared with `9262f0ca`. Line numbers are from this commit.

**In short:**
- I found nothing blocking. Without the switch, 20,000 random histories gave the same durable and runtime writes, answers, states and timers as before.
- With the switch, no run wrote Picture before a confirmed save, a gone Java and a free lock. No run closed a styled record before the style was durable.
- The weak part is what he is told when a write fails, plus one wrong result in a short window after his own quit.

## Findings

### BLOCKING

None.

### SHOULD FIX

**S1. One failed settings write shuts the Minecraft world, and most sentences don't say how to get out.**
`os/config/usr/libexec/aresos-desktop`: 439 (`WORLD_PENDING`), 1654 (`message`), 3538 (`retry`), 2816 (wrapper), `style_write_error()`, 4971 (`commit_style_end` clears `style_check_at`). RUN.

- **Sequence:** `world off`, save confirmed, Java gone, lock free, then the settings rename fails once (full disk or permissions).
- **First answer:** "Stopped: … Minecraft closed. The home setting reads minecraft. The change to Picture could not be confirmed on disk." It doesn't say that the world is now shut or what to do.
- **After that:**
  - `retry`, Prism's Play and `world on` all say "A home change is still being finished." Nothing is being finished: no timer is armed, and the state was unchanged 1,000 s later and after the folder was writable again.
  - `status` says "Start the Minecraft world from home.", which is refused.
  - Only `stop`, `restart` and `logout` add "Repeat world off."
- **If the folder stays unwritable:** every boot ends in the same state and never gives him an answer that names the cause (3 boots tried). `logout` is refused the whole time.
- **Ways out that work:** repeating `world off`, or a reboot once the disk is fine.
- **Smallest fix:**
  - When `style_end` is set and `style_check_at` is None, say "Your home change could not be saved. Repeat world off." in `style_write_error()`, `retry`, the wrapper refusal and the OFF message.
  - While it only waits for the lock, the OFF message should say that instead of "Start the Minecraft world from home."
  - Optional: re-arm `style_check_at` after about 60 s. Guardian and timelines stay green with that line.

**S2. A pick just after his own quit becomes "unsaved", and the pick is lost.**
`os/config/usr/libexec/aresos-desktop:4350`, `if waiting and not style:`. RUN.

- **Sequence:** he quits in the game (exit 0). Java is gone, but the wrapper's report isn't in yet (normally one durable write, at most `EXIT_REPORT_WAIT`, 2 s). `world off` arrives.
- **What happens:** a styled record is opened over the dead Java and closes as unsaved. He hears "the home could not be confirmed as saved first … Your home style was not changed" and gets the `unsaved` recovery window.
- **A plain `stop` at the same moment is right:** "Nothing to stop", OFF (`quit`).
- **Smallest fix:** `if waiting:`. The pick then waits for the old end and takes the no-game path. Guardian, timelines and the whole crash sweep (including the 22,456 second replays of `world off`) pass with it, so no test needs the exception. Add a test for quit then pick.

**S3. Untrue or contradictory text at an overrun with Java gone.**
`os/config/usr/libexec/aresos-desktop:1592` and `:1604`. RUN.

- **Save refused in a joined shutdown, lock held past 60 s:** "Minecraft closed, but the home change is still pending. … Your home style was not changed." Nothing is pending, the record is closed.
- **Save confirmed, only the lock held:** "Minecraft closed, but the home change is still pending. Your home changes when Minecraft has closed."
- **Smallest fix:** add `and confirmed` at 1592. When `stop.ended`, use a sentence like "Your home changes as soon as its lock is free."

**S4. Promised behaviour without a test** (details under answer 10). The important gaps:
- a failed takeover write must keep the older pick
- a shutdown over a pending end must record its kind and block
- a resumed stop must keep its style for the callers who join it
- the confirmation must be written durably again before the style

### KNOWN LIMIT

| # | What | Why it is enough |
|---|---|---|
| K1 | `:4393`. A replacement adopts a ready game after an overrun, `stop` starts a fresh save, and that opening write fails. He hears "Your home style was not changed", but the older pick stands and Picture comes when he quits. RUN | Needs a supervisor death around SIGTERM, 60 s, a Java that plays on and a full disk. Cheap: leave that sentence out while `styled_stop()` holds. |
| K2 | `:4333`. In the same ready-after-replacement state, a `logout` becomes a plain stop. The check for open apps is skipped, the game closes, and he hears "Not logged out." without a reason. RUN | Needs a death plus a Java that ignored or never got SIGTERM. He hears the outcome. |
| K3 | `:4317`. A new login with the old pick still waiting for the lock, then `stop`: `closed` is not written for this login. If the settings file is also unreadable at replay, the world starts by itself. RUN | Three conditions together. One line fixes it: `choose(CLOSED)` with a durable write in that branch. |
| K4 | A fresh save refused after such a takeover calls the pick off but leaves the first pick's `closed`. A later crash then rests in OFF (`quit`) instead of restarting. RUN | The code path is the same for a plain stop. Needs a death and an overrun. |
| K5 | A shutdown over a pending end while systemd is silent rests in STOPPING. `retry` answers "Pick the Minecraft world" before it asks systemd, so only `stop` lifts it. RUN | The order in `retry` is from 372d. Limits 22 and 25 should name `stop`. |
| K6 | No game, rename done, folder sync failed: the file reads Picture, memory says Minecraft, and an explicit `retry` starts the world once. The next login is Picture. READ | He was told that the setting reads picture and is not confirmed. |
| K7 | `os/config/usr/libexec/aresos-settings`, `write()`: with no settings file yet and a parent folder that is writable but not readable (mode 0300), `set look` now fails with "could not save". It worked before. RUN | His folders are never like that. `os.W_OK \| os.R_OK` would remove it. |

## The ten answers

1. **Without the switch, is it the same? Yes. RUN.**
   - 20,000 random histories on both supervisors, with fixed random IDs. They covered starts, quits, crashes, kills, lost hand-offs, stops, restarts, logouts, shutdowns, joins, replacements, new logins, reboots, full disks, silent systemd, and old open records with and without a style.
   - I compared every write to the state, runtime, block and guard files (order, kind and content), plus answers, status, due timers and final files. There were 0 differences.
   - The accounting is in the same write as before. No ending accounts twice or not at all. The probe is sensitive: dropping the `unresolved` line in `close_record()` changed 28 of 1,200 histories.
   - Meant differences: `world` and the socket operation answer "not part of this version yet", and `--style` is parsed.
2. **`aresos-settings`: as before, except K7. RUN.**
   - I ran 212 comparisons of `get`, `set look`, `set indicator-size` and `set home` with missing folders, links, loops, FIFOs, broken files and folders of mode 000, 300, 400 and 500.
   - The only other difference is a dangling link. It now logs one line, and the result is the same.
   - With a failing sync the program reports failure each time. On a first write it now fails before the file exists.
   - The readers (`load()`, the indicator, the supervisor) handle None. READ, and the indicator's module passes.
3. **The five steps: no wrong order found. RUN.**
   - My own sweep died at every replace and sync of a pick (plain, joined by a stop, by a shutdown early and late, overrun), then again in the successor, then lost power with each old/new pair of the two files. That gave 13,956 endings.
   - Picture never appeared over a held lock, a live Java or an unconfirmed open record.
   - A confirmed record led to Picture whenever Java was gone. "Picture is now your home" and "Your home changes when…" were always kept.
   - 23,000 random histories with `world off` agreed. So did the builder's sweep.
4. **Failing writes:**

   | Write that fails | What he is told | True after the last process died? | Way out |
   |---|---|---|---|
   | Opening record | called off, style unchanged | yes, except K1 | ask again |
   | Mark before SIGTERM | called off, no signal sent | yes; a successor withdraws the record | ask again |
   | Settings, before or after the rename | what the file reads, not confirmed | yes | the sentence doesn't name it (S1) |
   | Record's close | Picture is home, close not recorded | yes; replayed | `world off` again or reboot; not named |
   | Confirmation first learned at exit | "Repeat world off." | yes (READ) | named |
   | Runtime file | nothing, only logged | yes; `accounted` is already durable (READ) | not needed |

5. **The overrun:**
   - A hung Java stays `stuck` and is never killed. When it ends and the lock is free, the pick finishes without a caller.
   - A lock held for long or unreadable is checked again every 0.2 s, and the pick stays honestly pending. Repeated replacement changes nothing.
   - Yes, after a failed settings write both doors can stay shut, and the answers at the doors don't say what to do (S1).
6. **Joins and later requests. RUN.**
   - Every caller in the 23,000 histories was answered exactly once and within 60 s.
   - Joins before and after SIGTERM keep the launch, save, style and deadline. After 60 s the answer is immediate.
   - A restart never starts anything over a pick, and it says so.
   - The wrong texts are S3 and K1. The one conversion is K2, and he hears "Not logged out."
7. **A called-off styled stop. RUN.** The earlier choice and style are back and the rest of the state file is unchanged. A later crash restarts as usual. The exception is K4. If the write fails over an older styled record, the older pick is kept, but the text is wrong (K1).
8. **A styled record on a switchless image. RUN.** It is settled as a plain stop: saved leads to a normal start, unconfirmed to `unsaved`. The settings file is untouched. Back on the switch image the closed record is history and is not replayed.
9. **OFF (`quit`). RUN.** 5,000 histories with the switch, without a pick and without Prism clicks, gave the same events, answers and state-file writes as 372d. `retry` and `restart` leave it, Prism's Play is refused, it holds over a replacement, and it expires in the next login. It also shows while a pick is pending, with a misleading sentence (S1).
10. **Mutations: 26 of my own. RUN.**
    - 11 were caught by `test_aresos_guardian`:
      - plain close not accounted
      - failed start not counted at a plain close
      - `retry` over a pick
      - settling at boot with a held lock
      - pending pick falls through in `rest()`
      - empty stop writes Picture unrecorded
      - no rest after the pick finishes
      - replay treated as explicit
      - `world off` while the session ends
      - ok without the style
      - stale hand-off facts count as nothing to save
    - 15 passed guardian and timelines. 14 of them also passed the `world off` sweep; the first one below wasn't run there:
      - plain close keeps `unresolved` (only my comparison probe saw it)
      - failed start not counted with a style
      - style commit keeps `unresolved`
      - shutdown over a pending end publishes nothing
      - overrun doesn't re-arm the lock check (redundant, `close_record()` already armed it)
      - failed takeover loses the older pick
      - session end over an overrun keeps the kind
      - resumed stop forgets its style
      - takeover keeps restart or logout
      - record not made durable again
      - save learned at exit not recorded first
      - adopted game's records cleared under an open pick
      - quit keeps an unaccepted Prism launch
      - `if waiting:` (the fix for S2)
      - `settle_left()` forgets a pending end
    - I didn't run the survivors against `test_aresos_desktop` or `test_aresos_guardian_loop`.

## What I ran

All of it ran through the two given scripts, one test at a time.

| Module | Result |
|---|---|
| `test_aresos_guardian` | 253 OK |
| `test_aresos_stop_timelines` | 5 OK |
| `test_aresos_crash_sweep` | 11 OK, 43,469 endings, the same D3 25 and R3 31 as the report |
| `test_aresos_guardian_loop` | 57 OK |
| `test_aresos_desktop` | 237 OK, 1 skipped, run in three parts |
| `test_aresos_prism_start` | 22 OK |
| `test_after_update` | 101 OK |
| `test_aresos_settings` | 26 OK, 2 skipped |
| `test_aresos_indicator` | 24 OK |

- My probes are in `.work/372/probes/review-e1` (`test_zz_cmp`, `test_zz_off`, `test_zz_cut`, `test_zz_seq`, `test_zz_seq2`, `test_zz_set`, `mut_e.py`). No tracked file changed.
- The tool moved one comparison run to the background by itself after 180 s. It finished, and nothing is running.

## What I did not check

- A real power loss, a real full disk, and the VM or real image. All process deaths, locks and clocks were stand-ins.
- The shutdown guard process and the wrapper against a pending pick, beyond reading the code and the existing loop tests.
- How OFF (`quit`) and a pending pick look on his screen.
- Two settings writers at the same time (left to package 7).
- `world on`, `waits` and admission (372f).

VERDICT: SAFE
