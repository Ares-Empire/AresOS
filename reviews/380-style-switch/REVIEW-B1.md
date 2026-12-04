# 380b: the first review

A fresh Codex agent (`gpt-6.2-sol`, high), 2026-12-03.

Reviewed 380b at `e6e55c7ca4ba1598bd34a5fc42efcc42b3eb3b5c`.

## Findings

- **BLOCKING · RUN** — `os/config/usr/libexec/aresos-desktop:3325`, `:2666`, `:4405`. A home can queue a valid echo and then die. Even when the supervisor has already processed its exit, the echo starts the save. The fixture completed the close and returned `saved` with no home running. A second fixture showed that an echo also starts the save after the keyboard watchdog has sent SIGKILL. The owner can lose both launchers until home restarts, with up to 60 seconds of backoff. Cancel the question on observed home exit or when signaling its termination, and recheck the watched home before accepting a positive echo.
- **SHOULD FIX · RUN** — `os/config/usr/lib/aresos-home/aresos_home/helper.py:456`, `:570`, `:583`. The GTK callback can answer while the initial catalogue is still loading. The real GLib callback echoed with the search model still offline, so a quick close can leave the owner with a search that opens but cannot launch apps yet. Gate the echo on the initial catalogue reaching the GTK search model. Keep the check independent of focus and frame delivery.
- **SHOULD FIX · RUN** — `os/config/usr/libexec/aresos-desktop:4602`, `:4654`. A logout that is refused still cancels an outstanding Picture pick and tells its caller the home could not be confirmed. Move cancellation past the refusal checks so only a stop that proceeds takes precedence.
- **KNOWN LIMIT · READ** — `os/config/usr/libexec/aresos-shell:458`, `:5462`. A full status socket can drop the one-shot reply, and a long paint or Wayland round trip can use up the deadline. The pick stays unchanged and can be retried. Document this as a temporary refusal.

## Seven answers

1. **False positives.** Both ends match the number. The helper also matches the authenticated `home` search connection, the native worker writes only to the original peer, and helper replacement cancels the supervisor’s question. Those checks leave the observed home-death and startup gaps above.
2. **False negatives and timing.** The GTK idle callback ran once in a real GLib context without a frame. It needs no keyboard focus and names no monitor, so an open search, two outputs, or the absence of frame callbacks imposes no extra gate. The helper allows one second from dispatch inside the supervisor’s two seconds total. The command allows 70 seconds, including the subsequent 60-second stop budget.
3. **Supervisor during the wait.** The pending question uses the selector deadline and leaves other requests and timers serviceable. A second style request is refused immediately. Shutdown and plain stop preempt the check, helper exit cancels it, and an independent game quit can finish before a valid echo saves Picture with no game left to stop.
4. **Who asks.** Fresh `world off` and `aresos-settings set home picture` use the same check. Accepted replay, plain stop, logout and shutdown issue no ping. The menu and search picks arrive in later steps.
5. **Keyboard watchdog.** An unnumbered beat or focus report cannot answer a ping. A numbered echo on a switched image cannot refresh the beat or change focus. A missed ping never kills the home. The existing watchdog can still kill it independently, which exposes the race above.
6. **State and compatibility.** The switch gates both fields. Style and wait-only changes advance the state sequence and update `screens`. A live memory wait adds `"waits":"memory"`, and the tested packets fit under 4096 bytes. Release 30 source accepts the extra state fields or ignores them. Its older helper or home cannot complete the new exchange, so a mixed-version Picture pick times out safely.
7. **Tests can fail.** Removing the supervisor’s number comparison let an old echo start a save. Removing the helper’s connection comparison let a replacement answer its predecessor’s ping. Both committed tests went red against those temporary mutations.

## Verification

Ran named modules one at a time with `nice -n 15`. The supplied runners hit a NETLINK permission error. I used `unshare` for network isolation and retained the runners’ filesystem isolation. `test_aresos_guardian` ran 328 tests with two failures and two errors outside 380b. `test_aresos_shell_search`, `test_aresos_shell_open_apps` and `test_aresos_shell_guardian` ran 78, 35 and 31 tests with 12, 2 and 18 Unix-socket permission errors, respectively. The focused experiment ran 18 checks, with 15 passing and the three race or refusal assertions above failing. Both mutation checks failed as expected. Temporary experiments were removed and `git diff --check` passed.

I did not verify the full socket handoff, the owner’s compositor with sleeping or multiple displays, or mixed-version execution with release 30 binaries.

VERDICT: NOT SAFE
