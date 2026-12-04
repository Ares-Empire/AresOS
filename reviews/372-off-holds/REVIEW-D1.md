# Review 1 of step 372d

Claude Opus, fresh, 2026-12-03. Commit `b5e7f133`.


**Short version:**
- The start and stop logic is sound. I found no behaviour change without the switch and no start under Picture.
- The commit cannot become an image: the published image's own check still expects the old `get` output (F1, one line).
- With the switch, a broken or missing settings program takes the supervisor down instead of giving Minecraft (F2).
- Neither finding can hurt the owner on the release he runs.

## Findings

### BLOCKING

**F1. Every image build fails its check. `os/ci/image-checks.sh:768` (RUN)**
- **What:** Line 767 runs `aresos-settings get` with no file. Line 768 compares the answer with `{"indicator-place": "top", "indicator-size": "medium", "look": "B"}`. The program now prints `{"home": "minecraft", "indicator-place": …}`.
- **Evidence:** I ran these two lines against this worktree's program under `bash -euo pipefail`, and they exited 1. The script has `set -e`, and `os/ci/check-image.sh` requires its last line. I did not build an image.
- **What he sees:** Nothing on the laptop. No release image and no VM pass can be made from this commit. No local test module reads that line, so all nine stay green.
- **Why blocking:** It is certain, not a risk. It fails loudly and harms nobody.
- **Smallest fix:** Add `"home": "minecraft", ` at the front of the expected string.

### SHOULD FIX

**F2. With the switch, the supervisor does not come up when the settings program fails. `os/config/usr/libexec/aresos-desktop:2164-2165` (RUN)**
- **What:** `runpy.run_path(SETTINGS)` and `load` have no guard. `start()` raised, with no helper and no home, in these cases:
  - the program is missing, empty or has a syntax error
  - it returns no `home`
  - stderr is broken while one unknown key is logged
  - `settings.json` holds a number of more than 4,300 digits. That is a plain `ValueError`, which `aresos-settings:60` does not catch.
- **What he would see:** The keeper tries five times and then opens its terminal (READ). A running game would have no supervisor.
- **Why not blocking:** Only images with the switch reach it. It becomes real when package 7 removes the switch.
- **Smallest fix:** `try … except Exception` around the two lines, one log line, Minecraft stays. Also catch `ValueError` in `aresos-settings:60`.
- **Tried:** With the supervisor guard in a copy, all of these cases came up as Minecraft, and `test_aresos_guardian` and `test_aresos_stop_timelines` passed.

**F3. Under Picture, a window that `retry` cannot close. `aresos-desktop:4699` and `:3471` (RUN)**
- **Sequence:** OFF with no game. He types `stop` or logs out while the desktop lock is unreadable or held by something unseen. The stop is called off, and RECOVERY (`save_failed`) opens over Picture.
- **What he sees:** "Minecraft keeps running… Type retry and press Enter to close this window." `retry` answers "Picture is your home. Pick the Minecraft world to start it." and the window stays, even once the lock is free. Only another `stop` or a new login clears it.
- **Smallest fix:** At `:4699`, write `elif stop.close == 'called_off' and (self.live() or self.home_style != 'picture'):`, so `rest()` decides. The caller still hears why.
- **Tried:** In a copy it gave OFF in both cases, and the two modules above passed.

**F4. The design says the opposite about `set home`. `docs/design/GATE-2-OFF.md:421-422` (READ)**
- **What:** It says the settings command refuses `set home` until package 7. The brief and the code accept it on every image.
- **Consequence:** A `set home picture` typed on a published image does nothing then, but decides his home once the switch is gone.
- **Smallest fix:** Correct the sentence and name this consequence for package 7.

**F5. Four lines that no test I ran needs (RUN)**

| Line | Change that survives | Consequence of losing it |
|---|---|---|
| `:2170` | Drop `runtime.get('accepted') is not True` | An accepted hand-off would be forgotten in the runtime file, so a second supervisor death loses its accounting (READ) |
| `:2770` | Refuse on the state alone | A valid click while a hand-off settles under Picture passes the OFF check and settles the hand-off. In my probe only the resulting latch refused it. |
| `:3471` | Drop `and not running` | `retry` can no longer clear a window over an adopted game |
| `:3617` | Add the pins hint to every fault | This is the path without the switch, and other recovery windows would name the wrong repair |

- The code itself is right in all four.
- I did not run `test_aresos_desktop`, which may hold the fourth.
- **Smallest fix:** One assertion each.

### KNOWN LIMIT

- **L1. OFF is healthy even if the native home never starts (RUN).** I made every home start fail for 200 s. The state stayed OFF (`off`) and `judged()` said `healthy`. Under Picture the home is all he sees, and `status` has no field for it. This is enough for now because only the switch reaches it. Package 7 should settle it.
- **L2. Wrong sentence while the session ends (RUN).** `retry`, `restart` and a Prism click answer "Pick the Minecraft world" instead of "shutting down". Nothing starts, and it is seconds before teardown.
- **L3. Full disk (RUN).** The voided choice and window stay on the disk, and OFF still shows. The next Picture supervisor clears them again.
- **L4. `settings.json` as a FIFO blocks the start until something writes to it (RUN, stopped after 2 s).** Nothing creates one.

## The ten answers

