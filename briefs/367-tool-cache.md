# 367: signed tool cache (pinned Ubuntu tools from a verified local mirror)

Board brief 367. Every hosted job that builds, checks, releases or rehearses AresOS installs its pinned host tools
(podman, skopeo, QEMU, OVMF and the edk2 source) from one dated Ubuntu snapshot,
`https://snapshot.ubuntu.com/ubuntu/20261021T000000Z/` (`os/ci/toolchain.json`), through `os/ci/install-tools.sh`.
When that server fails, every one of those jobs fails, the release ones included. This package keeps one verified
copy of exactly the bytes those jobs need in GitHub's Actions cache and serves it to apt as a local mirror. apt still
checks every signature and hash. A job then needs the snapshot server only when the cache is missing.

**Why now (2026-11-30).** snapshot.ubuntu.com has refused GitHub runners since about 03:53 CET:
- B321's check builds 46341853513 and 46346939511 timed out at the install step's 20 min limit.
- B366's check build 46401042924 got `503 Service Unavailable` on index files at 44 kB/s, and apt exited 100 after 11 min.
- R29's dry run (the last allowance), its publish and its release rehearsal all wait on the same server.
- Public reports show 503 episodes since late October.

`mac-capacity` and the OS lead agreed (2026-11-30 12:29–12:33) to build this now on its own branch. It goes into R30.
It goes into R29 only if the server still fails runners on Tue 1 Dec 08:00 CET, this package is SAFE by then, and the
OS lead decides to port it (a recut, see "After the merge").

