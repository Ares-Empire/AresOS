"""The hub's town painter."""

import math

from .finder import row_columns
from .look import LookKit, SHADOW, mix, rgb
from .pictures import ICON_SIZE
from .town import (BAR_HEIGHT, BAR_LEFT, BAR_TOP, BAR_WIDTH, EDGE, FLOOR, HEIGHT, HINT, LIP, MONO, ROAD, TEXT,
                   TREAD, WIDTH, js_round, logo_shapes)


# ---------------------------------------------------------------------------------------------------------------
# The painter: draws one scene with Cairo and Pango, and nothing else. Colours and sizes are 53c's CSS.

WALL, INK, INK_2, INK_3, LINE = '#0d0d10', '#f3f1ea', '#a6a39a', '#6f6b62', '#262420'
GOLD, GOLD_HI, GOLD_EDGE = '#cfa24f', '#edca77', '#615640'
DAY = dict(sky='#6f9df0', sky_low='#aecbf8', turf='#8ab254', bank_edge='#36502a', bank_top='#44642e', bank='#5f8442',
           paving='#2b2832', plot='#b9c7a2', sign_name='#dedcd4', sign_short='#c3a364', hidden=0.16)
NIGHT = dict(sign_name=INK_2, sign_short='#9c7c40', hidden=0.13, road='#18181c')


def shade(colour, amount):
    """logo.js's shade: towards white for the tops, towards black for the sides."""
    target = 0 if amount < 0 else 255
    return tuple(js_round(c * 255 + (target - c * 255) * abs(amount)) / 255 for c in rgb(colour))


def idle_colour(colour, look):
    """The CSS filter of a house whose app is not open: night brightness(0.62) saturate(0.82); day saturate(0.45)
    contrast(0.8) brightness(0.93). Each step clamps, as the filter primitives do."""
    def saturate(c, s):
        r, g, b = c
        return (min(1, max(0, (0.213 + 0.787 * s) * r + (0.715 - 0.715 * s) * g + (0.072 - 0.072 * s) * b)),
                min(1, max(0, (0.213 - 0.213 * s) * r + (0.715 + 0.285 * s) * g + (0.072 - 0.072 * s) * b)),
                min(1, max(0, (0.213 - 0.213 * s) * r + (0.715 - 0.715 * s) * g + (0.072 + 0.928 * s) * b)))

    def brightness(c, a):
        return tuple(min(1, max(0, v * a)) for v in c)

    def contrast(c, a):
        return tuple(min(1, max(0, (v - 0.5) * a + 0.5)) for v in c)

    if look == 'day':
        return brightness(contrast(saturate(colour, 0.45), 0.8), 0.93)
    return saturate(brightness(colour, 0.62), 0.82)


