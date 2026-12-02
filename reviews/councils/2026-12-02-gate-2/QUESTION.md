# Council: gate 2, OFF holds, and one rule for a new supervisor

**Subject:** `docs/design/GATE-2-OFF.md` at commit `f9203ed2` (500 lines, read all of it). Nothing in it is built.
**Kind:** a review. Is the design right, and is it the right thing to build?
**What depends on it:** step G2 of `docs/design/HOME-OUTSIDE.md` (sections 10 and 13). The supervisor
(`os/config/usr/libexec/aresos-desktop`) decides at every login whether the owner's Minecraft world starts. A
mistake here means a black session, a lost or doubled world, or a world that starts after he turned it off.

## What AresOS is, in four lines

A private Linux image for one owner's laptop. His home screen is a Minecraft world, run as a normal Prism instance
under labwc. `aresos-desktop` (the supervisor) starts and stops it, keeps a small state machine and restarts after a
crash through a keeper. HOME-OUTSIDE adds normal home styles, where the world stays off until he picks it.

## Where to look

- The design: `docs/design/GATE-2-OFF.md`.
- What it must meet: `docs/design/HOME-OUTSIDE.md`, section 13 "gate 2" (eight rows), and sections 5, 6, 10, 12.
- The code at the same commit: `os/config/usr/libexec/aresos-desktop`, `aresos-desktop-java`, `aresos-settings`,
  `aresos-shell`, and `os/tests/test_aresos_desktop.py`, `os/tests/test_aresos_guardian.py`.
- T645's history: `reviews/331-release-29/PROGRESS.md` around line 1695.

## Facts already checked

- The author says it drove today's state machine with the tests' fake runner and confirmed the four defects in
  section 2. Nobody else has repeated that yet.
- No published image has the switch file, so OFF, the style and the `world` command cannot reach the owner before
  package 7.
- Not verified by anyone: whether the laptop keeps the runtime folder across a logout, and whether Prism stays open
  after the game exits.

## The bar

This is one owner's machine, not a product. A finding is worth a change when it can cost him his world, his
session or his time, or lets the world start against his choice. A rare case with a small harm and a clear way back
belongs in the list of known limits: say so instead of asking for more machinery. Say where the design does too much.

## Rules

- Read only. Change no file in the repository, start no service, and send no message to other sessions.
- Never touch the running session: no `systemctl`, no `aresos-desktop` command, nothing under
  `~/.local/state/aresos`, no Prism, no `WAYLAND_DISPLAY` or `DISPLAY` of the owner's.
- Other seats answer the same subject with other questions. Do not look for their answers.
- No names, account IDs or home paths in your answer: the repository is public. Use paths relative to the repo.
- Cite `file:line` for every claim about the code, and mark each claim **checked** (you read or ran it) or
  **assumed**.

## The form of your answer

1. A verdict in one line: `READY`, `CORRECT` (fixes that do not change what is built) or `REDESIGN` (they do).
2. Findings, worst first. Each has: what is wrong; the concrete sequence in which it goes wrong; what it costs him;
   the smallest change; and `blocks`, `fix in the text` or `known limit`.
3. What you tried to break and could not, in a few lines.
4. One sentence: is any of this a case of a wider problem?

At most about 900 words. No findings is a fine answer if you can say what you checked.
