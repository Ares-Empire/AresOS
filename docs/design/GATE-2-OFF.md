# Gate 2: OFF holds, and one rule for a new supervisor

**Status.** Design for brief 372, step G2 of HOME-OUTSIDE (sections 10 and 13), and T645. The council decided the
rule on 2026-12-02. It is built (372a to 372g) and tried with a fake game, in tests and
in the VM. It stays behind the switch file until package 7.

**How to read the references.** A bare `:1951` is a line of `os/config/usr/libexec/aresos-desktop` at
`6042e67e`. Other program names are relative to the same folder. "Today" means that checkout. Section 2's four
runs used the tests' fake runner. The laptop's login timing comes from the OS lead's check in the council verdict.

## 1. In short

- **OFF has three reasons.** His home is another style (`off`), he closed the world for this login (`quit`),
  or he asked for the world and it waits for memory (`waits`).
- **Two files hold the answer.** His settings name his home. In `desktop.json`, `choice` says what he asked
  for in this login. The same file can also keep a fault, a window that needs him or a time to restart.
- **A new supervisor adopts the game or waits for its wrapper.** If the game ended, it accounts for the end and
  finishes any open stop. Then one function, `rest()`, decides what he sees and whether a start is due.
- **A stop records his choice before it acts.** If he picked Picture, the stop also carries the style until the
  save is confirmed, Java has exited and the game lock is free. The supervisor can finish that pick after a crash.
- **G2 uses a switch on the private Picture VM boots.** Package 7 puts the styles in his hands. The fixes for an interrupted
  stop or logout and a quick new login can ship on their own.

## 2. Today, from the code

| Fact | Where | What it does |
|---|---|---|
| A window or restart deadline | `disposition`, written with the instance (`:1876-1891`) | `restore()` arms the deadline or opens the window for that instance (`:1893-1909`). |
| A fault that needs attention | `latched`, `reason` and `detail` (`:1866-1874`) | A start shows RECOVERY (`:1957-1959`). |
| A login that is ending | Admission block with instance, labwc and kind (`:3660-3689`) | At rest it gives STOPPING (`session`, `:1951-1956`). No window, native home or search (`:1722-1729`, `:2712-2713`, `:2120`). |
| Nothing kept | End of `start()` (`:1960-1964`) | `begin()` starts the world if its checks pass. |
| The Minecraft pins | `supervise()` reads them before making the loop (`:5275-5286`) | Without them it opens a failure window and exits before it can start the helper or the home. |

Four runs show what the owner can lose:

1. **T645.** Logout closed the game. The supervisor died before it asked labwc to exit. Its replacement took the
   block as proof of logout. After 600 s there was still no window, native home, search or signal to labwc. The
   same happened without a game. The black cover itself dies with its parent. The session underneath is unusable
   (`:3942-3968`, `:1951-1956`, `:4659-4662`; `reviews/331-release-29/PROGRESS.md:1695`).
2. **A stop was undone.** Java ended. The record closed with the accounting. The supervisor died before it saw
   the lock free and wrote `quit`. Its replacement started Prism (`:4155-4156`, `:3917-3920`, `:4112`, `:1964`).
3. **Prism was still loading.** A stop found no accepted JVM and a free lock. He heard "Nothing to stop", then
   the wrapper was admitted. The quit window is no latch (`:3748-3756`, `:1467-1468`, `:2435-2441`).
4. **His quit held into the next login.** A new labwc in a kept runtime folder used the same instance and got
   the quit window. A fresh folder started the world (`:1913-1918`, `:1893-1907`, `:2681`). On the owner's
   laptop linger is off and logind waits 10 s. A quick logout and login can keep that folder.

## 3. The kinds of OFF

A login here is one labwc. A supervisor can die several times in one login.

| Kind | What it means to him | The record | How long it lives |
|---|---|---|---|
| OFF (`off`) | Picture is his home. No world starts. | `home = picture` in his settings | Across supervisors, logins, reboots and updates that know the style. |
| OFF (`quit`) | His home is the Minecraft world. It is closed for now. | This login's `choice = closed` | Until he starts it or the login ends. |
| OFF (`waits`) | He picked the Minecraft world while memory was full. | `home = minecraft` and this login's `choice = waits` | Until admission, cancellation or the end of the login (section 8). |
| OFF (`asleep`) | A sleeping world was closed. | Package 9 decides its record. | Outside G2. |

Without the switch, *quit* in this note means today's RECOVERY (`quit`) window. With the switch it means OFF
(`quit`). Neither needs a kept quit window as well as a choice. STOPPING (`session`) means the session is ending.

## 4. The records

Each login-bound record has a `login` field. It holds `instance` and `labwc` (PID and start ticks, or null).
The `what` field of `choice` is either `closed` or `waits`. Take the key once from the supervisor's own session,
using the identity checks for the labwc watch (`:3646-3658`, `:4000-4018`, `:4562-4582`). Keep it even if labwc
later exits. Compare the whole key for equality. A null labwc matches only null in the same instance. A record
with no login key at all belongs to no current login. Never give it the reader's key.

| Record | What matters here | Who writes it, and how | Absent | Old, torn or unknown |
|---|---|---|---|---|
| `settings.json` | `home` is `minecraft` or `picture`. | The supervisor uses the settings writer for a world switch. Every writer holds the settings directory flock from its read through rename and directory fsync. Home writes also sync writable ancestors. Picking Picture stores a missing `picture = black` with the style (380a). | No file or no value means `minecraft` until package 12. | An unknown value uses the default. An unreadable file means Minecraft for all readers. A replay leaves its bytes alone (`aresos-settings:42-76` gives the read result). |
| `desktop.json` | Schema 1. Optional top-level `choice` holds the login key and one value, `closed` or `waits`. | The supervisor. Write it with the act that made it (section 5). A durable write fsyncs the file and its folder (`:491-519`, `:1233-1241`). | No choice. | An unknown choice or another key gives no choice. A whole state file that cannot be read or has another schema latches `state` (`:1211-1222`). |
| In the same file | `disposition` keeps a window with no deadline, or a restart deadline, each with its login. `unresolved` keeps the ended launch's login with its facts. | The supervisor keeps these with the accounting (`:1191-1200`, `:1876-1888`, `:2661-2667`). | No window, deadline or late facts. | Another login's end can change the counts and leave a latch. It supplies no choice, window or deadline for this login. |
| In the same file | `stop` keeps its own login, launch, kind, save, phase and outcome. Optional `style` names his normal home. | The supervisor opens and updates it durably (`:1201-1205`, `:3629-3638`). The kind is `stop`, `restart`, `logout` or `shutdown`. | No stop to finish. | Settle an open stop, including its style, even across a reboot. A closed record is history. |
| `desktop-runtime.json` | Instance, view token, launch, hand-off, JVM PID and ticks (`:1697-1707`). Store the launch's own login at creation and carry it through adoption. | The supervisor, by rename. | New instance. | Unreadable reads as empty (`:1966-1972`). A reboot drops it. |
| `desktop-stopping.json` | Runtime admission block, with instance, labwc and kind. | The supervisor (`:3677-3689`). | No block. | Ignore unreadable or foreign blocks (`:3665-3675`). Section 5 judges one from this login. |
| `desktop-exit.json` | The wrapper's facts for one launch. Match launch and known JVM identity, then use the login on that launch or its unresolved end. | The wrapper, durably (`aresos-desktop-java:109-131,258-271`). | No facts. | Ignore a mismatch (`:2545-2559`). A late report follows the same rule. |
| `desktop-guard.json` | What the shutdown guard saw when it had no usable answer. | The guard, durably (`:5442-5446`). | Nothing to apply. | Unreadable counts as no answer. Check the matching stop for its save (`:3239-3259`). |
| `desktop.lock` | Lock held by the wrapper and inherited by Java. | The wrapper (`aresos-desktop-java:231-236,291`). | Test the lock. | A failed check means unknown (`:5380-5391`). |
| `/usr/share/aresos/desktop-world-switch` | Enables the G2 switch. | The CI overlay's credential-gated service on each boot of VM pass 3. | No style read, OFF or `world` operation. | Package 7 removes the check. |
| In memory only | Pressure reading and time, "Start anyway", armed timers. | The supervisor. | No sample to admit on. | A kept deadline has to pass through the rule again. |

**Image changes.** Updates and returns take effect at reboot (`docs/EMERGENCY.md:28-31`). Runtime files and login
choices expire. There is no conversion between a live RECOVERY (`quit`) and OFF (`quit`).

