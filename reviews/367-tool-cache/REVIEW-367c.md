# 367c review: the tool mirror holds the closure

Reviewer: a fresh Claude agent (Opus), not the builder (Codex gpt-6.2-sol). Commit `353216f9` on
`pkg/367c-tool-cache-closure`, against `origin/main` at `75d57694`.

## Verdict: NOT SAFE (one must-fix, M1), on the code and the laptop tests

- **Trust is unchanged.** No new path lets a byte past the keyring, the pins and the hash chain. Consumers, the
  fetch step and the release jobs behave exactly as before.
- **M1 is functional, not a trust problem.** The minimal status as specified is very likely not something apt will
  resolve against: it drops libraries that the kept base packages depend on, and noble's apt then refuses every
  `install` with "Unmet dependencies". Because `FORMAT 3` retires every mirror main has, merging before a v3 fill
  passes would put every consumer back on the snapshot server.
- **The verdict rests on reading apt, not on a hosted run.** The lead asked for the review before the fill
  46490319159 finished, so it does not include that run's outcome. "What the fill's evidence must show" (below)
  says what confirms or refutes M1. If the fill gets through `learn_closure` and both new proofs, M1 falls away and
  the verdict is SAFE with S1 and S2 as should-fix.

## Must-fix

### M1. The minimal status is not closed under dependencies, so apt refuses every closure call

- **Where:** `toolchain_mirror.py:645-659` (`minimal_status`), used by `learn_closure` (`install-tools.sh:168-182`),
  the minimal proof of a new mirror (`toolchain-fill.sh:97`), the minimal proof of an existing one (`:58`) and the
  negative proof (`:121`).
- **The gap:** the reduction keeps a stanza by its own `Priority`/`Essential` field. In `/var/lib/dpkg/status` that
  field is the one in the `.deb`'s control file, not the archive's seed-based override, and in noble's control
  files most base libraries inherit their source's `Priority: optional`. Checked in Ubuntu's noble-updates
  packaging today:
  - `systemd` and `udev` are `important`; `libsystemd-shared`, `libsystemd0` and `libudev1` are `optional`.
  - `e2fsprogs` and `mount` are `required` (by their source); `libext2fs2t64`, `libcom-err2`, `libss2`, `logsave`,
    `libblkid1`, `libmount1`, `libsmartcols1` and `libfdisk1` are `optional`.
  - `libpam-modules` and `libpam-runtime` are `required`; `libpam0g` is `optional`. Every package of `audit`
    (`libaudit1` among them) is `optional`. `util-linux` and `login` are `Essential: yes`.

  So the minimal status holds installed packages whose `Depends`/`Pre-Depends` are not in it. noble's apt
  (2.8.x, `apt-private/private-install.cc`, `DoCacheManipulationFromCommandLine`) enters "broken fix mode" when the
  cache starts with `BrokenCount() != 0` and packages are named. It marks the named packages and their
  dependencies, and if any base package is still broken it stops with `E: Unmet dependencies. Try 'apt
  --fix-broken install' with no packages (or specify a solution).` Nothing the pinned tools pull in repairs
  `e2fsprogs` or `systemd`, so that is what every install call against the minimal status meets: the closure
  download, both minimal proofs and the negative proof's control copy.
- **Hosted evidence:** none yet. See "What the fill's evidence must show" below.
- **Why it is must-fix:** no trust is at stake (apt refuses, nothing is fetched), and it fails loudly. But `FORMAT 3`
  retires every existing mirror for main. Merged as it is, no fill can produce a v3 mirror, the daily renewal fails
  every day, and every consumer on main is back on the snapshot server: the B321 failure for all jobs, which is
  what this package exists to prevent. That breaks the consumer installs in practice.
