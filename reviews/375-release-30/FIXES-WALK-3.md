# The fourth trial, and the console that was already signed in

Run 47167888787 (2026-12-03, on the first cut a432a20f, 2 h 21 min) is the first one past the two interrupted updates. Passed on real file disks: the three password refusals, both cuts with their recovery, sudo's lost signal, the busy and superseded refusals, the owner's stop, the lost caller, the refused second update, the restart blocked by an inhibitor and then allowed, release 29's first start, and `at check` by hand with its confirmation. The protected disk was unchanged after every start.

- **It stopped at the way back** (`Physical console readiness deadline`). The trial confirms the update by hand in a root console on tty3, because release 29 doesn't check itself. The way back then signed in on tty3 again and waited for a login prompt that a signed-in console never shows. The driver was wrong, not a release.
- **Fix:** the way back uses the console that is already signed in, as release 29's own rehearsal did. The qualifying walk signs in once per start and goes as before.
- **Why no test saw it:** the stand-in let every sign-in succeed. It now takes one per start. With the old driver the trial's model stops at the same place with that reason; the qualifying route passes with both.
- **Read against the sources for the rest of the trial** (not run): release 29's desktop status has every field the save gate reads; version 8's `previous` and `check` print and write what the walk asks for, and the reader answers with that text; the overlay is given back and the two last Windows starts follow.
- Host walk: 32 tests, 339 sources. `test_checkout_sources` 10 and `test_release29_rehearsal` 44 pass. No image input changed.
