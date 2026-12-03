# 321c fix check 1 (the same Codex context, high) on `8d615a0d`

All three findings are fixed in `8d615a0d`.

- **Held lock** (`os/tests/test_aresos_deskflow.py:619`). The test runs without PySide6 and catches both a guard with `flock` removed and one that enters takeover only on the locked `--enroll` path.
- **Profile and trust** (`os/tests/test_aresos_deskflow.py:642`). Moving `checkPeerFingerprints` to `[core]` and omitting the saved fingerprint copy each failed the intended test.
- **QtTest dependency** (`os/tests/test_aresos_deskflow.py:32`). Hiding only `PySide6.QtTest` skipped the 10 pairing tests. All 16 takeover tests ran with real `QSettings`.

The sandbox denied the original fixture’s Unix socket bind with `EPERM`. I replaced the socket with a readiness file in the scratch core, keeping the guard, child processes, and assertions intact. All 16 takeover tests passed with installed PySide6, with `python3 -S`, and with only `QtTest` hidden. The stand-in cleanup tests passed as well.

Hosted run `46976512915` was still pending. Logs and guard copies are under `.work/review/fix-round-1/`. The tracked tree is clean, with no untracked files outside `.work/`.

SAFE for commit 8d615a0d
