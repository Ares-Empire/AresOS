# Review of the release jobs: Claude Opus 5.5 (2026-12-03, commit 57ca5179)

A fresh reviewer from the other family than the builder; its report, shortened. **NOT SAFE for 57ca5179:** findings 1 and 2. The publish and signing path itself it would accept.

1. **Blocking: two tests outside the builder's 23 modules fail everywhere** (run): `test_release28_control.py:269-276` and `:208-209` assert text of `publish.sh` that is gone.
2. **Blocking for the release branch: more tests fail only there** (run with a hosted job's variables): `matches_context()` is true as soon as `GITHUB_REF_NAME` is the release branch, and `test_release28_control.py:239` (5 failures), `test_release_squash_binding.py:79` (8) and `test_owner_counter_flush.py:91,96` (1) patch the environment without clearing it. Also, `test_release_squash_binding.py` fails when run alone, because `os/ci` isn't on its path.
3. **Material: closing the caps after the upload can turn the qualifying head red** (run): `test_release29_workflow.py:1020-1022` uses the live caps file as its closed fixture and needs `reviewed_cut: null`.
4. Minor: `if: always()` on the publish step and another name or retention of the evidence artifact pass all tests.
5. Minor: three checks in `verify_cut` (ancestor, file mode, the cut had closed caps) have no failing test.

Checked: its own evaluator of GitHub's rules over 276,480 dispatches (every input combination, 12 refs, attempts 1 and 2) selects the publish job only with `release` alone, on attempt 1, on the release branch; a tag of the same name starts nothing. Gate by gate release 29's path is complete, with new refusals. `packages: write` is in the publish job and the two store fills, `id-token: write` only in the publish job. `record_acceptance` refuses skipped, red, other-commit, rerun, missing and duplicate proof. No live caller of a deleted input or script is left. A trial merge with the comparison and the walk conflicts only in the pending list.
Not checked: anything hosted.
