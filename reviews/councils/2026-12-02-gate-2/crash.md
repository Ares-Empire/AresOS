REDESIGN

**Findings, worst first**

**Checked** against `f9203ed2` by source inspection and in-memory replay. Outcomes for unbuilt G2 are **assumed** from its specified ordering. Program filenames are relative to `os/config/usr/libexec/`. `G2` refers to `docs/design/GATE-2-OFF.md`.

1. **blocks — `world off` can commit while Java still runs.** After a confirmed save, I made the replacement’s PID watch fail while the same JVM lived and held the lock. Today it closes the stop record as `saved`. G2 would write Picture and show OFF while Java could still write. Distinguish watch failure from confirmed exit. Keep the `off` record open until exit and lock release, then write the style and close the record. This also prevents a lock timeout from reporting “not changed” after Picture was written. (`aresos-desktop:1979–2006,3917–3920,4171,4533–4544`; `G2:224–238`.)

2. **blocks — A stale shutdown can still black out a live login.** A shutdown block survives, labwc lives, systemd times out once, and row 1 suppresses home and search indefinitely. Even after removing the block with systemd reporting `running`, I got `STOPPING/session` when an adopted shutdown finished. Revalidate the block and the open stop’s kind together, including when shutdown joined another stop. While evidence is uncertain, inhibit launches, keep home and search available, and recheck. For empty logout or shutdown, commit W2 before publishing the block, or removing it after a crash can revive a cancelled wait. Check for positive teardown evidence before a row-5 launch if death preceded the block. (`aresos-desktop:2120,2712–2713,3742–3756,3789–3791,4095–4098,4235,4602–4607`; `G2:122–136`.)

3. **blocks — A late exit can undo a newer `stop`.** With an unexplained end latched, `stop` found nothing. A late crash then armed `restarting`. With an earlier login’s late exit 0, I got an immediate start after this login’s `stop`. `new_session()` saves an empty disposition before `begin()`. Death between them leaves row 5. Record `quit` alongside the unresolved latch when stopped. Reconciliation can correct the count and latch while preserving that newer choice. (`aresos-desktop:2568–2575,2674–2708`; `G2:144–148,283`.)

4. **blocks — W3 can give yesterday’s quit today’s key.** In a retained runtime directory, a new labwc can inherit an unaccounted exit 0 or a saved open stop. Both identify the login only by instance. W1 can suppress the new login’s world by writing `quit` under the replacement’s key. Carry the originating login key with the launch, unresolved end and stop. Account old outcomes and retain their latches without importing their decisions. (`aresos-desktop:1697–1704,2489,2658–2666,3762,4201–4207`; `G2:86–89,192`.)

5. **blocks — `forget-hub` reaches row 5 without an owed start.** It clears `world_missing` and the disposition together, then explicitly asks for `retry`. I replaced the supervisor before `retry` and got SETUP with another Prism launch. Write a decision that waits for `retry` in the same reset. (`aresos-desktop:1251–1254,3137–3145`; `os/tests/test_aresos_desktop.py:2378–2386`.)

6. **fix in the text — Finish step 5 before `rest()` can act.** `account_for()` can itself close the matching stop or leave a wrapper hand-off pending. Preserve that wait. On confirmed `off`, update the cached style before closing and accounting once. Then apply the guard using the settled save, reconcile late facts, validate the block, drop the normal style’s decision, and select once. Otherwise the cached Minecraft style can select row 5 after Picture was written. Defer the guard for an adopted game. W1 owns the close decision across `finish_stop()` and `settle_stopped()`. (`aresos-desktop:1944–1951,2014–2020,3241–3267,4112,4171–4207`; `G2:115–126`.)

7. **fix in the text — A failed `world on` write can bypass admission.** Rename makes `minecraft` visible before the proposed directory fsync. If fsync fails and the error path deletes `waits`, replacement sees row 5 and starts under pressure. Retain `waits` when the rename took effect or its outcome is uncertain. Step 5 already drops it if Picture survived. (`aresos-settings:79–96`; `G2:85,247–255`.)

8. **fix in the text — Claim the socket before reading state.** The keeper waits for its child, but a separately started successor reads state before probing the socket. I constructed it before a quit and started it afterward. It launched Prism again. Hold exclusive ownership from before the state read through socket unlink. (`aresos-desktop:1630,4823–4845,5227–5230,5325–5328`.)

9. **known limit — Recorded SIGTERM can mean zero signals delivered.** Death between the write and send left my adopted game running, with `RECOVERY/stuck` after 60 seconds. Document this cut for stop, restart, logout and off. The owner can ask again. (`aresos-desktop:3904–3915,4237–4239`; `os/tests/test_aresos_guardian.py:928`.)

**What held**

