# 380c: the first review

A fresh Codex agent (`gpt-6.2-sol`, high), 2026-12-03.

## 380c review

Commit `6e6edffcf6b7a90a90ad990d4e887ba085727bb2`

### BLOCKING

- **A failed recovery window can leave the owner on a blank screen.** `os/config/usr/libexec/aresos-desktop:1995`, `:6276`, `:6692`. A failed spawn or nonzero Foot exit leaves the message cached as though the owner dismissed it. If the home keeps failing, its subsequent attempts never reopen the window. Only another missed Super or a state change can trigger a new attempt. Distinguish launch failure and abnormal exit from dismissal, and retry the window with backoff while recovery is still needed. **RUN**
- **A missed Super can open over a healthy home and make `retry` kill it.** `os/config/usr/libexec/aresos-shell:4395`, `:6010`; `os/config/usr/libexec/aresos-desktop:3395`, `:3879`. A late search-focus answer leaves the miss queued. The supervisor opens the terminal before checking the current home. If a probe times out and GTK recovers before the five-second recheck, `retry` can still send SIGKILL. Clear pending misses on a successful search answer, probe before mapping when a home is watched, and require a fresh failed probe before retry can signal it. **RUN**
- **The second shutdown request can bring back the black screen.** `os/config/usr/libexec/aresos-desktop:4859`, `:5019`, `:5401`. The guard confirms a free lock and leaves the home visible, then the supervisor enters `STOPPING`. A repeat guard request or the subsequent session signal classifies that state as an ordinary stop and starts the cover with no apps open. Both sequences reproduced. Reuse the empty-shutdown decision while rechecking that no game is live and the lock is free. **RUN**
- **A shutdown that never happens can suspend home recovery indefinitely.** `os/config/usr/libexec/aresos-desktop:3321`, `:4863`, `:5459`. In Picture, a shutdown-form request can succeed even when the system would answer that it is staying up. If the home is absent or then exits, `STOPPING` blocks its restart and Super. With no window already up, the owner has no visible way out. Keep the guard reply immediate and recheck shutdown asynchronously, returning to OFF presentation on a clear negative. **RUN**

### SHOULD FIX

- **The refusal toast repeats the save-failure window.** `os/config/usr/libexec/aresos-desktop:4658`, `:5466`. A refused Picture save opens a window explaining the unconfirmed save and sends a toast with the same reason. Suppress the toast when that recovery window carries the reason. **RUN**
- **The closure notice overpromises after quit or plain stop.** `os/config/usr/libexec/aresos-desktop:462`, `:2300`. The notice says Minecraft stays closed until the owner starts it, but a new login follows the saved Minecraft style and can start it automatically. Qualify the quit and stop notice with “for this sign-in.” **READ**

### KNOWN LIMIT

- **Mixed versions can leave a redundant window.** `os/config/usr/libexec/aresos-shell:5477`; `os/config/usr/libexec/aresos-desktop:3383`. An older home can still answer Super through focus reports while lacking the numbered echo needed to dismiss the quit window. Keep this in the mixed-version notes and verify it during the image pass. **READ**

### Eight answers

1. **What shows.** Quit and plain stop use a confirmed home or the old quit window. Picture and a memory wait use the home, with recovery after three failed starts or a missed Super. A Minecraft latch keeps its fault window, and an unfinished stop keeps its existing stop or fault presentation. A new login follows the saved style, expires quit and wait, and retains world faults.
2. **Window lifecycle.** A positive probe from the current home closes the window, and repeated acknowledgments do not reopen it. The terminal has no focus-preserving rule, so a late miss can map it over a working home or app. Actual keyboard focus and flicker were unverified.
3. **Commands.** The recovery prompt sends `retry --home`, which stays home-only after the window closes. A repeated `world on` produced one Prism launch. The old quit prompt still explicitly offers a world start through `retry`.
4. **Missed Super.** A supervisor without styles receives no new report. A missed report alone sends no signal, but a slow or recovered search can still trigger the window and expose a healthy home to the retry race above.
5. **Teardown.** The initial free-lock OFF path skips the cover and save wait, and logout still checks apps. A held lock used the cover, and hand-off and in-flight close retain the existing stop path. Fault windows use legacy teardown. The repeated shutdown sequence breaks the empty-OFF guarantee.
6. **Notices.** The tested memory wait emitted once despite repeated requests and sampling. Current helpers deliver transition notices without retaining them across view reconnects. Save refusal duplication and quit wording need the fixes above.
7. **Switchless image.** The targeted test retained the legacy quit text and shutdown cover, with no new notice. The helper emitted no missed-search field without styles.
8. **Tests.** Removing recovery presentation, positive-probe handling, empty-OFF classification, notice sending, or missed-search reporting made the corresponding tests fail.

**Ran.** With `nice -n 15`, the supplied runner failed creating its network namespace. I used `unshare --user --map-current-user --net` with the same runner isolation. `test_aresos_stop_timelines` passed 7 tests. `test_aresos_guardian` ran 361 with 7 socket-permission failures. `test_aresos_shell_search` ran 82 with 21 socket-permission errors. `os/tests/test_zz_380c_review.py` passed 35 tests with stand-ins, including the reproductions and mutation checks. `bash -n` and `git diff --check` passed.

**Unchecked.** Live Wayland focus, physical shutdown and restart, actual Minecraft saves, mixed binaries, and the full crash sweep.

VERDICT: NOT SAFE
