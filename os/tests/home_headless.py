"""Run the native home and capture its Wayland traffic in a disposable labwc."""

from contextlib import closing
import ctypes
import json
import os
from pathlib import Path
import re
import signal
import subprocess
import sys
import time

from laptop_home_headless import Headless, ROOT, load_program, wait_for
from laptop_home_helper import StandIn, TOKEN

PROGRAM = ROOT / 'os/config/usr/libexec/aresos-home'
PROTOCOL = 'aresos-shell/1.3'
NONCE = 'fixture-nonce'


def screens(name='HEADLESS-1', world='off', *, on_output=False):
    return dict(protocol=PROTOCOL, event='screens', world=world, screens=[
        dict(name=name, home=True, world=on_output, covered=False, bar='none', reserve=False)])


def wire(*messages):
    return b''.join(json.dumps(message).encode() + b'\n' for message in messages)


class ScreensHelper(StandIn):
    """The old fixture's socket lifecycle, with a hello and screens in a single write."""

    def __init__(self, path, first=None, *, grant=True, accept=True):
        super().__init__(path, count=0)
        self.first, self.grant, self.accept = first, grant, accept

    def answer(self, peer, request):
        if request['op'] != 'hello':
            return
        reply = dict(protocol=PROTOCOL, id=request['id'], ok=self.accept, minor=3,
                     capabilities=['views', 'screens'] if self.grant else ['views'])
        peer.wfile.write(wire(reply) + (wire(self.first) if self.first is not None else b''))

    def send_screens(self, message):
        with self.lock:
            for peer in self.peers:
                peer.wfile.write(wire(message))


class HomeHeadless(Headless):
    def __init__(self, path, socket_path, *, outputs=1):
        super().__init__(path, socket_path, layer=True)
        self.env.update(WLR_HEADLESS_OUTPUTS=str(outputs), LABWC_UPDATE_ACTIVATION_ENV='0')
        self.trace = path / 'home.log'

    def __enter__(self):
        return self.start_session(sys.executable, str(Path(__file__).resolve()), 'session', str(self.path))

    def start_home(self, preload='layer', *, environment_probe=False):
        settings = dict(self.layer_env, ARESOS_LAUNCH_NONCE=NONCE, ARESOS_VIEW_TOKEN=TOKEN)
        if preload != 'layer':
            settings.pop('LD_PRELOAD')
        if preload == 'libm':
            settings['LD_PRELOAD'] = 'libm.so.6'
        command = ([sys.executable, str(Path(__file__).resolve()), 'probe', str(self.path)]
                   if environment_probe else [str(PROGRAM)])
        self.pid = self.request('spawn', command=command, settings=settings)

    def log_text(self):
        return self.trace.read_text()

    def layers(self):
        """The live surface IDs and their requested output IDs and layer, from the actual protocol."""
        layers = {}
        for line in self.log_text().splitlines():
            if made := re.search(r'get_layer_surface\(new id zwlr_layer_surface_v1(#\d+), wl_surface#\d+, '
                                 r'wl_output(#\d+), (\d+), "aresos-picture"\)', line):
                layer, output, level = made.groups()
                layers[layer] = (output, int(level))
            if gone := re.search(r'zwlr_layer_surface_v1(#\d+)\.destroy\(', line):
                layers.pop(gone[1], None)
        return layers

    def layer_output(self):
        layers = self.layers()
        if len(layers) == 1:
            output, _level = next(iter(layers.values()))
            if match := re.search(rf'wl_output{output}\.name\("([^"]+)"\)', self.log_text()):
                return match[1]

    def capture(self, output='HEADLESS-1'):
        self.request('capture', output=output)
        return self.path / 'picture.png'

    def output_mode(self, size):
        self.request('output-mode', size=size)

    def watch_windows(self, windows):
        from test_aresos_shell import shell

        client = shell.ForeignToplevels.connect(windows, dict(WAYLAND_DISPLAY=self.parent()['display']))
        client.sock.settimeout(5)
        return closing(client.sock), client


def write(path, name, value):
    temporary = path / (name + '.tmp')
    temporary.write_text(json.dumps(value))
    temporary.replace(path / (name + '.json'))


