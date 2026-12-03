# 372g

## Plan for the VM pass

The throwaway `check_build=build` adds a third fresh overlay after the guardian's
save and hang passes. Both Picture boots pass a systemd credential that enables
the world switch before greetd. The switch is absent from the shared disk and
both guardian boots check that it stays absent. The second Picture boot keeps
the overlay and firmware variables.
Run 47056774965 took about 24 minutes in the build step and 27 minutes in the job.
The existing limits are 80 and 120 minutes. Allow about six additional minutes
for two boots, the scoped memory-pressure attempt, session teardown and the disk
journal. Record the actual elapsed time with the evidence.

| Step | Where and what is awaited | Evidence | What could give a false green |
|---|---|---|---|
| First boot and game | Host waits up to 180 s for the CI port. Guest waits up to 120 s for the real session, seeds the disposable world and waits up to 120 s for the wrapper's pinned JVM, its lifecycle hello and IN_WORLD. The stand-in sends authenticated ready and heartbeat reports through the real helper. | Kernel boot ID, labwc, JVM identity, held lock, status, and the fixture's own start record. | A seeded folder, a fixture process that never obtained the wrapper lock, or a fabricated status could masquerade as a running game. |
| Pick Picture | Guest runs the CLI as the session user with a 75 s limit, then waits up to 15 s for the old JVM to be gone and the existing lock to be acquirable. | Exact success sentence, status OFF/off, required settings and desktop files, closed saved stop with exit 143, and exactly one ordered ask, matching answer and SIGTERM from that JVM in the disk journal. Record Prism process count and per-process and total RSS without a threshold. | A reply could claim success while Java lives, the lock is held, the save was skipped, or a file is missing. Require positive reads and tie the record to the game that was seen running. |
| Reboot to Picture and search | Guest schedules a normal reboot. Host waits up to 120 s for QEMU's guest-reset exit, then 180 s for a fresh channel on the same overlay. Guest waits for the native home and for the shipped after-update health verdict. Host sends Super and Escape using the existing bounded search checks. | Two different kernel boot IDs later found on disk, OFF/off, settings on disk, helper, active home scope and process, no Java or Prism and no increase in recorded launcher or JVM starts. Capture the picture home before Super. The shipped after-update code judges live OFF/off healthy and its actual boot unit completes. | Reconnecting to the old boot, defaulting on missing settings, observing a quiet moment after an unwanted start, treating a no-change unit exit as a desktop health verdict, or accepting old Super lines. |
| Replace supervisor | Guest kills the known supervisor with SIGKILL and waits up to 60 s for a new child of the same keeper and the same labwc. Recheck Picture and start counts. | Old and new process identities, original process gone, same boot, keeper and labwc, OFF/off, live helper/home and no new starts. | Calling status before the kill landed, restarting the whole session, or overlooking a launch that already exited. |
| Turn on, then prove the wait | Guest connects the real launch route to the stand-in at the Prism executable boundary in boot two. Await each admitted JVM for up to 120 s. After another real Picture stop, measure the kernel's own PSI avg10 using the existing memory hog in a limited scope and require high PSI for a full sample interval. Release the hog and allow up to 120 s for the sampler to admit the wait. | Free-memory reading and CLI reply, IN_WORLD with a new pinned JVM and held lock, one launcher command and one accepted JVM per admission, durable wait consumed. For pressure, verify OFF/waits, exact sentence and on-disk wait, no start during proven high PSI, then one start without a second request. Missing pressure proof fails the pass after the receipt is written. | A manual launch might bypass world on, a count of one surviving PID can miss extra starts, an unmeasured hog can stand in for pressure, and a missing state file can look like a consumed wait. |
| T645 and retry | Guest pauses the real helper so the first logout cannot get a fresh window reply. After Java exits, its close is accounted and the lock is free, SIGSTOP the supervisor. Confirm the stop in `/proc`, check the pending logout, then SIGKILL the supervisor and wait up to 60 s for keeper replacement. Resume the helper in cleanup if it is still there. Capture the home after search closes. Guest runs a second logout and awaits the old labwc and login scope ending. | First logout's game markers, evidence at the cut, same labwc after the replacement, live home/search, a non-black `logout-home.png`, no unsolicited launch, a successful second CLI reply and disappearance of the original labwc and login scope. | Killing before save or after a completed or refused logout, a compositor already signalled, a new login mistaken for the old one, a surviving black cover, or a successful reply with the old session still alive. |
| Ordinary power-off | Host sends the existing ACPI power key after the journal follower is ready (60 s) and awaits QEMU exit (120 s). Read both persistent boot journals offline from the overlay. | Guest shutdown QMP event, systemd power-off target, verified journal for both boot IDs, ordered fixture records and no failed `aresos-*` unit, `greetd.service` or session user manager. Keep status and allowlisted file fields, timing and both home screenshots under the third pass's evidence directory. | Forced QEMU exit, reading the host or only the final boot, matching generic error text instead of failed-unit records, or accepting an empty or missing journal. |

The VM stays on the hosted runner. Local tests replay the recorded protocol and
journal shapes, perturb the host's evidence and run the guest logic with fake
session processes, files and commands. The first boot retains real Prism for the
RSS measurement. The launch substitution on boot two tests the supervisor's
launch, wrapper and helper without an account or Mojang data.

## Done