| Direction | Record | Read as |
|---|---|---|
| Release 29 (R29) to G2 | State without `choice` or login keys | Account old stops and late ends. Keep latches. Ignore old windows and deadlines. With no style, follow the Minecraft login policy. |
| G2 to R29 | `choice` and nested login keys | R29 reads schema 1 and ignores the new fields. Its next state write drops `choice`. Its window and deadline reader still checks the instance (`:1223-1241`, `:1893-1909`). |
| G2 to R29 | Open or closed stop with a style | R29 ignores the style. It closes an open stop whose game is gone and latches `unsaved` for an unconfirmed save (`:4182-4197`, `:4150-4156`). |
| G2 to R29 | `home = picture` | R29 follows the Minecraft boot policy, including any latch. Its settings command drops the unknown name on its next write (`aresos-settings:61-68,110-115`). |
| Back to G2 | Both files after R29 has read and saved | Picture holds if the setting survived and the switch is on. Otherwise follow the Minecraft policy. A stop R29 already closed cannot replay Picture. |

The ten frozen keys in `os/tests/test_aresos_guardian.py:33-48` describe R28. R29 also knows `stop` and
`first_home` (`:1228-1241`). Keep the schema number and test both directions of the trip.

## 5. One rule for a new supervisor

### The rule

1. **Identify the login.** Load the state, runtime instance and view token (`:1630`, `:1913-1928`). Get the
   login key. Keep the key of any launch found in the runtime file.
2. **Read the style** if the image has the switch. Otherwise use the Minecraft policy.
3. **Look for the game.** Adopt the same live PID and start ticks (`:1974-1990`). If the watch fails, establish
   what happened to that JVM. An error opening a pidfd or reading the ticks cannot prove an exit (`:4527-4545`).
4. **Start the helper, watch labwc and bring up the native home** (`:1930-1936`). With an adopted game, resume
   its stop if it has one. Judge a shutdown from current evidence before resuming it. Defer the guard's fallback
   while the game or its wrapper could still write. An adopted game keeps running in Picture (row 26).
5. **Settle the records in this order.** During these steps no intermediate result may start Prism or arm a timer.
   - Account for the ended launch once. If an accepted wrapper still has time to report, keep the hand-off and
     its open stop. Today `account_for_start()` waits when there are no facts and the lock is not free (`:2008-2022`).
   - Finish the open stop for that launch, or the stale stop if no launch remains. Accounting can already have
     found it (`:2641-2644`). A confirmed style waits for proof of exit and a free lock. Write it durably, update
     the supervisor's copy of the style, then close the record. A second pass must get the same answer. So keep the
   JVM's PID and start ticks in the runtime file until that record closes, or write the proven exit into the record.
   Today the accounting clears both before the lock is free (`:2635`, `:4175`).
   - Apply the guard's record against the settled save. Keep it if its latch could not be saved (`:3253-3272`).
   - Match any late facts to their launch and login. Correct the accounting once (`:2024-2037`, `:2561-2575`).
   - Remove this login's logout block. For a shutdown check the open stop and the block together. Positive evidence
     is the watched labwc's exit, a session-end signal received here, or systemd saying `stopping` (`:4020-4038`,
     `:4595-4607`). A stale block, missing identity or timeout alone proves nothing. Check before a default start
     even if death came before the block was published.
   - A normal style voids this login's waiting window, choice and restart deadline. Disarm their timers. Keep the
     latch and any accounting still to do. Cleanup uses the settled style, including a style just replayed.
6. **Show the result.** An adopted game, an open stop still being finished, or a hand-off still waiting takes
   precedence. Otherwise use `rest()`. Every ending, including a late explanation, returns through this rule.
   While a styled stop's record is open, both doors stay shut, also when Picture is already visible after the rename.
   Once Java's exit is proven and no stop runs in this supervisor, show STOPPING only on evidence that the session is
   ending, RECOVERY for a latch, and otherwise *quit* with the home and the search. STOPPING would hide both (`:2120`,
   `:2712-2713`). Keep the proof of the exit until the record closes.

| # | First fact that holds in `rest()` | State |
|---|---|---|
| 1 | Positive evidence that the session is ending | STOPPING (`session`). |
| 2 | A normal style | OFF (`off`). Keep any latch for when he selects the world. |
| 3 | A latch | RECOVERY with its reason. |
| 4 | A kept window of this login that waits for him | Open that setup, sign-in or recovery window. |
| 5 | This login's choice | `closed` gives *quit*. `waits` gives OFF (`waits`) and arms the sampler. |
| 6 | This login's restart deadline | Restore the delay, bounded as at `:1899-1903`. |
| 7 | None of these | A start is owed. Enter door 1. |

**A replacement checks for shutdown itself.** The supervisor that ran the shutdown keeps STOPPING unless systemd
clearly says the system is not stopping. A session-end signal or a known labwc exit still ends the session. A
replacement needs positive evidence of its own. A clear negative removes the block. On a timeout it has no force
and serves only as a reminder to check on `retry` and `world on`. In either case finish an adopted shutdown as a plain stop.
If it still needs a save, the plain stop can fail that check and leave the game running. After a confirmed close
`rest()` usually gives *quit*. A promised Picture or a latch still counts. The same supervisor checks an empty
shutdown from switched OFF in the background. On `retry`
or `world on`, `stopping` ends admission, a clear negative permits it, and another timeout leaves the home usable and
the world closed. Tell him why the start could not be confirmed. Under Picture only `world on` asks, since `retry`
there tells him to pick the Minecraft world.

### The structural change, and its cost

Keep `choice` separate from `disposition`. Replace the separate decisions at startup, stop completion, stale-stop
settlement and the tails of launch accounting (`:1951-1964`, `:4091-4112`, `:4199-4213`, `:2661-2708`).
Change these paths together in step 2. A successor must see the choice even if the writer dies at the next line.

| Event | Write in `desktop.json` |
|---|---|
| Open any stop, including a restart or shutdown | Write the open record and `closed` for its login together, durably, before publishing a block or asking for a save. A style pick is a plain stop with `style`. |
| An accepted stop request finds no Java or hand-off and a proven free lock | Except for `restart`, write `closed` durably on its own before answering or publishing a block. Keep a window that still needs him. If the write fails, log it, report what could not be kept and carry on with the stop or logout. An empty restart accepts or continues the requested start. |
| Call off a stop while the game runs on | Close the record and remove its choice in the same write. Its style is not applied. Leave any newer login's choice alone. |
| Own quit, including a matching late exit 0 | Write `closed` with the accounting for the launch's login only if no newer start or stop superseded it. During first setup keep `setup_closed` instead. |
| Accept a start he asked for, a waiting start the sampler admits, or a `jvm_start` | Consume its choice and clear the old window and deadline before launching or replying yes. Includes his click in Prism on images where that door is open. |
| Request a start that must wait | Stage `waits` durably before writing the Minecraft style. Clear the superseded window and deadline. Section 6 gives each cut. |
| `retry` while the Java already asked to close still runs | Clear the recovery window only. Keep the stop, its style and `closed`. |
| A plain stop or a logout joins a restart | Drop the restart durably, keep `closed` and tell both callers the world will not be started again. |

A crash count, latch, deadline, guard record or call to `begin()` alone never sets or clears `choice`. Bind windows
and deadlines to their login and clear them on starting (`:2077-2079` clears the disposition today). A late end
may correct a count or lift its own unexplained-end latch. Once he has asked for a start or stop since that launch,
its outstanding report is for accounting only. Preserve that fact with the newer act across supervisor death.
An old login can leave a fault or finish a promised style. It never writes a choice, window or deadline for this one.

### Every old state, crossed with every crash point

“Rule” in the table means a row of `rest()` above. Assume the same login, Minecraft style, no latch and no
evidence of teardown unless the row says otherwise.

