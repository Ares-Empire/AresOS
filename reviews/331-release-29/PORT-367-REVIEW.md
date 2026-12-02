# R29 step 7c: review of the B367 port

Fresh, read-only review of `git diff 94eb5a35 b7d63448` on `pkg/331-release-29`: the port 62d47110, its PROGRESS
d746a4a2, the caps b8912851 and the B367b cherry-pick b7d63448. It is checked against the port brief and B367 on `main`
(4f0532c2) plus B367b (021023e9). Claude Opus, 2026-11-30, for the OS lead. I reviewed B367 itself, not this port's
build.

## Verdict: NOT SAFE until M1 is fixed (one small commit)

The port itself is faithful and safe. The one problem came with the B367b cherry-pick:
- **What happened:** it changed two files that the R29 host walk binds, but the walk was not refreshed.
- **What follows:** the next baseline rerun would stop at "Host walk is stale" before any VM work.
- **The cost:** the last baseline allowance (6 of 7 spent) and its minutes.

Everything else holds:
- the files are byte-equal;
- there is one exact fetch step per install job, and no permission change;
- the guard, budget and caps allow the planned three dispatches;
- the rebind rows are exact;
- every requested test module passes.

## Must-fix

### M1. `os/manifest/ci/331/host-walk.json` is stale for `install-tools.sh` and `toolchain_mirror.py` since b7d63448

- **What the walk records:** the port regenerated it at 62d47110 (PROGRESS: "all rows match the checkout"). The B367b
  cherry-pick b7d63448 then changed `os/ci/install-tools.sh` and `os/ci/toolchain_mirror.py`. The walk still records
  their 62d47110 hashes, `bea00f4f…` and `ec35b1cc…`. The files at b7d63448 hash to `41077ece…` and `667a7e74…`.
- **Proof:** I replayed `owner_vm.py`'s own check on the clean b7d63448 checkout, comparing every walk row's sha256
  with the file bytes. 322 rows, and exactly these two are stale.
- **Where the run stops:**
  - `os/ci/owner_vm.py:2357-2359` asserts that check, under `assert … 'Host walk is stale'`, for
    `mode == 'release-29'`.
  - `release-29-rehearsal` runs `owner_vm.py release-29` (`.github/workflows/os-image.yml:1321`) for both
    `rehearsal=release-29-baseline` and `release-29`. The mode is the same, and only `qualifying` differs
    (`:2374`).
  - So the baseline rerun stops in its walk step, after the install, registry and ISO steps. `check-receipt`
    (`:1333`) is never reached.
  - The same would stop the qualifying rehearsal later.
- **What it costs:** the ledger has `release-29-baseline` 6 of 7 spent, so a failed rerun exhausts it, and minutes
  are spent on top.
- **Why no test caught it:** no local test compares the walk's hashes with the checkout. `check_host_receipt` checks
  paths only, and `test_release29_rehearsal` passes.
- **Fix:**
  - Regenerate the walk on the current head with `python3 reviews/331-release-29/walk-host.py`, as the port did,
    restoring the probe diagnostics afterwards. Or update the two rows.
  - Commit it, then dispatch the same-head checks and the baseline on that commit.
  - `host-walk.json` is not a rebind-bound file (checked), so the pending rebind needs no new row. It is a baseline
    input (`baseline_inputs` adds it), which is fine, because the baseline reruns on that head.

## Should-fix

### S1. Pin the host walk's hashes locally

Add a laptop test with the same check as `owner_vm.py:2357-2359`: every row of `os/manifest/ci/331/host-walk.json`
must equal the checkout's bytes. Then a later cherry-pick or edit to any of its 322 sources fails `checks_only`, not
a baseline run. Put it in `test_release29_rehearsal`, beside `check_host_receipt`'s test (`:1225`).

## Answers to the six checks

### 1. Faithful

- **Byte-equal to B367b (021023e9):** `install-tools.sh`, `toolchain_mirror.py`, `toolchain.json` and
  `toolchain-fill.sh`. The last two are also equal to 4f0532c2.
