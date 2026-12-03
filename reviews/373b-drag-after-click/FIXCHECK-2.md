# 373b, fix check of round 2 (reviewer 2, commit 7c4ba959, 2026-12-03)

No findings.

1. **Patch:** the locked 0.9.6 source with 0001, 0002 and the committed 0003 gives a `cursor.c` byte-identical to the one I tested. Since ec5933b2 only the two conditions were added; the rest is shifted line numbers.
2. **New checks:** they test my two sequences. The evidence shows both failing on the ec5933b2 patch: the other window is maximized, and labwc crashes in `wlr_scene_node_coords`. Both pass on the new patch and on aresos2. I did not rerun them.
3. **Pins and report:** the patch hash, the lock and the three build logs agree. The builder's RPM (9db656df…) loads with the locked hashes. I made no clean build of the locked stage. REPORT.md is right about findings 1 to 3, including labwc's own `Click` crash as a known limit.
4. **Random input with AddressSanitizer:** my own build is identical to the builder's (464c3ce3…). Each seed ran 40 s:
   - 2 new seeds on the shipped config
   - 3 new seeds with the 14 extra bindings

   That was about 255,000 operations over 7,375 windows, with freed memory overwritten. There was no sanitizer report and no unpaired button event, and a fresh click worked after each seed.

No tracked file changed. My images are removed; `321c` and `311e` remain.

SAFE for commit 7c4ba959
