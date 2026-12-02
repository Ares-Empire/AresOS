# Cross-check: what the three members now settle together

All three members chose C: one verified copy of our own holding all 32 RPMs, used by `release` and `throwaway` builds,
with the lock format unchanged and both resolve modes left on live Fedora metadata. They differ on where the copy lives
and on how much comes with it.

New facts from the lead (2026-12-02, about 22:30 CET):

- The lead saved all 32 RPMs from Koji in an ignored folder on the laptop. All 32 match the lock's sha256, and
  `rpmkeys -K` says "digests signatures OK" for each. Nothing is lost if Koji drops them now.
- The repo is public, the AresOS image is private, and the owner decides about making anything public. A release asset
  in this repo, or a public registry package, would be public.
- The hosted `check-build` job already has `packages: read`, and the publishing jobs already have `packages: write`.
  A **private** data-only package in the registry, read with the job's own token, hasn't been considered yet.

Settle these, with a concrete failure behind every piece you keep:

1. **Where does the copy live?** Compare a private registry package pinned by digest, a public one, and a release asset.
   Consider: who can read and replace it, what authenticates it, what a build on a pull request or the laptop can do,
   cleanup and retention, redirects, how it is seeded and by which job, and what the owner has to do. If the private
   package works, say exactly how the build stage gets at it without putting a credential in a layer.
2. **What is the smallest first package that lets R30 build and stay buildable?** Sort each of these into "in the first
   package", "later" or "not needed", with the failure that puts it there:
   - an isolated keyring check before Google's key is imported;
   - an exact before/after comparison of the installed packages in the build. `os/ci/release_diff.py` already compares a
     release candidate with the previous release, so say what it misses;
   - the Deskflow stable receipt. Today's pin has one;
   - the changed missing-pin probe in `check-resolve.sh`;
   - a weekly look at newer stable versions and advisories;
   - a verifier shared with the labwc stage;
   - retention of labwc's 306 inputs.
3. **How does a pin get renewed under C?** Walk through it once, from "Java has a security fix" to "the new image builds":
   which job or person does each step, and where the new bytes come from. It must be short enough to be done for every
   release.
4. **What did another member get wrong, or say without evidence?** Name it.
5. **What would make you reject C now?**

Answer in at most 70 lines, most important first. End with the design you would put in the brief.
