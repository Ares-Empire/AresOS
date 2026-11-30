"""The desktop's Cairo and Pango drawing kit."""

import math


SHADOW = (13 / 255, 13 / 255, 16 / 255)


def rgb(colour):
    value = int(colour[1:], 16)
    return (value >> 16) / 255, ((value >> 8) & 255) / 255, (value & 255) / 255


def mix(first, second, amount):
    """amount of second in first, as CSS color-mix and canvas blending do in sRGB."""
    return tuple(a + (b - a) * amount for a, b in zip(first, second))


class LookKit:
    """Drawing tools shared by the laptop home's painter."""

    def __init__(self, cairo, Pango, PangoCairo):
        self.cairo, self.Pango, self.PangoCairo = cairo, Pango, PangoCairo
        self.shadows = {}
        self.options = cairo.FontOptions()
        self.options.set_antialias(cairo.ANTIALIAS_GRAY)
        self.options.set_hint_style(cairo.HINT_STYLE_NONE)
        self.options.set_hint_metrics(cairo.HINT_METRICS_OFF)
        self.weights = {400: Pango.Weight.NORMAL, 500: Pango.Weight.MEDIUM, 600: Pango.Weight.SEMIBOLD}
        self.context, self.widths = None, {}

    def measure(self, text, style):
        """A text's painted width in a style (see STREET_NAME), for the model's hit boxes: the same layout the
        painter draws with, on a context of its own."""
        key = (text, style)
        width = self.widths.get(key)
        if width is None:
            if self.context is None:
                self.context = self.PangoCairo.FontMap.get_default().create_context()
                self.PangoCairo.context_set_font_options(self.context, self.options)
            family, size, weight, spacing, upper = style
            layout = self.Pango.Layout.new(self.context)
            self.style(layout, text, family, size, weight, spacing, upper)
            if len(self.widths) >= 1024:
                self.widths.clear()   # the names of up to 200 houses and the signs, with room
            width = self.widths[key] = self.extent(layout)[0]
        return width

    # -- small tools ------------------------------------------------------------------------------------------
    @staticmethod
    def colour(cr, colour, alpha=1.0):
        if isinstance(colour, str):
            colour = rgb(colour)
        cr.set_source_rgba(*colour[:3], alpha if len(colour) == 3 else colour[3] * alpha)

    def fill(self, cr, rect, colour, alpha=1.0, radius=0):
        self.rounded(cr, rect, radius)
        self.colour(cr, colour, alpha)
        cr.fill()

    @staticmethod
    def rounded(cr, rect, radius):
        x, y, w, h = rect
        if not radius:
            cr.rectangle(x, y, w, h)
            return
        radius = min(radius, w / 2, h / 2)
        cr.new_sub_path()
        cr.arc(x + w - radius, y + radius, radius, -math.pi / 2, 0)
        cr.arc(x + w - radius, y + h - radius, radius, 0, math.pi / 2)
        cr.arc(x + radius, y + h - radius, radius, math.pi / 2, math.pi)
        cr.arc(x + radius, y + radius, radius, math.pi, 3 * math.pi / 2)
        cr.close_path()

    def ring(self, cr, rect, radius, width, colour, alpha=1.0, outside=True):
        """A box-shadow spread with no blur (outside) or a border (inside the box)."""
        x, y, w, h = rect
        cr.save()
        cr.set_fill_rule(self.cairo.FILL_RULE_EVEN_ODD)
        if outside:
            self.rounded(cr, (x - width, y - width, w + 2 * width, h + 2 * width), radius + width if radius else 0)
            self.rounded(cr, rect, radius)
        else:
            self.rounded(cr, rect, radius)
            self.rounded(cr, (x + width, y + width, w - 2 * width, h - 2 * width), max(0, radius - width))
        self.colour(cr, colour, alpha)
        cr.fill()
        cr.restore()

    def layout(self, cr, text, family, size, weight=400, spacing=-0.01, upper=False, width=None, lines=None,
               align=None):
        """Plain text only: names, keywords and failure words are untrusted, so never markup."""
        Pango = self.Pango
        layout = self.PangoCairo.create_layout(cr)
        self.PangoCairo.context_set_font_options(layout.get_context(), self.options)
        layout.context_changed()
        self.style(layout, text, family, size, weight, spacing, upper)
        if width is not None:
            layout.set_width(int(width * Pango.SCALE))
            layout.set_wrap(Pango.WrapMode.WORD_CHAR)
            layout.set_ellipsize(Pango.EllipsizeMode.END)
            if lines:
                layout.set_height(-lines)
        if align == 'center':
            layout.set_alignment(Pango.Alignment.CENTER)
        elif align == 'right':
            layout.set_alignment(Pango.Alignment.RIGHT)
        return layout

    def style(self, layout, text, family, size, weight, spacing, upper):
        Pango = self.Pango
        font = Pango.FontDescription()
        font.set_family(family)
        font.set_weight(self.weights[weight])
        font.set_absolute_size(size * Pango.SCALE)
        layout.set_font_description(font)
        if spacing:
            attributes = Pango.AttrList()
            attributes.insert(Pango.attr_letter_spacing_new(int(spacing * size * Pango.SCALE)))
            layout.set_attributes(attributes)
        layout.set_text(text.upper() if upper else text, -1)

    @staticmethod
    def extent(layout):
        logical = layout.get_pixel_extents()[1]
        return logical.width, logical.height

    def show(self, cr, layout, x, y, colour, shadow=None):
        if shadow:
            dx, dy, alpha = shadow
            cr.move_to(x + dx, y + dy)
            cr.set_source_rgba(*SHADOW, alpha)
            self.PangoCairo.show_layout(cr, layout)
        cr.move_to(x, y)
        self.colour(cr, colour)
        self.PangoCairo.show_layout(cr, layout)

    def shadow_mask(self, width, height, blur, spread):
        """A box-shadow's blurred rectangle: CSS blurs with a Gaussian of deviation blur / 2, which is separable."""
        key = (width, height, blur, spread)
        if key not in self.shadows:
            cairo = self.cairo
            sigma = blur / 2
            reach = math.ceil(blur * 1.5) + spread
            mask_width, mask_height = int(width + 2 * reach), int(height + 2 * reach)
            k = 1 / (sigma * math.sqrt(2))

            def profile(count, length):
                low, high = reach - spread, reach + length + spread
                return [0.5 * (math.erf((i + 0.5 - low) * k) - math.erf((i + 0.5 - high) * k)) for i in range(count)]

            across, down = profile(mask_width, width), profile(mask_height, height)
            stride = cairo.ImageSurface.format_stride_for_width(cairo.FORMAT_A8, mask_width)
            data = bytearray(stride * mask_height)
            for row, factor in enumerate(down):
                data[row * stride:row * stride + mask_width] = bytes(min(255, int(255 * factor * v + 0.5))
                                                                     for v in across)
            surface = cairo.ImageSurface.create_for_data(data, cairo.FORMAT_A8, mask_width, mask_height, stride)
            self.shadows[key] = (surface, reach, data)
        return self.shadows[key]

    def glow(self, cr, rect, blur, spread, colour, alpha, dy=0):
        x, y, w, h = rect
        surface, reach, _ = self.shadow_mask(int(w), int(h), blur, spread)
        self.colour(cr, colour, alpha)
        cr.mask_surface(surface, x - reach, y + dy - reach)

    def blit(self, cr, surface, x, y, alpha=1.0):
        cr.set_source_surface(surface, x, y)
        cr.get_source().set_filter(self.cairo.FILTER_NEAREST)   # image-rendering: pixelated
        if alpha < 1:
            cr.paint_with_alpha(alpha)
        else:
            cr.paint()

    def ink_width(self, layout):
        """The widest wrapped line: a day plate is as wide as its text."""
        widest = 0
        iterator = layout.get_iter()
        while True:
            widest = max(widest, iterator.get_line_extents()[1].width / self.Pango.SCALE)
            if not iterator.next_line():
                break
        return widest


