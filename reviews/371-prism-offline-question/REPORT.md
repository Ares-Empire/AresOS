# 371: the home starts without Prism's offline question

Builder: an Opus agent, 2026-12-02. Line numbers are of this branch at `bf56d4b5`.

## Done

- **`os/config/usr/libexec/aresos-prism-start`** (new, `/bin/sh`, 0755). It asks NetworkManager about four times a second,
  for at most 10 s, then `exec`s the command: unchanged with the internet, with `--offline <name>` without it and with a
  saved name, unchanged without either.
  - One child holds the whole wait (`timeout -s KILL 10`, which makes a process group of its own). So a hanging `nmcli`
    cannot outlive the limit, and nothing is left behind.
  - SIGTERM ends that group and then the script by the same signal, so the supervisor sees -15, as from Prism.
  - It asks with `LC_ALL=C`, because nmcli translates its answers.
  - It measures no time (dropped after the review): the journal's own times show the wait, and a failed sum would have
    ended the script before the `exec`.
- **`os/config/usr/libexec/aresos-desktop`:**
  - `prism_command` (:1117) puts the script in front of Prism for a start with a world. A setup start is unchanged.
  - `offline_name` (:1128) reads `LastOfflinePlayerName` from Prism's settings file with `parse_ini`, at each start.
  - The name goes only into `ARESOS_PRISM_OFFLINE_NAME` (`start_launch`, :2117). The variable is also in
    `PRIVATE_ENVIRONMENT`, so one inherited from the session never counts. systemd-run 259 makes the scope's description
    from the command line (`src/run/run.c`:3097-3124), so an argument would have reached the journal.
  - `on_prism_output` (:2438) logs the script's one line. The brief assumed Prism's output is in the supervisor's log. It
    is not: only its last 8 KB are kept, for a failure's message.
  - No new state, timer or record.
- **`os/ci/overlay/guardian.py`:** `is_prism` (:140) also matches the script (check 2 below).
- **`os/ci/image-checks.sh`:** the script is a regular file of root's, 0755, and `sh -n` passes. Its absolute commands are
  in the startup-command check, so `nmcli` and `timeout` must exist in the image.
- The brief follows the lead's changes. The bound-file row for `aresos-desktop` is current.

## Check before building

**1. A stop, `retry` and logout during the wait.** Today's supervisor never ends a Prism that has not handed the game
over. As first built, the script was treated the same way; since the fix check the supervisor ends a start that waits.
- **`stop`:** ends the wait since the fix check (below): SIGTERM to the script, the launch is forgotten, the answer is
  "Nothing to stop" and nothing starts. Once the script has said its line it is a loading Prism, as today: the same answer,
  and the game then starts (an older defect, left for package 7).
- **`restart`:** "already starting", no second start (`start_again`). **`retry`:** ends the wait and starts anew, so there
  are never two waits side by side.
- **`logout` and shutdown:** end the wait too, and no game is admitted any more. If the supervisor itself dies during the
  wait, the script's line has no reader: SIGPIPE, or the failed write where that signal is ignored, ends it before the
  `exec`. systemd-run leaves SIGPIPE alone (read in its source).

**2. Who recognises Prism by its process.**
- `os/ci/overlay/guardian.py` (was :253-255): during the wait it saw `/usr/bin/bash` and `/bin/sh
  /usr/libexec/aresos-prism-start …`, which matched nothing. It looks once, so Prism's window would have opened after the
  rig had looked, and the black screen would have gone. Fixed.
- `os/ci/overlay/checks.py` `desktop_session` (:145): a fresh VM has no home, so it is a setup start, without the script.
- The release walks (`release28_walk.py`, `release29_walk.py`) and `release29_probes.py` match no Prism process. Their
  planted world is `Release28Rehearsal`, not `AresHub`, so these are setup starts too. The probes read the tail of
  Prism's own log, which is missing until Prism has started.
- `os/ci/control/actions.py:986` waits after a logout until no `prismlauncher` is left. During the wait the script's name
  is `aresos-prism-st`. Nothing there seeds an `AresHub` either.

**3. VM deadlines.** The only rig with a hub start is the guardian's `arm` (its `retry` after it seeds `AresHub`). It starts
its stand-in game itself and does not wait for Prism. Its deadlines are 120 s for the game (:253) and 60 s for "no app
window" (:262), and the script is now ended there. 10 s fits. The VMs have user networking, so they may well say `full`.

**4. Deadlines that run from the launch's start** (`launch.started`; nothing is timed from the state change):

| Deadline | Where | What a 10 s wait leaves |
|---|---|---|
| `COVER_PRISM_WAIT`, 25 s | :3025 | 15 s for Prism to hand the game over. The brief's measurements give it about 0.6 s without the question. |
| `EARLY_PRISM_FAILURE`, 3 s | :2457 | Nothing: see the known limits. |

