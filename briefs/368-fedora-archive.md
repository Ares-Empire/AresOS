# 368: pinned Fedora inputs survive superseded updates

**Goal:** an AresOS image build keeps working when Fedora supersedes an update we pinned. Every input stays exactly
the bytes we pinned: same sha256, same Fedora signature. Nothing changes in the image itself.

**Status:** drafted 2026-12-01 by `linux-desktop`. `linux-aresos` owns `os/` and asked for this package (2026-12-01
14:15). It reads every `os/` diff before the merge. Board brief 368.

## Why now

Every image build has failed since today, 2026-12-01, between about 10:00 and 13:06 UTC. B321b's check build
46643325448 stopped in the labwc stage:

```
LABWC_REFUSED could not download https://kojipkgs.fedoraproject.org/packages/selinux-policy/44.11/1.fc44/data/signed/6d9f90a6/noarch/selinux-policy-44.11-1.fc44.noarch.rpm (curl exit 22)
```

The 09:42 UTC run 46619150712 still built. These are facts the lead checked on 2026-12-01 at about 14:10 CET.

- **What Koji removed.** Koji's `data/signed/` folder for `selinux-policy-44.11-1.fc44` is now empty, while the
  unsigned build is still there. Koji removes the signed copies of an update once it has been superseded.
  `os/labwc/stage.py:441` ("Koji, which keeps every build's files") is wrong for signed copies.
- **What else in the lock is affected.** `os/labwc/labwc.lock.json` has 306 signed Koji URLs. A HEAD request each
  found 304 still there. Two are gone: `selinux-policy-44.11-1.fc44.noarch` and
  `selinux-policy-targeted-44.11-1.fc44.noarch`.
- **Fedora's updates archive keeps the same bytes.** It keeps every update's signed RPMs for the release's lifetime,
  and it is the repo dnf uses to downgrade. Its metadata
  (`https://fedoraproject-updates-archive.fedoraproject.org/fedora/44/x86_64/repodata/`) lists both packages with
  the exact sha256 in our lock (`a7bafbe7…` and `b6f9af60…`). Both files download from
  `https://fedoraproject-updates-archive.fedoraproject.org/fedora/44/x86_64/<file name>` with those digests, and
  `rpmkeys -K` against `RPM-GPG-KEY-fedora-44-primary` says "digests signatures OK" (header key `6d9f90a6`).
- **The image's own package lock has the same weakness.** The 32 packages in `os/packages.lock.json` (Deskflow,
  foot, greetd and the rest) are downloaded with `dnf5 download --resolve` from the live `fedora` and `updates`
  repos (`os/deskflow-rpm.sh:4`, `os/build.sh:352-377`). `updates` carries only the newest build of each package.
  So the first locked package Fedora updates breaks every build the same way, even though our lock still names
  bytes that exist in the archive.

## What to build

1. **The labwc stage tries the archive second.** In `fetch_inputs` (`os/labwc/stage.py:226-240`), each build
   dependency is fetched from its locked Koji URL first. Only when that download fails is it fetched from Fedora's
   updates archive for the same release and architecture, under the same file name.
   - **The release** comes from the NEVRA's `fcNN` dist tag, and must be the release of the locked base.
   - **The architecture** is the build's architecture: `noarch` packages are in each architecture's folder.
   - Write the archive address as one constant beside `KOJI`.
   - **Checks unchanged.** `check_dependency` runs exactly as before: the locked sha256, then the NEVRA. Fetching the
     same bytes means every later check stays the same, including dnf's `localpkg_gpgcheck` at install.
   - **No other route.** There is no other fallback, never a live repo, never a newer build.
   - **The output names the route.** It says which route each package took (for example
     `LABWC_INPUT_ARCHIVE <nevra>`), so the evidence shows it.
   - **The source package is unchanged.** `lock['source']` is an unsigned `.src.rpm` from the Koji build. It is not
     a signed copy and isn't removed this way.
   - **Fix the wrong comment.** Correct the comment on `koji_url` (`stage.py:441`). `resolve` keeps writing Koji
     URLs into the lock, because the archive address can be derived and doesn't need to be stored.
