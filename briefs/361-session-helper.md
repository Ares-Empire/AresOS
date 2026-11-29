# 361: the helper for the session (HOME-OUTSIDE package 1)

Board brief 361, for board item T591: R30's first item, the home without Minecraft done properly. The design is
`docs/design/HOME-OUTSIDE.md`:
- section 5, "Changes to the helper that are not on the wire";
- section 5, "Other interfaces": the two status-socket rows;
- section 10: package 1's row and its "What must still work" row.

The view token's rules are in `docs/design/LAPTOP-HOME.md` section 5 ("The view token"). Where this brief and a note
disagree, the brief wins. Say so in the report.

**Leads.** The supervisor (`aresos-desktop`) belongs to `linux-aresos`, and this package is its 23c plan's first part.
The helper (`aresos-shell`) belongs to `linux-hub`, who wrote this brief. `linux-aresos` reads the brief before
step 2 (the supervisor) starts. **Timing:** R30. Nothing merges into `os/` or `mod/` before R29 is cut, and nothing
merges without `linux-aresos`'s read of the `os/` diff.

**Builder:** Codex `gpt-6.2-sol` `xhigh`, one fresh run per step. The work is rules, a small protocol and tests on a
well-mapped code base. If a step needs two fix rounds on the same race, the lead switches it to a stronger model.
**Review:** a fresh read-only Codex context after the last step.
**This brief's review:** one Codex review before the build, `reviews/361-session-helper/BRIEF-REVIEW-1.md`.

**Branch `pkg/361-session-helper`, worktree `~/AresOS-361-session-helper`,** from `main` at `ebc117e8`.

## What the owner gets

Nothing he can see. Opening apps from the world keeps working when the helper or the game restarts, and the helper
knows his home with no game running. The home without Minecraft builds on both: package 3a's program and package 6's
search talk to this helper while no world runs.

## Today, from the code

Check each point before relying on it.
- **When the helper starts.** The supervisor starts it per launch, with that launch's nonce in its environment
  (`os/config/usr/libexec/aresos-desktop`, `ensure_helper` and the runner's `start_helper`). A new launch restarts it
  (`ensure_helper(restart=True)`). With no launch there is no helper. The helper refuses to start without
  `ARESOS_LAUNCH_NONCE` (`os/config/usr/libexec/aresos-shell`, `main`).
- **Restarts.** After `HELPER_BUDGET` (five starts in 60 s) the helper is not restarted until the next launch
  (`on_helper_exit`). A running world then gets the `helper` recovery window.
- **The status socket** is a `SOCK_SEQPACKET` pair. The helper sends one JSON object per packet (`StatusPipe`). The
  supervisor sends only `windows <request>`, which the helper reads 64 bytes at a time (the server loop's
  `os.read(key.fd, 64)`).
- **The keep-foreground flag** goes in the environment (`ARESOS_SHELL_KEEP_FOREGROUND`), worked out in `ensure_helper`.
- **The view token.** The helper accepts `ARESOS_VIEW_TOKEN`, but no supervisor makes or passes one
  (`LAPTOP-HOME.md` section 5, PLAN-GAP; `docs/design/TEST-BENCH.md:135`).
- **The home** lives only in the helper's memory. `get_home` has nothing until the mod publishes again.
- **Outputs.** The helper binds every `wl_output` to place windows (the window tracker in `aresos-shell`), but it
  reads no output names.
- **A refused hello in the mod.** `not_authorized` reads as "app helper incompatible", which may put the client in
  its slow retry of 30 s or more (`mod/src/main/java/dev/aresos/shell/ShellClient.java`, `reason` and the retry loop
  near `INCOMPATIBLE`). Check which state a refused hello really leads to.

## What to build

### A. The helper starts once per supervisor

- The supervisor starts the helper as soon as it has its instance and view token (E), whether or not a launch
  exists. It passes `ARESOS_DESKTOP_INSTANCE`, `ARESOS_VIEW_TOKEN` and the status FD, and no nonce. The helper still
  dies with the supervisor (parent-death signal), and the next supervisor starts a new one.
- **A new launch no longer restarts the helper.** Its nonce arrives by packet (B). Every caller of
  `ensure_helper(restart=…)` and `stop_helper` goes away or keeps a stated reason (in the report).
- **The helper starts without a nonce.** `ARESOS_LAUNCH_NONCE` in its environment stays an accepted start, the way rigs
  and tests start a helper alone. Check who uses it: `hub-try`, `mod/dev/run-hub.sh`, the test bench and `os/tests`.
  The supervisor never sets it.
- **State that came free with a fresh helper.** A helper used to live for one launch; now it outlives launches. List
  every piece of state that relied on that, then reset or keep each piece on a new nonce, with the reason in the
  report. Examples: the desktop connection and its focus and covering state, the one-shot keep-foreground, the
  desktop window's identity, the first-hello logic. When a new nonce arrives, a desktop connection authenticated with
  the old one is closed, because it belongs to a launch that has ended. Views stay connected. Launches already
  tracked in the journal stay tracked.

### B. Packets from the supervisor, acknowledged

- **Form.** Each packet is one JSON object on the existing socket, carrying a `seq` that increases within one
  supervisor. The state packet is the full state:
  `{"seq": 4, "op": "state", "launch": {"nonce": "...", "keep_foreground": true}, "world": "starting"}`, with
  `"launch": null` when no launch is alive or starting. Move `windows <request>` into the same form unless that grows
  the change for no gain; say which. Raise the helper's read size to fit the largest packet with room to spare. A
  malformed packet is logged and dropped, never with the nonce in the log.
- **Acknowledged.** The helper applies a packet, then answers `{"event": "ack", "seq": n}` on its status lines. The
  supervisor sends again each second until the ack comes. Only the newest state counts: a newer state replaces an
  older one not yet acknowledged.
- **When.** The full state is the first packet to every helper the supervisor starts:
  - the session's first;
  - one restarted after a failure;
  - one a new supervisor starts after it adopted a running game.

  It is sent again on each change: a launch starts or ends, its keep-foreground flag changes, the world's state
  changes.
- **The helper serves no one before its first packet.** When started with a status FD, it waits for the first
  packet before it accepts connections, so the running mod's next hello finds the nonce already there. The wait has a
  bound: after a few seconds without a packet it serves anyway, and refuses desktop hellos until a nonce arrives.
  Views can connect from the start.
- **A desktop hello before any nonce is refused.** The mod must then retry at its normal pace, not the 30-second
  slow retry. Use a refusal code the mod already retries at its normal pace, or change the mod; pick the smaller
  change that keeps both sides plain. Test it.
- **The keep-foreground flag** is worked out by today's rule at each send: an automatic restart with no cover waits
  below the app in front (`ensure_helper`). The helper applies it as today's environment flag did: once, when the new
  desktop window takes the focus.
- **The world's state:** `starting`, `awake` or `off`, the values of `screens` in HOME-OUTSIDE 1.3 (`asleep` comes with
  package 9). `off` is every state with no game. Write in the report which supervisor state maps to which value. In
  this package the helper only keeps the value; `screens` (package 3a) is its first reader.
