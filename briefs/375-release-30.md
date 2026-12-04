# 375: Release 30 (Deskflow, one password per update, the home outside the game)

Lead `linux-aresos`. Branch `pkg/375-release-30`. Facts with file and line: [INVENTORY](../reviews/375-release-30/INVENTORY.md), written at `cbc0279d`. The owner's update and its proof: [B370](370-one-password-update.md). Release 29's brief and report: [331](331-release-29.md), [report](../reviews/331-release-29/REPORT.md).

**Goal.** The owner says go, types his password once, says yes to the restart, presses F12 once, and the laptop runs release 30 and checks itself. Before that the signed image and the exact tools have made the same way in a VM.

**The bar** is the one of the owner tools and releases: fix what can break an update, a boot, his data or a credential, and what he would meet himself. A finding that only we would see, or that is rare and cheap, becomes a known limit. On updates, boot and credentials the reviewer accepts the limit, not the lead alone.

## What rides

- **On main:** Deskflow (321, 321b, 321c), the native home and search outside (361, 362, 365, 366), the check after an update (370 step 1), the package store (368, 368b), Java's update (368c), the faster start (371), his closed world stays closed (372a+b), easier title bars (373).
- **From the tools branch:** owner tools version 8 and the guides (`pkg/370-tools`, steps 2 to 6, reviewed at `bfd66ae8`).
- **Must be on main before the cut:** the prebuilt mod jar (368d). The release jobs are built on its way of pulling the jar.
- **If merged to main by the cut:** a drag right after a click (373b, which makes labwc `aresos3`), the home without Minecraft's pin file (372c).
- **The cut is Friday 4 December, 12:00, or later if steps 1 to 3 aren't ready.** What isn't on main by then takes the next release. The lead may move the cut for this release's own sake, not for a rider.

## Decisions

1. **One set of release jobs, not a fourth copy.** Release 29's jobs, guards and gates become "the current release". A small file, `os/ci/current-release.json`, names the number, the package, the branch, the previous release's record with its SHA-256, and the caps file. Digest, source and signature identity come from that record. Jobs for releases 13, 27, 28 and 29 and the rehearsal modes that only finished branches could dispatch leave the workflow. Copying again would cost about the same work and leave a fourth set of permissions to keep right; this morning one time limit had to change in six places.
   - The job with write access and signing keeps every gate it has: exact repository, event, full branch ref, a separate read-only authorization job, the same selector again on the publish job, no earlier attempt, both publish caps, and the second look right before the upload. New: every other input must have its default, also `bench_script`, before the write job starts. Of the release jobs only the publish job gets `packages: write` and `id-token: write`, and no build or guest gets registry or signing credentials.
   - The upload belongs to the reviewed cut: the caps file names the SHA with the green checks, and the published commit may differ from it only in that line and the two publish caps.
   - GitHub reads a job's `if` before any checkout, so the branch name stays literal there. A test holds every literal equal to the file.
   - Python code that tests, the host walk, the ways-back model or a bound receipt still use stays. The historical `source-bindings.json` files of 16, 27, 22c, 22d, 42 and 331 stay byte-identical.
2. **Only the publish caps are a gate.** The other caps stop a runaway loop and start wide: checks 40, baseline 6, trial 8, dry run 6, resolve 3, Deskflow and source builds 4 each, qualifying 5, 12,000 minutes. They stand in one place, so that no second list can refuse what the first allows. The checks job bounds are 90, 60 and 5 minutes, 155 reserved. The model was raised from 35 minutes after run 47202236722 timed out. Runners are free for this repository. In release 29 each small raise cost a commit and often a checks run. Both publish caps start at 0; the lead opens them once, after the review of the cut's evidence, and closes them after the upload. Nothing is pushed to the release branch while a publish runs: the job checks the live branch right before the upload, and a stopped publish step spends the package's only attempt.
3. **A baseline receipt is bound to what the baseline runs.** The historical route's own code, records, tools bytes, ISO and Web UI hashes, and nothing of the candidate. Release 29 spent 14 baseline runs, several only because a candidate file had changed. The qualifying run requires the candidate's own host receipt separately.
4. **One queue per branch, and the proof is checked where it is recorded.** The queue and the guard's refusal of any second active run stay, because the guard reads the run history and could not keep two runs apart. A qualifying run still needs finished green checks and the full model on its head before it starts; a trial and a baseline don't. New: the function that records an acceptance looks again. It takes the passing run's id and the checks run's id, both on exactly that SHA, with the regressions and the full-model step green, keeps that proof, and refuses anything missing, skipped, failed or of another commit. The pinning pull request's final head gets its own green checks.
5. **The new stages are tried before the image exists.** The tools branch today pins release 29. So `release-trial` takes the historical route to a confirmed release 28, installs the released version 7 there without staging release 29, and then runs version 8's real lines for the update from 28 to 29.
   - It proves stages 1 to 3, the blocked and the allowed restart from his session and the deployment part of stage 4, and the return of stage 7 with the manual check. Release 28 has no guardian that saves the world, so the walk closes the game there the old way. Release 29 doesn't check itself, so it is confirmed by hand before the return.
   - Saving at the restart, and stages 5, 6 and 8, belong to the qualifying run.
   - Trial and qualifying run start from scratch, each with its own receipt. Their version 8 bundles have different fingerprints, and the tools refuse another bundle of the same version.
