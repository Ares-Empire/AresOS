# 367 progress

**Step 1 done (2026-11-30, Claude Fable 5.2):** the design note, `DESIGN.md`. No code yet.

Left, in order:

1. The lead reads the note. A fresh Opus agent reviews the brief and the note together (READY or NOT READY). The
   first thing to settle is the note's top section: the mirror as an artifact (A) or the cache behind a separate job
   (B).
2. Build (the same builder, continued):
   - `toolchain.json`: the three InRelease pins and `source_components`;
   - `os/ci/toolchain_mirror.py` (name, fetch, strict unpack, manifest, pins, builder) with its unit tests;
   - `install-tools.sh`: the two routes, the fallback, the allow-listed index targets, the new evidence;
   - `os-image.yml`: the fill job, the fetch step before each of the seven install steps; the weekly workflow;
   - the test pins that change (`test_release27`, `test_release28`, `test_ci_api_permissions`) and the rebind row;
   - local tests green, push, dispatch `checks_only` and the fill, note the run ids here, stop.
3. The lead watches the runs and dispatches `check_build=build`. Then the fresh Opus review of the package.

What the code doesn't show:

- The comparison baseline is the evidence of run 46340818078 (the last green network install). Its artifact ends
  on 2026-12-03, so the build step should copy the toolchain files out of it before then.
- The three InRelease files and the 15 index files behind the note's numbers are in a scratch directory outside the
  repo that a reboot clears. They can be fetched again; the hashes are in the note.