- The nonce never appears in a log, a report or a test's output.

### C. The nonce reaches the helper before the game can use it

- **A start by the supervisor:** the state packet with the new nonce is acknowledged before Prism starts.
- **A game started from Prism's own window:** the supervisor makes the nonce at the JVM gate (`aresos-desktop`, the
  branch commented "Started from Prism by hand"). It sends the state packet, and answers the wrapper only after the
  helper's ack for it, as a deferred reply in the way a `save` reply comes later today. With no helper running, it
  answers at once, and the helper gets the nonce in its first packet.
- **Bounded waits.** A hung helper must not hold a game start forever. Wait at most a bound that stays well inside
  the wrapper's own timeout (check that timeout and name it), then go on and log it. The first packet to the next
  helper still carries the nonce.

### D. Restarts that never stop

- After five failures within a minute the helper is tried every 30 seconds, for the rest of the session
  (`HELPER_BUDGET`, `on_helper_exit`). With a running world, today's `helper` recovery window stays as it is. With no
  world: no window, only the retries and their log lines.
- Each restart gets the full state as its first packet (B).

### E. The view token (23c's part)

Follow `LAPTOP-HOME.md` section 5:
- made once per session, together with the instance, by the session's first supervisor;
- kept as `view_token` in the supervisor's runtime file under `XDG_RUNTIME_DIR`, written atomically, mode 0600;
- read back by a restarted supervisor;
- replaced only when missing or invalid. Then the supervisor restarts the helper, and never the game;
- never new for a game start, a retry or a helper restart;
- given to every helper, never to the game, and listed in `PRIVATE_ENVIRONMENT` on both sides.

