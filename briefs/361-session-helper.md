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
**This brief's reviews:** `BRIEF-REVIEW-1.md`, `BRIEF-RECHECK-2.md`, `BRIEF-RECHECK-3.md` and `BRIEF-RECHECK-4.md` in
`reviews/361-session-helper/`.

**Branch `pkg/361-session-helper`, worktree `~/AresOS-361-session-helper`,** from `main` at `ebc117e8`.

## What the owner gets

Nothing he can see. Opening apps from the world keeps working when the helper or the game restarts, and the helper
knows his home with no game running. The home without Minecraft builds on both: package 3a's program and package 6's
search talk to this helper while no world runs.

## The handover in five rules

B, C, D and F follow from these. Where a case seems open, decide it by them and say so in the report.
1. **One packet.** Everything the helper needs from the supervisor travels in one `state` packet: the live launch's
   nonce and keep-foreground flag, and the world's state. Each change gets a new `seq`.
2. **One beat.** The current packet goes to the running helper every second, changed or not. The helper acks each.
3. **An ack means "applied and serving".** The helper writes acks only from its serving loop, after it applied the
   packet, and never before its socket listens.
4. **Two facts, both read from acks.** *The helper has the nonce:* it acked a packet made at or after the last nonce
   change; starts (C) and readiness lines (B) wait on this. *The helper is alive:* a new helper acked within 30 s of
   its start, and since then no packet stayed unanswered for 10 s; otherwise it is replaced (D), whatever state it
   is in.
5. **No loop waits on something slow.** The helper writes the home's file on a thread (F), the supervisor ends a
   helper without waiting for it (D), and a start waits for the helper at most 3 s (C).

## What to build

What the code does today is said where a rule changes it, as read at `ebc117e8`. Check each such claim again before
relying on it.

### A. One helper per supervisor

**The supervisor** (`aresos-desktop`):
- **`start()`, in this order:** read the runtime file; settle the instance and the view token (E); decide adoption;
  start the helper, once; then everything else. Every path through `start()` starts it, also those that end in
  `RECOVERY` or `STOPPING` (a logout's `windows` request needs a helper), and no path can start Prism before it.
- It passes `ARESOS_DESKTOP_INSTANCE`, `ARESOS_VIEW_TOKEN` (E), `ARESOS_SHELL_HOME_FILE` (F) and the status FD, never
  `ARESOS_LAUNCH_NONCE` or `ARESOS_SHELL_KEEP_FOREGROUND`. The helper's parent-death signal becomes SIGKILL (today
  SIGTERM), so even a hung helper never outlives its supervisor and keeps the socket.
- **A new launch no longer restarts the helper.** Today it is started for a launch, with that launch's nonce in its
  environment. The three launch-driven calls go: `ensure_helper()` in `adopt`, and `ensure_helper(restart=True)` in
  `start_launch` and `on_jvm_start`. One function starts a helper: `start()` calls it once, and D calls it after a
  failure. `Runner.stop_helper` goes, with its wait of up to 6 s inside the loop. `Runner.end_children` stops the
  helper at exit, as today.
- **Adoption, in this order:** restore the launch from the runtime file (PID, ticks, nonce, launch ID, mode and
  `automatic`) and watch its JVM; start the helper, whose first packet carries that launch; then save the runtime
  file. `save_runtime` writes `automatic` (today not kept, so the flag is lost) and `view_token` every time.

**The helper** (`aresos-shell`) has two modes, chosen in `main`:
- **Managed:** no `ARESOS_LAUNCH_NONCE`, and `ARESOS_SHELL_STATUS_FD` names a `SOCK_SEQPACKET` socket: the
  supervisor's start. It takes its nonce and flag from packets (B) and ignores `ARESOS_SHELL_KEEP_FOREGROUND`. It
  exits when the status socket reaches end of file or fails, so an orphan never keeps the socket.
- **Standalone:** `ARESOS_LAUNCH_NONCE` is set, as rigs and tests start it: `hub-try`, `mod/dev/run-hub.sh`, the
  bench's tier-1 stand-in desktop, `os/tests` and its `check_aresos_shell_*.py`. Today's behaviour stays, so none
  of them changes; check each, and never edit `hub-try`, which lives outside the repo. A status FD stays optional,
  and a pipe is written only. A `SOCK_SEQPACKET` socket also carries state packets, applied and acked as in managed
  mode; at its end of file the helper only stops reading.
- No nonce and no packet socket is a start error, as a missing nonce is today.

**State that came free with a fresh helper.** A helper used to live for one launch; now it outlives launches. When a
state packet brings a different nonce, or `launch: null`, the helper does this before it acks:
- closes the desktop connection authenticated with the old nonce;
- drops that connection's partial publish (`publishing`), Super's pending hand-off (`search_handoff`, `search_at`),
  the focus hand-off and pending returns (`handoff`, `returning_until`, the returns in `discovered_closing`), the old
  game's readiness (`world`, `last_heartbeat`), `kept` and `desktop_appeared`;
