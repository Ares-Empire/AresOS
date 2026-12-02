# Review 3 of PR183 (B365, the native home with a black picture), head 48563bbc

This is a recheck of the lead's four commits since review 2 (`0a6c0e02..48563bbc`, first parent), `os/` only. It is not a new review of the package. `48563bbc` itself changes only REPORT.md.

- **551df169 (merge of main 57e30664, PR185): sound.**
  - `git show --remerge-diff` is empty, so no conflict had to be resolved by hand.
  - B365's changes in `os/` and `mod/` are the same before and after the merge: the diff from the merge base to `cda422b3` matches the diff from `57e30664` to `551df169`.
  - Main's side came in unchanged: the diff from the merge base to `57e30664` matches the diff from `cda422b3` to `551df169`.
  - The branch had not touched PR185's two files (`os/manifest/ci/16/pending-rebind.json` and `os/tests/test_aresos_shell_followups.py`) before the merge.
- **2125b686 (`rebind.py pending`): sound.**
  - The `aresos-desktop` row now reads `33c4c436…ce01`. That equals `git show 2125b686:os/config/usr/libexec/aresos-desktop | sha256sum`, and the same at `48563bbc`, since the file did not change afterwards.
  - No other file row changed. The only other change is one added note line naming 365.
  - I also checked all eight rows at `48563bbc` against the head's bytes, and each one matches.
- **65e8390f (the use-home loop test waits for `game_ready`): sound.**
  - `game_ready` requires both `lifecycle` true and IN_WORLD.
  - `lifecycle` is true only for the running launch's own accepted game connection (`aresos-desktop:3351-3357`, which compares `launch.id` with `lifecycle_launch`). So after `retry`, it means the new game has said hello.
  - The stand-in game appends to `game.pids` before it sends `lifecycle_hello`. So `games() == 2` can no longer be checked too early.
  - The wait is stricter than before, and the assertion itself is unchanged.
- **564aa985 (`HOME_RESTART = (3600.0,)` in the loop harness unless `control/home-enabled` exists): sound.**
  - All eight home tests create `home-enabled` before `start()`: the six held-step tests through `check_held_native_home_step`, the restart test and the replacement test (lines 641, 697 and 718). The replacement test's keeper and each supervisor it starts check the file at their own start, and it still exists then.
  - The six held-step tests pass their own `HOME_RESTART`, and the harness applies `config['numbers']` after the new line, so they keep their short waits.
  - The restart test and the replacement test keep the module's 2/10/30/60 s waits. The restart test still asserts a gap of at least 2 s, and the rotation's restart uses `home_due = now`, not `HOME_RESTART`.
  - No test without the home refers to any home name, log line or constant. In those tests the first attempt still runs and fails as before. Only its retries move an hour out, which is never the nearest deadline in a test.
  - This leaves those tests with the process load they had before B365. It hides nothing about the supervisor loop: the held-step tests still prove that a home step never blocks status, game admission or readiness.

I ran nothing new: the guardian loop module is outside the commands I may run, so all of this is from reading the code. The hosted regressions run 46358656538 at `564aa985` is green, as reported to me.

SAFE
