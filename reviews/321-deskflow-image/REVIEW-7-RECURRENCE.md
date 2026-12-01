# Review 7: the VM gate's two-session tolerance (recurrence round 1)

**Reviewer:** a fresh, read-only Claude Opus agent, the other model family from the Codex builder (gpt-6.2-sol). It ran 2026-12-01 at about 00:26–00:35 CET.
**Range:** `64989efc..b2a5126b`.
**Prompt:** the lead's, aimed at the main risk: a gate that now accepts something it used to refuse.

The range makes the gate accept something it used to refuse, and it reaches one case the brief did not consider. The shape check itself is tight and the one-session path is unchanged. I tested the two named failure cases with mutations and probed the edge cases directly; nothing in the repo was modified.

## Test runs

- `test_deskflow_vm.py`: 27 tests, OK.
- `test_aresos_deskflow.py`: 13 tests, OK.
- Both ran alone, each in its own temporary directory, which I removed. The worktree is clean at `b2a5126b`.

## What holds

- **One session:** the path in `os/ci/deskflow/actions.py:510-518` behaves exactly as before. No new calls are made, and the test confirms `core_pids()` is not called.
- **Two sessions:** I probed each case below directly, and each returns `None`:
  - two cores, or no core;
  - a different app on either line;
  - different senders, a sender that doesn't resolve, or a PID that isn't the core's;
  - three sessions, or two armed;
  - a leftover that is enabled, has barriers, is capturing, has the clipboard on or took an EIS socket;
  - a live session with the clipboard off, no EIS line or two EIS lines;
  - a missing `session started` line;
  - a log path that only starts with the session's path.
- **Paths:** they are compared exactly, never as substrings.
- **Log format:** the "exactly one EIS line" rule for the live session also guards the leftover's zero count. A change in the log format fails the live check first.
- **Stale logs:** `restart-login` waits until the runtime folder, which holds the session log, is gone. After a backend restart, old lines carry different random session tokens.
- **A leftover that once had barriers:** impossible without an EIS line, because `Enable` requires EIS (`os/input-portal/src/portal.rs:1309-1311`).
- **Unchanged checks:** the zero-session checks after Off and after a server stop still use `status() == 'no sessions'`.
- **Evidence:** the tolerated path appears in `deskflow-diagnostics`, in the poweroff result and in `result.json → daily`.
- **Older weakness, not from this change:** `not captured()` (`actions.py:1069`, `1222`) passes trivially for any two-session inventory outside the accepted shape. That was already true before. In the accepted shape the check is now stricter, not looser.
- **`KNOWN-LIMITS.md` entry 4:** it says the limit is for B321's merge only, names T679 and R30, explains how the owner can still end a capture, and cites `RECURRENCE-1.md` and the code lines. The cited line ranges I checked match.

## Findings

### 1. Blocking: the tolerance uses up Deskflow's one retry, so later clipboard-off starts pass unseen

**Where:**
- `actions.py:807` (`armed`) together with `os/ci/deskflow/daily_vm.py:363-392` and `434-440`, and `os/ci/deskflow/deskflow_vm.py:350`.
- Upstream: `PortalInputCapture.cpp:300-308`, `Settings.h` (`m_stateKeys` holds `Server::XdpClipboardRetried`), `Settings.cpp:97-103` and `464-481`.

**Why it matters:**
- Deskflow stores `server/xdpClipboardRetried=true` in `$XDG_STATE_HOME`, or `~/.local/state/Deskflow.state`, and writes it to disk right away.
- The only reset is toggling the clipboard option in the server config dialog (`ServerConfigDialog.cpp:76-79`).
- The guard only moves `XDG_CONFIG_HOME` (`os/config/usr/libexec/aresos-deskflow:337`), so the flag survives across cores and across the persistent daily boots.
- Once a leftover is tolerated, any later lost race takes the "already retried" branch. The result is one armed session with `clipboard_enabled=false`.
- The unchanged one-session path accepts that session at `armed`.
- Six later starts have no positive clipboard check after them: the hub launch after the fallback, the re-arm after the backend is killed, the start after the frontend restart, the relogin, the re-arm in the Off loop, and the reboot-On boot.
- Before this change, that state could not occur in a passing run, because any race left two sessions and failed.
- This is exactly "the tolerance hiding the clipboard-off fallback that is real harm". It would also hide a systematic clipboard refusal of our own once the retry is spent.

**Fix:**
- In `daily_server`'s `armed`, not in `backend_session`, require the armed path's `session started … clipboard_enabled=true` log line. This changes nothing for any run the old gate could pass: with the retry unspent, a lone armed session always had the clipboard grant.
- If the lead prefers a narrower change, require it only when `Deskflow.state` has the flag set.
- Report the flag in the diagnostics and poweroff results, and add a unit test.
- In `KNOWN-LIMITS.md:161`, say that the flag is permanent. After the owner's first retry, every later lost race silently drops the clipboard. "Reopen Deskflow" only tries the race again; it does not give the retry back.

### 2. Should-fix: two rejection tests pass for a different reason

**Where:** `os/tests/test_deskflow_vm.py:413` and `:416`.

**Why it matters:**
- The lines are tested only with the live session first. The stable sort then makes the barriers=1 line the "leftover", and the leftover-shape check rejects it.
- Two mutants survive the whole suite: dropping `live['enabled'] != 'true'`, and dropping the leftover's `enabled` comparison.
- With the leftover first, which `HashMap` order allows, a disabled live session is caught only by the untested branch.
- The real code does reject both reversed cases; I checked.
- `PROGRESS.md:1231` claims each case is rejected "independently", which is not true as tested.

**Fix:** run every status rejection with both `lines` and `lines[::-1]`.

### 3. Should-fix: a unit test runs the real poweroff branch on the laptop

**Where:** `os/tests/test_deskflow_vm.py:466` and `:475`.

**Why it matters:**
- `daily_proof({'op': 'poweroff'})` runs with only `subprocess.Popen` mocked, and nothing checks that the mock caught the call.
- It is safe today. But if that branch ever switches to `subprocess.run` or `os.system`, running the module would power off the owner's laptop.

**Fix:** assert that `Popen` was called once with the `sleep 1; exec systemctl poweroff` arguments, or test the snapshot without going through the poweroff branch.

### 4. Nit: docs

- `PROGRESS.md:1226` says the crossing and release checks "still use their original assertions". True as text, but they go through `backend_session` and `captured()`, so they now also accept the idle leftover, and require it to stay idle. Say so.
- `KNOWN-LIMITS.md:169`, entry 3, gives no workaround: turn sharing Off and On, or reopen Deskflow. It also doesn't say that the gate can't tell a leftover caused by our own refused `RequestClipboard` from the upstream race.

### 5. Nit: the record of when the tolerance was used

**Where:** `actions.py:819`.

**Why it matters:** the check record still says "one scoped Deskflow session stayed armed". The tolerance shows up only per boot.

**Fix:** add `leftover=` to the `armed` result.

CHANGES-NEEDED
