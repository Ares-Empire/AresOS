# Review 2a: the first fix round of step 372b

Codex `gpt-6.2-sol`, high, fresh, 2026-12-03. Focus: the lead's commit and rules 3 to 5.

Reviewed `f52440e3165f429b9c3bab2bab011980cc78dbba`. The stop and restart fixes cover most of the original sequences. A replacement can still falsely confirm that there was nothing to save, and a repeated `stop` can still be followed by an automatic start.

## First-round findings

| Finding | Status | Evidence |
|---|---|---|
| A1 | LIMIT AGREED | RUN — A reconnecting guard makes a fresh request. The supervisor reassesses it, and the code now documents that behavior. |
| A2 | NOT FIXED | RUN — The same supervisor preserves a refusal or a save it still owes. A replacement can infer `nothing` after losing that evidence. |
| A3 | NOT FIXED | RUN — The unverified pidfd is closed without a signal. Adoption retries verification. The first handover rejects the transient failure immediately and the wrapper ends Java. |
| A4 | FIXED | RUN — A clear systemd negative restores the recovery window and usable home before `retry` refuses on memory pressure. |
| A5 | NOT FIXED | RUN — The original late-wrapper sequence holds. An expired joined stop can still withdraw the closed choice before the known end is accounted for. |
| A6 | NOT FIXED | RUN — The matching saved record survives a join. An exit report received before pidfd dispatch still lets a request open a stop on dead Java. |
| A7 | NOT FIXED | RUN — The missing-block, preceding-logout and failed separate logout cases hold. Calling off the adopted shutdown itself erases the reminder during continued systemd silence. |
| A8 | LIMIT AGREED | RUN — A confirmed save followed by exit 137 can still lead to the restart the owner requested. |
| A9 | FIXED | RUN — Door 2 accounts for the previous exit before admission. A resulting latch refuses the wrapper, and a queued old pidfd event leaves the new launch alone. |
| A10 | LIMIT AGREED | RUN — The first supervisor with a fresh runtime can still start Prism during teardown. |
| A11 | NOT FIXED | RUN — Restart works after accounted setup cancellation and reports a queued lock wait correctly. Before Prism’s exit event is dispatched, it can still promise a start that never happens. |
| A12 | FIXED | RUN — Dismissing `stuck` preserves the signalled Java’s stop, choice and independent damage latch through its exit. |
| A13 | LIMIT AGREED | RUN — A late report can leave the old count unchanged after a newer latch or `retry`. |
| A14 | FIXED | RUN — Failed close, overrun and withdrawal writes report `recorded=false`. The replacement can replay the open record. |
| A15 | FIXED | RUN — A restart superseded by logout and shutdown gets `ok=false`. |
| A16 | LIMIT AGREED | RUN — The stale `stuck` window can outlive the wrapper. A new `stop` after lock release restores `quit`. |
| A17 | LIMIT AGREED | RUN — The command reports an unreadable lock. The window can still misdescribe it until a new `stop`. |
| B1 | NOT FIXED | RUN — A clear systemd reversal before the save refusal still leads to SIGTERM. I disagree with this limit. |
| B2 | FIXED | RUN — After an adopted shutdown **with a confirmed save**, two replacements preserve the reminder and `retry` refuses while systemd is silent. |
| B3 | NOT FIXED | RUN — Both directions of the compositor identity change reopen the world in the same login. I disagree with this limit. |
| B4 | FIXED | RUN — Prism’s Play path rechecks a stale shutdown block and admits the start after a clear negative. |
| B5 | FIXED | RUN — A direct wrapper arriving before old exit accounting preserves the crash count. |
| B6 | FIXED | RUN — With the fake clock, entry silence and a late joining probe both leave the guard reply at 60 seconds. |
| B7 | FIXED | RUN — A plain stop succeeds when the game saves and closes even if the joined logout fails. |
| B8 | NOT FIXED | RUN — The failed close write is reported and replayable. Prism still accepts a click silently when it cannot persist the consumed choice. |
| B9 | FIXED | RUN — `restart` reports `starting` when it arms the lock wait, then starts once on release. |
| C-F1 | FIXED | RUN — Prism grace no longer starves the logout timers. The helper and compositor waits both finish within their budgets in the stand-ins. |
| C-F2 | FIXED | RUN — All four request kinds preserve the matching open record’s confirmed save, explanation and SIGTERM mark during the exit wait. |
| C-F3 | FIXED | RUN — Restart from the already displayed `setup_cancelled` window starts a new Prism. A11 covers the earlier event-order gap. |
| C-F4 | FIXED | RUN — A full state disk during a failed start check leaves the recovery window usable and shows the fault. |
| C-F5 | FIXED | RUN — The request waits for the old wrapper’s lock and then answers as an empty stop. A16 and A17 cover the remaining lock limits. |

## Harm still open in the paths under review

