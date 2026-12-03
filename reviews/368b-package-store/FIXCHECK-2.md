# 368b step 2, fix check 2 (fresh Claude Opus 5.5 agent) on `0232e055`

Shortened by the lead.

**Nothing blocking and nothing should-fix.** All five points of `FIXES-2.md` are done, and what a build installs didn't change.

- **Resolve:** every failing command in the section was tried one at a time; each gave exit 1 and no candidate. The preview is a real
  dependency check that changes nothing (tried on a scratch copy of an RPM database). The hosted resolve `47005533589` on this commit
  passed.
- **The kept Deskflow row:** a failed query can't reach it. Tried live with a pin Fedora doesn't serve: `resolve` keeps the row, the
  stable mode refuses. The store fill copes with the result.
- **The required log lines** match what hosted build `47000075937` printed, with the new `kind=` added.
- **Sixteen broken copies,** 15 caught, among them every one from the two reviews.
- **The README's Deskflow list works.** Steps 1 to 4 were followed literally with a made-up version. Step 5 was only read.

**Nits, taken into package 368c:** the kept row lands last although a test wants the lock sorted
(`os/ci/resolve_lock.py:56`); the README's paragraph on a new base doesn't cover a base that is newer than the lock; no test covers a
failure of only the second Deskflow query.

**Known limits:** a failed preview ends the resolve job before the labwc candidate. In plain `resolve`, a mistyped new Deskflow pin
counts as absent, and a test of the real lock catches it.

SAFE for commit `0232e055`
