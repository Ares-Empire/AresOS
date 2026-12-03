# 368b plan check 2 (the same Codex context, high) on `26649205`

The lead put all five points and the note on release 30 into the brief afterwards. No third round: each point named its
exact change.

Both decisions in `reviews/councils/2026-12-02-package-lock/VERDICT.md:61–65` hold. A protected branch for this job would leave repository writers’ existing ability to define another package-writing workflow intact. R30’s dry run can supply the hosted release-mode proof. In `briefs/368b-package-store.md:98–99`, make a passing dry run with the shared pull helper a condition of publication, and say that the receipt is the only **package-store** difference. The full release build also enforces the mod and input-portal pins.

The transaction boundary and R29 comparison are settled. These issues remain.

1. **Restore the repository guard and specify the private pull.** `briefs/368b-package-store.md:17–24,54–59,109–110` excludes tags and release branches but drops the original same-repository requirement. A fork dispatch can select the writer and attempt a push. Separately, a successful writer run can be followed by a denied consumer pull if the package ACL or token wiring is missing. Require `workflow_dispatch`, the canonical repository and a branch ref in the writer guard, and add the fork case to the dispatch test. Verify the store’s Actions access for the repository, and pass the existing `packages: read` job token only to a dedicated pre-pull step before the credential-free build.

2. **The recovery instructions can deadlock on the digest they are meant to replace.** `briefs/368b-package-store.md:26–29,44–46,85–91` makes a failed prior-store pull fatal, then says to fill a new store if the exact backup is gone. That fill will hit the same failed pull. The first fill also has no route to the saved RPMs if an i686 pin disappears before dispatch. Save an exact export after **every** accepted fill. For first fill or recovery, allow an explicitly reviewed seed from the saved RPMs through step 1.3. If an exact restore is impossible, document a reviewed recovery ref with no prior-store pin and require the fill to name any pin it cannot recover. For first publication, distinguish confirmed package absence from an auth error, as `os/ci/publish.sh:41–57` does.

3. **The current Deskflow receipt and lock spell the same NEVRA differently.** `briefs/368b-package-store.md:63–66,106` points to a receipt containing `deskflow-0:1.27.0-1.fc44.x86_64`, while `os/packages.lock.json:4` omits `0:`. A literal comparison lets the throwaway build pass and blocks R30’s dry run. Define an omitted epoch as zero before comparing full NEVRA and SHA-256. Add a positive release fixture using the actual receipt and lock spellings alongside the refusal test.

4. **A rerun can reuse a published tag.** `briefs/368b-package-store.md:37–39` uses the run ID alone. If the push succeeds and digest readback fails, rerunning the job keeps that ID and collides with the existing tag. Include the run attempt in the tag and refuse any existing destination before pushing.

5. **The renewal list cannot select a new Deskflow by itself.** `briefs/368b-package-store.md:75–76,83–87` says listed pins are requested by name and architecture, but `os/ci/check-resolve.sh:201–205,267–270` routes Deskflow through the exact pin in `os/deskflow-rpm.sh:2–3`. Listing Deskflow can yield the old RPM or fail once it vanishes. State that `renew.txt` applies to the other RPMs. For Deskflow, set the reviewed replacement tuple before resolve, obtain its stable receipt, then fill the store and update the image gate in the same PR.

CHANGES-NEEDED
