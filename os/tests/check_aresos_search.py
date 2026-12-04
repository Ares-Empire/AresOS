"""Package 366 step 5: the native search's whole path in a private labwc (explicit; never imported by discovery).

Run: python3 os/tests/check_aresos_search.py, with LAPTOP_HOME_TEST_LAYER_DIR where the laptop lacks the layer library.

Everything runs inside laptop_home_headless's isolation (bwrap, a tmpfs /run, its own network namespace, a private
dbus-run-session): its own labwc on a copy of the image's rc.xml whose every Execute is a stand-in script in the
fixture folder; the real helper (aresos-shell) under a stand-in supervisor that does what part C's supervisor does; the
real native home (aresos-home); a stand-in world (foot --app-id aresos-desktop, maximized and at the bottom by the
image's rules) and a stand-in desktop client. Super is labwc's own binding, through the real `aresos-desktop search`
with this fixture's XDG_RUNTIME_DIR. The recovery key's kill is a stand-in that SIGKILLs only this fixture's home (its
environment carries the fixture's marker); no copy can reach the laptop's user manager or the owner's session.
"""

from contextlib import contextmanager
import json
import os
from pathlib import Path
import re
import secrets
import signal
import socket
import subprocess
import sys
import threading
import time
import types

from home_headless import RC, HomeHeadless, PROGRAM, ROOT, session
from laptop_home_headless import Headless, scratch, wait_for
from laptop_home_helper import INSTANCE

SHELL = ROOT / 'os/config/usr/libexec/aresos-shell'
DESKTOP = ROOT / 'os/config/usr/libexec/aresos-desktop'
EVIDENCE = ROOT / 'reviews/366-search-outside/evidence'
NOTICE = 'The search stopped responding, so it was restarted.'   # aresos-desktop's HOME_SILENT_NOTICE
HOME_RESTART = 2.0    # the supervisor's first wait after a home's end
MARKER = 'ARESOS_SEARCH_CHECK'
WORLD, PART, HELD, PLAIN, RECOVERY = 'aresos-desktop', 'search-check-part', 'search-check-held', 'foot', 'recovery'
# The image's Execute commands and the stand-in that replaces each. Any other Execute becomes the `other` marker.
STAND_INS = {'/usr/libexec/aresos-desktop search': 'super',
             '/usr/bin/systemctl --user kill --signal=SIGKILL aresos-home.scope': 'kill-home',
             "/usr/bin/sh -c '/usr/libexec/aresos-input-portal --release; exec /usr/bin/aresos-terminal --recovery'":
                 'recovery-terminal',
             '/usr/libexec/aresos-desktop hide-cover': 'hide-cover'}
EXECUTE = re.compile(r'(<action name="Execute" command=")([^"]*)(")')
LINES = 'while read -r line; do [ "$line" = q ] && exit; printf "%s\\n" "$line" >> "$1"; done'


def stand_ins(path):
    """The stand-in scripts, and the image's rc.xml with every Execute pointing at one of them."""
    folder = path / 'stand-ins'
    folder.mkdir()
    executed = path / 'executed'
    scripts = {
        'super': f'exec /usr/bin/python3 {DESKTOP} search',
        # Only this fixture's home: the marker in its environment, never a PID that could be the owner's process.
        'kill-home': (f'sleep "$(cat {path}/kill-delay)"\npid=$(cat {path}/home.pid) || exit 1\n'
                      f'grep -qzxF "{MARKER}={path}" "/proc/$pid/environ" && kill -KILL "$pid"'),
        'recovery-terminal': f"exec /usr/bin/foot --app-id={RECOVERY} /bin/sh -c '{LINES}' foot {path}/typed-{RECOVERY}",
        'hide-cover': ':', 'other': ':'}
    for name, body in scripts.items():
        script = folder / name
        script.write_text(f'#!/bin/sh\nprintf "%s\\n" {name} >> {executed}\n{body}\n')
        script.chmod(0o755)
    text = EXECUTE.sub(lambda m: f'{m[1]}{folder / STAND_INS.get(m[2], "other")}{m[3]}', RC.read_text())
    commands = [command for _start, command, _end in EXECUTE.findall(text)]
    if text.count('name="Execute"') != len(commands) or any(not c.startswith(f'{folder}/') for c in commands):
        raise AssertionError('an Execute in the check rc.xml is not a stand-in')
    for original in STAND_INS:
        if original not in RC.read_text():
            raise AssertionError(f'the image rc.xml no longer runs {original}')
    return text


