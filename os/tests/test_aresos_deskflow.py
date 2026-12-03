"""Pairing a Mac through the guarded Deskflow launcher (brief 321, step 3 review, finding 3).

A stand-in plays deskflow-core: it opens the core's IPC socket in the TMPDIR it is given, answers a hello the way
Deskflow 1.27 does (its own version on a mismatch, then the messages it queued), reports peers' fingerprints as
the real core does for every TLS peer, and writes down what the running server trusts. Qt Test answers the real
offscreen pairing prompt. The real openssl makes the certificate.

The takeover tests (brief 321b) show no dialog, so they also run without PySide6, on deskflow_guard.py's stand-in.
"""
from configparser import ConfigParser
import errno
import json
import fcntl
import io
import os
from pathlib import Path
import runpy
import select
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import Mock, patch

import deskflow_guard
from deskflow_guard import load_guard

# What the guard itself imports. Without it the takeover tests use the stand-in.
QT_MISSING = None
try:
    from PySide6.QtCore import Qt, QTimer
    from PySide6.QtWidgets import QApplication, QMessageBox
except ModuleNotFoundError as error:
    if error.name != 'PySide6' and not (error.name or '').startswith('PySide6.'):
        raise
    QT_MISSING = error.name
# The pairing tests also press the dialog's buttons.
PAIRING_MISSING = QT_MISSING
if PAIRING_MISSING is None:
    try:
        from PySide6.QtTest import QTest
    except ModuleNotFoundError as error:
        if error.name != 'PySide6.QtTest':
            raise
        PAIRING_MISSING = error.name

CONFIG = Path(__file__).resolve().parents[1] / 'config'
LAUNCHER = CONFIG / 'usr/libexec/aresos-deskflow'
LOGIN = CONFIG / 'usr/libexec/aresos-deskflow-login'
MAC = 'AB' * 32
STRANGER = 'CD' * 32
OLD = 'v2:sha256:' + 'ef' * 32

CORE = r'''#!/usr/bin/python3 -I
import json, os, signal, socket, sys, time
from pathlib import Path
plan = json.loads(Path(os.environ['STANDIN_PLAN']).read_text())
if plan.get('ignore_term'):
    signal.signal(signal.SIGTERM, signal.SIG_IGN)
if 'started' in plan:
    Path(plan['started']).touch()
profile = Path(os.environ['XDG_CONFIG_HOME']) / 'Deskflow'
trusted = profile / 'tls/trusted-clients'
state_home = Path(os.environ.get('XDG_STATE_HOME') or Path(os.environ['HOME']) / '.local/state')
state_dir_existed = state_home.is_dir()
state_home.mkdir(parents=True, exist_ok=True)
state_file = state_home / 'Deskflow.state'
state_existed = state_file.exists()
state_file.write_text('[server]\nxdpClipboardRetried=true\n')
report = {'argv': sys.argv[1:], 'tmpdir': os.environ['TMPDIR'], 'config': os.environ['XDG_CONFIG_HOME'],
          'state_dir_existed': state_dir_existed,
          'state_home': str(state_home), 'state_existed': state_existed,
          'state_mode': state_home.stat().st_mode & 0o777, 'state_uid': state_home.stat().st_uid,
          'platform': os.environ.get('QT_QPA_PLATFORM'), 'display': os.environ.get('DISPLAY'),
          'settings': (profile / 'Deskflow.conf').read_text(),
          'certificate': (profile / 'tls/deskflow.pem').exists(),
          'trust_at_start': trusted.read_text() if trusted.exists() else None, 'client': False}
record = Path(os.environ['XDG_RUNTIME_DIR']) / 'aresos-deskflow.pid'
report['processes'] = [int(line.split()[0]) for line in record.read_text().splitlines()]
report['actual_processes'] = [os.getppid(), os.getpid()]
report['record_mode'] = record.stat().st_mode & 0o777
server = socket.socket(socket.AF_UNIX)
server.bind(os.path.join(os.environ['TMPDIR'], 'deskflow-core'))
server.listen(1)
server.settimeout(plan['accept_within'])
try:
    conn, _ = server.accept()
except TimeoutError:
    conn = None
if conn is not None:
    report['client'] = True
    reader = conn.makefile('r')
    version = '1.27.0+'
    while True:
        line = reader.readline().strip()
        if not line:
            break
        if line == f'hello={version}':
            conn.sendall(f'hello={version}\n'.encode())
            break
        conn.sendall(f'versionMismatch={version}\n'.encode())
    for message in ['connectionState=Listening'] + [f'peerFingerprint={peer}' for peer in plan['peers']]:
        try:
            conn.sendall((message + '\n').encode())
        except OSError:
            break  # the launcher is done with the channel once the owner accepted a Mac
        time.sleep(0.05)
    deadline = time.monotonic() + 5
    while plan['wait_for_trust'] and not trusted.exists() and time.monotonic() < deadline:
        time.sleep(0.05)
    conn.close()
report['trust_at_end'] = trusted.read_text() if trusted.exists() else None
Path(os.environ['STANDIN_REPORT']).write_text(json.dumps(report))
'''

