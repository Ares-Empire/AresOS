# 368b step 1, fix check 1 (fresh Claude Opus 5.5 agent) on `3291567b`

Shortened by the lead.

**No blocking or should-fix finding.** All five points of `FIXES-1.md` are done. No path creates a package, pushes over a tag or
reads a failure as "free".

- **The free-tag answer is right.** skopeo `1.13.3+ds1-2ubuntu0.24.04.3`, the runner's version, was run in a rootless
  `ubuntu:24.04` container against ghcr.io without a sign-in, with the script's own lines and redirection. Its message for a
  missing tag matches the expected one exactly. A recorded hosted answer to a job token for a private package
  (`os/manifest/ci/11c/probe-1/private-registry-preflight.json`) fits the same template. An extra line or a new wording would
  refuse before the push. If that ever happens, allow warning lines before the one fatal line; don't go back to a substring search.
- **The release package as the place:** nothing in the repo lists, moves or deletes its tags. The only tag lookup is
  `os/ci/publish.sh:34-52`, for `<release>-<commit>`. Signing, checks, the owner tools and `docs/INSTALL.md` use digests.
- **The token:** every program's environment and arguments were recorded when it started. Only `gh` gets it.
- **Both declined findings are confirmed as no real harm.** The checkout action saves its repository path before it writes the
  header, so its own cleanup step removes the header even after a killed checkout. The sign-out step always runs and needs no token.

**Known limits:** the shell's own `/proc/<pid>/environ` keeps the token while the step runs. "Manifest unknown" alone doesn't prove
access, but the package must be visible and private to the same token first. Three small second-layer edits to the script pass the
tests. A cancelled push may still finish, which would leave a checked image under a tag nobody names.

**Ran:** `test_package_store` (47), `test_ci_api_permissions` (4), `test_toolchain_mirror.WorkflowShapeTest` (5), all OK; ten
deliberate breakages, seven caught.

SAFE to dispatch at `3291567b`
