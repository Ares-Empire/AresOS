# 367 review 1: the signed tool cache

Fresh, read-only review of the built package against `briefs/367-tool-cache.md` (its "Decided by the lead" section
first), `DESIGN.md`, `BRIEF-REVIEW-1.md` and `PROGRESS.md`. Diff `7477dc9e..6146e270` on `pkg/367-tool-cache`.
Claude Opus, 2026-11-30, for the OS lead. I neither designed nor built this package.

## Verdict: SAFE (the code), no must-fix

I found no way for an unverified byte to be installed or executed, no change that breaks a release job, and no path
where the route line names a route that did not serve the install. Two should-fixes, both cheap, and nine notes.

**This verdict covers the code. It does not stand in for the brief's hosted proofs.** Both runs on `bffb51cb` were
still in progress when I finished (14:39 CET): checks_only 46426847124 and the first fill 46426930440. The fill's
network install (its step 2) is the first time the new network route meets real apt: `--error-on=any`, `target=`,
the lists pin check and the `indextargets` assertion. Every release job's fallback depends on that route. So the
merge gate stays as the brief says: checks_only green, the fill saved with its negative proof, and
`check_build=build` on `route=mirror`, all on the final head.

## Must-fix

None.

## Should-fix

### S1. A crafted candidate can crash `open` instead of being refused, so later good candidates are never tried

- **Where:** `os/ci/toolchain_mirror.py:475-492`. The per-candidate loop catches only `Refused` (`:483`). The readers
  turn most errors into `Refused`, but not all of them:
  - `read_zip_member` (`:281`) does not catch `lzma.LZMAError`. A zip member stored with LZMA compression and corrupt
    data raises it.
  - `verify_manifest` (`:206-211`) does not catch `RecursionError`. A `manifest.json` nested about 200,000 deep (well
    under the 4 MiB cap) raises it.
- **Probed, not inferred:** I built both inputs in the scratchpad and called the module's own functions. Both escaped
  as `UNCAUGHT LZMAError` and `UNCAUGHT RecursionError`.
- **What follows:**
  - `command_open` exits with a traceback, so candidates 2 and 3 are never tried.
  - `install-tools.sh:176` then takes the network route, with the reason "the mirror could not be opened (see the log
    above)". That is honest, and integrity holds.
  - It breaks decision 5's promise that "a decoy then costs nothing, not even the mirror route". Any same-repo job can
    upload such a decoy (the known limit), and as the newest candidate it costs every consumer the mirror route.
  - In the `RecursionError` case, the unpacked attempt `.work/toolchain-mirror.candidate-1/` (up to 2 GiB, data only)
    is left on disk, because the cleanup is in the `except Refused` branch.
  - In `renew` mode the run fails with "No mirror … passed its proof here", which sends the reader to a fill.
- **Fix:**
  - In `open_mirror`'s loop, treat any `Exception` from the readers, the manifest or the pins as that candidate's
    refusal: record `type(error).__name__: error`, `rmtree` the attempt, go on.
  - Add both inputs to `ReadersTest`/`OpenTest`. The second one should be a good candidate behind the crashing one.

### S2. Other jobs that a `toolchain-cache` dispatch can still start inherit the fill's queue

- **Where:** `.github/workflows/os-image.yml:64` puts the whole run in `os-toolchain-<ref>` whenever
  `inputs.check_build == 'toolchain-cache'`. The fill job's own gate refuses every other mode (`:313`).
- **The gap:** four jobs exclude `bench`, but not `toolchain-cache`:
  - `regressions` (`:70`) and `model` (`:162`) on `checks_only`;
  - `switch` (`:902`) on `switch_from_run`;
  - `rehearsal` (`:976`) on any branch but `pkg/42-release-28`.

  `bench` has its own group for the same reason, which is why those gates exclude it.
- **What follows:** a dispatch such as `rehearsal=probe` with `check_build=toolchain-cache` runs the rehearsal and no
  fill, outside the ref's `os-image-<ref>` queue, beside any other run of that ref.
- **Harm is low.** It touches no trust and no evidence. On first-dispatch branches the budget guard already refuses a
  second active run. `test_the_new_mode_runs_its_own_job_in_its_own_queue` sets only `check_build`, so it cannot see
  this.
