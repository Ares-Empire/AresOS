# 380a: the first review

A fresh Codex agent (`gpt-6.2-astra`, high), 2026-12-03.

Commit `21b2e16a010be8ba1465e1005c3dda5d1ce24d35` can reverse a keeper pick that the command reported as `saved`. I reproduced that with an intact stop record and a failed Minecraft launch.

## BLOCKING

- **An older Picture stop can reverse a newer Minecraft pick.** `os/config/usr/libexec/aresos-desktop:6472` writes a keeper pick only if the stop already records `saved` or `nothing`. I opened a Picture stop during hand-off, recorded the wrapper’s “Java never ran” result, then picked Minecraft in recovery. The command returned `saved`, exit 0. The replacement inferred `nothing` at line 5203 and wrote Picture. Bind the keeper pick to every open styled stop with a valid launch ID. Apply it only if replay establishes a confirmed save, preserving unsaved accounting. **RUN**
- **A busy lock changes whether the world will start.** At `os/config/usr/libexec/aresos-desktop:4344`, a refused `world on` from a closed world persisted `waits`. A replacement then started Minecraft without the requested repeat. In the other direction, a busy repeat during an accepted memory wait set `wait_repick` at line 4357 and disabled the sampler after memory cleared. A busy no-game Picture pick also replaced that wait with `closed` at line 4645. All three answered `unchanged`. Acquire the nonblocking settings lock before changing the no-game choice or its timers, then stage and merge under that lock. **RUN**
- **`pending`, exit 0, can promise a pick that disappears on reboot.** `os/config/usr/libexec/aresos-desktop:5177` counts an in-memory confirmation. I failed the write recording `nothing` after a hand-off ended. The caller got `pending`, but the stop on disk still had no confirmation. After simulated reboot it closed without applying Picture. Return `pending` only when the confirmed obligation is durable. Keep retrying in memory and report the uncertainty otherwise. **RUN**
- **A directly started supervisor can race recovery.** `os/config/usr/libexec/aresos-desktop:6435` enters `supervise` without the runtime-directory lock used at line 6524. I placed fake supervisor startup immediately after recovery’s second socket probe observed absence. It read Minecraft and started Prism. Recovery then saved Picture, and the supervisor admitted the wrapper. Revoke the note under the exclusive runtime lock at every supervisor entry, before loading state or opening the listener. **RUN with simulated socket timing, READ of the entry point**
- **A damaged stop without a launch ID can reverse a successful pick.** `os/config/usr/libexec/aresos-desktop:6472` correctly creates no keeper file for that record, but line 5301 still replays Picture. Recovery returned `saved` for Minecraft and the next login restored Picture. Require a valid launch ID before replay can change the home. **RUN**

## SHOULD FIX

- `os/config/usr/libexec/aresos-settings:209` durably records the keeper pick, then reports “could not be confirmed”, exit 1, if the settings rename fails. Both values subsequently replayed. Conversely, `os/config/usr/libexec/aresos-desktop:5320` reports `pending` when Picture is already durable and only the accounting close failed. Track the durable pick separately from the remaining work. Return `pending` for the first case and `saved` for the second, with the outstanding work in the message. **RUN**
- `os/config/usr/libexec/aresos-desktop:4388` and line 5300 read the same keeper pick twice. I failed only the first read. A Picture request then returned `saved` while writing Minecraft. Resolve the keeper value once per attempt and use it for both the write and the caller’s result. **RUN**

## Eight answers

1. **Merge locking.** The settings read, merge, rename and folder sync share one exclusive lock on the ordinary, supervisor, replay and keeper paths. Two writers preserved both values from clean, missing-file, missing-folder and malformed-file starts. Replay selects the keeper override outside that lock.
2. **Loop and contention.** The supervisor makes one nonblocking flock attempt. The command asks before locking and waits at most five seconds for its own write. Confirmed open stops retry after a minute. Active-game contention asks for another pick. The no-game and memory-wait side effects are blocking findings above.
3. **Answers.** A latched fault can correctly accompany `saved`, and a confirmed close overrun can return `pending`. Both exit 0. Refusals exit 1. The findings identify replies that disagree with durable state. A genuinely lost socket reply leaves the result unknown and triggers no local write. **KNOWN LIMIT**, `os/config/usr/libexec/aresos-settings:205`, **READ**.
4. **Recovery proofs.** The note checks live labwc identity including start ticks, rejecting an old login or reused PID. Recovery probes the listener and holds the game lock through both writes. Two terminals serialized correctly, and recovery excluded normal keeper revocation. Direct startup bypasses that exclusion.
5. **Crash and replay.** For a matching confirmed launch, the durable keeper file decides either value across a cut before the settings rename. It survives failed closure and retires after durable closure. Foreign or unreadable picks supply no override. Ordinary confirmed replay still applies Picture. The hand-off and missing-ID cases defeat the newer choice.
6. **Running Minecraft.** `world on` writes Minecraft over stored Picture during Prism startup, wrapper hand-off and a live game, preserving the launch.
7. **Switch absent.** Published `get`, usage and keeper terminal text hide the feature. Ordinary writes now lock and sync the directory and preserve an existing `picture = black`.
8. **Test sensitivity.** Removing the flock in an isolated variant turned two passing existing tests red, including lost-update assertions for clean and missing files.

## Verification

All runs used `nice -n 15`, one module at a time. The supplied runners failed before Python during network-namespace setup. I used `unshare` to create the private network namespace and retained the runners’ other isolation. Stop timelines passed 7/7 and the crash sweep passed 12/12. Local Unix-socket restrictions affected settings (39 run, 6 failures, 2 errors, 2 skipped) and guardian (323 run, 2 failures, 2 errors).

The 12 focused experiments in `os/tests/test_zz_style_review.py` reproduced the outcomes above using temporary files, real flocks and stand-ins. I did not run `test_aresos_desktop`, a real session, or a physical power cut. Tracked files are unchanged. No file over 500 MB remained in `.work/`.

VERDICT: NOT SAFE
