# 380a and 380b: the fix check, and the question about the rules

A fresh Codex agent (`gpt-6.2-astra`, high), 2026-12-03, at c04d234a.

Reviewed `c04d234ad237c8d0e87f7ec2874d567e6036fa63`. Four of the ten findings remain open. I reproduced a refused Picture pick cancelling a scheduled Minecraft restart, and a Picture pick reported as `saved` reverting to Minecraft after reboot.

### BLOCKING

- **A1.2 OPEN — Busy changes the launch choice.** While Java’s exit report is outstanding, Picture takes the live-game path and writes `closed` before trying the settings lock. If the lock is busy, the owner hears `unchanged` and “Nothing changed,” but the replacement suppresses the scheduled restart. Contention between the first and second lock attempts produces the same result. Defer the styled stop’s `closed` write until the locked commit and preserve the prior restart deadline on refusal. `os/config/usr/libexec/aresos-desktop:4725,4749` **RUN**
- **A1.3 OPEN — `pending` can still disappear on reboot.** The memory-only confirmation case is fixed. With settings already unreadable when the owner explicitly picks Picture, contention after a confirmed save returns `pending`. On simulated reboot, replay preserves the unreadable file, closes the obligation, and selects Minecraft. Persist permission to replace the specific unreadable contents covered by the explicit pick, or report uncertainty when replay cannot deliver it. `os/config/usr/libexec/aresos-desktop:5430,5439` **RUN**
- **A1.7 OPEN — A later attempt can reverse `saved`.** An explicit Picture repeat encounters one failed read of the matching Minecraft keeper pick. It writes Picture and reports `saved` when accounting closure fails. On reboot the keeper file is readable again, and replay writes Minecraft. Durably bind the accepted repeat to that launch before reporting success while the stop remains open. `os/config/usr/libexec/aresos-desktop:5425,5453` **RUN**
- **New — A failed direct start disables the keeper terminal’s recovery command.** After the keeper gives up, direct `supervise` removes its note. I injected listener initialization failure. No supervisor remained, and the next recovery attempt failed on the missing note. Restore the previously valid note under the runtime lock if initialization fails before publishing a listener. `os/config/usr/libexec/aresos-desktop:6572` **RUN**

### SHOULD FIX

- **A1.6 OPEN — A durable pick becomes `pending` on repeat.** The keeper’s failed settings rename now reports `pending`, and failed accounting closure correctly reports `saved`. Repeat that saved Picture pick under contention and it reports `pending` although Picture is still durable. Retain the last confirmed settings write for the open stop. `os/config/usr/libexec/aresos-desktop:5439` **RUN**
- **New — `unchanged` can become Picture on reboot.** Failure to write the overrun phase clears the durability flag for a save confirmation already synced. The reply says `unchanged`; reboot applies Picture. Track the last durable confirmation independently of later phase-write failures. `os/config/usr/libexec/aresos-desktop:4518,5289` **RUN**
- **New — Startup waits have no deadline.** A suspended recovery writer can hold a normal start indefinitely. A duplicate supervisor also holds the exclusive runtime lock during a blocking listener probe. Bound lock acquisition and make the probe nonblocking, treating a full queue as occupied. `os/config/usr/libexec/aresos-desktop:6112,6664` **READ**, lock scope confirmed **RUN**.

### Closed findings

- **A1.1 CLOSED.** A matching keeper pick survives either settings-write cut and wins when hand-off confirmation arrives later. A foreign pick has no authority. `os/config/usr/libexec/aresos-desktop:6618` **RUN**
- **A1.4 CLOSED.** Direct and keeper starts serialize with recovery through listener creation. A duplicate is refused and releases the lock. `os/config/usr/libexec/aresos-desktop:6572,6736` **RUN**
- **A1.5 CLOSED.** A stop without a launch ID closes without changing the saved home. `os/config/usr/libexec/aresos-desktop:6596` **RUN**
- **B1.1 CLOSED.** Exit, replacement, and watchdog termination invalidate the watched home. A queued echo cannot start the save. `os/config/usr/libexec/aresos-desktop:4455` **RUN**
- **B1.2 CLOSED.** GTK rejects the early ping and answers a fresh one after catalogue delivery, including an empty catalogue without keyboard focus. `os/config/usr/lib/aresos-home/aresos_home/helper.py:430` **RUN**
- **B1.3 CLOSED.** All three logout refusals preserve the outstanding Picture question. `os/config/usr/libexec/aresos-desktop:4708` **RUN**

