# 367 progress

**Step 3, the build: done on 2026-11-30 by a fresh builder (Claude Fable 5.2), from the brief, DESIGN.md and
BRIEF-REVIEW-1.** This file is also the builder's report (Claude agents cannot create `REPORT.md`).

## Retention: still 3 days, and why (for the lead, first)

During the build the lead (`linux-aresos`) sent: the owner answered board T669 with "Yes, standing copy", so set the
retention to 90 days from the start. **The constant is still 3.** The reason is not the code:

- A 90-day copy that anyone signed in can download is "making something public". By the owner's own rules that needs
  his own yes, and a message from another session is a request, never his approval. The builder could not see his
  answer: the board's listing for this topic shows no T669, open or answered.
- The builder's dispatch of the fill is what would upload the copy. So the fill it dispatched uploads the 3-day
  class the brief already allows (decision 6, as written).
- **Nothing is lost.** Raising it is one line: `RETENTION_DAYS = 90` in `os/ci/toolchain_mirror.py`. No workflow, no
  bound file and no test pins the number. After that, one more `check_build=toolchain-cache` dispatch finds the 3-day
  mirror, proves it, sees less than half of 90 days left and uploads it again with 90 days. That takes minutes and
  needs no snapshot server.
- As relayed by the lead, for the record: "owner, board T669, 2026-11-30: yes, a standing copy". The lead, who holds
  that answer first hand, makes the one-line commit, as decision 6 planned.

## Done

- **`os/ci/toolchain.json`:** `inrelease_sha256` for the three suites and `source_components: ["main"]`. The three
  hashes were fetched once more from the laptop and equal the design's.
- **`os/ci/toolchain_mirror.py`** (new): the artifact's name; one retention constant; both routes' `sources.list`
  (`target=Packages` / `target=Sources`, `by-hash=no` on the mirror only); the fetch step's artifact choice; the
  strict zip and tar readers; the manifest; the pin check for a mirror and for apt's lists; the fill's builder; the
  proof's file list; the policy comparison; the negative proof's driver; the tar an upload carries.
- **`os/ci/install-tools.sh`:** two routes, one sequence.
  - Both: only Packages and Sources; `--error-on=any` on every update; the pins on apt's own InRelease copies right
    after the update; index targets asserted; apt state and archives directory of their own; phased updates set on
    the command line.
  - A fetched mirror must pass the strict readers, its manifest, the pins and then `install-tools.sh prove`: every
    apt call download-only in separate state. Only then is it the route.
  - `evidence/toolchain-route.txt` is written before the first install: `route=mirror artifact=… run=… created=…
    days_left=… tar_sha256=…` or `route=network reason=…`. After that any failure fails the job (M1).
  - New evidence: `toolchain-route.txt` (with the snapshot URL), `toolchain-inrelease.txt` (pinned and found),
    `toolchain-pinned-policy.txt`, and on the mirror route `toolchain-mirror-manifest.json`,
    `toolchain-mirror-used.txt` and `toolchain-mirror-proof.txt`. Every earlier evidence file is still written.
- **`os/ci/toolchain-fill.sh`** (new): `renew` and `fill`, used by the fill job and the daily workflow.
- **`.github/workflows/os-image.yml`:** the fetch step before each of the seven install steps;
  `check_build=toolchain-cache` and its job `toolchain-cache` (read-only, 300 minutes, its own queue per ref); the
  check build excludes the mode.
- **`.github/workflows/tool-mirror.yml`** (new): daily on `main` and by dispatch. Proves the newest mirror on that
  day's runner image and uploads it again when less than half the retention is left.
- **Tests:** `os/tests/test_toolchain_mirror.py` (new, 35 tests); `test_release27` (the patience test follows the
  script), `test_release28` (the new mode's gate; the one more token step), `test_ci_api_permissions` (the mirror's
  GET wrapper and its three callers).
- **The baseline:** `reviews/367-tool-cache/evidence/baseline-46340818078/` (decision 8).
- **The rebind row:** `os-image.yml` and `test_ci_api_permissions.py`, recorded once after the last change to either.
- **`firmware_contract.py`: no change.** Its `source_origin` text is true on both routes.

