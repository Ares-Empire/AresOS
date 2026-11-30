# Package 365 · Native home with a black picture

## Done

- `aresos-home` runs one GTK application for the session and draws `#0d0d10` on one background layer. The surface takes no keyboard focus and is destroyed when the world is awake on its output. The home restores it when the world leaves or the helper drops. Both home entries use the shared `process.py` token and allocator helpers.
- `os/tests/check_aresos_home.py` runs the graphical home and the managed helper together with private labwc and the image's window rules. `os/tests/home_memory.py` compares the two homes in five alternating pairs and measures the native home again with its surface removed.
- The mod test resources include the `aresos-shell/1.3` event example and document it in their README.

### linux-aresos

- Supervisor diff 1 adds one bounded, pidfd-driven query, kill and launch path for both the initial attempt and retries. The native home runs in `aresos-home.scope` under `aresos.slice`, with `--collect` and `MemoryHigh=640M`. It survives supervisor exit, stays outside readiness and retries after 2, 10, 30 and then 60 seconds. A 60-second healthy run resets the backoff.
- Supervisor diff 2 adopts a home from the same session with the current token. It checks the live pidfd, command, scope and process age, and rotates a stale token. The retry gate defers starts during STOPPING and suppresses expired deadlines. The guardian loop tests hold all three commands on both the initial attempt and retry while the supervisor still serves status and admits the stand-in game.
- The image checks cover `/usr/libexec/aresos-home`, `/usr/libexec/aresos-laptop-home` and the nine Python files under `/usr/lib/aresos-home/aresos_home/`, including the new `process.py` and `surfaces.py`. They probe imports, Cairo, the preloaded layer library and a `PYTHONPATH` decoy. The VM check gives the home its own startup wait and checks the single uid 1001 process, scope and initial environment. Its token-holder check permits only the helper and home.

### linux-hub

- `HomeView` sends one 1.3 hello per connection, publishes the latest validated `screens` event on the GTK thread after the grant, and reconnects after a drop. It sends only the hello. `HelperPeer` defaults to the old 1.2 protocol.
- `aresos-shell` grants `screens` to a 1.3 desktop or view that requests it and has window tracking. It sends the first snapshot with the hello reply and subsequent snapshots on change. The chosen output is the world's first named output, then the first named eDP, then the first named output.
- The two-screen return rule excludes `view:home` from its view check. The regression covers reviewed and discovered apps with no view, `home` alone, and each of `laptop-home` and `bench-health` with and without `home`.

## Verified

| Step | Command or recorded check | Result |
| --- | --- | --- |
| 1 | `test_aresos_home.py`, `test_aresos_laptop_home.py`, `test_aresos_laptop_home_native.py` | 20, 16 and 36 passed. The native module skipped its two existing opt-in memory tests. |
| 1 | `test_aresos_shell_guardian.py -k test_the_names_the_three_programs_share` | 1 passed. |
| 1 | Three alternating CSS and drawing-area runs | Both had a median `Pss_Anon` of 25,404 KiB. |
| 2 | `test_aresos_shell_open_apps.py`, `test_aresos_shell_views.py`, `test_aresos_shell_windows.py`, `test_aresos_home.py` | 32, 44, 33 and 21 passed. The home fixture received named `HEADLESS-1` snapshots from the real helper after hello and after managed state changed. |
| 3 | `test_aresos_guardian_loop.py`, `test_aresos_desktop.py`, `test_aresos_shell_open_apps.py` | 46, 219 and 32 passed. The passing desktop run used the local loader to exclude the legacy live-systemd WrapperTest. The preceding run reached that test's probe and skipped the JVM test after the probe failed. |
| 3 | `test_aresos_desktop.py -k NativeHomeTest` after credential diagnostic changes | 16 passed. |
| 3 review fixes | `test_aresos_guardian.py`, `test_guardian_vm.py`, `test_aresos_guardian_loop.py`, `test_aresos_desktop.py` | 110, 20, 46 and 220 passed. The desktop run excluded the live-systemd WrapperTest. |
| 4 | `bash -n os/ci/image-checks.sh`, changed Python heredoc compilation and worktree-path image probes | Passed. GTK 4.22 used Cairo. Gtk4LayerShell 1.3.0 loaded. Both entries produced the expected decoy failures. The pinned heredoc matched byte for byte. |
| 4 | VM assertions with synthetic process tables | Exercised delayed and exact-one matching, scope and UID, environment, and redacted diagnostics. |
| 4 | `test_r29_image.py`, `test_shell_assertions.py`, `test_aresos_guardian.py`, `test_guardian_vm.py` | 10, 9, 110 and 20 passed. |
| 4 | `python3 os/tests/check_aresos_home.py` | Passed twice in private labwc 0.9.6 with `wl_output` version 4. The black picture returned after the state changed and after the world closed. The same home handled helper loss and replacement. |
| 5 | `LAPTOP_HOME_REQUIRE_HEADLESS=1 python3 -B -m unittest discover -s os/tests -p test_aresos_home.py` | 21 passed in 7.987 s. |

