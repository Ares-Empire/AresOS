# Release jobs progress

## Done

- One current-release definition and package 375 ledger. Publish opens only after both caps and proof of the reviewed cut. The read-only build routes spend separate allowances.
- Job-token registry reads, guardian and shipment gates, and same-head checks and qualification acceptance. Dry run and publish pull both stores before the token-free release build.
- Retired selectors and last users:

| Retired from the current workflow | Last user |
|---|---|
| `image`, `release_13`, `keyboard` | Package 13 keyboard release and keyboard VM |
| `release-27`, `release_27`, `update` | Package 27 signed update and owner walk |
| `reorder-probe`, `ways-back` | Package 22c reorder and ways-back qualification |
| `owner-tools`, `tools-local` | Package 14 owner-tools qualification and package 22d tools-local walk, respectively |
| `release-28`, `release-28-dry-run`, the R28 flags and rehearsal | Package 42 published build, comparison and release 28 walk |
| R29 authorization, dry run, publish and rehearsal selectors | Package 331's release 29 branch. Its ledger, verifier and walk fixtures remain. |
| `switch`, `switch_from_run` | Package 06's documented switch/rollback retry. The two-disk and keyboard VM still use the switch helpers. |

Retired workflow-only assertions followed those jobs. Their ledger, signed-record, build, isolation, native and guest checks carry forward where they still apply.

## Verified

- Ran one unittest module at a time with `TMPDIR=$PWD/.work` and bytecode disabled. 512 tests passed across 23 modules or selections, including 33 release job and ledger tests, 38 package store tests, 26 mod store tests and 10 checkout binding tests.
- All 13 in-memory gate mutations were caught. The selector tests caught missing repository, event, ref, input, attempt and authorization checks. The ledger tests caught missing cap, active-run and prior-publish checks. The release step order test caught both removed checks before upload.
- The R29 rehearsal suite returned 36 failures and nine subtest errors after the sandbox denied fixture sockets. Every red label recurred from the checked-in base. Its 15 registry, input and candidate equality tests passed separately. The RPM signing class failed setup with GPG exit 2 on both checkouts with agent startup disabled. Hosted image and VM evidence remain pending.
- Pending bindings list 35 changed paths and zero removals. The six historical binding tables, signed records and 331 caps match HEAD byte for byte. No file above 500 MB remains in `.work/`.

## Decisions

- The publish SHA must descend from the reviewed cut. The caps file must retain its checked-in formatting, with only the cut SHA and the two publish values edited.
- The inspect and fixture modes skip historical image verification. The live VM probe and Part B retain their historical image and authentication paths.

## Left

1. Step 2 supplies `release_diff.RELEASES['30']` and `IMAGE_SOURCES_30`. The current release build preflight stops before setup until both exist.
2. Step 3 supplies `release30_walk.dispatch(owner_vm, mode)` and the guest's historical-source and registry setup. Validate the walk's receipt before returning and put the files to retain for 30 days under `evidence/release-receipt/`. Dispatch authorization is `evidence/release-dispatch-authorization.json`. Registry preflight writes `evidence/release-baseline-registry.json` and, for qualification, `evidence/release-candidate-registry.json`.
3. Use both jar markers in the source build log at the cut. Review the same-head hosted checks, baseline and dry run before setting `reviewed_cut` and opening both publish caps.
4. Step 7 calls `rehearsal_guard.record_acceptance(sha, passing_run, checks_run, output)` before recording bindings and pinning. Recompute pending on the combined head, then run checks on the final pin PR head.

## PLAN-GAPs

- Inventory E describes R29's extra dispatch list and a closed qualification allowance. Decision 2 supersedes both for 375.
- The inherited live VM probe and Part B need their historical registry pin and authentication setup. ISO inspection and the file-backed fixture can run independently of that pin.
