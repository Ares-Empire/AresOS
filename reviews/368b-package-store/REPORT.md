# Package 368b fix round 1

## Done

- The package-store job targets the existing private release package. Pull and push require a private response from the
  Packages API. Each push probes the exact tag before copying and checks the digest and package visibility afterwards.
- The script uses an unexported token, supplying it to the Packages API and to registry login on stdin.
- Store fills use a per-ref queue. The pending binding record covers the current workflow and CI API test.
- The auth file stays under the runner's temporary directory. The script's exit trap and the workflow's final sign-out
  step handle cleanup.

## Verified

[Fix round 1 in PROGRESS.md](PROGRESS.md#fix-round-1) records the commands, output, and failures reproduced with the
old script and workflow. The `.work/` size check found no files over 500 MB.

## Not verified

The hosted job still needs to demonstrate that its token can access the release package, skopeo recognizes a free GHCR tag,
the uploaded digest matches, the package stays private, and anonymous pulls are refused. Runner disk space and the real
runner's Podman and skopeo behavior remain unverified in this round.

## JUDGMENT-CALL

The tag probe expects a single fatal message from skopeo naming the exact registry and tag. Matching a substring alone
allowed an ambiguous denial in the regression test. A future change to skopeo's diagnostic would require updating the
matcher and its test together.

## PLAN-GAP

None found in the fix round.

## Open questions

The hosted checks above are pending the fix review.
