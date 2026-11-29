# Brief 362, review 1 (Claude Opus, fresh and read-only, 2026-11-29, brief head `cb35193a`)

VERDICT: READY

**What was checked.** The reviewer cut today's file into a scratch copy outside the repository, following the brief's map line by line, with the one harness line changed. No repository file was changed.
- **Map:** it covers every non-blank line once, with no duplicates.
- **Imports:** there is no cycle. `pictures`, `look` and `finder` import no package module; `helper` imports `pictures`; `town` imports `helper` and `finder`; `paint` imports `look`, `pictures`, `finder` and `town`. The desktop's modules import no hub module.
- **Names and code:** every name, kind and constant is equal on the new entry. Bytecode is equal except `Painter.__init__`. Every global resolves in its own module.
- **Tests:** `test_aresos_laptop_home.py` and the 28 tests outside `WindowTest`, `SurfaceTest` and `MemoryGuardTest` give the same results on the base and the split. Both trees show the same 4 errors, caused only by the long scratch path being too long for a Unix socket. Both modules also pass in one process. The guardian test passes.
- **Loaders:** the image checks' `module_from_spec` and `runpy.run_path` both load the split. The entry run as a program with a `PYTHONPATH` decoy exits 1 with the right line.
- **Harness line:** it keeps its purpose. `idle_colour` is read only by `house_logo` (`os/config/usr/libexec/aresos-laptop-home:1746`). There are no `global` statements, so the re-exported names can't go stale.
- **Sandbox:** the claim holds. `decoder_runtime` binds `/usr/lib` only where the standard library lives there (`:203-211`). The decoder script is self-contained and run with `-I -S`.
- **Not run:** the headless tests (`WindowTest`, `SurfaceTest`, `MemoryGuardTest`).

## Findings

1. **SHOULD.** The guard `if MODULES not in sys.path` (brief:67) lets `PYTHONPATH=<decoy>:/usr/lib/aresos-home` win (confirmed on the copy: the decoy ran). This widens nothing, because `PYTHONPATH` can already shadow `asyncio` at `:10`, before `take_token`. But it breaks the brief's own claim and its bar. Fix: `sys.path[:] = [MODULES, *(p for p in sys.path if p != MODULES)]`, and add this `PYTHONPATH` order to image check 4.
2. **SHOULD.** Image check 4 never shows the decoy works. Python silently skips a folder it can't read, and `mktemp -d` makes one at 0700 (the precedent at `os/ci/image-checks.sh:545-550` sets 0755). With an unreadable decoy, an "append instead of insert" regression passes. Fix: with the same `runuser … env -i … PYTHONPATH=<decoy>`, `python3 -c 'import aresos_home'` must print `decoy`.
3. **SHOULD.** Step 2.1 should also run `test_shell_assertions.py`. It checks every `.sh` under `os/` for a bare `!`, `&& false` and `&& exit N` (`os/tests/test_shell_assertions.py:15-19,132-136`). Check 4's status capture is exactly where a builder might write `! runuser …`. It's cheap and can save one of the two hosted dispatches.
4. **NIT.** The map leaves `class Painter:` (`:1557`) and its docstring (`:1558-1559`) implicit. Fix: list `class Painter(LookKit):` among the changed lines, keep the docstring on `Painter`, and give `LookKit` a new one-line docstring.
5. **NIT.** `reviews/362-home-split/evidence/` is gitignored (`.gitignore:29`). Fix: tell the builder to use `git add -f`, as earlier reviews did.
6. **NIT.** In check 2, write "`/usr/lib/aresos-home/**` and `/usr/libexec/__pycache__`" so it isn't read as recursive. Known limit: a local build from a checkout where tests ran carries `__pycache__` folders, because `os/.containerignore:7` drops only `tests/__pycache__/`. Check 2 then fails loudly. Hosted builds start from fresh checkouts.
7. **NIT.** In step 2.7, delete the worktree's `os/config/**/__pycache__` before the guard run too, as for the exports. Steps 1 and 2 wrote it, so the child would load bytecode instead of compiling from source like the image.
8. **NIT (for `linux-hub`).** `helper.py` imports asyncio and relies on the entry's ssl line (`:8`). `town.py` imports `helper` for `UNAVAILABLE` (`:627`). Any other program that imports `town` or `helper` therefore loads OpenSSL (about 2 MiB). `finder.py` stays pure. Fix: note this under "For linux-hub".
9. **NIT (records).** Two passages now disagree with lead decision 3 and the harness line: `docs/design/HOME-OUTSIDE.md:1254` still says `linux-laptop-home` makes the split, and `:1197` says the tests pass unchanged, but one harness line changes. `docs/HUB-HANDOFF.md:120` still names `linux-laptop-home` as the owner. Fix: the lead updates all three after the merge.
10. **NIT.** The two hosted dispatches share the concurrency group `os-image-<ref>` with `cancel-in-progress: false` (`.github/workflows/os-image.yml:60-64`), so the second waits for the first. Fix: say to watch them one after the other.
