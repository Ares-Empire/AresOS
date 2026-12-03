"""Packages 373 and 373b: what each press, move and release on a title bar does under the checkout's rc.xml.

Groups 1 to 3 press the title bar (the Terminal as the image starts it, then a stand-in with its app id), group 4
checks the gestures that must stay, and groups 5 to 7 cover the screen's top edge, dragging a maximized window and
where new windows open. results.txt gives the window's state and client rectangle after every single event.
"""
import hashlib
import io
import json
from pathlib import Path
import signal
import sys
import time
import traceback
import xml.etree.ElementTree as ET

from PIL import Image

# Isolated mode removes the script directory from sys.path.
sys.path.insert(0, '/harness')
from driver import EV, LEFT, RIGHT, WLH, check_bus, run, until
from frame import (ALT, COLOURS, ESC, HEIGHT, LEFT_BUTTON, MIDDLE_BUTTON, RIGHT_BUTTON, ROLES, WIDTH,
                   Client, FrameSession, assert_box, max_button, menu, rgb)

SPACE, F5, F6, SIDE_BUTTON, EXTRA_BUTTON = 57, 63, 64, 275, 276
TERMINAL = 'aresos.terminal'
TERMINAL_APP = json.loads(Path('/harness/terminal.json').read_text())
MAXIMIZED_BOX = (0, 40, WIDTH, HEIGHT)
BAR, EDGE = 40, 2
# Press-to-press times in ms. A normal double-click takes 150 to 300; labwc's own limit is 500.
DOUBLE_CLICKS = (150, 200, 250, 300)
SLOW_PRESSES = (400, 450)
QUICK_PRESSES = (150, 250, 340)
# To labwc the title's text and the empty bar beside it are two places: a press on one and then on the other is never a
# double-click. These windows are called "Terminal", so this far along the bar is past the text.
ON_TEXT, ON_BAR = 110, 250


