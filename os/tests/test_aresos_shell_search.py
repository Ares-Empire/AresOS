"""Package 53d: Super's search over the world (SIGUSR1, shell_search) and open_app's screen hint.

Everything runs in this process: no helper subprocess, no real WAYLAND_DISPLAY or XDG_RUNTIME_DIR.
"""
import json
import os
import pathlib
import select
import selectors
import signal
import socket
import threading
import unittest
from unittest import mock

from test_aresos_shell import Conn, INSTANCE, NONCE, REGISTRY, shell
from test_aresos_shell_views import GAME, NOTEPAD, TERMINAL, TOKEN, ViewBase, example

DESKTOP_OFFERS = ['list_apps', 'open_app', 'app_state', 'shell_focus', 'world_ready', 'heartbeat', 'windows',
                  'app_details', 'apps_changed', 'list_paging', 'shell_covered', 'home_state', 'shell_search']
WORLD = {'desktop': True, 'id': 'world'}
# The world's screen and the other one.
MONITOR, LAPTOP = 1, 2


class SearchBase(ViewBase):
    def setUp(self):
        super().setUp()
        self.minimized = []

    def minimize(self, handle):
        self.minimized.append(handle)
        return True

    def start(self, *, tracked=True, executable=None):
        windows = shell.Windows(self.clock) if tracked else None
        helper = shell.Helper(REGISTRY, INSTANCE, NONCE, self.journal, launcher=self.launcher(), windows=windows,
                              activate=self.activate, minimize=self.minimize, clock=self.clock,
                              executable=executable or (lambda _: True), view_token=TOKEN)
        self.addCleanup(helper.watcher.stop)
        return helper

    def desktop(self, helper, minor=2, offers=DESKTOP_OFFERS, ready=True):
        conn = Conn()
        helper.connected(conn)
        reply = self.call(helper, conn, 'hello', major=1, minor=minor, instance=INSTANCE, nonce=NONCE,
                          capabilities=offers)
        self.assertTrue(reply['ok'], reply)
        if ready:
            self.assertTrue(self.call(helper, conn, 'world_ready', instance=INSTANCE, nonce=NONCE, world=WORLD)['ok'])
        return conn

    def world(self, helper, active=True):
        """The game's window on the monitor, as the compositor lists it."""
        self.show(helper.windows, 1, GAME, active=active, outputs=(MONITOR,))
        helper.windows_changed()

    def ready(self, **options):
        helper = self.start()
        conn = self.desktop(helper, **options)
        self.world(helper)
        return helper, conn


class SessionSearchTest(SearchBase):
    def test_search_policy_packet_accepts_three_values_and_defaults_to_world(self):
        packet = dict(op='state', seq=1, world='awake', launch=None)
        self.assertEqual(shell.parse_status(json.dumps(packet).encode()).search, 'world')
        for launch in (None, dict(nonce=NONCE, keep_foreground=False)):
            for value in ('world', 'view', 'none', 'unexpected', None, []):
                with self.subTest(managed_launch=launch is not None, value=value):
                    encoded = json.dumps(dict(packet, launch=launch, search=value)).encode()
                    if value in ('world', 'view', 'none'):
                        self.assertEqual(shell.parse_status(encoded).search, value)
                    else:
                        with self.assertRaisesRegex(ValueError, '^invalid search$'):
                            shell.parse_status(encoded)

    def test_view_and_stopping_block_route_two_with_a_ready_world(self):
        for value in ('view', 'none'):
            with self.subTest(value=value):
                helper, conn = self.ready()
                before = list(conn.sent)
                helper.apply_session_state(shell.SessionState(1, NONCE, False, 'awake', value))
                self.assertIsNotNone(helper.search_blocked())
                with mock.patch.object(shell, 'LOG') as log:
                    helper.search()
                self.assertEqual(conn.sent, before)
                self.assertEqual(self.activations, [])
                self.assertEqual(self.minimized, [])
                if value == 'none':
                    log.info.assert_called_once_with('Super ignored: AresOS is stopping')
                helper.apply_session_state(shell.SessionState(2, NONCE, False, 'awake'))
                self.assertIsNone(helper.search_blocked())


class SettingProtocolTest(SearchBase):
    def client(self, helper, role='view', minor=3, view='home'):
        conn = Conn()
        helper.connected(conn)
        credentials = dict(role=role, view=view, token=TOKEN) if role == 'view' else dict(nonce=NONCE)
        result = self.call(helper, conn, 'hello', major=1, minor=minor, instance=INSTANCE,
                           capabilities=['settings', 'world_power', 'screens', 'notices',
                                         'search_view', 'view_alive'], **credentials)
        self.assertTrue(result['ok'], result)
        return conn, result['capabilities']

    def switched(self, helper, **fields):
        state = dict(op='state', seq=7, launch=dict(nonce=NONCE, keep_foreground=False), world='off',
                     search='view', style='minecraft', waits=True, start='memory', open_apps='diamond')
        helper.apply_session_state(shell.parse_status(json.dumps(dict(state, **fields)).encode()))

    def test_super_gets_switched_screens_without_window_tracking(self):
        helper = self.start(tracked=False)
        published, grants = self.client(helper, view='published')
        self.assertNotIn('screens', grants)
        self.assertFalse(published.events('screens'))
        self.switched(helper, style='picture', start='picture', waits=False)
        desktop, grants = self.client(helper, 'desktop')
        self.assertNotIn('screens', grants)
        self.assertFalse(desktop.events('screens'))
        view, grants = self.client(helper)
        self.assertIn('screens', grants)
        self.assertEqual(len(view.events('screens')), 1)

        # Super can arrive in the same round as a new state, before the helper ticks.
        for seq, world, style, start in (
                (7, 'off', 'picture', 'picture'), (8, 'off', 'minecraft', 'closed'),
                (9, 'off', 'minecraft', 'memory'), (10, 'starting', 'minecraft', None),
                (11, 'awake', 'minecraft', None), (12, 'off', 'minecraft', None)):
            with self.subTest(world=world, start=start):
                waits = start == 'memory'
                self.switched(helper, seq=seq, world=world, style=style, start=start, waits=waits)
                helper.search()
                screens = view.events('screens')[-1]
                self.assertEqual((screens['world'], screens['style'], screens['start'], screens['start_id'],
                                  screens['screens'], screens.get('waits')),
                                 (world, style, start, seq, [], 'memory' if waits else None))
                self.assertEqual(view.sent[-1]['event'], 'search_requested')
                self.assertTrue(self.call(helper, view, 'view_focus', focused=True, surface='search')['ok'])
                self.assertTrue(self.call(helper, view, 'view_focus', focused=False, surface='search')['ok'])
                self.now[0] += 1

    def test_wake_requires_the_id_of_the_current_memory_wait(self):
        helper = self.start()
        self.switched(helper)
        view, _ = self.client(helper)
        sent = []
        helper.status = lambda **packet: sent.append(packet) or True
        self.switched(helper, seq=9)
        for fields in ({}, {'start_id': 7}, {'start_id': 10}, {'start_id': True}, {'start_id': '9'}):
            with self.subTest(fields=fields):
                self.assertFalse(self.call(helper, view, 'wake_world', reason='anyway', **fields)['ok'])
        self.assertEqual(sent, [])
        self.assertEqual(self.call(helper, view, 'wake_world', reason='anyway', start_id=9)['state'], 'accepted')
        self.assertEqual((sent[-1]['intent'], sent[-1]['start_id']), ('anyway', 9))
        helper.setting_answer(sent[-1]['ticket'], 'home', 'saved', 'The world is starting.')
        self.switched(helper, seq=10, world='starting', start=None, waits=False)
        self.assertFalse(self.call(helper, view, 'wake_world', reason='anyway', start_id=10)['ok'])
        self.assertEqual(len(sent), 1)

    def test_grants_early_acceptance_results_and_changed_colours(self):
        helper = self.start()
        sent = []
        helper.status = lambda **packet: sent.append(packet) or True
        self.switched(helper)
        asker, grants = self.client(helper, 'desktop')
        view, view_grants = self.client(helper)
        self.assertIn('settings', grants)
        self.assertNotIn('world_power', grants)
        self.assertTrue({'settings', 'world_power'} <= set(view_grants))
        self.assertEqual([p['open-apps'] for p in asker.sent if p.get('event') == 'settings'], ['diamond'])
        self.assertEqual(self.call(helper, asker, 'set_setting', name='open-apps', value='gold')['state'], 'accepted')
        self.assertNotIn('setting_result', [p.get('event') for p in asker.sent])
        self.assertEqual(self.call(helper, view, 'wake_world', reason='anyway', start_id=7).get('error'), 'busy')
        ticket = sent[-1]['ticket']
        helper.setting_answer(ticket, 'open-apps', 'saved', 'The open-app colour was saved.')
        result, = [p for p in asker.sent if p.get('event') == 'setting_result']
        self.assertEqual((result['request_id'], result['name'], result['result']), ('r-1', 'open-apps', 'saved'))
        self.assertFalse(any(p.get('event') == 'setting_result' for p in view.sent))
        self.switched(helper, seq=8, open_apps='gold')
        self.assertEqual([p['open-apps'] for p in view.sent if p.get('event') == 'settings'], ['diamond', 'gold'])

    def test_switchless_or_old_clients_get_no_settings_grants(self):
        helper = self.start()
        sent = []
        helper.status = lambda **packet: sent.append(packet) or True
        view, grants = self.client(helper)
        self.assertFalse({'settings', 'world_power'} & set(grants))
        self.assertFalse(any(p.get('event') == 'settings' or 'style' in p for p in view.sent))
        self.assertFalse(self.call(helper, view, 'set_setting', name='home', value='minecraft')['ok'])
        self.switched(helper)
        old, old_grants = self.client(helper, minor=2, view='old')
        self.assertFalse({'settings', 'world_power'} & set(old_grants))
        self.assertFalse(any(p.get('event') == 'settings' for p in old.sent))

    def test_refusals_do_not_dispatch(self):
        helper = self.start()
        sent = []
        helper.status = lambda **packet: sent.append(packet) or True
        self.switched(helper)
        desktop, _ = self.client(helper, 'desktop')
        view, _ = self.client(helper)
        guest = Conn()
        helper.connected(guest)
        sent.clear()
        self.assertEqual(self.call(helper, guest, 'set_setting', name='home', value='picture')['error'],
                         'hello_required')
        for fields in (dict(name='video-file', value='picture'), dict(name='home', value='/picture'),
                       dict(name='home', value='picture', path='/picture'), dict(name=['home'], value='picture'),
                       dict(name='open-apps', value='blue'), dict(name='home', value='minecraft', start_id=6)):
            self.assertFalse(self.call(helper, view, 'set_setting', **fields)['ok'], fields)
        self.assertFalse(self.call(helper, view, 'wake_world', reason='pointer')['ok'])
        self.assertFalse(self.call(helper, desktop, 'wake_world', reason='anyway', start_id=7)['ok'])
        self.assertEqual(sent, [])

    def test_a_disconnecting_peer_cannot_skip_the_next_settings_listener(self):
        helper = self.start()
        self.switched(helper)
        first, _ = self.client(helper, view='first')
        second, _ = self.client(helper, view='second')
        send = first.send

        def disconnected(message):
            send(message)
            if message.get('event') == 'settings':
                helper.disconnected(first)

        first.send = disconnected
        self.switched(helper, seq=8, open_apps='green')
        self.assertEqual([p['open-apps'] for p in second.events('settings')], ['diamond', 'green'])

    def test_result_after_replacement_or_disconnect_goes_to_notices(self):
        for replaced in (False, True):
            with self.subTest(replaced=replaced):
                helper = self.start()
                sent = []
                helper.status = lambda **packet: sent.append(packet) or True
                self.switched(helper)
                asker, _ = self.client(helper)
                self.assertEqual(self.call(helper, asker, 'wake_world', reason='anyway', start_id=7)['state'],
                                 'accepted')
                ticket = sent[-1]['ticket']
                helper = self.start() if replaced else helper
                viewer, _ = self.client(helper)
                helper.setting_answer(ticket, 'home', 'unchanged', 'The waiting start ended.')
                self.assertEqual([p['text'] for p in viewer.sent if p.get('event') == 'notice'],
                                 ['The waiting start ended.'])

    def test_result_packet_is_delivered_once_and_acknowledged_on_the_status_socket(self):
        helper = self.start()
        self.switched(helper)
        parent, child = socket.socketpair(socket.AF_UNIX, socket.SOCK_SEQPACKET)
        for end in (parent, child):
            self.addCleanup(end.close)
            end.setblocking(False)
        helper.status = shell.StatusPipe(child.fileno())
        path = os.path.join(self.folder.name, 'shell.sock')
        server = shell.Server(path, helper, status_fd=child.fileno())
        self.addCleanup(server.close)
        asker, _ = self.client(helper)
        self.assertEqual(self.call(helper, asker, 'set_setting', name='home', value='picture')['state'], 'accepted')
        packet = json.loads(parent.recv(4096))
        self.assertEqual((packet['event'], packet['name'], packet['value']), ('setting_request', 'home', 'picture'))
        result = dict(op='setting_result', ticket=packet['ticket'], name='home', result=None,
                      text='The settings write could not be confirmed.')
        parent.send(json.dumps(result).encode())
        server.step(timeout=0)
        answer, = asker.events('setting_result')
        self.assertEqual((answer['result'], answer['text']), (None, result['text']))
        self.assertEqual(json.loads(parent.recv(4096)), dict(event='setting_delivered', ticket=packet['ticket']))