2. **The package lock can be downloaded from the archive too.** The image packages are downloaded with `dnf5
   download --resolve` in `os/build.sh`'s `packages` step. Add Fedora's updates archive as a third repo there.
   - **Its setup:** `gpgcheck=True`, the Fedora key the other repos use, and a lower priority, or a cost above
     `fedora` and `updates`, so that it serves only what they no longer have.
   - **Check before using a repo file.** If the base image ships Fedora's `fedora-updates-archive` repo file
     (`fedora-repos-archive`), use it. Otherwise define the repo inline with its URL and key. Say in the report
     which, and show the repo definition.
   - **Whatever dnf downloads still has to match the lock.** The existing check "Package resolution differs from
     reviewed packages.lock.json" (`build.sh:376`) compares every downloaded package's NEVRA and sha256 with the
     lock.
   - **Resolving a new lock never reads the archive.** The `resolve` and `resolve-deskflow-stable` modes, and
     `deskflow_repos`'s candidate check, pick new versions only from `fedora`, `updates` and the existing
     `updates-testing` rule. Only reproducing an existing lock may read it.
3. **Tests.**
   - **`os/tests/test_labwc_stage.py`:** Koji succeeds, so the archive is never asked. Koji fails and the archive
     serves the pinned bytes. Koji fails and the archive serves other bytes, or fails too, so the stage refuses with
     both URLs named. A release other than the base's is refused. Stub `fetch`; no network in unit tests.
   - **The archive repo in `build.sh`:** test it in the existing test module for that path, if there is one
     (`test_build_tools.py` or `test_check_build.py`). Show that `resolve` modes don't enable it.
4. **Evidence on a hosted check build.** Dispatch `check_build=deskflow` on the final head. The run must show:
   - `LABWC_INPUT_ARCHIVE` for the two `selinux-policy` packages and the Koji route for the other 304;
   - the labwc stage's existing checks passing;
   - the package-lock step matching the lock.

   Note the run id and head SHA in the report, then stop; the lead watches it. Also dispatch `checks_only=true`. The
   workflow keeps one pending run per branch, so dispatch one, wait until it shows `in_progress`, then the other.

## Out of scope

- **No storage of our own.** That means no Actions-cache mirror, artifact or release asset. "Why the archive" below
  explains why.
- **Re-pinning anything.** The lock stays byte for byte as it is. The labwc build root doesn't change, so labwc's
  evidence from 311 and B321 stays valid.
- Other inputs (Chrome, gh, Minecraft, the mod, the base image) and the Ubuntu tool mirror (B367).

## Why the archive, not our own copy

`linux-aresos` would have preferred a durable copy of our own, the B367 pattern. The lead weighed it and recommends the
archive for this package. The plan check and `linux-aresos`'s read can overrule that.

- **What breaks us is Fedora's clean-up of superseded updates.** The archive exists to keep exactly those files, run
  by Fedora, for the release's lifetime. It closes this class with no storage, seeding or renewal workflow of our
  own. Since it serves the same bytes, verification is trivially equivalent: the same sha256, and the same signed
  header dnf checks.
- **What our own copy would add is protection from Fedora outages:** Koji and the archive down at the same time.
  B367 was built because snapshot.ubuntu.com was failing GitHub runners for days. No Fedora outage has hit us yet.
- **Seeding our own copy is the hard part.** A workflow can't download bytes Koji no longer has. They would have to
  come from the archive anyway, or from the laptop's podman storage, where 19 copies matched the pinned sha256 on
  2026-12-01.
- **When that changes:** if Fedora outages start failing builds, a B367-style cache in front of both routes is the
  next step. It would then sit on top of this change, not replace it.

## Acceptance

- The unit tests above pass, with the modules run by name, one at a time (`AGENTS.md`).
- The hosted check build passes on the final head, with the route evidence above, and `checks_only` is green.
- After any edit under `os/ci` or `os/manifest`, run `reviews/27-first-update-release/rebind.py pending`. Then run
  the modules that read the bound files.
- `reviews/368-fedora-archive/REPORT.md` follows `AGENTS.md`. It includes the repo definition, the route evidence and
  anything that couldn't be checked.

## If unsure

Refuse rather than take a byte that isn't the pinned one. Never fall back to a newer build or a live repo for the labwc
inputs. Ask through PLAN-GAP.

## Review

**Plan check first.** This brief gets a plan check from Codex, the other family from the brief's author (Claude). The
check decides whether a council is needed.

**Then a full review.** This is a supply-chain input route on the release path. The finders come from both families,
and the other family than its finder checks each blocking or material finding. The builder is a Claude agent on Opus:
Codex is at 84% of its week and kept for reviews. So the single-family reviewer is Codex, and both families find.
`linux-aresos` reads the `os/` diff before the merge.

**Model:** Claude Opus 5.5, high effort. The brief is tight, and Fable gave no visible gain against a tight brief.
