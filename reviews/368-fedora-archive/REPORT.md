# 368 builder report (Claude Opus 5.5)

Text for `REPORT.md`; the lead moves it. Branch `pkg/368-fedora-archive`, PR198.

## Done

**`os/labwc/stage.py`**
- New constants beside `KOJI`:
  - `ARCHIVE`, the fixed host `https://fedoraproject-updates-archive.fedoraproject.org/fedora/`;
  - `BUILD_ARCH = 'x86_64'`;
  - `RELEASE_PACKAGE = 'fedora-release-common'`;
  - `GONE_FROM_KOJI = ('404', '410')`;
  - `CURL`, the shared curl flags.
- `download(url, target)`: curl without `-L`, with `--write-out '%{http_code}'`. It returns curl's exit code and the status that URL itself answered (`unknown` if curl printed anything other than three digits).
- `fetch` (the source package and `resolve`) still follows redirects. Its curl arguments are the same set as before, written `-fsS … -L` instead of `-fsSL`.
- `fedora_release(lock)`: the version of the locked base's one `fedora-release-common`. It refuses when there is none, more than one, or a version that isn't `[1-9][0-9]*`.
- `archive_url(nevra, release)`: refuses unless the pin's Release field carries exactly one dist tag `fcNN` and that tag equals the release. It also refuses an arch other than x86_64 or noarch. It returns `ARCHIVE + release/x86_64/file_name(nevra)` and uses nothing else.
- `fetch_dependency(entry, target, release)`:
  - Koji exit 0 with status 200: `check_dependency`, route KOJI. A wrong file refuses here and never reaches the archive.
  - Exit 22 with 404 or 410: the target is removed, then the file is downloaded from the archive without `-L`. That download must give exit 0 and 200, then pass `check_dependency`, giving route ARCHIVE. Both failures name the Koji URL and the archive URL.
  - Anything else refuses: `could not download <koji url> (curl exit N, HTTP S)`.
- `fetch_inputs`:
  - It works out the release once, before any download, so a lock without a usable release authority is refused on every build, not only once Koji drops a pin.
  - Each pin prints `LABWC_INPUT_KOJI <nevra>` or `LABWC_INPUT_ARCHIVE <nevra>`.
  - The summary line is `LABWC_INPUTS N build dependencies: K from Koji, A from the archive`.
- The `koji_url` docstring is corrected: Koji keeps unsigned files but removes the signed copies of superseded updates. The lock keeps only the Koji URL, because the archive address can be derived.

**`os/tests/test_labwc_stage.py`**
- I extended the existing fake curl (no second stub):
  - URLs in `state['urls']` answer 200;
  - `state['responses']` can give a status, a `location` (followed only under a short `-…L…` flag), or an explicit `exit` for transport errors that carry a status;
  - unknown URLs answer 404, and `--fail` turns 4xx and 5xx into exit 22;
  - it prints the status for `--write-out '%{http_code}'`.
- The test base `BUILD_BASE` gains `fedora-release-common-44-18.noarch`, as the real lock has. One build test that lists its own base gets it too.
- New class `ArchiveRouteTest`, 14 tests:
  - Koji serves every pin: the archive is never asked, and the routes and summary are printed.
  - No dependency download follows a redirect, and each one reads the status and keeps `--proto =https`.
  - Koji 404 and 410: the pin comes from the archive with the pinned bytes, and the route lines and summary are right.
  - A noarch pin and an x86_64 pin both use `44/x86_64/`.
  - Each of these Koji failures is refused without asking the archive: 503, 500 and 403; no answer (exit 7, 000); a timeout (28); exit 56 carrying 404; exit 18 carrying 410 and 200; exit 22 with 000; exit 0 with 204.
  - Koji redirects with 301, 302 or 307, to a missing Koji file or to the archive URL itself, which serves the right bytes: refused, and the archive is never asked.
  - Koji 200 with the wrong sha256, or with another NEVRA: refused, and the archive is never asked.
  - Koji 404 and the archive serves other bytes, another NEVRA, 404, 503, no answer, or a redirect: refused, naming both URLs.
  - A pin tagged `fc43`, without a tag, with two tags, or `fc440`: refused before the archive is asked.
  - A base release of 45 against `fc44` pins: refused.
  - No `fedora-release-common`, two of them, `rawhide`, `44.1`, or `044`: refused before any download.
  - The archive address is a fixed literal, and the epoch is dropped from the file name. The host appears once in `stage.py`, and the stage reads no environment.
  - A different Koji path in the lock and archive-like environment variables do not move the archive address.
  - The reviewed lock: release `44`, every one of the 306 pins has an archive address, and the two `selinux-policy` pins map to the URLs the lead verified.

## Verified

- I checked curl 8.18.0 locally against a throwaway HTTP server on 127.0.0.1, using `--proto =http` for this experiment only:
  - 200 gives exit 0 and `200`;
  - 404 and 410 give exit 22 and `404`/`410`, with no output file;
  - 503 with `--retry 3` retries and prints one `503`, exit 22;
  - 302 without `-L` gives exit 0, `302` and the redirect body;
  - a refused connection gives exit 7 and `000`.

  So the write-out is printed once, after the retries, and a redirect is visible as a non-200 status.
- `python3 -m unittest discover -s os/tests -p 'test_labwc_stage.py'`:
  - 131 tests OK on the first commit, with the old stage and the new fake curl;
  - 145 tests OK on the final code (7ec1cb43).