class StatusOrderTest(SearchBase):
    """Package 366, the OS lead's read of step 1: Super acts on the state the supervisor sent before its signal, never
    on an older beat that is read first in the same round."""

    @staticmethod
    def packet(seq, search):
        return json.dumps(dict(op='state', seq=seq, launch=dict(nonce=NONCE, keep_foreground=False), world='awake',
                               search=search)).encode()

    def test_an_old_beat_queued_ahead_of_stopping_lets_super_do_nothing(self):
        # raced: the round's select saw nothing ready; the packets and the signal came after it.
        for raced in (False, True):
            with self.subTest(raced=raced):
                self.activations.clear()
                helper, conn = self.ready()
                helper.apply_session_state(shell.SessionState(1, NONCE, False, 'awake', 'world'))
                parent, child = socket.socketpair(socket.AF_UNIX, socket.SOCK_SEQPACKET)
                for sock in (parent, child):
                    self.addCleanup(sock.close)
                    sock.setblocking(False)
                helper.status = shell.StatusPipe(child.fileno())
                search = shell.SearchSignal()
                server = shell.Server(os.path.join(self.folder.name, f'run-{raced}', 'shell.sock'), helper,
                                      search=search, status_fd=child.fileno(), managed=True, initial_seq=1)
                self.addCleanup(server.close)
                parent.send(self.packet(1, 'world'))
                parent.send(self.packet(2, 'none'))
                search.record(signal.SIGUSR1, None)
                with mock.patch.object(shell.LOG, 'disabled', False), self.assertLogs(shell.LOG, 'INFO') as logs:
                    if raced:
                        with mock.patch.object(server.selector, 'select', return_value=[]):
                            server.step(timeout=0)
                    else:
                        server.step(timeout=0)
                self.assertIn('INFO:aresos-shell:Super ignored: AresOS is stopping', logs.output)
                self.assertEqual((self.activations, self.minimized, conn.events('shell_search')), ([], [], []))
                self.assertEqual((server.seq, helper.supervisor_search), (2, 'none'))
                acks = []
                while select.select([parent], [], [], 0)[0]:
                    report = json.loads(parent.recv(4096))
                    if report['event'] == 'ack':
                        acks.append(report)
                self.assertEqual(acks, [dict(event='ack', seq=2)])


    def test_the_server_never_blocks_on_a_blocking_status_socket(self):
        # The drain reads until BlockingIOError: Server makes the status fd non-blocking itself, so an empty queue
        # ends the read at once even without a StatusPipe on the same fd (366 step 3's finding).
        helper, _conn = self.ready()
        acks = []
        helper.status = lambda **fields: acks.append(fields)
        parent, child = socket.socketpair(socket.AF_UNIX, socket.SOCK_SEQPACKET)
        for sock in (parent, child):
            self.addCleanup(sock.close)
        self.assertTrue(os.get_blocking(child.fileno()))
        server = shell.Server(os.path.join(self.folder.name, 'run-blocking', 'shell.sock'), helper,
                              status_fd=child.fileno(), managed=True, initial_seq=0)
        self.addCleanup(server.close)
        self.assertFalse(os.get_blocking(child.fileno()))
        outcome = []
        worker = threading.Thread(target=lambda: outcome.append(server.handle_status(child.fileno())), daemon=True)
        worker.start()
        worker.join(5)
        self.assertFalse(worker.is_alive(), 'the drain blocked on an empty status queue')
        self.assertEqual((outcome, server.seq, server.status_fd, acks), ([None], 0, child.fileno(), []))
        parent.send(self.packet(1, 'world'))
        server.handle_status(child.fileno())
        self.assertEqual((server.seq, acks), (1, [dict(event='ack', seq=1)]))


class SignalTest(SearchBase):
    def keep_signal_state(self):
        self.addCleanup(signal.signal, signal.SIGUSR1, signal.getsignal(signal.SIGUSR1))

    def test_the_handler_is_in_place_before_parse_args_and_build(self):
        self.keep_signal_state()
        signal.signal(signal.SIGUSR1, signal.SIG_DFL)
        seen = {}
        parse = shell.argparse.ArgumentParser.parse_args

        def parse_args(parser, *arguments, **options):
            seen.setdefault('parse_args', signal.getsignal(signal.SIGUSR1))
            return parse(parser, *arguments, **options)

        class Built(Exception):
            pass

        def build(*arguments, **options):
            seen['build'] = signal.getsignal(signal.SIGUSR1)
            raise Built()

        runtime = pathlib.Path(self.folder.name, 'runtime')
        runtime.mkdir(mode=0o700)
        environment = {'XDG_RUNTIME_DIR': str(runtime), 'ARESOS_DESKTOP_INSTANCE': INSTANCE,
                       'ARESOS_LAUNCH_NONCE': NONCE}
        with mock.patch.dict(os.environ, environment), \
                mock.patch.object(shell.argparse.ArgumentParser, 'parse_args', parse_args), \
                mock.patch.object(shell, 'build', build), mock.patch.object(shell.logging, 'basicConfig'):
            os.environ.pop('ARESOS_SHELL_STATUS_FD', None)
            os.environ.pop('ARESOS_SHELL_SOCKET', None)
            with self.assertRaises(Built):
                shell.main(['--socket', str(runtime / 'aresos' / 'shell.sock')])
        for moment in ('parse_args', 'build'):
            handler = seen[moment]
            self.assertTrue(callable(handler), (moment, handler))
            self.assertIsInstance(getattr(handler, '__self__', None), shell.SearchSignal, moment)

    def test_the_handler_only_sets_the_flag(self):
        helper, conn = self.ready()
        before = list(conn.sent)
        search = shell.SearchSignal()
        with mock.patch.object(helper, 'search') as act, mock.patch.object(shell.os, 'write') as write:
            search.record(signal.SIGUSR1, None)
            act.assert_not_called()
            write.assert_not_called()
        self.assertTrue(search.requested)
        self.assertEqual((conn.sent, self.activations, self.minimized), (before, [], []))
        self.assertTrue(search.take())
        self.assertFalse(search.take())

    def test_a_real_signal_wakes_the_serving_loop_which_then_acts(self):
        self.keep_signal_state()
        helper, conn = self.ready()
        search = shell.SearchSignal.install()
        search.wake_through_pipe()
        self.addCleanup(search.close)
        self.assertEqual(signal.getsignal(signal.SIGUSR1), search.record)
        server = shell.Server(os.path.join(self.folder.name, 'run', 'shell.sock'), helper, search=search)
        self.addCleanup(server.close)
        with mock.patch.object(helper, 'search', wraps=helper.search) as act:
            server.step(timeout=0)
            act.assert_not_called()
            signal.raise_signal(signal.SIGUSR1)
            # Nothing has acted yet: the handler only set the flag and wrote to the wake-up pipe.
            self.assertEqual(conn.events('shell_search'), [])
            self.assertEqual(select.select([search.reader], [], [], 0)[0], [search.reader])
            server.step(timeout=5)
            act.assert_called_once_with()
        self.assertEqual(len(conn.events('shell_search')), 1)
        self.assertEqual(select.select([search.reader], [], [], 0)[0], [], 'the pipe is drained')
        self.assertFalse(search.requested)

    def test_a_signal_before_the_wake_up_pipe_is_not_lost(self):
        helper, conn = self.ready()
        search = shell.SearchSignal()
        server = shell.Server(os.path.join(self.folder.name, 'run', 'shell.sock'), helper, search=search)
        self.addCleanup(server.close)
        search.record(signal.SIGUSR1, None)
        server.step(timeout=0)
        self.assertEqual(len(conn.events('shell_search')), 1)


