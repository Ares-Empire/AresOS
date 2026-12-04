# Release 30 is published, privately and signed (the lead, 2026-12-04)

- **Reference:** `ghcr.io/ares-empire/aresos@sha256:c0a7b4fbc2eceb3654880f70877f79b58e65f93f582e3404c92f23b6ca14cd22`
- **Tag:** `30-e2c28821146a5433d7681cf44911fc0d8b933a83`
- **Source:** `e2c28821`, which differs from the reviewed cut `dffb8e6e` only in `os/ci/rehearsal-375-caps.json`
- **Signature:** cosign keyless, identity `os-image.yml@refs/heads/pkg/375-release-30`
- **Run:** [47251254052](https://github.com/Ares-Empire/AresOS/actions/runs/47251254052), 2026-12-04, 03:24 to 04:00 CET. Its artifact `os-image-evidence` is kept until 2027-01-03.
- **Comparison with release 29:** passed, 259 changed paths, none unexplained. Against the dry run on the cut, only what every build makes anew differs: labwc's build IDs, the font and linker caches, the package databases, the per-build extension files of Chrome, and the manifests that name the commit.

| What ran before it, on `dffb8e6e` | Run | Result |
|---|---|---|
| Trial of the update walk, 28 to 29 | 47202011876 | passed |
| Dry run of the image | 47223861962 | passed, 259 paths, none unexplained |
| Full checks, first time | 47202236722 | regressions passed; the model job was cut off at its 35 minutes on a slow runner |
| Full checks, second time | 47230684664 | passed, regressions and full model |
| Baseline (on `a432a20f`, its 77 inputs unchanged) | 47147576907 | passed |

Codex gpt-6.2-astra looked at the cut twice: `REVIEW-CUT-1.md` and `REVIEW-CUT-2.md`, SAFE TO PUBLISH. Both publish caps are closed again. Release 30 is not rehearsed, not announced and not installed yet.