- **`toolchain-fill.sh` was ported** because the tests use it. Nothing on this branch runs it.
- **`test_toolchain_mirror.py` was adapted, as the brief allows.**
  - `INSTALL_JOBS` lists the ten jobs, and the site count is 10.
  - The fill-job, fill-queue and S2-gate tests are dropped; they have no subject here.
  - A new test requires no `tool-mirror.yml`, `toolchain-cache`, `toolchain-fill.sh` or `toolchain-upload` in any
    workflow.
  - The B367b tests are included (44 tests).
- **No fill on this branch:** there is no `tool-mirror.yml`, no `toolchain-cache` anywhere in `.github`, and the
  `on:` and `check_build` choices are unchanged (the workflow's top-level keys are equal to 94eb5a35's).
- **The artifact name is the same:** `toolchain.json` is byte-equal and `FORMAT` is 2, so the name is
  `toolchain-mirror-v2-a6b1d2aa…`. That is the mirror fill 46439147359 uploaded, kept until 2027-02-28. The candidate
  filter accepts it (`os-image.yml`, `workflow_dispatch`, same repository).

### 2. The fetch step

- **Compared mechanically with YAML:** each of the ten jobs is its 94eb5a35 self plus exactly one step, equal to
  B367's fetch step and placed right before that job's `install-tools.sh` step.
- **Nothing else changed:** no other key of any job differs (timeouts, gates, env, permissions); there are no new
  jobs; the top-level keys are equal.
- **Permissions:** all ten jobs already had `actions: read`. None changed.
- **The dry run:** `test_the_dry_run_is_the_release_job_without_its_publish_step` passes. Both release jobs got the
  identical insertion at the same place.

### 3. The R29 guard and budget

- **The caps file and the ledger:**
  - checks 11, `release-29-baseline` 7, `dry-run-29` 3 (in both the caps file and `initial_dispatch_limits`);
  - minutes 1680;
  - `publish_cap` 0 and `publish-29` 0.

  `initial_dispatch_limits` keeps `publish-29: 1` and `release-29: 3`, as before.
- **The limit is read directly:** the guard reads `initial_dispatch_limits[kind]` as
  `dispatch_counts + (not ci) <= limit` (`rehearsal_guard.py:604-606`), with no record or reason field.
- **The caps file's key sets** still equal the reservations and titles (`:21-22`).
- **The ledger is bound:** it lives in the host walk. Its row was refreshed and matches the file, which is not the
  case for M1's two rows. The caps file is not in the walk.
- **Today's history** (`budget()` run read-only with the guard's own code: complete listing, 26 runs, none active, no
  `rejected` kind):
  - checks 9 of 11, baseline 6 of 7, dry runs 1 of 3, resolve 1 of 1, publish 0;
  - minutes 1030 of 1680;
  - the next three reservations total 625 (checks 100, baseline 345, dry run 180).
- **So the planned sequence authorizes on counts and minutes:** checks_only with `full_model`, then
  `rehearsal=release-29-baseline`, then `dry_run_29`.
  - It does so even if the failed baseline is charged in full (1030 + 40 + 345 + 180 = 1595).
  - The baseline's same-head gate (`model_gate`) needs the checks run on the exact baseline head. After M1's commit
    that is the new head; 2 checks remain.
  - No unknown title can appear, because this branch has no fill or `toolchain-cache` mode.
- **What blocks the sequence:** only M1, in the baseline run itself.
- **One allowance left:** the baseline has exactly one. Any other baseline failure needs another raise (N2).

### 4. The baseline

- **The list:** `release29_walk.BASELINE_PATHS` now has 38 entries, adding `toolchain_mirror.py` and
  `toolchain-fill.sh`. `baseline_paths()` is 74, plus the host-walk receipt, which makes 75 inputs, as PROGRESS says.
- **Pinned consistently:**
  - `check_host_receipt` (paths) passes on the committed walk, which lists both new files;
  - `test_release29_rehearsal`'s input test covers both;
  - no test pins a count.
- **`check-receipt`:** it runs inside the baseline job (`os-image.yml:1333`), comparing the receipt with
  `baseline_inputs()` on the same head. Once M1 is fixed and the baseline rerun runs on that head, it passes. Until
  then the run stops earlier (M1).

### 5. The release path