class EventTest(SearchBase):
    def test_capability_is_offered_only_to_a_minor_2_desktop_with_window_tracking(self):
        for tracked, minor, role, offered in ((True, 2, 'desktop', True), (True, 1, 'desktop', False),
                                              (False, 2, 'desktop', False), (True, 2, 'view', False)):
            with self.subTest(tracked=tracked, minor=minor, role=role):
                helper = self.start(tracked=tracked)
                conn = Conn()
                helper.connected(conn)
                if role == 'view':
                    reply = self.send(helper, conn, dict(example('view-hello-request'),
                                                         capabilities=['shell_search', 'views']))
                else:
                    reply = self.call(helper, conn, 'hello', major=1, minor=minor, instance=INSTANCE, nonce=NONCE,
                                      capabilities=DESKTOP_OFFERS)
                self.assertTrue(reply['ok'], reply)
                self.assertEqual('shell_search' in reply['capabilities'], offered)

    def test_the_event_reaches_only_a_minor_2_desktop_that_offered_it_and_never_a_view(self):
        helper, conn = self.ready()
        view = Conn()
        helper.connected(view)
        self.assertTrue(self.send(helper, view, dict(example('view-hello-request'),
                                                     capabilities=['shell_search', 'views']))['ok'])
        helper.search()
        self.assertEqual([event['event'] for event in conn.events() if event['event'] == 'shell_search'],
                         ['shell_search'])
        self.assertEqual(conn.events('shell_search')[0]['protocol'], 'aresos-shell/1.2')
        self.assertEqual(view.events('shell_search'), [])
        # emit_to's own gate: a view never, a minor-1 desktop never, whatever it offered.
        helper.emit_to(view, 'shell_search')
        self.assertEqual(view.events('shell_search'), [])
        conn.minor = 1
        helper.emit_to(conn, 'shell_search')
        self.assertEqual(len(conn.events('shell_search')), 1)

        for minor, offers in ((2, [name for name in DESKTOP_OFFERS if name != 'shell_search']), (1, DESKTOP_OFFERS)):
            with self.subTest(minor=minor, offered='shell_search' in offers):
                self.activations.clear()
                helper = self.start()
                conn = self.desktop(helper, minor=minor, offers=offers)
                self.world(helper, active=False)
                self.show(helper.windows, 2, NOTEPAD, active=True, outputs=(MONITOR,))
                helper.windows_changed()
                helper.search()
                self.assertEqual((conn.events('shell_search'), self.activations), ([], []))

    def test_nothing_happens_without_a_desktop_world_ready_window_tracking_or_the_worlds_window(self):
        def check(helper, conns):
            helper.search()
            for conn in conns:
                self.assertEqual(conn.events('shell_search'), [])
            self.assertEqual((self.activations, self.minimized), ([], []))

        helper = self.start()
        self.world(helper, active=False)
        view = self.view(helper)
        check(helper, [view])

        self.now[0] += 1
        helper = self.start()
        conn = self.desktop(helper, ready=False)
        self.world(helper, active=False)
        check(helper, [conn])

        # Ready, then taken back by a heartbeat.
        self.now[0] += 1
        helper = self.start()
        conn = self.desktop(helper)
        self.world(helper, active=False)
        self.assertTrue(self.call(helper, conn, 'heartbeat', instance=INSTANCE, nonce=NONCE, ready=False)['ok'])
        check(helper, [conn])

        # Another desktop's world_ready does not count for a new connection.
        self.now[0] += 1
        self.desktop(helper)
        replacement = self.desktop(helper, ready=False)
        check(helper, [replacement])

        self.now[0] += 1
        helper = self.start(tracked=False)
        conn = self.desktop(helper, offers=DESKTOP_OFFERS)
        check(helper, [conn])

        self.now[0] += 1
        helper = self.start()
        conn = self.desktop(helper)
        self.show(helper.windows, 2, NOTEPAD, active=True, outputs=(MONITOR,), maximized=True)
        helper.windows_changed()
        check(helper, [conn])

    def test_a_maximized_window_on_the_worlds_screen_is_minimized_and_other_windows_stay(self):
        helper, conn = self.ready()
        windows = helper.windows
        windows.state(1, False)
        windows.done(1)
        self.show(windows, 2, NOTEPAD, outputs=(MONITOR,))                   # small, on the world's screen
        self.show(windows, 3, TERMINAL, outputs=(LAPTOP,), maximized=True)   # maximized, on the other screen
        self.show(windows, 4, NOTEPAD, active=True, outputs=(MONITOR,), maximized=True)
        helper.windows_changed()
        self.assertEqual(conn.events('shell_covered')[-1]['covered'], True)
        focus = len(conn.events('shell_focus'))
        helper.search()
        # Activation is asked for; nothing is minimized and the mod is told nothing before the compositor answers.
        self.assertEqual(self.activations, [1])
        self.assertEqual(conn.events('shell_search'), [])
        self.assertEqual(self.minimized, [])
        self.assertEqual(len(conn.events('shell_focus')), focus, 'no shell_focus of our own, unlike return_to_desktop')
        self.assertEqual(helper.shell, 'background')
        # The compositor activates the world: the existing activation path uncovers it.
        windows.state(4, False, maximized=True)
        windows.done(4)
        windows.state(1, True)
        windows.done(1)
        helper.windows_changed()
        self.assertEqual(self.minimized, [4])
        self.assertEqual(conn.events('shell_focus')[-1], dict(conn.events('shell_focus')[-1], focus='foreground',
                                                              reason='desktop_activated'))
        # Then the search, after the focus: the world has the keyboard by now.
        self.assertEqual([event['event'] for event in conn.events() if event['event'] in ('shell_focus', 'shell_search')]
                         [-2:], ['shell_focus', 'shell_search'])

    def test_super_keeps_the_small_window_and_a_later_focus_switch_keeps_it(self):
        helper, conn = self.ready()
        helper.windows.state(1, False)
        helper.windows.done(1)
        self.show(helper.windows, 2, NOTEPAD, active=True, outputs=(MONITOR,))
        helper.windows_changed()
        helper.search()
        helper.windows.state(2, False)
        helper.windows.done(2)
        helper.windows.state(1, True)
        helper.windows.done(1)
        helper.windows_changed()
        self.assertEqual((self.activations, self.minimized, len(conn.events('shell_search'))), ([1], [], 1))
        helper.windows.state(1, False)
        helper.windows.done(1)
        helper.windows.state(2, True)
        helper.windows.done(2)
        helper.windows_changed()
        helper.windows.state(2, False)
        helper.windows.done(2)
        helper.windows.state(1, True)
        helper.windows.done(1)
        helper.windows_changed()
        self.assertEqual(self.minimized, [])
        self.now[0] += 0.5
        helper.tick()
        self.assertEqual(self.minimized, [])

    def test_the_world_already_active(self):
        helper, conn = self.ready()
        self.show(helper.windows, 3, TERMINAL, outputs=(LAPTOP,), maximized=True)
        helper.windows_changed()
        helper.search()
        # The compositor is asked all the same (review 2): the world may only look active. It is the one active
        # window here, so the search opens at once.
        self.assertEqual((self.activations, self.minimized), ([1], []))
        self.assertEqual(len(conn.events('shell_search')), 1)
        self.assertIsNone(helper.search_handoff)
        # A maximized window that opened over the active world without taking the focus: no activation will come
        # to uncover it, so the search does, by the same rule.
        self.now[0] += 1
        self.show(helper.windows, 4, NOTEPAD, outputs=(MONITOR,), maximized=True)
        helper.windows_changed()
        helper.search()
        self.assertEqual((self.activations, self.minimized), ([1, 1], [4]))
        self.assertEqual(len(conn.events('shell_search')), 2)

    def test_a_failed_activation_sends_no_event(self):
        helper, conn = self.ready()
        helper.windows.state(1, False)
        helper.windows.done(1)
        self.show(helper.windows, 2, NOTEPAD, active=True, outputs=(MONITOR,))
        helper.windows_changed()
        helper.activate_window = lambda handle: False
        helper.search()
        self.assertEqual(conn.events('shell_search'), [])

    def test_signals_are_coalesced(self):
        helper, conn = self.ready()
        helper.search()
        self.now[0] += 0.1
        helper.search()
        self.now[0] += 0.19
        helper.search()
        self.assertEqual(len(conn.events('shell_search')), 1)
        self.now[0] += 0.02
        helper.search()
        self.assertEqual(len(conn.events('shell_search')), 2)


class HandoffTest(SearchBase):
    """Review 1: the bar opens only once the world really has the keyboard, on current readiness and activation."""

    def setUp(self):
        super().setUp()
        # The module quiets the helper's log; these tests read what it says.
        logging = mock.patch.object(shell.LOG, 'disabled', False)
        logging.start()
        self.addCleanup(logging.stop)

    def behind_a_terminal(self):
        helper, conn = self.ready()
        helper.windows.state(1, False)
        helper.windows.done(1)
        self.show(helper.windows, 2, TERMINAL, active=True, outputs=(MONITOR,))
        helper.windows_changed()
        return helper, conn

    def activate_world(self, helper, previous=2):
        if previous is not None:
            helper.windows.state(previous, False)
            helper.windows.done(previous)
        helper.windows.state(1, True)
        helper.windows.done(1)
        helper.windows_changed()

    def test_no_event_while_another_window_is_still_active_and_one_once_the_world_is(self):
        helper, conn = self.behind_a_terminal()
        helper.search()
        self.assertEqual((self.activations, conn.events('shell_search')), ([1], []))
        # Compositor news that is not the world's activation: the terminal still has the keyboard.
        self.now[0] += 0.2
        helper.windows.app_id(2, TERMINAL)
        helper.windows.done(2)
        helper.windows_changed()
        helper.tick()
        self.assertEqual(conn.events('shell_search'), [])
        self.now[0] += 0.2
        self.activate_world(helper)
        self.assertEqual(len(conn.events('shell_search')), 1)
        # Once: a later activation of the world (a click, Alt+Tab) is not Super.
        self.now[0] += 2
        helper.windows.state(1, False)
        helper.windows.done(1)
        helper.windows.state(2, True)
        helper.windows.done(2)
        helper.windows_changed()
        self.activate_world(helper)
        self.assertEqual(len(conn.events('shell_search')), 1)

    def test_nothing_when_the_world_does_not_get_the_keyboard_within_a_second(self):
        helper, conn = self.behind_a_terminal()
        helper.search()
        self.now[0] += shell.SEARCH_ACTIVATION + 0.01
        with self.assertLogs(shell.LOG, 'WARNING') as logs:
            helper.tick()
        self.assertIn('did not give the world the keyboard', '\n'.join(logs.output))
        self.activate_world(helper)
        self.assertEqual(conn.events('shell_search'), [])
        # Also when the late activation comes before the next tick.
        self.now[0] += 1
        helper.windows.state(1, False)
        helper.windows.done(1)
        helper.windows.state(2, True)
        helper.windows.done(2)
        helper.windows_changed()
        helper.search()
        self.now[0] += shell.SEARCH_ACTIVATION + 0.01
        with self.assertLogs(shell.LOG, 'INFO') as logs:
            self.activate_world(helper)
        self.assertIn('too late', '\n'.join(logs.output))
        self.assertEqual(conn.events('shell_search'), [])

    def test_readiness_taken_back_while_waiting_sends_nothing(self):
        helper, conn = self.behind_a_terminal()
        helper.search()
        self.assertTrue(self.call(helper, conn, 'heartbeat', instance=INSTANCE, nonce=NONCE, ready=False)['ok'])
        self.activate_world(helper)
        self.assertEqual(conn.events('shell_search'), [])
        # The desktop reconnected meanwhile: the new connection has not said its world is ready.
        self.now[0] += 1
        helper, conn = self.behind_a_terminal()
        helper.search()
        replacement = self.desktop(helper, ready=False)
        self.activate_world(helper)
        self.assertEqual((conn.events('shell_search'), replacement.events('shell_search')), ([], []))

    def test_no_uncover_on_the_last_active_handle_alone(self):
        # The world was active last, then no window is (a menu or a launcher of the compositor's own has the keyboard),
        # and a maximized window hides the world.
        helper, conn = self.ready()
        self.show(helper.windows, 4, NOTEPAD, outputs=(MONITOR,), maximized=True)
        helper.windows.state(1, False)
        helper.windows.done(1)
        helper.windows_changed()
        self.assertIsNone(helper.windows.active())
        self.assertEqual(helper.active_handle, 1)
        helper.search()
        self.assertEqual((self.activations, self.minimized, conn.events('shell_search')), ([1], [], []))
        # The compositor's activation is the current one: now it uncovers, and the search opens.
        self.activate_world(helper, previous=None)
        self.assertEqual((self.minimized, len(conn.events('shell_search'))), ([4], 1))

    def test_an_activation_that_never_comes_minimizes_nothing(self):
        helper, conn = self.ready()
        self.show(helper.windows, 4, NOTEPAD, outputs=(MONITOR,), maximized=True)
        helper.windows.state(1, False)
        helper.windows.done(1)
        helper.windows_changed()
        helper.search()
        self.now[0] += shell.SEARCH_ACTIVATION + 0.01
        helper.tick()
        self.assertEqual((self.minimized, conn.events('shell_search')), ([], []))


