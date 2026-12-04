"""Package 25, the guardian: the helper's `windows` report for the supervisor, and the black screen as the helper
sees it (brief 3.4, the lead's fix 4). Everything runs in this process: synthetic windows, and a list or a pipe of
this test's own in place of the supervisor's status pipe. Nothing here talks to a compositor.
"""
import importlib.machinery
import json
import os
import pathlib
import secrets
import select
import socket
import struct
import sys
import time
import types
import unittest
from unittest import mock
import xml.etree.ElementTree as ET

from test_aresos_shell import shell, Base, REGISTRY, INSTANCE, NONCE

ROOT = pathlib.Path(__file__).resolve().parents[2]
CONFIG = ROOT / 'os/config'
DESKTOP, BLACK, MAIL, OTHER = 1, 2, 3, 4


def load(name, path):
    loader = importlib.machinery.SourceFileLoader(name, str(path))
    module = types.ModuleType(loader.name)
    sys.modules[loader.name] = module
    loader.exec_module(module)
    return module


class WindowsBase(Base):
    def setUp(self):
        super().setUp()
        self.lines = []
        self.takes = True
        self.minimized = []

    def status(self, **fields):
        """The status pipe: a list of what was written. While `takes` is false the pipe is full: the line is lost."""
        if not self.takes:
            return False
        self.lines.append(json.loads(json.dumps(fields)))
        return True

    def start(self, tracked=True, before=None):
        self.windows = shell.Windows(clock=self.clock) if tracked else None
        if before is not None:
            before()
        self.helper_ = shell.Helper(str(REGISTRY), INSTANCE, NONCE, self.journal, launcher=self.launcher(),
                                    windows=self.windows, activate=self.activate if tracked else None,
                                    minimize=self.minimized.append if tracked else None, clock=self.clock,
                                    executable=lambda path: True, status=self.status)
        self.addCleanup(self.helper_.watcher.stop)
        return self.helper_

    def window(self, handle, app_id, activated=False, changed=True, **state):
        self.windows.new(handle)
        self.windows.app_id(handle, app_id)
        self.windows.state(handle, activated, **state)
        self.windows.done(handle)
        if changed:
            self.helper_.windows_changed()

    def reports(self):
        return [(line['count'], line['names']) for line in self.lines if line['event'] == 'windows']


