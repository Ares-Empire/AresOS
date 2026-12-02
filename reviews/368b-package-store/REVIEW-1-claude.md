# 368b step 1, review 1b (fresh Claude Opus 5.5 agent) on `7bc54cec`

Shortened by the lead; findings, evidence and results are the reviewer's.

## 1. Blocking: the first push will very probably create a public package, and that can't be turned back

`os/ci/package-store.sh:103-109`, with the visibility check only afterwards (`:113-114`).

**Sequence:** the API answers 404, the job pushes with its `GITHUB_TOKEN` from a public repository, GitHub gives the new
package the repository's visibility, and only then does the script refuse. Anyone can pull the package by then, every later
fill stops, and GitHub doesn't allow public back to private.

**Evidence**
- GitHub's documentation for this case: "if a workflow creates a package using the `GITHUB_TOKEN`, then: The package inherits
  the visibility and permissions model of the repository where the workflow is run"
  (`publishing-and-installing-a-package-with-github-actions`). Another page says the default is private, and also "Once you make
  your package public, you cannot make your package private again."
- Public projects where it happened: `durable-workflow/server` run 46971226705 (an organisation; the reviewer got an anonymous
  pull token for its packages), `technicalpickles/picklehome` PR 231, `jonathanbglass/unifi-os-server-docker` run 40321617022.
- Against it: `helmforgedev/charts` PR 93 reports packages that stayed private. An organisation setting may play a role.
- The release package doesn't prove the opposite: it was first pushed from the old, private repository.
- The test's stand-in GitHub shares the assumption (`[ABSENT, PRIVATE]`).

**Fix:** the job never creates a package. It refuses before the push, and better already before the base is pulled. Create the
private package another way, or ask the owner whether a public one is fine.

## 2. Should-fix (plan): the lead has no credential for saving an exact copy

The laptop's `gh` token has no `read:packages`, and rootless podman isn't signed in.

## What ran

- The five affected modules: 44, 4, 7, 41 and 31 tests, all OK.
- The job conditions, old workflow against new, with its own evaluator: `205128 worlds, unexpected: 0`.
- The real `package-store.sh` with podman 4.9.3 and skopeo 1.13.3 in an Ubuntu 24.04 container, against a local registry that
  wants a sign-in, with the fetch replaced by a copy of the 32 real RPMs:
  - first fill: `LOCKED_RPMS_CHECKED 32 files, all signed by 36f612dcf27f7d1a48a835e4dbfcf71c6d9f90a6`, then
    `PACKAGE_STORE_PUSHED` with the digest that `PACKAGE_STORE_BUILT` named;
  - the same attempt again: refused, nothing overwritten; a refill from the pinned store: 32 files from the store;
  - a public package or a wrong token: refused before any copy; the sign-in folder was empty after every step.
- 20 deliberate breakages: 17 caught, the other three are harmless second layers.
- From hosted run 46495770925: the base pull took 2m15s, and 84 GB were free before any removal.

**Not shown:** an interrupted push, `dnf5` on the runner's versions, and GitHub itself.

## For the first hosted run

Look for: no "cannot tell whether"; "Writing manifest to image destination"; the same digest in `PACKAGE_STORE_BUILT` and
`PACKAGE_STORE_PUSHED`; 32 `PACKAGE_STORE_SOURCE` lines; at least about 30 GB free after "Make room". An anonymous token request
for the package must answer with an error.

CHANGES-NEEDED
