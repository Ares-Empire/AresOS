# 367 report: the signed tool cache

**Done on 2026-11-30; merged by the lead.** Every hosted job that installs the pinned Ubuntu tools now fetches a
proven mirror (a workflow artifact) and serves it to apt as a local `file:` source. apt still checks the Ubuntu
keyring and the hash chain, and the three InRelease sha256s are pinned in `toolchain.json`. The snapshot server is
the fallback. Built by Claude Fable 5.2 (design, build), fixed by Claude Opus 5.5 and the lead, and reviewed by fresh
Claude Opus agents (BRIEF-REVIEW-1 READY; REVIEW-1 SAFE, with re-checks 1 and 2 SAFE).

## Final hosted proof (head `15b536f4`, the last code commit)

- **The fill:** `check_build=toolchain-cache`, run 46439147359 on `18e6f133`. It learned from the network in about
  53 minutes against a slow, 503-prone server, built a mirror of 112 files (116,902,994 bytes), and proved it:
  - the proof read exactly the manifest's pool;
  - both routes gave the pinned packages the same candidates and priorities;
  - the five damaged copies were all refused where expected (a Packages.xz byte at update; a missing or changed
    .deb at download; a changed InRelease and today's live genuine noble-updates InRelease at the pins), and the
    control passed.

  It uploaded `toolchain-mirror-v2-a6b1d2aa…d4a`: 111 MB, kept to 2027-02-28, tar sha256 `b7cf1e7e…3fa3`.
- **The re-proof:** run 46451511932 on `15b536f4` found that mirror and proved it with the final `prove()`, with no
  snapshot server.
- **The build:** `check_build=build`, run 46451467212 on `15b536f4`, logged
  `route=mirror artifact=15393207203 run=46439147359 … days_left=89.95`. The install step took 45 s
  (15:39:40–15:40:25Z), and the image build and checks after it passed.
  - Its `toolchain-installed.txt`, `toolchain-sha256.txt`, `toolchain-packages.txt` and `firmware-contract.json` are
    byte-identical to the last green network install (`evidence/baseline-46340818078/`).
- **The checks:** `checks_only`, run 46451545007 on `15b536f4`, green.
- **Earlier runs, for the record:**
  - the first fill 46426930440 failed at its proof, because apt asks a `file:` mirror for `.xz` indexes (fixed in
    `60efa6ad`);
  - build 46449878020 failed at its proof, because a non-root `install --print-uris` tried to write
    `/var/lib/apt/extended_states` (fixed in `15b536f4`, re-check 2).

  Both failed closed: the route line said why and fell back to the network.

## The first fill's failed proof: the mirror serves compressed indexes (`60efa6ad`)

The first fill, 46426930440 on bffb51cb, failed in its proof.
- **The network route worked,** patience included. The update took 7 minutes (28.5 MB), the `.deb` files 31 minutes
  (38.4 MB). The whole network install ended at 14:01:25Z.
- **The mirror proof's `apt-get update` failed.** apt asked the `file:` mirror for each index's `.xz`, the form the
  pinned InRelease names. `Sources.xz` failed with "Hash Sum mismatch", `Packages.xz` with an empty reason, so the
  `file` method does not fall back to the uncompressed copies the mirror held. BRIEF-REVIEW-1 and REVIEW-1 had read
  apt's source as saying it would.

**The lead's decision, built:** the mirror serves each index byte for byte as the snapshot publishes it, so apt
reads it as it reads any mirror.
- **The download.** After the learning install, `install-tools.sh indexes LISTS DEST` (fill only) asks
  `toolchain_mirror.py indexes` for each kept index's `.xz` path and its sha256 from the pinned InRelease in apt's
  lists (the pins are checked again). Each file comes through `apt-helper download-file <uri> <dest> SHA256:<hash>`,
  which keeps a file only when the hash matches, with the step's retries and timeouts (`prepare`'s options) and
  `patient`'s bound.
  - Today that is 15 files, 28147692 bytes. From the laptop: the three pinned InRelease files name all 15, and the
    snapshot serves `noble-security/main/source/Sources.xz` at its plain path with the pinned sha256.
  - The log goes to `evidence/toolchain-indexes.txt`.
- **`build`** copies each `.xz` to its `dists/` path and checks it against the pinned InRelease. It still places the
  pool files from apt's uncompressed lists, each checked against InRelease first. The mirror holds no uncompressed
  index any more, about 147 MB less.
