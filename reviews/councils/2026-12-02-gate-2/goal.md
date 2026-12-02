**Verdict: CORRECT.** The design fits gate 2. One ordinary sequence breaks row 4, and a few parts can go.

`D` = `docs/design/GATE-2-OFF.md`, `H` = `docs/design/HOME-OUTSIDE.md`, bare `:n` = `os/config/usr/libexec/aresos-desktop`. "Ran" = driven with the tests' fake runner in temporary folders.

## Findings

**1. A shutdown during `world off` loses his choice. `blocks` step 5.**
- **Sequence:** he picks a normal home, the game is saving or closing, and he powers off. The shutdown joins the stop and rewrites the record's kind to `shutdown` (:3730, :3783-3791; **checked**, ran with a plain `stop`). D:121-122 writes the style only for kind `off`.
- **Cost:** the save is confirmed, yet the next boot starts the world against his choice. No crash is needed.
- **Second path:** at the 60 s limit D:235 turns `off` into `stop` on purpose. Told "not changed", he restarts the laptop and the world starts.
- **Smallest change:** drop the kind `off`. Use a plain `stop` whose record carries `style`. Any close of that record with a confirmed save writes the style, whatever the kind became. The overrun reply says "Your home changes when Minecraft has closed." This also removes the conversion rule and the new kind's table entries; `resume_stop` already maps kinds to `stop` (:4235). Add "shutdown joins" to the sweep.

**2. W2 also catches a `restart` while Prism loads. `fix in the text`.** `restart` goes through the same "nothing running" branch, then answers `starting` and lets that start go on (:3983-3991; **checked**, ran). W2 would leave `quit` on disk under a live start. If the supervisor dies then, door 2 refuses the world he asked for. Exempt `restart`.

**3. A normal home cannot be chosen when no supervisor lives. `fix in the text`, for package 7.** If starting the world keeps killing the supervisor, the keeper's terminal only says to log in again (:5329-5334, **checked**), which starts the same world. D:213 refuses the change that would get him out. Once the keeper has given up and the lock is free, let `aresos-settings set home picture` write the file.

**4. Replies that mislead. `fix in the text`.** `stop` on a waiting start would say "Nothing to stop: Minecraft is not running." (:1468, **checked**; D:281 keeps it). It should say the waiting start is cancelled.

**5. Two rules to delete. `fix in the text`.**
- D:78-79, reading a kept RECOVERY/`quit` as OFF: an image changes only at a reboot (D:95) and W3 voids the old decision.
- Row 26 writing `home = minecraft` over a hand edit: adopt the game and leave the file. When the game ends, `rest()` gives the home his file names.

## Gate 2, row by row

| Row | Demand | Design | Result |
|---|---|---|---|
| 1 | "Only his request starts a world in OFF" | D section 7 covers each timer, `retry` and Prism's button | met |
| 2 | "Two doors" | OFF at both; "Door 2 takes no sample" | met for OFF; memory part redefined |
| 3 | "survives … in the same kind" | style, or decision bound to the login | met, stricter |
| 4 | "all or nothing" | stop, then write; request, then write | crash points met; finding 1 breaks it |
| 5 | "one record … `screens` shows it" | `disposition`; only `status` shows it | met except `screens` |
| 6 | "fails closed", never stored | `admit()`, own fresh sample | met |
| 7 | latch holds, latches named | D section 8 | met |
| 8 | "needs nothing of Minecraft's" | pins behind the doors | met |

## The seven departures

None breaks packages 7, 3V, 9 or 12.

1. **The name `home`:** good. Correct H:1266.
2. **One writer:** good, apart from finding 3. Correct H:440-441.
3. **The wait sits under Minecraft:** H:1599 already says so. Only H:859-862 disagree; fix those.
4. **`screens` later:** fine. Move H:1845's sentence to package 7.
5. **No sample at door 2:** good; he would see only a failed launch. Correct H:560 and H:1426.
6. **Bound to the login:** a plain fix. Correct H:1836.
7. **Defect 3:** real (**checked**, ran: "Nothing to stop", then door 2 says yes).

Also: size M to L at H:1189.

## The smallest thing

- **Keep:** the switch file (one existence check), the waiting start (one reason in an existing record), and the pins behind the doors (row 8). Dropping any fails the gate.
- **Keep `rest()`,** but the case is overstated: the tails already share one order (block, latch, decision; :1951-1964, :4091-4112, :4199-4213, **checked**). It is tidying, not a fix.
- **Folder lock:** move to package 7; G2 loses nothing. It is needed there, not at 12 (H:484), because a lost `home` starts the world.
- **Steps:** the order is good, but the sizes clash with "one fresh agent each": M means two or three steps (H:1179). Split step 1: the sweep first, showing today's defects, then W1 to W3.
- **Shipping:** steps 1 to 3 can ship alone, but only step 1 repairs defects 1, 2 and 4. Don't hold a release for 2 and 3. Step 3 makes an unreadable pin file a lasting latch (:3217-3224) that needs `retry` even after a good update: `known limit`.

## What he sees

1. **Normal home while the world runs:** clear, except finding 1. Super does nothing while it closes, so package 7 needs a "saving" notice. Until then Prism may stay.
2. **World with memory full:** he is told. If he logs out while waiting, the next login starts it without a memory test; say so.
3. **Quit, then a new login:** the world starts, as intended.
4. **Supervisor dies in a normal home:** the native home is adopted (:2738-2752), with a short gap in opening apps. Nothing to tell.
5. **Previous release:** the world starts and nobody warns him. `known limit`; add one line to `docs/EMERGENCY.md` with package 7.

