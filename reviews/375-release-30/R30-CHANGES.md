# What changes from R29 to R30

The [signed release 30 record](../../os/manifest/releases/30.json) names the published image. The update keeps AresOS 29 as the way back and retires 28 when the update finishes.

## Updates and startup

- Say go, check the phone item and password window, and type one password. When Claude asks, say yes to restart. Press F12 and pick Bazzite. AresOS checks the update on its first start and Claude can read the answer without a password.
- Your Minecraft home starts without Prism’s offline question. A world you close stays closed until you open it again, sign in again or restart. After a new sign-in or a restart it starts by itself, also when you sign in again right away.

## Home, windows and sharing

- You can open apps and search from the native home while Minecraft is closed. The home keeps working without Minecraft’s pin file.
- Title bars are easier to use. It takes less precision to snap a window and a drag right after a click moves it. The double-click window is longer.
- Deskflow can share the Mac’s mouse and keyboard with AresOS. Set it up in its own sitting with `linux-desktop`, with both machines available to check the pairing and try moving between them.

## Chrome and what ships

- Chrome moves from 157 to 158. The lead makes a copy of the profile with Chrome closed before the update. If you go back, follow the [Chrome instructions for returning to AresOS 29](../../docs/INSTALL.md#return-to-the-older-aresos).
- The image renews Java 25, uses the locked RPM store and takes the Minecraft mod jar from the build that already checked it. It keeps the same Bazzite base.
