# 371: the home starts without Prism's offline question

Lead: `linux-hub`. `linux-aresos` reads the `os/` diff before merge (the supervisor is its file). Board T362 (time from
power-on to the home).

## What the owner gets

Today he turns the laptop on, looks at the startup cover for 25 seconds, then has to click away a Prism window before
his home starts. After this package the home starts by itself, with or without the internet.

## What was measured (2026-12-02, the laptop on R29, read-only)

- Power-on to the world took about 132 s: 12.8 s firmware and loader, 108.7 s from the kernel to the game's JVM, 10.9 s
  from there to the world (`state IN_WORLD`).
- Prism started 16.4 s after the kernel. NetworkManager had the Wi-Fi at 17.7 s and full connectivity at 18.4 s.
- Prism's sign-in refresh failed within 0.3 s (`Host login.microsoftonline.com not found`). Prism 11.1.1 then shows "You
  are not connected to the Internet, launching in offline mode. Choose your offline mode player name" and waits for a
  click (`LaunchController.cpp`, `askOfflineName`). Its log has a gap of 91.7 s there, and the supervisor logs an app
  window open for the same time. The boot of 2026-11-24 has the same gap with 37.7 s.
- Both homes then ran offline (HTTP 401 and a `0` token in the game's log).

Facts from Prism 11.1.1's source that the rule rests on:
- `--offline <name>` asks nothing once the account state is known, and `AuthSession::MakeOffline` keeps the account's
  player ID. It changes only the name, the session and the token. So the world and the player's data stay the same.
- The name he accepts is saved as `LastOfflinePlayerName` in `prismlauncher.cfg` and offered next time.
- An offline launch downloads nothing (`MinecraftInstance.cpp:1168`, `:1188-1194`). **So the home must not always start
  offline:** the first start after an image update that changes Minecraft or a library needs its downloads.

## What to build

1. **`os/config/usr/libexec/aresos-prism-start`**, a small `/bin/sh` script, mode 0755, that ends in `exec`:
   `aresos-prism-start <command...>`. The offline name comes in the environment variable `ARESOS_PRISM_OFFLINE_NAME`,
   never as an argument: systemd writes a scope's command line into the journal as its description.
   - It asks `/usr/bin/nmcli -g CONNECTIVITY general status` about four times a second until it says `full`, for at most
     10 s of elapsed time. One hanging `nmcli` must not break that bound.
   - `full`: `exec` the command unchanged.
   - Otherwise, with a name: `exec` the command with `--offline <name>` added. Without one: `exec` it unchanged, which
     is today's behaviour.
   - `limited`, `portal`, `none`, `unknown`, and a missing or failing `nmcli` count as "not full", each with the same
     bounded end, and never stop the start. nmcli translates its answers, so it is asked with `LC_ALL=C`.
   - It unsets the variable before the `exec`: Prism and the game never inherit it.
   - One line on its output says which way it went and after how long. It never prints the name.
2. **The supervisor** (`os/config/usr/libexec/aresos-desktop`):
   - `prism_command` puts the script in front of Prism for a start with a world (`hub`). A `setup` start stays exactly as
     it is: there he needs the sign-in, and its window.
   - The name comes from `LastOfflinePlayerName` in `paths.prism_config`, read at each start with the existing
     `parse_ini`. Only `[A-Za-z0-9_]{3,16}` counts. An unreadable file or any other value means no name. Never read
     `accounts.json`, which holds his tokens. The variable is set only for a hub start with a valid name, and one
     inherited from the session is never used (`PRIVATE_ENVIRONMENT`).
   - The script's line goes into the supervisor's log. Until now the supervisor only kept the end of Prism's output
     for a failure's message, so `on_prism_output` logs this one line.
   - No new state, timer or record. The wait lives in the child, inside the same scope. `--scope` and the script both
     `exec`, so the child's PID, its output pipe, its exit code and the scope's name stay what they are.
   - `COVER_PRISM_WAIT` (25 s) stays. The wait uses at most 10 s of it.
3. **What already reads the command** follows: the module's docstring, the pinned commands in
   `os/tests/test_aresos_desktop.py`, `os/tests/test_aresos_guardian_loop.py` if it needs it, the VM rig that ends Prism
   (`os/ci/overlay/guardian.py`: it must also find the script, or Prism's window opens after the rig has looked), the
   image check (the script is there, root's, 0755, and `sh -n` passes), and the bound-file rows
   (`python3 reviews/27-first-update-release/rebind.py pending "371: ..."`).

## Check before building

- A stop, `retry` and logout that arrive during the wait: how the supervisor ends a Prism that has not handed the game
  over. The script must end at once on SIGTERM, with no child left behind, and be reported as Prism's own end is.
- Whatever recognises Prism by its command line or executable (`os/ci/overlay/guardian.py:253-255`, the release probes):
  say in the report what each sees during the wait.
- The VM rigs may have no full connectivity, so each hub start there can take 10 s longer. Find the deadlines that
  cover a hub start and say whether 10 s fits.
- Every supervisor deadline that runs from the launch's start, and what a 10 s wait leaves of it; and whether anything
  the startup cover says becomes untrue during the wait.

## Tests

- **The script,** with a stand-in `nmcli` (a path override only the test can use, or a private copy of the script with
  the path replaced) and a stand-in command that records its arguments and its PID: `full` at once; `full` after a
  second; never; a hanging `nmcli`; a failing one; a missing one; with and without a name; arguments with spaces kept;
  the same PID before and after; SIGTERM during the wait ends it at once and leaves no child; each of nmcli's other four
  answers; no name in the output, and no variable after the `exec`.
- **The supervisor:** hub with a valid name, with none, with an invalid one (too long, a space, a leading dash), with an
  unreadable file; `setup` unchanged; `automatic` and `retry` hub starts go through the script too. The command given to
  `start_prism` holds no name. In the real loop: the PID the supervisor follows is Prism's after the `exec`, and a
  SIGTERM during the wait ends it and is reported as Prism's own end.
- **The supervisor's own `stop`, `logout` and a shutdown while the script waits,** and then the wait's end: with the fake
  runner, and for `logout` and shutdown also with the real processes.
- Mutations that must fail a test: always offline; offline although `full`; no bound; a `setup` start through the script.

Run named modules one at a time, in isolation as B366 did (`.work/366/run-one.sh` in its worktree shows how). Never run
anything against the real session, the real Prism, `~/.local/share/PrismLauncher` or `~/.local/state/aresos`, and never
`test_owner_update.py`.

## Known limits, accepted

- **The internet is there but Microsoft doesn't answer:** Prism still shows its window, as today.
- **No saved name yet:** a start without the internet asks once, as today, and Prism then saves the name.
- **No internet at all:** the home starts up to 10 s later than it could. Today it waits for a click.
- **A `stop` during the wait is told "Nothing to stop", and the game then starts anyway.** An older defect: a stop ends no
  Prism that has not handed the game over. The wait makes the time in which he can meet it up to 10 s longer. It is
  left for package 7 (gate 2's council). A `logout` or a shutdown during the wait must leave no Prism.

Found while building, for the lead and the reviewer to accept or send back:
- **A Prism that fails with exit code 1 right after a wait** no longer counts as an early failure
  (`EARLY_PRISM_FAILURE`, 3 s from the launch's start). The window then says "Prism Launcher ended before the game
  started" after `PRISM_GRACE` (10 s), instead of showing Prism's last output at once. Every other exit code is reported
  as before.

## Review and merge

A normal change (a miss shows at once: the home doesn't start, and the recovery terminal and `retry` stay). One fresh
reviewer from the other model family than the builder, `linux-aresos`'s read, a green `checks_only` on the final head,
and a `check_build=build` run with its VM passes. What only the laptop can show: the time from power-on to the world on
the release that carries this.

Builder: a fresh Opus agent (`mac-capacity`, 2026-12-02 22:18: until midnight builds go to Opus). Reviewer: Codex.