| # | The dead supervisor was | Left behind | The new supervisor | Today |
|---|---|---|---|---|
| 1 | At the first start or in door 1's checks | No live game or choice | Rule 7. Finish the owed start. | Begins (`:1964`). |
| 2 | Loading Prism in STARTING or SETUP | Launch not yet accepted | Rule 7 if still owed. If he has since closed it, rule 5. The wrapper lock guards the hand-off. | Can launch through an existing Prism (`:1124-1126`, `:2098-2107`). |
| 3 | In the hand-off | Accepted, no PID, lock held, no exit facts | Wait for the wrapper. Settle its report or hand-off timeout before resting. | Waits (`:2014-2022`, `:3007-3015`). |
| 4 | IN_WORLD, STARTING with Java, or a `slow_start`, `unready`, `helper` or save-failure window over a game | Same JVM alive | Adopt. Recover SETUP or STARTING until ready, or show the latch. Resume any open stop. | `:1937-1945`. |
| 5 | In a stop, restart or logout before SIGTERM was recorded | Live Java, cancellable open record, possibly a style | Call it off. Close and remove its choice together. Game runs on, file stays as it was. Remove a logout block. | Calls off (`:4225-4231`). |
| 6 | Closing Java, including a stuck stop | SIGTERM recorded, Java still there | Resume on the remaining 60 s budget. An interrupted restart or logout finishes as a stop. Keep the style. | `:4232-4243`. |
| 7 | Away when the game ended | Exit facts or no report | Account once. Own quit gives rule 5, first setup rule 4. Crash gives rule 6 or a latch. Kill or unexplained end latches. In Picture, rule 2 hides the outcome. | `:2618-2628`, `:2661-2699`. |
| 8 | Ending a stop, before or after its accounting | Open or closed record, `closed` already on disk | Settle once. A confirmed stop gives rule 5, an unconfirmed end rule 3. A restart is owed only after its new start was accepted. | Can begin in the gap between `:4155` and `:4112` (defect 2). |
| 9 | Explaining a late exit after a newer stop | Unresolved end plus this login's `closed` | Match and account the quit or crash. Rule 5 once its latch lifts, even for an earlier login's exit. Never rearm a start over the newer stop. | Can restart or call `new_session()` (`:2573-2575`, `:2690-2708`). |
| 10 | Logging out after closing the game, before asking labwc | Logout block, closed choice | Remove block. Rule 5. Home, search and *quit* return. He can ask to log out again. | STOPPING for good (defect 1). |
| 11 | Logging out with nothing running | `closed` written before block, even from a due restart or a wait | Remove this login's logout block. Judge a shutdown's block as in rule 1. Rule 3, rule 4 or rule 5. Never revive the cancelled wait. | Publishes block first (`:3744-3756`). |
| 12 | Logging out after asking labwc | Labwc signalled but still alive | Remove block. Rule 5 until labwc exits, then teardown. | Waits for exit (`:3962-3974`, `:4938-4943`). |
| 13 | Closing a saved game for Picture | Open styled stop, Java gone or watch failed | Prove exit and lock release, write Picture, close. Rule 2. While either proof is missing the style stays pending. | A failed watch can fall into accounting (`:1986-1988`, `:1992-2006`). |
| 14 | Between the style write and record close | Picture and its open, confirmed stop | Finish the same pick durably, close once. Rule 2. | New. |
| 15 | Saving for Picture when Java died | Open styled stop, no confirmed save | Close as unsaved, keep Minecraft, rule 3. If the save merely failed and Java still runs, call off the plain stop. | `:3891-3899`, `:4150-4156`. |
| 16 | Turning the world on | Settings and choice at any cut | Section 6. Rule 2, rule 3, rule 5 or the accepted start. | New. |
| 17 | Finishing a shutdown, or adopting its open stop | Shutdown block or kind, no proof the login will end | Downgrade the resumed shutdown to a plain stop. After a confirmed close rule 5. With positive evidence rule 1. Never select STOPPING from the old kind alone. | Kind or block suffices (`:4095-4098`, `:4235`). |
| 18 | In RECOVERY with a latch | Durable latch | Rule 3 in Minecraft, rule 2 in a normal style. | `:1957-1959`. |
| 19 | SETUP (`setup_closed`, `setup_cancelled`, `setup_crashed`), AUTH_REQUIRED or RECOVERY (`prism_failed`) | This login's kept window, possibly `closed` too | Rule 4. An empty stop in the sign-in window keeps the instructions. | `:1905-1908`, `:2431`, `:2679`, `:2696`, `:3056-3060`. |
| 20 | Showing `guard`, `locked`, `lock_unknown` or `setup_unfinished` before launch | No kept window | Rule 7 retries the check if still owed. | `:2077-2092`, `:3217-3236`. |
| 21 | Waiting in STARTING (`restarting`) | This login's deadline | Rule 6 only if nothing higher holds. Under Picture drop it. | Delay capped at 20 s (`:239-242`, `:305`, `:1900`). |
| 22 | In OFF (`off`) | Normal style | Rule 2, also with a dormant latch. | New. |
| 23 | In OFF (`quit`) or OFF (`waits`) | This login's choice | Rule 5. Only the wait samples for admission. Once admitted, a later crash follows the crash rule. | New. |
| 24 | Replaced at reboot or a quick new login with the runtime folder kept | Old choice, window, deadline or block | Ignore them. Rule 7 in Minecraft, rule 2 in Picture, subject to surviving latches. | Instance alone can keep yesterday's quit (defect 4). |
| 25 | Ending with labwc gone | Evidence from this session | Rule 1. Stop what was adopted and exit. | `:4912-4915`, `:4938-4943`. |
| 26 | Running a game while his file names Picture | Live JVM and normal style | Adopt it and leave his file alone. When the game ends, rule 2 gives him Picture. | Adoption at `:1929-1945` has no style read. |
| 27 | In a shutdown that joined `world off` | Kind now shutdown, same launch and requested style | Confirmed save, proven exit, free lock: write Picture before close. Rule 1 during teardown, rule 2 next boot. Unconfirmed save leaves Minecraft and a latch. | A join changes kind (`:3783-3792`). |
| 28 | Gone when a new labwc takes over a kept folder | Open stop or unaccounted exit of the old login | Finish that stop and any confirmed style. Account that end once. Only its latch can hold up this login's Minecraft start. Never stamp yesterday's quit or crash with today's key. | Matches instance alone (`:2655-2659`, `:4201-4207`). |
| 29 | At a restart's overrun | Open stop, `closed`, restart dropped | Show `stuck` while Java remains. A retry there clears the window. After Java ends, rule 5. "Not started again" holds. | Overrun and reply at `:4072-4078`, `:4101-4107`, `:1486-1489`. |
| 30 | In a restart joined by a stop or a logout | One stop, no restart due, `closed` | Finish that stop. Rule 5 after a confirmed close. Both answers say the restart was dropped. | The join leaves the restart in place (`:3727-3732`, `:4105-4107`). |

A live game and a hand-off get their own checks before any default start. The restart timer is armed only by rule 6.
Section 13 gives the limits when records are missing or two launches cannot be told apart.

## 6. Off and on: one writer, and the order (row 4)

The command is `aresos-desktop world off [--style picture]` or `aresos-desktop world on [--anyway]`. Both use
one socket operation, `world`. Validate the style in the supervisor. Use the settings module with the settings
file for this session. The indicator loads the module in process (`aresos-indicator:402`), and the settings
writer takes a file argument. Fsync the settings folder after rename and sync its writable ancestors every time.
An earlier ordinary write may have made the folders without syncing them.

With a prior exit outstanding, defer Picture until the wrapper's report or its ordinary timeout has been
accounted for. While waiting, Picture takes no lid block, sets no choice and changes no restart deadline.
A plain stop that joins still takes its block and can close the world for this login. Take the settings lock without waiting before staging a no-game pick.
On contention preserve the accounted quit, crash deadline or existing memory wait and ask him to pick again.

A fresh accepted pick in the supervisor first unlinks any keeper pick. A failed unlink refuses the request.
Once unlinked, continue even if its directory sync fails. A conflicting repeat of an open stop is refused
before unlink. Automatic replay still uses the matching keeper file.

The answer concerns the home pick. `saved` requires synced settings and no open styled stop. `pending`
means accepted work still has a retry, including replay or finishing the accounting. Tell him a power cut
can lose the choice and that `home` in `aresos-settings get` shows the current setting. `unchanged` is a
refusal before changing his choice or a cancelled save with the game still running. Give the reason.
When a write may already have taken effect and there is no retry, report that the change could not be
confirmed and ask him to pick again.

Only a test image with the switch accepts the operation. Refuse a competing switch while the session is ending
or a stop is in flight. This includes `world on` while a stop still owes Picture after an overrun. The settings
command sends the request to the supervisor. Section 10 gives the way out if the keeper has given up.

A fresh Picture pick asks the current watched home to confirm its search within two seconds. GTK must have
delivered the first catalogue to the search for that connection. The supervisor accepts the echo only while the
same watched process is running and the supervisor has sent it no termination signal. An observed exit, a termination
signal or a replacement ends the check with `unchanged`. A stop that proceeds takes precedence over the check.
A logout or shutdown refused before it starts leaves the check waiting. An accepted Picture stop replays without
another check.

