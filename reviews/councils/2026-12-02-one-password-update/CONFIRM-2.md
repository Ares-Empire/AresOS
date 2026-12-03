- **Blocking · §2, public copy.** After confirmed R30, `previous` can reach B2 and lose power before publishing. R30 still runs, so stale outcome and health agree while a newer journal is open. Durably invalidate the copy before B2. Use a private sequence and unique archive names so clock rollback cannot select or overwrite the wrong archive. [Write order](briefs/370-one-password-update.md:101)

- **Blocking · §2, before K1.** Power loss after cleanup but before K1 still turns a clean network stop into `not-applied`, requiring Help. Journal the cleanup phase before it runs, then verify or finish it on recovery. [Stop path](os/owner-tools/owner.py:1891)

- **Blocking · §3, Help guard.** If the newest archive is unreadable, the preliminary `check` can STOP while renewing the copy, before `update again` reaches its waiver. Publish an unconfirmed result in that case. Give existing v7 archives deterministic IDs so Help can answer their failures. [Guard](briefs/370-one-password-update.md:120)

- **Blocking · §5, one-shot dispatch.** The entry can revert to v7 between reading `history.json` and executing through the symlink. Step 2 also bumps the version before step 4 adds support. Verify the capability added in step 4 and invoke that exact toolset path. [Dispatch](briefs/370-one-password-update.md:166)

- **Blocking · §4, finish evidence.** A first-boot check can run and STOP at the keyboard check before reaching `title()`. A later boot can then confirm plainly. Save the finish failure before those checks can STOP. [Check path](os/owner-tools/owner.py:1985)

- **Blocking · §2, install preflight.** Replaying K2 directly from `outcome()` bypasses the existing read-only overrides. Before publication, interpret `closed` without renaming or renewing the copy. [Installer preflight](os/owner-tools/owner.py:2613)

**CHANGES-NEEDED** for `387613fd4b563dde7948dbd62f9a363f24533756`.