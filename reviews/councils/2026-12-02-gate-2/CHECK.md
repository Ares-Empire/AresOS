READY

None of the findings below blocks. Every style-related harm sits behind the test-image switch until package 7. The two steps that ship to the owner (sections 12.1 and 12.2) can be built from the note alone. Seven changes to the text are still needed, worst first.

## Findings

**1. A stop request after an overrun wipes out the overrun record.** Fix in the text.
- **Where:** section 6, "The close overruns". It covers only "A second `stop`".
- **Sequence:** he picks Picture and Minecraft takes more than 60 s to close. He sees `stuck` and "Your home changes when Minecraft has closed", and presses power off.
- **What happens:** the guard's `stop --reason shutdown` doesn't take the `overran()` shortcut. That shortcut is only in `end_session`, `:4041`. So `request_stop` replaces the open record with a fresh one (`:3760-3763`), and the style and the confirmed save are lost. The new stop asks for a save the closing game can't give, closes anyway and latches `unsaved` (`:3896-3899`, `:4150-4155`).
- **Result:** the next boot shows RECOVERY in Minecraft instead of OFF (`off`). He loses his pick and gets a false "unsaved".
- **With `logout`:** the request is called off and removes `closed`. Java's later exit 143 then counts as a crash and restarts the world (`:2690-2698`), breaking C6's promise.
- **Write instead:** "While an open record has a recorded SIGTERM, any stop request (`stop`, `restart`, `logout`, shutdown) continues that record. It keeps its style, its confirmed save and `closed`, asks for no new save and is never called off."

**2. A styled stop that is still pending has no named state and no lasting proof of exit.** Fix in the text.
- **Where:** section 5 step 6 ("an open stop still being finished … takes precedence"), row 13, and section 6, "A write fails".
- **Two readings of the screen:** today's `resume_stop` enters STOPPING (`:4243`). That would leave no search (`:2120`) and no native home (`:2712-2713`) after a replacement, a failed watch or a failed write. Section 6 says instead "Leave home and search available".
- **Proof of exit:** today's `conclude()` clears the PID and `save_runtime()` writes that before the lock is free (`:2635`, `:4175`). If a builder only defers the record's close, a successor can never prove "this PID and start ticks are gone".
- **Write instead:** "When no stop runs in this supervisor, a styled stop that is still pending gives *quit*, with home and search, and both doors shut. Keep the JVM's PID and ticks in the runtime file until the styled record closes, or write the proven exit into the open record."

**3. An unreadable settings file during a replay is read two ways.** Known limit, plus a fix in the text.
- **Where:** known limit 1 says "Effective Minecraft". Section 6 says "Keep the open styled stop until the write is durable … Keep both start doors shut".
- **Second gap:** `chosen()` returns the same shape for an unreadable file and for a file whose only entry is unknown (`aresos-settings:42-68`).
- **Write instead:** "Unreadable means a whole-file failure (`aresos-settings:45-59`). One ignored entry doesn't count. A replay that meets an unreadable file closes the stop without its style, logs it, and leaves *quit*. The next login follows Minecraft (known limit 1)."

**4. Step 2 and the existing tests.** Fix in the text.
- **Where:** section 12, "Keep the supervisor suite passing at each step".
- **Problem:** the council's prototype failed four existing tests (`evidence.md`, round 2). Two of them pin STOPPING on an unclear shutdown, one fake has no `system_stopping`, and one writes a logout record by hand without `closed`.
- **Two readings:** bend the fix so those tests pass, or change the tests.
- **Write instead:** "Tests that pin a behaviour this note removes change in the same commit, and the report names each one."

**5. "Skip the write if the choice was already durable"** (section 6, On step 2). Fix in the text.
- **Problem:** "the choice" can mean `waits` or `home`.
- **Write instead:** "Skip the write if a readable settings file already names `minecraft`."

**6. `restart` in OFF (`waits`) isn't specified.** Fix in the text.
- **Where:** section 7 makes only `retry` act as "Start anyway". HOME-OUTSIDE section 12 (`docs/design/HOME-OUTSIDE.md:1431`) keeps today's starts unchanged.
- **Write instead:** "In `waits`, `retry` and `restart` both act as 'Start anyway'."