def probe(path):
    """Observe the environments at the real entry's boundary, without recording their values."""
    program = load_program(PROGRAM)
    libc = ctypes.CDLL(None)
    libc.getenv.argtypes = [ctypes.c_char_p]
    libc.getenv.restype = ctypes.c_char_p
    keys = ('ARESOS_VIEW_TOKEN', 'LD_PRELOAD', 'ARESOS_LAUNCH_NONCE',
            'ARESOS_SHELL_SOCKET', 'ARESOS_DESKTOP_INSTANCE')

    def absent():
        return [key not in os.environ and libc.getenv(key.encode()) is None for key in keys]

    before = absent()
    load_gui = program.load_gui

    def load():
        write(path, 'environment', {'before': before, 'after': absent(), 'token_read': token == TOKEN})
        return load_gui()

    token = program.take_token()
    program.load_gui = load
    return program.run(token)


def session(path, check=None):
    """Keep labwc and the home as separate children so we can observe either one's exit."""
    running = True

    def stop(*_):
        nonlocal running
        running = False

    signal.signal(signal.SIGTERM, stop)
    children = []

    def spawn(command, env, **options):
        child = subprocess.Popen(command, env=env, stdin=subprocess.DEVNULL, **options)
        children.append(child)
        return child

    try:
        labwc = spawn(['/usr/bin/labwc', '-C', str(path / 'config')], os.environ)
        display = wait_for(lambda: next((item for item in (path / 'run').glob('wayland-*') if item.is_socket()), None))
        # An absolute socket path always resolves inside this fixture.
        env = dict(os.environ, WAYLAND_DISPLAY=str(display))
        subprocess.run(['/usr/bin/wlr-randr', '--output', 'HEADLESS-1', '--custom-mode', '1920x1080'],
                       env=env, check=True, timeout=5)
        write(path, 'parent', dict(pid=os.getpid(), display=str(display),
                                   drm_hidden=not Path('/dev/dri').exists()
                                   and not any(Path('/dev').glob('nvidia*'))))
        if check is not None:
            return check(env, spawn)
        home = None
        while running:
            request = path / 'request.json'
            if not request.exists():
                time.sleep(0.015)
                continue
            body = json.loads(request.read_text())
            request.unlink()
            value = None
            if body['op'] == 'spawn':
                if home is not None and home.poll() is None:
                    raise RuntimeError('already running a home')
                with (path / 'home.log').open('w') as trace:
                    home = subprocess.Popen(body['command'], env=env | body['settings'] | {'WAYLAND_DEBUG': '1'},
                                            stdin=subprocess.DEVNULL, stdout=trace, stderr=trace)
                children.append(home)
                value = home.pid
            elif body['op'] == 'status':
                value = home.poll()
            elif body['op'] == 'terminate':
                home.terminate()
            elif body['op'] == 'end-labwc':
                labwc.terminate()
                labwc.wait(5)
                value = home.wait(5)
            elif body['op'] == 'capture':
                subprocess.run(['/usr/bin/grim', '-o', body['output'], str(path / 'picture.png')],
                               env=env, check=True, timeout=5)
            elif body['op'] == 'output-off':
                subprocess.run(['/usr/bin/wlr-randr', '--output', body['output'], '--off'],
                               env=env, check=True, timeout=5)
            elif body['op'] == 'output-mode':
                subprocess.run(['/usr/bin/wlr-randr', '--output', 'HEADLESS-1', '--custom-mode', body['size']],
                               env=env, check=True, timeout=5)
            elif body['op'] == 'foot':
                spawn(['/usr/bin/foot', '--app-id=home-test-foot', '/bin/sh', '-c',
                       'read -r line && printf "%s" "$line" > "$1"', 'foot', str(path / 'typed')], env)
            write(path, 'reply', {'value': value})
    finally:
        for child in reversed(children):
            if child.poll() is None:
                child.terminate()
                try:
                    child.wait(2)
                except subprocess.TimeoutExpired:
                    child.kill()
                    child.wait(2)


if __name__ == '__main__':
    sys.exit({'session': session, 'probe': probe}[sys.argv[1]](Path(sys.argv[2])))