- **Fix:** add `inputs.check_build != 'toolchain-cache'` to those four gates, as for `bench`, with a test case for each
  combination. Do it in the fix round's rebind, since `os-image.yml` is bound anyway. If it isn't fixed, file it as a
  known limit.

## Notes (low harm: known limits or small improvements)

- **N1. Extra inert files ride along, and the renewal re-uploads them.**
  - What passes: a candidate with genuine pinned files plus extra files that nothing references, the manifest
    rewritten to include them. It passes the strict reader, the manifest, the pins and the proof, because apt never
    reads the extras.
  - What follows: the extras reach the runner's disk as data, are never executed, and are removed at the end.
    `toolchain-fill.sh` step 1 (`:44-54`, renewal and fill) then `pack`s and re-uploads them under this workflow's
    name.
  - If wanted: on open, or at least before a renewal's upload, apply `build`'s rule. Every `dists/` file must be named
    by its pinned InRelease, and every `pool/` sha256 must appear in a checked index.
- **N2. The manifest's free-form fields are self-reported.** `built`, `repository` and `snapshot` are not checked
  (`verify_manifest`, `:204-240`).
  - On the mirror route they go into release evidence as `toolchain-mirror-manifest.json`.
  - The route line takes `artifact`, `run`, `created` and `days_left` from the GitHub API, not from the manifest, so it
    stays honest.
  - Don't read `built` as provenance.
- **N3. The fetch downloads before it opens.** It takes up to three zips before any is opened (`:398-425`), about three
  times the artifact size per consumer. That is the price of keeping the token out of the unpacking step, and it is
  fine at about 120 MB each.
  - A failed download of candidate 2 or 3 turns the whole outcome into `status=error` and drops candidate 1, even if
    candidate 1 was good.
  - The route line says so honestly. Optionally keep the candidates already downloaded.
- **N4. The fill's step timeout can't be reached before the job timeout.** The job has 300 minutes; the fetch (5), the
  cleanup action and the fill step (285, `:336`) can add up to more.
  - A fill that runs to its step limit is then cut by the job timeout, and the `always()` evidence upload may not get
    to run.
  - The patience deadline (240) makes this unlikely. A step limit of about 270 keeps the evidence.
- **N5. Network-route `.deb` downloads now run as root.** apt's archives directory moved into the workspace
  (`install-tools.sh:66-69`), which `_apt` cannot reach.
  - So the `.deb` downloads also run "unsandboxed as root". Before, only `update` did, because the lists already lived
    in the workspace.
  - This is apt's own https method talking to the snapshot server. It is low harm, and S2 of the brief review asked for
    the separate archives directory.
  - If wanted: give each route's state a root-owned directory that `_apt` can traverse.
- **N6. Evidence the switch job inherits isn't cleared.**
  - The `switch` job fills `evidence/` from `os-image-evidence` before its install.
  - `install_tools` truncates `toolchain-inrelease.txt` (`:194`), but leaves an earlier job's
    `toolchain-mirror-manifest.json`, `toolchain-mirror-used.txt` and `toolchain-mirror-proof.txt` in place.
  - So a switch on the network route after a mirror-route image job would carry the image job's mirror files beside
    its own `route=network` line.
  - It cannot happen today: the image job runs only on `pkg/13-keyboard-layout`, and `switch_from_run` reads pre-367
    evidence. Cheap fix: `rm -f evidence/toolchain-mirror-*` at the start of `install_tools`.
- **N7. Don't dispatch the fill on a release branch with a titled ledger (R30, an R29 port).**
  - The run title is "OS image check build (toolchain-cache, never published)".
  - On a titled ledger, `rehearsal_guard.budget` stops the next release dispatch on an unknown title
    (`os/ci/rehearsal_guard.py:360-363`).
  - A fill still running there also trips "Another branch workflow is active" (`:350-352`).
  - Artifacts from `main` or this branch serve any branch, so no release branch needs its own fill. If one ever does,
    record the title in the ledger first.
- **N8. No `arch=amd64` on the source lines** (`toolchain_mirror.py:113-116`).
  - Suppose a later runner image adds a foreign architecture. The mirror route's update would then fail on the missing
    `binary-<arch>/Packages` and fall back, and the network route would fetch 12 more files.
  - This is drift of the known-limit kind. `arch=amd64` (parsed at apt 2.7.14 `sourcelist.cc:113`) would remove it.
