"""The home picture and its choice of output."""

import sys

from .look import SHADOW


def picture_monitor(connectors, screens):
    """Return the index of the monitor to paint, or None when there should be no picture."""
    if screens is not None and (entries := screens['screens']):
        entry = next((screen for screen in entries if screen['home']), entries[0])
        if entry['name'] in connectors:
            return None if screens['world'] == 'awake' and entry['world'] else connectors.index(entry['name'])
    return next((i for i, name in enumerate(connectors) if (name or '').startswith('eDP')),
                0 if connectors else None)


class Picture:
    def __init__(self, app, gui, display, trim):
        self.app, self.gui, self.trim = app, gui, trim
        self.screens = self.window = self.monitor = None
        self.trim_timer = None
        self.monitors = display.get_monitors()

        colour = '#' + ''.join(f'{round(channel * 255):02x}' for channel in SHADOW)
        self.css = gui.Gtk.CssProvider()
        self.css.load_from_string(f'window.aresos-picture {{ background: {colour}; }}')
        gui.Gtk.StyleContext.add_provider_for_display(display, self.css, gui.Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        self.monitors.connect('items-changed', self.update)
        self.update()

    def publish(self, screens):
        self.screens = screens
        self.update()

    def update(self, *_):
        monitors = list(self.monitors)
        connectors = [monitor.get_connector() for monitor in monitors]
        index = picture_monitor(connectors, self.screens)
        monitor = None if index is None else monitors[index]
        if monitor == self.monitor:
            return
        previous = self.monitor
        if self.window is not None:
            self.window.destroy()
            self.window = None
        self.monitor = monitor
        if monitor is None:
            change = f'removed from {previous.get_connector() or "unnamed output"}'
        else:
            self.window = self.open_window(monitor)
            change = f'shown on {monitor.get_connector() or "unnamed output"}'
        print(f'aresos-home: picture {change}', file=sys.stderr)
        if self.trim_timer is not None:
            self.gui.GLib.source_remove(self.trim_timer)
        self.trim_timer = self.gui.GLib.timeout_add(2000, self.settled)

    def open_window(self, monitor):
        layer = self.gui.layer
        window = self.gui.Gtk.Window(application=self.app, decorated=False)
        window.add_css_class('aresos-picture')
        layer.init_for_window(window)
        layer.set_namespace(window, 'aresos-picture')
        layer.set_monitor(window, monitor)
        layer.set_layer(window, layer.Layer.BACKGROUND)
        for edge in (layer.Edge.TOP, layer.Edge.BOTTOM, layer.Edge.LEFT, layer.Edge.RIGHT):
            layer.set_anchor(window, edge, True)
        layer.set_exclusive_zone(window, -1)
        layer.set_keyboard_mode(window, layer.KeyboardMode.NONE)
        window.present()
        return window

    def settled(self):
        self.trim_timer = None
        self.trim()
        return False
