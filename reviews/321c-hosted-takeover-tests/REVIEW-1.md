# 321c review 1 (Codex gpt-6.2-sol, high, fresh context) on `55781bad`

### Findings

- **Blocking** `os/tests/test_aresos_deskflow.py:299` — The only held-lock test is in the Qt-gated `PairingTest`. Removing `flock` from a scratch guard left all 15 takeover tests green. A second launch could then stop the core of a guard that still owns the lock. Move the held-lock test to `TakeoverTest` and assert that neither a normal launch nor enrollment reaches `take_over` while the lock is held. That assertion passed against the shipped guard and failed against the scratch copy.
- **Should-fix** `os/tests/test_aresos_deskflow.py:627` — Sorting the INI tokens loses section membership. Moving `checkPeerFingerprints=true` into `[core]` passed all 15 takeover tests, leaving the intended `[security]` key unset. Removing the saved fingerprint copy also passed all 15, leaving the replacement core without a trusted Mac while the guard skips enrollment. Parse the INI by section and assert that `trust_at_start` equals the saved fingerprint. Both assertions passed against the shipped guard and caught their respective mutations.
- **Nit** `os/tests/test_aresos_deskflow.py:31` — Hiding only `PySide6.QtTest` made takeover use the stand-in even though real QtCore and QtWidgets were available. Gate pairing on QtTest and choose the takeover loader using the guard’s own Qt dependencies.

### Verification

Both requested runs hit sandbox `EPERM` at the fake core’s Unix socket bind. The normal run ended with 17 failures and 3 errors. The `-S` run ended with 13 failures and 11 pairing skips. The stand-in cleanup tests passed in both.

With a scratch readiness marker in place of the socket, all 15 takeover tests passed against the shipped guard. The early-start mutation failed two tests, the runtime-directory bypass failed its targeted test, and the dialog mutation raised the expected assertion. Injected `EINVAL` skipped only the thread test. `ESRCH`, `EPERM`, and a successful pidfd open each failed it.

Python 3.12 grammar checks passed. Hosted run `46974680590` was still in progress and its logs were unavailable. Scratch logs are in `.work/review/`. The runtime-bypass probe briefly created an untracked lock at the repo root, which I moved into `.work/review/`. The tracked tree is clean.

CHANGES-NEEDED