6. **The start state keeps its full history** (stock, 13, 27, 28, 29), since that is what has hosted proof, and one run is estimated at 165 to 245 of 345 minutes. Every stage writes its own times into the receipt. A shorter start state is a question for release 31, with those times.
7. **The release branch starts now,** as release 29's did: main plus `pkg/370-tools`. Main is merged into it at the cut. `docs/OWNER-TOOLS.md` on main doesn't change before the announcement.

## Steps

Each step is one fresh Codex builder in its own worktree: `gpt-6.2-sol`, xhigh, `-s workspace-write` without network. It leaves its work uncommitted; the lead reads, commits with both trailers and pushes. A builder that nears its limit stops at a clean point and writes what is left into `reviews/375-release-30/PROGRESS.md`. Reviewers come from the other family than the builder.

| Step | Where | What | Review |
|---|---|---|---|
| 1 | `pkg/375b-release-jobs`, to main | The current-release jobs (decisions 1, 2 and 4's acceptance) | Full: one finder of each family, a refuter per blocking finding |
| 2 | release branch | The image comparison of release 30 against 29 | Full, as step 1 |
| 3 | release branch | The walk: B370's step 7, the trial, the baseline's own binding (decisions 3, 5, 6) | One fresh Claude Opus; the trial runs are its evidence |
| 4 | release branch | The cut: main merged, late riders' rules, resolve, checks, baseline, dry run | One fresh reviewer of the cut's delta and evidence, before the caps open |
| 5 | release branch | The private upload, then the record and the payload with release 30's digest | One fresh reviewer |
| 6 | release branch | The qualifying rehearsal and its fixes | A fix check per round |
| 7 | release branch, to main | Record, final review, pin, announcement | Both families on the final head; Fable for the Claude side with `mac-capacity`'s go |

Steps 1, 2 and 3 can run side by side: 1 owns the workflow, the guard, the registry, publish and verify code and their tests. 2 owns `os/ci/release_diff.py` and its tests. 3 owns the walk, the probes, the driver part of `os/ci/owner_vm.py` and the host walk. Where one needs the other's file, it writes the need into its progress note and the lead settles it. Each builder refreshes the pending list on its own tree; the lead computes it again on every combined head. Step 3 owns the host receipt and 375's bindings, which inherit 331's; 375 becomes the active table only when a passing run is recorded.

### Step 1: the jobs

- Inputs: `release`, `dry_run`, and the rehearsal modes `release-baseline`, `release-trial` and `release-qualify`. Start from main with PR 215's limits and 368d's job changes in it, because all three touch the workflow. Every store job keeps refusing the release branch; with the new file they take its name from one place.
- The dry run and the publish job do the same thing up to the upload: package store and mod jar pulled in their own steps with the job token, then the build without a token in release mode, image checks, both guardian proofs, release isolation, the comparison, the gates.
- The release branch may also start, read-only and each with its own count: `resolve`, the source build (`check_build=build`) and the Deskflow VM run (`check_build=deskflow`). Release 29's selector refused the last two there.
- Delete what only finished branches could start, and the tests that only described it. Each deletion names its last user. `switch` (the replay from package 06) goes too, and `os/README.md` calls that route historical. These stay: `checks_only`, the live ISO probes, the bench with its exclusions brought up to date, helpers that other code imports (`switch_vm.py`, `switch.sh` in the tools bundle), the verifier's historical cases and the fixtures of the guardian and the ways-back model.
- **Must prove:** a table test over all inputs, branches and tags: which jobs run, with which permissions. A wrong branch, a tag of the same name, two inputs at once, a closed cap, a second attempt and a rerun each publish nothing. Besides the fills of the tool mirror and the two stores, one job can write packages or sign, and only it can touch the image's package. Mutations of each gate fail a test.

### Step 2: the comparison

- A profile for 30 against release 29's record (`c00eda36…`, source `6731aafe`), as INVENTORY section B lists it. Profiles 27, 28 and 29 keep giving their results.
- New kinds of difference: the Java renewal with its four alternatives groups, Deskflow and libportal, labwc from one rebuild of ours to another, the two removed `countme` files, the prebuilt part of the mod's row, the unit of the check after an update, a home split into modules, Control and Chrome present on both sides.
- Every path has its own reason with its package. No rule for a whole folder of `/usr`, `/etc` or `/var` beyond what the files in Git say exactly.
- Build it against today's main first. Its real numbers come from a throwaway build of main compared with release 29's signed image, if the read-only dry run can already do that from the release branch before the cut. One early dry run there is worth more than fixtures; it only shows differences and counts for nothing at the cut.
- **Must prove:** zero unexplained paths on the cut's dry run, and near misses that stop: a wrong hash, an extra file beside an allowed one, another Java, a missing unit link, a changed file without a reason.

### Step 3: the walk

- The eight stages of B370 section 9 and the list "Step 7, the rehearsal, also covers" in `reviews/370-one-password/FIXES-TOOLS-5.md`, with the seams in INVENTORY section D. The walk runs the published lines as they are, as the daily user, through the real password window.
- Before a VM starts, the walk compares the guest's checkout with the branch: tools tree, guide, pin, and `os/config/usr/libexec/aresos-after-update`, which the reader needs, with their modes. The two cuts of stage 2 each start from a clean copy of the disks.
- The same driver runs the trial (28 to 29) and the qualifying walk (29 to 30). What differs is data: the two releases, whether the started release checks itself, which stages apply. So the trial tests the qualifying walk's own code.
- The baseline stops when release 29 is confirmed: 29 runs and starts first, 28 is the older one, the corrected stock is pinned, 27 is gone, nothing is staged, version 7 is installed.
- Probes that meet a real system for the first time are first run read-only on the laptop, as the ordinary user: no `sudo`, no keys, nothing started or stopped. The lead does that.
- From release 29's report, where the code is touched anyway: wait for the latched recovery instead of one look, check which window has the focus before typing, give each polled command the time that is left, keep all replies of the Chrome check.
- **Must prove:** the host walk green with every failure injected that the stages name. Then a green `release-trial`.

### Step 4: the cut

The cheap checks come first, and the long runs one after the other on the pushed head:

1. Merge main, name its SHA, and compare the riders with each lead's list. Build the late riders' rules.
2. `check_build=resolve`. A renewal goes to main first, and then the cut is made again.
3. In minutes: the official checksum of the live ISO, and the job token's access to the signed digests of 28 and 29 and to both stores.
4. A source build on the cut's mod that shows both `MOD_JAR_BUILT` and `MOD_JAR_PINNED`. Deskflow's VM run, since 373b changes the compositor Deskflow relies on.
5. Checks with the full model. The baseline, unless an earlier receipt's inputs are unchanged. One dry run.

The record and the Chrome shipment are checked before the upload on prospective data. The real digest, its signature, the record, the candidate's fingerprint and the qualifying run need the upload and belong to steps 5 to 7.

### Steps 5 to 7

As release 29 went (brief 331, items 6 and 7), with these changes: the payload generator is the one of the tools branch, for the stand-in and the real candidate alike. The owner sees the window's line before the rehearsal; he isn't asked. Acceptance is decision 4's, and the laptop's status stays at release 29 until its update was seen. Before the pin, the lead compares the merge with the qualified head: tools, guides, records and bound files byte-equal.

**The announcement says,** besides what is new: the one-password way. "A world you close stays closed until you open it again, sign in again or restart." (Corrected on 2026-12-04: a new sign-in starts the world whenever it comes.) What Deskflow needs from him (its own sitting with `linux-desktop`).

## After the owner's update

The lead reads the result without a password and notes the time from power-on to the world (132 s on release 29's first start, 92 of them waiting for a click). Open checks on the laptop for his next sitting: the title bar gestures, the start without Prism's question, the home after its helper was stopped or killed (361's list), Deskflow with the Mac.

## Not in this package

A new base image. A fresh install. The laptop's fixed name (the owner decides at the sitting). Starting the laptop without F12. Package 43. Splitting the checks suite into parallel jobs, a shorter start state for the rehearsal, and T640 and T652: each its own small package after the release.