- **The fetch step's token** in `release-29` (`packages: write`, `id-token: write`): ours plus gh, `gh api --method
  GET` to three endpoints only.
  - `test_ci_api_permissions` pins this.
  - `test_release29_workflow` pins the step's env: `GH_TOKEN`, `GITHUB_REPOSITORY`, a numeric
    `GITHUB_REPOSITORY_ID`, no `REHEARSAL_MODE`.
  - gh sends no token across a host change on the zip's redirect (B367 REVIEW-1, check 2).
- **What the mirror route can change:**
  - It installs the same pinned bytes (the InRelease pins, the keyring, the hash chain), so podman, skopeo, QEMU and
    OVMF are the same. The image build, `build_tools.py resolve`, the image diff, the dry run's checks and the
    publish are unaffected.
  - It only adds evidence files (`toolchain-route.txt` and so on). No release-path code reads toolchain evidence by
    name: I searched `publish.sh`, `release29_gates.py`, `release28_record.py`, `check-build.sh` and
    `build_tools.py`.
  - The upload carries the image and the release records only.
- **Time:** the fetch adds at most 5 minutes outside the install step's 40, and job timeouts are unchanged. On the
  mirror route the install took 45 s (run 46451467212, per the port brief).

### 6. Tests and the rebind

- **All OK on b7d63448** (each module on its own, `ARESOS_MODEL_SCOPE=slice`, without `REHEARSAL_PACKAGE`):
  - `test_release29_workflow`: 31 tests;
  - `test_release29`: 40;
  - `test_release29_rehearsal`: 29;
  - `test_r29_image`: 10;
  - `test_ci_api_permissions`: 4;
  - `test_toolchain_mirror`: 44;
  - `test_release27`: 41;
  - `test_release28`: 94.
- **The pending rebind:** replaying `rebind.changed()` and `removed()` on a copy of b7d63448 gives exactly the 26
  listed rows, with nothing removed.
- **The cherry-pick touched no rebind-bound file:** `install-tools.sh`, `toolchain_mirror.py`, `toolchain-fill.sh`,
  `toolchain.json`, `release29_walk.py`, the caps file and `host-walk.json` are not in the active tables.

## Notes

- **N1. After the baseline rerun, change neither the ledger nor any walked file.** `rehearsal-packages.json` and the
  322 walked sources would need a fresh walk and a new baseline.
  - The planned publish-gate commit touches only `rehearsal-331-caps.json`, which is neither walked nor a baseline
    input, so it is fine.
  - The guard's comment at `rehearsal_guard.py:18` states this intent.
- **N2. One baseline allowance is left,** and nothing spare. Consider raising it to 8 in M1's commit. It lives in the
  caps file, so the walk is unaffected.
- **N3. The PROGRESS line "all rows match the checkout"** was true at the port's commit. It stopped being true at the
  cherry-pick, which is M1.

## Verified versus inferred

**Verified here:**
- the byte equality;
- the YAML job comparison;
- the stale walk, by replaying `owner_vm.py`'s check;
- the walk check's place in `owner_vm.main`, and the walk step that calls it in the baseline job;
- the guard's limits code and a live, read-only `budget()`;
- the baseline list and `check-receipt`;
- the release-path searches;
- the eight test modules;
- the rebind replay.

**Inferred:**
- that the walk check runs before any VM work in the rerun, from its place in `owner_vm.main` before
  `release29_walk.prepare`;
- the baseline's actual minute charge.

No hosted run on this branch's head was read.

## The lead's fix for M1 (2026-11-30)

The lead regenerated the host walk on the B367b cherry-pick (`walk-host.py` printed
`PASS package 331 synthetic baseline and candidate host walk with 322 sources`). Exactly the two stale rows changed:
`os/ci/install-tools.sh` and `os/ci/toolchain_mirror.py`. The same commit adds one spare baseline (7 → 8) and
125 minutes (1680 → 1805) to `os/ci/rehearsal-331-caps.json`, as the review's note suggests. The ledger and every
walked file are untouched. Local tests: `test_release29` 40, `test_release29_workflow`, `test_release29_rehearsal` 29
and `test_toolchain_mirror` 44, all OK. S1 (a laptop test of every walk row's hash) is left for R30 as a known gap; the
hosted baseline makes that same check.