- **N9. Two small text and wording points.**
  - `os-image.yml:345` still says "three days while the owner decides"; the constant is 90 (PROGRESS already plans the
    fix with the rebind).
  - Decision 7's "the install step holds no token" is true of its environment. In the jobs whose checkout keeps
    credentials (image, release-27, release-28, the dry run, switch and rehearsal), `.git/config` holds the job token
    for every later step, the install step included. That predates this package, and the install step executes nothing
    it downloads, so there is no new exposure.

## Answers to the lead's six checks

### 1. Trust

- **Every byte's path:**
  - **Fetch step:** the zip is written as bytes and hashed, never parsed.
  - **Install step (no token in env):**
    - Python reads one zip member with a size cap.
    - The tar reader takes regular files and directories only, under `manifest.json`, `dists/` and `pool/`, each
      once, with caps on size and count. Files are opened with `O_EXCL|O_NOFOLLOW` in a new directory, with our own
      modes.
    - Then the manifest, then the pins, and only then does apt read anything.
  - **apt:** it reads InRelease only after the pin check on the mirror route. Compressed indexes are verified before
    they are decompressed. `.deb` and source files are hashed by the `file`/`copy` methods before use, and the fill's
    `deb-byte` case shows this on a runner.
  - **Nothing executes downloaded content before the checks.**
- **The strict tar reader:**
  - It refuses `..`, absolute paths, symlinks, hard links, FIFOs, devices, sparse members, duplicates, paths outside
    the three roots, a file under a file, odd characters, oversize members, too many members and compressed tars.
  - The tests cover all of these but the sparse member.
  - It fails only to *refuse* in S1's two cases, which are crashes, not acceptances.
- **Both routes:**
  - The network route pins apt's own InRelease copies right after `update`, before any policy or install
    (`install-tools.sh:199-200`, `after_update`).
  - The mirror route pins the mirror before apt reads it, and apt's copies after `update`.
  - A lists directory holding only `Release`/`Release.gpg` fails closed (`lists_inrelease`, tested).
- **Proof first (M1):**
  - The route is chosen only after `prove` passes. `prove` is download-only, runs in its own apt state with an empty
    archives directory, and runs the update, both installs, `dpkg-dev python3-yaml` and `source`.
  - The route line is written before the first real install. After it there is no fallback: `set -e` fails the job.
  - A failed proof removes the mirror before the network route runs.
  - The download-only proof changes no dpkg state (`--download-only` with `file:` sources; the only runner hooks are
    `update`'s Post-Invoke scripts, as before).
- **The fill:** every index is checked against its pinned InRelease, and every pool file is placed by a sha256 from a
  checked index (`build`, `:578-623`). A file planted in the archives or source directory would have to be genuine.
  The upload comes only after the proof, `complete`, `same-policy` and the negative proof.
- **The pins are right:** I fetched the three InRelease files again today. All three sha256s equal
  `toolchain.json`'s, none has `Valid-Until`, and each names the uncompressed form of every index the mirror carries
  (4 `Packages`, 1 `Sources`).

### 2. Tokens and rights

- **The fetch step:** it makes `gh api --method GET` calls only, to three endpoints: list by name, the run record,
  and the zip. It writes files and hashes them. `test_ci_api_permissions` pins the three callers and the one reference
  to the wrapper.
- **The redirect:** the token does not leave GitHub's API on the zip's redirect.
  - gh adds the token in a RoundTripper that skips a redirect to another host: cli/cli `api/http_client.go`
    `addAuthHeaderRoundTripper`, since PR 7692 of July 2023, so every 2026 runner image has it.
  - Go's client also strips `Authorization` on a cross-domain redirect.
  - And `GH_TOKEN` resolves only for GitHub hosts.
  - The repo already downloads artifact zips this way (`os/ci/rehearsal_guard.py:566`).
- **Permissions:** no job gained one. I compared every job's `permissions:` at base and head. Only the new job is new,
  with `contents: read, actions: read`. `tool-mirror.yml` has the same.
- **Release jobs:** their tokens (`packages: write`, `id-token: write`) meet one new thing, the fetch step: our code
  plus gh, GET only. The install step has no token in its env (but see N9).
- **Decision 5's filter:**
  - It drops an artifact when it is expired (flag or date), when its run is another repository's (both the
    artifact's `workflow_run` ids and the run record's), when the run's `path` is not `os-image.yml`/`tool-mirror.yml`,
    when the event is not `workflow_dispatch`/`schedule`, when the size is zero or over the cap, or when the digest
    does not match.
  - It sorts by itself, pages, and tries up to three candidates.
  - I checked the live run record of 46426930440: `path` is `.github/workflows/os-image.yml`, the event is
    `workflow_dispatch`, and both repository ids equal the repository's.