The earlier command lines and outputs are in [step 1](evidence/step-1-tests.txt), [step 2](evidence/step-2-tests.txt), [step 3](evidence/step-3-tests.txt) and [step 4](evidence/step-4-tests.txt).

The local push hook reported a missing or empty public-terms list and skipped that check.

- The step 1 and step 4 black pictures were 1920 × 1080 and RGB (13, 13, 16) in every pixel. [First test picture](evidence/step-1-black.png), [off](evidence/step-4-off.png), [off again](evidence/step-4-off-again.png), [helper down](evidence/step-4-helper-down.png) and [world closed](evidence/step-4-world-closed.png).
- With the picture up, the maximized stand-in world and plain Foot rendered above it under the image's labwc rules. [Stand-in world](evidence/step-4-stack-world.png) and [Foot](evidence/step-4-stack-foot.png).

### Memory

`python3 -B os/tests/home_memory.py` ran in one sitting after removing `__pycache__` under `os/config`. Both homes used a fresh private labwc with the 1920 × 1080 output, software rendering and masked graphics devices. The client-test lock was clear of other runs. The existing `sample()` rejected GPU driver mappings and read `Pss_Anon` and total `Pss` from `smaps_rollup`. The new sampler also read `Pss_Shmem` from `smaps_rollup`.

- For each native run, the stand-in helper sent one entry with `world` false. The fixture observed the picture's first 1920 × 1080 commit, used `wlr-randr` to switch to 1280 × 720, observed that buffer commit, restored 1920 × 1080 and observed a new commit with a buffer at that size. Only then did the 15-second clock start.
- After sampling the picture, the stand-in sent `awake` with the world on that output. Fifteen seconds later the sampler checked the protocol for surface removal and read `/proc/<pid>/smaps` directly for every `gdk-wayland` mapping, including zero-PSS mappings.
- For the laptop home, each pair ran the unchanged `python3 laptop_home_memory.py --runs 1` study. Its fixture asks the drawing area for one redraw, waits until the draw count increases and samples 15 seconds later.

The memory gate passed. The native median `Pss_Anon` was **21,740 KiB** against a bound of **30,788 KiB**, a margin of 9,048 KiB. The direct `smaps` check found **zero** remaining `gdk-wayland` mappings in all five hidden samples. Total `Pss` varies with shared-library accounting and is informational. All memory figures below are in KiB.

| Pair | Native shown `Pss_Anon` | Native shown `Pss` | Native shown `Pss_Shmem` | Laptop `Pss_Anon` | Laptop `Pss` | Native hidden `Pss_Anon` | Native hidden `Pss` | Native hidden `Pss_Shmem` |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | 21,740 | 47,077 | 8,100 | 30,876 | 66,272 | 21,740 | 38,979 | 0 |
| 2 | 21,740 | 47,171 | 8,100 | 30,784 | 66,158 | 21,740 | 39,074 | 0 |
| 3 | 21,740 | 46,873 | 8,100 | 30,788 | 65,766 | 21,740 | 38,775 | 0 |
| 4 | 21,740 | 46,913 | 8,100 | 30,788 | 66,080 | 21,740 | 38,815 | 0 |
| 5 | 21,740 | 47,163 | 8,100 | 30,868 | 66,314 | 21,740 | 39,065 | 0 |
| Median | 21,740 | 47,077 | 8,100 | 30,788 | 66,158 | 21,740 | 38,979 | 0 |

The full output includes the trace line numbers for the three commits in each run. [Step 5 evidence](evidence/step-5-tests.txt).

### Hosted runs

The lead watched every run from a shell loop. The final results are the build on `0a6c0e02` and the regressions on `564aa985`. Since `0a6c0e02`, the code has changed only in test files and in `os/manifest/ci/16/pending-rebind.json`, and the image build doesn't read either.

