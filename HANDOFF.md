# Handoff

Baton from `linux-aresos`, 2026-12-04. Read after [STATE.md](STATE.md) and overwrite when handing the session on.

## Release 30 (B375): pinned, waiting for the owner's go

Published privately and signed, rehearsed in the VM, reviewed by both families. [Report](reviews/375-release-30/REPORT.md) · [publish record](reviews/375-release-30/PUBLISH.md) · [install status](docs/INSTALL-STATUS.md). The announced commit is the one that brought this page to main; the board note for `aresos` names its full hash.

**The install is the owner's own step**, with Claude at the laptop and one password. Follow [Step 8, "One password" and "For Claude"](docs/INSTALL.md#update-aresos-to-a-new-release) line by line. What that page can't know:
- Run the update line detached from the Terminal, so a closed window can't cut it.
- Tell `linux-hub` and `linux-desktop` first: no `rpm-ostree`, `bootc` or `ostree` command and no heavy work from any session until the reader says `confirmed`.
- The owner saves and quits the Minecraft world before saying yes to the restart. The release saves it by itself as well; this is the extra belt for the first time.
- Afterwards: [the checks](reviews/375-release-30/R30-TEST-LIST.md), and the time from power-on to the world (132 s on release 29). The release pictures are retaken with `linux-desktop`'s script. Evidence stays in the owner's evidence folder on the laptop.

**Facts for the owner:** today's Chrome (158). Deskflow is in but off, and gets its own sitting with `linux-desktop`. A world the owner closes stays closed until they open it again, sign in again or restart; a new sign-in starts it whenever it comes. Escape closes the search, Alt+F4 hits the window behind it. While the Mac has the keyboard through Deskflow, the microphone key mutes neither computer. The gesture for title bars: click, press again at once, drag.

## Release 31

- On main for it: the home setting (372d to 372g), the style switch (380 a to c), the owner's home findings (384) and the entrances (385). Still to come from `linux-hub`: 380 d, e and g. No cut before Sunday 6 December, after `mac-capacity`'s check at noon.
- The cut needs a comparison profile 31 in `os/ci/release_diff.py`, a new mod jar in the store (hash from main's Mod run), the hub's lines in `docs/EMERGENCY.md`, and Chrome's pin checked against Google's stable.
- **Its rollback note:** back on release 30, never type `/aresos hub trust`; go forward again instead ([HUB.md](docs/design/HUB.md)).
- Faster and simpler for next time: the build and the publisher in two jobs, the checks suite in two parallel halves, a shorter start state for the rehearsal, T640, T645, T652, T492, T706, T556, T434, T560. The older equality test still lists three routine lines as `unwalked_commands`, although release 30's walk ran them.

## What this release taught

- **One run at a time on a release branch.** Every run's authorization refuses while another one is active or waiting, and a push during a publish spends its only attempt. A rerun on GitHub doesn't count: dispatch anew.
- **The walk's stand-ins are hand-written and agree with the driver.** A check of a walk has to compare with real evidence or run the real release's code. That found five faults in one evening that earlier checks had missed, and an audit of the stages that had never run saved at least one more rehearsal.
- `rebind.py rebind` wants the exact tree of the qualified commit: run it before any other change. It writes the record and then stops on its last check, until the package stands first in `active_tables`. After any change to a bound file, run `walk-host.py` first, then `rebind.py pending`.
- Check Chrome's pin against Google's stable before every cut. The first cut would have shipped a Chrome three weeks old.

## How the work runs now

- **Claude's week is tight** (21% for AresOS until Thu 10 December, shared by three leads), and Codex builds on the laptop need `mac-capacity`'s go until Sunday's check. Reviews and fix checks are fine.
- Codex builds in a sandbox without network and leaves its work uncommitted; the lead reads, tests, commits and pushes. Modules that open sockets or need real file permissions fail there: rerun them outside before believing "red on the base too".
- `/tmp` on the laptop is memory with a small quota. Scratch copies of the repository go under the home, one at a time.
- Every `os/` change of another lead gets this lead's read before its merge, and a green `checks_only` on its final head.
