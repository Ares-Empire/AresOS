Reviewed `09e135db` against `45090db1`. Two blockers affect the switched image. The worktree is clean.

## BLOCKING

- **Super can open a search with no way to change styles.** `os/config/usr/libexec/aresos-shell:6226`, `:4233`, `:4346`. **RUN.** If the helper’s initial Wayland window-tracking connection fails or times out, it keeps serving. The native home gets `search_view` and `settings`, but no `screens`. Super opens the app search successfully, so the missed-search recovery never fires. The owner loses the Minecraft row in Picture and the Picture row in Minecraft. Allow switched views to negotiate and receive `screens` with an empty output list and the current style and start fields when tracking is unavailable.
- **An override for a cancelled wait can start a later wait.** `os/config/usr/libexec/aresos-shell:4602`, `:4618`. **RUN.** A view sends the supported `{"reason":"anyway"}` request without `start_id`. If it arrives after the original wait was cancelled and the owner has requested another memory-gated start, the helper attaches the newer sequence. In the combined helper and supervisor fixture, this launched Prism under high pressure. The same request with the old ID was refused. Require `start_id` for every `wake_world` and validate it at both ends.

## SHOULD FIX

- **The first open-app colour can be reported `saved` before its directory entry is durable.** `os/config/usr/libexec/aresos-settings:115`, `:136`, `:188`, and `os/config/usr/libexec/aresos-desktop:2838`. **RUN** for the sync calls. With a fresh settings directory, the command syncs the file and its containing directory, but skips the parent that names the new directory. A power cut can therefore lose the colour after `saved`. Use the existing ancestor-sync path for `open-apps`.
- **A colour write can land and still answer `unchanged`.** `os/config/usr/libexec/aresos-desktop:2835`, `:6439`. **RUN** with an injected child-watch failure. The child can write before `watch_child` fails. The supervisor then publishes the new colour alongside an `unchanged` result. Distinguish spawn failure from watch failure after spawn and return `null` for the latter.

## KNOWN LIMIT

- **A result can vanish after it enters the asker’s output queue.** `os/config/usr/libexec/aresos-shell:4624`, `:6152`. **RUN** with a queued send and disconnect. The helper acknowledges the result to the supervisor while it can still be buffered. If the asker disconnects before reading it, no fallback notice is sent. Document that delivery is best effort once queued. The settings write and world state are unaffected.

## Eight answers

1. **Super then Enter.** Bare Enter selects nothing in Picture, closed Minecraft, or memory wait. In starting, running, and fault states there is no empty-query action. Matching apps keep their own identity, including an app named exactly like a row. Native start IDs and frame checks reject stale starts, and selection closes the surface before dispatch, so another Enter cannot repeat it.
2. **Who can ask.** The helper requires an authenticated 1.3 hello and the corresponding grant. Desktop and views can set settings, and views alone can wake. Invalid names, values, fields, paths and concurrent requests are refused. Dispatch uses the private status socket, and the colour writer uses fixed argv off the helper loop.
3. **Results.** `saved` describes a saved pick even when admission waits or a fault prevents launch. `pending` describes an outstanding retry, and `unchanged` describes a refusal or called-off stop, with the colour exceptions above. `null` is right for a rename followed by failed sync. I observed `minecraft` on disk with no launch in that supervisor. The mod should display the uncertainty, consume subsequent settings state, and avoid sending a retry merely because it received `null`.
4. **Repeat Picture.** The supervisor returns `pending` during a confirmed styled stop without the “stayed the same” toast. The helper still returns `busy` while the first ticket is active. `Stop.fresh_pick` survives callback reordering, and the ordinary Picture path still confirms the save before signalling Java.
5. **Replacement and two askers.** In the fixtures, replacement preserved one save and one write. A second asker was refused while the ticket was busy. The result went only to its asker, or became a notice if the asker was already gone, subject to the queue limit above.
6. **Supervisor fixes.** Without the logout fix, a called-off shutdown left `OFF/waits` with `closed` on disk and a due sampler. With it, the state returned to `OFF/quit` with no sampler. Without the stale-check fix, the old `running` answer lifted the newer shutdown block. With it, `STOPPING` held. Before the logging fix, the lock timeout left no `desktop.log` entry. Now it logs the timeout before exiting, without constructing the loop.
7. **Switchless image.** No new rows, settings grants, or callable setting operations. The native hello offers the new capability names, but the helper declines them. Settings output and usage hide `open-apps`.
8. **Tests turned red.** I removed each of the three supervisor fixes in memory and restored the old Picture repeat answer. I also removed bare-Enter protection and the helper’s busy guard. The corresponding tests failed in all six cases.

## Verification

The supplied runners failed before Python because Bubblewrap could not create its network namespace. The isolated fallback passed 14 home-search tests, 12 home monitor and surface tests, 13 targeted guardian tests, five targeted shell-search tests, one settings test, seven stop-timeline tests, and 12 review experiments. Broader fallback runs hit sandbox restrictions on sockets and subprocesses. `git diff --check` passed.

Outside this review were real Minecraft saves, GTK focus and input in a compositor, physical shutdown or power loss, the full crash sweep and desktop suite, and the future mod reader.

VERDICT: NOT SAFE