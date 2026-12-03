# Release jobs progress

## Done

- One current-release workflow covers checks, read-only builds and walks, and one publish. Round 1 isolates historical test environments and keeps cap fixtures independent of the live ledger.
- Retired selectors and their last users are 13 (`image`, `release_13`, `keyboard`), 27 (`release-27`, `release_27`, `update`), 22c (`reorder-probe`, `ways-back`), 14 (`owner-tools`), 22d (`tools-local`), 42 (`release-28`, `release-28-dry-run`, the R28 flags and rehearsal), 331 (R29 authorization, dry run, publish and rehearsal), and 06 (`switch`, `switch_from_run`).
- Chrome shipment checks run with the token and OIDC variables removed. The publisher checks the exact live branch immediately before upload. The workflow completes the record after signing and registry credential cleanup. Regressions and the model use checkouts without persisted credentials.
- Acceptance uses attempt 1 job listings and rechecks both runs before writing. Tests pin the 30-day publish artifact. A walk retains its receipt only when the name, mode and run match, with bound sources for qualification. The cut tests cover ancestry, caps file mode and closed publish caps.
- All 77 tests in the six changed modules passed locally and under the release branch's GitHub environment. All 18 deliberate breaks were caught. The 37 workflow tests stayed green with raised, open and reclosed caps.
- The broader environment pass ran 2,114 tests across 95 modules or selections. Eight selections excluded cases that start services or signal process groups. The level module requires a service and was omitted. All 80 failure labels sampled from ten older modules reproduced on base `0ce5840b`. The guardian loop's other 51 failures reported the same denied socket operation as the sampled case.
- Pending bindings list 37 changed paths and no removals. All six historical binding tables match HEAD byte for byte. No file above 500 MB remains in `.work/`.

## Left

1. The lead integrates the jobs fixes with the comparison and walk, then recomputes pending bindings on the combined head.
2. Run the required hosted checks and full model, baseline and dry run on the cut. Review their evidence before opening both publish caps for the reviewed SHA.
3. Publish and record the digest, close the caps, qualify on the exact candidate head, and record acceptance and bindings. Run checks on the final pin PR head.

## Decisions

- Keep the second prospective check before login. The later record step reads the digest and registry evidence already written to disk by the publisher.
- A branch push withdraws an upload until the live-ref check. A push after that check cannot retract an upload in progress.

## PLAN-GAPs

- Inventory E describes R29's extra dispatch list and a closed qualification allowance. Decision 2 supersedes both for 375.
- The inherited live VM probe and Part B require their historical registry pin and authentication. ISO inspection and the file-backed fixture run independently of that pin.