### 3. Honest evidence

- **The route line:** `route=mirror …` or `route=network reason=…`, written once, before the first real install. Its
  artifact fields come from the API.
- **A failed lookup:** it is `status=error`, which reads "the artifact lookup failed: …", never "no artifact". A
  fetch step killed by its timeout leaves no outcome, which reads "the fetch step left no outcome".
- **The two routes can't mix:** on the mirror route the sources hold only `file:` lines; on the network route the
  mirror is gone and the archives directory is empty.
- **Two weak spots:** S1 (a crash reads as "could not be opened", which is honest but vague) and N6 (inherited files in
  the switch job).

### 4. Release jobs

- **Install sites:** all seven are unchanged; the fetch step sits right before each. It has `continue-on-error: true`
  and `timeout-minutes: 5`, outside the install step's reviewed limits (20, 40, 45, and 20/40 in the rehearsal).
- **The three release jobs:** they stay step for step equal (`test_release28` passes).
- **Time:**
  - On the mirror route: the open, about two file-mirror updates and the proof. It should take well under the limits.
  - With no artifact: the network route as before, with fewer index files.
  - On a fallback: the proof's minute or two on top of the network install.
- **The check build:** it excludes `toolchain-cache` (`:191`), and the hosted run 46426930440 started only the fill
  job.
- **The fill's queue:** its own group is sound, but see S2.
- **Nothing else depends on the old apt layout:** no other script reads `.work/apt`, `/var/cache/apt/archives` or the
  toolchain evidence files. The only apt users in `os/ci` are `install-tools.sh` and `firmware_contract.py`'s
  `dpkg-query`. `firmware_contract.py`'s `source_origin` text stays true.
- **The behaviour change:** `--error-on=any` makes a transient index failure fatal on the network route. That was
  adopted (S1 of the brief review), and the mirror is the answer to it.

### 5. apt behaviour (apt 2.7.14 source, Debian's mirror at that tag)

| Claim | Finding |
|---|---|
| `--error-on=any` | `update.cc:49-62, 84-90, 111-116`: only items with `StatTransientNetworkError` become errors. Warnings, such as "unsandboxed as root" (`acquire.cc:666`), and notices (`:684`) do not fail `update`, and `Run` fails only on a pending error (`:802-805`). Right. |
| uncompressed-only `file:` mirror | `acquire-item.cc:3149-3184, 3215-3241`: missing compressed variants fall through `CommonFailed` to the next one, and the `file` method returns the uncompressed alternative. Each InRelease names every uncompressed index (checked). Right by source. |
| `target=`, `by-hash=`, `check-valid-until=`, `signed-by=` | `sourcelist.cc:115, 126, 118, 124`. Per-target config can override by-hash (`debmetaindex.cc:243`); harmless here. |
| `--print-uris` | `private-install.cc:344-349`: `'URI' destfile size hash`, without the lock (`private-cachefile.h:31-37`). The URI-decoding in `used_paths` covers both quoted and unquoted forms. |
| `Acquire::Source-Symlinks=false` | `acquire-item.cc:3966`: copies instead of linking, so removing the mirror is safe. |
| lists naming | The network form matches older logs (`snapshot.ubuntu.com_ubuntu_20261021T000000Z_dists_noble_InRelease`). The `file:` form follows from `URItoFileName`; the code matches on the `_dists_<suite>_…` suffix only. |
| policy normalisation | Inferred line format; `same-policy` in the fill shows it. |

**Only a runner shows these:**
- that apt's lists copy of InRelease is byte for byte the served file;
- the real `indextargets` output;
- the `apt-cache policy` lines that `same-policy` compares;
- that the fill's proof reads exactly the learned pool (`complete`);
- the negative proof's stages;
- the upload's zip layout;
- a job token reading another branch's artifact.

