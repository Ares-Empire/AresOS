# Package 365 progress

Steps 1–4 are complete. The step 1 base was `5d925181` after merging `origin/main` at `6b1b82f6`.
Step 2 pulled at `94ff544e` and merged `origin/main` at `053d5ddc` (B361, including the token step).
The step 2 base is the resulting merge commit `e95f7a87`.
Step 3 pulled at `bb164e80` and merged `origin/main` at `3bf739c9`. The step 3 base is `89a0776c`.
Step 4 pulled at `bfa94f37`. That is its base because `origin/main` was still at `3bf739c9` and was already included.

## Done

- `16c1f7ab` adds the executable `aresos-home`. It holds one GTK application open and draws a
  `#0d0d10` background layer that never takes keys. It selects a monitor from live `screens` or falls
  back to the panel, destroys the surface when the world is awake on that output, and restores it when
  the world leaves or the helper drops.
- `HomeView` sends one `aresos-shell/1.3` hello per connection. It validates `screens`, keeps the latest
  event that arrives during negotiation, and publishes it on the GTK thread only after the grant.
  The original `HelperPeer` defaults and the laptop home's 1.2 connection still pass their tests.
- Both entries share the original `take_token` and `Allocator` definitions. The new fixture reuses the
  laptop fixture's private labwc, D-Bus and bubblewrap setup. Its protocol trace, Foot input and screenshot
  check exercise the actual layer and confirm that hiding the picture unmaps the `gdk-wayland` buffers.
- `9d977269` adds `screens` to `aresos-shell/1.3` for desktops and views that request it when window
  tracking is live, including when there is no seat. The helper sends the snapshot immediately after
  hello and on change. It chooses the world's first named output in
  announcement order, then falls back to the first eDP output or first named output. The wire example
  is in `mod/src/test/resources/shell-1.3/`.
- `0744b7ef` excludes only `view:home` from the two-screen focus return. The regression checks both
  reviewed and discovered apps with no view, `home` alone, and each of `laptop-home` and
  `bench-health` with and without `home`.
- `543950a4` keeps the last `screens` snapshot on each connection. A changed snapshot can follow the
  hello snapshot in the same serving pass. An unchanged snapshot is sent only once.
- `00237e81` and `35bbe9e2` implement one pidfd-driven attempt for startup and every retry. The query,
  scope kill and launch each have their own bound. The home survives supervisor exit. A replacement
  adopts a matching home, rotates a stale token, and rechecks the session gate before starting.
- The supervisor retries after 2, 10, 30 and then 60 seconds, returning to 2 seconds after a healthy
  run. STOPPING holds the retry without scheduling an expired deadline. `35bbe9e2` includes the
  FakeRunner coverage for the attempt, gates and error paths.
- `33dd1962` covers all six initial and retry command holds in the private guardian loop, plus restart
  timing, file descriptors, adoption, token rotation, and supervisor teardown.
- `1aef7221` keeps credential values out of the home tests' command and log diagnostics.
- linux-aresos read `89a0776c..33dd1962` on 2026-11-30: clean once two fixes landed, both made by the lead in
  the commit after `d074c67b`.
  - `test_aresos_guardian.py`'s count of `pidfd_send_signal(` is now 3 (Java's, labwc's and the native home's
    watched pidfds). It also checks that the third call sits in `Runner.signal_home`. linux-aresos owns the
    test and approved the change.
  - A failed SIGTERM, a failed SIGKILL or a failed pidfd release clears `home_started` before the home's end is
    handled, so adoption's healthy start no longer resets the wait to 2 s. The new test
    `test_failed_rotation_signals_and_releases_keep_backing_off` fails without the fix and passes with it.
  - Known limit, no change (linux-aresos): an unreadable environ rotates where its wording said "not
    adoptable". Either way the home is replaced; the brief's rule stands.
- `c824421f` checks both home entries and all nine package files in the image. It probes imports and
  the Cairo renderer, loads the native home with the layer library preloaded, and exercises both entries
  against a `PYTHONPATH` decoy. The VM check waits separately for exactly one native home in its scope
  and checks its initial environment and the helper/home token holders. Both entry headers describe
  the native home's start or the `screens` capability.
- `1a6c1936` exercises the managed helper and the graphical home together under a private labwc with
  the image's `rc.xml`. The same home removes its surface and buffers when the world wakes, restores
  them when the state is off or the world closes, and receives updates from a replacement helper.
  The maximized stand-in world and plain Foot both render above the picture.

## Left in order

5. Run the five-pair memory comparison. Commit and push the tested head, dispatch both hosted
   checks for that head, and record their run IDs as pending. Record the real-session checks still
   due for the owner, write `REPORT.md` and retire this progress file.

## What the code doesn't show

- A Koji response failed the lockfile digest and was discarded. The matching Fedora release RPM
  verified as `9dd6c2bfc53b9dd1a7a03c9c18f381dcbd350a0abd692a9cae7377d658f852a1`.
  Its 37,357-byte RPM is the single copy in `.work/365/layer/`. The extracted files were removed.
  Re-extract the verified RPM there and point `LAPTOP_HOME_TEST_LAYER_DIR` at its absolute `usr/lib64`
  path for later headless runs. There are no files over 500 MB in `.work/`.
