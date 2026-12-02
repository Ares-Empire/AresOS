# Release 29 pin

Release 29 is signed and published, and the update and rollback rehearsal passed. Draft PR 144 carries the same tools, guides, release records and Chrome shipment that passed the rehearsal. Pinning is the final release step. The lead runs hosted checks on the final PR head, merges, and sends the announcement. The laptop still runs R28. The owner chooses when to run `at update`. [Pinning PR](https://github.com/Ares-Empire/AresOS/pull/144)

## What changes for the owner

- The sound, microphone mute and brightness keys show a small pixel panel. Volume up unmutes sound, and brightness down stops at 1%.
- Chrome ships with Claude’s AresOS extension. Its **A** button appears in the toolbar and Chrome shows that it is managed. Claude’s Chrome tools stay off until the owner sets up the list of sites Claude must never touch.
- A planned stop asks Minecraft to save. With only the world open, the screen can go black during the save. The hub Terminal has a dark block and gate, and it opens in the desktop session.
- R29 also brings pixel window frames, hotbar app markers, click and edge look options, and the Prism sign-in callback. Deskflow ships with R30. [Full change list](R29-CHANGES.md)

## Signed image and tools

| Item | Value |
| --- | --- |
| Signed image | `ghcr.io/ares-empire/aresos@sha256:c00eda36a96459f8528ea47df9b26c372ca0f23c445a28e2f6b0d3d914949ebb` |
| Tag | `29-6731aafe4ddda2ff8e6a832e7c089517b4d673c6` |
| Published source | `6731aafe4ddda2ff8e6a832e7c089517b4d673c6` |
| Qualified source | `e271e63576e60eae147f10cc0ec0b83e36897700` |
| Signature | Keyless Cosign. Workflow identity `os-image.yml@refs/heads/pkg/331-release-29` and issuer `https://token.actions.githubusercontent.com` |
| Owner tools | Version 7. Package 43’s unmerged branch already uses version 6 for a different bundle. |
| Tools SHA-256 fingerprint | `4b35243c8390b275fb94a7648d81fecb2078b54213d7e28ebfe7c81def3999c8` |

The published R29 record, active pin and payload copy are byte-identical. The release record deliberately omits `owner_review`: the verifier compares the exact publish artifact, so adding a field would fail verification. The owner’s authorization is recorded separately in T480. [Release record](../../os/manifest/releases/29.json)

## Hosted evidence

| Evidence | Result |
| --- | --- |
| [Publish](https://github.com/Ares-Empire/AresOS/actions/runs/46579292436) | Signed the exact digest. The image comparison classified all 199 changed paths. Both build VM passes proved the guardian and latched recovery after the game process was killed. |
| [Cut checks](https://github.com/Ares-Empire/AresOS/actions/runs/46561208261) and [cut baseline 9](https://github.com/Ares-Empire/AresOS/actions/runs/46567708016) | Passed on the published source. The historical baseline receipt passed its input check. |
| [Checks 19](https://github.com/Ares-Empire/AresOS/actions/runs/46821784298) | Regressions and the full ways-back model passed on the qualifying head. |
| [Baseline 14](https://github.com/Ares-Empire/AresOS/actions/runs/46806981887) | Passed on `685d8de0`. Its receipt matched the qualifying inputs before the later host receipt refresh. |
| [Qualifying rehearsal](https://github.com/Ares-Empire/AresOS/actions/runs/46826867735) | Passed on `e271e635` with native device checks, verified signatures, v5 → v7 tools, R29 first boot, R28 rollback and forward to R29. The rehearsal preserved the planted home and saves, kept the stock pin, retired R27, and matched the protected Windows disk at all 18 audits. Windows started with the Linux disk attached and detached. |

The [qualification receipt](runs/release-29-46826867735/release-29-qualification.json) and [step 11 evidence](PROGRESS.md#step-11-the-passing-walk-recorded) record which checks ran in the VM. [Checks 18](https://github.com/Ares-Empire/AresOS/actions/runs/46802458489) also passed on the baseline 14 head. The successful [dry run 3](https://github.com/Ares-Empire/AresOS/actions/runs/46539124776) had zero unexplained paths.

## Reviews

| Review | Verdict |
| --- | --- |
| [Fable final review](FINAL-REVIEW-FABLE.md) | SAFE on `5bbad38b`, conditional on equality at the pin. |
| [Codex Sol final review](FINAL-REVIEW-CODEX.md) | NOT SAFE on `5bbad38b` because of the failed-update card overlap. The signed image, tools and guides matched. |
| [Opus verification of the overlap](FINAL-REVIEW-VERIFY.md) | KNOWN-LIMIT. The cost is at most one extra failed boot under the conditions below. |
| [Lead’s final decision](PROGRESS.md#lead-the-step-11-final-review-2026-12-02) | SAFE for `5bbad38b` with the written limits, the pre-merge equality check, hosted checks on the final PR head, and both save reminders in the announcement. |
| [Cut review](REVIEW-15.md), [release workflow](REVIEW-16.md), [record and tools](REVIEW-17.md) | SAFE for cut slice A at `eca0352b`, SAFE for the publish wiring through `b4429dfd`, and SAFE for the record and tools at `c304275e`. |
| [Rehearsal fix 1](FIXCHECK-REHEARSAL-1.md), [fix 2](FIXCHECK-REHEARSAL-2.md) | SAFE for the Terminal cwd fix and SAFE for the login dependency and Chrome retry fixes. |
| [Rehearsal fix 3](FIXCHECK-REHEARSAL-3.md), [fix 4](FIXCHECK-REHEARSAL-4.md) | NOT SAFE on `22bc296b` for two readiness and Chrome findings. Both were fixed. The follow-up was SAFE on `3e330119`. |
| [Rehearsal fix 5](FIXCHECK-REHEARSAL-5.md) | SAFE on `91f51692` for the receipt reader fix, checked offline against earlier run evidence. Rehearsal 5 then exercised the complete route. |

## Known limits

| Trigger | Effect |
| --- | --- |
| R28 returns after an update restart and the owner follows “does not start” before running `at check`. [Failed-update card, lines 20 and 22](../../docs/EMERGENCY.md#failed-or-bad-update) | Usually it boots R28 again and “was not applied” is still available. If R29 already became the default, this can cost one extra failed R29 boot before Windows → Help. The verifier found no data loss on that route. R30 should say to stay and check first whenever a Linux session is usable. |
| The owner restarts out of R28 while a real world is open. The VM rehearsed the save gate in SETUP with planted files. | The instructions fail safe. If Alt+F4 does not produce “Minecraft was closed. Nothing is wrong.”, go to Help before restarting. Restarting anyway can lose changes since the last autosave. |
| The supervisor crashes during logout after Minecraft closes and before the compositor receives its stop signal (T645). | The screen can stay black until the owner uses the power button or the recovery chord. Minecraft has already closed. |
| The game-scope check reads status immediately after it kills the test JVM. | A status read failure or `SETUP` can satisfy the walk if scope placement, memory limit and wrapper exit agree. The qualifying walk did observe `RECOVERY/killed`. Both build VM passes independently required latched `RECOVERY/killed` with no JVM after 12 seconds on the same build with the CI overlay. |
| The R29 desktop fails to start and `at check` cannot find labwc and Terminal. | The owner goes to Help before trying `previous`. The recovery console, the saved boot-menu title and Windows remain available. The labwc rebuild still needs the laptop check. |
| The save cover appears on a planned stop, or a building session switches the world off. | The temporary black cover and the black world-off state with its small close message can look like a freeze. The Frozen-laptop card does not name these states. Its ten-minute rule gives the save time to finish. A timed-out save is recorded as unconfirmed and shutdown can continue. |
| A site request arrives after Chrome C6’s pre-write sample, or Chrome lists the startup URL without loading the page. | The sample can miss that traffic or a page-load failure. C6 proves tab enumeration and the four refusals, with the startup page hit recorded as a diagnostic. |
| The Chrome or helper polling loop starts its last subprocess just before the deadline. | The final call can overrun the nominal deadline within its own timeout. Chrome has a 150 s closed-gate wait and a 60 s tab wait. The fix check accepted a ready helper at 319 s and a tab match at 79 s, past the 300 s and 60 s deadlines. |
| Control restarts or is temporarily busy during Chrome C6, or the qualification fetch diagnostic is unavailable. | A retry can hide a transient error or restart because only the final reply is kept. A busy reply during one of the four refusal calls can stop a healthy walk. The optional lookup can leave the reason for a missing fetch result unclear. |
| The real desktop has different XDG lookup paths or a different window takes focus. | The MIME probe can see Prism’s packaged default while the desktop resolves another handler. The typed PATH probe can miss Terminal, and VT and screenshot checks alone do not prove which window takes password input. |
| The helper listens and the supervisor reports SETUP after a setup-window spawn failure. | The readiness probe can pass without that window. The separate Terminal launch and identity checks still apply. The expanded login dependency scan can also see escaped units absent from the laptop’s test snapshot and stop if it finds an invalid edge. |
| A second Terminal child appears after the probe has already matched the expected Bash child. | The startup probe can miss that later process. A second child that persists during the check still prevents a pass. |
| R28’s Minecraft jar opens a world last saved by R29’s jar. | The walk proved preservation and access with planted files. Opening a real world in this direction remains untested. |
| R27 is already staged under R28 when the v5 tools installer is run. | The installer refuses with “Unexpected staged switch” or “Unexpected staged update”. The fixture verified zero changes to deployments or tools state. |
| A Terminal reminder is missed before a confirmation or return step. | `at check` can refuse without making changes. Both current guide reminders are present. The guide-test loop does not cover every reminder. |
| Alt+Tab followed by Escape leaves the world without keyboard input. | Switch away and back to restore the keys. The live Prism sign-in and Chrome setup with the owner’s usual profiles still need their own sitting. |
| The three files added to the pending list after qualification are read as though they were part of the hosted walk. | The selector in `os/ci/checkout_sources.py` and the tests `test_checkout_sources.py` and `test_owner_path.py` changed in step 11 to record and check acceptance. Together with 13 rows from the main merge, they are recorded for R30. The ledger reports zero removals and no pending pin, tool or guide paths. [Pending rebind](../../os/manifest/ci/16/pending-rebind.json) |

## R30 follow-up

- Include Deskflow (B321) and the guard takeover fix (B321b). Give the B321b OS files their lead read before the cut and close the guard-death second-core issue (T679). Use the post-cut native home and outside-search changes as R30 inputs, including the Super route and its deferred IN_WORLD proof.
- Fix the mid-logout black session (T645). Reword the failed-update and Frozen-laptop cards, and cover the Terminal reminders and the real-world save and rollback cases. Track real pointer-lock and Prism sign-in behavior on the laptop.
- Make the deployment walk poll for latched killed recovery with no JVM. Verify the focused toplevel before typing and carry the session’s XDG lookup variables through Prism testing. Test mixed and escaped missing systemd requirements and distinguish a listening helper from a visible SETUP window.
- Make Chrome C6 require a startup-page hit and check gate traffic again at teardown. Record transient errors or the service restart count and report fetch diagnostic errors. Bound each polling subprocess by time remaining, and account for busy replies during the refusal calls.
- Keep the B368 Fedora archive fallback for pinned labwc inputs and decide B368b’s package-lock policy (T699). Cache the mod’s pinned Maven inputs to avoid another Central 429. Keep the tool mirror’s dependency-closure proof.
- Tighten image-diff tests for malformed account rows, sysusers declaration mode and extra lines. Verify primary GID 250, the gshadow marker and the `var/usrlocal` sysusers handling. Add a laptop test that checks every host-walk hash and rebind the pending rows in the next rehearsal.
- Move the project review docs to the central review policy while keeping the tool security bar, release gates and Fable final review. Backfill the B367 family, R29 port and gate reviews, update the Super/23c handoff, and correct the budget line when those docs next change.

## Budget used

| Dispatch | Used | Cap or reviewed limit | Runner minutes |
| --- | ---: | --- | ---: |
| Checks | 19 | 19 | 1,192 |
| Historical baselines | 14 | 14 | 1,283 |
| Dry runs | 3 | 3 | 112 |
| Publish jobs | 2 | 2 reviewed, both current publish caps 0 | 44 |
| Qualifying rehearsal | 6 | 6 | 448 |
| Resolve | 1 | 1 | 17 |
| Other branch jobs | 4 | Included in minute cap | 4 |
| **Total** | **45 dispatches and 4 other charged runs** | **6,290 minutes** | **3,100** |

The qualifying authorization ledger reports 2,982 minutes before its 345-minute reservation. The successful job ran from 06:43:27 to 08:41:18 UTC, which the ledger’s rounding charges as 118 minutes. Rehearsal charges were [117](https://github.com/Ares-Empire/AresOS/actions/runs/46629629442), [95](https://github.com/Ares-Empire/AresOS/actions/runs/46692312313) and [97](https://github.com/Ares-Empire/AresOS/actions/runs/46757068402) minutes for the three harness stops, [1](https://github.com/Ares-Empire/AresOS/actions/runs/46800521633) for the refused dispatch, [20](https://github.com/Ares-Empire/AresOS/actions/runs/46819084393) for the live-ISO shutdown flake, and 118 for the pass. There was one successful upload. The first [publish dispatch](https://github.com/Ares-Empire/AresOS/actions/runs/46550380423) stopped at a Maven Central 429 before upload. API review spend was **$18.22**. [Caps](../../os/ci/rehearsal-331-caps.json) · [Ledger policy](../../os/ci/rehearsal-packages.json)

## Step 12 verification

Main advanced 22 commits beyond the cut. Merge commit `b747b7ea2affe2c7daabc095164b43c4c06d8776` has parents `f5299609` and `2b55e544`. None of the eight conflicts was in an owner-facing path.

| Conflict | Resolution |
| --- | --- |
| `.github/workflows/os-image.yml` | Kept the guarded R29 routes and package 331 selector. Took main’s Deskflow and tool-mirror jobs, and kept the tool-mirror fill isolated from R29 dispatches. |
| `os/ci/install-tools.sh` | Took main’s installer, including its retry and dependency-closure changes. |
| `os/ci/overlay/checks.py` | Kept main’s session and native-home checks and the R29 Prism failure diagnostic used by the Control pass. The diagnostic uses main’s credential check before saving excerpts. |
| `os/ci/toolchain-fill.sh` | Took main’s mirror writer. |
| `os/ci/toolchain_mirror.py` | Took main’s mirror reader and validation. |
| `os/manifest/ci/16/pending-rebind.json` | Kept the package 331 record and history and carried main’s notes that were still pending. Recomputed current hashes with `rebind.py pending`. |
| `os/tests/test_ci_api_permissions.py` | Kept both permission checks, for the mirror fill and the R29 dry run. |
| `os/tests/test_toolchain_mirror.py` | Kept main’s mirror tests and counted the R29 fetch consumers alongside main’s consumers. |

`os/ci/checkout_sources.py` continues to select package 331. The exact hosted bindings and qualification receipt stayed intact. The following command printed `pending: 16 bound files differ from the active bindings, 0 removed`.

```bash
python3 -B reviews/27-first-update-release/rebind.py pending "331 step 12 merges main through 2b55e544 and records post-cut bound inputs for R30."
```

### Equality at the pin

The two diff commands exited 0 with empty output. Each `git ls-tree` comparison matched the mode, type and object ID. The status page matches the step 11 record at `f5299609`.

```bash
qualified=e271e63576e60eae147f10cc0ec0b83e36897700
paths=(os/owner-tools os/manifest/release.json os/manifest/releases docs/OWNER-TOOLS.md docs/INSTALL.md docs/EMERGENCY.md docs/INSTALL-REFERENCE.md docs/INSTALL-PROCEDURES.md control/chrome/builds.json)
git diff --exit-code "$qualified" HEAD -- "${paths[@]}"
for path in "${paths[@]}"; do
  entry=$(git ls-tree HEAD -- "$path")
  test -n "$entry" && test "$entry" = "$(git ls-tree "$qualified" -- "$path")" || exit 1
  printf '%s\n' "$entry"
done
git diff --exit-code f5299609 HEAD -- docs/INSTALL-STATUS.md os/ci/rehearsal-331-caps.json os/ci/rehearsal-packages.json
```

| Path | Mode and type | Git object |
| --- | --- | --- |
| `os/owner-tools` | `040000 tree` | `f8bff81e6629d0a8093705e506b7b62135c4687e` |
| `os/manifest/release.json` | `100644 blob` | `d5b56d8d96a2cc4148f5a4620f7dd38642dfa67d` |
| `os/manifest/releases` | `040000 tree` | `101299ec3779b2930441fc3c914c92ff91ae8c15` |
| `docs/OWNER-TOOLS.md` | `100644 blob` | `5fe3d769421b3a49e0e113e2f857d396133d181a` |
| `docs/INSTALL.md` | `100644 blob` | `a7093c82f5818691da9eb8bdf64ade49bf7b6222` |
| `docs/EMERGENCY.md` | `100644 blob` | `50748dca21960afb9e82c6ff04b05c004516a74e` |
| `docs/INSTALL-REFERENCE.md` | `100644 blob` | `56f176ed7be879f34f9c82075c22521e56924f3d` |
| `docs/INSTALL-PROCEDURES.md` | `100644 blob` | `f19a4b0c9809c408ab8fc1cd3e95f091a7083872` |
| `control/chrome/builds.json` | `100644 blob` | `658454f65256ed6eb720cc5f8b852c40a331f459` |

This command made the stand-in candidate in a worktree scratch directory. `prepare_candidate()` called `candidate_equality()`, which returned `equal=True` with fingerprint `4b35243c8390b275fb94a7648d81fecb2078b54213d7e28ebfe7c81def3999c8`. It printed the tools tree `f8bff81e`, pin blob `d5b56d8d` and tools guide blob `5fe3d769`. The table check printed `PASS active source bindings are package 331`. An initial invocation supplied a decoded record to the stand-in generator. The successful invocation passed the record bytes.

```bash
export TMPDIR="$PWD/.work/331-step12/tmp"
PYTHONPATH=os/ci python3 -B - <<'PY'
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import release29_walk as walk
from checkout_sources import active_tables

head = walk.r28.git('rev-parse', 'HEAD').decode().strip()
record = Path('os/manifest/releases/28.json').read_bytes()
with tempfile.TemporaryDirectory() as work:
    vm = SimpleNamespace(td=SimpleNamespace(WORK=Path(work)))
    prepared = SimpleNamespace(records={'28': record})
    result = walk.prepare_candidate(vm, prepared, head).equality
    assert result['equal'] is True
    print(result)
tables = active_tables(Path('.'))
binding = json.loads(Path('os/manifest/ci/331/source-bindings.json').read_text())
assert tables == [(row['name'], row['sources']) for row in binding['tables']]
print('PASS active source bindings are package 331')
PY
```

### Local tests

Python 3.14.8 ran each module separately with a worktree-local `TMPDIR` and `PYTHONDONTWRITEBYTECODE=1`. The table gives the final result for each module, using this command.

```bash
python3 -m unittest discover -s os/tests -p '<module>.py'
```

All 46 modules reported `OK`, with 1,792 tests counted and 22 skips. The full suite, privileged checks, image build and VM qualification belong to the hosted evidence above.

| Module | Tests | Time | Result |
| --- | ---: | ---: | --- |
| `test_checkout_sources.py` | 10 | 1.078s | `OK` |
| `test_release29_workflow.py` | 31 | 2.760s | `OK` |
| `test_rehearsal_budget.py` | 6 | 0.115s | `OK` |
| `test_ci_api_permissions.py` | 4 | 7.886s | `OK` |
| `test_vm_search_check.py` | 11 | 2.028s | `OK` |
| `test_toolchain_mirror.py` | 61 | 66.736s | `OK` |
| `test_control_vm.py` | 110 | 2.889s | `OK` |
| `test_check_build.py` | 1 | 0.012s | `OK` |
| `test_check_resolve.py` | 4 | 0.037s | `OK` |
| `test_ways_back_probe.py` | 57 | 154.794s | `OK` |
| `test_owner_equality.py` | 12 | 92.491s | `OK` |
| `test_owner_path.py` | 51 | 1.269s | `OK` |
| `test_owner_guide_output.py` | 2 | 0.176s | `OK` |
| `test_owner_walk.py` | 41 | 631.819s | `OK` |
| `test_release29_rehearsal.py` | 44 | 87.470s | `OK` |
| `test_aresos_cover.py` | 12 | 10.944s | `OK` |
| `test_aresos_deskflow.py` | 28 | 37.206s | `OK` |
| `test_aresos_desktop.py` | 233 | 263.970s | `OK (skipped=1)` |
| `test_aresos_guardian.py` | 110 | 6.993s | `OK` |
| `test_aresos_guardian_loop.py` | 50 | 143.207s | `OK` |
| `test_aresos_home.py` | 58 | 6.676s | `OK (skipped=21)` |
| `test_aresos_home_search.py` | 10 | 0.086s | `OK` |
| `test_aresos_shell.py` | 81 | 21.927s | `OK` |
| `test_aresos_shell_discovery.py` | 37 | 0.120s | `OK` |
| `test_aresos_shell_followups.py` | 11 | 0.303s | `OK` |
| `test_aresos_shell_guardian.py` | 30 | 0.131s | `OK` |
| `test_aresos_shell_home.py` | 17 | 0.051s | `OK` |
| `test_aresos_shell_icons.py` | 43 | 0.978s | `OK` |
| `test_aresos_shell_open_apps.py` | 34 | 3.296s | `OK` |
| `test_aresos_shell_protocol.py` | 22 | 0.656s | `OK` |
| `test_aresos_shell_search.py` | 73 | 0.384s | `OK` |
| `test_aresos_shell_views.py` | 45 | 1.541s | `OK` |
| `test_bench_agent.py` | 5 | 0.024s | `OK` |
| `test_control_image.py` | 49 | 6.425s | `OK` |
| `test_deskflow_vm.py` | 34 | 0.030s | `OK` |
| `test_everyday_account.py` | 37 | 0.096s | `OK` |
| `test_input_portal_layers.py` | 3 | 0.008s | `OK` |
| `test_input_sharing.py` | 5 | 0.027s | `OK` |
| `test_labwc_stage.py` | 147 | 17.623s | `OK` |
| `test_r29_image.py` | 10 | 0.010s | `OK` |
| `test_release28.py` | 94 | 77.595s | `OK` |
| `test_shell_assertions.py` | 10 | 3.290s | `OK` |
| `test_ci_step_environment.py` | 4 | 31.403s | `OK` |
| `test_owner_staged_release.py` | 7 | 0.072s | `OK` |
| `test_bench_dispatch.py` | 7 | 0.255s | `OK` |
| `test_release27.py` | 41 | 7.673s | `OK` |

The first mirror test run found the throwaway build still selected for `toolchain-cache`. The merge now excludes that mode independently of the bench rule. The first Control VM run found that the Prism diagnostic tried to scan a numeric return code as text. The merge now checks only text fields and the fixture supplies both output streams. The first rehearsal module run reported `STOP: R29 host walk probe settings differ` against the old receipt. The merge changed the shell helper hash, so the module was rerun after the receipt refresh. The checked-in assertions all stayed in place.

### Host walk and final files

`python3 -B reviews/331-release-29/walk-host.py` printed `PASS historical R29 baseline through confirmed R28 with tools v5` and `PASS package 331 synthetic baseline and candidate host walk with 324 sources`. The receipt changed its shell-helper setting and 13 source hashes. Checkout replay agreed for all 324 current receipt hashes and for all 324 original qualification hashes at `e271e635`.

The diagnostics kept the changed shell-helper hashes in the two passing cases and the simulated bad-helper case. A normalized comparison confirmed the remaining differences were generated request IDs, loopback ports and the synthetic extension ID. Those values were restored to the recorded copies.

Both `cmp os/manifest/release.json os/manifest/releases/29.json` and `cmp os/manifest/release.json os/owner-tools/payload/release.json` exited 0. `sha256sum os/owner-tools/payload/SHA256SUMS` printed the v7 fingerprint above. `bash -n os/ci/install-tools.sh os/ci/toolchain-fill.sh` and the repo privacy workflow's shell check passed. The PR diff passed `git diff --check origin/main HEAD`. A first-parent diff check flagged pre-existing whitespace in main's labwc patch and review evidence. `find .work -type f -size +500M -print` printed no paths. Step 12 used zero hosted dispatches.

## Judgment call

The lead accepted the failed-update card’s wording as a known limit. Clarifying it in the pin would change a bound guide and require a new qualifying rehearsal, so the wording change waits for R30. The announcement carries both reminders for the owner.

## Plan gap

The final-head hosted check still needs a reviewed checks allowance. Package 331 has spent 19 of 19 checks dispatches. The lead owns that allowance and the dispatch.

## Open questions and handoff

- The live R28 close message and save, R29 laptop desktop and Prism sign-in, and loading an R29-saved world under R28 remain laptop checks. The [R29 test list](R29-TEST-LIST.md) carries the owner’s live checks.
- After merging, fill in the announced commit from main, check this message against that commit, and send it to the owner.

### Owner’s line for after merge

> R29 adds the level indicator, Chrome Control (off until you set your never-list), the save cover and the hub Terminal. Run `at update` when you want. Before every restart out of R28, if Minecraft is open, close it with Alt+F4 and wait for “Minecraft was closed. Nothing is wrong.” On R29 the screen can go black for a few seconds while the world saves.
>
> Image `ghcr.io/ares-empire/aresos@sha256:c00eda36a96459f8528ea47df9b26c372ca0f23c445a28e2f6b0d3d914949ebb`
>
> Announced commit `<merge commit on main>`
>
> Tools v7 fingerprint `4b35243c8390b275fb94a7648d81fecb2078b54213d7e28ebfe7c81def3999c8`

## Addendum: the merge check (the lead, 2026-12-02)

The step 12 merge of main (`b747b7ea`) was checked by a fresh Opus reviewer (MERGE-CHECK.md; $1.58): **SAFE for
`b0721d6c`**. R30 items from it:
- Test the R29 routes' exclusion of `toolchain-cache` and `deskflow` modes (test_release29_workflow.py:98,
  test_toolchain_mirror.py:1491).
- Run the Prism credential check on the full output before trimming (checks.py:167-173), and patch
  `read_desktop_runtime` in test_control_vm so it never reads a live runtime file.
- R29's own format 2 tool mirrors are no longer read after the merge (loud and cheap; R29 is published).
