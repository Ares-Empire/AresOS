# 367c tool mirror closure

## Original implementation

- The fill saves the runner's dpkg status before installing anything and derives the minimal status by retaining the original bytes of stanzas marked Essential, required or important. The fill log records the counts. The download log and the two used-file lists show what the reduced status added.
- The closure pass reuses the real network install's pinned indexes and downloads both pinned-tool installs, the two extra packages and the pinned edk2 source in private apt state. The mirror keeps the union of the two binary archives and the source files from the original install. If an archive filename has conflicting SHA-256 digests, the fill records both and fails.
- A new mirror must account for its entire pool against the minimal status and pass against the saved runner status, which may use fewer files. The policy comparison still uses the runner status. The negative proofs use the minimal status. Existing artifacts need both positive proofs to be reused or renewed, and the fill records which proof failed and at what stage.
- Format 3 uses the same layout under a new artifact name. The daily workflow runs the shared proof, and its step name now reflects both statuses.

## Original snapshot size and time

I downloaded the proven format 2 artifact from run 46439147359 and used its snapshot metadata for sizing. I matched the three InRelease files against `toolchain.json`, then matched all 12 amd64 Packages indexes to their InRelease hashes and sizes in both compressed and uncompressed form. [Format 2 artifact](https://github.com/Ares-Empire/AresOS/actions/runs/46439147359/artifacts/15393207203)

- The conservative bound for reachable binary packages is **2,898,224,104 bytes** across 1,638 distinct archive hashes. Starting from the exact pins plus `dpkg-dev` and `python3-yaml`, I followed transitive Pre-Depends, Depends and Recommends and summed the Packages `Size` entries. The bound includes all alternatives, virtual providers and available dependency versions, including packages the base status can satisfy. The nine B321 package candidates total 8,345,302 bytes.
- A sizing estimate that chooses one snapshot version and one satisfiable alternative per dependency, treats the base packages as installed, and excludes recommendations for the two extra roots comes to **202,557,076 bytes** across 299 archives. This is a dependency walk using the snapshot metadata. The hosted solver will determine the actual set. [Ubuntu package dependency fields](https://manpages.ubuntu.com/manpages/noble/man5/deb-control.5.html)
- Adding that estimate to the previous fill's 66.38 MB of binary archives, two transfers of 21.87 MB for source, and about 28.66 MB each for the initial update and compressed index download gives **370 MB**. The projections below assume sustained throughput and exclude retries, proofs and upload.

| Sustained rate | Transfer time |
|---|---:|
| 20 kB/s | 308 min |
| 40 kB/s | 154 min |
| 60 kB/s | 103 min |

At 20 kB/s the estimate exceeds the 240-minute retry window, the 270-minute step limit and the 300-minute job limit. At 40–60 kB/s the estimated transfer fits. The 240-minute window needs at least 25.7 kB/s before retry delays. HTTP 503s can consume the margin. The configured limits remain 240, 270 and 300 minutes.

## Original verification

- `python3 -B -m unittest discover -s os/tests -p '<module>.py'` passed one module at a time. `test_toolchain_mirror` printed `Ran 51 tests`, `test_release27` printed `Ran 41 tests`, `test_release28` printed `Ran 94 tests`, and `test_ci_api_permissions` printed `Ran 4 tests`. Each ended with `OK`. These are the tracked test modules that reference the changed scripts or workflows.
- `bash -n os/ci/install-tools.sh` and `bash -n os/ci/toolchain-fill.sh` exited 0. Python AST parsing passed for the mirror module and its tests. PyYAML parsed `os-image.yml` and `tool-mirror.yml`. `git diff --check` passed.
- I reviewed the additions for personal names, home paths, addresses and secrets. I removed the sizing download. `find .work -type f -size +500M` found no files.

## Not verified

- Hosted apt resolution, the resulting archive size, fill and renewal timing, and a consumer restoring format 3 against a second runner image require hosted evidence. No game verification applies.

## JUDGMENT-CALL

The learning install, closure download and compressed index download share a single retry deadline. Giving each phase a fresh window would let late retries continue beyond the fill's advertised four-hour budget. Changing the budget later would use the existing workflow settings.

## Original plan gap

APT can pick a different dependency alternative when a runner has optional packages installed. If the real install adds an archive the minimal proof never reads, the exact-pool check rejects the union and the evidence names the unused path. The hosted proof will show whether the current pins and runner base produce that difference.

## Fix round

- The minimal status now keeps the transitive installed `Pre-Depends` and `Depends` of the base. It uses the first satisfiable alternative, checks versions and architecture qualifiers, and resolves virtual packages through `Provides`. When several installed packages can satisfy that alternative, it prefers a direct package match, then the first matching provider in the original status. It checks every dependency group again using the reduced bytes before the fill invokes apt. [Debian Policy control fields](https://www.debian.org/doc/debian-policy/ch-controlfields.html)
- The fill and scheduled renewal accept existing mirrors when both proofs pass and each reads only manifest pool files. A new mirror requires the union of both proofs' reads to equal its pool. The runner proof still supplies the policy comparison. The negative proof uses the minimal status.
- The closure learn step seeds its archives from the real install with hard links and falls back to copying. Build checks both archives against the pinned indexes and uses the real install's source. `toolchain-closure-added.txt` lists each additional archive and its size in bytes. `toolchain-fill.txt` records the total and names dropped stanzas found in apt's recursive hard dependency listing for the pinned packages, including candidate providers. [Ubuntu apt-cache manual](https://manpages.ubuntu.com/manpages/noble/man8/apt-cache.8.html)
- The patience loop retries fetch failures and timeouts. Any other apt error ends the attempt without a retry. The sourced installer now invokes its own script for the mirror proof.

### Revised size estimate

The original **202.56 MB** binary estimate covers the minimal-status download set. If it covers the real install's binaries too, seeding brings the estimated binary transfer to **202.56 MB** across both passes. One source transfer (**21.87 MB**) plus the initial update and compressed index download (**28.66 MB** each) brings the total to **281.75 MB**, down from about 370 MB before seeding. Real-install-only archives would add their size to this estimate. The two evidence files will show the actual additional archive size.

| Sustained rate | Estimated transfer time |
|---|---:|
| 20 kB/s | 235 min |
| 40 kB/s | 117 min |
| 60 kB/s | 78 min |

At 20 kB/s that leaves about five minutes in the 240-minute retry window and 35 minutes in the 270-minute step limit before retry delays and local validation. At 40–60 kB/s the transfer estimate fits with more margin. The 300-minute job limit also covers proof and upload.

### Verification

- `python3 -B -m unittest discover -s os/tests -p '<module>.py'` ran one module at a time. `test_toolchain_mirror` printed `Ran 59 tests`, `test_release27` printed `Ran 41 tests`, `test_release28` printed `Ran 94 tests`, and `test_ci_api_permissions` printed `Ran 4 tests`. Each ended with `OK`.
- `bash -n os/ci/install-tools.sh` and `bash -n os/ci/toolchain-fill.sh` exited 0. PyYAML parsed `os-image.yml` and `tool-mirror.yml`. `git diff --check` passed. `find .work -type f -size +500M` found no files.
- The mirror tests use stand-ins on the laptop. The named dependency, union, archive seeding, evidence, retry and sourced-script cases passed. The two files that trigger a pending rebind were unchanged.

### Known limits

- **N1.** Main must wait for a passing v3 fill before merging B367c. A fill that runs out of time uploads no mirror.
- **N5.** With B367c, main's scheduled workflow renews only v3. The v2 artifact for the release 29 branch lasts until 2027-02-28.
- **Renewal is still untested.** It runs from `main` (`tool-mirror.yml`) and is first seen after the merge.
- **Stricter than apt on package states.** `status_installed()` counts `installed`, `triggers-pending` and
  `triggers-awaited`. apt also treats `unpacked`, `half-configured` and `half-installed` packages as present, so a base
  dependency in those states stops the fill and the renewal at once. This can only fail loudly, never let a file
  through (fix check of 936b6981).
- **Base downgrade targets follow the fill's runner.** The closure holds only the base downgrade targets, such as
  `perl-base` at the snapshot version, that the fill's runner needed. A later runner image with a different set
  makes the daily renewal's minimal proof fail and ask for a refill. Consumers aren't affected, because they run only
  the runner-status proof (fix check of 91fcd8e9).
- **K2, the refusal's location.** A refusal of the minimal status shows in the job log, not in the evidence files.
- **K3, alternatives.** The base follows the fill runner's choice among alternatives. A runner that chose differently
  can still miss a file, and it then falls back to the network, honestly.
- **K4, a model of apt.** The dependency check models apt; it isn't apt. Any disagreement fails loudly and can't let a
  byte through.

## The hosted proof (the lead, 2026-11-30)

- **Fill 46508430919 on 91fcd8e9: success.**
  - The minimal status kept 241 stanzas and dropped 976.
  - The minimal-status pass added 207 archives (129,711,410 bytes) beyond the real install, and the mirror is 310
    files (238,269,102 bytes; the artifact `toolchain-mirror-v3-a6b1d2aa…` is 226 MB).
  - The runner proof read the pool with 207 files unused, the minimal proof read it with none unused, and together
    they read exactly the pool.
  - The policy is the same on both routes, and all six negative cases came out as expected.
- **Earlier fills, and why they failed:**
  - 46490319159 (353216f9) was cancelled, because the minimal status wasn't closed (REVIEW-367c M1).
  - 46495645329 (70ccf361) failed at the closure's dpkg-dev call: "Packages were downgraded…" (fixed in 91fcd8e9).
- **Checks 46508459877 on 91fcd8e9: green.**

## Open questions

The first answer: on 2026-11-30 the format 3 fill downloaded about 130 MB beyond the real install. Its fill step took
32 minutes (20:41–21:13 UTC) at the server's evening speed.
