# 368b: the image's locked Fedora packages come from our own copy

**Goal:** an AresOS image builds with exactly the packages in `os/packages.lock.json`, whatever Fedora has replaced since.
New package versions arrive when we choose them.

**Why now:** Fedora replaced two locked Java packages on or before 2026-12-02, so a build from `main` should stop at the
package download. Release 30 can't be built until this is in.

**Design:** `reviews/councils/2026-12-02-package-lock/VERDICT.md`. Read it first, then `QUESTION.md` for the facts. The
members' files hold the failure scenarios behind each check. Where they differ from the verdict, the verdict counts.

## Step 1: the store

A data-only OCI image in the registry, `ghcr.io/ares-empire/aresos-packages`, private. It holds the RPMs of one lock and one
record, `sources.json`.

1. **A hosted job fills it.** Add `check_build=package-store` to `os-image.yml` with its own job. Only this job gets
   `packages: write`. It has `contents: read`, no `id-token`, and no other secret than the job token. It runs only on a
   manual dispatch from a branch of this repo.
2. **Where each file comes from**, in this order:
   - the store digest that `os/Containerfile` pins, if there is one and it has the file;
   - Fedora's live `fedora` and `updates` repos, by exact NEVRA, without `--resolve`;
   - Fedora's updates archive, at the fixed address the labwc stage already uses, for a file the live repos don't have;
   - `updates-testing`, only for the pinned Deskflow NEVRA, as `deskflow_repos throwaway` does today.

   A failed query is a failure. It is never read as "the file isn't there".
3. **Checks before the push**, for every file: sha256 against the lock, full NEVRA with epoch and architecture, and a valid
   signature by Fedora 44's primary key (`36F612DCF27F7D1A48A835E4DBFCF71C6D9F90A6`), in a keyring that holds only that key.
   The set is exactly the lock's.
4. **`sources.json`** names, per file, the source that served it: `fedora`, `updates`, `archive` or `updates-testing`. A file
   carried over from the previous store keeps its earlier entry, with one exception: an `updates-testing` entry becomes
   `updates` once the live `updates` repo serves the same NEVRA and sha256.
5. **The same files give the same digest.** Fix times, owners and order. The job builds the image twice and refuses to push
   if the digests differ.
6. **The tag is the sha256 of the lock file**, for people to read. Builds use only the digest. If the tag already exists with
   another digest, the job stops.
7. The job prints the digest and the source of each file. The token is used only in the steps that pull the old store and
   push the new one, through an auth file outside the checkout that is deleted afterwards (`os/ci/registry_auth.py` shows
   the pattern).

**Stop after step 1 and report the run.** The lead checks that the package is private and that its digest is right before
step 2 starts.

## Step 2: the build uses it

1. `os/Containerfile` names the store by digest as a stage. The `packages` stage mounts its files read-only in the existing
   `RUN`. No RPM from the store may end up in a layer.
2. The host pulls the store before the build, into the storage the build uses, with the job token in a temporary auth file
   that is gone before `podman build` starts. Put this in one script that `check-build` calls. Release 30's jobs will call
   the same script. A build without the pulled store stops with a message that names the script.
3. `os/build.sh packages` no longer asks any Fedora repo. It checks the mounted files as in step 1.3, reading each file's
   sha256 before any RPM tool opens it and refusing links, extra files and missing files. Then it runs today's
   `dnf5 install`, unchanged.
4. **Release refuses testing.** In a `release` build, every file's `sources.json` entry must be `fedora`, `updates` or
   `archive`. A `throwaway` build accepts `updates-testing` for the pinned Deskflow only and says so.
5. **What the install changed.** Compare the installed packages before and after (`/tmp/base-packages.txt` is the "before").
   Added: exactly the locked packages plus Chrome. Removed: only an older package with the same name and architecture as an
   added one. The labwc swap keeps its own check.
6. `resolve` and `resolve-deskflow-stable` stay on live Fedora data. Fix the probe in `check-resolve.sh` that writes
   `MISSING` when the query itself failed.
7. `os/README.md`: replace the paragraph on vanished pins with how a pin is renewed (below) and how to make the store again.

## How a pin is renewed afterwards (for `os/README.md`)

1. Before each cut, the lead compares the installed versions with Fedora's stable ones and its security advisories, and
   notes "renew" or "not now, because …" for each difference.
2. `check_build=resolve` proposes the new lock rows. The lead commits the reviewed rows.
3. `check_build=package-store` on that branch fills the new store. The old one stays.
4. The same pull request changes the lock and the digest in `os/Containerfile`. The normal checks and reviews follow.

## Out of scope

- Any change to the 32 pins. This package only changes where they come from; renewing Java is the next step.
- The lock's format, the manifest in the image, historical release checks, the labwc stage and its inputs, Chrome, gh and
  Prism.
- Release 30's own jobs (`linux-aresos`). Their dry run is the first `release`-mode build from the store.

## Acceptance

- **Tests without network** (`os/tests`), each on small made-up RPMs or stand-ins:
  - refused: a changed byte, another NEVRA, another epoch or architecture, an unsigned file, a valid signature by another
    key with a matching sha256, an extra file, a missing file, a link;
  - refused in `release` and accepted in `throwaway`: Deskflow from testing. Refused in both: any other file from testing;
  - refused after the install: a locked package that isn't installed, a package nobody locked, an unexpected removal;
  - a failed repo query stops the store job and the resolve probe;
  - the workflow: only the store job can write packages, and no other job changed its permissions.
- **Hosted:** the store run; then `check_build=build` on the final head, whose log names the store's digest and all 32 checked
  files; then `checks_only`. Dispatch one at a time, note the ids, and don't watch them.
- **The installed packages are the same as before.** Compare the package list from this build with the one in R29's
  manifest. Only Deskflow, `libportal` and what `main` changed since R29 may differ.
- After the last edit to a bound file, run `python3 reviews/27-first-update-release/rebind.py pending '<note>'`, then the
  modules that read the bound files.
- Report as in `AGENTS.md`.

## If unsure

Refuse rather than install a byte that isn't the pinned one. Never fall back to a live repo in a build. Ask through PLAN-GAP.

## Review

- **Plan check:** a fresh Codex context on this brief, before step 1.
- **After the build: full review.** This is a supply-chain input and a job that can write packages. One finder from each
  family; each blocking or material finding is checked by a fresh agent of the other family.
- `linux-aresos` reads the `os/` and workflow diff before the merge.

**Model:** chosen when the build starts, from what both weeks allow then, and noted in the report.