class Painter(LookKit):
    """Draws a scene. It keeps one surface per house logo (and per hotbar logo) and small shadow masks, never a
    full-screen picture."""

    def __init__(self, cairo, Pango, PangoCairo):
        super().__init__(cairo, Pango, PangoCairo)
        self.logos, self.slot_logos, self.icons = {}, {}, {}

    def logo_surface(self, cells, cell, depth, ink):
        """logo.js: the face from the ground up, with its top and side reaching back by depth."""
        cairo = self.cairo
        size = 12 * cell + depth
        surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, size, size)
        cr = cairo.Context(surface)
        # The same shapes the hit regions use (logo_shapes): tops and sides first, then the faces.
        for part, u, v, corners in logo_shapes(cells, cell, depth):
            colour = '#050506' if cells[v][u] == 'door' else cells[v][u]
            if part != 'face':
                cr.set_source_rgb(*ink(shade(colour, 0.22 if part == 'top' else -0.45)))
                cr.move_to(*corners[0])
                for corner in corners[1:]:
                    cr.line_to(*corner)
                cr.fill()
                continue
            (x, y), c = corners[0], rgb(colour)
            cr.set_source_rgb(*ink(c))
            cr.rectangle(x, y, cell, cell)
            cr.fill()
            if cell >= 6 and cells[v][u] != 'door':   # a hint of single blocks
                cr.set_source_rgb(*ink(mix(c, (1, 1, 1), 0.09)))
                cr.rectangle(x, y, cell, 1)
                cr.fill()
                cr.set_source_rgb(*ink(mix(c, (0, 0, 0), 0.16)))
                cr.rectangle(x, y + cell - 1, cell, 1)
                cr.fill()
        surface.flush()
        return surface

    def house_logo(self, scene, house):
        cells = scene['logos'][house['id']]
        look = scene['look']
        lit = house['lit']
        key = (tuple(map(tuple, cells)), house['cell'], house['depth'], look, lit)
        cached = self.logos.get(house['id'])
        if cached is None or cached[0] != key:
            def ink(c):
                c = rgb(c) if isinstance(c, str) else c
                return c if lit else idle_colour(c, look)

            cached = self.logos[house['id']] = (key, self.logo_surface(cells, house['cell'], house['depth'], ink))
        return cached[1]

    def slot_logo(self, scene, app_id):
        cells = scene['logos'][app_id]
        key = tuple(map(tuple, cells))
        cached = self.slot_logos.get(app_id)
        if cached is None or cached[0] != key:
            cached = self.slot_logos[app_id] = (key, self.logo_surface(
                cells, 4, 0, lambda c: rgb(c) if isinstance(c, str) else c))
        return cached[1]

    # -- the scene --------------------------------------------------------------------------------------------
    def paint(self, cr, scene):
        # One logo picture per house and per pinned slot of this town only: a house that left, or a slot unpinned,
        # takes its picture with it.
        for gone in self.logos.keys() - scene['logos'].keys():
            del self.logos[gone]
        for gone in self.slot_logos.keys() - {slot['id'] for slot in scene['slots'] if slot['id']}:
            del self.slot_logos[gone]
        cr.save()
        self.colour(cr, WALL)
        cr.paint()
        fit = scene['fit']
        cr.translate(fit['left'], fit['top'])
        cr.scale(fit['scale'], fit['scale'])
        cr.rectangle(0, 0, WIDTH, HEIGHT)
        cr.clip()
        day = scene['look'] == 'day'
        self.cell, self.depth = scene['grid']['cell'], scene['grid']['depth']
        # Stacking as on the page: the ground, then everything without a z-index in document order, then the
        # night's fades (z 5), the end signs (z 6) and the typing line (z 40).
        self.background(cr, scene, day)
        self.clock(cr, scene, day)
        self.battery(cr, scene, day)
        for street in scene['streets']:
            self.street(cr, scene, street, day)
        self.pad(cr, day)
        self.hotbar(cr, scene, day)
        self.hint(cr, day)
        for street in scene['streets']:
            if not day:
                self.fades(cr, street)
        for street in scene['streets']:
            self.street_ends(cr, street)
        self.finder(cr, scene, day)
        cr.restore()

    def background(self, cr, scene, day):
        cairo = self.cairo
        if day:
            # The terraces: one gradient down the stage, as street.js's paintTerraces.
            bases = [street['base'] for street in scene['streets']]
            gradient = cairo.LinearGradient(0, 0, 0, HEIGHT)

            def stop(at, colour):
                gradient.add_color_stop_rgb(at / HEIGHT, *rgb(DAY[colour]))

            stop(0, 'sky')
            stop(bases[0] - TREAD, 'sky_low')
            for index, base in enumerate(bases):
                lip = base + ROAD + LIP
                bank_end = bases[index + 1] - TREAD if index + 1 < len(bases) else HEIGHT
                stop(base - TREAD, 'turf')
                stop(lip, 'turf')
                stop(lip, 'bank_edge')
                stop(lip + 2, 'bank_edge')
                stop(lip + 2, 'bank_top')
                stop(bank_end, 'bank')
            cr.set_source(gradient)
            cr.paint()
            return
        self.colour(cr, WALL)
        cr.paint()
        for (cx, cy, rx, ry, colour) in ((0.04 * WIDTH, HEIGHT, 900, 520, (201 / 255, 55 / 255, 44 / 255, 0.10)),
                                         (WIDTH, 0, 1000, 560, (93 / 255, 134 / 255, 179 / 255, 0.11))):
            gradient = cairo.RadialGradient(0, 0, 0, 0, 0, 1)
            gradient.add_color_stop_rgba(0, *colour)
            gradient.add_color_stop_rgba(0.7, *colour[:3], 0)
            matrix = cairo.Matrix(xx=1 / rx, yy=1 / ry, x0=-cx / rx, y0=-cy / ry)
            gradient.set_matrix(matrix)
            cr.set_source(gradient)
            cr.paint()
        for x, y, opacity in scene['stars']:
            self.fill(cr, (x, y, 2, 2), INK, opacity)

    def clock(self, cr, scene, day):
        time_layout = self.layout(cr, scene['clock']['time'], MONO, 64, 500, spacing=-0.04)
        _, height = self.extent(time_layout)
        self.show(cr, time_layout, 64, 40 + (64 - height) / 2, INK, (3, 3, 0.42) if day else None)
        date = self.layout(cr, scene['clock']['date'], TEXT, 13, 600, spacing=0.16, upper=True)
        self.show(cr, date, 64, 114, '#ffffff' if day else INK_3, (1, 1, 0.62) if day else None)

    def battery(self, cr, scene, day):
        power = scene['battery']
        if not power:
            return
        text = self.layout(cr, f'{power["level"]}%', MONO, 14)
        text_width, text_height = self.extent(text)
        box = max(14, text_height)
        right = WIDTH - 64
        self.show(cr, text, right - text_width, 48 + (box - text_height) / 2, '#ffffff' if day else INK_2,
                  (1, 1, 0.62) if day else None)
        shell = (right - text_width - 10 - 30, 48 + (box - 14) / 2, 30, 14)
        x, y, w, h = shell
        line = '#ffffff' if day else INK_3
        if day:
            cr.save()
            cr.set_fill_rule(self.cairo.FILL_RULE_EVEN_ODD)
            self.rounded(cr, (x + 1, y + 1, w, h), 3)
            self.rounded(cr, shell, 3)
            cr.set_source_rgba(*SHADOW, 0.5)
            cr.fill()
            cr.restore()
        self.ring(cr, shell, 3, 1.5, line, outside=False)
        self.fill(cr, (x + 31, y + 4.5, 2.5, 5), line, radius=0.5)
        self.fill(cr, (x + 3, y + 3, 24 * power['level'] / 100, 8), '#ffffff' if day else INK_2, radius=1)
        if power['charging']:
            bolt = self.layout(cr, 'ϟ', TEXT, 12)
            bolt_width, bolt_height = self.extent(bolt)
            self.show(cr, bolt, x + (w - bolt_width) / 2, y + (h - bolt_height) / 2, GOLD_HI, (1, 1, 1))

    def street(self, cr, scene, street, day):
        if day:
            self.road(cr, street, day)
        masked = day and (street['ends']['L']['cut'] or street['ends']['R']['cut'])
        cr.save()
        if masked:
            # By day the houses themselves fade out at a cut end: from EDGE / 2 to EDGE, as the view's mask.
            cr.rectangle(0, street['top'], WIDTH, street['height'])
            cr.clip()
            cr.push_group()
        if day:
            for plots in street['plots']:
                self.plots(cr, street, plots)
        else:
            self.road(cr, street, day)
        self.street_sign(cr, street, day)
        for house in street['houses']:
            self.house(cr, scene, house, day, street['colour'])
        if masked:
            cr.pop_group_to_source()
            self.view_mask(cr, street)
        cr.restore()

    def view_mask(self, cr, street):
        mask = self.cairo.LinearGradient(0, 0, WIDTH, 0)
        cut_left = 0 if street['ends']['L']['cut'] else 1
        cut_right = 0 if street['ends']['R']['cut'] else 1
        for at, alpha in ((0, cut_left), (EDGE / 2, cut_left), (EDGE, 1), (WIDTH - EDGE, 1),
                          (WIDTH - EDGE / 2, cut_right), (WIDTH, cut_right)):
            mask.add_color_stop_rgba(at / WIDTH, 0, 0, 0, alpha)
        cr.mask(mask)

    def road(self, cr, street, day):
        x, y, w, h = street['road']['rect']
        step = 2 * self.cell
        if day:
            self.fill(cr, (x, y, w, h), DAY['paving'])
            joint = street['road']['joint']
            first = joint + step - 1 - math.ceil((joint + step - 1) / step) * step
            cr.set_source_rgba(0, 0, 0, 0.4)
            position = first
            while position < WIDTH:
                if position >= 0:
                    cr.rectangle(position, y, 1, h)
                position += step
            cr.fill()
            self.fill(cr, (x, y + 6, w, 4), street['block'])
            return
        if w <= 0:
            return
        self.fill(cr, (x, y, w, h), NIGHT['road'])
        cr.set_source_rgb(*rgb(WALL))
        position = x + step - 1
        while position < x + w:
            cr.rectangle(position, y, 1, h)
            position += step
        cr.fill()
        self.fill(cr, (x, y, w, 3), mix(rgb(street['block']), rgb(WALL), 0.38))

    def plots(self, cr, street, plots):
        depth = self.depth
        base = street['base']
        self.colour(cr, DAY['plot'])
        for left in plots['slabs']:
            # A plot lies on the ground: its slab is skewed back by the logo's depth.
            cr.move_to(left, base)
            cr.line_to(left + plots['slab'], base)
            cr.line_to(left + plots['slab'] + depth, base - depth)
            cr.line_to(left + depth, base - depth)
            cr.close_path()
        cr.fill()

    def street_sign(self, cr, street, day):
        sign = street['sign']
        name = self.layout(cr, sign['name'], TEXT, 13, 600, spacing=0.16, upper=True)
        detail = self.layout(cr, sign['detail'], MONO, 12)
        (name_width, name_height), (detail_width, detail_height) = self.extent(name), self.extent(detail)
        block = name_height + 5 + detail_height
        if day:
            # The plate is the model's sign box, which the model measured with this painter's text.
            left, _, width, _ = sign['rect']
            top = sign['bottom'] - block - 13
            self.fill(cr, (left, top, width, block + 13), SHADOW + (0.76,), radius=3)
            top += 6
        else:
            top = sign['bottom'] - block
        self.show(cr, name, sign['centre'] - name_width / 2, top, street['colour'])
        self.show(cr, detail, sign['centre'] - detail_width / 2, top + name_height + 5,
                  '#c9c6bd' if day else INK_3)

    def house(self, cr, scene, house, day, colour):
        look = DAY if day else NIGHT
        cr.save()
        if house['dim']:
            left, top, width, height = house['box']
            cr.rectangle(left - 60, top - 20, width + 120, height + 80)
            cr.clip()
            cr.push_group()
        logo_x, logo_y, _ = house['logo']
        self.blit(cr, self.house_logo(scene, house), logo_x, logo_y)
        door, mat = house['door'], house['mat']
        if house['opening']:
            if day:
                self.glow(cr, door, 22, 6, (182 / 255, 107 / 255, 1), 0.6)
                self.ring(cr, door, 0, 2, '#131419')
            else:
                self.glow(cr, door, 26, 8, (182 / 255, 107 / 255, 1), 0.55)
            self.fill(cr, door, '#b66bff')
        elif house['running']:
            if day:
                self.ring(cr, door, 0, 2, '#131419')
            else:
                self.glow(cr, door, 22, 5, rgb(GOLD_HI), 0.42)
            self.gold_door(cr, door)
        if house['running']:
            if day:
                self.ring(cr, mat, 0, 1, SHADOW, 0.55)
            else:
                self.glow(cr, mat, 14, 2, rgb(GOLD_HI), 0.5)
            self.fill(cr, mat, GOLD_HI)
        else:
            self.fill(cr, mat, colour)
        if house['framed']:
            self.frame(cr, house['frame'], day)
        self.house_sign(cr, house, day, look)
        for x, y, alpha in house['puff']:
            self.fill(cr, (x, y, 5, 5), '#c58bff', alpha)
        if house['dim']:
            cr.pop_group_to_source()
            cr.paint_with_alpha(look['hidden'])
        cr.restore()

    def frame(self, cr, frame, day):
        # frame_band in the model is the union of these rings: change both together.
        if day:
            self.ring(cr, frame, 5, 2, SHADOW, 0.82)
            self.ring(cr, frame, 5, 3, GOLD_HI, outside=False)
            x, y, w, h = frame
            self.ring(cr, (x + 3, y + 3, w - 6, h - 6), 2, 1, SHADOW, 0.5, outside=False)
        else:
            self.ring(cr, frame, 5, 2, GOLD, outside=False)

    def gold_door(self, cr, door):
        x, y, w, h = door
        gradient = self.cairo.LinearGradient(0, y, 0, y + h)
        for at, colour in ((0, '#ffe7a6'), (0.55, '#e9b04a'), (1, '#b9791e')):
            gradient.add_color_stop_rgb(at, *rgb(colour))
        cr.rectangle(x, y, w, h)
        cr.set_source(gradient)
        cr.fill()

    def house_sign(self, cr, house, day, look):
        sign = house['sign']
        lit = house['hover'] or house['running'] or house['framed'] or house['match']
        size = sign['name_size']
        inner = sign['width'] - 12 if day else sign['width']
        name = self.layout(cr, house['name'], TEXT, size, 500, width=inner, lines=2, align='center')
        single = self.layout(cr, 'X', TEXT, size, 500)
        _, line = self.extent(single)
        name.set_line_spacing(1.1 * size / line)
        short = self.layout(cr, house['short'], MONO, 12)
        lines = name.get_line_count()
        short_width, short_height = self.extent(short)
        block = lines * 1.1 * size + 1 + short_height
        centre = sign['centre']
        top = sign['bottom'] - block
        if day:
            bottom_pad = 4 if house['running'] else 2
            top -= bottom_pad
            # A plate shrinks to its text, up to the sign's width; a name that wraps takes the whole width. The model
            # measured it (sign['painted']) for the sign's hit box.
            width = sign['painted']
            plate = (centre - width / 2, top, width, block + bottom_pad)
            self.fill(cr, plate, SHADOW + ((0.88 if lit else 0.5),), radius=3)
            if house['running']:
                cr.save()
                self.rounded(cr, plate, 3)
                cr.clip()
                self.fill(cr, (plate[0], plate[1] + plate[3] - 2, width, 2), GOLD_HI)
                cr.restore()
        self.show(cr, name, centre - inner / 2, top + (1.1 * size - line) / 2, INK if lit else look['sign_name'])
        self.show(cr, short, centre - short_width / 2, top + lines * 1.1 * size + 1,
                  GOLD_HI if lit else look['sign_short'])

    def pad(self, cr, day):
        if day:
            self.fill(cr, (912, FLOOR - 9, 96, 18), DAY['paving'])
        else:
            self.fill(cr, (0, FLOOR, WIDTH, 1), LINE)
        gradient = self.cairo.LinearGradient(953, FLOOR - 7, 967, FLOOR + 7)
        for at, colour in ((0, GOLD_HI), (0.55, GOLD), (1, '#8c6a2c')):
            gradient.add_color_stop_rgb(at, *rgb(colour))
        cr.rectangle(953, FLOOR - 7, 14, 14)
        cr.set_source(gradient)
        cr.fill()

    def hotbar(self, cr, scene, day):
        bar = (BAR_LEFT, BAR_TOP, BAR_WIDTH, BAR_HEIGHT)
        self.glow(cr, bar, 40, 0, (0, 0, 0), 0.5, dy=18)
        gradient = self.cairo.LinearGradient(0, BAR_TOP, 0, BAR_TOP + BAR_HEIGHT)
        gradient.add_color_stop_rgb(0, *rgb('#17161a'))
        gradient.add_color_stop_rgb(1, *rgb('#101013'))
        self.rounded(cr, bar, 12)
        cr.set_source(gradient)
        cr.fill()
        self.ring(cr, bar, 12, 1, LINE, outside=False)
        cr.save()
        self.rounded(cr, (BAR_LEFT + 1, BAR_TOP + 1, BAR_WIDTH - 2, BAR_HEIGHT - 2), 11)
        cr.clip()
        self.fill(cr, (BAR_LEFT + 1, BAR_TOP + 1, BAR_WIDTH - 2, 1), (1, 1, 1), 0.05)
        cr.restore()
        for slot in scene['slots']:
            x, y, w, h = slot['rect']
            if slot['hover']:
                y -= 2
            self.fill(cr, (x, y, w, h), '#0a0a0c', radius=7)
            border = GOLD_HI if slot['opening'] else GOLD if slot['hover'] else '#1f1e22'
            self.ring(cr, (x, y, w, h), 7, 1, border, outside=False)
            if slot['id']:
                self.blit(cr, self.slot_logo(scene, slot['id']), x + 8, y + 8, 0.25 if slot['dim'] else 1)
            if slot['running']:
                mark = (x + 25, y + 59, 14, 2)
                self.glow(cr, mark, 8, 0, rgb(GOLD), 1)
                self.fill(cr, mark, GOLD_HI, radius=1)
            number = self.layout(cr, str(slot['index'] + 1), MONO, 12)
            number_width, number_height = self.extent(number)
            self.show(cr, number, x + (w - number_width) / 2, slot['rect'][1] + h + 25 - number_height,
                      '#ffffff' if day else INK_3, (1, 1, 0.62) if day else None)

    def hint(self, cr, day):
        hint = self.layout(cr, HINT, TEXT, 12, 600, spacing=0.16, upper=True)
        width, height = self.extent(hint)
        self.show(cr, hint, WIDTH - 64 - width, HEIGHT - 44 - height, '#ffffff' if day else INK_3,
                  (1, 1, 0.62) if day else None)

    def fades(self, cr, street):
        # At night a cut end fades into the wall over 120 pixels, solid for the first 15 %.
        for side in 'LR':
            if not street['ends'][side]['cut']:
                continue
            left = 0 if side == 'L' else WIDTH - 120
            gradient = self.cairo.LinearGradient(left, 0, left + 120, 0)
            wall = rgb(WALL)
            stops = ((0, 1), (0.15, 1), (1, 0)) if side == 'L' else ((0, 0), (0.85, 1), (1, 1))
            for at, alpha in stops:
                gradient.add_color_stop_rgba(at, *wall, alpha)
            cr.rectangle(left, street['top'], 120, street['height'])
            cr.set_source(gradient)
            cr.fill()

    def street_ends(self, cr, street):
        for end in street['ends'].values():
            if not end['cut']:
                continue
            rect = end['rect']
            self.fill(cr, rect, (10 / 255, 10 / 255, 12 / 255, 0xf0 / 255), radius=6)
            self.ring(cr, rect, 6, 1, street['colour'], 1 if end['hover'] else 0.45, outside=False)
            label = self.layout(cr, end['label'], MONO, 14)
            width, height = self.extent(label)
            self.show(cr, label, rect[0] + (rect[2] - width) / 2, rect[1] + (rect[3] - height) / 2, street['colour'])

    def finder(self, cr, scene, day):
        finder = scene['finder']
        x, y, w, h = finder['rect']
        dark = finder['typing'] or finder['message']
        if dark:
            self.fill(cr, finder['rect'], (10 / 255, 10 / 255, 12 / 255, 0xf2 / 255), radius=8)
            self.ring(cr, finder['rect'], 8, 1, GOLD_EDGE, outside=False)
        elif day:
            self.fill(cr, finder['rect'], SHADOW + (0.6,), radius=8)
        middle = y + h / 2
        left = x + 1 + 14
        slash = self.layout(cr, '/', MONO, 18)
        slash_width, slash_height = self.extent(slash)
        self.show(cr, slash, left, middle - slash_height / 2, GOLD)
        left += slash_width + 1
        if finder['query']:
            query = self.layout(cr, finder['query'], MONO, 18, width=0.45 * (w - 30), lines=1)
            query.set_wrap(self.Pango.WrapMode.CHAR)
            query_width, query_height = self.extent(query)
            query_width = self.ink_width(query)
            self.show(cr, query, left, middle - query_height / 2, INK)
            left += query_width
        left += 2
        if finder['caret']:
            self.fill(cr, (left, middle - 10, 9, 20), INK)
        left += 9
        colour = GOLD_HI if finder['message'] else GOLD if finder['typing'] else '#d6d3ca' if day else INK_3
        right = x + w - 1 - 14
        if finder['typing']:
            room = right - left - 24
            hint = self.layout(cr, finder['hint'], TEXT, 14, width=room, lines=1, align='right')
            _, hint_height = self.extent(hint)
            self.show(cr, hint, right - room, middle - hint_height / 2, colour)
        else:
            left += 14
            hint = self.layout(cr, finder['hint'], TEXT, 14, width=right - left, lines=1)
            _, hint_height = self.extent(hint)
            self.show(cr, hint, left, middle - hint_height / 2, colour)
        if not finder['list']:
            return
        self.fill(cr, finder['list'], (15 / 255, 15 / 255, 18 / 255, 0xf2 / 255), radius=10)
        self.ring(cr, finder['list'], 10, 1, LINE, outside=False)
        lx, ly, lw, _ = finder['list']
        head = self.layout(cr, finder['heading'], TEXT, 11, 600, spacing=0.16, upper=True)
        self.show(cr, head, lx + 9 + 8, ly + 9 + 4, INK_3)
        for row in finder['rows']:
            rx, ry, rw, rh = row['rect']
            lit = row['framed'] or row['hover']
            if lit:
                self.fill(cr, row['rect'], '#2a2519', radius=6)
            self.fill(cr, (rx + 8, ry + 6, 24, 24), LINE, radius=3)
            icon = self.icons.get(row['id']) if row['has_icon'] else None
            if icon is not None:
                cr.save()
                cr.translate(rx + 8, ry + 6)
                cr.scale(24 / ICON_SIZE, 24 / ICON_SIZE)
                cr.set_source_surface(icon, 0, 0)
                cr.get_source().set_filter(self.cairo.FILTER_GOOD)
                cr.paint()
                cr.restore()
            # Both columns are bounded: past the room, each shrinks with its width and ends in an ellipsis (53c).
            name_width, kind_width = row_columns(self.extent(self.layout(cr, row['name'], TEXT, 15))[0],
                                                 self.extent(self.layout(cr, row['kind'], TEXT, 12))[0],
                                                 rw - 8 - 24 - 12 - 12 - 8)
            kind = self.layout(cr, row['kind'], TEXT, 12, width=kind_width, lines=1)
            _, kind_height = self.extent(kind)
            self.show(cr, kind, rx + rw - 8 - kind_width, ry + (rh - kind_height) / 2, INK_3)
            name = self.layout(cr, row['name'], TEXT, 15, width=name_width, lines=1)
            _, name_height = self.extent(name)
            self.show(cr, name, rx + 8 + 24 + 12, ry + (rh - name_height) / 2, '#fff4d4' if lit else INK)
