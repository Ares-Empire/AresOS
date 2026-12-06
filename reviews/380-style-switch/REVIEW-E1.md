## Review of `54cdb4a8` · 380e

### BLOCKING

- **Holding Enter can close the world after the owner only opened the style menu.** `mod/src/client/java/dev/aresos/client/HomeStyleScreen.java:35` and `mod/src/client/java/dev/aresos/client/mixin/KeyboardAppInputMixin.java:15`. Tab to **Home style…** and hold Enter. Minecraft opens the screen, focuses Picture as its first enabled widget, and delivers the key repeat to it. A held key can also resend a pick after a fast refusal or cycle several colours. Require a fresh key press for settings actions by filtering repeat events at the keyboard input hook. **READ**, including Minecraft 26.2 bytecode.
- **Search can turn Enter for an app into Enter for Picture.** `mod/src/client/java/dev/aresos/client/WorldSearchScreen.java:246` and `:320`. Search for `world` with a matching app, then let that app disappear from the catalogue. The unchanged query now frames Picture, and Enter sends the setting. The same auto-frame happens whenever Picture is the sole match. Keep it unframed until the owner explicitly selects it, and clear that selection on a results rebuild. **RUN** with extracted search methods and a stand-in catalogue.
- **A `pending` reply can disable Picture for the rest of the game.** `mod/src/main/java/dev/aresos/shell/ShellClient.java:355` and `:435`. A command-line Picture pick can already be saving when the owner picks Picture in the mod. The supervisor can reply `pending` for that earlier stop, then call it off if the save fails (`os/config/usr/libexec/aresos-desktop:4896` and `:5521`). The mod keeps the pending message and disables Picture even after fresh Minecraft snapshots or a helper replacement. Keep the in-flight guard, but allow a fresh explicit pick after `pending` while the helper reports Minecraft. Let the supervisor arbitrate that retry. **RUN** for the mod latch, **READ** for the supervisor sequence.

### SHOULD FIX

- **A helper loss before the first pick leaves unexplained disabled controls.** `mod/src/client/java/dev/aresos/client/HomeStyleScreen.java:60`. Open the screen, then lose the settings grant before clicking. Picture becomes disabled and the screen still says “Your world is saved and closed.” Show that settings are unavailable when there is no request outcome to display. **READ**.

### KNOWN LIMIT

- **A lost connection can leave the outcome unknown in the mod.** `mod/src/main/java/dev/aresos/shell/ShellClient.java:712` and `os/config/usr/libexec/aresos-shell:4635`. A pick already accepted by the supervisor can finish after the helper disconnects. The mod shows uncertainty and never replays it. Document that the outcome can arrive separately as a native notice. **READ**.

### Seven checks

1. **Sends.** Each admitted action queues one request on its original connection. Outstanding picks block repeat clicks, reopening sends nothing, and `null` allows a fresh ID. Keyboard repeat and search auto-selection break the owner-action guarantee.
2. **Screen.** It says “Saving your world…” until a result, including after the immediate acceptance. `saved`, `pending`, `unchanged`, and `null` display the helper’s line. Loss or 90-second expiry shows uncertainty. Esc returns to the parent and cancels nothing. The persistent `pending` case is described above.
3. **Compatibility.** Both menu rows and the search row are gated by the negotiated grant and disappear when the screens refresh after grant loss. The send path checks the grant again.
4. **Colour.** The hotbar uses the helper’s reported colour, starting at White on each connection. An unknown or missing colour keeps the last recognized tint and disables cycling until a valid report.
5. **Search.** The five words and partial matches work. Blank and unrelated queries cannot select Picture. A sole Picture match is automatically framed and actionable with Enter.
6. **Threads.** The reader and watchdog update synchronized protocol state. Widgets and rendering consume snapshots on the client thread. Socket writes run on the writer outside the settings lock, and the watchdog closes stalled connections.
7. **Tests.** Removing the in-flight guard in a scratch copy made the duplicate-pick assertion fail. The client fixture at `mod/src/gametest/java/dev/aresos/test/HomeStyleClientGameTest.java:210` explicitly expects Enter to pick Picture from a typed match and does not exercise a held key.

**Ran** `git diff --check`, JDK 25 `javap`, and standalone Java probes for request state, colour, expiry, replacement, search selection, and the duplicate-guard mutation. The diff check passed, the probes reproduced the search and pending failures, and the mutant exited with `AssertionError`.

**Unverified** Gradle and Fabric suites, actual held-key input, real save and close, native-home focus, and starting Minecraft again from Picture.

VERDICT: NOT SAFE