### 6. Tests

- **Run here, all OK:**
  - `test_toolchain_mirror`: 36 tests;
  - `test_release27`: 41;
  - `test_release28`: 94;
  - `test_ci_api_permissions`: 4.

  Each module ran on its own with `ARESOS_MODEL_SCOPE=slice` and without `REHEARSAL_PACKAGE`. The tree stayed clean.
- **They pin what matters:**
  - the readers, the manifest, the pins (including the lists that hold only `Release`), the artifact choice and its
    error outcome;
  - the route rule and M1, with stand-ins for apt;
  - the fill's order and its upload gate;
  - every install site fetching first, with exactly the reviewed step;
  - the token holders, the new mode's gate and the GET inventory.
- **Gaps:**
  - S1's two inputs and the sparse member;
  - the combined dispatches of S2;
  - a test that the fetch step's outcome survives one failed download (N3, if changed).
- **The rebind row is correct.** Every sha256 in `os/manifest/ci/16/pending-rebind.json` equals the file at
  6146e270, on disk and in git.
  - Replaying `rebind.changed()` on a scratch copy of 6146e270 gives exactly the 9 listed rows.
  - The only bound files this package touches are `os-image.yml` and `test_ci_api_permissions.py`.
  - The fix round must run `rebind.py pending` again after its last change to either.

## Verified versus inferred

**Verified here:**
- **The code:** every changed line of `os/ci`, both workflows and the four test modules. The four modules ran green.
- **The S1 crashes:** probed in the scratchpad.
- **Permissions:** compared across all jobs at base and head.
- **The rebind row:** recomputed, and the pending list replayed.
- **The pins:** fetched from snapshot.ubuntu.com today and hashed.
- **apt 2.7.14 behaviour:** read from its source at the cited lines.
- **gh's redirect handling:** read from cli/cli's source and the history of that file.
- **The fill's run record and gate:** read from the API for 46426930440. Only the fill job ran, and the record has
  the fields decision 5 needs.
- **No mirror artifact exists yet:** the API lists 0 artifacts named
  `toolchain-mirror-v1-a6b1d2aa456ec2bb65930b3d60dd42a3b1181731d6f25e705b8f96c98b7a6d4a`.

**Inferred or not verified:**
- **Everything the hosted runs show** (the list under check 5). Both runs were still in progress, and their logs are
  served only once they end.
- **Runner versions:** that the runner's gh is newer than mid-2023, which is near certain for a 2026 image.
- **The job timeout:** that `always()` steps may not run after a job-level timeout (N4).
- **The checks run:** that `test_toolchain_mirror` behaves on a runner as on the laptop. The checks run shows it.

## Re-check of the fix round (`c5a7b1ff..18e6f133`)

Same reviewer, same rules, 2026-11-30 at about 15:35 CET. I read every changed line in `os/ci`, both workflows,
the tests and the rebind row.

### Verdict: SAFE (the fixes), no must-fix

**The final-head runs hadn't finished when I wrote this:** checks 46439115002 and fill 46439147359 were both in
progress. The merge gate is unchanged: those two runs, then `check_build=build` taking the mirror route.

**What earlier runs show:**
- **Checks run 46426847124 (bffb51cb):** green, 2825 tests OK, `test_toolchain_mirror` included.
- **First fill 46426930440:**
  - Its network install passed on a real runner: the pins on apt's lists, the index-target check, the candidate check
    and `--error-on=any`. That was before `arch=amd64`.
  - Its mirror proof then failed at `update`, and the mirror upload step was skipped. It failed closed, as designed.

### A correction to my check 5

I called the uncompressed-only `file:` mirror "right by source". That was wrong.
- apt asks for `Packages.xz`, and the `file` method answers with the uncompressed file as its alternative.
- apt then compares that file with the `.xz` hash and reports "Hash Sum mismatch". The first fill's log shows exactly
  this.
- The compression fallback I relied on only runs when a file is missing, not when the alternative is served.

### Each fix