| Command | Run | Head | Result |
| --- | --- | --- | --- |
| `checks_only=true` | [46337842636](https://github.com/Ares-Empire/AresOS/actions/runs/46337842636) | `3e513e9a` | **Failed**, 4 of 2,789 tests. All four were main's own failures, which B361 (`053d5ddc`) introduced and PR185 fixed (`57e30664`): `test_checkout_sources` (aresos-desktop's waiting bytes) and `test_aresos_shell_followups.HomeCursorTest` ×3. |
| `check_build=build` | [46337845325](https://github.com/Ares-Empire/AresOS/actions/runs/46337845325) | `3e513e9a` | Cancelled while pending, replaced by the next pending dispatch. The OS image workflow keeps one running and one pending run per branch. |
| `checks_only=true` | [46340814681](https://github.com/Ares-Empire/AresOS/actions/runs/46340814681) | `0a6c0e02` | Cancelled while pending, for the same reason. |
| `check_build=build` | [46340818078](https://github.com/Ares-Empire/AresOS/actions/runs/46340818078) | `0a6c0e02` | **Green**: image build and checks, and the VM session check with review 1's steady-home check. |
| `checks_only=true` | [46341240387](https://github.com/Ares-Empire/AresOS/actions/runs/46341240387) | `0a6c0e02` | Cancelled while pending, replaced by the run on `2125b686`. |
| `checks_only=true` | [46346859375](https://github.com/Ares-Empire/AresOS/actions/runs/46346859375) | `2125b686` | **Failed**, 1 of 2,789: `test_aresos_guardian_loop`'s use-home test. Its game count raced the stand-in helper's early world readiness. Fixed in `65e8390f`: the test waits for the game's lifecycle hello. |
| `checks_only=true` | [46352990908](https://github.com/Ares-Empire/AresOS/actions/runs/46352990908) | `65e8390f` | **Failed**, 1 of 2,789, on a slow runner (2,968 s against about 1,900 s): `test_logout_keeps_its_windows_deadline_when_the_helper_is_recycled`, which allows 3 s. In `564aa985` the loop harness stops an unused native home stand-in from retrying, so the older timing-bound tests run with their earlier process load. |
| `checks_only=true` | [46358656538](https://github.com/Ares-Empire/AresOS/actions/runs/46358656538) | `564aa985` | **Green**: 2,789 tests, OK (skipped=35), in 2,934 s. |

The brief allowed two dispatches of each kind; this package used two builds and six regressions runs. Three of the regressions dispatches were caused by the workflow's pending-run replacement and by main's own failures; the other two found the loop-test race and the timing load that `65e8390f` and `564aa985` fixed. Mod and Repo privacy ran green on every code push.

## Not verified

- In a VM or on the laptop, confirm the picture appears behind Prism's real sign-in window.
- Under a real session, restart the supervisor and confirm it adopts the same single home.
- Under a real session, kill the home and confirm it returns after two seconds.
- The hosted throwaway build will check installed image paths and permissions, and the real guest's scope and environment.

## Reads before merge

- `linux-hub` read step 2 (part A) as clean on 2026-11-30 and asked to drop `screens_sent`. Commit `543950a4` did so and keeps the last payload per connection.
- `linux-aresos` read step 3 (`89a0776c..33dd1962`) as clean on 2026-11-30 once the lead's two fixes landed in `bfa94f37`. The guardian test counts three `pidfd_send_signal` calls, and failed signals and releases clear `home_started` to preserve backoff. The unreadable-environ rotation is the known limit from this read.
- `linux-aresos` read step 4 (part E, `bfa94f37..978d18fb`) as clean on 2026-11-30. Its merge read of the final head follows the hosted runs.
- Package review 1 (a fresh Opus agent, read-only, at `712581b2`): SAFE with one should-fix, the VM check's single sighting of the home. It also had three nits. The lead fixed the should-fix and nit 1 in `0a6c0e02` and added nit 2 to the hung-home known limit. Review 2, the same reviewer rechecking the fix: SAFE. ([REVIEW-1.md](REVIEW-1.md), [REVIEW-2.md](REVIEW-2.md))
- After review 2, the lead made the following test-only and manifest changes:
  - merged main with PR185 (`551df169`);
  - recorded this branch's aresos-desktop bytes with `rebind.py pending` (`2125b686`);
  - made the two guardian loop test fixes (`65e8390f`, `564aa985`).

## JUDGMENT-CALL

None for the owner. The calls below are recorded for later packages: the first and third follow the brief (the lead's decisions in `69a538ec` and the interim output rule of part A), and the second is a rendering detail with equal measurements.

- The separate native entry keeps the picture free of the legacy town and finder. Reworking the laptop entry would have put its existing users and tests at risk. The two entries share their token and allocator logic, so the legacy entry and its helper app ID can retire together when packages 4 and 6 replace its UI.
- The measurements tied for CSS and a drawing area. The package uses CSS for its flat fill and avoids a Python Cairo callback. A later picture style can change the rendering in `surfaces.py`.
- This package follows the world's named output, then eDP, then the first named output. Choosing by screen size or lid state needs data this helper does not carry. Packages 23c and 3b2 can replace that interim rule. When the home lacks a match, it draws on the fallback panel to keep the screen filled at the cost of picture buffers.

## PLAN-GAP

- Output mode requests can complete before the home draws. The memory fixture observes commits with buffers at both the smaller and restored dimensions, so the restored frame starts the clock.
- The headless fixture covers the graphics, and the guardian rig covers supervisor behavior with stand-ins. Installed paths and systemd scope behavior need the hosted guest and the real-session checks above.

## Known limits

- **One output.** The other output keeps its existing background until 3b1. With the world on an external monitor, the panel gets the picture during restart. The picture follows the world window to the monitor and leaves when the world is awake.
- **A brief bare background can show on world exit.** The home learns the world has left after the fact. Showing the picture first needs the advance notice planned for packages 7 and 8.
- **A home that cannot draw exits.** A missing layer library eventually results in a retry and one log line every 60 seconds for the rest of the session.
- **A scope stuck in the kernel holds the unit name.** SIGKILL cannot clear it from user space. The supervisor continues trying every 60 seconds and logs each attempt.
- **STOPPING defers restarts.** If the home ends during a stop, restart or called-off logout, the bare background can show until STOPPING ends, up to the normal 60-second stop budget. A single gate covers all three operations.
- **STOPPING can outlast the stop.** A supervisor-only SIGTERM or a replacement that finds a logout block after the game ends can leave the live session in STOPPING. Neither the home nor game starts there until the state changes. The power button and recovery key remain exit paths. The stale logout block has a separate R30 fix.
- **Read-only is a client convention.** The home sends only its hello. The shared session view token lets holders claim any view name, and authenticated views can send `open_app` and `view_focus`.
- **An in-flight `systemd-run` can outlive the supervisor.** Its deadline ends with the supervisor. The replacement can adopt the resulting home, or the attempt exits if the unit name is taken.
- **Rotation can race scope collection.** If the old scope still exists when the new attempt queries it, that attempt can count as an end and the picture can be absent for the two-second retry.
- **A hung home can outlive labwc.** Its main loop misses the display loss. The next session can kill its stale scope after the process-age check, and ending the user manager also clears it. A hung main loop also misses SIGTERM, so at shutdown the user manager waits its default stop timeout for `aresos-home.scope` before SIGKILL; the scope sets no `TimeoutStopSec`, because the brief fixes the command word for word (review 1, NIT 2). A later package can add `--property=TimeoutStopSec=5s`, as the game scope has. Rare and bounded.
- **Adopted exit status is unknown.** A pidfd for a process that is not the supervisor's child gives no exit status. Its restart still follows the normal backoff.
- **Unreadable initial environ triggers rotation.** After confirming the home is alive, the supervisor replaces it through its pidfd when it cannot read the token. This matches the brief and still replaces the home in the case flagged by `linux-aresos`.
- **The native home adds a resting cost in every style.** It stays alive with no surface when the world is awake. The headless measurements above quantify the cost that HOME-OUTSIDE section 6 estimated at about 60 MiB.
- **The visible picture uses about 8 MiB per 1920 × 1080 buffer.** GTK may hold two.
- **Clicks on the picture do nothing.** The surface receives them, so labwc's bare-desktop rules do not see them there.
- **Output selection is interim.** It follows the world window or the eDP fallback until the rule in 23c and 3b2.
- **The old laptop home requires a manual start.** Its minor-2 `laptop-home` view remains available. The supervisor starts the native home.

## Open questions

The hosted results, fresh package review, final merge read and real-session checks are outstanding. The lead owns those follow-ups.

## Worktree files

The following files are relative to `.work/365/`.

- `layer/gtk4-layer-shell-1.3.0-1.fc44.x86_64.rpm` is the single verified download (37,357 bytes). The temporary extraction was removed.
- Preparation and step 1 left `draft-body.md`, `new-suite.txt`, `style-sample.py`, `style-sample.txt`, `test_aresos_home.txt`, `test_aresos_laptop_home.txt`, `test_aresos_laptop_home_native.txt` and `test_aresos_shell_guardian.txt`.
- Step 2 left `step-2-home-tests.txt`.
- Step 3 left `step3-desktop-safe.py`, `step3-desktop.log`, `step3-guardian-loop.log`, `step3-native-home.log`, `step3-shell-open-apps.log` and the empty `step3-tmp/` directory.
- Step 4 left `step-4-image-probes.log`, `step-4-unittest.log`, `step-4-vm-smoke.log` and `step-4-vm-smoke.py`.
- Step 5 left `step-5-memory.jsonl` and `step-5-home-tests.log`.

`find .work -type f -size +500M -print` returned no files.
