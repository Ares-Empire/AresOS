# Handoff

Baton from `linux-aresos`, 2026-12-03 evening. Read after [STATE.md](STATE.md) and overwrite when handing the session on.

## Release 30 (B375): the second cut is made, the upload is next

The [brief](briefs/375-release-30.md) says what and why. All records are on the release branch under `reviews/375-release-30/`.

- **The cut is `33b61a44` on `pkg/375-release-30`** (main at `c8f30c0a`, with Chrome 158). The first cut `a432a20f` would have shipped Chrome of 10 November; check Chrome's pin against Google's stable before every cut.
- **Push nothing to that branch but the caps commit until the publish is through.** The published commit may differ from the cut only in `os/ci/rehearsal-375-caps.json`, and a push during a publish spends its only attempt. Other work goes to `pkg/375c-walk`.
- **One run at a time on that branch.** Every run's authorization refuses while another one is active or waiting. Dispatch the next one only after the running one has passed its authorization step. Commit there with `[skip ci]`.

**Evidence so far:** the parts are reviewed SAFE (`FIXCHECK-JOBS-1`, `FIXCHECK-COMPARISON-1`, `FIXCHECK-WALK-2`, `REVIEW-CHROME`). The baseline passed (run 47147576907, its inputs are unchanged by the second cut). The first cut's dry run passed with 189 changed paths and none unexplained (47119160607). Resolve 47100741340, Deskflow 47100765645 and the build with Chrome 158 (47151194638) are green.

**Next, in order**
1. The complete trial (28 to 29 with version 8's lines), run 47167888787 on the first cut's head, whose walk is the same. If it stops, download `release-trial-evidence` and replay it against the code before the next try.
2. Full checks with the model on the second cut: 47176476561, queued behind it. Then `gh workflow run "OS image" --ref pkg/375-release-30 -f dry_run=true`.
3. Codex Astra's second look at the cut (the first: `REVIEW-CUT-1.md`, image right, it wanted the finished trial and baseline). Its brief is local, `cut-review-astra.md` in the work folder; point it to the new dry run.
4. SAFE TO PUBLISH → one commit that sets `publish` and `publish_cap` to 1 and `reviewed_cut` to the cut's full SHA (the file's own formatting, `json.dumps(indent=2)` and a newline), then `-f release=true`, once. Afterwards close both caps and set `reviewed_cut` back to null.
5. The record, the Chrome shipment and the payload with release 30's digest (brief, steps 5 to 7; release 29's way in `reviews/331-release-29/PROGRESS.md`), by a Codex builder. Then checks with the model on that head, then `-f rehearsal=release-qualify`.
6. Final review: Codex Astra, and Fable once on the API credit (`mac-capacity` said yes, cap $30; ask for the slot right before). Then the pin and the announcement.

**For the announcement:** the one-password way. Today's Chrome. "If you quit the world, sign out and sign in again within about 10 seconds, the world starts." Escape closes the search, Alt+F4 hits the window behind it. While the Mac has the keyboard through Deskflow, the microphone key mutes neither computer. The gesture for title bars: click, press again at once, drag.

**After his update:** the time from power-on to the world (132 s on release 29), and the list in the brief.

## The owner

- **The release 29 sitting** is planned for this evening, then the design part with `linux-desktop`. Plan and findings are local on the laptop (`~/AresOS-R29-SITTING.md`, `~/AresOS-R29-FINDINGS.md`). Tell both other leads when he begins and when he is done: until then nothing heavy runs on the laptop.
- **Open question to him** (T548): may his global Claude instructions on the laptop be replaced by aresync's newer master copy? Recommended: yes.
- He wants Claude to run the owner commands and only type his password.

## Others and later

- `docs/OWNER-TOOLS.md`, `docs/INSTALL.md`, `docs/EMERGENCY.md`, `os/owner-tools/` and `os/manifest/release*` on main wait for the pin. Everything else may merge.
- `linux-hub`: PR219 (world off, for release 31) is CLEAN at `89cfedfe`, also with main merged in (`80a72350`). Release 31 then needs a comparison profile, a new mod jar in the store and the hub's lines in `docs/EMERGENCY.md`.
- After the release: the build and the publisher in two jobs, the checks suite in two parallel halves, a shorter start state for the rehearsal, T640, T652, the fixed hostname for fresh installs (T492), T706.

## How the work runs now

- **Claude's week is tight** (21% for AresOS until Thu 10 December, about 5% of it for this lead): builds and routine reviews on Codex, Claude for the seats that need it, short sessions with a handoff.
- Codex builds in a sandbox without network and leaves its work uncommitted; the lead reads, tests, commits and pushes. Modules that open sockets can't run there: rerun them before believing "red on the base too".
- `/tmp` on the laptop is memory with a small quota. Scratch copies of the repository go under the home, one at a time.
- Every `os/` change of another lead gets this lead's read before its merge, and a green `checks_only` on its final head.