- **Fix (the lead's choice; the first is the faithful one):**
  1. Close the reduction: keep the Essential/required/important stanzas and, transitively, every runner stanza that
     satisfies one of their `Pre-Depends`/`Depends` (by name or `Provides`, each installed alternative of an or
     group). Still byte for byte, still in `toolchain_mirror.py` with a laptop test whose fixture has an
     `Essential` package depending on an `optional` library, and the count of stanzas added this way in the
     evidence. A package's own dependencies are present on every runner that has the package, so this is the base
     every runner has, and apt's starting state is consistent.
  2. Or the design's original empty status (DESIGN §3): nothing installed, nothing broken. The closure grows by the
     base libraries (DESIGN §10 estimated about 257 MB for it), and apt still won't fetch the Essential set for an
     `install`.
  Either way, a hosted fill must pass before the merge: the laptop's apt stand-in cannot model a broken status.

## Should-fix

### S1. An existing mirror must read its pool exactly, so a good mirror can be thrown away

- **Where:** `toolchain-fill.sh:57-58` uses `complete` for an existing mirror's minimal proof; pinned by
  `test_renewal_refuses_an_existing_mirror_with_pool_files_the_minimal_proof_never_reads`.
- **The gap:** before 367c an existing mirror only had to pass its proof. Now its minimal proof must read every pool
  file. A later runner image whose base already satisfies a versioned dependency that the fill runner's base did
  not (images only move forward; the snapshot is fixed) reads fewer files, so `complete` fails: the daily renewal
  goes red and a fill discards a mirror that still serves every call, then needs the snapshot server to refill.
  Consumers keep using the mirror meanwhile (their proof is unchanged), so the harm is noise and a needless refill.
- **The brief** asks that an existing mirror "counts as proven only if its minimal-status proof passes". A passing
  proof plus `subset` says exactly that. Keep `complete` for a new fill.
- **Related (the builder's PLAN-GAP):** the new pool is the union of both archives, yet `complete` compares it with
  the minimal proof's reads alone. A file only the real install fetched (a different alternative, or a runner
  package that a pinned one `Breaks`) fails the fill though it is needed. Comparing the pool with the union of both
  proofs' reads keeps the check exact and removes the contradiction.

### S2. The closure downloads about 88 MB it already has, inside a budget the report says may not fit

- **Where:** `install-tools.sh:174-181`.
- **The source:** `apt-get source --download-only edk2=…` does not depend on the dpkg status, so the closure fetches
  the same three files the real install has in `.work/edk2-source`, then deletes them (`rm -r "$state/source"`).
  That is 21.9 MB, about 18 minutes at 20 kB/s, for nothing. Drop the call.
- **The real install's `.deb` files** (66.4 MB) are fetched again into the empty closure archives. Seeding the
  closure archives with them would not let an unchecked byte in: apt already hashed them, and `build` hashes every
  file again and places it only by a sha256 a pinned index lists. The brief asked for an empty directory, so this
  one is the lead's call; at 20 kB/s it is about 55 minutes.
- Together they take the report's 370 MB to about 280 MB: about 235 minutes at 20 kB/s, inside the patience window.

## Notes (low harm: known limits or small improvements)

- **N1. The two-stage safety of the design is gone.** DESIGN §3 uploaded the small mirror first so that it "stands
  if time runs out". Now a fill uploads only at the end, and v3 retires v2 for main. A slow day leaves main with no
  mirror at all until a fill completes. Known and accepted by the brief (item 5); worth one line in the known limits.
- **N2. Only counts of the minimal status reach the evidence.** The brief asked for the names of dropped packages
  among the pinned set's dependencies "if cheap". The closure download log shows what apt added, which is enough;
  saving the kept package names (a few kB) would let a reader check the base without a rerun.
- **N3. `patient` retries non-network failures.** "Unmet dependencies" is retried 20 times with 30-second pauses,
  about ten minutes before the fill fails. Pre-existing behaviour, now on a new call.
- **N4. `$0` in a sourced `install_tools`.** The fill sources `install-tools.sh`, so `bash "$0" prove` in
  `install_tools` would run `toolchain-fill.sh prove`. Unreachable (the fill sets `ARESOS_TOOLCHAIN_ROUTE=network`),
  but a trap for a later edit; `${BASH_SOURCE[0]}` would be robust.
- **N5. v2 is no longer renewed.** The daily renewal runs from main and now looks for v3. R29's branch keeps v2,
  whose artifact has 90 days; a fill dispatched on that branch renews it if ever needed.

## Answers to the lead's six checks

### 1. Trust is unchanged

- **Every new byte's path:** the closure's `.deb` files come from apt's network route, reading the real install's
  lists (whose InRelease passed the keyring at `update` and the pins again in `after_update`), and apt hashes each
  against its Packages entry. `build` then hashes every file in both archives again and places it only under a path
  where a checked index lists that sha256; a file no index knows stops the fill. No `trusted=yes`, no
  `--allow-unauthenticated`, no change to the pins or the manifest.
- **The minimal status** is an input to apt's resolver only. It never enters the mirror and cannot add a byte.
- **The conflict check** refuses rather than picks, and fails the fill (`build`, `toolchain_mirror.py:675-684`).
- **What changed in `install-tools.sh` (60 lines), line by line:**
  - `after_update` takes an optional second argument, the lists directory; with one argument (every consumer) it
    reads `$state/lists` as before.
  - `prove` is split into `download_package_state` (the optional status override and the private
    `extended_states` copy) and `download_installs` (the three install calls). The calls, their flags and their
    order are exactly the old ones; `prove` still runs pins, update, lists, policy, download, source, used.
  - `learn_closure` is new and only `toolchain-fill.sh` calls it.
  - `install_tools`, `real_install`, the route decision, the route line and `main` are untouched. Consumers don't
    set `ARESOS_TOOLCHAIN_STATUS`, so their proof resolves against the real status as before.
- **The fetch step and the release jobs:** `os-image.yml` is unchanged; `tool-mirror.yml` changed a comment and a
  step name. `test_release27` and `test_release28` pass. The only consumer-visible change is the artifact name
  (`toolchain-mirror-v3-…`), which is the intended one (see M1 for what it means before a v3 fill exists).

### 2. The minimal status

- **The reduction** is correct as specified: stanzas split on empty lines (`\n` or `\r\n`), a stanza kept when a
  line at its start reads `Essential: yes`, `Priority: required` or `Priority: important` (field names in any case,
  continuation lines excluded), kept stanzas and their trailing separators copied byte for byte. The test covers
  CRLF, a tab, a non-UTF-8 byte, a mixed-case field name, a missing final newline and a continuation line that
  looks like `Essential: yes`.
- **apt against it:** no essential surprise from `install` itself (it never installs missing Essential packages;
  only `dist-upgrade` does). But the specification itself is the problem: M1.
- **The union:** both archives directories are read; a file name seen with two sha256s is recorded with both and
  fails the fill (test `test_fill_records_the_archive_hash_conflict_and_refuses_to_upload`).

### 3. Proofs

- **New mirror:** `complete` against the minimal status (`toolchain-fill.sh:97`), then `subset` against the runner
  status (`:98`), then `same-policy` against the real install's policy from the same runner state (`:103`). Right.
- **Negative proof:** runs with `ARESOS_TOOLCHAIN_STATUS` set to the minimal status (`:121`); the test checks the
  control copy read exactly the minimal proof's files.
- **Existing mirror:** both proofs must pass in the fill's step 1, in `renew` mode, and therefore in
  `tool-mirror.yml` (it runs `toolchain-fill.sh renew`). A mirror that fails the minimal proof is removed and, in
  fill mode, refilled; the evidence names the proof and its stage. Stricter than asked: S1.

### 4. Honest evidence

- No route claims a closure it doesn't have: a mirror is uploaded only after `complete` on the minimal status, and
  reused or renewed only after both proofs. The used lists of both proofs are copied, the minimal one under the old
  name `toolchain-mirror-used.txt`.
- What "closure" means is "closure over this runner's minimal status". If the base were wrong (too big), the claim
  would be weaker than it reads; with M1's first fix it is the base by construction. N2 would make it checkable.

### 5. Fit in time

- **The arithmetic** in the report holds: 370 MB at 20 kB/s is 308 minutes.
- **The patience:** one deadline now spans the real install, the closure and the index downloads (the builder's
  JUDGMENT-CALL). That is right: before, the index downloads got a fresh four hours that the 270-minute step could
  never grant.
- **Running out:** `patient` stops retrying at the deadline, the fill exits non-zero and writes no `upload=true`;
  the step timeout (270) kills a hung call the same way. The mirror upload has no `if: always()`, so it is skipped
  after a failed or timed-out step, and `upload=true` is written only after `pack` has finished the tar. Nothing is
  half-uploaded; the evidence upload (`always()`) still runs in the 30 minutes left. The workflow comment and the
  design's known limits say a fill that runs out of time starts over and uploads nothing. N1 is the new edge of that.

### 6. Tests

- Run here, one module at a time with `python3 -B -m unittest discover -s os/tests -p '<module>.py'`:
  `test_toolchain_mirror` 51 tests OK, `test_release27` 41 OK, `test_release28` 94 OK, `test_ci_api_permissions` 4
  OK. `bash -n` on both scripts and a YAML parse of both workflows pass.
- **Pinned by the new tests:** the reduction; the union and the conflict refusal; the closure's four calls with
  their exact flags, download-only and in separate archives; minimal reads a strict superset of runner reads; the
  negative control on the minimal status; a runner-only mirror refilled with the reason in the evidence; an
  existing mirror with an unread pool file refused (S1); `FORMAT == 3` in the name; the order of the fill's steps.
- **Not pinned, and can't be on the laptop:** apt's reaction to a broken starting status (M1). The stand-in treats
  any status without `tool-helper` as minimal and never checks dependencies.
- **Rebind:** neither `os-image.yml` nor `test_ci_api_permissions.py` changed, so no rebind row is due.

## What the fill's evidence must show (run 46490319159)

The lead stopped the review before the fill finished. Its `toolchain-cache-evidence` settles M1:

- **`toolchain-fill.txt`, first line:** `minimal dpkg status: kept N stanzas, dropped M`. This is context only; the
  count alone doesn't decide M1.
- **`toolchain-closure-download.txt`** decides it:
  - **M1 is confirmed** if the first closure call prints `The following packages have unmet dependencies:` and ends
    in `E: Unmet dependencies. Try 'apt --fix-broken install' with no packages (or specify a solution).` That is
    especially clear if the list names base packages the tools never touch: `e2fsprogs` (needs `libext2fs2t64`,
    `libss2`, `libcom-err2`, `logsave`) or `systemd` (needs `libsystemd-shared`). The same text then repeats about
    20 times, 30 seconds apart (`patient`, N3), and the step fails after the real install.
  - **M1 is refuted** if the closure calls list `The following NEW packages will be installed:` and finish, and the
    fill log then shows `the proof read exactly the pool files of the manifest` for the minimal proof.
- **The lead's example, netplan.io → ethtool, is the wrong test for this reduction.** In noble's packaging,
  `netplan.io`'s control file says `Priority: optional` (its source's). `important` is only the archive's override,
  and dpkg's status records the control file. So the reduction most likely drops netplan.io altogether, and its
  `ethtool` dependency never comes up. The cases that do come up are a kept package with a dropped dependency, such
  as `e2fsprogs` (`required`) → `libext2fs2t64` (`optional`), `systemd` (`important`) → `libsystemd-shared`
  (`optional`), and `login`/`util-linux` (`Essential`) → `libaudit1`, `libpam0g`, `libsmartcols1` (`optional`).
  The question is the same either way: does `install --download-only` stop when a kept package's `Depends` is
  missing from the status? noble's apt source says yes, whenever something stays broken after the named packages
  and their dependencies are marked (`private-install.cc`, the `BrokenFix` branch).
