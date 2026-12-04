"""Explicit managed-helper check with a private headless labwc and session bus.

Run with python3 os/tests/check_aresos_shell_session.py as an unprivileged user.
The check uses a stand-in scope launcher to keep the app out of the user's systemd
manager. The helper, Foot windows and Wayland and shell sockets are real.
"""
from contextlib import ExitStack
from io import BytesIO
import json
import os
from pathlib import Path
import secrets
import select
import signal
import socket
import subprocess
import sys
import tempfile
import time
from types import SimpleNamespace

from PIL import Image, ImageChops

from check_aresos_shell_headless import SESSION_BUS
from home_headless import rig_rc
from laptop_home_headless import Headless
from test_aresos_shell import ROOT, shell


INSTANCE = 'session-check'
APP_ID = 'session-check-app'
OTHER_APP = 'session-check-other'
DESKTOP = 'aresos-desktop'
WIRE = 'aresos-shell/1.3'
APP_COLOR = (34, 89, 116)
HELPER_BOOTSTRAP = """
import sys
from test_aresos_shell import shell
shell.LOG.disabled = False
shell.SYSTEMD_RUN = sys.argv.pop(1)
shell.LIST_SCOPES = ['/usr/bin/false']
sys.exit(shell.main())
"""


def wait_for(description, predicate, timeout=10):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if result := predicate():
            return result
        time.sleep(0.02)
    raise AssertionError(f'timed out waiting for {description}')


def stop(process):
    if process.poll() is None:
        os.killpg(process.pid, signal.SIGTERM)
        try:
            process.wait(timeout=4)
        except subprocess.TimeoutExpired:
            os.killpg(process.pid, signal.SIGKILL)
            process.wait(timeout=4)


def window_command(app_id, *options):
    return ['/usr/bin/foot', '--app-id', app_id, *options, '/usr/bin/sleep', '60']


def app_box(env):
    capture = subprocess.check_output(['/usr/bin/grim', '-t', 'ppm', '-'], env=env, timeout=5)
    with Image.open(BytesIO(capture)) as image:
        red, green, blue = (band.point(lambda value: 255 if value == target else 0)
                            for band, target in zip(image.convert('RGB').split(), APP_COLOR))
        return ImageChops.multiply(ImageChops.multiply(red, green), blue).getbbox()


class FocusHistory(shell.Windows):
    def __init__(self):
        super().__init__()
        self.activations = []

    def done(self, handle):
        window = self.toplevels.get(handle)
        was_active = window and window.activated
        super().done(handle)
        if window and window.activated and not was_active:
            self.activations.append(window.app_id)

    def focused(self, app_id):
        active = self.activated()
        return len(active) == 1 and self.toplevels[next(iter(active))].app_id == app_id


class Peer:
    def __init__(self, resources, path):
        self.sock = resources.enter_context(socket.socket(socket.AF_UNIX, socket.SOCK_STREAM))
        self.sock.settimeout(10)
        self.sock.connect(str(path))
        self.reader = resources.enter_context(self.sock.makefile('rb'))
        self.next_id = 0

    def until(self, predicate, description):
        deadline = time.monotonic() + 10
        while (remaining := deadline - time.monotonic()) > 0:
            self.sock.settimeout(remaining)
            try:
                line = self.reader.readline()
            except TimeoutError:
                break
            assert line, f'peer closed before {description}'
            message = json.loads(line)
            if predicate(message):
                return message
        raise AssertionError(f'timed out waiting for {description}')

    def request(self, op, **fields):
        self.next_id += 1
        request_id = f'check-{self.next_id}'
        message = dict(protocol=WIRE, id=request_id, op=op, **fields)
        self.sock.sendall(json.dumps(message).encode() + b'\n')
        return self.until(lambda reply: reply.get('id') == request_id, op)

    def hello(self, minor=2, **fields):
        return self.request('hello', major=1, minor=minor, instance=INSTANCE, **fields)

    def desktop(self, nonce, *, focus_events=False):
        caps = ['open_app', 'home_state', 'world_ready', 'shell_search', 'activate_app', 'world_picked']
        if focus_events:
            caps.append('shell_focus')
        return self.hello(minor=3, nonce=nonce, capabilities=caps)

    def expect_closed(self):
        assert self.reader.readline() == b'', 'old peer still receives data'


def send_state(status, state):
    status.sendall(json.dumps(state).encode())