- The native entry checks the loaded mappings before importing GTK. Run step 4's `load_gui()` probe
  with the library already preloaded. Step 1 also exercised missing Wayland and wrong or missing
  preloads in the fixture.
- The CSS and drawing-area implementations tied in the local comparison. CSS keeps the flat fill
  declarative and avoids a Python Cairo callback. The comparison script remains in `.work/365/`.
- B361's [step 3 result](../361-session-helper/REPORT.md) confirmed that labwc 0.9.6 offers
  `wl_output` version 4 and sends each output's name. The step 2 test ran the real helper's serving
  loop against the same private labwc fixture and verified that `HomeView` received the named
  `HEADLESS-1` snapshot at hello and again after a managed `starting` state packet.
- The held-command rig gives each command four seconds. Its status calls have a 0.75 s budget, and
  it checks that the real wrapper admits its stand-in JVM and the helper reports the world ready
  while the command is still running. The FakeRunner checks the production bounds of 2, 2 and 10
  seconds.
- Three existing timer tests adopt a running stand-in home before checking the pending timers. The guardian
  guard test waits for the stand-in game's lifecycle hello before counting game starts. These fixture
  changes preserve the original assertions.
- The first desktop run invoked a legacy live-systemd probe. The probe failed and the test skipped
  before the JVM test started. The final laptop run excludes that specific test with a local
  unittest loader. The existing test stays in the suite for environments with a private manager.
- The step 4 image probes ran the changed heredocs with worktree paths in a cleared environment.
  The VM check ran against synthetic process tables in `.work/365/step-4-vm-smoke.py`. The installed
  paths, image permissions and real guest scope will be exercised by step 5's hosted build.
- The explicit check passed twice in private labwc 0.9.6, using the verified layer RPM and the real
  helper's managed socket. Its screenshots check every pixel for the black picture. The stacking
  shots check the world's blue center and corners and plain Foot's brown center. The terminals'
  cursors also paint pixels.
- Step 4 removed its RPM extraction after verification. The single 37,357-byte verified RPM remains.
  Nothing in `.work/` exceeds 500 MB. The real sign-in window, actual supervisor adoption and
  two-second restart, and the memory gate are still due. No hosted check was dispatched in steps 1–4.

## Numbers

| Check | Result |
| --- | --- |
| `test_aresos_home.py` | 20 passed |
| `test_aresos_laptop_home.py` | 16 passed |
| `test_aresos_laptop_home_native.py` | 36 passed, 2 existing opt-in memory tests skipped |
| `test_aresos_shell_guardian.py -k test_the_names_the_three_programs_share` | 1 passed |
| `grim` screenshot | 1920 × 1080, every pixel RGB (13, 13, 16) |
| `Pss_Anon`, three alternating runs per fill | CSS 25,404 KiB median, drawing area 25,404 KiB median |
| Step 2 `test_aresos_shell_open_apps.py` | 32 passed |
| Step 2 `test_aresos_shell_views.py` | 44 passed |
| Step 2 `test_aresos_shell_windows.py` | 33 passed |
| Step 2 `test_aresos_home.py` with headless required | 21 passed, including the real helper with `HomeView` |
| Step 3 `test_aresos_shell_open_apps.py` | 32 passed |
| Step 3 `test_aresos_desktop.py` | 219 passed, one legacy live-systemd test excluded |
| Step 3 `test_aresos_desktop.py -k NativeHomeTest` after `1aef7221` | 16 passed |
| Step 3 `test_aresos_guardian_loop.py` | 46 passed, including all six held-command cases |
| After linux-aresos's fixes, `test_aresos_guardian.py` | 110 passed |
| After linux-aresos's fixes, `test_guardian_vm.py` | 20 passed |
| After linux-aresos's fixes, `test_aresos_guardian_loop.py` | 46 passed |
| After linux-aresos's fixes, `test_aresos_desktop.py` | 220 passed, the live-systemd WrapperTest excluded |
| Step 4 `test_r29_image.py` | 10 passed |
| Step 4 `test_shell_assertions.py` | 9 passed |
| Step 4 `test_aresos_guardian.py` | 110 passed |
| Step 4 `test_guardian_vm.py` | 20 passed |
| Step 4 `check_aresos_home.py` | 2 passing runs, `wl_output` version 4, six 1920 × 1080 screenshots |
| Step 4 local image probes | GTK 4.22, Cairo renderer, Gtk4LayerShell 1.3.0, exact decoy failures |

Commands and results are in [step-1-tests.txt](evidence/step-1-tests.txt) and
[step-2-tests.txt](evidence/step-2-tests.txt), with the step 3 runs in
[step-3-tests.txt](evidence/step-3-tests.txt). The fixture produced the step 1
[black picture](evidence/step-1-black.png).

See [step-4-tests.txt](evidence/step-4-tests.txt) for the shell checks, local image and VM probes,
end-to-end output and four unittest modules.

- The picture at [first off state](evidence/step-4-off.png), [off again](evidence/step-4-off-again.png),
  [with the helper down](evidence/step-4-helper-down.png) and [after the world closed](evidence/step-4-world-closed.png).
- The [maximized stand-in world](evidence/step-4-stack-world.png) and
  [plain Foot](evidence/step-4-stack-foot.png) above the picture.
