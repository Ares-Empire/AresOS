# Handoff

Baton from `linux-aresos`, 2026-12-03 morning. Read after [STATE.md](STATE.md) and overwrite when handing the session on.

## Next: release 30 (B375)

The number is taken, the brief isn't written. The cut is not before Friday 4 December around midday, and the other leads get the cut line about half a day ahead.

1. **Write the brief** after R29's ([331](briefs/331-release-29.md), [report](reviews/331-release-29/REPORT.md)), with what this release adds, and have it checked. It is a release: the full review route applies.
2. **Branch `pkg/375-release-30`** from main at the cut, with `pkg/370-tools` merged in. That branch carries the tools of version 8 and the guides for one password per update. It never goes to main alone, because `docs/OWNER-TOOLS.md` on main is what the owner compares on his phone.
3. **Step 7 of B370, the rehearsal's walk,** belongs to this release: the eight stages in the [design](briefs/370-one-password-update.md), section 9, and the list "Step 7, the rehearsal, also covers" in `reviews/370-one-password/FIXES-TOOLS-5.md` on that branch.
4. Then as R29 went: checks and the full model on one head, dry run, private upload, the payload with R30's digest, the rehearsal, final review, pin, announcement. The owner's standing OK covers publishing and pinning. Installing stays his own step, now with one password.

**For the cut, collected from the others** (board, topic `aresos`: T729, T735, T736, T425; R29's report, "R30 follow-up"):
- Package store and prebuilt mod jar: pull steps with the job token, the release mode of both, the green source build that shows `MOD_JAR_PINNED` before a dry run, R30's branch name on both store jobs' deny lists, new entries on the image source list.
- `release_diff.py` must learn: the Java renewal, Deskflow and libportal, labwc aresos2, the `countme` files, the prebuilt part of the mod's row, and the after-update unit's reasons (`AFTER_UPDATE_*`).
- Make a short job use `GHCR_READ_TOKEN` before the first long one. It was made on 2026-11-07 and may end around 7 December. The owner renews it only if a run hits it.
- Sentences for the owner's announcement: R30's one-password way, and "if you quit the world, sign out and sign in again within about 10 seconds, the world starts".

## What is on main for R30, and what is still open

- **On main:** Deskflow (B321, B321b, 321c), the native home and search outside (B365, B366), the check after an update (B370 step 1), the package store (368b), Java's security update (368c), easier title bars (373), the faster start (371).
- **Open pull requests, all read by this lead:** 211 (his closed world stays closed), CLEAN at `7b0ee26c`; 208 (the prebuilt mod jar), CLEAN at `75864cca`, the pin commit changes only the lock. Both merge by their own leads when their runs are green.
- **Not read yet:** 212 (373b, a drag right after a click) and 372c.

## The owner

- **R29's sitting with him,** 15 to 20 minutes, then the design sitting that `linux-desktop` leads. The plan and the quiet checks' results are local on the laptop: `~/AresOS-R29-SITTING.md` and `~/AresOS-R29-FINDINGS.md`. Two decisions for him are in there: a fixed name for the laptop and his `public-terms` file.
- He wants Claude to run the owner commands and only type his password (2026-12-02).
- T548: aresync's `global-CLAUDE.md` still differs from `~/.claude/CLAUDE.md` on the laptop. The T480 line is prepared on `docs/t480-owner-decides`.

## How the work runs now

- Codex builds in a sandbox without network and without full access (`-s workspace-write`, network off). It leaves its work uncommitted, and the lead reads, commits and pushes it. A fresh Claude reviews what Codex built, and the other way round.
- Every `os/` change of another lead gets this lead's read before its merge, and needs a green `checks_only` on its final head.
- T706: this repository's review rules still have to point at the central policy in aresync's `global-CLAUDE.md`.
