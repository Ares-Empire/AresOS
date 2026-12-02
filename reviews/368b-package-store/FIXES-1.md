# 368b step 1, fix round 1

Sources: `REVIEW-1-claude.md` and `REVIEW-1-codex.md`. The file check (`os/locked_rpms.py`), the sources and the key stay as
they are.

1. **The store lives in the release package** (Claude 1, Codex 1; the brief says why).
   - The store's name is `ghcr.io/ares-empire/aresos` in `package-store.sh`, `package_store.py` and the tests.
   - The job never creates a package. A package the API doesn't show (404 included), or one that isn't private, stops the run.
     Remove the first-push branch.
   - Check this in the `pull` step too, also when no store is pinned, so a missing grant stops the job before the 13 GB base.
   - Every push asks for its exact tag first. Only the registry's "manifest unknown" means free. "name unknown" is now a failure.
   - Tests: 404 is refused and nothing is copied; "name unknown", "denied" and an empty answer are refused; an existing tag is
     refused; the pull step refuses a missing or public package.
2. **The token reaches only what needs it** (Codex 3). The script takes it out of its environment at the start and hands it to
   `podman login` on stdin and to `gh api`, nothing else. A test looks at the environment when the other programs start, not
   after the stand-in `sudo` has cleaned it.
3. **A queue of its own** (Codex 4). `check_build=package-store` gets its own concurrency group per ref, next to the
   `toolchain-cache` one, so it doesn't replace a waiting run. A test pins that group and the unchanged names of the others.
4. **The temporary files of a fill** keep their place; nothing else changes.
5. **`PROGRESS.md`:** correct what changed (no first push, no exact copy, what only the hosted run can show).

**Not taken over, with reasons** (the fix check looks at these again):
- *Codex 2, the checkout action writes its header into `.git/config` until it ends.* Every job of this workflow that can write
  packages uses the same pinned action. If the checkout is killed, no later step but the sign-out runs, and the runner is
  thrown away with the job. Fetching by hand would add our own code to protect nothing more.
- *Codex 5, a cancelled push leaves the sign-in file until the next step.* The always-run sign-out step removes it, and a killed
  runner is thrown away. Signal handling in the script would cover a gap of seconds on a machine nobody else uses.

Acceptance: `test_package_store` and the modules that pin the workflow pass, one at a time. Show that the new tests fail on the
old script. Rebind and rerun the bound modules if a bound file changed. Push, add "Fix round 1" to `PROGRESS.md` with commands
and output. Dispatch nothing.
