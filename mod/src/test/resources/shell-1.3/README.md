# aresos-shell/1.3

A desktop or view with the corresponding advertised capability receives
`apps_state` after hello and when the snapshot changes. Each row describes a
catalogue app that has a window. `active` means one window has the keyboard.
`hidden` means every window is minimized. The desktop clears the snapshot on
disconnect.

A desktop or view that negotiates `screens` receives the world state and up to one named output after hello and on change.

`activate_app` confirms that the chosen window or its modal child has focus,
joins a launch that has started without a window, or falls through to
`open_app`. The example includes the desktop's optional `screen` hint.

A ready desktop that negotiates `world_picked` sends it for mouse presses
delivered to the world while a catalogue app window is visible. The helper
minimizes app windows on the world's screen and sends an empty success reply.

Package 366 adds three named capabilities for views. `view_alive` and `notices` go to a 1.3 view that asks;
`search_view` only to the view named `home` that also asks for `view_alive`.

- `search-requested-event.json` asks the native search to open: Super was pressed. It goes only to the view that
  holds `search_view`. Sent while that view holds the keyboard for its search, it asks the search to close.
- `view-focus-search-request.json` is `view_focus` with its optional `surface`, here the search holding the
  keyboard. `surface` is `search` (only from a `search_view` holder) or `icons`. Without it, the request is the 1.2 one.
- `view-alive-request.json` is the search's keyboard beat, once a second while it holds the keyboard. The helper
  replies `{}`. A client without the `view_alive` grant gets `invalid_state`.
- `notice-event.json` is a line from the supervisor for the views, such as why the search was restarted. It goes only
  to a view that holds `notices`: at once, and to a view connection that gains `notices` within 90 s of it, once.

- `view-ping-event.json` asks the connected home holding `search_view` to run a callback on its drawing loop.
  `view-alive-ping-request.json` echoes the same positive integer on the same connection, even without keyboard
  focus. The numbered request gets the usual empty success reply. Only the unnumbered request is a keyboard beat.
- On a switched image `screens` also carries the effective `style` (`picture` or `minecraft`).
  While a start waits for memory it includes `"waits":"memory"`.

A switched helper grants `settings` to a desktop that offers it. After hello and
on change, `settings-event.json` reports the home style and open-app colour.
`set-setting-request.json` picks Picture. Its reply acknowledges dispatch.
`setting-result-event.json` reports the outcome to the original connection.
Only a reported settings snapshot changes the hotbar colour.
