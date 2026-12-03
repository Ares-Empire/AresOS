# Review 2 of step 372d: its fix round

Codex `gpt-6.2-astra`, high, fresh, 2026-12-03. The lead then put one question to the same reviewer, below.

Commit `cc32bb56a337e3113b744f853abff2c2eeea1547`. The image-check blocker is fixed. I found one remaining way for login to stall on the switched image. It requires a damaged or replaced settings **program**. A FIFO at `settings.json` is handled correctly.

1. **Switchless startup and `finish_stop()` — confirmed, RUN + READ.** I traced adoption → helper → labwc watch → native-home attempt, matching `42cc8a9d`. The supervisor never loads the settings program or reads `settings.json`. Its style stays `minecraft`, so a called-off stop takes the same recovery branch as before. `os/config/usr/libexec/aresos-desktop:1752`, `:2173`, `:2187`, `:4710`. Baseline `42cc8a9d:os/config/usr/libexec/aresos-desktop:2122`, `:4628`.

2. **Switched startup — refuted as an unconditional guarantee, RUN + READ.** Missing, empty and syntactically broken programs, `SystemExit`, missing or invalid `home`, broken JSON, an oversized integer and a settings-file FIFO all fall back to Minecraft. The watch is attempted once, before reading the style. An ordinary “cannot watch” result permits startup with logout unavailable. A `gone` result leads to session shutdown. An exception raised by the watch itself escapes before the settings read or helper start. That exception behavior predates the fix. `os/config/usr/libexec/aresos-desktop:2024`, `:2175`, `:4597`, `:5532`. `os/tests/test_aresos_guardian.py:822`, `os/tests/test_zz_372d_review.py:25`.

   **Finding with real harm.** With the switch present and a FIFO at the settings **program** path, `runpy.run_path()` waits for a writer. I observed one labwc watch, zero helper or native-home starts and zero Prism starts. Releasing the FIFO let startup continue. Until then the owner gets no home, and the keeper waits for the still-running supervisor. The smallest fix for this case is to reject a non-regular program before `run_path()`. To cover a regular settings program that hangs too, run the settings query in a child with a timeout and use the Minecraft default on timeout. `os/config/usr/libexec/aresos-desktop:2024`, `:2178`, `:5938`. Reproduction at `os/tests/test_zz_372d_review.py:57`.

3. **Called-off stop — confirmed, RUN + READ.** With no known game, both a held lock and an unreadable lock returned `called_off` with the reason and left Picture at `OFF/off` with no window. A refused save over a living game retained `RECOVERY/save_failed`. An accepted hand-off counts as live, as does an exited JVM whose PID is retained until accounting. I exercised the called-off decision with each pending and both retained their window. `os/config/usr/libexec/aresos-desktop:2975`, `:3007`, `:4044`, `:4710`, `:4740`. `os/tests/test_zz_372d_review.py:149`.

4. **Settings and indicator — confirmed, RUN + READ.** Switchless `set home` exits 2 and writes “Home styles are not part of this AresOS version yet.” to stderr. Usage omits `home`. Other sets preserve a valid stored home, and `get` reports it. The indicator’s actual reader gave the same chosen look, size and placement for a regular file and a symlink to it. A missing file gave defaults. The indicator presented its fake window in all three cases. `os/config/usr/libexec/aresos-settings:53`, `:124`, `:134`, `:141`. `os/config/usr/libexec/aresos-indicator:354`, `:402`. `os/tests/test_zz_372d_review.py:96`.

5. **Image check — confirmed, RUN + READ.** The changed shell comparison passed with the marker absent and present, using a nonexistent home. `get` returns before the marker check. I found the old literal in historical review prose only, with no second executable comparison. `os/ci/image-checks.sh:767`, `os/ci/overlay/Containerfile:24`, `os/tests/test_aresos_settings.py:282`, `os/tests/test_zz_372d_review.py:131`.

6. **Design limits and section 10 — confirmed, RUN + READ.** During teardown, retry, restart and Play each returned the Picture sentence and started nothing. With an injected full-disk error, Picture cleared the choice and deadline in memory, reached OFF, and left both records on disk. A replacement cleared them when writes succeeded. Section 10 correctly leaves two decisions to package 7: how to interpret a stored home when the switch goes away, and how to report native-home failure. Today `OFF/off` passes the health check without evidence that the native home appeared. `docs/design/GATE-2-OFF.md:431`, `:536`, `:537`. `os/config/usr/libexec/aresos-after-update:437`, `os/tests/test_zz_372d_review.py:179`.

7. **Mutations — 10 of 10 caught, RUN.** Each targeted repository test passed on HEAD and failed on its mutant. I tried unconditional settings loading, letting `SystemExit` escape, always opening the called-off window, forgetting an accepted hand-off, gating the wrapper on OFF alone, refusing retry over a live game, adding the pins hint to every fault, allowing switchless `set home`, blocking on the JSON FIFO, and restoring the old image expectation. `os/tests/test_zz_372d_mutations.py:27`.

**Small.** A held-lock caller can still hear “Minecraft keeps running” when the supervisor knows only that something holds the lock. The reply includes the lock reason and claims no save. `os/config/usr/libexec/aresos-desktop:1564`.

**What I ran.** All modules ran serially through `nice -n 15 bash .work/372/run.sh <module>`. Guardian passed 228 tests, settings ran 24 with 2 skipped, stop timelines passed 4, and crash sweep passed 10. Indicator passed 23 of 24. Its startup test failed because the sandbox denied the private D-Bus socket bind at `os/tests/test_aresos_indicator.py:282`. The six review probes passed, and the mutation harness caught all ten changes. All 18 pending-rebind hashes matched. The two experiment modules remain untracked. No `.work` file exceeded 500 MB.

**What I did not check.** I did not build or boot either image, exercise a real graphical session or game, or rerun `test_aresos_desktop` or `test_aresos_guardian_loop`.

VERDICT: NOT SAFE

## The lead's question, and the answer

The lead showed that the settings program is part of the read-only image and that every image build runs it and compares its answer, and asked whether the finding in point 2 (a FIFO at that program's path) keeps its verdict. The answer:

I withdraw the FIFO finding for `cc32bb56`. The image check runs `aresos-settings get` as the ordinary user and requires its exact output, so a FIFO at the program path cannot pass. The VM overlay adds the switch while keeping the checked program. With `/usr` read-only, I found no sequence that reaches the owner without a deliberate administrative override. (`os/ci/image-checks.sh:762–768`, `os/ci/overlay/Containerfile:24`)

The owner-controlled path is `settings.json`. Its reader opens it nonblocking and checks the opened descriptor. The FIFO test returned defaults without waiting for a writer. (`os/config/usr/libexec/aresos-settings:53–56`, `os/tests/test_aresos_settings.py:120–126`)

VERDICT: SAFE
