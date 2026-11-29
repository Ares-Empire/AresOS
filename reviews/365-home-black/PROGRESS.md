# Package 365 progress

Step 1 is complete. The branch was pulled at `89d971b7` and updated with `origin/main` at `6b1b82f6`.
The step 1 base is the resulting merge commit `5d925181`.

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

## Left in order

2. Once B361 lands on main, implement part A in the helper. Publish and test the 1.3 `screens` event,
   add its wire example, and exclude only `view:home` from the two-screen return rule. Test the real
   helper against `HomeView` and have linux-hub read the diff before step 3. Check B361's
   `wl_output` version result before starting.
3. Once B361's token step is on main, implement and test the supervisor's bounded, asynchronous
   home start, adoption, token rotation and restart paths. Have linux-aresos read both diffs.
4. Add the image and VM checks, real-helper headless check and the two entry docstring updates.
   Run the named shell and image test modules.
5. Run the five-pair memory comparison and both hosted checks, record the real-session checks still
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
- The checks used private labwc 0.9.6 and a stand-in helper. The live helper and supervisor, picture
  stacking under the image's window rules, and the package memory gate are still due. No CI job was
  dispatched in step 1.

## Numbers

| Check | Result |
| --- | --- |
| `test_aresos_home.py` | 20 passed |
| `test_aresos_laptop_home.py` | 16 passed |
| `test_aresos_laptop_home_native.py` | 36 passed, 2 existing opt-in memory tests skipped |
| `test_aresos_shell_guardian.py -k test_the_names_the_three_programs_share` | 1 passed |
| `grim` screenshot | 1920 × 1080, every pixel RGB (13, 13, 16) |
| `Pss_Anon`, three alternating runs per fill | CSS 25,404 KiB median, drawing area 25,404 KiB median |

Commands and results are in [step-1-tests.txt](evidence/step-1-tests.txt), with the
[black picture](evidence/step-1-black.png) captured inside the fixture.
