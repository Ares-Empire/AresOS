"""The home's surfaces: the picture, the search and the toast, and their choice of output."""

import sys

from .look import SHADOW, _A_CELLS, _A_COLOURS, _A_FONT, _A_PIXELS, rgb
from .search import CLOSE, DOWN_KEYS, ENTER_KEYS, UP_KEYS, WorldAction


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


# -- the search and the toast (package 366) ----------------------------------------------------------------------------

DEADLINE = 1000   # ms: a search that has not got the keyboard by then closes itself (the helper's route 1 waits 1 s)
BEAT = 1000       # ms between view_alive beats while the search holds the keyboard (the helper judges 3 s)
TOAST = 5000      # ms a toast line shows
KEYS = ENTER_KEYS | UP_KEYS | DOWN_KEYS | {'Escape', 'BackSpace'}


def log(message):
    """One line on stderr. Never a query, a token or a path."""
    print(f'aresos-home: {message}', file=sys.stderr)


def home_monitor(connectors, screens):
    """The index of the search's and the toast's monitor: the screens entry marked home when it names a monitor's
    connector, else the first eDP, else the first monitor; None with no monitor. Unlike the picture's rule it does not
    step aside for an awake world: the search shows over anything."""
    if screens is not None:
        entry = next((screen for screen in screens['screens'] if screen['home']), None)
        if entry is not None and entry['name'] in connectors:
            return connectors.index(entry['name'])
    return next((i for i, name in enumerate(connectors) if (name or '').startswith('eDP')),
                0 if connectors else None)


class SearchControl:
    """The search's open and close, apart from GTK so their order can be tested with stand-ins.

    view is HomeView (focus_changed, alive, open) and model search.Search. surface(control) makes the search's surface,
    or returns None with no output; a surface has connector, redraw() and destroy(), and calls back active(bool),
    key(name), text(text) and outside(). timeout(ms, callback) and cancel(source) are GLib's, sync() is one Wayland
    round trip, and toast(text) shows a line. Everything runs on the GTK thread."""

    def __init__(self, view, model, surface, timeout, cancel, sync, toast):
        self.view, self.model, self.make = view, model, surface
        self.timeout, self.cancel, self.sync, self.toast = timeout, cancel, sync, toast
        self.surface = None
        self.holding = False
        self.deadline = self.beat = None

    def requested(self):
        """Super: open the search, or close it when it is open."""
        if self.surface is not None:
            self.close()
            return
        self.model.reset()
        surface = self.make(self)
        if surface is None:
            log('search not opened: no output')
            return
        self.surface, self.holding = surface, False
        self.deadline = self.timeout(DEADLINE, self.unfocused)
        log(f'search opened on {surface.connector}')

    def active(self, active):
        """The search's window got the keyboard, or lost it while open (another exclusive surface, a lock)."""
        if self.surface is None:
            return
        if active and not self.holding:
            self.holding = True
            self.stop('deadline')
            # view_focus true counts as the first beat; the next comes a second later, from this thread only, so a hung
            # GTK loop goes silent.
            self.view.focus_changed(True, 'search')
            self.beat = self.timeout(BEAT, self.alive)
            self.surface.redraw()
        elif not active and self.holding:
            self.close()

    def alive(self):
        self.view.alive()
        return True

    def unfocused(self):
        """No keyboard within DEADLINE: close and send nothing, as the helper's deadline expects."""
        self.deadline = None
        if self.surface is not None and not self.holding:
            self.close()
        return False

    def key(self, name):
        action = self.model.key(name)
        if action == CLOSE:
            self.close()
        elif action is not None:
            self.choose(action)
        elif self.surface is not None:
            self.surface.redraw()

    def text(self, text):
        self.model.add_text(text)
        if self.surface is not None:
            self.surface.redraw()

    def outside(self):
        self.close()

    def choose(self, action):
        kind, target = action
        if kind == 'open':
            self.close(target)
        elif self.surface is not None and self.holding:
            self.close()
            self.view.change_world(target)

    def click_world(self, target):
        if isinstance(target, WorldAction) and (action := self.model.action(target)) is not None:
            self.choose(action)

    def world(self, state, wake):
        self.model.set_world(state, wake=wake)
        if self.surface is not None:
            self.surface.redraw()

    def catalogue(self, pair):
        self.model.set_catalogue(pair)
        if self.surface is not None:
            self.surface.redraw()

    def close(self, app_id=None):
        """COMPONENTS.md 4.5's order: stop the beat, destroy the surface, one Wayland round trip so labwc has taken the
        keyboard back, then view_focus false, then the app request Enter chose."""
        surface, held = self.surface, self.holding
        if surface is None:
            return
        self.surface, self.holding = None, False
        self.stop('beat')
        self.stop('deadline')
        surface.destroy()
        self.sync()
        log(f'search closed on {surface.connector}')
        if held:
            self.view.focus_changed(False, 'search')
        if app_id is not None:
            self.view.open(app_id, lambda result: self.opened(app_id, result))

    def opened(self, app_id, result):
        """A failed open shows the helper's words; every success, a window brought back included, shows nothing."""
        if (line := self.model.toast(app_id, result)) is not None:
            self.toast(line)

    def stop(self, name):
        if (source := getattr(self, name)) is not None:
            setattr(self, name, None)
            self.cancel(source)