class OnlyActiveWindowTest(SearchBase):
    """Review 2: shell_search and the uncovering come only once the world is the one active window, and the activation
    of a search that was called off uncovers nothing."""

    def setUp(self):
        super().setUp()
        logging = mock.patch.object(shell.LOG, 'disabled', False)
        logging.start()
        self.addCleanup(logging.stop)

    def covered(self, first='world'):
        """The world behind a maximized terminal on its screen, which has the keyboard. `first`: which of the two the
        compositor listed first, the one Windows.active() names while both are reported active."""
        self.activations.clear()
        self.minimized.clear()
        helper = self.start()
        conn = self.desktop(helper)
        if first == 'world':
            self.world(helper, active=False)
        self.show(helper.windows, 2, TERMINAL, active=True, outputs=(MONITOR,), maximized=True)
        helper.windows_changed()
        if first != 'world':
            self.world(helper, active=False)
        self.assertEqual((helper.windows.active().handle, helper.shell), (2, 'background'))
        return helper, conn

    def news(self, helper, *changes):
        """One read from the compositor: each window's (handle, activated) with its done, then the helper looks."""
        for handle, activated in changes:
            helper.windows.state(handle, activated, maximized=handle != 1)
            helper.windows.done(handle)
        helper.windows_changed()

    def outcome(self, conn):
        return self.activations, self.minimized, len(conn.events('shell_search'))

    def test_a_split_update_waits_for_the_read_that_leaves_the_world_alone_active(self):
        for first in ('world', 'terminal'):
            with self.subTest(listed_first=first):
                helper, conn = self.covered(first)
                helper.search()
                self.assertEqual(self.outcome(conn), ([1], [], 0))
                # The read ends between the two windows' events: the world and the terminal are both reported active.
                self.news(helper, (1, True))
                self.assertEqual(self.outcome(conn), ([1], [], 0))
                helper.tick()
                self.assertEqual(self.outcome(conn), ([1], [], 0))
                self.news(helper, (2, False))
                self.assertEqual(self.outcome(conn), ([1], [2], 1))
                self.assertEqual([event['event'] for event in conn.events()
                                  if event['event'] in ('shell_focus', 'shell_search')][-2:],
                                 ['shell_focus', 'shell_search'])
                self.assertEqual(conn.events('shell_focus')[-1]['focus'], 'foreground')
                self.assertIsNone(helper.search_handoff)
                # Once: the terminal's later news opens nothing more.
                self.news(helper, (2, False))
                self.assertEqual(self.outcome(conn), ([1], [2], 1))

    def test_both_halves_in_one_read_open_the_search_at_that_read(self):
        for changes in (((2, False), (1, True)), ((1, True), (2, False))):
            for first in ('world', 'terminal'):
                with self.subTest(changes=changes, listed_first=first):
                    helper, conn = self.covered(first)
                    helper.search()
                    self.news(helper, *changes)
                    self.assertEqual(self.outcome(conn), ([1], [2], 1))

    def test_a_split_update_that_never_completes_ends_at_the_one_second_bound(self):
        helper, conn = self.covered()
        helper.search()
        self.news(helper, (1, True))
        self.now[0] += shell.SEARCH_ACTIVATION + 0.01
        with self.assertLogs(shell.LOG, 'WARNING'):
            helper.tick()
        self.news(helper, (2, False))
        self.assertEqual(self.outcome(conn), ([1], [], 0))

    def test_the_world_only_looking_active_beside_another_window(self):
        # Review 2's case: the focus is on its way from the world to a terminal, and the helper's last read ended
        # half-way: the terminal is reported active and the world still is. Listed first, the world is the window
        # Windows.active() names. Super asks the compositor anyway, and minimizes nothing until its answer.
        for first in (1, 2):
            with self.subTest(listed_first=first):
                self.activations.clear()
                self.minimized.clear()
                helper = self.start()
                conn = self.desktop(helper)
                for handle in (first, 3 - first):
                    if handle == 1:
                        self.show(helper.windows, 1, GAME, active=True, outputs=(MONITOR,))
                    else:
                        self.show(helper.windows, 2, TERMINAL, outputs=(MONITOR,), maximized=True)
                helper.windows_changed()
                self.assertTrue(helper.windows.alone_active(1))
                self.news(helper, (2, True))
                self.assertEqual(helper.windows.active().handle, first)
                helper.search()
                self.assertEqual(self.outcome(conn), ([1], [], 0))
                self.news(helper, (1, False))
                self.assertEqual(self.outcome(conn), ([1], [], 0))
                # The compositor's answer to Super's request.
                self.news(helper, (2, False), (1, True))
                self.assertEqual(self.outcome(conn), ([1], [2], 1))

    def test_a_not_ready_heartbeat_during_the_handoff_minimizes_nothing(self):
        for split in (False, True):
            with self.subTest(split=split):
                helper, conn = self.covered()
                helper.search()
                self.assertTrue(self.call(helper, conn, 'heartbeat', instance=INSTANCE, nonce=NONCE, ready=False)['ok'])
                # Ready again before the compositor answers: called off stays called off.
                self.assertTrue(self.call(helper, conn, 'world_ready', instance=INSTANCE, nonce=NONCE,
                                          world=WORLD)['ok'])
                if split:
                    self.news(helper, (1, True))
                    self.news(helper, (2, False))
                else:
                    self.news(helper, (2, False), (1, True))
                # The world simply has the focus: no window minimized, no search.
                self.assertEqual(self.outcome(conn), ([1], [], 0))
                self.assertEqual((helper.shell, conn.events('shell_focus')[-1]['focus']), ('foreground', 'foreground'))
                self.assertIsNone(helper.search_handoff)
                # The mark is used up: his own way back to the world uncovers it as ever.
                self.news(helper, (1, False), (2, True))
                self.news(helper, (2, False), (1, True))
                self.now[0] += 0.25
                helper.tick()
                self.assertEqual(self.outcome(conn), ([1], [2], 0))

    def test_a_new_connection_during_the_handoff_minimizes_nothing(self):
        helper, conn = self.covered()
        helper.search()
        # The mod reconnected, and its new connection is ready and offered the search: still not this press's.
        replacement = self.desktop(helper)
        self.news(helper, (2, False), (1, True))
        self.assertEqual(self.outcome(conn), ([1], [], 0))
        self.assertEqual(replacement.events('shell_search'), [])
        self.assertEqual(helper.shell, 'foreground')

    def test_an_answer_after_the_one_second_bound_minimizes_nothing(self):
        for ticked in (True, False):
            with self.subTest(ticked=ticked):
                helper, conn = self.covered()
                helper.search()
                self.now[0] += shell.SEARCH_ACTIVATION + 0.01
                if ticked:
                    with self.assertLogs(shell.LOG, 'WARNING') as logs:
                        helper.tick()
                    self.assertIn('did not give the world the keyboard', '\n'.join(logs.output))
                self.now[0] += 0.5
                self.news(helper, (2, False), (1, True))
                self.assertEqual(self.outcome(conn), ([1], [], 0))
                self.assertEqual(helper.shell, 'foreground')
                self.assertIsNone(helper.search_handoff)

    def test_a_late_answer_however_late_minimizes_nothing(self):
        # Review 3: the mark does not run out. An answer long after the press, read in two halves with the terminal
        # still reported active beside the world, must not minimize that terminal.
        for first in ('world', 'terminal'):
            for ticked in (True, False):
                with self.subTest(listed_first=first, ticked=ticked):
                    helper, conn = self.covered(first)
                    helper.search()
                    self.now[0] += 60
                    if ticked:
                        helper.tick()
                    self.assertIsNotNone(helper.search_handoff)
                    self.news(helper, (1, True))
                    self.assertEqual(self.outcome(conn), ([1], [], 0))
                    self.now[0] += 60
                    helper.tick()
                    self.news(helper, (2, False))
                    self.assertEqual(self.outcome(conn), ([1], [], 0))
                    self.assertEqual(helper.shell, 'foreground')
                    self.assertIsNone(helper.search_handoff)
                    # The mark is used up: his own way back to the world uncovers it as ever.
                    self.news(helper, (1, False), (2, True))
                    self.news(helper, (2, False), (1, True))
                    self.now[0] += 0.25
                    helper.tick()
                    self.assertEqual(self.outcome(conn), ([1], [2], 0))

    def test_another_windows_newer_activation_ends_the_handoff_with_nothing_done(self):
        for wait in (0.2, 60):
            with self.subTest(after=wait):
                helper, conn = self.covered()
                self.show(helper.windows, 3, NOTEPAD, outputs=(MONITOR,), maximized=True)
                helper.windows_changed()
                helper.search()
                self.now[0] += wait
                # He went on to the notepad: Super's request is no longer what the next activation answers.
                self.news(helper, (2, False), (3, True))
                self.assertIsNone(helper.search_handoff)
                self.assertEqual(self.outcome(conn), ([1], [], 0))
                # The world's activation after that is his own (Alt+Tab): it uncovers as ever, and opens no search.
                self.news(helper, (3, False), (1, True))
                self.now[0] += 0.25
                helper.tick()
                self.assertEqual(self.outcome(conn), ([1], [2, 3], 0))

    def test_the_same_window_activated_again_is_a_newer_activation_too(self):
        helper, conn = self.covered()
        helper.search()
        self.news(helper, (2, False))
        self.assertIsNotNone(helper.search_handoff)
        self.news(helper, (2, True))
        self.assertIsNone(helper.search_handoff)
        self.news(helper, (2, False), (1, True))
        self.now[0] += 0.25
        helper.tick()
        self.assertEqual(self.outcome(conn), ([1], [2], 0))

    def test_another_press_while_one_waits_asks_again_and_opens_once(self):
        helper, conn = self.covered()
        helper.search()
        self.now[0] += shell.SEARCH_COALESCE + 0.01
        helper.search()
        self.news(helper, (2, False), (1, True))
        self.assertEqual(self.outcome(conn), ([1, 1], [2], 1))


class WaylandWriteTest(SearchBase):
    """Review 1, should-fix 2: a full compositor socket never ends the helper; a closed one is a lost compositor."""

    def client(self, sock):
        windows = shell.Windows(self.clock)
        client = shell.ForeignToplevels(sock, windows)
        client.kinds.update({1000: 'toplevel'})
        client.seat = client._new('seat')
        return client

    def test_a_blocked_write_is_queued_and_a_partial_one_keeps_its_rest(self):
        sock = mock.Mock()
        sock.send.side_effect = lambda data: len(data)
        client = self.client(sock)
        sock.send.side_effect = BlockingIOError()
        self.assertTrue(client.activate(1000))
        self.assertTrue(client.minimize(1000))
        activate = shell.struct.pack('=III', 1000, (12 << 16) | 4, client.seat)
        minimize = shell.struct.pack('=II', 1000, (8 << 16) | 2)
        self.assertEqual(bytes(client.outbuf), activate + minimize)
        # The socket takes five bytes, then is full again: the rest stays queued, in order.
        sock.send.side_effect = [5, BlockingIOError()]
        client.flush()
        self.assertEqual(bytes(client.outbuf), (activate + minimize)[5:])
        written = []
        sock.send.side_effect = lambda data: written.append(bytes(data)) or len(data)
        client.flush()
        self.assertEqual((client.outbuf, written), (bytearray(), [(activate + minimize)[5:]]))

    def test_a_closed_compositor_socket_is_a_lost_compositor(self):
        sock = mock.Mock()
        sock.send.side_effect = lambda data: len(data)
        client = self.client(sock)
        for error in (BrokenPipeError(), ConnectionResetError()):
            with self.subTest(error=type(error).__name__):
                sock.send.side_effect = error
                with self.assertRaises(shell.WaylandError):
                    client.activate(1000)

    def test_super_over_a_full_socket_queues_the_activation_and_the_loop_sends_it_later(self):
        ours, theirs = socket.socketpair()
        self.addCleanup(ours.close)
        self.addCleanup(theirs.close)
        helper = self.start()
        wayland = self.client(ours)
        theirs.recv(65536)
        ours.setblocking(False)
        # The compositor is not reading: fill the socket up.
        try:
            while True:
                ours.send(b'\0' * 65536)
        except BlockingIOError:
            pass
        helper.activate_window, helper.minimize_window = wayland.activate, wayland.minimize
        conn = self.desktop(helper)
        self.show(helper.windows, 1000, GAME, outputs=(MONITOR,))
        self.show(helper.windows, 2, TERMINAL, active=True, outputs=(MONITOR,))
        helper.windows_changed()
        server = shell.Server(os.path.join(self.folder.name, 'run', 'shell.sock'), helper, wayland)
        self.addCleanup(server.close)
        helper.search()   # no BlockingIOError escapes
        request = shell.struct.pack('=III', 1000, (12 << 16) | 4, wayland.seat)
        self.assertEqual(bytes(wayland.outbuf), request)
        server.step(timeout=0)
        self.assertEqual(server.selector.get_key(ours).events, selectors.EVENT_READ | selectors.EVENT_WRITE)
        # The compositor reads again: the loop writes the queued request, whole and in order, and stops watching.
        theirs.setblocking(False)
        received = bytearray()
        for _ in range(100):
            try:
                while True:
                    received += theirs.recv(1 << 20)
            except BlockingIOError:
                pass
            server.step(timeout=0.05)
            if not wayland.outbuf:
                break
        try:
            while True:
                received += theirs.recv(1 << 20)
        except BlockingIOError:
            pass
        self.assertTrue(received.endswith(request), received[-16:])
        self.assertEqual(wayland.outbuf, bytearray())
        self.assertEqual(server.selector.get_key(ours).events, selectors.EVENT_READ)
        self.assertEqual(conn.events('shell_search'), [])


