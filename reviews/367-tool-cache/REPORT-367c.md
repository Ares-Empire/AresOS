# 367c tool mirror closure

## Done

- The fill saves the runner's dpkg status before installing anything and derives the minimal status by retaining the original bytes of stanzas marked Essential, required or important. The fill log records the counts. The download log and the two used-file lists show what the reduced status added.
- The closure pass reuses the real network install's pinned indexes and downloads both pinned-tool installs, the two extra packages and the pinned edk2 source in private apt state. The mirror keeps the union of the two binary archives and the source files from the original install. If an archive filename has conflicting SHA-256 digests, the fill records both and fails.
- A new mirror must account for its entire pool against the minimal status and pass against the saved runner status, which may use fewer files. The policy comparison still uses the runner status. The negative proofs use the minimal status. Existing artifacts need both positive proofs to be reused or renewed, and the fill records which proof failed and at what stage.
- Format 3 uses the same layout under a new artifact name. The daily workflow runs the shared proof, and its step name now reflects both statuses.

## Snapshot size and time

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

## Verified

- `python3 -B -m unittest discover -s os/tests -p '<module>.py'` passed one module at a time. `test_toolchain_mirror` printed `Ran 51 tests`, `test_release27` printed `Ran 41 tests`, `test_release28` printed `Ran 94 tests`, and `test_ci_api_permissions` printed `Ran 4 tests`. Each ended with `OK`. These are the tracked test modules that reference the changed scripts or workflows.
- `bash -n os/ci/install-tools.sh` and `bash -n os/ci/toolchain-fill.sh` exited 0. Python AST parsing passed for the mirror module and its tests. PyYAML parsed `os-image.yml` and `tool-mirror.yml`. `git diff --check` passed.
- I reviewed the additions for personal names, home paths, addresses and secrets. I removed the sizing download. `find .work -type f -size +500M` found no files.

## Not verified

- Hosted apt resolution, the resulting archive size, fill and renewal timing, and a consumer restoring format 3 against a second runner image require hosted evidence. No game verification applies.

## JUDGMENT-CALL

The learning install, closure download and compressed index download share a single retry deadline. Giving each phase a fresh window would let late retries continue beyond the fill's advertised four-hour budget. Changing the budget later would use the existing workflow settings.

## PLAN-GAP

APT can pick a different dependency alternative when a runner has optional packages installed. If the real install adds an archive the minimal proof never reads, the exact-pool check rejects the union and the evidence names the unused path. The hosted proof will show whether the current pins and runner base produce that difference.

## Open questions

How many bytes does the first hosted format 3 fill actually download, and how much of the retry window does it use during a slow snapshot run?