**KNOWN LIMIT.** A dropped status reply or late drawing turn temporarily refuses Picture. The owner can retry. `docs/design/GATE-2-OFF.md:580` **READ**

**Verification.** Used `nice -n 15`, one module at a time, with `unshare` after the supplied runners failed network-namespace setup. Stop timelines passed 7/7, crash sweep 12/12, helper ping tests 5/5, and `os/tests/test_zz_two_rounds.py` 12/12. Unix-socket restrictions affected guardian (343 run, 7 failures), settings (41 run, 7 failures, 2 errors, 2 skips), and the native-home wire test. I did not verify the full socket exchange, a real compositor session, or physical power loss. No commits or pushes.

VERDICT: NOT SAFE

## The rules, checked by the same reviewer

The lead asked whether the gaps are local or the rule is wrong, with a first version of the part "Revised after two reviews" in the brief. The version in the brief has the changes below.

**The rule is wrong in part.** Relaxing `pending` removes the need to prove what several files will contain after reboot. Two rules still rely on undoing a change after another decision may already have depended on it.

**1. Findings.** The revised meanings close **A1.3, A1.6, and `unchanged` becoming Picture** for accepted work. Rule 5 closes **the waits** if every startup path uses the deadline and a full listener queue counts as occupied. Rule 3 closes the specific **A1.7** reversal after a *successfully synced* removal. **A1.2 and the keeper note remain open.**

**2. One unlucky moment can start an unrequested world.** The owner quits Minecraft. Before the wrapper reports exit 0, Picture stages `closed`. The exit handler sees that choice and therefore skips recording the owner’s quit. The settings lock is busy. Rule 1 restores the earlier choice, which was empty. With neither `closed` nor a restart deadline, `rest()` starts Minecraft. Restoring the snapshot exactly is what loses the quit. `os/config/usr/libexec/aresos-desktop:3210,3230,2264`

One startup failure also suffices to lose the terminal’s style command. After the keeper has given up, a direct supervisor listens and removes the note, then fails in `watch_signals()` before `Supervisor.start()` brings up the home. No keeper remains to restore the note. `os/config/usr/libexec/aresos-desktop:6577,6191`

**3. Smallest wording changes.**

- **Defer the styled choice while the previous exit is unresolved.** Account for that exit first. On contention, preserve the choice and deadline that accounting produced. A plain stop that joins retains its own effect. This avoids rollback entirely.
- **Refuse before the first change to the owner’s choice.** If unlink succeeds but directory sync fails, the keeper pick is already gone from the running system. Calling that `unchanged` is false. Once removal succeeds, uncertainty is `pending`. Preserve Gate 2’s refusal of a conflicting repeat. The simplest `saved` test is synced settings and no open styled stop. `os/config/usr/libexec/aresos-desktop:6638`
- **Keep the gave-up note valid for that login across direct starts.** The runtime lock excludes recovery during startup, and the listener excludes it while serving. Remove the keeper’s separate pre-spawn revocation when adopting this rule.
- **Allow a final refusal when the save fails.** A cancelled stop has nothing pending. Keep Minecraft running and say the style stayed unchanged. Reserve “being finished” for work that still has a retry. Replace `aresos-settings get home` with “read `home` from `aresos-settings get`.” That shows the current setting; replay may still change it. Promise that a Picture switch requires a confirmed save before stopping Java. A power cut during saving cannot guarantee a saved world.

RULES: CHANGE — defer `closed`, preserve recovery authority across direct starts, and distinguish cancelled work from pending work.
