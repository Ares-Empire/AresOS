# Release jobs, fix round 1 (the lead, 2026-12-03)

From the two reviews of `57ca5179`, sorted by harm.

## Fix

1. **Tests that fail** (both reviews): `test_release28_control.py` expects the new refusal for a tag, an empty ref and a bare ref, and no longer the old text of `publish.sh`. The historical fixtures of `test_release28_control.py`, `test_release_squash_binding.py` and `test_owner_counter_flush.py` clear the environment and set only what they need. `test_release_squash_binding.py` runs on its own. `matches_context()` stays strict. Then look for every other test that a hosted job of the release branch would change: run each module you touched, and every module that reads `GITHUB_*` or `REHEARSAL_*` or imports a module that does, once more with the variables of such a job (`GITHUB_ACTIONS`, `GITHUB_EVENT_NAME`, `GITHUB_REPOSITORY`, `GITHUB_REF`, `GITHUB_REF_NAME=pkg/375-release-30`, `GITHUB_SHA`, `GITHUB_RUN_ID`, `GITHUB_RUN_ATTEMPT=1`), without `REHEARSAL_PACKAGE`, as the regressions step does.
2. **Live caps in tests** (both): fixtures use their own caps, so raising or closing a real cap, with or without a SHA in `reviewed_cut`, changes no test. A test of the real file checks only its form.
3. **The shipment checks run without credentials** (Codex 1, the cheap part): `release_gates.py prospective` and `record` execute the commit's own Chrome build code. Run them without `GH_TOKEN`, the OIDC variables and the registry login; only the steps that upload, sign and read the registry have them. If `record` needs a value from the registry, pass the value.
4. **The branch must still be where it was** (Codex 2): right before the upload, the live head of the exact branch must be the dispatch's SHA. So a push to the release branch, for example one that closes the caps, stops a running publish. Say that in `os/README.md`.
5. **One attempt** (Codex 5): `record_acceptance` reads the jobs of attempt 1 (`/attempts/1/jobs`), checks their attempt number, and reads the run once more before it writes the proof.
6. **Checkout credentials** (Codex 4, the cheap part): `persist-credentials: false` for the regressions and the model.
7. **The evidence the next step needs** (both): tests hold the publish job's artifact name, its 30 days, and the order and unconditional run of the publish step; a walk's receipt folder is uploaded only with the exact named receipt of its mode in it.
8. **`verify_cut`** (Claude 5): a failing test each for the ancestor, the file mode and the cut's closed caps.

## Settled by the lead elsewhere

- **Two image inputs missing in `IMAGE_SOURCES_30`** (Codex 3): `os/mod-build.sh` and `os/mod_store.py` join the static list on the release branch, now that 368d is on main.

## Known limits, accepted in FIXCHECK-JOBS-1.md

- **Build and publishing share one job** (Codex 1, the rest): the job's permissions hold for all its steps, so a compromised build helper or downloaded tool on the runner could reach them although its own environment doesn't show them. Releases 13 to 29 were made the same way; the code comes from the reviewed cut, the tools are pinned by hash. Splitting it into a read-only build job and a small publisher needs the 10 GB image to travel between jobs. `env -u` around the shipment checks guards against accidents, not against hostile code of the same user: in `publish.sh` the second check is a child of a shell that still holds the tokens. The split is a package of its own after release 30.
- **The walk's step holds a read-only package token** next to the browser driver (Codex 4, the rest), as in release 29. It can read the private image, nothing else.