**7. Row 11, "Remove any block".** Fix in the text.
- **Problem:** this conflicts with the evidence rule for a shutdown block.
- **Write instead:** "Remove this login's logout block. Judge a shutdown block as in rule 1."

## 1. The verdict, point by point

- **C1 to C8:** every point is in the note and correct.
  - C1's nine rows are in section 5's table.
  - C2 is in section 4 (equality, null included; take the key once).
  - C3 is the `rest()` table and step 6.
  - C4 is the Off table and its bullets, with no kind `off`.
  - C5 is the "replacement checks" paragraph and rows 10–12 and 17.
  - C6 is in section 6.
  - C7 is in sections 4 and 6 and row 26.
  - C8 is step 5's order, section 7's missing routes, the power-loss pairs, the health check run as the session user, and the 10 s login timing.
- **Known limits:** the five accepted limits are section 13's limits 5–9 and 10.
- **Tests and order:** the sweep's six additions are in section 11. The order is section 12.
- **HOME-OUTSIDE:** it is corrected in place at lines 441, 484, 560, 860, 1189, 1266, 1426, 1836 and 1845. The package 7 escape and the `docs/EMERGENCY.md` line are in sections 10 and 14.

## 2. The note against itself

I traced each of these through sections 4 to 8. Apart from the gaps in findings 1–3, every place gives the same answer:
- `stop`, `restart`, `logout` and shutdown, cut before the record, after it, after SIGTERM, after Java's exit and after the close (rows 5, 6, 8, 10–12, 17).
- A shutdown that joins a styled stop (row 27).
- A restart overrun (row 29).
- A quit or a crash with no supervisor running (rows 7 and 28).
- `world on` that waits, is admitted and then crashes (row 23 and section 8).
- A new login in a kept runtime folder (rows 24 and 28).
- A late exit after a newer stop (row 9).
- First setup closed by him (rule 4).
- A failed settings write: the same answers, except for the state in finding 2.

## 3. The gate

All eight rows are met. Row 4's departures (an unsaved latch, a pick still to finish) are declared in section 14.

## 4. The builder

A fresh agent could build steps 1 and 2 from the note alone. The sentences two builders would read differently are in findings 4 and 7. "Only if no newer start or stop superseded it" can be built as "this login already has a choice", because `retry` clears `unresolved` (`:1254`).

## 5. The citations

I checked about 60, including all of these that carry the most weight:
- `:1191-1205`, `:1211-1241`, `:1866-1909`, `:1913-1964`, `:1974-2037`, `:2067-2108`, `:2120`, `:2417-2475`, `:2545-2575`, `:2618-2708`, `:2712-2713`
- `:2991-3034`, `:3096-3166`, `:3239-3272`, `:3646-3689`, `:3715-3792`, `:3891-3920`, `:3942-3996`, `:4000-4038`, `:4072-4112`, `:4144-4156`, `:4182-4243`
- `:4527-4545`, `:4595-4607`, `:4659-4662`, `:4912-4954`, `:5018-5058`, `:5275-5286`, `:5320-5335`, `:5380-5391`, `:5442-5446`, `:239-242`, `:296-309`, `:377`, `:491-519`, `:632`, `:1140`, `:1467-1468`, `:1486-1489`, `:1525-1528`
- `aresos-desktop-java:109-131,229-250,258-271,291`
- `aresos-settings:42-76,79-96,110-117`
- `aresos-shell:518-520`, `aresos-indicator:402`
- `os/ci/overlay/checks.py:263-272`
- `os/tests/test_aresos_guardian.py:33-48,589-596,987-1000`, `os/tests/test_aresos_desktop.py:148,336-361`
- `reviews/331-release-29/PROGRESS.md:1695`

None is wrong.

## What I checked and found right

- The four defects of section 2 match the code paths they cite.
- Writing `closed` before the block fixes T645 and defects 2 and 4. The R29 round trip holds: R29's `save` drops `choice` and keeps unknown keys inside `stop`.
- `waits` is used up once, and a crash after admission restarts without a second memory test.
- Door 2 refuses before the pins and the guard. A boot in Picture is pin-free.
- The overrun's answers hold, including `retry` in `stuck`.
