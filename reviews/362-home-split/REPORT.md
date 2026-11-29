# Package 362 laptop-home split

Step 2 stopped at the post-use memory guard. The split passed the pixel comparison and the 512 KiB median Pss bound. The existing 2% post-use assertion failed twice. `PROGRESS.md` holds the remaining work. [Draft PR #179](https://github.com/Ares-Empire/AresOS/pull/179)

## Done

The pre-split base is `b43d150ebfdbe2c4cec3580fe29a22bda3b58c48`. Its original entry is blob `b1f1ed13139455d8309117781a2891408eb2b6b9` (2,636 lines). Step 1 split it in `25c12453` and recorded the handoff in `ac660e8d`.

| File | Owner | Role |
|---|---|---|
| `os/config/usr/libexec/aresos-laptop-home` | Desktop | 462-line entry with GTK lifecycle, window placement, battery reading, environment and compatibility exports |
| `aresos_home/__init__.py` | Desktop | Package marker with a one-line docstring |
| `aresos_home/pictures.py` | Desktop | Icon reads, sandboxed PNG decode, Cairo icon surfaces and `IconWorker` |
| `aresos_home/look.py` | Desktop | `LookKit` drawing, layout, colour and text tools |
| `aresos_home/helper.py` | Hub | Kept town, catalogue and launch responses, helper connection and reconnect |
| `aresos_home/finder.py` | Hub | Finder row layout and ranking, with standard-library imports |
| `aresos_home/town.py` | Hub | Scene, geometry, hit testing, animation state, bar and finder rows |
| `aresos_home/paint.py` | Hub | `Painter(LookKit)`, including town logos, hotbar, clock and battery drawing, and finder |

The package sources are in `os/config/usr/lib/aresos-home/`. The test harness patches `idle_colour` on the painter's module, where the painter reads it. The step 2 checks in `os/ci/image-checks.sh` enforce the installed layout, types, ownership, modes, absence of bytecode caches, import origins and the entry's precedence over a readable decoy in both `PYTHONPATH` forms. `LAPTOP_HOME_LAYER` compares byte-for-byte with step 1. `docs/design/TEST-BENCH.md` points `build_scene` to `town.py` and `run_sandboxed` to `pictures.py`. The references in `HOME-OUTSIDE.md` and `LAPTOP-HOME.md` describe the original entry at the time those documents were written.

## Verified

### Step 1

- Compared the archived base against the split in Python 3.14.8. All 158 entry names matched kinds, including 71 equal constants. Recursive code matched for 59 functions and 114 methods with the planned `Painter` and `LookKit` constructor changes accounted for. All 453 function and global pairs resolved across 129 callables. `ast.parse` passed for all eight source files. [Mechanical output](evidence/step-1-mechanical.txt)
- Ran `python3 -m unittest discover -s os/tests -p '<module>' -v` separately for `test_aresos_laptop_home.py` (16 tests, `OK`, 6.469 s), `test_aresos_laptop_home_native.py` (38 tests, `OK (skipped=3)`, 54.467 s), and `test_aresos_shell_guardian.py` with `-k test_the_names_the_three_programs_share` (one test, `OK`, 0.033 s). The native skips were the layer-surface test and the two opt-in memory tests. [Resource tests](evidence/step-1-laptop-home.txt) · [Native tests](evidence/step-1-laptop-home-native.txt) · [Guardian test](evidence/step-1-shell-guardian.txt)

### Step 2 image and native checks

- `bash -n os/ci/image-checks.sh` and `compile()` on the edited 53f heredoc passed. Under `env -i HOME=/tmp PATH=/usr/bin /usr/bin/python3 -`, using the worktree entry and package paths, the heredoc printed `LAPTOP_HOME_IMPORTS` with the package and all six modules, `LAPTOP_HOME_GTK 4 22 cairo 1.28.0`, and `LAPTOP_HOME_DECODER decoded in bubblewrap`. [Output](evidence/step-2-image-local.txt)
- Fetched `gtk4-layer-shell-1.3.0-1.fc44.x86_64` from Fedora's release repository after discarding a Koji response that failed checksum verification. `sha256sum -c` printed `OK` for lock digest `9dd6c2bfc53b9dd1a7a03c9c18f381dcbd350a0abd692a9cae7377d658f852a1`. `rpm2cpio | cpio -idm` printed `143 blocks`. The extraction supplied both the library and the typelib. [Output](evidence/step-2-layer.txt)

Each module ran separately via `python3 -m unittest discover -s os/tests -p '<module>' -v`. The two laptop-home runs set `LAPTOP_HOME_REQUIRE_HEADLESS=1` and the absolute `LAPTOP_HOME_TEST_LAYER_DIR` pointing to the verified extraction's `usr/lib64`.

| Module | Result |
|---|---|
| `test_r29_image.py` | 10 tests in 0.005 s, `OK`. [Output](evidence/step-2-r29-image.txt) |
| `test_shell_assertions.py` | 9 tests in 2.908 s, `OK`. [Output](evidence/step-2-shell-assertions.txt) |
| `test_aresos_laptop_home.py` | 16 tests in 6.502 s, `OK`. [Output](evidence/step-2-laptop-home.txt) |
| `test_aresos_laptop_home_native.py` | 38 tests in 55.544 s, `OK (skipped=2)`. Layer and fallback reconnect both passed. Both skips were opt-in memory tests. [Output](evidence/step-2-laptop-home-native.txt) |

All eight `LAPTOP_HOME_TEST_BROKEN` runs selected one `WindowTest` and exited 1 on the expected assertion. `plots` also triggered the `past EDGE` assertion. [Tracebacks](evidence/step-2-paint-breaks.txt)

| Part | Test | Expected assertion |
|---|---|---|
| `background` | `WindowTest.test_day` | Terraces |
| `plots` | `WindowTest.test_day` | Empty plot slab on all four roads |
| `idle` | `WindowTest.test_day` | Idle house, `(25, 130, 143)` vs `(76, 112, 116)` |
| `gold_door` | `WindowTest.test_day` | Gold door, row 1 |
| `frame` | `WindowTest.test_day` | Frame |
| `view_mask` | `WindowTest.test_day` | Fade at `EDGE / 2` |
| `street_ends` | `WindowTest.test_day` | End sign plate, 127 against a maximum of 26 |
| `fades` | `WindowTest.test_night` | Night fade |

### Screenshots

Archived `25c12453` with the same four paths as the base. Both exports waited for launch particles to clear before saving each named screenshot. Each export ran the native module with `LAPTOP_HOME_TEST_PICTURES=1` and `-k WindowTest` using the verified layer. The base printed `Ran 4 tests in 42.159s` and `OK`. The split printed `Ran 4 tests in 42.323s` and `OK`. [Export-only patch](evidence/step-2-particle-wait.patch) · [Base output](evidence/step-2-pictures-base.txt) · [Split output](evidence/step-2-pictures-split.txt)

PIL compared ten 1920 × 1080 RGBA pairs. Each day pair matched exactly. Three night pairs matched exactly. `night-helper-away.png` differed by 21 pixels and `night-typing.png` by eight, all inside the 90 defined 2 × 2 star squares. Screenshots are under `.work/362/base/reviews/53f-native-home/pictures/` and `.work/362/split/reviews/53f-native-home/pictures/`, ten in each folder. [Pair-by-pair comparison](evidence/step-2-pixel-comparison.txt)

### Memory

Cleared `__pycache__` under each export's `os/config`. Alternated base and split three times via `python3 laptop_home_memory.py --runs 1` from each export's `os/tests`, using the verified layer. Each measured `GskCairoRenderer` after a redraw with two buffers of 8,100 KiB each. [Summary](evidence/step-2-memory.txt) · [JSONL with mappings](evidence/step-2-memory-samples.jsonl)

| Export | Run 1 Pss | Run 2 Pss | Run 3 Pss | Median Pss |
|---|---:|---:|---:|---:|
| Base | 67,916 KiB | 67,751 KiB | 67,599 KiB | 67,751 KiB |
| Split | 67,255 KiB | 67,031 KiB | 66,921 KiB | 67,031 KiB |

The median fell by 720 KiB and met the allowed increase of 512 KiB. Cleared worktree `os/config` caches before `LAPTOP_HOME_MEMORY_GUARD=1 python3 -B -m unittest discover -s os/tests -p 'test_aresos_laptop_home_native.py' -k MemoryGuardTest -v`. Both attempts passed the three-run 68,000 KiB median guard and ended `FAILED (failures=1)` on the post-use assertion. [First attempt](evidence/step-2-memory-guard-first.txt) · [Unchanged rerun](evidence/step-2-memory-guard.txt)

| Guard attempt | Initial Pss | Post-use Pss | Change | Above 2% limit |
|---|---:|---:|---:|---:|
| First, 81.472 s | 66,549 KiB | 67,937 KiB | +2.086% | 57.02 KiB |
| Rerun, 81.796 s | 65,847 KiB | 67,194 KiB | +2.046% | 30.06 KiB |

The largest mappings in the failed samples were the heap (13,832 and 13,812 KiB), the two 8,100 KiB Wayland buffers in each attempt, the largest GTK mapping (4,572 and 4,636 KiB), and the largest anonymous mapping outside the heap (3,036 and 3,068 KiB). In a separate paired `--runs 1 --used` diagnostic, base Pss changed from 66,786 to 66,590 KiB and split Pss from 65,014 to 67,657 KiB. Base file Pss fell by 1,260 KiB while split file Pss rose by 1,391 KiB. The measurements show variation in shared-library accounting. They leave the cause of the repeated assertion failure unconfirmed. [Diagnostic summary](evidence/step-2-memory-after-use.txt) · [Diagnostic mappings](evidence/step-2-memory-after-use-samples.jsonl)

### Hosted runs

Pushed and verified `94b9489fd4e57167e0aa3db2116cf69155d238b8` on `origin/pkg/362-home-split`. The repeated post-use failure triggered the brief's stop condition. Both required runs are pending and there are zero dispatches for this step.

| Workflow input | Run ID | Head SHA | Result |
|---|---|---|---|
| `checks_only=true` | Pending | Pending | Awaiting dispatch |
| `check_build=build` | Pending | Pending | Awaiting dispatch |

## Not verified

- Hosted regression count and built-image ownership, modes, package origins, decoy checks and layer preload. The local heredoc exercised the imports, GTK and the PNG sandbox with worktree paths.
- Manual use on the owner's desktop and the 60 MiB measurement on the real Intel compositor. The evidence here uses the private headless labwc fixture and its two Wayland buffers.
- The push hook reported an unavailable public-terms list. The staged diff and the evidence's home-path scan passed.

## Known limits

- A local image build from a used checkout can pick up `__pycache__` from `os/config`. The image check rejects it. The worktree's config caches were cleared for the guard, and hosted builds start from fresh checkouts.
- Repeated loads get a fresh entry and share cached `aresos_home.*` modules in the process. The entry battery patch and the shared `subprocess.Popen` patch are restored by their tests. The `idle_colour` paint break runs in the fixture child.
- The checkpoint retains one verified 37,357-byte RPM under `.work/362/layer/` after extraction cleanup. The 23 MiB in `.work/362/` includes `base/` and `split/` with their source and screenshots, `check_split.py`, `split_home.py`, `compare_pictures.py`, `measure-memory.sh`, and the layer-fetch, paint and memory logs. The `.work/` inventory found zero files over 500 MB.

## JUDGMENT-CALL

The brief set the entry contract, module boundaries and thresholds. I retained `PROGRESS.md` with the hosted checks pending because the unchanged guard failed on both attempts.

## PLAN-GAP

The existing relative guard counts file-backed shared pages at two separate times. The paired diagnostic recorded file Pss movement comparable to the size of the entire allowed increase. The 512 KiB base-versus-split criterion passed, and the post-use criterion remains open.

## For linux-aresos

- Image folders `/usr/lib/aresos-home/` and `/usr/lib/aresos-home/aresos_home/` are expected at `0755 root:root`.
- The seven package files `__init__.py`, `finder.py`, `helper.py`, `look.py`, `paint.py`, `pictures.py` and `town.py` are expected at `0644 root:root`.
- `/usr/libexec/aresos-laptop-home` remains the `0755 root:root` shebang entry. `os/ci/image-checks.sh` checks the installed files before loading the entry and checks the decoy from `/`. The existing image copy carries the new paths for R30.

## For linux-hub

`helper`, `finder`, `town` and `paint` belong to the hub. They may import desktop `look` and `pictures`. The desktop modules have no hub imports. The whole `build_scene` stays in `town`, and the old clock and battery drawing stay with the hotbar and finder in `Painter`. The core owns battery reading. Importing `helper` or `town` from another program can load OpenSSL through `asyncio`. The entry sets its `ssl` sentinel before `asyncio`, and `finder` stays independent of the package.

## Open questions

- What accounts for the repeated post-use Pss increase in the split's guard under the current laptop conditions?
