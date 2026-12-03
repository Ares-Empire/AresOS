# 368b step 2, fix round 2

Sources: `REVIEW-2-claude.md` (C) and `REVIEW-2-codex.md` (X). What a build installs stays exactly as it is.

1. **A proposed lock has passed its transaction** (X1, `os/ci/check-resolve.sh`). Run the preview as a resolve-only dnf transaction
   with the pinned Chrome RPM and every repo off. Only if it succeeds is the candidate lock written to the evidence. If it fails, the
   job fails and prints dnf's reason in its log.
2. **A vanished Deskflow doesn't block other renewals** (C1). In `resolve` mode only: if the query succeeds and no repo has the pinned
   Deskflow, the candidate keeps the lock's Deskflow row, and the log says that it was kept and not previewed. A failed query stays a
   failure. `resolve-deskflow-stable` and the store fill stay as strict as now. Every refusal of the Deskflow part also reaches the
   job's log, not only `candidate.txt`.
3. **Nobody can disconnect a check unnoticed** (C3, X2).
   - The checker's line names the kind: `LOCKED_RPMS_CHECKED <n> files … kind=<release|throwaway>`.
   - `check-build.sh` requires in the build log, next to the `MOD_*` lines: that line with the lock's number of rows and the build's
     kind, `LOCKED_RPM_TRANSACTION`, and for a release `DESKFLOW_STABLE_RECEIPT`.
   - Tests pin both calls in `os/build.sh`, their place around `dnf5 install` and before the labwc swap, and the `"${2:-release}"`
     argument. One test runs `check_layers.py` through its real entry point with an RPM that a later layer hides, and one shows that
     an empty or unreadable lock is refused there.
   - Show that each broken copy named in C3 and X2 now fails.
4. **`os/README.md`** (C2, X3). Someone who has never done it can follow it:
   - a numbered list for Deskflow: where the new digest comes from, the pin in `os/deskflow-rpm.sh`, resolve, the lock row, the four
     fields of `os/deskflow-stable.json` from the `DESKFLOW_RESOLVED` line and the run id, both places in `image-checks.sh`, the tests
     by name, then the fill and the new digest in `os/Containerfile`;
   - one paragraph on a new Bazzite base: rows it already contains leave the lock before the fill, and what the refusal looks like.
   - Walk through the Deskflow list on a scratch copy and fix what doesn't work.
5. **`REPORT.md`:** add "Fix round 2", and a short "For release 30" with the four points from C.

**Declared known limits, no change:** an epoch-only renewal keeps its file name, so the fill stops at the final hash check instead of
fetching the new file (X, nit); the transaction check accepts an older version left beside a new one, which none of these packages can
do (X, nit).

Acceptance: the affected modules pass, one at a time. Rebind if a bound file changed and run the modules that read it. Push and stop;
dispatch nothing. The lead dispatches the final `check_build=build` and `checks_only`.