- **S1 (e51d4e27):**
  - Any `Exception` from the readers, the manifest or the pins now refuses that candidate. It removes the attempt
    and tries the next one. `KeyboardInterrupt` and `SystemExit` still stop the step.
  - The reason names the error type. Both of my inputs are now tests (`LZMAError`, `RecursionError`), with a good
    candidate behind them.
  - Done, no new harm.
- **N8 (2aa5a017), `arch=amd64` on every line, both routes:**
  - In apt 2.7.14 the option yields `{amd64, implicit:all}` (`debmetaindex.cc` `parsePlusMinusArchOptions`).
  - The Sources key has no architecture variable, so a `deb-src` line still makes exactly one Sources target
    (`GetIndexTargetsFor`). The index-target check still sees `Packages Sources`.
  - Done. The final-head fill is its first runner test.
- **N6 (056074ff):**
  - `install_tools` first removes `evidence/toolchain-mirror-*` and `toolchain-route.txt`.
  - In the fill nothing of its own is lost: step 1 only copies mirror evidence on its exit path, and the fill writes
    its mirror evidence after the network install.
  - Done.
- **N3 (5a9607b4):**
  - A failed later download keeps the candidates already downloaded, stops there, and records `incomplete`. A failed
    first download is still `status=error`.
  - If every downloaded candidate is refused, the route line says the set was incomplete.
  - Done, honest.
- **S2, N4, N9 (fa17478c):**
  - The four gates exclude `toolchain-cache`. A test runs every other input with `check_build=toolchain-cache` and
    expects only the fill.
  - The step limit is 270, and the comment says 90 days.
  - Done.
- **The rebind row (593d6caf):**
  - Replaying `rebind.changed()` on a scratch copy of 18e6f133 gives exactly the 9 listed rows, and each sha256
    equals the file at 18e6f133.
  - 60efa6ad and 18e6f133 touch no bound file.

### The compressed indexes (60efa6ad)

**How a `.xz` enters the mirror (fill only):**
1. `compressed_indexes` reads the network route's lists and checks the three pins. It takes each index's `.xz`
   sha256 from the pinned InRelease, and refuses if one isn't named.
2. `apt-helper download-file URI DEST SHA256:<that hash>` downloads it. In apt 2.7.14 (`cmdline/apt-helper.cc`
   `DoDownloadFile`), the third argument becomes the expected hash of a checked `pkgAcqFile`. A mismatch keeps no file
   and fails the call.
3. `build` hashes each `.xz` again after copying it into the mirror, against the pinned InRelease. It refuses a
   missing file or a symlink.
4. The uncompressed lists that place the pool files are still checked against InRelease first.

So every `.xz` is checked twice before it enters the mirror.

**Consumers:**
- **Mirror route:** apt checks the `.xz` against its own InRelease hash before decompressing it
  (`pkgAcqIndex::GetMetaKey`, `acquire-item.cc:553-558`). The first fill's log shows that check. apt then checks the
  uncompressed result as well, so nothing unchecked is decompressed or used. The strict reader, the manifest and the
  pins come first, as before.
- **Network route:** unchanged; it never uses the `.xz` path.

**The negative proof:** `packages-byte` now flips a byte of the largest `Packages.xz`, which apt refuses at
`update`.

**`FORMAT` 2:** the new name; no format-1 artifact exists (I checked the API: 0 artifacts with the format-1 name).

**The `indexes` mode can't be reached from a release job:**
- Release jobs run `bash os/ci/install-tools.sh` with no arguments, and only `indexes/3` reaches the mode
  (`install-tools.sh:271`). No environment variable selects it.
- Its only caller is `toolchain-fill.sh:75`, after the `renew` exit, so only the fill job reaches it.
- Even if it were reached, it only downloads hash-checked files into a new directory.

### Notes on the fix round (low harm)

- **R1. The patience restarts in each process.** `indexes` runs in a new `install-tools.sh` process, so its
  240-minute `ARESOS_APT_PATIENCE` deadline starts again after the network install's.
  - The step limit (270) remains the real bound, and the evidence upload still fits in the job's 300.
  - "The patience ends inside the step limit" holds per process, not in total.
  - If wanted: pass one absolute deadline down to both processes.
- **R2. The fill now downloads the indexes twice.** It fetches about 15 more files, roughly 25 MB, after the install
  (the lists keep only the uncompressed form). At 44 kB/s that is about 10 minutes.
