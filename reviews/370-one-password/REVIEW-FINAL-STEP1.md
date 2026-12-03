**Merge PR 204.** I found one minor gap in the image check and no blocker in the shipped service.

1. **Pass and silence.** I found no path, within the accepted limits, that records a pass for an unchecked release or silently skips a due check. An open journal always makes the check due. A previous pass suppresses it only when the private change ID and running deployment digest both match. A new pass requires exit zero, the tools’ explicit PASS line, a healthy desktop, an active guardian, and a change made before this boot. [Due decision](os/config/usr/libexec/aresos-after-update:298) · [Pass decision](os/config/usr/libexec/aresos-after-update:472)

2. **Desktop, login and shutdown.** Desktop startup and login do not wait for the service. It asks for status as the daily user. The privileged command has fixed arguments and runs from a root-owned private toolset. Shutdown can incur the accepted delay of about 20 seconds if a child resists termination. [Unit ordering and timeouts](os/config/usr/lib/systemd/system/aresos-after-update.service:13) · [Tool selection](os/config/usr/libexec/aresos-after-update:365)

3. **Low — image check.** In a temporary fixture, the verifier accepted `TimeoutStopsec=10s`, a typo that would lose the explicit shutdown timeout. The shipped spelling is correct. Set `unit.optionxform = str` and compare the original key names. The build enables the intended unit, the updater exception names that unit alone, and existing release comparisons retain their checks. [image-checks.sh:81](os/ci/image-checks.sh:81)

4. **Before version 8.** Version 7 is never invoked. An existing journal can still trigger a desktop query and a `not-yet` result. The real version 8 check and update reboot remain for the release rehearsal. [Version gate](os/config/usr/libexec/aresos-after-update:394)

Both requested modules passed sequentially in a temporary checkout with `PYTHONDONTWRITEBYTECODE=1`: `test_after_update` ran 101 tests and `test_checkout_sources` ran 10. I confirmed the shipped program, unit and probe match the revision used in both recorded VM passes. The worktree is clean. [VM evidence](reviews/370-one-password/PROGRESS.md:87)

SAFE for dd5937a4920216f903fe05a4253274633a3eac4e.

Codex gpt-6.2-astra (high), fresh, read-only, on `dd5937a4`. The one minor point (the image check lowers the case of the unit's option names) is taken with the next change to that check.
