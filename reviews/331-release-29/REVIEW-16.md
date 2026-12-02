# REVIEW-16: the R29 dry-run and publish wiring (step 7)

A read-only Claude Fable agent reviewed `83ce002e..b4429dfd` on 2026-11-30, before dry run 2 (the last allowed dry run) and the single publish. Verdict: **SAFE**.

- **No publish without both caps.** The authorization job and `publish.sh` both end in the guard, which requires `dispatch_caps.publish-29` and `publish_cap == 1`. A re-run can't publish, because the guard requires attempt 1. The dry run holds read permissions only and has no publish step.
- **The signed image is the checked one, by construction.** `check-build.sh` builds `:check`, checks it and tags `:ci`. Isolation, the diff and `publish.sh` all read `localhost/aresos:ci`, and nothing re-tags it in between. The diff requires the revision label to equal `GITHUB_SHA`. cosign signs and verifies the pushed digest with `registry_auth.R29_IDENTITY`. An existing `29-<sha>` tag is refused.
- **Credentials behave as in R28.** The publish login is created after every gate, and its trap removes it. The R28 read file is root-only and removed by an `always()` step. All checkouts use `persist-credentials: false`.
- **The gates fail closed.** In `release29_gates.py`, a missing file, bad JSON, a git error or a timeout each exit 1. The guardian gate requires fields written only after every assertion. The diff status is checked three times.
- **All seven of the builder's judgment calls are right:**
  - 30-day evidence retention;
  - the exclusive publish selector;
  - four more isolation paths;
  - the gates as one script;
  - the repeated prospective check;
  - the ledger copy in the evidence;
  - the full-history dry-run checkout.

NITs and known limits. The lead takes them as checks on dry run 2's evidence, not code changes:
1. **The record after signing could fail where the prospective check passed.** This happens only if `image-diff/result.json` held a lone-surrogate escape (a non-UTF-8 file name). Check that dry run 2's `result.json` survives `jq -c .` unchanged.
2. **The step limits add up to 190 of the job's 180 minutes, and the publish step has no reserved time.** R28 had the same. Check that dry run 2's prospective step ends with at least 30 minutes left.
3. **Permissions are job-wide.** The write token sits in the R28 auth file during the diff, as in R28.
4. **Any failure inside the publish step counts as the attempt.** That includes another active run on the branch. Freeze the branch from the publish dispatch to its end.
5. **R28's source `7d5fbbf2` is reachable only through `origin/pkg/42-release-28`.** Keep that branch, and check `git merge-base --is-ancestor` before dispatch. Checked on 2026-11-30: reachable.
6. **The size step prints nothing.** Measure the downloaded artifact instead.
7. **The gates treat empty values as present, and `python3 -O` would disable the asserts.** Only a forged receipt or an environment nobody sets would get through. The R28 tools share the pattern.
8. **The 30 days are capped silently at the repository's maximum.** Read `expires_at` after publishing, and download the dry-run artifact (3 days) at once.
9. **No step compares image IDs.** Compare the `Id` in `image-inspect.json` with the config digest in `image-oci-manifest.json`.
10. **The gate tests' first Python 3.12 run** is the hosted checks on the reviewed head. They must pass before the dry run.

Evidence the lead reads in dry run 2 before opening the caps:
- **Build:** `ARESOS_BUILD_KIND release`, `MOD_JAR_PINNED 4846c24f…`, `GUARDIAN_VM_PASSED` for save and hang, and `CHECK_BUILD_VM_PASSED`.
- **Guardian gate:** the `R29_GUARDIAN_RECEIPTS_PASS` hashes equal the SHA-256 of both `vm-pass-*/guardian.json` files.
- **Isolation:** its closing line is present.
- **Diff:** `IMAGE_DIFF_PASSED`, and `result.json` has:
  - `status` passed, `unexplained_count` 0 and `problems` empty;
  - `previous` R28's digest and `previous_source` `7d5fbbf2`;
  - `main.merge_base` `ebc117e8`;
  - `branch_changes` naming only `os/minecraft/desktop.lock.json`;
  - rule counts and the `generated` list read by eye.
- **Prospective:** `R29_PROSPECTIVE_RECORD_PASS <run sha> chrome_build=f00a8cf7…` and `R29_CHROME_SHIPMENT_TRIAL_PASS`.
- **Image identity:** the `Id` in `image-inspect.json` equals the config digest.
- **Credentials:** `owner-auth-cleanup.json` says removed.
- **Size:** the artifact is well under 180,000,000 bytes.
- **Publish head:** it differs from the dry-run head only in `os/ci/rehearsal-331-caps.json`.