class GuardTestCase(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.runtime = self.root / 'run'
        self.runtime.mkdir(mode=0o700)
        self.source = self.root / 'config/Deskflow'
        self.source.mkdir(parents=True)
        # Whatever the user's settings say, the launch makes TLS and the peer check effective.
        (self.source / 'Deskflow.conf').write_text('[security]\ntlsEnabled=false\ncheckPeerFingerprints=false\n'
                                                  '[log]\ntoFile=true\n')
        self.core = self.root / 'deskflow-core'
        self.core.write_text(CORE)
        self.core.chmod(0o755)
        self.plan, self.report = self.root / 'plan.json', self.root / 'report.json'
        self.launcher = load_guard(LAUNCHER, qt_missing=QT_MISSING is not None)
        self.enterContext(patch.dict(os.environ, {
            'HOME': str(self.root), 'XDG_STATE_HOME': '',
            'XDG_CONFIG_HOME': str(self.root / 'config'), 'XDG_RUNTIME_DIR': str(self.runtime),
            'STANDIN_PLAN': str(self.plan), 'STANDIN_REPORT': str(self.report),
            'XDG_CACHE_HOME': str(self.root / 'cache'), 'XDG_DATA_HOME': str(self.root / 'data'),
            'QT_QPA_PLATFORM': 'offscreen', 'DISPLAY': ':9'}))
        previous = signal.getsignal(signal.SIGTERM)
        self.addCleanup(signal.signal, signal.SIGTERM, previous)


@unittest.skipUnless(PAIRING_MISSING is None, f'Deskflow pairing tests need {PAIRING_MISSING}')
class PairingTest(GuardTestCase):
    def setUp(self):
        super().setUp()
        self.asked = []
        self.app = QApplication.instance() or QApplication([])

    def launch(self, argv=(), peers=(), accept=(), reject=(), wait_for_trust=False, accept_within=10.0):
        self.plan.write_text(json.dumps(dict(peers=list(peers), wait_for_trust=wait_for_trust,
                                             accept_within=accept_within)))

        def prompt(peer, own):
            def answer():
                box = QApplication.activeModalWidget()
                if not isinstance(box, QMessageBox):
                    self.app.closeAllWindows()
                    return
                self.asked.append(box.text())
                if peer in accept or peer in reject:
                    label = 'It matches' if peer in accept else "It doesn't match"
                    button = next(button for button in box.buttons() if button.text().replace('&', '') == label)
                    QTest.mouseClick(button, Qt.MouseButton.LeftButton)
                else:
                    focus = self.app.focusWidget()
                    QTest.keyClick(focus if focus and box.isAncestorOf(focus) else box, Qt.Key.Key_Return)

            QTimer.singleShot(0, answer)
            return self.launcher['ask'](peer, own)

        code = self.launcher['main'](list(argv), core=str(self.core), prompt=prompt, sharing_on=lambda: True)
        self.assertEqual(code, 0)
        return json.loads(self.report.read_text())

    def saved(self):
        trusted = self.source / 'tls/trusted-clients'
        return trusted.read_text() if trusted.exists() else None

    def test_an_empty_profile_pairs_only_the_mac_the_owner_confirms(self):
        report = self.launch(peers=[MAC, MAC, STRANGER], accept=[MAC], wait_for_trust=True)
        mac_line = f'v2:sha256:{MAC.lower()}\n'
        self.assertEqual(self.saved(), mac_line, 'the one fingerprint the owner confirmed, and nothing else')
        self.assertEqual(stat.S_IMODE((self.source / 'tls/trusted-clients').stat().st_mode), 0o600)
        self.assertEqual(report['trust_at_start'], None, 'the server trusted nobody before the owner answered')
        self.assertEqual(report['trust_at_end'], mac_line, "the running server trusts it too: the Mac's next try gets in")
        # Asked once: not again for the same Mac, and not at all for the stranger after the Mac was accepted.
        questions = self.asked
        self.assertEqual(len(questions), 1)
        text = questions[0]
        self.assertIn(self.launcher['columns'](MAC), text)
        self.assertNotIn(self.launcher['columns'](STRANGER), text)
        # A profile that never ran Deskflow's window gets a server certificate, and the dialog shows its
        # fingerprint for the Mac to check.
        certificate = self.source / 'tls/deskflow.pem'
        self.assertEqual(stat.S_IMODE(certificate.stat().st_mode), 0o600)
        pem = certificate.read_text()
        self.assertIn('PRIVATE KEY-----', pem)
        self.assertIn('BEGIN CERTIFICATE-----', pem)
        own = self.launcher['own_fingerprint'](certificate)
        self.assertRegex(own, r'^[0-9A-F]{64}$')
        self.assertIn("This laptop's fingerprint", text)
        self.assertIn(self.launcher['columns'](own), text)
        self.assertTrue(report['certificate'])
        # TLS and the peer check on in the copy the core ran with; its IPC socket in that private folder;
        # Wayland only.
        self.assertEqual(report['argv'], ['server'])
        self.assertIn('tlsEnabled=true', report['settings'])
        self.assertIn('checkPeerFingerprints=true', report['settings'])
        self.assertIn('toFile=false', report['settings'])
        self.assertEqual(report['tmpdir'], report['config'])
        self.assertEqual(Path(report['tmpdir']).parent, self.runtime)
        self.assertEqual((report['platform'], report['display']), ('wayland', None))
        self.assertTrue(report['client'])

    def test_nothing_is_trusted_unless_the_owner_confirms(self):
        # Default Enter rejects the first peer and explicitly clicking reject
        # rejects the second. A retry of the first peer cannot get another prompt.
        report = self.launch(peers=[MAC, STRANGER, MAC, 'not-a-fingerprint'], reject=[STRANGER])
        self.assertIsNone(self.saved())
        self.assertIsNone(report['trust_at_end'])
        texts = self.asked
        self.assertEqual(len(texts), 2, 'each peer asked about once')
        self.assertIn(self.launcher['columns'](MAC), texts[0])
        self.assertIn(self.launcher['columns'](STRANGER), texts[1])

    def test_enroll_replaces_the_saved_mac_only_when_the_owner_confirms(self):
        (self.source / 'tls').mkdir()
        (self.source / 'tls/trusted-clients').write_text(OLD + '\n')
        report = self.launch(['--enroll'], peers=[STRANGER], accept=[])
        self.assertEqual(self.saved(), OLD + '\n', 'refused: the saved Mac stays')
        self.assertIsNone(report['trust_at_start'], 'while pairing the server trusts nobody, not even the saved Mac')
        report = self.launch(['--enroll'], peers=[MAC], accept=[MAC], wait_for_trust=True)
        self.assertEqual(self.saved(), f'v2:sha256:{MAC.lower()}\n')
        self.assertEqual(report['trust_at_end'], f'v2:sha256:{MAC.lower()}\n')

    def test_a_paired_mac_starts_the_server_without_asking(self):
        (self.source / 'tls').mkdir()
        (self.source / 'tls/trusted-clients').write_text(OLD + '\n')
        report = self.launch(peers=[MAC], accept=[MAC], accept_within=1.0)
        self.assertFalse(report['client'], 'no pairing channel is opened')
        self.assertEqual(report['trust_at_start'], OLD + '\n')
        self.assertEqual(self.asked, [])
        self.assertEqual(self.saved(), OLD + '\n')

    def test_core_starts_only_after_the_private_process_record_is_ready(self):
        (self.source / 'tls').mkdir()
        (self.source / 'tls/trusted-clients').write_text(OLD + '\n')
        report = self.launch(peers=[], accept_within=0.1)
        self.assertEqual(report['processes'], report['actual_processes'])
        self.assertEqual(report['record_mode'], 0o600)
        self.assertFalse((self.runtime / 'aresos-deskflow.pid').exists())

    def test_each_launch_starts_with_private_state(self):
        trusted = self.source / 'tls/trusted-clients'
        trusted.parent.mkdir()
        trusted.write_text(f'v2:sha256:{MAC.lower()}\n')
        inherited = self.root / 'custom-state'
        inherited.mkdir()
        previous = inherited / 'Deskflow.state'
        saved_state = '[server]\nxdpClipboardRetried=true\n[gui]\nwindowGeometry=fixture\n'
        previous.write_text(saved_state)

        for state_home in ('', str(inherited)):
            with self.subTest(state_home=state_home), patch.dict(os.environ, XDG_STATE_HOME=state_home):
                report = self.launch()
                state = Path(report['state_home'])
                self.assertEqual(state, Path(report['config']) / 'state')
                self.assertEqual(state.parent.parent, self.runtime)
                self.assertTrue(report['state_dir_existed'])
                self.assertFalse(report['state_existed'])
                self.assertEqual(report['state_mode'], 0o700)
                self.assertEqual(report['state_uid'], os.getuid())
                self.assertFalse(state.exists(), 'the runtime profile was removed')
                self.assertFalse((self.root / '.local/state/Deskflow.state').exists())
                self.assertEqual(previous.read_text(), saved_state)

    def test_a_trust_list_with_two_entries_is_refused_and_points_to_enroll(self):
        (self.source / 'tls').mkdir()
        (self.source / 'tls/trusted-clients').write_text(f'{OLD}\nv2:sha256:{MAC.lower()}\n')
        with self.assertRaisesRegex(ValueError, '--enroll'):
            self.launch(peers=[], accept_within=1.0)
        self.assertFalse(self.report.exists(), 'the core was never started')

    def test_a_core_without_its_pairing_channel_is_stopped(self):
        pid_file = self.root / 'core.pid'
        self.core.write_text('#!/usr/bin/python3 -I\nimport os, time\n'
                             f'open({str(pid_file)!r}, "w").write(str(os.getpid()))\ntime.sleep(60)\n')
        with self.assertRaisesRegex(OSError, 'pairing channel'):
            self.launcher['main']([], core=str(self.core), pairing_within=1.0, sharing_on=lambda: True)
        with self.assertRaises(ProcessLookupError):
            os.kill(int(pid_file.read_text()), 0)
        self.assertIsNone(self.saved())

    def test_off_stops_a_core_even_if_the_portal_cannot_close_it(self):
        (self.source / 'tls').mkdir()
        (self.source / 'tls/trusted-clients').write_text(OLD + '\n')
        ready = self.root / 'started'
        self.core.write_text('#!/usr/bin/python3 -I\nimport os, time\n'
                             f'open({str(ready)!r}, "w").write(str(os.getpid()))\ntime.sleep(10)\n')
        self.launcher['main']([], core=str(self.core), sharing_on=lambda: not ready.exists())
        with self.assertRaises(ProcessLookupError):
            os.kill(int(ready.read_text()), 0)

    def test_crossing_coordinates_do_not_leave_the_guard(self):
        source = io.BytesIO(b'[2026-11-22T12:00:00] INFO: switch from "laptop" to "mac" at -18,479\n'
                            b'INFO: accepted secure socket\nINFO: jump from "mac" to "laptop" at 221,444\n')
        output = io.BytesIO()
        self.launcher['relay_core_output'](source, output)
        self.assertEqual(output.getvalue(), b'[2026-11-22T12:00:00] INFO: switch from "laptop" to "mac"\n'
                                           b'INFO: accepted secure socket\nINFO: jump from "mac" to "laptop"\n')


class TakeoverTest(GuardTestCase):
    def setUp(self):
        super().setUp()
        (self.source / 'tls').mkdir()
        (self.source / 'tls/trusted-clients').write_text(OLD + '\n')
        self.record = self.runtime / 'aresos-deskflow.pid'
        self.started = self.root / 'core-started'
        # /proc/PID/exe reports the real path even when TMPDIR uses /proc/self/cwd.
        self.backend = (self.root / 'portal').resolve()
        self.proc = self.root / 'proc'
        self.proc.mkdir()
        self.enterContext(patch.dict(self.launcher['main'].__globals__, PROC=self.proc))

    def write_record(self, contents):
        self.launcher['write_private'](self.record, contents)

    def identity(self, pid):
        return self.launcher['process_identity'](pid)

    def launch(self, **plan):
        self.plan.write_text(json.dumps(dict(peers=[], wait_for_trust=False, accept_within=0.1,
                                             started=str(self.started), **plan)))
        return self.launcher['main']([], core=str(self.core), sharing_on=lambda: True, backend=self.backend)

    def stop_child(self, process):
        if process.poll() is None:
            process.terminate()
        process.wait(timeout=5)

    def stop_orphan(self, pidfd):
        if not select.select([pidfd], [], [], 0)[0]:
            try:
                signal.pidfd_send_signal(pidfd, signal.SIGKILL)
            except ProcessLookupError:
                pass
        self.assertTrue(select.select([pidfd], [], [], 5)[0], 'the test core did not exit')

    def pidfd_open_error(self, pid):
        try:
            pidfd = os.pidfd_open(pid)
        except OSError as error:
            return error.errno
        os.close(pidfd)
        return None

    def show_process(self, pid):
        (self.proc / str(pid)).symlink_to(Path('/proc') / str(pid), target_is_directory=True)

    def start_backend(self):
        # A separate executable makes /proc/PID/exe identify the stand-in until its input closes.
        shutil.copyfile('/usr/bin/cat', self.backend)
        self.backend.chmod(0o700)
        process = subprocess.Popen([self.backend], stdin=subprocess.PIPE, stdout=subprocess.DEVNULL)
        self.addCleanup(self.stop_child, process)
        self.addCleanup(process.stdin.close)
        self.show_process(process.pid)
        return process

    def orphan_core(self, *, ignore_term=False):
        self.plan.write_text(json.dumps(dict(peers=[], wait_for_trust=False, accept_within=60,
                                             ignore_term=ignore_term)))
        guard = subprocess.Popen(
            [sys.executable, '-I', '-c', 'import sys\n'
             'sys.path.append(sys.argv[1])\n'
             'from deskflow_guard import load_guard\n'
             'guard = load_guard(sys.argv[2], qt_missing=sys.argv[4] == "stand-in")\n'
             'sys.exit(guard["main"]([], core=sys.argv[3], sharing_on=lambda: True))',
             str(Path(deskflow_guard.__file__).parent), str(LAUNCHER), str(self.core),
             'installed' if QT_MISSING is None else 'stand-in'],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.addCleanup(self.stop_child, guard)
        deadline = time.monotonic() + 5
        while guard.poll() is None and time.monotonic() < deadline:
            if list(self.runtime.glob('aresos-deskflow-*/deskflow-core')):
                break
            time.sleep(0.01)
        else:
            self.fail(f'the first core did not open its socket (guard exit {guard.poll()})')

        launcher, core = self.record.read_text().splitlines(keepends=True)
        self.assertEqual(launcher, self.identity(guard.pid))
        pidfd = os.pidfd_open(int(core.split()[0]))
        self.addCleanup(os.close, pidfd)
        self.addCleanup(self.stop_orphan, pidfd)
        guard.kill()
        self.assertEqual(guard.wait(timeout=5), -signal.SIGKILL)
        self.assertFalse(select.select([pidfd], [], [], 0)[0], 'the core must outlive the killed guard')
        return core, pidfd

    def test_dead_guard_core_ends_before_next_core_starts(self):
        first, pidfd = self.orphan_core(ignore_term=True)
        write_private = self.launcher['write_private']
        real_send = signal.pidfd_send_signal
        real_poll = select.poll()
        pending_kill = []

        def send(fd, signum):
            # Keep the old core alive until the guard starts waiting for its SIGKILL exit.
            if signum == signal.SIGKILL:
                pending_kill.append(fd)
            else:
                real_send(fd, signum)

        def poll(timeout):
            if timeout > 0 and pending_kill:
                real_send(pending_kill.pop(), signal.SIGKILL)
            return real_poll.poll(timeout)

        def check_publication(path, contents):
            if path == self.record and len(contents.splitlines()) == 2:
                self.assertTrue(select.select([pidfd], [], [], 0)[0],
                                'the replacement published its core before the old core exited')
            write_private(path, contents)

        waiter = Mock(wraps=real_poll)
        waiter.poll.side_effect = poll
        with (patch.dict(write_private.__globals__, write_private=check_publication),
              patch.object(signal, 'pidfd_send_signal', side_effect=send),
              patch.object(select, 'poll', return_value=waiter)):
            self.assertEqual(self.launch(), 0)
        report = json.loads(self.report.read_text())
        self.assertEqual(report['processes'], report['actual_processes'])
        self.assertEqual(report['processes'][0], os.getpid())
        self.assertNotEqual(report['processes'][1], int(first.split()[0]))
        self.assertFalse(self.record.exists())

    def test_takeover_reports_the_stopped_core_on_stderr(self):
        first, _ = self.orphan_core()
        pid = first.split()[0]
        with patch.object(sys, 'stderr', new_callable=io.StringIO) as stderr:
            self.assertEqual(self.launch(), 0)
        self.assertEqual(stderr.getvalue(),
                         f'aresos-deskflow: stopped an earlier Deskflow server (pid {pid}) left by a guard that ended\n')

    def test_broken_takeover_stderr_does_not_prevent_launch(self):
        self.orphan_core()
        stderr = Mock(spec=io.TextIOBase)
        stderr.write.side_effect = BrokenPipeError
        with patch.object(sys, 'stderr', stderr):
            self.assertEqual(self.launch(), 0)
        stderr.write.assert_called_once()
        self.assertTrue(self.started.exists())

    def test_takeover_waits_for_backend_to_exit_before_publishing_new_core(self):
        _, old_core_fd = self.orphan_core()
        backend = self.start_backend()
        backend_fd = os.pidfd_open(backend.pid)
        self.addCleanup(os.close, backend_fd)
        write_private = self.launcher['write_private']
        backend_poll = select.poll()

        def finish_teardown(timeout):
            # Keep the backend alive until the guard starts the blocking wait after the core exits.
            if timeout > 0:
                self.assertTrue(select.select([old_core_fd], [], [], 0)[0])
                backend.stdin.close()
            return backend_poll.poll(timeout)

        def check_publication(path, contents):
            if path == self.record and len(contents.splitlines()) == 2:
                self.assertTrue(select.select([backend_fd], [], [], 0)[0],
                                'the replacement published its core before the backend exited')
            write_private(path, contents)

        waiter = Mock(wraps=backend_poll)
        waiter.poll.side_effect = finish_teardown
        with (patch.dict(write_private.__globals__, write_private=check_publication),
              patch.object(select, 'poll', side_effect=[select.poll(), waiter])):
            self.assertEqual(self.launch(), 0)
        self.assertTrue(self.started.exists())
        self.assertEqual(backend.wait(timeout=5), 0)

    def test_takeover_starts_after_bound_without_signalling_live_backend(self):
        self.orphan_core()
        backend = self.start_backend()
        begin = time.monotonic()
        with patch.object(signal, 'pidfd_send_signal', wraps=signal.pidfd_send_signal) as send:
            self.assertEqual(self.launch(), 0)
        self.assertGreaterEqual(time.monotonic() - begin, self.launcher['BACKEND_EXIT_TIMEOUT'])
        self.assertEqual([call.args[1] for call in send.call_args_list], [signal.SIGTERM])
        self.assertIsNone(backend.poll())
        self.assertTrue(self.started.exists())

    def test_takeover_without_backend_does_not_wait(self):
        self.orphan_core()
        self.show_process(os.getpid())
        waiter = Mock(wraps=select.poll())
        with patch.object(select, 'poll', side_effect=[select.poll(), waiter]):
            self.assertEqual(self.launch(), 0)
        self.assertFalse(any(call.args[0] > 0 for call in waiter.poll.call_args_list))
        self.assertTrue(self.started.exists())

    def test_launch_without_takeover_does_not_wait_for_backend(self):
        backend = self.start_backend()
        with patch.object(select, 'poll', wraps=select.poll) as poll:
            self.assertEqual(self.launch(), 0)
        poll.assert_not_called()
        self.assertIsNone(backend.poll())
        self.assertTrue(self.started.exists())

    def test_ended_core_and_reused_pid_allow_launch_without_signalling(self):
        other = subprocess.Popen([sys.executable, '-I', '-c', 'import time; time.sleep(60)'])
        self.addCleanup(self.stop_child, other)
        pid, start = self.identity(other.pid).split()
        with patch.object(signal, 'pidfd_send_signal') as send:
            # A matching live line 1 is ignored even while the lock is free.
            self.write_record(self.identity(other.pid) + f'{pid} {int(start) - 1}\n')
            self.assertEqual(self.launch(), 0)
            self.assertIsNone(other.poll())
            self.stop_child(other)
            self.write_record(self.identity(os.getpid()) + f'{pid} {start}\n')
            self.assertEqual(self.launch(), 0)
            send.assert_not_called()

    def test_pid_reused_as_thread_allows_launch_without_signalling(self):
        other = subprocess.Popen(
            [sys.executable, '-I', '-c', 'from threading import Event, Thread, get_native_id\n'
             'def run():\n'
             '    print(get_native_id(), flush=True)\n'
             '    Event().wait()\n'
             'Thread(target=run).start()'], stdout=subprocess.PIPE, text=True)
        self.addCleanup(self.stop_child, other)
        with other.stdout:
            self.assertTrue(select.select([other.stdout], [], [], 5)[0], 'the thread did not report its ID')
            tid = int(other.stdout.readline())
        self.assertNotEqual(tid, other.pid)
        thread = self.identity(tid)
        answer = self.pidfd_open_error(tid)
        if answer == errno.EINVAL:
            self.skipTest('pidfd_open answers EINVAL on this kernel for a thread that is not a group leader; '
                          "the guard expects ENOENT, as the image's kernel answers")
        self.assertEqual(answer, errno.ENOENT, "pidfd_open's answer for a thread that is not a group leader")
        self.write_record(self.identity(os.getpid()) + thread)

        with patch.object(signal, 'pidfd_send_signal') as send:
            self.assertEqual(self.launch(), 0)
            send.assert_not_called()
        self.assertTrue(self.started.exists())
        self.assertIsNone(other.poll())
        self.assertEqual(self.identity(tid), thread)

    def test_bad_runtime_directory_refuses_before_locking(self):
        link = self.root / 'linked-run'
        link.symlink_to(self.runtime, target_is_directory=True)
        public = self.root / 'public-run'
        public.mkdir()
        public.chmod(0o755)
        regular = self.root / 'file-run'
        regular.touch()
        for runtime, uid in (
            ('', os.getuid()),
            (os.path.relpath(self.runtime), os.getuid()),
            (link, os.getuid()),
            (public, os.getuid()),
            (regular, os.getuid()),
            (self.root / 'missing-run', os.getuid()),
            (self.runtime, os.getuid() + 1),
        ):
            with (self.subTest(runtime=runtime, uid=uid),
                  patch.dict(os.environ, XDG_RUNTIME_DIR=str(runtime)),
                  patch.object(os, 'getuid', return_value=uid),
                  patch.object(fcntl, 'flock') as flock):
                with self.assertRaisesRegex((OSError, ValueError), 'Deskflow needs a private runtime directory'):
                    self.launch()
                flock.assert_not_called()
                self.assertFalse(self.started.exists())
        self.assertFalse((self.runtime / 'aresos-deskflow.lock').exists())
        self.assertFalse((public / 'aresos-deskflow.lock').exists())

    def test_non_private_or_malformed_record_refuses_launch(self):
        line = self.identity(os.getpid())
        for kind, body, mode in (
            ('symlink', line, 0o600),
            ('public', line, 0o644),
            ('too long', f'{"1" * 128} 1\n', 0o600),
            ('three lines', line * 3, 0o600),
            ('not numbers', 'pid start\n', 0o600),
            ('empty', '', 0o600),
            ('bad second line', line + '1 2 3\n', 0o600),
        ):
            with self.subTest(kind=kind):
                target = self.root / 'symlink-target' if kind == 'symlink' else self.record
                target.write_text(body)
                target.chmod(mode)
                if kind == 'symlink':
                    self.record.symlink_to(target)
                before = self.record.lstat()
                try:
                    with self.assertRaisesRegex((OSError, ValueError),
                                                r'Log out and in again, then open Deskflow\.$') as refusal:
                        self.launch()
                    self.assertIsInstance(refusal.exception.__cause__, (OSError, ValueError))
                    self.assertFalse(self.started.exists())
                    self.assertEqual(target.read_text(), body)
                    self.assertEqual(self.record.lstat().st_ino, before.st_ino)
                    self.assertEqual(self.record.lstat().st_mode, before.st_mode)
                    if kind == 'symlink':
                        self.assertEqual(self.record.readlink(), target)
                finally:
                    self.record.unlink(missing_ok=True)

    def test_a_second_guarded_launch_does_not_touch_the_running_core(self):
        with (self.runtime / 'aresos-deskflow.lock').open('w') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            with patch.dict(self.launcher['main'].__globals__, take_over=Mock()) as guard:
                self.assertEqual(self.launch(), 0)
                guard['take_over'].assert_not_called()
                with self.assertRaisesRegex(ValueError, 'already running'):
                    self.launcher['main'](['--enroll'], core=str(self.core), sharing_on=lambda: True,
                                          backend=self.backend)
                guard['take_over'].assert_not_called()
        self.assertFalse(self.started.exists())
        self.assertFalse(self.report.exists())

    def test_live_core_after_both_signals_refuses_launch(self):
        self.orphan_core()
        before = self.record.read_bytes()
        with patch.object(signal, 'pidfd_send_signal') as send:
            with self.assertRaisesRegex(OSError, 'could not be stopped.*Log out and in again, then open Deskflow'):
                self.launch()
        self.assertEqual([call.args[1] for call in send.call_args_list], [signal.SIGTERM, signal.SIGKILL])
        self.assertFalse(self.started.exists())
        self.assertEqual(self.record.read_bytes(), before)

    def test_takeover_protects_the_settings_of_the_new_core(self):
        with (self.source / 'Deskflow.conf').open('a') as settings:
            settings.write('[core]\ncomputerName=desk\n')
        self.orphan_core()
        self.assertEqual(self.launch(), 0)
        report = json.loads(self.report.read_text())
        settings = ConfigParser(delimiters=('=',), interpolation=None)
        settings.optionxform = str
        settings.read_string(report['settings'])
        # The same from the real QSettings and from the stand-in.
        self.assertEqual({section: dict(settings[section]) for section in settings.sections()}, {
            'core': {'computerName': 'desk'}, 'log': {'toFile': 'false'},
            'security': {'checkPeerFingerprints': 'true', 'tlsEnabled': 'true'}})
        self.assertEqual(report['trust_at_start'], OLD + '\n', 'the new core trusts the Mac the owner paired')

    def test_exit_leaves_a_replacement_record(self):
        replacement = '1 1\n2 2\n'
        serve = self.launcher['serve']

        def replace_before_exit(*args):
            code = serve(*args)
            self.assertEqual(len(self.record.read_text().splitlines()), 2)
            self.write_record(replacement)
            return code

        with patch.dict(serve.__globals__, serve=replace_before_exit):
            self.assertEqual(self.launch(), 0)
        self.assertEqual(self.record.read_text(), replacement)

    def test_takeover_cleans_leftover_profiles_without_following_symlinks(self):
        self.orphan_core()
        old_profile, = self.runtime.glob('aresos-deskflow-*/Deskflow')
        unrelated = self.runtime / 'unrelated'
        unrelated.mkdir()
        keep = unrelated / 'keep'
        keep.touch()
        link = self.runtime / 'aresos-deskflow-linked'
        link.symlink_to(unrelated, target_is_directory=True)
        (old_profile / 'linked').symlink_to(unrelated, target_is_directory=True)
        other = self.runtime / 'aresos-deskflow-other'
        other.mkdir()
        (other / 'keep').touch()
        regular = self.runtime / 'aresos-deskflow-file'
        regular.touch()

        self.assertEqual(self.launch(), 0)
        self.assertFalse(old_profile.parent.exists())
        self.assertFalse(other.exists())
        self.assertTrue(regular.is_file())
        self.assertEqual(link.readlink(), unrelated)
        self.assertTrue(keep.exists())


class QtStandInTest(unittest.TestCase):
    def qt_modules(self):
        return {name: module for name, module in sys.modules.items() if name.split('.')[0] == 'PySide6'}

    def test_stand_in_is_gone_once_the_guard_is_loaded(self):
        before = self.qt_modules()
        guard = load_guard(LAUNCHER, qt_missing=True)
        self.assertIs(guard['QSettings'], deskflow_guard.QSettings)
        self.assertEqual(self.qt_modules(), before)
        with tempfile.TemporaryDirectory() as root:
            broken = Path(root) / 'guard'
            broken.write_text('from PySide6.QtCore import QSettings, QProcess\n')
            with self.assertRaisesRegex(ImportError, 'QProcess'):
                load_guard(broken, qt_missing=True)
        self.assertEqual(self.qt_modules(), before)

    def test_a_dialog_on_the_stand_in_fails(self):
        guard = load_guard(LAUNCHER, qt_missing=True)
        with self.assertRaisesRegex(AssertionError, 'QApplication.instance, which a takeover launch must never reach'):
            guard['ask'](MAC, None)
        with self.assertRaisesRegex(AssertionError, r'QMessageBox\(\), which a takeover launch must never reach'):
            guard['QMessageBox']()


class LoginTest(unittest.TestCase):
    def test_off_does_not_even_load_the_hub_catalogue(self):
        login = runpy.run_path(str(LOGIN))
        with patch('runpy.run_path', return_value={'sharing_on': lambda: False}) as load:
            login['main']()
        load.assert_called_once_with('/usr/libexec/aresos-input-sharing-set')

    def test_on_uses_the_hub_scope_and_exact_guarded_executable(self):
        login = runpy.run_path(str(LOGIN))
        app = Mock(source='image', argv=login['GUARDED'])
        launcher = Mock()
        launcher.command.return_value = ['/usr/bin/systemd-run', '--scope', *app.argv]
        launcher.working_directory.return_value = '/fixture'
        shell = {'REGISTRY': '/registry', 'load_catalogue': Mock(return_value=({login['APP_ID']: app}, None)),
                 'resolve': Mock(return_value=(list(app.argv), '~', None)),
                 'ScopeLauncher': Mock(return_value=launcher)}
        with (patch('runpy.run_path', side_effect=({'sharing_on': lambda: True}, shell)),
              patch('os.chdir') as chdir, patch('os.execve') as execve):
            login['main']()
        self.assertEqual(launcher.command.call_args.args[:2], (app, list(app.argv)))
        self.assertRegex(launcher.command.call_args.args[2], r'^[0-9a-f]{16}$')
        chdir.assert_called_once_with('/fixture')
        execve.assert_called_once_with('/usr/bin/systemd-run', launcher.command.return_value,
                                        launcher.environment.return_value)

    def test_enrollment_requires_the_same_sharing_gate(self):
        login = runpy.run_path(str(LOGIN))
        with patch('runpy.run_path', return_value={'sharing_on': lambda: False}) as load:
            login['main'](['--enroll'])
        load.assert_called_once_with('/usr/libexec/aresos-input-sharing-set')


if __name__ == '__main__':
    unittest.main()
