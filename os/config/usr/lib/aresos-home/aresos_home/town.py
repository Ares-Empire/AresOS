"""The hub's town model, geometry and input state."""

from datetime import datetime
import math
import random
import re
import time
import unicodedata

from .finder import catalogue_index, search
from .helper import UNAVAILABLE


# ---------------------------------------------------------------------------------------------------------------
# The layout model. Pure Python without GTK: explicit inputs in, where everything goes out. Every number and rule
# comes from 53c's page (street.js, home.js, logo.js and home.css), which this replaces.

LOOK = 'day'
WIDTH, HEIGHT = 1920, 1080
MID, ROAD, EDGE, FLOOR = WIDTH // 2, 16, 40, 948
TREAD, LIP = 14, 4
GROUPS = (
    dict(key='internet', name='Internet', direction='north', colour='#3AB3DA', block='#2a8fce'),
    dict(key='games', name='Games', direction='east', colour='#FF6257', block='#b3302c'),
    dict(key='work_media', name='Work & Media', direction='west', colour='#C774F2', block='#7a2cb8'),
    dict(key='system_tools', name='System & Tools', direction='south', colour='#FED83D', block='#e9ae1d'),
)
OFFLINE = UNAVAILABLE['message']
HINT = 'Click opens · 1 to 9 the hotbar · type to find'
ARROWS = {'ArrowLeft': (-1, 0), 'ArrowRight': (1, 0), 'ArrowUp': (0, -1), 'ArrowDown': (0, 1)}
WEEKDAYS = ('Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday')
MONTHS = ('January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October',
          'November', 'December')
PLACE = re.compile(r'([NEWS])(0|[1-9][0-9]?)([LR])(0|[1-9][0-9]?)')
SLOT, SLOT_GAP, BAR_PAD = 64, 6, 6
BAR_WIDTH, BAR_HEIGHT = 9 * SLOT + 8 * SLOT_GAP + 2 * BAR_PAD + 2, SLOT + 2 * BAR_PAD + 2
BAR_LEFT, BAR_TOP = MID - BAR_WIDTH // 2, 966
FINDER_LEFT, FINDER_WIDTH, FINDER_BOTTOM, LINE_HEIGHT = 50, 480, HEIGHT - 30, 44
ROW_HEIGHT, LIST_HEAD = 36, 24
# The end signs hold monospaced text (JetBrains Mono advances 0.6 em, less body's -0.01 em spacing).
MONO_ADVANCE = 0.59


# Text whose painted width sets a hit box or a column: (family, size, weight, letter spacing in em, upper case). The
# fonts are named here because the model asks the painter's measure for these widths.
TEXT, MONO = 'Space Grotesk,sans-serif', 'JetBrains Mono,monospace'
STREET_NAME, STREET_DETAIL, SHORT = (TEXT, 13, 600, 0.16, True), (MONO, 12, 400, -0.01, False), (MONO, 12, 400, -0.01,
                                                                                                   False)
# Night's cut ends fade into the wall over 120 px, solid for the first 15 %: nothing shows there.
NIGHT_FADE, NIGHT_SOLID = 120, 18


def house_name_style(size):
    return (TEXT, size, 500, -0.01, False)


def estimate_width(text, style):
    """A text's width without the painter (the model's own tests): monospace advances 0.6 em, the rest about 0.62."""
    family, size, _weight, spacing, _upper = style
    return len(text) * size * ((0.6 if family == MONO else 0.62) + spacing)


def js_round(value):
    """JavaScript's Math.round: halves go up."""
    return math.floor(value + 0.5)


def street_frame(day):
    """The top of the first street and the height of each."""
    return (126, 202) if day else (150, 196)


def place_index(place, letter):
    # Each row adds one place per side. Interleave the sides to assign temporary places in the world's order.
    fields = PLACE.fullmatch(place) if isinstance(place, str) else None
    if not fields or fields[1] != letter:
        return -1
    row, side, column = int(fields[2]), fields[3], int(fields[4])
    # The world's Place supports rows 0-63, with columns 0 through the row number.
    return row * (row + 1) + 2 * column + (side == 'R') if row < 64 and column <= row else -1


def decode_cells(code, palette):
    """The wire starts at the top of the face; the logo is drawn from the ground up (row 0 is the bottom)."""
    return [['door' if row < 3 and column in (5, 6) else palette.get(code[(11 - row) * 12 + column])
             for column in range(12)] for row in range(12)]


