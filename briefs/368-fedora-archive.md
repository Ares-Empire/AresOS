# 368: the labwc stage survives superseded Fedora updates

**Goal:** an AresOS image build keeps working when Fedora supersedes an update that the labwc stage pinned. These
stay identical:
- the pinned inputs, byte for byte (same sha256, same Fedora signature);
- the package versions;
- labwc's binary pins.

The locally built labwc RPM already varies outside those binary pins (`stage.py:44`). This package changes nothing
there.

**Status:** drafted 2026-12-01 by `linux-desktop`. `linux-aresos` owns `os/`, asked for this package (2026-12-01
14:15) and agreed to the archive route (14:20). It reads every `os/` diff before the merge. Board brief 368.

**Scope was cut after the plan check.** The plan check (Codex `gpt-6.2-sol`, 2026-12-01) answered COUNCIL-NEEDED.
Its reason was the first draft's second part: adding Fedora's whole updates archive to `dnf5 download --resolve` for
`os/packages.lock.json`. That changes the solver's inputs, and no priority or cost turns it into a pure fallback. It
found the labwc route byte-equivalent and signature-equivalent. The package-lock part is now its own follow-up (see
"Out of scope"), and this brief covers only the labwc route, which is what fails today.

## Why now

Every image build has failed since today, 2026-12-01, between about 10:00 and 13:06 UTC. B321b's check build
46643325448 stopped in the labwc stage:

```
LABWC_REFUSED could not download https://kojipkgs.fedoraproject.org/packages/selinux-policy/44.11/1.fc44/data/signed/6d9f90a6/noarch/selinux-policy-44.11-1.fc44.noarch.rpm (curl exit 22)
```

The 09:42 UTC run 46619150712 still built. The lead checked these facts on 2026-12-01 at about 14:10 CET:

- **What Koji removed.** Koji's `data/signed/` folder for `selinux-policy-44.11-1.fc44` is now empty, but the
  unsigned build is still there. Koji removes the signed copies of an update once it has been superseded, so the
  comment at `os/labwc/stage.py:441` ("Koji, which keeps every build's files") is wrong for signed copies.
- **How much of the lock is affected.** `os/labwc/labwc.lock.json` has 306 signed Koji URLs. A HEAD request to each
  found 304 still there. The two that are gone are `selinux-policy-44.11-1.fc44.noarch` and
  `selinux-policy-targeted-44.11-1.fc44.noarch`.
- **What Koji answers a GET with** (13:18 UTC, curl without `-L`):
  - **The two missing files:** `404`, with no redirect.
  - **A pin Koji still has:** `200`, with no redirect.
  - **The archive, for both files:** `200`, with no redirect.
- **Fedora's updates archive keeps the same bytes.** The archive keeps every update's signed RPMs for the release's
  lifetime. It is the repo dnf uses to downgrade.
  - Its metadata (`https://fedoraproject-updates-archive.fedoraproject.org/fedora/44/x86_64/repodata/`) lists both
    packages with the exact sha256 in our lock (`a7bafbe7…` and `b6f9af60…`).
  - Both files download from `https://fedoraproject-updates-archive.fedoraproject.org/fedora/44/x86_64/<file name>`
    with those digests.
  - `rpmkeys -K` against `RPM-GPG-KEY-fedora-44-primary` says "digests signatures OK" (header key `6d9f90a6`).

## What to build

1. **Fetch from the archive when Koji no longer has the file.** In `fetch_inputs` (`os/labwc/stage.py:226-240`),
   fetch each build dependency from its locked Koji URL first.
   - **When the fallback runs.** Only when the download from the locked Koji URL fails with curl exit 22 and that
     URL itself answers HTTP 404 or 410. Fetch it again from Fedora's updates archive under the same file name.
   - **No redirects on either fetch.** Read the status from the locked URL itself, without `-L`: a followed redirect
     would report its target's status. Koji and the archive both serve these files directly (see "Why now").
   - **Every other Koji failure stops the build without trying the archive.** That covers a network or transport
     error, even one that carries an HTTP status; a timeout; any other HTTP status; a redirect; and a file that
     downloads but fails `check_dependency` (wrong sha256 or wrong NEVRA).
   - **`fetch` must learn the HTTP status.** Today it only sees curl's exit code. Curl's
     `--write-out '%{http_code}'` is one way.
   - **The archive address is fixed.** `https://fedoraproject-updates-archive.fedoraproject.org/fedora/<release>/<arch>/<file name>`
     is one constant beside `KOJI`. The host is never read from the lock, the environment or a flag.
   - **`<release>`** comes from the locked base's `fedora-release-common` entry in `lock['base']['packages']`
     (`fedora-release-common-44-18.noarch` today, so `44`). The base reference is a digest and carries no release
     field, so this entry is the authority.
     - There must be exactly one such entry, with a numeric version. Otherwise the stage refuses.
     - Before it builds the archive URL, the stage checks the dependency's dist tag (`fcNN`, read from the Release
       field of its locked NEVRA) against that version, and refuses on a mismatch.
   - **`<arch>`** is the build's architecture (`x86_64`). `noarch` packages are in each architecture's folder.
   - **The archive's file gets the same checks.** `check_dependency` runs unchanged: the locked sha256, then the
     NEVRA. Install keeps dnf's `localpkg_gpgcheck` with every repo disabled (`os/labwc/install-inputs.sh`).
   - **A failure names both URLs.** If the archive's file fails a check, or the archive download fails, the stage
     refuses and names the Koji URL and the archive URL.
   - **No other route.** No other fallback, never a live repo, never a newer build.
   - **Every pin's route in the output.** Print the route each pin took: `LABWC_INPUT_KOJI <nevra>` or
     `LABWC_INPUT_ARCHIVE <nevra>`. The summary line counts both.
   - **The source package is unchanged.** `lock['source']` is an unsigned `.src.rpm` from the Koji build. It is not
     a signed copy and isn't removed this way.
   - **Correct the comment on `koji_url`** (`stage.py:441`). `resolve` keeps writing Koji URLs into the lock, since
     the archive address can be derived and doesn't need storing.