After T645's fix, the `quit` window should say the logout did not finish.

## Open questions

I agree with all seven recommendations, except that for question 7 step 1 alone is enough. None needs the owner now. Question 2 is settled by H:1599 and question 3 by row 1; tell him both with package 7. Questions 1, 4, 5, 6 and 7 are the lead's.

## Tried and could not break

- `world on` cut after each write.
- Old deadlines under a normal style.
- Package 12's OFF (`quit`) after a failed settings read.
- An open record read by the previous release.

All by reading.

**Wider problem:** yes. His choice is stored as a property of the operation (its kind), so whatever changes the operation loses the choice; store the choice itself.



# Round 2, the cross-check

Bare `:n` is `os/config/usr/libexec/aresos-desktop`. "Ran" means driven with the fake runner today; what the proposal would do is by reading.

## 1. The others' `blocks`

| Finding | Judgement |
|---|---|
| crash 1 (Java runs, OFF committed) | **Known limit.** `pidfd_open` must fail on a live JVM (:4533-4537) after a confirmed save. Prove exit by PID and ticks. |
| crash 2 (stale shutdown block) | **Known limit** alone (needs three faults). The fix only deletes a rule, so take it. A start during a real shutdown is already refused by the guard (:2080, :4609-4612). |
| crash 3 (late exit after `stop`) | **Known limit** alone; closed for free. |
| crash 4, records 4 (another login's ending) | **Confirmed.** His laptop keeps the folder for 10 s, and evidence 2 reaches it by a plain boot. Missing labwc identity: known limit. |
| crash 5 (`forget-hub`) | **Known limit.** The start it makes is the one he was about to ask for. |
| records 1 (power-loss pairs) | **Refuted as a blocker.** A power loss ends the login, so `waits` is void and needs no fsync. Settings before close is already the order. |
| records 2 (SIGTERM recorded, not sent) | **Known limit.** It ends at `stuck`; a second `stop` runs normally (ran). |
| records 3 (settings writer) | **Known limit**, and package 7's. One sentence for G2: on any write error keep `waits`. That also deletes the design's "remove it again". |
| records 6 (missing routes) | **Fix in the text.** None starts a world under Picture. |

**My own:**
- Finding 1 stays, and the proposal closes it. Finding 2 is absorbed.
- I change "`rest()` is only tidying": the endings must pass through it, so it belongs in the first step.

## 2. The proposal

**a. It closes** my 1 and 2; evidence 1, 2, 4 and 5; crash 2 to 5; records 4.

**It leaves open:**
- evidence 3: a full disk must not stop a logout, and the proposal's "alone when nothing runs" write has the same hole;
- evidence 6 and 7 (text).

**As written it breaks four things on today's image:**

1. *Prism's own button.* He quits (`closed`), presses Launch in Prism, and the game crashes. Today it restarts (ran), because `jvm_start` clears the decision (:2473). With `closed` left standing he gets "Minecraft was closed. Nothing is wrong."
2. *First setup.* He closes Minecraft before a home exists. Today he sees `setup_closed` (ran, :2679). With the choice above the waiting window he sees `quit`.
3. *A `restart` that overruns.* He is told "Minecraft is not started again" (ran). Minutes later Java ends, no choice exists, and the world starts.
4. *A shutdown writes nothing.* If the supervisor is replaced and systemd then says "running", the world restarts. A waiting start also survives, against gate 2 row 5.

**b. Smaller, yes.** The exceptions of W1 and W2, W4, the kind `off` and the overrun conversion all go. It can be smaller still, and this form closes all four:

- **Opening any stop record writes `closed`,** whatever its kind, `world off` included. With nothing running, all but `restart` write it alone; a failed write is logged and the stop goes on.
- **A quit in the game writes `closed`** for the launch's own login.
- **Every accepted start removes it:** his request, the sampler's admission, or an accepted `jvm_start`. So does a called-off stop.
- **Order in `rest()`:** ending, style, latch, waiting window, choice, restart deadline. A start he asks for, waiting or not, clears the window.

**Unnecessary:**
- "Writes back what stood before": with a game running, nothing stood.
- The `forget-hub` clause.
- Waiting for the lock before writing the style: Java's proven exit is enough, and no "not changed" reply is left to contradict.
- A timer for the block: ask systemd again when he asks for a start.

One guard: the supervisor that ran the shutdown's stop keeps STOPPING unless systemd clearly says "not stopping". Otherwise one slow answer flashes the desktop before power-off.

**c. Yes, with a price.** `jvm_start` carries no launch id (:2435-2475), so the mark must be "refuse the next one, once". If that launch never comes, his next click on Launch fails once. Leave it out of step 1: the harm is typing `stop` twice. It is a known limit until package 7.

**d. First:** the sweep with evidence's additions. Then one step with `choice`, the login on launch, stop and unresolved end, `rest()` for every ending, and the block rule. `waits`, the style and the pins follow.

**What he would notice after that step:**
- In normal use, one thing: quit, log out, log in within 10 s, and the world starts.
- In faults: a window instead of black, and no world after a `stop`.

The update's health job must also accept RECOVERY with reason `quit`, which is today's OFF.

## 3. Verdict

**CORRECT**, with the proposal in the smaller form above.

**What everyone missed:** Prism's own Launch button is an act of his on today's image. A rule built on "only his acts" has to count it until package 7 closes that door.