**Off.** The style is a field on an ordinary stop. The stop takes the lid block and leaves his screen visible,
as a plain stop does today (`:3742-3743`, `:377`, `:1788-1793`).

| Step | A supervisor replaced here finds |
|---|---|
| 1. In one durable write open the stop with its login, launch and `style = picture`, and write `closed`. | Before the SIGTERM mark, a cancellable stop on an adopted game is called off. Close it and remove its choice together. The game runs on. |
| 2. Confirm the save. Record its result and the SIGTERM mark durably before sending SIGTERM. | An open stop to resume in its remaining time. Keep the requested style even if a shutdown joined. |
| 3. Prove this Java exited, then wait for a free lock. | A fired pidfd, or proof that this PID and start ticks are gone, establishes exit. After a reboot the old game is gone too. A watch error, unreadable process identity or lock still held does not finish this step. |
| 4. Require the stop to name a valid launch. Resolve the matching keeper pick once, or take the stop's style. After durably recording the save confirmation, write that choice and fsync the folder. The write and reply use the same choice. | An open stop still owns the pick. Repeat the durable settings step if needed. |
| 5. Finish accounting once and durably close the stop. Drop what the normal style voids. Answer the caller. | With Picture, OFF (`off`) or STOPPING while the session ends. With a keeper pick of Minecraft, follow the Minecraft policy for this login. |

"Confirmed" includes proof there was nothing to save, as at `:3858-3859`, `:3878-3889`, `:4144-4147`.
When nothing runs (no Java, no hand-off and a free lock), write `closed` alone, then write the style and answer.
This needs no stop record. Between writes his world is closed for this login. After the style write Picture holds
at the next login too. For a plain stop, say "Nothing to stop" only once an earlier wait or deadline can no longer
start a game. If he stopped a waiting start, tell him "The waiting start was cancelled." Section 13 gives the
exception while Prism loads on an image without the switch.

- **Save refused while the game lives.** Call off the plain stop. The game runs on, the choice is removed with
  the close, and he hears why his style was not changed. If Java died unsaved, or a real shutdown has to close
  it unsaved, keep the old style and latch `unsaved` (`:3891-3899`, `:4150-4156`).
- **Shutdown joins.** It changes the kind and can make the stop final, as at `:3783-3792`. Keep the style and
  original deadline. A confirmed stop still writes Picture, even if the next supervisor finishes it at boot.
- **The close overruns.** At 60 s stop waiting for the caller. Never kill Java. Keep the open, confirmed pick.
  Answer `pending` while the supervisor is waiting for Minecraft to close or let go of its files, including
  when the confirmation is only in memory or a later phase write failed.
  Finish steps 3 to 5 when exit and lock release are known, even without a stop caller.
- **A request after SIGTERM was recorded,** while that record is open. Within the 60 s it joins the same close for the
  remaining time. After them the close goes on being settled, and the request is answered without another wait. Either
  way the record keeps its style, its save result and its own login's `closed`. No new save is asked for, and it is
  never called off. Today a request after the 60 s replaces the record (`:3760-3763`) and would lose his pick and the save.
  - A `stop` or a `logout` drops a restart that is still owed. A `restart` adds no start.
  - A `logout` is told whether the logout happened. Only a logout that began as one and was not interrupted goes on to
    its usual checks. A shutdown follows section 5's rule for evidence.
  - A replacement finishes the close and never revives the restart or the logout. It never sends SIGTERM again by
    itself; a repeated `stop` may, to a Java it has verified.
  - With a confirmed save the style is applied after the exit and the free lock. Without one the old style stays and
    `unsaved` latches when the game ends.
- **A restart overruns, or a plain stop or a logout joins it.** Keep `closed` and drop the promised launch before answering
  "not started again". Only the successful, uninterrupted restart may accept its new start and remove `closed`.
  Clearing the stuck window while Java still runs changes neither the stop nor its answer.
- **A write fails.** Say what was saved, whether Java is closed, and which change could not be confirmed. Before
  rename the old style stands. After rename a new style may be visible even if the folder fsync failed. Keep the
  open styled stop until the write is durable. A failed confirmation or accounting write with an outstanding retry yields
  `pending`, including when the settings already hold the pick.
  Keep both start doors shut while the stop is unfinished. Leave home and search available. Once the game lock is free
  and exit is proven, replay a failed write every minute. A repeated explicit pick can try immediately if it matches
  the replay's choice. A conflicting repeat leaves the scheduled attempt in place.
- **The settings file cannot be read** when a replay wants to write the style. Tell a failure of the whole file
  (`aresos-settings:45-59`) from one ignored entry when reading it; today both come back in the same shape. The replay
  leaves the bytes alone, logs the failure, closes the stop without its style and goes on to `rest()`. If the file is
  still unreadable at the next login, Minecraft applies (known limit 1). Only an explicit pick may replace such a file.

**Off after power loss.** Read these pairs as (settings, stop in `desktop.json`). With working storage, a power
cut before the folder fsync can leave the old or new file, or no entry for a first write. Treat missing settings
as the default. Distinguish a saved style from a save confirmation still only in memory.

| Pair found on the next boot | What he gets |
|---|---|
| Minecraft, no styled stop or a called-off stop | Usual Minecraft login policy. The old login's `closed` expired. |
| Minecraft, open stop without a recorded confirmed save | Close it as unsaved. RECOVERY unless there is evidence of teardown. |
| Minecraft, open stop with a recorded confirmed save | Prove the old game is gone and the lock free. Replay Picture and close. OFF (`off`). |
| Either style, open styled stop without a valid launch ID | Account for the stop and keep the settings. |
| Picture, open confirmed stop or successfully closed styled stop | Finish any open record. OFF (`off`). A successful style close cannot reach disk ahead of the settings fsync. |
| Picture, unconfirmed stop from another operation | Account it, keep the unsaved latch under Picture. Rule 2 wins. |
| No-game switch, either style, no new stop | Picture gives OFF, Minecraft gives normal login policy. The style alone survives as his pick. |

**A later pick in the keeper’s terminal (380a).** For any open styled stop with a valid launch ID, the terminal
first saves the newer style and that launch ID in `desktop-keeper-pick.json` beside `desktop.json`, then writes
the settings. Once the keeper file is in place, the answer is `pending` while the stop is open,
including after a successful settings sync. If the keeper file's directory sync fails, leave settings alone.
A replacement that establishes a confirmed save, including proof that Java never ran during a failed
hand-off, uses the matching keeper pick even if the command died between writes. That pick carries the
owner’s explicit permission to replace unreadable settings. An unconfirmed stop still closes as unsaved.
The supervisor closes the stop durably before retiring its keeper file. Without a readable matching pick, the
table above applies.

At supervisor exit, remove the socket name before closing the listener. Once the name is free, a
successor can publish its own listener. The old supervisor has finished with the name.

**On.** Stage the request before changing what starts at login. If the world already runs, or its launch is
loading Prism or waiting for the wrapper, keep the same launch. Sync the supervisor's current stop state before
saving Minecraft. An earlier failed attempt may have left its open Picture record visible after rename.
A second ordinary `world on` during a memory wait
checks the stored pick and reports the wait without sampling. After a disk error or a shutdown that systemd has just ruled out it is a new try
and takes a reading.

| Step | A supervisor replaced here finds |
|---|---|
| 1. Write this login's `waits` durably. Retire the window and deadline this request supersedes. If staging fails, report it before changing the style. | With Picture still on disk, rule 2. With Minecraft already chosen (for example after *quit*), rule 5 waits. A latch takes precedence. |
| 2. Write `home = minecraft`, fsync file and folder, update the style in memory. If a readable file explicitly names `minecraft`, the rewrite may be skipped, but an unconfirmed file or folder fsync is completed before the start is admitted or success is reported. | Rule 5 waits for this supervisor's first fresh sample. With a latch, rule 3 shows its window. Turning on never calls the latch reset. |
| 3. With no latch, test admission now, or take his explicit "Start anyway". If admitted, consume the request on disk before entering door 1. | Before consumption, still waiting. After it, rule 7 owes the accepted start, or the new game or its hand-off is adopted. Door 1's checks still apply. |
| 4. No fresh, clear sample and no override | OFF (`waits`). Tell him "Memory is nearly full. The world starts when there is room." When the pressure can't be read, say that instead and name `world on --anyway`. Package 7 adds the toast. |