**Checked.** I replayed 226 before/after snapshots with in-memory files and fake processes across stop, restart, logout, shutdown, quit, crash, kill and adoption. All four section-2 defects reproduced. The wrapper lock prevents simultaneous JVMs. A forgotten Prism’s exit is matched by process, and a heartbeat needs a current JVM and acknowledged nonce. (`aresos-desktop-java:231–246`; `aresos-desktop:2311–2313,5161–5162`; `G2:43–57`.)

Keep row 5 after these fixes. A “start owed” mark costs a write on every start and can leave boot waiting for an owner request after one supervisor death. It also leaves shutdown ambiguity and stale writers unresolved. (`G2:383–385`.)

**Wider problem.** A replacement needs to know which login and which owner action produced each record, especially when older evidence arrives last.

# Round 2, the cross-check

## 1. Cross-check

**Checked** against `f9203ed2`. `S` denotes `os/config/usr/libexec/aresos-desktop`. Outcomes for the unbuilt proposal are **assumed**.

- **Goal 1 — Confirm.** Shutdown overwrites the stop kind. Keeping `style` independently preserves Picture through a shutdown joining the stop. (`S:3783–3791`)
- **Evidence** marked no finding `blocks`. I confirm its adopted-shutdown counterexample. (`S:4095–4098,4235`)
- **Records 1 — Confirm.** Test replacement and power loss separately. Reboot expires `waits`, while a durable, confirmed Picture request must survive. (`S:491–519,4182–4197`)
- **Records 2 — Confirm the false reply.** Commit Picture after lock release. The missed SIGTERM remains a **known limit**. Automatic resend would change the tested one-signal contract. (`S:3904–3919`, `os/tests/test_aresos_guardian.py:928`)
- **Records 3 — Confirm.** Preserve unreadable settings during automatic replay. After rename, directory-fsync failure leaves the new style visible with uncertain durability. Keep the pending choice and report that uncertainty. (`aresos-settings:79–96,110–115`, `S:511–519`)
- **Records 4 — Confirm.** Carry the validated originating login. Null must compare exactly, and two unidentified labwc sessions remain indistinguishable in a retained runtime directory. The lead’s ten-second finding makes rapid relogin a concrete case. (`S:3646–3658,4562–4582`)
- **Records 6 — Confirm.** Cover stop-timer restart, late reports, `forget-hub`, and pin-free handling of `status` and `use-home`. (`S:2702–2708,3030,3137–3166,3368–3374,4105–4107`)

The proposal addresses my blockers 1, 3, 4 and 5. For 2, downgrade a disproved adopted shutdown and keep both start doors from hiding the home during uncertainty. I retain 6–8 on reconciliation order, settings failure and supervisor ownership, and 9 as a known limit. (`S:2071–2076,4095–4098,4823–4845`)

## 2. Proposed correction

**a.** Three sequences need explicit rules.

- `waits` → empty shutdown → replacement → systemd says running. The sampler can revive the cancelled request. Write `closed` before publishing the block. Conversely, a clear sample must consume `waits` on behalf of the original request, or `waits` survives launch and outranks a subsequent crash deadline. Stage `waits` durably before changing Picture to Minecraft. (`S:3744–3756`, `docs/design/HOME-OUTSIDE.md:1842–1847`)
- An unexplained end latches `killed`. Exit 0 arrives late in the same login. Recover `closed` for that launch if no newer act superseded it. Otherwise clearing the latch can reopen a world the owner quit. Preserve `setup_closed` for unfinished first setup. (`S:2561–2575,2674–2682`)
- A style-bearing stop overruns. A second stop replaces its open record and loses Picture. Carry the pending style forward. A later `world on` must explicitly cancel or refuse it. (`S:3758–3763,4074–4078`)

**b.** Fewer rules. Keep choice independent of accounting and retire obsolete windows and deadlines when admitting a start. A separate “start owed” mark is unnecessary.

**c.** Selective refusal requires a per-request identity that survives Prism forwarding. Today a delayed automatic launch and the owner’s Launch button send the same origin fields. Refusing the next wrapper can reject the button and admit the cancelled request. (`aresos-desktop-java:238–242`, `S:1124–1126,2465–2471`)

**d.** Ship login-bound choice, atomic stop and call-off, and block recovery first, with crash and rapid-relogin tests against today’s quit window. That fixes defects 1, 2 and 4 independently of OFF.

## 3. Verdict

**CORRECT** for the amended proposal. One missed integration detail concerns update health. The listener rejects a root peer before reading `status`. Have the job query as the session user, as CI does, preserve the status fields, and test `off`, `quit` and `waits` as healthy, including Picture with a dormant world latch. (`S:4949–4955`, `os/ci/overlay/checks.py:263–272`)