- **R3. Still open from review 1:** N1 (extra inert files ride along through a renewal) and N7 (don't dispatch the
  fill on a release branch with a titled ledger).

### Tests at 18e6f133

All OK:
- `test_toolchain_mirror`: 43 tests;
- `test_release27`: 41;
- `test_release28`: 94;
- `test_ci_api_permissions`: 4.

I ran each module on its own with `ARESOS_MODEL_SCOPE=slice` and without `REHEARSAL_PACKAGE`. The tree stayed clean
apart from this file.

## Re-check 2: the proof's own auto/manual marks (`eceac2f8..15b536f4`)

Same reviewer, 2026-11-30 at about 16:35 CET.

### Verdict: SAFE, no must-fix

**The three runs on 15b536f4 hadn't started when I wrote this:** build 46451467212, fill re-proof 46451511932 and
checks 46451545007 were all queued or pending.

The fill re-proof is the fix's real test: a fresh runner, no network install first, and the v2 mirror. That mirror
is artifact 15393207203, 116 MB, uploaded by fill 46439147359 on 18e6f133, which succeeded and expires 2027-02-28.

### The cause is right, with one detail corrected

**The failing call:** build 46449878020's own `toolchain-mirror-proof.txt` shows it.
- The first sudo `--download-only` finished ("Download complete and in download only mode").
- The next failure is `E: Could not create temporary file for /var/lib/apt/extended_states - mkstemp (13: Permission
  denied)`. That is a non-root `apt-get install --print-uris` call.

**Why apt writes there** (apt 2.7.14, `apt-private/private-install.cc`):
- A requested package that is already installed and marked automatic becomes manual (`:1105-1114`).
- The state file is then written at once when nothing is installed or removed, unless it is a simulation
  (`:801-805`). `--print-uris` is not a simulation.

**Which call does it:** in the proof, that is the `dpkg-dev python3-yaml` call. Both are usually preinstalled, so
nothing is installed, and on the runner image at least one of them is marked automatic.

**Why the fill's proof passed:** its network install had already made them manual. So the lead's reading holds.

**The correction:** the mark change skips `--download-only` and `--reinstall` (`:1107-1109`). So the sudo proof calls
never wrote the runner's file, before or after this fix. The only attempt was the non-root one, and it failed loudly.
The new comment in `prove()` ("also … --download-only") overstates this. That is harmless.

### The real install path is unchanged

- The new option is added inside `prove()`, which always runs as its own process: `bash "$0" prove …` from
  `install_tools`, `toolchain-fill.sh`, and the negative proof's subprocess.
- The real install's options come from a later `prepare`, which sets `options=(…)` afresh.
- So the real install still records its marks in `/var/lib/apt/extended_states`, as before.
- The copy starts as the runner's own file, so the proof resolves with the same marks. Marks don't change
  candidates anyway.

### No other proof call writes runner state

- **`apt-get indextargets` and `apt-cache policy`:** they read the lists. The only cache they may write is
  `Dir::Cache`, which is the proof's own.
- **`apt-get source --print-uris` and `--download-only`:** they touch no marks, take no dpkg lock, and write only into
  the proof's `source/` directory and `Dir::Cache`.
- **sudo `install --download-only`:** it changes no marks (source above). It stops before dpkg, so it writes no history
  or term logs, and its archives are the proof's own.
- **sudo `update`:** it writes the proof's lists and cache. As every `apt-get update` already did before this package,
  it also runs the runner image's own `Post-Invoke-Success` hooks (update stamps, cnf and appstream refresh of the
  system lists). These are benign, and they have nothing to do with apt marks or dpkg.

### Tests and binding

- **Tests:** `test_toolchain_mirror` passes, 43 tests.
- **The stand-in:** it now refuses a mirror proof's `install` (`--print-uris` or `--download-only`) unless the option
  points into the work tree. That is stricter than real apt, which is fine.
- **Optional:** a stand-in check that the *real* install carries no proof `extended_states` would pin the previous
  point. Today it holds by structure: separate processes, and `prepare` resetting the options.
- **Binding:** `os/ci/install-tools.sh` and `os/tests/test_toolchain_mirror.py` are not in the active bound tables at
  15b536f4. A replay of `rebind.changed()` there still gives exactly the 9 pending rows, so no rebind is needed.
