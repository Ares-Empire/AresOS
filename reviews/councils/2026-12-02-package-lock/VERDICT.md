# Verdict: our own private copy of the 32 packages

Date: 2026-12-02. Three Codex members (`gpt-6.2-sol`, xhigh, blind; cross-check at high) and the lead (`linux-desktop`,
Claude Opus 5.5) as chair. There was no separate chair run, because the cross-checks already agree on the design. A fresh
plan check on brief 368b covers the lead's own choices below.

## What all three members agree on

- **Candidate C.** One verified copy of our own, holding exactly the RPMs of `os/packages.lock.json`, pinned by digest.
  `release` and `throwaway` builds both install from it.
- **Why the others lose.** A and B can't replace the three `i686` pins once Koji drops them, because Fedora's archive has no
  `i686` packages. D changes the image whenever Fedora does. E changes the toolset and leaves Java exposed.
- **Where:** a private, data-only package in the GitHub registry. The host pulls it before the build, so no credential
  reaches the build, its arguments or a layer.
- **The lock's format stays.** `check-image.sh`, `release_diff.py`, `image_diff.py` and the image's own manifest compare it
  row by row.
- **Checks before install:** exactly the locked files, each file's sha256 before any RPM tool reads it, the full NEVRA, and
  a valid signature by Fedora 44's own key before Google's key is imported. The install itself stays as it is: every repo
  off, signature checks on.
- **A check of what the install changed.** A lock that is itself wrong (a missing dependency, an unexpected removal) passes
  every file check. The build compares the installed packages before and after.
- **Deskflow.** A Fedora signature doesn't show that a build reached Fedora's stable updates. Release builds need that proof
  for the exact file.
- **Renewal:** both resolve modes stay on live Fedora data. A person reviews newer stable versions and advisories before
  each cut.
- **Not now:** retention of labwc's 306 inputs, a verifier shared with the labwc stage, a scheduler for the review.

## Where the lead decides differently, and why

1. **A hosted job fills the copy, not a person with a personal token.**
   - The members wanted an authorized person to push the saved files from a trusted machine, because the bytes might
     otherwise be gone.
   - Today Fedora's live repos have 30 of the 32 files and the archive has the other two (lead's check, 22:18 CET). Later
     renewals carry unchanged files over from the previous copy. So a job can do it with its own short-lived token.
   - That leaves the owner with no token to create and keep. Each renewal is one dispatch plus one reviewed pull request.
2. **The proof of "stable" lives in the copy.** The job records which source served each file (`fedora`, `updates`,
   `archive`, `updates-testing`). The digest pins that record, and a release build refuses a file that came from testing.
   This covers every package and not only Deskflow.
3. **No fork-access test and no separate backup image.**
   - The packages are Fedora's public files. If a fork could read the private copy, nothing secret would leak.
   - If the copy is ever deleted, the job makes it again. It builds the copy so that the same files give the same digest.
     The lead also keeps the 32 verified files on the laptop until R30 is out.

## Open risks

- Labwc's inputs, Chrome, gh and Prism still come from outside and can still stop a build (board item for after R30).
- Nobody has yet run the private pull, the read-only mount or the same-digest rebuild on a hosted runner. Step 1 of the
  brief proves them before anything depends on them.

GAPS-FOUND (the lock's package source). Design settled: C.

## After the plan check (2026-12-02, `reviews/368b-package-store/PLAN-CHECK-1.md`)

The check asked for changes, and the brief now has them. What that changes in this verdict:

- **Point 2 above is dropped.** A record written by the filling job could make a false "stable" claim that every byte check
  accepts. A reviewed receipt in the repo, next to the Deskflow pin, is the proof instead. Only Deskflow can ever come from
  testing, so it is the only package that needs one.
- **Point 3 above:** the copy no longer has to come out with the same digest when it is made again. The lead saves one exact
  copy outside GitHub, which is simpler.
- **Not taken over:** running the filling job only from a protected branch. Anyone who can push a branch to this repo can
  already write a workflow with the same permission, so the restriction would protect nothing. The protection is that a build
  accepts only a reviewed digest and checks every file against the lock. The job's code is reviewed before its first run.
- **Not taken over:** an extra hosted `release`-mode build in this package. Release 30's dry run is that build, and it runs
  before anything is published.

## After the code review of step 1 (2026-12-03, `reviews/368b-package-store/REVIEW-1-claude.md`)

- **The copy goes into the existing private release package**, not into one of its own. A package that a job of this public
  repository creates would very probably be public, and that can't be undone. The members wanted a package of its own for
  narrower grants, but a job token with `packages: write` can write the release package either way.
- **No exact copy outside GitHub.** It would need one more personal token. Brief 368b has the way back.