class Supervisor:
    """What part C's supervisor does and no more. It starts the real helper with SIGUSR1 ignored and its status
    socket, sends state packets and reads the acks; answers `aresos-desktop search` by signalling its own helper after
    the first ack; starts the real home and restarts it HOME_RESTART after each end (unless held); and on a higher
    home_silent SIGKILLs the home through its Popen, once per value, then sends the notice. Frozen, it does nothing at
    all, as a stopped supervisor."""

    def __init__(self, path, env, home_env):
        self.path, self.home_env = path, home_env
        self.lock = threading.RLock()
        self.log = (path / 'desktop.log').open('a', buffering=1)
        self.status, helper_end = socket.socketpair(socket.AF_UNIX, socket.SOCK_SEQPACKET)
        with helper_end, (path / 'helper.log').open('a') as out:
            self.helper = subprocess.Popen(
                [str(SHELL), '--registry', str(path / 'registry')], stdin=subprocess.DEVNULL, stdout=out, stderr=out,
                env=dict(env, ARESOS_SHELL_STATUS_FD=str(helper_end.fileno())), pass_fds=(helper_end.fileno(),),
                preexec_fn=lambda: signal.signal(signal.SIGUSR1, signal.SIG_IGN))
        self.status.setblocking(False)
        self.listener = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.listener.bind(str(Path(env['XDG_RUNTIME_DIR']) / 'aresos/desktop.sock'))
        self.listener.listen(8)
        self.listener.setblocking(False)
        self.seq = self.acked = self.silent = self.kills = self.notices = 0
        self.frozen = self.hold = self.ended = False
        self.home, self.homes, self.restart_at = None, [], 0.0
        self.home_command = [str(PROGRAM)]
        self.thread = threading.Thread(target=self.loop, daemon=True)

    def say(self, line):
        self.log.write(f'{time.monotonic():.3f} {line}\n')

    def start(self, world, search, nonce):
        self.send_state(world, search, nonce)
        self.thread.start()
        self.wait_ack()

    def send_state(self, world, search, nonce):
        with self.lock:
            self.seq += 1
            self.status.send(json.dumps(dict(op='state', seq=self.seq, world=world, search=search, launch=(
                dict(nonce=nonce, keep_foreground=False) if nonce else None))).encode())

    def wait_ack(self):
        wait_for(lambda: self.acked >= self.seq, 10)

    def state(self, world, search, nonce=None):
        self.send_state(world, search, nonce)
        self.wait_ack()

    def loop(self):
        while not self.ended:
            if not self.frozen:
                with self.lock:
                    self.watch_home()
                    self.read_status()
                    self.serve()
            time.sleep(0.02)

    def watch_home(self):
        if self.home is not None and self.home.poll() is not None:
            code = self.home.returncode
            self.say(f'the native home ended ({f"signal {-code}" if code < 0 else f"status {code}"}); '
                     f'retry in {HOME_RESTART:g} s')
            self.home, self.restart_at = None, time.monotonic() + HOME_RESTART
        if self.home is None and not self.hold and time.monotonic() >= self.restart_at:
            number = len(self.homes) + 1
            with (self.path / f'home-{number}.log').open('w') as trace:
                self.home = subprocess.Popen(self.home_command, stdin=subprocess.DEVNULL, stdout=trace, stderr=trace,
                                             env=dict(self.home_env, WAYLAND_DEBUG='1', **{MARKER: str(self.path)}))
            self.homes.append(self.home)
            (self.path / 'home.pid.tmp').write_text(str(self.home.pid))
            (self.path / 'home.pid.tmp').replace(self.path / 'home.pid')
            self.say(f'started the native home {number}')

    def read_status(self):
        while True:
            try:
                packet = self.status.recv(4096)
            except BlockingIOError:
                return
            if not packet:
                raise AssertionError('the helper closed its status socket')
            message = json.loads(packet)
            if message.get('event') != 'ack' or not isinstance(message.get('seq'), int):
                continue
            self.acked = max(self.acked, message['seq'])
            value = message.get('home_silent', 0)
            if type(value) is int and value > self.silent:
                # Used once, at the ack that brings it: a value seen with no home watched is never used later.
                self.silent = value
                if self.home is None:
                    self.say('the native search went silent; the home is not ended (no home is watched)')
                    continue
                self.home.kill()
                self.kills += 1
                self.say('the native search went silent; sent the native home SIGKILL')
                self.status.send(json.dumps(dict(op='notice', text=NOTICE)).encode())
                self.notices += 1

    def serve(self):
        while True:
            try:
                conn, _ = self.listener.accept()
            except BlockingIOError:
                return
            with conn:
                conn.settimeout(1)
                try:
                    data = b''
                    while not data.endswith(b'\n') and (chunk := conn.recv(4096)):
                        data += chunk
                    if json.loads(data).get('op') != 'search':
                        continue
                    signalled = self.helper.poll() is None and self.acked > 0
                    if signalled:
                        self.helper.send_signal(signal.SIGUSR1)
                    self.say('search (Super): signalled the helper' if signalled
                             else 'search (Super): no live, acknowledged helper could be signalled')
                    conn.sendall(b'{"ok": true}\n')
                except (OSError, ValueError):
                    continue

    def kill_home(self):
        with self.lock:
            self.home.kill()

    def release(self):
        with self.lock:
            self.hold, self.restart_at = False, 0.0

    def stop(self):
        self.ended = True
        if self.thread.is_alive():
            self.thread.join(2)
        for child in (*self.homes, self.helper):
            if child.poll() is None:
                child.kill()
                child.wait(5)
        self.status.close()
        self.listener.close()
        self.log.close()