- **`Acquire::GzipIndexes=false` stays:** `build` reads apt's lists uncompressed to place the pool files.
- **No `Acquire::CompressionTypes::Order`, and no reliance on the `file` method's fallback.** If a later runner image
  preferred another compressed form, the proof would fail and the job would use the network and say so.
- **The negative proof's index case** flips a byte of the largest `Packages.xz` (`noble/universe` on the runner).
  It must still stop at `update`.
- **`FORMAT = 2`, so the artifact has a new name** (`toolchain-mirror-v2-…`), for the new layout. No format 1
  artifact was ever uploaded: the API lists none, and the only fill failed before its upload.
- **The tests.** The apt stand-in now asks a mirror for the `.xz` and never falls back, as apt did on the runner. A
  mirror of the first fill's layout fails its proof at `update` and the network serves. A new `apt-helper` stand-in
  keeps a file only with the right sha256. Tests cover:
  - the downloads (every path, with its pinned sha256, after the learning install, before the proof);
  - a failed or wrong download stopping the fill before the upload;
  - `build` refusing a wrong or missing `.xz`;
  - the uploaded tar holding only the 15 `.xz` indexes.

## Review 1 fixes

Six commits on c5a7b1ff, before the compressed-index commit above. This file's own commit comes last, with
`[skip ci]`. No workflow was dispatched.

- **S1, `e51d4e27`:** `open_mirror` refuses a candidate for any `Exception` from the readers, the manifest or the
  pins, not only `Refused`. It records `<type>: <message>`, removes the attempt and tries the next candidate.
  KeyboardInterrupt and SystemExit still stop the step. The test crafts both of the review's inputs (an LZMA member
  with corrupt data, a manifest nested a million deep, 2 MB) with a good third candidate behind them, which is used.
  Neither crashed attempt is left on disk.
- **N8, `2aa5a017`:** `arch=amd64` on every source line, `deb` and `deb-src`, on both routes, from one `ARCH`
  constant that also names the `binary-amd64/Packages` indexes the fill lays out.
  - Today's runners have one architecture (the baseline policy has 12 `amd64 Packages` lines and no other), so apt
    gets the same architecture list as its default. Neither route should behave differently.
  - **The final head's fill is the first real apt run of these lines, on both routes.** No mirror exists, so it
    learns anew: its network install reads the network lines, and its proof and negative proof read the mirror
    lines.
- **N6, `056074ff`:** `install_tools` removes `evidence/toolchain-mirror-*` and `evidence/toolchain-route.txt` first.
  A test seeds an earlier job's files and shows only this install's route line is left.
- **N3, `5a9607b4`** (optional, taken):
  - Only a failed *first* download makes the fetch outcome an error.
  - A later failed download removes its partial zip and stops the fetch, keeping the candidates already downloaded.
    It is recorded as the outcome's `incomplete` note, a dropped row and a run-page warning.
  - If every downloaded candidate is then refused, the route line reads `every downloaded candidate was refused (the
    download of artifact N failed: …): …`, so it never suggests the refused ones were all there were.
- **S2, N4, N9, `fa17478c`** (`os-image.yml`):
  - S2: `regressions`, `model`, `switch` and `rehearsal` exclude `toolchain-cache` beside `bench`. A test shows each
    combination starts its job without the mode and not with it. It also sweeps every branch the gates name, every
    rehearsal mode, `switch_from_run` and each release flag: a `toolchain-cache` dispatch starts no job but the fill.
  - N4: the fill step's limit is 270 (was 285) of the job's 300 minutes. A test pins 270, the patience of 240 and
    25 minutes left for the cleanup and the `always()` steps. No other file pinned 285.
  - N9: the upload comment says 90 days, the owner's yes (board T669). `tool-mirror.yml` had no stale wording; its
    `retention-days: 3` is the evidence artifact's, as before.
- **The rebind, `593d6caf`:** `rebind.py pending '367: review 1 fixes'`, once, after the last change to
  `os-image.yml`. Its row is `4a776738…08e`, equal to the file on disk and in git. `test_ci_api_permissions.py` is
  unchanged (`a0d135cf…0e5`). All nine rows match their files.

## Retention: 90 days (the lead's commit)

The builder kept 3 days, because it could not see the owner's answer itself. That was right for a builder: a
relayed answer is not the owner's yes. The lead read the answer first hand. The owner answered board T669 in his
Aresus tab on 2026-11-30 with "Yes, standing copy" (`board` shows it answered; the lead closed it). The lead then set
`RETENTION_DAYS = 90` in `os/ci/toolchain_mirror.py`; `test_toolchain_mirror` passes, 36 tests.