- arms or clears the keep-foreground flag for the new launch (B);
- keeps the views, the completed home and its revision, the window tracker (with `active_handle` and
  `keep_target`), `window_minor`, the journal and the launches it tracks.

Look through `Helper` for other state of this kind. List every piece in the report as "reset" or "kept", with the
reason.

### B. The state packet, the beat and the ack

- **The legacy `windows <request>` packet stays exactly as it is,** with its compositor barrier (`Server.step`).
- **The state packet** is one UTF-8 JSON object, the full state every time:
  `{"op": "state", "seq": 4, "launch": {"nonce": "...", "keep_foreground": true}, "world": "starting"}`.
  - `seq`: an integer, not a boolean, from 1 to below 2^53.
  - `launch`: `null`, or an object with `nonce` (matching the helper's `NONCE`) and `keep_foreground` (a boolean).
  - `world`: `starting`, `awake` or `off` (the table below). The helper only keeps it; `screens` (package 3a) is
    its first reader.
  - Unknown keys are ignored. A packet over 4096 bytes, not UTF-8 JSON, with an unknown `op`, or with a missing or
    invalid field is malformed.
- The nonce and the token never appear in a log, a report or a test's output.

**The helper:**
- **Reading.** 8192 bytes per packet (today 64); a `SOCK_SEQPACKET` read cuts a longer packet, so anything over
  4096 bytes shows as too long. A malformed packet is logged by its kind of fault only, never its content, and gets
  no ack.
- **Seq and ack.** The helper keeps the seq it applied last (0 at start). A higher seq: apply it, then write
  `{"event": "ack", "seq": n}` on the status socket. The same seq: ack again, apply nothing; this answers a beat.
  A lower seq: nothing.
- **Acks come from the serving loop only.** `Server.run()` writes the first ack, for the state `build()` got, once
  its listener is bound and before its first `step` (none, if it got none). Every later ack is written where the
  loop handled the packet. A full status socket drops an ack; the next beat brings another.
- **The first state (managed).** `main` waits for the first valid state before `build()`, at most
  `FIRST_STATE_WAIT = 5.0` s on one `time.monotonic()` cutoff that no packet moves. That state's nonce and flag go
  into `build()`, because the `Helper`'s constructor already takes stock of the windows (`windows_changed()`).
  Later packets stay in the socket for the serving loop; a `windows` request read during the wait is kept for the
  `Server`. With no valid state at the cutoff the helper logs it and serves anyway: views are accepted, and desktop
  hellos get `not_ready` until a nonce arrives. Put the wait in a function of its own, so tests can drive it.
- **A desktop hello (`hello_client`, `authorized`)** is refused by a rule, never by an exception. A wrong role, a
  `token`, a wrong instance, or a `nonce` that is missing, not a string or not matching `NONCE`: `not_authorized`,
  as today. Otherwise, with a nonce held: `hmac.compare_digest`, and a mismatch is `not_authorized`. With none held:
  the new transient code `not_ready`, and the connection closes. The log says why, without values.
- **The keep-foreground flag** is armed at most once per nonce: when a state brings a nonce with
  `keep_foreground: true` that this helper has not armed before. No beat, world change or later packet for that
  nonce arms it again; `false` clears it. Armed, it works as today's environment flag: once, when the new desktop
  window takes the focus within `KEEP_WINDOW` of appearing (`follow_windows`). A restarted helper whose first packet
  says `true` arms it, as today's environment did after a helper restart.

**The supervisor:**
- **The snapshot.** `helper_state()` builds it. The **live launch** is `self.launch` when it is not `failed` and is
  either `accepted` or has a Prism that has not exited (`prism_exit is None`, which includes a Prism start that
  waits, C). A `Launch` kept after its end is not live. The packet's `launch` is the live launch, or `null`. Its
  flag follows today's rule: `automatic` and no cover (`self.cover`). `launch` and `world` are independent: in
  `SETUP` with Prism open, `launch` carries the setup launch's nonce while `world` is `off`.

  | Value | When |
  |---|---|
  | `awake` | The live launch's JVM runs (`jvm_pid`) and is ready (`launch.ready`). |
  | `starting` | Otherwise: the live launch's JVM is authorized or runs (`accepted`), or the supervisor is in `STARTING` with a live launch (Prism started for a hub start, no JVM yet). |
  | `off` | Everything else: no live launch, the backoff before an automatic restart, `SETUP`, `AUTH_REQUIRED` or `RECOVERY` with no JVM, `STOPPING` with no JVM. |

- **Seq.** `sync_helper()` compares the snapshot with the last one. A different one becomes `helper_seq + 1` and is
  sent at once. When its nonce differs from the last one's, also to or from none, `nonce_seq` becomes that seq; the
  first snapshot counts as such a change. `sync_helper()` runs at the end of every `tick()`, and right after a
  launch is made or accepted (C).
- **A new helper** gets the current snapshot as its first packet, under a new seq, and `helper_acked` starts at 0:
  the session's first helper, one started after a failure, and one started after adopting a running game.
- **The beat.** Every `HELPER_BEAT = 1.0` s the current packet goes to the running helper again, acked or not: one
  entry in `pending()`. An older packet is never sent again. A send is one non-blocking write
  (`Runner.send_helper`, beside `request_windows`); one that fails or would block is skipped until the next beat.
- **Acks.** `on_helper_status` handles `ack` before its no-JVM return, as it does `windows`. An ack counts only for
  a seq sent to the running helper: from its first packet's seq to `helper_seq`. `helper_acked` is the highest one.
- **`helper_has_nonce()`:** a helper runs and `helper_acked >= nonce_seq`. A cleared or changed nonce moves
  `nonce_seq`, so an older ack proves nothing: after a lost ack for `launch: null`, a reused launch still waits.
- **Fences.** Status lines count only from the socket of the helper that runs now (`Runner.helper_pipe`). An older
  helper's socket is read to its end and its lines are dropped; today they count (`Loop.on_helper_status`).
  `world_ready` and `heartbeat` count only while `helper_has_nonce()`: lines written before that ack belong to the
  old launch.

### C. A start waits for the helper, at most 3 s

The design says the helper's ack comes before the start. This package bounds that wait: `START_SYNC_WAIT = 3.0` s.
At the deadline the start goes ahead and the supervisor logs one line, without the nonce. This bounded fallback is the
one exception to the design's ack-before-start rule.

Two starts wait, each as one continuation:
- bound to its launch, run exactly once, and never blocking the loop: it is checked at the end of every `tick()`,
  and its deadline is an entry in `pending()`;
- with a deadline fixed when it is made. No beat, newer snapshot or helper restart moves it;
- run as soon as `helper_has_nonce()`, or no helper runs (between restarts, after a spawn error or a recycle), or the
  deadline passes. With no helper the start is safe: the next helper gets the nonce in its first packet and accepts
  no desktop before it.

**A start by the supervisor (`start_launch`):**
- It makes the launch, saves the runtime file, enters its state, shows the cover if this start has one, calls
  `sync_helper()` and sets `Launch.prism_due = clock() + START_SYNC_WAIT`. Prism starts when the continuation runs;
  `prism_due` is then `None`. `launch.started` is set again at that moment, so `EARLY_PRISM_FAILURE` and
  `COVER_PRISM_WAIT` still count from Prism's own start.
- While it waits, the launch is live (B) and counts as "still with Prism": `home_busy()` refuses a home move.
- A stop or the session's end that begins first, or a new launch that replaces this one (`retry` calls `begin`),
  drops the launch. Prism is never started for it, nothing is counted or restarted, and the runtime file is saved
  without it.
- If the gate accepts a game for this launch first (one started from Prism's own window in that moment), only the
  waiting Prism start is dropped. The launch goes on with that game.

**A game started from Prism's own window (`on_jvm_start`):**
- The gate decides and accepts as today: a launch of its own with a new nonce ("Started from Prism by hand"), or the
  supervisor's launch reused. Then it calls `sync_helper()`.
- The deadline is the earlier of `launch.authorized + START_SYNC_WAIT` and `asked + ASK_TIMEOUT - ASK_MARGIN`.
  `asked` is the monotonic time the loop read the wrapper's `jvm_start`; `ASK_MARGIN = 2.0` s. The wrapper's 10 s
  covers the gate's own checks too, so when they were slow the wait shrinks, and when they took past
  `asked + ASK_TIMEOUT - ASK_MARGIN` the answer goes at once. The gate sets `authorized` for a new and a reused launch
  alike, so a reused launch gets its own 3 s from the gate, however long its Prism start waited.
- **Due answers go first.** Continuations whose time has come run at the start of `tick()`, before any other work,
  and again at its end. `Loop.run` also runs them before it dispatches each ready event, and wakes for the earliest
  deadline through `pending()`.
- With `helper_has_nonce()`, or with no helper, it answers at once.
- Otherwise it defers the answer, the way a `save` answer comes later (`ask_save`, `save_op`). `on_jvm_start` takes a
  `done` callback; `Loop.handle` returns nothing for a deferred `jvm_start` and sets `peer.wrapper` and
  `peer.launch` at once. The answer is the one decided at the gate.
- A stop that begins during the wait runs the continuation at once: the launch is already accepted, and the stop
  handles it as a start in hand-off, as today.
- A wrapper whose connection ends during the wait cancels it: nothing is sent, and today's lost hand-off rule follows
  (`on_wrapper_gone`, `LOST_HANDOFF_WAIT`).
- `START_SYNC_WAIT` stays at most half the wrapper's socket timeout (`Supervisor.__init__` in `aresos-desktop-java`,
  `timeout=10.0`; past it the start is refused before Java runs). Name that number `ASK_TIMEOUT`; a test keeps
  `START_SYNC_WAIT <= ASK_TIMEOUT / 2` and `START_SYNC_WAIT + ASK_MARGIN < ASK_TIMEOUT`, as one already does for
  `WRAPPER_STOP_WAIT`.

### D. A helper that fails or goes silent is replaced, for ever

- **A new helper's start.** It has `HELPER_FIRST_ACK = 30.0` s from its spawn for its first counted ack, or it is
  recycled. Before it listens it does bounded work: the first-state wait (`FIRST_STATE_WAIT`, 5 s), the first
  catalogue scan (up to 3 s), the compositor (up to 5 s), systemd's scope listing (`SCOPE_TIMEOUT`, 5 s) and the home
  file's read. List every step before `listen()` with its bound in the report. A step without a bound gets one, or
  moves after `listen()` (the helper then serves while it finishes); no step before `listen()` may wait without a
  bound. A test keeps `HELPER_FIRST_ACK` at least 1.5 times the sum of those bounds, so a slow but working start is
  never recycled, and a recycled one is only a hung one.
- **Silence.** After the first counted ack, `helper_waiting` is the time of the first packet sent, or tried, since
  the running helper's last counted ack. Any counted ack clears it. At `helper_waiting + HELPER_SILENT`
  (`HELPER_SILENT = 10.0` s) the helper is recycled. This covers a helper that stops applying states and one that
  hangs later.
- **Read every ack before judging.** `on_helper_status` reads every packet waiting in the socket, in order, until a
  read would block, before it returns; today it reads one per wake (`Loop.on_helper_status`). So an ack queued behind
  a `windows` report is counted before `tick()` judges silence, and the supervisor's own stall never counts as the
  helper's.
- **A recycle** never waits:
  - one log line with the reason, never a nonce;
  - `Runner.end_helper(kill_at)` closes the status socket and sends SIGTERM. SIGKILL follows at `kill_at` from
    `tick()`, the way covers end (`end_later`, `kill_covers`). The loop reaps the process when it ends;
  - `HELPER_KILL_WAIT = 1.0` s, below `HELPER_RESTART`: SIGKILL is sent before the next helper starts, also while a
    cover is ending. A test keeps that order;
  - from that moment no helper runs: waiting starts go ahead (C), and the app windows are unknown, as after an exit.
- **A failure** is the running helper's exit, a spawn error (`OSError` from `start_helper`), or a recycle. Each is
  logged in one line and counted once; the later reap of a recycled helper is not a second one.
- **The pace.** After a failure the next start comes after `HELPER_RESTART` (2 s), with or without a launch. When
  five failures fall within 60 s (`HELPER_BUDGET`), the pace becomes `HELPER_SLOW_RESTART = 30.0` s. It returns to
  2 s, and the count to zero, once a helper has run `HELPER_HEALTHY = 60.0` s from its first ack. Otherwise the slow
  pace lasts the whole session. No failure ever ends the retries: today the fifth start in 60 s ends them until the
  next launch (`on_helper_exit`), and a spawn error is only logged.
- **With a running world**, today's `helper` recovery window opens when the pace turns slow, under today's conditions
  (a tracked JVM, no latch, no hold), and readiness is taken back as today. It closes by itself when a later helper
  is back and the hub reports ready (`ready()` does that already). With no world there is no window.
- **The window's text changes** (`message`), because `restart` no longer starts a helper: "The AresOS app helper
  keeps failing, so apps cannot open from the hub and AresOS cannot see whether the hub is ready. Minecraft keeps
  running. AresOS tries the helper again every 30 seconds, and this window closes by itself when it is back."

### E. The view token (23c's part)

Follow `LAPTOP-HOME.md` section 5. The token is:
- made once per session, with the instance, by the session's first supervisor (`start()`, when the runtime file has no
  instance), as `secrets.token_urlsafe(32)`; never new for a game start, a retry or a helper restart;
