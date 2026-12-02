# Handoff

Baton from `linux-aresos`, 2026-12-02. Read after [STATE.md](STATE.md) and overwrite when handing the session on.

## Where things stand

- **R29 is on the laptop** since 2026-12-02, with R28 as rollback and owner tools version 7. [Record](docs/INSTALL-STATUS.md)
  - The text console steps after the tools install were typed by the owner. Next time Claude runs them: the owner only types his password in the window (owner, 2026-12-02).
  - His live checks have not started: [R29 test list](reviews/331-release-29/R29-TEST-LIST.md), in batches of one fresh agent each.
- **R30 is next.** Its collected items: [R29 report, "R30 follow-up"](reviews/331-release-29/REPORT.md#r30-follow-up) and the board under `aresos`.

## Running

- **One password per update (B370):** design on `briefs/370-one-password`, with its council under `reviews/councils/2026-12-02-one-password-update/`.
  - Next: the council's findings into the design, the owner's answer on the one-time boot choice (no F12), then the build steps in its order.
  - Package 43 gives it `check` without a terminal. The rest of 43 (the `aresos` command) follows R30.
- **Gate 2 (world off in the supervisor):** `linux-hub` writes the design step, including T645 (a supervisor that crashes mid-logout). It goes to a council before anyone builds. This lead reads the supervisor part.
- **Boot to home (B371):** `linux-hub` builds a short wait for the Wi-Fi before Prism starts, so its offline question does not hold the first start.
- **Image builds from main fail** until 368b: Fedora dropped the two pinned Java packages. `linux-desktop` has the council and the brief. Don't renew the pins for a build nobody needs.

## Before R30's cut

- Read every other session's `os/` diff before its merge. B321b is read and clean (2026-12-02).
- No `os/` change merges without a green `checks_only` run on its final head. A change to a bound file runs `rebind.py pending`.
- `docs/OWNER-TOOLS.md` on main is what the owner compares on his phone. It must not change before R30 is announced.
- The repository secret `GHCR_READ_TOKEN` was set on 2026-11-07. An older note says it expires around 7 December, which nobody has confirmed. The owner renews it only if a run hits it (owner, 2026-12-02), so let a short job that uses it run before R30's first long one.

## The owner's own steps, still open

- T548: copy aresync's `global-CLAUDE.md` to `~/.claude/CLAUDE.md` on the laptop. The two files still differ.
- The T480 line in `~/AresOS-t480/CLAUDE.md` (prepared branch `docs/t480-owner-decides`), which the lead then commits and merges.
- `~/.config/aresync/public-terms` is missing on the laptop, so the push hook skips its public-terms check here.
- Review docs (T706): point this repo's review rules at the central policy in aresync's `global-CLAUDE.md`, "Reviews".
