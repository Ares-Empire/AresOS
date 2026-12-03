All 91 `test_after_update.py` tests passed in the temporary copy. Targeted in-memory regressions made a test fail for each of the six fixes and the private-file switch. The desktop judgement and private-file switch are correct, including when the public copy is stale. CI behavior was checked with mocks.

- **Boot record, fix 1.** `aresos-after-update:254` agrees with GLib on the laptop’s OSTree marker, but accepts malformed values in other entries. A fixture with boolean byte `0x02` selected R29 and let an old PASS suppress the check. It also rejected a valid UTF-8 key. Validate the entire `a{sv}` with installed GLib and retain the unique `(tt)` and directory checks. [OSTree writer](https://github.com/ostreedev/ostree/blob/main/src/switchroot/ostree-prepare-root.c#L323-L329)
- **Deadline, fix 5.** `aresos-after-update:402,467` rechecks after busy retries only. With a simulated desktop wakeup at 670s and a successful 235s check, the write started at 905s, past systemd’s 900s cutoff. At `:354`, a mocked child exiting at 241s still returned success under a 240s limit. Reserve write time, check the deadline before the first check and after every pause, and classify late completion as a timeout.
- **SELinux, fix 3.** `after_update_probe.py:192,266` excludes unrelated PIDs in the ordinary case. A mocked `permissive=1` denial still failed the probe, while an enforced denial passed when its child’s fork record was lost. Filter for enforced audit denials, match PID lifetimes, and reject incomplete traces. [Kernel trace buffer format](https://docs.kernel.org/trace/ftrace.html)
- **Guest guard, fix 4.** `after_update_probe.py:127` allows direct execution outside the guest. With both markers absent, a mock reached the first command. Add the guard to `main()` as well.
- **Cleanup, fix 6.** `after_update_probe.py:233,254` catches mismatched inode or mount state on successful exit. A mocked unmount timeout left the bind mount while deleting its backing fixture and bypassed verification. Retry and verify unmount in cleanup before deleting its source.

**2128ce01: NOT SAFE**
## The lead's decision (2026-12-03)

Codex gpt-6.2-sol (high), confirm round on `2128ce01`: NOT SAFE with five points, while every one of the seven fixes held its own test. By the bar (real harm times real likelihood):

- **Boot record:** a boolean byte that is neither 0 nor 1 in a file that only ostree's early-boot program writes. Known limit. No GLib in a root program for it.
- **Deadline:** a desktop answer that wakes up late can push the write past the unit's limit. No result is written, so the change stays "not confirmed" and the next start checks again. Known limit.
- **Probe, for the round that follows the first throwaway build** (the probe has never run in a real guest and will be touched then): the guest guard in `main()` too; only enforced refusals count; an incomplete fork log fails the pass; the unmount is verified before its source is removed.

PR 204 is not merged on this verdict. It still needs the throwaway build with both VM passes, that small probe round, and a fresh SAFE for the final commit.
