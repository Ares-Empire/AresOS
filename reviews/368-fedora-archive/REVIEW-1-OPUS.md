# 368 review 1, Claude finder (Opus 5.5, high, fresh agent) on `f61b0d08` (code `7ec1cb43`)

**Verdict:** SAFE for code head `7ec1cb43`. No blocking or should-fix findings. The merge still waits on the two hosted
runs' conclusions.

## What I ran

- **Unit tests.** `python3 -m unittest discover -s os/tests -p 'test_labwc_stage.py'`: 145 tests, OK.
- **Real curl against a local server.** curl 8.18.0 against a throwaway HTTP server on 127.0.0.1, with the stage's
  flags (`-fsS --tlsv1.2 --retry 3 --write-out '%{http_code}'`, but `--proto =http`):

  | Server answer | Exit | Status written | Output file |
  |---|---|---|---|
  | 200 | 0 | `200` | written |
  | 404 or 410 | 22 | `404` / `410` | none created; an existing file is left as it was |
  | 503, then 404 on retry | 22 | `404` | printed once |
  | 302 to a 404, without `-L` | 0 | `302` | empty file, redirect not followed |
  | 200 cut short | 18 | `200` | partial file |

- **Network checks (2026-12-01).**
  - Koji's locked signed URL for `selinux-policy-44.11-1.fc44.noarch` answers 404, with no redirect.
  - The archive answers 200, with no redirect, for both `selinux-policy` files.
  - The downloaded first file has sha256 `a7bafbe7…3ad6`, the same as the lock. Its NEVRA matches and its header key
    is `6d9f90a6`.
- **Lock facts.**
  - Exactly one `fedora-release-common`, at `44-18`.
  - All 306 pins carry only `fc44`.
  - 22 pins carry an epoch, and `file_name` drops it correctly for both Koji and the archive.

## Answers

**1. No path lets an unpinned, newer or unsigned byte reach the build.**

- **The same check runs on both routes.** `check_dependency` (`os/labwc/stage.py:312-316`) checks the full-file
  sha256 against the lock, then the NEVRA. It runs on the Koji route (`stage.py:276-279`) and on the archive route
  (`stage.py:285-289`). Any file that passes is byte-identical to the pinned one, so it carries the same signature.
- **Install is unchanged.** `install-inputs.sh:6` installs with `--disable-repo='*'` and `localpkg_gpgcheck=True`.
- **Curl flags.** `--proto =https --tlsv1.2` stay on both fetches (`stage.py:41`). There is no `-L` in `download`
  (`stage.py:98-104`), so a redirect shows as exit 0 with a 3xx status, and that is refused (`stage.py:280-281`).
- **Retries.** `--retry` retries only transient failures and prints its status once. A 503 followed by a 404 goes to
  the archive. That is Koji's own final answer, and the bytes are verified anyway.
- **Leftover files.** The inputs folder is new on every build (`stage.py:300`), and the target is unlinked before the
  archive download (`stage.py:283`). A partial file left by a failed download sits beside a refusal, so the layer is
  thrown away.
- **The archive URL.** It is built only from:
  - the `ARCHIVE` constant (`stage.py:34`, its only occurrence, which a test checks);
  - the release, from exactly one numeric `fedora-release-common` (`stage.py:245-253`);
  - `BUILD_ARCH`;
  - `file_name(nevra)`, where `validate_lock`'s character class keeps `/` and `%` out (`stage.py:44`).

  The dist tag must be exactly `[release]` before the URL is formed (`stage.py:256-265`). Nothing comes from the
  environment.

**2. Every other failure stops the build.**

- **Only one case reaches the archive:** curl exit 22 with status 404 or 410 (`stage.py:280-281`).
- **These are all refused, and the archive is never asked:**
  - Koji answering 5xx, 403 or 000;
  - a transport error carrying 404, 410 or 200;
  - exit 0 with a status other than 200;
  - a redirect.
- **A wrong file from Koji is refused on the Koji branch.** With exit 0 and status 200, the check runs on that branch
  and refuses it (`stage.py:276-279`), so it never reaches the archive.
- **Every archive failure is refused and names both URLs** (`stage.py:284-290`).
- **`linux-aresos`'s two conditions hold.**

**3. The tests mostly prove what they claim.**

- The fake curl (`os/tests/test_labwc_stage.py:66-84`) matches real curl where it matters:
  - exit 22 on 4xx and 5xx, with no file written;
  - the status still printed on failure;
  - a 3xx without `-L` giving exit 0;
  - transport errors carrying a status.
- Every case the brief lists is covered, and the builder's mutation runs show the guards are what make the tests pass.

**4. Nothing outside the change broke.**

- The source fetch keeps its old flags.
- `resolve` and `install` are unchanged.
- The new rule of exactly one numeric `fedora-release-common` holds for the real lock and for what `resolve` writes.
- The changed `LABWC_INPUTS` text isn't parsed anywhere else (grep).
- One build test gained `RELEASE_COMMON` in its installed set, correctly.

## Findings, by harm

1. **Nit: the fake curl gives exit 22 for any status from 400 up, even without `-f`**
   (`test_labwc_stage.py:80`).
   - **Why it matters:** if someone dropped `-f` from `CURL`, real curl would give exit 0 with a 404. The fallback
     would then never fire in real builds, while every test stays green. That fails closed, by breaking builds.
   - **Fix:** have the fake give exit 22 only under `-f` or `--fail`, or assert that `-f` is passed.
2. **Nit: the fake writes `b'redirect'` for a 3xx** (`test_labwc_stage.py:82`). Real curl writes an empty file.
   Nothing depends on it.
3. **Known limit: an empty 200 may leave no output file.** `sha256()` then raises `FileNotFoundError` instead of a
   `Refusal` (`stage.py:72-73`, `stage.py:276-279`). That fails closed, and the old path behaved the same way.
4. **Known limit: archive coverage.** Pins that only ever shipped in the GA `fedora` repo aren't in the updates
   archive. If the archive ever redirects to mirrors, that redirect isn't followed. Both fail closed and naming both
   URLs. This is outage-class protection, which the brief puts out of scope.
5. **Known limit: the dist-tag pattern needs `fc<N>` followed by `.` or the end** (`stage.py:257`). A Release such as
   `1.fc44~bootstrap` would be refused for the archive route. That fails closed, and every current pin is plain
   `fc44`.
6. **Known limit, noted by the builder: `resolve` still marks dropped pins `NOT_ON_KOJI`.** A follow-up, not a
   regression.
7. **Evidence still open.** These come from the lead's records of the hosted runs:
   - the deskflow check build 46657061379 shows `LABWC_INPUT_ARCHIVE` for both `selinux-policy` pins, and every
     later labwc check passes;
   - checks_only run 46657006192 is green.

SAFE (for code head `7ec1cb43`; the merge still waits on the two hosted runs' conclusions)