class ScreenHintTest(SearchBase):
    def open(self, helper, conn, request_id='o-1', **fields):
        return self.call(helper, conn, 'open_app', request_id, app_id='notepad', **fields)

    def test_valid_bad_from_a_view_and_from_1_1(self):
        helper = self.start()
        conn = self.desktop(helper)
        reply = self.open(helper, conn, screen='world')
        self.assertTrue(reply['ok'], reply)
        self.assertNotIn('screen', reply)
        self.assertEqual(helper.journal.entries['desktop', 'o-1']['screen'], 'world')
        plain = self.open(helper, conn, 'o-2')
        self.assertTrue(plain['ok'], plain)
        self.assertNotIn('screen', helper.journal.entries['desktop', 'o-2'])
        for number, screen in enumerate(('laptop', 'World', '', None, 5, ['world'], {'name': 'world'}), 3):
            with self.subTest(screen=screen):
                reply = self.open(helper, conn, f'o-{number}', screen=screen)
                self.assertEqual(reply['error'], 'malformed', reply)
                self.assertNotIn(('desktop', f'o-{number}'), helper.journal.entries)
        view = self.view(helper)
        self.assertEqual(self.open(helper, view, 'v-1', screen='world')['error'], 'malformed')
        self.assertTrue(self.open(helper, view, 'v-2')['ok'])
        older = self.desktop(helper, minor=1, offers=DESKTOP_OFFERS[:-1])
        self.assertEqual(self.open(helper, older, 'o-20', screen='world')['error'], 'malformed')
        self.assertTrue(self.open(helper, older, 'o-21')['ok'])

    def test_kept_through_a_duplicate_and_a_journal_reload(self):
        helper = self.start()
        conn = self.desktop(helper)
        first = self.open(helper, conn, screen='world')
        again = self.open(helper, conn, screen='world')
        self.assertEqual(again, first)
        self.assertEqual(self.popen.call_count, 1)
        # The duplicate of a resend without the hint is still the same launch, and the hint stays.
        self.assertEqual(self.open(helper, conn), first)
        self.assertEqual(helper.journal.entries['desktop', 'o-1']['screen'], 'world')
        restarted = self.start()
        self.assertEqual(restarted.journal.entries['desktop', 'o-1']['screen'], 'world')
        conn = self.desktop(restarted)
        self.assertEqual(self.open(restarted, conn, screen='world')['launch_id'], first['launch_id'])
        self.assertEqual(self.popen.call_count, 1)

    def test_kept_through_a_pending_check_and_its_duplicate(self):
        blocking, release = threading.Event(), threading.Event()
        self.addCleanup(release.set)

        def slow(path):
            # Only the launch check waits; the start-up's availability pass does not.
            if blocking.is_set():
                release.wait(5)
            return True

        helper = self.start(executable=slow)
        conn = self.desktop(helper)
        blocking.set()
        self.assertIsNone(self.open(helper, conn, screen='world'))
        self.assertIsNone(self.open(helper, conn, screen='world'))
        self.assertEqual(dict(helper.pending_checks())['desktop', 'o-1']['screen'], 'world')
        release.set()
        dict(helper.pending_checks())['desktop', 'o-1']['check'].done.wait(5)
        helper.tick()
        replies = [message for message in conn.sent if message.get('id') == 'o-1']
        self.assertEqual(len(replies), 2)
        self.assertTrue(all(reply['ok'] for reply in replies), replies)
        self.assertEqual(helper.journal.entries['desktop', 'o-1']['screen'], 'world')
        self.assertEqual(self.popen.call_count, 1)


# Package 366, step 2a: the native search's grants and Super's routes.
HOME_ASKS = ('views', 'search_view', 'view_alive', 'notices')
NATIVE_LINES = ('Super: asked the native search', 'Super: the native search has the keyboard',
                'Super: the native search did not answer within 1 s', 'Super: the native search closed')


class NativeBase(SearchBase):
    def setUp(self):
        super().setUp()
        # The module quiets the helper's log; these tests read what it says.
        logging = mock.patch.object(shell.LOG, 'disabled', False)
        logging.start()
        self.addCleanup(logging.stop)

    def view13(self, helper, name='home', capabilities=HOME_ASKS, minor=3, **fields):
        conn = Conn()
        helper.connected(conn)
        reply = self.send(helper, conn, dict(example('view-hello-request'), protocol=f'aresos-shell/1.{minor}',
                                             minor=minor, view=name, capabilities=list(capabilities), **fields))
        return conn, reply

    def home(self, helper, **options):
        conn, reply = self.view13(helper, **options)
        self.assertTrue(reply['ok'], reply)
        self.assertIn('search_view', reply['capabilities'])
        return conn

    def focus(self, helper, conn, focused, surface=None, request_id='f-1'):
        fields = {} if surface is None else {'surface': surface}
        return self.send(helper, conn, dict(protocol=f'aresos-shell/1.{conn.minor}', id=request_id, op='view_focus',
                                            focused=focused, **fields))

    def alive(self, helper, conn, request_id='a-1'):
        return self.send(helper, conn, dict(protocol=f'aresos-shell/1.{conn.minor}', id=request_id, op='view_alive'))

    def native(self, **options):
        """A ready world that holds the keyboard, its desktop, and the native home."""
        helper, desktop = self.ready(**options)
        return helper, desktop, self.home(helper)

    def press(self, helper):
        """One press of Super, past the coalescing of the last one."""
        self.now[0] += shell.SEARCH_COALESCE + 0.01
        with self.assertLogs(shell.LOG, 'DEBUG') as logs:
            helper.search()
        return [line.split(':', 2)[2] for line in logs.output]

    def tick(self, helper):
        with self.assertLogs(shell.LOG, 'DEBUG') as logs:
            shell.LOG.debug('tick')
            helper.tick()
        return [line.split(':', 2)[2] for line in logs.output[1:]]

    def world_search(self, desktop):
        return self.activations, self.minimized, len(desktop.events('shell_search'))


class NativeGrantTest(NativeBase):
    def test_search_view_only_to_home_with_view_alive_and_the_others_only_to_13_views_that_ask(self):
        cases = (
            ('home', 3, HOME_ASKS, {'search_view', 'view_alive', 'notices'}),
            ('home', 3, ('views', 'search_view', 'notices'), {'notices'}),
            ('home', 3, ('views', 'search_view', 'view_alive'), {'search_view', 'view_alive'}),
            ('home', 3, ('views', 'view_alive'), {'view_alive'}),
            ('home', 3, ('views',), set()),
            ('laptop-home', 3, HOME_ASKS, {'view_alive', 'notices'}),
            ('home-2', 3, HOME_ASKS, {'view_alive', 'notices'}),
            ('home', 2, HOME_ASKS, set()),
        )
        for tracked in (True, False):
            for name, minor, asks, granted in cases:
                with self.subTest(tracked=tracked, view=name, minor=minor, asks=asks):
                    helper = self.start(tracked=tracked)
                    conn, reply = self.view13(helper, name, asks, minor)
                    self.assertTrue(reply['ok'], reply)
                    self.assertEqual(set(reply['capabilities']) & {'search_view', 'view_alive', 'notices'}, granted)
                    self.assertEqual(conn.granted, frozenset(reply['capabilities']))

    def test_the_mod_gets_none_of_them_and_a_view_cannot_require_what_it_is_not_granted(self):
        for minor in (1, 2, 3):
            with self.subTest(minor=minor):
                helper = self.start()
                plain, extra = Conn(), Conn()
                replies = []
                for conn, more in ((plain, []), (extra, list(HOME_ASKS))):
                    helper.connected(conn)
                    replies.append(self.call(helper, conn, 'hello', major=1, minor=minor, instance=INSTANCE,
                                             nonce=NONCE, capabilities=DESKTOP_OFFERS + more))
                self.assertTrue(all(reply['ok'] for reply in replies), replies)
                self.assertEqual(replies[0]['capabilities'], replies[1]['capabilities'])
                self.assertTrue({'search_view', 'view_alive', 'notices'}.isdisjoint(replies[1]['capabilities']))
        helper = self.start()
        conn, reply = self.view13(helper, 'laptop-home', HOME_ASKS, requires=['views', 'search_view'])
        self.assertEqual((reply['error'], reply['missing']), ('incompatible_version', ['search_view']))
        self.assertTrue(conn.closing)

    def test_view_alive_answers_only_its_holder_and_is_invalid_state_for_every_other_client(self):
        helper = self.start()
        holder = self.home(helper)
        other13, _ = self.view13(helper, 'other', ('views',))
        laptop = self.view(helper)
        desktop = self.desktop(helper)
        self.assertEqual(self.alive(helper, holder), dict(protocol='aresos-shell/1.3', id='a-1', ok=True))
        self.assertEqual(holder.alive_at, self.clock())
        for conn in (other13, laptop, desktop):
            reply = self.alive(helper, conn)
            self.assertEqual(reply['error'], 'invalid_state', reply)
            self.assertFalse(conn.closing)
        stranger = Conn()
        helper.connected(stranger)
        self.assertEqual(self.alive(helper, stranger)['error'], 'hello_required')
        # A replaced holder is no longer the view: its beat is refused too.
        replaced = holder
        self.home(helper)
        self.assertEqual(self.alive(helper, replaced)['error'], 'invalid_state')

    def test_search_requested_reaches_only_the_holder(self):
        helper, desktop = self.ready()
        other, _ = self.view13(helper, 'other', HOME_ASKS)
        laptop = self.view(helper)
        homeless, _ = self.view13(helper, 'home', ('views', 'search_view'))
        # homeless holds no search_view: Super takes route 2.
        self.assertEqual(self.press(helper)[-1], 'Super: the search over the world')
        self.assertEqual(len(desktop.events('shell_search')), 1)
        holder = self.home(helper)
        self.assertTrue(homeless.closing)
        self.assertEqual(self.press(helper), ['Super: asked the native search'])
        for conn in (desktop, other, laptop, homeless):
            helper.emit_to(conn, 'search_requested')
            self.assertEqual(conn.events('search_requested'), [])
        self.assertEqual(holder.events('search_requested'), [dict(protocol='aresos-shell/1.3', id='e-2',
                                                                  event='search_requested')])