- **If it is refuted,** also check `toolchain-mirror-used.txt` against `toolchain-mirror-runner-used.txt` (the
  minimal reads should be a strict superset holding the B321 nine) and the fill's total time against the 240-minute
  patience.

The checks run 46490348614 was still running its regression job when the lead asked for the review. Its
ways-back job had passed.

## Fix check (commits a75e8d3c, e0a05481, bb3c862e, 70ccf361; `git diff 55813492 70ccf361`)

### Verdict: SAFE

Every finding is closed in code and pinned by a laptop test. Nothing new lets an unchecked byte through, changes a
consumer install, or makes the evidence say more than happened. What is left is real apt's verdict on the closed
base, which only the fill 46495645329 can give (below), and the known limits K1–K4.

Rerun here on `70ccf361`, one module at a time: `test_toolchain_mirror` 59 tests OK, `test_release27` 41 OK,
`test_release28` 94 OK, `test_ci_api_permissions` 4 OK. `bash -n` passes on both scripts. Neither `os-image.yml`,
`tool-mirror.yml` nor `test_ci_api_permissions.py` changed, so no rebind is due.

### M1, the closed base: fixed

- **The closure** (`minimal_status`, `toolchain_mirror.py`): it starts from every `Essential: yes`, `Priority:
  required` or `Priority: important` stanza. For each `Pre-Depends` and `Depends` group it keeps the first
  alternative that an installed stanza satisfies, directly or through `Provides`, and follows that stanza in turn.
  - Versions are checked with a Debian comparison. I probed epochs, tildes (`~~` < `~` < end), letters before
    punctuation, numeric runs (`1.01` = `1.1`, `0.9` < `0.10`), missing revisions and noble-style
    `ubuntu8.11` > `ubuntu8.4`; all agree with dpkg.
  - An unversioned `Provides` never satisfies a versioned dependency, as in apt.
  - Architecture: `:any` needs `Multi-Arch: allowed`; `:native` and explicit qualifiers match; an unqualified
    dependency takes the same architecture (`all` counts as native) or `Multi-Arch: foreign`.
  - Only stanzas whose status ends in `installed` (`install ok`, `hold ok`) can satisfy a dependency.
