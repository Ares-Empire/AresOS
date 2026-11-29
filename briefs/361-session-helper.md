# 361: the helper for the session (HOME-OUTSIDE package 1)

Board brief 361, for board item T591: R30's first item, the home without Minecraft done properly. The design is
`docs/design/HOME-OUTSIDE.md`:
- section 5, "Changes to the helper that are not on the wire";
- section 5, "Other interfaces": the two status-socket rows;
- section 10: package 1's row and its "What must still work" row.

The view token's rules are in `docs/design/LAPTOP-HOME.md` section 5 ("The view token"). Where this brief and a note
disagree, the brief wins. "Where this brief differs from the notes" lists each case; step 3 brings the notes in line.

**Leads.** The supervisor (`aresos-desktop`) belongs to `linux-aresos`, and this package is its 23c plan's first part.
The helper (`aresos-shell`) belongs to `linux-hub`, who wrote this brief. `linux-aresos` reads the brief before
step 2a starts. **Timing:** R30. Nothing merges into `os/` or `mod/` before R29 is cut, and nothing merges without
`linux-aresos`'s read of the `os/` diff.

**Builder:** Codex `gpt-6.2-sol` `xhigh`, one fresh run per step. The work is rules, a small protocol and tests on a
well-mapped code base. If a step needs two fix rounds on the same race, the lead switches it to a stronger model.
**Review:** a fresh read-only Codex context after the last step.
**This brief's review:** `reviews/361-session-helper/BRIEF-REVIEW-1.md` (NOT READY); this revision answers each finding.

**Branch `pkg/361-session-helper`, worktree `~/AresOS-361-session-helper`,** from `main` at `ebc117e8`.

## What the owner gets

Nothing he can see. Opening apps from the world keeps working when the helper or the game restarts, and the helper
knows his home with no game running. The home without Minecraft builds on both: package 3a's program and package 6's
search talk to this helper while no world runs.

## Today, from the code

Read at `ebc117e8`. Check each point again before relying on it.
- **When the helper starts.** The supervisor starts it for a launch, with that launch's nonce in its environment
  (`aresos-desktop`: `ensure_helper`, `Runner.start_helper`). `ensure_helper` does nothing without a launch, so
  before the first launch there is no helper. A new launch restarts it (`ensure_helper(restart=True)` in
  `start_launch` and `on_jvm_start`). It outlives a game that ended: `conclude` keeps `self.launch` (marked
  `failed`), nothing stops the helper, and `restart_helper` restarts it with the ended launch's nonce. The helper
  refuses to start without `ARESOS_LAUNCH_NONCE` (`aresos-shell`, `main`).
- **Restarts.** `HELPER_BUDGET` (5 in 60 s) counts helper *starts*; `on_helper_exit` checks it when a helper exits.
  At five, no restart until the next launch. A spawn error (`OSError` in `ensure_helper`) is only logged: no retry
  is scheduled. The `helper` recovery window opens only with a tracked JVM (`jvm_pid`), no latch and no hold
  (`held()`).
- **Adoption.** `adopt` restores the PID, start ticks, nonce, launch ID and mode from the runtime file, but not
  `automatic`: a supervisor replaced during an automatic restart forgets the keep-foreground flag. Covers die with
  their supervisor (parent-death signal).
- **The status socket** is a `SOCK_SEQPACKET` pair. The helper sends one JSON object per packet (`StatusPipe`); a full
  socket drops the line. The supervisor sends only `windows <request>`, which the helper reads 64 bytes at a time
  (`Server.handle`, `os.read(key.fd, 64)`). At end of file the helper only stops reading and keeps serving. The
  supervisor reads an old helper's pipe until its end of file and treats those lines like the current helper's
  (`Loop.on_helper_status`).
- **The helper's start order.** `build` makes the `Helper`, whose constructor already takes stock of the compositor's
  windows (`windows_changed()` at the end of `Helper.__init__`). Only then does `main` make the `Server`, which binds
  the socket.
- **The keep-foreground flag** goes in the environment (`ARESOS_SHELL_KEEP_FOREGROUND`), worked out in `ensure_helper`
  as `launch.automatic and not self.cover`. The helper uses it once, when the desktop window takes the focus within
  `KEEP_WINDOW` (3 s) of appearing (`follow_windows`).
- **The view token.** The helper accepts `ARESOS_VIEW_TOKEN`. The image's supervisor makes none. The hosted bench makes
  one and puts it in the keeper's environment (`os/ci/bench/agent.py`, `start_desktop`). The supervisor's
  `PRIVATE_ENVIRONMENT` lacks it, so on the bench it reaches the helper, Prism and, through the wrapper, which does
  not drop it either (`aresos-desktop-java`, `DROPPED`), the game.