If the on-write fails, leave `waits` in place until another request or the login ends. Say which style can be
read and ask him to repeat the pick. A replacement that sees Picture drops the wait. One that sees Minecraft
and a wait must still admit the start. A replacement that sees the request consumed owes the start,
also when that write was never confirmed: only a power cut can undo it, and then the wait has expired with its login.
If consumption or the replacement's settings sync fails, withhold the start, report the uncertainty and check again
after a minute with a fresh memory sample.
A saved latch still needs his attention. An accepted start uses the cover
when no app is open and otherwise stays below the app in front, following `start_again()` (`:3983-3996`). With
no home yet, first setup follows `:2048-2054`.

**On after power loss.** These pairs are (settings, choice). The boot has a new login. No earlier choice can
apply, even when both writes reached disk.

| Pair found on the next boot | What he gets |
|---|---|
| Picture, no `waits` | OFF (`off`). |
| Picture, `waits` | OFF (`off`). The earlier request expired. |
| Minecraft, `waits` | Normal Minecraft login policy. The previous login's wait places no memory test on this boot. |
| Minecraft, no `waits` (including after consumption) | The same login policy. A surviving latch still opens its window. |

## 7. The two doors, and every timer (rows 1 and 2)

Door 1 is `begin()`. It alone calls `start_launch()`, which starts Prism (`:2067-2108`). Refuse a normal style
before the guard, pins or provisioning. From *quit* or a wait, a start must first have been accepted. Door 2 is
`on_jvm_start()` (`:2435-2459`). The managed instance sets the wrapper (`:632`). It takes the lock, asks the
supervisor and prints a refusal if there is no supervisor or the answer is no (`aresos-desktop-java:229-250`).
Door 2 reads the actual state and refuses **every** OFF reason before checking the pins or guard.

On entering OFF forget an unaccepted Prism launch in memory and in the runtime file. Its exit, grace timer and
cover can no longer change the state (`:2417-2431`, `:2995-3006`). Keep any unresolved *end* for late accounting.
For an accepted wrapper still in hand-off, settle that first (section 5, row 3).

| Route | In OFF (`off`) | In OFF (`quit`) and OFF (`waits`) | He is told |
|---|---|---|---|
| Login, or nothing kept (`:1964`) | Rule 2 | Rule 5 while this login's choice holds | Nothing. |
| Crash timer or kept deadline (`:1899-1903`, `:3002-3003`, `:3052-3054`) | Dropped | Choice outranks it. Never arm it here. | Nothing. |
| `world on`, or the waiting sampler | Only his request takes section 6's on path | His new request, or one admission for the existing wait | Starting, waiting, already running or the fault. |
| `retry` (`:3096-3135`), `restart` (`:3983-3996`) | Refuse before any reset or stop. In the home-recovery window, `retry` tries the home. | The home-recovery window's `retry` tries the home. Elsewhere these commands request a start. In `waits` they act as "Start anyway". Check shutdown evidence on retry. | The window offers `world on` to start Minecraft. Its `retry` remains a home-only command even if the request reaches the supervisor after the window has closed. |
| Stop's own timed step ending a restart (`:3030`, `:4105-4107`) | Door 1 refuses | Only a successful restart still due to him can consume `closed` and start. A joined, overrun or interrupted restart cannot. | Both callers hear if the restart was dropped. |
| `stop`, `logout`, shutdown (`:3715-3722`) | The no-game stop rule still applies. From switched OFF with a free game lock there is no black screen or save wait. | Replace the wait with `closed` before answering or blocking. A logout still checks for open apps. | Say when a waiting start was cancelled. Leave the home or its message window up while the session ends. |
| A wrapper from Prism's own button or an earlier launch (`:2435-2475`) | Door 2 refuses | Door 2 refuses while OFF. On a switchless image a click accepted after *quit* consumes `closed`. | The wrapper names the style. In *quit* or `waits` tell him to start the world from home. |
| Late `jvm_failed`, `jvm_exited` or exit file (`:5028-5036`, `:2561-2600`, `:3019-3021`) | Account once, rule 2 | Use the launch's login. Correct a quit or crash, preserve any newer act, then `rest()`. | The window if a latch stands. |
| `new_session()` after another login's end (`:2702-2708`) | Rule 2 | Keep this login's window, choice and deadline. Return through `rest()`. | Nothing. |
| `forget-hub` (`:3137-3145`) | Refuse before checking the world or clearing a latch | It reads the pins itself when they aren't loaded. If that fails, refuse without clearing or setting a latch. Otherwise use the missing-home checks. It asks for `retry`. | Refusal in Picture, otherwise the outcome. |
| `use-home` (`:3368-3387`) | Without pins refuse before inspecting or moving a folder | It reads the pins itself when they aren't loaded. With them, use today's checks. It never starts the world. | If pins are unavailable, explain that the home folder could not be checked. |
| `status` (`:3147-3166`), including before pins load | Show OFF, its reason and any dormant latch | Show the reason, including `waits` | Same field names and types. Without pins give an empty leftover list and a message that needs no world name. |
| `jvm_started`, lifecycle messages, `save`, `hide_cover` and `search` (`:5018-5057`) | No game to hand over or save. Return `no_channel` for a save without looking up the pinned world (`:3415-3419`, `:3535-3537`, `:3559-3563`). | Same. Cover and search act on the view. | No launch. |
| Wake request | Refuse | Accept the helper's `wake_world` reason `anyway` only for the current memory wait | A stale row cannot turn into an ordinary start. Waking a sleeping world belongs to package 9. |
| Readiness, covers, Prism grace, hand-off, JVM exit and healthy timers (`:2991-3015`, `:3022-3028`) | No live launch in OFF | Same | No new start. Real exit facts follow the late-end row. |
| Helper, native home, black screen, save deadlines and pressure checks after a kill (`:2974-2994`, `:3016-3018`, `:3031-3034`) | Keep their own work | Same | None admits a waiting start. |

**A kept window of the Minecraft style reads the pins too** (added in step 372c). After a reboot into "your hub world is missing" the window
must list the dated homes it found, as it does today, and the commands it names must work at once. So `rest()` tries
to read the pins before it shows a latch or a kept window of a Minecraft style. A read that fails there changes
nothing: the window's own reason stays, its text does without names, and the folder commands say what could not be read. It never
happens under a normal style, for *quit*, or for a session that is ending. Reading `status` must never load pins, even to format its message.
`reset-instance` stays a command of its own that works without a supervisor; it reads the pins in its own process.

For the check after an update, all three OFF reasons count as healthy when the helper is live and `home_healthy`
is true. The switch enables that field in `status` for a live, non-rotating native home that has run for sixty
seconds. RECOVERY (`quit`) still counts as healthy without the switch. Report a dormant latch in Picture. The `ready` field still means a
ready JVM and is false in OFF. Ask as the session user, as CI does in `os/ci/overlay/checks.py:263-272`. The
socket refuses a root peer before it reads the request (`:4945-4954`).

On the switched image, a quit or plain stop uses the native home when its search answers from the drawing loop.
The usual quit window covers a missing or silent home. Three failed starts or loss of the helper bring up
the home-recovery window in any kind of OFF. The helper reports missed search on `home_search_missed` in its
ack and clears a queued miss on a late search focus report. The supervisor checks a watched home before opening
the window for a missed Super. A fresh positive reply from that home closes the window. A failed window launch
or abnormal exit retries with growing pauses. Closing it by hand leaves it closed until a new event.
The window's `retry` and the keyboard watchdog each ask a fresh question before they can end the watched home.
Helper silence leaves the home alone. Existing world faults keep their recovery windows.

A quit or plain stop notice says Minecraft stays closed for this sign-in. A refused save uses the recovery
window alone when that window explains the refusal.

## 8. The waiting start, admission and the latches (rows 5, 6 and 7)

- **Made by his request.** Only `world on` stages `waits`. A timer on its own cannot create a choice.
- **Tested on his request and then by the sampler.** Use `admit()` at both places. Take one reading when he
  turns the world on, then one every 5 s while in OFF (`waits`). A status call or a helper message
  takes no reading, and another ordinary `world on` only does in the two cases of section 6.
- **Fresh means this supervisor's own readable sample**, at most 10 s old and at most 10% memory pressure
  (the `some avg10` reading, `:1140`, `:296-303`, `:3062-3073`). A missing, old or unreadable sample admits
  nothing. Replacement starts with no sample. Gate 3 decides what to measure at door 2. In G2 it enforces OFF
  without taking another reading.
- **Used up at admission.** The request, sampler or explicit override that admits a start consumes `waits`
  before door 1. A failure at that door shows its reason. A later crash can restart at its deadline. Neither
  waits for memory a second time on the strength of the old request.