class Desktop:
    """The stand-in desktop client: a minor-2 desktop that offered shell_search, its world ready."""

    def __init__(self, socket_path, nonce):
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.connect(str(socket_path))
        self.events, self.replies, self.count = [], {}, 0
        threading.Thread(target=self.read, args=(self.sock.makefile('rb'),), daemon=True).start()
        offers = ['open_app', 'home_state', 'world_ready', 'shell_search']
        assert self.request('hello', major=1, minor=2, instance=INSTANCE, nonce=nonce, capabilities=offers)['ok']
        assert self.request('world_ready', instance=INSTANCE, nonce=nonce,
                            world=dict(desktop=True, id='search-check'))['ok']

    def read(self, reader):
        for line in reader:
            message = json.loads(line)
            if 'event' in message:
                self.events.append(message['event'])
            else:
                self.replies[message.get('id')] = message

    def request(self, op, **fields):
        self.count += 1
        ident = f'check-{self.count}'
        self.sock.sendall(json.dumps(dict(protocol='aresos-shell/1.2', id=ident, op=op, **fields)).encode() + b'\n')
        return wait_for(lambda: self.replies.get(ident), 10)

    def searches(self):
        return self.events.count('shell_search')


def hang_home():
    """The check's copy of the native home: the real program, plus SIGUSR2 hanging its GTK thread alone (the view's
    socket worker keeps running, so only the keyboard beat can tell)."""
    import importlib.machinery

    loader = importlib.machinery.SourceFileLoader('aresos_native_home', str(PROGRAM))
    program = types.ModuleType(loader.name)
    loader.exec_module(program)
    load_gui = program.load_gui

    def load():
        gui = load_gui()
        gui.GLib.unix_signal_add(gui.GLib.PRIORITY_DEFAULT, signal.SIGUSR2, lambda: time.sleep(60) or True)
        return gui

    program.load_gui = load
    return program.run(program.take_token())