| Disposition | Location | Sequence, effect and smallest fix |
|---|---|---|
| FIX · RUN | `os/config/usr/libexec/aresos-desktop:2142`, `:2533`, `:4535`, `:4573` | A supervisor sees the world and receives a save refusal, then dies before recording it. Its replacement reconstructs the launch from runtime and treats the failed handover report as proof of `save=nothing`. The replacement records a confirmed close and loses the unsaved warning. I also reproduced a confirmed reply in one supervisor when it received a ready report but rejected the world as damaged. `ever_ready` only tracks readiness that passed validation. Keep the save unconfirmed when the evidence is a handover failure plus absent local observations. Require affirmative proof that Java never ran, the worlds folder was empty, or the world never opened. |
| FIX · RUN | `os/config/usr/libexec/aresos-desktop:2786`, `:4009` | Java quits normally and the wrapper’s report arrives before the pidfd event. A `stop` between those events opens a record and asks dead Java to save. The owner gets `save=lost` and an `unsaved` recovery window after a normal quit. Detect the proven exit before opening the stop and settle it first. |
| FIX · RUN | `os/config/usr/libexec/aresos-desktop:4012`, `:4450`, `:4603` | An earlier stop waits for a verified JVM watch. Java and the supervisor die at the deadline, before SIGTERM was marked. The replacement knows Java is gone and is waiting for its wrapper. A repeated `stop` joins the expired record, calls it off and removes `closed`. The late crash report then starts Prism. Answer the expired join without withdrawing the record or choice, and finish accounting when the report arrives. |
| FIX · RUN | `os/config/usr/libexec/aresos-desktop:4431` | An adopted shutdown becomes a plain stop on systemd silence. Minecraft refuses the save, so the stop is called off and Java keeps running. The call-off also deletes the shutdown reminder. After Java quits and the supervisor is replaced, `retry` starts Prism while systemd still gives no answer. Keep the reminder until a clear negative. A guardian test currently expects the reminder’s removal and needs to follow the same rule. |
| FIX · RUN | `os/config/usr/libexec/aresos-desktop:3930` | In a continuing login, systemd can already be `stopping` before the guard publishes a block. `retry`, an empty `restart` and Prism Play all admit a start in that interval. Ask the bounded systemd question on explicit start admission even when there is no block. A clear `stopping` answer should refuse the start. |
| FIX · RUN | `os/config/usr/libexec/aresos-desktop:2700`, `:4928`, `os/config/usr/libexec/aresos-desktop-java:316` | The initial JVM identity read succeeds, but verification after opening its pidfd temporarily fails. The supervisor rejects the handover after one attempt, so the wrapper ends Java and the owner loses the requested start. Keep a bounded verification retry on the initial handover path and acknowledge it only after a positive PID and tick match. |
| FIX · RUN | `os/config/usr/libexec/aresos-desktop:4354` | Prism exits during setup and `restart` is handled before its exit event. The owner hears “Minecraft is already starting,” then lands in `setup_cancelled` with no new Prism. Check the process’s current exit status before counting it as an ongoing start. |

## Known limits in the brief

- **B1 — DISAGREE.** A cancelled shutdown can still close a world after Minecraft refuses the save. Recheck systemd within the remaining budget before sending SIGTERM on an unconfirmed save. `os/config/usr/libexec/aresos-desktop:4252`
- **B3 — DISAGREE.** A temporary identity read failure on the same live compositor breaks the central promise. Keep the keeper’s verified compositor identity across replacements and defer the default start while that identity is uncertain. `os/config/usr/libexec/aresos-desktop:4370`
- **A8 — AGREE.** The owner explicitly requested a restart, the save was confirmed, and Java’s exit and lock release precede the new start.
- **A10 — AGREE.** The narrow fresh-runtime interval precedes any same-login choice this supervisor could have recorded. The mid-login admission gap above is separate.
- **A13 — AGREE.** Dropping the old count leaves the newer latch or the owner’s subsequent `retry` in control.
- **A16 — AGREE.** The window can be stale after the wrapper outlasts the budget. The stop sends no further signal, and a fresh `stop` after release restores `quit`.
- **A17 — AGREE.** The command reports the unknown lock and withholds confirmation. A readable lock and a fresh `stop` restore the right window.
- **B8, Prism click — DISAGREE with the silence.** The requested game can still launch. Pass the failed-write result back so the wrapper can tell the owner that a replacement may still see `closed`. `os/config/usr/libexec/aresos-desktop:2685`

## Small

- A joined restart caller can get a message starting “Logged out.” Its own `ok` and restart outcome are correct. `os/config/usr/libexec/aresos-desktop:1520`

## What held under testing

- `test_aresos_guardian` passed **165** tests, `test_aresos_prism_start` passed **22**, and `test_aresos_crash_sweep` passed **9** across **43,469** replay endings. The sweep’s reported differences were confined to its existing switchless late-wrapper baseline.
- I tried consuming `closed` before the old wrapper released its lock. The sweep rejected the scratch mutation in `restart/world` at both replacement depths. Its restart acceptance boundary in `os/tests/crash_sweep.py:285` held. The lost-PID-reply stand-in at `:568` assumes away readiness for every such reply loss. It covers the early handover model, while the independent probes show that it cannot establish the production save claim.
- I could not reproduce a duplicate start after lifting a stale shutdown block, loss of a recorded save on a matching join, or starvation of the logout timers. Failed final writes retained the facts needed for replay. `retry` over a signalled Java kept the independent latch.
- The independent probe ran eight tests with ten failed assertions across their cases. It is saved in `.work/372/probes/test_zz_372_followup.py`. I removed the temporary test copies from `os/tests`. The tracked checkout is clean.
- The guardian-loop run was interrupted after repeated startup failures. A minimal probe through the same runner got `EPERM` binding its private Unix socket. The full desktop module and live VM behavior remain unverified.

VERDICT: NOT SAFE
