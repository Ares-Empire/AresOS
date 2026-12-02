VERDICT: SAFE

I found nothing that meets the blocking bar. I read the remerge diff and checked each resolution in the head files. I did not run the tests or recompute the sha256 values in pending-rebind.json; test_checkout_sources would fail loudly if those were wrong.

**Checked and correct**
- **os-image.yml guards:** `regressions` (126–132), `model` (225–231) and `check-build` (260–269) keep every R29 condition and add main's `toolchain-cache` exclusion. `switch` (1437) and `rehearsal` (1511) carry both sides' conditions. `toolchain-cache` (395) is main's condition plus `!release_29 && !dry_run_29 && ref_name != 'pkg/331-release-29'`.
- **R29 jobs:** every guarded R29 job (989, 1008–1014, 1149–1154, 1286–1292) still requires the exact ref and `check_build == ''`. So the toolchain-cache and deskflow modes can't reach them, and on the R29 branch `check-build` only allows resolve or bench.
- **Conditions and permissions:** every job still has its `if`. Permissions are unchanged (280–283, 398–400). Main added no new job; Deskflow is a check-build mode (372–375).
- **checks.py:** main's credential, session and native-home checks (154–158, 184–198) and R29's Prism diagnostic (159–174) are both there. The R29 test is intact (test_control_vm.py:1358–1388).
- **install-tools.sh:** taking main's version kept R29's PR190 fix: the proof's reinstall still allows a downgrade (157), and the real reinstall stays guarded (301). The no-argument entry (337–347) still serves the R29 install steps (1051, 1194).
- **pending-rebind.json:** 331 is still active (2–3). Main's pre-cut notes now sit in 331's rebind history (381–411). Main's post-cut notes are kept, plus the step 12 note and the new waiting files.
- **Tests:** `INSTALL_JOBS` includes the three R29 jobs (test_toolchain_mirror.py:37–38) and the install-site count stays 10 (1427). The API-permission test is the union of both sides. All of main's fill and closure tests are kept.

**Findings**

1. **Known limit (closest to the bar): one R29 test was dropped and nothing replaces it.** R29's `test_the_r29_cut_only_consumes_the_mirror` had to go, because main adds tool-mirror.yml and the `toolchain-cache` mode. Its "no cache" part survives (test_toolchain_mirror.py:1430–1432). Its "the R29 cut only consumes the mirror" part now lives only in the new exclusions at os-image.yml:395, and no test checks them:
   - test_toolchain_mirror.py:1479 and 1491 only try the main, 367 and 42 branches and the R27/R28/R13/checks inputs.
   - Lines 1522–1524 leave out the `release-29` modes and the `release_29`/`dry_run_29` inputs.
   - test_release29_workflow.py:98 tries `build` and `resolve` but never `toolchain-cache`.

   **Failure:** deleting that clause later would still pass the suite. A toolchain-cache dispatch on the R29 branch would then run the 300-minute fill without any R29 budget reservation.
   **Smallest fix:** add `{'inputs.check_build': 'toolchain-cache'}` and `{'inputs.check_build': 'deskflow'}` to the rejected list at test_release29_workflow.py:98. Add `'inputs.release_29', 'inputs.dry_run_29'` to the input list at test_toolchain_mirror.py:1491.

2. **Known limit: the tool-mirror workflow can be dispatched from the R29 branch.** tool-mirror.yml:12 allows manual dispatch with no branch condition. Since it now exists on pkg/331-release-29, it can run there outside R29's budget ledger, which only counts os-image.yml runs. It is read-only, capped at 30 minutes and never publishes. It can upload a mirror, but R29's install steps prove any mirror against the pins before using it. So no publish, release or rehearsal guard is bypassed. If you want it closed, add `if: github.ref == 'refs/heads/main'` to the `renew` job; main's shape test at 1456 still holds.

3. **Known limit: R29's install steps no longer use R29's own mirrors.** They now look for format 3 mirrors (toolchain_mirror.py:51, 103) named by the hash of the merged toolchain.json, which changed after the cut (pending-rebind.json:46–47). R29's format 2 mirrors are never read. A rerun at this head uses main's format 3 mirror if one exists for that hash; otherwise it installs from the snapshot server, and the route line (install-tools.sh:279–286) says so. That is loud and costs little, and R29 is already published.

4. **Nit: the new Prism credential check runs after the output is shortened.** The resolution added it at checks.py:171–173, after stdout is cut to its last 4096 characters and stderr to 512 (167–168). If a credential straddles the cut, the kept fragment isn't flagged and lands in the evidence. Also, no test covers this path. The R29 test (test_control_vm.py:1358) doesn't patch `read_desktop_runtime`, so it reads the real /run/user/1001 file — on your own machine that's your live desktop runtime file.
   **Fix:** check the full output before cutting it. In the test, patch `checks.read_desktop_runtime` to return a nonce, and add a case where the explain output contains it and the test expects `'Prism failure stdout contains a desktop credential'`.

5. **Nit: test_control_vm.py:1368.** The resolution added `stderr=''` to the test's status stand-in, which is correct: `checked_status` now reads stderr before the diagnostic. The test's assertions are unchanged.