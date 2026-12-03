# Fix round 3 for step 1: the probe, after its first real run

**Throwaway build 47004940748** (`e439f108`: this branch at `831bfdd9` with 368b's `7d373e7b`, branch `trial/370-step1-build`, never merged), 2026-12-03:
- The image built, and its checks passed, with the unit and the program in them.
- The guest started. The probe's first part passed: the shipped unit's own run at the start.
- Its second part failed: `systemd-run --quiet --collect --wait --pipe … ` exited 1 with `Failed to start transient service unit: Connection reset by peer`. Nothing after that ran, and the second VM pass didn't start.

**Likely cause, not proved:** `--pipe` hands the caller's standard input and output to systemd over D-Bus. On the enforcing guest systemd may not receive one of them (the caller is the service behind the virtio port), and the connection is then dropped. The other CI programs there (`guardian.py`, `checks.py`) start transient services without `--pipe`.

## Fix

1. **No `--pipe`.** The transient service writes its result to a file that only root can write, in a new folder under /run that the probe makes and removes, and `--wait` gives the exit status. That is also closer to the shipped unit, which has no pipe. Standard input is /dev/null everywhere. If the service fails, the probe's error holds its exit status, its last output and its lines in the journal.
2. **A failure names everything that failed:** run all questions, then report every refusal together, so that one throwaway build shows as much as possible.
3. From [FIXCHECK-2.md](FIXCHECK-2.md): the guest guard in `main()` too; only enforced refusals count; an incomplete fork log fails the pass with that reason; the unmount is verified before its source is removed, with one retry.

Nothing in `os/config` changes.