- I applied mutations to `stage.py` one at a time and restored it afterwards. Each one failed the module:
  - `-L` on `download`: 8 failures;
  - 503 added to `GONE_FROM_KOJI`: 1;
  - any curl exit falls back: 2;
  - no dist-tag check: 5;
  - archive accepted on a non-200 exit 0: 1;
  - no `check_dependency` on the archive's file: 2;
  - archive tried after a Koji mismatch: 3.
- `python3 reviews/27-first-update-release/rebind.py pending '<note>'`:
  - it printed `pending: 11 bound files differ from the active bindings, 0 removed`;
  - the 11 rows are earlier packages' rows, unchanged; the only change was my note in `changes`;
  - neither `os/labwc/stage.py` nor the test module is in the active binding tables (checked with `checkout_sources.active_tables`);
  - I reverted the note, since no bound file changed.
- `python3 -m unittest discover -s os/tests -p 'test_checkout_sources.py'`: 10 tests OK.
- Nothing outside `stage.py` parses `LABWC_INPUTS` (grep of `os/` and `.github/`).

**Hosted runs**, dispatched on head `7ec1cb43cdc9d7ec3badccdcea73027e2355a2e6`. The lead watches them and records the conclusions.
- `checks_only=true`: run 46657006192, `in_progress` at dispatch time.
- `check_build=deskflow`: run 46657061379, dispatched after the first showed `in_progress`.

  Its labwc-inputs log should show 306 `LABWC_INPUT_*` lines, `LABWC_INPUT_ARCHIVE` for at least the two `selinux-policy` pins, and a `LABWC_INPUTS 306 build dependencies: … from Koji, … from the archive` summary. Every later labwc check must still pass.

## Not verified

- No hosted conclusion yet: the real archive fallback is exercised only by run 46657061379.
- I did not build the image locally and did not contact Koji or the archive. The archive's path layout (`fedora/44/x86_64/<file>`, with no `Packages/x/` folder) rests on the lead's observation in the brief.

## JUDGMENT-CALL

- **The release authority is checked on every fetch, not only on a fallback.** "Otherwise the stage refuses" reads as unconditional, and a lock that couldn't fall back should show itself before Koji drops a pin. The real lock has exactly one `fedora-release-common-44-18.noarch`, so nothing changes today. The alternative was a lazy check inside the fallback. Moving the call is a one-line change.
- **The dist-tag check is lazy.** As the brief says, it runs just before the archive URL is built. A pin tagged for another release that Koji still serves is accepted, as today.
- **The source package keeps following redirects** (`fetch` with `-L`), because the brief keeps the source route unchanged. Only the build dependencies use `download`.
- These are not felt in the OS. They are all reversible.

## PLAN-GAP

None.

## Open questions and ideas outside scope

- `resolve` still reports a pin as `NOT_ON_KOJI` when Koji has dropped its signed copy. A later package could have resolve also check the archive, so a candidate lock isn't marked differing only for that reason.
- 368b (os/packages.lock.json) stays on the board as the brief says.

## Fix round 1 (the lead, after review 1)

Review 1 was a full review with two finders. The Claude finder (`REVIEW-1-OPUS.md`) answered SAFE, with nits. The Codex
finder (`REVIEW-1-CODEX.md`) answered CHANGES-NEEDED. The lead made the small fixes itself in `c87d3db0`.

- **Codex 1, blocking: a `.curlrc` could turn on redirects.** `CURL` now starts with `-q`, so curl reads no config
  file and the flags in the code are the only ones that apply. That covers every labwc download, the source
  package's included. A test asserts that every curl call has `-q` first and `-f` among its flags.
- **Codex 3 and Claude nit 1, should-fix: the fake curl failed even without `-f`.** Like real curl, it now gives exit
  22 only under `-f`/`--fail`. Without it, it writes the error page and exits 0.
  - `test_without_fail_a_404_would_not_reach_the_archive` shows that dropping `-f` makes the stage refuse rather
    than fall back.
  - The fake can leave a partial file and records whether a download found its target already there.
    `test_a_partial_file_from_koji_is_gone_before_the_archive_writes` checks that the archive download starts with
    no file.
- **Claude nit 2:** an unfollowed redirect now leaves an empty file in the fake by default, as real curl does for a redirect without a body. A fixture can still supply a body.
- **Mutation checks.** On `c87d3db0`, removing `-q` failed
  `test_no_dependency_download_follows_a_redirect_and_each_reads_the_status`. Removing the `unlink` before the archive
  download failed `test_a_partial_file_from_koji_is_gone_before_the_archive_writes`. The code was restored both
  times.
- **Run:** `python3 -m unittest discover -s os/tests -p 'test_labwc_stage.py'` ran 147 tests, OK.
- **Known limits that both finders accept:**
  - With `--retry 3`, a transient 503 or timeout followed by a 404 from the same locked URL goes to the archive.
    That 404 is Koji's own final answer, and the bytes are verified anyway.
  - An empty 200 that leaves no file ends in a traceback, not a `LABWC_REFUSED` line. That fails closed, as before.
  - Pins only ever in the release's GA repo aren't in the updates archive, and an archive redirect isn't followed.
    Both fail closed.
  - A Release that isn't a plain `fcNN` is refused for the archive route.
  - `resolve` still marks a pin `NOT_ON_KOJI` when its signed copy is gone (a follow-up).
- **Codex 2:** the hosted runs on `7ec1cb43` were cancelled, because the code changed. The lead dispatches both on
  the new head and records the results.