- **The check before apt:** the reduced bytes are parsed again and every group of every kept stanza must hold inside
  them. Otherwise it stops with `minimal dpkg status: <package> has unsatisfied <field> group: <group>`. This runs
  as the fill's and the renewal's first step, before any apt call (pinned by
  `test_a_broken_minimal_status_stops_the_fill_before_any_apt_call`).
- **Byte for byte:** separators stay with the stanza they follow, kept stanzas are joined in their original order,
  and only separators before the first stanza are lost. The tests keep CRLF and non-UTF-8 bytes.
- **Why this answers M1:** apt counts an installed package as broken only for an unmet `Depends`/`Pre-Depends` or a
  violated `Conflicts`/`Breaks`. A subset of a consistent system cannot violate the last two, and the check rules
  out the first two. So noble's `BrokenFix` branch has nothing to stop on. Where the Python model and apt might still
  differ, either the check refuses early or apt prints "Unmet dependencies" and, with N3, fails at once. Both are
  loud, and neither touches trust.

### S1: fixed

- **Existing mirror:** `prove_pool` now always ends with `subset`. The fill's step 1, `renew` and so `tool-mirror.yml`
  accept a mirror only when both proofs pass and each reads only manifest pool files.
- **New mirror:** both proofs plus `subset`, then `complete MIRROR minimal-used runner-used`: the union of both
  proofs' reads must equal the pool. `complete` refuses fewer than one list, and `subset` more than one.