def expect_ack(status, seq, listener=None):
    deadline = time.monotonic() + 10
    while (remaining := deadline - time.monotonic()) > 0:
        status.settimeout(remaining)
        try:
            packet = status.recv(8192)
        except TimeoutError:
            break
        assert packet, 'helper closed the status socket before the ack'
        message = json.loads(packet)
        if message.get('event') == 'ack':
            if listener is not None:
                # Probe as soon as the first ack is observed, without waiting for the socket path.
                with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as probe:
                    probe.settimeout(0.2)
                    probe.connect(str(listener))
            assert message == {'event': 'ack', 'seq': seq}, 'wrong ack'
            return
    raise AssertionError('timed out waiting for a status ack')


def main():
    assert os.geteuid() != 0, 'run unprivileged to check the read-only home directory'
    work = ROOT / '.work'
    work.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=work, prefix='hs-') as tmp, ExitStack() as resources:
        folder = Path(tmp)
        env = {'PATH': '/usr/bin:/bin', 'LANG': 'C.UTF-8', 'TERM': 'xterm-256color',
               'WLR_BACKENDS': 'headless', 'WLR_RENDERER': 'pixman', 'WLR_HEADLESS_OUTPUTS': '1',
               'LABWC_UPDATE_ACTIVATION_ENV': '0', 'XDG_SESSION_TYPE': 'wayland',
               'PYTHONDONTWRITEBYTECODE': '1'}
        for key, name in [('HOME', 'home'), ('XDG_RUNTIME_DIR', 'r'), ('XDG_CONFIG_HOME', 'config'),
                          ('XDG_CONFIG_DIRS', 'config-system'), ('XDG_DATA_HOME', 'data'),
                          ('XDG_DATA_DIRS', 'data-system'), ('XDG_CACHE_HOME', 'cache'),
                          ('XDG_STATE_HOME', 'state'), ('TMPDIR', 'tmp')]:
            path = folder / name
            path.mkdir(mode=0o700)
            env[key] = str(path)

        def spawn(args, *, pass_fds=(), **extra_env):
            process = subprocess.Popen(args, env=env | extra_env, cwd=folder, pass_fds=pass_fds,
                                       stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                       stderr=subprocess.DEVNULL, start_new_session=True)
            resources.callback(stop, process)
            return process

        runtime = Path(env['XDG_RUNTIME_DIR'])
        (runtime / 'wayland-0.lock').mkdir()  # Reserve the owner's usual socket name even inside the private runtime.
        bus = runtime / 'bus'
        bus_config = folder / 'bus.conf'
        bus_config.write_text(SESSION_BUS.format(path=bus))
        env.update(DBUS_SESSION_BUS_ADDRESS=f'unix:path={bus}',
                   DBUS_SYSTEM_BUS_ADDRESS=f'unix:path={runtime / "no-system-bus"}')
        spawn(['/usr/bin/dbus-daemon', '--config-file=' + str(bus_config), '--nofork', '--nopidfile'])
        wait_for('the private bus', bus.is_socket)
        (Path(env['XDG_CONFIG_HOME']) / 'rc.xml').write_text(rig_rc(folder))
        spawn(['/usr/bin/labwc', '--config-dir', env['XDG_CONFIG_HOME']])
        display = wait_for('the private Wayland socket',
                           lambda: next((p for p in runtime.glob('wayland-*') if p.is_socket()), None))
        assert display.name != 'wayland-0'
        env['WAYLAND_DISPLAY'] = str(display)
        windows = FocusHistory()
        observer = shell.ForeignToplevels.connect(windows, env)
        resources.enter_context(observer.sock)

        def observe(predicate):
            observer.drain()
            return predicate()

        offers = {name: ver for name, (interface, ver) in observer.globals.items() if interface == 'wl_output'}
        assert offers, 'headless labwc offered no wl_output'
        for name, version in offers.items():
            assert bool(windows.output_names.get(observer.outputs[name])) == (version >= 4), 'output name mismatch'
        versions = ', '.join(map(str, sorted(set(offers.values()))))
        print(f'wl_output advertised version: {versions}', flush=True)

        registry = folder / 'registry'
        registry.mkdir()
        color = bytes(APP_COLOR).hex()
        (registry / 'app.json').write_text(json.dumps(dict(schema=1, id=APP_ID, name='Session check app',
            argv=window_command(APP_ID, '--window-size-pixels=600x360', '-o', 'colors-dark.background=' + color),
            window=dict(app_ids=[APP_ID], instance='single'))))
        (registry / 'other.json').write_text(json.dumps(dict(schema=1, id=OTHER_APP, name='Session check other',
            argv=window_command(OTHER_APP), window=dict(app_ids=[OTHER_APP], instance='single'))))
        scope_launcher = folder / 'scope-launcher'
        scope_launcher.write_text('#!/usr/bin/sh\nwhile [ "$#" -gt 0 ]; do\n'
                                  '    if [ "$1" = -- ]; then shift; exec "$@"; fi\n'
                                  '    shift\ndone\nexit 2\n')
        scope_launcher.chmod(0o700)
        home_file = folder / 'saved' / 'home.json'
        home_file.parent.mkdir(mode=0o500)
        resources.callback(home_file.parent.chmod, 0o700)
        listener = runtime / 'aresos/shell.sock'
        log = Path(env['XDG_STATE_HOME']) / 'aresos/shell.log'
        token = secrets.token_urlsafe(32)
        nonce, next_nonce, restored_nonce = (secrets.token_urlsafe(24) for _ in range(3))

        def start_helper():
            supervisor, helper_end = socket.socketpair(socket.AF_UNIX, socket.SOCK_SEQPACKET)
            resources.enter_context(supervisor)
            with helper_end:
                process = spawn([sys.executable, '-c', HELPER_BOOTSTRAP, str(scope_launcher),
                                 '--registry', str(registry)], pass_fds=(helper_end.fileno(),),
                                PYTHONPATH=str(Path(__file__).resolve().parent), ARESOS_DESKTOP_INSTANCE=INSTANCE,
                                ARESOS_VIEW_TOKEN=token, ARESOS_SHELL_HOME_FILE=str(home_file),
                                ARESOS_SHELL_STATUS_FD=str(helper_end.fileno()))
            return process, supervisor

        def state(seq, nonce=None, keep=False):
            return dict(op='state', seq=seq, world='starting' if nonce else 'off',
                        launch=dict(nonce=nonce, keep_foreground=keep) if nonce else None)

        helper, status = start_helper()
        # The helper cannot finish its managed startup before the initial state is supplied.
        assert not select.select([status], [], [], 0.2)[0], 'unexpected status before the initial state'
        send_state(status, state(1))
        expect_ack(status, 1, listener)
        view = Peer(resources, listener)
        assert view.hello(role='view', view='session-check', token=token)['ok'], 'view hello refused'
        early = Peer(resources, listener)
        refusal = early.desktop(nonce)
        assert refusal.get('ok') is False and refusal.get('error') == 'not_ready', 'expected not_ready'
        early.expect_closed()
        send_state(status, state(2, nonce))
        expect_ack(status, 2)
        old_desktop = Peer(resources, listener)
        assert old_desktop.desktop(nonce)['ok'], 'first desktop hello refused'

        current = state(3, next_nonce)
        send_state(status, current)
        expect_ack(status, 3)
        old_desktop.expect_closed()
        assert view.request('get_home')['ok'], 'view lost on nonce change'
        desktop = Peer(resources, listener)
        assert desktop.desktop(next_nonce)['ok'], 'new desktop hello refused'
        print('serving ack, view and desktop hello, not_ready, and nonce handover: PASS', flush=True)

        row = dict(id=APP_ID, short='check', group='system_tools', slot=2, cells='a' * 144)
        assert desktop.request('publish_home', revision='1', part=0, last=True, palette={'a': '#aabbcc'},
                               apps=[row])['ok'], 'publish refused with read-only storage'
        wait_for('the home write failure', lambda: 'home file writes failed (PermissionError, errno 13)'
                 in log.read_text())
        assert view.request('get_home').get('revision') == '1', 'home missing from memory'
        for _ in range(2):
            time.sleep(1)
            send_state(status, current)
            expect_ack(status, 3)
        assert not home_file.exists(), 'home file written in a read-only folder'
        print('read-only home publish and repeated beats: PASS', flush=True)

        helper.kill()
        helper.wait(timeout=4)
        status.close()
        helper, status = start_helper()
        send_state(status, current)
        expect_ack(status, 3, listener)
        desktop = Peer(resources, listener)
        assert desktop.desktop(next_nonce)['ok'], 'desktop hello refused after helper restart'
        assert desktop.request('open_app', app_id=APP_ID)['ok'], 'check app failed to open'
        wait_for('the launched app to take focus', lambda: observe(lambda: windows.focused(APP_ID)))
        print('killed helper, same-state restart and open_app: PASS', flush=True)

        send_state(status, state(4, restored_nonce, keep=True))
        expect_ack(status, 4)
        desktop.expect_closed()
        desktop = Peer(resources, listener)
        assert desktop.desktop(restored_nonce, focus_events=True)['ok'], 'restored desktop hello refused'
        windows.activations.clear()
        spawn(window_command(DESKTOP))
        wait_for('the desktop to take focus and give it back',
                 lambda: observe(lambda: windows.activations[-2:] == [DESKTOP, APP_ID]
                                 and windows.focused(APP_ID)))
        print('restored desktop took focus and returned it to the app: PASS', flush=True)

        assert desktop.request('world_ready', instance=INSTANCE, nonce=restored_nonce,
                               world={'desktop': True, 'id': 'session-check'})['ok'], 'world readiness refused'
        helper.send_signal(signal.SIGUSR1)
        desktop.until(lambda message: message.get('event') == 'shell_search', 'shell_search after SIGUSR1')
        wait_for('Super to focus the desktop', lambda: observe(lambda: windows.focused(DESKTOP)))
        app, = [window for window in windows.toplevels.values() if window.app_id == APP_ID]
        assert not app.minimized, 'Super minimized the part-screen app'
        print('SIGUSR1 focuses the desktop and sends shell_search: PASS', flush=True)

        before = wait_for('the app pixels', lambda: app_box(env))
        x, y = 60, 1000
        assert not (before[0] <= x < before[2] and before[1] <= y < before[3]), 'click must be beside the app'
        rig = SimpleNamespace(runtime=runtime, parent=lambda: {'display': display})
        with Headless.virtual_input(rig, layout='us') as device:
            device.click(x, y)
        other = spawn(window_command(OTHER_APP))
        wait_for('the other app to take focus', lambda: observe(lambda: windows.focused(OTHER_APP)))
        desktop.until(lambda message: message.get('reason') == 'app_activated' and message.get('app_id') == OTHER_APP,
                      'helper sees the newly opened app in focus')
        # A click that reaches the helper this late must leave both windows up.
        assert desktop.request('world_picked')['ok']
        new_app, = [window for window in windows.toplevels.values() if window.app_id == OTHER_APP]
        time.sleep(0.55)
        assert observe(lambda: windows.focused(OTHER_APP) and not new_app.minimized and not app.minimized), (
            'a stale world click put away an app')
        print('a delayed click leaves the newly opened app and its neighbor up: PASS', flush=True)

        stop(other)
        desktop.until(lambda message: message.get('reason') == 'app_closed'
                      and message.get('app_id') == OTHER_APP, 'helper return after the other app closed')
        wait_for('the helper to return focus to the world', lambda: observe(lambda: windows.focused(DESKTOP)))
        assert not app.minimized, 'the helper return minimized the part-screen app'
        print('closing the other app returns to the world and keeps the part-screen app: PASS', flush=True)

        assert desktop.request('activate_app', app_id=APP_ID).get('state') == 'activated'
        wait_for('the app to regain focus', lambda: observe(lambda: windows.focused(APP_ID)))
        wait_for('the app pixels at their original bounds', lambda: app_box(env) == before)
        time.sleep(0.55)  # Keep the switch separate from the preceding slot activation.
        with Headless.virtual_input(rig, layout='us') as device:
            device.key('Alt_L', True)
            device.press('Tab')
            device.key('Alt_L', False)
        wait_for('the world to take focus from the window switcher', lambda: observe(lambda: windows.focused(DESKTOP)))
        # Give the helper a turn after the focus event. The window must remain painted beside the world.
        time.sleep(0.55)
        assert observe(lambda: not app.minimized) and app_box(env) == before, 'window switching put the app away'
        print('keyboard window switching leaves the part-screen app in place: PASS', flush=True)

        with Headless.virtual_input(rig, layout='us') as device:
            device.click(x, y)
        # The Foot stand-in has no mod. Send the request a real client sends when the press reaches the world.
        assert desktop.request('world_picked')['ok']
        wait_for('the part-screen app to minimize', lambda: observe(lambda: app.minimized))
        wait_for('the minimized app to disappear from the output', lambda: app_box(env) is None)
        assert desktop.request('activate_app', app_id=APP_ID).get('state') == 'activated'
        wait_for('the same app window to regain focus', lambda: observe(lambda: windows.focused(APP_ID)
                 and not app.minimized and windows.toplevels.get(app.handle) is app))
        after = wait_for('the restored app pixels', lambda: app_box(env))
        assert before == after, f'app moved or changed size: {before} -> {after}'
        print(f'world click minimizes the app; activate_app restores the same window at {after}: PASS', flush=True)
        status.close()
        assert helper.wait(timeout=4) == 0, 'managed helper failed to exit cleanly on status EOF'
        logged = log.read_text()
        assert not any(value in logged for value in (token, nonce, next_nonce, restored_nonce)), 'credential in log'
    print('HEADLESS_SHELL_SESSION_PASSED')


if __name__ == '__main__':
    main()