class DragSession(FrameSession):
    def grab(self, name):
        # Uncompressed: a reading between the two presses has to fit well inside the double-click time.
        out = run('/usr/bin/grim', '-t', 'ppm', '-o', name, '-', env=self.env, timeout=3).stdout
        with Image.open(io.BytesIO(out)) as image:
            return image.convert('RGB')

    def window(self, name=TERMINAL, **options):
        return self.open(name, title='Terminal', **options)

    def world(self):
        """The home as labwc sees it: maximized, without a frame and always below. Focused when it opens."""
        world = self.open('aresos-desktop', title='Home', colour=None)
        assert self.windows()[world.app_id].maximized
        return world

    def foot(self):
        """The Terminal, started with the argv of its app file."""
        path = EV / f'{self.number:02}-{self.label}-foot.log'
        known = set(self.windows())
        assert TERMINAL not in known
        self.goto(LEFT, WIDTH // 2, HEIGHT // 2)
        proc = self.spawn(TERMINAL_APP['argv'], env=self.env, log=path)
        until(lambda: self.focused() == [TERMINAL], 'foot focus')
        client = Client(TERMINAL, rgb('#242424'), proc, path)
        self.box(client)
        return client

    def close(self, client):
        client.proc.terminate()
        client.proc.wait(3)
        until(lambda: client.app_id not in self.windows(), f'{client.app_id} closed')

    def maximized(self, client):
        return self.windows()[client.app_id].maximized


class Recorder:
    """One gesture: real pointer events, each followed by the window's state and client rectangle."""

    def __init__(self, app, client, button=LEFT_BUTTON):
        self.app, self.client, self.rows = app, client, []
        self.button = button
        self.start, self.pressed_at, self.point = None, 0, None
        self.note('before')

    def reading(self):
        return self.app.maximized(self.client), self.app.client_box(self.client)

    def note(self, event, settle=True):
        state = self.reading()
        while settle:
            time.sleep(0.03)
            again = self.reading()
            settle, state = again != state, again
        self.rows.append(dict(event=event, pointer=self.point,
                              ms=None if self.start is None else round((self.at - self.start) * 1000),
                              maximized=state[0], box=state[1]))

    def mark(self):
        self.at = time.monotonic()
        if self.start is None:
            self.start = self.at

    def press(self, point, after=None, settle=True):
        """Press at point. With `after`, exactly that many ms after the previous press."""
        self.app.goto(LEFT, *point)
        self.point = point
        if after is None:
            # A fresh gesture: FrameSession waits until labwc has forgotten the last press.
            self.app.button(self.button, True)
            self.mark()
        else:
            late = time.monotonic() - self.pressed_at - after / 1000
            assert late < 0, f'the readings took {late * 1000:.0f} ms too long for a {after} ms press'
            time.sleep(-late)
            self.app.button(self.button, True, double=True)
            self.mark()
            assert abs(self.at - self.pressed_at - after / 1000) < 0.02, 'the second press was late'
        self.pressed_at = self.at
        self.note('press', settle)

    def move(self, point):
        self.app.goto(LEFT, *point)
        self.point = point
        self.mark()
        self.note('move')

    def move_by(self, dx, dy):
        self.app.input(self.app.pointer, f'rel {dx} {dy}')
        self.point = self.point[0] + dx, self.point[1] + dy
        self.mark()
        self.note('move')

    def release(self, settle=True):
        self.app.button(self.button, False)
        self.mark()
        self.note('release', settle)

    def drag(self, by=(160, 90), steps=2):
        x, y = self.point
        for step in range(1, steps + 1):
            self.move((x + by[0] * step // steps, y + by[1] * step // steps))
        self.release()

    def ever_maximized(self):
        return any(row['maximized'] for row in self.rows)

    def story(self):
        return '; '.join(f'{row["event"]}{"" if row["ms"] is None else " +%d ms" % row["ms"]}'
                         f'{"" if row["pointer"] is None else " at %d,%d" % row["pointer"]}: '
                         f'{"MAXIMIZED" if row["maximized"] else "floating"} {row["box"]}' for row in self.rows)


def grip(box, along=ON_TEXT):
    return box[0] + along, box[1] - BAR // 2


def dragged(record, by=(160, 90)):
    """The drag did what the owner wants: the window followed the pointer and was never full size."""
    left, top, right, bottom = record.rows[0]['box']
    dx, dy = by
    expected = (left + dx, top + dy, right + dx, bottom + dy)
    assert not record.ever_maximized() and record.rows[-1]['box'] == expected, record.story()


def two_presses(app, client, *, after, along=ON_TEXT, further=0):
    point = grip(app.box(client), along)
    record = Recorder(app, client)
    record.press(point, settle=False)
    record.release(settle=False)
    record.press((point[0] + further, point[1]), after=after)
    record.drag()
    return record


class Results:
    def __init__(self):
        self.failed = False

    def check(self, number, name, test, *args):
        """Print the recorded states with the verdict, so a failure shows what happened and the rest still runs."""
        record = None
        try:
            record = test(*args)
        except Exception as error:
            self.failed = True
            story = str(error) if isinstance(error, AssertionError) and str(error) else traceback.format_exc()
            print(f'FAIL {number} {name}\n     {story}', flush=True)
        else:
            print(f'PASS {number} {name}\n     {record.story() if isinstance(record, Recorder) else record}',
                  flush=True)


def check_terminal(results):
    """a, b and c of the owner's report: the real Terminal above the home."""
    def single(focused):
        with DragSession(1, f'single-{"focused" if focused else "unfocused"}') as app:
            app.start()
            world = app.world()
            terminal = app.foot()
            if not focused:
                app.click((20, HEIGHT - 20))
                app.expect_focus(world)
            assert (app.focused() == [TERMINAL]) == focused
            record = Recorder(app, terminal)
            record.press(grip(app.box(terminal)))
            record.drag()
            app.expect_focus(terminal)
            dragged(record)
            return record

    def double(after):
        with DragSession(1, f'press-{after}') as app:
            app.start()
            world = app.world()
            terminal = app.foot()
            app.click((20, HEIGHT - 20))
            app.expect_focus(world)
            record = two_presses(app, terminal, after=after)
            app.expect_focus(terminal)
            dragged(record)
            return record

    results.check('1a', 'the Terminal, unfocused: one press, hold and drag', single, False)
    results.check('1b', 'the Terminal, focused: one press, hold and drag', single, True)
    for after in (*QUICK_PRESSES, *SLOW_PRESSES):
        results.check('1c', f'the Terminal, unfocused: click, {after} ms later press, hold and drag', double, after)


def check_presses(results):
    """Cases 1, 2 and 3 of the brief on a plain window, with and without another window in front."""
    with DragSession(2, 'presses') as app:
        app.start()

        def case(after, along, further, behind):
            client = app.window(colour=COLOURS[0])
            other = None
            try:
                app.place(client, 300, 400)
                if behind:
                    # In front and focused. It covers the client's lower half, not the title bar.
                    other = app.open('front', colour=COLOURS[1])
                    app.place(other, 340, 560)
                    assert app.focused() == ['front']
                record = two_presses(app, client, after=after, along=along, further=further)
                app.expect_focus(client)
                dragged(record)
                return record
            finally:
                for window in (client, other):
                    if window:
                        app.close(window)

        for number, further, behind in ((1, 0, False), (2, 100, False), (3, 0, True), (3, 100, True)):
            along = ON_BAR if further else ON_TEXT
            where = ('at the same point' if not further else f'{further} px further') + (
                ', window behind another' if behind else '')
            for after in (*QUICK_PRESSES, *SLOW_PRESSES):
                results.check(number, f'second press {after} ms later {where}, then drag', case, after, along, further,
                              behind)

        def across():
            client = app.window(colour=COLOURS[0])
            app.place(client, 300, 400)
            record = two_presses(app, client, after=250, along=ON_TEXT, further=ON_BAR - ON_TEXT)
            app.close(client)
            dragged(record)
            return record

        results.check(2, 'second press 250 ms later on the empty bar, after one on the title text', across)


def check_kept(results):
    """What must stay: a real double-click, and every screen edge with the pointer pushed against it."""
    with DragSession(4, 'kept') as app:
        app.start()

        def double_click(after):
            client = app.window(colour=COLOURS[0])
            old = app.place(client, 300, 400)
            record = Recorder(app, client)
            edges = []
            try:
                for state, at in ((True, grip(old)), (False, grip(MAXIMIZED_BOX, 500))):
                    record.press(at, settle=False)
                    record.release(settle=False)
                    record.press(at, after=after)
                    record.release()
                    edges.append((state, *record.rows[-2:]))
            finally:
                app.close(client)
            for state, pressed, released in edges:
                assert (pressed['maximized'], pressed['box']) == (not state, old if state else MAXIMIZED_BOX), record.story()
                assert released['maximized'] == state, record.story()
                assert released['box'] == (MAXIMIZED_BOX if state else old), record.story()
            return record

        def edge(name, push, expected):
            client = app.window(colour=COLOURS[0])
            old = app.place(client, 700, 400)
            output = RIGHT if name == 'right' else LEFT
            app.goto(LEFT, *grip(old))
            app.button(LEFT_BUTTON, True)
            # The left output's right side borders the right output, so the screen's right end is on that one.
            app.goto(output, WIDTH // 2, HEIGHT // 2)
            # Relative motion past the edge, as a mouse does it: labwc keeps the pointer on the screen.
            app.input(app.pointer, f'rel {push[0]} {push[1]}')
            app.button(LEFT_BUTTON, False)
            until(lambda: app.client_box(client, output) == expected, f'{name} edge: {app.client_box(client, output)}')
            assert app.maximized(client) == (name == 'top')
            app.close(client)
            return f'{old} -> {expected}'

        for after in DOUBLE_CLICKS:
            results.check(4, f'a double-click of {after} ms maximizes, and another restores', double_click, after)
        half = (WIDTH // 2, HEIGHT // 2)
        for name, push, box in (
                ('top', (0, -2000), MAXIMIZED_BOX),
                ('left', (-4000, 0), (EDGE, BAR + EDGE, half[0] - EDGE, HEIGHT - EDGE)),
                ('right', (4000, 0), (half[0] + EDGE, BAR + EDGE, WIDTH - EDGE, HEIGHT - EDGE)),
                ('bottom', (0, 2000), (EDGE, half[1] + BAR + EDGE, WIDTH - EDGE, HEIGHT - EDGE))):
            results.check(4, f'a drag pushed against the {name} of the screen', edge, name, push, box)

        def near_edge(seam):
            client = app.window(colour=COLOURS[0])
            old = app.place(client, 700, 400)
            x = WIDTH // 2 + 100 if seam else 100

            def preview_border():
                # The window stays clear of the top of the output throughout this gesture.
                image = app.grab(LEFT)
                return [image.getpixel((x, y)) for y in range(6)]

            background = preview_border()
            outline = [rgb(colour) for colour in ROLES['snap']['lines'] for _ in range(2)]
            start = grip(old)
            end = (WIDTH - 5 if seam else 5, 500)
            record = Recorder(app, client)
            record.press(start)
            record.move(tuple((a + b) // 2 for a, b in zip(start, end)))
            record.move(end)
            # Labwc waits 500 ms before drawing an edge preview, on either kind of edge.
            time.sleep(0.55)
            border = preview_border()
            record.release()
            app.close(client)

            if seam:
                expected_box = (WIDTH // 2 + EDGE, BAR + EDGE, WIDTH - EDGE, HEIGHT - EDGE)
            else:
                # The floating window can extend beyond the output. The colour box is clipped at x=0.
                dx, dy = end[0] - start[0], end[1] - start[1]
                expected_box = (0, old[1] + dy, old[2] + dx, old[3] + dy)
            preview = 'visible' if border == outline else 'absent' if border == background else repr(border)
            story = f'{record.story()}; preview before release: {preview}; expected drop box {expected_box}'
            assert border == (outline if seam else background), story
            assert not record.ever_maximized() and record.rows[-1]['box'] == expected_box, story
            return story

        results.check(4, 'drop 5 px inside the monitor seam shows a preview and tiles', near_edge, True)
        results.check(4, 'drop 5 px inside the outer left edge shows no preview and stays floating', near_edge, False)


def check_top(results):
    """Cases 4 and 5: the title bar at the screen's top. Its first 2 px are the window's resize edge."""
    with DragSession(5, 'top') as app:
        app.start()

        def drag(start_y, by, steps=2):
            client = app.window(colour=COLOURS[0])
            app.place(client, 600, BAR + EDGE)
            record = Recorder(app, client)
            record.press((710, start_y))
            record.drag(by, steps)
            app.close(client)
            # labwc's first motion only starts the move; the window follows from the second one on.
            dragged(record, by if steps > 1 else (0, 0))
            return record

        for y in (3, 9):
            results.check(4.1, f'title bar at the top, held at y={y}, 160 px sideways', drag, y, (160, 0))
            results.check(4.2, f'title bar at the top, a click at y={y} that slips 1 px', drag, y, (1, 0), 1)
            results.check(5, f'title bar at the top, held at y={y}, to the middle of the screen', drag, y, (250, 537))


def check_maximized(results):
    """Case 6: how far a maximized window has to be dragged before it comes loose."""
    with DragSession(6, 'maximized') as app:
        app.start()

        def drag(distance, loose):
            client = app.window(colour=COLOURS[0])
            app.place(client, 600, 400)
            max_button(app, client)
            until(lambda: app.client_box(client) == MAXIMIZED_BOX, 'maximized')
            record = Recorder(app, client)
            record.press((900, 20))
            record.drag((0, distance))
            app.close(client)
            assert record.rows[-1]['maximized'] != loose, record.story()
            return record

        for distance, loose in ((15, False), (25, True), (100, True), (160, True)):
            results.check(6, f'a maximized window dragged {distance} px down {"comes loose" if loose else "stays"}',
                          drag, distance, loose)


def check_places(results):
    """Case 7: where a window opens that no rule names."""
    with DragSession(7, 'places') as app:
        app.start()

        def opened():
            rows = {}
            terminal = app.foot()
            rows['Terminal'] = app.box(terminal)
            app.close(terminal)
            for size in ((580, 260), (1200, 800), (1600, 1000), (WIDTH, HEIGHT)):
                client = app.window(colour=COLOURS[0], size=size)
                rows['%dx%d' % size] = app.box(client)
                app.close(client)
            first, second = app.window(), app.open('second', colour=COLOURS[1])
            rows['second of two 580x260'] = app.box(second)
            app.close(first)
            app.close(second)
            return '; '.join(f'{name}: title bar y {box[1] - BAR}..{box[1]}, client {box}' for name, box in rows.items())

        results.check(7, 'default positions', opened)


def second_press(app, client, point, button=LEFT_BUTTON):
    record = Recorder(app, client, button)
    record.press(point, settle=False)
    record.release(settle=False)
    record.press(point, after=200)
    return record


def reload_config(app):
    log_start = len(app.log())
    app.children[0].send_signal(signal.SIGHUP)
    until(lambda: 'read theme /usr/share/themes/AresOS/labwc/themerc' in app.log()[log_start:], 'config reload')


def check_second_press(results):
    with DragSession(8, 'second-press') as app:
        app.start()

        def moved(distance):
            client = app.window()
            old = app.place(client, 300, 400)
            point = grip(old)
            record = second_press(app, client, point)
            record.move_by(distance, 0)
            if distance > 5:
                # As in every drag, the first motion starts the move and the window follows from the second one on.
                record.move_by(1, 0)
            record.release()
            app.close(client)
            if distance > 5:
                dragged(record, (distance + 1, 0))
            else:
                assert all(row['box'] == old and not row['maximized'] for row in record.rows[:-1]), record.story()
                assert record.rows[-1]['maximized'] and record.rows[-1]['box'] == MAXIMIZED_BOX, record.story()
            return record

        def other_button(held_at_release, drag):
            client = app.window()
            old = app.place(client, 300, 400)
            point = grip(old)
            record = second_press(app, client, point)
            if drag:
                record.move_by(6, 6)
                record.move_by(2, 2)
            app.button(MIDDLE_BUTTON, True, double=True)
            record.mark()
            record.note('middle pressed')
            if not held_at_release:
                app.button(MIDDLE_BUTTON, False)
                record.mark()
                record.note('middle released')
            if drag:
                record.move_by(72, 32)
            record.release()
            if held_at_release:
                app.button(MIDDLE_BUTTON, False)
                record.mark()
                record.note('middle released')
            # A fresh drag on the same window checks that both buttons were cleared.
            resumed = Recorder(app, client)
            resumed.press(grip(resumed.rows[0]['box']))
            resumed.drag()
            app.close(client)
            dragged(record, (8, 8) if drag else (0, 0))
            if drag:
                final = record.rows[-1]['box']
                assert all(row['box'] == final for row in record.rows[5:]), record.story()
            dragged(resumed)
            return f'{record.story()}; fresh drag: {resumed.story()}'

        def closed():
            below = app.open('below', colour=COLOURS[1])
            old_below = app.place(below, 300, 400)
            client = app.window()
            app.place(client, 300, 400)
            record = second_press(app, client, grip(old_below))
            app.close(client)
            app.button(LEFT_BUTTON, False)
            state = (app.maximized(below), app.client_box(below))
            app.close(below)
            story = f'{record.story()}; pressed window closed; after release underlying window {state}'
            assert not record.ever_maximized() and state == (False, old_below), story
            return story

        def opened():
            client = app.window()
            old = app.place(client, 600, 440)
            # Both title bars are empty here, so only the window tells the two places apart.
            point = old[0] + 360, old[1] - 25
            for trial in (True, False):
                record = None if trial else second_press(app, client, point)
                over = app.open('over', colour=COLOURS[1], output=None)
                box = app.box(over)
                if trial:
                    app.close(over)
            assert box[0] + ON_BAR < point[0] < box[2] - 3 * app.cell and box[1] - BAR < point[1] < box[1], box
            record.release()
            state = app.maximized(over), app.client_box(over)
            app.close(over)
            record.note('window above closed')
            app.close(client)
            story = f'{record.story()}; window that opened above {box}, after the release {state}'
            assert not record.ever_maximized() and record.rows[-1]['box'] == old and state == (False, box), story
            return story

        def two_pointers():
            second = app.device('pointer')
            client = app.window()
            app.place(client, 600, BAR + EDGE)
            # Still the empty title bar once the window is maximized: a second action would restore it.
            point = 600 + ON_BAR, 20
            app.goto(LEFT, *point)
            app.button(LEFT_BUTTON, True)
            app.input(second, f'btn {LEFT_BUTTON} 1')
            states = [app.maximized(client)]
            for pointer in (app.pointer, second):
                app.input(pointer, f'btn {LEFT_BUTTON} 0')
                time.sleep(0.05)
                states.append(app.maximized(client))
            app.close(client)
            assert states == [False, True, True], states
            return f'maximized with both pressed, after the first release, after the second: {states}'

        def border():
            client = app.window()
            old = app.place(client, 300, 400)
            record = second_press(app, client, (old[0] - 1, old[1] + 100))
            record.drag((-80, 0))
            app.close(client)
            assert record.rows[-1]['box'] == (old[0] - 80, *old[1:]), record.story()
            return record

        def locked_pointer(drag):
            """A game that keeps its pointer lock for when it has the focus again. The press on its title bar is that."""
            game = app.open('game-drag' if drag else 'game', title='Terminal', lock=True)
            until(lambda: 'LOCKED' in game.lines(), 'pointer lock')
            other = app.open('other', colour=COLOURS[1])
            until(lambda: 'UNLOCKED' in game.lines(), 'lock ended with the focus')
            app.place(other, 1200, 800)
            old = app.box(game)
            record = second_press(app, game, grip(old))
            locks = [line for line in game.lines() if line.endswith('LOCKED')]
            if drag:
                record.drag()
            else:
                record.release()
            app.close(other)
            app.close(game)
            story = f'{record.story()}; pointer lock {locks}'
            assert locks == ['LOCKED', 'UNLOCKED', 'LOCKED'], story
            if drag:
                dragged(record)
            else:
                assert [row['maximized'] for row in record.rows] == [False] * 4 + [True], story
            return story

        def transition(kind):
            client = app.window()
            old = app.place(client, 300, 400)
            point = grip(old)
            record = second_press(app, client, point)
            try:
                assert not record.ever_maximized(), record.story()
                if kind == 'menu':
                    before = app.grab(LEFT).tobytes()
                    app.click(point, RIGHT_BUTTON)
                    until(lambda: app.grab(LEFT).tobytes() != before, 'right menu opened')
                    record.note('right menu opened')
                    app.tap(ESC)
                elif kind == 'capture':
                    path = EV / '08-capture-layer.log'
                    layer = app.spawn([WLH, 'layer', 'aresos-input-barrier'], env=app.env, log=path)
                    until(lambda: 'KBD_ENTER' in path.read_text().splitlines(), 'capture keyboard focus')
                    layer.terminate()
                    layer.wait(3)
                    app.expect_focus(client)
                else:
                    reload_config(app)
                app.goto(LEFT, *point)
                record.note(kind + ' ended')
            finally:
                record.release()
                app.close(client)
            dragged(record, (0, 0))
            return record

        def bar_clicks():
            client = app.window()
            old = app.place(client, 300, 400)
            before, _, rectangle = menu(app, grip(old), RIGHT_BUTTON)
            app.tap(ESC)
            until(lambda: app.grab(LEFT).tobytes() == before.tobytes(), 'right menu closed')
            app.click(grip(old), MIDDLE_BUTTON)
            assert app.client_box(client) == old and not app.maximized(client)
            app.click(app.button_at(old, 'max'), MIDDLE_BUTTON)
            vertical = assert_box(app, client, lambda box: box == (old[0], BAR + EDGE, old[2], HEIGHT - EDGE),
                                  'middle maximize')
            app.click(app.button_at(vertical, 'max'), MIDDLE_BUTTON)
            assert_box(app, client, lambda box: box == old, 'middle restore')
            app.close(client)
            return f'right menu {rectangle}; middle title stayed {old}; middle maximize/restore {vertical} -> {old}'

        results.check(8, 'the second press moves 4 px: still a double-click', moved, 4)
        results.check(8, 'the second press moves 6 px, then 1 px more: a drag', moved, 6)
        results.check(8, 'middle press and release cancel the waiting left double-click', other_button, False, False)
        results.check(8, 'middle press cancels the waiting left double-click even when held', other_button, True, False)
        results.check(8, 'middle release ends the converted left drag like an ordinary drag', other_button, False, True)
        results.check(8, 'window closes before release over a window beneath it', closed)
        results.check(8, 'another window opens under the pointer before release', opened)
        results.check(8, 'two pointers press the same button: one double-click, one action', two_pointers)
        results.check(8, 'no double-click binding on the border: click, press and drag resizes', border)
        for drag in (False, True):
            results.check(8, 'title bar of a window with a persistent pointer lock: '
                             + ('click, press and drag' if drag else 'double-click'), locked_pointer, drag)
        for kind in ('menu', 'capture', 'reload'):
            results.check(8, f'{kind} starts and ends while left is waiting', transition, kind)
        results.check(8, 'right and middle clicks keep their title-bar behavior', bar_clicks)


def check_custom_bindings(results):
    # Middle on the title has no Drag. Client, Frame and All also cover real
    # client surfaces, where Frame and All consume a matching second press.
    # A press on the border takes the frame away: first the title bar, then the border itself.
    # A double-click with Extra on the minimize button takes it away too, and every release there opens the window menu.
    config = EV / '09-custom-rc.xml'
    tree = ET.parse('/harness/rc.xml')
    for context, button, event, action in (
            ('Title', 'Middle', 'DoubleClick', 'ToggleMaximize'), ('Client', 'Left', 'DoubleClick', 'ToggleMaximize'),
            ('All', 'Side', 'DoubleClick', 'ToggleMaximize'), ('Frame', 'Right', 'DoubleClick', 'ToggleMaximize'),
            ('Border', 'Left', 'Press', 'ToggleDecorations'), ('Border', 'Left', 'DoubleClick', 'ToggleMaximize')):
        element = ET.SubElement(tree.find('mouse'), 'context', name=context)
        bind = ET.SubElement(element, 'mousebind', button=button, action=event)
        ET.SubElement(bind, 'action', name=action)
    context = ET.SubElement(tree.find('mouse'), 'context', name='Iconify')
    for event, action in (('DoubleClick', dict(name='SetDecorations', decorations='none')),
                          ('Release', dict(name='ShowMenu', menu='client-menu', atCursor='no'))):
        ET.SubElement(ET.SubElement(context, 'mousebind', button='Extra', action=event), 'action', action)
    for key, action in (('A-Space', dict(name='ShowMenu', menu='client-menu', atCursor='no')),
                        ('F5', dict(name='GoToDesktop', to='1')), ('F6', dict(name='GoToDesktop', to='2'))):
        ET.SubElement(ET.SubElement(tree.find('keyboard'), 'keybind', key=key), 'action', action)
    desktops = ET.SubElement(tree.getroot(), 'desktops')
    ET.SubElement(desktops, 'number').text = '2'
    ET.SubElement(desktops, 'popupTime').text = '2000'
    tree.write(config, encoding='utf-8')
    print(f'INPUT custom rc.xml SHA-256 {hashlib.sha256(config.read_bytes()).hexdigest()}', flush=True)

    with DragSession(9, 'custom', source=config) as app:
        app.start()

        def no_drag(offset, back=False, *, cross=False):
            client = app.window()
            old = app.place(client, 300, 400)
            point = (old[0] + ON_BAR, old[1] - 2) if cross else grip(old)
            # The All binding covers both parts that `cross` goes over.
            record = second_press(app, client, point, SIDE_BUTTON if cross else MIDDLE_BUTTON)
            record.move((point[0], point[1] + offset) if cross or back else (point[0] + offset, point[1]))
            if back:
                record.move(point)
            record.release()
            app.close(client)
            assert all(row['box'] == old and not row['maximized'] for row in record.rows[:-1]), record.story()
            expected = MAXIMIZED_BOX if offset < 6 and not cross else old
            assert record.rows[-1]['box'] == expected, record.story()
            return record

        def button_pairs(button, consumed, *, cross=False):
            client = app.window()
            old = app.place(client, 300, 400)
            other = app.open('other', colour=COLOURS[1])
            other_old = app.place(other, 1100, 400)
            point = old[0] + 60, old[1] + 60
            client_mark, other_mark = len(client.lines()), len(other.lines())
            record = second_press(app, client, point, button)
            if cross:
                app.button(MIDDLE_BUTTON, True, double=True)
                app.button(MIDDLE_BUTTON, False)
                record.move((1180, 510))
            record.release()
            if cross:
                record.move((1200, 560))
            first_pair = [f'BUTTON {button} {state}' for state in (1, 0)]
            events = [line for line in client.lines()[client_mark:]
                      if line == 'LEAVE' or line.startswith(f'BUTTON {button} ')]
            buttons = [line for line in events if line != 'LEAVE']
            other_buttons = [line for line in other.lines()[other_mark:] if line.startswith('BUTTON ')]
            story = f'{record.story()}; original client {buttons}; other client {other_buttons}'
            try:
                assert not any(row['maximized'] for row in record.rows[:4]), story
                assert not other_buttons, story
                assert record.rows[-1]['maximized'] == (not cross), story
                if cross:
                    # The normal labwc focus change ends the old surface's button sequence.
                    assert events == first_pair + first_pair[:1] + ['LEAVE'], story + f'; events {events}'
                    assert record.rows[-1]['box'] == old and app.client_box(other) == other_old, story
                    for target, position in ((other, (1200, 560)), (client, point)):
                        mark = len(target.lines())
                        app.click(position, button)
                        until(lambda: [line for line in target.lines()[mark:] if line.startswith('BUTTON ')]
                              == first_pair, f'fresh click on {target.app_id}')
                    return f'{story}; events {events}; both clients received a fresh click pair'
                assert buttons == first_pair * (1 if consumed else 2), story
                return story
            finally:
                app.close(client)
                app.close(other)

        def key_menu():
            client = app.window()
            old = app.place(client, 300, 400)
            before = app.grab(LEFT).tobytes()
            record = second_press(app, client, grip(old))
            app.key(ALT, True)
            app.tap(SPACE)
            app.key(ALT, False)
            opened = app.grab(LEFT).tobytes() != before
            # A release sooner than 250 ms after the press leaves the menu open.
            time.sleep(0.3)
            record.release()
            closed = app.grab(LEFT).tobytes() == before
            app.close(client)
            assert opened, 'the key opened no menu'
            dragged(record, (0, 0))
            assert closed, 'the release left the menu open'
            return record

        def reload():
            client = app.window()
            old = app.place(client, 300, 400)
            record = second_press(app, client, (old[0] + 60, old[1] + 60))
            reload_config(app)
            record.release()
            app.close(client)
            dragged(record, (0, 0))
            return record

        def held_before():
            client = app.window()
            old = app.place(client, 300, 400)
            app.goto(LEFT, *grip(old))
            app.button(MIDDLE_BUTTON, True)
            record = second_press(app, client, grip(old))
            app.button(MIDDLE_BUTTON, False)
            record.mark()
            record.note('middle released')
            record.release()
            app.close(client)
            dragged(record, (0, 0))
            return record

        def undecorated():
            """Only a labwc built with AddressSanitizer shows a use of the freed frame. This checks what happens."""
            client = app.window()
            old = app.place(client, 300, 400)
            record = second_press(app, client, (old[0] - 1, old[1] + 150))
            record.release()
            record.move_by(1, 1)
            # The title bar is gone: what is above the client now is the desktop.
            above = app.grab(LEFT).getpixel((old[0] + ON_BAR, old[1] - BAR // 2))
            app.close(client)
            story = f'{record.story()}; pixel where the title bar was {above}'
            assert app.children[0].poll() is None, story
            assert not record.ever_maximized() and above == app.grab(LEFT).getpixel((5, HEIGHT - 5)), story
            fresh = app.window()
            app.place(fresh, 300, 400)
            app.close(fresh)
            return story

        def frame_gone_before_menu():
            client = app.window()
            old = app.place(client, 300, 400)
            bare = app.grab(LEFT).getpixel((5, HEIGHT - 5))
            point = app.button_at(old, 'iconify')
            app.click(point, EXTRA_BUTTON)
            app.tap(ESC)  # The first release opened the menu.
            app.click(point, EXTRA_BUTTON, double=True)
            time.sleep(0.2)
            assert app.children[0].poll() is None, f'labwc exit {app.children[0].returncode}'
            after = app.grab(LEFT)
            app.tap(ESC)
            time.sleep(0.1)
            menu_open = app.grab(LEFT).tobytes() != after.tobytes()
            above = after.getpixel((old[0] + ON_BAR, old[1] - BAR // 2))
            app.close(client)
            story = f'pixel where the title bar was {above}, desktop {bare}; menu open after the double-click {menu_open}'
            assert above == bare and not menu_open, story
            return story

        def behind_popup():
            """Labwc has no type for the desktop popup, and none for a window that is gone."""
            other = app.open('other', colour=COLOURS[1])
            old = app.place(other, 300, 200)
            first = app.grab(LEFT).tobytes()
            app.tap(F6)
            until(lambda: not app.client_box(other), 'second desktop')
            client = app.window()
            # The popup is in the middle of the screen, and so is this title bar.
            point = grip(app.place(client, WIDTH // 2 - ON_TEXT, HEIGHT // 2 + BAR // 2))
            second_press(app, client, point, SIDE_BUTTON)
            app.tap(F5)  # The pressed window comes along.
            app.close(client)
            app.expect_focus(other)
            popup = app.grab(LEFT).tobytes() != first
            app.button(SIDE_BUTTON, False)
            time.sleep(0.1)
            maximized = app.maximized(other)
            until(lambda: app.grab(LEFT).tobytes() == first or app.maximized(other), 'popup gone')
            box = app.client_box(other)
            app.close(other)
            story = f'popup up at the release {popup}; other window {old} -> {box}, maximized {maximized}'
            assert popup and not maximized and box == old, story
            return story

        results.check(9, 'no Drag binding: a 4 px slip still maximizes on release', no_drag, 4)
        results.check(9, 'no Drag binding: 6 px cancels the double-click', no_drag, 6)
        results.check(9, 'no Drag binding: 6 px down and back still cancels it', no_drag, 6, True)
        results.check(9, 'release 4 px away on a different part of the window cancels it',
                      lambda: no_drag(4, cross=True))
        results.check(9, 'Client binding sends two full click pairs', button_pairs, LEFT_BUTTON, False)
        results.check(9, 'Frame binding consumes both events of its second click over a client',
                      button_pairs, RIGHT_BUTTON, True)
        results.check(9, 'All binding consumes both events of its second click over a client',
                      button_pairs, SIDE_BUTTON, True)
        results.check(9, 'Client chord across windows gives the other window no release and both can click again',
                      lambda: button_pairs(LEFT_BUTTON, False, cross=True))
        results.check(9, 'a key opens the window menu while left is waiting, and the release closes it', key_menu)
        results.check(9, 'config reload while a double-click on a client is waiting', reload)
        results.check(9, "a middle button held since before doesn't run its own double-click on release", held_before)
        results.check(9, 'a Press binding removes the frame that its double-click was on', undecorated)
        results.check(9, 'the pressed window closes behind the desktop popup: the window that gets the focus stays',
                      behind_popup)
        # Last, because a labwc that uses the freed frame can crash here.
        results.check(9, 'a double-click removes the frame: the same release opens no menu for its button',
                      frame_gone_before_menu)


def main():
    check_bus()
    results = Results()
    for check in (check_terminal, check_presses, check_kept, check_top, check_maximized, check_places,
                  check_second_press, check_custom_bindings):
        try:
            check(results)
        except Exception:
            results.failed = True
            print(f'FAIL {check.__name__}\n{traceback.format_exc()}', flush=True)
    return int(results.failed)


if __name__ == '__main__':
    with (EV / 'results.txt').open('w') as output:
        sys.stdout = output
        sys.exit(main())