- **Tests:** an extra pool file is now accepted in both `fill` and `renew`. A file that only the runner proof reads
  passes the union check.

### S2: fixed

- **Seeding:** the closure archives get a hard link to each of the real install's `.deb`s, or a copy when `ln`
  fails. On a runner, `fs.protected_hardlinks` will refuse links to the root-owned debs, so expect copies; both are
  tested.
- **Why seeding adds no trust:** apt takes a seeded file by name and size, but the real install's apt already
  checked those bytes. `build` re-hashes every file in both directories, places each only under a path where a
  checked index lists its sha256, and still refuses one name with two hashes.
- **Source:** the closure's edk2 source download is gone (the stand-in now refuses one); `build` takes
  `.work/edk2-source`. The `prepare` comment now says only the fill's learn step seeds its archives.

### N3: fixed

- **The rule:** with no deadline (every consumer job; only the fill job sets `ARESOS_APT_PATIENCE`), `patient` runs
  the call once, as before. In the fill it tees apt's output and retries only when there is no `E:` line other than
  `Failed to fetch`, `Unable to fetch some archives`, `Some index files failed to download` or `Download Failed`, and
  there is fetch evidence (one of those, or "connection timed out"). The 20-attempt bound and the deadline still apply.
- **What fails at once:** "Unmet dependencies", "Unable to locate package", an expired or unsigned Release, and lock
  errors. Lock errors cannot meet `patient` anyway: only download-only and update calls with private state go
  through it.