def inside_fixture(path, layer_env, env, spawn):
    from test_aresos_shell import shell

    assert Path(env['WAYLAND_DISPLAY']).name != 'wayland-0'
    token, nonce = secrets.token_urlsafe(32), secrets.token_urlsafe(24)
    credentials = dict(ARESOS_VIEW_TOKEN=token)
    (path / 'registry').mkdir()
    (path / 'kill-delay').write_text('0')
    (path / 'executed').write_text('')
    (Path(env['XDG_RUNTIME_DIR']) / 'aresos').mkdir(mode=0o700, exist_ok=True)
    shell_log = Path(env['XDG_STATE_HOME']) / 'aresos/shell.log'
    started = time.monotonic()
    results = {}

    def report(key, text):
        results[key] = text
        print(f'SEARCH_CHECK {text}', flush=True)

    def logged(message):
        """Lines of shell.log that end with message (`asked` is not `asked ... again`)."""
        return sum(line.endswith(message) for line in shell_log.read_text().splitlines()) if shell_log.exists() else 0

    def executed():
        return (path / 'executed').read_text().split()

    def trace(number):
        file = path / f'home-{number}.log'
        return file.read_text(errors='replace') if file.exists() else ''

    def home_lines(number):
        return [line for line in trace(number).splitlines() if line.startswith('aresos-home:')]

    def surfaces(number, namespace):
        return HomeHeadless.surfaces(types.SimpleNamespace(log_text=lambda: trace(number)), namespace)

    windows = shell.Windows()
    observer = shell.ForeignToplevels.connect(windows, dict(WAYLAND_DISPLAY=env['WAYLAND_DISPLAY']))
    observer.sock.settimeout(5)

    def active():
        observer.roundtrip()
        return (window := windows.active()) and window.app_id

    def mapped(app_id):
        observer.roundtrip()
        return any(window.app_id == app_id for window in windows.toplevels.values())

    def minimized():
        observer.roundtrip()
        return sorted(window.app_id for window in windows.toplevels.values() if window.minimized)

    def window(app_id):
        spawn(['/usr/bin/foot', f'--app-id={app_id}', '/bin/sh', '-c', LINES, 'foot', str(path / f'typed-{app_id}')],
              env)
        wait_for(lambda: active() == app_id)

    def typed(app_id):
        file = path / f'typed-{app_id}'
        return file.read_text().splitlines() if file.exists() else []

    supervisor = Supervisor(path, env | credentials, env | layer_env | credentials)
    rig = types.SimpleNamespace(runtime=Path(env['XDG_RUNTIME_DIR']),
                                parent=lambda: json.loads((path / 'parent.json').read_text()))
    try:
        supervisor.start('awake', 'world', nonce)   # IN_WORLD
        desktop = Desktop(Path(env['ARESOS_SHELL_SOCKET']), nonce)
        window(WORLD)

        def connected(number):
            # The world is awake on the output: the picture goes once the hello's screens arrive.
            wait_for(lambda: 'aresos-home: picture removed from HEADLESS-1' in home_lines(number), 15)

        connected(1)
        with Headless.virtual_input(rig, layout='us') as device:
            def lands(app_id, text):
                device.type(text)
                device.press('Return')
                wait_for(lambda: typed(app_id)[-1:] == [text], 5)

            last = [0.0]

            def tap_super():
                # Supers within the helper's SEARCH_COALESCE (0.3 s) are one press: keep each its own.
                time.sleep(max(0.0, last[0] + 0.5 - time.monotonic()))
                device.press('Super_L')
                last[0] = time.monotonic()

            def super_opens(count, number):
                tap_super()
                wait_for(lambda: logged('Super: the native search has the keyboard') == count, 8)
                assert logged('Super: asked the native search') >= count, 'Super did not take route 1'
                record = wait_for(lambda: (made := surfaces(number, 'aresos-search')) and made[-1], 5)
                assert (record['output'], record['layer'], record['keyboard'], record['gone']) == (
                    'HEADLESS-1', 3, 1, None), record

            def escape_closes(count, app_id, text):
                device.type('zz')   # goes to the search, never to the window below
                device.press('Escape')
                wait_for(lambda: logged('Super: the native search closed') == count, 5)
                lands(app_id, text)

            # 1. Over the world holding the keyboard.
            device.click(60, 1000)
            wait_for(lambda: active() == WORLD)
            lands(WORLD, 'w0')
            super_opens(1, 1)
            assert (active(), minimized()) == (WORLD, []), (active(), minimized())
            if os.environ.get('SEARCH_CHECK_EVIDENCE'):
                time.sleep(0.3)
                subprocess.run(['/usr/bin/grim', '-o', 'HEADLESS-1', str(path / 'search-over-the-world.png')],
                               env=env, check=True, timeout=5)
            escape_closes(1, WORLD, 'a1')
            report('world', 'Super opens the native search over the world (overlay, exclusive keyboard); no window '
                   'is minimized or activated; Escape gives the world the keyboard back')

            # 2. A second Super while the search holds the exclusive keyboard.
            super_opens(2, 1)
            time.sleep(1.0)   # past the helper's coalescing
            supers = executed().count('super')
            tap_super()
            try:
                wait_for(lambda: logged('Super: the native search closed') == 2, 5)
                second = 'labwc runs the lone-Super binding while the search holds the keyboard; the second Super ' \
                         'closes it'
                assert logged('Super: asked the native search again, which has the keyboard') == 1
            except AssertionError:
                second = 'labwc swallowed the second Super (Escape closes the search)'
                device.press('Escape')
                wait_for(lambda: logged('Super: the native search closed') == 2, 5)
            report('second', f'{second} (binding runs: {executed().count("super") - supers})')
            lands(WORLD, 'b1')

            # 3. Super over the part-screen app itself. A click on the visible world now minimizes it (384b).
            window(PART)
            wait_for(lambda: active() == PART)
            super_opens(3, 1)
            assert (active(), minimized()) == (PART, []), (active(), minimized())
            escape_closes(3, PART, 'c1')
            device.type('q')
            device.press('Return')
            wait_for(lambda: not mapped(PART), 5)
            report('part', 'over a part-screen window: nothing minimized; Escape gives that app the keyboard back')

            # 4. A maximized foot holding the keyboard (the image's `foot` rule maximizes it).
            window(PLAIN)
            super_opens(4, 1)
            assert (active(), minimized()) == (PLAIN, []), (active(), minimized())
            escape_closes(4, PLAIN, 'd1')
            device.type('q')
            device.press('Return')
            wait_for(lambda: not mapped(PLAIN), 5)
            report('maximized', 'over a maximized foot: nothing minimized; Escape gives that foot the keyboard back')

            # 5. The home killed: Super reaches the stand-in desktop's shell_search.
            device.click(60, 1000)
            wait_for(lambda: active() == WORLD)
            supervisor.hold = True
            supervisor.kill_home()
            wait_for(lambda: supervisor.home is None, 5)
            time.sleep(0.5)
            searches = desktop.searches()
            tap_super()
            wait_for(lambda: desktop.searches() == searches + 1, 8)
            assert logged('Super: the search over the world') == 1
            report('killed', 'the home killed: Super reaches the stand-in desktop\'s shell_search (route 2)')
            supervisor.release()
            connected(2)

            # 6. The home stopped (SIGSTOP) while the search holds the keyboard.
            def silent(count, number, stop):
                supervisor.hold = True
                super_opens(count, number)
                home = supervisor.home
                stopped = time.monotonic()
                stop(home)
                wait_for(lambda: home.poll() is not None, 8)
                gone = time.monotonic() - stopped
                lands(WORLD, f'k{count}')
                back = time.monotonic() - stopped
                assert gone <= 6 and back <= 6, (gone, back)
                assert supervisor.kills == supervisor.notices == number - 1, (supervisor.kills, supervisor.notices)
                searches = desktop.searches()
                tap_super()
                wait_for(lambda: desktop.searches() == searches + 1, 8)
                return gone, back

            gone, back = silent(5, 2, lambda home: os.kill(home.pid, signal.SIGSTOP))
            supervisor.home_command = [sys.executable, str(Path(__file__).resolve()), '--hang-home']
            supervisor.release()
            connected(3)
            wait_for(lambda: surfaces(3, 'aresos-toast'), 8)
            report('stopped', f'the home stopped with the search open: home gone after {gone:.1f} s, the keyboard '
                   f'back with the world after {back:.1f} s; Super within the held restart reaches shell_search; '
                   'the restarted home shows the notice as a toast')

            # 7. The GTK thread alone hung (the check's copy only) while the search is open.
            gone, back = silent(6, 3, lambda home: os.kill(home.pid, signal.SIGUSR2))
            supervisor.home_command = [str(PROGRAM)]
            supervisor.release()
            connected(4)
            wait_for(lambda: surfaces(4, 'aresos-toast'), 8)
            report('hung', f'the GTK thread alone hung with the search open: home gone after {gone:.1f} s, the '
                   f'keyboard back after {back:.1f} s; the restarted home shows the notice')

            # 8. The recovery key with the home stopped and the supervisor stopped too (RECOVERY: route 1 only, and
            # the picture shows), once with the kill at once and once landing 3 s after the terminal maps.
            supervisor.state('off', 'view')
            window(HELD)
            count, number = 7, 4
            for delay in (0, 3):
                (path / 'kill-delay').write_text(str(delay))
                super_opens(count, number)
                home = supervisor.home
                os.kill(home.pid, signal.SIGSTOP)
                supervisor.frozen = True
                before = executed()
                device.key('Super_L', True)
                device.key('Control_L', True)
                device.press('Escape')
                device.key('Control_L', False)
                device.key('Super_L', False)
                if delay:
                    wait_for(lambda: mapped(RECOVERY), 3)
                    assert home.poll() is None, 'the kill landed before the terminal mapped'
                wait_for(lambda: home.poll() is not None, delay + 5)
                wait_for(lambda: active() == RECOVERY, 5)
                lands(RECOVERY, f'r{delay}a')
                ran = executed()[len(before):]
                assert sorted(ran) == ['hide-cover', 'kill-home', 'recovery-terminal'], ran
                assert not (path / f'home-{number + 1}.log').exists(), 'the stopped supervisor started a home'
                supervisor.frozen = False
                number += 1
                wait_for(lambda: 'aresos-home: picture shown on HEADLESS-1' in home_lines(number), 15)
                time.sleep(0.5)
                assert active() == RECOVERY, active()
                lands(RECOVERY, f'r{delay}b')
                assert supervisor.kills == 2, supervisor.kills
                device.type('q')
                device.press('Return')
                wait_for(lambda: not mapped(RECOVERY), 5)
                wait_for(lambda: active() == HELD, 5)
                count += 1
            report('recovery', 'the recovery key with the home and the supervisor stopped: the terminal gets the '
                   'keyboard (also when it maps 3 s before the kill lands) and keeps it after the home restarts and '
                   'its picture maps again; the chord never ran the Super binding')
        assert 'other' not in executed(), executed()
    except BaseException:
        # The fixture folder goes with the run: say what each log ended with, never a credential.
        for file in (shell_log, path / 'desktop.log', path / 'executed', *sorted(path.glob('home-*.log'))):
            if file.exists():
                tail = [line for line in file.read_text(errors='replace').splitlines() if not line.startswith('[')]
                text = '\n'.join(tail[-25:]).replace(token, '<token>').replace(nonce, '<nonce>')
                print(f'--- {file.name}\n{text}', file=sys.stderr, flush=True)
        raise
    finally:
        supervisor.stop()
    texts = [file.read_text(errors='replace') for file in (shell_log, path / 'helper.log', path / 'desktop.log',
                                                           *path.glob('home-*.log'))]
    assert not any(value in text for text in texts for value in (token, nonce)), 'a fixture log holds a credential'
    report('time', f'all rows in {time.monotonic() - started:.0f} s; no log holds the token or the nonce')


