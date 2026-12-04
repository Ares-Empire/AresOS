# Review of step 372f, with the fix round after the review of 372e

Claude Opus 5.5, fresh, 2026-12-03. The builders were Codex models.

Commit: `d46695f297dfb6b8b340182577177fdc59e760b4`. 372f is `229fb44e..361700f3`, the fix round is `63c846ed..HEAD`. Line numbers are from this commit, in `os/config/usr/libexec/aresos-desktop` unless another file is named.

**In short:**
- I found nothing blocking. Without the switch, 22,500 random histories gave the same writes, answers, states and timers as `9262f0ca`. The only change is meant: an old `waits` is dropped at the next ordinary write.
- With the switch, no game started in 51,499 cut endings or 17,300 random histories before its request was consumed on the disk. No request gave two games, and no start came from a full or unreadable sample without `--anyway`, `retry` or `restart`.
- The weak spots are three sentences that send him the wrong way, and one cancelled wait that can come back.

## Findings

### BLOCKING

None.

### SHOULD FIX

**S1. After a disk error, the only advice is the command that skips the memory check.** Lines 369, 370, 4254, 4274-4277. RUN.
- **Sequence:** a start waits for memory and the supervisor is replaced. Its first sync of the settings folder fails. Then the disk is fine again, and memory is still at 70%.
- **What he sees:** `status`, `world on`, `retry`, `restart` and Play all say "… could not be confirmed on disk. Use world on --anyway to try now."
  - For up to a minute a plain `world on` only repeats the sentence. It tries nothing.
  - If he follows the advice, Minecraft starts into the nearly full memory, and nobody has told him that memory is full.
  - The sentence also hides that AresOS tries again every minute and may start the world by itself.
- **In a recovery window it contradicts the window:** after a failed `retry` over `killed`, the same window says "Type retry" and "Use world on --anyway". The second only leads back to the first.
- **Smallest fix:**
  - In `world_on()`: `if anyway or self.wait_error: return self.admit(anyway)`.
  - The text: "AresOS tries again every minute. Repeat world on to try now."
  - I ran this. The plain repeat takes a fresh sample and answers "Memory is nearly full…". One guardian test needs the new wording.

**S2. Picture plus an unconfirmed shutdown is a closed circle.** Lines 4271-4272 and 3643. RUN.
- **Sequence:** Picture is his home. A shutdown begins while systemd gives no answer, the supervisor is replaced, and the shutdown does not happen. Later systemd answers clearly again.
- **What he sees:**
  - `world on`, also with `--anyway`: "Shutdown could not be confirmed. Type retry to ask again."
  - `retry`, `restart` and Play: "Picture is your home. Pick the Minecraft world to start it."
- **No way out:** nothing in this circle asks systemd again. `stop`, `stop --reason shutdown` and `world off` don't lift it either. Only a new login or another replacement does.
- **Smallest fix:** `if self.block_kind == UNCONFIRMED and self.start_refusal() is not None:` with the text "… Repeat world on to ask again." I ran it, and the circle is gone.

**S3. A wait he cancelled can come back.** Line 4568 (`stop.before`), 5011-5016, 1609. RUN.
- **Sequence:** OFF (`waits`), and the desktop lock is held by something the supervisor can't see, or can't be read. He types `stop`, `world off` or `logout`. The stop is called off, and that puts `waits` back on the disk. The supervisor is then replaced, the lock is free and memory has room.
- **What he sees:** "Cancellation of the waiting start could not be confirmed." After the replacement Minecraft starts by itself.
- **Why it is wrong:** calling off gives the old choice back because a game runs on. Here there is no such game.
- **Smallest fix:** after line 4568, `if stop.cancelled_wait: stop.before = dict(login=self.login, what=CLOSED)`. I ran it: every replacement then rests in OFF (`quit`), and guardian stays green. The condition at 1609 can then say "was cancelled" when the record was written.

**S4. Unreadable memory pressure is called full memory, and that wait has no end.** Lines 3585-3586. RUN.
- **Sequence:** the pressure file is missing or damaged. After ten minutes it still said "Memory is nearly full. The world starts when there is room."
- **Why it matters:** the sentence is untrue, and neither `--anyway` nor `retry` is named. `retry` after a memory kill already says this correctly ("AresOS cannot read the memory pressure …").
- **Smallest fix:** a sentence of its own for a missing or invalid value, naming `world on --anyway`.

**S5. Important behaviour without a test** (answer 11). First of all: a failed `world on`, repeated with full memory, must still start when there is room.

### KNOWN LIMIT