class ViewPingTest(NativeBase):
    def setUp(self):
        super().setUp()
        self.helper = self.start()
        self.helper.apply_session_state(shell.SessionState(1, None, False, 'off', style='picture'))
        self.reports = []
        self.helper.status = lambda **fields: self.reports.append(fields)

    def ping_reports(self):
        return [(r['ping'], r['alive']) for r in self.reports if r['event'] == 'view_alive']

    def answer(self, conn, number):
        return self.send(self.helper, conn, dict(protocol='aresos-shell/1.3', op='view_alive', id='reply',
                                                  ping=number))

    def test_without_a_style_the_old_wire_ignores_extra_beat_fields(self):
        helper = self.helper
        helper.apply_session_state(shell.SessionState(2, None, False, 'off'))
        home = self.home(helper)
        helper.ping_home(17)
        self.assertEqual((home.events('view_ping'), self.ping_reports()), ([], []))
        self.focus(helper, home, True, 'search')
        self.now[0] += 1
        self.assertTrue(self.answer(home, 'ignored extension')['ok'])
        self.assertEqual(home.alive_at, self.now[0])

    def test_absence_or_missing_search_grant_refuses_immediately(self):
        self.helper.ping_home(1)
        home, _ = self.view13(self.helper, capabilities=('views', 'view_alive'))
        other, _ = self.view13(self.helper, name='other')
        self.helper.ping_home(2)
        self.assertEqual(self.ping_reports(), [(1, False), (2, False)])
        for conn in (home, other):
            self.assertEqual(conn.events('view_ping'), [])
            self.assertEqual(self.answer(conn, 2)['error'], 'invalid_state')

    def test_unfocused_home_answers_only_the_question_from_its_own_connection(self):
        helper = self.helper
        home = self.home(helper)
        helper.ping_home(16)
        new = self.home(helper)
        self.answer(new, 16)
        self.tick(helper)
        self.assertEqual(self.ping_reports(), [(16, False)])
        helper.ping_home(17)
        examples = pathlib.Path(__file__).resolve().parents[2] / 'mod/src/test/resources/shell-1.3'
        self.assertEqual(new.events('view_ping'), [json.loads((examples / 'view-ping-event.json').read_text())])
        self.assertFalse(new.focused)
        for wrong in (True, 16, 17.0, '17'):
            self.answer(new, wrong)
        self.answer(home, 17)
        self.assertEqual(self.ping_reports(), [(16, False)])
        reply = json.loads((examples / 'view-alive-ping-request.json').read_text())
        self.assertTrue(self.send(helper, new, reply)['ok'])
        self.answer(new, 17)
        self.assertEqual(self.ping_reports(), [(16, False), (17, True)])
        self.assertIsNone(new.alive_at)

    def test_a_hung_home_or_a_late_answer_only_refuses_the_switch(self):
        helper = self.helper
        home = self.home(helper)
        for number in (1, 2):
            helper.ping_home(number)
            self.now[0] += 1.01
            if number == 1:
                self.answer(home, number)  # arrived before the tick that would expire it
            self.tick(helper)
            self.assertFalse(home.closing)
            self.assertFalse(home.silent)
        self.assertEqual(self.ping_reports(), [(1, False), (2, False)])
        self.assertEqual(helper.home_silent, 0)
        self.assertIsNone(helper.native_request)

    def test_focus_and_beats_cannot_answer_and_numbered_replies_cannot_mask_silence(self):
        helper = self.helper
        home = self.home(helper)
        helper.ping_home(3)
        self.focus(helper, home, True, 'search')
        self.alive(helper, home)
        self.assertEqual(self.ping_reports(), [])
        beat = home.alive_at
        self.now[0] += .9
        self.answer(home, 3)
        self.assertEqual(self.ping_reports(), [(3, True)])
        self.assertEqual(home.alive_at, beat)
        self.now[0] = beat + 3.01
        self.tick(helper)
        self.assertEqual(helper.home_silent, 1)
        # The supervisor can have had no watched home to end. This connection can recover.
        self.focus(helper, home, False, 'search')
        helper.ping_home(4)
        self.answer(home, 4)
        self.assertEqual(self.ping_reports(), [(3, True), (4, True)])
        self.assertEqual(helper.home_silent, 1)


class NativeRouteTest(NativeBase):
    def test_route_1_asks_the_native_search_and_touches_nothing(self):
        helper, desktop, home = self.native()
        focus = len(desktop.events('shell_focus'))
        self.assertEqual(self.press(helper), ['Super: asked the native search'])
        self.assertEqual(len(home.events('search_requested')), 1)
        self.assertEqual(self.world_search(desktop), ([], [], 0))
        self.assertEqual(len(desktop.events('shell_focus')), focus)
        self.assertIsNone(helper.search_handoff)
        self.assertEqual(helper.native_request.deadline, self.clock() + shell.NATIVE_SEARCH_WAIT)

    def test_an_answer_in_time_ends_the_request(self):
        helper, desktop, home = self.native()
        self.press(helper)
        self.now[0] += 0.9
        with self.assertLogs(shell.LOG, 'INFO') as logs:
            self.assertTrue(self.focus(helper, home, True, 'search')['ok'])
        self.assertEqual(logs.output, ['INFO:aresos-shell:Super: the native search has the keyboard'])
        self.assertIsNone(helper.native_request)
        self.now[0] += 5
        self.alive(helper, home)  # The open search beats meanwhile (step 2b), so only the routes speak here.
        self.assertEqual(self.tick(helper), [])
        self.assertEqual(self.world_search(desktop), ([], [], 0))

    def test_an_answer_read_in_the_round_of_the_deadline_still_counts(self):
        helper, desktop, home = self.native()
        self.press(helper)
        # The helper stalled past the deadline with the answer queued: Server.step reads before it ticks.
        self.now[0] += 2
        self.focus(helper, home, True, 'search')
        self.assertEqual(self.tick(helper), [])
        self.assertEqual(self.world_search(desktop), ([], [], 0))

    def test_no_answer_within_a_second_goes_on_to_route_2(self):
        helper, desktop, home = self.native()
        self.press(helper)
        deadline = helper.native_request.deadline
        self.now[0] = deadline - 0.01
        self.assertEqual(self.tick(helper), [])
        self.now[0] = deadline
        self.assertEqual(self.tick(helper), ['Super: the native search did not answer within 1 s',
                                             'Super: the search over the world'])
        self.assertEqual(self.world_search(desktop), ([1], [], 1))
        self.assertIsNone(helper.native_request)
        self.now[0] += 5
        self.assertEqual(self.tick(helper), [])
        self.assertEqual(self.world_search(desktop), ([1], [], 1))

    def test_no_answer_goes_on_to_route_3_when_the_world_cannot_take_it(self):
        cases = (('view', "the world's search is unavailable in this session state"),
                 ('world', 'its world is not ready'))
        for search, why in cases:
            with self.subTest(search=search):
                self.activations.clear()
                helper = self.start()
                desktop = self.desktop(helper, ready=search != 'world')
                self.world(helper)
                helper.apply_session_state(shell.SessionState(1, NONCE, False, 'awake', search))
                home = self.home(helper)
                self.assertEqual(self.press(helper), ['Super: asked the native search'])
                self.now[0] += shell.NATIVE_SEARCH_WAIT
                self.assertEqual(self.tick(helper), ['Super: the native search did not answer within 1 s',
                                                     f'Super ignored: {why}'])
                self.assertEqual(self.world_search(desktop), ([], [], 0))
                self.assertEqual(len(home.events('search_requested')), 1)

    def test_route_1_in_every_state_but_stopping_and_with_no_desktop_or_window_tracking(self):
        for tracked in (True, False):
            for search in ('view', 'world'):
                with self.subTest(tracked=tracked, search=search):
                    helper = self.start(tracked=tracked)
                    helper.apply_session_state(shell.SessionState(1, None, False, 'starting', search))
                    home = self.home(helper)
                    self.assertEqual(self.press(helper), ['Super: asked the native search'])
                    self.assertEqual(len(home.events('search_requested')), 1)

    def test_stopping_asks_nothing_and_a_request_that_waits_into_a_stop_ends_with_nothing(self):
        helper, desktop, home = self.native()
        helper.apply_session_state(shell.SessionState(1, NONCE, False, 'awake', 'none'))
        self.assertEqual(self.press(helper), ['Super ignored: AresOS is stopping'])
        self.assertEqual(home.events('search_requested'), [])
        helper.apply_session_state(shell.SessionState(2, NONCE, False, 'awake', 'world'))
        self.press(helper)
        helper.apply_session_state(shell.SessionState(3, NONCE, False, 'awake', 'none'))
        self.now[0] += shell.NATIVE_SEARCH_WAIT
        self.assertEqual(self.tick(helper), ['Super: the native search did not answer within 1 s',
                                             'Super ignored: AresOS is stopping'])
        self.assertEqual(self.world_search(desktop), ([], [], 0))

    def test_a_view_that_leaves_or_is_replaced_goes_on_to_route_2_at_once(self):
        for how in ('disconnected', 'replaced', 'closing'):
            with self.subTest(how=how):
                self.activations.clear()
                helper, desktop, home = self.native()
                self.press(helper)
                if how == 'disconnected':
                    helper.disconnected(home)
                elif how == 'replaced':
                    self.home(helper)
                else:
                    home.closing = True
                self.assertEqual(self.tick(helper), ['Super: the native search did not answer within 1 s',
                                                     'Super: the search over the world'])
                self.assertEqual(self.world_search(desktop), ([1], [], 1))

    def test_super_while_a_request_waits_does_nothing_more(self):
        helper, desktop, home = self.native()
        self.press(helper)
        deadline = helper.native_request.deadline
        self.assertEqual(self.press(helper),
                         ['Super: the native search was asked already and has not answered yet'])
        self.assertEqual(len(home.events('search_requested')), 1)
        self.assertEqual(helper.native_request.deadline, deadline)
        self.now[0] = deadline
        self.assertEqual(len(self.tick(helper)), 2)
        self.assertEqual(self.world_search(desktop), ([1], [], 1))

    def test_super_after_the_view_left_runs_route_2_once(self):
        helper, desktop, home = self.native()
        self.press(helper)
        helper.disconnected(home)
        self.assertEqual(self.press(helper), ['Super: the native search was asked already and has not answered yet',
                                              'Super: the native search did not answer within 1 s',
                                              'Super: the search over the world'])
        self.assertEqual(self.tick(helper), [])
        self.assertEqual(self.world_search(desktop), ([1], [], 1))

    def test_a_late_answer_counts(self):
        helper, desktop, home = self.native()
        self.press(helper)
        self.now[0] += shell.NATIVE_SEARCH_WAIT
        self.tick(helper)
        self.assertEqual(self.world_search(desktop), ([1], [], 1))
        with self.assertLogs(shell.LOG, 'INFO') as logs:
            self.focus(helper, home, True, 'search')
        self.assertEqual(logs.output, ['INFO:aresos-shell:Super: the native search has the keyboard'])
        self.assertTrue(home.focused)
        # The view holds the keyboard now: the next Super asks it again, to close.
        self.assertEqual(self.press(helper), ['Super: asked the native search again, which has the keyboard'])
        self.assertEqual(len(home.events('search_requested')), 2)
        self.assertIsNone(helper.native_request)

    def test_a_second_super_while_the_search_holds_the_keyboard_asks_again_with_no_deadline(self):
        helper, desktop, home = self.native()
        self.press(helper)
        self.focus(helper, home, True, 'search')
        self.assertEqual(self.press(helper), ['Super: asked the native search again, which has the keyboard'])
        self.assertEqual(len(home.events('search_requested')), 2)
        self.assertIsNone(helper.native_request)
        self.now[0] += 10
        self.alive(helper, home)  # The open search beats meanwhile (step 2b), so only the routes speak here.
        self.assertEqual(self.tick(helper), [])
        self.assertEqual(self.world_search(desktop), ([], [], 0))
        # Closed: the next Super opens it again, with a deadline.
        with self.assertLogs(shell.LOG, 'INFO') as logs:
            self.focus(helper, home, False, 'search')
        self.assertEqual(logs.output, ['INFO:aresos-shell:Super: the native search closed'])
        self.assertEqual(self.press(helper), ['Super: asked the native search'])
        self.assertIsNotNone(helper.native_request)

    def test_icons_or_a_plain_focus_are_not_an_open_search(self):
        for surface in ('icons', None):
            with self.subTest(surface=surface):
                helper, desktop, home = self.native()
                with self.assertNoLogs(shell.LOG, 'INFO'):
                    self.focus(helper, home, True, surface)
                self.assertTrue(home.focused)
                self.assertEqual(self.press(helper), ['Super: asked the native search'])
                self.assertIsNotNone(helper.native_request)
                # Neither ends the request.
                self.focus(helper, home, True, surface, 'f-2')
                self.assertIsNotNone(helper.native_request)

    def test_signals_are_still_coalesced(self):
        helper, desktop, home = self.native()
        helper.search()
        self.now[0] += shell.SEARCH_COALESCE - 0.01
        helper.search()
        self.assertEqual(len(home.events('search_requested')), 1)


