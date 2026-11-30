import asyncio
from importlib.util import find_spec
import json
import os
from pathlib import Path
import queue
import shutil
import socket
import subprocess
import unittest
from unittest import mock

from home_headless import HomeHeadless, PROGRAM, PROTOCOL, ScreensHelper, screens, wire
from laptop_home_headless import headless_available, layer_library, load_program, needs, scratch, wait_for
from laptop_home_helper import INSTANCE, TOKEN

load_program(PROGRAM)
from aresos_home import helper
from aresos_home.surfaces import picture_monitor


class MonitorTest(unittest.TestCase):
    def test_picture_monitor(self):
        connectors = ['HDMI-1', 'eDP-1', 'DP-2']
        named = screens('DP-2', 'awake', on_output=True)
        second = screens('HDMI-1')['screens'][0]
        for case, outputs, message, expected in (
            ('panel fallback', connectors, None, 1),
            ('first fallback', ['HDMI-1', None], None, 0),
            ('unnamed fallback', [None], None, 0),
            ('no monitors', [], named, None),
            ('empty entry list', connectors, dict(named, screens=[]), 1),
            ('named monitor, world off', connectors, dict(named, world='off'), 2),
            ('named monitor, world starting', connectors, dict(named, world='starting'), 2),
            ('unknown world', connectors, dict(named, world='future'), 2),
            ('world on another output', connectors, screens('DP-2', 'awake'), 2),
            ('awake on this output', connectors, named, None),
            ('named output gone', connectors[:2], named, 1),
            ('prefer home entry', connectors, dict(named, screens=[dict(second, home=False), *named['screens']]), None),
            ('first if none marked home', connectors,
             dict(named, screens=[dict(second, home=False), dict(named['screens'][0], home=False)]), 0),
            ('unmatched home entry', connectors, dict(named, screens=[dict(second, home=False),
                                                                      dict(second, name='missing')]), 1),
        ):
            with self.subTest(case=case):
                self.assertEqual(picture_monitor(outputs, message), expected)


