# Package 362 progress

## Done

- Pulled `pkg/362-home-split`. Base before the split is `b43d150ebfdbe2c4cec3580fe29a22bda3b58c48`, which already contains `main` at `ebc117e8aeb09de1dc6a79eaf5ceadc0a32a4c9e`. The entry is blob `b1f1ed13139455d8309117781a2891408eb2b6b9` (2,636 lines).
- Archived the four paths specified in the brief into `.work/362/base` (9.5 MiB on disk) and verified the archived entry's blob ID.
- Split the entry in `25c124538b9b0947c199809ee1f8731740732bd0`. The 462-line core keeps the GTK lifecycle, battery reading and compatibility exports. The desktop owns `pictures` and `look`. The hub owns `helper`, `finder`, `town` and `paint`. The headless harness patches `idle_colour` where `Painter` reads it.
- Passed the three mechanical comparisons and syntax check on Python 3.14.8. All 158 entry names matched kinds, including 71 equal constants. Recursive code matched for 59 functions and 114 methods, with the planned `Painter` and `LookKit` constructor changes accounted for. Across 129 moved or new callables, 453 function and global-name pairs resolved. `ast.parse` passed on all eight source files. The source and repeated-load cross-checks also passed. [Mechanical check output](evidence/step-1-mechanical.txt)
- Ran the named test commands one at a time with `-v`. The totals were 55 selected, 52 passed, three skipped, zero failed.
  - `python3 -m unittest discover -s os/tests -p 'test_aresos_laptop_home.py' -v` ran 16 tests in 6.469 s and printed `OK`. [Resource and sync tests](evidence/step-1-laptop-home.txt)
  - `python3 -m unittest discover -s os/tests -p 'test_aresos_laptop_home_native.py' -v` ran 38 tests in 54.467 s and printed `OK (skipped=3)`. [Native test output](evidence/step-1-laptop-home-native.txt)
  - `python3 -m unittest discover -s os/tests -p 'test_aresos_shell_guardian.py' -k test_the_names_the_three_programs_share -v` ran one test in 0.033 s and printed `OK`. [Guardian test output](evidence/step-1-shell-guardian.txt)
- `git diff --cached --check` passed. Git records the shebang entry at `100755` and all seven package files at `100644`.
- Added the layout, ownership, mode, bytecode, import-origin and shebang decoy checks beside the 53f block. `bash -n` and `compile()` passed. The pinned `LAPTOP_HOME_LAYER` body is identical to `25c12453`. The local 53f block loaded the package and all six modules, printed `LAPTOP_HOME_GTK 4 22 cairo 1.28.0`, and decoded in bubblewrap. `test_r29_image.py` ran 10 tests and `test_shell_assertions.py` ran nine, both `OK`. [Local image checks](evidence/step-2-image-local.txt)
- Updated `TEST-BENCH.md` to point to `town.py` and `pictures.py`.
- Verified `gtk4-layer-shell-1.3.0-1.fc44.x86_64` against the lock and extracted the library and typelib in `.work/362/layer`. [RPM verification](evidence/step-2-layer.txt)
- With the absolute verified layer path and `LAPTOP_HOME_REQUIRE_HEADLESS=1`, `test_aresos_laptop_home.py` ran 16 tests and printed `OK`, and `test_aresos_laptop_home_native.py` ran 38 and printed `OK (skipped=2)`. Layer and fallback reconnect passed. The two skips were the opt-in memory tests. [Native suite](evidence/step-2-laptop-home-native.txt)
- All eight paint breaks triggered their expected assertions. [Paint breaks](evidence/step-2-paint-breaks.txt)
- Exported `25c12453` into `.work/362/split`, patched the same particle wait into both exports, and ran `WindowTest` in each. Both printed `Ran 4 tests` and `OK`. All five day pairs matched exactly. The five night pairs differed only in star squares, with 21 pixels in `night-helper-away` and eight in `night-typing`. [Particle wait](evidence/step-2-particle-wait.patch) · [Pixel comparison](evidence/step-2-pixel-comparison.txt)
- Cleared export caches and took three alternating Pss samples per tree. Median was 67,751 KiB for base and 67,031 KiB for split, a decrease of 720 KiB, within the 512 KiB increase bound. Cleared worktree config caches before running the opt-in guard with `python3 -B`. The median guard passed. The first after-use check rose from 66,549 to 67,937 KiB, 57.02 KiB above its 2% limit. [Memory comparison](evidence/step-2-memory.txt) · [First guard output](evidence/step-2-memory-guard-first.txt)
- In the paired diagnostic, the base moved from 66,786 to 66,590 KiB and the split from 65,014 to 67,657 KiB. File Pss fell by 1,260 KiB in the base and rose by 1,391 KiB in the split. On the unchanged guard rerun, the median check passed again and the after-use check rose from 65,847 to 67,194 KiB, 30.06 KiB above its 2% limit. Step 2 paused at this check. [Diagnostic samples](evidence/step-2-memory-after-use.txt) · [Guard rerun](evidence/step-2-memory-guard.txt)
- Pushed the checks, documentation and local evidence at `94b9489fd4e57167e0aa3db2116cf69155d238b8` and verified the remote branch SHA. Removed the RPM extraction and retained the one verified RPM. `REPORT.md` records the checkpoint in draft PR #179.

- Reverified and re-extracted the locked layer, then ran the unchanged base guard twice with cleared config caches. Both passed. Initial to post-use Pss was 66,267 → 67,403 KiB (+1,136 KiB, +1.714%) and 66,254 → 67,273 KiB (+1,019 KiB, +1.538%).
- Alternated five base and five split used samples. The median post-use growth in `Pss`, `Pss_Anon` and `Pss_File` was +1,114, +1,020 and +94 KiB on base and +1,409, +1,260 and +129 KiB on split. The anonymous-growth difference was 240 KiB, within the lead’s 256 KiB threshold. The rule classifies the split guard failures as measurement noise. The report has each run and the raw samples. Removed the layer extraction again and kept its verified RPM.

## Left in order for step 2

1. Push the follow-up evidence and record the pushed head. Dispatch the hosted regression suite and throwaway build on that head and verify both head SHAs. Watch each in order at a 60-second interval.
2. Update `REPORT.md` with the hosted outcomes.
3. Delete `PROGRESS.md`, inventory `.work/362/`, then commit and push the completed report.

## What the code does not show

- In step 1, the native suite exercised the fallback window and skipped layer reconnect for missing `gtk4-layer-shell`. Step 2's layer came from the Fedora release repository after discarding the Koji response that failed checksum verification.
- Repeated test loads get a fresh entry and share `aresos_home.*` through `sys.modules`. The in-process battery and `subprocess.Popen` patches restore the original bindings. The paint-break patch runs in the fixture child.
- `helper` imports `asyncio`, and `town` imports `helper`. Other programs importing either can load OpenSSL. The entry's original `ssl` setup still runs before `asyncio`, and `finder` has only standard-library imports.
- Both exports and their screenshots live under `.work/362/`. The particle wait is confined to the exports. Step 1 made zero downloads, containers or CI dispatches. `.work/` has zero files larger than 500 MB as of the screenshot comparison.
- A used checkout can carry `__pycache__` into the image context. Run step 2's cleanup in the specified order and record this known limit in the report.
- Both opt-in attempts used the verified layer, an empty config bytecode cache and the unchanged guard. The diagnostics show that file-backed Pss moved during these runs. They do not establish why the guard missed its limit twice.