Not from the launch's start, so unchanged: `START_TIMEOUT` (120 s from the JVM's start, :3052), `HANDOFF_TIMEOUT` (30 s from
the authorization, :3043), `PRISM_GRACE` (10 s from Prism's end, :3034), the helper's deadlines (from the helper's start),
and the cover's own limit (600 s from the cover's start).

**The cover** says only "Starting your home screen…" or "Starting again…", which stays true. Two log lines are slightly early
now: "Prism started" is written when the script starts, and "Prism has not started the game 25 s after its start" counts from
there. I left their words alone; the script's own line gives the real time.

## Verified

Each module on its own with `.work/371/run-one.sh` (bwrap, no network, `systemctl` and `systemd-run` replaced by `false`).
Before the change, at the brief's commit, the first five passed too.

| Module | Result |
|---|---|
| `test_aresos_desktop` | 236 OK, 1 skipped (233 before) |
| `test_aresos_guardian_loop` | 53 OK (50 before) |
| `test_everyday_account` | 37 OK |
| `test_checkout_sources` | 10 OK |
| `test_guardian_vm` | 21 OK (20 before) |
| `test_aresos_prism_start` (new) | 22 OK, in 13 s |
| `test_aresos_guardian` | 110 OK |
| `test_aresos_cover`, `test_aresos_shell_guardian`, `test_r29_image`, `test_release28`, `test_release29`, `test_shell_assertions`, `test_control_image`, `test_control_vm` | 12, 30, 10, 94, 46, 10, 49, 110 OK |

- `test_release29` refuses image sources that are not committed, so it only passes on a commit.
- **Both shells.** `/bin/sh` is bash in the image and dash on the hosted runner. The new module and the five loop tests with
  the real script also passed with Fedora's dash (signature checked, unpacked in `.work`) in bash's place.
- **SIGTERM at random moments,** mostly in the first 20 ms, some up to 300 ms after the start: 400 times for each of two shells and two nmclis (says
  `none`; hangs and ignores SIGTERM). 1,600 of 1,600 ended with -15, no output and no process left, within 4 ms.
- **The name:** not in the command, the script's output, the supervisor's log, its state files, the helper's, Prism's or the
  game's environment. Tests check each. It is an argument of Prism itself after the `exec` (`--offline <name>`), as Prism
  needs it.

### Mutations (each in a copy; 27 of 27 caught, the unchanged copy passed)

The brief's four:
- **always offline:** `test_with_the_internet_the_command_runs_at_once_and_unchanged` and three more;
- **offline although `full`:** the same test and four more;
- **no bound:** `test_without_the_internet_every_start_goes_on_after_ten_seconds` and five more;
- **a `setup` start through the script:** `test_a_setup_start_is_prism_alone`, `test_prism_runs_in_its_own_scope…`.

More, by the test that caught them:
- `test_without_the_internet_every_start_goes_on_after_ten_seconds`: a limit that an nmcli ignoring SIGTERM outlives; any
  answer but `none` counts as full; a failing nmcli that says `full` counts; never offline; the name printed; the shell's
  own "Killed" line in the output.
- `test_the_internet_that_comes_during_the_wait_ends_it`: only the first answer counts; nmcli translated; arguments split;
  no `exec`; the variable not unset.
- `test_sigterm_during_the_wait_ends_all_of_it_at_once`: no trap; the trap ends only `timeout`; an end with 143 instead of
  the signal.
- `test_a_start_with_a_world_gets_the_saved_name_outside_the_command`: a hub start without the script; the name as an
  argument.
- `test_a_setup_start_is_prism_alone`: an inherited variable counts; the name also given to a setup start.
- `test_no_usable_name_means_no_name`: a name not matched as a whole; an unreadable file stops the start.
- `test_the_scripts_line_reaches_the_log…`: the line not logged.
- `test_the_guest_ends_prism_also_while_it_waits…`: the VM rig misses the script.
- `test_a_logout_during_the_wait_for_the_internet_leaves_no_prism` and `test_a_wait_whose_supervisor_has_ended_starts_nothing`:
  the script's line left out. A Prism then starts after the logout, so that line is more than a log line.

## Known limits

- The three the brief accepts (Microsoft does not answer; no saved name yet; up to 10 s later without any internet).
- **Prism fails with exit code 1 right after a wait** of more than 3 s: no longer an "early" failure. The window then says
  after 10 s that Prism ended before the game started, without Prism's last output. Every other code is reported at once,
  as before. A fix needs the supervisor to know when the wait ended, which is the state the brief rules out.
- **One hanging `nmcli` uses the whole 10 s,** and the start is then offline even if a second question would have said
  `full`.
- **A `retry` from the sign-in window without the internet** shows nothing new for up to 10 s: that start has no cover.

## Not verified

- The script under the real `systemd-run --scope`, and the image: no hosted run was started (`checks_only` and
  `check_build=build` with its VM passes are the lead's).
- Prism itself with `--offline <name>`: the rule rests on the brief's reading of its source.
- On the laptop: the time from power-on to the world, and that the question is gone, on the release that carries this.

## After the first review

The review of `bcee4372` (Codex, `gpt-6.2-sol`, high: `REVIEW-1.md`, NOT SAFE) and the OS lead's read of the same commit. The
lead (Claude Opus) made the changes; a fresh Codex check covers them.

**Fixed**, each with a test that fails without it (three mutations, three caught):
- The processes of the wait inherited the name (finding 1). The script now takes it out of the environment before it
  starts anything.
- With SIGPIPE ignored, the script went on after its supervisor had ended (the OS lead, and part of finding 3). A failed
  write now ends it too.
- The time in the script's line could end the script before the `exec` (finding 8). It is gone.

**Not changed, and why:**
- **The moment between the script's line and the `exec`** (the rest of finding 3). A supervisor that ends exactly there
  leaves a Prism that has just started, as a supervisor that ends a moment later does today. Its game is refused without a
  supervisor, and the lock allows one game.
- **The name where Prism fails** (finding 4). A search of Prism's launch code (`LaunchController`, `Application`) finds no
  line that prints the offline name. A Prism that crashes after an offline start leaves its command line, with the name,
  in the laptop's own journal (the crash handler's record, found by the fix check). Accepted: it stays on this laptop,
  and the game writes the same name into its log at every start.
- Findings 6 and 7 are the known limits above.

**The fix check** of `569f54fd` (Codex, `gpt-6.2-sol`, high: `REVIEW-2.md`) confirmed the three fixes and kept two findings.
Finding 4 is the limit above. Finding 2 was right: before this package a `stop` without the internet left Prism's question
unanswered, and now the home would have started by itself 10 s later. So a `stop`, a `logout` and a shutdown during the wait
end it (`end_wait`, with one new field on the launch, `waiting`), and a `retry` replaces it (finding 5). Six mutations of
these lines, six caught; `test_a_stop_during_the_wait_for_the_internet_ends_the_start` runs it with real processes.

**The second fix check** of `a2f660d3` (the same model, fresh: `REVIEW-3.md`) found two mistakes in those new lines, both fixed
with a test:
- a `retry` could end a start that a Prism which was open already had taken over meanwhile (`launch.accepted`);
- a runtime file that cannot be written (a full disk) could end the supervisor in the middle of a `stop`.

Accepted from it: a `logout` that is refused at its very last look, because an app has just opened, has already ended the
wait. The session goes on with the *quit* window, and `retry` starts the home.

**The third fix check** of `eaa2ddf2` (the same model, fresh: `REVIEW-4.md`) confirmed both fixes and named two more cases. The
lead takes them as known limits instead of adding more lines:
- **The *quit* decision cannot be written, under the start's cover, at a `stop` during the wait** (a full disk or a failed
  `fsync`). The supervisor stays in STARTING without a launch, and the cover comes down at its own limit (10 min) instead
  of after 25 s. Super+Ctrl+Escape takes it away at once and opens the recovery terminal; `retry` starts the home. The
  world was never opened.