2. **Tests** (`os/tests/test_labwc_stage.py`). Stub the downloads; unit tests never touch the network.
   - Koji serves the pinned bytes: the archive is never asked.
   - Koji answers 404, or 410, and the archive serves the pinned bytes: accepted, and the route is printed.
   - Koji answers 503, or curl fails with no HTTP status, or with a transport error that carries a status: refused,
     and the archive is never asked.
   - Koji redirects to a URL that answers 404: refused, and the archive is never asked.
   - Koji answers 200 with the wrong sha256, or a different NEVRA: refused, and the archive is never asked.
   - Koji answers 404 and the archive serves other bytes, or fails: refused, naming both URLs.
   - A pin whose `fcNN` differs from the base's `fedora-release-common`: refused.
   - No `fedora-release-common` entry, two of them, or one with a version that isn't a number: refused.
   - The archive URL is built only from the fixed host, the release, the architecture and the file name.
   - Extend the existing fake curl (`test_labwc_stage.py:65`) to report HTTP statuses and redirects, rather than
     adding a second stub.
3. **Evidence on a hosted check build.**
   - **Dispatch:** `check_build=deskflow` on the final head. Its labwc stage needs the archive for the two
     `selinux-policy` pins, so it exercises the real fallback.
   - **The log must show:**
     - a route for every pin;
     - at least one verified archive hit, which today should be the two `selinux-policy` pins (Koji may have dropped
       more by the time this runs);
     - every later check in the labwc stage passing.
   - **The same stages as release.** `check_build=deskflow` runs the same labwc stages a release does
     (`os/Containerfile`, `os/ci/check-build.sh`).
   - **Also dispatch `checks_only=true`.** The workflow keeps one pending run per branch: dispatch one, wait until it
     shows `in_progress`, then dispatch the other.
   - **Then stop.** Note both run ids and the head SHA in the report. The lead watches the runs and records both
     conclusions against the tested code SHA.

## Out of scope

- **`os/packages.lock.json` (follow-up 368b).** Its 32 image packages download from the live `fedora` and `updates`
  repos (`os/deskflow-rpm.sh:4`, `os/build.sh:352-377`). The first locked package that Fedora updates will break
  builds the same way.
  - The plan check's direction: fetch the locked RPMs by exact NEVRA (with epochs and multilib), use the archive
    only for pins that are missing, keep the full lock comparison and the signature-checked install with every repo
    disabled, and keep the archive out of `fedora_repos` and every resolve mode, with tests.
  - That is its own design, and it goes to a council first. The lead leaves it on the board.
- **Storage of our own for RPMs:** no Actions-cache mirror, RPM artifact or release asset. The workflow's existing
  evidence artifact stays as it is.
- **Re-pinning anything.** The lock stays byte for byte as it is. The labwc build root doesn't change, so labwc's
  evidence from 311 and B321 stays valid.
- Other inputs: Chrome, gh, Minecraft, the mod, the base image, and the Ubuntu tool mirror (B367).

## Why the archive, not our own copy

`linux-aresos` first preferred a durable copy of our own (the B367 pattern) and then agreed with the archive
(2026-12-01 14:20). The plan check found deferring such a cache reasonable.

- **The archive covers this class of failure.** What breaks us is Fedora clearing out superseded updates. The archive
  exists to keep exactly those files, and Fedora runs it for the release's lifetime. It closes the class with no
  storage, seeding or renewal of our own, and because it serves the same bytes, verification is identical.
- **What our own copy would add is outage protection** (Koji and the archive down together). If Fedora outages ever
  fail builds, a B367-style cache goes in front of both routes.

## Acceptance

- The unit tests above pass. Run modules by name, one at a time (`AGENTS.md`).
- The hosted check build passes on the final head, with the route evidence above, and `checks_only` is green.
- After the last edit to a bound file, run `python3 reviews/27-first-update-release/rebind.py pending '<note>'`. The
  active binding table decides which files count. Then run the modules that read the bound files.
- `reviews/368-fedora-archive/REPORT.md` follows `AGENTS.md`. Claude builders leave its text in
  `reviews/368-fedora-archive/PROGRESS.md` or their last message, and the lead commits it.

## If unsure

Refuse rather than take a byte that isn't the pinned one. Never fall back to a newer build or a live repo. Ask through
PLAN-GAP.

## Review

**Plan check.** A fresh Codex plan check (the other family from this brief's Claude author) runs on this narrowed
brief before the build.

**Full review after the build.** This is a supply-chain input route on the release path:
- Finders from both families, a Codex context and a Claude agent.
- Each blocking or material finding is checked by a fresh agent of the other family than its finder.
- The reviewers also check `linux-aresos`'s two conditions: the archive is tried only on Koji 404 or 410, never
  after a mismatch; and the archive host is fixed.
- `linux-aresos` reads the `os/` diff before the merge.

**Model:** one fresh Claude agent on Opus 5.5, high effort, paid from the Claude week (`mac-capacity`, 14:20). Codex
is at 84% and kept for reviews.