class ViewFocusSurfaceTest(NativeBase):
    def test_view_focus_with_and_without_surface(self):
        helper = self.start()
        holder = self.home(helper)
        other, _ = self.view13(helper, 'other', ('views',))
        laptop = self.view(helper)
        accepted = ((holder, None), (holder, 'search'), (holder, 'icons'), (other, None), (other, 'icons'))
        for conn, surface in accepted:
            for focused in (True, False):
                with self.subTest(view=conn.client, surface=surface, focused=focused):
                    reply = self.focus(helper, conn, focused, surface)
                    self.assertEqual(reply, dict(protocol='aresos-shell/1.3', id='f-1', ok=True))
                    self.assertEqual((conn.focused, conn.focus_surface), (focused, surface))
        # Sent as given: None is an explicit null here.
        refused = ((holder, 'Search'), (holder, ''), (holder, None), (holder, 5), (holder, ['search']),
                   (other, 'search'))
        for conn, surface in refused:
            with self.subTest(view=conn.client, surface=surface):
                self.focus(helper, conn, True, 'icons' if conn is holder else None)
                reply = self.send(helper, conn, dict(protocol='aresos-shell/1.3', id='f-2', op='view_focus',
                                                     focused=False, surface=surface))
                self.assertEqual(reply['error'], 'malformed', reply)
                self.assertFalse(conn.closing)
                self.assertEqual((conn.focused, conn.focus_surface), (True, 'icons' if conn is holder else None))
        # A 1.2 view's request is exactly today's: its surface is not read, whatever it says.
        for surface in ('search', 'icons', 'anything', 5):
            with self.subTest(view='1.2', surface=surface):
                reply = self.send(helper, laptop, dict(protocol='aresos-shell/1.2', id='f-3', op='view_focus',
                                                       focused=True, surface=surface))
                self.assertEqual(reply, dict(protocol='aresos-shell/1.2', id='f-3', ok=True))
                self.assertEqual((laptop.focused, laptop.focus_surface), (True, None))

    def test_view_focus_activates_nothing_and_starts_no_return(self):
        helper, desktop, home = self.native()
        self.show(helper.windows, 2, NOTEPAD, active=True, outputs=(MONITOR,))
        helper.windows.state(1, False)
        helper.windows.done(1)
        helper.windows_changed()
        before = (list(desktop.sent), helper.shell, helper.returning_until, helper.handoff)
        self.activations.clear()
        self.press(helper)
        self.focus(helper, home, True, 'search')
        with self.assertLogs(shell.LOG, 'INFO') as logs:
            self.focus(helper, home, False, 'search', 'f-2')
        self.assertEqual(logs.output, ['INFO:aresos-shell:Super: the native search closed'])
        helper.tick()
        self.assertEqual((desktop.sent, helper.shell, helper.returning_until, helper.handoff), before)
        self.assertEqual((self.activations, self.minimized), ([], []))

    def test_closed_is_logged_only_for_a_search_that_held_the_keyboard(self):
        helper = self.start()
        home = self.home(helper)
        with self.assertNoLogs(shell.LOG, 'INFO'):
            self.focus(helper, home, False, 'search')
            self.focus(helper, home, True, 'icons')
            self.focus(helper, home, False, 'icons')
        self.focus(helper, home, True, 'search')
        # The keyboard moved from the search to the icons: the search closed.
        with self.assertLogs(shell.LOG, 'INFO') as logs:
            self.focus(helper, home, True, 'icons')
        self.assertEqual(logs.output, ['INFO:aresos-shell:Super: the native search closed'])


class RouteGuardTest(NativeBase):
    def test_an_error_in_super_logs_one_line_and_the_helper_keeps_serving(self):
        helper, desktop, home = self.native()
        search = shell.SearchSignal()
        server = shell.Server(os.path.join(self.folder.name, 'run', 'shell.sock'), helper, search=search)
        self.addCleanup(server.close)
        search.record(signal.SIGUSR1, None)
        with mock.patch.object(helper, 'search_view', side_effect=RuntimeError('boom')), \
                self.assertLogs(shell.LOG, 'ERROR') as logs:
            server.step(timeout=0)
        self.assertEqual(len(logs.output), 1)
        self.assertIn("unexpected error in Super's route; the helper keeps serving (RuntimeError at aresos-shell:",
                      logs.output[0])
        self.assertNotIn('boom', logs.output[0])
        self.assertFalse(server.stopping)
        # Still serving: the connections stay, the next press works.
        self.assertFalse(home.closing or desktop.closing)
        self.assertEqual(self.alive(helper, home)['ok'], True)
        search.record(signal.SIGUSR1, None)
        self.now[0] += 1
        server.step(timeout=0)
        self.assertEqual(len(home.events('search_requested')), 1)

    def test_an_error_in_the_fallback_logs_one_line_and_the_tick_goes_on(self):
        helper, desktop, home = self.native()
        self.press(helper)
        self.now[0] += shell.NATIVE_SEARCH_WAIT
        with mock.patch.object(helper, 'search_world', side_effect=KeyError('x')), \
                mock.patch.object(helper, 'report_windows', wraps=helper.report_windows) as later, \
                self.assertLogs(shell.LOG, 'WARNING') as logs:
            helper.tick()
        self.assertEqual(len([line for line in logs.output if line.startswith('ERROR')]), 1)
        self.assertTrue(later.called, 'the rest of the tick ran')
        self.assertIsNone(helper.native_request)

    def test_a_lost_compositor_still_ends_the_helper_as_from_a_request(self):
        helper, desktop, home = self.native()
        helper.disconnected(home)
        with mock.patch.object(helper, 'activate_window', side_effect=shell.WaylandError('gone')):
            with self.assertRaises(shell.WaylandError):
                self.press(helper)


class NativeScreenHintTest(NativeBase):
    def test_world_is_recorded_from_the_search_view_holder_only(self):
        helper = self.start()
        home = self.home(helper)
        reply = self.call(helper, home, 'open_app', 'n-1', app_id='notepad', screen='world')
        self.assertTrue(reply['ok'], reply)
        self.assertNotIn('screen', reply)
        self.assertEqual(helper.journal.entries['view:home', 'n-1']['screen'], 'world')
        self.assertEqual(self.call(helper, home, 'open_app', 'n-2', app_id='notepad', screen='laptop')['error'],
                         'malformed')
        plain = self.call(helper, home, 'open_app', 'n-3', app_id='notepad')
        self.assertTrue(plain['ok'], plain)
        self.assertNotIn('screen', helper.journal.entries['view:home', 'n-3'])
        for name, asks in (('other', HOME_ASKS), ('home', ('views', 'search_view'))):
            with self.subTest(view=name, asks=asks):
                conn, _ = self.view13(helper, name, asks)
                self.assertEqual(self.call(helper, conn, 'open_app', 'n-4', app_id='notepad', screen='world')['error'],
                                 'malformed')



# Package 366, step 2b: the native search's keyboard beat and the supervisor's notices.
NOTICE = 'The search stopped responding, so it was restarted.'


def silent_line(count):
    return f'the native search held the keyboard with no beat for 3 s; the supervisor is told ({count})'


def state(seq, search='world'):
    return json.dumps(dict(op='state', seq=seq, launch=dict(nonce=NONCE, keep_foreground=False), world='awake',
                           search=search)).encode()


class StatusServerBase(NativeBase):
    def server(self, initial_seq=1):
        """A real Server on a real status socket pair; the views are in-process connections."""
        helper = self.start()
        parent, child = socket.socketpair(socket.AF_UNIX, socket.SOCK_SEQPACKET)
        for sock in (parent, child):
            self.addCleanup(sock.close)
            sock.setblocking(False)
        helper.status = shell.StatusPipe(child.fileno())
        server = shell.Server(os.path.join(self.folder.name, f'run-{child.fileno()}', 'shell.sock'), helper,
                              status_fd=child.fileno(), managed=True, initial_seq=initial_seq)
        self.addCleanup(server.close)
        return server, parent

    @staticmethod
    def reports(parent, event='ack'):
        found = []
        while select.select([parent], [], [], 0)[0]:
            report = json.loads(parent.recv(8192))
            if report['event'] == event:
                found.append(report)
        return found

    def round(self, server):
        """One Server.step: what it logged."""
        with self.assertLogs(shell.LOG, 'DEBUG') as logs:
            shell.LOG.debug('round')
            server.step(0)
        return [line.split(':', 2)[2] for line in logs.output[1:]]

    def searching(self, helper, **options):
        """The native home, its search holding the keyboard."""
        home = self.home(helper, **options)
        self.assertTrue(self.focus(helper, home, True, 'search')['ok'])
        return home