**Status:** drafted Monday 2026-11-30 by `linux-aresos`, the OS lead, who leads it and reads every diff.
**Builder:** one Claude Fable 5.2 agent. This is supply-chain work on the release path and a new design that isn't
fully scoped (owner's model rules; `mac-capacity` approved one Fable builder slot, 2026-11-30 12:29). It writes a short
design note first (step 1), then builds (step 2).
**Reviews:** one fresh Claude Opus review of this brief together with the step 1 design note, then the build. After
the build, a fresh read-only Claude Opus review of the whole package against this brief. Codex is kept for R29's
builds (the owner's Codex Pro is scarce until Sat 5 Dec). The repo's rule names Fable for high-stakes reviews, but the
week is tight (`mac-capacity`: reviews on Opus). If this is ported into R29, R29's reserved Fable final review reads it
as well.

**Branch `pkg/367-tool-cache`, worktree `~/AresOS-367-tool-cache`,** from `main` at `a2579f03`. Line numbers are
from that commit.

## What the owner gets

Releases and check builds that keep working while Ubuntu's snapshot server is down, with the same pinned tools and
the same proof of where every byte came from. Nothing changes in the image itself.

## The trust model (the core of this package)

1. **The cache is untrusted storage, like the network.** Anything in it may be missing, stale, swapped or corrupted.
   Trust comes only from checks on the runner:
   - **The keyring.** apt runs `apt-get update` against the restored copy as a local `file:` mirror, with
     `signed-by=/usr/share/keyrings/ubuntu-archive-keyring.gpg`. Never `trusted=yes`, `allow-insecure`,
     `allow-unauthenticated` or `--allow-unauthenticated`.
   - **The hash chain.** Every index must match InRelease, every .deb its Packages entry, and every source file its
     Sources entry.
2. **Pin the snapshot itself.** `check-valid-until=no` stays, because the snapshot's InRelease has long expired. So a
   genuine but different Ubuntu InRelease (an older snapshot, say) would also verify. Record the sha256 of each suite's
   InRelease (`noble`, `noble-updates`, `noble-security` at `20261021T000000Z`) in `toolchain.json`. Check them
   **in both routes** before any candidate is trusted: before `apt-get update` reads the mirror, and right after
   `apt-get update` on the network. The snapshot's InRelease bytes never change, so this pins the whole chain by hash,
   which is stronger than today's network route.
3. **The same resolution in both routes.** The pinned packages' candidates, the dependencies apt pulls in, and the
   installed bytes must be the same whichever route served them. The existing `test "$candidate" = "$version"` checks
   stay, and the evidence shows each route's `apt-cache policy` for the pinned packages.

## What to build

### A. Fewer index files on every route

Today `apt-get update` also fetches Translation-en, command-not-found metadata (`cnf/Commands-amd64`, added by the
runner's `/etc/apt/apt.conf.d`) and any other index targets the runner enables. Today's failing run died on
`cnf/Commands-amd64`.

Turn off every index target the install doesn't need, on both routes: languages, CNF, DEP-11 and so on. Prefer
switching off the runner's apt.conf.d parts for these apt calls, as the script already does for sources and
preferences, over naming each target. Show that resolution is unchanged (trust model 3).

Keep `toolchain.json`'s suites and components unless you can show a smaller set resolves identically. Say which in the
design note.

### B. The fill: a new `check_build` mode, `toolchain-cache`

- **It's a mode of `os-image.yml`.** workflow_dispatch needs the workflow on the default branch, so a new workflow
  file couldn't be tried from this branch. Add `toolchain-cache` to `check_build`'s choices. It never builds an image,
  pushes, signs or publishes.
- **It fetches patiently.** It fetches from the snapshot with per-file retries and backoff, resumes partial downloads,
  keeps what arrived, and has a job timeout of up to 300 min.
  - It must get through a server that returns 503 on some requests at about 44 kB/s. apt giving up after 3–5 retries
    per file is what failed today.
  - It may use apt with high `Acquire::Retries` (and apt's retry delay), or its own fetch loop. Either way the bytes
    are verified as in the trust model.
- **It learns the exact file set from the real install.**
  - Run the network route of `install-tools.sh` on a fresh runner: the update, both installs (the `--reinstall` one
    downloads even preinstalled packages), `dpkg-dev`/`python3-yaml` and `apt-get source edk2=…`. Collect every file
    apt fetched or used.
  - Do not hand-maintain a package list.
  - Say in the design note how runner-image drift is handled. A later runner image may need a dependency the mirror
    lacks: either the fill takes the full closure regardless of installed state, or consumers fall back (part C).
- **It builds and checks the mirror.**
  - Lay the files out as a mirror tree (`dists/<suite>/InRelease`, the index files InRelease names, `pool/…`) with a
    manifest: path, size, sha256, plus the runner's ImageOS/ImageVersion.
  - In the same job, prove it complete and valid. Run the mirror route into separate apt state dirs: `apt-get update`,
    `install --download-only` of the pinned set, `source --download-only`, and the same policy.
- **It saves the mirror,** and only after that proof passes, with `actions/cache/save` under an exact key from the
  sha256 of `toolchain.json` plus a mirror-format version. Use the same pinned commit as
  `.github/workflows/mod.yml:40`'s `actions/cache`. **Only this mode saves.** No other job ever writes the cache.
- **On a cache hit it touches and stops.** It restores first. If the key already exists and verifies, it ends early,
  so dispatching it doubles as a touch.
- **The negative proof.** In the fill job, run the mirror route against deliberately damaged copies, and show the
  refusal in the evidence:
  - a flipped byte in one Packages file;
  - a different InRelease (any other genuine one, or one with a flipped byte);
  - a missing .deb.

### C. Every consumer restores, then verifies

- Before each `bash os/ci/install-tools.sh` in `os-image.yml` (lines 231, 332, 487, 604, 722, 838 and 900), restore the
  cache with `actions/cache/restore`: exact key, no `restore-keys`, never fail on a miss.
- `install-tools.sh` takes the mirror route when a restored mirror is present and its manifest verifies. Otherwise it
  takes the network route, unchanged except for part A and the InRelease pins.
- If the mirror route can't complete (a missing file, a pin mismatch, an apt error), the script says so and retries
  the same step on the network route. The evidence must say plainly which route served the install and why.
  Never silently.
- Keep the reviewed step timeouts and the `ARESOS_APT_RETRIES`/`ARESOS_APT_TIMEOUT` knobs as they are. The mirror
  route makes the step fast. Don't grow timeouts unless the design note shows a need.
- **Evidence:** keep every current evidence file and add:
  - the route;
  - the mirror manifest (when used);
  - the three InRelease hashes as checked.

  `toolchain-sources.list` will show `file:` URIs on the mirror route. Record the original snapshot URL beside it.
  `firmware_contract.py`'s `source_origin` text must stay true; update the text if it no longer is.

### D. Eviction (`mac-capacity`'s note)

GitHub evicts a cache entry after 7 days without use, and caches made on `main` are the ones every branch can
restore. Provide both:
- **A weekly touch on `main`:** a small scheduled workflow that restores the exact key. A miss fails visibly and says
  "dispatch `check_build=toolchain-cache` on main". A separate small file is fine here: schedules run from `main`
  only, and it can't be tried from this branch. Mark it untested in the report.
- **A plain line before releases:** the release and dry-run jobs' evidence says whether the cache hit.

## Bound files and tests

- **The pending rebind:** `.github/workflows/os-image.yml` is bound, so record its row with
  `python3 reviews/27-first-update-release/rebind.py pending '367: the signed tool cache'`.
- **R29's baseline inputs:** `install-tools.sh` and `toolchain.json` are among them (`os/ci/release29_walk.py:36,42`),
  but this branch doesn't touch R29's branch.
- **Tests that pin the script's text and the steps:** `os/tests/test_release27.py:345-395` pins the install step's
  text, timeouts and env. Update its pins to the new script, keeping what they guard: three retries by default, the
  patience knobs, the reviewed timeouts.
- **New unit tests** (no apt on the laptop: skip what needs apt, and the hosted runs prove it):
  - the cache key;
  - manifest verification (a good, a missing, a wrong-size and a wrong-hash file);
  - the InRelease pin check;
  - the route choice and its fallback;
  - the index-target options;
  - that no job other than the fill saves the cache;
  - that every install site restores first.
- **Hosted proof on this branch,** dispatched after the push. The lead watches the runs; the builder stops after
  dispatching:
  1. `checks_only=true` green on the final head;
  2. `check_build=toolchain-cache` fills, verifies and saves, with the negative proof in its evidence. It may take
     hours while the server is slow; that's expected;
  3. `check_build=build` on the same head restores, takes the mirror route, finishes the install step in a few
     minutes, and builds green.

## Steps

1. **Design note** (Fable): `reviews/367-tool-cache/DESIGN.md`, one or two pages, committed and pushed. It covers:
   - the mirror layout;
   - how the fill learns and checks the file set;
   - runner drift;
   - the fallback rule;
   - the key;
   - the index targets kept;
   - the touch;
   - anything in this brief you'd change and why.

   Then return. Don't build yet.
2. **Read:** the lead reads the note, and a fresh Opus agent reviews this brief and the note together (READY or NOT
   READY). The builder gets both.
3. **Build** (the same Fable agent, continued): code, tests, the rebind row, local tests green
   (`python3 -B -m unittest` for the touched os/tests modules plus `test_release27`). Push, dispatch checks_only and
   the fill on this branch, note the run ids in `reviews/367-tool-cache/PROGRESS.md`, and stop.
4. **The lead watches** the hosted runs. When the fill is saved, the lead dispatches `check_build=build` and reads
   every diff in `os/ci` and the workflow.
5. **A fresh Opus review** of the package (`REVIEW-1.md`), then fixes, rereads and green runs on the final head.

## Rules for this package

- `AGENTS.md` and the repo's `CLAUDE.md` apply. Read `~/ares-empire/EMPIRE.md` first.
- In anything committed, write "the owner", never his name. If the privacy check blocks a push, fix the commits;
  never `--no-verify`.
- Never push to `main`, never force-push, never amend after a push.
- **On the laptop:** no sudo, apt, podman, QEMU, rpm-ostree or bootc. It's an AresOS (Fedora-based) machine without
  apt anyway. `curl` to snapshot.ubuntu.com is fine, for example to fetch the three InRelease files and record their
  hashes; expect slowness and 503s, and retry.
- Never touch R29's branch `pkg/331-release-29` or its worktree `~/AresOS-331`.
- Hosted runs: dispatch, note the run ids, stop. Don't wait on them inside your turn; the lead watches and continues
  you with the results.
- Commit trailers name the model (Claude Fable 5.2).
- **Review bar:** fix what could let an unverified byte reach the runner, break a release job, or make a route lie in
  its evidence. File low-harm edge cases as known limits.

## Known limits (expected; confirm or extend)

- **The cache can't be filled while the server is fully down.** The first fill needs the snapshot to serve every
  needed file at least once, however slowly. The fallback, a copy fetched on the laptop and attached to the public
  repo, is publishing and needs the owner's OK. It's not part of this package.
- **GitHub's own cache service can fail or evict.** The network route then runs as today.
- **Runner hosts stay host inputs,** as `toolchain.json`'s `host_exceptions` already say.

## After the merge

- **Fill `main`:** the lead dispatches `check_build=toolchain-cache` on `main`, so every branch can restore the cache.
- **R30:** cut from a `main` that has this.
- **R29 (only if decided Tue 1 Dec 08:00 CET):** port the package onto R29's cut base, with checks, a baseline rerun
  (`install-tools.sh`, `toolchain.json` and the workflow are bound baseline inputs), a caps commit and the dry run.
  This is the documented recut path.

## Decided by the lead (2026-11-30, after DESIGN.md and BRIEF-REVIEW-1)

`reviews/367-tool-cache/DESIGN.md` is part of this brief. Where it and the sections above differ, the design wins,
except where this section says otherwise. BRIEF-REVIEW-1 said READY with one must-fix. All of the following apply:

1. **The storage: option A, a workflow artifact.** No job restores an Actions cache (design, top section). Fetch and
   unpack as in design §5.
2. **M1, as the reviewer wrote it.** A consumer first runs the mirror route's download-only proof in its own apt state
   with an empty archives directory: update, both installs download-only, the dpkg-dev/python3-yaml call, source. It
   falls back to the network route only if that proof fails. Once the first real install from the mirror has begun,
   any failure fails the job. The route line is `route=mirror` or `route=network reason=…`, never a mix.
3. **S1–S6, all of them:**
   - S1: `--error-on=any` on every `apt-get update`. The fill sets its own long timeouts and many retries, because the
     runner image sets 1 retry and 15 s.
   - S2: an empty, separate archives directory per route and per proof.
   - S3: falls away with item 4.
   - S4: pin the fetch step in tests.
   - S5: keep `toolchain-cache` out of the check-build job, and update `test_release28`'s token assertion in the same
     commit.
   - S6: laptop unit tests for the tar reader, the zip read, the pin check (including a lists dir with only
     `Release`) and the artifact selection.
4. **No stage 2 (closure) in this package.** Ship the learned set. Drift is a known limit, and the network fallback
   covers it while the server works. Add the closure later if drift bites.
5. **Choosing among artifacts:**
   - Only candidates whose producing run is this repository's (not a fork's), from `.github/workflows/os-image.yml` or
     the renewal workflow, with event `workflow_dispatch` or `schedule`, not expired.
   - Try the newest first, then up to three in all. The first that passes the strict reader, the manifest and the pins
     wins.
   - A decoy then costs nothing, not even the mirror route.
6. **Retention, while the owner decides (board T669).** May a standing copy of Ubuntu's packages be downloadable from
   the public repo? Until he answers, every upload keeps `retention-days: 3`. That's the class the resolve mode's
   evidence already uploads, Fedora RPMs included.
   - Make the retention one constant in `os/ci/toolchain_mirror.py`.
   - The renewal workflow runs daily and re-uploads when less than half the retention remains.
   - If the owner says yes, the lead raises the constant to 90 in a follow-up commit.
7. **No job gains a permission.** Only the fetch step holds `GH_TOKEN`; the install step holds no token.
8. **Keep the baseline's evidence.** Before 2026-12-03, copy run 46340818078's toolchain evidence (the text files
   §6 compares against) into `reviews/367-tool-cache/evidence/`.
9. **Rebind:** `os-image.yml` and `os/tests/test_ci_api_permissions.py` are both bound. Run `rebind.py pending` once,
   after the last change to either.
10. **Builder:** a fresh Fable 5.2 agent, given this brief, the design and the review. It keeps `PROGRESS.md`
    current. If its context passes about 250k tokens, it stops at a clean commit with "left in order".
11. **The owner's answer on retention (board T669, 2026-11-30): "Yes, standing copy".** The retention is 90 days, set by
    the lead after the build step.