class ViewTest(unittest.TestCase):
    def setUp(self):
        path = Path(self.enterContext(scratch())) / 'helper.sock'
        self.server = self.enterContext(ScreensHelper(path))
        self.updates = queue.Queue()
        self.view = helper.HomeView(path, INSTANCE, TOKEN, self.updates.put, lambda send, value: send(value))

    def start(self):
        self.view.start()
        self.addCleanup(self.stop)

    def stop(self):
        if self.view.thread.is_alive():
            self.view.stop()

    def next(self):
        return self.updates.get(timeout=4)

    def test_exact_hello_and_only_write_over_whole_connection(self):
        self.server.first = first = screens()
        self.start()
        self.assertEqual(self.next(), first)
        self.server.send_screens(second := screens(world='starting'))
        self.assertEqual(self.next(), second)
        self.stop()
        self.assertEqual(len(self.server.requests), 1)
        # Keep the token out of any assertion's displayed payload.
        request = self.server.requests[0].copy()
        self.assertTrue(request.pop('token', None) == TOKEN, 'hello token differs')
        self.assertTrue(isinstance(request.pop('id', None), str))
        self.assertEqual(request, dict(protocol=PROTOCOL, op='hello', major=1, minor=3, instance=INSTANCE,
                                       role='view', view='home', capabilities=['views', 'screens'], requires=['views']))

    def test_first_screens_in_same_write_as_hello_reply(self):
        self.server.first = state = screens('HEADLESS-2', 'awake', on_output=True)
        self.start()
        self.assertEqual(self.next(), state)

    def test_ungranted_event_is_dropped_without_reconnecting(self):
        self.server.grant = False
        self.server.first = screens()
        self.start()
        self.assertIsNone(self.next())
        self.server.send_screens(screens(world='starting'))
        with self.assertRaises(queue.Empty):
            self.updates.get(timeout=helper.RECONNECT_DELAYS[0] + 0.2)
        self.assertEqual(len(self.server.connections), 1)

    def test_drop_publishes_no_screens_then_reconnects(self):
        self.server.first = screens()
        self.start()
        self.assertEqual(self.next(), self.server.first)
        self.server.drop()
        self.assertIsNone(self.next())
        self.server.first = replacement = screens(world='starting')
        self.server.start()
        self.assertEqual(self.next(), replacement)
        self.assertEqual(len(self.server.connections), 2)

    def test_refusal_publishes_no_screens_then_reconnects(self):
        self.server.accept = False
        self.server.first = screens('discard')
        self.start()
        self.assertIsNone(self.next())
        self.server.accept = True
        self.server.first = None
        wait_for(lambda: len(self.server.requests) == 2)
        self.server.send_screens(replacement := screens())
        self.assertEqual(self.next(), replacement)

    def test_invalid_event_ends_connection(self):
        self.server.first = screens()
        self.start()
        self.assertEqual(self.next(), self.server.first)
        self.server.send_screens(dict(self.server.first, world=False))
        self.assertIsNone(self.next())
        self.assertEqual(self.next(), self.server.first)
        self.assertEqual(len(self.server.connections), 2)

    def test_each_screens_check(self):
        valid = screens()
        screen = valid['screens'][0]
        for case, message in (
            ('world missing', {'screens': []}),
            ('world type', dict(valid, world=False)),
            ('screens missing', {'world': 'off'}),
            ('screens type', dict(valid, screens={})),
            ('screens count', dict(valid, screens=[screen] * 17)),
            ('screen type', dict(valid, screens=[False])),
            ('name type', dict(valid, screens=[dict(screen, name=1)])),
            ('name empty', dict(valid, screens=[dict(screen, name='')])),
            ('name long', dict(valid, screens=[dict(screen, name='x' * 65)])),
            ('bar type', dict(valid, screens=[dict(screen, bar=False)])),
            *((field, dict(valid, screens=[dict(screen, **{field: 0})]))
              for field in ('home', 'world', 'covered', 'reserve')),
            *((f'{field} missing', dict(valid, screens=[{k: v for k, v in screen.items() if k != field}]))
              for field in screen),
        ):
            with self.subTest(case=case):
                with self.assertRaises(ValueError):
                    helper.check_screens(message)
        helper.check_screens(dict(valid, world='future', screens=[dict(screen, name='x' * 64)] * 16))
        helper.check_screens(dict(valid, screens=[]))


class PeerTest(unittest.IsolatedAsyncioTestCase):
    async def test_peer_defaults_keep_the_laptop_view_protocol_and_events(self):
        reader, writer = asyncio.StreamReader(), mock.Mock()
        peer = helper.HelperPeer(reader, writer)
        peer.refresh.clear()
        request = peer.send('get_home')
        self.assertEqual(json.loads(writer.write.call_args.args[0]),
                         dict(protocol='aresos-shell/1.2', id=request, op='get_home'))
        future = peer.requests[request] = asyncio.get_running_loop().create_future()
        reply = dict(protocol=helper.PROTOCOL, id=request, ok=True)
        reader.feed_data(wire(dict(screens(), protocol=helper.PROTOCOL),
                              dict(protocol=helper.PROTOCOL, event='apps_running', apps=['mail', '!']),
                              dict(protocol=helper.PROTOCOL, event='home_changed'), reply))
        reader.feed_eof()
        changed = mock.Mock()
        with self.assertRaises(EOFError):
            await peer.read(changed)
        changed.assert_called_once_with(peer, ['mail'])
        self.assertTrue(peer.refresh.is_set())
        self.assertEqual(future.result(), reply)


class EntryTest(unittest.TestCase):
    def test_missing_runtime(self):
        result = subprocess.run([PROGRAM], env={}, capture_output=True, text=True, timeout=5)
        self.assertEqual((result.returncode, result.stdout, result.stderr),
                         (1, '', 'aresos-home: runtime directory unavailable\n'))


@needs(headless_available() and layer_library()
       and all(shutil.which(tool, path='/usr/bin') for tool in ('grim', 'foot'))
       and find_spec('PIL') is not None,
       'private labwc, the layer library, grim, Pillow and foot')