- **"Start anyway" belongs to one request.** Never store the override. Death before consumption leaves a wait.
  Death after consumption owes the admitted start. It cannot grant an exception to a later start.
- **Cancelled by world off, stop, logout or shutdown.** `closed` replaces `waits`. A new login expires both.
  If systemd rules out a shutdown that started in OFF, the same supervisor restores its previous OFF state and
  any wait that shutdown alone cancelled. A plain stop or accepted logout that cancelled the wait keeps it closed
  for this sign-in, including when a shutdown joined that logout. Newer evidence of `stopping` invalidates an
  outstanding background check, so its earlier negative answer cannot lift the block.
  A retry that only clears a stuck game's window leaves the choice alone.
- **Visible through `status` in G2.** The helper gets `world: off`. Its reader accepts only `starting`, `awake`
  and `off`. On a switched image, 380b includes the effective style and boolean `waits` in state. The helper adds `"waits":"memory"` to `screens` while the start waits for memory.
- **Shown once.** A new explicit command that waits for memory can send a notice. A helper request gets a
  `setting_result` with its line, or a notice when the asker has gone. A repeated Picture command during its
  open stop answers `pending`. A conflicting pick is refused with the earlier change still described as pending.
  The sampler sends no duplicate notice. The quit and fault windows carry their own explanations.

Turning on never clears a latch. A normal style keeps it on disk with no fault window. Picking Minecraft shows
the window, even over `closed` or `waits`. Preserve the existing clear-minute check after a kill (`:3110-3122`).

| Latch | Made by | Can it appear before a new launch? |
|---|---|---|
| `state` | State could not be read (`:1217-1222`). | Yes, on load. |
| `killed` | SIGKILL or no facts about an end (`:2661-2671`), or Prism was killed (`:2425-2428`). | Yes, when accounting for an ended game. Only the unexplained end needs `unresolved`. |
| `crashes` | Third counted failure (`:239`, `:1243-1249`, `:2690-2692`). | Yes, including a late explanation. |
| `unsaved` | An unconfirmed stopped launch or the guard's fallback (`:4150-4155`, `:3253-3267`). | Yes, including an old login's stop. |
| `inputs`, `instance`, `world_missing`, `world_damaged` | Checks at the doors (`:2039-2065`, `:2089-2092`, `:2457-2462`, `:3217-3224`), or a damaged home at readiness (`:2380-2384`). | A start can fail before Prism. A boot resting in Picture passes neither door and cannot make these latches. |

## 9. A start that needs nothing of Minecraft's (row 8)

Today the keeper tries again after a failed supervisor, up to five failures in ten minutes (`:309`, `:5320-5335`).
An unreadable pin file reaches that path before the loop starts (`:5275-5286`). Build the loop first. On a
start, load and cache the pins behind its door. If the read fails, latch `inputs` and explain why. An adopted
JVM has already passed the doors. Restore its pins when its readiness or save needs the world name (`:2364-2374`,
`:3415-3419`), or before showing its kept latch or slow-start window. Failure leaves the game running. A new
save whose world could not be checked stays unconfirmed. See limit 24 for reuse of an old recorded save.

| Step of today's start | Runs on a boot into OFF (`off`)? | Order, and what changes |
|---|---|---|
| Read pins (`:5278`) | No | Move to the first start that needs them, or the first kept window of the Minecraft style (section 7). |
| Take the exclusive runtime-directory lock | Yes | Every supervisor start has ten seconds to take the lock before loading state. Hold it through listen. Probe an existing socket without blocking and count a full queue as occupied. The keeper's note remains valid for its login across every start, including one that fails after listening. |
| Load state (`:1630`), runtime instance and view token (`:1914-1928`) | Yes | Identify this login. Read the style next. |
| Look for a running JVM (`:1929`), start the helper (`:1930`) | Yes | Preserve any live game and its origin. |
| Log leftover homes (`:1933`, `:3396-3406`) | No | Wait until the pins are loaded at a start. |
| Watch labwc and bring up the native home (`:1934-1936`) | Yes | Both work with no game. |
| Settle the durable records (`:1947-1950`) | Yes | Follow section 5, step 5. Skip `note_first_home` (`:2630`, `:3170-3175`) with no pins loaded. |
| Select the state | Yes | Rule 2, with no guard check. Messages and `status` must also work without pins (`:1525-1528`, `:1731-1733`, `:3164-3166`). |
| Check guard and lock, provision and check the home, show the cover, start Prism (`:2077-2108`) | No | All behind door 1. |

With no pins and no Prism folder, the native home and helper still run. Once he picks the world and its start
is admitted, a pin fault leaves him in the Minecraft style with the reason in the reply and the recovery window.

## 10. What G2 builds, and what it leaves

G2 builds login-bound records, the single rule for endings, recovery from interrupted stops, and pin reads at
the doors. It adds the setting name `home`, the OFF state and reasons, the `world` command, a style on a stop,
one waiting request and `admit()`. VM pass 3 enables them at boot with `/usr/share/aresos/desktop-world-switch`.
A switchless image answers `world` with "Home styles are not part of this AresOS version yet." The settings
command on that image gives the same answer for `set home` and omits it from usage. `get` still reports
`home`, and setting another value preserves a valid `home` already in the file. The ordinary `open-apps`
setting, the helper's settings grants, and the search's start and style rows are available on the switched image.
A supervisor that times out waiting for the runtime lock records the reason in `desktop.log`.

On either image a quick login after his quit starts the world. In faults he gets his home and window back after
an interrupted logout, and a stopped world stays closed. An unreadable pin file gives one recovery window over
a running native home. OFF needs no second copy of the style, no "start owed" file and no change of state schema.

| Left to | What | Why it belongs there |
|---|---|---|
| Package 7 | The switched image already has native search rows and two helper requests (380d). Add the in-world controls (380e), then open the commands and controls on the published image by removing the switch (380g). | This is when he can choose the style on the published image. |
| Package 7 | Decide how to treat a previously stored `home` when removing the switch. | A value from a test image or a hand-edited file can survive other settings writes. |
| Package 7 | Keep the native-home status and post-update health check when the switch is removed. | Under Picture the native home is all he sees. |
| Package 7 | Check Prism's lifetime and memory use, and add a line in `docs/EMERGENCY.md` that a return to the previous release starts the world again. The switched image already keeps the OFF display at shutdown. | These affect the home he sees and his way back. |
| Package 3V | The Video style and the player. | No new kind of world stop. |
| Package 9 | OFF (`asleep`), wake, and whether waking can make a waiting start. | Needs the sleeping states and the results of gates 1 and 3. |
| Package 12 | Default Picture, preserve a laptop's existing Minecraft home, first start at his request, way back out of setup. | G2 keeps the Minecraft default. |
| Gate 3 | What memory to measure at each door and which other starts need admission. | G2 tests only a start he requested from OFF. |

## 11. Tests

Use the fake runner and the two clocks (`os/tests/test_aresos_desktop.py:148,336-361`). Replace the supervisor on
the same folders as in `os/tests/test_aresos_guardian.py:987-1000`. Give the fake labwc a process identity with
a PID and start ticks, as well as a watch. A new login can change labwc while keeping the files. A reboot removes
processes and runtime records, as in `os/tests/test_aresos_guardian.py:589-596`.

**Crash sweep.** Run each operation to rest once with its caller present. Record which starts the live run owes,
from the request, its admission, actual events and answer. Never infer the expected start from the copied files.
Then drive a successor on each copy until the answer can be judged, including a late Java exit and every deadline.

- Cover `stop`, `restart`, `logout`, shutdown, his quit, a crash, `world off` with and without a game, `world on`,
  `world on --anyway` and `world on` under a latch. Start operations with a running game, while Prism loads and
  with a restart due. For a quit or crash, let the pending launch reach Java and cover its end there too.
- Join a shutdown to **each** kind of stop, including logout, restart and a stop carrying Picture. Join a plain
  stop and a logout to a restart. Repeat a styled stop after its overrun, and send a `restart`, a `logout` and a shutdown into
  it. Compare **each caller's answer** with the final style, game, choice and restart count, even when the answer came
  a minute before Java ended.
- Copy both folders, the settings file and the fake's live processes and lock at each write, rename, fsync,
  unlink and runner call. Also copy on Java's own exit, its wrapper's exit record, release of the lock, and
  **at rest after the answer**. Kill the successor at its own cuts as well.
