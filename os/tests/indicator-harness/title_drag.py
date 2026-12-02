"""Package 373: what each press, move and release on a title bar does under the checkout's rc.xml.

Groups 1 to 3 press the title bar (the Terminal as the image starts it, then a stand-in with its app id), group 4
checks the gestures that must stay, and groups 5 to 7 cover the screen's top edge, dragging a maximized window and
where new windows open. results.txt gives the window's state and client rectangle after every single event.
"""
import io
import json
from pathlib import Path
import sys
import time
import traceback

from PIL import Image

# Isolated mode removes the script directory from sys.path.
sys.path.insert(0, '/harness')
from driver import EV, LEFT, RIGHT, check_bus, run, until
from frame import COLOURS, HEIGHT, LEFT_BUTTON, ROLES, WIDTH, Client, FrameSession, max_button, rgb

TERMINAL = 'aresos.terminal'
TERMINAL_APP = json.loads(Path('/harness/terminal.json').read_text())
MAXIMIZED_BOX = (0, 40, WIDTH, HEIGHT)
BAR, EDGE = 40, 2
# Press-to-press times in ms. A normal double-click takes 150 to 300; labwc's own limit is 500.
DOUBLE_CLICKS = (150, 200, 250, 300)
SLOW_PRESSES = (400, 450)
# A second press this soon is a double-click to labwc, however far along the empty bar it lands. No rc.xml setting can
# tell it from a real one, so these cases are expected to maximize until labwc itself compares the two positions.
QUICK_PRESS = 250
# To labwc the title's text and the empty bar beside it are two places: a press on one and then on the other is never a
# double-click. These windows are called "Terminal", so this far along the bar is past the text.
ON_TEXT, ON_BAR = 110, 250


class DragSession(FrameSession):
    def __init__(self, number, label):
        super().__init__(number, label)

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

    def __init__(self, app, client):
        self.app, self.client, self.rows = app, client, []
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
            self.app.button(LEFT_BUTTON, True)
            self.mark()
        else:
            late = time.monotonic() - self.pressed_at - after / 1000
            assert late < 0, f'the readings took {late * 1000:.0f} ms too long for a {after} ms press'
            time.sleep(-late)
            self.app.button(LEFT_BUTTON, True, double=True)
            self.mark()
            assert abs(self.at - self.pressed_at - after / 1000) < 0.02, 'the second press was late'
        self.pressed_at = self.at
        self.note('press', settle)

    def move(self, point):
        self.app.goto(LEFT, *point)
        self.point = point
        self.mark()
        self.note('move')

    def release(self, settle=True):
        self.app.button(LEFT_BUTTON, False)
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


def maximized_by_second_press(record):
    """It went full size at the second press itself, and the drag did not move it any more."""
    assert [row['event'] for row in record.rows[:4]] == ['before', 'press', 'release', 'press']
    assert not any(row['maximized'] for row in record.rows[:3]), record.story()
    assert all(row['maximized'] and row['box'] == MAXIMIZED_BOX for row in record.rows[3:]), record.story()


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
            (maximized_by_second_press if after == QUICK_PRESS else dragged)(record)
            return record

    results.check('1a', 'the Terminal, unfocused: one press, hold and drag', single, False)
    results.check('1b', 'the Terminal, focused: one press, hold and drag', single, True)
    for after in SLOW_PRESSES:
        results.check('1c', f'the Terminal, unfocused: click, {after} ms later press, hold and drag', double, after)
    results.check('1c', f'KNOWN GAP the Terminal: second press {QUICK_PRESS} ms later, hold and drag still maximizes',
                  double, QUICK_PRESS)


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
                (maximized_by_second_press if after == QUICK_PRESS else dragged)(record)
                return record
            finally:
                for window in (client, other):
                    if window:
                        app.close(window)

        for number, further, behind in ((1, 0, False), (2, 100, False), (3, 0, True), (3, 100, True)):
            along = ON_BAR if further else ON_TEXT
            where = ('at the same point' if not further else f'{further} px further') + (
                ', window behind another' if behind else '')
            for after in SLOW_PRESSES:
                results.check(number, f'second press {after} ms later {where}, then drag', case, after, along, further,
                              behind)
            gap = 'KNOWN GAP click then drag maximizes' if not further else 'KNOWN GAP labwc ignores the distance'
            results.check(number, f'{gap}: second press {QUICK_PRESS} ms later {where}', case, QUICK_PRESS, along,
                          further, behind)

        def across():
            client = app.window(colour=COLOURS[0])
            app.place(client, 300, 400)
            record = two_presses(app, client, after=QUICK_PRESS, along=ON_TEXT, further=ON_BAR - ON_TEXT)
            app.close(client)
            dragged(record)
            return record

        results.check(2, f'second press {QUICK_PRESS} ms later on the empty bar, after one on the title text', across)


def check_kept(results):
    """What must stay: a real double-click, and every screen edge with the pointer pushed against it."""
    with DragSession(4, 'kept') as app:
        app.start()

        def double_click(after):
            client = app.window(colour=COLOURS[0])
            old = app.place(client, 300, 400)
            record = Recorder(app, client)
            for state, at in ((True, grip(old)), (False, grip(MAXIMIZED_BOX, 500))):
                record.press(at, settle=False)
                record.release(settle=False)
                record.press(at, after=after)
                record.release()
                assert record.rows[-1]['maximized'] == state, record.story()
                assert record.rows[-1]['box'] == (MAXIMIZED_BOX if state else old), record.story()
            app.close(client)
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


def main():
    check_bus()
    results = Results()
    for check in (check_terminal, check_presses, check_kept, check_top, check_maximized, check_places):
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