class HeadlessTest(unittest.TestCase):
    def setUp(self):
        self.work = Path(self.enterContext(scratch()))
        self.socket_path = self.work / 'helper.sock'

    def fixture(self, **fields):
        path = self.work / 'fixture'
        path.mkdir()
        gui = self.enterContext(HomeHeadless(path, self.socket_path, **fields))
        gui.parent()
        return gui

    def wait_layer(self, gui):
        layers = wait_for(gui.layers)
        self.assertEqual(len(layers), 1)
        layer, (output, level) = next(iter(layers.items()))
        wait_for(lambda: f'zwlr_layer_surface_v1{layer}.ack_configure(' in gui.log_text())
        return layer, output, level

    def test_home_view_receives_screens_from_the_real_helper(self):
        from test_aresos_shell import REGISTRY, shell

        gui = self.fixture()
        windows = shell.Windows()
        wayland = shell.ForeignToplevels.connect(windows, {'WAYLAND_DISPLAY': gui.parent()['display']})
        self.enterContext(wayland.sock)
        launcher = shell.ScopeLauncher(environ=gui.env)
        service = shell.Helper(REGISTRY, INSTANCE, None, self.work / 'journal.json',
                               windows=windows, launcher=launcher, view_token=TOKEN)
        self.addCleanup(service.watcher.stop)
        supervisor, status = socket.socketpair(socket.AF_UNIX, socket.SOCK_SEQPACKET)
        self.enterContext(supervisor)
        self.enterContext(status)
        server = shell.Server(str(self.socket_path), service, wayland=wayland, status_fd=status.fileno(), managed=True)
        self.addCleanup(server.close)
        updates = queue.Queue()
        view = helper.HomeView(self.socket_path, INSTANCE, TOKEN, updates.put, lambda send, value: send(value))
        view.start()
        self.addCleanup(view.stop)

        def next_update():
            def get():
                server.step(timeout=0.025)
                return (updates.get_nowait(),) if not updates.empty() else None

            message, = wait_for(get, duration=5)
            self.assertIsNotNone(message)
            return {key: value for key, value in message.items() if key != 'id'}

        self.assertEqual(next_update(), screens())
        supervisor.sendall(json.dumps(dict(op='state', seq=1, world='starting', launch=None)).encode())
        self.assertEqual(next_update(), screens(world='starting'))

    def test_surface_and_release_of_wayland_buffers(self):
        from PIL import Image

        with ScreensHelper(self.socket_path, screens()) as server:
            gui = self.fixture()
            gui.start_home(environment_probe=True)
            layer, _output, level = self.wait_layer(gui)
            self.assertEqual(gui.layer_output(), 'HEADLESS-1')
            self.assertEqual(level, 0)
            for call in ('set_anchor(15)', 'set_keyboard_interactivity(0)', 'set_exclusive_zone(-1)'):
                self.assertIn(f'zwlr_layer_surface_v1{layer}.{call}', gui.log_text())
            env = json.loads((gui.path / 'environment.json').read_text())
            self.assertEqual(env, dict(before=[False] * 5, after=[True] * 5, token_read=True))
            smaps = Path(f'/proc/{gui.pid}/smaps')
            wait_for(lambda: 'gdk-wayland' in smaps.read_text())

            def black():
                with Image.open(gui.capture()) as image:
                    return (image.size == (1920, 1080)
                            and image.convert('RGB').getextrema() == ((13, 13), (13, 13), (16, 16)))

            wait_for(black, duration=5)
            if destination := os.environ.get('ARESOS_HOME_TEST_SCREENSHOT'):
                shutil.copyfile(gui.path / 'picture.png', destination)
            server.send_screens(screens(world='awake', on_output=True))
            wait_for(lambda: not gui.layers() and 'gdk-wayland' not in smaps.read_text())
            self.assertIsNone(gui.request('status'))
            server.send_screens(screens())
            self.wait_layer(gui)
            self.assertEqual(gui.layer_output(), 'HEADLESS-1')
            wait_for(black, duration=5)

    def test_no_helper_uses_fallback(self):
        gui = self.fixture()
        gui.start_home()
        self.wait_layer(gui)
        self.assertEqual(gui.layer_output(), 'HEADLESS-1')

    def test_lost_helper_restores_fallback(self):
        with ScreensHelper(self.socket_path, screens(world='awake', on_output=True)) as server:
            gui = self.fixture()
            gui.start_home()
            wait_for(lambda: 'removed from HEADLESS-1' in gui.log_text() and not gui.layers())
            server.drop()
            self.wait_layer(gui)
            self.assertEqual(gui.layer_output(), 'HEADLESS-1')

    def test_ungranted_screens_keep_fallback(self):
        with ScreensHelper(self.socket_path, screens(world='awake', on_output=True), grant=False) as server:
            gui = self.fixture()
            gui.start_home()
            wait_for(lambda: len(server.requests) == 1)
            gui.request('capture', output='HEADLESS-1')
            self.wait_layer(gui)
            self.assertEqual(gui.layer_output(), 'HEADLESS-1')

    def test_two_outputs_move_the_single_surface(self):
        with ScreensHelper(self.socket_path, screens('HEADLESS-2')) as server:
            gui = self.fixture(outputs=2)
            gui.start_home()
            wait_for(lambda: gui.layer_output() == 'HEADLESS-2')
            server.send_screens(screens('HEADLESS-1'))
            wait_for(lambda: gui.layer_output() == 'HEADLESS-1')
            gui.request('output-off', output='HEADLESS-1')
            wait_for(lambda: gui.layer_output() == 'HEADLESS-2')

    def test_click_on_picture_leaves_foot_the_keyboard(self):
        from test_aresos_shell import shell

        gui = self.fixture()
        gui.start_home()
        self.wait_layer(gui)
        windows = shell.Windows()
        connection, client = gui.watch_windows(windows)
        with connection:
            gui.request('foot')

            def focused():
                client.roundtrip()
                return (active := windows.active()) and active.app_id == 'home-test-foot'

            wait_for(focused)
            with gui.virtual_input() as device:
                device.click(1850, 1020)
                self.assertTrue(focused(), 'foot lost keyboard focus')
                device.press('a', 'Return')
            typed = gui.path / 'typed'
            wait_for(lambda: typed.exists() and typed.read_text() == 'a')

    def test_wrong_or_missing_preload_creates_no_window(self):
        from test_aresos_shell import shell

        class Announcements(shell.Windows):
            def __init__(self):
                super().__init__()
                self.reported = []

            def new(self, handle):
                self.reported.append(handle)
                super().new(handle)

        gui = self.fixture()
        windows = Announcements()
        connection, client = gui.watch_windows(windows)
        with connection:
            for preload in ('none', 'libm'):
                with self.subTest(preload=preload):
                    gui.start_home(preload)
                    self.assertEqual(wait_for(lambda: gui.request('status')), 1)
                    self.assertEqual(gui.log_text().splitlines(),
                                     ['aresos-home: GTK or gtk4-layer-shell unavailable'])
                    client.roundtrip()
                    self.assertEqual(windows.reported, [])
                    self.assertFalse(gui.layers())

    def test_sigterm_exits_zero(self):
        gui = self.fixture()
        gui.start_home()
        self.wait_layer(gui)
        gui.request('terminate')
        self.assertEqual(wait_for(lambda: (status,) if (status := gui.request('status')) is not None else None), (0,))
        self.assertNotIn('GLib-CRITICAL', gui.log_text())

    def test_no_wayland_display_exits_without_fallback(self):
        gui = self.fixture()
        gui.request('spawn', command=[str(PROGRAM)], settings=dict(
            gui.layer_env, WAYLAND_DISPLAY=str(gui.runtime / 'missing-display')))
        self.assertEqual(wait_for(lambda: gui.request('status')), 1)
        self.assertEqual(gui.log_text().splitlines(), ['aresos-home: Wayland layer-shell unavailable'])

    def test_display_ends_with_labwc(self):
        gui = self.fixture()
        gui.start_home()
        self.wait_layer(gui)
        self.assertIsInstance(gui.request('end-labwc'), int)
