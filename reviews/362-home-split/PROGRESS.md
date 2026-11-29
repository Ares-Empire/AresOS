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

## Left in order for step 2

1. Add the image layout, ownership, import-origin and decoy checks beside the 53f block. Preserve the pinned `LAPTOP_HOME_LAYER` heredoc. Run the shell syntax check, compile the changed Python heredoc, run `test_r29_image.py` and `test_shell_assertions.py`, and exercise the 53f Python block locally with the worktree paths and a clean environment.
2. Update the `build_scene` and `run_sandboxed` references in `docs/design/TEST-BENCH.md`. Record the historical references in the report.
3. Fetch the locked layer RPM, verify its digest and extract it to `.work/362/layer`. Set the absolute layer folder for the tests. Follow the brief's fallback procedure if verification or fetching fails.
4. Rerun both laptop-home test modules one at a time with required headless coverage and the verified layer, or use the fallback procedure.
5. Confirm that all eight paint breaks fail their respective checks and collect evidence.
6. Export the split, apply the same particle wait to both exports, and compare the ten screenshot pairs using the brief's night-star allowance.
7. Clear the fixture bytecode caches, alternate three memory runs per export, and check the 512 KiB median Pss bound. Clear the worktree fixture caches and run the opt-in memory guard with `python3 -B`.
8. Commit and push the checks, docs, evidence and progress first. Dispatch the hosted full suite and throwaway image build on that head, verify both head SHAs, and record the runs.
9. Write `REPORT.md` with the module map, verification, hosted runs, known limits and handover notes.
10. Delete `PROGRESS.md`, inventory `.work/362/`, then commit and push the report.

## What the code does not show

- The native suite exercised the fallback window. The layer reconnect test skipped for missing `gtk4-layer-shell`. Both memory tests stayed opt-in for step 2.
- Repeated test loads get a fresh entry and share `aresos_home.*` through `sys.modules`. The in-process battery and `subprocess.Popen` patches restore the original bindings. The paint-break patch runs in the fixture child.
- `helper` imports `asyncio`, and `town` imports `helper`. Other programs importing either can load OpenSSL. The entry's original `ssl` setup still runs before `asyncio`, and `finder` has only standard-library imports.
- The base export and the two comparison and slicing scripts are retained under `.work/362/` for the fresh run. Step 1 made zero downloads, containers or CI dispatches. `.work/` has zero files larger than 500 MB.
- A used checkout can carry `__pycache__` into the image context. Run step 2's cleanup in the specified order and record this known limit in the report.