| # | What | Why it is enough |
|---|---|---|
| K1 | `:4267`. The world runs while the settings file names Picture (how limit 29 goes on). `world on` answers "Minecraft is already running.", and the next login is Picture. RUN | Needs a folder sync that failed at that moment, or a file edited by hand. Section 6 says to keep what runs. Package 7 should set the style here too, or say that it didn't. |
| K2 | `:4296`. If the settings folder stays unwritable, every start is refused with "Repeat world on.", also when his home already reads Minecraft. RUN | `stop` and then `retry` works, or a reboot. Limit 4 should name that way out. |
| K3 | `:4930`. `world on` from the sign-in window starts with the cover, which hides Prism's sign-in for up to 25 s. `retry` deliberately leaves the cover out there. RUN | The cover ends by itself. |
| K4 | While an accepted `logout` waits for labwc (up to 60 s), `status` still says "The world starts when there is room." RUN | The choice is already `closed` on the disk and nothing can start. The answer is right. |
| K5 | `:5203`. If the first write fails and the settings file is also unreadable, the minute retry leaves the file alone and drops the pick. READ | Two faults together. The brief asks for a replay here. |
| K6 | What is left of the old S2: a pick that arrives before the exit event of his own quit still becomes `unsaved`. With a lock held for 70 s it happens too (limit 16). RUN | The first needs the same instant. A plain `stop` has the same race. |

## The eleven answers

1. **Without the switch, is it the same? Yes. RUN.**
   - 7,500 and then 15,000 random histories, compared with `9262f0ca`. The start files carried `waits` of this or another login, and open or closed styled records.
   - I compared every write (file, order, kind, content), the answers, `status`, the timers and the final files. With `waits` taken out of both sides there were 0 differences.
   - In the raw comparison 625 of 7,500 differed, and only because the new supervisor drops the old `waits` at its next write. That is meant.
   - The probe is sensitive: recognising `waits` without the switch changed 297 of 2,500 histories.
   - `aresos-settings`: 212 comparisons. The only real difference is the known log line for a dangling link.

2. **The four steps of "On": they lead where the tables say. RUN.**
   - My own sweep died at every rename, folder or file sync and Prism start, from Picture, `quit` and `waits`. It then died again in the successor and rebooted with all four old/new pairs: 51,499 endings.
   - My oracle first reported 9,408 mismatches. By their counts all of them are a third supervisor in a new login, where my check ignored that the `waits` belonged to the old login. The right answer there is the normal start, and that is what happened.
   - No Prism start came with this login's `waits` still on the disk, or in the last synced file while the original supervisor ran.
   - One request never gave two starts in one supervisor. A replacement can give Prism the same launch again before a wrapper answers (section 5, row 2).
   - The builder's sweep (42 cases) agrees.

3. **`admit()`. RUN, except the clock (READ).**
   - It is reached from `world on` and from the 5 s sampler. The minute retry goes through the same sampler.
   - None, NaN, negative, infinite and broken file lines admit nothing. 10.0 admits, 10.01 doesn't.
   - The clock is monotonic, so a changed wall clock or a suspend doesn't age or freshen a sample. The value is read at the moment of the decision.
   - A replacement waits 5 s for its own first sample. A sampler that is never called starts nothing.
   - A second `world on`, `status`, a helper's message and Play take no reading and start nothing.

4. **What cancels or uses up the wait. RUN.**
   - **`stop`, `world off`, `logout` and a shutdown** write `closed` durably before the answer. It held after replacement, also for a shutdown that didn't happen. The exception is S3.
   - **A logout refused for an open app** keeps the wait. One that stays after 60 s has cancelled it and says so.
   - **`restart` and `retry`** consume it once, and a failed consumption starts nothing.
   - **Play** is refused.
   - **A new login** expires the wait.

5. **`wait_error` and the owed pick. RUN.**

   | What failed | What he sees | Does it end by itself? |
   |---|---|---|
   | Staging | "could not be confirmed", setting unchanged | Nothing is pending, he asks again |
   | Settings write of `world on` | which home the file reads, "Repeat world on." | No, by design. A replacement follows the file |
   | Consumption, or a replacement's folder sync | S1's sentence | Yes, after a minute, with a fresh sample |
   | The owed Picture write | "AresOS tries again every minute." | Yes |

   Nothing started in any of these without a durable record.

6. **The latches. RUN.**
   - `world on` and `--anyway` never cleared one, and the window came each time.
   - `retry` over `killed` from a wait still needed the clear minute. With a failed consumption the latch and its window stayed.
   - Under Picture a latch stays dormant and shows when he picks Minecraft.