- **Checked:** `PIPESTATUS` survives into the `else` branch (tried in bash with `errexit` and `pipefail`). The attempt
  log lives in `$state`, which every caller sets before its first `patient` call.

### N4: fixed

`bash "${BASH_SOURCE[0]}" prove` names `install-tools.sh` whether the file is run or sourced; for consumers it is
the same path `$0` was. `test_sourced_installer_runs_its_own_mirror_proof` would have caught the old `$0`.

### The evidence of the added archives: done

- `toolchain-closure-added.txt` holds each closure `.deb` not in the real install's archives, with its size, and
  `toolchain-fill.txt` holds `the minimal-status pass added K archives (B bytes) beyond the real install`. Seeded
  files share names with the real install's, so only new downloads are listed.
- N2: `dropped dpkg stanzas in the pinned dependency tree: …` intersects `apt-cache depends --important --recurse` of
  the exact pins (runner status, providers included) with the dropped stanzas.
- N1 and N5 are in REPORT-367c's known limits.

### Known limits (new, low harm)

- **K1. A base stanza that isn't plainly installed stops the fill and the renewal.**
  - **Base:** the closure starts from every base stanza whatever its `Status`. A removed-but-not-purged (`rc`)
    package with `Priority: important` whose dependencies are gone is refused (probed).
  - **Dependencies:** one in `unpacked`, `half-configured` or `triggers-pending` doesn't count as installed, though
    apt treats it as installed (probed with `triggers-pending`).
  - **Harm:** loud only. The cleanup action uses no apt, and noble control files rarely say `important`.
  - **Cheap fix if it bites:** start from installed stanzas only, and count every state except `not-installed` and
    `config-files` as installed.
- **K2. The refusal reason reaches the job log, not the evidence.** `minimal-status … | tee` captures stdout only, so
  `toolchain-fill.txt` is then empty, and the run page has the reason.
- **K3. The base follows the fill runner's first installed alternative.** A runner that satisfies a base `a | b`
  differently can still lack a file the closure assumed present. Its proof fails and it takes the network: the same
  class as the original drift, much narrower.
- **K4. The dependency check is a model of apt, not apt.** Disagreements are loud either way (K1 is one); none can
  admit a byte.

### What fill 46495645329's evidence must show

Fetch `toolchain-cache-evidence` into a new empty directory:

- **The base:** `toolchain-fill.txt` begins with `minimal dpkg status: kept N stanzas, dropped M`, with no
  `unsatisfied … group` refusal in the job log.
- **apt accepted it:** in `toolchain-closure-download.txt`, none of the three closure calls prints `The following
  packages have unmet dependencies` or `E: Unmet dependencies`. They list `The following NEW packages will be
  installed:` and end in `Download complete and in download only mode`. That line is the direct answer to M1.
- **The closure did its job:**
  - `the minimal-status pass added K archives (B bytes) beyond the real install` has K > 0, with the names in
    `toolchain-closure-added.txt`.
  - `toolchain-mirror-used.txt` (the minimal proof's reads) holds the B321 nine whichever runner the fill got:
    `libboost-iostreams1.83.0`, `libboost-thread1.83.0`, `libdaxctl1`, `libndctl6`, `libpmem1`, `libpmemobj1`,
    `librados2`, `librbd1`, `librdmacm1t64`.
  - The `dropped dpkg stanzas in the pinned dependency tree` line names the ones this runner had preinstalled.
- **The proofs:** `PROOF STAGE passed` in `toolchain-mirror-proof.txt` (minimal) and
  `toolchain-mirror-runner-proof.txt`; `the proofs together read exactly the pool files of the manifest`; `both routes
  give the pinned packages the same candidates`; every negative row `as expected`; then the upload notice.
- **Time:** the step's length against the 240-minute patience, and B against the report's 281.75 MB estimate.

A refuted case would show `E: Unmet dependencies` once, not twenty times: N3 now stops at the first non-fetch error.
