# R30 checks after the update

Use this during and after the owner’s update. Keep private findings local. Mark each check as pass, fail, skipped with a reason, or needs the owner. For a finding, record the check ID, expected result, what happened and whether it blocks everyday use.

## The lead can read

- **R30-T01. Running image and update result.** Use the [password-free reader](../../docs/INSTALL.md#for-claude) with the digest from the [release 30 record](../../os/manifest/releases/30.json). Expect `confirmed`, health `pass` for the same change, and R30 running. Wait until the first-start check finishes before inspecting deployment state. Expect R30 first, R29 available, plain Bazzite pinned and no staged update. Stop the list if R30 is absent.
- **R30-T02. Shipped versions.** Compare labwc `aresos3`, Deskflow, Chrome 158 and Java 25 to the image locks. Compare the installed mod jar hash with the installed manifest and pinned lock. Read the Deskflow sharing status without enabling it.
- **R30-T03. First start.** Read the times from power-on to the world and compare with R29’s 132 seconds. Read the save and finish logs from the update and the automatic check result. Keep private records off the board.

## The owner’s eyes or hands

- **R30-T04. Update and boot.** The owner sees the phone item and the matching version 8 label, types the password once, agrees to restart and picks Bazzite with F12. Check what the screen shows and whether the world opens directly without Prism’s question.
- **R30-T05. Home outside the game.** Close the world, search for and open an app. With the owner’s go, try the [home recovery checks](../361-session-helper/REPORT.md) after stopping and killing its helper. Check that the world stays closed while the owner uses other apps. Then sign out and in again within about 10 seconds. Watch the world start.
- **R30-T06. Title bars and Chrome.** Try a drag right after a click, a snap and a double-click. Check that Chrome opens the expected profile on R30. Keep Chrome closed after a return to R29 until Claude restores the copy from before the update or R30 runs again.
- **R30-T07. Deskflow and the Mac.** In a separate sitting with `linux-desktop`, enable sharing with the owner, check the pairing fingerprints, and try crossing screens, typing, shortcuts, clipboard, and Off.