- The first fill (46426930440, on bffb51cb, 3 days) failed in its proof and uploaded nothing (see the top of this
  file). The final head's fill uploads with 90 days.
- `os-image.yml`'s upload comment said "three days while the owner decides". The review-fix round fixed it (N9),
  with its rebind row.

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

## After the merge

- **`tool-mirror.yml`** runs for the first time: dispatch it once on `main`. It is untested.
- **Never dispatch the fill on a release branch with a titled budget ledger (review 1, N7).**
  - Its run title, "OS image check build (toolchain-cache, never published)", is not in the ledger.
    `rehearsal_guard.budget` would then stop the branch's next release dispatch, and a fill still running there
    trips "Another branch workflow is active".
  - No release branch needs its own fill: artifacts from `main` or this branch serve every branch. If one ever does,
    record the title in its ledger first.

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
- **The index download lives in `install-tools.sh` (`indexes`, fill only), not in `toolchain-fill.sh`.** It reuses
  `prepare`'s validated retries and timeouts and `patient`'s bound. No release job calls it.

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

- **Everything apt does** (no apt on the laptop; the unit tests use stand-ins): `target=`, `arch=` and `by-hash=no`
  in one-line sources; a `file:` mirror serving `.xz` indexes under `--error-on=any` (the uncompressed-only mirror
  is disproved by 46426930440); `apt-helper download-file` with a `SHA256:` hash as the runner user; that apt's
  lists hold a byte-exact `…_InRelease` on both routes; `apt-get indextargets` printing `Created-By:` lines;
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
  proof. The install then uses the network and says so; the daily workflow fails on the same day. The same holds
  for a later apt that prefers a compressed form other than `.xz`: the mirror holds only the `.xz` indexes.
- **A same-repository decoy** can still be uploaded by anyone who can run a job here, also from a changed
  `os-image.yml` on a branch. It costs nothing while a good candidate is among the newest three; more than three
  newer decoys cost the mirror route, never integrity.
- **More than 1000 artifacts with the name:** only the first ten pages are read.
- **A fill that runs out of time starts over.** A fill cannot succeed while the snapshot server is fully down.
- **Check builds still give apt the runner image's 15-second timeout** on the network route (they set no
  `ARESOS_APT_TIMEOUT`; review S1's remark). Unchanged, out of scope.
- **The rehearsal job's extra packages** (`libarchive-tools` and so on) still come from the runner's own Ubuntu
  mirrors, as before.
- **Extra inert files can ride along (review 1, N1).** A candidate can add files that nothing references, with its
  manifest rewritten to list them. It passes the readers, the manifest, the pins and the proof, because apt never
  reads them. They reach the runner's disk only as data, are never executed, and are removed at the end. A renewal
  re-uploads them, though. `build`'s rule on open (every `dists/` file named by its pinned InRelease, every `pool/`
  sha256 in a checked index) would close this if it is ever wanted.
- **The manifest's free-form fields are self-reported (review 1, N2).** `built`, `repository` and `snapshot` are not
  checked, and the manifest goes into release evidence as `toolchain-mirror-manifest.json`. Don't read `built` as
  provenance. The route line's `artifact`, `run`, `created` and `days_left` come from the GitHub API, so it stays
  honest.
- **Network-route `.deb` downloads run as root (review 1, N5).** apt's archives directory is in the workspace, which
  `_apt` cannot reach, so apt downloads "unsandboxed as root". Before, only `update` did. It is apt's own https
  method talking to the snapshot server, and the separate archives directory is what the brief review's S2 asked for.
  A root-owned directory per route that `_apt` can traverse would remove it.

## Local verification

**The fix round, on the final code (`60efa6ad`):**
- `bash -n` on `install-tools.sh` and `toolchain-fill.sh`; the module parses; `os-image.yml` and `tool-mirror.yml`
  parse as YAML.
- The same 26 modules as below, one at a time, the same way: **700 tests, all OK** (1 skipped in
  `test_aresos_desktop`). `test_toolchain_mirror` now has 43; every other count is unchanged.
  `test_owner_setup_resume` has the same 6 `case_sensitive` errors as below.
- Each new test was first run against the code before its fix, where it fails (S1: `LZMAError` escapes; N6: the
  inherited files stay; S2: the four gates start their jobs).
- The pre-push hook's "public terms check skipped" is known (board T668). The fix round's whole diff and its commit
  messages were searched by hand for the owner's name, home paths and addresses: nothing.

**The build step:**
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
