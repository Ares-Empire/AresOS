# 368d, fix check 1 (fresh Claude Opus 5.5 agent) on `75864cca`

Shortened by the lead. **SAFE for commit `75864cca`,** nothing blocking and no should-fix. All seven points of `FIXES-1.md` are done.

**Tried with the runner's Podman 4.9.3 and skopeo 1.13.3** in one container with a stand-in registry, stand-ins for Bazzite, the JDK and
Gradle, and the branch's own scripts:
- The review's sequence (change `mod/`, edit only the pin's identity) is refused by the release and by the gate's source build.
- An edited revision, hash, image or identity part is refused, and so are 13 store images with a missing, wrong or malformed label. Only the
  true one was accepted. The digest stayed the same from the build to the registry.
- Today's lock without a pin, and another branch's change to `mod/` after a pin, pass a throwaway build with the warning.
- The README's commands change only the jar's row, and stop on no receipt or two.

41 of 52 broken copies are caught, including all 17 from review 1. None of the 11 missed ones lets a wrong jar through on its own.

**Known limits**
- The `source` stage isn't part of the identity. The gate's source build catches a change there, so it has to be repeated after one
  (`os/README.md` says so).
- The stage text ends at the next line that starts with `FROM`, in any case. A heredoc with such a line in the `mod-throwaway` stage would
  hide what follows. The stage has no heredoc.
- The label doesn't hold the run number, which only names the run in the receipt.

**Taken in by the lead afterwards:** the README's gate sentence (also the release lead's request) and a missing `mkdir`, and the test that a
new Fedora store digest doesn't change the identity.
