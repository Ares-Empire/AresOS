# 368b: the image's locked Fedora packages come from our own copy

**Goal:** an AresOS image builds with exactly the packages in `os/packages.lock.json`, whatever Fedora has replaced since.
New package versions arrive when we choose them.

**Why now:** Fedora replaced two locked Java packages on or before 2026-12-02, so a build from `main` should stop at the
package download. Release 30 can't be built until this is in.

**Design:** `reviews/councils/2026-12-02-package-lock/VERDICT.md`. Read it first, then `QUESTION.md` for the facts. The
members' files hold the failure scenarios behind each check. Where they differ from the verdict, the verdict counts.

## Step 1: the store

A data-only OCI image in the private release package that exists already, `ghcr.io/ares-empire/aresos`, under a tag of its
own (`lock-…`). It holds the RPMs of one lock and
nothing else.

1. **A hosted job fills it.** Add `check_build=package-store` to `os-image.yml` with its own job. It is the only new job with
   `packages: write`; today's writers stay as they are. It has `contents: read`, no `id-token`, and no other secret than the
   job token.
   - **The choice selects this job and no other.** Today's conditions would also start `check-build`, and with other inputs
     `checks_only`, `rehearsal` or `switch`. Update each of them (`os-image.yml:127,226,264,1437,1511`). Mixed inputs, tags
     and release branches select no job.
   - **Its own guard:** `workflow_dispatch`, the repository `Ares-Empire/AresOS` and a branch ref. A fork selects nothing.
   - **No run before review.** Step 1's code gets its review before its first dispatch, because that run writes to the
     registry.
2. **Where each file comes from**, in this order:
   - the store digest that `os/Containerfile` pins, if it has the file. A Containerfile that names no store (the first run, or
     a refill after a loss) has no old store to ask. If it names one, a failed pull of it is a failure;
   - Fedora's live `fedora` and `updates` repos, by exact NEVRA, without `--resolve`;
   - Fedora's updates archive, at the fixed address the labwc stage already uses, for a file the live repos don't have;
   - `updates-testing`, only for the pinned Deskflow NEVRA, as `deskflow_repos throwaway` does today.

   A failed query is a failure. It is never read as "the file isn't there". Each file is fetched from the repo that was
   reported to have it. If no source has a pin, the job names that pin and stops before the push.
3. **Checks before the push**, for every file: sha256 against the lock before any RPM tool opens it, then the full NEVRA with
   epoch and architecture, and a valid signature by Fedora 44's primary key (`36F612DCF27F7D1A48A835E4DBFCF71C6D9F90A6`), in
   a keyring that holds only that key. The set is exactly the lock's. Step 2 uses the same checking code.
4. **The push.** Build the image once and push it with its digest preserved. Read the digest back from the registry and
   compare. The tag is `lock-<first 12 hex digits of the lock file's sha256>-<run id>-<run attempt>`, for people to read. If
   that tag exists, the job stops before the push. The job never creates a package: a package the API can't show, or one that
   isn't private, stops it before anything is pulled or built. Builds use only the digest. Nothing is ever overwritten or
   deleted.
5. The job prints the digest and where each file came from. The token is used only in the steps that pull the old store and
   push the new one, through an auth file outside the checkout that is deleted afterwards, also on failure
   (`os/ci/registry_auth.py` shows the pattern).

**Stop after step 1's code and report.** After its review, the lead dispatches the run and checks three things: the package is
still private, an anonymous pull is refused, and the digest matches. Then step 2 starts.

**Why the release package and not one of its own** (review 1, 2026-12-03): GitHub's documentation says a package that a job
token creates takes the visibility of the repository. This repository is public, and a public package can't be made private
again. The release package is private, this repository's jobs already read and write it with the job token, and everything
that uses it names an exact digest. Nothing lists, moves or cleans up its tags.

- **One visibility for the whole package.** If the owner ever makes the images public, the stored RPMs become public with them.
  They are Fedora's own packages and may be passed on.
- **Nothing resolves a release or the store by tag.** The pull script in step 2 takes only the digest from `os/Containerfile`.

## Step 2: the build uses it

1. **The stage.** `os/Containerfile` names the store by digest as a stage. Bazzite stays the first `FROM`. The `packages`
   stage mounts the store's files read-only, at a path of their own, in the existing `RUN`. `build.sh` deletes
   `/tmp/ares-rpms` at the end (line 620), so the mount can't be there. No RPM from the store may end up in a layer: add that
   to the existing layer scan.
2. **The pull.** One script pulls the exact digest into the storage the build uses. The build runs as `sudo podman build`, so
   the pull is rootful too. It checks the digest and removes its auth file before `podman build` starts, also on failure. It
   runs in a step of its own, the only one that gets the job's `packages: read` token for this. The build step gets none.
   - `build`, `bench`, `control` and `deskflow` call it. Release 30's jobs will call the same script. Builds of only the mod
     or labwc stage work without the store.
   - `podman build` gets an explicit `--pull=missing`, so the public stages are still fetched on a fresh runner.
   - A build without the pulled store stops with a message that names the script.
3. **The install.** `os/build.sh packages` no longer asks any Fedora repo. It checks the mounted files as in step 1.3 and
   refuses links, extra files and missing files. Then it runs today's `dnf5 install` with today's flags, on the mounted files
   and Chrome. The lock's copy in the image keeps its format and order.
