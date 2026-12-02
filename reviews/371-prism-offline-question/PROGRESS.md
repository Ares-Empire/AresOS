# 371: the home starts without Prism's offline question

**State: not finished.** Done: the script, the supervisor, the VM rig, the image checks, the tests below, the mutations,
the brief's changes from the lead. Left, in order:

1. Tests for the supervisor's own `stop`, `logout` and a shutdown while the script waits (the lead's addition). A
   `logout` or shutdown must end the script and leave no Prism; a `stop` answers "Nothing to stop" and the game then
   starts anyway, a defect that B372 fixes, not this package.
2. Run the touched modules again, then this report's final version.

## What changed

- `os/config/usr/libexec/aresos-prism-start` (new): asks NetworkManager for at most 10 s, then `exec`s Prism: unchanged
  with the internet, with `--offline <name>` without it and with a saved name, unchanged without either. One child
  (`timeout -s KILL 10`) holds the whole wait, so a hanging `nmcli` cannot outlive the limit.
- `os/config/usr/libexec/aresos-desktop`: `prism_command` puts it in front of Prism for a start with a world;
  `offline_name` reads `LastOfflinePlayerName` from Prism's settings file; the name goes only into
  `ARESOS_PRISM_OFFLINE_NAME`, which is also in `PRIVATE_ENVIRONMENT`, so an inherited one never counts. No new state,
  timer or record.
- **Different from the brief's first version:** Prism's output never reached the supervisor's log (only the last 8 KB were
  kept, for a failure's message). So `on_prism_output` logs the script's one line.
- `os/ci/overlay/guardian.py`: the rig ends the Prism its `retry` started. During the wait that is the script, which its
  match did not find.
- `os/ci/image-checks.sh`: the script is root's, 0755 and parses; its absolute commands (`nmcli`, `timeout`) exist.