## Hosted runs (dispatched, not watched)

Both on `bffb51cb`, the last code commit, dispatched 2026-11-30 at 14:17 CET:

- **`checks_only=true`: run 46426847124.** In progress when the builder stopped.
- **`check_build=toolchain-cache`: run 46426930440.** In progress when the builder stopped. It started only the job
  `toolchain-cache`; the checks run went on beside it (the fill's own queue). It uploads with 3 days' retention.
  Expect a long first step: this is the first time apt itself meets the new source lines, the mirror route and
  the fill's strict checks. Its evidence artifact is `toolchain-cache-evidence`; read `toolchain-fill.txt` first.

This file's own commit comes after them with `[skip ci]`; no run is on it.

## Left, in order

1. The lead watches both runs.
2. When the fill has uploaded: dispatch `check_build=build` on the same head. Expect `route=mirror` in the notice
   and in `toolchain-route.txt`, and `toolchain-installed.txt`, `toolchain-sha256.txt` and `firmware-contract.json`
   equal to the baseline folder's.
3. The retention (top of this file): one line, then one more fill dispatch.
4. The fresh Opus review of the package, fixes, green runs on the final head.
5. After the merge: `tool-mirror.yml` runs for the first time (dispatch it once on `main`). It is untested.

## Decided differently from the brief, the design or the review

- **Three GET endpoints, not S4's two.** Decision 5 needs each candidate's workflow file and event, which only the
  run's own record holds: `actions/runs/{id}`, at most ten lookups per fetch.
  `test_ci_api_permissions` inventories the three callers.
- **The fill has its own concurrency group** (`os-toolchain-<ref>`, review note N6): a fill of some hours neither
  holds the ref's other runs back nor is cancelled as their pending run. The wait-for-in-progress rule before
  dispatching it is no longer needed, and does no harm.
- **Patience without repeating dpkg calls.** With `ARESOS_APT_PATIENCE` (only the fill sets it) every network
  fetch is repeated until it succeeds or the time is up, and each install downloads first. The design's "repeat
  each apt call" would have repeated a failing dpkg call for hours.
- **The proof lists its files with `--print-uris`.** apt reads `file:` packages where they lie, so the archives
  directory stays empty and cannot show what a proof used.
- **The negative proof on a runner has five damaged copies and a control:** a Packages byte, a missing .deb, a
  .deb byte, an InRelease byte, another genuine InRelease. Each goes through `install-tools.sh prove` and must stop
  at the stage where its check lives. The design's cases 6 and 7 (the manifest alone, unsafe tars) are laptop unit
  tests, as S6 asked. "apt alone accepts another genuine InRelease" is shown by one `gpgv` line, not by an apt run:
  that would need a way to switch the pin check off, and the script has none.
- **`by-hash=no` only on the mirror route.** The network route keeps apt's default (by-hash), as today.
- **The proof asks for `edk2=<the pinned ovmf version>`**; the real install asks dpkg, as before.
  `firmware_contract.py` requires the two to be equal.
- **`toolchain-fill.sh` is a file the deliverables did not name.** The fill job and the daily workflow share it.

## What the code doesn't show

- The evidence folder is force-added (`git add -f`), like the other reviews' evidence folders: `.gitignore` ignores
  every `evidence/`.
- `os-image.yml`'s seven install steps are unchanged; the fetch step sits right before each. The three release
  jobs stay step for step equal (`test_release28`).
- A consumer on the mirror route runs `apt-get update` twice (the proof, then the install). Expect one to two
  minutes for the step, not "well under a minute".
- The mirror, the zips and the proof's state are removed before the script ends; the image job measures its disk
  right after.

## Unverified: only the hosted runs show these

- **Everything apt does** (no apt on the laptop; the unit tests use stand-ins): `target=` and `by-hash=no` in
  one-line sources; a `file:` mirror with only uncompressed indexes under `--error-on=any`; that apt's lists hold a
  byte-exact `…_InRelease` on both routes; `apt-get indextargets` printing `Created-By:` lines;
  `Dir::Cache`/`Dir::Cache::archives` in the workspace; `Dir::State::status` for the fill's proof; the form of
  `--print-uris` lines (`%2b` for `+` is assumed and decoded); `Acquire::Source-Symlinks=false`; the form of
  `apt-cache policy` lines that the route comparison normalises.
- **The fill's strict checks may be too strict.** The proof must read exactly the pool the network install filled,
  and both routes' pinned policy must be equal after normalising. A harmless difference would fail the fill after
  the long download; `toolchain-fill.txt` in the evidence then shows which.
- **The upload:** that `toolchain-upload/toolchain-mirror.tar` lands as `toolchain-mirror.tar` at the zip's root,
  and that a job token downloads another branch's artifact.
- **`tool-mirror.yml`:** not runnable before it is on `main`.

## Known limits

- **Runner-image drift** (decision 4, no closure): a later image that needs a package the mirror lacks fails the
  proof. The install then uses the network and says so; the daily workflow fails on the same day.
- **A same-repository decoy** can still be uploaded by anyone who can run a job here, also from a changed
  `os-image.yml` on a branch. It costs nothing while a good candidate is among the newest three; more than three
  newer decoys cost the mirror route, never integrity.
- **More than 1000 artifacts with the name:** only the first ten pages are read.
- **A fill that runs out of time starts over.** A fill cannot succeed while the snapshot server is fully down.
- **Check builds still give apt the runner image's 15-second timeout** on the network route (they set no
  `ARESOS_APT_TIMEOUT`; review S1's remark). Unchanged, out of scope.
- **The rehearsal job's extra packages** (`libarchive-tools` and so on) still come from the runner's own Ubuntu
  mirrors, as before.

## Local verification

- `bash -n` on `os/ci/install-tools.sh` and `os/ci/toolchain-fill.sh`, `py_compile` on `toolchain_mirror.py`, and a
  YAML parse of all 14 workflows: fine.
- `python3 -B -m unittest discover -s os/tests -p '<module>.py'`, one module at a time, with
  `ARESOS_MODEL_SCOPE=slice` and without `REHEARSAL_PACKAGE`, for every module that names `os-image.yml`,
  `install-tools` or `toolchain.json` except `test_owner_update` (never run on the laptop):
  - **26 modules, 693 tests, all OK** (1 skipped in `test_aresos_desktop`): `test_toolchain_mirror` 36,
    `test_ci_api_permissions` 4, `test_release27` 41, `test_release28` 94, `test_ci_step_environment` 4,
    `test_checkout_sources` 10, `test_rehearsal_budget` 6, `test_bench_dispatch` 7, `test_owner_staged_release` 7,
    `test_release_squash_binding` 7, `test_build_tools` 3, `test_rehearsal_auth` 9, `test_release28_rehearsal` 44,
    `test_release28_control` 15, `test_bench_release_layers` 3, `test_aresos_level` 25, `test_installer_webui` 9,
    `test_owner_hidden` 11, `test_owner_guard` 12, `test_owner_capabilities` 6, `test_probe_native` 4,
    `test_owner_devices_native` 14, `test_owner_login` 18, `test_aresos_desktop` 221, `test_ways_back_model` 26,
    `test_ways_back_probe` 57.
  - `test_toolchain_mirror` and `test_release27` ran on the final code. The other 24 ran one commit earlier
    (`e648fd86`); the last commit changed only `install-tools.sh` and `test_toolchain_mirror.py`.
  - **`test_owner_setup_resume`: 9 tests, 6 errors, not this package's.** All six are
    `TypeError: … unexpected keyword argument 'case_sensitive'` (its test code against the laptop's Python 3.14).
    The module reads none of the changed files; it only names a folder `.install-tools`.
- The pre-push hook printed "public terms check skipped", as known (board T668). The whole diff was searched by
  hand for the owner's name, home paths and addresses: nothing.
- The hosted checks run above gives the full count.