class WindowsReportTest(WindowsBase):
    def test_requested_reports_wait_for_compositor_events_and_repeat_an_unchanged_count(self):
        helper = self.start()
        parent, child = socket.socketpair(socket.AF_UNIX, socket.SOCK_SEQPACKET)
        display, compositor = socket.socketpair()
        for sock in (parent, child, display, compositor):
            self.addCleanup(sock.close)
            sock.settimeout(1)
        helper.status = shell.StatusPipe(child.fileno())
        wayland = shell.ForeignToplevels(display, self.windows)
        compositor.recv(64)  # initial registry request
        wayland.kinds[80] = 'manager'
        server = shell.Server(os.path.join(self.folder.name, 'run', 'shell.sock'), helper, wayland,
                              status_fd=child.fileno())
        self.addCleanup(server.close)
        for request in ('a' * 32, 'b' * 32):
            parent.sendall(f'windows {request}'.encode())
            server.step(timeout=0)
            object_id, size_opcode, callback = struct.unpack('=III', compositor.recv(12))
            self.assertEqual((object_id, size_opcode), (1, 12 << 16))  # wl_display.sync
            self.assertFalse(select.select([parent], [], [], 0)[0])
            events = b''
            if request.startswith('a'):
                # A new foreign toplevel, its app_id and done, all ahead of the sync reply.
                app_id = wayland.string('Mail')
                events = (struct.pack('=III', 80, 12 << 16, 81)
                          + struct.pack('=II', 81, ((8 + len(app_id)) << 16) | 1) + app_id
                          + struct.pack('=II', 81, (8 << 16) | 5))
            compositor.sendall(events + struct.pack('=III', callback, 12 << 16, 0))
            server.step(timeout=0)
            reports = []
            while select.select([parent], [], [], 0)[0]:
                reports.append(json.loads(parent.recv(4096)))
            self.assertEqual([r for r in reports if 'request' in r],
                             [dict(event='windows', count=1, names=['Mail'], request=request)])

    def test_it_says_the_count_once_at_start_and_at_each_change(self):
        helper = self.start()
        self.assertEqual(self.lines, [{'event': 'windows', 'count': 0, 'names': []}])
        self.window(MAIL, 'org.kde.kwrite')
        name = helper.apps[self.windows.toplevels[MAIL].owner].name
        self.assertEqual(self.reports()[1:], [(1, [name])])  # the program's name, as the supervisor's message says it
        # Coalesced as apps_running is: news that changes nothing writes nothing.
        self.windows.state(MAIL, True, maximized=True)
        self.windows.done(MAIL)
        helper.windows_changed()
        helper.tick()
        self.assertEqual(len(self.reports()), 2)
        # A window nobody owns is an app window too (Prism's own, a program outside the registry): by its app_id.
        self.window(OTHER, 'org.prismlauncher.PrismLauncher')
        self.assertEqual(self.reports()[-1], (2, sorted([name, 'org.prismlauncher.PrismLauncher'])))
        self.windows.gone(MAIL)
        self.windows.gone(OTHER)
        helper.windows_changed()
        self.assertEqual(self.reports()[-1], (0, []))
        self.assertEqual(len(self.reports()), 4)

    def test_every_window_counts_but_the_desktops_the_covers_the_message_window_and_the_laptop_home(self):
        self.start()
        # The laptop home (package 53c) is part of the desktop, as covering() and active() already treat it: it
        # neither keeps the screens from going black nor refuses a logout.
        for handle, app_id in ((DESKTOP, 'aresos-desktop'), (10, 'aresos.cover'), (11, 'aresos.black'),
                               (12, 'aresos.desktop'), (13, 'aresos.laptop-home')):
            self.window(handle, app_id)
        self.assertEqual(self.reports(), [(0, [])])
        # Minimized ones included, and the recovery terminal as any other window.
        self.window(MAIL, 'org.kde.kwrite', minimized=True)
        self.window(OTHER, 'foot')
        self.assertEqual(self.reports()[-1][0], 2)
        self.assertEqual(len(self.windows.app_windows()), 2)

    def test_a_window_counts_only_once_the_compositor_has_said_what_it_is(self):
        helper = self.start()
        # The black screen's window before its app_id is known must not count: that would take it down again.
        self.windows.new(BLACK)
        helper.windows_changed()
        self.windows.app_id(BLACK, 'aresos.black')
        helper.windows_changed()
        self.windows.state(BLACK, True, fullscreen=True)
        self.windows.done(BLACK)
        helper.windows_changed()
        self.assertEqual(self.reports(), [(0, [])])
        self.windows.new(MAIL)
        self.windows.app_id(MAIL, 'org.kde.kwrite')
        helper.windows_changed()
        self.assertEqual(self.reports(), [(0, [])])
        self.windows.done(MAIL)
        helper.windows_changed()
        self.assertEqual(self.reports()[-1][0], 1)

    def test_windows_that_were_there_before_the_helper_are_in_its_first_report(self):
        def before():
            for handle, app_id in ((DESKTOP, 'aresos-desktop'), (MAIL, 'org.kde.kwrite')):
                self.windows.new(handle)
                self.windows.app_id(handle, app_id)
                self.windows.done(handle)
        self.start(before=before)
        self.assertEqual([count for count, _ in self.reports()], [1])

    def test_without_window_tracking_the_count_is_not_known(self):
        helper = self.start(tracked=False)
        self.assertEqual(self.lines, [{'event': 'windows', 'count': None, 'names': []}])
        helper.tick()
        self.assertEqual(len(self.lines), 1)

    def test_a_line_the_full_pipe_dropped_is_written_again(self):
        helper = self.start()
        self.takes = False
        self.window(MAIL, 'org.kde.kwrite')
        self.assertEqual(self.reports(), [(0, [])])
        helper.tick()
        self.assertEqual(self.reports(), [(0, [])])
        self.takes = True
        helper.tick()  # no compositor news is needed for it
        self.assertEqual(self.reports()[-1][0], 1)
        helper.tick()
        self.assertEqual(len(self.reports()), 2)

    def test_the_real_pipe_says_when_it_dropped_a_line(self):
        read, write = os.pipe()
        self.addCleanup(os.close, read)
        pipe = shell.StatusPipe(write)
        self.assertIs(pipe(event='windows', count=0, names=[]), True)
        while pipe(event='windows', count=0, names=[]):  # fill it with lines of the same size
            pass
        self.assertIs(pipe(event='windows', count=1, names=['Mail']), False)  # full: dropped, and it says so
        while select.select([read], [], [], 0)[0]:
            os.read(read, 65536)
        self.assertIs(pipe(event='windows', count=1, names=['Mail']), True)
        os.close(write)
        # A closed pipe switches reporting off: nothing to write again, and the helper never stops for it.
        self.assertIsNot(pipe(event='windows', count=2, names=[]), False)
        self.assertIsNone(pipe.fd)
        self.assertIsNot(pipe(event='windows', count=2, names=[]), False)

    def test_names_are_short_printable_and_few_so_the_line_arrives_whole(self):
        self.start()
        for handle in range(100, 164):
            self.window(handle, f'\x1b[31m{handle}-' + 'ü' * 200 + '\n', changed=False)
        self.helper_.windows_changed()
        count, names = self.reports()[-1]
        self.assertEqual((count, len(names)), (64, shell.WINDOW_NAMES))
        for name in names:
            self.assertLessEqual(len(name), shell.WINDOW_NAME_CHARS)
            self.assertTrue(name.isprintable() and name.startswith('[31m1'), name)
        # The pipe carries JSON with every non-ASCII character escaped: still far below PIPE_BUF.
        line = json.dumps(dict(event='windows', count=count, names=names), sort_keys=True) + '\n'
        self.assertLess(len(line.encode()), select.PIPE_BUF // 2)

    def test_the_supervisor_reads_what_the_helper_writes(self):
        desktop = load('aresos_desktop_for_shell', CONFIG / 'usr/libexec/aresos-desktop')
        self.addCleanup(sys.modules.pop, 'aresos_desktop_for_shell', None)
        hidden = []
        supervisor = types.SimpleNamespace(windows=None, hide_black=hidden.append, stop=None)
        self.start()
        desktop.Supervisor.on_windows(supervisor, self.lines[-1])
        self.assertEqual((supervisor.windows, hidden), ([], []))
        self.window(MAIL, 'org.kde.kwrite')
        self.window(OTHER, 'foot')
        desktop.Supervisor.on_windows(supervisor, self.lines[-1])
        self.assertEqual(sorted(supervisor.windows), sorted(self.reports()[-1][1]))
        self.assertEqual(len(hidden), 1)  # an app window is open now: a black screen would end
        self.helper_.windows = None  # tracking is lost
        self.helper_.report_windows()
        desktop.Supervisor.on_windows(supervisor, self.lines[-1])
        self.assertIsNone(supervisor.windows)

    def test_the_names_the_three_programs_share(self):
        desktop = load('aresos_desktop_for_shell', CONFIG / 'usr/libexec/aresos-desktop')
        self.addCleanup(sys.modules.pop, 'aresos_desktop_for_shell', None)
        cover = load('aresos_cover_for_shell', CONFIG / 'usr/libexec/aresos-cover')
        self.addCleanup(sys.modules.pop, 'aresos_cover_for_shell', None)
        self.assertEqual(shell.COVER_APP_IDS, {cover.APP_ID, cover.BLACK_APP_ID})
        self.assertIn(f'--app-id={shell.MESSAGE_WINDOW_APP_ID}', desktop.VIEW_COMMAND)
        home = (CONFIG / 'usr/libexec/aresos-laptop-home').read_text()
        self.assertIn(f"\nAPP_ID = '{shell.LAPTOP_HOME_APP_ID}'\n", home)
        rules = {rule.get('identifier') for rule in
                 ET.parse(CONFIG / 'usr/share/aresos/labwc/rc.xml').getroot().iter('windowRule')}
        self.assertLessEqual(shell.COVER_APP_IDS | shell.DESKTOP_APP_IDS, rules)
        # The supervisor's gate for the game never reaches an app the helper starts.
        self.assertIn(desktop.LIFECYCLE_GATE, shell.PRIVATE_ENVIRONMENT)
        self.assertEqual((desktop.COVER, desktop.LID_BLOCK), ('/usr/libexec/aresos-cover', 'handle-lid-switch:sleep'))


class BlackScreenTest(WindowsBase):
    def test_the_black_screen_is_never_an_app_never_covers_the_world_and_is_never_minimized(self):
        helper = self.start()
        self.window(DESKTOP, 'aresos-desktop', True, maximized=True)
        # The black screen maps fullscreen and on top and takes the focus, as the startup cover does.
        self.windows.state(DESKTOP, False, maximized=True)
        self.windows.done(DESKTOP)
        self.window(BLACK, 'aresos.black', True, fullscreen=True)
        self.assertEqual((self.windows.app_windows(), self.windows.covering()), ([], []))
        self.assertIsNone(self.windows.toplevels[BLACK].owner)
        # The stop is called off: the black screen goes, and the world gets the focus back.
        self.windows.gone(BLACK)
        self.windows.state(DESKTOP, True, maximized=True)
        self.windows.done(DESKTOP)
        helper.windows_changed()
        # While it is up and the world is activated under it, nothing is minimized either.
        self.window(BLACK, 'aresos.black', False, fullscreen=True)
        self.windows.state(DESKTOP, False, maximized=True)
        self.windows.done(DESKTOP)
        self.windows.state(BLACK, True, fullscreen=True)
        self.windows.done(BLACK)
        helper.windows_changed()
        self.windows.state(BLACK, False, fullscreen=True)
        self.windows.done(BLACK)
        self.windows.state(DESKTOP, True, maximized=True)
        self.windows.done(DESKTOP)
        helper.windows_changed()
        self.assertEqual((self.minimized, self.reports()), ([], [(0, [])]))


def state_packet(seq, nonce, keep=False, world='off', **fields):
    launch = None if nonce is None else dict(nonce=nonce, keep_foreground=keep)
    return json.dumps(dict(op='state', seq=seq, launch=launch, world=world) | fields).encode()


class SessionSocketBase(WindowsBase):
    def sockets(self):
        parent, child = socket.socketpair(socket.AF_UNIX, socket.SOCK_SEQPACKET)
        for sock in (parent, child):
            self.addCleanup(sock.close)
            sock.setblocking(False)
        return parent, child

    @staticmethod
    def read_reports(parent):
        reports = []
        while select.select([parent], [], [], 0)[0]:
            packet = parent.recv(8192)
            if not packet:
                break
            reports.append(json.loads(packet))
        return reports


class SessionStatusTest(SessionSocketBase):
    def server(self, parent, child, *, managed=False, initial_seq=0):
        helper = self.start()
        helper.status = shell.StatusPipe(child.fileno())
        server = shell.Server(os.path.join(self.folder.name, f'run-{child.fileno()}', 'shell.sock'), helper,
                              status_fd=child.fileno(), managed=managed, initial_seq=initial_seq)
        self.addCleanup(server.close)
        self.read_reports(parent)
        return server

    def test_ping_and_state_can_share_a_status_drain(self):
        parent, child = self.sockets()
        server = self.server(parent, child)
        parent.send(state_packet(4, None, world='off', style='minecraft', waits=True))
        parent.send(b'{"op":"view_ping","ping":17}')
        server.step(0)
        self.assertEqual(self.read_reports(parent), [dict(event='ack', seq=4),
                                                    dict(event='view_alive', ping=17, alive=False)])
        self.assertTrue(server.helper.supervisor_waits)
        for invalid in (False, 0, -1, 1.0, shell.SEQUENCE_LIMIT, None):
            with self.assertRaises(ValueError):
                shell.parse_status(json.dumps(dict(op='view_ping', ping=invalid)).encode())

    def test_valid_shape_and_limits(self):
        nonce = secrets.token_urlsafe(24)
        state = shell.parse_status(state_packet(shell.SEQUENCE_LIMIT - 1, nonce, True, 'starting', future={}))
        self.assertEqual((state.seq, state.keep_foreground, state.world), (shell.SEQUENCE_LIMIT - 1, True, 'starting'))
        self.assertTrue(state.nonce == nonce)
        self.assertFalse(nonce in repr(state))
        raw = state_packet(1, None, world='awake')
        self.assertIsNone(shell.parse_status(raw.ljust(4096)).nonce)
        for packet in (
            raw.ljust(4097), b'[]', b'\xff', b'{', b'{}', state_packet(1, nonce, op='other'),
            state_packet(True, nonce), state_packet(0, nonce), state_packet(-1, nonce), state_packet(1.0, nonce),
            state_packet(shell.SEQUENCE_LIMIT, nonce), state_packet(1, nonce, world=[]),
            state_packet(1, nonce, world=None), state_packet(1, nonce, world='sleeping'),
            state_packet(1, nonce, style='video'), state_packet(1, None, style=None),
            state_packet(1, nonce, style='picture', waits=1), state_packet(1, None, waits='memory'),
            state_packet(1, nonce, launch=[]), state_packet(1, nonce, launch={}),
            state_packet(1, nonce, launch=dict(nonce=nonce, keep_foreground=1)),
            state_packet(1, nonce, launch=dict(nonce=nonce)), state_packet(1, 'short'),
            state_packet(1, nonce, launch=dict(nonce=None, keep_foreground=True)),
            *(json.dumps({key: value for key, value in json.loads(raw).items() if key != field}).encode()
              for field in ('seq', 'launch', 'world')),
        ):
            with self.assertRaises(ValueError):
                shell.parse_status(packet)

    def test_first_wait_keeps_windows_and_leaves_later_packets_for_the_loop(self):
        parent, child = self.sockets()
        request = 'a' * 32
        parent.send(f'windows {request}'.encode())
        parent.send(b'[]')
        parent.send(b'{"op":"view_ping","ping":1}')  # before listen, no view could have connected
        parent.send(state_packet(3, None))
        parent.send(state_packet(4, None))
        with mock.patch.object(shell.LOG, 'disabled', False), self.assertLogs(shell.LOG, 'WARNING') as logs:
            first, saved = shell.wait_first_state(child.fileno())
        self.assertEqual((first.seq, saved), (3, request))
        self.assertEqual(logs.output, ['WARNING:aresos-shell:malformed status packet (expected a state object)'])
        self.assertEqual(shell.read_status(child.fileno()).seq, 4)
        self.assertEqual(self.read_reports(parent), [])

    def test_a_notice_is_parsed_beside_the_state_and_a_malformed_one_is_refused(self):
        # Package 366, part D: {"op": "notice", "text": ...}, 1 to 200 characters, no control character.
        for text in ('x', 'The search stopped responding, so it was restarted.', 'é' * 200, 'tab\u00a0space'):
            with self.subTest(text=text):
                notice = shell.parse_status(json.dumps(dict(op='notice', text=text)).encode())
                self.assertEqual(notice, shell.Notice(text))
                self.assertNotIsInstance(notice, (str, shell.SessionState))
        self.assertEqual(shell.parse_status(json.dumps(dict(op='notice', text='x', seq=3)).encode()), shell.Notice('x'))
        for packet in (dict(op='notice'), dict(op='notice', text=''), dict(op='notice', text='x' * 201),
                       dict(op='notice', text=None), dict(op='notice', text=['x']), dict(op='notice', text=7),
                       dict(op='notice', text='line\nbreak'), dict(op='notice', text='tab\there'),
                       dict(op='notice', text='del\x7f'), dict(op='notice', text='c1\x85'),
                       dict(op='notice', text='\ud800')):
            with self.subTest(packet=packet):
                with self.assertRaisesRegex(ValueError, '^invalid notice text$'):
                    shell.parse_status(json.dumps(packet).encode())
        with self.assertRaisesRegex(ValueError, '^packet too long$'):
            shell.parse_status(json.dumps(dict(op='notice', text='x')).encode().ljust(4097))

    def test_first_wait_keeps_a_notice_for_the_loop_and_never_takes_it_for_windows(self):
        parent, child = self.sockets()
        request = 'b' * 32
        parent.send(f'windows {request}'.encode())
        parent.send(json.dumps(dict(op='notice', text='First.')).encode())
        parent.send(json.dumps(dict(op='notice', text='\u0007')).encode())
        parent.send(json.dumps(dict(op='notice', text='Second.')).encode())
        parent.send(state_packet(3, None))
        notices = []
        with mock.patch.object(shell.LOG, 'disabled', False), self.assertLogs(shell.LOG, 'WARNING') as logs:
            first, saved = shell.wait_first_state(child.fileno(), clock=self.clock, notices=notices)
        self.assertEqual((first.seq, saved), (3, request))
        self.assertEqual(notices, [(shell.Notice('First.'), self.clock()), (shell.Notice('Second.'), self.clock())])
        self.assertEqual(logs.output, ['WARNING:aresos-shell:malformed status packet (invalid notice text)'])
        # Without a list a notice is still never a windows request.
        parent.send(json.dumps(dict(op='notice', text='Third.')).encode())
        parent.send(state_packet(4, None))
        self.assertEqual(shell.wait_first_state(child.fileno())[0].seq, 4)

    def test_first_wait_never_extends_the_cutoff_even_if_packets_keep_arriving(self):
        parent, child = self.sockets()
        for _ in range(5):
            parent.send(b'[]')
        parent.send(state_packet(1, None))
        read_status = shell.read_status

        def receive(fd):
            self.now[0] += 1.0
            return read_status(fd)

        with mock.patch.object(shell, 'read_status', side_effect=receive) as read:
            first, _ = shell.wait_first_state(child.fileno(), clock=self.clock)
        self.assertIsNone(first)
        self.assertEqual((self.now[0], read.call_count), (105.0, 5))
        self.assertEqual(shell.read_status(child.fileno()).seq, 1)

    def test_first_ack_follows_listen_and_precedes_the_first_step(self):
        parent, child = self.sockets()
        server = self.server(parent, child, managed=True, initial_seq=7)
        self.assertEqual(self.read_reports(parent), [])

        def step():
            with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as client:
                client.settimeout(1)
                client.connect(server.path)
            self.assertEqual(self.read_reports(parent), [dict(event='ack', seq=7)])
            server.stopping = True

        with mock.patch.object(server, 'step', side_effect=step):
            server.run()

    def test_malformed_and_stale_packets_get_no_ack_and_no_credentials_in_logs(self):
        parent, child = self.sockets()
        server = self.server(parent, child)
        nonce = secrets.token_urlsafe(24)
        token = secrets.token_urlsafe(32)
        parent.send(state_packet(4, nonce, True, 'awake'))
        server.step(0)
        self.assertEqual(self.read_reports(parent), [dict(event='ack', seq=4)])
        with mock.patch.object(shell.LOG, 'disabled', False), self.assertLogs(shell.LOG, 'WARNING') as logs:
            for packet in (state_packet(5, nonce, op=token), state_packet(5, nonce, token=token).ljust(9000), b''):
                parent.send(packet)
                server.step(0)
        self.assertEqual(len(logs.output), 3)
        self.assertFalse(any(secret in line for secret in (nonce, token) for line in logs.output))
        parent.send(state_packet(3, None))
        server.step(0)
        self.assertEqual(self.read_reports(parent), [])
        self.assertEqual((server.seq, server.helper.supervisor_world), (4, 'awake'))
        self.assertTrue(server.helper.nonce == nonce)

    def test_one_read_takes_every_queued_packet_and_acks_only_the_newest_state(self):
        # Package 366 (the OS lead's read of step 1): an older beat queued ahead of a change never decides a round.
        parent, child = self.sockets()
        server = self.server(parent, child)
        nonce = secrets.token_urlsafe(24)
        request = 'c' * 32
        for packet in (state_packet(1, nonce, True, 'starting'), b'[]', f'windows {request}'.encode(),
                       state_packet(3, nonce, True, 'awake', search='none'), state_packet(2, nonce, True, 'off')):
            parent.send(packet)
        with mock.patch.object(shell.LOG, 'disabled', False), self.assertLogs(shell.LOG, 'WARNING') as logs:
            server.step(0)
        self.assertEqual(logs.output, ['WARNING:aresos-shell:malformed status packet (expected a state object)'])
        reports = self.read_reports(parent)
        self.assertEqual([report for report in reports if report['event'] == 'ack'], [dict(event='ack', seq=3)])
        self.assertEqual([report.get('request') for report in reports if report['event'] == 'windows'], [request])
        helper = server.helper
        self.assertEqual((server.seq, helper.supervisor_world, helper.supervisor_search), (3, 'awake', 'none'))
        self.assertTrue(helper.nonce == nonce)
        # Nothing was left behind for the next round.
        server.step(0)
        self.assertEqual(self.read_reports(parent), [])
        # The same seq again is acknowledged once more, as before, and an older one is not.
        parent.send(state_packet(2, nonce, True, 'off'))
        parent.send(state_packet(3, nonce, True, 'awake', search='none'))
        server.step(0)
        self.assertEqual(self.read_reports(parent), [dict(event='ack', seq=3)])

    def test_a_full_status_socket_drops_the_ack_and_the_next_beat_retries_without_applying(self):
        parent, child = self.sockets()
        server = self.server(parent, child)
        while server.helper.status(event='fill'):
            pass
        parent.send(state_packet(1, None, world='starting'))
        server.step(0)
        self.assertEqual(server.seq, 1)
        self.assertTrue(all(report['event'] == 'fill' for report in self.read_reports(parent)))
        parent.send(state_packet(1, None, world='off'))
        server.step(0)
        self.assertEqual(self.read_reports(parent), [dict(event='ack', seq=1)])
        self.assertEqual(server.helper.supervisor_world, 'starting')

    def test_eof_ends_managed_mode_and_stops_reading_in_standalone(self):
        for managed in (False, True):
            with self.subTest(managed=managed):
                parent, child = self.sockets()
                server = self.server(parent, child, managed=managed)
                parent.close()
                server.step(0)
                self.assertEqual(server.stopping, managed)
                self.assertNotIn(child.fileno(), server.selector.get_map())
                server.close()

    def test_status_read_or_permanent_write_error_stops_managed_mode(self):
        parent, child = self.sockets()
        server = self.server(parent, child, managed=True)
        parent.send(state_packet(1, None))
        with mock.patch.object(shell, 'read_status', side_effect=OSError):
            server.step(0)
        self.assertTrue(server.stopping)
        server.close()

        parent, child = self.sockets()
        server = self.server(parent, child, managed=True)
        parent.shutdown(socket.SHUT_RD)
        parent.send(state_packet(1, None))
        server.step(0)
        self.assertTrue(server.stopping)

    def test_new_and_cleared_nonces_close_the_desktop_and_reset_only_launch_state_before_ack(self):
        parent, child = self.sockets()
        server = self.server(parent, child)
        helper = server.helper
        token = secrets.token_urlsafe(32)
        helper.view_token = token

        def connect(**identity):
            client = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            self.addCleanup(client.close)
            client.settimeout(1)
            client.connect(server.path)
            server.accept()
            peer = next(reversed(server.peers.values()))
            request(peer, 'hello', major=1, minor=2, instance=INSTANCE, **identity)
            self.assertTrue(peer.authenticated)
            return peer

        def request(peer, op, id='r-1', **fields):
            helper.receive(peer, json.dumps(dict(protocol=shell.protocol(2), id=id, op=op, **fields)).encode() + b'\n')

        view = connect(role='view', view='home', token=token)
        desktop = connect(nonce=NONCE)
        request(desktop, 'publish_home', revision='publisher', part=0, last=True, palette={}, apps=[])
        request(desktop, 'open_app', id='launch-test', app_id='notepad')
        home = helper.home
        journal = helper.journal
        launch = self.launch_for(helper, shell.DESKTOP, 'launch-test')
        self.window(MAIL, 'org.kde.kwrite', activated=True)
        helper.keep_target = MAIL
        wait_for_close = (self.clock() + 1, True, MAIL)
        status = helper.status
        nonce = secrets.token_urlsafe(24)

        for seq, next_nonce in ((1, nonce), (2, None)):
            request(desktop, 'publish_home', revision='partial', part=0, last=False, palette={}, apps=[])
            helper.search_handoff, helper.search_at = object(), self.clock()
            helper.handoff, helper.returning_until = ('notepad', MAIL, self.clock()), self.clock() + 1
            helper.discovered_closing['notepad'] = wait_for_close
            helper.world, helper.last_heartbeat = 'world', self.clock()
            helper.kept, helper.desktop_appeared = (MAIL, self.clock()), self.clock()

            def report(**event):
                if event['event'] == 'ack':
                    self.assertTrue(desktop.closed)
                    self.assertIsNone(helper.desktop)
                    for field in ('publishing', 'search_handoff', 'search_at', 'handoff', 'returning_until',
                                  'world', 'last_heartbeat', 'kept', 'desktop_appeared'):
                        self.assertIsNone(getattr(helper, field), field)
                    self.assertEqual(helper.discovered_closing['notepad'], (wait_for_close[0], False, MAIL))
                    self.assertIs(helper.home, home)
                    self.assertEqual(helper.view_revision, 1)
                    self.assertIs(helper.journal, journal)
                    self.assertIs(self.launch_for(helper, shell.DESKTOP, 'launch-test'), launch)
                    self.assertIs(helper.views[view.client], view)
                    self.assertFalse(view.closed)
                    self.assertIs(helper.windows, self.windows)
                    self.assertEqual((helper.active_handle, helper.keep_target, helper.window_minor), (MAIL, MAIL, 2))
                    self.assertEqual(helper.keep_foreground, next_nonce is not None)
                return status(**event)

            parent.send(state_packet(seq, next_nonce, keep=True))
            with mock.patch.object(helper, 'status', side_effect=report):
                server.step(0)
            self.assertIn(dict(event='ack', seq=seq), self.read_reports(parent))
            if next_nonce is not None:
                desktop = connect(nonce=next_nonce)


class SessionMainTest(SessionSocketBase):
    # Drive main with real status descriptors and a private listener, but no compositor, systemd or signal handlers.
    def start_main(self, env, inspect):
        folder = self.folder.name
        path = os.path.join(folder, 'runtime', 'shell.sock')
        environ = dict(HOME=folder, XDG_RUNTIME_DIR=os.path.dirname(path), XDG_STATE_HOME=folder,
                       XDG_CONFIG_HOME=folder, ARESOS_DESKTOP_INSTANCE=INSTANCE, **env)

        def build(registry, instance, nonce, journal, *, status, keep_foreground, supervisor_world):
            return shell.Helper(registry, instance, nonce, journal, launcher=self.launcher(), status=status,
                                keep_foreground=keep_foreground, supervisor_world=supervisor_world), None

        def step(server):
            inspect(server)
            server.stopping = True

        with mock.patch.dict(os.environ, environ, clear=True), mock.patch.object(shell, 'configure_log'), \
                mock.patch.object(shell, 'build', side_effect=build), \
                mock.patch.object(shell.SearchSignal, 'wake_through_pipe'), \
                mock.patch.object(shell.signal, 'signal'), mock.patch.object(shell.signal, 'setitimer'), \
                mock.patch.object(shell.Server, 'step', step):
            return shell.main(['--registry', str(REGISTRY), '--socket', path])

    def test_managed_start_applies_the_initial_state_and_replays_the_saved_windows_request(self):
        parent, child = self.sockets()
        nonce = secrets.token_urlsafe(24)
        request = 'a' * 32
        parent.send(f'windows {request}'.encode())
        parent.send(state_packet(4, nonce, True, 'awake', style='minecraft', waits=False))
        parent.send(state_packet(5, nonce, False, 'starting'))
        step = shell.Server.step

        def inspect(server):
            self.assertTrue(server.managed and server.helper.nonce == nonce)
            self.assertTrue(server.helper.keep_foreground)
            self.assertEqual(server.helper.supervisor_world, 'awake')
            self.assertEqual(server.helper.supervisor_style, 'minecraft')
            self.assertEqual(self.read_reports(parent), [dict(event='windows', count=None, names=[]),
                                                        dict(event='ack', seq=4)])
            step(server, 0)
            self.assertFalse(server.helper.keep_foreground)
            self.assertEqual(self.read_reports(parent), [dict(event='ack', seq=5),
                                                        dict(event='windows', count=None, names=[], request=request)])

        self.assertEqual(self.start_main(dict(ARESOS_SHELL_STATUS_FD=str(child.fileno()),
                                              ARESOS_SHELL_KEEP_FOREGROUND='0'), inspect), 0)

    def test_a_notice_before_the_first_state_is_held_for_the_views(self):
        # Package 366, part D: kept by the first-state wait, then held from when it was read.
        parent, child = self.sockets()
        nonce = secrets.token_urlsafe(24)
        parent.send(json.dumps(dict(op='notice', text='Older.')).encode())
        parent.send(json.dumps(dict(op='notice', text='Newest.')).encode())
        parent.send(state_packet(4, nonce, False, 'awake'))
        before = time.monotonic()

        def inspect(server):
            text, at = server.helper.held_notice
            self.assertEqual(text, 'Newest.')
            self.assertTrue(before <= at <= time.monotonic())
            self.assertEqual(server.seq, 4)

        self.assertEqual(self.start_main(dict(ARESOS_SHELL_STATUS_FD=str(child.fileno())), inspect), 0)

    def test_managed_start_without_a_state_listens_and_never_acks_seq_zero(self):
        parent, child = self.sockets()
        wait = shell.wait_first_state

        def inspect(server):
            self.assertIsNone(server.helper.nonce)
            self.assertFalse(server.helper.keep_foreground)
            self.assertEqual(self.read_reports(parent), [dict(event='windows', count=None, names=[])])

        with mock.patch.object(shell, 'wait_first_state', side_effect=lambda fd, **kept: wait(fd, timeout=0, **kept)):
            self.assertEqual(self.start_main(dict(ARESOS_SHELL_STATUS_FD=str(child.fileno()),
                                                  ARESOS_SHELL_KEEP_FOREGROUND='1'), inspect), 0)

    def test_managed_eof_during_first_state_wait_exits_before_build(self):
        parent, child = self.sockets()
        parent.close()
        self.assertEqual(self.start_main(dict(ARESOS_SHELL_STATUS_FD=str(child.fileno())),
                                              lambda _: self.fail('the helper served after EOF')), 0)
        self.assertFalse(os.path.exists(os.path.join(self.folder.name, 'runtime', 'shell.sock')))

    def test_standalone_never_waits_and_preserves_the_legacy_flag_and_pipe(self):
        reader, writer = os.pipe()
        self.addCleanup(os.close, reader)
        self.addCleanup(os.close, writer)

        def inspect(server):
            self.assertFalse(server.managed)
            self.assertTrue(server.helper.nonce == NONCE and server.helper.keep_foreground)
            self.assertNotIn(writer, server.selector.get_map())
            if hasattr(server.helper.status, 'fd'):
                self.assertTrue(select.select([reader], [], [], 0)[0])
                self.assertEqual(json.loads(os.read(reader, 4096)), dict(event='windows', count=None, names=[]))

        env = dict(ARESOS_LAUNCH_NONCE=NONCE, ARESOS_SHELL_KEEP_FOREGROUND='1')
        with mock.patch.object(shell, 'wait_first_state') as wait:
            self.assertEqual(self.start_main(env, inspect), 0)
            self.assertEqual(self.start_main(dict(env, ARESOS_SHELL_STATUS_FD=str(writer)), inspect), 0)
            wait.assert_not_called()

    def test_no_nonce_requires_a_seqpacket_fd(self):
        parent, child = socket.socketpair()
        self.addCleanup(parent.close)
        self.addCleanup(child.close)
        reader, writer = os.pipe()
        self.addCleanup(os.close, reader)
        self.addCleanup(os.close, writer)
        for env in ({}, dict(ARESOS_SHELL_STATUS_FD=str(child.fileno())), dict(ARESOS_SHELL_STATUS_FD=str(writer))):
            with mock.patch('sys.stderr'), self.assertRaises(SystemExit) as error:
                self.start_main(env, lambda _: self.fail('start should have failed'))
            self.assertEqual(error.exception.code, 2)


if __name__ == '__main__':
    unittest.main()
