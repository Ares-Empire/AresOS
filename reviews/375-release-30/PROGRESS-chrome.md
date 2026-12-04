# 375d · Chrome 158

## Done

- Updated the image RPM and Control CI Debian pins. Rechecked the local RPM hash and Google header signature against the committed key. The lead checked the Debian index and ran the browser fixtures in 47030981866.
- Compared both RPMs. They contain the same 268 paths and modes. The cron payload, AppArmor profile, browser launcher, icons and both desktop entries have the same bytes. Only the version interpolation differs in the scriptlet queries. Both versions already contain the AppArmor install and removal code. The install guard requires an AppArmor ABI file and parser. The dependency delta is in RPM format requirements.
- The package build still fits. Its defaults block repo creation, its own key import is temporary, and it removes the daily job and relocates Chrome. The root-owned sandbox is still mode `4755`. The desktop IDs and MIME declarations still match the AresOS defaults.
- Release 30 binds both installed lock records to Git and verifies both RPM headers and payloads, including unchanged files. The real 158 header fixture is 36 KB of metadata. The labwc lock row names 373b.
- Refreshed pending bindings. All six historical binding tables match HEAD byte for byte.
- Local discovery passed 10 release comparison tests (74 bad-image rows) and 10 checkout binding tests. The package-store transaction test passed on its own. Full package-store discovery ran 38 tests and hit a GPG signer setup error also reproduced with the original test file.

## Left

1. Run Control Chrome install on the pin PR. Land the pin through main and bring that commit into the release branch.
2. Confirm signed Control qualification for Chrome 158. Run the cut's OS checks with the full model, reuse or run the historical baseline, then run the release dry run.

## Decisions

- The Chrome query uses `LONGFILESIZES` for both headers. The 157 RPM stores sizes only in that field. RPM file states stay normal after the build moves and removes files. Chrome's `rpm -V --nomtime` must report only the original moved paths, the removed cron job and the retargeted stable command. The inventory verifies the real destination bytes and modes.
- The source comparison still requires the pin and Control tree to come through main. The release-side code and tests can be taken separately.

## PLAN-GAP

- Closed by the lead: the delivered record (branch `chrome-qualification`) has Chrome 158.0.8127.107 with the shipped build `f00a8cf7…`, every group and adapter true (run 46762308719, 2026-12-01). The record in this tree has no Chrome 158 entry. The existing conservative mode keeps core groups available and pauses site adapters until the running Control build has a signed qualification for the new major. Check the delivered record before the cut.