- **The home** lives only in the helper's memory. `get_home` has nothing until the mod publishes again. The mod's
  `revision` is a counter of the client (`++homeRevision` in `ShellClient.sendHome`) that starts again with every
  game. A refused publish is logged, and that connection never sends the same home again (`current.lastHome` is set
  before the send; `homeReply`).
- **Outputs.** The helper binds every `wl_output` at version 1 to place windows (`ForeignToplevels.bind_output`) and
  reads no names. A removed output goes to `Windows.output_gone`; its object stays known.
- **A refused hello in the mod.** Every refused hello becomes `INCOMPATIBLE`, and the next try waits at least 30 s
  (`ShellClient.run`: `Math.max(30_000, maxRetry)`). The message comes from `session()`, not from `reason()`. The
  normal pace is 0.5 s, doubling to 10 s.
- **The wrapper's wait.** `aresos-desktop-java` asks for its launch with a 10 s socket timeout
  (`Supervisor.__init__`, `timeout=10.0`). A timeout refuses the start before Java runs.
- **Rigs and the real helper.** `mod/dev/run-hub.sh` and `hub-try` start a helper with a nonce in the owner's account,
  with his real `HOME`. `mod/dev/client-test.sh` removes the launch variables, so the client suite never reaches a
  real helper.

## What to build

### A. The helper starts once per supervisor