- **Two launches of the same home at once:** a Prism that was open already starts the game while the script waits, that
  game ends within the wait, and a `stop` then finds nothing running. The script can start the home once more. A second
  `stop` saves and closes it; the lock allows one game at a time.

**The verifier** (Codex `gpt-6.2-astra`, high, fresh: `REVIEW-5.md`) was asked to prove the lead wrong on both. It found shorter
ways into each (the ones above), called both known limits, and gives the package SAFE at `5b2f44ba`.

**The first hosted run** (`59a2c412`) failed 26 comparisons in `test_aresos_prism_start`, and nothing else in 3,234 tests. The
fault was the test's stand-in for Prism: it is a Python program, the runner has no German locale, and Python then adds
`LC_CTYPE` to its own environment. The stand-in now reports the environment it was given (`/proc/self/environ`). Seen on the
laptop with a locale that doesn't exist: 26 failures before, 22 tests OK after. The script itself is unchanged. The test build
stopped where every build stops now: Fedora no longer offers the locked `java-25-openjdk-crypto-adapter`. It runs again once
the package store (368b) is in.

**One more known limit** (the OS lead): where NetworkManager never says `full` although the internet works, for example
behind a filter that blocks its test address, every start waits 10 s and then starts offline. On this laptop it says
`full`.

## Judgment calls, plan gaps

- JUDGMENT-CALL: none for the owner.
- PLAN-GAP: Prism's output was not in the supervisor's log (above). The guardian rig needed a change.
