"""Explicit native-home check using the real helper and an isolated labwc session."""

from contextlib import contextmanager
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import socket
import subprocess
import sys
import time

from home_headless import HomeHeadless, PROGRAM, ROOT, rig_rc, session, wait_for
from laptop_home_headless import scratch

SHELL = ROOT / 'os/config/usr/libexec/aresos-shell'
EVIDENCE = ROOT / 'reviews/365-home-black/evidence'
SIZE = (1920, 1080)
BLACK = (13, 13, 16)
SHOWN = 'aresos-home: picture shown on HEADLESS-1'
REMOVED = 'aresos-home: picture removed from HEADLESS-1'


@contextmanager
def managed_helper(path, env, spawn):
    """Stand in for the supervisor's packet socket and wait for the real helper's acks."""
    supervisor, status = socket.socketpair(socket.AF_UNIX, socket.SOCK_SEQPACKET)
    with supervisor:
        with status, (path / 'helper.log').open('a') as log:
            helper = spawn([str(SHELL), '--registry', str(path / 'registry')],
                           dict(env, ARESOS_SHELL_STATUS_FD=str(status.fileno())),
                           pass_fds=(status.fileno(),), stdout=log, stderr=log)
        seq = 0

        def state(world):
            nonlocal seq
            seq += 1
            supervisor.sendall(json.dumps(dict(op='state', seq=seq, world=world, launch=None)).encode())
            deadline = time.monotonic() + 10
            while (remaining := deadline - time.monotonic()) > 0:
                supervisor.settimeout(remaining)
                packet = supervisor.recv(4096)
                if not packet:
                    break
                message = json.loads(packet)
                if message.get('event') == 'ack' and message.get('seq') == seq:
                    return
            raise AssertionError(f'the helper did not acknowledge {world}')

        state('off')
        yield helper, state


def inside_fixture(path, layer_env, env, spawn):
    from PIL import Image

    registry = subprocess.check_output(['/usr/bin/wayland-info'], env=env, text=True, timeout=5)
    versions = [int(version) for version in re.findall(r"interface: 'wl_output',\s+version:\s*(\d+)", registry)]
    assert len(versions) == 1 and versions[0] >= 4, f'expected a named wl_output, offered versions {versions}'
    print(f'HOME_CHECK wl_output version {versions[0]}', flush=True)

    def foot(app_id, title, colour):
        return spawn(['/usr/bin/foot', f'--app-id={app_id}', f'--title={title}',
                      '-o', f'colors-dark.background={colour}', '/usr/bin/sleep', '120'], env)

    def capture(name, colour, *, solid=False, maximized=False):
        destination = path / f'step-4-{name}.png'
        points = [(SIZE[0] // 2, SIZE[1] // 2)]
        if maximized:
            points.extend((x, y) for x in (0, SIZE[0] - 1) for y in (0, SIZE[1] - 1))
        observed = None

        def painted():
            nonlocal observed
            subprocess.run(['/usr/bin/grim', '-o', 'HEADLESS-1', str(destination)],
                           env=env, check=True, timeout=5)
            with Image.open(destination) as frame:
                image = frame.convert('RGB')
                assert image.size == SIZE, image.size
                if solid:
                    observed = image.getextrema()
                    return observed == tuple((value, value) for value in colour)
                observed = [image.getpixel(point) for point in points]
                return all(pixel == colour for pixel in observed)

        try:
            wait_for(painted, duration=8)
        except AssertionError as error:
            raise AssertionError(f'{name} expected RGB {colour}, observed {observed}') from error

    credentials = dict(ARESOS_VIEW_TOKEN=secrets.token_urlsafe(32))
    home_log = path / 'home.log'

    def changes(line):
        return home_log.read_text().splitlines().count(line)

    def has_buffers():
        assert home.poll() is None, 'the native home exited'
        return 'gdk-wayland' in smaps.read_text()

    def removed(count):
        wait_for(lambda: changes(REMOVED) == count and not has_buffers())

    def restored(count):
        wait_for(lambda: changes(SHOWN) == count and has_buffers())

    with managed_helper(path, env | credentials, spawn) as (helper, state):
        with home_log.open('w') as log:
            home = spawn([str(PROGRAM)], env | layer_env | credentials, stdout=log, stderr=log)
        smaps = Path(f'/proc/{home.pid}/smaps')
        restored(1)
        capture('off', BLACK, solid=True)
        print('HOME_CHECK off shows RGB (13, 13, 16) in all 1920 × 1080 pixels', flush=True)

        state('starting')
        world = foot('aresos-desktop', 'World stand-in', '36598c')
        capture('stack-world', (54, 89, 140), maximized=True)
        app = foot('foot', 'Plain Foot', '8c5936')
        capture('stack-foot', (140, 89, 54))
        assert world.poll() is None and has_buffers() and changes(REMOVED) == 0
        app.terminate()
        app.wait(5)
        print('HOME_CHECK image rules stack the maximized world and plain Foot above the picture', flush=True)

        state('awake')
        removed(1)
        print('HOME_CHECK awake removes the surface and every gdk-wayland mapping', flush=True)
        state('off')
        restored(2)
        world.terminate()
        world.wait(5)
        capture('off-again', BLACK, solid=True)
        print('HOME_CHECK off restores the picture and its buffers', flush=True)

        helper.kill()
        helper.wait(5)
        capture('helper-down', BLACK, solid=True)
        assert changes(SHOWN) == 2 and changes(REMOVED) == 1
        print('HOME_CHECK the same picture stays up after SIGKILL of the helper', flush=True)

    with managed_helper(path, env | credentials, spawn) as (_, state):
        world = foot('aresos-desktop', 'World stand-in', '36598c')
        state('awake')
        removed(2)
        world.terminate()
        world.wait(5)
        restored(3)
        capture('world-closed', BLACK, solid=True)
        print('HOME_CHECK the same home follows screens from the replacement helper and restores the picture on close',
              flush=True)

    for log in (home_log, path / 'helper.log', path / 'state/aresos/shell.log'):
        assert credentials['ARESOS_VIEW_TOKEN'] not in log.read_text(), 'a fixture log contains a view token'


class HomeCheck(HomeHeadless):
    def __enter__(self):
        return self.start_session(sys.executable, str(Path(__file__).resolve()), '--inside-fixture', str(self.path),
                                  json.dumps(self.layer_env))


def main():
    with scratch() as directory:
        path = Path(directory)
        gui = HomeCheck(path, path / 'run/aresos/shell.sock')
        # Every Execute a marker (B366): the image's rc.xml now holds the recovery key's systemctl kill.
        (gui.config / 'rc.xml').write_text(rig_rc(path))
        (path / 'registry').mkdir()
        with gui:
            assert gui.process.wait(timeout=90) == 0, 'the isolated native-home check failed'
            gui.log.seek(0)
            for line in gui.log:
                if line.startswith('HOME_CHECK '):
                    print(line.removeprefix('HOME_CHECK '), end='')
            EVIDENCE.mkdir(parents=True, exist_ok=True)
            for screenshot in path.glob('step-4-*.png'):
                shutil.copyfile(screenshot, EVIDENCE / screenshot.name)


if __name__ == '__main__':
    if len(sys.argv) == 4 and sys.argv[1] == '--inside-fixture':
        path = Path(sys.argv[2])
        assert os.environ['WLR_BACKENDS'] == 'headless' and os.environ['XDG_RUNTIME_DIR'] == str(path / 'run')
        session(path, lambda env, spawn: inside_fixture(path, json.loads(sys.argv[3]), env, spawn))
    else:
        main()