**The supervisor** (`aresos-desktop`):
- **`start()`, in this order:** read the runtime file; settle the instance and the view token (E); decide adoption;
  start the helper, once; then everything else. Every path through `start()` starts it, including those that end in
  `RECOVERY` or `STOPPING` (a logout's `windows` request needs a helper too), and no path can start Prism before it.
- It passes `ARESOS_DESKTOP_INSTANCE`, `ARESOS_VIEW_TOKEN`, `ARESOS_SHELL_HOME_FILE` (F) and the status FD, and never
  `ARESOS_LAUNCH_NONCE` or `ARESOS_SHELL_KEEP_FOREGROUND`. The helper still dies with the supervisor (parent-death
  signal), and the next supervisor starts a new one.
- **A new launch no longer restarts the helper.** Its nonce arrives by packet (B). Of today's call sites,
  `ensure_helper()` in `adopt` and `ensure_helper(restart=True)` in `start_launch` and `on_jvm_start` go.
  `restart_helper` becomes D's restart. `Runner.stop_helper` stays only for D's recycle; `Runner.end_children` stops
  the helper at exit as today. Name each remaining caller and its reason in the report.
- **Adoption, in this order:** restore the launch from the runtime file (PID, ticks, nonce, launch ID, mode and
  `automatic`) and watch its JVM; start the helper, whose first packet carries that launch; then save the runtime
  file. `save_runtime` writes `view_token` and `automatic` every time, so no later write drops them.

**The helper** (`aresos-shell`) has two modes, chosen in `main`:
- **Managed:** no `ARESOS_LAUNCH_NONCE`, and `ARESOS_SHELL_STATUS_FD` names a `SOCK_SEQPACKET` socket. This is how the
  supervisor starts it. It starts without a nonce and takes its state from packets (B). It exits when the status
  socket reaches end of file or fails, so an orphan never keeps the socket. `ARESOS_SHELL_KEEP_FOREGROUND` is ignored.
- **Standalone:** `ARESOS_LAUNCH_NONCE` is set, as rigs and tests start it: `hub-try`, `mod/dev/run-hub.sh`, the
  bench's tier-1 stand-in desktop, `os/tests` and its `check_aresos_shell_*.py`. Standalone keeps today's behaviour,
  so none of them needs a change; check each, and never edit `hub-try`, which lives outside the repo.
  It serves at once with that nonce and never waits; it still reads `ARESOS_SHELL_KEEP_FOREGROUND`. A status FD stays
  optional. A pipe is written only, as today. A `SOCK_SEQPACKET` socket also carries `windows` requests and state
  packets, applied as in managed mode. End of file only stops reading, as today.
- No nonce and no packet socket is a start error, as a missing nonce is today.

**State that came free with a fresh helper.** A helper used to live for one launch; now it outlives launches. When a
state packet brings a different nonce, or `launch: null`, the helper does this before it acknowledges:
- closes the desktop connection authenticated with the old nonce;
- drops that connection's partial publish (`publishing`), Super's pending hand-off (`search_handoff`, `search_at`),
  the focus hand-off and pending returns (`handoff`, `returning_until`, the returns in `discovered_closing`), the old
  game's readiness (`world`, `last_heartbeat`), `kept` and `desktop_appeared`;
- arms or clears the keep-foreground flag for the new launch (B);
- keeps the views, the completed home and its revision, the window tracker (with `active_handle` and
  `keep_target`), `window_minor`, the journal and the launches it tracks.

Look through `Helper` for any other state of this kind. List every piece in the report as "reset" or "kept", with
the reason.

### B. Packets from the supervisor, acknowledged

- **The legacy `windows <request>` packet stays exactly as it is,** with its compositor barrier (`Server.step`). The
  new packets are JSON, beside it.
- **The state packet.** One UTF-8 JSON object per packet, carrying the full state:
  `{"op": "state", "seq": 4, "launch": {"nonce": "...", "keep_foreground": true}, "world": "starting"}`.
  - `seq`: an integer, not a boolean, from 1 to below 2^53. The supervisor starts at 1 and adds one for each new
    snapshot. A resend keeps its seq. Each helper the supervisor starts gets the current snapshot under a new seq.
  - `launch`: `null`, or an object with `nonce` (matching the helper's `NONCE`) and `keep_foreground` (a boolean).
  - `world`: `starting`, `awake` or `off` (below).
  - Unknown keys are ignored. A packet over 4096 bytes, not UTF-8 JSON, with an unknown `op`, or with a missing or
    invalid field is malformed.
- **The helper's read.** It reads 8192 bytes per packet; a `SOCK_SEQPACKET` read cuts a longer packet, so anything
  over 4096 bytes shows as too long. A malformed packet is logged by its kind of fault only, never its content, and
  dropped without an ack.
- **Seq and ack (helper).** The helper keeps the seq it applied last (0 at start).
  - A higher seq: apply it, then write `{"event": "ack", "seq": n}` on the status socket.
  - The same seq (a resend after a lost ack): ack again, apply nothing.
  - A lower seq: change nothing, no ack.
- **Sending (supervisor).** `Supervisor.helper_state()` builds the snapshot. `sync_helper()` queues a new seq when the
  snapshot differs from the last one queued, and sends it at once. It runs from `Supervisor.tick()`, at the end of
  every `Loop` dispatch, and directly where a start waits on it (C). The supervisor sends the newest unacknowledged
  packet again every second (`HELPER_RESEND = 1.0`) until the running helper acknowledges it or a newer one. An
  older one is never resent. A write that would block counts as not sent, and the next resend tries again.
- **Acks (supervisor).** `on_helper_status` handles `ack` before its no-JVM return, as it does `windows`. An ack counts
  only from the helper that runs now, and only for a seq sent to it. The supervisor keeps `helper_synced`: the launch
  nonce (or none) of the newest snapshot the running helper acknowledged. A duplicate or older ack never lowers it. A
  new helper starts unsynced.
- **Fences (supervisor).** Status lines count only while they come from the pipe of the helper that runs now
  (`Runner.helper_pipe`, with `Runner.helper` running). `world_ready` and `heartbeat` count only once `helper_synced`
  equals the live launch's nonce: lines written before that ack belong to the old launch.
- **When (supervisor).** The full state is the first packet to every helper the supervisor starts: the session's
  first, one restarted after a failure, and one a new supervisor starts after adopting a running game. It is sent
  again on each change: a launch starts or ends, its keep-foreground flag changes, the world's state changes.
- **The first packet (helper, managed).** `main` waits for the first valid state before `build()`, at most
  `FIRST_STATE_WAIT = 5.0` s. It takes every packet already queued, applies the newest valid state, acks it at once,
  and passes its nonce and flag into `build()`. So the constructor's stock-taking of windows already has the flag,
  and the socket is not bound before the nonce is known: nobody, desktop or view, is served before the first state.
  A `windows` request that arrives during the wait is kept for the `Server`. After 5 s without a valid state the
  helper logs it and serves anyway: views are accepted, and desktop hellos get `not_ready` until a nonce arrives.
  Put the wait in a function of its own, so tests can drive it.
- **A desktop hello (helper, `hello_client` and `authorized`).** Absent, empty or malformed credentials are refused
  by a rule, never by an exception. In order:
  - a wrong role, a `token` on a desktop hello, a wrong instance, or a `nonce` that is missing, not a string or not
    matching `NONCE`: `not_authorized`, as today;
  - the helper holds a nonce: compare with `hmac.compare_digest`; a mismatch is `not_authorized`;
  - the helper holds no nonce: the new transient code `not_ready`, and the connection closes. The log says why,
    without values.
- **The mod and `not_ready`** (step 3). `ShellClient.session()` treats `not_ready` as an unavailable helper: state
  `UNAVAILABLE` and the normal backoff (0.5 s, doubling to 10 s), never `INCOMPATIBLE` and its 30 s.
- **The keep-foreground flag.** The supervisor works it out at each snapshot by today's rule: a live launch with
  `automatic` and no cover (`self.cover`). The helper arms it at most once per nonce: when a state brings a nonce
  with `keep_foreground: true` that this helper has not armed before. A resend, a world change or a later packet for
  the same nonce never arms it again; `false` clears it. Once armed, it works as today's environment flag did: once,
  when the new desktop window takes the focus within `KEEP_WINDOW` of appearing. A restarted helper whose first
  packet says `true` arms it, as today's environment did after a helper restart.
- **The world's state.** The helper only keeps the value; `screens` (package 3a) is its first reader. The supervisor
  maps its states this way:

  | Value | When |
  |---|---|
  | `awake` | The live launch's JVM runs (`jvm_pid`) and is ready (`launch.ready`). |
  | `starting` | Otherwise: the live launch's JVM is authorized or runs (`accepted`), or the supervisor is in `STARTING` with a live launch (Prism started for a hub start, no JVM yet). |
  | `off` | Everything else: no live launch, the backoff before an automatic restart, `SETUP`, `AUTH_REQUIRED` or `RECOVERY` with no JVM, `STOPPING` with no JVM. |

  The **live launch** is `self.launch` when it is not `failed` and is either `accepted` or has a Prism that has not
  exited (`prism_exit is None`, which includes a Prism start that waits, C). A `Launch` kept after its end is not
  live. The packet's `launch` is the live launch, or `null`. `launch` and `world` are independent: in `SETUP` with
  Prism open, `launch` carries the setup launch's nonce while `world` is `off`.
- The nonce and the token never appear in a log, a report or a test's output.

### C. The nonce reaches the helper before the game can use it

The design says the helper's ack comes before the start. This package bounds that wait with one deadline,
`START_SYNC_WAIT = 3.0` s. On timeout the start goes ahead and the supervisor logs one line, without the nonce. This
bounded fallback is the one exception to the design's ack-before-start rule. Both continuations below:
- are bound to their launch and run exactly once;
- never block the loop: each is an entry in `pending()`, like the other deadlines;
- count from the moment the launch's snapshot is queued. A resend, a newer snapshot or a helper restart never
  extends the deadline;
- release at once when no helper runs at that moment (between restarts, after a spawn error), and when the running
  helper exits or is recycled (D). The next helper's first packet carries the nonce;
- release when `helper_synced` equals the launch's nonce.

The two:
- **A start by the supervisor (`start_launch`).** It makes the launch, saves the runtime file, shows the cover if this
  start has one, queues the snapshot, and starts Prism only on release. If a stop or the session's end comes first, or
  a new launch replaces this one (`retry` calls `begin`), Prism is never started for it. The launch is then dropped:
  nothing is counted or restarted, and the runtime file is saved without it.
- **A game started from Prism's own window (`on_jvm_start`).** The gate decides and accepts as today: a launch of its
  own with a new nonce ("Started from Prism by hand"), or the supervisor's launch reused. Then:
  - the running helper is synced to the launch's nonce, or no helper runs: it answers at once;
  - otherwise it defers the answer, the way a `save` answer comes later (`ask_save`, `save_op`). `on_jvm_start` takes a
    `done` callback; `Loop.handle` returns nothing for a deferred `jvm_start` and sets `peer.wrapper` and
    `peer.launch` at once. The answer is the one decided at the gate, sent on release. This also covers a reused
    launch whose helper changed after Prism started;
  - a stop that begins during the wait releases it at once: the launch is already accepted, and the stop handles it
    as a start in hand-off, as today;
  - a wrapper that disconnects during the wait cancels it: nothing is sent, and today's lost hand-off rule follows
    (`on_wrapper_gone`, `LOST_HANDOFF_WAIT`).
- `START_SYNC_WAIT` stays at most half the wrapper's timeout. Name the wrapper's 10 s `ASK_TIMEOUT` in
  `aresos-desktop-java`, and add a test that keeps the two in that relation, as one already does for
  `WRAPPER_STOP_WAIT`.

### D. Restarts that never stop

- **A failure** is a helper that exits without the supervisor asking, a spawn error (`OSError` from `start_helper`),
  or a helper recycled for not syncing (below). Each is logged in one line.
- **The pace.** After a failure the next start comes after `HELPER_RESTART` (2 s). When five failures fall within
  60 s (`HELPER_BUDGET`), the pace becomes `HELPER_SLOW_RESTART = 30.0` s. The slow pace lasts until a helper has
  acknowledged its first packet and then run for `HELPER_HEALTHY = 60.0` s; then the count starts again from zero.
  Otherwise it lasts the whole session.
- Retries run with or without a launch.
- **With a running world**, today's `helper` recovery window opens when the budget trips, under today's conditions (a
  tracked JVM, no latch, no hold). It closes by itself when a later helper comes back and the hub reports ready
  (`ready()` does that already). **With no world:** no window, only the retries and their log lines.
- **A helper that never syncs.** If the running helper has not acknowledged the newest packet within
  `HELPER_SYNC_LIMIT = 10.0` s of the first packet it left unacknowledged, the supervisor logs it, releases every
  waiting continuation (C), stops that helper (`Runner.stop_helper`) and counts a failure. A newer snapshot does not
  restart that clock.
- Each restart gets the full state as its first packet (B).

### E. The view token (23c's part)

Follow `LAPTOP-HOME.md` section 5:
- made once per session, with the instance, by the session's first supervisor (`start()`, when the runtime file has no
  instance), as `secrets.token_urlsafe(32)`: 43 characters;
- kept as `view_token` in the supervisor's runtime file under `XDG_RUNTIME_DIR`, written atomically with mode 0600
  before any process gets it. A new token is written at once, with the instance and every other field read from the
  old file unchanged;
- read back by a restarted supervisor;
- replaced only when missing or malformed, with the same instance. A new supervisor's helper is always new, so no
  helper keeps an old token. The game is never restarted for this;
- never new for a game start, a retry or a helper restart;
- given to every helper as `ARESOS_VIEW_TOKEN`, never to Prism or the game:
  - the supervisor reads the token only from its runtime file, never from its own environment, and adds
    `ARESOS_VIEW_TOKEN` to its `PRIVATE_ENVIRONMENT` (the helper's list has it already), so an inherited value
    reaches no child;
  - the wrapper drops it (`DROPPED` in `aresos-desktop-java`), so Java never gets it, whatever Prism inherited.
- `aresos-desktop status` and the supervisor's log never carry the token or a nonce.

**CI and the bench:**
- `os/ci/overlay/checks.py`, `desktop_session`:
  - assert that the helper has no `ARESOS_LAUNCH_NONCE` (today it asserts the opposite);
  - assert that the helper's `ARESOS_VIEW_TOKEN` equals the runtime file's `view_token`, and that its
    `ARESOS_SHELL_HOME_FILE` is the account's `~/.local/state/aresos/home.json`. Compare only; never show a value;
  - assert that no Prism process has `ARESOS_VIEW_TOKEN`, and that the runtime file's mode is 0600;
  - the runtime-field export drops `view_token` as well as `nonce` (the first half of that note's PLAN-GAP);
  - failure messages show PIDs and command lines only, never a process's `env` (today `assert ..., ours` and
    `assert ..., helper` print whole environments).
- `checks.py`, `desktop_jvm`: assert that the JVM has no `ARESOS_VIEW_TOKEN`.
- `os/ci/bench/agent.py`: `start_desktop` makes and passes no token. `probe_helper` and the log guard
  (`journal_output`) read `view_token`, and `nonce`, from the supervisor's `desktop-runtime.json`. The file
  `aresos-bench-view-token` goes. Update `os/tests/test_bench_agent.py`.
- No CI check or diagnostic prints a token or a nonce.

Starting the laptop home or the native home with the token is 3a's, not this package's. So is the laptop home's
half of the token's rotation (a supervisor with a new token restarts the laptop home); that part of LAPTOP-HOME's
PLAN-GAP stays open, and the docs say so.

### F. The home on disk

- **The path.** The supervisor passes `ARESOS_SHELL_HOME_FILE`: `home.json` in its state folder (`Paths.state_dir`,
  `~/.local/state/aresos`). It must be absolute. Without it the home stays in memory only, as today. Reason:
  `hub-try` and `mod/dev/run-hub.sh` run a helper in the owner's account, and a helper that derived the path from
  `HOME` would overwrite his real home with a test's. Add the variable to the helper's `PRIVATE_ENVIRONMENT`, so
  apps never inherit it.
- **The file:**

  ```json
  {"schema": 1, "view_revision": 18, "palette": {"a": "#e9ecec"},
   "apps": [{"id": "notepad", "short": "notepad", "group": "system_tools", "slot": 2, "cells": "(144 characters)"}]}
  ```

  `view_revision` is an integer from 0 to below 2^53. `palette` and `apps` pass every check of `publish_home`
  (`Home.receive`, `home_app`): the same keys and colours, at most 200 rows, 144 cells, unique IDs. Unknown top-level
  keys are ignored (package 11 adds its own). A file over 512 KiB is invalid.
- **The revision.** The helper owns the view revision, and each accepted complete publish adds one. `get_home` and
  `home_changed` carry it as a decimal string in `revision`. The publisher's own `revision` only assembles the parts
  of one publish (`Home.receive`); it is neither kept nor shown. A deferred catalogue filter sends `home_changed`
  again with the same revision, as today.
- **Writing.** For each complete publish it accepts, the helper writes the new document before it takes the new home:
  a temporary file in the same folder with mode 0600, flush and `fsync`, `os.replace`, then `fsync` of the folder. It
  writes the rows as the mod sent them; the catalogue filter applies when serving and at load, as for a publish.
  - The write succeeds: the helper takes the new home in memory, sends `home_changed` and answers `ok`.
  - The write fails: the last complete home stays, on disk and in memory, and the view revision does not move. The
    publish is answered `{"ok": false, "error": "home_not_saved"}`. The log names the error class and errno only.
- **The mod's retry** (step 3, `ShellClient.homeReply`). On `home_not_saved` the mod sends its newest home again after
  5 s, then after 10, 20, 40 and at most 60 s, until one is accepted or the connection ends. A home that changes
  meanwhile is the one sent. Other refusals stay as today: logged, not resent.
- **Loading.** At start the helper loads the file, so `get_home` answers with no game running. The loaded home is
  checked and filtered against the catalogue like a publish, including the wait for a complete catalogue
  (`home_awaits_catalogue`).
  - A missing file means no home, quietly.
  - An unreadable or invalid file means no home. The helper renames it to `home.json.broken` in the same folder (one
    copy; a newer one replaces it), logs that once with the reason class and never the content, and carries on. The
    next accepted publish writes a new `home.json` with view revision 1.
- The file belongs to the account, not to a session: it carries no instance.
- Nothing else changes here. Helper-made pins are package 11's. The laptop home's own copy of the home leaves in 3a.

### G. Output names

- Bind `wl_output` at the offered version, but at most 4. At version 4 read each output's `name` event and keep the
  name for that output object. At version 3 or below read no names. The helper ignores the other output events
  (geometry, mode, done, scale, description). Make, model and serial are package 3I's.
- When the compositor removes the output's global, drop its name where `Windows.output_gone` runs. The object itself
  stays known, as today; never send `release`.
- Not on the wire yet: `screens` (3a) is the first user.
- **To verify** (HOME-OUTSIDE): that labwc 0.9.6 offers `wl_output` version 4. Check it in the headless labwc rig and
  report it. If it offers less, read no names and report what it offered.

### Docs (step 3)

- The header docstrings of `aresos-shell` and `aresos-desktop`: the status socket now runs both ways, the state
  packet and its limits, the ack, the helper's two modes, `not_ready`, the home file, `home_not_saved` and the view
  revision.
- `mod/src/test/resources/shell-1.2/`: add `desktop-hello-not-ready-request.json`, `desktop-hello-not-ready-reply.json`
  and `publish-home-not-saved-reply.json`, with their lines in its `README.md`. The existing example tests on both
  sides read them.
- `HOME-OUTSIDE.md` section 5: what the two "To verify" points found, and the lines below.
- `LAPTOP-HOME.md` section 5 and `TEST-BENCH.md` section 3 ("Cannot test", the laptop home): the supervisor's half of
  the token is done; the laptop home's start and its half of the rotation stay open for 3a.

## Where this brief differs from the notes

One line each; step 3 updates the note:
- HOME-OUTSIDE 5, "A new launch's nonce is in the helper before the game can use it": the wait ends after 3 s and the
  start goes ahead (C).
- HOME-OUTSIDE 5, "Until a nonce arrives, a desktop hello is refused": it is refused with `not_ready`, which the mod
  retries at its normal pace.
- HOME-OUTSIDE 5, "To verify in package 1": the mod did retry, but only after 30 s; `not_ready` is retried fast.
- HOME-OUTSIDE 5, "Its life is the supervisor's": the managed helper also exits when its status socket closes.
- HOME-OUTSIDE 5, "Its restarts never stop for good": spawn errors count, and the slow pace ends after a healthy
  minute (D).
- HOME-OUTSIDE 5, "The home on disk": the supervisor passes the path, the helper owns the view revision, a bad file
  becomes `home.json.broken`, a failed write answers `home_not_saved`.
- HOME-OUTSIDE 5, "Other interfaces", `publish_home` ("The wire is unchanged"): one new refusal, `home_not_saved`, and
  `get_home`'s `revision` is now the helper's.
- LAPTOP-HOME 5, "The token's contract": the laptop home's half (started with the token, restarted on a new one) is
  3a's, and the PLAN-GAP stays open for that half.
- LAPTOP-HOME 5, "The token lasts the whole session": a game start no longer restarts the helper; the nonce comes by
  packet.
- TEST-BENCH 3, "Cannot test": the helper has the supervisor's token from this package; only the laptop home's start
  waits for 3a.

## Steps

Each step is one fresh run. It commits, pushes and keeps `reviews/361-session-helper/PROGRESS.md` current: what is
done, what is left in order, and what the code doesn't show. The last step deletes that file and writes `REPORT.md`.
Each step leaves a desktop where apps open from the world.

1. **The helper:** A's helper part (the two modes, the state reset on a new nonce, the exit at end of file), B's
   helper part (the reader and its limits, seq and ack, the first-state wait, `not_ready`, the flag's arming), F and
   G, with their unit tests. The supervisor still passes a nonce (standalone mode), so the session is unchanged.
2a. **The supervisor's lifecycle, the token and CI:** A's supervisor part (one helper per supervisor, the order in
   `start()` and `adopt`, `automatic` and `view_token` in the runtime file), E with its CI and bench changes, and B's
   sending (the snapshot, the world mapping, seq, resend, newest wins, acks before the no-JVM return). Sending is in
   2a, not 2b, because a helper without a nonce would stop apps opening in between. `linux-aresos` reads this brief
   before this step starts.
2b. **The supervisor's nonce handover, its deadlines and recovery:** C's two continuations, B's fences, and D (the
   pace, spawn errors, the end of the slow pace, the sync limit and its recycle), with the guardian-loop tests below.
3. **Together:** the mod's `not_ready` and `home_not_saved` handling, the headless check, the hosted runs, the docs and
   the report.

## Tests and proof

**Unit, in `os/tests`.** Extend the closest modules: `test_aresos_shell.py`, `test_aresos_shell_protocol.py`,
`test_aresos_shell_views.py`, `test_aresos_shell_home.py`, `test_aresos_shell_windows.py` and
`test_aresos_shell_search.py` for the helper; `test_aresos_desktop.py` (its `FakeRunner`) for the supervisor;
`test_bench_agent.py`. Run only the modules you touch, one at a time.
- **Step 1:**
  - each malformed packet kind (too long, not JSON, a bad field, an unknown op) dropped without an ack, its content
    not in the log; an ack; a duplicate acked again without applying; a lower seq ignored;
  - the first-state wait: the newest queued state taken, the 5 s deadline, a `windows` request kept;
  - `not_ready` for a valid hello without a nonce; `not_authorized` for a missing, empty or malformed nonce;
  - a new nonce, and `launch: null`, close the old desktop before the ack, drop a partial publish, and keep a view,
    the home, the windows and the journal;
  - the flag armed once per nonce, never again by a resend or a world change;
  - end of file ends a managed helper and not a standalone one; standalone starts unchanged;
  - `home.json`: the whole write, mode 0600, load, a broken file renamed once, a file over the limit, the revision
    across a restart, a failed write that keeps the old home in memory and on disk and answers `home_not_saved`, the
    catalogue filter at load;
  - output names from a fake registry: version 3 (no names), version 4 (names), and a hotplug (added, then removed,
    its name gone).
- **Step 2a:**
  - one helper per supervisor across launches, retries and stops;
  - the first packet carries an adopted launch; the order in `adopt`; `automatic` survives a supervisor restart and
    gives `keep_foreground`;
  - the world mapping, row by row; a `Launch` kept after its end sends `launch: null`;
  - resend each second, newest wins, an ack handled with no JVM;
  - the token's life: the first supervisor, a restarted one, a missing or malformed token, never new for a start, a
    retry or a helper restart; `save_runtime` keeps it; it is absent from Prism's environment, from the wrapper's
    `game_environment` and from `status`.
- **Step 2b:**
  - each continuation released by an ack, by its 3 s deadline (with its log line), at once with no helper, and at
    once when the helper dies; never extended by a resend, a newer snapshot or a helper restart; run once;
  - a Prism start cancelled by a stop and by a replacement; a stop during a deferred gate answer; a wrapper that
    leaves during it;
  - stale acks and an old pipe's lines ignored; readiness ignored until synced;
  - the pace (2 s; 30 s after five failures in 60 s; back after 60 healthy seconds), spawn errors counted, retries
    with no launch, the recovery window only with a running world;
  - the sync limit recycles a helper that never acks;
  - `START_SYNC_WAIT` at most half of `ASK_TIMEOUT`.

**The real supervisor paths, in isolation** (step 2b). `os/tests/test_aresos_guardian_loop.py` runs the real
supervisor loop and the real wrapper with a stand-in game. Teach its stand-in helper (`HELPER` there) the state
packet: it records each packet and acks it, unless a control file tells it to drop the next ack, never to ack, or to
exit before acking. Then:
- **adopting a running game:** replace the supervisor under a running stand-in game. The new stand-in helper's first
  packet carries the same nonce, and the runtime file still has it.
- **the JVM gate:** start the real wrapper from outside, as Prism's own window would (as `checks.py`, `desktop_jvm`,
  does). The wrapper's answer comes after the stand-in's ack. With a stand-in that never acks, it comes about 3 s
  later and the game starts.
- **a lost ack:** the resend's ack releases the start.
- **the helper dying mid-launch:** the start is released at once, and the next helper's first packet carries the
  nonce.

**The real helper, headless** (step 3). A new explicit check, `os/tests/check_aresos_shell_session.py`, in the style
of `check_aresos_shell_headless.py`: its own headless labwc, runtime, HOME and session bus, never imported by test
discovery. The real helper runs in managed mode under a stand-in supervisor end (the socket pair) and a stand-in mod
client:
- the first-state wait, then a view and the desktop accepted; a desktop hello before any nonce gets `not_ready`;
- a new nonce closes the old desktop and keeps the view;
- kill the helper and start a new one with the same state: the stand-in mod's next hello is accepted, and its
  `open_app` opens the check's own app;
- a restart after a crash waits below the app in front: with the check's app in front, send a new nonce with
  `keep_foreground: true`, then open a stand-in desktop window (`foot --app-id aresos-desktop`). Assert that it took
  the focus and gave it back to the app;
- SIGUSR1 to the new helper (Super's route, without 23c's key binding): the desktop gets `shell_search`;
- G's "To verify": which `wl_output` version this labwc offers.

**The mod** (step 3). Unit tests: `not_ready` leaves the client `UNAVAILABLE` with its next try inside the normal
backoff, never `INCOMPATIBLE`; `home_not_saved` sends the newest home again at the stated pace. Then
`mod/dev/build.sh` and `mod/dev/client-test.sh --session`, two full passes, both green. The client suite and the
mod's unit tests show the hotbar, gates, `/name`, the mod's search and its `shell_search` handling still work; neither
reaches a real helper.

**Hosted** (step 3), once each:
- `gh workflow run "OS image" --ref pkg/361-session-helper -f check_build=build`: its VM pass runs `checks.py`, with
  E's assertions and a real JVM through the gate;
- the same with `-f check_build=bench` and the existing health script: the helper starts without a nonce, the probe
  uses the runtime file's token, health holds before and after the reboot. The bench VM has no world; it stays in
  `SETUP`.

**Left unverified, for the owner's laptop or a VM pass.** List each in the report: under a running real world,
killing the helper, replacing the supervisor, and starting the game from Prism's own window, each followed by the real
mod's next hello and a hotbar click that opens an app; a restart after a crash waiting below the app in front with the
real game's window. Mark any other check the rigs cannot run the same way.

## Known limits

Low harm under the bar. Copy them into the report, each with its reason:
- **The 3 s fallback.** A helper that has not acked within 3 s lets the game start before it has the nonce. The game's
  first hello then gets `not_ready`, retried fast, or `not_authorized` if that helper still holds an older nonce,
  retried after 30 s. The sync limit recycles such a helper within 10 s, and the new one gets the nonce in its first
  packet. Minecraft usually takes longer than that to reach its first hello.
- **A wrapper that dies during the deferred answer** (at most 3 s, normally milliseconds) follows today's lost
  hand-off rule and can end in recovery, though Java never ran. Only Prism's Kill button in that moment gets there.
- **After a broken `home.json`** the view revision starts again at 1. A view reads the whole home again after every
  hello, and a cursor dies with the helper that made it, so no two homes mix.
- **A slow disk** stalls the helper for one `fsync` per accepted publish: at most one a second, under 100 KB.
- **Keep-foreground after the 5 s first-state deadline** applies only from the packet on: a desktop window that took
  the focus before it is not handed back.
- **Recycling a hung helper** blocks the supervisor's loop for up to 6 s (`Runner.stop_helper`, as today). The
  continuations are released before it.
- **A failed home write** leaves views on the previous home until the mod's retry is accepted.

## Rules for this package

- `AGENTS.md` in full. The owner's real session runs on this laptop. Never touch it, its Prism instance,
  `~/.local/state/aresos`, the running `aresos-desktop` or `aresos-shell`, `~/AresOS-try` or `hub-try`'s live run.
  Never use `WAYLAND_DISPLAY=wayland-0` or `DISPLAY=:0`. Tests use temporary folders for every state, runtime and
  config path. No test or check sets `ARESOS_SHELL_HOME_FILE` outside a temporary folder.
- Compare tokens and nonces in tests; never print them.
- Only named `os/tests` modules, never the whole suite, and never `test_owner_update.py`.
- If the mod changes: build and test only with `mod/dev/build.sh` and `mod/dev/client-test.sh --session`. Before each,
  wait until no other Gradle build runs and 6 GB is free. On exit 75, wait about five minutes and retry, at most six
  times. Afterwards restore only the screenshots the suite overwrote in other packages' `reviews/` folders.
- No `rc.xml` change. Package 1 needs none.
- Write `reviews/361-session-helper/REPORT.md`: what changed; the state-reset list and the remaining `stop_helper`
  callers (A); the world-state mapping as built (B); the bounds (B, C, D); the two verifications; test results; the
  checks left for the laptop; Known limits. Mark a call this brief does not settle `JUDGMENT-CALL`.
- Commit with the trailer `Codex-Model: gpt-6.2-sol xhigh`, push, and open a PR into `main` from step 1 on, as a
  draft until step 3. Never merge, never push to `main`, never `--no-verify`.

## The bar for review

Decision 24 (`docs/design/CONTROL.md`, "The bar"): fix real harm. Low-harm edge cases go under Known limits with the
reason.
