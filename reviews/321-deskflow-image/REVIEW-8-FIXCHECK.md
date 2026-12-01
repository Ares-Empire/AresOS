# Review 8: fix check of `d5a8ff7a..52c845ec` (Review 7's fixes)

**Reviewer:** a fresh, read-only Claude Opus agent, the other model family from the Codex fix builder (gpt-6.2-sol). It ran 2026-12-01 at about 00:51–00:59 CET. Nothing in the repo was modified. The worktree was clean at `52c845ec`, and `~/.local/state/Deskflow.state` did not exist.

**Tests:** each module ran alone in its own temporary folder, which was removed afterwards.
- `test_deskflow_vm.py`: 28 tests, OK.
- `test_aresos_deskflow.py`: 14 tests, OK.

**Mutants:** applied in memory only, never on disk. Every one was killed:
- removing the live `enabled` check;
- removing the leftover's `enabled` check;
- removing the `armed` clipboard assertion;
- forcing `leftover=None`;
- the launcher without `XDG_STATE_HOME`;
- the launcher with `XDG_STATE_HOME` set to the runtime root.

## Review 7 findings

**1. Closed.**
- **Launcher** (`os/config/usr/libexec/aresos-deskflow:335-341`):
  - `state/` is created with `mkdir(mode=0o700)` and no `exist_ok`, inside the fresh `mkdtemp` runtime folder, which is owner-only and has the owner's uid.
  - An existing entry or symlink makes the launch fail; the folder is never reused. It is removed together with the profile.
  - The hub entry and the login hook both run this same guard into `serve()`.
  - The diff touches only those lines, so the lock, `saved_trust`, `prepare_profile` and certificate checks are unchanged.
- **Test:** the new test covers path, mode, uid, an empty state, removal, and nothing written in `~/.local/state`. It runs with both an empty and a custom `XDG_STATE_HOME`.
- **`m_stateKeys`:** the table matches `Settings.h:382-388` exactly (five keys). `Settings.cpp:464-490` sends only those keys to the state file.
- **No trust value is in state:**
  - `trusted-clients` lives under `tlsDir()`, which is the config folder (`Settings.cpp:444-457`);
  - `security/certificate` and `core/computerName` are config keys.
- **Restore token:** `os/input-portal/src/portal.rs:2190-2195` leaves out `restore_data`. xdg-desktop-portal 1.22.1 creates a token only from backend `restore_data` (`xdp-session-persistence.c:374-392`). So dropping `server/xdpRestoreToken` costs nothing.
- **Gate** (`os/ci/deskflow/actions.py:835-838`):
  - Every `armed` check, with one session or two, requires the exact path's grant to be `{'true'}`.
  - The result records `leftover` and `clipboard_retried` (`:857`).
  - Diagnostics and poweroff report the flag through `daily_session_evidence`. Read errors are caught, so the poweroff is still sent.

**2. Closed.** Status and core rejections run in both line orders. Both mutants the review named now fail `test_two_session_status_rejections`.

**3. Closed.**
- No test calls `daily_proof` any more.
- `setUpModule` makes `subprocess.Popen` and `os.system` raise for the whole module. `subprocess.run` goes through `Popen`, so this also catches it.
- Every power or login path in `actions.py` goes through `subprocess`: poweroff, stopping greetd, `loginctl terminate-user`, and `systemctl --user stop`.
- The host modules import `subprocess` as a module, so the guard covers them too.
- `test_aresos_deskflow.py` mocks `execve` and `runpy` for the `systemd-run` path.

**4. Partly closed.**
- `PROGRESS.md` is accurate:
  - the crossing and release wording;
  - "independently" replaced with both line orders;
  - the state table;
  - the "Image differences" entry, whose claims about the 0700 folder, its removal, the missing `restore_data` and RemoteDesktop=`none` were all checked.
- Entry 3's second workaround works. Entry 2's workaround does not (finding A below).

**5. Closed.** `leftover=` is now in the `armed` result and in the check record.

## New findings

**A. Should-fix (docs only): entry 2's workaround doesn't work.**
- **Where:** `KNOWN-LIMITS.md:164`, and the first option on `:174`.
- **What it says:** "The owner can reopen Deskflow to get a fresh retry."
- **Why it fails:**
  - In this case input works, so the guarded core is still running and holds `aresos-deskflow.lock`.
  - A launch from the hub exits 0 at `aresos-deskflow:312-315`, and the hub takes a single-instance exit 0 as "handed over" (`aresos-shell:4998-5000`).
  - The core has no window the owner could close.
  - The result: the owner clicks Deskflow, nothing happens, and the clipboard stays off.
- **What really works now:** turn sharing Off (the guarded core exits), turn it On, then open Deskflow from the hub. Logging out and back in also works.
- **Fix:** say that in entry 2. In entry 3, drop the bare "Reopen Deskflow", or add "once it has exited".

**B. Nit: a good run could fail at one comparison.**
- **Where:** `os/ci/deskflow/daily_vm.py:149`.
- **What:** it compares two whole `armed` results taken one second apart, and those results now include `leftover`. If the frontend closes the idle entry in that second, a good run fails.
- **Harm:** none. The gate fails closed, never passes a bad run.
- **Fix:** compare `session`, `pid`, `backend` and `owner` only.

## Verdict

All the code is sound. Only the wording in `KNOWN-LIMITS.md` entries 2 and 3 (finding A) blocks. Once A is fixed, this is SAFE with no code re-check.

CHANGES-NEEDED

---

**The lead's follow-up** (`linux-desktop`, in the commit that adds this file):
- **A:** entries 2 and 3 now give the workaround the reviewer verified: sharing Off, then On, then open Deskflow from the hub, or log out and in again.
- **B:** the stability comparison now leaves out only `leftover`. Every other field of the two `armed` results must still match, which is stricter than the reviewer's four-field suggestion.
- A fresh confirm covers the lead's own edit, because AresOS's rule is that a change the lead builds still gets a fresh reviewer.
