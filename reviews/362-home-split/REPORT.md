# Package 362 laptop-home split

The split passed the pixel comparison and the 512 KiB median Pss bound. The lead’s follow-up rule, set before the follow-up measurements, cleared the memory gate after two failures of the existing 2% post-use assertion: the split grows a little more after use but starts and ends lower (Known limits). Review 1: SAFE. The hosted regression suite and throwaway image build passed. [Draft PR #179](https://github.com/Ares-Empire/AresOS/pull/179)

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

The largest mappings in the failed samples were the heap (13,832 and 13,812 KiB), the two 8,100 KiB Wayland buffers in each attempt, the largest GTK mapping (4,572 and 4,636 KiB), and the largest anonymous mapping outside the heap (3,036 and 3,068 KiB). In a separate paired `--runs 1 --used` diagnostic, base Pss changed from 66,786 to 66,590 KiB and split Pss from 65,014 to 67,657 KiB. Base file Pss fell by 1,260 KiB while split file Pss rose by 1,391 KiB. The paired diagnostic prompted the lead’s follow-up rule. [Diagnostic summary](evidence/step-2-memory-after-use.txt) · [Diagnostic mappings](evidence/step-2-memory-after-use-samples.jsonl)

#### Base guards and alternating used samples

Reverified the RPM against the lock (`OK`, then `143 blocks` on extraction). The base export ran the unchanged `LAPTOP_HOME_MEMORY_GUARD=1 python3 -B -m unittest discover -s os/tests -p test_aresos_laptop_home_native.py -k MemoryGuardTest -v` command twice with cleared config bytecode caches, `LAPTOP_HOME_REQUIRE_HEADLESS=1` and the absolute layer path. A Python return observer in the test runner logged the sampler results used by the assertions, including the values for passing tests. It restored the original `PYTHONPATH` and Python import path before the guard loaded. [Attempt 1](evidence/step-2-memory-guard-base-1.txt) · [Attempt 2](evidence/step-2-memory-guard-base-2.txt)

| Attempt | Initial | Post-use | Growth | Rest median | Result |
|---|---:|---:|---:|---:|---|
| 1 | 66,267 | 67,403 | +1,136 (+1.714%) | 66,124 | `OK` (81.474 s) |
| 2 | 66,254 | 67,273 | +1,019 (+1.538%) | 65,998 | `OK` (81.556 s) |

All memory values are in KiB. With both export config caches cleared, the headless sampler ran `python3 laptop_home_memory.py --runs 1 --used` from each export’s `os/tests`, alternating base and split five times in that order with the same layer. It read `Pss`, `Pss_Anon` and `Pss_File` from `/proc/<pid>/smaps_rollup` at rest after a redraw and again at rest after use. The same process and two Wayland buffers were observed at both points in each run. Each cell shows initial → post-use (change). [Samples and largest mappings](evidence/step-2-memory-alternating-used.jsonl)

| Run | Pss | Pss_Anon | Pss_File |
|---|---:|---:|---:|
| Base 1 | 66,926 → 68,040 (+1,114) | 31,236 → 32,256 (+1,020) | 19,490 → 19,584 (+94) |
| Split 1 | 66,357 → 67,791 (+1,434) | 30,732 → 31,972 (+1,240) | 19,425 → 19,619 (+194) |
| Base 2 | 66,785 → 67,985 (+1,200) | 31,176 → 32,312 (+1,136) | 19,409 → 19,473 (+64) |
| Split 2 | 66,476 → 67,862 (+1,386) | 30,708 → 31,968 (+1,260) | 19,568 → 19,694 (+126) |
| Base 3 | 66,982 → 68,042 (+1,060) | 31,276 → 32,272 (+996) | 19,506 → 19,570 (+64) |
| Split 3 | 66,294 → 67,647 (+1,353) | 30,696 → 31,920 (+1,224) | 19,398 → 19,527 (+129) |
| Base 4 | 67,021 → 68,095 (+1,074) | 31,268 → 32,236 (+968) | 19,553 → 19,659 (+106) |
| Split 4 | 66,264 → 67,676 (+1,412) | 30,720 → 32,008 (+1,288) | 19,344 → 19,468 (+124) |
| Base 5 | 66,875 → 68,106 (+1,231) | 31,176 → 32,236 (+1,060) | 19,499 → 19,670 (+171) |
| Split 5 | 66,094 → 67,503 (+1,409) | 30,716 → 31,996 (+1,280) | 19,178 → 19,307 (+129) |

Median growth is the median of the five per-run changes in each field.

| Export | Pss growth | Pss_Anon growth | Pss_File growth |
|---|---:|---:|---:|
| Base | +1,114 | +1,020 | +94 |
| Split | +1,409 | +1,260 | +129 |
| Split − base | +295 | +240 | +35 |

### Hosted runs

Pushed step 2 head `d0924f14468efa26d7dfe60d993771f820ce5255` to `origin/pkg/362-home-split` and verified the remote head. Dispatched `gh workflow run "OS image" --ref pkg/362-home-split` once per input below. Checked both head SHAs with `gh run view` and watched the regressions followed by the image build with `gh run watch <id> --exit-status --interval 60`. Both watchers exited 0.

| Workflow input | Run ID | Head SHA | Result |
|---|---|---|---|
| `checks_only=true` | [46294838102](https://github.com/Ares-Empire/AresOS/actions/runs/46294838102) | `d0924f14468efa26d7dfe60d993771f820ce5255` | Success |
| `check_build=build` | [46294841231](https://github.com/Ares-Empire/AresOS/actions/runs/46294841231) | `d0924f14468efa26d7dfe60d993771f820ce5255` | Success |

- Regressions printed `Ran 2683 tests in 1801.664s` and `OK (skipped=24)`. The owner-tools check printed `PASS 17 destination refusals with zero writes; copied payload equals source`. The live system manager check passed with 434 unit files and 421 unit names. The full ways-back model step was skipped by its source-change check.
- The throwaway image passed the entry and package layout, ownership, modes and bytecode checks. It loaded the package and all six modules from the image's package directory, printed `LAPTOP_HOME_GTK 4 22 cairo 1.28.0` and `LAPTOP_HOME_DECODER decoded in bubblewrap`, and passed both decoy cases. It printed `LAPTOP_HOME_LAYER_SHELL 1.3.0`, `IMAGE_CHECKS_PASSED`, `CHECK_BUILD_PASSED` and `CHECK_BUILD_VM_PASSED`. [Hosted log excerpts](evidence/step-2-hosted.txt)

## Not verified

- Hosted package visibility metadata. The regression workflow reported that its organization job token could not verify it.
- Manual use on the owner's desktop and the 60 MiB measurement on the real Intel compositor. The evidence here uses the private headless labwc fixture and its two Wayland buffers.
- The push hook reported an unavailable public-terms list. The staged diff and the evidence's home-path scan passed.

## Known limits

- **The 2% post-use guard and the split** (corrected by the lead after review 1’s should-fix). The guard compares the growth of total `Pss`, which moves with shared-library accounting on a live desktop. Both base guards passed (+1.714%, +1.538%); the two split attempts failed by 57.02 and 30.06 KiB. In the five alternated pairs the split grew more every time: median post-use `Pss_Anon` growth +1,260 KiB against +1,020 KiB on base, a repeatable difference of 240 KiB, and every split run crossed 2% while every base run stayed below it. The split starts lower, though (median initial `Pss_Anon` 520 KiB below base’s) and ends lower: its median post-use total `Pss` is 366 KiB and its `Pss_Anon` 284 KiB below base’s. Why it grows more is not known. The lead’s rule, set before these measurements, allows up to 256 KiB of extra anonymous growth, so the gate is cleared; this is a known limit, not measurement noise. In the earlier diagnostic pair, file-backed Pss moved by −1,260 KiB on base and +1,391 KiB on split. Follow-up (board T639): the guard counts anonymous memory and the absolute footprint instead of relative total `Pss`.
- A local image build from a used checkout can pick up `__pycache__` from `os/config`. The image check rejects it. The worktree's config caches were cleared for the guard, and hosted builds start from fresh checkouts.
- Repeated loads get a fresh entry and share cached `aresos_home.*` modules in the process. The entry battery patch and the shared `subprocess.Popen` patch are restored by their tests. The `idle_colour` paint break runs in the fixture child. Two different trees loaded in one interpreter share the first tree’s `aresos_home` modules (review 1, nit): the image checks and the step 2 comparisons use a fresh process per tree, and any future comparison between trees must too.
- The image check’s fallback probe for the decoder’s sandbox (`os/ci/image-checks.sh`, the `/usr/bin/true` probe; there before this package) uses fewer namespace flags than the decoder, so in a restricted environment it can pass while the decoder fails (review 1, nit). It should use the decoder’s flags. The file is `linux-aresos`’s; sent to it with the `os/` read.
- The layer extraction was removed after the measurements. `.work/362/` retains one verified 37,357-byte RPM in `layer/`, the base and split exports with ten screenshots each, the split and comparison scripts, `measure-memory.sh`, the guard observer, the layer-fetch and paint logs, and the memory and hosted-run transcripts in `continuation/`. The `.work/` inventory found zero files over 500 MB.

## JUDGMENT-CALL

None for the owner. The memory gate was cleared by a rule the lead set before the follow-up measurements (Known limits). The continuation used a test-runner observer to capture the exact guard readings on a passing run.

## PLAN-GAP

The lead supplied the baseline guard runs and the anonymous-growth criterion after the original brief paused on the relative guard. The follow-up results are in Known limits.

## For linux-aresos

- Image folders `/usr/lib/aresos-home/` and `/usr/lib/aresos-home/aresos_home/` are expected at `0755 root:root`.
- The seven package files `__init__.py`, `finder.py`, `helper.py`, `look.py`, `paint.py`, `pictures.py` and `town.py` are expected at `0644 root:root`.
- `/usr/libexec/aresos-laptop-home` remains the `0755 root:root` shebang entry. `os/ci/image-checks.sh` checks the installed files before loading the entry and checks the decoy from `/`. The existing image copy carries the new paths for R30.

## For linux-hub

`helper`, `finder`, `town` and `paint` belong to the hub. They may import desktop `look` and `pictures`. The desktop modules have no hub imports. The whole `build_scene` stays in `town`, and the old clock and battery drawing stay with the hotbar and finder in `Painter`. The core owns battery reading. Importing `helper` or `town` from another program can load OpenSSL through `asyncio`. The entry sets its `ssl` sentinel before `asyncio`, and `finder` stays independent of the package.

## Reads before merge (2026-11-29)

- **`linux-hub`, its four modules at `8846a8d2`: reads clean.** The map matches the agreement; nothing blocks B361 (no shared file; views still get `revision` as a string, `helper.py`'s `HelperView`) or package 6 (`finder` stays free of the package). Package 6's brief takes the note that any program importing `helper` sets the `ssl` sentinel before `asyncio`.
- **`linux-aresos`, the `os/` diff at `8846a8d2`: clean, may merge now.** It checked the pinned directories and seven files with owners and modes, no `/usr/libexec/__pycache__`, the import-origin probe, the decoy test from `/` with both `PYTHONPATH` forms, MODULES forced to the front, `take_token` still clearing the token and `LD_PRELOAD`, and the one harness line. Standard-library imports before that line still follow `PYTHONPATH`: the same user's environment, not a boundary, and unchanged by the split. R29's gates bind to the merge base `ebc117e8`, so this rides R30. The decoder-probe nit stays out of this package; `linux-aresos` fixes it when it next touches `image-checks.sh`.

## Open questions

None for package 362.