# Look A's kit for the native search and its toast (package 366): the look pack's colours (COMPONENTS.md section 2),
# its font, and its plate and slot cells (section 3) one character per pixel, '.' see-through. Private names only:
# the old laptop home star-imports this module, and a new public name could shadow one of its own.
_A_COLOURS = {
    'outline': '#0d0d10', 'stone-950': '#121117', 'stone-900': '#1a181f', 'stone-800': '#221f28',
    'stone-700': '#2b2832', 'stone-600': '#3a3644', 'stone-500': '#504b5c', 'stone-400': '#6c6779',
    'ink': '#f3f1ea', 'ink-quiet': '#a6a39a', 'gold-300': '#edca77', 'gold-500': '#cfa24f',
}
_A_PIXELS = {'o': 'outline', 'x': 'stone-950', '9': 'stone-900', '7': 'stone-700', '5': 'stone-500'}
# (cell, nine-slice inset): the corners are copied, the edges and the middle repeated, never stretched.
_A_CELLS = {
    'plate': (('.ooooooo.',
               'o5555557o',
               'o5777779o',
               'o5777779o',
               'o5777779o',
               'o5777779o',
               'o5777779o',
               'o7999999o',
               '.ooooooo.'), 3),
    'slot': (('xxxxxx7',
              'x999995',
              'x999995',
              'x999995',
              'x999995',
              'x999995',
              '7555555'), 2),
}
# Jersey 10: 1400 font units per em, drawn in squares of 75; one square is one GUI unit, a capital is 10 units high.
_A_FONT = ('Jersey 10', 1400 / 75, 10)
