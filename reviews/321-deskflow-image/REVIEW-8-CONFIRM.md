# Review 8 confirm: the lead's follow-up (`52c845ec..c8cc1d79`)

**Reviewer:** a fresh, read-only Codex agent (gpt-6.2-sol, high), the other model family from the lead who wrote the edit, per the central review policy (2026-12-01). It ran 2026-12-01 at 01:00–01:01 CET. Its sandbox could not run the unit test; the lead ran `test_deskflow_vm.py` after the edit (28 tests, OK).

**A closed.** Entries 2 and 3 give working recovery steps and name no person. While the guard holds the lock, a second hub launch exits 0 and the shell treats it as a handoff. Turning sharing Off revokes the portal session, and the guard stops the core if it stays up. Once the guard releases the lock, turning sharing On and opening Deskflow from the hub gives a fresh launch. Logging out and back in also gives a fresh launch when sharing is On.

**B closed.** `ask()` already removes `id` and `returncode`. The two `armed` snapshots, taken one second apart, omit only `leftover` from the comparison. They must match on `session`, `scope`, `pid`, `backend`, `owner`, `sender`, `worker_connections`, and `clipboard_retried`. A change in the armed session’s reported identity fails the check. A transient change between identical snapshots was already outside what this check could detect.
The read-only sandbox blocked `mktemp` under `/tmp`, so `test_deskflow_vm.py` did not run. I verified both fixes by reading the code. No new real-harm findings.
SAFE