- The throwaway build boots a third overlay of the same disk. The guest asks
  systemd to reboot and the host requires QMP's guest-reset exit before reopening
  both channels on the same overlay and firmware variables. It then verifies
  distinct kernel boot IDs. [QEMU shutdown reasons](https://www.qemu.org/docs/master/interop/qemu-qmp-ref.html)
- The first boot uses real Prism for the process census and the pinned fixture
  JVM for the game. The second boot verifies Picture, the helper, the home
  scope, Super, Escape and the shipped after-update health judgement. The
  keeper replacement has a new supervisor and the same keeper and labwc.
- The guest binds a fixture over the Prism executable for the two requested
  starts. Each launcher entry reads Minecraft and a consumed choice from the
  actual files before it runs the wrapper. The host checks both launcher
  entries and all three JVM starts in the offline journals. The first two JVMs
  close through `world off`, and the third closes during the interrupted logout.
  Each must have one matching save exchange and a SIGTERM in its own stream.
- T645 pauses the real helper to withhold its fresh window reply. The guest
  stops the supervisor as soon as Java has exited, the lock is free, and the
  saved close and accounting are on disk. It confirms the first logout is
  still pending and labwc is unsignalled before killing the stopped supervisor.
  The same labwc survives the replacement and shows search. A non-black frame
  after Escape shows the screen is visible before the second logout signals
  labwc once and the old login scope goes away.
- The bounded memory hog reuses the guardian allocator in the guest. The
  positive result requires measured kernel PSI above ten percent across a
  sampler interval, a persisted wait and zero starts while high, then one start
  when clear. If pressure proof is unavailable, the pass still collects T645
  and both boot journals. It writes the reason into `world-off.json` and fails.
- Evidence goes to `evidence/vm-pass-3/`. It includes both home frames,
  allowlisted status and settings/desktop fields, each key result, both
  offline boot journals, the QMP events and `world-off.json`. The latter
  records elapsed time, the pressure outcome, the launch and save records,
  and surviving Prism count and RSS in KiB, with per-process readings. RSS
  counts shared pages for each process. The power-off gate requires the actual
  ACPI shutdown, the logind path and no failed `aresos-*` unit, greeter or
  session user manager in either journal.

## Verified

Read-only `gh run view 47056774965 --log | grep -a GUARDIAN` and
`gh run download 47056774965 -D .work/372/run` supplied the last green
run's log and artifacts. On that run the guardian saw a fixture in STARTING
with an accepted lifecycle hello, and the journal attributed the game's
stream to its wrapper PID. The new fixture includes its JVM PID in its
records so the host can match it to the process it observed.

Each module below ran alone with `nice -n 15 bash .work/372/run-one.sh <module>`.

| Module | Printed result |
|---|---|
| `test_world_off_vm` | `Ran 23 tests in 0.030s`, `OK` |
| `test_guardian_vm` | `Ran 21 tests in 0.544s`, `OK` |
| `test_offline_journal` | `Ran 21 tests in 0.244s`, `OK` |
| `test_vm_search_check` | `Ran 11 tests in 2.031s`, `OK` |
| `test_after_update` | `Ran 101 tests in 14.058s`, `OK` |
| `test_check_build` | `Ran 1 test in 0.011s`, `OK` |
| `test_console_keymap` | `Ran 21 tests in 0.019s`, `OK` |
| `test_release29_workflow` | `Ran 31 tests in 2.606s`, `OK` |
| `test_release28` | `Ran 94 tests in 97.380s`, `OK` |
| `test_aresos_desktop` | `Ran 238 tests in 280.426s`, `OK (skipped=1)` |
| `test_checkout_sources` | `Ran 10 tests in 1.208s`, `OK` |

The eleven modules ran 572 tests with 571 passes and one environment skip for
the real user systemd scope. The tests reject missing files and journal
records, an already-ended logout, a reused boot or supervisor identity, an
extra launcher or JVM, a save/TERM in the wrong order, a wait that survives
admission, and a failed unit in either scope. The guest checks also run
against fake session processes and real fixture files and flock contention.

Java 25 compiled `GuardianGame.java` with six warnings for the internal
`sun.misc.Signal` API used to observe TERM. Python parsing, shell syntax and
`git diff --check` passed. `rebind.py pending` printed
`pending: 20 bound files differ from the active bindings, 0 removed`.
The closing check found no file over 500 MB in `.work/`.

## Design readings and what remains

**PLAN-GAP.** The existing guardian fixture in the brief can answer a save in
STARTING. It needs to send authenticated ready and heartbeat reports through
the real helper for IN_WORLD. Real Prism can provide the first boot's memory
census, but an account-free launch after `world on` needs the CI-only executable
substitution. The test image carries the CI overlay and pass 3 enables the
switch at boot. The shipped after-update unit exits when
there is no recorded update, so the pass also calls its own live desktop
health check to obtain a verdict for this boot.

**Run 1 (lead, 2026-12-03, 47105411802 at `780263e1`):** green, the pass took 187 s. Off, the reboot, the keeper's
new supervisor, on, T645 and the power-off all held at the first try. One Prism process stayed after `world off`
with 67,176 KiB RSS. That is its sign-in window in a VM without an account, so package 7 still has to measure it on
the laptop. The memory wait came out as `unavailable`, and its reason was wrong: PSI `avg10` had climbed from 0 to 92
in 30 s, but the source was also asked for 128 MiB, and `MemoryHigh` held it below that. The size is now only
recorded. The next run has to show the wait.

## Named fix round

1. The shared disk has no switch file. The two Picture boots supply a systemd credential that mounts a labelled, read-only copy of the share with the switch before greetd. Each of the four boots checks for the expected file state.
2. T645 freezes the supervisor before reading the rest of the evidence. The keeper waits for exit. The host requires the account, free lock, pending caller, live unsignalled labwc, and paused helper. A missed cut fails and resumes the stopped processes.
3. Each host request allows the guest's maximum waits and commands plus a margin, including three Super-open waits, one Super-close wait and journal preparation.
4. An ordinary settings write flushes the file and renames it as before. Only `home` syncs its folders, including the parents of an existing settings file and writes made by replay.
5. After-update requires a live helper and a live, non-rotating native home at least sixty seconds old for OFF. The second boot waits for that verdict before taking the Picture snapshot. Package 366's beat detects silence only while search holds the keyboard. Process age catches restart loops. The VM's Super and Escape checks exercise the interactive home separately.

**Run 2 (lead, 2026-12-03, 47119042438 at `5d4ae9ec`):** green, the pass took 211.8 s. It showed what run 1 had not: both guardian
passes without the switch, the switch by credential on both Picture boots, the frozen T645 cut and its retry, the healthy
Picture boot and search, and the memory wait (`WORLD_OFF_PRESSURE passed: waited and started once`). One Prism process
stayed with 66,404 KiB. No unit failed.

**The regression run beside it (47119049835) failed two tests** of `test_aresos_guardian_loop`, the ones that start
`GuardianGame.java`. The hosted machine has Java 17, and the new `world` mode used `Thread.startVirtualThread`, which came with
Java 21. The laptop and the image have Java 25, so nothing showed here. The reporter is now a plain daemon thread.
`javac --release 17` from the JDK 25 gave `cannot find symbol` before and no error after; both tests pass on the laptop.

Local tests ran one at a time with `nice -n 15 bash .work/372/run-one.sh <module>`, using
`sweep-runner.sh` for `test_aresos_desktop`.

| Module | Printed result |
|---|---|
| `test_world_off_vm` | `Ran 28 tests in 0.045s`, `OK` |
| `test_guardian_vm` | `Ran 21 tests in 0.520s`, `OK` |
| `test_after_update` | `Ran 102 tests in 16.650s`, `OK` |
| `test_aresos_settings` | `Ran 30 tests in 0.366s`, `OK (skipped=2)` |
| `test_checkout_sources` | `Ran 10 tests in 1.382s`, `OK` |
| `test_check_build` | `Ran 1 test in 0.011s`, `OK` |
| `test_everyday_account` | `Ran 37 tests in 0.103s`, `OK` |
| `test_vm_search_check` | `Ran 11 tests in 2.031s`, `OK` |
| `test_aresos_desktop` | `Ran 240 tests in 252.979s`, `OK (skipped=1)` |

The settings regression also ran with the previous writer and printed `FAILED (failures=5, skipped=2)`.
The patched run skipped two nested namespace tests and the desktop suite skipped the real user systemd test.
The pending binding command printed `pending: 37 bound files differ from the active bindings, 0 removed`.
Shell syntax and `git diff --check` passed. No file in `.work/` exceeded 500 MB.

## Limits of this pass

- **K1.** The orderly reboot shows the files survived shutdown. Local tests cover whether they were synced to disk before the CLI reply.
- **K2.** Boot one brings in a stand-in game by hand through the wrapper. Boot two substitutes for Prism, so its account, sign-in, instance settings, hand-off and lifetime are untested. The game answers saves without writing a world.
- **K3.** The two screenshots check for visible pixels. The scope, steady process and working search provide the separate evidence for the home.
- **K5.** The live `world off` checks status, files, the lock and start counts. The home scope, search and screen are checked after reboot.
- **K6.** The power key is tested at the greeter. Reboot covers shutdown with a live Picture supervisor, and the pass ends before another login.
- **K7.** `desktop.log` and `shell.log` stay in the guest. The disk journals are read after power-off, so an earlier failure can leave little diagnostic evidence beyond the serial log and guest traceback.
- **L3 (REVIEW-G2).** The host gets the guest's yes or no for "accounted", "pending" and "not signalled" at the cut, not the raw values. It checks the close record, the same labwc and the one later signal itself.
- **L4 (REVIEW-G2).** If every wait of the pass ran to its limit, it would take about 90 minutes, more than the step's 80. One hang ends the run at about 40.

# 372f, after its review

## Reproduced before changing the supervisor

`nice -n 15 bash .work/372/sweep-runner.sh test_aresos_guardian`
ran 304 tests in 3.756s and printed `FAILED (failures=5)` against the
unchanged supervisor. The reproduction is commit `5a9629a0`.

| Finding | What failed |
|---|---|
| S1 | An ordinary repeat after failed consumption returned the disk error and took no fresh sample. |
| S2 | Under Picture, turning on after an unconfirmed shutdown made zero calls to systemd. |
| S3 | A held lock called off a stop of the waiting start and put `waits` back on disk. |
| S4 | Missing pressure was reported as nearly full memory. |
| K3 | Turning on from Prism's sign-in window covered Prism. |

## Done

- A failed consumption or replacement sync still retries after a minute.
  An ordinary repeat tries immediately and samples current pressure once
  storage is confirmed. A high reading returns to the five-second sampler.
  Recovery windows keep their own instructions, and a failed recovery
  request reports the disk error without promising a timer.
  An unreadable or unusable pressure sample says so and names
  `world on --anyway`, using the same explanation as `retry` after a kill.
- `world on` asks systemd again when a shutdown is unconfirmed. Silence
  names the command to repeat. A clear answer that the system is staying up
  restores the regular admission path. A confirmed shutdown still refuses.
- A stop, logout or Picture request that is called off because of an
  unavailable lock records `closed` if it was cancelling a wait and has no
  managed game. The cancellation reply follows the durability of that
  choice, including when it was saved before the lock check finished.
  The supervisor then rests at the closed world instead of opening the
  save-failure window for a running game.
- The cover decision is shared by requested starts. Turning on from the
  sign-in window leaves Prism visible, including after a memory wait in
  the same supervisor.
- Section 13 records K1, K4, K5 and K6. Limit 4 names `stop`, then
  `retry`, if the settings folder stays unwritable and the home already
  reads Minecraft.

## Mutations

All 23 variants failed a targeted guardian assertion. Each ran through
`nice -n 15 bash .work/372/sweep-runner.sh test_aresos_guardian` with
one replacement supervisor file in `.work/372`.

| Review survivor | Test evidence |
|---|---|
| The repick flag stays set after a successful repeat | A successful repeat with high pressure later admits the start at a clear sample. |
| The sampler runs for an unconfirmed pick | A settings rename whose folder sync fails must leave the sampler ineligible until a repeat succeeds. |
| The sampler runs beside a stop | Logout from a wait excludes the sampler while awaiting labwc. |
| Every minute retry is explicit | The second attempt at an owed Picture pick preserves the unreadable file and closes the pick. |
| `world on` skips the unconfirmed shutdown check | Under Picture, the test requires a fresh systemd call, an answer for silence and a start after a clear answer. |
| A wait still samples over an unconfirmed shutdown | The inherited wait stays closed and takes zero samples until a request gets a clear answer. |
| A closing game reads as running | After the JVM exit event and before accounting, turning on reports that it is closing. |
| A missing settings folder counts as a sync failure | A replacement admits the wait with a clear sample and the default Minecraft settings. |
| A restart claims it cancelled the wait | The restart consumes the wait, starts once and names no cancellation. |

Of the six other survivors, two checks were removed. The request entry
checks teardown before invoking admission. The timed entries require OFF
(`waits`) and exclude an active stop. Session end either takes that stop
path or leaves the waiting state before the next timer dispatch. The
ending check inside `admit()` repeated those checks. Staging already
clears the persisted window and deadline. After a successful settings
write `rest()` disarms the old launch timers before control returns to
the loop. After a failed one it doesn't (it keeps the unconfirmed wait),
so an old timer can fire once: `begin()` then disarms it, finds Picture
and the wait, and goes back to rest. Nothing starts (REVIEW-F2, point 7).

| Other survivor kept | Test evidence |
|---|---|
| Consumption leaves the minute timer | An explicit retry or restart that consumes a wait must retire its scheduled disk retry. |
| The minute timer runs beside a stop | Logout from a wait with a disk error also excludes the minute callback while awaiting labwc. |
| The late settings sync leaves its mark unset | A replacement completes exactly one settings folder sync through admission and consumption. |
| The old style error stays | After repair, a second Picture pick waiting on a lock shows only its current lock message. |

Additional mutations removed the immediate repeat, the return to
five-second sampling, the recovery-window and reply text guards,
durable cancellation, the accurate cancellation reply, reuse of a
recorded cancellation, and the closed state after a called-off wait.
They also restored the misleading pressure sentence and the cover
over Prism's sign-in.

## Verified

Each module ran alone with `nice -n 15 bash .work/372/<runner>.sh <module>`.

| Module | Runner | Printed result |
|---|---|---|
| `test_aresos_guardian` | `sweep-runner` | `Ran 313 tests in 3.808s`, `OK` |
| `test_aresos_stop_timelines` | `sweep-runner` | `Ran 7 tests in 4.425s`, `OK` |
| `test_aresos_crash_sweep` | `sweep-runner` | `Ran 12 tests in 104.226s`, `OK` |
| `test_aresos_guardian_loop` | `run-one` | `Ran 58 tests in 150.120s`, `OK` |
| `test_aresos_desktop` | `run-one` | `Ran 238 tests in 278.963s`, `OK (skipped=1)` |
| `test_aresos_prism_start` | `run-one` | `Ran 22 tests in 13.497s`, `OK` |
| `test_after_update` | `run-one` | `Ran 101 tests in 15.550s`, `OK` |
| `test_aresos_settings` | `run-one` | `Ran 27 tests in 0.386s`, `OK (skipped=2)` |
| `test_aresos_indicator` | `run-one` | `Ran 24 tests in 0.347s`, `OK` |

The nine modules ran 802 tests with 799 passes and 3 skips.
The skips require a user systemd manager or a private namespace for settings integration.

The switchless sweep ran 80 cases and 43,469 endings with its 25 D3 and 31 R3 observations.
The marked-image sweeps printed the following.

- Picture sweep 14 cases, 570 first and 3410 second replays.
- World off sweep 17 cases, 2220 first and 22456 second replays.
- World on sweep 42 cases, 1736 first and 21884 second replays, 318 distinct release 29 round trips.

The first full sweep ran 12 tests in 94.343s and printed
`FAILED (failures=13)`. Its reply assertion still expected full memory
for an unreadable sample, including when an ordinary repeat echoed
the unreadable reading that established the wait. The assertion now
requires the unreadable wording and its explicit override in those
cases. The crash cuts, write order, and launch checks are the same.

Compiling the supervisor and both changed Python test modules passed.
The closing size check found no file over 500 MB in `.work/`.

`rebind.py pending` printed
`pending: 20 bound files differ from the active bindings, 0 removed`.
All 20 binding digests match the checkout. `git diff --check` passed.

## Design readings and limits

**After the confirming review, by the lead (Claude):** sections 5, 6 and 8 of the design now say what the
code does, section 13 has limit 35, and two tests hold what REVIEW-F2 found untested: `world on` while the
system really stops, and a shutdown over a wait with a held lock. The supervisor's bytes did not change.

**PLAN-GAP.** Sections 5 and 7 describe `retry` as the shutdown recheck,
which creates the dead end under Picture. The final brief adds
`world on` to that same check. Sections 6 and 8 describe an ordinary
repeat as reporting the current wait and any missing sample as full
memory. The ordinary repeat still reports the current wait. A disk
error or a newly disproved shutdown now lets it take a fresh sample,
and a missing or unusable reading gets the unreadable-pressure text.

**JUDGMENT-CALL.** Section 5 restores the old choice when a called-off
stop leaves a game running. With a waiting choice and no managed launch,
the request writes only the closed choice if the lock prevents a
confirmed stop. This avoids opening a stop record for a launch that was
never seen, and keeps any already-durable cancellation. The sign-in
cover preference lives in the current supervisor. Bringing it across
replacement would require retaining new information with the wait,
whose stage is specified to retire the sign-in window. An inherited
wait therefore follows the existing cover policy.

Physical power loss around settings directory sync remains the least
certain durability case. The tests model the old and new names and use
fake process, memory and systemd evidence. Prism's real sign-in
visibility and the boot, home and search checks remain for 372g.
The four documented limits stay with their existing behavior. The lead's
fresh review of these fixes comes before the 372g VM pass.

# 372e and 372f, after the review

## Reproduced before changing the supervisor

On the reviewed branch, `nice -n 15 bash .work/372/sweep-runner.sh test_aresos_guardian`
ran 286 tests in 3.674s and printed `FAILED (failures=8)`. The reproduction commit
is `fdbdba17`.

| Finding | What failed |
|---|---|
| S1 | The first settings rename failed and the fake clock advanced a minute. There was still only one attempt. |
| S2 | An exit-0 JVM left a stop record before its report, in the original supervisor and after replacement. |
| S3 | The confirmed lock overrun said to wait for Minecraft to close. The unconfirmed shutdown also claimed a pick was pending after closing the record. |
| K1 | A failed takeover kept the old record and later applied Picture, despite saying the style was not changed. |
| K2 | A logout taken over by a plain stop said only “Not logged out.” |
| K3 | A stop over an earlier login's pending end left the current login with no durable `closed` choice. |

## Done

- A proven exit with a pending Picture pick checks the lock and retries a failed write every minute. The
  next automatic attempt is a replay. The pending messages follow the lock, the failed write or the unrecorded
  close. A durable Picture setting is reported as saved even if closing its stop record fails.
- A pick arriving before the owner's quit report settles that report first and then takes the empty-game path.
  An overrun distinguishes a confirmed pick waiting for the lock from an unconfirmed close. A failed
  takeover describes the older pending pick, a converted logout explains why to ask again, and a stop writes
  this login's `closed` when an earlier login still owns the pending pick.
- The settings writer stops the first-write ancestor sync at a directory the caller cannot open for
  reading. The replay logs discarded invalid entries after the settings write succeeds.
- The same minute timer retries a failed wait consumption or a replacement's failed settings-directory
  sync. It uses a fresh PSI sample and respects cancellation, latches and session teardown. The attempt that
  failed to save a new Minecraft pick asks the owner to repeat the pick. That explicit write can repair
  unreadable settings. A replacement follows the style it reads.
- **Taken out again by the lead (Claude) after this round:** a check that made a replacement write its state durably
  before any start, because it could see a consumed `waits` whose write was never confirmed. Only a power cut can undo
  that write, and the wait has then expired with its login. The check could only withhold a start on a full disk. The
  test from 372f is back as it was, and the row "on-no-state-confirmation" below is gone with the code.
- Section 13 records K4, K5, K6 and the temporary logout refusal. Limits 22 and 25 give `stop` as the way
  back when systemd confirms that the session is staying up.

## Verified

Each module ran alone with `nice -n 15 bash .work/372/<runner>.sh <module>`.

| Module | Runner | Printed result |
|---|---|---|
| `test_aresos_crash_sweep` | `sweep-runner` | `Ran 12 tests in 104.111s`, `OK` |
| `test_aresos_stop_timelines` | `sweep-runner` | `Ran 7 tests in 4.377s`, `OK` |
| `test_aresos_guardian` | `sweep-runner` | `Ran 299 tests in 3.689s`, `OK` |
| `test_aresos_guardian_loop` | `run-one` | `Ran 58 tests in 145.550s`, `OK` |
| `test_aresos_desktop` | `run-one` | `Ran 237 tests in 281.477s`, `OK (skipped=1)` |
| `test_aresos_prism_start` | `run-one` | `Ran 22 tests in 12.907s`, `OK` |
| `test_after_update` | `run-one` | `Ran 101 tests in 14.493s`, `OK` |
| `test_aresos_settings` | `run-one` | `Ran 27 tests in 0.374s`, `OK (skipped=2)` |
| `test_aresos_indicator` | `run-one` | `Ran 24 tests in 0.369s`, `OK` |

The nine modules ran 787 tests with 784 passes and 3 skips.

The switchless sweep retained 80 cases and 43,469 endings including 25 D3 and 31 R3 observations.
The Picture sweep ran 14 cases and 570 first and 3,410 second replays. The world-off sweep ran
17 cases with 2,220 first and 22,429 second replays. The world-on sweep ran 42 cases with
1,736 first and 21,348 second replays and 318 release 29 round trips.

The three environment skips require a user systemd manager or a private namespace for settings
integration. Python parsing and `git diff --check` passed. The pending release command reported
`pending: 18 bound files differ from the active bindings, 0 removed`. All 18 digests matched the checkout.
The closing size check found no file over 500 MB in `.work/`.

## Mutations

Each variant used the same isolated runner as the control, with one replacement file at a time in `.work/372`.
The table follows the order of the review's fifteen survivors. For S2 the variant restores the reviewed
condition so it tests the regression in the fixed code.

| Variant | Detecting test or reason for removal | Printed result |
|---|---|---|
| m2 Plain close keeps `unresolved` | `test_published_plain_close_clears_unresolved_for_a_known_launch` | `FAILED (failures=1)` |
| m4 Styled close omits a failed hand-off | `test_failed_handoff_in_a_styled_stop_is_counted_once` | `FAILED (failures=1)` |
| m5 Style commit keeps the accounted `unresolved` | `test_style_close_clears_the_accounted_unresolved_end` | `FAILED (failures=1)` |
| m8 Shutdown over a pending end records no kind or block | `test_shutdown_over_a_pending_end_keeps_kind_and_publishes_block` | `FAILED (failures=1)` |
| m9 Overrun omits its duplicate lock timer | Removed. `close_record()` already makes the lock check due, and the active stop defers it until the caller is answered. `finish_pending_style()` rearms only while the lock is unavailable. | No variant needed |
| m10 Failed takeover loses the older pick | `test_failed_takeover_keeps_older_pick_and_says_it_is_pending` | `FAILED (failures=1)` |
| m11 Session end over an overrun keeps the old kind | `test_a_session_end_updates_an_overrun_kind_before_blocking` | `FAILED (failures=1)` |
| m12 Resumed stop forgets its style | `test_resumed_stop_tells_joining_caller_that_picture_is_home` | `FAILED (failures=1)` |
| m13 Takeover retains restart or logout | `test_ready_adopted_game_fresh_save_takes_over_style` | `FAILED (failures=2)` |
| m14 Inherited confirmation skips the new durable write | `test_replacement_syncs_the_open_confirmation_before_publishing_picture` | `FAILED (failures=1)` |
| m15 Confirmation learned at exit reaches Picture before reaching disk | `test_confirmation_first_learned_at_exit_is_on_disk_before_picture` | `FAILED (failures=1)` |
| m18 Adoption clears records under an open pick | `test_adopting_under_picture_preserves_records_while_the_pick_is_open` | `FAILED (failures=1)` |
| m22 OFF quit keeps the unaccepted Prism launch | `test_off_quit_retires_prism_before_its_wrapper_has_been_accepted` | `FAILED (failures=1)` |
| m25 Pick races the old quit report | `test_pick_during_own_quit_waits_for_the_report` | `FAILED (failures=2)` |
| m26 Boot settlement proceeds through a pending end | `test_guard_record_waits_for_the_pending_style_end_at_boot` | `FAILED (failures=1)` |

Additional variants exercised this round’s retry and first-write changes.

| Variant | Detecting test or reason for removal | Printed result |
|---|---|---|
| off-no-retry Failed Picture write never retries | `test_failed_end_style_retries_by_itself_once_per_minute` | `FAILED (failures=2)` |
| on-forget-retry Failed wait consumption stops sampling forever | `test_consumption_error_retries_with_a_fresh_sample_and_no_inherited_override` | `FAILED (failures=2)` |
| on-reuse-override Retry inherits the failed request’s override | `test_consumption_error_retries_with_a_fresh_sample_and_no_inherited_override` | `FAILED (failures=1)` |
| settings-sync-write-only First write tries to sync a write-only ancestor | `test_first_write_skips_sync_of_a_write_only_ancestor` | `FAILED (failures=1, skipped=2)` |

Removing only the direct wait callback left the overdue normal sampler active after the timer released it, so that variant passed all 299 guardian tests.

## Design readings, limits and what remains

Section 6's overrun sentence assumed Java was still present. The lock sentence covers the interval after
exit. Section 6 and the earlier progress chapter treated a visible removal of `waits` as enough for a
successor to start. The successor now confirms that state durably before launch. The relevant prior state
can be indistinguishable from an ordinary owed start, so the confirmation also applies to a marked-image
replacement with no choice when it would accept such a start. Its clock only retries an owed start while
that state still applies.

The minute replay completes a pending end or retries a safe admission step. The initial setting write for
a new Minecraft pick stays an explicit repair. For a failed stop-record close after the Picture setting
was synced, the reply names the recorded style and the remaining close write separately.
K7 preserves first writes through a write-only ancestor. The entry in that ancestor
cannot be synced by this writer, so section 6’s ancestor sync assumes read access.

The least certain part is actual power loss between rename and directory sync. File fault injection and
successor boots exercise the two surviving images. Real storage and the native home still need the VM pass.
Next are the fresh review of 372f with these fixes, then the 372g VM pass.

# 372f

## Durable writes for world on

A replacement below has the same labwc. A boot has a new login. A dead caller may receive no reply.

| Boundary | What the replacement finds and does | Boot immediately afterwards | What the owner heard | Test |
|---|---|---|---|---|
| Before staging | The previous style, choice and window still govern. Adopt a live game or settle an accepted wrapper. A start still owed before wrapper acceptance can reissue its Prism command. | Apply the saved style and any latch. | Already running or starting if a launch exists. Otherwise no success yet. | Sweep from off, quit and waits. Guardian launch and hand-off cases. |
| Write the current login's waits and remove the superseded window/deadline together. Sync state file and directory. | Picture discards the stage. Minecraft holds the wait behind any latch. | Picture stays. Minecraft follows login policy. | No success. A staging failure identifies the unconfirmed request and leaves settings alone. | Sweep state cuts and failed stage. |
| Merge Minecraft into settings, sync the file, rename and sync its directory and any newly created directory entries. | Before rename the old style applies. Afterwards visible Minecraft plus waits requires a fresh sample. A visible Picture drops waits. | Either surviving style applies. Missing settings default to Minecraft. | On failure report the readable style and uncertain durability. Keep waits and start nothing. | Four power-loss pairs, settings failure before rename and at directory sync. |
| Check admission after the style commit. No write for high, old or missing pressure, or for a latch. | Minecraft with waits, or the latch's recovery window. Start with no reading after replacement. | Old waits expires. A surviving latch opens its window. | Memory is nearly full, or the existing fault. | Pressure boundaries, latch table and double replacements. |
| Consume waits durably before door 1. | Before consumption it waits. Once consumed a start is owed. An existing accepted hand-off or live game takes precedence. | Ordinary Minecraft boot, subject to latch. | Starting or the door's reason. A failed consumption reports uncertainty and withholds this start. A replacement can see the consumed choice after rename even if the directory sync failed. | Sweep before/after consume and before/after Prism. Guardian disk failures. |

## Cancellation and consumption of the wait

| Event and write order | Same-login replacement, including a second death | New login or reboot | What the owner heard | Test |
|---|---|---|---|---|
| world off writes closed, then durably writes Picture | Closed before the style, OFF (off) after it. | Surviving style governs. | The waiting start was cancelled, plus the outcome of the pick. | Off after wait sweep and timeline. |
| stop writes closed before its reply | OFF (quit), even past the sampler's due time. | Minecraft login policy. | The waiting start was cancelled. A disk failure reports uncertainty. | Stop-after-wait cuts. |
| restart consumes waits before the requested launch | Wait before consumption, owed start after it. | Minecraft login policy. | Started, already starting or the reason for refusal. A confirmed style lets a later restart retry a failed consumption. | Restart-after-wait cuts. |
| retry consumes waits before the requested launch | Same as restart. Retry over a stuck live game clears only its window. | Minecraft login policy, subject to the latch. | Start result or window cleared. | Retry cuts, live stuck retry and killed latch. |
| accepted logout writes closed before publishing the block | Replacement settles logout. Closed holds until labwc ends. A refused logout preserves waits. | Minecraft login policy. | Cancellation and whether logout happened. A failed write reports an unconfirmed cancellation. | Logout cuts. |
| shutdown writes closed before publishing the block | Current evidence decides STOPPING or closed. The wait cannot revive. | Minecraft login policy. | Cancellation and shutdown result if the caller survives. | Shutdown cuts. |
| Five-second sampler reads memory. Only fresh clear pressure consumes waits, before launch | Wait or owed start according to consumption. | Minecraft login policy. | Initial wait reply. Status shows the resulting state. | Sample cadence, boundaries, admission and later crash. |
| --anyway consumes the request, never stores an override | Before consumption still waits for a new sample. Afterwards owes one start. | Minecraft login policy. | Start result or the existing latch. | Override sweep and consumption failure. |
| Replacement in a wait writes no admission until its own first clear sample | A second replacement starts its own five-second clock. | Old wait expires. | Existing wait via status. | Successor cuts and no inherited reading. |
| New labwc or reboot ignores the old key | Same new-login rules on a second replacement. | Picture or Minecraft login policy, including latches. | State of this login. | Four power-loss pairs and kept-runtime login change. |

## Built

The marked image accepts `aresos-desktop world on [--anyway]` through the existing world socket operation.
Staging replaces the current window or deadline with a login-bound wait. The settings writer merges Minecraft
and syncs the file and directory. Admission consumes the wait with a second durable state write. The ordinary
start then handles pins, provisioning, the lock, the guard, and first setup.

The request and the five-second timer use the same `admit()`. It dates the PSI read with the supervisor's
monotonic clock. The read must finish within ten seconds and return a value between zero and ten percent,
inclusive. Status, helper traffic, Play in Prism and an ordinary repeat during a wait take no sample.
The request, sampler, retry and restart respect the app in front. Retry retains its existing clear-minute check
after a memory kill. The helper reports the world as off and keeps search available.

The guardian and socket tests exercise the owner replies, all eight latch reasons, both doors, first setup,
a late quit, an accepted wrapper through two replacements, and failures at rename and directory sync.
The sweep follows the writes owed by the live request and checks them against each surviving image.
It reboots each generation and changes labwc with the runtime folder kept. Each distinct surviving
state/settings pair also goes through the file readers and writers from the qualified release 29 image
source at `6731aafe`, including a return with and without a settings write there.
The timelines cancel a wait on either side of replacement and replay a crash after admission.
The after-update test now exercises its due run for all three OFF reasons, including a dormant latch in Picture.

## Recovery details found during implementation

| Cut or request | What the table means in the running supervisor |
|---|---|
| Settings rename visible, directory sync uncertain | The writer reports the readable style, keeps waits and suspends the sampler. Repeating the pick retries the settings write. A same-login replacement seeing Minecraft completes the directory sync before admitting or acknowledging the wait. |
| State rename visible, consumption sync failed | The caller hears that the start could not be confirmed. This supervisor keeps the wait and starts nothing. A replacement that sees the consumed choice owes a start. With working storage again, retry or restart can consume the wait if the style was confirmed. |
| A cancellation cannot be recorded | The reply reports uncertainty. A later supervisor can still find the old wait. When a close joins a restart waiting for the old lock, both callers hear about cancellation and the dropped restart. |
| An admitted launch has reached Prism, before a wrapper replies | Section 5 row 2 lets a replacement reissue the launcher command. One game can take the hand-off. An extra wrapper is refused over that JVM and again after its quit. The process-count distinction matters when judging duplicate starts. |
| A live JVM or a hand-off already exists | Report the existing game or start and keep the settings. When exit has been seen and accounting is still pending, report the close and ask for the pick again afterwards. |
| A wait from a marked image reaches a published image | Ignore it at startup and omit it on the next ordinary state write. The world command still gives the 372e refusal and B5 keeps its original pressure rule. |

## Verification

All runs used the supplied isolated runners, one named module at a time. Each command below was
`nice -n 15 bash .work/372/<runner>.sh <module>`. The final sweep also ran after the published-image and
disk-recovery changes at `f1ac6ee3`.

| Module | Runner | Printed result |
|---|---|---|
| `test_aresos_crash_sweep` | `sweep-runner` | `Ran 12 tests in 103.682s`, `OK` |
| `test_aresos_stop_timelines` | `sweep-runner` | `Ran 7 tests in 4.351s`, `OK` |
| `test_aresos_guardian` | `sweep-runner` | `Ran 279 tests in 3.567s`, `OK` |
| `test_aresos_guardian_loop` | `run-one` | `Ran 58 tests in 142.490s`, `OK` |
| `test_aresos_desktop` | `run-one` | `Ran 237 tests in 280.558s`, `OK (skipped=1)` |
| `test_aresos_prism_start` | `run-one` | `Ran 22 tests in 12.956s`, `OK` |
| `test_after_update` | `run-one` | `Ran 101 tests in 14.190s`, `OK` |
| `test_aresos_settings` | `run-one` | `Ran 26 tests in 0.342s`, `OK (skipped=2)` |
| `test_aresos_indicator` | `run-one` | `Ran 24 tests in 0.341s`, `OK` |

The nine modules ran 766 tests. There were 763 passes and three environment skips. The desktop JVM scope
case requires a user systemd manager and the two settings command cases require their own private namespace.
The switchless sweep retained 80 cases and 43,469 endings, including its 25 existing D3 and 31 R3 observations.
The Picture and world-off sweeps retained 570 / 3,410 and 2,220 / 22,456 first / second replays respectively.
World on covered 42 cases, 1,736 first replays and 21,884 second replays. Across those cases the sweep ran
318 release 29 round trips, crossing each distinct state/settings pair in its case with read-only settings
and a release 29 settings write. The timelines retained 1,200 seeded histories, seven examples, 80 Picture
histories and 80 world-off histories, and added both cancellation orderings and an admitted crash in backoff.

During development, the first guardian run reported 270 tests and one failure. Its old marked-image assertion
expected on to be unavailable. It now checks the actual invalid `world on --style picture` combination.
Intermediate guardian runs reported 275, 276 and 278 tests, all OK. The first timeline run reported 7 tests
in 4.466s, OK. The first desktop and loop runs reported 237 tests in 357.032s, OK (skipped=1), and 58 in
143.750s, OK. The isolated `ARESOS_SWEEP_CASE='world on'` development run reported 12 tests in 36.966s, OK,
before the additional new-login and rollback replays. The preceding full sweeps reported 12 tests in 105.126s
and 103.860s, both OK.

`python3 reviews/27-first-update-release/rebind.py pending "372f stages world on before committing Minecraft, consumes a memory wait durably before launch, and keeps published images on the existing start policy"`
printed `pending: 18 bound files differ from the active bindings, 0 removed`. The updated supervisor digest
matches its checkout bytes. `git diff --check` passed. The closing size check found no file over 500 MB in
`.work/`.

## Mutation evidence

Each variant replaced only the supervisor through the provided runner's read-only bind. Each ran
`nice -n 15 bash .work/372/sweep-runner.sh test_aresos_guardian` with `ARESOS_SWEEP_DESKTOP` naming the
single variant in `.work/372`. The unchanged control passed all 279 tests. The table gives one detecting
test per variant and the module's actual failure totals. An earlier pass caught all 22 initial variants
with the 276-test control, including recognizing waits on an unmarked image.

| Change to the supervisor | A detecting test | Module result |
|---|---|---|
| Write settings before staging the wait | `test_on_fails_after_settings_rename` | `FAILED (failures=2, errors=2)` |
| Stage with rename only | `test_failed_stage_never_changes_settings` | `FAILED (failures=2)` |
| Ignore failed staging | `test_failed_stage_never_changes_settings` | `FAILED (failures=1)` |
| Consume before sampling | `test_consumption_failure_withholds_all_four_requested_starts` | `FAILED (failures=1, errors=17)` |
| Enter door 1 before consumption | `test_order_and_durability_for_an_admitted_start` | `FAILED (failures=1)` |
| Consume with rename only | `test_consumption_failure_withholds_all_four_requested_starts` | `FAILED (failures=8)` |
| Start after failed consumption | `test_consumption_failure_withholds_all_four_requested_starts` | `FAILED (failures=2)` |
| Start after the style write fails | `test_on_fails_after_settings_rename` | `FAILED (failures=2)` |
| Accept a clear sample older than ten seconds | `test_sample_age_and_value_boundaries` | `FAILED (failures=1)` |
| Reject a sample at exactly ten seconds | `test_sample_age_and_value_boundaries` | `FAILED (failures=1)` |
| Treat missing pressure as clear | `test_sample_age_and_value_boundaries` | `FAILED (failures=1)` |
| Admit pressure above ten percent | `test_consumption_failure_withholds_all_four_requested_starts` | `FAILED (failures=18)` |
| Sample immediately on replacement | `test_replacement_samples_only_after_five_seconds` | `FAILED (failures=1)` |
| Sample on an ordinary repeat | `test_status_helper_wrapper_and_repeat_do_not_take_a_sample` | `FAILED (failures=1)` |
| Ignore the request override | `test_first_home_still_uses_setup` | `FAILED (failures=8, errors=1)` |
| Reset the latch during staging | `test_all_latches_survive_on_and_override` | `FAILED (failures=9)` |
| Let door 1 pass a wait | `test_status_helper_wrapper_and_repeat_do_not_take_a_sample` | `FAILED (failures=1)` |
| Give Play the ordinary quit reply | `test_status_helper_wrapper_and_repeat_do_not_take_a_sample` | `FAILED (failures=1)` |
| Discard a restored wait | `test_failed_wait_cancellation_makes_no_durable_promise` | `FAILED (failures=4)` |
| Copy an inherited wait back on a published image | `test_no_switch_ignores_waits_and_refuses_override` | `FAILED (failures=1)` |
| Keep refusing explicit retry after storage recovers | `test_explicit_start_can_retry_a_failed_consumption_after_storage_recovers` | `FAILED (failures=2)` |
| Omit the cancellation when a stop joins a restart | `test_stop_joining_a_restart_blocked_on_the_old_lock_cancels_the_wait` | `FAILED (failures=1)` |
| Skip the replacement settings-directory sync | `test_replacement_completes_the_visible_style_sync_before_admission` | `FAILED (errors=1)` |
| Stage another request over running Java | `test_preserve_prism_wrapper_and_live_java` | `FAILED (failures=1)` |
| Retain the window superseded by staging | `test_order_and_durability_for_an_admitted_start` | `FAILED (failures=1)` |

## Design readings and limits

Section 6 allows an explicitly stored Minecraft setting to skip a rewrite. A new pick here always goes through
the existing durable settings writer, including when Minecraft was the previous style. An ordinary repeat during
an established wait reports that wait. This keeps all explicit repairs on the same writer.

The brief's “one start” and section 5 row 2 need different counts for launcher commands and accepted games.
The pre-wrapper test observes two Prism commands across a supervisor death and one accepted JVM. The wait is
consumed once. A crash of the admitted JVM then earns its own restart deadline. The 372e assertion that a marked
image refuses turning on was specific to that intermediate step. The published-image refusal remains covered.

**JUDGMENT-CALL.** Section 6 says to keep an existing launch. A pick during that launch returns its status and
leaves the style alone, including for a game adopted under Picture. Staging another wait over that live game
would change what its later exit means. The brief leaves the interval between a reported exit and completed
accounting open. The request returns a closing message there and leaves a new pick to the owner.

Physical power loss in the rename-to-directory-sync interval is the least certain part. The sweep models both
surviving names and exercises the real write order with injected failures. The 372g VM pass is next for the
boot, native home, search and real game hand-off. The helper's new screens field and toast belong to package 7.

# 372e

## Durable writes and recovery

This table was written before changing the supervisor. A replacement can itself die at any boundary. An unanswered socket request makes no promise. A reboot loses Java, the wrapper lock and the old login's choice.

| Write or boundary | What survives | Successor action | What the caller has heard | Test |
|---|---|---|---|---|
| Before accepting off | Original settings and state | Adopt Java, settle a hand-off, or follow normal login policy | No answer | Off sweep, entry |
| Open ordinary stop and set this login's closed in one durable state write | Launch, login, original start time, requested Picture, no save mark | Adopted live Java cancels a cancellable stop and clears its choice in the close write. A resumed shutdown follows current evidence. At boot latch unsaved. | No answer | Open cut and power-loss pairs |
| Save refused or timed out before SIGTERM | Called-off record and previous choice in one write | Live game runs on. A final shutdown closes unsaved. A game already gone leaves unsaved. | Reason the style stayed as it was | Refusal and joined shutdown |
| Save result and SIGTERM mark in one durable write, then deliver signal | Confirmed or unconfirmed close, original deadline and pick | Adopt and wait the remaining time. No automatic resend. A reboot proves exit, then check lock. | No answer | Both sides of signal, failed watch, double replacement |
| Java exits, wrapper reports, then releases lock | Runtime identity or matching exit facts, open stop | Establish exit and positively observe free lock. While held or unknown keep pick open and both doors shut. | At 60 s a confirmed caller hears “Your home changes when Minecraft has closed.” | Late exit, lock overrun and sweep |
| Create missing settings directories and sync their entries in their parents. Sync temporary file, rename, sync settings directory | Before rename, old or missing file. Before directory sync either version may survive power loss. Stop still open. | With proofs, repeat durable write. A replay encountering an unreadable whole file preserves bytes and closes without applying the pick. Explicit pick may repair it. | Failure identifies what closed and what could not be confirmed | Write faults and power-loss pairs |
| Refresh supervisor style, account launch and close record durably, then retire runtime identity | Picture plus open or closed record | Replay open record, never repeat accounting. Closed record is history. | Success only after close. Failed close can be finished by repeating pick. | Record-close fault, sweep |
| Clear this login's superseded records as Picture takes effect | Picture wins even if cleanup has not happened | Rest in Picture or STOPPING with evidence | Picture is home | Replacements at rest |
| No game, no hand-off and positively free lock | First closed alone, then durable settings, no new stop | Between writes this login is closed and another login follows Minecraft. After sync Picture holds across logins. | No success before both writes | Empty pick, due restart and reboot pairs |

## Requests that join a styled stop

| Request | Before SIGTERM | After mark within 60 s | After 60 s | What survives, recovery and answer | Test |
|---|---|---|---|---|---|
| stop | Join same save | Join remaining close | Join settled result immediately, may resend to verified Java | Same record, save and style. No start. Caller learns save, close and any pending change. | Stop join sweep, all three times |
| logout | Join without opening logout | Same close, no new logout | Immediate outcome | Style stays. No revival of logout on replacement. Caller hears whether logout happened. | Logout join sweep, all three times |
| restart | Join, owe no start | Join, owe no start | Immediate outcome, owe no start | Style stays. Caller hears that Minecraft is not started again. | Restart join sweep, all three times |
| shutdown | Write changed kind before admission block. Same save deadline. | Same mark and remaining time | Record final kind and block. No second waiting budget. | Confirmed save applies Picture after proofs. Otherwise old style and unsaved. Re-evaluate shutdown on replacement. | Shutdown join sweep, marked and unmarked power-loss pairs |
| New request after replacement, ready Java with no observed signal delivery | Fresh ordinary save takes over the old style in the opening write | New save's mark governs close | Old confirmed save cannot vouch for subsequent play | A fresh failure keeps old style. Restart cannot acquire a launch over a pending pick. | Ready-game takeover |
| world off or on | Refuse competing switch | Refuse competing switch | Still refuse while Java or the lock is present. Same explicit pick can finish a failed write once both proofs hold. | Original pick stays intact. Refusal names the reason. | Repeated pick and both doors |

### Corrections from the implementation

- Java's proven exit stays in memory while the runtime file retains its PID and start ticks. A replacement repeats the identity check. The wrapper's exit status describes how it ended. Even if the status arrives before the pidfd event, a styled request checks the live process before treating it as gone.
- At step 4, a replacement can see the previous writer's state rename before its directory sync. It writes the open confirmation durably again before committing Picture. The same write stages a confirmation first learned at exit, such as a wrapper proving that Java never ran. A reboot finding an unconfirmed styled stop keeps Minecraft and latches unsaved, including when a separate old exit file describes a failed hand-off.
- An expired close can be waiting solely for the wrapper lock. The home and search are available while it waits. Its caller learns that Minecraft closed and that the home change is pending. A confirmed save, exit and free lock also apply Picture if Java's exit status was disorderly. The reply reports the actual close.
- A failed settings rename or settings directory sync keeps the open stop and runtime identity. The reply names the visible setting and the durability failure. A failed state close after a successful settings sync reports that Picture is home and that the close needs recording. Repeating the pick checks the lock and finishes the write. A missing settings file starts from the defaults. A dangling settings link is an unreadable entry and survives replay.
- The no-game stage writes only the choice. This login's kept window or deadline is cleared after the style is durable. A foreign login's disposition survives this cleanup.
- A wrapper can arrive after the previous game's quit report but before its pidfd callback. Settling the exit inside that socket request can change the state to OFF. The final admission check reads the resulting state too.

## Built

- `aresos-desktop world off [--style picture]` uses the socket operation `world` with `action` and an optional `style`. The supervisor validates the pick. The unmarked image refuses `world` and keeps its quit window. On the marked image `world on` explains that starting the world from home is unavailable. Retry and restart can still explicitly reopen OFF (quit).
- A styled stop uses the existing lid, save, signal and deadline machinery. A shutdown may change its kind. Its launch, login, save and start time survive joins. A later exit or unlock can finish the original pick after all the waiting callers have gone. Both start doors refuse while that work is pending.
- The settings program owns reading, merging and durable writing. An explicit pick can repair unreadable contents. Automatic replay preserves them, logs why and retires the stop. One invalid entry does not prevent merging the valid settings.
- The guardian exercises the six power-loss pairs, injected rename, directory-sync and state-close failures on temporary files, the accepted wrapper hand-off, a failed PID watch, a lock with unknown status, a fresh-save takeover and both start doors. The loop exercises the command, socket, helper and native home with isolated stand-ins. The off sweep checks save, exit, lock release, the stored style, accounting, starts and replies, including a reboot after each successor cut. The timelines put off among the requests arriving around an exit, another stop or a replacement.

## Verification on the final code

After the quota interruption, all nine modules ran again serially at `52f6bb4d`. Each command was
`nice -n 15 bash .work/372/<runner> <module>`. The runners used isolated homes, an open confirmed styled record in
the sandbox home, and a private runtime directory. Cases with their own temporary homes supplied their own records.
The switchless guardian case placed the record in its supervisor's actual fixture, verified that the record
closed and the Minecraft start proceeded, and checked both world-command refusals. Only feature cases supplied the image marker.

| Module | Runner | Fresh result |
|---|---|---|
| `test_aresos_crash_sweep` | `sweep-runner.sh` | `Ran 11 tests in 57.369s`, `OK` |
| `test_aresos_stop_timelines` | `sweep-runner.sh` | `Ran 5 tests in 4.302s`, `OK` |
| `test_aresos_guardian` | `sweep-runner.sh` | `Ran 253 tests in 3.368s`, `OK` |
| `test_aresos_guardian_loop` | `run-one.sh` | `Ran 57 tests in 140.971s`, `OK` |
| `test_aresos_desktop` | `run-one.sh` | `Ran 237 tests in 285.416s`, `OK (skipped=1)` |
| `test_aresos_prism_start` | `run-one.sh` | `Ran 22 tests in 12.996s`, `OK` |
| `test_after_update` | `run-one.sh` | `Ran 101 tests in 15.881s`, `OK` |
| `test_aresos_settings` | `run-one.sh` | `Ran 26 tests in 0.349s`, `OK (skipped=2)` |
| `test_aresos_indicator` | `run-one.sh` | `Ran 24 tests in 0.428s`, `OK` |

The modules ran 736 tests, with 733 passes and 3 environment skips. The desktop JVM scope test needs a user systemd
manager. The two settings integration tests need their private namespace. The switchless sweep retained
80 cases and 43,469 endings, including its existing 25 D3 and 31 R3 observations. The Picture sweep retained
14 cases, 570 first replays and 3,410 second replays. The new off sweep ran 17 cases, 2,220 first replays and
22,456 second replays. The timeline module ran 1,200 seeded histories, seven examples, 80 Picture histories
and 80 histories with world off.

## Mutation evidence

After the two unchanged control modules passed, each variant ran on its own with the same runner and module.
The 25 supervisor variants used `ARESOS_SWEEP_DESKTOP=<variant>` with `test_aresos_guardian`.
The three settings variants used `ARESOS_372_SETTINGS_VARIANT=<variant>` with `test_aresos_settings`.
Each ran the control's full test count and reported a failure in the test named below. All 28 results come
from runs after the interruption.

| Variant | Change | Test that detected it |
|---|---|---|
| 1 | Split the choice from the open record | `test_write_order_through_exit_lock_style_sync_accounting_and_reply` |
| 2 | Omit the style from the opening write | `test_write_order_through_exit_lock_style_sync_accounting_and_reply` |
| 3 | Ask for the save before opening the record | `test_write_order_through_exit_lock_style_sync_accounting_and_reply` |
| 4 | Send SIGTERM before recording it | `test_write_order_through_exit_lock_style_sync_accounting_and_reply` |
| 5 | Publish Picture before Java exits | `test_write_order_through_exit_lock_style_sync_accounting_and_reply` |
| 6 | Publish Picture before the lock is free | `test_write_order_through_exit_lock_style_sync_accounting_and_reply` |
| 7 | Close the record before writing Picture | `test_write_order_through_exit_lock_style_sync_accounting_and_reply` |
| 8 | Omit the launch from final accounting | `test_write_order_through_exit_lock_style_sync_accounting_and_reply` |
| 9 | Clear the runtime PID before lock release | `test_write_order_through_exit_lock_style_sync_accounting_and_reply` |
| 10 | Replace unreadable settings during replay | `test_replay_preserves_broken_bytes_then_explicit_pick_replaces_them` |
| 11 | Lose Picture when a fresh save takes over | `test_ready_adopted_game_fresh_save_takes_over_style` |
| 12 | Stop polling the lock after exit | `test_lock_overrun_keeps_both_doors_shut_and_finishes_without_a_caller` |
| 13 | Open the wrapper door while the pick is pending | `test_both_doors_refuse_at_boot_while_waiting_for_a_foreign_lock` |
| 14 | Allow a default start over an open pick | `test_both_doors_refuse_at_boot_while_waiting_for_a_foreign_lock` |
| 15 | Show the old recovery window on a marked image after quit | `test_off_quit_closes_wrapper_and_accepts_explicit_starts` |
| 16 | Apply a styled record on a switchless image | `test_published_image_settles_record_and_refuses_world` |
| 17 | Write Picture when staging the empty stop failed | `test_no_game_must_stage_closed_before_writing_picture` |
| 18 | Forget the open record after the close write fails | `test_failure_at_record_close` |
| 19 | Remove the overrun promise | `test_lock_overrun_keeps_both_doors_shut_and_finishes_without_a_caller` |
| 20 | Answer success after a failed style write | `test_failure_at_settings_directory_sync` |
| 21 | Promote a stale exit file to a save confirmation at boot | `test_power_minecraft_open_unconfirmed_stop` |
| 22 | Treat a socket exit report as proof while Java lives | `test_exit_report_alone_cannot_commit_style_over_live_java` |
| 23 | Omit the directory sync for the SIGTERM mark | `test_write_order_through_exit_lock_style_sync_accounting_and_reply` |
| 24 | Skip the OFF check after the incoming wrapper settles the quit | `test_next_wrapper_settles_a_quit_before_its_own_admission` |
| 25 | Erase the kept window while staging an empty stop | `test_no_game_stages_only_closed_and_picture_cleans_only_this_login` |
| 26 | Omit parent-directory sync on the first write | `test_first_write_makes_new_config_and_settings_folders_durable` |
| 27 | Sync the settings directory before the rename | `test_the_new_file_is_written_beside_it_flushed_and_renamed_into_place` |
| 28 | Overwrite a dangling settings link on replay | `test_only_an_explicit_pick_can_replace_a_dangling_settings_link` |

The release command `python3 reviews/27-first-update-release/rebind.py pending` with the 372e change summary
reported `pending: 18 bound files differ from the active bindings, 0 removed`. Checkout verification matched all
18 pending bindings. Python source parsing and `git diff --check` passed. No file over 500 MB remained under `.work/`.

## Design readings and limits

Section 4 described a settings writer that stopped at rename. This checkout already synced the containing directory. The addition makes newly created directory entries durable too. Section 6's generic post-SIGTERM rule and section 13's limit 5 differ for a ready, adopted game. This build follows the 372e brief and limit 5. A fresh request carries the style into a new save. If that save is refused, Minecraft keeps running and the old style stays. An earlier confirmation cannot cover subsequent play.

The local evidence models process death, login replacement, power loss on either side of directory sync, and current systemd evidence. It does not measure storage-controller behavior during actual power loss or the appearance of the owner's session. Next are 372f's world-on request, waiting start and admission, then the 372g VM pass. The live-view check and settings-folder lock remain package 7 work.


# 372d

**After the fix round, by the lead (Claude):** the supervisor looks for the switch file itself and runs the settings program only when it is there, in `read_home_style()`. The round had it run that program on every
image to learn the file's name. A test keeps the two names equal, and another fails if a switchless start runs the program.

## Route audit before implementation

| Route | Behavior under OFF (`off`) | Test |
|---|---|---|
| `aresos-session` → labwc autostart → `session` keeper → `supervise` / `Loop` / `start` / `rest` | Identify the login, read the style once, start helper and native home, settle records, then show Picture. The session script starts labwc and the keeper watches its child's exit code. Neither parses desktop state. | Isolated keeper and loop boot with missing Minecraft inputs, and crash sweep replacement. |
| Door 1 `begin` → lock/guard, `load_pins` → `preflight`, `verify_inputs`, `provision`, `validate` and `start_launch` → Prism or its network wait script | Refuse before any of these checks, folder operations or launch. | Guardian tripwires for lock, guard, pins, provisioning and starting Prism. |
| Crash retry timer, kept restart deadline, wrapper-lock retry timer, and restart's timed stop tail | Clear or bypass the start. A restart tail still reaches the Picture refusal even if its stop originated outside Picture. | Guardian timer and restart-tail cases, crash sweep and stop timelines. |
| Kept setup/sign-in/recovery window or login choice | Discard this login's window, choice and deadline. Keep the durable latch and accounting. | Guardian record cleanup and latch round trip, crash sweep. |
| Prism's Play button (also reachable from the independent app launcher), forwarded click or old managed launch → Java wrapper → `on_jvm_start` | Wrapper takes its runtime lock and prints Picture's refusal. Door 2 refuses before identity paths, pins or guard. Independent app launching and unmanaged games are outside the managed desktop. | Guardian cold and warm refusal, desktop wrapper subprocess. |
| Unaccepted Prism output, exit, grace and startup cover | Forget the launch in memory and runtime. Later callbacks cannot change the rest state. | Guardian old launch, callbacks and timers. |
| Accepted hand-off, JVM watch or exit timer, `jvm_failed`, `jvm_exited`, exit file and late reconciliation including another login | Settle an accepted launch before rest. Reconcile matching late facts and preserve accounting, then return to Picture. | Guardian hand-off and late reports, crash sweep and stop timelines. |
| Adopted Java's latch, slow-start, ready heartbeat, first-home accounting and save | Leave Java running. Existing game-specific paths can use its pins and world while it runs, and finish its accounting and stop. Picture takes over at rest. | Guardian adoption and cold slow-start, Picture sweep and timelines. |
| `retry` and `restart` | Refuse a new start before resets, first-home movement or stopping a game. Retry of an existing game can clear its recovery window. | Guardian replies and state snapshots, timelines for an adopted game. |
| `forget-hub` → world check and latch reset | Refuse before loading pins, looking at the world or clearing a latch. | Guardian refusal and unchanged folder/records. |
| `use-home` → dated-home validation and move | With no pins in memory, explain that the folder could not be checked. Never load pins in Picture for this command. Cached pins can serve the existing explicit move with its normal safety checks. | Guardian cold refusal and cached move. |
| `reset-instance` CLI | Independent repair command. It reads pins and takes the wrapper lock before changing the instance and saves link. | Desktop CLI tests with no supervisor and with free, held and unknown locks. |
| `status` and `explain`, including message, dated homes, leftovers and log paths | Return OFF with `off`, Picture and any dormant latch. Cold status has an empty leftover list and no folder access. | Guardian field and message checks, isolated loop socket. |
| `save`, lifecycle hello/replies, `jvm_started` | Without a game or an accepted wrapper, there is no channel or world to check. | Guardian save and lifecycle, loop socket and wrapper. |
| `stop`, `logout`, session end and shutdown guard | Keep the no-game answers and teardown. Startup can replay a guard fallback record for accounting. The separate guard asks over the socket, checks the runtime lock if needed, and reads the runtime launch ID for its fallback. | Guardian route replies, timelines, existing guard fallback and logout cases. |
| `search`, `hide-cover`, unknown wake and future world/sampler requests | Native view search and cover handling remain. Unknown operations refuse. | Guardian and loop socket. |
| Helper ack/beats/restarts, native home start/restarts, black screen, save deadline, killed-latch pressure and healthy timers | Continue applicable upkeep and pressure sampling. No admission. | Guardian timer checks, crash sweep and timelines. |
| `aresos-shell` helper pipe → screens/search; `aresos-home` and `aresos-laptop-home` screens/identity | The helper already accepts `world: off`, selects view search, and passes the screens event to the native home. Home needs the session instance and token. | Guardian helper snapshot and existing loop helper/home fixtures. |
| `aresos-after-update` → status as the session user | Treat the three specified OFF reasons as healthy, including a dormant latch. Unknown reason remains unhealthy. | `test_after_update` judgment rows. |
| VM checks, guardian probe, release probes and walk, bench agent | These tools read status, runtime identity and launch, and desktop logs. The guardian probe also reads stop and fallback records. Their game-specific assertions run in Minecraft, the default. | Nine named local modules now, lead's VM pass in 372g. |
| Image build and verification, VM game fixture preparation | These separately invoked tools verify pinned inputs or prepare fixture game folders. Picture login does not invoke them. | Desktop image wiring tests. Image and VM verification remain for 372g. |
| Java wrapper / mod lifecycle client; CLI `status`, `explain` and recovery terminal | Wrapper reads admission and launch fields only on acceptance. The mod lifecycle gets no connection without a game. Status prints the existing fields; explain prints the supervisor's message. | Desktop wrapper and lifecycle tests, loop socket and guardian status. |

## Built

- `aresos-settings get` includes `home` and defaults to `minecraft`. The image check expects its complete
  output, and a local test compares the command's output with the string in the image check. The audit found
  no other exact comparison against the live command outside `os/tests`. The indicator reads names individually.
  The base image check rejects the marker, including a dangling symlink.
- `set home` and its usage row require the test image marker. A refused write returns 2 with the version
  message. Other writes preserve a valid `home` already in the file. The writer still syncs the settings
  folder after rename. The supervisor gets the marker path from the settings program. With the marker it
  reads the settings once after identifying the login. With no marker it skips the file.
- A broken reader leaves the supervisor running with Minecraft and logs one line with the reason. The shared
  reader treats parser `ValueError` as a broken file, opens with a nonblocking flag and checks that the opened
  file is regular before reading.
- Picture rests in OFF (`off`) with the native home, view search and an idle helper world. It clears this login's
  choice, kept window, and restart or lock-retry timer. Latches and late accounting survive. An accepted hand-off
  settles first and a live Java process is adopted. An unaccepted Prism launch loses its supervisor and runtime entry.
- Both start doors close for Picture. Retry at rest, restart and forget-hub explain how to pick Minecraft. Cold
  use-home explains why it cannot check the folder. Status returns the existing fields and exposes the dormant
  latch. Post-update health recognizes OFF reasons `off`, `quit` and `waits`.
- Both unreadable and mismatched pins persist the repair and retry hint for rollback. The cold adopted-game
  slow-start window names retry. A failed repeat stop with no prior signal delivery now has a regression test.
- A called-off stop with no tracked game returns to Picture and the caller hears why the lock prevented
  confirmation. A failed save over adopted Java still opens the recovery window, and `retry` clears it.
  Added assertions for the runtime record of an accepted hand-off, the Picture reply before settling it,
  the adopted game's retry, and the original detail for a world fault unrelated to pins.

## Review fix verification

Ran each module from the worktree root, one at a time, with
`ARESOS_372_TEST_PICTURE=1 nice -n 15 bash .work/372/<runner> <module>`.
The six 372c modules had a valid Picture file in the sandbox config. The switchless guardian
test also put that value in the supervisor’s own settings directory and checked the read,
launch, quit, Play and crash-restart behavior. The fakes use the checkout’s settings
program and create the marker only for cases that need it.

| Module | Runner | Result |
|---|---|---|
| `test_aresos_crash_sweep` | `sweep-runner.sh` | `Ran 10 tests in 90.989s`, `OK` |
| `test_aresos_stop_timelines` | `sweep-runner.sh` | `Ran 4 tests in 6.505s`, `OK` |
| `test_aresos_guardian` | `sweep-runner.sh` | `Ran 227 tests in 3.982s`, `OK` |
| `test_aresos_guardian_loop` | `run-one.sh` | `Ran 57 tests in 145.852s`, `OK` |
| `test_aresos_prism_start` | `run-one.sh` | `Ran 22 tests in 13.570s`, `OK` |
| `test_aresos_desktop` | `run-one.sh` | `Ran 237 tests in 520.593s`, `OK (skipped=1)` |
| `test_after_update` | `run-one.sh` | `Ran 101 tests in 14.829s`, `OK` |
| `test_aresos_settings` | `run-one.sh` | `Ran 24 tests in 0.271s`, `OK (skipped=2)` |
| `test_aresos_indicator` | `run-one.sh` | `Ran 24 tests in 0.387s`, `OK` |

The switchless sweep retained 80 cases and 43,469 replay endings with the existing 25 D3 and
31 R3 results. Picture retained 14 cases with 570 first and 3,410 second replays. The timelines
retained 1,200 seeded cases, seven examples and 80 Picture timelines. The desktop JVM scope
case requires a user systemd manager. The two settings integration cases require a private namespace.
The indicator printed a GLib deprecation warning and passed.

One guardian trial reported `FAILED (errors=1)`. It read the stop reply before the fake game had
sent a save refusal. The regression now sends that refusal through the lifecycle peer and advances
the supervisor before checking the reply. The table contains the completed runs.

All changed Python sources parsed. `bash -n os/ci/image-checks.sh` and `git diff --check` passed.
No file over 500 MB remained under `.work/`. The command `python3 reviews/27-first-update-release/rebind.py pending`
with the review fix summary printed `pending: 18 bound files differ from the active bindings, 0 removed`.
Checkout verification matched all 18 pending bindings.

## Review fix mutations

The runners mounted one changed file at a time over the checkout in the sandbox. The settings module
used `nice -n 15 bash .work/372/run-one.sh test_aresos_settings` with a temporary read-only bind option.
The guardian module used `ARESOS_SWEEP_DESKTOP=<variant> nice -n 15 bash .work/372/sweep-runner.sh test_aresos_guardian`.
Both received `ARESOS_372_TEST_PICTURE=1`.

All 28 variants exited 1 in the expected test. The 14 settings and image variants ran 24 tests each,
with the same two namespace skips. The 14 supervisor variants ran 227 tests each.

| Count | Changed behavior the tests detected |
|---|---|
| 1 | Restored the old literal JSON in the image check. |
| 3 | Opened a FIFO in blocking mode, accepted a nonregular file, or let the huge number's parser error escape. |
| 10 | Changed the installed marker path, accepted a directory as the marker, bypassed the write gate, changed its reply or exit status, exposed either usage path or the settings list without the marker, hid the marked usage row, or dropped a saved home on an unrelated write. |
| 8 | Let a loader failure or program exit abort startup, dropped the fallback log, queried the wrong marker name, read without the marker or before identifying the login, accepted an invalid style, or ignored a valid Picture. |
| 2 | Kept the failed-stop window with no game, or dropped it when an adopted game was still running. |
| 4 | Erased an accepted hand-off in the runtime file, decided a wrapper refusal from state alone, refused retry over adopted Java, or put the pins hint on an unrelated fault. |

The settings module passed again after restoring the runner to its original form.

## Initial build verification

Ran each row one at a time from the worktree root with `nice -n 15 bash .work/372/<runner> <module>`.
For the six 372c modules, `ARESOS_372_TEST_PICTURE=1` seeded a valid Picture file in the sandbox config directory. A dedicated test
also places the file in the supervisor's own settings directory and verifies switchless launch, quit, Play, and
crash restart using that configuration. Only fixtures that exercise the switch create its marker.

| Module | Runner | Result |
|---|---|---|
| `test_aresos_crash_sweep` | `sweep-runner.sh` | `Ran 10 tests in 35.048s`, `OK` |
| `test_aresos_stop_timelines` | `sweep-runner.sh` | `Ran 4 tests in 3.713s`, `OK` |
| `test_aresos_guardian` | `sweep-runner.sh` | `Ran 223 tests in 3.138s`, `OK` |
| `test_aresos_guardian_loop` | `run-one.sh` | `Ran 57 tests in 146.622s`, `OK` |
| `test_aresos_prism_start` | `run-one.sh` | `Ran 22 tests in 12.993s`, `OK` |
| `test_aresos_desktop` | `run-one.sh` | `Ran 237 tests in 276.430s`, `OK (skipped=1)` |
| `test_after_update` | `run-one.sh` | `Ran 101 tests in 19.960s`, `OK` |
| `test_aresos_settings` | `run-one.sh` | `Ran 20 tests in 0.218s`, `OK (skipped=2)` |
| `test_aresos_indicator` | `run-one.sh` | `Ran 24 tests in 1.161s`, `OK` |

The switchless sweep retained all 80 cases and 43,469 replay endings, including the existing 25 D3 and
31 R3 results. Picture added 14 cases with 570 first and 3,410 second replays. The timelines kept their
1,200 seeded cases and seven examples and added 80 Picture timelines. The desktop JVM scope test reported
that it could not reach a user systemd manager. The two settings integration tests require their private
namespace. The indicator printed a GLib deprecation warning and passed.

The first guardian run found test fixture errors in the dated folder name and the simulated logout and
shutdown. It printed `FAILED (failures=2, errors=1)`. The second printed `FAILED (errors=1)` before the
logout fixture delivered the same session-end callback as the loop. The final run is in the table.

All changed Python sources parsed. `bash -n os/ci/image-checks.sh` and `git diff --check` passed. The closing
inventory found no files over 500 MB in `.work/`.

Ran `python3 reviews/27-first-update-release/rebind.py pending` with the 372d change summary. It printed
`pending: 18 bound files differ from the active bindings, 0 removed`.

## Initial build mutations

Ran 22 isolated supervisor variants one at a time with
`ARESOS_SWEEP_DESKTOP=<variant> ARESOS_372_TEST_PICTURE=1 nice -n 15 bash .work/372/sweep-runner.sh test_aresos_guardian`.
Each ran 223 tests and exited 1. The runner mounted the variant for its run and the checked-in source stayed in place.

| Count | Changed behavior the tests detected |
|---|---|
| 5 | Ignored the image marker, read settings without the marker, ignored the Picture value, skipped the OFF rest row, or let Picture outrank session end. |
| 5 | Kept this login's choice, kept its window and deadline, erased foreign login records, kept the unaccepted launch in memory, or kept it in the runtime file. |
| 7 | Probed the game lock at door 1, omitted the Picture wrapper refusal, allowed another OFF reason past door 2, let retry continue, let restart stop adopted Java, omitted the timed restart explanation, or let forget-hub continue. |
| 2 | Loaded cold pins for use-home or inspected leftovers in OFF status. |
| 3 | Omitted the durable inputs hint, omitted the cold slow-start retry hint, or treated a failed resend as a delivered signal. |

## Plan gaps and what remains

- The original 372d brief exposed `set home` on every image. This round follows the design's switchless
  refusal and allows direct writes only on the test image. Removing the marker in package 7 requires a
  decision about old values. The shared marker name means the supervisor now loads the settings program
  on both images. Only a marked image uses it to read the settings file.
- Sections 3 and 7 describe all of G2. This step makes only OFF (`off`) reachable. The staged brief keeps the
  existing RECOVERY (`quit`) window even with the marker, and leaves the world commands and waiting start to
  372e and 372f.
- The brief's cold-boot requirement applies to a supervisor at rest. Section 9 still needs pins for an adopted
  game to validate readiness and confirm a save. Retry can clear that live game's recovery window and yields no
  new start. The no-guard boot skips the admission service check. Record settlement still considers a previously
  written guard fallback, as section 5 requires.
- The section 7 folder-command table permits an explicit `use-home` with already cached pins and the existing
  folder safety checks. It also keeps `reset-instance` separate from the supervisor and subject to its own game
  lock. Cold OFF status and commands leave the world and instance alone.
- Least certain is how the native black home looks after a real Prism or Java process hands back the display.
  The local stand-ins cover the keeper, sockets, lock, helper and native-home launch path. The image build and
  visual VM pass remain for 372g. Release 29's source confirms that its settings writer drops the unknown key on
  a later write. An actual boot into Release 29 remains unverified here.
- Section 13 records the Picture reply during session teardown and the old choice or window that can survive
  a full disk. Section 10 leaves native-home failure reporting and the corresponding post-update health check
  to package 7.

# 372c

## Pin readers

| Place | Behavior when pins are cold | Coverage |
|---|---|---|
| `main` → `session` / `supervise` / `Loop` / `Supervisor.start` | Start the socket, helper and native home, watch labwc and settle records. `rest` decides whether a window or an owed start needs pins. | Real keeper with bad pins and no Prism folder. Fake boot checks ordering before door 1. |
| `load_lock` / `Supervisor.load_pins` | The supervisor opens the file here and caches a successful read for its lifetime. At either start door a failed read latches its error with the repair and retry instruction. | Missing and unreadable files, invalid JSON and shapes, excessive nesting and a lone surrogate. Cache reuse, repair and replacement. |
| `rest` | Read for a durable latch or this login's kept window. A read failure is logged and preserves its reason and detail. An `inputs` latch still needs `retry`. The session's end, quit, stops, games and hand-offs take their own paths. | Reboot into `world_missing` and `instance`, replacement into kept setup, repaired `inputs` and cold rest paths. |
| `begin` → `preflight`, `validate`, `start_launch` | Check the stop, session, latch, guard and lock before a start may read. Check the pinned instance and world before starting Prism. | Door 1 ordering, cover tests, stop timelines and crash sweep. |
| `on_jvm_start` → `wrapper_refusal`, `guard_armed`, `validate` | A cold read follows the session, latch and live-JVM checks. Only a wrapper that matches pins can settle a live hand-off or ended JVM. Admission is checked again after that settlement. | Cold admission after a late explanation, renewed refusal after settling an unexplained end, and return to rest after a bad wrapper and a disproved shutdown. |
| `verify_inputs`, `pinned_files`, `library_file`, `loader_patch`, `provision`, `instance_config`, `component_pack`, `pinned_components`, `prism_settings`, `expected_links`, `check_instance`, `prism_command` | Use supplied pins. `expected_links` uses only the paths. | Desktop input, instance and launch tests. |
| `check_world`, `dated_homes`, `dated_home`, `newest_home` | Callers supply pins or skip the check. `check_world` can check an explicitly named world. | World checks, dated home tests and folder commands. |
| `start` / `start_timed_out` | For adopted Java, try to restore pins before showing its latch or slow-start window. An unreadable file leaves Java running. | The damaged-home path and slow-start log paths appear in the first window. |
| `on_helper_status` → `ready`, `note_ready_world` | A ready report from adopted Java restores pins. Failure leaves Java running with readiness unconfirmed. | Adopted game with good and bad pins. |
| `active_world`, `send_save`, `save_result`, `judge_save`, `save_text`, `save_reply` and stop's save | With no channel, return `no_channel` without resolving the world. On an adopted channel, try to restore pins. A flush can be attempted, with confirmation depending on a checked world. | No-game save, adopted saves and stop. |
| `status`, `message`, `instance_logs`, `found_homes_text`, `found_homes`, `leftovers` | Never load pins. Cold status avoids world folder probes and returns an empty leftover list. Cold missing-home text says that dated homes could not be checked. | Cold status, log and world messages. |
| `start` / successful pin load → `log_leftovers`; heartbeat and `conclude` → `note_first_home` | Folder inspection waits for pins. | First-home and leftover tests, cold calls with no folder probes. |
| `retry` → `unfinished_home`, `move_unfinished` → `move_home` | The folder identity is durable. Door 1 rediscovers `setup_unfinished` on an owed start. Its first retry uses the cached pins and checks that identity before moving. | Cold reboot and first setup retry. |
| `forget_hub`, `use_home` → `move_home` | Each command loads pins if needed. A read error refuses the command before any folder or latch change. With good pins the normal folder checks apply immediately. | Successful cold folder commands and failed reads with folder-probe hooks. |
| `main` → `reset_instance` | The stand-alone CLI reads pins itself. A bad read prints one line and exits 1. A free game lock is required and held through the rename and unlink. | CLI with no supervisor, unreadable pins, held and unknown locks, and reset followed by retry. |

## Built

- The supervisor starts the socket, helper and native home before a Minecraft start reads pins. Both doors check
  admission before a cold read. The existing switchless behavior for an accepted Prism click remains. A stale
  unresolved end cannot replace an adopted game.
- A live supervisor records successful SIGTERM delivery on the launch in memory. An overrun keeps its original
  save outcome when that supervisor delivered the signal, even if the hung game keeps reporting ready. A repeated
  stop records delivery too, and a failed resend leaves earlier delivery evidence intact. After replacement, a
  ready game with an expired close gets a fresh save on the next stop or shutdown. The record is replaced in the
  same slot and the launch is accounted once.
- A pin-read fault opens one recovery window. After repair it still needs `retry`. The window describes the
  earlier failure and ends with the repair and retry instruction once. A pin-read latch also carries that
  instruction in its detail for Release 29 to display after rollback.
- Bad pin shapes, deeply nested JSON and strings containing lone surrogates refuse a start. The UTF-8 check
  applies to the decoded document before any invalid string can reach a path or a recovery message. Valid
  non-ASCII names still load.
- Adopted Java's latch and slow-start windows try to restore the pins before rendering the home path or
  Minecraft log paths. A failed read leaves the existing window reason and the running game in place.
- Kept missing-home windows list dated homes when pins are readable. The folder commands read pins before
  checking or moving folders, and `reset-instance` runs from a terminal with no supervisor. It holds the game
  lock through the rename and old saves-symlink removal.

## Verified

The five changed Python sources compiled in both the worktree and the index. The six modules ran one at a time
at `nice -n 15` from the worktree root. Each runner was passed the module in its row.

| Module | Runner | Result |
|---|---|---|
| `test_aresos_crash_sweep` | `bash .work/372/sweep-runner.sh` | `Ran 9 tests in 28.449s`, `OK` |
| `test_aresos_stop_timelines` | `bash .work/372/sweep-runner.sh` | `Ran 3 tests in 3.362s`, `OK` |
| `test_aresos_guardian` | `bash .work/372/sweep-runner.sh` | `Ran 209 tests in 3.048s`, `OK` |
| `test_aresos_guardian_loop` | `bash .work/372/run-one.sh` | `Ran 56 tests in 143.956s`, `OK` |
| `test_aresos_prism_start` | `bash .work/372/run-one.sh` | `Ran 22 tests in 12.882s`, `OK` |
| `test_aresos_desktop` | `bash .work/372/run-one.sh` | `Ran 236 tests in 275.067s`, `OK (skipped=1)` |

The crash sweep covered 43,469 replay endings in 80 cases. The baseline was unchanged. Its output reported
25 existing D3 and 31 existing R3 results. Desktop skipped its JVM scope test because its isolated environment
has no user systemd manager. The initial guardian runs printed `FAILED (failures=1, errors=1)` and
`FAILED (failures=1)` while settling the new fixtures for deep JSON and the wrong-wrapper message. The final
guardian run checks the decoder exception type and the resulting latch, and follows the loop's readiness behavior.

The Release 29 source at `c9d9a57f` interpolates the saved detail in the `inputs` window. The guardian test checks
that the hint survives the Release 29 state shape, and that the current window prints it once with either broken
or repaired pins.

Ran `python3 reviews/27-first-update-release/rebind.py pending "372c records SIGTERM delivery in memory, explains retry after pin repair or rollback, rejects invalid decoded pins, and restores adopted-game recovery paths."`. It printed
`pending: 18 bound files differ from the active bindings, 0 removed`.

The closing inventory found no files over 500 MB in `.work/`.

## Mutations

Each of the 40 supervisor mutations ran alone with `ARESOS_SWEEP_DESKTOP` and
`nice -n 15 bash .work/372/sweep-runner.sh test_aresos_guardian`. Every run completed
209 tests and returned exit 1.

| Mutations | Test evidence |
|---|---|
| Omit delivery on initial send or resend, assume initial success, forget delivery on a failed resend, or use only readiness, only delivery, or the record alone to reuse an overrun | The saved overrun, recorded-but-unsent, replacement, repeated-stop and final session cases detected an extra save, a lost save, or the wrong reply. |
| Omit, duplicate or misstate the repair hint, omit the persisted hint, latch on any read, or omit either start door's read-fault latch | The repaired-window, Release 29 detail, legacy-latch and adopted-game assertions detected the wrong text or state. |
| Skip either pin read before an adopted-game window | The damaged-home path or Minecraft log paths were missing. |
| Skip cold door 2's second admission check, return to rest, or late explanation | The new tests detected an accepted click over `killed`, a stranded STOPPING state, or an incorrectly refused click. |
| Skip a pin-file shape check, accept a lone surrogate, reject valid non-ASCII names, or let excessive nesting escape | The pin file table exercised the reason for each refusal, also checking the resulting `inputs` latch. |

Two fixture mutations restored their former drop in readiness after SIGTERM. The named crash-sweep case
`restart/world/stop/overrun/retry-stuck` failed its `IN_WORLD` check, and `test_aresos_guardian_loop` failed the
hung Java's ready check. Each ran through its usual runner at `nice -n 15`. Both fixture files were restored.

The preceding 372c builds reported 14 killed mutations in the first build and 12 in the first fix round.
Their verification is recorded at `58cda48a` and `c729640b`.

## Plan gaps and what remains

- The first fix round and design limit 5 assumed that a ready heartbeat proved SIGTERM had not reached Java.
  The heartbeat can repeat the last ready value while a close hangs before disconnect. The fake games now keep
  reporting ready in that case. The sender retains evidence in memory only. A replacement can request a fresh
  save even when its predecessor sent SIGTERM.
- Section 9's save confirmation rule applies to newly checked saves. If a replacement cannot read pins, it
  also cannot mark the game ready. When the original supervisor died before sending SIGTERM, a later shutdown
  can reuse the old confirmed save even after further play. The safest reading keeps existing overrun behavior
  in this three-fault case and documents it as limit 24. Limit 23 records the one slow-start window that can
  appear over that working game.
- The warm and cold `inputs` windows now describe the failed start in the past tense. Release 29 still uses
  its own window wording. The stored retry instruction is available to its existing detail renderer.
- Section 5 classifies `setup_unfinished` as unkept. The cold-reboot test rediscovers it at door 1. The
  separate kept-window test uses `setup_crashed` within the same login. An adopted first setup can lack the
  first-home folder identity while its pins are still cold.
- Least certain is the timing of a real Minecraft shutdown that hangs before disconnect, especially after
  supervisor replacement. The tests drive the fake JVM and helper in an isolated session. A real Minecraft
  close, the recovery window on screen and a rollback to Release 29 remain unverified.
- 372d through 372f still add style, OFF, the image switch and the waiting start. The lead's VM pass follows.

# 372b, second fix round

## Result

| Finding | What changed |
|---|---|
| 2c N1 | A stop, logout or shutdown writes this login's `closed` durably when it enters or joins `prior`, whether it waits for an exit report or for the old lock. A restart by itself leaves the choice alone. |
| 2c, stale watch | Concluding the launch disarms its JVM watch retry. Door 2 can settle the old launch and still refuse the click without leaving a watch on the cleared PID. |
| 2c, stale `stuck` window | An overrun shows `stuck` only while the launch is still being watched or accounted for. If only the lock wait remains, the settled state picks the window. An overrun owes no restart. |
| 2a, report before pidfd | A request treats the matching wrapper exit status as proof of exit. It joins the open close or waits in `prior` for accounting, then answers without asking the dead game to save. |
| 2a, deadline after exit | A known-dead JVM cannot make an expired stop look called off. The overrun keeps `closed` and the open stop until the exit accounting closes it. |
| 2a B1 | Before closing on an unconfirmed save, shutdown rechecks systemd once if two seconds fit and neither a session signal nor labwc's exit already proves teardown. A clear negative lifts the block and calls off a plain stop. Silence or `stopping` lets the close proceed. |

Guardian now pins the six surviving lines from 2c. A stop joining a pending restart drops the start. A shutdown
joining in `prior` takes effect. An unwatched JVM gets no SIGTERM record. A replacement joins a known-ended
stop that had no SIGTERM mark. An unrelated called-off stop preserves a shutdown reminder. Door 2 reads the
exit record for an unresolved end.

Section 13 of [the design](../../docs/design/GATE-2-OFF.md#13-known-limits) records limits 13–22. The lead's
rejected failed-hand-off finding from 2a stays outside this round.

## Verified

All commands ran serially from the worktree root at `nice -n 15`.

| Module | Runner | Result |
|---|---|---|
| `test_aresos_crash_sweep` | `bash .work/372/sweep-runner.sh` | `Ran 9 tests in 28.124s`, `OK`. |
| `test_aresos_guardian` | `bash .work/372/sweep-runner.sh` | `Ran 178 tests in 2.835s`, `OK`. |
| `test_aresos_stop_timelines` | `bash .work/372/sweep-runner.sh` | `Ran 1 test in 3.353s`, `OK`, 1,207 timelines. |
| `test_aresos_desktop` | `bash .work/372/run-one.sh` | `Ran 236 tests in 272.487s`, `OK (skipped=1)`. The JVM scope test needs a user systemd manager. |
| `test_aresos_guardian_loop` | `bash .work/372/run-one.sh` | `Ran 53 tests in 135.528s`, `OK`. |
| `test_aresos_prism_start` | `bash .work/372/run-one.sh` | `Ran 22 tests in 12.851s`, `OK`. |

The sweep judged 43,469 replay endings across 80 cases. Its existing table still accounts for 25 D3 and 31 R3
differences, all under limit 6. The test and fingerprint table needed no edits.

The timeline suite has 600 ordinary cases from seed 1, 600 from seed 61 with new logins, changing systemd
answers, state-disk failures and batched events, and seven named cases under seed 0. The judge uses replies,
Prism starts, due callbacks, counts returned by `status`, and a final `retry`. Each failure names its events
and replay key. For example, `ARESOS_STOP_TIMELINE=0:2 nice -n 15 bash .work/372/sweep-runner.sh test_aresos_stop_timelines`
runs only the saved-close replay. The isolated runner forwards the replay variable.

Mounted the supervisor from `c8accaee` through `ARESOS_SWEEP_DESKTOP`. Each of three one-case runs failed.
`0:1` left `prism_gave_up` due and never answered logout. `0:2` returned a close without the recorded save.
`0:3` admitted Play without counting the previous crash.

## Mutations

Each scratch supervisor was mounted read-only through `ARESOS_SWEEP_DESKTOP`. Every mutation below failed
guardian, the named timeline, or both. The five timeline failures include four checks of the first fix round's rule 1.

| Mutation | Check that failed |
|---|---|
| Drop the early choice while waiting for the exit report | Guardian's report-wait choice test and timeline `0:7`, which starts after the unanswered stop |
| Drop the early choice while waiting for the lock | Guardian's old-lock choice test |
| Drop the early choice for a join in `prior` | Guardian's stop joining a restart in `prior` |
| Let a restart write the early choice | Guardian's report-wait choice test, restart case |
| Leave the watch due after conclusion | Guardian's refused door 2 click after an unwatched Java ends |
| Show `stuck` with only the wrapper lock left | Guardian's overrun waiting only for the wrapper |
| Ignore the exit status until pidfd dispatch | Guardian's reported-exit test and timeline `0:4`, which tells a clean quit it lost the save |
| Call off the expired stop after a known exit | Guardian's expired stop of a Java that is gone |
| Skip the systemd recheck | Guardian's save refusal with a clear negative |
| Recheck systemd with less than two seconds left | Guardian's save refusal with insufficient budget |
| Keep the restart after a stop joins in `prior` | Guardian's prior restart join and timeline `0:5`, which starts again |
| Ignore a shutdown joining in `prior` | Guardian's prior shutdown join and timeline `0:6`, which answers as a plain stop |
| Record SIGTERM on unwatched Java | Guardian's save while the watch is pending |
| Call off a known-ended stop on adoption | Guardian's replacement and join before SIGTERM |
| Let any called-off stop erase the shutdown reminder | Guardian's unrelated plain stop under a reminder |
| Skip the unresolved exit record at door 2 | Guardian's unresolved-end Play test |
| Keep `step_stop` due immediately during a live exit wait | Guardian's logout deadline check and timeline `0:7`, which detects the loop |

## Plan gaps and what remains

- Section 5 lists the write at record open or with a free lock. Taken alone, that order loses the request at a
  supervisor death in `prior`. The round writes the choice before an answer even if it is still waiting for the lock.
- The first fix round listed B1 as a limit. The bounded recheck in this round covers a clear systemd reversal
  before SIGTERM. Silence and a budget too short for the query still leave the shutdown final.
- A full disk plus an exit and request in the same batch can yield a failed open write before the pidfd event.
  The reply can say Minecraft keeps running while also saying the stop could not be recorded. The judge treats
  this precise case under limit 4 and section 5 row 15. The older write errors in `ready()`, live `retry()`
  and late reconciliation still follow their socket or keeper error paths.
- Least certain is the timing of the final systemd query relative to real Java and the wrapper releasing its
  lock. The clock, disk errors and event order here are simulated. VM save and timeout proofs remain with the
  lead, then 372c.

`python3 reviews/27-first-update-release/rebind.py pending "372b second fix round keeps pending stops closed, settles reported exits, and rechecks a refused shutdown save."`
printed `pending: 17 bound files differ from the active bindings, 0 removed`. The closing inventory found no files over 500 MB in `.work/`.

# 372b, first fix round

## Result

The supervisor fixes and the guardian regressions are on this branch. The builder left one disagreement with the sweep open. The lead settled it
(below), and all five modules are green.

## Review findings

| Finding | Reproduction on the reviewed supervisor | Result |
|---|---|---|
| A1 | A reconnecting guard joined the replacement's plain stop, the save was refused and Java received SIGTERM. | Confirmed as intended. A new guard request is judged afresh. A code comment records the distinction from adopting an old shutdown. |
| A2 | A ready world refused its save, then a lost hand-off report produced `save=nothing` and success. | Fixed. Account the pending save answer, including a refusal or a lost channel. Once the game has been seen, a wrapper reporting Java's exit cannot establish that its world was empty. |
| A3 | The real Runner with mocked kernel calls installed and signalled fd 123 after a start-tick read error. | Fixed. Read the ticks after opening the fd. Close an unverified fd, retain the launch and retry the watch. A close waits for the watch before marking or signalling. |
| A4, B4 | A clear systemd negative followed by memory-pressure refusal left home hidden. A Prism click returned before consulting systemd. | Fixed. Both start doors consult the existing block. Lifting it restores the latch/window before the next check. A retry that owes the default start launches once. A refused wrapper leaves the resulting lock window visible and home usable. |
| A5, C-F5 | A repeated stop replaced a called-off record or reported an unseen game while only the previous wrapper held the lock. The late report could then start a second Prism. | Fixed. Wait for the previous end and the wrapper's lock grace within the original request budget. The empty request then makes its own choice. |
| A6, C-F2 | Stop or shutdown during a replacement's exit wait erased a recorded save. A stop after an ordinary exit attached to the dead Java. | Fixed. Join the matching open record with its save, explanation and signal mark. Without one, account the exit before opening anything. The four request kinds are covered. |
| A7, B2 | After a cut before the shutdown block, a second replacement accepted retry on systemd silence. A preceding logout block or a later failed logout also lost the reminder. | Fixed. The shutdown record or block suffices to keep the login-bound reminder. The later logout can fail without consuming it. |
| A8 | A saved restart followed by exit 137 returned a failed close and started Prism. | Accepted limit. |
| A9, B5 | A new wrapper took the lock during the two-second exit wait. The old crash count stayed zero. | Fixed. Door 2 settles the prior launch from the matching report or record before admitting a wrapper. A resulting latch refuses admission. A queued old pidfd event cannot end the newly admitted game or close a replaced descriptor. |
| A10 | With a fresh runtime folder, the first supervisor launched Prism during system teardown. | Accepted limit for teardown before the first runtime record. |
| A11, B9, C-F3 | Cancelled setup returned “already starting” with no live Prism. A restart that armed the lock wait returned failure and then started. | Fixed. Report a live pending Prism or an armed lock wait as starting. Start a new Prism after cancelled setup. |
| A12 | Retry over an overrun erased an earlier world-damage latch. | Fixed. Dismiss the window over the signalled Java. Its record, choice and independent latch survive the late exit. |
| A13 | A late crash after the guard's latch or an accepted retry left the count at zero. | Accepted limit. |
| A14, B8 | A failed final durable write returned `recorded=True` while the disk record was open. A Prism click also accepted a choice it could not persist without a warning. | Fixed for record close, overrun and withdrawal. Replies report the failed write. A failed close retains the runtime PID for replay, including during restart. The direct Prism click warning is the accepted half of B8. |
| A15, B7 | A dropped restart received success from a joined logout. A plain stop received failure when the logout's labwc stayed alive. | Fixed. Each caller gets the common save/close result and the outcome of its own requested restart or logout. |
| A16, A17 | The wrapper alone outlasted the 60 s stop or the lock became unreadable after an exit. The window still described a running game. | Accepted limits. Another stop can refresh the window once the lock is free/readable. |
| B1 | Systemd went from stopping to running between entry and save refusal. Java received SIGTERM. | Accepted limit for the reversal during that interval. |
| B3 | The same live compositor went from unreadable ticks to readable ticks, or back. The next supervisor started Prism. | Accepted limit for unreadable identity on the watched labwc. |
| B6 | Two bus timeouts moved the guard reply to 64 s against its 62 s wait. A second question just before the deadline could also overrun the first caller. | Fixed. Charge the entry query to the stop, retain that start time on disk and bound a joining query by the remaining time. Skip the finish query when it cannot fit. Both fake-clock regressions answer at 60 s. |
| C-F1 | Prism's expired grace timer stayed due across a logout. The helper stopped getting packets and the logout had no answer after ten fake minutes. | Fixed. Grace is ineligible while a stop runs. The test drives logout through the helper wait and the labwc wait for seven launch histories, with helper heartbeats going unanswered. |
| C-F4 | A full state disk raised during a start-check latch at login or retry. | Fixed. Keep the fault in memory, log the write failure and show the recovery window. |

The stop uses its existing phase, callbacks, deadlines and lock-check time for the wait on the previous launch.
The supervisor grew by 90 lines net and uses the existing record and in-memory fields. The timer audit covered helper and home retries, covers, JVM/hand-off
and save timeouts, pressure, unresolved exits and stop phases. A timer either consumes its event, advances its next
check, or becomes ineligible. In particular a logout waiting on labwc has no live Java left to watch.

The five extra checks cover a Prism click from both sign-in and setup through quit and crash, a called-off stop
after quit followed by replacement, a missing shutdown block through retry and two replacements, the third failed
start during a stop with a verified empty worlds folder, and a wall-clock rollback across a restart deadline.

## Verification

All test invocations ran serially from the worktree root at `nice -n 15`. The process and socket checks used the
runners' private folders and session. The changes to the older desktop test fixture only let its system-state
stand-in accept the real Runner's timeout argument. The guardian module gained 27 tests.

On the untouched supervisor from `c8accaee`, `bash .work/372/run-one.sh <module>` ran the copied review probes.
`test_zz_review_states` ran 26, `test_zz_372_review` ran 12 (12 reported failures, including subtests),
`test_zz_spin` ran 3, `test_zz_disk` ran 1, and `test_zz_more` ran 4. Four modules print observations even when
their diagnostic unittest passes. The observations are in the finding table above. A preliminary invocation
before the copies existed discovered zero tests and provided no evidence.

The final regression cases were also run against a read-only mount of the reviewed supervisor with
`ARESOS_SWEEP_DESKTOP` and `bash .work/372/sweep-runner.sh test_zz_fix_mutant`. Of 25 named cases, 21 failed
on the old bytes (40 assertion failures and 6 errors, including subtests). A separate two-case run on the
old supervisor reproduced the stale pidfd event and the refused wrapper leaving STOPPING visible. Three existing
behaviours and the single-start check passed the 25-case run. The latter caught a duplicate start in the first version of this round's fix.

| Module | Runner | Final result |
|---|---|---|
| `test_aresos_crash_sweep` | `bash .work/372/sweep-runner.sh` | 9 run in 28.359 s, 1 failure in `test_sweep`. After the lead's answer: 9 run in 28.144 s, OK. |
| `test_aresos_guardian` | `bash .work/372/run-one.sh` | 165 run in 11.552 s, OK. |
| `test_aresos_guardian_loop` | `bash .work/372/run-one.sh` | 53 run in 135.765 s, OK. |
| `test_aresos_prism_start` | `bash .work/372/run-one.sh` | 22 run in 12.907 s, OK. |
| `test_aresos_desktop` | `bash .work/372/run-one.sh` | 236 run in 276.877 s, OK (1 skipped). The JVM scope test needs a user systemd manager. |

The closing command was
`python3 reviews/27-first-update-release/rebind.py pending "372b first fix round settles ended launches before requests, preserves shutdown evidence and save records, and bounds guard replies."`.
It printed `pending: 17 bound files differ from the active bindings, 0 removed`. The round changed one bound
file, the supervisor. The other waiting files were already on the list. The pending digest matches the tested bytes.

## Where the sweep and the rule disagreed, decided by the lead

The builder read rule 5 so that a Java which its wrapper ended in the hand-off always leaves an unconfirmed save. The sweep expected *quit*
with no latch. The lead's answer, built after the round:

- **The wrapper's word is evidence.** It gives a reason only for a start that never became a game: it ends that Java itself, within seconds of
  starting it. If that Java also never opened the save channel to this supervisor and was never reported ready, no home was open, and there was
  nothing to save (`close_record()`). A `no_channel` from the stop's own question says the same and is no refusal.
- **Once this supervisor has seen the game,** by its hello or by ready, the save is unconfirmed (finding A2), and so it is for a record
  whose launch this supervisor never had.
- **The sweep's stand-in was wrong in one place:** it reported a ready world for a Java whose wrapper was already ending it. It doesn't any more.

The table is back to the eight rows of known limit 6. Three of them have new cut numbers.
Three scratch mutations of these lines are caught: the hello ignored and the ready world ignored by the guardian test, the `no_channel` left out
by the sweep.

## Mutations

Each scratch copy was mounted with `ARESOS_SWEEP_DESKTOP` via
`nice -n 15 bash .work/372/sweep-runner.sh test_zz_fix_mutant`. The fixture ran the named guardian test against
that copy. All 28 were caught by their assigned test. Test names below omit the common `test_` prefix.

| Mutation | Test that caught it |
|---|---|
| 01. Keep Prism grace due during logout | `logout_deadlines_survive_prisms_grace_and_the_other_session_timers` |
| 02. Install the pidfd after an unreadable tick sample | `pidfd_requires_a_positive_tick_match_after_open` |
| 03. Let a full disk raise while storing a latch | `a_full_disk_still_shows_why_a_start_failed` |
| 04. Reset the earlier latch when dismissing stuck | `retry_over_signalled_java_leaves_an_independent_latch` |
| 05. Report nothing for a pending save answer | `handoff_report_cannot_undo_a_save_that_was_refused_or_still_owed` |
| 06. Ignore the matching record on a replacement | `requests_join_a_replacements_saved_close_while_it_waits_for_the_wrapper` |
| 07. Open a stop before an unrelated exit is settled | `empty_request_after_a_crash_uses_the_remaining_budget_and_its_own_choice` |
| 08. Skip the old wrapper’s lock wait | `late_failed_handoff_after_called_off_stop_keeps_the_owners_close` |
| 09. Skip accounting for a reported PID at door 2 | `prism_settles_the_previous_exit_before_admission` |
| 10. Refuse a block before the evidence check | `prism_rechecks_a_shutdown_block_at_its_own_door` |
| 11. Skip publishing the missing shutdown reminder | `a_shutdown_record_outlasts_a_missing_or_logout_block_and_a_failed_logout` |
| 12. Leave STOPPING after a clear negative | `a_clear_no_restores_the_latch_before_retry_can_refuse_for_pressure` |
| 13. Start the 60 s clock after the entry query | `shutdown_answers_inside_one_budget_including_systemds_silence` |
| 14. Ask systemd after the budget runs out | `shutdown_answers_inside_one_budget_including_systemds_silence` |
| 15. Give every caller the logout outcome | `joined_callers_get_their_own_exit_status` |
| 16. Count an exited setup Prism as starting | `restart_after_cancelled_setup_starts_prism_again` |
| 17. Report failure for an armed lock wait | `restart_that_waits_for_the_wrapper_reports_starting` |
| 18. Return recorded after a durable write failed | `failed_last_stop_writes_are_reported_and_replayable` |
| 19. Clear the runtime identity after a failed close write | `restart_keeps_the_exit_identity_when_the_final_write_fails` |
| 20. Launch the default start during an explicit retry | `lifting_a_shutdown_block_with_no_choice_starts_only_once` |
| 21. Keep the old window when Prism is accepted | `prism_click_consumes_the_old_window_before_the_new_game_ends` |
| 22. Drop the choice from before a called-off stop | `called_off_unseen_stop_after_quit_keeps_quit_on_replacement` |
| 23. Omit the third failed-start latch during a stop | `third_failed_start_during_a_stop_latches_across_replacement` |
| 24. Restore the full wall-clock delay without a cap | `a_replacement_caps_the_backoff_when_the_wall_clock_moves_back` |
| 25. Leave a refused wrapper responsible for the owed default start | `refused_prism_click_still_settles_a_disproved_shutdown` |
| 26. Dispatch an exit from an already replaced pidfd | `old_pidfd_event_after_prism_admission_belongs_only_to_the_old_launch` |
| 27. Mark the new hand-off ended before it has a JVM | `old_pidfd_event_after_prism_admission_belongs_only_to_the_old_launch` |
| 28. Treat the missing PID reply as proof Java never ran | `a_java_its_wrapper_ended_in_the_hand_off_had_no_home_open_unless_it_was_seen` (the test's new form) |

## Least certain and left in order

The least certain case is what Java actually did between spawning and the PID acknowledgement. The wrapper can
prove that the child ran and how it exited. That interval can have no world observation at all. The tests prove
what the supervisor reports from the available evidence. They cannot establish what an unobserved world saved.
The 60 s measurements also use a fake clock and a bounded system-bus stand-in.

1. The independent re-review, hosted checks and VM save/timeout proofs remain with the lead. This run used the
   isolated runners only.
2. The next package remains 372c. This round added no user-facing operation.

The closing inventory found no files over 500 MB in `.work/`.

# 372b his closed world stays closed

Built in `os/config/usr/libexec/aresos-desktop`, from `docs/design/GATE-2-OFF.md`. Nothing he can see is added, and no part of
the styles, OFF, `world` or `waits`. The sweep's table went from 865 rows to 8, all of them known limit 6.

## Built, per section of the note

**Section 4, the records.**
- `Supervisor.login` is `{instance, labwc}`, taken once in `watch_session()` from the labwc that passed the watch's checks, and
  compared whole. A labwc that could not be told is null.
- `login` is on the launch (runtime file, carried through adoption), the stop record, the unresolved end, the window and the
  restart deadline. The existing `instance` fields stay, because release 29 asks for them.
- `choice` is an optional key of `desktop.json`, `{login, what}`, with `closed` as its one value. Any other value is no choice.
- The block file keeps its form. `End.session` is gone: the launch's login says whose end it was.

**Section 5, the event table.** `choose()` writes `closed` with the act that closes the world: in the open stop's one durable
write, alone and durable when nothing runs, with the accounting of his own quit. `accept_start()` ends the choice, the window
and the deadline in one write, for `retry`, a `restart` and door 2. `withdraw_stop()` closes a called-off record and takes its
choice back in one write. No other place touches `choice`.

**Section 5, the rule.** `rest()` is the table of seven rows. A comment marks row 2's place (a style). `waits` joins `closed` in
row 5. Every ending goes through it: the supervisor's start, a launch's accounting, a late report, the stop's end, a window, a
latch when no game runs. `start()` accounts for the ended launch. `settle_left()` then settles the stale stop, the guard's
record and the unresolved end, in that order and once. With a game or a wrapper still there it waits for that end.

**Section 5, evidence.** `judge_session()` runs in every supervisor but the runtime file's first. A logout's block goes. A
shutdown's block or open stop counts on systemd's `stopping`, goes on its clear no, and is `UNCONFIRMED` without an answer: it
blocks nothing, the world stays closed, and an adopted shutdown ends as a plain stop. `retry`, `restart` and door 2 ask again
(`start_refusal()`). The supervisor that ran the shutdown keeps STOPPING unless systemd clearly says no (`ending()`).

**Section 5, rule step 3 and row 3.** A failed watch or a read error on `/proc` proves no exit. The game is adopted and looked
at again each second. A launch whose Java is gone while its wrapper still holds the lock gets the usual 2 s for the
wrapper's word. A start that is owed while the last wrapper still holds the lock waits up to 20 s for it (`lock_at`), instead of
showing `locked` for a moment that passes.

**Section 6.** `join_stop()`: a stop, a logout or a shutdown drops the restart durably, a restart adds no start. `repeat_stop()`: after
the 60 s the answer comes at once, with the record's save, SIGTERM mark and choice kept. Each caller hears the common result and
what became of his own request (`happened()`, `stop_text()`).

**Section 7.** A click in Prism after *quit* consumes `closed`. The launch goes to the disk first, so that its end is accounted for
whatever became of the choice. `retry` over a game clears the window and nothing else.

**The decisions that are gone:** `restore()`, `schedule_restart()`, `settle_stopped()`, `new_session()`, `session_key()`, the lazy
reading of the block in `blocked()`, `admission_blocked`, and the tails of `start()`, `finish_stop()` and `conclude()`.

## Where today's code did something the note doesn't say

- **The wrapper ends a Java whose PID reply was lost.** A replacement finds that Java alive, adopts it and calls his stop off. A
  moment later the wrapper has ended it. The game did not run on, so his stop stands (`called_off_unheard()`), and the failed
  start counts once. A shutdown in that moment had nothing to save: no home had answered yet.
- **`retry` in the two seconds after Java's end**, or during the hand-off, replaced the launch. Its end was then never accounted
  for. It now says "Type retry again in a moment".
- **Prism's own end after his stop** opened `prism_failed`, or latched `killed`, over a world he had closed. It says nothing now.
- **A failed write of an accounting** raised out of `conclude()` and left the next state open. It is logged, the supervisor goes
  on, and the runtime file goes on naming the launch, so that a replacement accounts for it again.
- **A block lifted late** (systemd's clear no on `retry`) left the black screen and the lid block to their own limits. They go now.
- **A quick new login in a kept runtime folder** starts the world without the startup cover, as today: the cover goes with a new
  runtime file. He sees Minecraft's own start once. Not changed here.

## The three open points, answered by the lead

1. **Twelve rows `restart/*` (`D2` and `R8`): the oracle was wrong.** The note consumes his choice "before launching or replying yes", so
   the start is owed from that write on. The sweep now counts a restart as accepted at the write that takes away his choice or the
   window that waited for him, in a record whose stop is closed (`record_restart()`). A choice that is missing already when the stop
   closes is still a lost one.
2. **One row `shutdown/quit/retry-same`, `R17-retry`: the sweep counted one start twice.** `observe()` now takes its wrappers off again.
3. **`stop/loading/late-wrapper`, two rows `R3` beside the six `D3` ones: known limit 6.** It is the same start he did not want, with its
   supervisor dying in the hand-off.

Checked after the change: the supervisor from before 372b fails the sweep in 844 rows of `test_sweep`. Three scratch mutations are caught:
the open stop writes no `closed` (128 rows), a restart starts without consuming his choice (8 rows), and the closing write of a
restart drops the choice too early (34 rows).

After review 1c the lead made the restart's point stricter: a choice that goes while the old wrapper still holds the lock is lost, not
consumed. The sweep stays green.

## Tests that changed, with the note's sentence

| Test | What it pinned | The note |
|---|---|---|
| `test_aresos_guardian`, `test_the_admission_block_is_bound_to_the_session` (removed) | A block read at every question, under a key taken anew each time, and a logout's block that a second supervisor inherits | "Take the key once from the supervisor's own session"; "Remove this login's logout block." `ClosedTest` has the new form. |
| the same module, `test_a_replacement_supervisor_calls_the_stop_off_or_goes_on_with_it` | A shutdown that goes on as one without any evidence | "A replacement needs positive evidence of its own. […] In either case finish an adopted shutdown as a plain stop." Both cases are in it now. |
| the same module, `test_the_next_start_closes_a_record_whose_launch_is_gone` | STOPPING from the block alone | "Never select STOPPING from the old kind alone." |
| the same module, `test_every_stop_holds_the_lid_block_and_lets_go_when_the_session_goes_on` | The same, for the lid block | the same |
| the same module, `test_the_new_windows_and_the_new_keys_through_r28s_key_list` | One new key | Section 4: `choice` is the second one. |
| `test_aresos_guardian_loop`, `test_a_game_that_ignores_sigterm_is_never_killed_and_no_second_game_starts` | A second wait of 60 s | "After them the close goes on being settled, and the request is answered without another wait." |
| `test_aresos_desktop`, three fixtures (`dead_launch`, the authorized start, the replaced logout) | A launch and a stop without a login | "A record with no login key at all belongs to no current login." They write what this version writes. |

`FakeRunner` in `test_aresos_desktop` got `system_stopping()` (no answer), and its `end()` lost the session.

## The numbers

| The sweep | Before | Now |
|---|---:|---:|
| Baseline rows | 865 | 8 |
| Mismatches in `test_sweep` | 19,798 | 60 |
| Cases, distinct cut images | 80, 1,558 | 80, 1,526 |
| Replay endings judged | 44,848 | 43,756 |
| Distinct endings, distinct state and reason pairs | 156, 13 | 195, 12 |

| Left in the table | Rows | Mismatches | Why |
|---|---:|---:|---|
| `stop/loading/late-wrapper`, `D3` and `R3` | 8 | 60 in the sweep, 1 named | Known limit 6 |

All runs on commit `3c426536`, one after the other, with `nice -n 15`. The commit that ends the step adds this report and the
pending list, and no code.

| Command | Result |
|---|---|
| `bash .work/372/sweep-runner.sh test_aresos_crash_sweep` | `Ran 9 tests in 28.196s`, `OK` |
| `bash .work/372/run-one.sh test_aresos_guardian` | `Ran 138 tests in 8.899s`, `OK` (110 before) |
| `bash .work/372/run-one.sh test_aresos_guardian_loop` | `Ran 53 tests in 138.388s`, `OK` |
| `bash .work/372/run-one.sh test_aresos_prism_start` | `Ran 22 tests in 12.906s`, `OK` |
| `bash .work/372/run-one.sh test_aresos_desktop` | `Ran 236 tests in 272.917s`, `OK (skipped=1)`, the JVM scope test that needs a user manager |

Nothing ran on a real session, a real Java or a real systemd. The note's 372g does that.

### Mutations of the new lines

36, each in a scratch copy that `ARESOS_SWEEP_DESKTOP` put over the supervisor inside the sandbox. At least one of the two
modules catches every one. "Sweep" is `test_sweep` or a named check of it. In the first pass neither module caught 12, 17 and
22. Each has a test now, and those three and 8 (which only the sweep caught) ran again with the new tests.

| # | Scratch mutation of the supervisor | `test_aresos_guardian` | Sweep |
|---:|---|---|---|
| 1 | The open stop does not write closed | `test_a_request_after_the_overrun_is_answered_at_once_and_keeps_the_close` and 13 more | yes |
| 2 | A stop with nothing running writes no choice | `test_a_choice_that_cannot_be_written_still_holds_and_is_said` and 5 more | yes |
| 3 | The block is published before the choice | `test_with_nothing_running_his_choice_is_durable_before_the_block_and_the_answer` | yes |
| 4 | A start he asks for keeps his choice | `test_a_start_he_asks_for_ends_his_choice_before_anything_is_launched` and 1 more | yes |
| 5 | The deadline outranks his choice | `test_a_choice_that_cannot_be_written_still_holds_and_is_said` and 2 more | yes |
| 6 | A choice is compared by its instance alone | `test_a_login_is_compared_whole` and 2 more | yes |
| 7 | A window is compared by its instance alone | `test_a_login_is_compared_whole` and 1 more | yes |
| 8 | A logout's block is inherited | `test_a_block_that_cannot_be_written_or_removed_holds_and_goes_in_this_supervisor` | yes |
| 9 | A shutdown is inherited without evidence | `test_a_choice_that_cannot_be_written_still_holds_and_is_said` and 5 more | yes |
| 10 | A replacement does not ask systemd | `test_a_block_that_cannot_be_written_or_removed_holds_and_goes_in_this_supervisor` and 7 more | yes |
| 11 | Another login's end decides here | `test_a_record_without_a_login_or_with_an_unknown_choice_is_no_word_of_his` and 1 more | yes |
| 12 | A late end overrides his newer stop | `test_a_late_word_on_an_older_launch_changes_nothing_he_asked_for_since` | no |
| 13 | An unwritten end is forgotten in the runtime file | `test_an_end_that_cannot_be_recorded_is_accounted_for_by_the_next_supervisor` | no |
| 14 | A stop that joins a restart leaves it in place | `test_a_dropped_restart_is_what_every_caller_hears` and 1 more | yes |
| 15 | A request after the overrun begins a new stop | `test_a_request_after_the_overrun_is_answered_at_once_and_keeps_the_close` | yes |
| 16 | A call-off keeps the choice | `test_a_call_off_that_cannot_be_recorded_is_done_again_by_the_next_supervisor` and 4 more | yes |
| 17 | The guard's record is applied over a hand-off | `test_the_guards_record_waits_until_nothing_can_write_any_more` | no |
| 18 | A start does not wait for the wrapper to let go | `test_a_start_that_is_owed_waits_for_the_wrapper_to_let_go_of_the_lock` | yes |
| 19 | A read error proves an end | `test_an_error_while_looking_at_java_proves_no_end` | no |
| 20 | A watch that fails proves an end | `test_an_error_while_looking_at_java_proves_no_end` | no |
| 21 | Retry starts over an end that is not accounted for | `test_retry_waits_for_an_end_that_is_still_being_accounted_for` | no |
| 22 | Prism's end opens a window after his stop | `test_what_prism_does_after_he_closed_the_world_opens_no_window` | no |
| 23 | Door 2 consumes the choice before the launch is on the disk | `test_a_start_he_asks_for_ends_his_choice_before_anything_is_launched` | yes |
| 24 | A lost hand-off undoes his stop | no | yes |
| 25 | The next supervisor does not wait for the wrapper's word | no | yes |
| 26 | A called-off shutdown leaves its reminder | `test_an_unconfirmed_shutdown_whose_save_fails_leaves_an_ordinary_game` | no |
| 27 | An unconfirmed shutdown lets the restart timer run | `test_a_choice_that_cannot_be_written_still_holds_and_is_said` | no |
| 28 | A shutdown's end is not asked about again | `test_a_logout_that_joins_a_stop_hears_whether_it_happened` and 1 more | no |
| 29 | The black screen stays when the shutdown does not go on | `test_the_supervisor_that_ran_the_shutdown_goes_on_only_on_systemds_clear_no` | no |
| 30 | A failed start in a stop is not counted | no | yes |
| 31 | A start in the hand-off that ends in a stop latches unsaved | `test_a_launch_in_hand_off_is_waited_for_and_then_closed` | yes |
| 32 | A repeated stop signals nothing | `test_a_request_after_the_overrun_is_answered_at_once_and_keeps_the_close` | no |
| 33 | A request for an earlier login's stop leaves no choice here | `test_a_stop_of_an_earlier_login_gets_this_logins_choice_only_when_he_asks_here` | no |
| 34 | A restart does not consume closed | `test_a_start_he_asks_for_ends_his_choice_before_anything_is_launched` and 1 more | yes |
| 35 | The window goes with a stop that finds nothing | `test_a_window_that_waits_for_him_outlasts_a_stop_with_nothing_running` | yes |
| 36 | Conclude arms no deadline on the disk | `test_a_choice_that_cannot_be_written_still_holds_and_is_said` and 8 more | yes |

## Left in order

1. The review.
2. 372c moves the pins behind the two start doors.
3. 372d through 372f add styles and OFF, `world off` and `world on` behind the image switch. A style is row 2 of `rest()`, and its
   settings write belongs before `close_record()` closes a confirmed stop. `waits` is a second value in `chosen()` and row 5.
4. 372g verifies rendered Wayland windows, real Java hand-off and real session teardown in a private VM.

# 372a crash sweep (the state before 372b)

## Done

- The sweep judges all four groups from the second-run brief on the switchless image. It uses live request and wrapper events to set the expectations, replays both generations, and compares failure fingerprints in both directions. `open_for_lead()` is gone.
- Added `retry` after an unconfirmed shutdown with all three systemd answers, `retry` while signalled Java is still stuck, and a click in Prism after *quit* followed by a crash and a replacement in the restart wait. Stuck-window retry keeps the open stop and choice while Java lives and settles to *quit* after its exit.
- The fake guard makes its shutdown request one fake second after startup when an adopted game has no final stop to resume. The sweep checks the running game before the guard request, and the guard's save and close answer afterwards. A shutdown already awaiting its save is exercised through the reconnected Java peer. Tests also refuse the save and leave it silent through its deadline.

## Findings from the four groups

| Group | First replacements | Finding |
|---|---:|---|
| Wrapper reply lost | 92 | Before the authorization write, the attempted launch adds no count. After the write, the refusal without a report expects `killed`. After the PID request, the wrapper stops Java and explains the failed start. Today an open stop can turn that failure into `unsaved` and lose the count, and a replacement can carry an old login's backoff. R2, R3 and D4 distinguish a lost choice, hand-off accounting and inherited backoff. |
| `stopping`, Java alive and no signal sent | 191 | The fake guard lets an adopted game close from a confirmed save. When the signal was already recorded, the oracle stops at the teardown boundary with Java alive and forbids another supervisor signal. Today's replacement can show *stuck* instead of respecting current shutdown evidence. R17 covers the evidence error. The signal-resend mutation is caught as limit 5. |
| Shutdown before save, without confirmation from systemd | 54 | With a save answer, today's replacement can close Java and still leave a shutdown block. With a refusal or a timeout it can close Java unsaved and latch, where the plain stop should be called off, clear its choice and leave the game running. R17-save covers these paths. |
| Reboot with a standalone exit file | 117 | Today's code ignores these files, including exit 0. No baseline failures here. The mutation that matches an exit file without a launch identity is caught under R24. |

After an unconfirmed shutdown, today's replacement can hide home and search behind the inherited block. A clear negative at `retry` still refuses the start. With no answer, `retry` fails to explain the uncertainty and leaves home hidden. The named checks file the startup mismatch under R17 and the retry mismatches under R17-retry. The stuck and Prism-click checks pass on the current code.

### First-run oracle correction

The first run could expect *quit* in `restart/due` after the earlier deadline was retired and before Prism was called. Section 5's event table says, “An empty restart accepts or continues the requested start.” The replacement now owes the start at that cut. The old R8 rows for that expectation disappeared.

## Baseline

| Measure | Count |
|---|---:|
| Live sweep cases | 80 |
| Live-run boundaries observed / distinct cut images | 6,908 / 1,558 |
| Replacement boundaries observed / distinct second cuts | 469,055 / 37,521 |
| Replay endings judged, first and second generation | 7,327 + 37,521 = 44,848 |
| Distinct observed endings / distinct state and reason pairs | 156 / 13 |
| Known failing comparisons in the sweep / named checks | 19,798 / 14 |
| Fingerprinted baseline rows | 865 |

| Defect or rule | Sweep mismatches | Named mismatches | What differs |
|---|---:|---:|---|
| D1 | 462 | 2 | An inherited logout block strands the session. |
| D2 | 306 | 1 | A completed stop loses *quit* before it is published. |
| D3 | 25 | 1 | The older Prism request runs Java after “Nothing to stop.” This is section 13 limit 6. |
| D4 | 3,108 | 1 | A quit, waiting window or restart delay carries into a different login. |
| R2 | 12 | 0 | A cancelled or unaccepted start loses the closed choice. |
| R3 | 1,483 | 0 | Wrapper accounting differs or the game lock is still held when the ending is settled. |
| R5 | 24 | 0 | The game is adopted but its cancellable logout's admission block remains. |
| R8 | 521 | 0 | A close or interrupted restart loses the recorded choice. |
| R9 | 44 | 0 | An older exit report starts the world over a newer stop. |
| R17 | 5,384 | 3 | The resting session ignores current shutdown evidence or trusts an inherited shutdown block. |
| R17-save | 505 | 4 | An unconfirmed shutdown is resumed as final. |
| R17-retry | 0 | 2 | Retry ignores a clear negative or fails to explain a timeout and preserve access to home. |
| R28 | 1,638 | 0 | Settlement of an old stop or end obstructs the new login's start. |
| R29 | 5,257 | 0 | An overrun join loses the saved close and leaves false accounting, a false latch or a restart. |
| R30 | 1,029 | 0 | A join keeps a restart or gives the caller the wrong outcome. |

Rows came from `ARESOS_SWEEP_BASELINE=1 bash .work/372/sweep-runner.sh test_aresos_crash_sweep`. The generation run reported baseline mismatches in three tests against the previous table. The regenerated table was compared against two full runs. To print a comparison by case, login and cut, set `ARESOS_SWEEP_CASE=stop/world ARESOS_SWEEP_CUT=same:1:13` when running the sweep module. A named check can also be selected by its case, for example `ARESOS_SWEEP_CASE=shutdown/quit/retry-unknown`.

## Verified

| Command | Result |
|---|---|
| `bash .work/372/sweep-runner.sh test_aresos_crash_sweep` | `Ran 9 tests in 28.295s`, `OK`. Repeat `Ran 9 tests in 28.566s`, `OK`, with identical counts. |
| `bash .work/372/run-one.sh test_aresos_guardian` | `Ran 110 tests in 6.312s`, `OK`. |
| `bash .work/372/run-one.sh test_aresos_desktop` | `Ran 236 tests in 274.597s`, `OK (skipped=1)`. The existing real JVM scope test requires a user systemd manager. The fake wrapper printed its expected lost-hand-off messages. |

The tests ran serially through the isolated runners. The diff is confined to the two sweep files and this report. `.work/` contains no files over 500 MB.

### Mutation checks

The seven original scratch mutations and seven new ones all changed the baseline, with an assertion mismatch for each. The runs used the sweep runner with one scratch supervisor mounted per run. The two batches took 4.966 s and 4.376 s wall time. Individual times are from unittest.

| Scratch mutation | Catch | Time |
|---|---|---:|
| Keep the logout block | `logout/world` keeps the block after the cancellable logout. | 0.545 s |
| Account for a crash twice | `crash/world` counts two at rest. | 0.345 s |
| Ignore the lock | `stop/world` starts Prism at the accounting write while the wrapper still holds the lock. | 0.609 s |
| Clear a latch on stop | `stop/latch` drops `crashes`. | 0.129 s |
| Skip adopting a verified Java | `stop/world` latches `killed` over a live game. | 0.562 s |
| Suppress the message window | `stop/auth` loses the sign-in instructions. | 0.148 s |
| Drop the last stop caller | `restart/world/stop/after-signal` loses the joining caller. | 0.673 s |
| Forget the accepted wrapper | `crash/loading` starts again after the authorization rename and the lost reply instead of latching `killed`. | 0.420 s |
| Match a standalone exit | `quit/world` latches after reboot from an exit file without a launch identity. | 0.218 s |
| Resend recorded SIGTERM | `stop/world` sends an extra signal and loses the live-Java ending, including with systemd `stopping`. | 0.623 s |
| Skip the resumed shutdown's save | `shutdown/world` leaves Java running after replacement despite positive shutdown evidence. | 0.515 s |
| Admit retry during shutdown | `shutdown/quit/retry-stopping` starts Prism after systemd confirms shutdown. | 0.102 s |
| Discard the stuck stop when retry clears its window | `restart/world/stop/overrun/retry-stuck` loses the confirmed open record. | 0.102 s |
| Lose the deadline on replacement | `crash/quit/prism-click` starts immediately on replacement during the wait. | 0.469 s |