- kept as `view_token` in the supervisor's runtime file, written atomically with mode 0600 before any process gets
  it. That first write changes only `instance` and `view_token`: every other field stays as it was read, so a
  running game can still be adopted after it;
- read back by a restarted supervisor, and replaced only when missing or malformed, with the same instance. A new
  supervisor's helper is always new, so no helper keeps an old token. The game is never restarted for this;
- given to every helper as `ARESOS_VIEW_TOKEN`, never to Prism or the game. Today neither the supervisor's
  `PRIVATE_ENVIRONMENT` nor the wrapper's `DROPPED` lists it. The supervisor reads the token only from its runtime
  file, never from its own environment, and both lists get the variable: an inherited value reaches no child of
  the supervisor, and none reaches Java, whatever Prism inherited;
- absent from `aresos-desktop status` and the supervisor's log, as a nonce is.

**CI and the bench:**
- `os/ci/overlay/checks.py`, `desktop_session`:
  - assert that the helper has no `ARESOS_LAUNCH_NONCE` (today it asserts the opposite; this one line is step 2a's);
  - assert that the helper's `ARESOS_VIEW_TOKEN` equals the runtime file's `view_token`, and that its
    `ARESOS_SHELL_HOME_FILE` is the account's `~/.local/state/aresos/home.json`. Compare only; never show a value;
  - assert that no Prism process has `ARESOS_VIEW_TOKEN`, and that the runtime file's mode is 0600;
  - the runtime-field export drops `view_token` as well as `nonce` (the first half of that note's PLAN-GAP);
  - failure messages show PIDs and command lines only, never a process's `env` (today `assert ..., ours` and
    `assert ..., helper` print whole environments).
- `checks.py`, `desktop_jvm`: assert that the JVM has no `ARESOS_VIEW_TOKEN`.
- **Raw text in `checks.py`.** One function checks every raw excerpt before it is exported or put in an assertion
  message: `supervisor_log`, `prism_log`, `wrapper_output`, the wrapper's `communicate()` output and each `status`
  result. Text that holds the runtime file's `nonce` or `view_token` fails the check, with a message that names only
  the excerpt.
- `os/ci/bench/agent.py`: today `start_desktop` makes a token and puts it in the keeper's environment; now it makes
  and passes none. `probe_helper` and the log guard (`journal_output`) read `view_token`, and `nonce`, from the
  supervisor's `desktop-runtime.json`. The file `aresos-bench-view-token` goes. Update `os/tests/test_bench_agent.py`.

Starting the laptop home or the native home with the token is 3a's. So is the laptop home's half of the token's
rotation (a supervisor with a new token restarts it); that part of LAPTOP-HOME's PLAN-GAP stays open.

### F. The home on disk

- **The path.** The supervisor passes `ARESOS_SHELL_HOME_FILE`: `home.json` in its state folder (`Paths.state_dir`,
  `~/.local/state/aresos`). Without it the home stays in memory only, as today; a value that is not absolute counts
  as none and is logged once. Reason: `hub-try` and `mod/dev/run-hub.sh` run a helper in the owner's account with his
  real `HOME`, and a path derived from it would overwrite his real home with a test's. The variable joins the
  helper's `PRIVATE_ENVIRONMENT`, so apps never inherit it.
- **The file:**

  ```json
  {"schema": 1, "view_revision": 18, "palette": {"a": "#e9ecec"},
   "apps": [{"id": "notepad", "short": "notepad", "group": "system_tools", "slot": 2, "cells": "(144 characters)"}]}
  ```

  `view_revision` is an integer from 0 to below 2^53. `palette` and `apps` pass every check of `publish_home`
  (`Home.receive`, `home_app`): the same keys and colours, at most 200 rows, 144 cells, unique IDs. Unknown top-level
  keys are ignored (package 11 adds its own). A file over 512 KiB is invalid.
- **The revision.** The helper owns the view revision, and each accepted complete publish adds one. `get_home` and
  `home_changed` carry it as a decimal string in `revision`. The publisher's own `revision` starts again with every
  game; it only assembles the parts of one publish (`Home.receive`) and is neither kept nor shown. A deferred
  catalogue filter sends `home_changed` again with the same revision, as today.
- **Memory first.** A complete publish that passes the checks is the home at once: the next view revision,
  `home_changed` and the reply `ok`, as today. The wire gets no new refusal. The reply never waits for the disk: a
  part left unanswered for 5 s ends the mod's connection (`sendHomePart`, `replyTimeout`), and the mod publishes
  its home again after every hello (`queueHome`), so the file is only the copy for a start with no game.
- **The file follows, off the loop,** as discovery, icons and launch checks already run on threads. The loop turns
  the new document into bytes, with the rows as the mod sent them, and hands them to one writer thread. The thread
  holds one waiting document; a newer one replaces it.
  - One write: a temporary file in the same folder with mode 0600, flush and `fsync`, `os.replace`, then `fsync` of
    the folder.
  - **`os.replace` is the commit point.** A failure before it removes the temporary file and leaves the old
    `home.json`. A failure after it (the folder's `fsync`) is logged, and the write counts as done.
  - A failed write is tried again after 5 s, then 10, 20, 40 and at most 60 s, always with the newest document. That
    delay governs every attempt: a newer document does not shorten it. A success ends it.
  - The log gets one line when writes start to fail (error class and errno only) and one when they work again.
  - Nothing on the loop waits for the thread. At a clean stop the helper waits at most 2 s for a write in flight.
  - Keep reading, checking and writing in one small class that tests call without a thread.
- **Loading.** At start the helper loads the file, so `get_home` answers with no game running. The loaded home is
  checked and filtered against the catalogue like a publish, including the wait for a complete catalogue
  (`home_awaits_catalogue`).
  - A missing file means no home, quietly.
  - An unreadable or invalid file means no home. The helper renames it to `home.json.broken` in the same folder (one
    copy; a newer one replaces it), logs that once with the reason class and never the content, and carries on. The
    next accepted publish writes a new `home.json` with view revision 1.
- The file belongs to the account, not to a session: it carries no instance. Helper-made pins are package 11's, and
  the laptop home's own copy of the home leaves in 3a.

### G. Output names

- Today the helper binds every `wl_output` at version 1 (`ForeignToplevels.bind_output`) and reads no names. Bind at
  the offered version, but at most 4. At version 4 read each output's `name` event and keep it for that output
  object; below 4 read no names. Ignore the other output events. Make, model and serial are package 3I's.
- When the compositor removes the output's global, drop its name where `Windows.output_gone` runs. The object itself
  stays known, as today; never send `release`. Nothing goes on the wire yet: `screens` (3a) is the first user.
- **To verify** (HOME-OUTSIDE): that labwc 0.9.6 offers `wl_output` version 4. Check it in the headless labwc rig and
  report it. If it offers less, read no names and report what it offered.

### Docs (step 3)

- The header docstrings of `aresos-shell` and `aresos-desktop`: the two-way status socket, the state packet and its
  limits, the beat and what an ack means, the helper's two modes, `not_ready`, the home file and the view revision.
- `mod/src/test/resources/shell-1.2/`: add `desktop-hello-not-ready-request.json` and
  `desktop-hello-not-ready-reply.json`, with their lines in its `README.md`. The example tests on both sides read
  them.
- The three notes: the lines below, and what HOME-OUTSIDE's two "To verify" points found.

## Where this brief differs from the notes

One line each; step 3 updates the note. Those without a note's name are in HOME-OUTSIDE section 5.
- "Every helper gets what the running world needs, before it serves anyone": with no state after 5 s a helper serves
  views anyway, and refuses desktops with `not_ready`.
- "A new launch's nonce is in the helper before the game can use it": the wait ends after 3 s (C).
- "Each packet is acknowledged ... sends again each second until then": the state is sent every second for as long
  as the helper runs; an ack means applied and serving; a new helper has 30 s for its first ack, and after that 10 s
  without one replaces it.
- "Until a nonce arrives, a desktop hello is refused", with its "To verify": the refusal is `not_ready`, which the
  mod retries at its normal pace. Before, the mod retried every refusal, but only after 30 s.
- "Its life is the supervisor's": the managed helper also exits when its status socket closes.
- "Its restarts never stop for good": spawn errors and silent helpers count, the slow pace ends after a healthy
  minute, and the `helper` window's text no longer names `restart` (D).
- "The home on disk": the supervisor passes the path, the helper owns the view revision, the file is written after
  the reply and tried again by the helper, and a bad file becomes `home.json.broken`.
- "Other interfaces", `publish_home` ("The wire is unchanged"): `revision` in `get_home` and `home_changed` is now
  the helper's count.
- "Other interfaces", supervisor to helper: nonce, flag and world state travel in one `state` packet.
- LAPTOP-HOME 5, "The token's contract": the laptop home's half (started with the token, restarted on a new one) is
  3a's, and the PLAN-GAP stays open for that half.
- LAPTOP-HOME 5, "The token lasts the whole session": a game start no longer restarts the helper.
- TEST-BENCH 3, "Cannot test": the helper has the supervisor's token now; only the laptop home's start waits for 3a.

## Steps

Each step is one fresh run. It commits, pushes and keeps `reviews/361-session-helper/PROGRESS.md` current: what is
done, what is left in order, and what the code doesn't show. The last step deletes that file and writes `REPORT.md`.
Each step leaves a desktop where apps open from the world; its last line says why.

1. **The helper:** A's helper part, B's helper part, F and G, with their unit tests.
   *Apps still open:* the supervisor still passes a nonce, so the helper runs standalone and the session is
   unchanged. No `ARESOS_SHELL_HOME_FILE` is passed yet, so no file is written.
2a. **One helper, kept in sync and replaced:** A's supervisor part, B's supervisor part, D, the one `checks.py`
   line E names, and E's credential guards: `ARESOS_VIEW_TOKEN` in the supervisor's `PRIVATE_ENVIRONMENT` and the
   wrapper's `DROPPED`, failure messages without environments, and the raw-text check in `checks.py`. Until 2b
   makes the runtime token, the supervisor hands a token it inherited (the bench's) to the helper only, explicitly,
   so the bench's probe keeps working and the token reaches no other child. The stand-in helpers under the real supervisor learn to ack the packet: `FAKE_HELPER` in
   `test_aresos_desktop.py`, `HELPER` in `test_aresos_guardian_loop.py`, and `FakeRunner`, which acks at once unless
   a test says otherwise. `linux-aresos` reads this brief before this step starts.
   *Apps still open:* the nonce reaches the helper by packet when a launch is made, seconds before the game can say
   hello. The step that removes launch-driven starts also removes today's restart cutoff, so no failure leaves the
   session without a helper.
2b. **The start waits, and the token:** C, and the rest of E: the runtime token replaces the inherited one, with
   its CI and bench changes.
   *Apps still open:* this step only adds a wait of at most 3 s and a variable the game never sees.
3. **Together:** the mod's `not_ready` handling, the headless check, the hosted runs, the docs and the report.
   *Until this step* the mod retries a `not_ready` after 30 s. It meets one only after C's fallback or the 5 s
   first-state cutoff.

## Tests and proof

**Unit, in `os/tests`.** Extend the closest modules: `test_aresos_shell.py` and its `_protocol`, `_views`, `_home`,
`_windows` and `_search` siblings; `test_aresos_desktop.py` and `test_aresos_guardian.py` (their `FakeRunner`);
`test_bench_agent.py`. Run only the modules you touch, one at a time. Every rule in A to G gets a test in the step
that builds it. A test of a rule this brief replaces (a helper per launch, the restart cutoff, the nonce in the
helper's environment, the `helper` window's text) is rewritten and named in the report; no other test is weakened.
Cases that are easy to miss:
- **Step 1:**
  - a malformed packet's content is not in the log; no ack before the `Server` listens; the first-state cutoff is
    not moved by packets; a `windows` request survives the wait;
  - a new nonce, and `launch: null`, close the old desktop before the ack, and keep a view, the home, the windows
    and the journal; standalone starts unchanged;
  - the writer: a publish answered `ok` while the write is held; a failure before `os.replace` leaves the old file;
    a newer home does not shorten the retry pace; a folder `fsync` failure counts as written;
  - an output's hotplug in a fake registry: added, then removed, its name gone.
- **Step 2a:**
  - `automatic` survives a supervisor restart and gives `keep_foreground`; every snapshot the supervisor can build
    passes the helper's own packet check;
  - `helper_has_nonce()` is false after `launch: null` with a lost ack and the launch reused, and for an ack from an
    older helper's socket or seq;
  - a new helper that never acks is recycled 30 s after its spawn, and not before; one that stops after its first
    ack is recycled 10 s after the first unanswered packet; an ack that waited through a long gap between two
    `tick()` calls prevents it, also when a `windows` report sits in the socket ahead of it;
  - an inherited token reaches the helper and no other child;
  - a recycle calls no wait, and SIGKILL goes out before the next start, also while a cover is ending;
  - a spawn error and a recycle count once each; retries go on with no launch.
- **Step 2b:**
  - nothing moves a continuation's deadline; it runs once; a reused launch's counts from the gate;
  - gate checks made slow (7 s of the wrapper's 10): the answer goes by `asked + 8 s`; checks slower than 8 s: it goes
    at once; a due answer runs before a queued event's handler;
  - a Prism start dropped by a stop, by a replacement, and by the gate accepting a game first; `home_busy()` during
    the wait; a stop during a deferred gate answer; a wrapper that leaves during it;
  - the token's first write keeps the other runtime fields.

**The real supervisor paths, in isolation.** `os/tests/test_aresos_guardian_loop.py` runs the real supervisor loop
and the real wrapper with a stand-in game. Its stand-in helper records each state packet and acks it, unless a
control file tells it to drop the next ack, to stop acking, or to exit before acking. Shorten the supervisor's
numbers through the harness's `numbers`.
- **Step 2a, adopting a running game:** replace the supervisor under a running stand-in game. The new stand-in
  helper's first packet carries the same nonce, and the runtime file still has it. The same after the helper dies
  mid-launch.
- **Step 2a, a helper that stops acking,** also one that ignores SIGTERM: it is replaced, the next helper's first
  packet carries the nonce, and a `status` request is answered within a second throughout.
- **Step 2b, the JVM gate:** start the real wrapper from outside, as Prism's own window would (as `checks.py`,
  `desktop_jvm`, does). The wrapper's answer comes after the stand-in's ack. With a stand-in that does not ack, it
  comes about 3 s later and the game starts.
- **Step 2b, a lost ack:** the next beat's ack releases the start.

**The real helper, headless** (step 3). A new explicit check, `os/tests/check_aresos_shell_session.py`, in the style
of `check_aresos_shell_headless.py`: its own headless labwc, runtime, HOME and session bus, never imported by test
discovery. The real helper runs in managed mode under a stand-in supervisor end (the socket pair) and a stand-in mod
client:
- no ack before the socket accepts a connection; then a view and the desktop accepted; a desktop hello before any
  nonce gets `not_ready`; a new nonce closes the old desktop and keeps the view;
- with the home file's folder made read-only, a publish is still answered `ok` and beats are still acked;
- kill the helper and start a new one with the same state: the stand-in mod's next hello is accepted, and its
  `open_app` opens the check's own app;
- a restart after a crash waits below the app in front: with the check's app in front, send a new nonce with
  `keep_foreground: true`, then open a stand-in desktop window (`foot --app-id aresos-desktop`). Assert that it took
  the focus and gave it back to the app;
- SIGUSR1 to the new helper (Super's route, without 23c's key binding): the desktop gets `shell_search`;
- G's "To verify": which `wl_output` version this labwc offers.

**The mod** (step 3). Today every refused hello becomes `INCOMPATIBLE`, and the next try waits at least 30 s
(`ShellClient.run`). A hello refused with `not_ready` counts as an unavailable helper instead: state `UNAVAILABLE`
and the normal backoff (0.5 s, doubling to 10 s). In `ShellClientTest`, the real `ShellClient` runs against
`FakeHelper`: the first hello gets the reply in `desktop-hello-not-ready-reply.json`, the second is accepted. The
client is `UNAVAILABLE` in between, and its second hello comes inside the normal backoff. `ShellClient.open` fails
at once while disconnected, so the test asks for an `open` after the second hello, and it completes. The helper's own example test shows that the real helper sends exactly that reply. Then
`mod/dev/build.sh` and `mod/dev/client-test.sh --session`, two full passes, both green. The client suite and the
mod's unit tests show the hotbar, gates, `/name`, the mod's search and its `shell_search` handling still work;
neither reaches a real helper.

**Hosted** (step 3), once each:
- `gh workflow run "OS image" --ref pkg/361-session-helper -f check_build=build`: its VM pass runs `checks.py`, with
  E's assertions and a real JVM through the gate;
- the same with `-f check_build=bench` and the existing health script: the helper starts without a nonce, the probe
  uses the runtime file's token, health holds before and after the reboot. That VM has no world and stays in `SETUP`.

**Left unverified, for the owner's laptop or a VM pass.** List each in the report: under a running real world,
killing the helper, stopping it with SIGSTOP, replacing the supervisor, and starting the game from Prism's own
window, each followed by the real mod's next hello and a hotbar click that opens an app; a restart after a crash
waiting below the app in front with the real game's window. Mark any other check the rigs cannot run the same way.

## Known limits

Low harm under the bar. Copy them into the report, each with its reason:
- **The 3 s fallback.** A helper that has not acked within 3 s lets the game start before it has the nonce. The game's
  first hello then gets no answer or `not_ready`, both retried fast, or `not_authorized` from a helper that still
  holds an older nonce, retried after 30 s. A silent helper is recycled 10 s after its first unanswered packet, and
  its replacement has the nonce a few seconds later. Minecraft usually needs longer to reach its first hello.
- **The session's first start** can wait up to 3 s for the helper's own start (its first catalogue scan). The
  supervisor's input checks run meanwhile.
- **A wrapper whose connection ends during the deferred answer** (Prism's Kill button, a wrapper that dies; at most
  3 s, normally milliseconds) follows today's lost hand-off rule and can end in recovery, though Java never ran.
- **A helper that needs over 30 s to start** is recycled and tried again. Every step before `listen()` is bounded
  (D), so only a hang does that, for example a state folder that hangs (which stops the start at `shell.log` today
  too).
- **One handler that blocks the loop** longer than `ASK_MARGIN`, for example two gate checks back to back, each near
  its own limit, can still make a waiting wrapper time out, as it can today.
- **A helper the system freezes for 10 s** (memory pressure) is recycled though it would have come back. Its
  replacement reads the journal and the home file again; no app is restarted.
- **A helper that SIGKILL cannot end** (stuck in the kernel) keeps the socket, so each new helper refuses to start
  (`prepare_socket`), as today. The retries go on at the slow pace.
- **The file can lag the home** by one write, or for as long as the disk fails. A helper that starts with no game
  then serves the last saved home until the mod publishes again. So a view revision can repeat after a helper
  restart, or start again at 1 after a broken `home.json`. A view reads the whole home again after every hello, and
  a cursor dies with the helper that made it, so no two homes mix.
- **Keep-foreground after the 5 s first-state cutoff** applies only from the packet on: a desktop window that took
  the focus before it is not handed back.

## Rules for this package

- `AGENTS.md` in full. The owner's real session runs on this laptop. Never touch it, its Prism instance,
  `~/.local/state/aresos`, the running `aresos-desktop` or `aresos-shell`, `~/AresOS-try` or `hub-try`'s live run.
  Never use `WAYLAND_DISPLAY=wayland-0` or `DISPLAY=:0`. Tests use temporary folders for every state, runtime and
  config path. No test or check sets `ARESOS_SHELL_HOME_FILE` outside a temporary folder.
- Only named `os/tests` modules, never the whole suite, and never `test_owner_update.py`.
- If the mod changes: build and test only with `mod/dev/build.sh` and `mod/dev/client-test.sh --session`. Before each,
  wait until no other Gradle build runs and 6 GB is free. On exit 75, wait about five minutes and retry, at most six
  times. Afterwards restore only the screenshots the suite overwrote in other packages' `reviews/` folders.
- No `rc.xml` change. Package 1 needs none.
- Write `reviews/361-session-helper/REPORT.md`: what changed; the state-reset list (A); the tests rewritten to a new
  rule; the world-state mapping as built (B); the bounds (B, C, D); the two verifications; test results; the checks
  left for the laptop; Known limits. Mark a call this brief does not settle `JUDGMENT-CALL`.
- Commit with the trailer `Codex-Model: gpt-6.2-sol xhigh`, push, and open a PR into `main` from step 1 on, as a
  draft until step 3. Never merge, never push to `main`, never `--no-verify`.

## The bar for review

Decision 24 (`docs/design/CONTROL.md`, "The bar"): fix real harm. Low-harm edge cases go under Known limits with the
reason.
