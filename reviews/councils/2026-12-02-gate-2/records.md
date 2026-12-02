CORRECT

### Findings

1. **The OFF table needs separate rules for supervisor death and power loss — blocks.** **Checked:** The worktree is on Btrfs. File fsync followed by rename gives readers a whole file. After power loss the old name can still win, or the destination can be absent if it never reached disk. Successful directory fsync commits the replacement. **Assumed recovery matrix** with working storage: before the stop record, Minecraft follows its usual boot policy. Minecraft plus an unconfirmed open stop latches `unsaved`. Minecraft plus a confirmed open stop replays Picture. Picture plus an open or closed stop stays OFF. A successful close cannot outrun the earlier settings fsync. With no JVM, the settings write alone decides. For ON, either file can be newer. Picture with or without `waits` stays OFF. Minecraft with or without `waits`, including after `begin()` clears it, follows new-login policy because the old decision expired. Make `waits` durable before changing `home`, as the parent gate requires, and test the reboot pairs explicitly. `aresos-desktop:491–519,1211–1241,4182–4197`, `docs/design/GATE-2-OFF.md:219–255`, `docs/design/HOME-OUTSIDE.md:1838–1847`. [Linux fsync](https://man7.org/linux/man-pages/man2/fsync.2.html) · [Btrfs tree log](https://github.com/torvalds/linux/blob/master/fs/btrfs/tree-log.c)

2. **OFF can stall or report the wrong outcome — blocks.** **Checked:** Kill the supervisor after it records `sigterm` and before it sends the signal. The successor adopts Java, restores `sigterm=True`, and waits without signalling. Reissue SIGTERM through the verified pidfd within the existing deadline. **Assumed:** Under §6, Java can exit, Picture become durable, and the wrapper still hold the lock when the deadline fires. The promised “not changed” would be false. Wait for the lock before committing Picture, and report the committed style if later bookkeeping fails. `aresos-desktop:3901–3919,3827–3842,4066–4078,4215–4243`, `aresos-desktop-java:258–272`.

3. **The settings writer needs explicit failure outcomes — blocks.** **Checked:** Module loading skips `main()`. `set_value` bypasses CLI validation, logs read problems, replaces unreadable contents with the surviving choices, and propagates write errors. Reads follow a symlink and rename replaces the link. `home` would skip the volume plate. **Assumed:** A second writer holding the proposed lock can stall socket, signal and timer handling for two seconds. That bounds acquisition only. Use nonblocking acquisition with a loop deadline, and have every writer lock the same directory through fsync. Refuse symlink writes and preserve unreadable files during automatic replay. On ENOSPC before rename the old style holds. After rename a failed directory fsync leaves the new style visible with uncertain durability. Keep `waits` if Minecraft is visible, and report uncertainty if the fallback `quit` or stop close also fails to save. `aresos-settings:35–76,79–144`, `aresos-desktop:3629–3638,4155–4157,4911–4921`.

4. **Binding only the final decision leaves a login hole — blocks.** **Checked:** labwc exports its PID. `session_key()` pairs it with `/proc` start ticks, separately from the pidfd watch that checks name, UID and runtime directory. PID reuse normally changes the ticks, which can repeat across boots. Missing or unreadable identity gives `None`. Without a watch, logout is refused and startup can continue. **Assumed:** With a kept runtime folder, W3’s instance fallback can carry a quit into another login or lose it after a transient probe failure. An old open stop or late exit can also acquire the *new* login’s identity when settled. Cache a validated login identity and carry the originating identity through launch and stop accounting. Specify the missing-identity fallback. `aresos-desktop:1329–1339,1913–1929,2655–2658,3646–3658,3924–3936,4000–4018,4199–4213,4501–4508,4562–4582`. [labwc manual](https://labwc.github.io/labwc.1.html)

5. **The rollback table overstates what R29 preserves — fix in the text.** **Checked:** R29 ignores `home` at boot and drops it on `set`. It ignores expired dispositions. A matching unknown state with numeric `retry_after` still arms a restart. Closed stops stay history. R29 closes open `off` without applying its style and latches `unsaved` if unconfirmed. On return, Picture holds with the switch if retained. An absent `home`, Minecraft, or no switch gives normal startup subject to surviving latches and guard/exit reconciliation. A stop R29 already closed cannot replay Picture. Require null deadlines for OFF. The frozen list is R28’s ten base keys. R29 separately supports `stop` and `first_home`. `aresos-settings:61–68,110–115`, `aresos-desktop:1211–1241,1893–1909,1957–1964,2024–2037,2077–2079,3239–3274,4182–4197`, `os/tests/test_aresos_guardian.py:33–48`.

6. **Section 7 misses routes and a latch writer — blocks.** **Checked:** `begin()` alone calls `start_launch`. Its callers are startup, backoff, `retry`, `start_again` after a stop, and `new_session` after an earlier launch is explained. `pending()` covers helper health, native-home retries, covers and black screen, JVM exit, backoff, Prism grace, both hand-off deadlines, pressure, unresolved checks, startup and heartbeat timeouts, healthy reset, stop progress and save deadlines. Add explicit `world on`, stop-timer → restart, and late `jvm_failed`/`jvm_exited` → reconciliation, including explained quits. Socket dispatch also covers `jvm_start`, `jvm_started`, `lifecycle_hello`/`world_saved`, `save`, `stop`, `restart`, `logout`, `status`, `retry`, `forget_hub`, `use_home`, `hide_cover` and `search`. `forget_hub` can clear `world_missing`. Gate that mutation in Picture and give `use_home` and `status` defined behavior before pins load. `aresos-desktop:1964,2093,2702–2708,2970–3054,3134–3166,3368–3387,3501–3513,3983–3995,4107,5018–5058`.

### What held

**Checked:** In-memory R29 probes accepted schema 1 with the new nested fields and ignored OFF with a null deadline. The wrapper takes the lock before asking for admission and refuses when the supervisor is absent. I did no live-session or power-cut testing. `aresos-desktop:1211–1231,1893–1909`, `aresos-desktop-java:229–250`.

The wider problem is treating a successful rename, a completed stop and a decision that belongs to this login as interchangeable evidence.

# Round 2, the cross-check

## 1. Cross-check

Line references are to `os/config/usr/libexec/aresos-desktop` unless named otherwise.

- **Goal 1 — confirmed.** Shutdown rewrites the stop kind. Keeping `style` independently preserves the Picture request through a join or overrun. `:3783–3791,4066–4078`
- **Crash 1 — confirmed.** Failed adoption falls through to exit accounting. Require positive exit evidence and a free lock before committing Picture. `:1974–2006,3917–3920`
- **Crash 2 — confirmed.** `finish_stop()` can enter `STOPPING` on the saved kind alone. Revalidate the stop and block together. `:4091–4098`
- **Crash 3 — confirmed.** A late explanation can clear the latch and reenter `conclude()`, which can schedule a restart or call `begin()`. `:2561–2575,2690–2708`
- **Crash 4 — confirmed.** Stale stop settlement matches on instance alone. The lead’s runtime-folder finding makes this reachable on a quick relogin. `:4199–4207`
- **Crash 5 — confirmed.** `forget-hub` can clear the latch and disposition before the requested `retry`. A replacement can start in between. `:1251–1254,3137–3145`

Evidence marked none `blocks`. I downgrade my recorded-but-unsent SIGTERM cut to a **known limit** if the timeout tells the owner to retry. My rollback finding changes because `choice` is a new optional top-level key. R29 drops it on save, which is acceptable across a reboot. Test that round trip. `:1233–1241,3904–3915,4237–4239`

## 2. The proposed correction

**a.** Independent style and positive exit proof close Goal 1 and Crash 1. Explicit choice closes Crash 3 and 5 if late accounting preserves it and `forget-hub` saves it with the reset. Origin keys close Crash 4 when the login is identifiable. Crash 2 closes only if resumed stops and their finish path also use current shutdown evidence. Still open are settings write failures and durability, missing identity, preserving a pending hand-off, and the full door audit. An empty logout must still proceed if its choice write fails. `:2008–2020,3629–3638,4091–4114`

**New break:** `world on` writes `waits`. A clear sample admits it and the JVM runs. The sampler is forbidden to consume `waits`. The JVM crashes, then the supervisor dies during backoff. Its successor finds `waits` above the crash deadline and admits again on the next clear sample. Make admission consume that specific request once. Write `waits` before changing Picture to Minecraft, and consume it at launch admission so a crash before admission preserves the fresh-sample requirement. `docs/design/GATE-2-OFF.md:242–255,294–312`

**b.** Fewer rules overall. Stop kind can govern stop behavior, choice can govern admission, and accounting can update outcomes independently. Retire the special `off` kind and the general clearing in `begin()`. Keep an explicit consumption rule for `waits`.

**c.** Selective refusal requires a launch-attempt ID that survives Prism handing the request to an existing process. Today `jvm_start` carries the wrapper PID, Java and instance paths. “Refuse the next wrapper” can refuse a manual Launch instead. Defer defect 3 unless that identity can be carried end to end. `:1107–1114,1121–1126,2465–2475`, `aresos-desktop-java:238–242`

**d.** Ship login provenance, durable stop/logout choice, and recovery of stale logout and shutdown blocks first. Keep today’s quit window and preserve adoption and hand-off. Sweep replacement and quick relogin before adding styles.

## 3. Verdict

**REDESIGN.** Replace W1–W4 with explicit choice and one-time admission. The missed integration is `status`: the socket rejects a root peer. The post-update job must query as the session UID and count all OFF reasons as healthy while preserving `ready` as JVM readiness. `:3147–3154,4945–4954`
