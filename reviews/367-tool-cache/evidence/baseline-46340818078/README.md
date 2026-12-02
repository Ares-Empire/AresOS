# Baseline: the last green network install before package 367

The toolchain evidence of run 46340818078 (`check_build=build` on `pkg/365-home-black` at `0a6c0e02`, 2026-11-30,
runner image `ubuntu24` 20261122.23.1), copied from its `check-build-evidence` artifact before the artifact ends on
2026-12-03. The artifact's zip had sha256 `bbcf563095977aa6e57aa0c55be49cbf924fa945ee92076da4966b81777a64f9`, equal to
the digest GitHub's API reports for it. The files are byte for byte as in the artifact.

DESIGN.md section 6 compares the first installs after package 367 against these:

- `toolchain-installed.txt`, `toolchain-sha256.txt` and `firmware-contract.json` must be equal on both routes.
- `host-packages.txt` is the full dpkg inventory after the install (the 89 newly installed packages are in it).
- `toolchain-package-metadata.txt` is expected to lose Translation-en's long descriptions.
- `toolchain-sources.list` and `toolchain-policy.txt` change as the design says: `target=` in the source lines,
  `deb-src` for `main` only, and `file:` lines on the mirror route.
