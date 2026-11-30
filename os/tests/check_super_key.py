"""Explicit check of the image's Super bindings in a disposable labwc."""

import fcntl
import itertools
import json
import os
from pathlib import Path
import shlex
import subprocess
import sys
import time
import xml.etree.ElementTree as ET

from PIL import Image

from laptop_home_headless import Headless, ROOT, scratch, wait_for

CONFIG = ROOT / 'os/config/usr/share/aresos/labwc/rc.xml'
MARKERS = {
    '/usr/libexec/aresos-desktop search': 'search',
    '/usr/bin/systemctl --user kill --signal=SIGKILL aresos-home.scope': 'kill-home',
    '/usr/bin/aresos-terminal --recovery': 'terminal',
    '/usr/libexec/aresos-desktop hide-cover': 'hide-cover',
}
RECOVERY = ['kill-home', 'terminal', 'hide-cover']
SUPER, CTRL, ESCAPE = 'Super_L', 'Control_L', 'Escape'
COLOUR = (54, 89, 140)


def marker_config(gui, marker_log):
    tree = ET.parse(CONFIG)
    for action in tree.iter('action'):
        if action.get('name', '').lower() == 'execute':
            marker = MARKERS.get(action.get('command'), 'other-execute')
            # labwc launches these asynchronously. Record the child PID so we can read dispatch order.
            action.set('command', shlex.join([
                '/usr/bin/sh', '-c', 'printf "%s %s\\n" "$$" "$1" >> "$2"', 'marker', marker, str(marker_log),
            ]))
    tree.write(gui.config / 'rc.xml', encoding='utf-8', xml_declaration=True)
    for name in ('autostart', 'shutdown', 'environment'):
        (gui.config / name).touch()


def start_window(path):
    display = os.environ['WAYLAND_DISPLAY']
    assert display != 'wayland-0' and os.environ['XDG_RUNTIME_DIR'] == str(path / 'run')
    os.environ.pop('DISPLAY', None)
    subprocess.run(['/usr/bin/wlr-randr', '--output', 'HEADLESS-1', '--custom-mode', '1920x1080'],
                   check=True, timeout=5)
    parent = path / 'parent.tmp'
    parent.write_text(json.dumps(dict(pid=int(os.environ['LABWC_PID']), display=display)))
    parent.rename(path / 'parent.json')
    os.execv('/usr/bin/foot', ['foot', '--app-id=super-key-fixture', '--window-size-pixels=600x400',
                             '-o', 'colors-dark.background=36598c', '/usr/bin/sleep', '90'])


def check(gui, marker_log):
    parent = gui.parent()
    first_pid = parent['pid']
    pid_max = int(Path('/proc/sys/kernel/pid_max').read_text())
    env = dict(gui.env, WAYLAND_DISPLAY=parent['display'])
    snapshot = gui.path / 'frame.png'

    def pixels(*points):
        subprocess.run(['/usr/bin/grim', '-o', 'HEADLESS-1', str(snapshot)], env=env, check=True, timeout=5)
        with Image.open(snapshot) as frame:
            assert frame.size == (1920, 1080), frame.size
            return [frame.convert('RGB').getpixel(point) for point in points]

    wait_for(lambda: pixels((960, 540)) == [COLOUR])
    seen = []

    def collect():
        time.sleep(0.2)
        lines = []
        for line in marker_log.read_text().splitlines():
            pid, name = line.split()
            lines.append(((int(pid) - first_pid) % pid_max, name))
        order = [name for _, name in sorted(lines)]
        assert order[:len(seen)] == seen, 'a marker arrived after its input case ended'
        markers = order[len(seen):]
        seen.extend(markers)
        return markers

    def must_hold(name, expected=()):
        markers = collect()
        assert markers == list(expected), f'{name}: expected {list(expected)}, got {markers}'
        print(f'MUST HOLD {name}: {", ".join(markers) or "no markers"}', flush=True)

    def recorded(name):
        markers = collect()
        assert all(marker == 'search' for marker in markers), (name, markers)
        print(f'RECORDED {name}: {len(markers)} search markers', flush=True)

    with gui.virtual_input(layout='us') as device:
        def chord(keys):
            for key in keys:
                device.key(key, True)
            for key in reversed(keys):
                device.key(key, False)

        device.key(SUPER, True)
        must_hold('lone Super press')
        device.key(SUPER, False)
        must_hold('lone Super release', ['search'])
        device.key(SUPER, True)
        time.sleep(2)
        must_hold('Super held 2 s')
        device.key(SUPER, False)
        must_hold('held Super release', ['search'])
        for key in ('x', 'Tab'):
            chord((SUPER, key))
            must_hold(f'Super+{key}')
        for keys in itertools.permutations((SUPER, CTRL, ESCAPE)):
            chord(keys)
            must_hold(' then '.join(keys), RECOVERY if keys[-1] == ESCAPE else [])

        device.press(SUPER)
        must_hold('lone Super after chords', ['search'])

        device.key(SUPER, True)
        device.click()
        device.key(SUPER, False)
        recorded('Super through a window click')

        device.key(SUPER, True)
        device.click(120, 120)
        device.key(SUPER, False)
        recorded('Super through a background click')

        # The compositor tracks consecutive left presses for double-click recognition.
        time.sleep(0.6)
        device.move(960, 540)
        device.key(SUPER, True)
        device.button(True)
        device.move(980, 540)
        device.move(1380, 540)
        device.button(False)
        device.key(SUPER, False)

        def window_moved():
            left, right = pixels((960, 540), (1380, 540))
            return left != COLOUR and right == COLOUR

        try:
            wait_for(window_moved, duration=3)
        except AssertionError as error:
            observed = pixels((960, 540), (1380, 540))
            raise AssertionError(f'the drag did not move the window as expected: {observed}') from error
        recorded('Super through a window drag')

        for releases in (('x', SUPER), (SUPER, 'x')):
            for key in ('x', SUPER):
                device.key(key, True)
            for key in releases:
                device.key(key, False)
            recorded(f'letter held across Super, release {" then ".join(releases)}')


class SuperCheck(Headless):
    def __enter__(self):
        startup = shlex.join([sys.executable, str(Path(__file__).resolve()), '--window', str(self.path)])
        return self.start_session('/usr/bin/labwc', '-C', str(self.config), '-S', startup)


def main():
    with scratch() as directory:
        path = Path(directory)
        gui = SuperCheck(path, path / 'unused.sock', layer=False)
        gui.env['LABWC_UPDATE_ACTIVATION_ENV'] = 'false'
        marker_log = path / 'markers'
        marker_log.touch()
        marker_config(gui, marker_log)
        with (gui.runtime / 'wayland-0.lock').open('w') as reserved:
            # Make labwc choose a private socket with a different name from the real desktop.
            fcntl.flock(reserved, fcntl.LOCK_EX)
            with gui:
                check(gui, marker_log)


if __name__ == '__main__':
    if len(sys.argv) == 3 and sys.argv[1] == '--window':
        start_window(Path(sys.argv[2]))
    else:
        main()