4. **Release refuses a Deskflow that only reached testing.** A Fedora signature doesn't show that. Put a reviewed receipt next
   to the Deskflow pin: the NEVRA, the sha256 and the hosted run that found this exact file in stable `updates`. For today's
   pin that is run `46495770925` (`reviews/321-deskflow-image/PROGRESS.md`, around line 1233). A `release` build needs a
   receipt that matches the lock's Deskflow row. A `throwaway` build goes on without one and says so. No other package can
   come from testing. The receipt writes the epoch (`deskflow-0:1.27.0-…`) and the lock leaves it out, so a missing epoch
   counts as 0 in the comparison.
5. **What the install changed.** Compare the installed packages before and after, at `os/build.sh:614`: after the Chrome and gh
   keyrings are restored and before the labwc swap, which keeps its own check.
   - Added: every locked package plus Chrome, and nothing else. gh and Prism are unpacked, not installed as RPMs.
   - Removed: only an older version (by RPM's own version order) of an added package with the same name and architecture. The
     recorded preview shows 11 of them (`reviews/23-minecraft-starts/runs/resolve-43466199049/candidate.txt:153-200`).
6. **Resolve stays live.** `resolve` and `resolve-deskflow-stable` keep using live Fedora data, and `os/deskflow-rpm.sh` keeps
   working for both. Fix the probe in `check-resolve.sh` that writes `MISSING` when the query itself failed, and don't let an
   unavailable repo be skipped. Add one way to renew a pin that Fedora still serves: `os/ci/renew.txt` lists the NEVRAs to
   replace (empty on `main`), and resolve requests those by name and architecture, exactly as it does for a vanished pin.
   Deskflow isn't listed there: resolve always takes its exact pin from `os/deskflow-rpm.sh`.
7. `os/README.md`: replace the paragraph on vanished pins with the renewal below and with how to restore a lost store.

## How a pin is renewed afterwards (for `os/README.md`)

1. Before each cut, the lead compares the installed versions with Fedora's stable ones and its security advisories, and notes
   "renew" or "not now, because …" for each difference.
2. The lead lists the pins to replace in `os/ci/renew.txt` on a branch and runs `check_build=resolve`, which proposes the new
   rows. The lead commits the reviewed rows and empties the list again.
3. `check_build=package-store` on that branch fills a new store. The old one stays.
4. The same pull request changes the lock and the digest in `os/Containerfile`. A new Java may need tests that name the old
   rows (`os/tests/test_r29_image.py`, `os/tests/test_release28.py`).

**Deskflow** goes the other way round: first set the new pin in `os/deskflow-rpm.sh`, then run `resolve-deskflow-stable` for
its receipt, then fill the store. The same pull request updates its check in `os/ci/image-checks.sh`.

**If the store is ever lost,** restore the deleted version in the package's settings on GitHub (possible for 30 days).
Otherwise a branch whose Containerfile names no store fills a new one, and its digest is reviewed like a renewal. If a pin is
gone everywhere, renew it. Nobody keeps an exact copy outside GitHub: that would need one more personal token.

## Out of scope

- Any change to the 32 pins. This package only changes where they come from; renewing Java is the next step.
- The lock's format, the manifest in the image, historical release checks, the labwc stage and its inputs, Chrome, gh and
  Prism.
- Release 30's own jobs (`linux-aresos`). Their dry run is the first hosted `release`-mode build from the store. Release 30 is
  published only after that dry run passed with the same pull script. For the store, the only difference between `release`
  and `throwaway` is the receipt (2.4), which the tests cover.

## Acceptance

- **Tests without network** (`os/tests`), each on small made-up RPMs or stand-ins:
  - refused: a changed byte, another NEVRA, another epoch or architecture, an unsigned file, a valid signature by another
    key with a matching sha256, an extra file, a missing file, a link;
  - refused in `release` and accepted in `throwaway`: a Deskflow row without a matching receipt. Accepted in `release`: today's
    real receipt with today's real lock row;
  - refused after the install: a locked package that isn't installed, a package nobody locked, an unexpected removal;
  - a failed repo query stops the store job and the resolve probe;
  - the workflow: the store job is the only new job that can write packages, and no other job's permissions changed. Its
    choice starts exactly that job, and mixed inputs, tags, forks and release branches start none.
- **Hosted:** the store run (the lead dispatches it); then `check_build=build` on the final head, whose log names the store's
  digest and all 32 checked files; then `checks_only`. Dispatch one at a time, note the ids, and don't watch them.
- **The installed packages are the same as before.** Compare this build's `packages.txt` with the one in the signed R29 image
  (`os/manifest/releases/29.json`). Only Deskflow, `libportal` and labwc's `aresos1` to `aresos2` may differ.
- After the last edit to a bound file, run `python3 reviews/27-first-update-release/rebind.py pending '<note>'`, then the
  modules that read the bound files.
- Report as in `AGENTS.md`.

## If unsure

Refuse rather than install a byte that isn't the pinned one. Never fall back to a live repo in a build. Ask through PLAN-GAP.

## Review

- **Plan check:** done (`reviews/368b-package-store/PLAN-CHECK-1.md` and `-2.md`); the brief has their points.
- **After the build: full review.** This is a supply-chain input and a job that can write packages. One finder from each
  family; each blocking or material finding is checked by a fresh agent of the other family.
- `linux-aresos` reads the `os/` and workflow diff before the merge.

**Model:** chosen when the build starts, from what both weeks allow then, and noted in the report.