class SearchCheck(HomeHeadless):
    def __enter__(self):
        return self.start_session(sys.executable, str(Path(__file__).resolve()), '--inside-fixture', str(self.path),
                                  json.dumps(self.layer_env))


def main():
    with scratch() as directory:
        path = Path(directory)
        gui = SearchCheck(path, path / 'run/aresos/shell.sock')
        (gui.runtime / 'wayland-0.lock').mkdir()
        (gui.config / 'rc.xml').write_text(stand_ins(path))
        gui.env['SEARCH_CHECK_EVIDENCE'] = '1' if os.environ.get('SEARCH_CHECK_EVIDENCE') else ''
        with gui:
            code = gui.process.wait(timeout=300)
            gui.log.seek(0)
            output = gui.log.read()
            for line in output.splitlines():
                if line.startswith('SEARCH_CHECK '):
                    print(line.removeprefix('SEARCH_CHECK '))
            if code != 0:
                print(output[-6000:], file=sys.stderr)
                raise SystemExit('the isolated search check failed')
            if (picture := path / 'search-over-the-world.png').exists():
                EVIDENCE.mkdir(parents=True, exist_ok=True)
                picture.replace(EVIDENCE / picture.name)
        print('SEARCH_CHECK_PASSED')


if __name__ == '__main__':
    if len(sys.argv) == 4 and sys.argv[1] == '--inside-fixture':
        path = Path(sys.argv[2])
        assert os.environ['WLR_BACKENDS'] == 'headless' and os.environ['XDG_RUNTIME_DIR'] == str(path / 'run')
        session(path, lambda env, spawn: inside_fixture(path, json.loads(sys.argv[3]), env, spawn))
    elif sys.argv[1:] == ['--hang-home']:
        sys.exit(hang_home())
    else:
        main()