- At each cut also try a different login in the kept folder, a reboot with just durable files (section 6's
  pairs), and R29 reading and saving each record before returning to G2. Model the old and new names before
  a folder fsync. Check every settings/stop or settings/choice pair against section 6.
- Check the exact resting state, choice, window, counts and number of starts. No second accepted JVM, no missed
  owed start, no launch from an old choice, no black session on the word of an inherited block alone. Exercise
  both the known limit while Prism loads and its refusal at door 2 with the switch enabled.

| Test | Cases | What it shows |
|---|---|---|
| Today's defects | Section 2's four sequences | The harness first demonstrates the failures. Step 2 repairs 1, 2 and 4 even with the switch absent. |
| Replace at rest and in hand-off | Each OFF reason, every old timer, a live game under Picture, an accepted wrapper without a PID | Same kind across replacement. Only an admitted start consumes the wait. No parallel launch. Adoption leaves settings byte for byte as found. |
| Old login, late end | Open saved or unsaved stop, unaccounted quit or crash, unresolved end, new labwc in the kept folder. Include null-to-known, known-to-null and null-to-null. | Account once. No choice, window or deadline from the wrong login. Latches and a confirmed style survive. |
| Late report after a newer act | Exit 0 or crash after `stop`, an accepted start, or a staged wait. Try both reports and the exit file, including another login's exit 0. | No old quit or deadline replaces the newer act. The count and any remaining latch are correct. |
| Shutdown and T645 | Empty logout and shutdown, and a game present. Cut before and after the block, before labwc's signal, and while resuming or finishing a shutdown. Try `stopping`, `running`, timeout and labwc gone. | Only current evidence holds a successor in STOPPING. The original shutdown can finish quietly. On uncertainty the home and search work, no timer starts a game, and retry checks again. |
| Keep the answer | Restart overrun, stuck-window retry, stop or logout joining a restart, stop during a wait, empty stop on a due restart, empty logout on a full disk | A dropped restart stays dropped. Cancelled wait stays cancelled. The empty logout proceeds and reports a failed record write. |
| Style and save | Save refused, death before confirmation, recorded-but-unsent SIGTERM, failed PID watch with live Java, held or unknown lock after exit, second stop, joined shutdown | No style change until confirmed and safe. A later exit and lock release finish the promised pick. A called-off stop clears its own choice. |
| Style writes | Fail before rename, after rename at folder fsync, and at record close. Replay on unreadable settings. Test both switches at each cut in section 6. | No false reply of success or rollback. A failed on-write keeps `waits`. Automatic replay preserves unreadable bytes. |
| The wait | Request with high, clear, old, absent or unreadable sample, replacement, repeated request, admission, override, then crash and replacement in backoff | One accepted start consumes the wait. The later crash uses its deadline. No override survives. Each cancellation in section 8 ends the wait. |
| Stops, setup and Prism | Stop in sign-in, exit 0 in first setup, switchless *quit* then Prism's button then crash, `forget-hub` followed by replacement | Keep the sign-in or setup window. An accepted click clears `closed` so its crash restarts. Cover the accepted gap before `retry`. |
| Doors and pins | Each route of section 7. Remove pins and the Prism folder, fail the test if a boot in Picture calls the pins reader or guard. | Native home and helper run. Status works, folder commands cannot mutate blindly. The first admitted world start reports `inputs`. |
| Latches | Each section 8 latch under Picture, then `world on`. Update with repaired pins. | Fault hidden in Picture, visible in Minecraft, never reset by a style pick. Repaired pins still need `retry`. |
| Settings and switch | No file, no key, unknown style, unreadable file, `set home`, normal setting write and folder fsync | Default and errors follow section 4. Without switch ignore even a valid Picture at boot, refuse `world` and show RECOVERY (`quit`) after a quit. Test two concurrent writers with the folder lock in package 7. |
| Image round trip and health | R29's actual reader and writer, including open, closed and unsaved stops, `choice` and old windows. R29 settings with and without an intervening `set`. | Section 4 in both directions. Check post-update health as the session user for every OFF reason (including a hidden latch) and switchless RECOVERY (`quit`). Verify a root peer cannot query the socket. |

**VM pass.** Use the same unpublished test image as the guardian passes. A VM credential enables the switch before
greetd on both boots of pass 3. The guardian passes assert the file is absent. Boot a world, pick Picture, check the
confirmed save, free game lock, Java's exit and `home = picture`. Count any surviving Prism for package 7.
Reboot. The helper and `aresos-home.scope` run, neither Prism nor Java runs, and after-update judges OFF (`off`) healthy.
Replace the supervisor through the keeper and check again. Run `world on` and reach IN_WORLD. Cut a logout
after Java exits and before labwc is signalled (T645). Verify that search works and a second logout succeeds.

## 12. Build steps