def town_grid(houses, day):
    streets = []
    for group in GROUPS:
        placed = [(app, place_index(app.get('place'), group['direction'][0].upper()))
                  for app in houses if app['group'] == group['key']]
        following = max([-1] + [index for _, index in placed]) + 1
        spots = []
        for app, index in placed:
            if index < 0:
                index, following = following, following + 1
            spots.append(dict(app=app, side='R' if index % 2 else 'L', slot=index // 2))
        streets.append(spots)
    slots = max([1] + [spot['slot'] + 1 for spots in streets for spot in spots])
    fit = (MID - EDGE) / (14 * slots + 13) if day else (MID - 100 - EDGE) / (14.6 * slots)
    cell = max(7, min(10, math.floor(fit)))
    pitch, gap = (14 * cell, 30 * cell) if day else (js_round(14.6 * cell), 200)
    size, depth = 12 * cell, js_round(cell * 0.9)
    cols = math.floor(((MID - EDGE) / cell - 13) / 14)
    for spots in streets:
        for spot in spots:
            spot['x'] = (MID - gap // 2 - spot['slot'] * pitch - size if spot['side'] == 'L'
                         else MID + gap // 2 + spot['slot'] * pitch)
    return dict(streets=streets, cell=cell, pitch=pitch, gap=gap, size=size, depth=depth, cols=cols)


def snap(offset, pitch, day):
    """By day a street rests on the grid: whole columns only."""
    if not day or offset == 0:
        return offset
    return int(math.copysign(math.ceil(abs(offset) / pitch) * pitch, offset))


def street_range(xs, size, pitch, day):
    return (snap(min(0, WIDTH - EDGE - max([MID] + [x + size for x in xs])), pitch, day),
            snap(max(0, EDGE - min([MID] + xs)), pitch, day))


def clamp(value, bounds):
    return max(bounds[0], min(bounds[1], js_round(value)))


def follow(spots, size, pitch, day, bounds, offset, by_hand, framed):
    """Where a street slides to show the framed house; without one it stays where the hand left it, or comes home."""
    spot = next((spot for spot in spots if spot['app']['id'] == framed), None)
    if spot is None:
        return clamp(offset if by_hand else 0, bounds)
    # Snap into the visible interval. Rounding away from zero alone can overshoot after a hand slide.
    low, high = EDGE - spot['x'], WIDTH - EDGE - size - spot['x']
    if not day:
        value = min(max(offset, low), high)
    elif offset < low:
        value = math.ceil(low / pitch) * pitch
    elif offset > high:
        value = math.floor(high / pitch) * pitch
    else:
        value = offset
    return clamp(value, bounds)


def hidden(spots, size, offset, side):
    if side == 'L':
        return [spot for spot in spots if spot['x'] + offset < EDGE / 2]
    return [spot for spot in spots if spot['x'] + offset + size > WIDTH - EDGE / 2]


def star_field():
    """53c's 90 stars: a fixed generator, so the sky is the same every night."""
    seed, stars = 44, []

    def following():
        nonlocal seed
        seed = (seed * 1664525 + 1013904223) & 0xffffffff
        return seed / 4294967296

    for _ in range(90):
        x = js_round(following() * 1916)
        y = js_round(following() * 900)
        stars.append([x, y, round(0.1 + following() * 0.35, 2)])
    return stars


STARS = star_field()


def hint_text(online, error, target, query):
    if not online:
        return OFFLINE
    if error:
        return error
    if target:
        return f'Enter opens {target["name"]}'
    return 'Nothing with that name' if query else 'Type a name to find an app'


def inside(rect, x, y):
    left, top, width, height = rect
    return left <= x < left + width and top <= y < top + height


def in_polygon(corners, x, y):
    """Whether a point lies in a polygon, half-open as inside() is: its left and top edges in, its right and bottom
    ones out."""
    result = False
    for (x1, y1), (x2, y2) in zip(corners, corners[1:] + corners[:1]):
        if (y1 > y) != (y2 > y) and x < x1 + (y - y1) * (x2 - x1) / (y2 - y1):
            result = not result
    return result


def inside_rounded(rect, radius, x, y):
    """Whether a point lies in a box with rounded corners, as Painter.rounded draws it."""
    left, top, width, height = rect
    if not inside(rect, x, y):
        return False
    radius = min(radius, width / 2, height / 2)
    nearest_x = min(max(x, left + radius), left + width - radius)
    nearest_y = min(max(y, top + radius), top + height - radius)
    return (x - nearest_x) ** 2 + (y - nearest_y) ** 2 <= radius ** 2


def logo_shapes(cells, cell, depth):
    """logo.js's painted parts in painting order, in the logo picture's own coordinates: the face from the ground up
    (row 0 is the bottom), each block's top and side reaching back by depth where no block stands on or beside it,
    drawn before every face. Yields (part, u, v, corners). The painter fills exactly these, and a click or hover
    counts only inside them: the picture's corners and empty cells are transparent."""
    def solid(u, v):
        return 0 <= u < 12 and 0 <= v < 12 and cells[v][u] is not None

    blocks = [(u, v, u * cell, depth + (11 - v) * cell) for v in range(12) for u in range(12) if solid(u, v)]
    if depth:
        for u, v, x, y in blocks:
            if not solid(u, v + 1):
                yield 'top', u, v, ((x, y), (x + cell, y), (x + cell + depth, y - depth), (x + depth, y - depth))
            if not solid(u + 1, v):
                yield 'side', u, v, ((x + cell, y), (x + cell, y + cell), (x + cell + depth, y + cell - depth),
                                     (x + cell + depth, y - depth))
    for u, v, x, y in blocks:
        yield 'face', u, v, ((x, y), (x + cell, y), (x + cell, y + cell), (x, y + cell))


def frame_band(frame, day):
    """The framed house's painted ring as Painter.frame draws it: (outer box, its radius, hole, its radius). By day
    a 2 px shadow outside the box, a 3 px gold border and a 1 px line inside it; by night a 2 px gold border."""
    x, y, w, h = frame
    if day:
        return [x - 2, y - 2, w + 4, h + 4], 7, [x + 4, y + 4, w - 8, h - 8], 1
    return [x, y, w, h], 5, [x + 2, y + 2, w - 4, h - 4], 3


def build_scene(inputs):
    """The whole home for one set of inputs. Coordinates are on the 1920 x 1080 stage; 'fit' maps it to the window."""
    look = inputs['look']
    day = look == 'day'
    measure = inputs.get('measure') or estimate_width
    width, height = inputs['size']
    scale = min(width / WIDTH, height / HEIGHT)
    fit = dict(scale=scale, left=(width - WIDTH * scale) / 2, top=(height - HEIGHT * scale) / 2)
    home = inputs['home']
    houses = [dict(app, mine=True, cells=decode_cells(app['cells'], home['palette'])) for app in home['apps']]
    by_id = catalogue_index(inputs['programs'], houses)
    query = inputs['query']
    order = search(by_id, query)
    matches = None if order is None else set(order)
    best = None if inputs.get('best_cleared') or not order else order[0]
    selected = inputs.get('selected')
    if selected not in by_id or (matches is not None and selected not in matches):
        selected = None
    framed = selected or best
    running, opening, hover = set(inputs['running']), set(inputs['opening']), inputs.get('hover')
    online = inputs['online']
    grid = town_grid(houses, day)
    cell, pitch, gap, size, depth = (grid[key] for key in ('cell', 'pitch', 'gap', 'size', 'depth'))
    top, street_height = street_frame(day)
    streets = []
    for index, (group, spots) in enumerate(zip(GROUPS, grid['streets'])):
        key = group['key']
        street_top = top + index * street_height
        base = street_top + street_height - ROAD
        xs = [spot['x'] for spot in spots]
        bounds = street_range(xs, size, pitch, day)
        by_hand = bool(inputs['by_hand'].get(key))
        offset = clamp(inputs['offsets'].get(key, 0), bounds)
        # The street is drawn where its glide has got to; its rules (ends, frame, target) use where it comes to rest.
        shift = (inputs.get('current') or {}).get(key, offset)
        far = {side: max([-1] + [spot['slot'] for spot in spots if spot['side'] == side]) for side in 'LR'}
        margin = cell // 2
        plots = []
        if day:
            # A plot for every column, so a free place is a free plot and all streets are equally long.
            for side in 'LR':
                count = max(grid['cols'], far[side] + 1)
                first = MID - gap // 2 - (count - 1) * pitch - size if side == 'L' else MID + gap // 2
                left = first - margin + shift
                plots.append(dict(side=side, count=count, left=left, width=(count - 1) * pitch + size + 2 * margin,
                                  slab=size + 2 * margin, slabs=[left + k * pitch for k in range(count)]))
            # The road runs from edge to edge and stands still when its street slides.
            road = dict(rect=[0, base, WIDTH, ROAD], joint=(MID - gap // 2) % (2 * cell), slides=False)
        else:
            start = MID - gap // 2 - (0 if far['L'] < 0 else far['L'] * pitch + size + 2 * cell)
            end = MID + gap // 2 + (0 if far['R'] < 0 else far['R'] * pitch + size + 2 * cell)
            road = dict(rect=[start + shift, base, end - start, ROAD], joint=start + shift, slides=True)
        sign_bottom = base - js_round(size * 0.42)
        detail = f'{group["direction"]} · {len(spots)}'
        # The sign is as wide as its text (by day with its plate's 12 px each side), and only that takes a click.
        sign_width = max(measure(group['name'], STREET_NAME), measure(detail, STREET_DETAIL)) + (24 if day else 0)
        sign = dict(centre=MID + shift, bottom=sign_bottom, name=group['name'], detail=detail,
                    rect=[MID + shift - sign_width / 2, sign_bottom - (51 if day else 38), sign_width,
                          51 if day else 38])
        ends, view = {}, [0, WIDTH]
        for side in 'LR':
            gone = hidden(spots, size, offset, side)
            count = len([spot for spot in gone if spot['app']['id'] in matches]) if matches is not None else len(gone)
            label = f'‹ {count}' if side == 'L' else f'{count} ›'
            box = max(46, js_round(MONO_ADVANCE * 14 * len(label)) + 22)
            ends[side] = dict(cut=bool(gone), count=count, hidden=len(gone), label=label,
                              hover=hover == f'end:{key}:{side}',
                              title=(f'{count} matching out of {len(gone)} hidden houses' if matches is not None
                                     else f'{count} hidden houses'),
                              rect=[10 if side == 'L' else WIDTH - 10 - box, base + ROAD - js_round(size / 2) - 32,
                                    box, 32])
            if gone:
                # Where a cut end hides houses: by day the view's mask is clear up to EDGE / 2, at night the wall.
                hide = EDGE / 2 if day else NIGHT_SOLID
                view[0 if side == 'L' else 1] = hide if side == 'L' else WIDTH - hide
        drawn = []
        puffs = inputs.get('puffs') or {}
        for spot in spots:
            app = spot['app']
            app_id, left = app['id'], spot['x'] + shift
            puff = puffs.get(app_id)
            name_size = 14 if cell >= 9 else 13
            # The sign's painted width: the plate shrinks to its text (by day with 6 px each side), up to the sign.
            painted = min(max(measure(app['name'], house_name_style(name_size)), measure('/' + app['short'], SHORT))
                          + (12 if day else 0), pitch - 6)
            states = dict(running=app_id in running, opening=app_id in opening,
                          dim=matches is not None and app_id not in matches,
                          match=matches is not None and app_id in matches, framed=app_id == framed,
                          hover=hover == f'house:{app_id}')
            drawn.append(dict(
                id=app_id, name=app['name'], short='/' + app['short'], side=spot['side'], slot=spot['slot'],
                x=spot['x'], left=left, base=base, cell=cell, size=size, depth=depth,
                box=[left, base - (size + depth + 54), size, size + depth + 54],
                logo=[left, base - size - depth, size + depth],
                door=[left + 5 * cell, base - 3 * cell, 2 * cell, 3 * cell],
                mat=[left + 5 * cell, base, 2 * cell, (16 if states['running'] else 6) if day else 3],
                frame=[left - 7, base - size - 7, size + 14, size + 14],
                sign=dict(centre=left + size / 2, bottom=base - (size + depth + 3), width=pitch - 6,
                          name_size=name_size, painted=painted),
                lit=states['hover'] or states['running'] or states['framed'] or states['match'] or states['opening'],
                # 53c's purple puff: 5 px squares from the door, rising and fading over 0.6 s.
                puff=[[left + (4.5 + across * 2) * cell + dx * puff['progress'],
                       base - (1 + up * 2) * cell - 5 + dy * puff['progress'], 1 - puff['progress']]
                      for across, up, dx, dy in puff['particles']] if puff else [],
                **states))
        streets.append(dict(
            key=key, name=group['name'], colour=group['colour'], block=group['block'], top=street_top,
            height=street_height, base=base, offset=offset, shift=shift, by_hand=by_hand, range=list(bounds),
            target=follow(spots, size, pitch, day, bounds, offset, by_hand, framed), plots=plots, road=road,
            sign=sign, ends=ends, view=view, houses=drawn, visible=[spot['app']['id'] for spot in spots
                                                        if EDGE <= spot['x'] + offset <= WIDTH - EDGE - size]))
    pinned = {}
    for app in houses:
        if isinstance(app.get('slot'), int):
            pinned[app['slot']] = app
    slots = []
    for index in range(9):
        app = pinned.get(index)
        app_id = app['id'] if app else None
        slots.append(dict(index=index, id=app_id, name=app['name'] if app else None,
                          rect=[BAR_LEFT + 1 + BAR_PAD + index * (SLOT + SLOT_GAP), BAR_TOP + 1 + BAR_PAD, SLOT, SLOT],
                          running=app_id in running, opening=app_id in opening,
                          dim=bool(app) and matches is not None and app_id not in matches,
                          hover=bool(app) and hover == f'slot:{index}'))
    others = [by_id[app_id] for app_id in order or () if not by_id[app_id].get('mine')]
    rows = []
    list_rect = None
    if query and others:
        shown = others[:5]
        list_height = 2 + 16 + LIST_HEAD + len(shown) * (ROW_HEIGHT + 2)
        list_top = FINDER_BOTTOM - LINE_HEIGHT - 8 - list_height
        list_rect = [FINDER_LEFT, list_top, FINDER_WIDTH, list_height]
        for index, app in enumerate(shown):
            rows.append(dict(id=app['id'], name=app['name'], kind=app.get('generic_name') or '',
                             has_icon=bool(app.get('has_icon')), framed=app['id'] == framed,
                             hover=hover == f'row:{app["id"]}',
                             rect=[FINDER_LEFT + 9, list_top + 9 + LIST_HEAD + 2 + index * (ROW_HEIGHT + 2),
                                   FINDER_WIDTH - 18, ROW_HEIGHT]))
    target = by_id.get(framed)
    error = inputs.get('error') or ''
    finder = dict(query=query, typing=bool(query), caret=bool(query) and inputs.get('caret', True),
                  hint=hint_text(online, error, target, query),
                  message=not online or bool(error), rect=[FINDER_LEFT, FINDER_BOTTOM - LINE_HEIGHT, FINDER_WIDTH,
                                                          LINE_HEIGHT],
                  list=list_rect, heading=(f'All programs · {len(others)}' if len(others) > 5 else 'All programs')
                  if rows else None, rows=rows)
    now = inputs['clock']
    # Hits in stacking order, top first: the finder (z 40) with its rows over its own plates, the end signs (z 6),
    # the hotbar, then each street's houses and its sign. A plate takes the click and opens nothing.
    hits = [dict(kind='row', id=row['id'], rect=row['rect']) for row in rows]
    if list_rect:
        hits.append(dict(kind='chrome', rect=list_rect))
    if day or finder['typing'] or finder['message']:
        hits.append(dict(kind='chrome', rect=finder['rect']))
    for street in streets:
        hits += [dict(kind='end', key=street['key'], side=side, rect=end['rect'])
                 for side, end in street['ends'].items() if end['cut']]
    hits += [dict(kind='slot', id=slot['id'], index=slot['index'], rect=slot['rect']) for slot in slots if slot['id']]
    hits.append(dict(kind='chrome', rect=[BAR_LEFT, BAR_TOP, BAR_WIDTH, BAR_HEIGHT]))
    for street in reversed(streets):
        low, high = street['view']
        for house in reversed(street['houses']):
            sign, (logo_left, logo_top, logo_size) = house['sign'], house['logo']
            # The painted parts: the logo's blocks with their tops and sides (logo_shapes), the mat, the sign's
            # plate (or text) and, while framed, the frame's ring. The transparent rest of the house's column, the
            # logo picture's empty corners and cells, and the inside of the frame take no click. Each rect bounds
            # its part; a 'logo' or 'band' narrows it to the painted shape.
            parts = [([logo_left, logo_top, logo_size, logo_size],
                      dict(logo=[logo_left, logo_top, house['cell'], house['depth']])),
                     (house['mat'], {}),
                     ([sign['centre'] - sign['painted'] / 2, house['box'][1], sign['painted'],
                       sign['bottom'] - house['box'][1]], {})]
            if house['framed']:
                band = frame_band(house['frame'], day)
                parts.append((band[0], dict(band=band)))
            for (part_left, part_top, part_width, part_height), shape in parts:
                # Only the part the view shows: a cut end's mask or wall hides the rest.
                right, part_left = min(part_left + part_width, high), max(part_left, low)
                if right > part_left:
                    hits.append(dict(kind='house', id=house['id'], rect=[part_left, part_top, right - part_left,
                                                                          part_height], **shape))
        hits.append(dict(kind='sign', key=street['key'], rect=street['sign']['rect']))
    return dict(
        look=look, size=[width, height], fit=fit, grid={key: grid[key] for key in ('cell', 'pitch', 'gap', 'size',
                                                                                     'depth', 'cols')},
        online=online, query=query, best=best, selected=selected, framed=framed,
        matches=order, streets=streets, slots=slots, finder=finder,
        logos={app['id']: app['cells'] for app in houses},
        clock=dict(time=f'{now.hour:02}:{now.minute:02}',
                   date=f'{WEEKDAYS[now.weekday()]} {now.day} {MONTHS[now.month - 1]}'),
        battery=inputs.get('battery'),
        stars=[[x, y, opacity] for (x, y, _), opacity in zip(STARS, inputs.get('stars') or [s[2] for s in STARS])]
        if not day else [],
        hits=hits)


def hover_key(hit):
    """The hover input for a hit: house:<id>, slot:<index>, row:<id>, end:<street>:<side> or sign:<street>."""
    if hit is None or hit['kind'] == 'chrome':
        return None
    if hit['kind'] == 'slot':
        return f'slot:{hit["index"]}'
    if hit['kind'] == 'end':
        return f'end:{hit["key"]}:{hit["side"]}'
    if hit['kind'] == 'sign':
        return f'sign:{hit["key"]}'
    return f'{hit["kind"]}:{hit["id"]}'


def ease_out(progress):
    """CSS ease-out, cubic-bezier(0, 0, 0.58, 1), at a progress from 0 to 1."""
    if progress <= 0:
        return 0.0
    if progress >= 1:
        return 1.0
    low, high = 0.0, 1.0
    for _ in range(30):   # solve x(t) = progress; x is monotonic in t
        t = (low + high) / 2
        x = 3 * (1 - t) * t * t * 0.58 + t ** 3
        low, high = (t, high) if x < progress else (low, t)
    t = (low + high) / 2
    return 3 * (1 - t) * t * t + t ** 3


def hit_test(scene, x, y):
    """The topmost painted thing under a window point, or None. The painter clips to the stage, so a point in the
    window's margin around it hits nothing; a 'chrome' hit is a plate that takes the click and does nothing."""
    fit = scene['fit']
    x, y = (x - fit['left']) / fit['scale'], (y - fit['top']) / fit['scale']
    if not inside((0, 0, WIDTH, HEIGHT), x, y):
        return None
    return next((hit for hit in scene['hits'] if painted(hit, scene['logos'], x, y)), None)


def painted(hit, logos, x, y):
    """Whether a hit region holds a stage point: inside its rect, and for a logo or a frame inside its painted
    shape. logos: the scene's cells by house id."""
    if not inside(hit['rect'], x, y):
        return False
    if 'logo' in hit:
        left, top, cell, depth = hit['logo']
        return any(in_polygon(corners, x - left, y - top)
                   for *_, corners in logo_shapes(logos[hit['id']], cell, depth))
    if 'band' in hit:
        outer, outer_radius, hole, hole_radius = hit['band']
        return inside_rounded(outer, outer_radius, x, y) and not inside_rounded(hole, hole_radius, x, y)
    return True


class Town:
    """The home's state between helper updates and input, as 53c's home.js kept it. No GTK here: timers, opening
    and redraws come in as callables."""

    GLIDE, PUFF, BLINK, BLINKS = 0.3, 0.6, 550, 10

    def __init__(self, look, home, *, now=datetime.now, schedule=None, cancel=None, opener=None, changed=None,
                 motion=None, clock=time.monotonic, measure=None):
        self.look, self.home, self.measure = look, home, measure
        self.programs, self.running, self.online, self.battery = [], [], False, None
        self.query, self.selected, self.best_cleared, self.error, self.hover = '', None, False, '', None
        self.opening, self.offsets, self.by_hand = set(), {}, {}
        self.stars = [star[2] for star in STARS]
        self.input_revision = self.launch_revision = 0
        self.error_timer = None
        self.now = now
        self.schedule = schedule or (lambda _ms, _callback: None)
        self.cancel = cancel or (lambda _handle: None)
        self.opener = opener or (lambda _app_id, callback: callback(UNAVAILABLE))
        self.changed = changed or (lambda _reason='state': None)
        self.size = (WIDTH, HEIGHT)
        # Motion: each street's drawn offset glides to its resting one; motion() asks for frames, and without it
        # (the model's own tests) everything jumps to its end. clock() shares the frame clock's time base.
        self.motion, self.clock = motion, clock
        self.current, self.glides, self.puffs = {}, {}, {}
        self.caret, self.caret_timer = True, None

    def inputs(self, size=None):
        return dict(look=self.look, size=list(size or self.size), home=self.home, programs=self.programs,
                    running=list(self.running), online=self.online, query=self.query, selected=self.selected,
                    best_cleared=self.best_cleared, offsets=dict(self.offsets), by_hand=dict(self.by_hand),
                    hover=self.hover, opening=sorted(self.opening), error=self.error, clock=self.now(),
                    battery=self.battery, stars=list(self.stars), current=dict(self.current),
                    puffs={app_id: dict(progress=ease_out(puff['progress']), particles=puff['particles'])
                           for app_id, puff in self.puffs.items()}, caret=self.caret, measure=self.measure)

    def scene(self, size=None):
        if size is not None:
            self.size = tuple(size)
        return build_scene(self.inputs())

    def apply(self, state, events):
        """Take the helper's state, as the page's apply() did."""
        if 'home' in events:
            # A street slid by hand keeps its place in whole columns (by day) or pixels (by night).
            pitch = self.scene()['grid']['pitch']
            columns = {key: offset / pitch for key, offset in self.offsets.items() if self.by_hand.get(key)}
            self.home = state['home']
            pitch = self.scene()['grid']['pitch']
            self.offsets = {key: value * pitch if self.look == 'day' else self.offsets[key]
                            for key, value in columns.items()}
            self.by_hand = {key: True for key in columns}
        if 'programs' in events:
            self.programs = state['programs']
        if 'home' in events or 'programs' in events:
            self.search()
        if 'running' in events:
            self.running = list(state['running'])
        if 'status' in events:
            self.battery = state['status'].get('battery')
        if 'helper' in events:
            was_online, self.online = self.online, state['helper']
            if self.online and not was_online:
                self.clear_error()
        self.refresh()

    def search(self):
        self.best_cleared = False
        scene = self.scene()
        by_id = {house['id'] for street in scene['streets'] for house in street['houses']}
        known = by_id | {app['id'] for app in self.programs}
        if self.selected not in known or (scene['matches'] is not None and self.selected not in scene['matches']):
            self.selected = None

    def refresh(self):
        scene = self.scene()
        for street in scene['streets']:
            self.offsets[street['key']] = street['target']
        self.glide()
        self.changed()

    def glide(self):
        """53c's .slide transition: 0.3 s ease-out from where the street is drawn to where it now rests."""
        started = False
        for key, value in self.offsets.items():
            shown = self.current.get(key, 0)
            if self.motion is None:
                self.current[key] = value
                self.glides.pop(key, None)
            elif key in self.glides and self.glides[key]['to'] == value:
                continue
            elif shown == value:
                self.glides.pop(key, None)
            else:
                self.current[key] = shown   # drawn where it is until the first frame moves it
                self.glides[key] = dict(start=self.clock(), origin=shown, to=value)
                started = True
        if started:
            self.motion()

    def advance(self, now):
        """Move every glide and puff to the time now; True while something still moves."""
        for key, glide in list(self.glides.items()):
            progress = (now - glide['start']) / self.GLIDE
            if progress >= 1:
                self.current[key] = glide['to']
                del self.glides[key]
            else:
                eased = ease_out(progress)
                self.current[key] = glide['origin'] + (glide['to'] - glide['origin']) * eased
        for app_id, puff in list(self.puffs.items()):
            puff['progress'] = max(0.0, (now - puff['start']) / self.PUFF)
            if puff['progress'] >= 1:
                del self.puffs[app_id]
        return bool(self.glides or self.puffs)

    def blink(self):
        """53c's caret: five blinks in 1.1 s steps from each keystroke, then it stays. Timed redraws, no frames."""
        if self.caret_timer is not None:
            self.cancel(self.caret_timer)
        self.caret, self.caret_timer = True, None
        if not self.query:
            return

        def toggle(count):
            def fire():
                self.caret = not self.caret
                self.caret_timer = self.schedule(self.BLINK, toggle(count + 1)) if count + 1 < self.BLINKS else None
                self.changed('caret')
            return fire

        self.caret_timer = self.schedule(self.BLINK, toggle(0))

    def clear_error(self):
        if self.error_timer is not None:
            self.cancel(self.error_timer)
            self.error_timer = None
        self.error = ''

    def set_query(self, text):
        self.input_revision += 1
        self.clear_error()
        self.query = text.removeprefix('/')[:128]
        self.selected = None
        self.blink()
        self.search()
        self.refresh()

    def reset(self):
        self.by_hand = {}

    def blur(self):
        self.reset()
        self.set_query('')

    def pan(self, key, value, manual):
        """A click on an end sign slides its street by hand; a click on the street's name brings it home."""
        self.by_hand[key] = manual
        scene = self.scene()
        street = next(street for street in scene['streets'] if street['key'] == key)
        self.offsets[key] = clamp(value, street['range'])
        scene = self.scene()
        street = next(street for street in scene['streets'] if street['key'] == key)
        visible = street['visible']
        framed = scene['framed']
        own = {house['id'] for house in street['houses']}
        if framed in own and framed not in visible:
            choices = scene['matches'] if scene['matches'] is not None else visible
            self.selected = next((app_id for app_id in choices if app_id in visible), None)
            if not self.selected:
                self.best_cleared = True
        self.refresh()

    def step(self, dx, dy):
        scene = self.scene()
        centre = {}
        for street in scene['streets']:
            for house in street['houses']:
                if not house['dim']:
                    left, top, width, height = house['box']
                    centre[house['id']] = (left + width / 2, top + height / 2)
        for row in scene['finder']['rows']:
            left, top, width, height = row['rect']
            centre[row['id']] = (left + width / 2, top + height / 2)
        if not centre:
            return
        current = scene['framed']
        if current not in centre:
            self.selected = next(iter(centre))
        else:
            x0, y0 = centre[current]
            least = math.inf
            for app_id, (x, y) in centre.items():
                along = (x - x0) * dx + (y - y0) * dy
                cost = along + 2.5 * abs((x - x0) * dy + (y - y0) * dx)
                if along > 4 and cost < least:
                    least, self.selected = cost, app_id
        self.refresh()

    def key(self, key, *, repeat=False):
        """One key as the page's keydown handler took it. Returns whether the home used it."""
        if key == 'Escape':
            self.reset()
            self.set_query('')
        elif key == 'Backspace':
            self.set_query(self.query[:-1])
        elif key == 'Enter':
            app_id = self.scene()['framed']
            if not app_id:
                return False
            if not repeat:
                self.open(app_id)
        elif key in ARROWS:
            self.step(*ARROWS[key])
        elif not self.query and len(key) == 1 and key in '123456789':
            if not repeat:
                slot = self.scene()['slots'][int(key) - 1]
                self.open(slot['id'])
        elif len(key) == 1 and (self.query or key == '/' or unicodedata.category(key)[0] in 'LN'):
            self.set_query(self.query + key)
        else:
            return False
        return True

    def click(self, x, y):
        hit = hit_test(self.scene(), x, y)
        if hit is None or hit['kind'] == 'chrome':
            return hit
        if hit['kind'] in ('house', 'slot', 'row'):
            self.open(hit['id'])
        elif hit['kind'] == 'end':
            street = next(street for street in self.scene()['streets'] if street['key'] == hit['key'])
            self.pan(hit['key'], street['range'][1] if hit['side'] == 'L' else street['range'][0], True)
        elif hit['kind'] == 'sign':
            self.pan(hit['key'], 0, False)
        return hit

    def set_hover(self, hover):
        if hover != self.hover:
            self.hover = hover
            self.changed()

    def open(self, app_id):
        scene = self.scene()
        names = {house['id']: house['name'] for street in scene['streets'] for house in street['houses']}
        names.update((app['id'], app['name']) for app in self.programs if app['id'] not in names)
        if app_id not in names or not self.online or app_id in self.opening:
            return
        self.launch_revision += 1
        request, input_at_launch = self.launch_revision, self.input_revision
        self.clear_error()
        self.opening.add(app_id)

        def opened():
            self.opening.discard(app_id)
            self.refresh()

        self.schedule(600, opened)
        if self.motion is not None and app_id in {house['id'] for street in scene['streets']
                                                  for house in street['houses']}:
            self.puffs[app_id] = dict(start=self.clock(), progress=0.0, particles=[
                (random.random(), random.random(), (random.random() - 0.5) * 70, -30 - random.random() * 60)
                for _ in range(9)])
            self.motion()
        self.refresh()

        def finish(result):
            if request != self.launch_revision:
                return
            if result.get('state') == 'failed':
                message = result.get('message')
                self.error = OFFLINE if message == OFFLINE else f"Couldn't open {names[app_id]}: {message}"

                def expire():
                    self.error_timer = None
                    self.error = ''
                    self.changed('error')

                self.error_timer = self.schedule(5000, expire)
                self.changed()
            elif input_at_launch == self.input_revision:
                self.set_query('')

        self.opener(app_id, finish)

    def twinkle(self, choose=random.randrange):
        index = choose(len(self.stars))
        self.stars[index] = 0.12 if self.stars[index] > 0.24 else 0.38