7. **What already runs. RUN.**
   - **A running world, a loading Prism, a waiting wrapper:** said and kept (see K1). The wrapper case comes from the builder's tests.
   - **A closing Java:** "Minecraft is closing. Try again when it has closed."
   - **No home yet:** setup follows (the builder's test).
   - **Missing or damaged pins:** one recovery window, and the wait is used up. I replaced the pin reader here, not the file.
   - **A crash restart that was due** is replaced by the wait, as section 5 says.

8. **The fix round. S1, S2, S3, K1, K2, K3 and K7 of the last review are fixed.**
   - My own runs show it for S1, S2, S3, K1, K2 and K7. For K3 it is the builder's test, which fails without the line.
   - 5,000 random `world off` histories with disk faults found no pick that stays pending and no repeated pick that fails.
   - **A newer choice:** the supervisor refuses `world on` while a pick is owed, so the retry can't write over one it accepted. A setting written past it with `aresos-settings set home` is overwritten within a minute. That command is open only on the test image. READ.
   - **Beside a stop:** the retry never runs while one does. READ, and no history showed it.

9. **What he sees.** I collected every reply of `world on` and every OFF text from 16,500 histories, and went through the other commands in scripted cases.
   - Untrue, contradictory or without a way out: S1, S2, S3 and S4. Minor: K1, K2 and K4.
   - These are true in the states I saw them in:
     - "Picture is your home."
     - "Start the Minecraft world from home."
     - "Minecraft is starting."
     - "Your home changes as soon as Minecraft has let go of its files."
     - "The waiting start was cancelled."
     - the retry sentences of the owed pick
     - Play's "The world is waiting for memory. Start it from home."

10. **Readers outside the supervisor.**
    - `aresos-after-update` (`judged()`) counts all three OFF reasons as healthy. Its module passes, with a dormant latch too. RUN.
    - `aresos-shell` gets `world: off` in a wait, which it knows. RUN in the guardian tests.
    - `aresos-home`, `aresos-session`, `aresos-terminal` and `os/ci`: a search found no place that reads OFF or the new replies. READ.
    - Release 29: the fixtures match the source at `6731aafe` apart from parts left out. 318 round trips passed. Release 29's whole supervisor was not run, only its file code.

11. **Do the tests fail without their lines? Mostly. RUN.** I made 35 mutations, 33 in 372f and the retry code it shares, 2 in the owed pick.
    - **20 were caught:** 18 by guardian, one by the timelines, one by the `world on` sweep.
    - **Survivors that matter** (all passed guardian and timelines; those marked * also passed the `world on` sweep):
      - the repick flag stays set after a successful repeat, so that wait never starts *
      - the sampler runs for an unconfirmed pick, a busy loop *
      - the sampler runs beside a stop, a busy loop during a logout from a wait
      - every minute retry counts as explicit, so it would replace an unreadable settings file
      - `world on` over an unconfirmed shutdown
      - a wait over an unconfirmed shutdown still samples
      - a closing game reads as running
      - a missing settings folder counts as a sync failure *
      - a `restart` says the wait was cancelled
    - My own histories caught the first three.
    - **The other six survivors** look redundant: the ending check in `admit()`, the disarm after staging (guardian only), the minute timer after consumption, the minute timer beside a stop, the late sync mark and the old `style_error`.

## What I ran

| Module | Result |
|---|---|
| `test_aresos_guardian` | 299 OK |
| `test_aresos_stop_timelines` | 7 OK |
| `test_aresos_crash_sweep` | 12 OK, 43,469 endings without the switch |
| `test_aresos_guardian_loop` | 58 OK |
| `test_aresos_desktop` | 237 OK, 1 skipped, in four parts |
| `test_aresos_prism_start` | 22 OK |
| `test_after_update` | 101 OK |
| `test_aresos_settings` | 27 OK, 2 skipped |
| `test_aresos_indicator` | 24 OK |

- Everything ran through the two given scripts, one at a time. My probes and the trial fix for S1 to S3 are in `.work/372/probes/review-f1`. No tracked file changed.
- The tool moved one comparison run to the background after 180 s, and it finished. One part of the desktop module hit my own 170 s limit, so I split it and ran it again. Nothing is running now.

## What I did not check

- A real power loss, a real full disk, real memory pressure, a real suspend, the VM or an image. Clocks, locks, processes and systemd were stand-ins.
- How the waiting home and the windows look on his screen.
- Two settings writers at the same time (package 7).
- The shutdown guard's own process against a wait, beyond reading the code and the existing loop tests.

VERDICT: SAFE
