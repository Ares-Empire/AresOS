# Council question: where the image's 32 locked Fedora packages come from

Date: 2026-12-02. Convened by `linux-desktop` before brief 368b is written. The plan check of brief 368 asked for this
council (`reviews/368-fedora-archive/PLAN-CHECK-1.md`). There is no draft design: the council's job is to choose one, or
to say that a better one is missing from the list.

## The problem

The image build downloads the packages of `os/packages.lock.json` with one `dnf5 download --resolve` from Fedora's live
`fedora` and `updates` repos, then compares the result with the lock (`os/build.sh:352-377`, `os/deskflow-rpm.sh`).
Fedora's `updates` repo keeps only the newest build of a package. So the build breaks as soon as Fedora updates any
locked package that came from `updates`, although nothing in AresOS changed. Every check build, release and rehearsal
goes through this step.

`os/README.md:65-79` describes today's policy: the build stops, `check_build=resolve` proposes a lock that renews only
the vanished pins, and a person reviews it. That gives a new image content at a moment Fedora picks, for example in the
middle of a release rehearsal.

**It has happened again.** On 2026-12-02 the two Java pins left the live repos (below), so a build from `main` should
fail now. No build has run since; this is inferred from the repo metadata.

## Facts, observed by the lead on 2026-12-02, 22:17 to 22:21 CET, from the laptop

- **Live repos** (`dnf5 repoquery` on `fedora` and `updates`, release 44): 30 of the 32 pins are there. Missing:
  `java-25-openjdk-headless` and `java-25-openjdk-crypto-adapter`, both `1:25.0.5.0.8-3.1.fc44`. `updates` now has
  `1:25.0.5.1.2-1.1.fc44`.
- **Where the 32 pins come from:** 13 from the frozen `fedora` release repo, which does not change. 19 from `updates`,
  so 19 can vanish (two have).
- **Koji's signed copies** (`https://kojipkgs.fedoraproject.org/packages/<source>/<version>/<release>/data/signed/6d9f90a6/<arch>/<file>`):
  all 32 download with status 200, no redirect, and exactly the sha256 in our lock. Together they are 67.4 MB.
- **Koji drops signed copies of superseded updates** some time after the update is replaced. Brief 368 saw this on
  2026-12-01 for `selinux-policy-44.11-1.fc44`. How long after isn't known.
- **Fedora's updates archive** (`https://fedoraproject-updates-archive.fedoraproject.org/fedora/44/x86_64/`):
  - It has both missing Java files, with the locked sha256.
  - **It has no 32-bit packages.** Its `primary.xml` lists 29973 `x86_64` and 27005 `noarch` packages and no `i686`.
    Three of our pins are `i686`: `libblkid`, `libmount` and `libuuid`, all `2.41.6-1.fc44`.
  - It did not have `deskflow-1.27.0-1.fc44`, which is the current build in `updates`. It did have the other current
    64-bit and `noarch` `updates` builds among our pins. Whether and when Deskflow's appears isn't known.
- **Why the i686 pins exist:** `script` (`util-linux-script`) was only available as 2.41.6, so the lock moves the base's
  util-linux family from 2.41.5 to 2.41.6, including the base's 32-bit libraries
  (`reviews/21-everyday-account-and-chrome/REPORT.md`, around line 225).
- **What already exists for the labwc build stage:** package 368 fetches each of its 306 pins from a locked Koji URL and
  uses the archive only when that URL itself answers 404 or 410. It checks sha256 and NEVRA, then installs with every
  repo disabled and signature checks on (`os/labwc/stage.py`, `os/labwc/install-inputs.sh`).
- **What already exists for Ubuntu's tools:** package 367 keeps a verified mirror in GitHub's own storage
  (`briefs/367-tool-cache.md`, `reviews/367-tool-cache/`).

## Candidates (neither complete nor ranked)

- **A. Like the labwc stage:** the lock gets a Koji URL per package; release builds fetch those exact files, with the
  archive for what Koji dropped, and no longer ask dnf to resolve. The three i686 pins and Deskflow have no second source.
- **B. Live repos first, archive for missing pins** (the plan check's direction): exact NEVRAs without `--resolve`. The
  i686 gap is the same.
- **C. Our own verified copy** of the 67 MB, kept in GitHub's storage, in front of or behind A or B.
- **D. Keep the policy and make it cheap:** vanished pins are renewed on purpose, early and with little work, for
  example by a scheduled check that says which pins vanished.
- **E. Shrink the problem:** remove the reason for the i686 pins, or other pins that vanish often.
- Combinations, or something not on this list.

## What depends on it

Release 30 can't be built while a pin is missing. Whatever is chosen also decides how future releases take Fedora's
security updates.

## Read

- `os/build.sh` lines 352-430, `os/deskflow-rpm.sh`, `os/packages.lock.json`, `os/ci/check-resolve.sh` from
  "existing-lock-availability" on, `os/Containerfile` lines 18-50.
- `os/labwc/stage.py` (`download`, `archive_url`, `fetch_dependency`, `fetch_inputs`, `resolve`) and
  `os/labwc/install-inputs.sh`.
- `briefs/368-fedora-archive.md`, `reviews/368-fedora-archive/PLAN-CHECK-1.md`, `briefs/367-tool-cache.md` (trust model).
- Who else reads the lock: `os/ci/image-checks.sh`, `os/ci/check-image.sh`, `os/ci/release_diff.py`,
  `os/ci/image_diff.py`, `os/ci/verify_release.py`.
- `os/README.md` lines 60-96.

Say whether you read code, ran something, or reason from memory. If you have no network, take the facts above as given
and say which of them your answer rests on.

## Questions

1. **Which design, and why not the others?** Name the smallest one that keeps a frozen release buildable, with the same
   bytes, for as long as we need it. Say how long that is.
2. **The i686 pins and Deskflow.** What happens in your design when Koji has dropped them and the archive never had them?
3. **What must dnf still prove?** Today `--resolve` also shows that the locked set is complete on the pinned base. If the
   release build stops resolving, what catches a missing or extra dependency, and where?
4. **Trust.** Can any byte that isn't the pinned, Fedora-signed one reach the image in your design? Can any lookup now
   depend on a host, a redirect or an environment value it didn't depend on before?
5. **Security updates.** A lock that always rebuilds also makes it easy to ship an old Java forever. What makes renewing
   pins a deliberate, regular step, without building a large system for it?
6. **What else breaks?** Consider the modes `throwaway`, `release`, `resolve` and `resolve-deskflow-stable`, the readers
   of the lock's format, the release comparison with R29, and old branches.
7. **Proof.** Which tests and which hosted run would show that the fallback works, given that a normal build may never
   use it?
8. **Size.** One package, or a quick step now (R30 needs to build) and a later one?

## The bar

This is a supply-chain input on the release path, so a wrong byte in the image must be impossible within the checks we
have. It is also a hobby project with one laptop and one builder at a time. A build that stops with a clear message and a
short, known repair is acceptable if it is rare. New machinery needs a concrete failure that it prevents.

Report only what matters, most severe first, each point with a concrete sequence where it breaks.