G2 is L. Estimate each piece separately. Keep the supervisor suite passing at each step. A test that pins a behaviour
this note removes changes in the same commit, and the report names it (the council's prototype met four). The first
step records the failing cases as a baseline. Each fix must make the corresponding case pass its intended rule.

| Step | What | Size | Seen on a published image |
|---|---|---|---|
| 1 | The sweep harness, today's four defects, a labwc identity in the fake, joined operations, replacement and reboot cuts. | M | Nothing. |
| 2 | Login-bound choice and records, `rest()` on every ending, stop joins and answers, and the evidence rule for blocks. Run the sweep for today's operations. | M | Fixes defects 1, 2 and 4. Can ship alone. |
| 3 | Read the pins behind the two doors. Make messages, folder commands and status safe before the read. | S | Pin failure opens a window over a working home. |
| 4 | The style, switch and OFF (`off`), both doors, dormant latches and pin-free boot. | M | Style works only on the private Picture VM boots. |
| 5 | `world off`, a style on the stop through joins and overruns, and OFF (`quit`). Test the off pairs. | M | Switchless quit still shows its window. |
| 6 | `world on`, one waiting request, `admit()` and consumption. Test the on pairs, R29 round trip and all health states. | M | Behind the switch. |
| 7 | The private VM pass and its report. | S | Nothing. |

## 13. Known limits

| # | Trigger | What the owner sees or can do |
|---|---|---|
| 1 | Settings cannot be read at startup | Effective Minecraft, even if his home was Picture. Replay leaves the file alone. He can repair it with an explicit pick. |
| 2 | He rolls back to release 30 or older and writes a setting there | The write drops `home`. After updating again, he has to choose Picture again. |
| 3 | Runtime file damaged or removed during this login | A new instance can lose his quit or wait. A live game's lock still prevents a second start (`:1966-1972`, `:2082-2088`). |
| 4 | Supervisor replacement during a switch, or storage fails | The caller may get no reply. A failed write cannot promise what survived. Replacement of the helper alone leaves the request with its supervisor and the line goes to the home as a notice. Section 6 gives the pairs and the way to repeat a pick. If the settings folder stays unwritable and the home already reads Minecraft, use `stop`, then `retry` to start the closed world. |
| 5 | Supervisor dies after recording SIGTERM, either side of sending it | The game may run on. After the 60 s budget without teardown he gets `stuck`. There is no automatic resend. A hung Java can still report ready after receiving SIGTERM. The sender remembers delivery in memory and keeps the expired close. A replacement has no delivery observation. If the game reports ready, a later stop or shutdown asks for a new save. Otherwise a repeated `stop` can send SIGTERM again on the existing close. |
| 6 | Stop while Prism is loading, before package 7 on a switchless image | "Nothing to stop" can be followed by the game. A forwarded launch and his own click send the same request without a launch ID (`aresos-desktop-java:238-242`). Do not refuse an arbitrary next wrapper. Door 2 closes this gap in OFF. |
| 7 | `forget-hub`, then supervisor death before `retry` | With the missing-home latch cleared, a fresh setup may start a little early. It is the home he just asked to make (`:3137-3145`). |
| 8 | Someone starts a second supervisor by hand beside the keeper's | It can read old state before finding the socket taken (`:1630`, `:4823-4835`). The keeper itself waits for its child (`:5325-5328`). |
| 9 | Two logins have no identifiable labwc and share the runtime folder | Both keys have the same instance and null labwc. A quit or wait can carry over. |
| 10 | Pin file unreadable on a world start | `inputs` stays latched even after an update repairs the pins. He must type `retry`. |
| 11 | Prism stays open after Java exits | G2 stops the world. A surviving launcher can still use memory. Its button is refused in OFF. Package 7 checks its lifetime and sign-in (HOME-OUTSIDE section 12). |
| 12 | Five supervisor failures within ten minutes | The keeper opens its terminal. On a switched image either home pick can be saved there when the keeper’s note matches this login’s live labwc, the supervisor has no listener and the game lock is free. A missed reply leaves the pick unconfirmed. |
| 13 | A requested restart saved the home, but Java ended with a status other than 143 | The answer says the close was not orderly. Once Java has gone and the lock is free, the restart he asked for can still start. |
| 14 | Shutdown begins during the first login start, or systemd says `stopping` after the startup check and before the guard asks to stop | Prism can briefly start during teardown. The guard stops the game if it has started. He can sign in again after the system is back. |
| 15 | The wrapper explains an uncounted crash only after a newer latch or `retry` superseded the unexplained end | The old crash may remain uncounted and allow one more automatic restart. The newer latch or his retry still governs what happens next. |
| 16 | Java exits but its wrapper keeps the lock past the stop deadline | The window says *quit*. A shutdown asked during the wait can report a saved home as unconfirmed, and a fresh `stop` can say that Minecraft keeps running. Once the lock is free, both are answered correctly and `retry` starts the world. |
| 17 | The launch lock cannot be read | The stop reports the failed check and withholds confirmation. The window can still misdescribe the lock. Once it is readable, a fresh `stop` or `retry` settles it. |
| 18 | Play in Prism starts the game but the disk does not take the write that consumes `closed` | The click can work without a visible warning. If a replacement later finds the old choice, the world may stay closed. He can use `retry` or Play again. |
| 19 | A single read of a live labwc or Java process's `/proc` identity fails | A replacement can miss the old login's choice if its labwc key differs. The first Java hand-off can be refused, which makes the wrapper end that Java. He can stop an unwanted start or use `retry` to start again. |
| 20 | An adopted shutdown becomes a plain stop on systemd silence and that stop's save is called off | The game keeps running and the shutdown reminder goes. If the game later ends while systemd is still silent, a retry can start it, and after a crash it restarts by itself. He can leave the recovery window alone while the session is ending. |
| 21 | A restart arrives between Prism's exit during setup and delivery of its exit event | The answer can say Minecraft is already starting, then show `setup_cancelled` without starting another Prism. He can restart or use `retry` from that window. |
| 22 | A shutdown overruns and Java later ends while the system leaves the session up | STOPPING can remain without a window or the home, behind the black screen for up to its own 90 s. A clear negative from systemd lets `stop` restore the home and keep the world closed, or lets `retry` request a start in the Minecraft style. |
| 23 | A replacement adopts a working game but its pin file is unreadable | After 120 s it can show `slow_start` once because it cannot confirm the ready world. He can type `retry` to clear the window and keep playing. An update or rollback can repair the pins. |
| 24 | The supervisor dies between recording and sending SIGTERM, the replacement cannot read pins, and the owner plays on | The replacement cannot mark the game ready. A later shutdown after the overrun can reuse the old recorded save even though there have been newer changes. Use Save and Quit inside Minecraft before shutting down, then repair the pins with an update or rollback. |
| 25 | A shutdown request finds OFF and a free game lock | The guard is answered immediately. A repeat or the session's signal gets the same answer after fresh checks for a live game and a free lock. A separate bounded systemd check runs while the login stays up. On a fresh negative the previous OFF state resumes, keeping any wait already cancelled by logout or stop closed. The home and its window can recover while the check is pending. |
| 26 | The disk is full when Picture clears this login's choice and kept window or deadline | Picture shows and discards the records in memory. The old records can survive on disk. A replacement in Picture clears them again and tries to save. |
| 27 | A fresh save is refused after a ready game takes over an older Picture stop | The pick is called off and the older `closed` choice stays. A later crash rests in OFF (`quit`). Pick Minecraft to start it again. |
| 28 | A shutdown joins a pending Picture end and systemd gives no clear answer | STOPPING can hold after the pick finishes. In Picture, `retry` asks him to pick Minecraft before checking systemd. Use `stop` once systemd can confirm the system is staying up. |
| 29 | With no game, Picture is renamed into place but the settings folder sync fails | The file can read Picture while the supervisor still uses Minecraft. An explicit `retry` can start the world once. The next login uses Picture if that setting survived. |
| 30 | A write for a Picture end keeps failing | Logout is refused until the stop finishes. The supervisor tries again every minute. The power button and reboot still work. The next boot can finish the pick when the confirmed obligation reached disk and the storage is writable. |
| 32 | An accepted logout from a memory wait is waiting for labwc to exit | Status can still say that the world starts when there is room. The choice is already `closed` on disk and the sampler cannot start it. The switched `screens` event clears its memory wait at acceptance (380b). |
| 33 | The first attempt to write an owed Picture pick fails, then the settings file cannot be read | The minute retry leaves the file alone and closes the pick. He can make the pick explicitly again to replace the unreadable file. |
| 34 | A quit overlaps a fresh Picture pick | If Java has already ended, account for the quit before accepting Picture. If Java still runs when the stop opens and exits before confirming its save, the pick can fail and `unsaved` can latch. Limit 16 covers a prolonged wrapper lock. |
| 35 | `world on` from Prism's sign-in window waits for memory, and the supervisor is replaced | The start is covered like any other, so the sign-in can be hidden for up to 25 s. The cover ends by itself. |
| 36 | The home under Picture comes up more than about four minutes after the program that checks an update began | That start's check says "not yet", not "healthy". The next start asks again, so the result comes late and is never lost. The first login is automatic, so this needs a very slow start. |
| 37 | The helper's status socket is full, or a paint or Wayland round trip uses up the Picture check's deadline | The pick is temporarily refused as `unchanged`. The owner can pick Picture again. |
| 38 | Power loss or a failing disk between acceptance and `saved` | The previous style can survive. An already unreadable settings file together with a busy settings lock can also leave the previous style after replay. The owner sees the home that came back and can pick again. |

## 14. Where this note departs from HOME-OUTSIDE

- In the G2 package row, "Nothing" describes access to the style switch. The stop fixes also reach the owner on
  a published image. After a quit and a login within about 10 s the world starts, and a cut logout has a way back.
- The gate's two successful outcomes in section 13 describe completed switches. An unconfirmed save can leave a
  running game or an unsaved latch. An interrupted or failed write can leave a closed game and a choice to finish.
  Section 6 gives the two files at each cut. A boot ends the login even if its choice reached disk.
- Section 6 describes a plain stop ending in *quit*. Before package 7 the still-loading Prism case can go on to
  start a game (defect 3). G2 tests the closed door with the image switch and preserves the limit without it.
- A style pick preserves every latch. Section 6's "only `retry` clears it" has two existing exceptions. A late
  report can explain an unknown end (`:2561-2575`), and `forget-hub` can clear `world_missing` (`:3137-3145`).
- The package 7 check for a live home view has one escape. When the keeper has given up and the game lock is
  free and no supervisor accepts a connection, he can pick either style from the terminal for this login.

## 15. Open questions

| Settled point | Outcome | Tell the owner with package 7? |
|---|---|---|
| Minecraft cannot start after you choose it as your home | Minecraft stays selected. The AresOS window tells you what went wrong. You can choose Picture again. If an update repairs the Minecraft files, type `retry` in the error window. | Yes. |
| The laptop is running low on memory | You'll see the picture while Minecraft waits for room. Choose “Start the Minecraft world anyway” to start now, or choose Picture to cancel the start. When you sign in again, AresOS follows the home you chose. | Yes. |
| You click Launch in Prism after closing the world | Use “Start the Minecraft world” from your AresOS home. Prism's Launch button leaves the world closed. | Yes. |
| You type `retry` in an AresOS window | In the window that says the home search is unavailable, `retry` tries to bring the home back. To open Minecraft from there, type `world on`. Elsewhere, `retry` starts Minecraft immediately when it's waiting for room. If Minecraft is still open after trying to close it, `retry` can dismiss that warning. | Yes. |
| Memory at door 2 | Enforce OFF there. Its own sample waits for gate 3. | No. |
| An unreadable settings file | Use Minecraft. Keep the file intact on replay. | Yes, in the recovery instructions. |
| Shipping the fixes | The sweep comes first. The login and stop fixes can ship before the styles. | Tell him about the quick-login change when the fixes ship. |
| His way back | The keeper's terminal offers both styles under the three checks in limit 12. Returning to the previous release follows the Minecraft boot policy. | Yes, in the recovery instructions. |

**Still open for package 7.** Does Prism remain after Java exits, and can its scope be stopped without losing his
sign-in? Check in the VM before promising the launcher memory back. Gate 3 still has to measure which memory
test protects the owner's other apps. Neither result is needed to build G2.