Redact `view_token` in the runtime-field export of `os/ci/overlay/checks.py` (that note's PLAN-GAP). Starting the
laptop home, or the native home, is not in this package: that is 3a.

### F. The home on disk

- After each complete `publish_home` the helper accepts, it writes the document to `home.json` in the supervisor's
  state folder (`aresos-desktop`, `state_dir`). The write is whole or not at all (temporary file, flush and sync,
  `os.replace`), readable by him only. The supervisor passes the path, or the helper derives it the way the supervisor
  does; say which.
- At start the helper loads it, so `get_home` answers with no game running. An unreadable or invalid file means no
  home: the helper keeps the file aside, logs it once and carries on.
- Revisions never go backwards for a view: keep the revision in the file and continue from it.
- The size and content checks of `publish_home` apply to the file too.
- Nothing else changes here. Helper-made pins are package 11's. The laptop home's own copy of the home leaves in 3a.

### G. Output names

- Bind `wl_output` at the highest version up to 4 that labwc offers, and read each output's `name`. Keep the name for
  each output object. Make, model and serial are package 3I's.
- Not on the wire yet: `screens` (3a) is the first user.
- **To verify** (HOME-OUTSIDE): that labwc 0.9.6 offers `wl_output` version 4. Check it in the headless labwc rig and
  report it. If it offers less, read no names, and report what the rig offered.

### Docs

- The header docstrings of `aresos-shell` and `aresos-desktop`: the status socket now runs both ways, plus the
  packets, the ack, the helper's start and `home.json`.
- `HOME-OUTSIDE.md` section 5: record what the two "To verify" points found.
- `LAPTOP-HOME.md` section 5 and `TEST-BENCH.md:135`: the token's PLAN-GAP is done.

## Steps

Each step is one fresh run. It commits, pushes and keeps `reviews/361-session-helper/PROGRESS.md` current: what is
done, what is left in order, and what the code doesn't show. The last step deletes that file and writes `REPORT.md`.

1. **The helper:** A's helper part, B's helper part (the reader, the ack, the first-packet wait, the refusal before a
   nonce), F and G, with their tests.
2. **The supervisor:** A's supervisor part, B's supervisor part (seq, resend, newest wins), C, D and E, with their
   tests. `linux-aresos` reads this brief before this step starts.
3. **Together:** the mod's hello retry (B), the checks below, the docs and the report.

## Tests

- **Unit, in `os/tests`:** the packets and the ack, resend and newest-wins; refusal before a nonce; a new nonce
  closes the old desktop connection and keeps views; a deferred JVM-gate answer with its bound; restarts every 30 s
  after the budget; the token's life (first supervisor, restarted supervisor, invalid token); `home.json` (whole
  write, mode, load, broken file, revision continuity); output names from a fake registry. Extend the closest
  existing modules (`test_aresos_desktop.py` and the matching `test_aresos_shell*.py`). Run only the modules you
  touch, one at a time.
- **What must still work** (HOME-OUTSIDE section 10, row 1). Under a running world:
  - kill the helper;
  - replace the supervisor;
  - start the game from Prism's own window.

  Each time, the mod's next hello is accepted and a hotbar click opens an app. A restart after a crash still waits
  below the app in front. Prove as much as the existing rigs allow:
  - a headless run with the real helper process, killed and restarted, under a fake supervisor and a fake mod
    client, in the style of `os/tests/check_aresos_shell_*.py`;
  - the hosted test bench, if its pass covers a session with a world.

  List in the report each check that is left for the owner's laptop or a VM pass.
- **The mod**, if B changes it: `mod/dev/build.sh` and `mod/dev/client-test.sh --session`, two full passes, both green.

## Rules for this package

- `AGENTS.md` in full. The owner's real session runs on this laptop. Never touch it, its Prism instance,
  `~/.local/state/aresos`, the running `aresos-desktop` or `aresos-shell`, `~/AresOS-try` or `hub-try`'s live run.
  Never use `WAYLAND_DISPLAY=wayland-0` or `DISPLAY=:0`. Tests use temporary folders for every state, runtime and
  config path.
- Only named `os/tests` modules, never the whole suite, and never `test_owner_update.py`.
- If the mod changes: build and test only with `mod/dev/build.sh` and `mod/dev/client-test.sh --session`. Before each,
  wait until no other Gradle build runs and 6 GB is free. On exit 75, wait about five minutes and retry, at most six
  times. Afterwards restore only the screenshots the suite overwrote in other packages' `reviews/` folders.
- No `rc.xml` change. Package 1 needs none.
- Write `reviews/361-session-helper/REPORT.md`: what changed, the state-reset list (A), the world-state mapping (B),
  the bounds (B, C), the two verifications, test results, checks left for the laptop, Known limits. Mark a call this
  brief does not settle `JUDGMENT-CALL`.
- Commit with the trailer `Codex-Model: gpt-6.2-sol xhigh`, push, and open a PR into `main` from step 1 on, as a
  draft until step 3. Never merge, never push to `main`, never `--no-verify`.

## The bar for review

Decision 24 (`docs/design/CONTROL.md`, "The bar"): fix real harm. Low-harm edge cases go under Known limits with the
reason.
