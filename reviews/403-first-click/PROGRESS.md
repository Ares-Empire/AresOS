# 403 First click

The checkout has the 328a progress notes in Git history (`b7f8129a`). The existing grab guard refuses capture when the compositor focus or GLFW hover check fails and does not remember the refusal. The supervisor removes the cover on leaving `STARTING` after the mod reports readiness. The owner's log shows the game starting at 20:28:46 and `IN_WORLD` at 20:29:06.615. The isolated rig will check the refusal and the order before the production fix.

## Plan

- Remember one refused classic grab at the loading-to-world transition. Identify that transition at its call site so a later refused menu close, explicit click or focus return cannot create new debt. The brief's broad wording about any grab conflicts with its startup-only limit and its menu test. Keep the existing 328a guard and native capture path.
- At the end of each client tick, consume the pending grab once the same world is playable, the window is active and the existing guard allows capture. The tick calls the normal mouse grab method.
- Drop it when a screen opens, an app comes in front, the world loses focus, any mouse release runs, the world is left or replaced, the mode leaves classic, or any capture succeeds. A home switch can owe a new grab after its own join. Click and edge look never owe one.
- Use the existing headless labwc rig to observe the join with a cover and sample hover after it closes, before sending any input. If needed, send one motion and check again. Count leaked input at the probe.