class BeatTest(StatusServerBase):
    def test_more_than_3_s_without_a_beat_is_silent_once_per_connection(self):
        helper = self.start()
        home = self.searching(helper)
        self.now[0] += shell.VIEW_SILENT
        self.assertEqual(self.tick(helper), [])
        self.now[0] += 0.01
        self.assertEqual(self.tick(helper), [silent_line(1)])
        self.assertEqual(helper.home_silent, 1)
        # Once per connection: neither waiting longer nor a late beat and a new silence count it again.
        for _ in range(3):
            self.now[0] += 10
            self.assertEqual(self.tick(helper), [])
        self.alive(helper, home)
        self.now[0] += 10
        self.assertEqual(self.tick(helper), [])
        self.assertEqual(helper.home_silent, 1)
        # The next home's connection is judged on its own.
        again = self.searching(helper)
        self.assertTrue(home.closing)
        self.now[0] += 3.01
        self.assertEqual(self.tick(helper), [silent_line(2)])
        self.assertEqual(helper.home_silent, 2)

    def test_a_beat_every_second_keeps_it_quiet_and_view_focus_true_for_search_counts_as_one(self):
        helper = self.start()
        home = self.searching(helper)
        for _ in range(20):
            self.now[0] += 1
            self.assertTrue(self.alive(helper, home)['ok'])
            self.assertEqual(self.tick(helper), [])
        for _ in range(5):
            self.now[0] += 2.9
            self.focus(helper, home, True, 'search')
            self.assertEqual(self.tick(helper), [])
        self.assertEqual(helper.home_silent, 0)

    def test_a_helper_stalled_for_5_s_with_beats_queued_does_not_judge_the_view(self):
        helper = self.start()
        home = self.searching(helper)
        # The helper stops for 5 s while the view goes on beating: Server.step reads the queued beats, then ticks.
        self.now[0] += 5
        for _ in range(5):
            self.alive(helper, home)
        self.assertEqual(self.tick(helper), [])
        self.assertEqual(helper.home_silent, 0)

    def test_a_stall_after_the_rounds_reads_never_counts_against_the_view(self):
        for beat in (True, False):
            with self.subTest(beat_in_the_next_round=beat):
                server, parent = self.server()
                helper = server.helper
                home = self.searching(helper)
                self.now[0] += 2.9
                refresh = helper.refresh_catalogue

                def stall():
                    # The helper stops after this round's reads, before it judges the beat.
                    self.now[0] += 5
                    return refresh()

                with mock.patch.object(helper, 'refresh_catalogue', side_effect=stall):
                    server.step(0)
                self.assertEqual(helper.home_silent, 0)
                # The next round reads what came meanwhile before it judges.
                if beat:
                    self.alive(helper, home)
                self.assertEqual(self.round(server), [] if beat else [silent_line(1)])
                self.assertEqual(helper.home_silent, int(not beat))
                self.assertEqual(self.reports(parent), [] if beat else [dict(event='ack', seq=1, home_silent=1)])

    def test_only_the_home_holding_view_alive_with_its_search_open_is_ever_judged(self):
        helper = self.start()
        laptop = self.view(helper)
        self.assertTrue(self.focus(helper, laptop, True)['ok'])
        other, _ = self.view13(helper, 'other', HOME_ASKS)
        self.assertTrue(self.focus(helper, other, True, 'icons')['ok'])
        self.alive(helper, other)
        homeless, _ = self.view13(helper, 'home', ('views', 'search_view'))
        self.assertTrue(self.focus(helper, homeless, True)['ok'])
        for _ in range(10):
            self.now[0] += 60
            self.assertEqual(self.tick(helper), [])
        home = self.home(helper)
        # Icons that hold the keyboard, or a focus that names no surface, are no open search, beat or not.
        self.alive(helper, home)
        for surface in (None, 'icons'):
            with self.subTest(surface=surface):
                self.assertTrue(self.focus(helper, home, True, surface)['ok'])
                self.now[0] += 60
                self.assertEqual(self.tick(helper), [])
        # A search that closed is never judged, also when it closed by naming the search.
        self.focus(helper, home, True, 'search')
        self.focus(helper, home, False, 'search')
        for _ in range(10):
            self.now[0] += 60
            self.assertEqual(self.tick(helper), [])
        self.focus(helper, home, True, 'search')
        self.focus(helper, home, False)
        self.now[0] += 60
        self.assertEqual(self.tick(helper), [])
        self.assertEqual(helper.home_silent, 0)

    def test_silent_sends_an_extra_ack_at_once_and_every_later_ack_carries_the_count(self):
        server, parent = self.server()
        helper = server.helper
        parent.send(state(1))
        server.step(0)
        self.assertEqual(self.reports(parent), [dict(event='ack', seq=1)])
        home = self.searching(helper)
        self.now[0] += 3.01
        with self.assertLogs(shell.LOG, 'WARNING') as logs:
            server.step(0)
        self.assertEqual(logs.output, ['WARNING:aresos-shell:' + silent_line(1)])
        self.assertEqual(self.reports(parent), [dict(event='ack', seq=1, home_silent=1)])
        server.step(0)
        self.assertEqual(self.reports(parent), [])
        for seq in (1, 2):
            parent.send(state(seq))
            server.step(0)
            self.assertEqual(self.reports(parent), [dict(event='ack', seq=seq, home_silent=1)])
        replaced = self.searching(helper)
        self.assertTrue(home.closing)
        self.now[0] += 3.01
        self.assertEqual(self.round(server), [silent_line(2)])
        self.assertEqual(self.reports(parent), [dict(event='ack', seq=2, home_silent=2)])
        self.assertFalse(replaced.closing)

    def test_a_helper_with_no_state_yet_sends_the_count_with_its_first_ack(self):
        server, parent = self.server(initial_seq=0)
        helper = server.helper
        self.searching(helper)
        self.now[0] += 3.01
        self.assertEqual(self.round(server), [silent_line(1)])
        self.assertEqual(helper.home_silent, 1)
        self.assertEqual(self.reports(parent), [])
        parent.send(state(1))
        server.step(0)
        self.assertEqual(self.reports(parent), [dict(event='ack', seq=1, home_silent=1)])


class MissedSearchTest(StatusServerBase):
    def switched(self, seq, *, world='off', search='view', style='picture'):
        packet = dict(op='state', seq=seq, launch=None, world=world, search=search)
        if style is not None:
            packet['style'] = style
        return json.dumps(packet).encode()

    def test_a_late_search_answer_clears_the_queued_miss(self):
        for closing in (False, True):
            with self.subTest(closing=closing):
                server, parent = self.server()
                helper = server.helper
                packet = self.switched(1)
                helper.apply_session_state(shell.parse_status(packet))
                home = self.searching(helper) if closing else self.home(helper)
                self.press(helper)
                self.now[0] += shell.NATIVE_SEARCH_WAIT + 0.01
                helper.tick()  # The search deadline has run, but its extra ack has not been sent yet.
                self.assertTrue(self.focus(helper, home, not closing, 'search', request_id='late')['ok'])
                parent.send(packet)
                server.step(0)
                self.assertEqual(self.reports(parent), [dict(event='ack', seq=1)])

    def test_super_without_a_home_reports_only_when_switched_and_the_world_is_off(self):
        for world, mode, style, reported in (('off', 'view', 'picture', True), ('off', 'view', None, False),
                                             ('awake', 'world', 'minecraft', False),
                                             ('starting', 'view', 'minecraft', False),
                                             ('off', 'none', 'minecraft', False)):
            with self.subTest(world=world, mode=mode, style=style):
                server, parent = self.server(initial_seq=0)
                packet = self.switched(1, world=world, search=mode, style=style)
                parent.send(packet)
                server.step(0)
                self.assertEqual(self.reports(parent), [dict(event='ack', seq=1)])
                self.press(server.helper)
                server.step(0)
                initial = dict(event='ack', seq=1, home_search_missed=1)
                self.assertEqual(self.reports(parent), [initial] if reported else [])
                server.step(0)
                self.assertEqual(self.reports(parent), [])
                parent.send(packet)
                server.step(0)
                self.assertEqual(self.reports(parent), [initial if reported else dict(event='ack', seq=1)])
                parent.send(self.switched(2, world='starting'))
                server.step(0)
                self.assertEqual(self.reports(parent), [dict(event='ack', seq=2)])
                parent.send(self.switched(3))
                server.step(0)
                self.assertEqual(self.reports(parent), [dict(event='ack', seq=3)])

    def test_unanswered_super_reports_after_deadline_with_or_without_the_keyboard(self):
        for focused in (False, True):
            with self.subTest(focused=focused):
                server, parent = self.server(initial_seq=0)
                parent.send(self.switched(1))
                server.step(0)
                self.reports(parent)
                helper = server.helper
                home = self.searching(helper) if focused else self.home(helper)
                self.press(helper)
                server.step(0)
                self.assertEqual(self.reports(parent), [])
                self.assertEqual(len(home.events('search_requested')), 1)
                self.now[0] += shell.NATIVE_SEARCH_WAIT + 0.01
                with self.assertLogs(shell.LOG, 'WARNING'):
                    server.step(0)
                self.assertEqual(self.reports(parent), [dict(event='ack', seq=1, home_search_missed=1)])

    def test_an_answer_from_an_older_home_can_still_open_and_close_search(self):
        server, parent = self.server(initial_seq=0)
        parent.send(self.switched(1))
        server.step(0)
        helper = server.helper
        self.reports(parent)
        home = self.home(helper)
        self.press(helper)
        self.focus(helper, home, True, 'search')
        self.press(helper)
        self.focus(helper, home, False, 'search', request_id='f-2')
        self.now[0] += shell.NATIVE_SEARCH_WAIT + 0.01
        server.step(0)
        self.assertEqual(self.reports(parent), [])
        self.assertEqual(len(home.events('search_requested')), 2)


class NoticeTest(StatusServerBase):
    @staticmethod
    def texts(conn):
        return [event['text'] for event in conn.events('notice')]

    def test_a_notice_goes_at_once_only_to_views_holding_notices(self):
        helper = self.start()
        home = self.home(helper)
        other, _ = self.view13(helper, 'other', ('views', 'notices'))
        plain, _ = self.view13(helper, 'plain', ('views', 'view_alive'))
        laptop = self.view(helper)
        desktop = self.desktop(helper, offers=DESKTOP_OFFERS + ['notices', 'notice'])
        with self.assertLogs(shell.LOG, 'INFO') as logs:
            helper.notice(NOTICE)
        self.assertEqual(logs.output, ['INFO:aresos-shell:a notice from the supervisor went to 2 view(s)'])
        for conn in (home, other):
            self.assertEqual(conn.events('notice')[-1], dict(protocol='aresos-shell/1.3', id=f'e-{conn.event_number}',
                                                             event='notice', text=NOTICE))
            self.assertEqual(self.texts(conn), [NOTICE])
        for conn in (plain, laptop, desktop):
            helper.emit_to(conn, 'notice', text=NOTICE)
            self.assertEqual(conn.events('notice'), [])

    def test_the_newest_notice_waits_90_s_for_connections_that_gain_notices_after_it_once_each(self):
        helper = self.start()
        before = self.home(helper)
        helper.notice('An older line.')
        self.now[0] += 1
        helper.notice(NOTICE)
        at = self.clock()
        self.assertEqual(self.texts(before), ['An older line.', NOTICE])
        later = self.home(helper)
        self.assertTrue(before.closing)
        self.assertEqual(self.texts(later), [NOTICE])
        plain, _ = self.view13(helper, 'plain', ('views',))
        laptop = self.view(helper)
        self.assertEqual((self.texts(plain), self.texts(laptop)), ([], []))
        self.now[0] = at + shell.NOTICE_HOLD
        last, _ = self.view13(helper, 'other', ('views', 'notices'))
        self.assertEqual(self.texts(last), [NOTICE])
        self.now[0] += 0.01
        gone, _ = self.view13(helper, 'other', ('views', 'notices'))
        self.assertEqual(self.texts(gone), [])
        self.assertIsNone(helper.held_notice)
        # Each connection had it once.
        self.assertEqual((self.texts(later), self.texts(last)), ([NOTICE], [NOTICE]))

    def test_notices_in_the_drain_are_taken_in_order_and_never_for_a_state_or_windows(self):
        server, parent = self.server()
        helper = server.helper
        home = self.home(helper)
        request = 'd' * 32
        with self.assertLogs(shell.LOG, 'INFO') as logs:
            for packet in (state(1), json.dumps(dict(op='notice', text='First.')).encode(),
                           json.dumps(dict(op='notice', text='')).encode(), f'windows {request}'.encode(),
                           json.dumps(dict(op='notice', text=NOTICE, seq=9)).encode(), state(2, 'view')):
                parent.send(packet)
            server.step(0)
        self.assertEqual(self.texts(home), ['First.', NOTICE])
        self.assertIn('WARNING:aresos-shell:malformed status packet (invalid notice text)', logs.output)
        self.assertEqual(helper.held_notice, (NOTICE, self.clock()))
        self.assertEqual((server.seq, helper.supervisor_search), (2, 'view'))
        reports = []
        while select.select([parent], [], [], 0)[0]:
            reports.append(json.loads(parent.recv(8192)))
        self.assertEqual([report for report in reports if report['event'] == 'ack'], [dict(event='ack', seq=2)])
        self.assertEqual([report.get('request') for report in reports if report['event'] == 'windows'], [request])
        self.assertFalse(any('First.' in line or NOTICE in line for line in logs.output))

    def test_off_transition_notice_is_never_replayed_to_a_reconnected_view(self):
        server, parent = self.server()
        helper = server.helper
        home = self.home(helper)
        parent.send(json.dumps(dict(op='notice', text=NOTICE, live_only=True)).encode())
        server.step(0)
        self.assertEqual(self.texts(home), [NOTICE])
        self.assertEqual(self.texts(self.home(helper)), [])
        self.assertEqual(self.texts(self.home(helper)), [])


if __name__ == '__main__':
    unittest.main()