1. **Without the switch: the same. RUN.**
   - 30,000 seeded histories on `42cc8a9d` and on this commit, with a valid Picture in the file, compared by event log and `status`: 0 differences.
   - 6,000 more with every log line included: 0 differences.
   - The histories hold starts, quits, crashes, kills, all stops, supervisor deaths, new logins, clicks, wrong clicks, bad pins, a full disk and lock faults.
   - I normalised only the two meant texts (`slow_start`, `inputs`) and temporary paths.
   - With the switch and `minecraft`, only the place of the labwc log line differs.
2. **`aresos-settings`.**
   - **Readers:** The indicator takes its keys by name, and its 24 tests pass (RUN). `aresos-level` and the mod don't read the file (READ). The image check breaks (F1). An old file without the key works (RUN).
   - **Release 29:** `get` keeps the other values, logs one line and ignores `home`. The next `set` drops it, as section 4 says (RUN).
   - **Folder sync:** If it fails, the new value is already in place. `set` says "could not save", returns 1 and shows no plate (READ). That is honest about durability.
3. **No start under Picture. RUN and READ.**
   - 14,000 histories with the style changed and supervisors killed at random: no Prism start, no accepted wrapper, and no read of pins, guard or world checks without a game.
   - **Door 1:** login, the crash timer, the lock-retry timer, a kept deadline and `retry` all end in `begin()` or `rest()`, and both stop at the style.
   - **Restart:** refused at once, and its tail is refused too.
   - **Door 2:** refuses first, which covers an open Prism, a late wrapper and a click into a settling hand-off.
   - **Adopted game:** its end, crash or first setup lands in OFF. Its save is still asked for. A refused save leaves it running with a window, and a confirmed one closes it.
   - **Keeper:** it only starts supervisors.
4. **Boot into Picture. RUN.**
   - With no pin file, Prism folder or worlds folder, the helper and home start, and nothing calls the pins, the guard or the checks.
   - A replacement still asks systemd whether the system is stopping (a wait of about 2 s at most), and an old guard record is still settled, both as section 5 wants.
   - `settings.json` as a folder, dangling link, link loop, huge, mode 000, invalid or empty gives Minecraft.
   - The settings program missing or broken takes the supervisor down (F2). I did not test a slow one.
5. **`watch_session()` before `adopt()`. RUN.**
   - **labwc gone:** STOPPING (`session`) without a game. With an adopted game it is saved, gets SIGTERM and the session ends.
   - **Identity unreadable or not ours:** the login is null, and OFF shows as usual.
6. **Latches and records. RUN.**
   - This login's choice, window and deadline go. Another login's records, the latch, the stop record and the accounting stay.
   - `status` shows `latched: true`.
   - 5,434 trips back to Minecraft (run on the copy with the F2 and F3 fixes) lost no latch. About 1,100 of them had one: `killed`, `unsaved`, `inputs`, `instance`, `world_missing` or `world_damaged`.
   - The guardian test covers all eight reasons. Full disk: L3.
7. **Wrong sentences.**
   - `stop`, `logout`, `shutdown` and a `retry` during a stop answer correctly (RUN).
   - Not correct: L2, and a `restart` sent into a running stop, which gets the Picture sentence. Neither changes anything.
   - A click over a running game or stop normally never reaches door 2, because the wrapper finds the lock held (READ).
8. **`judged()`. RUN.**
   - Exactly the three reasons are healthy. Unknown, missing or non-text reasons are not.
   - OFF is entered only in `rest()` under Picture (READ), so a refused start never lands there. An adopted game's crash does, with its latch dormant, as designed. See L1 for the home.
9. **Readers of the state. READ.**
   - `aresos-shell` accepts `world: off` with search `view`. `aresos-home`, `aresos-session`, `aresos-terminal` and the mod read no desktop state.
   - The `os/ci` probes compare exact Minecraft states, which stay the default, also on the overlay.
   - F1 is the only break.
10. **Mutations: 27 of my own. RUN.**
    - 17 were killed and 10 survived.
    - I ran the 22 supervisor mutations against `test_aresos_guardian`. Its eight relevant survivors also passed the Picture sweep and the timelines.
    - Four survivors matter (F5).
    - Five are harmless or nearly so:
      - the labwc watch repeated with the switch
      - `disarm()` in the record cleanup
      - `exists` for `isfile`
      - the durable flag on the cleanup
      - forgetting an ended launch in `rest()`
    - The tenth is the record cleanup on adoption: the next `rest()` does it again.

## What I ran

- **On this commit, all OK:**
  - `test_aresos_guardian` 223
  - `test_aresos_crash_sweep` 10
  - `test_aresos_stop_timelines` 4
  - `test_aresos_prism_start` 22
  - `test_after_update` 101
  - `test_aresos_settings` 20 (2 skipped)
  - `test_aresos_indicator` 24
- **My own:** the side-by-side and Picture simulations (built on the review-2 simulator), fault probes, the mutations, the image-check lines and release 29's settings program on temporary files.
- **Rebind:** all 18 rows in `pending-rebind.json` match the checkout bytes.
- **Not as instructed:** the tool moved one comparison run to the background by itself after 180 s. I waited for it and started no other test meanwhile.
- My experiment files are removed and the worktree is clean.

## What I did not check

- `test_aresos_guardian_loop` and `test_aresos_desktop`. I read the new loop test but did not run it.
- A real image build, the overlay build, a VM, a real labwc, Prism or Java, and how the black picture looks.
- A slow settings program, and two settings writers at once (package 7).

**After F1 and F2, a short check of those lines is enough. The start and stop logic needs no new round.**

VERDICT: NOT SAFE
