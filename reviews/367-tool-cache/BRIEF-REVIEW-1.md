# 367 brief and design review 1

Fresh read-only review of `briefs/367-tool-cache.md` together with `reviews/367-tool-cache/DESIGN.md`, at c3f33f44, before any
code. Claude Opus, 2026-11-30, for the OS lead. I wrote neither document.

## Verdict: READY to build, with one must-fix taken into the build

The design is sound. Its lead finding is correct: I checked it against the pinned action's code and GitHub's own docs.
Its artifact route (option A) is the better of the three. Its trust model holds on both routes: I found no path for a
byte to reach the runner that the keyring, the hash chain and the InRelease pins have not checked, apart from host
inputs that exist today. The three InRelease pins match the served bytes, and I verified their Ubuntu signatures (see
"Verified").

- **One must-fix (M1):** a rule change in the fallback, not a redesign. As written, the evidence can say
  `route=network` after the mirror route has already installed packages.
- **Six should-fixes (S1 to S6):** the most important is S1. Without it, the fill's "repeat until it succeeds" cannot
  tell when an `apt-get update` came back incomplete, so the fill would not work against a server that returns 503s.
- **One call for the lead:** are 90-day public artifacts publishing? See "Publishing".

If the builder takes M1 as written below, the note needs no second review. The first fill's upload should wait for the
lead's publishing call. The build itself does not need to wait.

## Must-fix

### M1. A fallback after the mirror route has changed dpkg state makes `route=network` claim an install the mirror partly served

**Where:** DESIGN.md §4 (lines 84–90), "runs **the whole sequence on the network route**". **The gap:** each route is
its own process with its own apt state, but they share dpkg.

The failure case:
- The mirror route's first `apt-get install` succeeds: dpkg installs the dependencies and the pinned packages from the
  mirror.
- A later call fails. The realistic case is runner drift, which the design itself expects (§3). The
  `dpkg-dev python3-yaml` call, or a dependency a newer image no longer ships, is missing from a stage-1 mirror.
- The network route then reruns everything. Its first install is a no-op, because the packages are already installed
  at the pinned versions. Its `--reinstall` fetches only the 11 pinned packages.
- The evidence says `route=network reason=mirror failed at …`. The dependencies, about 89 packages in run 46340818078,
  came from the mirror.

The bytes are the same, because both routes hang off the same pinned InRelease. The harm is therefore low. But the
brief's bar names this exactly ("make a route lie in its evidence"), and so does question 3.

Files that only the mirror attempt writes would also stay in `evidence/` beside the network route's files. These are the
manifest and the InRelease hashes as found.

**Fix (my preference first):**
- (a) **Fall back only before the first dpkg change.**
  - Before any real install, the consumer's mirror route runs the fill's own proof (§2 step 4): `update`, both installs,
    the `dpkg-dev python3-yaml` call and `source`, each `--download-only`. With `file:` sources these only hash the files
    in place, which takes seconds.
  - If any of these fails, the job falls back to the network route, and nothing has been installed yet.
  - Once the proof passes, the real calls read the same verified files. A failure after the first dpkg call then fails
    the job: the network would serve the same bytes, so retrying there proves nothing.
  - This makes the consumer's check and the fill's proof one piece of code.
- (b) Alternatively: a third route value, for example `route=mirror-then-network`. It lists the packages that dpkg
  installed during the mirror attempt (a dpkg status diff) and moves the attempt's evidence into its own folder.

Either way, add a unit test with a fake apt: the mirror route fails after a dpkg change, and the route line must not
read plain `network`.

## Should-fix

### S1. Make an incomplete `apt-get update` fail, on both routes, and give the fill real patience settings