class ToastControl:
    """One line for TOAST ms; a newer line replaces the one shown. surface(text) makes the toast's surface, or None with
    no output; it has destroy()."""

    def __init__(self, surface, timeout, cancel):
        self.make, self.timeout, self.cancel = surface, timeout, cancel
        self.surface = self.timer = None

    def show(self, text):
        self.end()
        self.surface = self.make(text)
        if self.surface is not None:
            self.timer = self.timeout(TOAST, self.expired)

    def expired(self):
        self.timer = None
        self.end()
        return False

    def end(self):
        if self.timer is not None:
            self.cancel(self.timer)
            self.timer = None
        if self.surface is not None:
            self.surface.destroy()
            self.surface = None


# Sizes in GUI units (COMPONENTS.md section 3). The Bar look (53d, the owner's choice on board #382): a 260-wide box a
# fifth of the way down on a dark plate, the field on top, then a thin light rule and the hits as rows.
BAR = 260
PAD = 4
ROW = 20
TEXT = 4          # the text's inset in a row or the field
TOAST_WIDTH = 480   # the restart notice fits on one line at every scale
TOAST_MARGIN = 12


def unit_for(height):
    """Pixels per GUI unit: 3 on a 1080-line output (the medium scale), whole numbers from 1 to 4."""
    return max(1, min(4, height // 360))


def slices(source, target, inset):
    return ((0, inset, 0, inset), (inset, source - 2 * inset, inset, target - 2 * inset),
            (source - inset, inset, target - inset, inset))


class Kit:
    """Look A's cells as Cairo surfaces, its colours and its font, for the search and the toast. Made at start: it lays
    out one line of text off screen, so the fonts are loaded before the first Super's second runs."""

    def __init__(self, gui, display):
        self.gui = gui
        cairo, Pango = gui.cairo, gui.Pango
        self.css = gui.Gtk.CssProvider()
        self.css.load_from_string('window.aresos-overlay { background: transparent; }')
        gui.Gtk.StyleContext.add_provider_for_display(display, self.css, gui.Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        self.cells = {}
        for name, (rows, inset) in _A_CELLS.items():
            surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, len(rows[0]), len(rows))
            cr = cairo.Context(surface)
            for y, row in enumerate(rows):
                for x, pixel in enumerate(row):
                    if pixel != '.':
                        cr.set_source_rgb(*self.colour(_A_PIXELS[pixel]))
                        cr.rectangle(x, y, 1, 1)
                        cr.fill()
            self.cells[name] = (surface, inset)
        self.context = gui.PangoCairo.FontMap.get_default().create_context()
        options = cairo.FontOptions()
        options.set_antialias(cairo.ANTIALIAS_NONE)
        options.set_hint_style(cairo.HINT_STYLE_NONE)
        options.set_hint_metrics(cairo.HINT_METRICS_OFF)
        gui.PangoCairo.context_set_font_options(self.context, options)
        self.context.set_round_glyph_positions(False)
        self.fonts = {}
        self.layout('Type a name to find an app', 3).get_pixel_extents()
        self.ellipsis = {'start': Pango.EllipsizeMode.START, 'end': Pango.EllipsizeMode.END}

    @staticmethod
    def colour(name):
        return rgb(_A_COLOURS[name])

    def layout(self, text, unit, width=None, ellipsize='end'):
        """Plain text only (names and the helper's words are untrusted, so never markup), on one line."""
        Pango = self.gui.Pango
        if unit not in self.fonts:
            family, em, _cap = _A_FONT
            font = self.fonts[unit] = Pango.FontDescription()
            font.set_family(family)
            font.set_absolute_size(em * unit * Pango.SCALE)
        layout = Pango.Layout.new(self.context)
        layout.set_font_description(self.fonts[unit])
        layout.set_single_paragraph_mode(True)
        if width is not None:
            layout.set_width(int(width * unit * Pango.SCALE))
            layout.set_ellipsize(self.ellipsis[ellipsize])
        layout.set_text(text, -1)
        return layout

    @staticmethod
    def width(layout, unit):
        """A layout's logical width in whole units."""
        return -(-layout.get_pixel_extents()[1].width // unit)

    def cell(self, cr, name, x, y, width, height):
        """A nine-slice cell at (x, y), width by height units, on a context scaled to the unit."""
        cairo = self.gui.cairo
        source, inset = self.cells[name]
        size = source.get_width()
        for sx, pw, dx, dw in slices(size, width, inset):
            for sy, ph, dy, dh in slices(size, height, inset):
                if min(pw, ph, dw, dh) <= 0:
                    continue
                pattern = cairo.SurfacePattern(source.create_for_rectangle(sx, sy, pw, ph))
                pattern.set_extend(cairo.EXTEND_REPEAT)
                pattern.set_filter(cairo.FILTER_NEAREST)
                pattern.set_matrix(cairo.Matrix(x0=-x - dx, y0=-y - dy))
                cr.set_source(pattern)
                cr.rectangle(x + dx, y + dy, dw, dh)
                cr.fill()

    def fill(self, cr, rect, colour):
        cr.set_source_rgb(*self.colour(colour))
        cr.rectangle(*rect)
        cr.fill()

    def frame(self, cr, rect, colour):
        """A one-unit edge inside rect."""
        x, y, w, h = rect
        for part in ((x, y, w, 1), (x, y + h - 1, w, 1), (x, y + 1, 1, h - 2), (x + w - 1, y + 1, 1, h - 2)):
            self.fill(cr, part, colour)

    def text(self, cr, layout, x, row, colour, unit):
        """Text in a 20-unit row at (x, row), in ink or a quieter tone, with its hard outline shadow one unit down and
        right. Filled as one colour, letters from fallback fonts included."""
        PangoCairo = self.gui.PangoCairo
        baseline = layout.get_baseline() / self.gui.Pango.SCALE
        top = row + (ROW - _A_FONT[2]) // 2
        for offset, tone in ((1, 'outline'), (0, colour)):
            cr.move_to((x + offset) * unit, (top + _A_FONT[2] + offset) * unit - baseline)
            PangoCairo.layout_path(cr, layout)
            cr.set_source_rgb(*self.colour(tone))
            cr.fill()


EDGES = ('TOP', 'BOTTOM', 'LEFT', 'RIGHT')


class SearchWindow:
    """aresos-search: an overlay layer surface over the whole home output, with the keyboard while open. See-through
    outside its box; its input region is the whole output, so a click outside the box closes it and goes nowhere else.
    Made on open and destroyed on close. The painter draws the model's state and decides nothing."""

    def __init__(self, control, app, gui, kit, monitor):
        Gtk, layer = gui.Gtk, gui.layer
        self.control, self.gui, self.kit = control, gui, kit
        self.connector = monitor.get_connector() or 'unnamed output'
        self.box = None
        self.action_rows = []
        window = self.window = Gtk.Window(application=app, decorated=False)
        window.add_css_class('aresos-overlay')
        layer.init_for_window(window)
        layer.set_namespace(window, 'aresos-search')
        layer.set_monitor(window, monitor)
        layer.set_layer(window, layer.Layer.OVERLAY)
        for edge in EDGES:
            layer.set_anchor(window, getattr(layer.Edge, edge), True)
        layer.set_exclusive_zone(window, -1)
        layer.set_keyboard_mode(window, layer.KeyboardMode.EXCLUSIVE)
        self.area = Gtk.DrawingArea()
        self.area.set_draw_func(self.draw)
        window.set_child(self.area)
        # Text comes from the input method's committed text, so dead keys, compose and other layouts type right; the
        # five control keys come by name. GTK's own simple context, not the multicontext: on labwc that picks the
        # Wayland text-input method, which composes nothing while no input method program runs (a dead key and e gave
        # no ê in the headless test, as the laptop home found).
        self.im = Gtk.IMContextSimple()
        self.im.set_client_widget(self.area)
        self.im.connect('commit', lambda _im, text: self.control.text(text))
        keys = Gtk.EventControllerKey()
        keys.set_im_context(self.im)
        keys.connect('key-pressed', self.pressed)
        window.add_controller(keys)
        click = Gtk.GestureClick(button=0)
        click.connect('released', self.released)
        self.area.add_controller(click)
        self.watch = window.connect('notify::is-active', self.activity)
        window.present()

    def activity(self, window, _property):
        active = window.is_active()
        if active:
            self.im.focus_in()
        else:
            self.im.focus_out()
        self.control.active(active)

    def pressed(self, _controller, keyval, _code, _state):
        name = self.gui.Gdk.keyval_name(keyval)
        if name not in KEYS:
            return False
        self.control.key(name)
        return True

    def released(self, _gesture, _presses, x, y):
        if self.box is not None:
            left, top, width, height = self.box
            if left <= x < left + width and top <= y < top + height:
                for target, row_top, row_bottom in self.action_rows:
                    if row_top <= y < row_bottom:
                        self.control.click_world(target)
                        break
                return
        self.control.outside()

    def redraw(self):
        self.area.queue_draw()

    def destroy(self):
        self.window.disconnect(self.watch)
        self.im.set_client_widget(None)
        self.window.destroy()

    def draw(self, _area, cr, width, height):
        kit, model, unit = self.kit, self.control.model, unit_for(height)
        rows = model.rows
        self.action_rows = []
        inner = BAR - 2 * PAD
        lines = PAD + ROW + (6 + len(rows) * ROW if rows else 0) + ROW + PAD
        x = (width // unit - BAR) // 2
        y = height // unit // 5
        self.box = (x * unit, y * unit, BAR * unit, lines * unit)
        cr.set_antialias(self.gui.cairo.ANTIALIAS_NONE)
        cr.save()
        cr.scale(unit, unit)
        kit.cell(cr, 'plate', x, y, BAR, lines)
        field = (x + PAD, y + PAD, inner, ROW)
        kit.cell(cr, 'slot', *field)
        if self.control.holding:
            kit.frame(cr, field, 'gold-300')
        top = y + PAD + ROW
        if rows:
            kit.fill(cr, (x + PAD, top + 3, inner, 1), 'stone-500')
            top += 6
            for index, row in enumerate(rows):
                if row['framed']:
                    place = (x + PAD, top + index * ROW, inner, ROW)
                    kit.fill(cr, place, 'stone-600')
                    kit.frame(cr, place, 'gold-300')
        cr.restore()
        query = kit.layout(model.query, unit, inner - 2 * TEXT - 3, 'start')
        kit.text(cr, query, x + PAD + TEXT, y + PAD, 'ink', unit)
        caret = x + PAD + TEXT + (kit.width(query, unit) if model.query else 0)
        cr.save()
        cr.scale(unit, unit)
        kit.fill(cr, (caret + 1, y + PAD + 4, 1, 12), 'ink' if self.control.holding else 'stone-400')
        cr.restore()
        for index, row in enumerate(rows):
            if isinstance(row['id'], WorldAction):
                row_top = (top + index * ROW) * unit
                self.action_rows.append((row['id'], row_top, row_top + ROW * unit))
            name = kit.layout(row['name'], unit, inner - 2 * TEXT - 1)
            kit.text(cr, name, x + PAD + TEXT, top + index * ROW, 'gold-300' if row['framed'] else 'ink', unit)
        hint = kit.layout(model.hint, unit, inner - 2 * TEXT - 1)
        kit.text(cr, hint, x + PAD + TEXT, top + len(rows) * ROW, 'ink-quiet', unit)


class ToastWindow:
    """aresos-toast: one line on a plate at the bottom centre of the home output, on the top layer. It never takes the
    keyboard, and its input region is empty, so clicks pass through to what is under it."""

    def __init__(self, app, gui, kit, monitor, text):
        Gtk, layer = gui.Gtk, gui.layer
        self.kit = kit
        geometry = monitor.get_geometry()
        self.unit = unit = unit_for(geometry.height)
        room = min(TOAST_WIDTH, geometry.width // unit - 2 * TOAST_MARGIN) - 2 * (PAD + TEXT) - 1
        self.layout = kit.layout(text, unit, room)
        self.width = 2 * (PAD + TEXT) + 1 + min(kit.width(self.layout, unit), room)
        self.height = 2 * PAD + ROW
        window = self.window = Gtk.Window(application=app, decorated=False, resizable=False, focusable=False)
        window.add_css_class('aresos-overlay')
        layer.init_for_window(window)
        layer.set_namespace(window, 'aresos-toast')
        layer.set_monitor(window, monitor)
        layer.set_layer(window, layer.Layer.TOP)
        layer.set_anchor(window, layer.Edge.BOTTOM, True)
        layer.set_margin(window, layer.Edge.BOTTOM, TOAST_MARGIN * unit)
        layer.set_keyboard_mode(window, layer.KeyboardMode.NONE)
        window.set_default_size(self.width * unit, self.height * unit)
        area = Gtk.DrawingArea()
        area.set_draw_func(self.draw)
        window.set_child(area)
        # Also when the library realizes a fresh surface after an output change.
        window.connect_after('realize', lambda w: w.get_surface().set_input_region(gui.cairo.Region()))
        window.present()

    def draw(self, _area, cr, _width, _height):
        kit, unit = self.kit, self.unit
        cr.set_antialias(kit.gui.cairo.ANTIALIAS_NONE)
        cr.save()
        cr.scale(unit, unit)
        kit.cell(cr, 'plate', 0, 0, self.width, self.height)
        cr.restore()
        kit.text(cr, self.layout, PAD + TEXT, PAD, 'ink', unit)

    def destroy(self):
        self.window.destroy()