What apt does (verified in apt 2.7.14, noble's apt):
- `apt-get update` only warns about transient fetch failures and **exits 0**, unless
  `APT::Update::Error-Mode=any` (`--error-on=any`) is set ([update.cc:54, 137](https://salsa.debian.org/apt-team/apt/-/blob/2.7.14/apt-pkg/update.cc)).
- Any index that fails after all its compression types aborts its whole suite's transaction
  ([acquire-item.cc:3214–3238](https://salsa.debian.org/apt-team/apt/-/blob/2.7.14/apt-pkg/acquire-item.cc)).
  A suite can therefore be missing entirely after an update that "succeeded".

What the logs show:
- In run 46401042924 the two universe `Packages` failures are `W:` lines, followed by "W: Some index files failed to
  download. They have been ignored".
- The job exited 100 only because of the `E:` lines for `cnf/Commands-amd64`.
- Part A removes CNF, so after this package a transient failure alone passes `update`.

What then goes wrong:
- **The network route:** the pinned-candidate check catches a missing suite only if no other pocket holds the pinned
  version. A missing `noble-updates` with every pinned version also in `noble-security` would pass. Dependencies that
  only `-updates` holds would then quietly resolve to older versions. That breaks trust model point 3.
- **The fill:** §2 step 2 "repeats each apt call until it succeeds", but cannot see an incomplete update. That is
  exactly the failure a server returning 503s produces.

Fix: pass `--error-on=any` to every `update` (or check after `update` that every expected `Packages`/`Sources` target is
in the lists dir), on both routes and in the fill.

Also for the fill: set long timeouts and many retries explicitly on the command line.
- The runner image writes `/etc/apt/apt.conf.d/zz-retries` with `Acquire::Retries "1"` and `Acquire::https::Timeout
  "15"` on x64 ([runner-images configure-apt.sh](https://github.com/actions/runner-images/blob/main/images/ubuntu/scripts/build/configure-apt.sh),
  since 2026-09-15; the image in both runs is 20261122.23.1).
- The design measured 14–45 s per index file from this server, so a 15 s timeout would keep failing.
- `-o` overrides the file. Check builds today get the 15 s timeout because they set no `ARESOS_APT_TIMEOUT`. That is
  not this package's scope, but it is worth knowing.

### S2. Give each route and each proof its own empty archives directory

apt 2.7.14 takes a `.deb` that already sits in `Dir::Cache::Archives` **by name and size, without hashing it**
([acquire-item.cc:3494–3507](https://salsa.debian.org/apt-team/apt/-/blob/2.7.14/apt-pkg/acquire-item.cc)). The design
relies on this for the mirror (§1), but not for its own proofs.
- **The fill:** after the network install, `/var/cache/apt/archives` holds every learned `.deb`.
  - If the proof (§2 step 4) and negative cases 2 and 3 (§9) use that directory, apt takes those files and never reads
    the mirror. The proof proves nothing about the mirror.
  - Cases 2 and 3 would then "accept" and fail the fill, hours in.
  - Use a fresh `-o Dir::Cache::Archives=…/` (and a separate `Dir::Cache` for `pkgcache.bin`/`srcpkgcache.bin`) for
    each proof and each damaged copy.
- **The learning pass:** use its own empty archives directory with `-o APT::Keep-Downloaded-Packages=true`, so that no
  runner setting can empty the directory the fill learns from.
- **Consumers, both routes (gap that exists today):** a runner-supplied `.deb` of the right name and size in
  `/var/cache/apt/archives` is installed unhashed. A per-route empty archives directory closes this with one option. It
  also makes the design's "apt checks every hash" true on both routes.

### S3. Stage 2 cannot upload under the same name in the same run

Pinned `actions/upload-artifact@ea165f8d…` is v4.6.2. Its `overwrite` input defaults to `false`: "the action will fail
if an artifact for the given name already exists". With `overwrite: true`, stage 1 is deleted before stage 2 lands.
DESIGN.md §3 has stage 2 "uploaded under the same name" in the same job.

Fix: give the closure its own name (consumers prefer it and fall back to stage 1), or defer stage 2 (see "Scope").

### S4. Pin the fetch step's behaviour in tests

DESIGN.md §5 describes the fetch step well. Tests should hold it to that:
- **It never fails the job:** `continue-on-error: true` and its own `timeout-minutes`, so a hung download can't eat the
  install step's budget.
- **Token and calls:** it is the only new `GH_TOKEN` step in each of the seven jobs, and it makes GET calls only, to two
  endpoints: list artifacts by name, and `…/artifacts/{id}/zip`.
- **Filtering:**
  - it drops `expired` artifacts and those with `workflow_run.head_repository_id != workflow_run.repository_id`;
  - it sorts by `created_at` itself rather than trusting the API's order;
  - it pages through the results.
- **Its outcome goes to a file** that the install step reads: found, none, or fetch error with the message. A failed
  API call must not become `reason=no artifact with this name`.
- **Download:** use `gh api …/zip > file`, never `gh run download`, which unzips.
- **Optional:** check the zip against the API's `digest`, as `os/ci/rehearsal_guard.py:566-567` already does.

### S5. Keep the new mode out of `check-build`, and change the token rule and its test together

- **Job gate:** `check-build`'s `if:` is `inputs.check_build != ''` (`.github/workflows/os-image.yml:189`). As written,
  dispatching `toolchain-cache` also starts a check build. That check build installs from the snapshot, then stops in
  `check-build.sh`'s `*)` branch. Exclude the mode there, and add `toolchain-cache` to
  `test_release28.WorkflowGateTest.test_each_input_runs_only_its_job_and_only_on_the_package_42_branch`, which today
  tries only `resolve`.
- **Token rule:** `os-image.yml:194-198` ("only that step gets the token") and `os/tests/test_release28.py:1749`
  (no `GH_TOKEN` after `steps[1]` in `check-build`) state the same rule. The design changes it, so change both in the
  same commit and name the one allowed step.

### S6. Run the pure-Python checks locally, not only in the hosted negative proof

Make these laptop unit tests:
- **The strict tar reader:** `../x`, an absolute path, a symlink, a hard link, an oversize member, a duplicate member, a
  file outside `manifest.json`/`dists/`/`pool/`, too many members.
- **The zip member read:** reading only the expected member, with a size cap.
- **The pin check:**
  - wrong bytes;
  - a missing `dists/<suite>/InRelease`;
  - a lists dir holding `_Release`/`_Release.gpg` but no `_InRelease`. Pins cover InRelease only, so that state must
    fail closed.
- **The artifact selection** from fixture JSON (S4).

The hosted negative proof then shows apt's side only.

## Notes (low harm; known limits or small improvements)

- **N1. `by-hash=no` is accepted, though not needed.** In 2.7.14 apt keeps the canonical path as the last alternative
  after the by-hash URI ([acquire-item.cc:440–490](https://salsa.debian.org/apt-team/apt/-/blob/2.7.14/apt-pkg/acquire-item.cc)).
  It does no harm and saves a lookup per file.
- **N2. A misspelled source option would go unnoticed.** sources.list(5): "Unsupported options are silently ignored".
  After `update`, assert that `apt-get indextargets` reports only `Created-By: Packages` and `Sources`.
- **N3. Source files stay symlinks into the mirror.** On the mirror route, `apt-get source` leaves symlinks into the mirror
  (`Acquire::Source-Symlinks` defaults to true, `pkgAcqFile::Done` at acquire-item.cc:3966). Keep the mirror until
  `firmware_contract.py` has run, or set `Source-Symlinks=false`. After that, remove the mirror and the zip: the image
  job measures disk right after the install (`os-image.yml:334`).
- **N4. Tamper reasons should be warnings.** Report a manifest mismatch, a pin mismatch, or apt refusing a hash or
  signature as `::warning::`, set apart from "no artifact". A decoy or a damaged copy should show on the run page, not
  only in a notice line.
- **N5. A decoy can still deny the mirror route.** Taking only the newest artifact lets any same-repo run do it (the
  design's known limit, accepted). A cheap improvement: try the two or three newest non-fork candidates in turn.
- **N6. The fill holds the branch's queue.** The fill shares the `os-image-{ref}` concurrency group. With
  `cancel-in-progress: false`, GitHub keeps one pending run per group and cancels the earlier pending one. A group of
  its own, as `bench` has (`os-image.yml:62`), keeps a five-hour fill out of the queue.
- **N7. Phased updates come from the runner image.** Resolution relies on the image's `99-phased-updates`
  (`APT::Get::Always-Include-Phased-Updates "true"`, same runner-images script). The design keeps the runner's
  `apt.conf.d`, which I agree with, because dropping it would bring machine-id phasing back. Still, set this one on the
  command line so a later image can't change it.
- **N8. Don't name the fetch step "Install pinned…".** `test_release27.py:344` finds the install step with
  `startswith('Install pinned')`.
- **N9. Two touched files are bound.** `os/tests/test_ci_api_permissions.py` is bound in the active tables, besides
  `.github/workflows/os-image.yml` (checked with `checkout_sources.active_tables`). The brief names only the workflow.
  `rebind.py pending` records both, provided it runs after the last change. Nothing under `os/owner-tools/`,
  `os/release/` or `docs/` may wait; the design touches none of them.

## Answers to the six questions

### 1. The lead finding (cache restore is unsafe in a consumer)

**True at the pinned commit, and the conclusion is sound.**
- **The unpack:** `actions/cache` at `0057852b` (tag v4.3.0; `restore/` and `save/` both exist there). In its bundle
  `dist/restore-only/index.js:2710-2713`, extraction runs
  `tar -xf <archive> -P -C $GITHUB_WORKSPACE`, with no member list. GNU tar's manual (6.10.2) says `-P` permits names
  with `..` "or that escape the extraction directory". `path:` is used only to build the archive and its version hash.
  GitHub's dependency-caching docs now say it plainly: "Extracted caches may modify files that are subsequently
  executed … avoid restoring it into a run that has write access to secrets or elevated permissions."
- **Who can write `main`'s scope:** by default, any job of a run on `main` started by `push`, `workflow_dispatch`,
  `schedule` (and a few others), and any third-party code inside it. In this repo that means:
  - `mod.yml` on push, running Gradle plugins. The cache list shows its `refs/heads/main` entries.
  - `control-chrome.yml` and `control-chrome-qualification.yml`, on push and on a schedule.
  - Any dispatch on `main`.
- **Who can write a branch's scope:** runs on that branch, which means anyone with push access.
- **Who cannot:** fork pull requests write only `refs/pull/N/merge`, which other branches never read. No workflow here
  uses `pull_request_target`, `issue_comment` or `workflow_run`.
- **Restore order:** the run's own branch first, then the default branch (docs). Entries can't be changed once written,
  so the first writer of an absent key wins.
- **Writing needs no token permission.** It uses the runtime token. A JavaScript action holds that token directly. That
  a plain `run:` step can also obtain it is public research, which I did not try.
- **`cache-mode` doesn't change the conclusion.** GitHub now documents a `cache-mode` job key, but it limits writes per
  job, not per key. `mod.yml` needs write access on `main`, so a compromised Gradle plugin could still plant our key.
- **The escalation:** that path gives code that runs in an unprivileged `main` job code execution in a release job
  (`packages: write`, `id-token: write`). It is a must-fix by the brief's own bar, and "no consumer restores a cache"
  is the right decision.

### 2. The artifact route

- **Who can upload a same-named artifact:**
  - any run in this repository, from any workflow, branch or step, through its runtime token;
  - fork pull request runs too. This repo's fork policy is `first_time_contributors` (read from the API), so a fork
    author who has been approved once runs workflows from their own fork's copy.
  - The design's fork filter (`head_repository_id`) is needed and sufficient for forks. Same-repo decoys remain, as the
    design says.
- **Is newest-by-name safe?** Yes, for integrity.
  - What a decoy can't do:
    - it can only write files under a new directory, through the strict reader;
    - the pins require the exact three InRelease files;
    - apt accepts only index and pool bytes that hash-chain to them;
    - apt never reads anything else in `dists/` or `pool/`.
  - What it can do: deny the mirror route (N5).
- **The token handling is sound.**
  - The token-holding step only GETs and writes bytes to a file. The step that parses the bytes holds no token.
  - `gh` is the runner's own and already holds this token in the guard steps.
  - GitHub's zip endpoint answers with a redirect to blob storage. I expect `gh`'s Go client not to send the
    Authorization header across hosts (standard Go behaviour; not tested).
- **No job's rights widen.** All seven jobs already have `actions: read` (`os-image.yml:202, 301, 464, 581, 699, 808,
  875`). Reading another run's artifact zip with the job token is already done in CI (`rehearsal_guard.py:565-567`).
  What does grow is how many steps see the token: one more per job. That is a rule change for `check-build` (S5).
- **Publishing:** see the next section.
- **B and C are worse:**
  - B still runs `tar -P` on a runner that holds the runtime token. A poisoned entry gets code execution there and can
    upload any artifact name into the same run, for example the `os-image-evidence` that the `switch` job downloads by
    name. B also adds `needs:` and `always()` to seven bound jobs, needs fills on `main` and a weekly touch, and its
    hand-off artifact is just as public.
  - C is the strongest: content-addressed, no expiry, no token. But it is plainly publishing, it needs `contents:
    write` or a manual upload, and it needs a pin committed after every fill.
  - A is right for this package.

### 3. The trust model on both routes

I traced every byte that reaches the runner:
- **The zip and the tar:** data only; nothing executes them.
- **`manifest.json`:** parsed by our Python; its trust role is completeness only.
- **InRelease:** pinned before apt reads it on the mirror route, and after `update` on both routes. apt verifies its
  signature and copies the downloaded file verbatim into the lists dir (`TransactionStageCopy`, acquire-item.cc:1963).
- **Indexes:** checked by apt against InRelease, uncompressed form included.
- **`.deb` files and source files:** hashed by apt's `file` method, then used in place.

Gaps:
- **One gap, and it exists today:** archives taken by size (S2). It is a host input, and one option closes it.
- **Can the fallback hide a failed check?** Not as designed (separate processes, separate apt state). It can be quiet
  about it, though (N4).
- **Can the evidence claim a route that didn't serve the install?** Yes, in the partial-install case (M1). A smaller
  misstatement: a failed fetch reads as "no artifact" (S4).

### 4. apt behaviours (apt 2.7.14 source, noble's version)

| Claim in the design | Finding |
|---|---|
| `target=` in one-line sources | **Right.** One-line `target` maps to Targets (`sourcelist.cc:115`), parsed as target names (`debmetaindex.cc:1075`). Names are `Packages` and `Sources`. Unknown options are ignored silently (N2). |
| `by-hash=no` in one-line sources | **Right** (`sourcelist.cc:126`, `debmetaindex.cc:1398`), but optional (N1). |
| `file:` mirror with only uncompressed indexes | **Right by source.** apt keeps only the compression types InRelease names, with `uncompressed` included when listed (`acquire-item.cc:1672-1689`). It moves on after a failure (`CommonFailed`). All three pinned InRelease files list uncompressed `Packages` and `Sources` (checked). A runner shows the real request sequence. |
| `.deb` files in `/var/cache/apt/archives` taken by size | **Right** (`acquire-item.cc:3494-3507`). The design draws the right conclusion for the mirror, but not for its own proofs (S2). |
| An empty dpkg status for the closure | **Only a runner can show.** It affects stage 2 only. |
| `_apt` sandbox reading the workspace | **Right.** When `_apt` can't read a `file:`/`copy:` source, apt runs those methods as root, with a notice (`acquire.cc:617-686`). Today's runs already print "Download is performed unsandboxed as root" for the lists dir. |
| apt's lists copy of InRelease equals the served bytes | **Right by source** (verbatim stage copy). The fill's first network run confirms it. |
| `apt-helper cat-file` | **Exists** (`cmdline/apt-helper.cc:315`). |
| §2 step 2: apt "keeps what arrived", so repeating calls converges | **Partly wrong.** A failed index aborts its suite's transaction, and transient failures exit 0 (S1). Rely on per-file retries with long timeouts, and fail an incomplete update. |
| §7: no `Valid-Until` in the three InRelease files | **Right** (checked). |

### 5. Release jobs, R29 and R30

- **R29 is untouched.** Its jobs run from `pkg/331-release-29`'s own workflow file. Porting is the documented recut.
- **Jobs on `main`:** `release-27`, `release-28` and `release-28-dry-run` only run on their own historical branches.
  R30 will inherit `main`'s jobs.
- **What could break a release job:**
  - a fetch step that can fail (S4);
  - a post-update pin check that is wrong. I verified that the pins match the served bytes and Ubuntu's signature, and
    that apt keeps InRelease verbatim;
  - `deb-src` for `main` only. That is fine: `apt-get source edk2=…` is the only source lookup, and edk2 is in `main`.
- **Shape tests:**
  - `test_release28` requires `release-28` to equal `release-27` and the dry run to equal `release-28` minus the publish
    step. Add the fetch step identically to all three.
  - `test_ci_api_permissions` needs its shell endpoint list extended (bound: N9).
  - Update `test_release27.py:340-400`'s pins as the brief says.
- **Time:** the mirror route is fast. A fallback adds the mirror attempt (a minute or two at most) to the network
  route's ~15 minutes (run 46340818078). That fits check-build's 20 and the release steps' 40.
- **Rebind:** `os/manifest/ci/16/pending-rebind.json`'s rule allows workflow, harness and test files to wait for the next
  rehearsal. Nothing under `os/owner-tools/`, `os/release/` or `docs/` changes.

### 6. Scope

- **Tests missing from the brief's list:**
  - the artifact selection;
  - the strict reader;
  - the Release-only lists case;
  - the fetch step's never-fail and token rules;
  - the new job's gate;
  - the M1 route rule;
  - the update completeness of S1.

  See S4 to S6.
- **Hosted proof:** add one cheap diff. The mirror-route `build`'s `toolchain-installed.txt`, `toolchain-sha256.txt` and
  `firmware-contract.json` should match run 46340818078's. This shows trust model point 3 on the consumer side, not
  only inside the fill. A forced fallback on a runner is not needed; the unit tests cover it.
- **Over-built: the two-stage closure.**
  - It adds 1.5 to 4 hours at today's speed and roughly triples the artifact.
  - It rests on unverified apt behaviour (the empty status), and it collides with stage 1's name (S3).
  - A stage-1 mirror that drift breaks falls back to today's behaviour, and the weekly proof shows the drift.
  - I would ship stage 1 now and add the closure later as its own dispatch, if drift actually bites while the server is
    down. If it stays, it needs its own name.
- **Not over-built: the weekly re-upload.** Public-repo artifacts last 90 days at most (GitHub docs), so without renewal
  the mirror lapses and the next fill needs the snapshot again. The renewal is cheap, needs no snapshot, and doubles as
  the drift check. Keep its logic in the fill mode (§8 does), so the branch tests it.

## Publishing (for the lead's call)

My reasoning: this is **"making something public"**, so I would ask the owner. Not because the content is sensitive
(it is not), but for these reasons:

- **What A makes public:** a standing, name-addressed download of about 110 to 500 third-party binaries (Ubuntu
  packages, among them GPL software, plus the edk2 source), served from the owner's public repository. It is renewed
  indefinitely, and any signed-in GitHub user can download it (upload-artifact's own docs: anonymous users "will be
  prompted to first login").
- **The brief's own precedent:** its known limits call a copy "attached to the public repo" publishing that needs the
  owner's OK. Option A differs only in who made the copy, not in who can read it.
- **What argues the other way:**
  - Today's evidence artifacts are public in the same way, but they hold reports, not binaries.
  - The brief's original cache plan was not private either. GitHub's docs say anyone who can open a pull request can
    read the base branch's caches.
  - The bytes are unmodified and signed. The snapshot URL recorded in the manifest is where their sources live.

**Suggestion:** ask the owner one short question before the first fill uploads. If the lead judges a short-lived copy to
be the same class as today's evidence artifacts, a proof fill with `retention-days: 3` is a reasonable stopgap while the
answer is pending. The 90-day copy waits for the owner.

## Verified, and how

- **`actions/cache` `0057852b`:**
  - it is tag v4.3.0, and `restore/` and `save/` exist there;
  - `getTarArgs` passes `-P -C $GITHUB_WORKSPACE` on extract (bundle read with `gh api`);
  - GNU tar manual 6.10.2 describes `-P`.
- **GitHub docs (read today):**
  - cache scope and search order, the default write access for trusted triggers, `cache-mode`, and "Extracted caches
    may modify files…";
  - the artifact list API's `name` filter and its `workflow_run.repository_id` and `head_repository_id` fields;
  - the 1 to 90 day retention for public repositories.
- **Pinned actions:** `upload-artifact@ea165f8d` is v4.6.2, with `overwrite` defaulting to false. `download-artifact@d3f86a10`
  is v4.3.0.
- **This repository:**
  - it is public, with fork approval set to `first_time_contributors`;
  - the cache list shows `mod.yml` entries on `refs/heads/main`;
  - every workflow's triggers, read from the files: no `pull_request_target`, `issue_comment` or `workflow_run`;
  - all seven install jobs' `permissions:` (line numbers above);
  - which touched files are bound (`checkout_sources.active_tables`).
- **apt 2.7.14 source** (salsa tag 2.7.14): every apt claim in question 4 and in S1 and S2.
- **Runner image:** `configure-apt.sh` from actions/runner-images (`zz-retries`, phased updates, DEP-11 off) and its
  commit dates. Both runs used image 20261122.23.1.
- **Run logs:**
  - 46401042924: 8 failed index files (3 CNF, 3 Translation-en, 2 universe Packages). The `E:` lines are for CNF only;
    the others are `W:` lines followed by "ignored". Same image as the green run.
  - 46340818078: 51 index requests (3 InRelease, 12 each of Packages, Sources, Translation-en and CNF), no i386, the
    unsandboxed notice, 46.8 + 19.6 + 21.9 MB fetched.
- **The three InRelease pins:**
  - I fetched them from the laptop; all three sha256s equal the design's;
  - none has `Valid-Until`; all have `Acquire-By-Hash: yes`;
  - all three have a good signature from "Ubuntu Archive Automatic Signing Key (2018)" `F6EC B376 2474 EDA9 D21B 7022
    8719 20D1 991B C93C`. I fetched that key from keyserver.ubuntu.com by its well-known fingerprint into a throwaway
    GnuPG home; it was not the runner's keyring file;
  - each lists uncompressed `main/binary-amd64/Packages` and `main/source/Sources` with their hashes.

## Inferred or not verified

- The empty dpkg status (stage 2), and whether a runner's `CheckDropPrivs` notice appears for `file:` pool reads during
  `install`. By source it should; a runner shows it.
- That a plain `run:` step can obtain the runtime token. This is public research; I did not try it.
- That a job token can read an artifact from another branch's run. It is documented as repo-level, and the repo
  precedent is the same branch's run.
- That `gh`'s redirect handling does not send the token to the blob host. This is standard Go client behaviour; I did
  not test it.
- The closure's size, the artifact sizes, and the weekly workflow (not runnable from a branch).
