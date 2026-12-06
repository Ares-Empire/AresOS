"""Package 25, the guardian: the supervisor's state machine with FakeRunner (brief sections 1, 2 and 4).

Step 1 covers section 1: the lifecycle channel's gate, the hello, what counts as saved, one request in flight and
one waiting, and each caller's own deadline. Step 2 covers section 2, the one stop routine, driven as the socket op
`stop` drives it. Step 3 covers 3.2 and 3.3: the session ending under the supervisor (a signal, labwc), `restart`
and `logout`. Step 4 covers 3.4: when the screens go black and when the black screen ends, and the lid block.
Step 5 covers section 4, package 48's leftovers: world folders that are moved aside or named. Every folder a test
makes, moves or reads is in its own temporary home. The window-close test starts only an isolated Bash.
"""
import ast
import configparser
import contextlib
import fcntl
import io
import itertools
import json
import logging
import os
import pathlib
import re
import runpy
import shutil
import signal
import subprocess
import tempfile
import time
import types
import unittest
from unittest import mock

import test_aresos_desktop as base

desktop, wrapper = base.desktop, base.wrapper
ROOT = base.ROOT
GATE = 'ARESOS_DESKTOP_LIFECYCLE'
DATED = 'AresHub-2026-11-19'


# The keys of desktop.json that release R28's supervisor reads and writes, frozen here: R28 reads the file after a
# rollback (`previous`), so the file stays schema 1 and every later key is optional (brief 2.3).
R28_KEYS = ('schema', 'latched', 'reason', 'detail', 'consecutive', 'failures', 'hub_seen', 'accounted',
            'disposition', 'unresolved')


def r28_load(data):
    """What R28's Persisted.load makes of a desktop.json, key by key (frozen with the list above)."""
    assert isinstance(data, dict) and data.get('schema') == 1
    return dict(latched=bool(data.get('latched')), reason=data.get('reason'), detail=str(data.get('detail', '')),
                consecutive=int(data.get('consecutive', 0)),
                failures=[float(t) for t in data.get('failures', []) if isinstance(t, (int, float))],
                hub_seen=bool(data.get('hub_seen')),
                accounted=data.get('accounted') if isinstance(data.get('accounted'), str) else None,
                disposition=data.get('disposition') if isinstance(data.get('disposition'), dict) else None,
                unresolved=data.get('unresolved') if isinstance(data.get('unresolved'), dict) else None)


# The optional keys release R29 knows besides R28's, frozen here for the way back (docs/design/GATE-2-OFF.md 4).
R29_OPTIONAL = ('stop', 'first_home')


def r29_load(data):
    """What R29's Persisted.load makes of a desktop.json."""
    return dict(r28_load(data), **{key: data.get(key) if isinstance(data.get(key), dict) else None
                                   for key in R29_OPTIONAL})


def r29_save(state):
    """The desktop.json R29 writes: schema 1, its own keys, and the optional ones it has."""
    return dict(schema=1, **{key: state[key] for key in R28_KEYS[1:]},
                **{key: state[key] for key in R29_OPTIONAL if state[key] is not None})


class StopRunner(base.FakeRunner):
    """FakeRunner with what a stop needs: systemd's word on a shutdown, and SIGTERM through the watched pidfd."""

    def __init__(self):
        super().__init__()
        self.system = None  # True: the system is stopping; False: clearly not; None: no clear answer
        self.shutdown_checked = None
        self.signals = []
        # The session's labwc (3.2): what watching it comes to, each (pid, runtime folder) asked for, and every
        # SIGTERM sent through its pidfd.
        self.labwc = 'watched'
        self.labwc_watches = []
        self.labwc_signals = 0
        # The black screen and the lid block (3.4): each start's limit, whether one is up, and the kill time each
        # stop was given. An error to raise stands for a program that cannot be started.
        self.blacks, self.black_up, self.black_stops, self.black_error = [], False, [], None
        self.lid_blocks, self.lid_up, self.lid_stops, self.lid_error = [], False, [], None
        self.behind_black = []  # for each message window: whether the black screen was up when it opened
        self.visible_view = None

    def show_view(self, text):
        self.behind_black.append(self.black_up)
        super().show_view(text)
        self.visible_view = text

    def close_view(self, wait=False):
        super().close_view(wait)
        self.visible_view = None

    def start_black(self, limit):
        if self.black_error is not None:
            raise self.black_error
        self.blacks.append(limit)
        self.black_up = True

    def stop_black(self, kill_at):
        running, self.black_up = self.black_up, False
        if running:
            self.black_stops.append(kill_at)
        return running

    def start_lid_block(self, limit):
        if self.lid_error is not None:
            raise self.lid_error
        self.lid_blocks.append(limit)
        self.lid_up = True

    def stop_lid_block(self, kill_at):
        running, self.lid_up = self.lid_up, False
        if running:
            self.lid_stops.append(kill_at)
        return running

    def system_stopping(self, timeout=desktop.SYSTEM_STATE_WAIT):
        return self.system

    def start_shutdown_check(self):
        if self.shutdown_checked is None:
            return False
        self.shutdown_checked(self.system)
        return True

    def cancel_shutdown_check(self):
        pass

    def watch_labwc(self, pid, runtime):
        self.labwc_watches.append((pid, runtime))
        return self.labwc

    def signal_labwc(self):
        self.labwc_signals += 1
        return True

    def signal_jvm(self):
        self.signals.append('SIGTERM')
        return True


class FakePeer:
    """A connection as the supervisor sees it: a PID and a uid, lines it takes (or not), and whether it is closed."""

    def __init__(self, pid, uid=None, takes=True):
        self.pid = pid
        self.uid = os.getuid() if uid is None else uid
        self.takes = takes
        self.sent = []
        self.closed = False

    def send(self, message):
        if self.closed or not self.takes:
            return False
        self.sent.append(message)
        return True

    def close(self):
        self.closed = True


class GuardianBase(base.Base):
    def setUp(self):
        super().setUp()
        self.runner = StopRunner()
        desktop.provision(self.paths, self.lock)
        base.make_world(self.paths, self.lock)

    def game(self):
        """A supervisor whose hub launch runs a game: (supervisor, the game's PID). Each call starts from a session
        with nothing running, so one test can go through several cases."""
        self.runner = StopRunner()
        for path in (self.paths.runtime_file, self.paths.stop_block):
            pathlib.Path(path).unlink(missing_ok=True)
        sup = self.supervisor()
        sup.start()
        pid, _ = self.run_game(sup)
        return sup, pid

    def hello(self, sup, **changes):
        message = {'op': 'lifecycle_hello', 'major': 1, 'minor': 0, 'instance': sup.instance,
                   'nonce': sup.launch.nonce if sup.launch else 'none', 'capabilities': ['save_world']}
        message.update(changes)
        return {key: value for key, value in message.items() if value is not ...}

    def connected(self):
        """(supervisor, game PID, its accepted lifecycle peer)."""
        sup, pid = self.game()
        peer = FakePeer(pid)
        self.assertTrue(sup.on_lifecycle_hello(peer, self.hello(sup)))
        return sup, pid, peer

    def ask(self, sup, reason='manual', wait=None):
        """One caller: the list its result lands in."""
        results = []
        sup.request_save(reason, results.append, wait)
        return results

    @staticmethod
    def saved(ident, world='AresHub', **changes):
        answer = {'op': 'world_saved', 'id': ident, 'ok': True, 'ms': 12, 'world': {'id': world, 'desktop': True}}
        answer.update(changes)
        return answer

    @staticmethod
    def refused(ident, reason):
        return {'op': 'world_saved', 'id': ident, 'ok': False, 'reason': reason}

    def save_deadlines(self, sup):
        """The callers' deadlines the supervisor still waits for."""
        return [at for at, action in sup.pending() if action == sup.save_timed_out]

    def dated_world(self, name=DATED, **changes):
        return base.make_world(self.paths, dict(self.lock, world=name), **changes)


class PinsTest(GuardianBase):
    def cold(self):
        sup = self.supervisor(environ={'HOME': self.paths.home, 'XDG_RUNTIME_DIR': self.paths.runtime,
                                       'LABWC_PID': '77'})
        sup.lock = None
        return sup

    @contextlib.contextmanager
    def bad_pins(self, fault):
        path = pathlib.Path(self.paths.share, desktop.LOCK_NAME)
        original = path.read_bytes()
        path.unlink()
        if fault == 'unreadable':
            path.mkdir()
        elif fault == 'malformed':
            path.write_text('{')
        elif fault == 'wrong shape':
            path.write_text('[]')
        elif fault == 'incomplete':
            path.write_text('{"schema": 1}')
        try:
            yield
        finally:
            if path.is_dir():
                path.rmdir()
            path.write_bytes(original)

    def test_broken_pin_file_shapes_refuse_start(self):
        cases = (
            (None, [], 'must be a JSON object'),
            ('schema', 2, 'unknown desktop lock schema'),
            ('instance', '..', 'no valid instance name'),
            ('world', 'two/parts', 'no valid world name'),
            ('java', [], 'no valid Java path'),
            ('java.path', 1, 'no valid Java path'),
            ('java.path', 'bin/java', 'no valid Java path'),
            ('java.path', '/usr/bin/java\0', 'no valid Java path'),
            ('minecraft', 26, 'no valid Minecraft or Fabric Loader version data'),
            ('fabric_loader', [], 'no valid Minecraft or Fabric Loader version data'),
            ('fabric_loader.version', None, 'no valid Minecraft or Fabric Loader version data'),
            ('fabric_loader.main_class', None, 'no valid Minecraft or Fabric Loader version data'),
            ('fabric_loader.libraries', {}, 'invalid entries for name, url, sha256'),
            ('fabric_loader.libraries.0', 'not an object', 'invalid entries for name, url, sha256'),
            ('fabric_loader.libraries.0.sha256', 0, 'invalid entries for name, url, sha256'),
            ('mods.0.file', 0, 'invalid entries for file, sha256'),
            ('mods.0.file', '../mod.jar', 'invalid file name'),
            ('components.0.uid', 0, 'invalid entries for file, sha256, uid, version'),
            ('components.0.file', '../component.json', 'invalid file name'),
            ('components.0.uid', 'example.other', 'missing Minecraft or LWJGL component pins'),
            ('world', 'home\ud800', 'surrogates not allowed'),
            ('fabric_loader.libraries.0.url', 'https://example.test/\ud800.jar', 'surrogates not allowed'),
        )
        path = pathlib.Path(self.paths.share, desktop.LOCK_NAME)
        original = path.read_text()
        for key, value, why in cases:
            with self.subTest(key=key, value=value):
                pins = json.loads(original)
                if key is None:
                    pins = value
                else:
                    parent = pins
                    *parts, leaf = (int(part) if part.isdecimal() else part for part in key.split('.'))
                    for part in parts:
                        parent = parent[part]
                    parent[leaf] = value
                path.write_text(json.dumps(pins))
                with self.assertRaisesRegex(ValueError, why):
                    desktop.load_lock(self.paths.share)
                self.assert_pin_start_refused(why)

        pins = json.loads(original)
        library = pins['fabric_loader']['libraries'][0]
        # library_file checks the full artifact against the URL basename. A NUL can pass
        # that check but is invalid in the resulting path component.
        library.update(name='group:bad\0artifact:1', url='https://example.test/bad\0artifact-1.jar')
        path.write_text(json.dumps(pins))
        with self.assertRaisesRegex(ValueError, 'invalid library file name'):
            desktop.load_lock(self.paths.share)
        self.assert_pin_start_refused('invalid library file name')

        # The C decoder on Python 3.14 is limited by the native stack.
        depth = 100_000
        path.write_text('[' * depth + '0' + ']' * depth)
        with self.assertRaises(RecursionError):
            desktop.load_lock(self.paths.share)
        self.assert_pin_start_refused(f'could not read {desktop.LOCK_NAME}')

        pins = json.loads(original)
        pins['world'] = 'Home \U0001f3e0'
        path.write_text(json.dumps(pins))
        self.assertEqual(desktop.load_lock(self.paths.share), pins)

    def assert_pin_start_refused(self, why):
        pathlib.Path(self.paths.state_file).unlink(missing_ok=True)
        sup = self.cold()
        sup.begin()
        self.assertEqual((sup.state, sup.reason, self.stored()['reason']), ('RECOVERY', 'inputs', 'inputs'))
        self.assertIn(why, self.stored()['detail'])
        self.assertEqual(self.runner.prisms, [])

    def test_boot_settles_and_answers_without_reading_pins_before_door_one(self):
        sup = self.cold()
        begin = sup.begin
        with mock.patch.object(desktop, 'load_lock', wraps=desktop.load_lock) as read:
            def at_door(**kwargs):
                read.assert_not_called()
                self.assertTrue(self.runner.helper_alive)
                self.assertTrue(self.runner.labwc_watches)
                self.assertTrue(self.runner.home_steps)
                self.assertFalse(sup.left_open)
                self.assertEqual(self.runner.covers, [])
                return begin(**kwargs)

            with mock.patch.object(sup, 'begin', side_effect=at_door):
                sup.start()
            read.assert_called_once_with(self.paths.share)
        self.assertEqual((len(self.runner.prisms), self.runner.covers), (1, [False]))

    def test_cold_status_and_save_need_no_pin_or_world_reads(self):
        sup = self.cold()
        sup.set_latch('world_missing')
        sup.enter(desktop.RECOVERY, 'world_missing')
        with mock.patch.object(desktop, 'load_lock', side_effect=AssertionError('read pins')), \
                mock.patch.object(desktop, 'dated_homes', side_effect=AssertionError('listed worlds')):
            status = sup.status()
            self.assertEqual((status['state'], status['latched'], status['leftovers']), ('RECOVERY', True, []))
            self.assertIn('home folder', status['message'])
            self.assertNotIn(self.lock['world'], status['message'])
            with mock.patch.object(sup, 'active_world', side_effect=AssertionError('resolved world name')):
                self.assertEqual(self.ask(sup), [desktop.SaveResult('no_channel', None)])

    def test_rest_keeps_pins_cold_for_quit_shutdown_stop_game_and_handoff(self):
        for case in ('quit', 'shutdown', 'stop', 'game', 'handoff'):
            with self.subTest(case=case):
                sup = self.cold()
                sup.choose(desktop.CLOSED)
                if case != 'quit':
                    sup.set_latch('world_missing')
                if case == 'shutdown':
                    sup.session_over = 'SIGTERM'
                elif case == 'stop':
                    sup.stop = object()
                    sup.enter(desktop.STOPPING, 'stop')
                elif case in ('game', 'handoff'):
                    sup.launch = desktop.Launch(id='live', nonce='nonce', mode='hub', started=self.now[0],
                                                accepted=True, reported=case == 'game',
                                                jvm_pid=123 if case == 'game' else None)
                with mock.patch.object(desktop, 'load_lock', side_effect=AssertionError('read pins')):
                    sup.rest()
                self.assertEqual(sup.reason, {'quit': 'quit', 'shutdown': 'session', 'stop': 'stop'}.get(case))

    def test_cold_folder_commands_read_pins_before_any_folder_check(self):
        for command in ('forget_hub', 'use_home'):
            with self.subTest(command=command):
                sup = self.cold()
                sup.set_latch('world_missing', 'original detail')
                sup.keep()
                before = self.stored()
                args = (DATED,) if command == 'use_home' else ()
                with self.bad_pins('unreadable'), \
                        mock.patch.object(desktop, 'dated_home', side_effect=AssertionError('checked name')), \
                        mock.patch.object(desktop, 'dated_homes', side_effect=AssertionError('listed worlds')), \
                        mock.patch.object(desktop, 'check_world', side_effect=AssertionError('checked world')), \
                        mock.patch.object(desktop, 'take_desktop_lock', side_effect=AssertionError('took lock')):
                    ok, message = getattr(sup, command)(*args)
                self.assertFalse(ok)
                self.assertIn(f'could not read {desktop.LOCK_NAME}', message)
                self.assertEqual((sup.persisted.reason, sup.persisted.detail), ('world_missing', 'original detail'))
                self.assertEqual(self.stored(), before)

    def test_cold_folder_commands_work_without_retry_when_pins_can_be_read(self):
        world = pathlib.Path(self.paths.worlds, self.lock['world'])
        archive = self.dated_world(DATED + '_10-00-00-000')
        shutil.rmtree(world)
        sup = self.cold()
        self.assertTrue(sup.use_home(archive.name)[0])
        self.assertTrue(world.is_dir())
        world.rename(archive)
        sup = self.cold()
        sup.persisted.hub_seen = True
        sup.set_latch('world_missing')
        self.assertTrue(sup.forget_hub()[0])
        self.assertFalse(sup.persisted.latched)
        self.assertTrue(archive.is_dir())
        self.assertEqual(self.runner.prisms, [])

    def test_reboot_restores_missing_home_window_and_its_use_home_command(self):
        world = pathlib.Path(self.paths.worlds, self.lock['world'])
        archive = world.with_name(DATED + '_10-00-00-000')
        world.rename(archive)
        first = self.supervisor()
        first.persisted.hub_seen = True
        first.start()
        self.assertEqual(first.reason, 'world_missing')
        pathlib.Path(self.paths.runtime_file).unlink()

        with self.bad_pins('unreadable'), mock.patch.object(desktop, 'load_lock', wraps=desktop.load_lock) as read:
            broken = self.cold()
            broken.start()
            read.assert_called_once()
            self.assertEqual((broken.reason, broken.detail), (first.reason, first.detail))
            text = self.runner.views[-1]
            self.assertNotIn(self.lock['world'], text)
            self.assertIn('could not check for dated homes', text)

        again = self.cold()
        again.start()
        self.assertEqual((again.reason, self.runner.prisms), ('world_missing', []))
        self.assertEqual(self.runner.views[-1], first.message())
        self.assertIn(f'aresos-desktop use-home {archive.name}', self.runner.views[-1])
        self.assertTrue(again.use_home(archive.name)[0])
        self.assertTrue(again.persisted.latched)
        self.assertTrue(again.retry()[0])
        self.assertEqual((again.launch.mode, len(self.runner.prisms)), ('hub', 1))

    def test_reboot_restores_instance_window_and_reset_then_retry(self):
        root = pathlib.Path(self.paths.instance(self.lock['instance']))
        (root / 'instance.cfg').unlink()
        first = self.supervisor()
        first.start()
        self.assertEqual(first.reason, 'instance')
        pathlib.Path(self.paths.runtime_file).unlink()
        again = self.cold()
        again.start()
        self.assertIsNotNone(again.lock)
        self.assertEqual(self.runner.views[-1], first.message())
        self.assertIn('aresos-desktop reset-instance', self.runner.views[-1])
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(desktop.reset_instance(self.paths), 0)
        self.assertTrue(again.retry()[0])
        self.assertEqual((again.launch.mode, len(self.runner.prisms)), ('hub', 1))

    def test_door_one_latches_bad_pins_and_a_repaired_file_still_needs_retry(self):
        hint = 'Once an AresOS update or a rollback has repaired them, type retry.'
        for fault in ('missing', 'unreadable', 'malformed', 'wrong shape', 'incomplete'):
            with self.subTest(fault=fault):
                pathlib.Path(self.paths.state_file).unlink(missing_ok=True)
                pathlib.Path(self.paths.runtime_file).unlink(missing_ok=True)
                starts, covers, views = len(self.runner.prisms), len(self.runner.covers), len(self.runner.views)
                with self.bad_pins(fault):
                    sup = self.cold()
                    sup.start()
                    self.assertEqual((sup.state, sup.reason, self.stored()['reason']),
                                     ('RECOVERY', 'inputs', 'inputs'))
                    self.assertIn(desktop.LOCK_NAME, sup.status()['message'])
                    self.assertEqual(sup.status()['message'].count('retry'), 1)
                    self.assertTrue(sup.status()['message'].rstrip().endswith(hint))
                    self.assertTrue(r29_load(self.stored())['detail'].endswith(hint))
                    self.assertEqual((len(self.runner.prisms), len(self.runner.covers), len(self.runner.views)),
                                     (starts, covers, views + 1))
                again = self.cold()
                with mock.patch.object(desktop, 'load_lock', wraps=desktop.load_lock) as read:
                    again.start()
                    self.assertFalse(again.on_jvm_start(self.jvm_request())[0])
                    self.assertEqual((again.reason, len(self.runner.prisms)), ('inputs', starts))
                    message = again.status()['message']
                    self.assertIn('at the last start attempt', message)
                    self.assertEqual(message.count('retry'), 1)
                    self.assertTrue(message.rstrip().endswith(hint))
                    read.assert_called_once()
                    self.assertTrue(again.retry()[0])
                    read.assert_called_once()
                    self.assertEqual(len(self.runner.prisms), starts + 1)

    def test_door_one_checks_the_guard_and_free_lock_before_reading_pins(self):
        for guard, held, ending, reason in ((False, False, False, 'guard'), (True, True, False, 'locked'),
                                            (True, False, True, 'session')):
            with self.subTest(reason=reason):
                sup = self.cold()
                self.runner.guard, self.runner.lock_held = (guard, 'fixture'), held
                sup.labwc_gone = ending
                with mock.patch.object(desktop, 'load_lock') as read:
                    sup.begin()
                    read.assert_not_called()
                self.assertEqual(sup.reason, reason)

    def test_door_two_checks_stop_shutdown_and_latch_before_a_cold_read(self):
        sup = self.cold()
        request = self.jvm_request()
        with mock.patch.object(desktop, 'load_lock') as read:
            sup.stop = object()
            self.assertFalse(sup.on_jvm_start(request)[0])
            sup.stop = None
            sup.block_kind, self.runner.system = desktop.UNCONFIRMED, None
            self.assertIn('cannot tell', sup.on_jvm_start(request)[1]['message'])
            sup.block_kind = None
            sup.set_latch('inputs')
            self.assertFalse(sup.on_jvm_start(request)[0])
            read.assert_not_called()

    def test_cold_door_two_reads_pins_once_and_checks_the_wrapper(self):
        sup = self.cold()
        with mock.patch.object(sup, 'begin'), mock.patch.object(desktop, 'load_lock', wraps=desktop.load_lock) as read:
            sup.start()
            self.assertFalse(sup.on_jvm_start(self.jvm_request(instance='another'))[0])
            self.assertIsNone(sup.launch)
            pid, _ = self.run_game(sup)
            self.assertEqual(sup.launch.jvm_pid, pid)
            read.assert_called_once()

    def test_cold_door_two_latches_a_read_error_without_accepting_java(self):
        sup = self.cold()
        with mock.patch.object(sup, 'begin'), self.bad_pins('missing'):
            sup.start()
            ok, reply = sup.on_jvm_start(self.jvm_request())
            self.assertFalse(ok)
            self.assertIn(desktop.LOCK_NAME, reply['message'])
            self.assertEqual((sup.reason, sup.launch, self.stored()['reason']), ('inputs', None, 'inputs'))
            self.assertTrue(self.stored()['detail'].endswith('type retry.'))

    def test_inputs_latch_without_a_saved_hint_also_explains_retry(self):
        sup = self.cold()
        sup.latch('inputs', 'A pinned jar was missing.')
        message = sup.status()['message']
        self.assertIn('A pinned jar was missing.', message)
        self.assertEqual(message.count('retry'), 1)
        self.assertTrue(message.rstrip().endswith('has repaired them, type retry.'))

    def test_cold_door_two_refuses_when_settling_a_java_latches_its_unexplained_end(self):
        old, pid = self.game()
        again = self.cold()
        again.start()
        self.assertIsNone(again.lock)
        self.runner.processes.pop(pid)
        again.on_jvm_gone()
        self.runner.lock_held = True
        ok, reply = again.on_jvm_start(self.jvm_request())
        self.assertFalse(ok)
        self.assertIn('in recovery', reply['message'])
        self.assertEqual((again.launch.id, again.reason, self.stored()['reason']),
                         (old.launch.id, 'killed', 'killed'))

    def test_cold_door_two_with_a_wrong_wrapper_rests_after_shutdown_is_disproved(self):
        sup = self.cold()
        with mock.patch.object(sup, 'begin'):
            sup.start()
        sup.block_admission('shutdown')
        sup.rest()
        self.assertEqual((sup.state, sup.lock), (desktop.STOPPING, None))
        self.runner.system = False
        ok, reply = sup.on_jvm_start(self.jvm_request(instance='another'))
        self.assertFalse(ok)
        self.assertIn(f'Only the {self.lock["instance"]} instance', reply['message'])
        self.assertEqual((sup.state, sup.block_kind, len(self.runner.prisms)), (desktop.STARTING, None, 1))
        self.assertFalse(sup.launch.accepted)

    def test_cold_door_two_accepts_after_the_late_explanation_lifts_its_latch(self):
        old, pid = self.game()
        launch = old.launch.id
        self.runner.processes.pop(pid)
        old.on_jvm_gone()
        self.advance(desktop.EXIT_REPORT_WAIT)
        old.tick()
        self.assertEqual(old.reason, 'killed')
        old.block_admission('shutdown')
        self.runner.system = True
        again = self.cold()
        again.start()
        self.assertEqual((again.state, again.lock), (desktop.STOPPING, None))
        self.write_record(launch=launch, status=1, pid=pid, ticks=pid * 7)
        self.runner.system = False
        self.runner.lock_held = True
        ok, reply = again.on_jvm_start(self.jvm_request())
        self.assertTrue(ok, reply)
        self.assertIsNone(self.stored()['unresolved'])
        self.assertEqual((again.status()['failures'], again.persisted.latched), (1, False))

    def test_a_wrong_wrapper_cannot_end_a_hand_off_while_the_pins_are_cold(self):
        old = self.supervisor()
        old.start()
        self.assertTrue(old.on_jvm_start(self.jvm_request())[0])
        self.runner.lock_held = True
        again = self.cold()
        again.start()
        self.assertTrue(again.in_handoff())
        self.assertIsNone(again.lock)
        ok, reply = again.on_jvm_start(self.jvm_request(instance='another'))
        self.assertFalse(ok)
        self.assertIn('Only the', reply['message'])
        self.assertEqual(again.launch.id, old.launch.id)
        self.assertTrue(again.in_handoff())

    def test_a_second_start_keeps_the_pins_cached_until_replacement(self):
        for fault in ('missing', 'unreadable', 'malformed'):
            with self.subTest(fault=fault):
                for path in (self.paths.runtime_file, self.paths.state_file):
                    pathlib.Path(path).unlink(missing_ok=True)
                sup = self.cold()
                sup.start()
                pid, _ = self.run_game(sup)
                self.end_game(sup, pid, 0)
                starts = len(self.runner.prisms)
                with self.bad_pins(fault), mock.patch.object(desktop, 'load_lock', wraps=desktop.load_lock) as read:
                    self.assertTrue(sup.retry()[0])
                    read.assert_not_called()
                    self.assertEqual(len(self.runner.prisms), starts + 1)
                    again = self.cold()
                    again.start()
                    read.assert_called_once()
                    self.assertEqual((again.reason, len(self.runner.prisms)), ('inputs', starts + 1))

    def test_an_adopted_java_can_save_or_report_ready_first(self):
        for first in ('save', 'ready'):
            with self.subTest(first=first):
                old, pid = self.game()
                again = self.cold()
                with mock.patch.object(desktop, 'load_lock', wraps=desktop.load_lock) as read:
                    again.start()
                    self.assertEqual(again.launch.id, old.launch.id)
                    read.assert_not_called()
                    peer = FakePeer(pid)
                    self.assertTrue(again.on_lifecycle_hello(peer, self.hello(again)))
                    if first == 'ready':
                        self.ready(again)
                    reply = self.ask(again)
                    again.on_lifecycle_message(peer, self.saved(1))
                    self.assertEqual(reply, [desktop.SaveResult('saved', self.lock['world'], ms=12)])
                    self.ready(again)
                    self.assertTrue(again.status()['ready'])
                    read.assert_called_once()

    def test_adopted_game_latch_restores_the_home_path_before_showing(self):
        old, pid = self.game()
        old.latch('world_damaged', 'The world failed its checks.')
        again = self.cold()
        again.start()
        self.assertEqual((again.status()['jvm_pid'], again.reason), (pid, 'world_damaged'))
        self.assertIn('/aresos/worlds/' + self.lock['world'], self.runner.views[-1])

    def test_adopted_game_slow_start_restores_minecraft_log_paths(self):
        _, pid = self.game()
        again = self.cold()
        again.start()
        self.assertIsNone(again.lock)
        self.advance(desktop.START_TIMEOUT)
        again.tick()
        self.assertEqual((again.status()['jvm_pid'], again.reason), (pid, 'slow_start'))
        self.assertIn('/logs/latest.log', self.runner.views[-1])
        self.assertIn('/crash-reports/', self.runner.views[-1])

    def test_cold_slow_start_names_retry_without_promising_to_close(self):
        _, pid = self.game()
        again = self.cold()
        with self.bad_pins('missing'):
            again.start()
            self.advance(desktop.START_TIMEOUT)
            again.tick()
            self.assertEqual((again.status()['jvm_pid'], again.reason), (pid, 'slow_start'))
            self.assertIn('retry', self.runner.views[-1])
            self.assertNotIn('by itself', self.runner.views[-1])
            self.assertTrue(again.retry()[0])
            self.assertIsNone(again.view)
            self.assertEqual(self.runner.signals, [])

    def test_bad_pins_leave_an_adopted_game_running_and_its_flush_unconfirmed(self):
        for fault, first in itertools.product(('missing', 'unreadable', 'malformed'), ('ready', 'save')):
            with self.subTest(fault=fault, first=first):
                old, pid = self.game()
                again = self.cold()
                with self.bad_pins(fault), mock.patch.object(desktop, 'load_lock', wraps=desktop.load_lock) as read:
                    again.start()
                    self.assertTrue(again.launch.adopted)
                    self.assertFalse(again.on_jvm_start(self.jvm_request())[0])
                    read.assert_not_called()
                    peer = FakePeer(pid)
                    self.assertTrue(again.on_lifecycle_hello(peer, self.hello(again)))
                    if first == 'ready':
                        self.ready(again)
                    replies = self.ask(again)
                    self.assertEqual(peer.sent[0]['op'], 'save_world')
                    again.on_lifecycle_message(peer, self.saved(1))
                    self.ready(again)
                    self.assertEqual((replies[0].result, replies[0].world), ('invalid', None))
                    self.assertIn('could not be checked', replies[0].detail)
                    self.assertEqual((again.launch.id, again.status()['jvm_pid'], again.status()['ready']),
                                     (old.launch.id, pid, False))
                    self.assertEqual(self.runner.signals, [])
                    stops = []
                    again.request_stop('stop', stops.append)
                    again.on_lifecycle_message(peer, self.saved(2))
                    again.tick()
                    self.assertEqual((stops[0]['result'], stops[0]['ok']), ('called_off', False))
                    read.assert_called_once()
                self.assertTrue(again.retry()[0])
                self.ready(again)
                self.assertTrue(again.status()['ready'])


class PictureTest(GuardianBase):
    def setUp(self):
        super().setUp()
        self.switch = self.root / 'world-switch'
        self.settings = pathlib.Path(self.paths.home, '.config/aresos/settings.json')
        self.settings.parent.mkdir(parents=True)

    def choose_picture(self):
        self.switch.touch()
        self.settings.write_text('{"version": 1, "home": "picture"}\n')

    def cold(self):
        sup = self.supervisor(environ={'HOME': self.paths.home, 'XDG_RUNTIME_DIR': self.paths.runtime,
                                       'LABWC_PID': '77'})
        sup.lock = None
        return sup

    def test_picture_boot_and_every_cold_start_route_need_no_minecraft(self):
        self.choose_picture()
        pathlib.Path(self.paths.share, desktop.LOCK_NAME).unlink()
        shutil.rmtree(self.paths.prism_data)
        shutil.rmtree(self.paths.worlds)
        desktop.Persisted(latched=True, reason='world_missing', detail='saved detail', hub_seen=True,
                          consecutive=2).save(self.paths.state_file)
        sup = self.cold()
        with contextlib.ExitStack() as checks:
            for name in ('load_lock', 'provision', 'verify_inputs', 'check_instance', 'check_world', 'dated_homes'):
                checks.enter_context(mock.patch.object(desktop, name, side_effect=AssertionError(name)))
            for name in ('guard_active', 'jvm_lock_state', 'start_prism'):
                checks.enter_context(mock.patch.object(self.runner, name, side_effect=AssertionError(name)))
            sup.start()
            status = sup.status()
            before = self.stored()
            self.assertEqual((status['state'], status['reason'], status['latched'], status['ready'],
                              status['leftovers'], status['jvm_pid'], status['launch'], status['message']),
                             ('OFF', 'off', True, False, [], None, None, 'Picture is your home.\n'))
            self.assertTrue(status['helper'])
            self.assertTrue(status['labwc'])
            self.assertTrue(self.runner.home_steps)
            self.assertEqual(self.runner.views, [])
            self.assertEqual(sup.helper_state(), (None, 'off', 'view'))
            self.assertEqual(self.runner.helper_packets[0][-1]['world'], 'off')

            for route in (sup.retry, sup.forget_hub, lambda: sup.on_jvm_start({})):
                with self.subTest(route=route):
                    ok, answer = route()
                    self.assertFalse(ok)
                    text = answer['message'] if isinstance(answer, dict) else answer
                    self.assertIn('Picture', text)
                    self.assertIn('Pick the Minecraft world', text)
                    self.assertEqual(sup.status(), status)
                    self.assertEqual(self.stored(), before)
            answers = []
            sup.request_stop('restart', answers.append)
            self.assertFalse(answers[0]['ok'])
            self.assertIn('Pick the Minecraft world', answers[0]['message'])
            ok, text = sup.use_home(DATED)
            self.assertFalse(ok)
            self.assertIn('home folder could not be checked', text)
            self.assertIn('Picture', text)
            self.assertEqual(self.ask(sup)[0].result, 'no_channel')
            self.assertFalse(sup.on_lifecycle_hello(FakePeer(4001), self.hello(sup)))
            self.assertFalse(sup.on_jvm_started(4000, 4001)[0])
            self.assertTrue(sup.request_search()['ok'])
            self.assertEqual(sup.owner_hides_cover(), 'No startup cover is up.')

            sup.retry_at = sup.lock_at = self.now[0]
            sup.tick()
            self.assertIsNone(sup.retry_at)
            self.assertIsNone(sup.lock_at)
            sup.begin_owed()
            restart = desktop.Stop('restart', 0, 0, 0)
            self.assertEqual(sup.start_again(restart), 'refused')
            self.assertIn('Picture', restart.note)
            self.assertEqual(sup.status(), status)
            self.assertEqual(self.stored(), before)
        self.assertFalse(pathlib.Path(self.paths.prism_data).exists())
        self.assertFalse(pathlib.Path(self.paths.worlds).exists())

    def test_settings_are_read_after_identity_once_and_only_with_the_switch(self):
        self.settings.write_text('{"version": 1, "home": "picture"}')
        old = self.cold()
        settings = desktop.runpy.run_path(self.settings_program)
        reader = mock.Mock(wraps=settings['load'])
        with mock.patch.object(desktop.runpy, 'run_path', return_value=dict(settings, load=reader)):
            old.start()
        reader.assert_not_called()
        self.assertEqual(old.state, 'STARTING')
        self.assertEqual(len(self.runner.prisms), 1)
        pid, _ = self.run_game(old)
        self.end_game(old, pid, 0)
        self.assertEqual((old.state, old.reason), ('RECOVERY', 'quit'))
        self.assertTrue(old.on_jvm_start(self.jvm_request())[0])
        old.on_jvm_failed(old.launch.id, desktop.End(1))
        self.assertEqual((old.state, old.reason), ('STARTING', 'restarting'))

        self.switch.touch()
        sup = self.cold()
        read_style = settings['load']

        def identified(file, *, report):
            self.assertIsNotNone(sup.login)
            return read_style(file, report=report)

        reader = mock.Mock(side_effect=identified)
        with mock.patch.object(desktop.runpy, 'run_path', return_value=dict(settings, load=reader)) as load:
            sup.start()
            self.settings.write_text('{"version": 1, "home": "minecraft"}')
            self.assertFalse(sup.retry()[0])
            sup.rest()
            self.assertEqual((sup.state, sup.reason), ('OFF', 'off'))
            load.assert_called_once_with(self.settings_program)
            reader.assert_called_once_with(self.settings, report=True)
        fresh = self.cold()
        fresh.start()
        self.assertEqual(fresh.state, 'STARTING')

    def test_missing_unknown_and_unreadable_settings_follow_minecraft(self):
        self.switch.touch()
        for data in (None, '{"version": 1}', '{"version": 1, "home": "video"}', '{', 'directory'):
            with self.subTest(data=data):
                if data == 'directory':
                    self.settings.unlink()
                    self.settings.mkdir()
                elif data is not None:
                    self.settings.write_text(data)
                sup = self.cold()
                sup.start()
                self.assertEqual((sup.home_style, sup.state), ('minecraft', 'STARTING'))

    def test_broken_settings_programs_leave_the_supervisor_running_with_minecraft(self):
        self.choose_picture()
        source = self.settings_program.read_text()
        for program, failure in ((None, 'FileNotFoundError'), ('', "KeyError('load')"),
                                 ('def (', 'SyntaxError'),
                                 (source + '\nload = lambda file, **kw: {}\n', "KeyError('home')"),
                                 (source + '\nload = lambda file, **kw: {"home": "video"}\n', 'unknown home style'),
                                 ('raise SystemExit(2)\n', 'SystemExit')):
            with self.subTest(failure=failure):
                if program is None:
                    self.settings_program.unlink()
                else:
                    self.settings_program.write_text(program)
                sup = self.cold()
                homes = len(self.runner.home_steps)
                with mock.patch.object(desktop.LOG, 'disabled', False), self.assertLogs(desktop.LOG) as logs:
                    sup.start()
                messages = [row for row in logs.output if 'cannot read the home style' in row]
                message, = messages
                self.assertIn(failure, message)
                self.assertEqual(len(message.splitlines()), 1)
                self.assertEqual((sup.home_style, sup.state), ('minecraft', 'STARTING'))
                self.assertTrue(sup.status()['helper'])
                self.assertTrue(sup.status()['labwc'])
                self.assertGreater(len(self.runner.home_steps), homes)
                self.assertEqual(self.settings.read_text(), '{"version": 1, "home": "picture"}\n')

    def test_without_the_switch_the_settings_program_is_never_run(self):
        self.choose_picture()
        self.switch.unlink()
        self.settings_program.write_text('raise SystemExit(2)\n')
        with mock.patch.object(desktop.runpy, 'run_path') as run:
            sup = self.cold()
            sup.start()
        run.assert_not_called()
        self.assertEqual((sup.home_style, sup.state), ('minecraft', 'STARTING'))

    def test_broken_settings_stderr_does_not_stop_startup(self):
        self.choose_picture()
        self.settings.write_text('{"version": 1, "home": "picture", "unknown": "entry"}')
        sup = self.cold()
        stderr = mock.Mock()
        stderr.write.side_effect = OSError('broken stderr')
        with (contextlib.redirect_stderr(stderr), mock.patch.object(desktop.LOG, 'disabled', False),
              self.assertLogs(desktop.LOG, 'WARNING') as logs):
            sup.start()
        message, = logs.output
        self.assertIn('broken stderr', message)
        self.assertEqual((sup.home_style, sup.state), ('minecraft', 'STARTING'))

    def test_picture_hides_every_latch_and_minecraft_shows_it_again(self):
        self.choose_picture()
        for reason in ('state', 'killed', 'crashes', 'unsaved', 'inputs', 'instance', 'world_missing',
                       'world_damaged'):
            with self.subTest(reason=reason):
                self.settings.write_text('{"version": 1, "home": "picture"}')
                desktop.Persisted(latched=True, reason=reason, detail='original fault', consecutive=3,
                                  hub_seen=True).save(self.paths.state_file)
                before = self.stored()
                picture = self.cold()
                picture.start()
                self.assertEqual((picture.state, picture.reason, picture.view), ('OFF', 'off', None))
                self.assertTrue(picture.status()['latched'])
                self.assertEqual(self.stored(), before)
                self.settings.write_text('{"version": 1, "home": "minecraft"}')
                minecraft = self.cold()
                minecraft.start()
                self.assertEqual((minecraft.state, minecraft.reason), ('RECOVERY', reason))
                self.assertIsNotNone(minecraft.view)
                self.assertEqual(self.stored(), before)
        self.assertEqual(self.runner.prisms, [])

    def test_picture_expires_this_logins_choice_and_window_or_deadline_and_keeps_accounting(self):
        windows = (('SETUP', 'setup_closed', None), ('AUTH_REQUIRED', 'sign-in', None),
                   ('RECOVERY', 'prism_failed', None), ('STARTING', 'restarting', 5))
        for state, reason, delay in windows:
            with self.subTest(state=state):
                self.switch.unlink(missing_ok=True)
                old = self.cold()
                old.start()
                launch = old.launch.id
                old.choose(desktop.CLOSED if delay is None else 'waits')
                old.remember(state, reason, delay=delay)
                old.persisted.accounted = 'previous'
                old.persisted.consecutive = 2
                old.save()
                self.choose_picture()
                sup = self.cold()
                sup.start()
                self.assertEqual((sup.state, sup.launch, sup.retry_at), ('OFF', None, None))
                self.assertIsNone(sup.read_runtime()['launch'])
                self.assertEqual((self.stored()['accounted'], self.stored()['consecutive']), ('previous', 2))
                self.assertIsNone(sup.persisted.disposition)
                self.assertIsNone(sup.persisted.choice)
                self.assertIsNone(desktop.Persisted.load(self.paths.state_file).choice)
                self.assertIsNone(desktop.Persisted.load(self.paths.state_file).disposition)
                before = self.stored()
                sup.on_prism_output(b'late output')
                sup.on_prism_exit(137)
                sup.on_jvm_failed(launch, desktop.End(1))
                sup.on_jvm_report(4001, 0, launch)
                self.advance(desktop.START_TIMEOUT + desktop.PRISM_GRACE)
                sup.tick()
                self.assertEqual((sup.state, sup.reason, self.stored()), ('OFF', 'off', before))
        self.assertEqual(len(self.runner.prisms), len(windows))

    def test_picture_preserves_foreign_records_and_session_end_outranks_off(self):
        self.choose_picture()
        foreign = dict(instance='another-session', labwc=[77, 456])
        records = desktop.Persisted(choice=dict(login=foreign, what=desktop.CLOSED),
                                    disposition=dict(login=foreign, state='STARTING', retry_after=self.wall[0]))
        records.save(self.paths.state_file)
        before = self.stored()
        self.runner.labwc = 'gone'
        sup = self.cold()
        sup.start()
        self.assertEqual((sup.state, sup.reason, sup.helper_state()), ('STOPPING', 'session', (None, 'off', 'none')))
        self.assertEqual(self.stored(), before)
        self.assertEqual(self.runner.prisms, [])

    def test_rest_retires_an_in_memory_prism_launch_and_its_cover(self):
        old = self.cold()
        old.start()
        self.assertTrue(old.cover)
        old.home_style = 'picture'
        old.rest()
        self.assertEqual((old.state, old.launch, old.cover), ('OFF', None, False))
        self.assertIsNone(old.read_runtime()['launch'])
        self.assertEqual(self.runner.prisms_ended, [])
        self.assertEqual(old.helper_state(), (None, 'off', 'view'))

    def test_picture_settles_an_accepted_handoff_and_accounts_for_late_facts(self):
        old = self.cold()
        old.start()
        self.assertTrue(old.on_jvm_start(self.jvm_request())[0])
        launch = old.launch.id
        self.runner.lock_held = True
        self.choose_picture()
        sup = self.cold()
        sup.start()
        self.assertTrue(sup.in_handoff())
        self.assertEqual(sup.state, 'STARTING')
        runtime = sup.read_runtime()
        self.assertEqual((runtime['launch'], runtime['accepted']), (launch, True))
        self.assertEqual(sup.on_jvm_start(self.jvm_request()), (False, {'message': desktop.PICK_MINECRAFT}))
        self.advance(desktop.LOST_HANDOFF_WAIT)
        sup.tick()
        self.assertEqual((sup.state, sup.reason, self.stored()['reason']), ('OFF', 'off', 'killed'))
        self.assertEqual(sup.persisted.unresolved['launch'], launch)
        self.runner.lock_held = False
        self.write_record(launch=launch, status=1)
        self.advance(desktop.UNRESOLVED_CHECK)
        sup.tick()
        self.assertEqual((sup.state, self.stored()['accounted'], self.stored()['consecutive']), ('OFF', launch, 1))
        self.assertIsNone(sup.persisted.unresolved)
        self.assertIsNone(sup.persisted.disposition)
        self.assertEqual(len(self.runner.prisms), 1)

    def test_picture_adopts_java_and_returns_to_off_after_a_crash(self):
        old, pid = self.game()
        self.choose_picture()
        setting = self.settings.read_bytes()
        sup = self.cold()
        sup.start()
        self.assertEqual((sup.launch.id, sup.status()['jvm_pid']), (old.launch.id, pid))
        self.assertTrue(sup.launch.adopted)
        replies = []
        sup.request_stop('restart', replies.append)
        self.assertFalse(replies[0]['ok'])
        self.assertIsNone(sup.stop)
        self.assertEqual(self.runner.signals, [])
        self.ready(sup)
        self.assertEqual(sup.state, 'IN_WORLD')
        peer = FakePeer(pid)
        self.assertTrue(sup.on_lifecycle_hello(peer, self.hello(sup)))
        replies.clear()
        sup.request_stop('stop', replies.append)
        sup.on_lifecycle_message(peer, self.refused(1, 'error'))
        sup.tick()
        self.assertEqual((replies[0]['result'], sup.state, sup.reason), ('called_off', 'RECOVERY', 'save_failed'))
        self.assertTrue(sup.retry()[0])
        self.assertEqual((sup.state, sup.view, len(self.runner.prisms)), ('IN_WORLD', None, 1))
        self.end_game(sup, pid, 1)
        self.assertEqual((sup.state, sup.reason, self.stored()['consecutive']), ('OFF', 'off', 1))
        self.assertIsNone(sup.retry_at)
        self.assertEqual(self.settings.read_bytes(), setting)

    def test_warm_off_status_and_wrapper_refusal_precede_folder_checks(self):
        self.choose_picture()
        sup = self.supervisor()
        with mock.patch.object(sup, 'wrapper_refusal', side_effect=AssertionError('wrapper paths')), \
                mock.patch.object(sup, 'leftovers', side_effect=AssertionError('world folders')), \
                mock.patch.object(self.runner, 'jvm_lock_state', side_effect=AssertionError('game lock')):
            sup.start()
            sup.begin()
            self.assertEqual((sup.state, sup.reason), ('OFF', 'off'))
            self.assertEqual(sup.status()['leftovers'], [])
            ok, reply = sup.on_jvm_start(self.jvm_request())
            self.assertFalse(ok)
            self.assertIn('Picture', reply['message'])
            replies = []
            sup.stop = desktop.Stop('restart', self.now[0], self.now[0] + 1, self.now[0],
                                    callers=[('restart', replies.append)], save='nothing', close='none')
            sup.enter(desktop.STOPPING, 'restart')
            sup.finish_stop()
            reply, = replies
            self.assertEqual((reply['ok'], reply['restart'], sup.state), (False, 'refused', 'OFF'))
            self.assertIn('Pick the Minecraft world', reply['message'])
        # Door 2 consults the state even if the configured style is Minecraft.
        sup.home_style = 'minecraft'
        for reason in ('off', 'quit', 'waits', 'future'):
            sup.enter(desktop.OFF, reason)
            self.assertFalse(sup.on_jvm_start(self.jvm_request())[0])

    def test_use_home_with_cached_pins_can_move_an_explicit_dated_home(self):
        self.choose_picture()
        sup = self.supervisor()
        sup.start()
        name = DATED + '_12-00-00-000'
        pathlib.Path(self.paths.worlds, self.lock['world']).rename(pathlib.Path(self.paths.worlds, name))
        with mock.patch.object(sup, 'load_pins', side_effect=AssertionError('pin reader')):
            ok, text = sup.use_home(name)
        self.assertTrue(ok, text)
        self.assertIn('is your home', text)
        self.assertTrue(pathlib.Path(self.paths.worlds, self.lock['world'], 'level.dat').is_file())
        self.assertEqual((sup.state, self.runner.prisms), ('OFF', []))

    def test_no_game_stop_and_session_ending_keep_their_answers(self):
        self.choose_picture()
        for kind in ('stop', 'logout', 'shutdown'):
            with self.subTest(kind=kind):
                self.runner = StopRunner()
                self.runner.system = False
                sup = self.cold()
                sup.start()
                self.assertEqual(sup.state, 'OFF')
                sup.on_helper_status(dict(event='windows', count=0, names=[]))
                self.runner.system = kind == 'shutdown'

                def report_windows(request):
                    sup.on_helper_status(dict(event='windows', request=request, count=0, names=[]))
                    return True

                self.runner.request_windows = report_windows
                replies = []
                sup.request_stop(kind, replies.append)
                if kind == 'logout':
                    self.assertEqual(self.runner.labwc_signals, 1)
                    sup.on_labwc_gone()
                    sup.end_session('labwc ended', lambda _: None)
                reply, = replies
                self.assertTrue(reply['ok'], reply)
                self.assertIn('Minecraft was not running' if kind == 'logout' else 'Nothing to stop', reply['message'])
                self.assertEqual(sup.state, 'OFF' if kind == 'stop' else 'STOPPING')
                self.assertEqual((self.runner.signals, self.runner.prisms), ([], []))
                self.assertIsNone(sup.persisted.choice)

    def test_called_off_stop_without_a_game_restores_picture_and_explains_the_lock(self):
        self.choose_picture()
        for lock, message in (('held', 'holds the desktop lock'), ('unknown: test error', 'could not check')):
            with self.subTest(lock=lock):
                sup = self.cold()
                sup.start()
                replies = []
                with mock.patch.object(self.runner, 'jvm_lock_state', return_value=lock):
                    sup.request_stop('stop', replies.append)
                reply, = replies
                self.assertEqual((reply['ok'], reply['result']), (False, 'called_off'))
                self.assertIn(message, reply['message'])
                self.assertEqual((sup.state, sup.reason, sup.view), ('OFF', 'off', None))

    def test_refusing_a_world_start_keeps_its_own_detail_without_the_pins_hint(self):
        sup = self.cold()
        detail = 'The saved world failed its checks.'
        sup.refuse_start('world_damaged', detail)
        self.assertEqual(self.stored()['detail'], detail)


class GateTest(GuardianBase):
    """1.1: only the game gets ARESOS_DESKTOP_LIFECYCLE=1, and only from the supervisor."""

    def test_the_game_gets_the_gate_from_the_supervisor(self):
        sup = self.supervisor()
        sup.start()
        _, env = self.run_game(sup)
        self.assertEqual(env[GATE], '1')
        self.assertEqual(desktop.game_environment('d', 'n' * 32, nvidia=False)[GATE], '1')
        self.assertIn(GATE, wrapper.SUPPLIED)

    def test_prism_the_helper_and_the_windows_never_get_it(self):
        environ = {'HOME': self.paths.home, 'XDG_RUNTIME_DIR': self.paths.runtime, 'PATH': '/usr/bin', GATE: '1'}
        sup = self.supervisor(environ=environ)
        sup.start()
        self.run_game(sup)
        (_, prism_env), = self.runner.prisms
        self.assertNotIn(GATE, prism_env)
        for _, helper_env in self.runner.helpers:
            self.assertNotIn(GATE, helper_env)
        # The message windows and the covers start from session_environment() too (Runner.show_view, start_cover).
        self.assertNotIn(GATE, desktop.session_environment(environ))
        self.assertIn(GATE, desktop.PRIVATE_ENVIRONMENT)

    def test_the_wrapper_drops_an_inherited_gate(self):
        prism = {'HOME': '/home/owner', GATE: '1', 'INST_ID': 'AresDesktop'}
        self.assertEqual(wrapper.game_environment(prism, {}), {'HOME': '/home/owner', 'INST_ID': 'AresDesktop'})
        self.assertEqual(wrapper.game_environment(dict(prism, **{GATE: '0'}), {GATE: '1'})[GATE], '1')

    def test_the_names_equal_the_mods(self):
        java = (ROOT / 'mod/src/main/java/dev/aresos/shell/LifecycleClient.java').read_text(encoding='utf-8')
        self.assertEqual(re.search(r'String GATE = "(\w+)"', java).group(1), desktop.LIFECYCLE_GATE)
        self.assertEqual(int(re.search(r'int MAJOR = (\d+);', java).group(1)), desktop.LIFECYCLE_MAJOR)
        reasons = re.search(r'REASONS = Set\.of\(([^)]*)\)', java).group(1)
        self.assertEqual(set(re.findall(r'"(\w+)"', reasons)), set(desktop.SAVE_REFUSALS))
        self.assertIn('CAPABILITIES = List.of("save_world")', java)
        self.assertEqual(desktop.LIFECYCLE_GATE, GATE)


class HelloTest(GuardianBase):
    """1.2: who may open the lifecycle channel."""

    def test_the_games_hello_is_accepted_and_status_says_so(self):
        sup, pid = self.game()
        self.assertIs(sup.status()['lifecycle'], False)
        peer = FakePeer(pid)
        self.assertTrue(sup.on_lifecycle_hello(peer, self.hello(sup)))
        self.assertIs(sup.status()['lifecycle'], True)
        self.assertEqual(peer.sent, [])  # no reply: the mod expects none
        self.assertFalse(peer.closed)

    def test_each_way_a_hello_is_refused(self):
        sup, pid = self.game()
        other = pid + 1
        self.runner.processes[other] = (1, other * 7, '')
        cases = {
            'another user': (FakePeer(pid, uid=os.getuid() + 1), {}),
            'another process': (FakePeer(other), {}),
            'another session': (FakePeer(pid), {'instance': 'aresdesktop-000000000000'}),
            'no instance': (FakePeer(pid), {'instance': ...}),
            'a wrong nonce': (FakePeer(pid), {'nonce': 'wrong-nonce-wrong-nonce-wrong-nonce'}),
            'a nonce that is no text': (FakePeer(pid), {'nonce': 7}),
            'a nonce with a broken character': (FakePeer(pid), {'nonce': '\ud800'}),
            'no nonce': (FakePeer(pid), {'nonce': ...}),
            'major 2': (FakePeer(pid), {'major': 2}),
            'major true': (FakePeer(pid), {'major': True}),
            'major 1.0': (FakePeer(pid), {'major': 1.0}),
            'no major': (FakePeer(pid), {'major': ...}),
            'no capabilities': (FakePeer(pid), {'capabilities': ...}),
            'other capabilities': (FakePeer(pid), {'capabilities': ['prepare_stop']}),
            'capabilities as text': (FakePeer(pid), {'capabilities': 'save_world'}),
        }
        desktop.LOG.disabled = False
        self.addCleanup(setattr, desktop.LOG, 'disabled', True)
        for name, (peer, changes) in cases.items():
            with self.subTest(name), self.assertLogs('aresos-desktop', 'WARNING') as logs:
                self.assertFalse(sup.on_lifecycle_hello(peer, self.hello(sup, **changes)))
                self.assertIs(sup.status()['lifecycle'], False)
                self.assertEqual(len(logs.output), 1)  # one log line, never a nonce
                self.assertNotIn(sup.launch.nonce, logs.output[0])
                self.assertNotIn('wrong-nonce', logs.output[0])
                self.assertEqual(self.ask(sup)[0].result, 'no_channel')

    def test_a_hello_before_the_wrapper_reported_the_jvm_is_refused_and_the_next_one_accepted(self):
        sup = self.supervisor()
        sup.start()
        ok, reply = sup.on_jvm_start(self.jvm_request())
        self.assertTrue(ok)
        pid = 4321
        self.runner.processes[pid] = (4320, pid * 7, f'0::/user.slice/aresos.slice/{reply["unit"]}\n')
        self.assertFalse(sup.on_lifecycle_hello(FakePeer(pid), self.hello(sup)))
        self.assertEqual(sup.on_jvm_started(4320, pid, reply['launch']), (True, ''))
        self.assertTrue(sup.on_lifecycle_hello(FakePeer(pid), self.hello(sup)))  # the mod tries again

    def test_a_game_that_is_gone_or_was_replaced_is_refused(self):
        sup, pid = self.game()
        self.runner.processes[pid] = (self.runner.processes[pid][0], 1)  # the PID is another process now
        self.assertFalse(sup.on_lifecycle_hello(FakePeer(pid), self.hello(sup)))
        sup, pid = self.game()
        sup.on_jvm_gone()  # its pidfd fired; the end is not decided yet
        self.assertFalse(sup.on_lifecycle_hello(FakePeer(pid), self.hello(sup)))
        self.assertFalse(desktop.Supervisor.on_lifecycle_hello(self.supervisor(), FakePeer(pid), self.hello(sup)))

    def test_a_newer_hello_replaces_the_older(self):
        sup, pid, old = self.connected()
        first, second = self.ask(sup), self.ask(sup)
        self.assertEqual(old.sent, [{'op': 'save_world', 'id': 1, 'reason': 'manual'}])
        new = FakePeer(pid)
        self.assertTrue(sup.on_lifecycle_hello(new, self.hello(sup)))
        self.assertTrue(old.closed)
        self.assertIs(sup.status()['lifecycle'], True)
        # What went out on the older connection is lost; what waited goes out on the new one.
        self.assertEqual([result.result for result in first], ['lost'])
        self.assertEqual(new.sent, [{'op': 'save_world', 'id': 2, 'reason': 'manual'}])
        sup.on_lifecycle_gone(old)  # the loop reports the closed connection: nothing changes
        self.assertIs(sup.status()['lifecycle'], True)
        # An answer on the older connection is dropped, also with the id now in flight.
        sup.on_lifecycle_message(old, self.saved(2))
        self.assertEqual(second, [])
        sup.on_lifecycle_message(new, self.saved(2))
        self.assertEqual([result.result for result in second], ['saved'])

    def test_the_channel_ends_with_the_game(self):
        sup, pid, peer = self.connected()
        results = self.ask(sup)
        self.end_game(sup, pid, 0)
        self.assertTrue(peer.closed)
        self.assertIs(sup.status()['lifecycle'], False)
        self.assertEqual([result.result for result in results], ['lost'])  # never a save
        self.assertFalse(sup.on_lifecycle_hello(FakePeer(pid), self.hello(sup)))

    def test_a_replacement_supervisor_accepts_the_adopted_games_hello(self):
        first, pid = self.game()
        sup = self.supervisor()
        sup.start()
        self.assertTrue(sup.launch.adopted)
        self.assertFalse(sup.on_lifecycle_hello(FakePeer(pid), self.hello(sup, nonce='n' * 32)))
        peer = FakePeer(pid)
        self.assertTrue(sup.on_lifecycle_hello(peer, self.hello(sup, instance=first.instance,
                                                               nonce=first.launch.nonce)))
        # With a dead helper nothing was reported ready: the locked world is the active one, and it saves.
        results = self.ask(sup, 'shutdown')
        sup.on_lifecycle_message(peer, self.saved(1))
        self.assertEqual((results[0].result, results[0].world), ('saved', 'AresHub'))


class SavedTest(GuardianBase):
    """1.3: what counts as saved."""

    def test_a_save_is_asked_and_confirmed(self):
        sup, pid, peer = self.connected()
        for ident, reason in enumerate(desktop.SAVE_REASONS, 1):
            results = self.ask(sup, reason)
            self.assertEqual(peer.sent[-1], {'op': 'save_world', 'id': ident, 'reason': reason})  # ids count up
            self.assertEqual(results, [])
            sup.on_lifecycle_message(peer, self.saved(ident))
            self.assertEqual(results, [desktop.SaveResult('saved', 'AresHub', ms=12)])
            self.assertTrue(results[0].saved)
        self.assertEqual(desktop.SAVE_REASONS, ('shutdown', 'backup', 'update', 'manual'))

    def test_without_an_accepted_hello_nothing_is_saved(self):
        sup, pid = self.game()
        self.assertEqual(self.ask(sup), [desktop.SaveResult('no_channel', 'AresHub')])
        self.assertEqual(self.ask(self.supervisor()), [desktop.SaveResult('no_channel', None)])

    def test_every_answer_that_is_not_a_save(self):
        cases = {
            'no_world': (self.refused(1, 'no_world'), ('refused', 'no_world')),
            'not_desktop_world': (self.refused(1, 'not_desktop_world'), ('refused', 'not_desktop_world')),
            'server_stopping': (self.refused(1, 'server_stopping'), ('refused', 'server_stopping')),
            'error': (self.refused(1, 'error'), ('refused', 'error')),
            'an unknown refusal': (self.refused(1, 'busy'), ('invalid', None)),
            'a refusal without a reason': ({'op': 'world_saved', 'id': 1, 'ok': False}, ('invalid', None)),
            'no ok': ({'op': 'world_saved', 'id': 1, 'world': {'id': 'AresHub', 'desktop': True}}, ('invalid', None)),
            'ok as text': (self.saved(1, ok='true'), ('invalid', None)),
            'ok as a number': (self.saved(1, ok=1), ('invalid', None)),
            'no world': (dict(self.saved(1), world=None), ('invalid', None)),
            'the world as text': (dict(self.saved(1), world='AresHub'), ('invalid', None)),
            'a world without an id': (dict(self.saved(1), world={'desktop': True}), ('invalid', None)),
            'a world whose id is no text': (dict(self.saved(1), world={'id': 7, 'desktop': True}),
                                            ('invalid', None)),
            'another world': (self.saved(1, world='Other'), ('wrong_world', None)),
            'a world that is no desktop': (dict(self.saved(1), world={'id': 'AresHub', 'desktop': False}),
                                           ('wrong_world', None)),
            'a world without the desktop mark': (dict(self.saved(1), world={'id': 'AresHub'}),
                                                 ('wrong_world', None)),
            'a desktop mark that is no boolean': (dict(self.saved(1), world={'id': 'AresHub', 'desktop': 1}),
                                                  ('wrong_world', None)),
        }
        for name, (answer, expected) in cases.items():
            with self.subTest(name):
                sup, pid, peer = self.connected()
                results = self.ask(sup)
                sup.on_lifecycle_message(peer, answer)
                self.assertEqual([(result.result, result.reason) for result in results], [expected])
                self.assertFalse(results[0].saved)
                self.assertEqual(results[0].world, 'AresHub')
                self.assertFalse(desktop.save_reply(results[0])['ok'])
                self.assertTrue(desktop.save_reply(results[0])['message'].startswith('Not saved: '))

    def test_an_answer_with_a_wrong_id_is_dropped_and_the_request_stays_in_flight(self):
        sup, pid, peer = self.connected()
        results = self.ask(sup)
        for ident in (2, 0, '1', True, 1.0, None, [1]):
            sup.on_lifecycle_message(peer, self.saved(ident))
            self.assertEqual(results, [], ident)
        for line in ({'op': 'save_world', 'id': 1}, {'op': 'lifecycle_hello'}, {'id': 1, 'ok': True}, [], 'text', 7):
            sup.on_lifecycle_message(peer, line)  # after the hello only world_saved is read
            self.assertEqual(results, [])
        sup.on_lifecycle_message(peer, self.saved(1))
        self.assertEqual([result.result for result in results], ['saved'])
        sup.on_lifecycle_message(peer, self.saved(1))  # twice: the second belongs to nothing
        self.assertEqual(len(results), 1)

    def test_an_answer_after_the_active_world_changed_is_not_a_save(self):
        sup, pid, peer = self.connected()
        self.ready(sup)
        self.dated_world()
        results = self.ask(sup)
        self.heartbeat(sup, world=DATED)  # he opened a dated home while the save ran
        self.assertEqual(sup.active_world(), DATED)
        sup.on_lifecycle_message(peer, self.saved(1))
        self.assertEqual([(result.result, result.world) for result in results], [('wrong_world', 'AresHub')])
        # The next request is about the dated home: only an answer that names it is a save.
        results = self.ask(sup)
        sup.on_lifecycle_message(peer, self.saved(2))
        self.assertEqual([(result.result, result.world) for result in results], [('wrong_world', DATED)])
        results = self.ask(sup)
        sup.on_lifecycle_message(peer, self.saved(3, world=DATED))
        self.assertEqual(results, [desktop.SaveResult('saved', DATED, ms=12)])

    def test_only_a_plain_folder_that_passes_the_home_checks_becomes_the_active_world(self):
        sup, pid, peer = self.connected()
        self.assertEqual(sup.active_world(), 'AresHub')  # none reported: the locked world
        self.ready(sup)
        self.assertEqual(sup.launch.active_world, 'AresHub')
        self.dated_world('AresHub-damaged', marker=None)
        outside = self.root / 'outside'
        base.make_world(desktop.Paths(str(outside), self.paths.runtime, self.paths.share), self.lock)
        real = pathlib.Path(outside, '.local/share/aresos/worlds/AresHub')
        os.symlink(real, pathlib.Path(self.paths.worlds, 'AresHub-link'))
        for name in ('AresHub-damaged', 'AresHub-missing', 'AresHub-link', '../AresHub', str(real), '.', '..', '',
                     'AresHub/../AresHub', 'a\0b'):
            with self.subTest(name):
                self.heartbeat(sup, world=name)
                self.assertEqual(sup.active_world(), 'AresHub')
        self.dated_world()
        self.heartbeat(sup, world=DATED)
        self.assertEqual(sup.active_world(), DATED)
        self.heartbeat(sup, ready=False)  # leaving the world does not change what a save is about
        self.assertEqual(sup.active_world(), DATED)
        self.heartbeat(sup)
        self.assertEqual(sup.active_world(), 'AresHub')

    def test_the_reply_names_the_world_and_the_texts(self):
        result = desktop.SaveResult
        texts = {
            result('saved', 'AresHub', ms=3): 'Saved: AresHub is on the disk.',
            result('refused', 'AresHub', reason='no_world'):
                'Not saved: no home is open in Minecraft right now (it is loading, switching homes or closing).',
            result('refused', 'AresHub', reason='not_desktop_world'):
                'Not saved: the world open in Minecraft is not an AresOS home.',
            result('refused', 'AresHub', reason='server_stopping'):
                'Not saved: Minecraft is closing the world right now.',
            result('refused', 'AresHub', reason='error'):
                'Not saved: Minecraft could not write AresHub to the disk; its log says why.',
            result('wrong_world', 'AresHub', detail='Minecraft saved Other, which is not the home AresHub'):
                'Not saved: Minecraft saved Other, which is not the home AresHub.',
            result('timeout', 'AresHub'): 'Not saved: Minecraft did not answer in time.',
            result('lost', 'AresHub'): 'Not saved: the connection to Minecraft closed before it answered.',
            result('no_channel', 'AresHub'): 'Not saved: Minecraft is not running, or has not connected to AresOS yet.',
            result('invalid', 'AresHub', detail='the answer names no world'):
                'Not saved: Minecraft\'s answer could not be used (the answer names no world).',
        }
        for value, text in texts.items():
            self.assertEqual(desktop.save_text(value), text)
            self.assertEqual(desktop.save_reply(value), dict(ok=value.result == 'saved', result=value.result,
                                                             world='AresHub', reason=value.reason, ms=value.ms,
                                                             message=text))
        self.assertEqual(desktop.clip('a\nb\x1b[31m' + 'x' * 100), ('a?b?[31m' + 'x' * 100)[:48])


class JoiningTest(GuardianBase):
    """1.4: one request in flight, one waiting, and each caller's own deadline."""

    def test_five_callers_on_one_request_in_flight_and_one_waiting(self):
        sup, pid, peer = self.connected()
        first = self.ask(sup, 'backup')
        later = [self.ask(sup, 'manual') for _ in range(5)]
        self.assertEqual(peer.sent, [{'op': 'save_world', 'id': 1, 'reason': 'backup'}])  # one in flight
        sup.on_lifecycle_message(peer, self.saved(1))
        self.assertEqual([result.result for result in first], ['saved'])
        self.assertEqual(later, [[]] * 5)  # the first save may have begun before they asked
        self.assertEqual(peer.sent[1:], [{'op': 'save_world', 'id': 2, 'reason': 'manual'}])  # one follow-up
        late = self.ask(sup)  # arrives while the follow-up is in flight: one more, never two
        sup.on_lifecycle_message(peer, self.refused(2, 'error'))
        self.assertEqual([[result.result for result in results] for results in later], [['refused']] * 5)
        self.assertEqual(len(peer.sent), 3)
        sup.on_lifecycle_message(peer, self.saved(3))
        self.assertEqual([result.result for result in late], ['saved'])
        self.assertEqual(self.save_deadlines(sup), [])

    def test_a_late_answer_is_dropped(self):
        sup, pid, peer = self.connected()
        results = self.ask(sup)
        self.assertEqual(self.save_deadlines(sup), [self.now[0] + desktop.SAVE_WAIT])
        self.assertLessEqual(sup.deadline(), desktop.SAVE_WAIT)  # the loop wakes for it
        self.advance(desktop.SAVE_WAIT - 1)
        sup.tick()
        self.assertEqual(results, [])
        self.advance(1)
        sup.tick()
        self.assertEqual(results, [desktop.SaveResult('timeout', 'AresHub')])
        sup.on_lifecycle_message(peer, self.saved(1))  # late: logged and dropped
        self.assertEqual(len(results), 1)
        again = self.ask(sup)
        self.assertEqual(peer.sent[-1]['id'], 2)  # the request nobody waits for was given up
        sup.on_lifecycle_message(peer, self.saved(1))  # the late answer never answers the new request
        self.assertEqual(again, [])
        sup.on_lifecycle_message(peer, self.saved(2))
        self.assertEqual([result.result for result in again], ['saved'])

    def test_each_caller_has_its_own_deadline(self):
        sup, pid, peer = self.connected()
        first = self.ask(sup, wait=10)
        self.advance(5)
        waiting = self.ask(sup, wait=10)
        patient = self.ask(sup, wait=60)
        self.advance(5)
        sup.tick()
        self.assertEqual([result.result for result in first], ['timeout'])
        self.assertEqual((waiting, patient), ([], []))
        # The request in flight has no caller left: the waiting one goes out.
        self.assertEqual([message['id'] for message in peer.sent], [1, 2])
        self.advance(5)
        sup.tick()
        self.assertEqual([result.result for result in waiting], ['timeout'])
        self.assertEqual(patient, [])
        sup.on_lifecycle_message(peer, self.saved(2))
        self.assertEqual([result.result for result in patient], ['saved'])
        self.assertEqual(self.save_deadlines(sup), [])

    def test_a_connection_that_closes_first_is_lost_and_what_waited_has_no_channel(self):
        sup, pid, peer = self.connected()
        first, waiting = self.ask(sup), self.ask(sup)
        sup.on_lifecycle_gone(peer)
        self.assertEqual([result.result for result in first], ['lost'])
        self.assertEqual([result.result for result in waiting], ['no_channel'])
        self.assertIs(sup.status()['lifecycle'], False)
        sup.on_lifecycle_message(peer, self.saved(1))  # nothing in flight any more
        self.assertEqual((len(first), len(waiting)), (1, 1))

    def test_a_peer_that_does_not_take_the_request_is_lost(self):
        sup, pid, peer = self.connected()
        peer.takes = False
        self.assertEqual([result.result for result in self.ask(sup)], ['lost'])
        self.assertIs(sup.status()['lifecycle'], False)

    def test_a_caller_that_fails_does_not_take_the_others_answer(self):
        sup, pid, peer = self.connected()
        first = self.ask(sup)
        results = []
        sup.request_save('manual', lambda result: 1 / 0)
        sup.request_save('manual', results.append)
        sup.on_lifecycle_message(peer, self.saved(1))
        sup.on_lifecycle_message(peer, self.saved(2))
        self.assertEqual([result.result for result in first + results], ['saved', 'saved'])

    def test_a_caller_may_ask_again_from_its_answer(self):
        sup, pid, peer = self.connected()
        results = []

        def again(result):
            results.append(result.result)
            if len(results) < 3:
                sup.request_save('shutdown', again)
        sup.request_save('shutdown', again)
        for ident in (1, 2):
            sup.on_lifecycle_message(peer, self.refused(ident, 'no_world'))
        sup.on_lifecycle_message(peer, self.saved(3))
        self.assertEqual(results, ['refused', 'refused', 'saved'])
        self.assertEqual([message['id'] for message in peer.sent], [1, 2, 3])


class StopBase(GuardianBase):
    """Section 2: one stop routine."""

    def stop(self, sup, kind='stop'):
        """One caller of a stop: the list its reply lands in."""
        replies = []
        sup.request_stop(kind, replies.append)
        return replies

    def record(self):
        return self.stored().get('stop')

    def confirm(self, sup, peer, ident=1):
        """The game answers that the home is saved; the stop goes on to the close."""
        sup.on_lifecycle_message(peer, self.saved(ident))
        sup.tick()

    def next_session(self):
        """The machine went down and came up: no process, and a new runtime folder."""
        self.runner = StopRunner()
        for path in (self.paths.runtime_file, self.paths.stop_block):
            pathlib.Path(path).unlink(missing_ok=True)
        sup = self.supervisor()
        sup.start()
        return sup


class WorldOffTest(StopBase):
    def setUp(self):
        super().setUp()
        self.switch = self.root / 'world-switch'
        self.switch.touch()
        self.file = pathlib.Path(self.paths.home, '.config/aresos/settings.json')
        self.file.parent.mkdir(parents=True)
        self.original = b'{"version":1,"look":"C","home":"minecraft"}'
        self.file.write_bytes(self.original)

    def connected(self, *, adopted=True):
        sup, pid, peer = super().connected()
        if adopted:
            self.adopt_running_home(sup)
        else:
            sup.on_home_child(sup.home_child, 0)  # inactive scope, so a new child is launched
        return sup, pid, peer

    def start_with_home(self, sup):
        sup.start()
        self.adopt_running_home(sup)

    def off(self, sup, action='off', style='picture'):
        replies = []
        sup.request_world(action, style, replies.append)
        return replies

    def assert_pick_left_world_alone(self, replies, peer):
        self.assertEqual(([reply['pick'] for reply in replies], peer.sent, self.record(), self.file.read_bytes()),
                         (['unchanged'], [], None, self.original))

    def test_repeat_picture_during_a_confirmed_stop_is_pending(self):
        sup, _, peer = self.connected()
        original = self.off(sup)
        self.confirm(sup, peer)
        self.assertTrue(sup.styled_stop())
        repeat, = self.off(sup)
        self.assert_pending(repeat)
        other, = self.off(sup, 'on', None)
        self.assertEqual(other['pick'], 'unchanged')
        self.assertFalse(any('Your home stayed the same' in p['text'] for p in self.runner.notices))
        self.assertEqual(original, [])

    def test_fresh_pick_does_not_depend_on_the_order_of_reply_callbacks(self):
        sup, pid, _ = self.connected()
        self.end_game(sup, pid, 1)
        self.runner.lock_held = True
        picture = self.off(sup)
        plain = self.stop(sup)
        self.assertEqual(sup.stop.phase, 'prior')
        self.assertTrue(sup.stop.fresh_pick)
        sup.stop.callers.reverse()
        self.unlock(sup)
        self.assertEqual(picture[0]['pick'], 'saved')
        self.assertTrue(plain[0]['ok'])

    def test_home_exit_cancels_the_pick_before_a_queued_echo(self):
        for adopted in (False, True):
            with self.subTest(adopted=adopted):
                sup, _, peer = self.connected(adopted=adopted)
                self.runner.ping_reply = None
                replies = self.off(sup)
                echo = dict(event='view_alive', ping=self.runner.home_pings[-1], alive=True)
                if adopted:
                    sup.on_home_pidfd(sup.home_pidfd)
                else:
                    sup.on_home_child(sup.home_child, 1)
                cancelled = list(replies)
                sup.on_helper_status(echo)
                self.assert_pick_left_world_alone(replies, peer)
                self.assertEqual(cancelled, replies)

    def test_echo_checks_home_exit_before_the_selector_dispatches_it(self):
        for adopted in (False, True):
            with self.subTest(adopted=adopted):
                sup, _, peer = self.connected(adopted=adopted)
                self.runner.ping_reply = None
                replies = self.off(sup)
                self.assertEqual(replies, [])
                if adopted:
                    self.runner.home_gone = True
                else:
                    sup.home_child.code = 1
                sup.on_helper_status(dict(event='view_alive', ping=self.runner.home_pings[-1], alive=True))
                self.assert_pick_left_world_alone(replies, peer)

    def test_watchdog_cancels_the_pick_while_the_signalled_home_is_still_running(self):
        for adopted in (False, True):
            with self.subTest(adopted=adopted):
                sup, _, peer = self.connected(adopted=adopted)
                self.runner.ping_reply = None
                first = self.off(sup)
                echo = dict(event='view_alive', ping=self.runner.home_pings[-1], alive=True)
                sup.on_helper_status(dict(event='ack', seq=sup.helper_seq, home_silent=1))
                if adopted:
                    self.assertEqual(self.runner.home_signals, [(sup.home_pidfd, signal.SIGKILL)])
                else:
                    self.assertTrue(sup.home_child.killed)
                    self.assertIsNone(sup.home_child.poll())
                cancelled = list(first)
                sup.on_helper_status(echo)
                self.assert_pick_left_world_alone(first, peer)
                self.assertEqual(cancelled, first)
                self.runner.ping_reply = True
                self.assert_pick_left_world_alone(self.off(sup), peer)

    def test_a_replacement_process_cannot_answer_the_old_homes_question(self):
        sup, _, peer = self.connected(adopted=False)
        self.runner.ping_reply = None
        replies = self.off(sup)
        echo = dict(event='view_alive', ping=self.runner.home_pings[-1], alive=True)
        # A new watch is visible before a separate exit notification for the old watch.
        old = sup.home_child
        old.code = 1
        sup.launch_home()
        self.assertIsNot(sup.home_child, old)
        sup.on_helper_status(echo)
        self.assert_pick_left_world_alone(replies, peer)

    def test_refused_logout_leaves_the_picture_check_to_finish(self):
        sup, pid, peer = self.connected()
        self.runner.lock_held = True
        self.runner.ping_reply = None
        replies = self.off(sup)
        echo = dict(event='view_alive', ping=self.runner.home_pings[-1], alive=True)
        for count, watched, error in ((1, True, 'apps_open'), (None, True, 'apps_unknown'),
                                      (0, False, 'no_session')):
            sup.labwc_watched = watched
            sup.on_helper_status(dict(event='windows', count=count))
            refused, = self.stop(sup, 'logout')
            self.assertEqual((refused['result'], refused['error']), ('refused', error))
            self.assertEqual((replies, peer.sent, self.record(), self.file.read_bytes()),
                             ([], [], None, self.original))
        sup.on_helper_status(echo)
        self.assertEqual([msg['op'] for msg in peer.sent], ['save_world'])
        self.confirm(sup, peer)
        self.end_game(sup, pid, 143)
        self.unlock(sup)
        self.assertEqual([reply['pick'] for reply in replies], ['saved'])
        self.assert_picture(sup)

    def test_only_the_current_question_can_start_a_save(self):
        sup, _, peer = self.connected()
        self.runner.ping_reply = None
        first = self.off(sup)
        self.assertEqual(len(self.runner.home_pings), 1)
        old = self.runner.home_pings[-1]
        for action, style in [('off', 'picture'), ('on', None)]:
            reply, = self.off(sup, action, style)
            self.assertEqual(reply['pick'], 'unchanged')
        self.assertEqual(self.runner.home_pings, [old])
        self.advance(1.99)
        sup.tick()
        self.assertEqual(first, [])
        self.advance(.01)
        sup.tick()
        self.assertEqual(first[0]['pick'], 'unchanged')
        second = self.off(sup)
        current = self.runner.home_pings[-1]
        self.assertNotEqual(current, old)
        for ping in (old, True, float(current)):
            sup.on_helper_status(dict(event='view_alive', ping=ping, alive=True))
        self.assertEqual((second, peer.sent, self.record(), self.file.read_bytes()),
                         ([], [], None, self.original))
        sup.on_helper_status(dict(event='view_alive', ping=current, alive=True))
        self.assertEqual(self.record()['style'], 'picture')
        self.assertEqual([msg['op'] for msg in peer.sent], ['save_world'])

    def test_lost_helper_negative_and_late_answers_leave_the_world_alone(self):
        sup, _, peer = self.connected()
        self.runner.ping_reply = None
        for reason in ('negative', 'malformed', 'late before tick', 'replacement', 'send failed'):
            with self.subTest(reason=reason):
                if reason == 'send failed':
                    with mock.patch.object(self.runner, 'send_helper', return_value=False):
                        replies = self.off(sup)
                else:
                    replies = self.off(sup)
                    ping = self.runner.home_pings[-1]
                    if reason == 'late before tick':
                        self.advance(2.01)
                    if reason == 'replacement':
                        sup.on_helper_exit(1)
                        sup.start_helper()
                    alive = 1 if reason == 'malformed' else reason != 'negative'
                    sup.on_helper_status(dict(event='view_alive', ping=ping, alive=alive))
                    self.advance(2)
                    sup.tick()
                self.assertEqual(len(replies), 1)
                self.assertEqual(replies[0]['pick'], 'unchanged')
                self.assertEqual(len(replies[0]['message'].splitlines()), 1)
                self.assertEqual((peer.sent, self.record(), self.file.read_bytes(), self.runner.home_signals),
                                 ([], None, self.original, []))

    def test_a_plain_stop_can_finish_while_a_picture_check_is_outstanding(self):
        sup, _, peer = self.connected()
        self.runner.ping_reply = None
        picture = self.off(sup)
        ping, = self.runner.home_pings
        plain = self.stop(sup)
        sup.on_lifecycle_message(peer, self.refused(1, 'error'))
        sup.tick()
        self.assertFalse(plain[0]['ok'])
        sup.on_helper_status(dict(event='view_alive', ping=ping, alive=True))
        self.assertEqual(picture[0]['pick'], 'unchanged')
        self.assertIsNone(sup.stop)
        self.assertEqual(len(peer.sent), 1)
        self.assertEqual(self.file.read_bytes(), self.original)

    def test_no_switch_keeps_packets_and_the_world_request_as_published(self):
        self.switch.unlink()
        sup, _, peer = self.connected()
        self.assertEqual(self.off(sup), [dict(ok=False, message=desktop.WORLD_UNAVAILABLE)])
        self.assertEqual((self.runner.home_pings, peer.sent), ([], []))
        for packet in self.runner.helper_packets[-1]:
            self.assertEqual(set(packet), {'op', 'seq', 'launch', 'world', 'search'})

    def begin_close(self):
        sup, pid, peer = self.connected()
        self.runner.lock_held = True
        answers = self.off(sup)
        self.assertEqual(answers, [])
        self.assertEqual((self.record()['style'], self.record()['kind'], self.stored()['choice']['what']),
                         ('picture', 'stop', 'closed'))
        self.assertFalse(self.record()['sigterm'])
        self.confirm(sup, peer)
        self.assertEqual((self.record()['sigterm'], self.record()['save'], self.runner.signals),
                         (True, 'saved', ['SIGTERM']))
        return sup, pid, answers

    def unlock(self, sup):
        self.runner.lock_held = False
        self.advance(desktop.STOP_LOCK_CHECK)
        sup.tick()

    def assert_picture(self, sup):
        self.assertEqual(json.loads(self.file.read_bytes())['home'], 'picture')
        self.assertEqual((sup.state, sup.reason, sup.view, sup.open_stop()), ('OFF', 'off', None, None))

    def test_failed_end_style_retries_by_itself_once_per_minute(self):
        sup, pid, answers = self.begin_close()
        self.end_game(sup, pid, 143)
        rename = os.replace
        attempts = []

        def fail_settings(source, target):
            if pathlib.Path(target) == self.file:
                attempts.append(sup.clock())
                raise OSError('settings rename failed')
            return rename(source, target)

        wait = 'Your home change could not be saved yet. AresOS tries again every minute.'
        with (mock.patch.object(os, 'replace', fail_settings), mock.patch.object(desktop.LOG, 'disabled', False),
              self.assertLogs(desktop.LOG, 'ERROR') as log):
            self.unlock(sup)
            for message in (answers[0]['message'], sup.status()['message'], sup.retry()[1],
                            sup.on_jvm_start({})[1]['message'], self.off(sup, 'on', None)[0]['message']):
                self.assertIn(wait, message)
                self.assertNotIn('Start the Minecraft world from home.', message)
            logout, = self.stop(sup, 'logout')
            self.assertFalse(logout['ok'])
            self.assertIn(wait + ' Try again when it is saved.', logout['message'])
            self.advance(59)
            sup.tick()
            self.assertEqual(len(attempts), 1)
            self.assertEqual(len(log.output), 1)
            self.advance(1)
            sup.tick()
            self.assertEqual(len(attempts), 2)
            self.assertAlmostEqual(attempts[1] - attempts[0], 60)
            self.assertEqual(len(log.output), 2)
            self.assertTrue(self.record()['open'])
            self.assertEqual(self.file.read_bytes(), self.original)
        self.advance(60)
        sup.tick()
        self.assert_picture(sup)
        self.assertEqual(len(answers), 1)
        self.assertFalse(answers[0]['ok'])

        self.runner.pressure = 0
        self.assertTrue(self.off(sup, 'on', None)[0]['ok'])
        pid, _ = self.run_game(sup)
        peer = FakePeer(pid)
        self.assertTrue(sup.on_lifecycle_hello(peer, self.hello(sup)))
        self.ready(sup)
        self.runner.lock_held = True
        self.off(sup)
        self.confirm(sup, peer, ident=2)
        self.assertEqual(self.record()['save'], 'saved')
        self.end_game(sup, pid, 143)
        self.assertEqual(self.off(sup, 'on', None)[0]['message'], desktop.HOME_LOCK_WAIT)

    def test_minute_replay_preserves_settings_that_became_unreadable(self):
        sup, pid, answers = self.begin_close()
        self.end_game(sup, pid, 143)
        rename = os.replace

        def fail_settings(source, target):
            if target == self.file:
                raise OSError('settings rename failed')
            return rename(source, target)

        with mock.patch.object(os, 'replace', fail_settings):
            self.unlock(sup)
        self.assertFalse(answers[0]['ok'])
        self.assertTrue(self.record()['open'])
        self.assertEqual(self.file.read_bytes(), self.original)
        unreadable = b'{broken setting'
        self.file.write_bytes(unreadable)
        self.advance(desktop.WORLD_WRITE_RETRY)
        sup.tick()
        self.assertEqual(self.file.read_bytes(), unreadable)
        self.assertIsNone(sup.open_stop())
        self.assertEqual((sup.home_style, sup.state, sup.reason), ('minecraft', 'OFF', 'quit'))

    def pick_during_quit_report(self, replace_supervisor):
        sup, pid, _ = self.connected()
        self.runner.lock_held = True
        self.runner.processes.pop(pid)
        sup.on_jvm_gone()
        if replace_supervisor:
            sup = self.supervisor()
            self.start_with_home(sup)
        answers = self.off(sup)
        self.assertIsNone(self.record())
        self.assertEqual(answers, [])
        sup.on_jvm_report(pid, 0)
        sup.tick()
        self.unlock(sup)
        reply, = answers
        self.assertTrue(reply['ok'], reply)
        self.assertFalse(sup.persisted.latched)
        self.assert_picture(sup)

    def test_pick_during_own_quit_waits_for_the_report(self):
        self.pick_during_quit_report(replace_supervisor=False)

    def test_replacement_pick_during_own_quit_waits_for_the_report(self):
        self.pick_during_quit_report(replace_supervisor=True)

    def test_unconfirmed_shutdown_overrun_does_not_promise_a_pick(self):
        sup, pid, peer = self.connected()
        self.runner.lock_held = True
        self.runner.system = True
        answers = self.off(sup)
        guard = self.stop(sup, 'shutdown')
        sup.on_lifecycle_message(peer, self.refused(1, 'error'))
        sup.tick()
        self.end_game(sup, pid, 143)
        self.advance(desktop.STOP_BUDGET)
        sup.tick()
        self.assertFalse(self.record()['open'])
        for reply, in (answers, guard):
            self.assertIn('Minecraft closed', reply['message'])
            self.assertNotIn('still pending', reply['message'])
            self.assertIn('Your home style was not changed.', reply['message'])

    def ready_after_overrun(self):
        _, pid, _ = self.begin_close()
        sup = self.supervisor()
        sup.start()
        self.advance(desktop.STOP_BUDGET)
        self.heartbeat(sup)
        sup.tick()
        peer = FakePeer(pid)
        self.assertTrue(sup.on_lifecycle_hello(peer, self.hello(sup)))
        return sup, pid, peer

    def test_failed_takeover_keeps_older_pick_and_says_it_is_pending(self):
        sup, pid, _ = self.ready_after_overrun()
        older = self.record()
        with mock.patch.object(desktop, 'write_durable', side_effect=OSError('full')):
            reply, = self.stop(sup)
        self.assertEqual((self.record(), sup.open_stop()), (older, older))
        self.end_game(sup, pid, 0)
        self.unlock(sup)
        self.assert_picture(sup)
        self.assertNotIn('home style was not changed', reply['message'])
        self.assertIn('pending', reply['message'])

    def test_logout_taken_over_by_plain_stop_explains_how_to_log_out(self):
        sup, pid, peer = self.ready_after_overrun()
        sup.on_helper_status(dict(event='windows', count=2, names=['Mail', 'Files']))
        answers = self.stop(sup, 'logout')
        self.assertEqual(self.record()['kind'], 'stop')
        self.confirm(sup, peer)
        self.end_game(sup, pid, 143)
        self.unlock(sup)
        self.assert_picture(sup)
        reply, = answers
        self.assertFalse(reply['ok'])
        self.assertIn('Not logged out: Minecraft had to close first. Log out again.', reply['message'])

    def test_stop_durably_closes_this_login_over_an_older_pending_end(self):
        desktop.Persisted(stop=self.saved_record(), hub_seen=True).save(self.paths.state_file)
        self.runner.lock_held = True
        sup = self.supervisor()
        sup.start()
        self.file.write_bytes(b'broken')
        self.stop(sup)
        self.assertEqual(self.stored().get('choice'), {'what': 'closed', 'login': sup.login})
        again = self.supervisor()
        again.start()
        self.unlock(again)
        self.assertEqual((again.state, again.reason, again.chosen()), ('OFF', 'quit', 'closed'))
        self.assertEqual(self.runner.prisms, [])
        self.assertEqual(self.file.read_bytes(), b'broken')

    def test_shutdown_over_a_pending_end_keeps_kind_and_publishes_block(self):
        sup, pid, _ = self.begin_close()
        self.end_game(sup, pid, 143)
        self.advance(desktop.STOP_BUDGET)
        sup.tick()
        self.runner.system = None
        reply, = self.stop(sup, 'shutdown')
        self.assertEqual(self.record()['kind'], 'shutdown')
        block = json.loads(pathlib.Path(self.paths.stop_block).read_bytes())
        self.assertEqual((block['kind'], block['instance']), ('shutdown', sup.instance))
        self.assertEqual((sup.state, reply['ok']), ('STOPPING', False))
        self.unlock(sup)
        self.assertEqual((sup.state, self.record()['kind'], self.record()['open']), ('STOPPING', 'shutdown', False))

    def test_a_session_end_updates_an_overrun_kind_before_blocking(self):
        sup, _, _ = self.begin_close()
        self.advance(desktop.STOP_BUDGET)
        sup.tick()
        answers = []
        sup.end_session('labwc ended', answers.append)
        self.assertEqual(answers, [None])
        self.assertEqual((self.record()['kind'], self.record()['style'], sup.state), ('shutdown', 'picture', 'STOPPING'))
        self.assertEqual(json.loads(pathlib.Path(self.paths.stop_block).read_bytes())['kind'], 'shutdown')

    def test_resumed_stop_tells_joining_caller_that_picture_is_home(self):
        _, pid, _ = self.begin_close()
        again = self.supervisor()
        again.start()
        answers = self.stop(again)
        self.end_game(again, pid, 143)
        self.unlock(again)
        reply, = answers
        self.assertTrue(reply['ok'])
        self.assertIn('Picture is now your home.', reply['message'])
        self.assert_picture(again)

    def test_replacement_retries_accounting_after_its_close_sync_fails(self):
        desktop.Persisted(stop=self.saved_record(), hub_seen=True).save(self.paths.state_file)
        sync = os.fsync

        def fail(fd):
            folder = pathlib.Path(os.readlink(f'/proc/self/fd/{fd}'))
            if folder == pathlib.Path(self.paths.state_dir):
                raise OSError('accounting directory sync failed')
            return sync(fd)

        with mock.patch.object(os, 'fsync', fail):
            sup = self.supervisor()
            sup.start()
            self.assertEqual(json.loads(self.file.read_bytes())['home'], 'picture')
            self.assertIsNotNone(sup.open_stop())
            self.assertFalse(self.record()['open'])  # rename succeeded before its directory sync failed
        self.advance(60)
        sup.tick()
        self.assert_picture(sup)

    def test_confirmation_first_learned_at_exit_is_on_disk_before_picture(self):
        sup = self.supervisor()
        self.start_with_home(sup)
        self.assertTrue(sup.on_jvm_start(self.jvm_request())[0])
        self.runner.lock_held = True
        launch = sup.launch.id
        self.off(sup)
        self.assertIsNone(self.record()['save'])
        sup.on_jvm_failed(launch, desktop.End(None, 'Java never ran'))
        sync, replace = os.fsync, os.replace
        synced = []

        def fsync(fd):
            result = sync(fd)
            if os.readlink(f'/proc/self/fd/{fd}') == self.paths.state_dir:
                synced.append((self.record()['open'], self.record()['save']))
            return result

        def before_picture(source, target):
            if target == self.file:
                self.assertIn((True, 'nothing'), synced)
            return replace(source, target)

        with mock.patch.object(os, 'fsync', fsync), mock.patch.object(os, 'replace', before_picture):
            self.unlock(sup)
        self.assert_picture(sup)

    def test_failed_handoff_in_a_styled_stop_is_counted_once(self):
        sup = self.supervisor()
        self.start_with_home(sup)
        self.assertTrue(sup.on_jvm_start(self.jvm_request())[0])
        launch = sup.launch.id
        self.runner.lock_held = True
        self.off(sup)
        sup.on_jvm_failed(launch, desktop.End(143, 'hand-off failed', (15,)))
        self.unlock(sup)
        self.assert_picture(sup)
        self.assertEqual((self.stored()['accounted'], self.stored()['consecutive']), (launch, 1))
        again = self.supervisor()
        again.start()
        self.assertEqual(self.stored()['consecutive'], 1)

    def test_style_close_clears_the_accounted_unresolved_end(self):
        desktop.Persisted(stop=self.saved_record(), unresolved={'launch': 'old-game'}).save(self.paths.state_file)
        sup = self.supervisor()
        sup.start()
        self.assert_picture(sup)
        self.assertEqual((self.stored()['accounted'], self.stored()['unresolved']), ('old-game', None))

    def test_published_plain_close_clears_unresolved_for_a_known_launch(self):
        self.switch.unlink()
        sup, pid, peer = self.connected()
        launch = sup.launch.id
        self.stop(sup)
        self.confirm(sup, peer)
        sup.persisted.unresolved = {'launch': launch, 'login': sup.login, 'pid': pid}
        sup.save()
        self.end_game(sup, pid, 143)
        self.assertFalse(self.record()['open'])
        self.assertEqual((self.stored()['accounted'], self.stored()['unresolved']), (launch, None))

    def test_adopting_under_picture_preserves_records_while_the_pick_is_open(self):
        sup, pid, _ = self.begin_close()
        self.file.write_text('{"version":1,"home":"picture"}')
        window = dict(login=sup.login, state='RECOVERY', reason='prism_failed')
        sup.persisted.disposition = window
        sup.save()
        again = self.supervisor()
        again.start()
        self.assertEqual((again.launch.jvm_pid, again.chosen(), self.stored()['disposition']), (pid, 'closed', window))
        self.assertTrue(self.record()['open'])

    def test_off_quit_retires_prism_before_its_wrapper_has_been_accepted(self):
        sup = self.supervisor()
        sup.start()
        sup.on_prism_output(b'aresos-prism-start: starting Prism\n')
        self.assertIsNotNone(sup.read_runtime()['launch'])
        self.assertTrue(self.stop(sup)[0]['ok'])
        self.assertEqual((sup.state, sup.reason, sup.launch, sup.read_runtime()['launch']), ('OFF', 'quit', None, None))

    def test_guard_record_waits_for_the_pending_style_end_at_boot(self):
        desktop.Persisted(stop=self.saved_record(), hub_seen=True).save(self.paths.state_file)
        guard = pathlib.Path(self.paths.guard_file)
        guard.write_text('{"launch":"old-game","lock":"held"}')
        self.runner.lock_held = True
        sup = self.supervisor()
        sup.start()
        self.assertTrue(guard.exists())
        self.assertEqual(sup.status()['message'].strip(), 'Your home changes as soon as Minecraft has let go of its files.')
        self.unlock(sup)
        self.assert_picture(sup)
        self.assertFalse(guard.exists())
        self.assertFalse(sup.persisted.latched)

    def test_write_order_through_exit_lock_style_sync_accounting_and_reply(self):
        sup, pid, peer = self.connected()
        self.runner.lock_held = True
        events = []
        replace, fsync = os.replace, os.fsync

        def rename(source, target):
            result = replace(source, target)
            if pathlib.Path(target) == self.file:
                events.append('picture')
                self.assertNotIn(pid, self.runner.processes)
                self.assertFalse(self.runner.lock_held)
                self.assertTrue(self.record()['open'])
                self.assertNotEqual(self.stored()['accounted'], sup.launch.id)
            elif target == self.paths.state_file:
                record = self.record()
                if not record and self.stored().get('choice'):
                    events.append('closed without the stop')
                if record and record['open']:
                    self.assertEqual((record['style'], self.stored()['choice']['what']), ('picture', 'closed'))
                    events.append('mark' if record['sigterm'] else 'open')
                elif record and not record['open'] and 'close' not in events:
                    self.assertEqual(sup.home_style, 'picture')
                    events.append('close')
            return result

        def sync(fd):
            folder = pathlib.Path(os.readlink(f'/proc/self/fd/{fd}'))
            result = fsync(fd)
            if folder == self.file.parent:
                events.append('settings synced')
            if folder == pathlib.Path(self.paths.state_dir):
                events.append('state synced')
            return result

        send = peer.send
        def ask(packet):
            events.append('ask for save')
            return send(packet)

        signal = self.runner.signal_jvm
        def term():
            events.append('signal')
            return signal()

        with mock.patch.object(os, 'replace', rename), mock.patch.object(os, 'fsync', sync), \
                mock.patch.object(self.runner, 'signal_jvm', term), mock.patch.object(peer, 'send', ask):
            sup.request_world('off', 'picture', lambda reply: events.append(reply['message']))
            self.assertEqual(events, ['open', 'state synced', 'ask for save'])
            self.assertEqual(peer.sent[0]['op'], 'save_world')
            self.confirm(sup, peer)
            self.end_game(sup, pid, 143)
            self.assertEqual(events, ['open', 'state synced', 'ask for save', 'mark', 'state synced', 'signal'])
            self.assertEqual(sup.read_runtime()['jvm_pid'], pid)
            self.unlock(sup)
        self.assertEqual(events[:-1], ['open', 'state synced', 'ask for save', 'mark', 'state synced', 'signal',
                                       'picture', 'settings synced', 'close', 'state synced', 'state synced'])
        self.assertIn('Picture is now your home.', events[-1])
        self.assert_picture(sup)
        self.assertEqual(json.loads(self.file.read_bytes())['look'], 'C')
        self.assertEqual(self.stored()['accounted'], sup.launch.id)

    def test_lock_overrun_keeps_both_doors_shut_and_finishes_without_a_caller(self):
        sup, pid, answers = self.begin_close()
        self.end_game(sup, pid, 143)
        lock_wait = 'Your home changes as soon as Minecraft has let go of its files.'
        for message in (self.off(sup)[0]['message'], self.off(sup, 'on', None)[0]['message'],
                        sup.retry()[1], sup.on_jvm_start({})[1]['message'], sup.status()['message']):
            self.assertIn(lock_wait, message)
        self.advance(desktop.STOP_BUDGET)
        sup.tick()
        self.assertEqual(answers[0]['close'], 'overrun')
        self.assertIn(lock_wait, answers[0]['message'])
        self.assertNotIn('when Minecraft has closed', answers[0]['message'])
        self.assertEqual((self.file.read_bytes(), self.record()['open']), (self.original, True))
        self.assertFalse(self.off(sup)[0]['ok'])
        for kind in ('restart', 'stop', 'logout'):
            self.assertFalse(self.stop(sup, kind)[0]['ok'])
        with mock.patch.object(sup, 'guard_armed', side_effect=AssertionError('door 1')), \
                mock.patch.object(sup, 'load_pins', side_effect=AssertionError('door 2')):
            sup.begin()
            self.assertFalse(sup.on_jvm_start({})[0])
            self.assertFalse(sup.retry()[0])
        with mock.patch.object(self.runner, 'jvm_lock_state', return_value='unknown'):
            self.unlock(sup)
            self.assertEqual(self.file.read_bytes(), self.original)
        self.unlock(sup)
        self.assert_picture(sup)
        self.assertEqual(len(answers), 1)

    def test_stop_with_unwatchable_live_pid_cannot_apply_picture(self):
        sup, pid, answers = self.begin_close()
        self.runner.lock_held = False
        again = self.supervisor()
        with mock.patch.object(self.runner, 'watch_jvm', return_value=False):
            again.start()
            for delay in (desktop.JVM_WATCH_AGAIN, desktop.STOP_BUDGET):
                self.advance(delay)
                again.tick()
        self.assertIn(pid, self.runner.processes)
        self.assertEqual(self.file.read_bytes(), self.original)
        self.assertTrue(self.record()['open'])
        self.assertEqual(self.runner.signals, ['SIGTERM'])
        self.assertEqual(answers, [])

    def test_save_refusal_and_competing_requests(self):
        sup, _, peer = self.connected()
        for action, style, word in [('off', 'video', 'picture'), ('on', 'picture', '--style belongs to world off')]:
            self.assertIn(word, self.off(sup, action, style)[0]['message'])
        answers = self.off(sup)
        self.assertIn('stopping', self.off(sup)[0]['message'])
        sup.on_lifecycle_message(peer, self.refused(1, 'error'))
        sup.tick()
        self.assertEqual((answers[0]['ok'], sup.chosen(), self.runner.signals), (False, None, []))
        self.assertIn('home style was not changed', answers[0]['message'])
        self.assertEqual(self.file.read_bytes(), self.original)
        sup.session_over = 'end'
        self.assertIn('session is ending', self.off(sup)[0]['message'])

    def test_ready_adopted_game_fresh_save_takes_over_style(self):
        sup, pid, _ = self.begin_close()
        again = self.supervisor()
        again.start()
        self.advance(desktop.STOP_BUDGET)
        self.heartbeat(again)
        again.tick()
        self.assertFalse(again.overran())
        peer = FakePeer(pid)
        self.assertTrue(again.on_lifecycle_hello(peer, self.hello(again)))
        answers = self.stop(again, 'restart')
        self.assertEqual((self.record()['kind'], self.record()['style'], self.record()['save'], self.record()['sigterm']),
                         ('stop', 'picture', None, False))
        self.assertEqual(len(peer.sent), 1)
        self.confirm(again, peer)
        self.end_game(again, pid, 143)
        self.unlock(again)
        self.assert_picture(again)
        self.assertIn('not started again', answers[0]['message'])

    def test_off_quit_closes_wrapper_and_accepts_explicit_starts(self):
        for kind in ('retry', 'restart'):
            with self.subTest(kind=kind):
                sup, pid, _ = self.connected()
                self.end_game(sup, pid, 0)
                again = self.supervisor()
                again.start()
                self.assertEqual((again.state, again.reason, again.view), ('OFF', 'quit', None))
                self.assertEqual(again.on_jvm_start({}), (False, {'message': 'Start the Minecraft world from home.'}))
                starts = len(self.runner.prisms)
                again.begin()
                self.assertEqual(len(self.runner.prisms), starts)
                self.assertTrue(again.retry()[0] if kind == 'retry' else self.stop(again, kind)[0]['ok'])
                self.assertEqual(len(self.runner.prisms), starts + 1)

    def interrupted_write(self, fault):
        sup, pid, answers = self.begin_close()
        self.end_game(sup, pid, 143)
        replace, fsync = os.replace, os.fsync

        def rename(source, target):
            if fault == 'rename' and pathlib.Path(target) == self.file:
                raise OSError('settings rename failed')
            if fault == 'close' and target == self.paths.state_file and not json.loads(pathlib.Path(source).read_bytes())['stop']['open']:
                raise OSError('close failed')
            return replace(source, target)

        def sync(fd):
            if fault == 'sync' and pathlib.Path(os.readlink(f'/proc/self/fd/{fd}')) == self.file.parent:
                raise OSError('settings sync failed')
            return fsync(fd)

        with mock.patch.object(os, 'replace', rename), mock.patch.object(os, 'fsync', sync):
            self.unlock(sup)
        reply, = answers
        visible = 'minecraft' if fault == 'rename' else 'picture'
        self.assertEqual(json.loads(self.file.read_bytes())['home'], visible)
        self.assertFalse(reply['ok'])
        self.assert_pending(reply)
        self.assertIn('the home was saved first; Minecraft closed', reply['message'])
        self.assertIn('close could not be recorded' if fault == 'close' else f'reads {visible}', reply['message'])
        if fault == 'close':
            self.assertIn('Picture is now your home.', reply['message'])
            self.assertNotIn('Your home change could not be saved yet.', reply['message'])
        self.assertTrue(self.record()['open'])
        self.assertEqual((sup.reason, sup.helper_state()[2]), ('quit', 'view'))
        self.assertEqual(sup.read_runtime()['jvm_pid'], pid)
        self.assertTrue(self.off(sup)[0]['ok'])
        self.assert_picture(sup)

    def test_failure_before_settings_rename(self):
        self.interrupted_write('rename')

    def test_failure_at_settings_directory_sync(self):
        self.interrupted_write('sync')

    def test_failure_at_record_close(self):
        self.interrupted_write('close')

    def boot(self, style, *, record=None):
        self.file.write_text(json.dumps({'version': 1, 'home': style}))
        desktop.Persisted(choice={'login': None, 'what': 'closed'}, stop=record, hub_seen=True).save(self.paths.state_file)
        sup = self.next_session()
        sup.tick()
        return sup

    def saved_record(self, **fields):
        return dict(dict(open=True, launch='old-game', login=None, kind='stop', style='picture', save='saved',
                         sigterm=True), **fields)

    def pick_in_recovery(self, style):
        main = runpy.run_path(self.settings_program)['main']
        note = pathlib.Path(self.paths.keeper_note)
        note.write_text('{"pid":77,"ticks":123}')
        with mock.patch.dict(os.environ, HOME=self.paths.home, XDG_CONFIG_HOME=str(self.file.parent.parent),
                             XDG_RUNTIME_DIR=self.paths.runtime, LABWC_PID='77'), \
                mock.patch.object(runpy, 'run_path', return_value=vars(desktop)), \
                mock.patch.object(desktop, 'labwc_problem', return_value=None), \
                mock.patch.object(desktop, 'process_ticks', return_value=123), \
                contextlib.redirect_stdout(io.StringIO()) as out, contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(main(['set', 'home', style]), 0)
        expected = 'pending:' if desktop.styled_stop_launch(self.record()) else 'saved:'
        self.assertTrue(out.getvalue().startswith(expected), out.getvalue())

    def test_keeper_pick_wins_when_replacement_confirms_a_failed_handoff(self):
        sup = self.supervisor()
        self.start_with_home(sup)
        self.assertTrue(sup.on_jvm_start(self.jvm_request())[0])
        self.runner.lock_held = True
        launch = sup.launch.id
        self.off(sup)
        self.assertIsNone(self.record()['save'])
        facts, _ = wrapper.end_report(launch, sup.login, 'Java never ran', None, None, None, [])
        wrapper.write_exit(self.paths.exit_file, facts)
        self.runner = StopRunner()
        self.pick_in_recovery('minecraft')
        again = self.supervisor()
        again.start()
        self.assertEqual((self.record()['open'], self.record()['save'], self.stored()['accounted']),
                         (False, 'nothing', launch))
        self.assertEqual(json.loads(self.file.read_bytes())['home'], 'minecraft')
        self.assertFalse(pathlib.Path(self.paths.keeper_pick).exists())

    def test_saved_minecraft_handoff_supersedes_an_unconfirmed_stop_rename(self):
        sup = self.supervisor()
        self.start_with_home(sup)
        self.assertTrue(sup.on_jvm_start(self.jvm_request())[0])
        self.runner.lock_held = True
        launch = sup.launch.id
        sync = desktop.sync_parent
        def fail(path):
            if path == self.paths.state_file:
                raise OSError('open stop was renamed but its sync failed')
            sync(path)
        with mock.patch.object(desktop, 'sync_parent', fail):
            refused, = self.off(sup)
        self.assertFalse(refused['ok'])
        self.assertIsNone(sup.open_stop())
        self.assertTrue(self.record()['open'])

        reply, = self.off(sup, 'on', None)
        self.assertEqual(reply['pick'], 'saved')
        facts, _ = wrapper.end_report(launch, sup.login, 'Java never ran', None, None, None, [])
        wrapper.write_exit(self.paths.exit_file, facts)
        self.runner = StopRunner()
        again = self.supervisor()
        again.start()
        self.assertEqual(self.stored()['accounted'], launch)
        self.assertEqual(json.loads(self.file.read_bytes())['home'], 'minecraft')

    def test_confirmed_stop_without_launch_cannot_reverse_keeper_pick(self):
        pathlib.Path(self.paths.keeper_note).parent.mkdir(parents=True, exist_ok=True)
        record = self.saved_record()
        del record['launch']
        desktop.Persisted(stop=record, hub_seen=True).save(self.paths.state_file)
        self.pick_in_recovery('minecraft')
        self.assertFalse(pathlib.Path(self.paths.keeper_pick).exists())
        self.next_session()
        self.assertFalse(self.record()['open'])
        self.assertEqual(json.loads(self.file.read_bytes())['home'], 'minecraft')

    def test_keeper_pick_for_unconfirmed_stop_retires_after_unsaved_accounting(self):
        pathlib.Path(self.paths.keeper_note).parent.mkdir(parents=True, exist_ok=True)
        desktop.Persisted(stop=self.saved_record(save=None, sigterm=False), hub_seen=True).save(self.paths.state_file)
        self.pick_in_recovery('minecraft')
        sidecar = pathlib.Path(self.paths.keeper_pick)
        self.assertTrue(sidecar.exists())
        self.assertEqual(json.loads(sidecar.read_bytes()), dict(launch='old-game', home='minecraft'))
        self.next_session()
        self.assertEqual((self.record()['open'], self.stored()['reason'], self.stored()['accounted']),
                         (False, 'unsaved', 'old-game'))
        self.assertEqual(json.loads(self.file.read_bytes())['home'], 'minecraft')
        self.assertFalse(sidecar.exists())

    def test_unrecorded_handoff_confirmation_is_retried_without_promising_the_pick(self):
        sup = self.supervisor()
        self.start_with_home(sup)
        self.assertTrue(sup.on_jvm_start(self.jvm_request())[0])
        self.runner.lock_held = True
        launch = sup.launch.id
        answers = self.off(sup)
        self.assertIsNone(self.record()['save'])
        sup.on_jvm_failed(launch, desktop.End(None, 'Java never ran'))
        with mock.patch.object(desktop, 'write_durable', side_effect=OSError('confirmation write failed')):
            self.unlock(sup)
        reply, = answers
        self.assertIsNone(self.record()['save'])
        self.assertEqual(self.file.read_bytes(), self.original)
        self.assert_pending(reply)
        self.assertIn('confirmation could not be recorded', reply['message'])
        self.assertIn('tries again every minute', reply['message'])
        state = pathlib.Path(self.paths.state_file)
        at_cut = state.read_bytes()
        replace = os.replace
        def at_retry(source, target):
            if target == self.file:
                self.assertEqual(self.record()['save'], 'nothing')
            return replace(source, target)
        self.advance(60)
        with mock.patch.object(os, 'replace', at_retry):
            sup.tick()
        self.assert_picture(sup)
        # Replay the cut from the bytes that had reached disk when the caller got its answer.
        state.write_bytes(at_cut)
        self.file.write_bytes(self.original)
        self.next_session()
        self.assertEqual((self.record()['open'], self.stored()['reason']), (False, 'unsaved'))
        self.assertEqual(self.file.read_bytes(), self.original)

    def test_overrun_with_unrecorded_confirmation_describes_the_retry_without_a_promise(self):
        sup = self.supervisor()
        self.start_with_home(sup)
        self.assertTrue(sup.on_jvm_start(self.jvm_request())[0])
        self.runner.lock_held = True
        answers = self.off(sup)
        sup.on_jvm_failed(sup.launch.id, desktop.End(None, 'Java never ran'))
        self.advance(desktop.STOP_BUDGET)
        with mock.patch.object(desktop, 'write_durable', side_effect=OSError('confirmation write failed')):
            sup.tick()
        reply, = answers
        self.assertIsNone(self.record()['save'])
        self.assert_pending(reply)
        self.assertIn('Minecraft', reply['message'])
        self.unlock(sup)
        self.assert_picture(sup)

    def test_picture_repeat_uses_one_keeper_read_for_the_write_and_reply(self):
        sidecar = pathlib.Path(self.paths.keeper_pick)
        sidecar.parent.mkdir(parents=True, exist_ok=True)
        sidecar.write_text('{"launch":"old-game","home":"minecraft"}')
        desktop.Persisted(stop=self.saved_record(), hub_seen=True).save(self.paths.state_file)
        with mock.patch.object(desktop, 'write_durable', side_effect=OSError('confirmation write failed')):
            sup = self.supervisor()
            sup.start()
        self.assertTrue(self.record()['open'])
        read = desktop.read_object
        reads = []

        def fail_first(path, **kwargs):
            if path == self.paths.keeper_pick:
                reads.append(path)
                if len(reads) == 1:
                    raise OSError('one failed keeper read')
            return read(path, **kwargs)

        with mock.patch.object(desktop, 'read_object', fail_first):
            reply, = self.off(sup)
        self.assertEqual((reply['pick'], json.loads(self.file.read_bytes())['home']), ('saved', 'picture'))
        self.assertEqual(len(reads), 1)

    def test_conflicting_repeat_leaves_scheduled_keeper_replay_for_its_own_attempt(self):
        desktop.Persisted(stop=self.saved_record(), hub_seen=True).save(self.paths.state_file)
        sidecar = pathlib.Path(self.paths.keeper_pick)
        sidecar.write_text('{"launch":"old-game","home":"minecraft"}')
        self.runner.lock_held = True
        sup = self.supervisor()
        sup.start()
        self.assertIsNotNone(sup.style_check_at)
        self.runner.lock_held = False
        with mock.patch.object(desktop, 'keeper_style', wraps=desktop.keeper_style) as read:
            reply, = self.off(sup)
        self.assertEqual(reply['pick'], 'unchanged')
        read.assert_called_once_with(self.paths, 'old-game')
        self.assertTrue(self.record()['open'])
        sup.tick()
        self.assertFalse(self.record()['open'])
        self.assertFalse(sidecar.exists())

    def test_keeper_pick_survives_either_cut_and_closes_only_its_launch(self):
        main = runpy.run_path(self.settings_program)['main']
        note = pathlib.Path(self.paths.keeper_note)
        note.parent.mkdir(parents=True, exist_ok=True)
        sidecar = pathlib.Path(self.paths.keeper_pick)
        for style in ('minecraft', 'picture'):
            for cut in ('before settings rename', 'after settings sync'):
                with self.subTest(style=style, cut=cut):
                    previous = 'minecraft' if style == 'picture' else 'picture'
                    self.file.write_text(json.dumps(dict(version=1, home=previous, look='C')))
                    record = self.saved_record()
                    desktop.Persisted(stop=record, consecutive=2, hub_seen=True).save(self.paths.state_file)
                    note.write_text('{"pid":77,"ticks":123}')
                    before = pathlib.Path(self.paths.state_file).read_bytes()
                    replace, fsync = os.replace, os.fsync
                    synced = []

                    def at_sync(fd):
                        fsync(fd)
                        synced.append(pathlib.Path(os.readlink(f'/proc/self/fd/{fd}')))

                    def at_rename(source, target):
                        if pathlib.Path(target) == self.file:
                            self.assertIn(sidecar.parent, synced)
                            self.assertTrue(any(path.name.startswith('.desktop-keeper-pick.json.') for path in synced))
                            self.assertEqual(json.loads(sidecar.read_bytes()), dict(launch='old-game', home=style))
                            if cut == 'before settings rename':
                                raise InterruptedError('cut before settings rename')
                        replace(source, target)

                    with mock.patch.dict(os.environ, HOME=self.paths.home, XDG_CONFIG_HOME=str(self.file.parent.parent),
                                         XDG_RUNTIME_DIR=self.paths.runtime, LABWC_PID='77'), \
                            mock.patch.dict(main.__globals__, DESKTOP=str(base.CONFIG / 'usr/libexec/aresos-desktop')), \
                            mock.patch.object(runpy, 'run_path', return_value=vars(desktop)), \
                            mock.patch.object(desktop, 'labwc_problem', return_value=None), \
                            mock.patch.object(desktop, 'process_ticks', return_value=123), \
                            mock.patch.object(os, 'fsync', at_sync), mock.patch.object(os, 'replace', at_rename), \
                            contextlib.redirect_stderr(io.StringIO()) as err, contextlib.redirect_stdout(io.StringIO()) as out:
                        rc = main(['set', 'home', style])
                    self.assertEqual(rc, 0, err.getvalue())
                    self.assertEqual(err.getvalue(), '')
                    self.assertTrue(out.getvalue().startswith('pending:'), out.getvalue())
                    self.assertIn('replay', out.getvalue())
                    self.assertEqual(json.loads(self.file.read_bytes())['home'],
                                     previous if cut == 'before settings rename' else style)
                    self.assertEqual(pathlib.Path(self.paths.state_file).read_bytes(), before)
                    self.assertEqual(json.loads(sidecar.read_bytes()), dict(launch='old-game', home=style))
                    sup = self.next_session()
                    self.assertEqual(json.loads(self.file.read_bytes())['home'], style)
                    self.assertEqual((self.record()['open'], self.stored()['accounted'], self.stored()['consecutive']),
                                     (False, record['launch'], 2))
                    self.assertEqual((sup.home_style, sup.state), (style, 'STARTING' if style == 'minecraft' else 'OFF'))
                    self.assertFalse(sidecar.exists())
                    self.assertEqual(json.loads(self.file.read_bytes())['look'], 'C')

    def test_foreign_or_unreadable_keeper_pick_cannot_change_replay(self):
        sidecar = pathlib.Path(self.paths.keeper_pick)
        sidecar.parent.mkdir(parents=True, exist_ok=True)
        for body in ('{"launch":"other","home":"minecraft"}', 'not json', '{"launch":"old-game","home":"video"}'):
            with self.subTest(body=body):
                sidecar.write_text(body)
                sup = self.boot('minecraft', record=self.saved_record())
                self.assert_picture(sup)
                self.assertFalse(sidecar.exists())
                self.assertEqual(self.stored()['accounted'], 'old-game')

    def test_crash_after_close_before_keeper_pick_removal(self):
        sidecar = pathlib.Path(self.paths.keeper_pick)
        sidecar.parent.mkdir(parents=True, exist_ok=True)
        sidecar.write_text('{"launch":"old-game","home":"minecraft"}')
        with mock.patch.object(desktop, 'retire_keeper_pick'):
            self.boot('picture', record=self.saved_record())
        self.assertFalse(self.record()['open'])
        self.assertTrue(sidecar.exists())
        self.next_session()
        self.assertEqual(self.stored()['accounted'], 'old-game')
        self.assertFalse(sidecar.exists())
        self.assertEqual(json.loads(self.file.read_bytes())['home'], 'minecraft')

    def test_keeper_pick_remains_until_accounting_is_durable(self):
        sidecar = pathlib.Path(self.paths.keeper_pick)
        sidecar.parent.mkdir(parents=True, exist_ok=True)
        sidecar.write_text('{"launch":"old-game","home":"minecraft"}')
        replace = os.replace
        def fail_close(source, target):
            if target == self.paths.state_file and not json.loads(pathlib.Path(source).read_bytes())['stop']['open']:
                raise OSError('close failed')
            replace(source, target)
        with mock.patch.object(os, 'replace', fail_close):
            self.boot('picture', record=self.saved_record())
            self.assertTrue(self.record()['open'])
            self.assertTrue(sidecar.exists())
        self.next_session()
        self.assertEqual(json.loads(self.file.read_bytes())['home'], 'minecraft')
        self.assertFalse(self.record()['open'])
        self.assertFalse(sidecar.exists())

    def test_busy_folder_defers_a_confirmed_pick_without_blocking_the_loop(self):
        sup, pid, answers = self.begin_close()
        self.end_game(sup, pid, 143)
        fd = os.open(self.file.parent, os.O_DIRECTORY)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX)
            with mock.patch.object(time, 'sleep', side_effect=AssertionError('supervisor waited')):
                self.unlock(sup)
            self.assertEqual(answers[0]['pick'], 'pending')
            self.assertIn('another change is still being saved', answers[0]['message'].lower())
            self.assertTrue(self.record()['open'])
            self.assertEqual(self.file.read_bytes(), self.original)
        finally:
            os.close(fd)
        self.advance(59)
        sup.tick()
        self.assertTrue(self.record()['open'])
        self.advance(1)
        sup.tick()
        self.assert_picture(sup)

    def test_busy_no_game_tells_him_to_repeat_either_pick(self):
        sup = self.supervisor()
        self.start_with_home(sup)
        self.stop(sup)
        fd = os.open(self.file.parent, os.O_DIRECTORY)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX)
            for action, style in [('off', 'picture'), ('on', None)]:
                with self.subTest(action=action), mock.patch.object(time, 'sleep', side_effect=AssertionError('wait')):
                    reply, = self.off(sup, action, style)
                    self.assertEqual(reply['pick'], 'unchanged')
                    self.assertIn('another change is still being saved', reply['message'].lower())
                    self.assertIn('repeat', reply['message'].lower())
                    self.assertIsNone(sup.world_retry_at)
                    self.assertEqual(self.file.read_bytes(), self.original)
        finally:
            os.close(fd)
        self.advance(60)
        sup.tick()
        self.assertEqual(self.file.read_bytes(), self.original)

    def hold_settings(self):
        fd = os.open(self.file.parent, os.O_DIRECTORY)
        self.addCleanup(os.close, fd)
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return fd

    def busy_after_exit(self, status, *, joined=False):
        sup, pid, _ = self.connected()
        self.runner.lock_held = True
        self.runner.processes.pop(pid)
        sup.on_jvm_gone()
        self.hold_settings()
        replies = self.off(sup)
        self.assertEqual((sup.stop.phase, sup.chosen(), sup.retry_at), ('prior', None, None))
        self.assertFalse(self.runner.lid_up)
        plain = self.stop(sup) if joined else []
        self.assertEqual(self.runner.lid_up, joined)
        sup.on_jvm_report(pid, status)
        sup.tick()
        self.unlock(sup)
        self.assertEqual(replies[0]['pick'], 'unchanged')
        self.assertEqual(self.file.read_bytes(), self.original)
        self.assertEqual(sup.persisted.accounted, sup.launch.id)
        self.assertEqual(sup.persisted.consecutive, int(status != 0))
        again = self.supervisor()
        again.start()
        for supervisor in (sup, again):
            self.assertEqual(supervisor.chosen(), 'closed' if joined or status == 0 else None)
            self.assertEqual(supervisor.retry_at is not None, status != 0 and not joined)
        if joined:
            self.assertTrue(plain[0]['ok'])

    def test_busy_picture_after_own_quit_keeps_quit(self):
        self.busy_after_exit(0)

    def test_picture_arriving_before_pidfd_dispatch_still_accounts_quit(self):
        sup, pid, peer = self.connected()
        self.runner.processes.pop(pid)
        replies = self.off(sup)
        self.assertEqual((self.record(), sup.chosen(), peer.sent), (None, None, []))
        self.hold_settings()
        sup.on_jvm_report(pid, 0)
        sup.tick()
        self.assertEqual((replies[0]['pick'], sup.chosen(), sup.reason), ('unchanged', 'closed', 'quit'))

    def test_busy_picture_after_crash_keeps_restart(self):
        self.busy_after_exit(1)

    def test_plain_stop_joining_deferred_picture_keeps_closed(self):
        self.busy_after_exit(1, joined=True)

    def test_busy_after_prior_lock_keeps_original_deadline(self):
        sup, pid, _ = self.connected()
        self.end_game(sup, pid, 1)
        deadline = sup.retry_at
        self.assertIsNotNone(deadline)
        self.runner.lock_held = True
        replies = self.off(sup)
        self.assertEqual((sup.stop.phase, sup.chosen(), sup.retry_at), ('prior', None, deadline))
        self.hold_settings()
        self.unlock(sup)
        self.assertEqual((replies[0]['pick'], sup.retry_at), ('unchanged', deadline))

    def assert_pending(self, reply):
        self.assertEqual(reply['pick'], 'pending')
        self.assertIn('power', reply['message'].lower())
        self.assertIn('aresos-settings get', reply['message'])

    def test_busy_unreadable_picture_pending_can_expire_at_reboot(self):
        self.file.write_bytes(b'{')
        sup, pid, answers = self.begin_close()
        self.end_game(sup, pid, 143)
        fd = self.hold_settings()
        self.unlock(sup)
        self.assert_pending(answers[0])
        fcntl.flock(fd, fcntl.LOCK_UN)
        again = self.next_session()
        self.assertEqual((again.home_style, self.file.read_bytes(), self.record()['open']), ('minecraft', b'{', False))

    def test_failed_overrun_write_keeps_confirmed_pick_pending(self):
        sup, pid, answers = self.begin_close()
        self.advance(desktop.STOP_BUDGET)
        with mock.patch.object(desktop, 'write_durable', side_effect=OSError('overrun write failed')):
            sup.tick()
        self.assert_pending(answers[0])
        self.assertEqual((self.record()['save'], self.record()['open']), ('saved', True))
        self.next_session()
        self.assertEqual(json.loads(self.file.read_bytes())['home'], 'picture')

    def fail_accounting_close(self):
        replace = os.replace
        def fail(source, target):
            if target == self.paths.state_file and not json.loads(pathlib.Path(source).read_bytes())['stop']['open']:
                raise OSError('accounting close failed')
            return replace(source, target)
        return mock.patch.object(os, 'replace', fail)

    def test_repeat_for_synced_picture_with_open_accounting_is_pending(self):
        sup, pid, answers = self.begin_close()
        self.end_game(sup, pid, 143)
        with self.fail_accounting_close():
            self.unlock(sup)
        self.assert_pending(answers[0])
        self.hold_settings()
        reply, = self.off(sup)
        self.assert_pending(reply)
        self.assertEqual(json.loads(self.file.read_bytes())['home'], 'picture')

    def test_one_failed_keeper_read_cannot_reverse_accepted_repeat(self):
        desktop.Persisted(stop=self.saved_record(), hub_seen=True).save(self.paths.state_file)
        sidecar = pathlib.Path(self.paths.keeper_pick)
        sidecar.write_text('{"launch":"old-game","home":"minecraft"}')
        self.runner.lock_held = True
        sup = self.supervisor()
        sup.start()
        self.runner.lock_held = False
        with mock.patch.object(desktop, 'read_object', side_effect=OSError('one failed read')), self.fail_accounting_close():
            reply, = self.off(sup)
        self.assert_pending(reply)
        self.assertFalse(sidecar.exists())
        self.next_session()
        self.assertEqual(json.loads(self.file.read_bytes())['home'], 'picture')

    def test_unlink_failure_refuses_before_save_and_settings(self):
        sup, pid, peer = self.connected()
        sidecar = pathlib.Path(self.paths.keeper_pick)
        sidecar.mkdir()  # unlink cannot remove the entry
        for action, style in [('on', None), ('off', 'picture')]:
            with self.subTest(action=action):
                self.assert_pick_left_world_alone(self.off(sup, action, style), peer)
                self.assertTrue(sidecar.is_dir())

    def test_failed_sync_after_keeper_unlink_continues_the_live_pick(self):
        sup, pid, peer = self.connected()
        sidecar = pathlib.Path(self.paths.keeper_pick)
        sidecar.write_text('{"launch":"old-game","home":"minecraft"}')
        sync_parent = desktop.sync_parent
        def fail(path):
            if path == self.paths.keeper_pick:
                raise OSError('directory sync failed')
            sync_parent(path)
        with mock.patch.object(desktop, 'sync_parent', fail):
            replies = self.off(sup)
        self.assertFalse(sidecar.exists())
        self.assertEqual(replies, [])
        self.confirm(sup, peer)
        self.end_game(sup, pid, 143)
        self.unlock(sup)
        self.assertEqual(replies[0]['pick'], 'saved')

    def test_overrun_after_confirmation_is_a_pending_pick(self):
        sup, _, answers = self.begin_close()
        self.advance(desktop.STOP_BUDGET)
        sup.tick()
        self.assertEqual((answers[0]['ok'], answers[0]['pick']), (False, 'pending'))
        self.assertTrue(self.record()['open'])
        self.assertEqual(self.file.read_bytes(), self.original)

    def test_power_minecraft_without_open_styled_stop(self):
        sup = self.boot('minecraft', record=self.saved_record(open=False, close='called_off'))
        self.assertEqual(sup.state, 'STARTING')

    def test_power_minecraft_open_unconfirmed_stop(self):
        facts, _ = wrapper.end_report('old-game', 'old-login', 'failed hand-off', None, None, None, [])
        wrapper.write_exit(self.paths.exit_file, facts)
        sup = self.boot('minecraft', record=self.saved_record(save=None, sigterm=False))
        self.assertEqual((sup.state, sup.reason, self.record()['open']), ('RECOVERY', 'unsaved', False))
        self.assertEqual(json.loads(self.file.read_bytes())['home'], 'minecraft')

    def test_power_minecraft_open_confirmed_stop(self):
        sup = self.boot('minecraft', record=self.saved_record(kind='shutdown'))
        self.assert_picture(sup)
        self.assertEqual(self.runner.home_pings, [])
        self.assertEqual(self.stored()['accounted'], 'old-game')

    def test_power_picture_open_and_closed_confirmed_stop(self):
        for opened in (True, False):
            with self.subTest(open=opened):
                self.assert_picture(self.boot('picture', record=self.saved_record(open=opened)))
                self.assertFalse(self.runner.prisms)

    def test_power_picture_with_unconfirmed_other_stop(self):
        record = self.saved_record(save=None)
        del record['style']
        sup = self.boot('picture', record=record)
        self.assert_picture(sup)
        self.assertEqual(self.stored()['reason'], 'unsaved')

    def test_power_no_game_either_style_without_a_record(self):
        for style, state in [('minecraft', 'STARTING'), ('picture', 'OFF')]:
            with self.subTest(style=style):
                self.assertEqual(self.boot(style).state, state)
                self.assertIsNone(self.record())

    def test_replay_preserves_broken_bytes_then_explicit_pick_replaces_them(self):
        self.file.write_bytes(b'broken settings')
        desktop.Persisted(stop=self.saved_record(), hub_seen=True).save(self.paths.state_file)
        sup = self.next_session()
        sup.tick()
        self.assertEqual(self.file.read_bytes(), b'broken settings')
        self.assertFalse(self.record()['open'])
        self.assertEqual((sup.home_style, sup.state), ('minecraft', 'STARTING'))
        self.adopt_running_home(sup)
        self.assertTrue(self.off(sup)[0]['ok'])
        self.assert_picture(sup)

    def test_replay_merges_valid_settings_past_one_bad_entry(self):
        self.file.write_bytes(b'{"version":1,"extra":[],"look":"A"}')
        desktop.Persisted(stop=self.saved_record(), hub_seen=True).save(self.paths.state_file)
        sup = self.next_session()
        sup.tick()
        self.assert_picture(sup)
        self.assertEqual(json.loads(self.file.read_bytes())['look'], 'A')

    def test_save_refused_in_joined_shutdown_leaves_unsaved_after_exit(self):
        sup, pid, peer = self.connected()
        self.runner.system = True
        answers = self.off(sup)
        deadline = sup.stop.deadline
        self.advance(1)
        guard = self.stop(sup, 'shutdown')
        self.assertEqual((self.record()['style'], sup.stop.deadline, len(peer.sent)), ('picture', deadline, 1))
        sup.on_lifecycle_message(peer, self.refused(1, 'error'))
        sup.tick()
        self.end_game(sup, pid, 143)
        self.unlock(sup)
        self.assertEqual((sup.state, self.stored()['reason'], self.file.read_bytes()), ('STOPPING', 'unsaved', self.original))
        for reply, in (answers, guard):
            self.assertFalse(reply['ok'])
            self.assertIn('home style was not changed', reply['message'])
        self.assertEqual(self.next_session().reason, 'unsaved')

    def test_accepted_handoff_settles_its_own_stop_before_switching(self):
        sup = self.supervisor()
        self.start_with_home(sup)
        self.assertTrue(sup.on_jvm_start(self.jvm_request())[0])
        self.runner.lock_held = True
        answers = self.off(sup)
        launch = sup.launch.id
        self.assertEqual((self.record()['launch'], self.record()['save'], answers), (launch, None, []))
        again = self.supervisor()
        again.start()
        self.assertTrue(again.in_handoff())
        again.on_jvm_failed(launch, desktop.End(None, 'Java never ran'))
        self.assertEqual(self.file.read_bytes(), self.original)
        self.unlock(again)
        self.assert_picture(again)
        self.assertEqual((self.record()['save'], self.stored()['accounted']), ('nothing', launch))

    def test_exit_report_alone_cannot_commit_style_over_live_java(self):
        sup, pid, answers = self.begin_close()
        sup.on_jvm_report(pid, 143)
        self.runner.lock_held = False
        self.stop(sup)
        sup.tick()
        self.assertIsNone(sup.launch.jvm_ended)
        self.assertEqual((answers, self.file.read_bytes()), ([], self.original))
        self.end_game(sup, pid, 143)
        self.assert_picture(sup)

    def test_next_wrapper_settles_a_quit_before_its_own_admission(self):
        sup, pid, _ = self.connected()
        sup.on_jvm_report(pid, 0)
        self.runner.processes.pop(pid)
        # Play reached the socket before the old pidfd callback. Owning the wrapper
        # lock settles that JVM and exposes its quit during this very request.
        self.assertEqual(sup.on_jvm_start(self.jvm_request()),
                         (False, {'message': 'Start the Minecraft world from home.'}))
        self.assertEqual((sup.state, sup.reason, sup.chosen()), ('OFF', 'quit', 'closed'))

    def test_no_game_must_stage_closed_before_writing_picture(self):
        sup = self.supervisor()
        self.start_with_home(sup)
        with mock.patch.object(desktop, 'write_durable', side_effect=OSError('full')):
            reply, = self.off(sup)
        self.assertFalse(reply['ok'])
        self.assertIn('could not be recorded', reply['message'])
        self.assertEqual(self.file.read_bytes(), self.original)
        self.assertIsNone(sup.open_stop())
        self.assertTrue(self.off(sup)[0]['ok'])
        self.assert_picture(sup)

    def test_no_game_stages_only_closed_and_picture_cleans_only_this_login(self):
        for same_login in (True, False):
            with self.subTest(same_login=same_login):
                sup = self.supervisor()
                self.start_with_home(sup)
                login = sup.login if same_login else dict(instance='previous-login', labwc=None)
                kept = dict(login=login, state='RECOVERY', reason='setup_unfinished')
                sup.persisted.disposition = kept
                sup.save()
                stage = []
                rename = os.replace

                def replace(source, target):
                    if pathlib.Path(target) == self.file:
                        stage.append(self.stored())
                    return rename(source, target)

                with mock.patch.object(os, 'replace', replace):
                    self.assertTrue(self.off(sup)[0]['ok'])
                self.assertEqual((stage[0]['choice']['what'], stage[0]['disposition']), ('closed', kept))
                self.assertNotIn('stop', stage[0])
                self.assertEqual(self.stored()['disposition'], None if same_login else kept)

    def test_both_doors_refuse_at_boot_while_waiting_for_a_foreign_lock(self):
        desktop.Persisted(stop=self.saved_record(), hub_seen=True).save(self.paths.state_file)
        self.runner.lock_held = True
        sup = self.supervisor()
        sup.start()
        self.assertEqual((sup.chosen(), sup.reason), (None, 'quit'))
        self.assertEqual(sup.on_jvm_start({})[1]['message'], 'Your home changes as soon as Minecraft has let go of its files.')
        with mock.patch.object(sup, 'guard_armed', side_effect=AssertionError('guard before style')):
            sup.begin()
        self.assertFalse(self.runner.prisms)
        self.unlock(sup)
        self.assert_picture(sup)

    def test_published_image_settles_record_and_refuses_world(self):
        self.switch.unlink()
        sup = self.boot('minecraft', record=self.saved_record())
        self.assertEqual((sup.state, self.record()['open'], sup.home_style), ('STARTING', False, 'minecraft'))
        self.assertEqual(json.loads(self.file.read_bytes())['home'], 'minecraft')
        for action in ('off', 'on'):
            self.assertEqual(self.off(sup, action)[0]['message'], 'Home styles are not part of this AresOS version yet.')


class StopTest(StopBase):
    def test_an_unknown_writer_lock_never_confirms_a_shutdown(self):
        sup, pid = self.game()
        self.end_game(sup, pid, 0)
        probe = desktop.Runner(self.paths, None)
        self.runner.jvm_lock_state = probe.jvm_lock_state
        lock = pathlib.Path(self.paths.jvm_lock)
        lock.mkdir()  # opening this as the wrapper's lock fails even when tests run as root
        for failure in ('open', 'flock'):
            with self.subTest(failure=failure):
                if failure == 'flock':
                    lock.rmdir()
                with (mock.patch.object(fcntl, 'flock', side_effect=OSError('lock test failed'))
                      if failure == 'flock' else contextlib.nullcontext()):
                    reply, = self.stop(sup, 'shutdown')
                self.assertEqual((reply['ok'], reply['result'], reply['close']), (False, 'unsaved', 'failed'))
                self.assertIn('could not check the desktop lock', self.record()['why'])
                self.assertIn(self.record()['why'], reply['message'])
        self.assertEqual(self.next_session().reason, 'unsaved')

    def test_an_unknown_lock_refuses_a_new_launch_and_instance_reset(self):
        pathlib.Path(self.paths.jvm_lock).mkdir(parents=True)
        self.runner.jvm_lock_state = desktop.Runner(self.paths, None).jvm_lock_state
        sup = self.supervisor()
        sup.start()
        self.assertEqual((sup.reason, self.runner.prisms), ('lock_unknown', []))
        with contextlib.redirect_stderr(io.StringIO()) as errors:
            self.assertEqual(desktop.reset_instance(self.paths), 1)
        self.assertIn('could not check the desktop lock', errors.getvalue())
        self.assertTrue(pathlib.Path(self.paths.instance(self.lock['instance'])).is_dir())

    def test_a_stop_records_saves_closes_and_waits_for_the_exit_and_the_lock(self):
        sup, pid, peer = self.connected()  # the helper never reported a world (a dead helper): the locked one
        views = len(self.runner.views)
        replies = self.stop(sup)
        self.assertEqual((sup.state, sup.status()['stopping']), ('STOPPING', True))
        self.assertEqual(peer.sent, [{'op': 'save_world', 'id': 1, 'reason': 'shutdown'}])
        record = self.record()  # written before the save was asked
        self.assertEqual((record['open'], record['launch'], record['kind'], record['started'], record['sigterm']),
                         (True, sup.launch.id, 'stop', self.wall[0], False))
        self.assertEqual(self.runner.signals, [])  # nothing is closed before the save is confirmed
        self.confirm(sup, peer)
        self.assertEqual(self.runner.signals, ['SIGTERM'])
        self.assertEqual((self.record()['sigterm'], self.record()['save'], self.record()['open']),
                         (True, 'saved', True))
        self.runner.lock_held = True
        self.end_game(sup, pid, 143)
        self.assertEqual(replies, [])  # Java is gone, but its wrapper still holds the desktop lock
        self.assertEqual(len(self.runner.views), views)  # no message window while the stop runs
        self.runner.lock_held = False
        self.advance(desktop.STOP_LOCK_CHECK)
        sup.tick()
        (reply,) = replies
        self.assertEqual((reply['ok'], reply['result'], reply['save'], reply['close'], reply['recorded']),
                         (True, 'confirmed', 'saved', 'exited', True))
        self.assertEqual(reply['message'], 'Stopped: the home was saved first; Minecraft closed.')
        self.assertEqual((sup.state, sup.reason, sup.stop), ('RECOVERY', 'quit', None))
        stored = self.stored()
        self.assertEqual((stored['stop']['open'], stored['stop']['close'], stored['stop']['status']),
                         (False, 'exited', 143))
        self.assertEqual((stored['accounted'], stored['latched'], stored['consecutive'], stored['failures']),
                         (sup.launch.id, False, 0, []))
        self.assertIsNone(sup.retry_at)

    def test_a_stop_goes_on_at_once_on_a_clock_that_moves_between_two_readings(self):
        # The real clock: tick() reads it, and whatever says "due now" reads it a moment later (the loop test
        # found a stop that waited for its deadline this way).
        sup, pid, peer = self.connected()
        readings = itertools.count()
        sup.clock = lambda: self.now[0] + next(readings) * 1e-6
        replies = self.stop(sup)
        self.assertEqual(len(peer.sent), 1)
        self.confirm(sup, peer)
        self.assertEqual(self.runner.signals, ['SIGTERM'])
        self.end_game(sup, pid, 143)
        self.assertEqual((replies[0]['ok'], sup.stop), (True, None))
        self.assertIsNone(sup.stop)
        self.assertGreater(sup.deadline(), 0.0)  # the loop sleeps until the next helper beat

    def test_every_end_after_a_stop_is_stopped_and_three_in_a_row_never_latch(self):
        for status, close in ((143, 'exited'), (0, 'failed'), (-9, 'failed'), (137, 'failed'), (None, 'failed'),
                              (1, 'failed')):
            sup, pid, peer = self.connected()
            replies = self.stop(sup)
            self.confirm(sup, peer)
            if status is None:  # Java and its wrapper went together: no report, no record
                self.runner.processes.pop(pid)
                sup.on_jvm_gone()
                self.advance(desktop.EXIT_REPORT_WAIT)
                sup.tick()
            else:
                self.end_game(sup, pid, status)
            (reply,) = replies
            self.assertEqual((reply['result'], reply['close'], reply['ok']), ('confirmed', close, close == 'exited'))
            self.assertEqual((sup.state, sup.reason, sup.retry_at), ('RECOVERY', 'quit', None), status)
            stored = self.stored()
            self.assertEqual((stored['latched'], stored['consecutive'], stored['failures'], stored['unresolved']),
                             (False, 0, [], None), status)
            self.assertEqual(self.runner.scopes_asked, [])
            self.assertEqual(len(self.runner.prisms), 1)  # never restarted
            self.advance(desktop.MAX_BACKOFF + 1)
            sup.tick()
            self.assertEqual(len(self.runner.prisms), 1)

    def test_a_plain_stop_whose_save_fails_is_called_off_and_its_window_survives_a_heartbeat(self):
        for answer, why in ((lambda: self.refused(1, 'error'), 'could not write AresHub'),
                            (lambda: self.refused(1, 'not_desktop_world'), 'is not an AresOS home'),
                            (lambda: self.saved(1, DATED), 'which is not the home AresHub'),
                            (lambda: {'op': 'world_saved', 'id': 1, 'ok': 'yes'}, 'could not be used')):
            sup, pid, peer = self.connected()
            self.ready(sup)
            replies = self.stop(sup)
            sup.on_lifecycle_message(peer, answer())
            sup.tick()
            (reply,) = replies
            self.assertEqual((reply['ok'], reply['result'], reply['close']), (False, 'called_off', 'called_off'))
            self.assertTrue(reply['message'].startswith('Not stopped: Minecraft keeps running. Not saved:'))
            self.assertIn(why, reply['message'])
            self.assertEqual(self.runner.signals, [])  # the game keeps running
            self.assertEqual((sup.state, sup.reason), ('RECOVERY', 'save_failed'))
            self.assertIn(why, self.runner.views[-1])
            self.assertEqual((self.record()['open'], self.record()['close']), (False, 'called_off'))
            self.heartbeat(sup)
            self.ready(sup)
            self.advance(desktop.START_TIMEOUT)
            sup.tick()
            self.heartbeat(sup)
            self.assertEqual((sup.state, sup.reason), ('RECOVERY', 'save_failed'))
            # `retry` closes it, and the launch runs on as an ordinary one: its crash is counted.
            self.assertEqual(sup.retry(), (True, 'Minecraft is still running; the recovery state is cleared.'))
            self.assertEqual(sup.state, 'IN_WORLD')
            self.end_game(sup, pid, 1)
            self.assertEqual(self.stored()['consecutive'], 1)
            sup.persisted.reset()
            sup.save()

    def test_a_shutdown_closes_anyway_latches_unsaved_and_the_next_start_says_so(self):
        sup, pid, peer = self.connected()
        views = len(self.runner.views)
        replies = self.stop(sup, 'shutdown')  # systemd gives no clear answer: it stays a shutdown
        self.assertTrue(os.path.exists(self.paths.stop_block))
        sup.on_lifecycle_message(peer, self.refused(1, 'error'))
        sup.tick()
        self.assertEqual(self.runner.signals, ['SIGTERM'])  # it cannot be called off
        self.assertEqual((self.record()['save'], self.record()['sigterm']), ('error', True))
        self.end_game(sup, pid, 143)
        (reply,) = replies
        self.assertEqual((reply['ok'], reply['result'], reply['save'], reply['close']),
                         (False, 'unsaved', 'error', 'exited'))
        self.assertIn('could not be confirmed as saved first', reply['message'])
        # The session is ending: the latch is persisted without a window, and nothing is admitted any more.
        self.assertEqual((sup.state, len(self.runner.views)), ('STOPPING', views))
        stored = self.stored()
        self.assertEqual((stored['latched'], stored['reason'], stored['consecutive']), (True, 'unsaved', 0))
        self.assertFalse(sup.on_jvm_start(self.jvm_request())[0])
        self.assertEqual(sup.retry()[0], False)
        self.heartbeat(sup)
        self.assertEqual((sup.state, len(self.runner.prisms)), ('STOPPING', 1))
        # The next start: one window, the home as it is on the disk, and `retry` clears the latch.
        sup = self.next_session()
        self.assertEqual((sup.state, sup.reason), ('RECOVERY', 'unsaved'))
        self.assertIn('could not confirm that your home was saved first', self.runner.views[-1])
        self.assertIn('could not write AresHub', self.runner.views[-1])
        self.assertEqual(self.runner.prisms, [])
        self.assertTrue(sup.retry()[0])
        self.assertEqual((sup.state, self.stored()['latched'], len(self.runner.prisms)), ('STARTING', False, 1))

    def test_what_passes_by_itself_is_asked_again_each_second_and_never_means_nothing_to_save(self):
        for kind in ('stop', 'shutdown'):
            sup, pid = self.game()  # no hello yet: the game is loading, or an adopted one is reconnecting
            began = self.now[0]
            replies = self.stop(sup, kind)
            self.advance(1)
            sup.tick()
            self.assertEqual((replies, self.runner.signals), ([], []))
            peer = FakePeer(pid)
            self.assertTrue(sup.on_lifecycle_hello(peer, self.hello(sup)))
            self.advance(1)
            sup.tick()
            self.assertEqual(peer.sent, [{'op': 'save_world', 'id': 1, 'reason': 'shutdown'}])
            sup.on_lifecycle_message(peer, self.refused(1, 'server_stopping'))
            sup.tick()
            self.assertEqual(len(peer.sent), 1)  # not before a second has passed
            answered = 1
            while not replies and not self.runner.signals:
                self.advance(1)
                sup.tick()
                if len(peer.sent) > answered:
                    answered = len(peer.sent)
                    sup.on_lifecycle_message(peer, self.refused(peer.sent[-1]['id'], 'no_world'))
                    sup.tick()
            # Asked each second, and given up at the save deadline: never taken for "nothing to save".
            self.assertEqual(self.now[0] - began, desktop.STOP_SAVE_WAIT - 1)
            self.assertEqual(answered, desktop.STOP_SAVE_WAIT - 2)
            if kind == 'stop':
                self.assertEqual((replies[0]['result'], self.runner.signals), ('called_off', []))
                self.assertIn('no home is open in Minecraft', replies[0]['message'])
            else:
                self.assertEqual((replies, self.runner.signals), ([], ['SIGTERM']))
                self.end_game(sup, pid, 143)
                self.assertEqual((replies[0]['result'], replies[0]['save']), ('unsaved', 'no_world'))
                self.assertEqual(self.stored()['reason'], 'unsaved')

    def test_a_stop_during_new_home_saves_the_new_home(self):
        sup, pid, peer = self.connected()
        self.ready(sup)
        replies = self.stop(sup, 'shutdown')
        sup.on_lifecycle_message(peer, self.refused(1, 'no_world'))  # the game is switching homes
        sup.tick()
        self.dated_world()
        self.ready(sup, DATED)
        self.assertEqual(sup.state, 'STOPPING')  # the new home's report does not end the stop
        self.advance(desktop.STOP_ASK_AGAIN)
        sup.tick()
        self.assertEqual(peer.sent[-1], {'op': 'save_world', 'id': 2, 'reason': 'shutdown'})
        sup.on_lifecycle_message(peer, self.saved(2, DATED))
        sup.tick()
        self.assertEqual((self.runner.signals, self.record()['save']), (['SIGTERM'], 'saved'))
        self.end_game(sup, pid, 143)
        self.assertEqual((replies[0]['result'], self.stored()['latched']), ('confirmed', False))

    def test_nothing_to_save_needs_positive_evidence(self):
        # No world folder at all: the close goes ahead without a save.
        sup, pid, peer = self.connected()
        shutil.rmtree(os.path.join(self.paths.worlds, self.lock['world']))
        replies = self.stop(sup)
        self.assertEqual((peer.sent, self.runner.signals, self.record()['save']), ([], ['SIGTERM'], 'nothing'))
        self.end_game(sup, pid, 143)
        self.assertEqual((replies[0]['ok'], replies[0]['save']), (True, 'nothing'))
        base.make_world(self.paths, self.lock)
        # A worlds folder that cannot be listed is unknown, never empty.
        sup, pid, peer = self.connected()
        with mock.patch.object(desktop.os, 'scandir', side_effect=PermissionError(13, 'Permission denied')):
            self.stop(sup)
        self.assertEqual((len(peer.sent), self.runner.signals), (1, []))
        self.confirm(sup, peer)
        self.end_game(sup, pid, 143)
        # Nothing running: no record, a pending restart is called off, and the quit window shows.
        sup, pid = self.game()
        self.end_game(sup, pid, 1)
        self.assertIsNotNone(sup.retry_at)
        record = self.record()
        replies = self.stop(sup)
        self.assertEqual((replies[0]['ok'], replies[0]['close'], replies[0]['message']),
                         (True, 'none', 'Nothing to stop: Minecraft is not running.'))
        self.assertEqual((self.record(), sup.retry_at, sup.state, sup.reason), (record, None, 'RECOVERY', 'quit'))
        self.advance(desktop.MAX_BACKOFF + 1)
        sup.tick()
        self.assertEqual(len(self.runner.prisms), 1)
        # A game this supervisor cannot see holds the desktop lock: never "nothing is running".
        self.runner.lock_held = True
        replies = self.stop(sup)
        self.assertEqual((replies[0]['ok'], replies[0]['result']), (False, 'called_off'))
        replies = self.stop(sup, 'shutdown')
        self.assertEqual((replies[0]['ok'], replies[0]['result'], replies[0]['close']), (False, 'unsaved', 'failed'))
        self.assertEqual((self.record()['open'], self.record()['launch']), (True, None))
        self.runner.lock_held = False
        sup = self.next_session()
        self.assertEqual((sup.state, sup.reason, self.record()['open']), ('RECOVERY', 'unsaved', False))

    def test_a_launch_in_hand_off_is_waited_for_and_then_closed(self):
        self.runner = StopRunner()
        sup = self.supervisor()
        sup.start()
        ok, start = sup.on_jvm_start(self.jvm_request())  # authorized; its JVM is not reported yet
        self.assertTrue(ok)
        replies = self.stop(sup)
        self.assertEqual((replies, self.runner.signals, self.record()['launch']), ([], [], start['launch']))
        self.assertFalse(sup.on_jvm_start(self.jvm_request())[0])  # no other JVM is authorized meanwhile
        self.runner.processes[5001] = (5000, 5001 * 7, '')
        self.assertEqual(sup.on_jvm_started(5000, 5001, start['launch']), (True, ''))
        sup.tick()
        peer = FakePeer(5001)
        self.assertTrue(sup.on_lifecycle_hello(peer, self.hello(sup)))
        self.advance(desktop.STOP_ASK_AGAIN)
        sup.tick()
        self.confirm(sup, peer)
        self.assertEqual(self.runner.signals, ['SIGTERM'])
        self.end_game(sup, 5001, 143)
        self.assertEqual((replies[0]['ok'], replies[0]['result']), (True, 'confirmed'))
        # A start that never became a game: the wrapper's word that Java never ran is nothing to save.
        self.runner = StopRunner()
        pathlib.Path(self.paths.runtime_file).unlink()
        sup = self.supervisor()
        sup.start()
        ok, start = sup.on_jvm_start(self.jvm_request())
        replies = self.stop(sup, 'shutdown')
        sup.on_jvm_failed(start['launch'], desktop.failed_start({'reason': 'Java could not be started'}))
        sup.tick()
        self.assertEqual((replies[0]['result'], replies[0]['save'], self.stored()['latched']),
                         ('confirmed', 'nothing', False))
        self.assertEqual(self.stored()['consecutive'], 0)

    def test_a_record_that_cannot_be_written(self):
        with mock.patch.object(desktop, 'write_durable', side_effect=OSError(28, 'No space left on device')):
            # A stop that can be called off is, before anything is asked of the game.
            sup, pid, peer = self.connected()
            replies = self.stop(sup)
            self.assertEqual((replies[0]['result'], replies[0]['recorded'], replies[0]['ok']),
                             ('called_off', False, False))
            self.assertEqual((peer.sent, self.runner.signals), ([], []))
            self.assertEqual((sup.state, sup.reason), ('RECOVERY', 'save_failed'))
            self.assertIn('could not be recorded on the disk', self.runner.views[-1])
            # One that cannot goes on, and its reply says so; the launch is still `stopped`.
            sup, pid, peer = self.connected()
            replies = self.stop(sup, 'shutdown')
            self.confirm(sup, peer)
            self.assertEqual(self.runner.signals, ['SIGTERM'])
            self.end_game(sup, pid, 143)
            (reply,) = replies
            self.assertEqual((reply['result'], reply['close'], reply['recorded'], reply['ok']),
                             ('confirmed', 'exited', False, False))
            self.assertTrue(reply['message'].endswith('The stop could not be recorded on the disk.'))
            self.assertEqual((sup.persisted.consecutive, sup.persisted.latched), (0, False))

    def test_at_the_deadline_the_supervisor_stops_waiting_and_never_kills(self):
        for kind in ('stop', 'shutdown'):
            sup, pid, peer = self.connected()
            views = len(self.runner.views)
            replies = self.stop(sup, kind)
            self.advance(2)
            self.confirm(sup, peer)
            self.advance(desktop.STOP_BUDGET - 2.5)
            sup.tick()
            self.assertEqual(replies, [])
            self.advance(0.5)
            sup.tick()
            (reply,) = replies
            self.assertEqual((reply['ok'], reply['result'], reply['close']), (False, 'confirmed', 'overrun'))
            self.assertEqual(self.runner.signals, ['SIGTERM'])  # one SIGTERM, and nothing else, ever
            record = self.record()  # it still names the launch
            self.assertEqual((record['open'], record['launch'], record['close']), (True, sup.launch.id, 'overrun'))
            self.runner.lock_held = True
            if kind == 'stop':
                self.assertEqual((sup.state, sup.reason), ('RECOVERY', 'stuck'))
                self.ready(sup)
                self.heartbeat(sup)
                self.assertEqual((sup.state, sup.reason), ('RECOVERY', 'stuck'))
                self.assertEqual(sup.retry(), (True, 'Minecraft is still running; the recovery state is cleared.'))
            else:
                self.assertEqual((sup.state, len(self.runner.views)), ('STOPPING', views))
                self.assertFalse(sup.retry()[0])
            self.assertEqual(len(self.runner.prisms), 1)  # no second game
            # When it ends at last, however it ends, it is `stopped`.
            self.runner.lock_held = False
            self.end_game(sup, pid, 137)
            stored = self.stored()
            self.assertEqual((stored['stop']['open'], stored['stop']['close'], stored['latched'],
                              stored['consecutive']), (False, 'overrun', False, 0))
            self.assertEqual((sup.state, sup.reason),
                             ('RECOVERY', 'quit') if kind == 'stop' else ('STOPPING', 'session'))
            self.assertEqual(len(self.runner.prisms), 1)

    def test_ops_that_arrive_during_a_stop_join_it(self):
        sup, pid, peer = self.connected()
        first = self.stop(sup)
        deadline = sup.stop.deadline
        self.advance(3)
        second = self.stop(sup)
        saves = []
        sup.ask_save('backup', saves.append)
        self.assertEqual(len(peer.sent), 1)  # no second save
        self.assertEqual(sup.retry(), (False, 'AresOS is stopping Minecraft right now. Type retry again when '
                                              'that is done.'))
        self.assertEqual(sup.on_jvm_start(self.jvm_request()),
                         (False, {'message': 'AresOS is stopping, so Minecraft is not started now.'}))
        third = self.stop(sup, 'shutdown')  # it makes the stop one that cannot be called off
        self.assertEqual((sup.stop.kind, sup.stop.deadline, self.record()['kind']), ('shutdown', deadline, 'shutdown'))
        self.assertTrue(os.path.exists(self.paths.stop_block))
        sup.on_lifecycle_message(peer, self.refused(1, 'error'))
        sup.tick()
        self.assertEqual(self.runner.signals, ['SIGTERM'])
        self.assertEqual((first, second, third, saves), ([], [], [], []))  # every caller hears it at the end
        self.end_game(sup, pid, 143)
        self.assertEqual((len(first), first, first), (1, second, third))
        self.assertEqual((first[0]['kind'], first[0]['result'], first[0]['seconds']), ('shutdown', 'unsaved', 3.0))
        self.assertEqual([(save.result, save.reason) for save in saves], [('refused', 'error')])

    def test_a_shutdown_while_the_system_is_not_stopping_is_a_plain_stop(self):
        for system, kind in ((False, 'stop'), (True, 'shutdown'), (None, 'shutdown')):
            sup, pid, peer = self.connected()
            self.runner.system = system
            self.stop(sup, 'shutdown')
            self.assertEqual((sup.stop.kind, self.record()['kind']), (kind, kind))
            self.assertEqual(os.path.exists(self.paths.stop_block), kind == 'shutdown')
            self.confirm(sup, peer)
            self.end_game(sup, pid, 143)

    def test_a_replacement_supervisor_calls_the_stop_off_or_goes_on_with_it(self):
        # One that can be called off and had not sent SIGTERM: called off, and the game runs on.
        sup, pid, peer = self.connected()
        self.stop(sup)
        second = self.supervisor()
        second.start()
        self.assertEqual((second.stop, second.state, second.launch.jvm_pid), (None, 'STARTING', pid))
        self.assertEqual((self.record()['open'], self.record()['close']), (False, 'called_off'))
        # After SIGTERM it goes on inside what is left of the one deadline, by the record's start.
        sup, pid, peer = self.connected()
        self.stop(sup)
        self.confirm(sup, peer)
        self.advance(20)
        second = self.supervisor()
        second.start()
        self.assertEqual((second.state, second.stop.phase), ('STOPPING', 'close'))
        self.assertAlmostEqual(second.stop.deadline, self.now[0] + desktop.STOP_BUDGET - 20)
        self.assertFalse(second.on_jvm_start(self.jvm_request())[0])
        self.end_game(second, pid, -9)
        stored = self.stored()
        self.assertEqual((stored['stop']['close'], stored['stop']['save'], stored['latched'], stored['consecutive']),
                         ('failed', 'saved', False, 0))
        self.assertEqual((second.state, second.reason, self.runner.signals), ('RECOVERY', 'quit', ['SIGTERM']))
        # A shutdown that had not got its save goes on with the save: the adopted game's hello comes a moment later.
        sup, pid, peer = self.connected()
        self.stop(sup, 'shutdown')
        self.runner.system = True  # on systemd's word of its own (GATE-2-OFF 5)
        self.advance(5)
        second = self.supervisor()
        second.start()
        self.assertEqual((second.state, second.stop.kind, second.stop.phase), ('STOPPING', 'shutdown', 'save'))
        second.tick()
        self.assertEqual(self.runner.signals, [])
        peer = FakePeer(pid)
        self.assertTrue(second.on_lifecycle_hello(peer, self.hello(second)))
        self.advance(desktop.STOP_ASK_AGAIN)
        second.tick()
        self.confirm(second, peer)
        self.assertEqual(self.runner.signals, ['SIGTERM'])
        self.end_game(second, pid, 143)
        self.assertEqual((self.record()['save'], self.record()['close'], second.state), ('saved', 'exited', 'STOPPING'))
        # Without it the shutdown is finished as a plain stop, and the world stays closed (GATE-2-OFF 5, row 17).
        self.runner.system = None
        sup, pid, peer = self.connected()
        self.stop(sup, 'shutdown')
        self.confirm(sup, peer)
        second = self.supervisor()
        second.start()
        self.assertEqual((second.state, second.stop.kind, second.stop.phase), ('STOPPING', 'stop', 'close'))
        self.end_game(second, pid, 143)
        self.assertEqual((second.state, second.reason, self.runner.signals), ('RECOVERY', 'quit', ['SIGTERM']))

    def test_the_next_start_closes_a_record_whose_launch_is_gone(self):
        # The machine went down in the middle of the save: `stopped`, never a crash, and `unsaved` is latched.
        sup, pid, peer = self.connected()
        launch = sup.launch.id
        self.stop(sup, 'shutdown')
        sup = self.next_session()
        stored = self.stored()
        self.assertEqual((sup.state, sup.reason, stored['accounted']), ('RECOVERY', 'unsaved', launch))
        self.assertEqual((stored['stop']['open'], stored['consecutive'], stored['failures']), (False, 0, []))
        self.assertTrue(sup.retry()[0])
        # A replacement supervisor in a teardown: the game was ended without any report after a confirmed save.
        sup, pid, peer = self.connected()
        self.stop(sup, 'shutdown')
        self.confirm(sup, peer)
        self.runner.processes.pop(pid)
        self.runner.system = True
        views = len(self.runner.views)
        second = self.supervisor()
        second.start()
        stored = self.stored()
        self.assertEqual((second.state, stored['latched'], stored['consecutive'], stored['unresolved']),
                         ('STOPPING', False, 0, None))
        self.assertEqual((stored['stop']['open'], stored['stop']['save'], stored['stop']['close']),
                         (False, 'saved', 'failed'))
        self.assertEqual((len(self.runner.prisms), len(self.runner.views)), (1, views))  # nothing starts or shows
        self.runner.system = None
        # A plain stop whose game ended while no supervisor ran: this session waits at the quit window.
        sup, pid, peer = self.connected()
        self.stop(sup)
        self.confirm(sup, peer)
        self.runner.processes.pop(pid)
        second = self.supervisor()
        second.start()
        self.assertEqual((second.state, second.reason, len(self.runner.prisms)), ('RECOVERY', 'quit', 1))

    def test_the_new_windows_and_the_new_keys_through_r28s_key_list(self):
        persisted = desktop.Persisted()
        for reason, words in (('save_failed', 'Minecraft keeps running and nothing is lost.'),
                              ('stuck', 'It never ends Minecraft by force'),
                              ('unsaved', 'Your home opens as it is on the disk.')):
            text = desktop.message('RECOVERY', reason, 'Not saved: why.', self.lock, persisted)
            self.assertIn(words, text)
            self.assertNotIn(f'{reason}:', text)
            self.assertIn('retry', text)
        sup, pid, peer = self.connected()
        self.ready(sup)
        self.assertEqual(set(self.stored()), set(R28_KEYS))  # no stop yet: exactly the keys R28 wrote itself

        def through_r28():
            stored = self.stored()
            self.assertEqual(stored['schema'], 1)
            self.assertEqual(set(stored) - set(R28_KEYS), {'stop', 'choice'})  # the new keys, which R28 never reads
            mine = desktop.Persisted.load(self.paths.state_file)
            self.assertEqual(r28_load(stored), {key: getattr(mine, key) for key in R28_KEYS[1:]})
            return r28_load(stored)

        self.stop(sup, 'shutdown')
        sup.on_lifecycle_message(peer, self.refused(1, 'error'))
        sup.tick()
        self.assertEqual(through_r28()['latched'], False)  # an open record
        self.end_game(sup, pid, 143)
        seen = through_r28()  # closed, with the latch: R28 shows it as a recovery it does not know, and retry clears
        self.assertEqual((seen['latched'], seen['reason']), (True, 'unsaved'))


class SessionBase(StopBase):
    """A session with a labwc of its own, and what the helper said about the app windows."""

    def supervisor(self, nvidia=False):
        sup = super().supervisor(nvidia=nvidia, environ={
            'HOME': self.paths.home, 'XDG_RUNTIME_DIR': self.paths.runtime, 'LABWC_PID': '77'})
        self.runner.shutdown_checked = getattr(sup, 'on_off_shutdown_checked', None)
        return sup

    def session(self, labwc='watched', game=True, windows=0, names=()):
        """A session whose supervisor got LABWC_PID 77: (supervisor, the game's PID, its lifecycle peer). The
        helper reported `windows` app windows (None: it has not said). Each call is a machine of its own: no state
        from an earlier case."""
        self.runner = StopRunner()
        self.runner.labwc = labwc
        for path in (self.paths.runtime_file, self.paths.stop_block, self.paths.state_file):
            pathlib.Path(path).unlink(missing_ok=True)
        sup = self.supervisor()
        sup.start()
        pid = peer = None
        if game:
            pid, _ = self.run_game(sup)
            peer = FakePeer(pid)
            self.assertTrue(sup.on_lifecycle_hello(peer, self.hello(sup)))
            self.ready(sup)
        if windows is not None:
            sup.on_helper_status({'event': 'windows', 'count': windows, 'names': list(names)})
        def report_windows(request):
            sup.on_helper_status(dict(event='windows', request=request, count=windows, names=list(names)))
            return True
        self.runner.request_windows = report_windows
        return sup, pid, peer

    def end(self, sup, why='SIGTERM'):
        """The session ends under the supervisor: the list its `done` lands in. The loop exits once it has one."""
        done = []
        sup.end_session(why, done.append)
        return done

    def close_game(self, sup, pid, peer, status=143, ident=1):
        self.confirm(sup, peer, ident)
        self.end_game(sup, pid, status)


class OffPresentationTest(SessionBase):
    def setUp(self):
        super().setUp()
        self.switch = self.root / 'world-switch'
        self.switch.touch()
        self.settings = pathlib.Path(self.paths.home, '.config/aresos/settings.json')
        self.settings.parent.mkdir(parents=True)

    def style(self, value):
        self.settings.write_text(json.dumps(dict(version=1, home=value)))

    def adopt_running_home(self, sup):
        self.runner.processes[300] = (1, 150)
        super().adopt_running_home(sup)

    def world(self, sup, action='on'):
        answers = []
        sup.request_world(action, 'picture' if action == 'off' else None, answers.append)
        return answers

    def closed(self, reason):
        self.style('picture' if reason != 'quit' else 'minecraft')
        if reason == 'quit':
            sup, pid, _ = self.session()
            self.end_game(sup, pid, 0)
        else:
            sup, _, _ = self.session(game=False)
            if reason == 'waits':
                self.runner.pressure = 11
                self.assertTrue(self.world(sup)[0]['ok'])
        self.assertEqual((sup.state, sup.reason), ('OFF', reason))
        return sup

    def missed_super(self, sup, count=1, seq=None):
        sup.sync_helper()
        sup.on_helper_status(dict(event='ack', seq=sup.helper_seq if seq is None else seq,
                                  home_search_missed=count))

    def assert_recovery_view(self, sup):
        self.assertIn('home search is unavailable', sup.view or '')
        self.assertIn('Type  retry ', sup.view)
        self.assertIn('Type  world on ', sup.view)

    def exit_window(self, sup, code):
        child = object()
        loop = mock.Mock(supervisor=sup, runner=mock.Mock(view_process=child))
        loop.reap.return_value = code
        self.runner.visible_view = None
        desktop.Loop.on_view(loop, None, child)

    def test_failed_window_spawn_retries_with_growing_delays(self):
        sup = self.closed('off')
        show = self.runner.show_view
        with mock.patch.object(self.runner, 'show_view',
                               side_effect=[False, False, mock.DEFAULT], wraps=show) as launch:
            self.missed_super(sup)
            attempt = self.now[0]
            times = []
            while len(times) < 2 and self.now[0] - attempt < 120:
                previous = launch.call_count
                self.advance(1)
                sup.tick()
                if launch.call_count > previous:
                    times.append(self.now[0])
            self.assertEqual(launch.call_count, 3)
            self.assertGreater(times[0], attempt)
            self.assertGreater(times[1] - times[0], times[0] - attempt)
            self.assertFalse(sup.off_view_dismissed)
        self.assertEqual(self.runner.visible_view, desktop.HOME_RECOVERY_VIEW)

    def test_message_window_reports_a_subprocess_start_failure(self):
        self.closed('off')
        runner = desktop.Runner(self.paths, mock.Mock(environ={}))
        with mock.patch.object(subprocess, 'Popen',
                               side_effect=subprocess.SubprocessError('child setup failed')) as launch:
            self.assertFalse(runner.show_view(desktop.HOME_RECOVERY_VIEW))
        launch.assert_called_once()
        self.assertIsNone(runner.view_process)

    def test_abnormal_window_exit_reopens_and_normal_close_waits_for_a_new_press(self):
        sup = self.closed('off')
        self.runner.ping_reply = False
        self.missed_super(sup)
        self.exit_window(sup, 1)
        self.assertFalse(sup.off_view_dismissed)
        sup.tick()
        self.assertIsNone(self.runner.visible_view)
        self.advance(10)
        sup.tick()
        self.assertEqual(self.runner.visible_view, desktop.HOME_RECOVERY_VIEW)
        self.exit_window(sup, 0)
        self.advance(60)
        self.missed_super(sup)
        sup.tick()
        self.assertIsNone(self.runner.visible_view)
        self.missed_super(sup, count=2)
        sup.tick()
        self.assertEqual(self.runner.visible_view, desktop.HOME_RECOVERY_VIEW)

    def test_message_shell_reports_a_deliberate_close_after_a_failed_command(self):
        rc = (ROOT / 'os/config/usr/share/aresos/desktop-view.bashrc').read_text()
        common_rc = '. /usr/share/aresos/bashrc\n'
        self.assertIn(common_rc, rc)
        rc = rc.replace(common_rc, '', 1)
        for close in ('exit', 'kill -HUP "$$"'):
            with self.subTest(close=close):
                shell = subprocess.run(['/usr/bin/bash', '--noprofile', '--norc', '-i', '-c', rc + '\nfalse\n' + close],
                                       env={}, stdin=subprocess.DEVNULL, capture_output=True, timeout=5)
                self.assertEqual(shell.returncode, 0)

    def test_missed_super_checks_a_live_home_before_opening_a_window(self):
        sup = self.closed('quit')
        self.adopt_running_home(sup)
        sup.tick()
        self.assertIsNone(self.runner.visible_view)
        prior = list(self.runner.views)
        self.runner.ping_reply = None
        self.missed_super(sup)
        sup.tick()
        self.assertEqual(self.runner.views, prior)
        sup.on_helper_status(dict(event='view_alive', alive=True, ping=self.runner.home_pings[-1]))
        self.assertIsNone(self.runner.visible_view)
        self.assertEqual(self.runner.home_signals, [])

    def test_home_that_recovered_after_a_failed_probe_survives_retry(self):
        sup = self.closed('quit')
        self.adopt_running_home(sup)
        sup.tick()
        self.runner.ping_reply = None
        self.missed_super(sup)
        sup.tick()
        self.advance(desktop.HOME_PING_WAIT)
        sup.tick()
        self.assertEqual(self.runner.visible_view, desktop.HOME_RECOVERY_VIEW)
        prior = list(self.runner.home_pings)
        self.runner.ping_reply = True
        self.assertTrue(sup.retry_home()[0])
        self.assertEqual(len(self.runner.home_pings), len(prior) + 1)
        self.assertEqual(self.runner.home_signals, [])
        self.assertIsNone(self.runner.visible_view)

    def test_a_delayed_keyboard_watchdog_report_also_checks_the_home(self):
        sup = self.closed('off')
        self.adopt_running_home(sup)
        sup.on_helper_status(dict(event='ack', seq=sup.helper_seq, home_silent=1))
        sup.tick()
        self.assertEqual(self.runner.home_signals, [])
        self.assertIsNone(self.runner.visible_view)

    def test_retry_ignores_silence_and_invalid_or_late_negative_answers(self):
        for result in ('silent', 'malformed', 'late'):
            with self.subTest(result=result):
                sup = self.closed('off')
                self.adopt_running_home(sup)
                self.runner.ping_reply = None
                self.missed_super(sup)
                sup.tick()
                self.advance(desktop.HOME_PING_WAIT)
                sup.tick()
                self.assertEqual(self.runner.visible_view, desktop.HOME_RECOVERY_VIEW)
                self.assertTrue(sup.retry_home()[0])
                ping = self.runner.home_pings[-1]
                if result == 'malformed':
                    sup.on_helper_status(dict(event='view_alive', alive=None, ping=ping))
                self.advance(desktop.HOME_PING_WAIT)
                if result == 'late':
                    sup.on_helper_status(dict(event='view_alive', alive=False, ping=ping))
                sup.tick()
                self.assertEqual(self.runner.home_signals, [])
                self.assertEqual(self.runner.visible_view, desktop.HOME_RECOVERY_VIEW)

    def test_repeated_empty_shutdown_and_session_signal_keep_the_same_answer(self):
        for reason, second in itertools.product(('off', 'quit', 'waits'), ('guard', 'signal')):
            with self.subTest(reason=reason, second=second):
                sup = self.closed(reason)
                self.adopt_running_home(sup)
                sup.tick()
                self.runner.system = True
                with mock.patch.object(self.runner, 'jvm_lock_state', wraps=self.runner.jvm_lock_state) as lock:
                    first = self.stop(sup, 'shutdown')
                    checks = lock.call_count
                    repeat = self.stop(sup, 'shutdown') if second == 'guard' else self.end(sup)
                    self.assertGreater(lock.call_count, checks)
                self.assertEqual(repeat, first)
                self.assertEqual((self.runner.blacks, self.runner.signals), ([], []))
                self.assertIsNone(self.runner.visible_view)

    def test_a_repeat_shutdown_rechecks_the_lock_and_a_live_launch(self):
        for blocker in ('lock', 'launch'):
            with self.subTest(blocker=blocker):
                sup = self.closed('quit')
                self.runner.system = True
                self.assertTrue(self.stop(sup, 'shutdown')[0]['ok'])
                if blocker == 'lock':
                    self.runner.lock_held = True
                else:
                    # The gate refuses new handoffs during shutdown. Model a live launch found by a later check.
                    sup.launch = desktop.Launch('observed', 'nonce', 'hub', self.now[0], accepted=True)
                reply = self.stop(sup, 'shutdown')
                self.assertEqual(len(self.runner.blacks), 1)
                self.assertFalse(reply and reply[0]['save'] == 'nothing')

    def test_refused_shutdown_resumes_home_and_the_previous_off_state_by_itself(self):
        for reason in ('off', 'quit', 'waits'):
            with self.subTest(reason=reason):
                sup = self.closed(reason)
                self.runner.ping_reply = False
                self.missed_super(sup)
                visible = self.runner.visible_view
                self.runner.system = False
                with mock.patch.object(self.runner, 'system_stopping', wraps=self.runner.system_stopping) as check:
                    self.assertTrue(self.stop(sup, 'shutdown')[0]['ok'])
                    check.assert_not_called()
                self.assertEqual(self.runner.visible_view, visible)
                self.advance(60)
                sup.tick()
                self.assertEqual((sup.state, sup.reason, self.runner.visible_view), ('OFF', reason, visible))
                self.assertTrue(sup.home_wanted())
                self.assertEqual(sup.helper_state()[-1], 'view')
                self.assertEqual(self.runner.blacks, [])

    def test_empty_shutdown_rechecks_after_positive_and_unknown_system_answers(self):
        sup = self.closed('off')
        self.adopt_running_home(sup)
        self.assertTrue(self.stop(sup, 'shutdown')[0]['ok'])
        for answer in (True, None, False):
            self.runner.system = answer
            self.advance(desktop.OFF_SHUTDOWN_RECHECK)
            sup.tick()
            self.assertEqual(sup.state, desktop.OFF if answer is False else desktop.STOPPING)
            self.assertIsNone(self.runner.visible_view)
            self.assertEqual(self.runner.blacks, [])

    def test_refused_shutdown_with_no_window_resumes_a_home_that_exited(self):
        sup = self.closed('off')
        self.adopt_running_home(sup)
        self.runner.system = False
        self.assertIsNone(self.runner.visible_view)
        self.assertTrue(self.stop(sup, 'shutdown')[0]['ok'])
        sup.on_home_pidfd(sup.home_pidfd)
        self.advance(60)
        sup.tick()
        self.assertEqual((sup.state, sup.reason, sup.home_step), ('OFF', 'off', 'query'))
        self.adopt_running_home(sup)
        self.missed_super(sup)
        sup.tick()
        self.assertTrue(sup.off_home.alive)
        self.assertIsNone(self.runner.visible_view)

    def test_empty_shutdown_keeps_the_pending_screen_check(self):
        sup = self.closed('off')
        self.adopt_running_home(sup)
        self.runner.ping_reply = None
        self.missed_super(sup)
        sup.tick()
        ping = self.runner.home_pings[-1]
        self.assertIsNone(self.runner.visible_view)
        self.assertTrue(self.stop(sup, 'shutdown')[0]['ok'])
        sup.on_helper_status(dict(event='view_alive', alive=False, ping=ping))
        self.assertEqual(self.runner.visible_view, desktop.HOME_RECOVERY_VIEW)
        self.assertEqual(self.runner.home_signals, [])

    def test_a_plain_stop_during_a_refused_shutdown_keeps_the_wait_cancelled(self):
        sup = self.closed('waits')
        self.assertTrue(self.stop(sup, 'shutdown')[0]['ok'])
        self.runner.system = False
        self.runner.pressure = 0
        self.assertTrue(self.stop(sup)[0]['ok'])
        self.advance(60)
        sup.tick()
        self.assertEqual((sup.state, sup.reason, sup.chosen()), ('OFF', 'quit', 'closed'))
        self.assertEqual(self.runner.prisms, [])

    def test_refused_shutdown_joining_logout_keeps_cancelled_wait_closed(self):
        sup = self.closed('waits')
        self.runner.request_windows = lambda request: True
        sup.labwc_watched, sup.windows = True, []
        logout = self.stop(sup, 'logout')
        self.assertEqual((logout, sup.stop.phase, sup.chosen()), ([], 'windows', 'closed'))
        self.assertTrue(self.stop(sup, 'shutdown')[0]['ok'])
        self.runner.system = False
        self.runner.pressure = 0
        self.advance(desktop.OFF_SHUTDOWN_RECHECK)
        sup.tick()
        self.assertEqual((sup.state, sup.reason, sup.chosen(), sup.wait_at), ('OFF', 'quit', 'closed', None))
        self.assertEqual(self.runner.prisms, [])

    def test_new_stopping_evidence_invalidates_an_older_running_check(self):
        sup = self.closed('off')
        self.assertTrue(self.stop(sup, 'shutdown')[0]['ok'])
        with mock.patch.object(self.runner, 'start_shutdown_check', return_value=True):
            sup.check_off_shutdown()
        self.runner.system = True
        with mock.patch.object(self.runner, 'cancel_shutdown_check') as cancel:
            self.assertTrue(sup.weigh_shutdown())
            sup.on_off_shutdown_checked(False)  # a late result without a current check
            self.assertEqual((sup.state, sup.block_kind), ('STOPPING', 'shutdown'))
            cancel.assert_called_once_with()

    def test_leaving_off_resets_the_whole_display_question(self):
        sup = self.closed('quit')
        self.adopt_running_home(sup)
        self.runner.ping_reply = None
        self.missed_super(sup)
        sup.tick()
        self.assertIsNotNone(sup.off_home.probe)
        ping = sup.off_home.probe.ping
        sup.enter(desktop.RECOVERY, 'inputs')
        self.assertEqual(sup.off_home, desktop.OffHome())
        sup.on_helper_status(dict(event='view_alive', ping=ping, alive=True))
        self.assertEqual(sup.off_home, desktop.OffHome())

    def test_stale_search_request_cannot_start_after_wait_is_cancelled(self):
        sup = self.closed('waits')
        sup.sync_helper()
        wait_seq = sup.helper_seq
        self.assertTrue(self.stop(sup)[0]['ok'])
        sup.sync_helper()
        self.runner.pressure = 0
        for ticket, seq, intent in (('a' * 32, wait_seq, 'anyway'),
                                    ('b' * 32, sup.helper_seq, 'anyway'),
                                    ('c' * 32, wait_seq, 'pick')):
            fields = {'start_id': seq} if intent == 'anyway' else {}
            sup.on_helper_status(dict(event='setting_request', ticket=ticket, seq=seq,
                                      name='home', value='minecraft', intent=intent, guarded=True, **fields))
        results = [p for p in self.runner.helper_packets[-1] if p['op'] == 'setting_result']
        self.assertEqual([p['result'] for p in results], ['unchanged'] * 3)
        self.assertEqual((sup.reason, sup.chosen(), self.runner.prisms), ('quit', 'closed', []))

    def test_a_new_memory_wait_refuses_missing_stale_and_unknown_ids(self):
        sup = self.closed('waits')
        sup.sync_helper()
        first = sup.helper_seq
        self.assertTrue(self.stop(sup)[0]['ok'])
        self.assertTrue(self.world(sup)[0]['ok'])
        sup.sync_helper()
        current = sup.helper_seq
        self.assertGreater(current, first)
        self.assertEqual((sup.reason, sup.chosen()), ('waits', 'waits'))
        for number, fields in enumerate(({}, {'start_id': first}, {'start_id': current + 1},
                                         {'start_id': True}, {'start_id': str(current)})):
            with self.subTest(fields=fields):
                ticket = format(number, '032x')
                sup.on_helper_status(dict(event='setting_request', ticket=ticket, seq=current, name='home',
                                          value='minecraft', intent='anyway', guarded=bool(fields), **fields))
                result = self.runner.helper_packets[-1][-1]
                self.assertEqual((result['ticket'], result['result']), (ticket, 'unchanged'))
                self.assertEqual(self.runner.prisms, [])
                self.assertEqual((sup.reason, sup.chosen()), ('waits', 'waits'))

    def test_explicit_memory_override_is_consumed_once(self):
        sup = self.closed('waits')
        sup.sync_helper()
        wake = dict(event='setting_request', ticket='a' * 32, seq=sup.helper_seq, name='home',
                    value='minecraft', intent='anyway', guarded=True, start_id=sup.helper_seq)
        sup.on_helper_status(wake)
        sup.on_helper_status(wake)
        sup.on_helper_status(dict(wake, ticket='b' * 32))
        results = [p for p in self.runner.helper_packets[-1] if p['op'] == 'setting_result']
        self.assertEqual([(p['ticket'], p['result']) for p in results],
                         [('a' * 32, 'saved'), ('b' * 32, 'unchanged')])
        self.assertEqual((sup.state, sup.chosen(), len(self.runner.prisms)), ('STARTING', None, 1))

    def test_replacement_does_not_repeat_a_queued_picture_change(self):
        sup, pid, peer = self.session()
        self.adopt_running_home(sup)
        sup.sync_helper()
        request = dict(event='setting_request', ticket='a' * 32, seq=sup.helper_seq, name='home',
                       value='picture', intent='pick', guarded=False)
        sup.on_helper_status(request)
        self.confirm(sup, peer)
        self.assertEqual([p['op'] for p in peer.sent], ['save_world'])
        sup.on_helper_exit(1)
        sup.start_helper()
        self.assertTrue(self.runner.helper_packets[-1][0]['settings_busy'])
        sup.on_helper_status(dict(request, ticket='b' * 32, seq=sup.helper_seq, value='minecraft'))
        self.end_game(sup, pid, 143)
        self.runner.lock_held = False
        self.advance(desktop.STOP_LOCK_CHECK)
        sup.tick()
        results = [p for p in self.runner.helper_packets[-1] if p['op'] == 'setting_result']
        self.assertEqual([(p['ticket'], p['result']) for p in results],
                         [('b' * 32, 'unchanged'), ('a' * 32, 'saved')])
        self.assertEqual(sup.home_style, 'picture')

    def test_open_app_write_leaves_the_supervisor_free_and_publishes_the_new_value(self):
        sup = self.closed('off')
        sup.sync_helper()
        ticket = 'e' * 32
        packet = dict(event='setting_request', ticket=ticket, seq=sup.helper_seq, name='open-apps',
                      value='green', intent='pick', guarded=False)
        with mock.patch.object(self.runner, 'start_open_apps_write', create=True, return_value=True) as start:
            sup.on_helper_status(packet)
            self.assertTrue(sup.status()['helper'])
            sup.on_helper_status(packet)
            start.assert_called_once_with('green', sup.environ)
        self.assertEqual(sup.open_apps_colour, 'white')
        self.settings.write_text(json.dumps({'version': 1, 'home': 'picture', 'open-apps': 'green'}))
        sup.on_open_apps_written(0)
        result = self.runner.helper_packets[-1][-1]
        self.assertEqual((result['ticket'], result['result']), (ticket, 'saved'))
        self.assertEqual(self.runner.helper_packets[-1][-2]['open_apps'], 'green')
        sup.on_helper_status(dict(event='setting_delivered', ticket=ticket))
        self.assertNotIn(ticket, sup.setting_results)
        self.settings.write_text(json.dumps({'version': 1, 'home': 'picture', 'open-apps': 'gold'}))
        sup.beat_helper()  # a command ran outside the helper
        self.assertEqual(self.runner.helper_packets[-1][-1]['open_apps'], 'gold')

    def test_open_app_spawn_and_child_watch_failures_have_different_results(self):
        sup = self.closed('off')
        sup.sync_helper()
        request = dict(event='setting_request', seq=sup.helper_seq, name='open-apps',
                       value='green', intent='pick', guarded=False)
        loop = mock.Mock()
        child = mock.Mock()
        loop.watch_child.side_effect = OSError('could not watch child')
        runner = desktop.Runner(sup.paths, loop)

        def spawned(*args, **kwargs):
            self.settings.write_text(json.dumps({'version': 1, 'home': 'picture', 'open-apps': 'green'}))
            return child

        with mock.patch.object(self.runner, 'start_open_apps_write', runner.start_open_apps_write, create=True), \
                mock.patch.object(desktop.subprocess, 'Popen', side_effect=OSError('could not spawn child')):
            sup.on_helper_status(dict(request, ticket='a' * 32))
        refused = self.runner.helper_packets[-1][-1]
        self.assertEqual((refused['result'], refused['text']),
                         ('unchanged', 'The open-app colour could not be saved.'))
        self.assertEqual(sup.open_apps_colour, 'white')
        loop.watch_child.assert_not_called()
        with mock.patch.object(self.runner, 'start_open_apps_write', runner.start_open_apps_write, create=True), \
                mock.patch.object(desktop.subprocess, 'Popen', side_effect=spawned):
            sup.on_helper_status(dict(request, ticket='b' * 32, seq=sup.helper_seq))
        loop.watch_child.assert_called_once_with('open-apps-write', child)
        child.kill.assert_called_once_with()
        updated, result = self.runner.helper_packets[-1][-2:]
        self.assertEqual(updated['open_apps'], 'green')
        self.assertEqual((result['result'], result['text']), (None, 'The open-app colour could not be confirmed.'))
        self.assertIsNone(sup.setting_ticket)

    def test_uncertain_disk_write_does_not_make_an_unchanged_promise(self):
        sup = self.closed('off')
        sup.sync_helper()
        with mock.patch.object(sup, 'world_on', return_value=(False, None, 'The write could not be confirmed.')):
            sup.on_helper_status(dict(event='setting_request', ticket='e' * 32, seq=sup.helper_seq, name='home',
                                      value='minecraft', intent='pick', guarded=True))
        result = self.runner.helper_packets[-1][-1]
        self.assertIsNone(result['result'])
        self.assertEqual(result['text'], 'The write could not be confirmed.')

    def test_no_world_keeps_a_display_or_a_recovery_attempt_through_one_failure(self):
        failures = ('window', 'home', 'helper', 'shutdown')
        for reason, failure in itertools.product(('off', 'quit', 'waits', 'setup', 'auth', 'fault'), failures):
            ordinary_off = reason in ('off', 'quit', 'waits')
            if not ordinary_off and failure == 'shutdown':
                continue  # These windows keep the legacy stop rules.
            with self.subTest(reason=reason, failure=failure):
                sup = self.closed(reason if ordinary_off else 'off')
                self.runner.ping_reply = False
                if not ordinary_off:
                    state, why = {'setup': (desktop.SETUP, 'setup_cancelled'),
                                  'auth': (desktop.AUTH_REQUIRED, 'auth'),
                                  'fault': (desktop.RECOVERY, 'inputs')}[reason]
                    sup.enter(state, why, 'A required file could not be checked.')
                elif failure != 'helper':
                    self.missed_super(sup)
                expected = self.runner.visible_view
                starts = len(self.runner.prisms)
                if failure == 'window':
                    self.exit_window(sup, 1)
                elif failure == 'home':
                    sup.on_home_child(sup.home_child, 0)
                    sup.on_home_child(sup.home_child, 1)
                elif failure == 'helper':
                    self.runner.helper_alive = False
                    sup.on_helper_exit(1)
                else:
                    self.runner.system = False
                    self.assertTrue(self.stop(sup, 'shutdown')[0]['ok'])
                if failure != 'helper':
                    self.advance(10)
                    sup.tick()
                self.assertFalse(sup.black)
                if not ordinary_off:
                    self.assertIsNotNone(expected)
                    self.assertEqual(self.runner.visible_view, expected)
                else:
                    self.assertIn(self.runner.visible_view, (
                        desktop.HOME_RECOVERY_VIEW, desktop.message(desktop.RECOVERY, 'quit', '', self.lock,
                                                                  sup.persisted)))
                    if failure == 'helper':
                        self.advance(desktop.HELPER_RESTART)
                        sup.tick()
                    if sup.home_step == 'query':
                        self.adopt_running_home(sup)
                    self.runner.ping_reply = True
                    if self.runner.visible_view == desktop.HOME_RECOVERY_VIEW:
                        self.assertTrue(sup.retry_home()[0])
                    sup.tick()
                    self.assertTrue(sup.off_home.alive)
                    self.assertIsNone(self.runner.visible_view)
                self.assertEqual((len(self.runner.prisms), self.runner.home_signals), (starts, []))

    def test_closure_notice_distinguishes_quit_and_plain_stop_from_picture(self):
        for action in ('quit', 'stop', 'off'):
            with self.subTest(action=action):
                self.style('minecraft')
                sup, pid, peer = self.session()
                self.adopt_running_home(sup)
                if action == 'quit':
                    self.end_game(sup, pid, 0)
                else:
                    reply = self.world(sup, 'off') if action == 'off' else self.stop(sup)
                    self.close_game(sup, pid, peer)
                    self.assertTrue(reply[0]['ok'])
                text = self.runner.notices[-1]['text']
                self.assertEqual('for this sign-in' in text, action != 'off')

    def test_quit_and_stop_use_a_live_home_or_todays_quit_window(self):
        for action in ('quit', 'stop', 'off'):
            for live in (False, True):
                if action == 'off' and not live:
                    continue  # the 380b gate refuses Picture in this case
                with self.subTest(action=action, live=live):
                    self.style('minecraft')
                    sup, pid, peer = self.session()
                    if live:
                        self.adopt_running_home(sup)
                    else:
                        sup.on_home_child(sup.home_child, 0)
                        sup.on_home_child(sup.home_child, 1)
                    if action == 'quit':
                        self.end_game(sup, pid, 0)
                    else:
                        reply = self.world(sup, 'off') if action == 'off' else self.stop(sup)
                        self.close_game(sup, pid, peer)
                        self.assertTrue(reply[0]['ok'], reply)
                    self.assertEqual((sup.state, sup.reason), ('OFF', 'off' if action == 'off' else 'quit'))
                    if live:
                        self.assertIsNone(sup.view)
                        self.assertEqual(len(self.runner.notices), 1)
                        self.assertIn('will stay closed', self.runner.notices[0]['text'])
                    else:
                        self.assertIn('Minecraft was closed. Nothing is wrong.', sup.view or '')
                        self.assertEqual(self.runner.notices, [])
                    self.stop(sup)
                    sup.tick()
                    self.assertEqual(len(self.runner.notices), int(live))

    def test_hung_at_quit_gets_legacy_window_then_super_offers_both_commands(self):
        self.style('minecraft')
        sup, pid, _ = self.session()
        self.adopt_running_home(sup)
        self.runner.ping_reply = None
        self.end_game(sup, pid, 0)
        self.assertIsNone(sup.view)
        self.advance(desktop.HOME_PING_WAIT)
        sup.tick()
        self.assertIn('Minecraft was closed. Nothing is wrong.', sup.view or '')
        self.missed_super(sup)
        sup.tick()
        self.advance(desktop.HOME_PING_WAIT)
        sup.tick()
        self.assert_recovery_view(sup)
        self.assertEqual((sup.home_ends, self.runner.home_signals, self.runner.notices), (0, [], []))

    def test_three_failed_starts_in_each_kind_of_off_including_login(self):
        for reason in ('off', 'quit', 'waits'):
            with self.subTest(reason=reason):
                sup = self.closed(reason)
                starts = len(self.runner.prisms)
                for failure in range(1, 5):
                    sup.on_home_child(sup.home_child, 0)  # inactive scope
                    sup.on_home_child(sup.home_child, 1)
                    self.assertEqual(sup.home_due - self.now[0], desktop.HOME_RESTART[failure - 1])
                    self.assertEqual(sum('home search is unavailable' in text for text in self.runner.views),
                                     int(failure >= 3))
                    self.advance(desktop.HOME_RESTART[failure - 1])
                    sup.tick()
                self.assert_recovery_view(sup)
                self.assertEqual((sup.state, sup.reason, len(self.runner.prisms)), ('OFF', reason, starts))
                # The window's retry advances the next home attempt without waiting or touching Minecraft.
                sup.on_home_child(sup.home_child, 0)
                sup.on_home_child(sup.home_child, 1)
                self.assertGreater(sup.home_due, self.now[0])
                self.assertTrue(sup.retry()[0])
                query = sup.home_child
                self.assertEqual(sup.home_step, 'query')
                self.assertTrue(sup.retry()[0])
                self.assertIs(sup.home_child, query)
                self.assertEqual((sup.state, sup.reason, len(self.runner.prisms)), ('OFF', reason, starts))

    def test_super_recovery_closes_only_for_a_fresh_live_home(self):
        for reason in ('off', 'quit', 'waits'):
            with self.subTest(reason=reason):
                sup = self.closed(reason)
                self.runner.ping_reply = None
                self.adopt_running_home(sup)
                self.missed_super(sup, seq=sup.helper_seq - 1)
                self.assertNotIn('home search is unavailable', sup.view or '')
                self.missed_super(sup)
                sup.tick()
                echo = dict(event='view_alive', alive=True, ping=self.runner.home_pings[-1])
                self.assertNotIn('home search is unavailable', sup.view or '')
                self.advance(desktop.HOME_PING_WAIT)
                sup.tick()
                self.assert_recovery_view(sup)
                self.missed_super(sup)
                self.assertEqual(sum('home search is unavailable' in text for text in self.runner.views), 1)
                sup.on_home_pidfd(sup.home_pidfd)
                sup.on_helper_status(echo)
                self.assert_recovery_view(sup)
                self.advance(desktop.HOME_RESTART[0])
                sup.tick()
                self.runner.ping_reply = True
                self.runner.home_group = None
                sup.on_home_child(sup.home_child, 0)
                sup.tick()
                self.assertIsNone(sup.view)
                self.missed_super(sup)
                self.assertIsNone(sup.view)
                # A command typed in the old window can arrive after it closes.
                handler = mock.Mock(supervisor=sup)
                self.assertFalse(desktop.Loop.handle(handler, FakePeer(123), b'{"op":"retry_home"}')['ok'])
                self.assertEqual((sup.state, sup.reason), ('OFF', reason))

    def test_super_with_no_home_and_an_explicit_world_start(self):
        sup = self.closed('off')
        self.missed_super(sup)
        self.assert_recovery_view(sup)
        self.assertEqual(self.runner.prisms, [])
        self.runner.pressure = 0
        self.assertTrue(self.world(sup)[0]['ok'])
        self.assertEqual((sup.state, sup.view, len(self.runner.prisms)), ('STARTING', None, 1))

    def test_only_a_new_super_reopens_a_dismissed_window(self):
        sup = self.closed('off')
        self.missed_super(sup)
        sup.off_view_dismissed = True  # Loop.on_view reaped the terminal the owner closed
        self.missed_super(sup)
        self.assertEqual(len(self.runner.views), 1)
        self.missed_super(sup, count=2)
        self.assertEqual(len(self.runner.views), 2)

    def test_the_same_hung_home_can_return_without_being_restarted(self):
        sup = self.closed('off')
        self.runner.ping_reply = None
        self.adopt_running_home(sup)
        self.missed_super(sup)
        sup.tick()
        self.advance(desktop.HOME_PING_WAIT)
        sup.tick()
        self.assert_recovery_view(sup)
        self.runner.ping_reply = True
        self.advance(5)
        sup.tick()
        self.assertIsNone(sup.view)
        self.assertEqual((self.runner.home_signals, sup.home_ends, self.runner.prisms), ([], 0, []))

    def test_explicit_retry_restarts_a_hung_home_at_its_exit_once(self):
        sup = self.closed('off')
        self.runner.ping_reply = None
        self.adopt_running_home(sup)
        self.missed_super(sup)
        sup.tick()
        self.advance(desktop.HOME_PING_WAIT)
        sup.tick()
        pidfd = sup.home_pidfd
        self.assertTrue(sup.retry_home()[0])
        ping = self.runner.home_pings[-1]
        self.assertTrue(sup.retry_home()[0])
        self.assertEqual(self.runner.home_pings[-1], ping)
        self.assertEqual(self.runner.home_signals, [])
        sup.on_helper_status(dict(event='view_alive', alive=False, ping=ping))
        self.assertEqual(self.runner.home_signals, [(pidfd, signal.SIGKILL)])
        self.assertIsNone(sup.home_child)
        sup.on_home_pidfd(pidfd)
        self.assertEqual(sup.home_due, self.now[0])
        sup.tick()
        self.assertEqual((sup.home_step, self.runner.prisms), ('query', []))
        self.runner.home_group = None
        sup.on_home_child(sup.home_child, 0)
        self.assertTrue(sup.retry_home()[0])
        self.assertFalse(sup.home_child.killed)
        sup.on_home_child(sup.home_child, 1)
        self.assertGreater(sup.home_due, self.now[0])

    def test_recovery_prompt_sends_home_only_retry(self):
        rc = ROOT / 'os/config/usr/share/aresos/desktop-view.bashrc'
        self.assertIn('retry --home', rc.read_text())
        self.assertIn('aresos-desktop world "$@"', rc.read_text())
        with mock.patch.object(desktop, 'request', return_value={'ok': True}), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(desktop.main(['retry', '--home']), 0)
            desktop.request.assert_called_once_with(mock.ANY, {'op': 'retry_home'})

    def test_a_failed_world_start_keeps_the_fault_window_with_or_without_home(self):
        for live, latched in itertools.product((False, True), repeat=2):
            with self.subTest(live=live, latched=latched):
                sup = self.closed('off')
                if live:
                    self.adopt_running_home(sup)
                self.missed_super(sup)
                if latched:
                    sup.set_latch('inputs', 'A required file could not be checked.')
                self.runner.pressure = 0
                with mock.patch.object(self.runner, 'start_prism', side_effect=OSError('Could not open Minecraft')):
                    reply = self.world(sup)[0]
                reason, text = (('inputs', 'A required file could not be checked.') if latched else
                                ('prism_failed', 'Could not open Minecraft'))
                self.assertEqual((reply['pick'], sup.state, sup.reason), ('saved', 'RECOVERY', reason))
                self.assertIn(text, sup.view)
                self.assertFalse(sup.retry_home()[0])
                self.assertEqual((self.runner.notices, self.runner.prisms), ([], []))

    def test_shutdown_and_system_restart_from_each_off_state_keep_the_screen(self):
        for reason in ('off', 'quit', 'waits'):
            for live in (False, True):
                for kind in ('shutdown', 'SIGTERM'):
                    with self.subTest(reason=reason, live=live, kind=kind):
                        sup = self.closed(reason)
                        if live:
                            self.adopt_running_home(sup)
                            sup.tick()
                        else:
                            self.missed_super(sup)
                        visible = sup.view
                        starts = len(self.runner.prisms)
                        with mock.patch.object(self.runner, 'system_stopping', side_effect=AssertionError('wait')):
                            answer = self.stop(sup, kind) if kind == 'shutdown' else self.end(sup)
                        self.assertEqual([(reply['ok'], reply['save'], reply['close']) for reply in answer],
                                         [(True, 'nothing', 'none')])
                        self.assertEqual((sup.state, sup.view, sup.black), ('STOPPING', visible, False))
                        self.assertEqual((self.runner.blacks, len(self.runner.prisms)), ([], starts))
                        sup.on_helper_status(dict(event='ack', seq=sup.helper_seq, home_silent=1))
                        self.assertEqual(self.runner.home_signals, [])
                        self.runner.system = True
                        self.assertFalse(self.world(sup)[0]['ok'])
                        self.assertFalse(sup.retry()[0])
                        self.advance(60)
                        sup.tick()
                        self.assertEqual(len(self.runner.prisms), starts)

    def test_logout_from_each_off_state_keeps_the_screen_and_checks_apps(self):
        for reason in ('off', 'quit', 'waits'):
            with self.subTest(reason=reason):
                sup = self.closed(reason)
                self.missed_super(sup)
                before = sup.view
                sup.on_windows(dict(count=1, names=['Mail']))
                self.assertFalse(self.stop(sup, 'logout')[0]['ok'])
                self.assertEqual(self.runner.labwc_signals, 0)
                sup.on_windows(dict(count=0, names=[]))
                replies = self.stop(sup, 'logout')
                self.assertEqual((replies, self.runner.labwc_signals), ([], 1))
                self.assertEqual((self.runner.blacks, sup.view), ([], before))
                self.assertFalse(sup.retry_home()[0])
                sup.on_labwc_gone()
                self.end(sup, 'labwc ended')
                self.assertTrue(replies[0]['ok'])

    def test_joining_off_logout_does_not_go_black_on_shutdown(self):
        sup = self.closed('waits')
        self.missed_super(sup)
        before = sup.view
        self.runner.request_windows = lambda request: True  # no fresh report yet
        logout = self.stop(sup, 'logout')
        with mock.patch.object(self.runner, 'system_stopping', side_effect=AssertionError('wait')):
            shutdown = self.stop(sup, 'shutdown')
        sup.tick()
        self.assertEqual((self.runner.blacks, sup.view, self.runner.labwc_signals), ([], before, 0))
        self.assertTrue(shutdown[0]['ok'])
        self.assertTrue(logout[0]['ok'])

    def test_world_on_rechecks_a_shutdown_that_did_not_go_ahead(self):
        sup = self.closed('waits')
        self.missed_super(sup)
        self.assertTrue(self.stop(sup, 'shutdown')[0]['ok'])
        self.runner.system = None
        self.assertFalse(self.world(sup)[0]['ok'])
        self.assertEqual((sup.chosen(), self.runner.prisms), ('closed', []))
        self.runner.system = False
        self.runner.pressure = 0
        self.assertTrue(self.world(sup)[0]['ok'])
        self.assertEqual((sup.state, len(self.runner.prisms)), ('STARTING', 1))

    def test_home_retry_rechecks_a_shutdown_that_did_not_go_ahead(self):
        sup = self.closed('off')
        self.missed_super(sup)
        sup.on_home_child(sup.home_child, 0)
        sup.on_home_child(sup.home_child, 1)
        self.assertTrue(self.stop(sup, 'shutdown')[0]['ok'])
        self.runner.system = None
        self.assertFalse(sup.retry_home()[0])
        self.runner.system = False
        self.assertTrue(sup.retry_home()[0])
        self.assertEqual((sup.state, sup.home_step, self.runner.prisms), ('OFF', 'query', []))

    def test_memory_wait_and_a_refused_style_each_send_one_notice(self):
        sup = self.closed('waits')
        self.assertEqual([notice['text'] for notice in self.runner.notices], [desktop.MEMORY_WAIT])
        self.world(sup)
        self.advance(20)
        sup.tick()
        self.assertEqual(len(self.runner.notices), 1)
        self.runner.ping_reply = False
        reply = self.world(sup, 'off')[0]
        self.assertEqual(reply['pick'], 'unchanged')
        text = self.runner.notices[-1]['text']
        self.assertEqual(text, 'Your home stayed the same. The home search could not be checked.')
        self.assertEqual(len(self.runner.notices), 2)

    def test_refused_save_shows_why_picture_did_not_take_effect(self):
        for opens in (True, False):
            with self.subTest(opens=opens):
                self.style('minecraft')
                sup, _, peer = self.session()
                self.adopt_running_home(sup)
                answers = self.world(sup, 'off')
                if not opens:
                    self.runner.show_view = mock.Mock(return_value=False)
                sup.on_lifecycle_message(peer, self.refused(1, 'error'))
                sup.tick()
                self.assertEqual((answers[0]['pick'], sup.home_style, self.runner.signals),
                                 ('unchanged', 'minecraft', []))
                if opens:
                    self.assertIn('could not be confirmed as saved', self.runner.visible_view)
                    self.assertEqual(self.runner.notices, [])
                else:
                    self.assertEqual([notice['text'] for notice in self.runner.notices],
                                     ["Your home stayed the same. Minecraft couldn't confirm the save."])

    def test_published_quit_and_shutdown_keep_their_legacy_windows_and_notices(self):
        self.switch.unlink()
        self.style('minecraft')
        sup, pid, _ = self.session()
        self.adopt_running_home(sup)
        self.end_game(sup, pid, 0)
        self.missed_super(sup)
        self.assertEqual((sup.state, sup.reason), ('RECOVERY', 'quit'))
        self.assertIn('Minecraft was closed. Nothing is wrong.', sup.view)
        self.assertEqual((self.runner.home_pings, self.runner.notices), ([], []))
        self.stop(sup, 'shutdown')
        self.assertTrue(self.runner.blacks)


class WorldOnTest(SessionBase):
    def setUp(self):
        super().setUp()
        (self.root / 'world-switch').touch()
        self.file = pathlib.Path(self.paths.home, '.config/aresos/settings.json')
        self.file.parent.mkdir(parents=True)
        self.file.write_text('{"version":1,"home":"picture","look":"C"}')
        self.sup, _, _ = self.session(game=False)

    def session(self, **kwargs):
        sup, pid, peer = super().session(**kwargs)
        sup.on_home_child(sup.home_child, 0)
        self.runner.home_matches.add(sup.home_child.pid)
        return sup, pid, peer

    def world(self, action='on', *, anyway=False, sup=None):
        replies = []
        (sup or self.sup).request_world(action, 'picture' if action == 'off' else None, replies.append, anyway=anyway)
        reply, = replies
        return reply

    def wait(self):
        self.runner.pressure = 11
        self.assertEqual(self.world(), dict(ok=True, pick='saved', message=desktop.MEMORY_WAIT))
        self.assertEqual(self.stored()['choice'], dict(what='waits', login=self.sup.login))
        self.assertEqual((self.sup.state, self.sup.reason), ('OFF', 'waits'))

    def assert_busy_preserves_world_choice(self, action):
        state = pathlib.Path(self.paths.state_file)
        original = (state.read_bytes(), self.file.read_bytes())
        def timers():
            return (self.sup.wait_at, self.sup.wait_repick, self.sup.wait_style_synced, self.sup.wait_error,
                    self.sup.world_retry_at, self.sup.retry_at, self.sup.lock_at)
        before = (self.sup.chosen(), self.sup.state, self.sup.reason, timers())
        fd = os.open(self.file.parent, os.O_DIRECTORY)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX)
            reply = self.world(action)
        finally:
            os.close(fd)
        self.assertEqual(reply['pick'], 'unchanged')
        self.assertEqual((state.read_bytes(), self.file.read_bytes()), original)
        self.assertEqual((self.sup.chosen(), self.sup.state, self.sup.reason, timers()), before)
        self.assertIn('Nothing changed', reply['message'])

    def test_busy_world_on_from_closed_does_not_start_on_replacement(self):
        self.world(anyway=True)
        self.assertTrue(self.stop(self.sup)[0]['ok'])
        self.assertEqual((self.sup.home_style, self.sup.chosen()), ('minecraft', 'closed'))
        self.assert_busy_preserves_world_choice('on')
        starts = len(self.runner.prisms)
        again = self.supervisor()
        again.start()
        again.tick()
        self.assertEqual((again.chosen(), len(self.runner.prisms)), ('closed', starts))

    def test_busy_repeat_world_on_preserves_the_memory_sampler(self):
        self.wait()
        self.assert_busy_preserves_world_choice('on')
        self.runner.pressure = 0
        self.advance(desktop.PRESSURE_SAMPLE)
        self.sup.tick()
        self.assertEqual(len(self.runner.prisms), 1)

    def test_busy_picture_does_not_cancel_the_memory_wait(self):
        self.wait()
        self.assert_busy_preserves_world_choice('off')
        self.runner.pressure = 0
        self.advance(desktop.PRESSURE_SAMPLE)
        self.sup.tick()
        self.assertEqual(len(self.runner.prisms), 1)

    def test_state_reports_the_style_and_wait_on_first_send_and_at_changes(self):
        def packet():
            self.sup.tick()
            state = self.runner.helper_packets[-1][-1]
            self.assertLess(len(json.dumps(state).encode()), 4096)
            return state['style'], state['waits'], state['seq']

        self.assertEqual(self.runner.helper_packets[-1][0]['style'], 'picture')
        style, waits, before = packet()
        self.assertEqual((style, waits), ('picture', False))
        self.wait()
        style, waits, waiting = packet()
        self.assertEqual((style, waits), ('minecraft', True))
        self.assertGreater(waiting, before)
        self.assertTrue(self.stop(self.sup)[0]['ok'])
        style, waits, closed = packet()  # only waits changed
        self.assertEqual((style, waits), ('minecraft', False))
        self.assertGreater(closed, waiting)
        self.world('off')
        style, waits, picture = packet()  # only style changed
        self.assertEqual((style, waits), ('picture', False))
        self.assertGreater(picture, closed)
        self.world(anyway=True)
        style, waits, started = packet()  # also measure the packet with launch credentials
        self.assertEqual((style, waits), ('minecraft', False))
        self.assertGreater(started, picture)

    def test_repeat_during_memory_wait_saves_the_explicit_pick(self):
        self.wait()
        for stored in (None, 'picture'):
            with self.subTest(stored=stored):
                # The staged wait can survive a crash before the first settings write.
                self.file.unlink(missing_ok=True)
                if stored is not None:
                    self.file.write_text(json.dumps(dict(version=1, home=stored)))
                with mock.patch.object(self.runner, 'memory_pressure', side_effect=AssertionError('resampled')):
                    self.assertEqual(self.world()['pick'], 'saved')
                self.assertEqual(json.loads(self.file.read_bytes())['home'], 'minecraft')
                self.assertEqual(self.stored()['choice']['what'], 'waits')

    def test_repeat_after_failed_consumption_samples_now_and_keeps_sampling(self):
        self.wait()
        with mock.patch.object(desktop, 'write_durable', side_effect=OSError('full')):
            self.assertFalse(self.world(anyway=True)['ok'])
        with mock.patch.object(self.runner, 'memory_pressure', return_value=70) as sample:
            self.assertEqual(self.world(), dict(ok=True, pick='saved', message=desktop.MEMORY_WAIT))
            sample.assert_called_once_with()
            self.assertEqual((self.stored()['choice']['what'], self.runner.prisms), ('waits', []))
            sample.return_value = 0
            self.advance(desktop.PRESSURE_SAMPLE)
            self.sup.tick()
            self.assertEqual(sample.call_count, 2)
        self.assertNotIn('choice', self.stored())
        self.assertEqual(len(self.runner.prisms), 1)

    def test_world_on_rechecks_an_unconfirmed_shutdown_under_picture(self):
        self.sup.block_admission('shutdown')
        again = self.supervisor()
        again.start()
        self.assertEqual((again.home_style, again.block_kind), ('picture', desktop.UNCONFIRMED))
        with mock.patch.object(self.runner, 'system_stopping', return_value=None) as system:
            reply = self.world(sup=again)
            system.assert_called_once()
            self.assertEqual(reply, dict(ok=False, pick='unchanged',
                                         message='Shutdown could not be confirmed. Repeat world on to ask again.'))
        self.assertEqual((again.home_style, again.chosen(), self.runner.prisms), ('picture', None, []))
        self.runner.system = False
        self.assertTrue(self.world(sup=again, anyway=True)['ok'])
        self.assertIsNone(again.block_kind)
        self.assertEqual(len(self.runner.prisms), 1)

    def test_world_on_changes_nothing_while_the_system_really_stops(self):
        self.sup.block_admission('shutdown')
        for anyway in (False, True):
            with self.subTest(anyway=anyway):
                again = self.supervisor()
                again.start()
                self.assertEqual(again.block_kind, desktop.UNCONFIRMED)
                self.runner.system = True
                before = self.file.read_bytes()
                self.assertFalse(self.world(sup=again, anyway=anyway)['ok'])
                self.assertEqual((again.block_kind, again.home_style, again.chosen()), ('shutdown', 'picture', None))
                self.assertEqual(self.file.read_bytes(), before)
                self.advance(desktop.WORLD_WRITE_RETRY)
                again.tick()
                self.assertEqual(self.runner.prisms, [])
                self.runner.system = None

    def test_inherited_wait_samples_only_after_shutdown_is_disproved(self):
        self.wait()
        self.sup.block_admission('shutdown')
        again = self.supervisor()
        again.start()
        self.assertEqual((again.state, again.reason, again.chosen()), ('OFF', 'quit', 'waits'))
        with mock.patch.object(self.runner, 'memory_pressure', return_value=0) as sample:
            self.advance(desktop.WORLD_WRITE_RETRY)
            again.tick()
            sample.assert_not_called()
            self.assertEqual(self.runner.prisms, [])
            self.runner.system = False
            self.assertTrue(self.world(sup=again)['ok'])
            sample.assert_called_once_with()
        self.assertEqual(len(self.runner.prisms), 1)

    def test_called_off_stop_keeps_a_wait_cancelled_after_replacement(self):
        for action in ('stop', 'logout'):
            with self.subTest(action=action):
                self.file.write_text('{"version":1,"home":"picture"}')
                self.sup, _, _ = self.session(game=False)
                self.wait()
                self.runner.lock_held = True
                reply = self.world('off') if action == 'off' else self.stop(self.sup, action)[0]
                self.assertEqual(reply['close'], 'called_off')
                self.assertEqual(self.stored()['choice']['what'], 'closed')
                self.assertIn('The waiting start was cancelled.', reply['message'])
                self.assertNotIn('Minecraft keeps running.', reply['message'])
                self.assertEqual((self.sup.state, self.sup.reason), ('OFF', 'quit'))
                self.runner.lock_held = False
                self.runner.pressure = 0
                again = self.supervisor()
                again.start()
                self.advance(desktop.PRESSURE_SAMPLE)
                again.tick()
                self.assertEqual((again.state, again.reason, self.runner.prisms), ('OFF', 'quit', []))

    def test_picture_refused_by_unseen_game_keeps_memory_wait(self):
        self.wait()
        self.runner.lock_held = True
        reply = self.world('off')
        self.assertEqual((reply['pick'], self.sup.chosen()), ('unchanged', 'waits'))
        self.runner.lock_held = False
        self.runner.pressure = 0
        self.advance(desktop.PRESSURE_SAMPLE)
        self.sup.tick()
        self.assertEqual(len(self.runner.prisms), 1)

    def test_shutdown_over_a_wait_with_a_held_lock_is_not_called_off(self):
        self.wait()
        self.runner.system = True
        self.runner.lock_held = True
        reply, = self.stop(self.sup, 'shutdown')
        self.assertEqual(reply['close'], 'failed')
        self.assertEqual((self.sup.state, self.sup.block_kind), ('STOPPING', 'shutdown'))
        self.assertEqual(self.stored()['choice']['what'], 'closed')
        self.assertEqual(self.runner.prisms, [])

    def test_failed_write_leaves_cancellation_unconfirmed_when_lock_is_unknown(self):
        self.wait()
        with (mock.patch.object(self.runner, 'jvm_lock_state', return_value='unreadable'),
              mock.patch.object(desktop, 'write_durable', side_effect=OSError('full'))):
            reply, = self.stop(self.sup)
        self.assertEqual((reply['close'], reply['recorded']), ('called_off', False))
        self.assertIn('Cancellation of the waiting start could not be confirmed.', reply['message'])
        self.assertEqual(self.sup.chosen(), 'closed')
        self.assertEqual(self.stored()['choice']['what'], 'waits')

    def test_called_off_stop_keeps_earlier_durable_cancellation_when_disk_fails(self):
        self.wait()
        self.runner.lock_held = True
        self.sup.lock_by = self.now[0] + desktop.STOP_LOCK_CHECK
        answers = self.stop(self.sup)
        self.assertEqual(answers, [])
        self.assertEqual(self.stored()['choice']['what'], 'closed')
        with mock.patch.object(desktop, 'write_durable', side_effect=OSError('full')):
            self.advance(desktop.STOP_LOCK_CHECK)
            self.sup.tick()
        reply, = answers
        self.assertEqual((reply['close'], reply['recorded']), ('called_off', True))
        self.assertIn('The waiting start was cancelled.', reply['message'])

    def test_unreadable_pressure_explains_the_wait_and_override(self):
        expected = ('AresOS cannot read the memory pressure (' + str(desktop.PRESSURE_FILE)
                    + '), so it cannot tell that memory is free. Use world on --anyway to start now.')
        self.runner.pressure = None
        self.assertEqual(self.world(), dict(ok=True, pick='saved', message=expected))
        self.assertEqual(self.world(), dict(ok=True, pick='saved', message=expected))
        self.assertEqual(self.sup.status()['message'].strip(), expected)
        self.sup.rest()
        self.assertEqual(self.sup.status()['message'].strip(), expected)
        self.assertEqual(self.stored()['choice']['what'], 'waits')
        self.assertEqual(self.runner.prisms, [])
        self.assertTrue(self.world(anyway=True)['ok'])

    def test_world_on_from_prism_sign_in_leaves_the_cover_off(self):
        self.assertTrue(self.world(anyway=True)['ok'])
        for delayed in (False, True):
            with self.subTest(delayed=delayed):
                self.sup.prism_gave_up()
                self.assertEqual(self.sup.state, 'AUTH_REQUIRED')
                starts = len(self.runner.prisms)
                if delayed:
                    self.wait()
                    self.runner.pressure = 0
                    self.advance(desktop.PRESSURE_SAMPLE)
                    self.sup.tick()
                else:
                    self.assertTrue(self.world(anyway=True)['ok'])
                self.assertEqual(len(self.runner.prisms), starts + 1)
                self.assertFalse(self.sup.cover)

    def test_logout_from_a_wait_excludes_both_admission_timers(self):
        for disk_error in (False, True):
            with self.subTest(disk_error=disk_error):
                if disk_error:
                    self.world('off')
                self.wait()
                if disk_error:
                    with mock.patch.object(desktop, 'write_durable', side_effect=OSError('full')):
                        self.assertFalse(self.world(anyway=True)['ok'])
                answers = self.stop(self.sup, 'logout')
                self.assertEqual((self.sup.stop.phase, self.stored()['choice']['what']), ('logout', 'closed'))
                self.sup.tick()
                self.assertFalse(self.runner.helper_packets[-1][-1]['waits'])
                actions = [action for _, action in self.sup.pending()]
                self.assertNotIn(self.sup.sample_wait, actions)
                self.assertNotIn(self.sup.retry_world_write, actions)
                self.advance(desktop.STOP_BUDGET)
                self.sup.tick()
                reply, = answers
                self.assertIn('The waiting start was cancelled.', reply['message'])
                self.assertFalse(self.runner.prisms)

    def test_order_and_durability_for_an_admitted_start(self):
        seen = []
        sync, rename = os.fsync, os.replace
        self.sup.persisted.disposition = dict(login=self.sup.login, retry_after=1)
        self.sup.save()

        def fsync(fd):
            sync(fd)
            path = pathlib.Path(os.readlink(f'/proc/self/fd/{fd}'))
            if path in (self.file.parent, pathlib.Path(self.paths.state_dir)):
                seen.append('sync ' + path.parent.name + '/' + path.name)
            elif path.name.startswith('.desktop.json.'):
                seen.append('sync state file')
            elif path.name.startswith('.settings.'):
                seen.append('sync settings file')

        def replace(src, dest):
            rename(src, dest)
            if dest == self.paths.state_file:
                state = self.stored()
                seen.append(('state', (state.get('choice') or {}).get('what'), state['disposition']))
            elif dest == self.file:
                seen.append(('style', json.loads(self.file.read_bytes())['home']))

        pressure = lambda: seen.append('sample') or 10
        begin = self.sup.begin
        def enter_door(**kwargs):
            seen.append('door')
            begin(**kwargs)

        with mock.patch.object(os, 'fsync', fsync), mock.patch.object(os, 'replace', replace), \
                mock.patch.object(self.runner, 'memory_pressure', pressure), mock.patch.object(self.sup, 'begin', enter_door):
            reply = self.world()
        state_sync = 'sync state/aresos'
        self.assertEqual(seen[:11], ['sync state file', ('state', 'waits', None), state_sync,
                                     'sync settings file', ('style', 'minecraft'), 'sync .config/aresos',
                                     'sample', 'sync state file', ('state', None, None), state_sync, 'door'])
        self.assertTrue(reply['ok'])
        self.assertEqual(json.loads(self.file.read_bytes())['look'], 'C')
        self.assertEqual(len(self.runner.prisms), 1)
        self.assertTrue(self.sup.cover)

    def test_status_helper_wrapper_and_repeat_do_not_take_a_sample(self):
        self.wait()
        with mock.patch.object(self.runner, 'memory_pressure', return_value=0) as sample:
            for _ in range(2):
                self.assertEqual(self.sup.status()['reason'], 'waits')
                self.sup.on_helper_status(dict(event='windows', count=1, names=['Mail']))
                self.assertEqual(self.world()['message'], desktop.MEMORY_WAIT)
                self.assertEqual(self.sup.helper_state()[1:], ('off', 'view'))
                self.assertIn('waiting', self.sup.on_jvm_start(self.jvm_request())[1]['message'])
                self.sup.begin()
            self.advance(4.99)
            self.sup.tick()
            sample.assert_not_called()
            self.advance(.01)
            self.sup.tick()
            sample.assert_called_once_with()
            self.assertIsNone(self.sup.chosen())
            self.assertFalse(self.sup.cover)
            self.assertTrue(self.sup.launch.automatic)
            self.advance(10)
            self.sup.tick()
            sample.assert_called_once_with()
        self.assertEqual(len(self.runner.prisms), 1)

    def test_sample_age_and_value_boundaries(self):
        for age, value, accepted in ((10.01, 0, False), (10, 10, True), (0, 10.01, False),
                                     (0, None, False), (0, float('nan'), False), (0, -1, False)):
            with self.subTest(age=age, value=value):
                self.world('off')
                def read():
                    self.advance(age)
                    return value
                starts = len(self.runner.prisms)
                with mock.patch.object(self.runner, 'memory_pressure', read):
                    self.assertTrue(self.world()['ok'])
                self.assertEqual(len(self.runner.prisms) - starts, int(accepted))

    def test_replacement_samples_only_after_five_seconds(self):
        self.wait()
        self.runner.pressure = 0
        with mock.patch.object(self.runner, 'memory_pressure', return_value=0) as sample:
            for _ in range(2):
                again = self.supervisor()
                again.start()
                self.advance(4.99)
                again.tick()
                self.assertEqual((again.reason, len(self.runner.prisms)), ('waits', 0))
            sample.assert_not_called()
            self.advance(.02)
            again.tick()
            sample.assert_called_once()
            self.assertEqual(len(self.runner.prisms), 1)

    def test_failed_stage_never_changes_settings(self):
        original = self.file.read_bytes()
        with mock.patch.object(desktop, 'write_durable', side_effect=OSError('full')):
            reply = self.world(anyway=True)
        self.assertFalse(reply['ok'])
        self.assertIn('waiting start', reply['message'])
        self.assertEqual((self.file.read_bytes(), self.sup.reason, self.runner.prisms), (original, 'off', []))

    def style_failure(self, at_sync):
        rename, sync = os.replace, os.fsync
        def replace(src, dest):
            if dest == self.file and not at_sync:
                raise OSError('rename failed')
            return rename(src, dest)
        def fsync(fd):
            if at_sync and pathlib.Path(os.readlink(f'/proc/self/fd/{fd}')) == self.file.parent:
                raise OSError('sync failed')
            return sync(fd)
        self.runner.pressure = 0
        with mock.patch.object(os, 'replace', replace), mock.patch.object(os, 'fsync', fsync):
            reply = self.world(anyway=True)
        self.assertFalse(reply['ok'])
        self.assertIsNone(reply.get('pick'))  # partial write, no automatic retry
        self.assertEqual(self.runner.notices[-1]['text'], reply['message'])
        self.assertIn('reads ' + ('minecraft' if at_sync else 'picture'), reply['message'])
        self.assertIn('could not be confirmed on disk', reply['message'])
        for message in (self.sup.status()['message'], self.sup.retry()[1],
                        self.sup.on_jvm_start(self.jvm_request())[1]['message'],
                        self.stop(self.sup, 'restart')[0]['message']):
            self.assertIn('Repeat world on.', message)
        self.advance(20)
        self.sup.tick()
        self.assertEqual((self.stored()['choice']['what'], len(self.runner.prisms)), ('waits', 0))
        self.assertFalse(self.sup.retry()[0])
        self.assertFalse(self.stop(self.sup, 'restart')[0]['ok'])
        self.assertTrue(self.world(anyway=True)['ok'])
        self.assertEqual(len(self.runner.prisms), 1)

    def test_on_fails_before_settings_rename(self):
        self.style_failure(False)

    def test_on_fails_after_settings_rename(self):
        self.style_failure(True)

    def test_repick_after_visible_rename_arms_the_wait_only_after_success(self):
        sync = os.fsync

        def fail_settings(fd):
            if pathlib.Path(os.readlink(f'/proc/self/fd/{fd}')) == self.file.parent:
                raise OSError('settings rename not confirmed')
            sync(fd)

        with mock.patch.object(os, 'fsync', fail_settings):
            self.assertFalse(self.world()['ok'])
        self.assertEqual((self.sup.state, self.sup.reason), ('OFF', 'waits'))
        self.assertNotIn(self.sup.sample_wait, [action for _, action in self.sup.pending()])
        with mock.patch.object(self.runner, 'memory_pressure', return_value=70) as sample:
            self.advance(desktop.WORLD_WRITE_RETRY)
            self.sup.tick()
            sample.assert_not_called()
            self.assertEqual(self.world(), dict(ok=True, pick='saved', message=desktop.MEMORY_WAIT))
            sample.assert_called_once_with()
            sample.return_value = 0
            self.advance(desktop.PRESSURE_SAMPLE)
            self.sup.tick()
            self.assertEqual(sample.call_count, 2)
        self.assertNotIn('choice', self.stored())
        self.assertEqual(len(self.runner.prisms), 1)

    def test_retry_and_restart_override_once_below_the_open_app(self):
        for op in ('retry', 'restart'):
            with self.subTest(op=op):
                self.world('off')
                self.wait()
                self.sup.on_helper_status(dict(event='windows', count=1, names=['Mail']))
                with mock.patch.object(self.runner, 'memory_pressure', side_effect=AssertionError('sampled override')):
                    ok = self.sup.retry()[0] if op == 'retry' else self.stop(self.sup, op)[0]['ok']
                self.assertTrue(ok)
                self.assertNotIn('choice', self.stored())
                self.assertFalse(self.sup.cover)
                self.assertTrue(self.sup.launch.automatic)

    def test_explicit_start_can_retry_a_failed_consumption_after_storage_recovers(self):
        for op in ('retry', 'restart'):
            with self.subTest(op=op):
                self.world('off')
                self.wait()
                with mock.patch.object(desktop, 'write_durable', side_effect=OSError('full')):
                    self.assertFalse(self.world(anyway=True)['ok'])
                starts = len(self.runner.prisms)
                ok = self.sup.retry()[0] if op == 'retry' else self.stop(self.sup, op)[0]['ok']
                self.assertTrue(ok)
                self.assertEqual(len(self.runner.prisms), starts + 1)
                self.assertIsNone(self.sup.chosen())
                self.assertIsNone(self.sup.world_retry_at)

    def test_consumption_failure_withholds_all_four_requested_starts(self):
        for op in ('on', 'sampler', 'retry', 'restart'):
            with self.subTest(op=op):
                self.world('off')
                self.wait()
                with mock.patch.object(desktop, 'write_durable', side_effect=OSError('state full')):
                    if op == 'retry':
                        ok, message = self.sup.retry()
                    elif op == 'sampler':
                        self.runner.pressure = 0
                        self.advance(5)
                        self.sup.tick()
                        ok, message = False, self.sup.message()
                    else:
                        reply = self.world(anyway=True) if op == 'on' else self.stop(self.sup, 'restart')[0]
                        ok, message = reply['ok'], reply['message']
                self.assertFalse(ok)
                self.assertIn('could not be confirmed on disk', message)
                self.assertEqual((self.sup.chosen(), self.stored()['choice']['what'], len(self.runner.prisms)),
                                 ('waits', 'waits', 0))

    def test_consumption_error_retries_with_a_fresh_sample_and_no_inherited_override(self):
        self.wait()
        with mock.patch.object(desktop, 'write_durable', side_effect=OSError('full')):
            reply = self.world(anyway=True)
        self.assertFalse(reply['ok'])
        self.assertIn('AresOS tries again every minute. Repeat world on to try now.', self.sup.status()['message'])
        self.assertEqual(self.sup.on_jvm_start(self.jvm_request())[1]['message'], reply['message'])
        with mock.patch.object(self.runner, 'memory_pressure', return_value=11) as sample:
            self.advance(59)
            self.sup.tick()
            sample.assert_not_called()
            self.advance(1)
            self.sup.tick()
            sample.assert_called_once()
            self.assertEqual((self.sup.chosen(), len(self.runner.prisms)), ('waits', 0))
            self.assertEqual(self.sup.status()['message'].strip(), desktop.MEMORY_WAIT)
            sample.return_value = 0
            self.advance(5)
            self.sup.tick()
        self.assertEqual(len(self.runner.prisms), 1)
        self.assertNotIn('choice', self.stored())

    def test_failed_consumption_in_recovery_keeps_the_windows_own_instructions(self):
        self.sup.latch('crashes')
        self.assertFalse(self.world()['ok'])
        with mock.patch.object(desktop, 'write_durable', side_effect=OSError('full')):
            ok, reply = self.sup.retry()
        self.assertFalse(ok)
        self.assertIn('could not be confirmed on disk', reply)
        self.assertEqual((self.sup.state, self.sup.reason), ('RECOVERY', 'crashes'))
        window = (self.sup.view, self.sup.status()['message'])
        for message in window:
            self.assertIn('retry', message)
            self.assertNotIn('could not be confirmed on disk', message)
        for message in (reply, *window):
            self.assertNotIn('world on', message)
            self.assertNotIn('every minute', message)

    def test_cancelled_wait_with_a_write_error_does_not_retry_it(self):
        self.wait()
        with mock.patch.object(desktop, 'write_durable', side_effect=OSError('full')):
            self.assertFalse(self.world(anyway=True)['ok'])
        self.sup.tick()
        self.assertFalse(self.runner.helper_packets[-1][-1]['waits'])
        self.assertTrue(self.stop(self.sup)[0]['ok'])
        with mock.patch.object(self.runner, 'memory_pressure', side_effect=AssertionError('sampled a cancelled wait')):
            self.advance(60)
            self.sup.tick()
        self.assertEqual((self.stored()['choice']['what'], len(self.runner.prisms)), ('closed', 0))

    def test_all_latches_survive_on_and_override(self):
        for reason in ('state', 'killed', 'crashes', 'unsaved', 'inputs', 'instance', 'world_missing', 'world_damaged'):
            with self.subTest(reason=reason):
                self.world('off')
                self.sup.latch(reason, 'kept fault')
                self.assertEqual(self.sup.state, 'OFF')
                with mock.patch.object(self.runner, 'memory_pressure', side_effect=AssertionError('sampled a latch')):
                    reply = self.world(anyway=True)
                self.assertFalse(reply['ok'])
                self.assertEqual((self.sup.state, self.sup.reason, self.stored()['reason'], self.sup.chosen()),
                                 ('RECOVERY', reason, reason, 'waits'))
                self.assertEqual(reply['pick'], 'saved')
                self.assertEqual(reply['message'], ' '.join(self.sup.message().split()))
                if reason == 'killed':
                    self.runner.pressure = 0
                    self.assertFalse(self.sup.retry()[0])
                self.assertFalse(self.runner.prisms)

    def test_preserve_prism_wrapper_and_live_java(self):
        self.assertTrue(self.world(anyway=True)['ok'])
        launch = self.sup.launch
        sidecar = pathlib.Path(self.paths.keeper_pick)

        def repick(message):
            self.file.write_text('{"version":1,"home":"picture"}')
            sidecar.write_text('{"launch":"older","home":"picture"}')
            reply = self.world()
            self.assertEqual(reply['pick'], 'saved')
            self.assertIn(message, reply['message'])
            self.assertEqual(json.loads(self.file.read_bytes())['home'], 'minecraft')
            self.assertFalse(sidecar.exists())

        with mock.patch.object(self.runner, 'memory_pressure', side_effect=AssertionError('sampled a running start')):
            repick('already starting')
            self.assertTrue(self.sup.on_jvm_start(self.jvm_request())[0])
            self.runner.lock_held = True
            self.assertTrue(self.sup.in_handoff())
            repick('already starting')
            self.runner.processes[4001] = (4000, 42, '')
            self.assertTrue(self.sup.on_jvm_started(4000, 4001, launch.id)[0])
            repick('already running')
        self.assertIs(self.sup.launch, launch)
        again = self.supervisor()
        again.start()
        self.assertTrue(again.launch.adopted)
        self.assertIn('already running', self.world(sup=again)['message'])
        self.assertEqual(len(self.runner.prisms), 1)
        self.assertNotIn('choice', self.stored())
        self.runner.processes.pop(launch.jvm_pid)
        # The request can beat dispatch of the pidfd.
        self.assertEqual(self.world(sup=again),
                         dict(ok=False, pick='unchanged', message='Minecraft is closing. Try again when it has closed.'))
        self.assertEqual(len(self.runner.prisms), 1)

    def test_reissued_prism_command_can_deliver_only_one_game(self):
        self.assertTrue(self.world(anyway=True)['ok'])
        # Prism has its command but no wrapper has answered. A replacement still owes the start.
        again = self.supervisor()
        again.start()
        self.assertEqual(len(self.runner.prisms), 2)
        pid, _ = self.run_game(again)
        self.assertFalse(again.on_jvm_start(self.jvm_request())[0])
        self.end_game(again, pid, 0)
        self.assertEqual((again.state, again.reason), ('OFF', 'quit'))
        self.assertFalse(again.on_jvm_start(self.jvm_request())[0])
        self.assertEqual(len(self.runner.prisms), 2)

    def test_late_quit_lifts_its_latch_and_preserves_a_newer_wait(self):
        self.assertTrue(self.world(anyway=True)['ok'])
        pid, _ = self.run_game(self.sup)
        self.runner.processes.pop(pid)
        self.sup.on_jvm_gone()
        self.advance(desktop.EXIT_REPORT_WAIT)
        self.sup.tick()
        self.assertEqual(self.sup.reason, 'killed')
        self.world('off')
        self.assertFalse(self.world(anyway=True)['ok'])
        again = self.supervisor()
        again.start()
        self.assertEqual((again.reason, again.chosen()), ('killed', 'waits'))
        again.on_jvm_report(pid, 0)
        self.assertEqual((again.state, again.reason, again.chosen()), ('OFF', 'waits', 'waits'))
        self.assertFalse(self.stored()['latched'])
        self.assertEqual(len(self.runner.prisms), 1)

    def test_two_replacements_during_the_admitted_wrapper_handoff(self):
        self.wait()
        self.assertTrue(self.world(anyway=True)['ok'])
        ok, reply = self.sup.on_jvm_start(self.jvm_request())
        self.assertTrue(ok)
        self.runner.lock_held = True
        for _ in range(2):
            again = self.supervisor()
            again.start()
            self.assertTrue(again.in_handoff())
            self.assertEqual(again.launch.id, reply['launch'])
            self.assertIn('already starting', self.world(sup=again)['message'])
            self.assertEqual((len(self.runner.prisms), again.chosen(), again.wait_at), (1, None, None))
        self.runner.lock_held = False
        again.on_jvm_failed(reply['launch'], desktop.End(None, 'wrapper could not start Java'))
        self.assertEqual((again.state, again.reason, again.chosen()), ('STARTING', 'restarting', None))

    def test_stop_joining_a_restart_blocked_on_the_old_lock_cancels_the_wait(self):
        self.wait()
        self.runner.lock_held = True
        self.sup.lock_by = self.now[0] + 2
        restarting = self.stop(self.sup, 'restart')
        stopping = self.stop(self.sup)
        self.assertEqual((self.sup.chosen(), stopping, restarting), ('closed', [], []))
        self.runner.lock_held = False
        self.advance(desktop.STOP_LOCK_CHECK)
        self.sup.tick()
        for reply in (stopping[0], restarting[0]):
            self.assertIn('The waiting start was cancelled.', reply['message'])
            self.assertIn('not started again', reply['message'])
        self.assertEqual((self.sup.reason, len(self.runner.prisms)), ('quit', 0))

    def test_failed_wait_cancellation_makes_no_durable_promise(self):
        self.wait()
        with mock.patch.object(desktop, 'write_durable', side_effect=OSError('full')):
            reply, = self.stop(self.sup)
        self.assertFalse(reply['ok'])
        self.assertIn('Cancellation of the waiting start could not be confirmed', reply['message'])
        self.assertNotIn('Nothing to stop', reply['message'])
        again = self.supervisor()
        again.start()
        self.assertEqual((again.reason, self.stored()['choice']['what']), ('waits', 'waits'))

    def test_replacement_completes_the_visible_style_sync_before_admission(self):
        self.wait()
        self.runner.pressure = 0
        again = self.supervisor()
        again.start()
        sync = os.fsync
        def fail(fd):
            if pathlib.Path(os.readlink(f'/proc/self/fd/{fd}')) == self.file.parent:
                raise OSError('still cannot confirm the settings rename')
            sync(fd)
        with mock.patch.object(os, 'fsync', fail), mock.patch.object(self.runner, 'memory_pressure') as sample:
            self.advance(5)
            again.tick()
            self.assertEqual((again.chosen(), len(self.runner.prisms)), ('waits', 0))
            self.assertIn('could not be confirmed on disk', again.status()['message'])
            sample.assert_not_called()
        self.advance(59)
        again.tick()
        self.assertEqual((again.chosen(), len(self.runner.prisms)), ('waits', 0))
        self.advance(1)
        synced = []

        def observe(fd):
            if pathlib.Path(os.readlink(f'/proc/self/fd/{fd}')) == self.file.parent:
                synced.append(self.file.parent)
            sync(fd)

        with mock.patch.object(os, 'fsync', observe):
            again.tick()
        self.assertEqual(synced, [self.file.parent])
        self.assertEqual((again.chosen(), len(self.runner.prisms)), (None, 1))

    def test_replacement_admits_a_wait_when_settings_folder_is_absent(self):
        self.wait()
        self.file.unlink()
        self.file.parent.rmdir()
        self.runner.pressure = 0
        again = self.supervisor()
        again.start()
        self.assertEqual((again.home_style, again.reason, self.runner.prisms), ('minecraft', 'waits', []))
        self.advance(desktop.PRESSURE_SAMPLE)
        again.tick()
        self.assertNotIn('choice', self.stored())
        self.assertEqual(len(self.runner.prisms), 1)

    def test_restart_admits_the_wait_without_a_cancellation_reply(self):
        self.wait()
        reply, = self.stop(self.sup, 'restart')
        self.assertTrue(reply['ok'])
        self.assertEqual(reply['restart'], 'started')
        self.assertNotIn('waiting start', reply['message'])
        self.assertNotIn('choice', self.stored())
        self.assertEqual(len(self.runner.prisms), 1)

    def test_state_directory_sync_failure_after_consumption_owes_start_only_on_replacement(self):
        self.wait()
        sync = os.fsync
        def fail(fd):
            if pathlib.Path(os.readlink(f'/proc/self/fd/{fd}')) == pathlib.Path(self.paths.state_dir):
                raise OSError('visible consumption but sync failed')
            sync(fd)
        with mock.patch.object(os, 'fsync', fail):
            reply = self.world(anyway=True)
        self.assertFalse(reply['ok'])
        self.assertIn('could not be confirmed on disk', reply['message'])
        self.assertEqual((self.sup.chosen(), len(self.runner.prisms)), ('waits', 0))
        self.assertNotIn('choice', self.stored())
        again = self.supervisor()
        again.start()
        self.assertEqual((again.reason, len(self.runner.prisms)), (None, 1))

    def test_first_home_still_uses_setup(self):
        shutil.rmtree(self.paths.worlds)
        self.assertTrue(self.world(anyway=True)['ok'])
        self.assertEqual((self.sup.state, self.sup.launch.mode, self.sup.cover), ('SETUP', 'setup', False))

    def test_no_switch_ignores_waits_and_refuses_override(self):
        self.wait()
        (self.root / 'world-switch').unlink()
        again = self.supervisor()
        with mock.patch.object(self.runner, 'memory_pressure', side_effect=AssertionError('sampled without switch')):
            again.start()
            self.assertIsNone(again.chosen())
            self.assertEqual(self.world(sup=again, anyway=True)['message'], desktop.WORLD_UNAVAILABLE)
            self.assertEqual(len(self.runner.prisms), 1)
            again.save()
            self.assertNotIn('choice', self.stored())

    def boot_pair(self, style, waiting):
        self.file.write_text(json.dumps(dict(version=1, home=style)))
        choice = dict(login=self.sup.login, what='waits') if waiting else None
        desktop.Persisted(choice=choice, hub_seen=True).save(self.paths.state_file, durable=True)
        sup = self.next_session()
        self.assertNotEqual(sup.login, self.sup.login)
        self.assertIsNone(sup.chosen())
        self.assertEqual((sup.state, sup.reason, len(self.runner.prisms)),
                         ('OFF', 'off', 0) if style == 'picture' else ('STARTING', None, 1))

    def test_boot_picture_without_wait(self):
        self.boot_pair('picture', False)

    def test_boot_picture_with_wait(self):
        self.boot_pair('picture', True)

    def test_boot_minecraft_with_wait(self):
        self.boot_pair('minecraft', True)

    def test_boot_minecraft_without_wait(self):
        self.boot_pair('minecraft', False)

    def test_wait_round_trip_through_release_29_file_writers(self):
        self.wait()
        folder = pathlib.Path(__file__).parent / 'fixtures/release29-readers'
        state29 = runpy.run_path(str(folder / 'state.py'))['Persisted']
        settings29 = runpy.run_path(str(folder / 'settings.py'))
        state = state29.load(self.paths.state_file)
        self.assertFalse(state.latched)
        self.assertIsNone(state.disposition)
        self.assertNotIn('home', settings29['load'](self.file))
        self.assertEqual(json.loads(self.file.read_text())['home'], 'minecraft')
        state.save(self.paths.state_file)
        settings29['set_value']('look', 'A', self.file)
        self.assertNotIn('home', json.loads(self.file.read_text()))
        again = self.next_session()
        self.assertIsNone(again.chosen())
        self.assertEqual((again.home_style, again.state, len(self.runner.prisms)), ('minecraft', 'STARTING', 1))


class SessionTest(SessionBase):
    """3.2 and 3.3: the session ends under the supervisor (a signal, labwc's end), `logout` and `restart`."""

    # -- 3.2: a signal

    def test_a_signalled_game_that_stays_ready_keeps_its_saved_close(self):
        for request in ('stop', 'shutdown', 'session', 'restart', 'logout'):
            with self.subTest(request=request):
                sup, pid, peer = self.session()
                launch = sup.launch.id
                first = self.stop(sup)
                self.confirm(sup, peer)
                for _ in range(int(desktop.STOP_BUDGET / 5)):
                    self.advance(5)
                    self.heartbeat(sup)
                    sup.tick()
                self.assertEqual((sup.reason, first[0]['save'], first[0]['close']), ('stuck', 'saved', 'overrun'))
                self.assertTrue(sup.status()['ready'])

                self.runner.system = request == 'shutdown'
                replies = self.end(sup) if request == 'session' else self.stop(sup, request)
                if request == 'session':
                    self.assertEqual(replies, [None])
                else:
                    reply, = replies
                    self.assertEqual((reply['save'], reply['close']), ('saved', 'overrun'))
                self.assertEqual(len(peer.sent), 1)
                signals = 2 if request in ('stop', 'shutdown') else 1
                self.assertEqual(self.runner.signals, ['SIGTERM'] * signals)
                self.end_game(sup, pid, 143)
                self.assertEqual((self.record()['save'], self.record()['status']), ('saved', 143))
                self.assertEqual((self.stored()['accounted'], self.stored()['consecutive']), (launch, 0))
                self.assertFalse(self.stored()['latched'])

    def test_a_repeated_stop_remembers_delivery_even_if_the_next_send_fails(self):
        old, _, peer = self.session()
        self.stop(old)
        with mock.patch.object(self.runner, 'signal_jvm', return_value=False):
            self.confirm(old, peer)
        again = self.supervisor()
        again.start()
        self.advance(desktop.STOP_BUDGET)
        again.tick()
        self.assertEqual((again.reason, self.record()['close']), ('stuck', 'overrun'))
        self.assertFalse(again.status()['ready'])

        joined, = self.stop(again)
        self.assertEqual((joined['save'], joined['close'], self.runner.signals), ('saved', 'overrun', ['SIGTERM']))
        self.heartbeat(again)
        self.assertTrue(again.status()['ready'])
        with mock.patch.object(self.runner, 'signal_jvm', return_value=False) as resend:
            joined, = self.stop(again)
            self.assertEqual((joined['save'], joined['close']), ('saved', 'overrun'))
        resend.assert_called_once()
        self.assertEqual(self.end(again), [None])
        self.assertEqual((self.record()['save'], self.record()['close']), ('saved', 'overrun'))

    def test_a_failed_signal_send_on_a_ready_game_needs_a_new_save(self):
        sup, _, peer = self.session()
        first = self.stop(sup)
        with mock.patch.object(self.runner, 'signal_jvm', return_value=False):
            self.confirm(sup, peer)
        self.advance(desktop.STOP_BUDGET)
        self.heartbeat(sup)
        sup.tick()
        self.assertEqual((first[0]['save'], first[0]['close']), ('saved', 'overrun'))
        self.assertTrue(sup.status()['ready'])
        self.assertEqual(self.stop(sup), [])
        self.assertEqual([message['id'] for message in peer.sent], [1, 2])
        self.assertEqual(self.runner.signals, [])

    def test_a_failed_repeat_with_no_delivery_does_not_count_as_a_signal(self):
        old, _, peer = self.session()
        self.stop(old)
        with mock.patch.object(self.runner, 'signal_jvm', return_value=False):
            self.confirm(old, peer)
        again = self.supervisor()
        again.start()
        self.advance(desktop.STOP_BUDGET)
        again.tick()
        self.assertFalse(again.status()['ready'])
        with mock.patch.object(self.runner, 'signal_jvm', return_value=False) as resend:
            reply, = self.stop(again)
        resend.assert_called_once()
        self.assertEqual((reply['save'], reply['close']), ('saved', 'overrun'))
        self.assertFalse(again.launch.signalled)
        peer = FakePeer(again.launch.jvm_pid)
        self.assertTrue(again.on_lifecycle_hello(peer, self.hello(again)))
        self.heartbeat(again)
        self.assertTrue(again.status()['ready'])
        self.assertEqual(self.stop(again), [])
        self.assertEqual([row['op'] for row in peer.sent], ['save_world'])

    def test_a_ready_game_after_an_interrupted_close_gets_a_new_save(self):
        for request in ('stop', 'shutdown', 'session', 'already_signalled', 'signalled_but_still_ready'):
            with self.subTest(request=request):
                old, pid, peer = self.session()
                launch = old.launch.id
                first = self.stop(old)
                signalled = request in ('already_signalled', 'signalled_but_still_ready')
                if signalled:
                    self.confirm(old, peer)
                    self.assertEqual(self.runner.signals, ['SIGTERM'])
                else:
                    with mock.patch.object(self.runner, 'signal_jvm', side_effect=InterruptedError('test cut')):
                        with self.assertRaises(InterruptedError):
                            self.confirm(old, peer)
                    self.assertEqual(self.runner.signals, [])
                self.assertEqual(first, [])
                self.assertEqual((self.record()['launch'], self.record()['save'], self.record()['sigterm']),
                                 (launch, 'saved', True))

                sup = self.supervisor()
                sup.lock = None
                sup.start()
                self.assertTrue(sup.launch.adopted)
                self.advance(desktop.STOP_BUDGET)
                if request != 'already_signalled':
                    self.ready(sup)
                sup.tick()
                self.assertEqual((sup.reason, self.record()['open'], self.record()['close']),
                                 ('stuck', True, 'overrun'))
                self.assertTrue(sup.retry()[0])
                self.assertEqual(sup.state, desktop.STARTING if request == 'already_signalled' else desktop.IN_WORLD)
                self.assertEqual(self.stored()['choice']['what'], desktop.CLOSED)
                peer = FakePeer(pid)
                self.assertTrue(sup.on_lifecycle_hello(peer, self.hello(sup)))

                if request == 'already_signalled':
                    joined, = self.stop(sup)
                    self.assertEqual((joined['save'], joined['close'], peer.sent), ('saved', 'overrun', []))
                    self.assertEqual(self.end(sup), [None])
                    self.end_game(sup, pid, 143)
                    self.assertEqual((self.record()['save'], self.record()['close']), ('saved', 'overrun'))
                    continue

                if request == 'shutdown':
                    self.runner.system = True
                replies = self.end(sup) if request == 'session' else self.stop(sup, request)
                before = ['SIGTERM'] if signalled else []
                self.assertEqual((replies, self.runner.signals), ([], before))
                self.assertEqual(peer.sent, [{'op': 'save_world', 'id': 1, 'reason': 'shutdown'}])
                fresh = self.record()
                self.assertEqual((fresh['open'], fresh['launch'], fresh['save'], fresh['sigterm'], fresh['close']),
                                 (True, launch, None, False, None))
                self.assertGreater(fresh['started'], old.wall() - desktop.STOP_BUDGET)
                if request in ('stop', 'signalled_but_still_ready'):
                    self.confirm(sup, peer)
                else:
                    sup.on_lifecycle_message(peer, self.refused(1, 'error'))
                    sup.tick()
                self.assertEqual(self.runner.signals, before + ['SIGTERM'])
                self.end_game(sup, pid, 143)
                reply, = replies
                self.assertEqual((reply['result'], reply['close']),
                                 ('confirmed' if request in ('stop', 'signalled_but_still_ready') else 'unsaved',
                                  'exited'))
                self.assertEqual((self.record()['launch'], self.record()['open'], self.record()['status']),
                                 (launch, False, 143))
                self.assertEqual((self.stored()['accounted'], self.stored()['consecutive']), (launch, 0))
                again = self.next_session()
                self.assertEqual((self.stored()['accounted'], self.stored()['consecutive']), (launch, 0))
                if request in ('shutdown', 'session'):
                    self.assertEqual((again.state, again.reason, self.runner.prisms),
                                     (desktop.RECOVERY, 'unsaved', []))
                    self.assertIn('not saved', self.runner.views[-1].lower())

    def test_a_signal_runs_the_stop_routine_before_the_supervisor_exits(self):
        sup, pid, peer = self.session()
        self.runner.system = False  # a command's shutdown would be a plain stop now; the session's end is not asked
        views = len(self.runner.views)
        done = self.end(sup)
        self.assertEqual(done, [])  # the supervisor does not exit yet
        self.assertEqual((sup.state, sup.stop.kind, sup.session_over), ('STOPPING', 'shutdown', 'SIGTERM'))
        self.assertEqual(peer.sent, [{'op': 'save_world', 'id': 1, 'reason': 'shutdown'}])
        self.assertTrue(sup.blocked())
        self.assertEqual((self.record()['open'], self.record()['kind']), (True, 'shutdown'))
        # The last seconds of the one deadline are the supervisor's own exit.
        self.assertEqual(sup.stop.deadline, self.now[0] + desktop.STOP_BUDGET - desktop.STOP_EXIT_RESERVE)
        self.assertEqual(sup.exit_by, self.now[0] + desktop.STOP_BUDGET)
        # It cannot be called off: a save that fails closes the game anyway, and the record says unsaved.
        sup.on_lifecycle_message(peer, self.refused(1, 'error'))
        sup.tick()
        self.assertEqual(self.runner.signals, ['SIGTERM'])
        self.end_game(sup, pid, 143)
        (reply,) = done
        self.assertEqual((reply['kind'], reply['result'], reply['close']), ('shutdown', 'unsaved', 'exited'))
        self.assertEqual((sup.state, sup.reason, len(self.runner.views)), ('STOPPING', 'session', views))
        stored = self.stored()
        self.assertEqual((stored['latched'], stored['reason'], stored['stop']['open']), (True, 'unsaved', False))
        self.assertEqual((self.runner.labwc_signals, len(self.runner.prisms)), (0, 1))

    def test_a_signal_that_joins_a_stop_makes_it_final_and_never_extends_it(self):
        sup, pid, peer = self.session()
        replies = self.stop(sup)  # a plain stop: it could be called off
        deadline = sup.stop.deadline
        self.advance(5)
        done = self.end(sup, 'SIGHUP')
        again = self.end(sup, 'SIGTERM')  # a second signal joins too
        self.assertEqual((sup.stop.kind, self.record()['kind'], sup.session_over), ('shutdown', 'shutdown', 'SIGHUP'))
        self.assertEqual(sup.stop.deadline, deadline - desktop.STOP_EXIT_RESERVE)  # the reserve, taken once
        self.assertEqual(sup.exit_by, deadline)
        self.assertEqual(len(peer.sent), 1)  # no second stop, no second save
        sup.on_lifecycle_message(peer, self.refused(1, 'error'))
        sup.tick()
        self.assertEqual((self.runner.signals, replies), (['SIGTERM'], []))  # closed anyway, not called off
        self.end_game(sup, pid, 143)
        (reply,) = replies
        self.assertEqual((reply['kind'], reply['result']), ('shutdown', 'unsaved'))
        self.assertEqual((done, again), (replies, replies))  # every caller hears the one stop's end

    def test_a_signal_with_nothing_running_or_after_an_overrun_ends_at_once(self):
        sup, _, _ = self.session(game=False)  # Prism is up, no Java
        views = len(self.runner.views)
        done = self.end(sup, 'SIGINT')
        self.assertEqual((len(done), sup.stop, sup.state, sup.reason), (1, None, 'STOPPING', 'session'))
        self.assertEqual((done[0]['close'], sup.blocked(), len(self.runner.views)), ('none', True, views))
        self.assertEqual(sup.exit_by, self.now[0] + desktop.STOP_EXIT_RESERVE)
        self.assertIsNone(sup.persisted.stop)  # a stop with nothing running writes no record
        # 2.7: a shutdown stop overran and answered; when the session's signal comes, the supervisor just exits.
        sup, pid, peer = self.session()
        replies = self.stop(sup, 'shutdown')
        self.confirm(sup, peer)
        self.advance(desktop.STOP_BUDGET)
        self.heartbeat(sup)
        sup.tick()
        self.assertEqual(replies[0]['close'], 'overrun')
        self.assertTrue(sup.status()['ready'])
        done = self.end(sup)
        self.assertEqual((done, sup.stop, sup.state, sup.reason), ([None], None, 'STOPPING', 'overrun'))
        self.assertEqual(self.runner.signals, ['SIGTERM'])  # no second SIGTERM, no second deadline
        self.assertEqual((self.record()['open'], self.record()['close']), (True, 'overrun'))

    def test_a_signals_stop_gives_up_early_enough_for_the_supervisors_own_exit(self):
        sup, pid, peer = self.session()
        began = self.now[0]
        done = self.end(sup)
        self.confirm(sup, peer)
        self.advance(desktop.STOP_BUDGET - desktop.STOP_EXIT_RESERVE - 0.1)
        sup.tick()
        self.assertEqual(done, [])
        self.advance(0.1)
        sup.tick()
        (reply,) = done
        self.assertEqual((reply['close'], self.runner.signals), ('overrun', ['SIGTERM']))  # never killed
        # What is left covers the exit's two waits at their shortest: SIGTERM's and SIGKILL's.
        self.assertEqual(sup.exit_by, began + desktop.STOP_BUDGET)
        self.assertGreater(sup.exit_by - self.now[0], desktop.CLEANUP_KILL_WAIT)

    # -- 3.2: labwc

    def test_only_this_sessions_labwc_passes_the_check(self):
        proc = self.root / 'proc'
        mine = f'XDG_RUNTIME_DIR={self.paths.runtime}'

        def process(pid, name, *environ):
            (proc / str(pid)).mkdir(parents=True)
            (proc / str(pid) / 'comm').write_text(name + '\n')
            (proc / str(pid) / 'environ').write_bytes(b''.join(item.encode() + b'\0' for item in environ))

        process(1, 'labwc', 'PATH=/usr/bin', mine)
        process(2, 'labwc', 'XDG_RUNTIME_DIR=/run/user/1001')
        process(3, 'bash', mine)
        process(4, 'labwc', mine + '-other', 'NOTE=' + mine)

        def problem(pid):
            return desktop.labwc_problem(pid, self.paths.runtime, str(proc))

        self.assertIsNone(problem(1))
        self.assertIn('another runtime folder', problem(2))  # the owner's session, seen from a private runtime folder
        self.assertIn('named bash', problem(3))
        self.assertIn('another runtime folder', problem(4))
        with mock.patch.object(desktop.os, 'getuid', return_value=os.getuid() + 1):
            self.assertIn('another user', problem(1))
        with self.assertRaises(ProcessLookupError):
            problem(5)

    def test_a_labwc_with_another_runtime_folder_is_never_watched_or_signalled(self):
        sup, pid, peer = self.session(labwc='that labwc runs on another runtime folder')
        self.assertEqual(self.runner.labwc_watches, [(77, self.paths.runtime)])  # LABWC_PID, and our own folder
        self.assertEqual((sup.labwc_watched, sup.labwc_gone, sup.status()['labwc']), (False, False, False))
        (reply,) = self.stop(sup, 'logout')
        self.assertEqual((reply['ok'], reply['result'], reply['error']), (False, 'refused', 'no_session'))
        self.assertEqual((self.runner.labwc_signals, self.runner.signals, peer.sent, sup.state),
                         (0, [], [], 'IN_WORLD'))
        # Without a LABWC_PID of its own the supervisor asks about no process at all.
        self.runner = StopRunner()
        pathlib.Path(self.paths.runtime_file).unlink()
        plain = base.Base.supervisor(self)
        plain.start()
        self.assertEqual((self.runner.labwc_watches, plain.labwc_watched), ([], False))

    def test_a_supervisor_started_after_its_labwc_ended_starts_nothing_and_stops_what_it_adopts(self):
        sup, _, _ = self.session(labwc='gone', game=False, windows=None)
        self.assertEqual((sup.state, sup.reason, sup.labwc_gone), ('STOPPING', 'session', True))
        self.assertEqual((self.runner.prisms, self.runner.views), ([], []))
        self.assertEqual(len(self.end(sup, 'its labwc had ended')), 1)  # the loop exits at once
        # With a game from before: adopted, stopped (it is asked to save first), and then the supervisor exits.
        first, pid, _ = self.session()
        self.runner.labwc = 'gone'
        later = self.supervisor()
        later.start()
        self.assertEqual((later.launch.jvm_pid, later.labwc_gone), (pid, True))
        done = self.end(later, 'its labwc had ended')
        self.assertEqual((later.stop.kind, done, len(self.runner.prisms)), ('shutdown', [], 1))
        later.tick()  # the adopted game has not said hello to this supervisor yet: asked again in a second
        peer = FakePeer(pid)
        self.assertTrue(later.on_lifecycle_hello(peer, self.hello(later)))
        self.advance(desktop.STOP_ASK_AGAIN)
        later.tick()
        (asked,) = peer.sent
        self.close_game(later, pid, peer, ident=asked['id'])
        (reply,) = done
        self.assertEqual((reply['result'], reply['save'], reply['close']), ('confirmed', 'saved', 'exited'))

    # -- 3.3: logout

    def test_logout_is_refused_while_an_app_window_is_open_or_the_helper_has_not_said(self):
        sup, pid, peer = self.session(windows=2, names=['Mail', 'Files'])
        (reply,) = self.stop(sup, 'logout')
        self.assertEqual((reply['ok'], reply['result'], reply['error'], reply['windows']),
                         (False, 'refused', 'apps_open', ['Mail', 'Files']))
        self.assertEqual(reply['message'], 'Not logged out: 2 apps are still open (Mail, Files). Close them first; '
                                           'nothing was stopped.')
        # It stopped nothing: no save, no signal, no record, no block, and the hub stays.
        self.assertEqual((peer.sent, self.runner.signals, self.runner.labwc_signals), ([], [], 0))
        self.assertEqual((self.record(), sup.blocked(), sup.state, sup.stop), (None, False, 'IN_WORLD', None))
        self.assertEqual(sup.status()['windows'], ['Mail', 'Files'])
        # A count without names, and one that is no number (the helper lost track): unknown counts as open.
        sup.on_helper_status({'event': 'windows', 'count': 1})
        self.assertIn('an app is still open (an app without a name). Close it first',
                      self.stop(sup, 'logout')[0]['message'])
        for count in (None, True, -1, '0'):
            sup.on_helper_status({'event': 'windows', 'count': 0})
            self.assertEqual(sup.app_windows(), [])
            sup.on_helper_status({'event': 'windows', 'count': count})
            self.assertIsNone(sup.app_windows(), count)
            self.assertEqual(self.stop(sup, 'logout')[0]['error'], 'apps_unknown')
        # The helper has not said; and a helper that said zero and then died.
        sup, pid, peer = self.session(windows=None)
        self.assertEqual(self.stop(sup, 'logout')[0]['error'], 'apps_unknown')
        sup, pid, peer = self.session()
        self.assertEqual(sup.app_windows(), [])
        self.runner.helper_alive = False
        sup.on_helper_exit(1)
        self.assertEqual(self.stop(sup, 'logout')[0]['error'], 'apps_unknown')
        self.advance(desktop.HELPER_RESTART)
        sup.tick()  # the new helper has not said yet
        self.assertEqual((self.runner.helper_alive, sup.app_windows()), (True, None))
        self.assertEqual((peer.sent, self.runner.signals, self.runner.labwc_signals), ([], [], 0))

    def test_a_logout_stops_the_game_then_ends_labwc_through_its_pidfd(self):
        sup, pid, peer = self.session()
        views = len(self.runner.views)
        replies = self.stop(sup, 'logout')
        self.assertEqual((sup.stop.kind, sup.blocked(), self.runner.labwc_signals), ('logout', True, 0))
        self.confirm(sup, peer)
        self.assertEqual(self.runner.labwc_signals, 0)  # not before Java is really gone
        self.end_game(sup, pid, 143)
        self.assertEqual((self.runner.labwc_signals, replies, sup.stop.phase, sup.state), (1, [], 'logout', 'STOPPING'))
        sup.tick()
        self.assertEqual(self.runner.labwc_signals, 1)
        # labwc ends: the loop tells the supervisor, and ends the session.
        sup.on_labwc_gone()
        done = self.end(sup, 'labwc ended')
        (reply,) = replies
        self.assertEqual((reply['ok'], reply['logout'], reply['save'], reply['close']),
                         (True, 'exited', 'saved', 'exited'))
        self.assertEqual(reply['message'], 'Logged out: the home was saved first; Minecraft closed.')
        self.assertEqual((done, sup.stop, sup.state, sup.blocked()), (replies, None, 'STOPPING', True))
        # The logout's block became the ending session's: nothing lifts it any more.
        self.assertEqual(json.loads(pathlib.Path(self.paths.stop_block).read_text())['kind'], 'shutdown')
        sup.unblock_admission()
        self.assertTrue(sup.blocked())
        self.assertEqual((len(self.runner.views), len(self.runner.prisms), self.runner.signals),
                         (views, 1, ['SIGTERM']))

    def test_a_logout_with_no_game_running_still_logs_out(self):
        sup, _, _ = self.session(game=False)
        replies = self.stop(sup, 'logout')
        self.assertEqual((self.runner.labwc_signals, replies, sup.stop.phase), (1, [], 'logout'))
        self.assertTrue(sup.blocked())  # written also with nothing running (the lead's fix 2)
        done = self.end(sup, 'SIGTERM')  # the session's signal can come before labwc's end is seen
        (reply,) = replies
        self.assertEqual((reply['ok'], reply['logout'], reply['close']), (True, 'ending', 'none'))
        self.assertEqual(reply['message'], 'Logged out: Minecraft was not running.')
        self.assertEqual((done, self.runner.signals, self.runner.labwc_signals), (replies, [], 1))

    def test_only_the_final_window_request_can_authorize_logout(self):
        for count, reason in ((1, 'apps_open'), (None, 'apps_unknown'), (0, 'apps_unknown')):
            with self.subTest(count=count):
                sup, _, _ = self.session(game=False)
                self.runner.request_windows = mock.Mock(return_value=True)
                replies = self.stop(sup, 'logout')
                (request,) = self.runner.request_windows.call_args.args
                for extra in ({}, {'request': 'old-request'}):
                    sup.on_helper_status(dict(event='windows', count=0, **extra))
                self.assertEqual((replies, self.runner.labwc_signals), ([], 0))
                if count == 0:
                    self.advance(desktop.LOGOUT_WINDOWS_WAIT)  # a late matching zero also fails
                sup.on_helper_status(dict(event='windows', count=count, names=['Mail'], request=request))
                self.assertEqual((replies[0]['logout'], self.runner.labwc_signals, sup.blocked()), (reason, 0, False))

    def test_shutdown_can_join_while_logout_waits_for_a_window_report(self):
        sup, _, _ = self.session(game=False)
        self.runner.request_windows = mock.Mock(return_value=True)
        replies = self.stop(sup, 'logout')
        (request,) = self.runner.request_windows.call_args.args
        shutdown = self.stop(sup, 'shutdown')
        sup.on_helper_status(dict(event='windows', count=0, request=request))
        self.assertEqual((shutdown, replies[0]['kind'], sup.stop, self.runner.labwc_signals),
                         (replies, 'shutdown', None, 0))

    def test_a_logout_that_does_not_go_on_leaves_the_session_and_says_why(self):
        # An app window that appeared during the stop: the count is fresh right before labwc would be signalled.
        sup, pid, peer = self.session()
        replies = self.stop(sup, 'logout')
        sup.on_helper_status({'event': 'windows', 'count': 1, 'names': ['Mail']})
        self.close_game(sup, pid, peer)
        (reply,) = replies
        self.assertEqual((reply['ok'], reply['result'], reply['close'], reply['logout']),
                         (False, 'confirmed', 'exited', 'apps_open'))
        self.assertEqual(reply['message'], 'Stopped: the home was saved first; Minecraft closed. Not logged out: an '
                                           'app is open now (Mail).')
        self.assertEqual((self.runner.labwc_signals, sup.blocked(), sup.state, sup.reason),
                         (0, False, 'RECOVERY', 'quit'))
        # labwc stays: the wait ends at the stop's deadline, the reply says so and the quit window shows.
        sup, pid, peer = self.session()
        replies = self.stop(sup, 'logout')
        began = self.now[0]
        self.close_game(sup, pid, peer)
        self.assertEqual(sup.exit_by, began + desktop.STOP_BUDGET)  # labwc's end would be the supervisor's exit too
        self.advance(desktop.STOP_BUDGET - desktop.STOP_EXIT_RESERVE - 0.1)
        sup.tick()
        self.assertEqual((replies, self.runner.labwc_signals), ([], 1))
        self.advance(0.1)
        sup.tick()
        (reply,) = replies
        self.assertEqual((reply['ok'], reply['logout']), (False, 'stayed'))
        self.assertTrue(reply['message'].endswith('Not logged out: the session did not end within the stop\'s 60 '
                                                  'seconds.'), reply['message'])
        self.assertEqual((self.runner.labwc_signals, sup.blocked(), sup.state, sup.reason, sup.exit_by),
                         (1, False, 'RECOVERY', 'quit', None))
        # Java ended, but not by closing in its own way: not "confirmed and exited", so no logout.
        sup, pid, peer = self.session()
        replies = self.stop(sup, 'logout')
        self.close_game(sup, pid, peer, status=1)
        self.assertEqual((replies[0]['ok'], replies[0]['close'], self.runner.labwc_signals, sup.blocked()),
                         (False, 'failed', 0, False))
        self.assertTrue(replies[0]['message'].endswith(' Not logged out.'), replies[0]['message'])
        # A logout tried after a shutdown's stop never lifts the shutdown's block, whatever labwc does.
        sup, pid, peer = self.session()
        self.stop(sup, 'shutdown')
        self.close_game(sup, pid, peer)
        replies = self.stop(sup, 'logout')
        self.advance(desktop.STOP_BUDGET)
        sup.tick()
        self.assertEqual((replies[0]['logout'], sup.blocked(), sup.state), ('stayed', True, 'STOPPING'))
        self.assertEqual(json.loads(pathlib.Path(self.paths.stop_block).read_text())['kind'], 'shutdown')
        # The save is not confirmed: called off before anything is closed, and its window survives a heartbeat.
        sup, pid, peer = self.session()
        replies = self.stop(sup, 'logout')
        sup.on_lifecycle_message(peer, self.refused(1, 'error'))
        sup.tick()
        self.assertTrue(replies[0]['message'].startswith('Not logged out: Minecraft keeps running. Not saved:'))
        self.assertEqual((self.runner.signals, self.runner.labwc_signals, sup.blocked()), ([], 0, False))
        self.ready(sup)
        self.assertEqual((sup.state, sup.reason), ('RECOVERY', 'save_failed_logout'))
        self.assertIn('AresOS did not log out, because your home could not be confirmed as saved first.',
                      sup.message())

    # -- 3.3: restart

    def test_a_restart_stops_and_starts_again_under_the_cover_when_no_app_is_open(self):
        sup, pid, peer = self.session()
        instance, launch, covers = sup.instance, sup.launch.id, len(self.runner.covers)
        replies = self.stop(sup, 'restart')
        self.confirm(sup, peer)
        self.assertEqual(len(self.runner.prisms), 1)  # nothing starts before Java is gone and the lock is free
        self.end_game(sup, pid, 143)
        (reply,) = replies
        self.assertEqual((reply['ok'], reply['kind'], reply['result'], reply['close'], reply['restart']),
                         (True, 'restart', 'confirmed', 'exited', 'started'))
        self.assertEqual(reply['message'], 'Stopped: the home was saved first; Minecraft closed. Minecraft is '
                                           'starting again.')
        self.assertEqual((sup.state, sup.instance, sup.blocked()), ('STARTING', instance, False))
        self.assertNotEqual(sup.launch.id, launch)
        self.assertEqual((len(self.runner.prisms), self.runner.covers[covers:], sup.launch.automatic),
                         (2, [True], False))  # as retry does: "Starting again…"
        stored = self.stored()
        self.assertEqual((stored['latched'], stored['consecutive'], stored['stop']['kind'], stored['stop']['close']),
                         (False, 0, 'restart', 'exited'))
        self.run_game(sup)  # the new launch is admitted
        self.assertEqual(sup.app_windows(), [])  # the session helper kept tracking across the restart

    def test_a_restart_with_an_app_open_or_unknown_starts_below_it(self):
        for windows in (1, None):
            sup, pid, peer = self.session(windows=windows, names=['Mail'])
            covers = len(self.runner.covers)
            replies = self.stop(sup, 'restart')
            self.close_game(sup, pid, peer)
            self.assertEqual((replies[0]['ok'], replies[0]['restart']), (True, 'started'), windows)
            self.assertEqual((len(self.runner.prisms), len(self.runner.covers), sup.launch.automatic),
                             (2, covers, True))  # as an automatic restart does: no cover over his app
            self.assertTrue(self.runner.helper_packets[-1][-1]['launch']['keep_foreground'])

    def test_a_restart_that_cannot_stop_cleanly_starts_no_second_game(self):
        # The save is not confirmed: the game keeps running and the window says so.
        sup, pid, peer = self.session()
        replies = self.stop(sup, 'restart')
        sup.on_lifecycle_message(peer, self.refused(1, 'error'))
        sup.tick()
        self.assertTrue(replies[0]['message'].startswith('Not restarted: Minecraft keeps running. Not saved:'))
        self.assertEqual((sup.state, sup.reason, self.runner.signals, len(self.runner.prisms)),
                         ('RECOVERY', 'save_failed_restart', [], 1))
        self.assertIn('Minecraft was not restarted, because', sup.message())
        self.assertNotIn('restart', replies[0])
        # Java does not close: `stuck`, and nothing is started while it is there.
        sup, pid, peer = self.session()
        replies = self.stop(sup, 'restart')
        self.confirm(sup, peer)
        self.advance(desktop.STOP_BUDGET)
        sup.tick()
        self.assertEqual((replies[0]['ok'], replies[0]['close']), (False, 'overrun'))
        self.assertTrue(replies[0]['message'].endswith(' Minecraft is not started again.'))
        self.assertEqual((sup.state, sup.reason, len(self.runner.prisms)), ('RECOVERY', 'stuck', 1))
        # Java went before the save was confirmed: the latch must be seen first, so nothing starts by itself.
        sup, pid, peer = self.session()
        replies = self.stop(sup, 'restart')
        self.end_game(sup, pid, 137)
        self.assertEqual((replies[0]['ok'], replies[0]['result']), (False, 'unsaved'))
        self.assertEqual((sup.state, sup.reason, len(self.runner.prisms)), ('RECOVERY', 'unsaved', 1))
        # While the session is ending nothing is started.
        sup, pid, peer = self.session()
        self.stop(sup, 'shutdown')
        self.close_game(sup, pid, peer)
        (reply,) = self.stop(sup, 'restart')
        self.assertEqual((reply['ok'], sup.state, len(self.runner.prisms)), (False, 'STOPPING', 1))
        self.assertEqual(reply['message'], 'Nothing to stop: Minecraft is not running. Minecraft is not started '
                                           'again.')

    def test_a_restart_with_nothing_running_starts_as_retry_does_and_never_twice(self):
        sup, pid, peer = self.session()
        self.stop(sup)
        self.close_game(sup, pid, peer)
        self.assertEqual((sup.state, sup.reason), ('RECOVERY', 'quit'))
        (reply,) = self.stop(sup, 'restart')
        self.assertEqual((reply['ok'], reply['close'], reply['restart']), (True, 'none', 'started'))
        self.assertEqual(reply['message'], 'Nothing to stop: Minecraft is not running. Minecraft is starting again.')
        self.assertEqual((sup.state, len(self.runner.prisms)), ('STARTING', 2))
        # Prism has not handed the game over yet: a second `restart` starts no second Prism.
        (reply,) = self.stop(sup, 'restart')
        self.assertEqual((reply['ok'], reply['restart'], len(self.runner.prisms)), (True, 'starting', 2))
        self.assertTrue(reply['message'].endswith('Minecraft is already starting.'))

    # -- the windows' texts

    def test_the_windows_say_what_was_not_done_and_offer_restart(self):
        for kind, lead in (('stop', 'Minecraft was not stopped'), ('restart', 'Minecraft was not restarted'),
                           ('logout', 'AresOS did not log out')):
            reason = desktop.SAVE_FAILED[kind]
            text = desktop.message('RECOVERY', reason, 'Not saved: why.', self.lock, desktop.Persisted())
            self.assertIn(f'{lead}, because your home could not be confirmed as saved first.\nNot saved: why.\n',
                          text)
            self.assertIn('Minecraft keeps running and nothing is lost.', text)
            self.assertIn(reason, desktop.STICKY)  # it stays until `retry`
        helper = desktop.message('RECOVERY', 'helper', '', self.lock, desktop.Persisted())
        self.assertIn('30 seconds, and this window closes by itself when it is back.', helper)
        self.assertNotIn('Type  restart', helper)
        rc = (base.CONFIG / 'usr/share/aresos/desktop-view.bashrc').read_text(encoding='utf-8')
        self.assertIn('restart() { /usr/libexec/aresos-desktop restart; }', rc)
        self.assertNotIn('logout', rc)  # bash's own word; the message window offers retry and restart only
        source = (base.CONFIG / 'usr/libexec/aresos-desktop').read_text(encoding='utf-8')
        # Java's, labwc's and the native home's watched pidfds, nothing else (the home's: B365 part D's rotation,
        # approved by linux-aresos on 2026-11-30).
        self.assertEqual(source.count('pidfd_send_signal('), 3)
        runner = next(node for node in ast.parse(source).body
                      if isinstance(node, ast.ClassDef) and node.name == 'Runner')
        signal_home = next(node for node in runner.body
                           if isinstance(node, ast.FunctionDef) and node.name == 'signal_home')
        self.assertIn('pidfd_send_signal(', ast.get_source_segment(source, signal_home))
        self.assertNotIn("'--exit'", source)  # never `labwc --exit`


class ClosedTest(SessionBase):
    """His world stays closed until he starts it or that login ends (docs/design/GATE-2-OFF.md 4 to 7). What a dead
    supervisor leaves at each point is the crash sweep's (test_aresos_crash_sweep.py); here are the records' form, the
    order of the writes, the answers' words and the writes that fail."""
    LABWC = (1, 770, '')
    FULL = OSError(28, 'No space left on device')

    def session(self, **options):
        sup, pid, peer = super().session(**options)
        self.runner.system = False
        return sup, pid, peer

    def successor(self, labwc=..., watched='watched'):
        """Another supervisor on the same runtime folder. `labwc`: what process 77 is for it."""
        if labwc is not ...:
            self.runner.processes.pop(77, None)
            if labwc is not None:
                self.runner.processes[77] = labwc
        self.runner.labwc = watched
        sup = self.supervisor()
        sup.start()
        return sup

    def closed(self, sup):
        return {'login': sup.login, 'what': 'closed'}

    def block(self):
        return json.loads(pathlib.Path(self.paths.stop_block).read_text())

    def runtime(self):
        return json.loads(pathlib.Path(self.paths.runtime_file).read_text())

    def shows(self, sup):
        return sup.state, sup.reason

    def written(self, seen=lambda: None):
        """Every file the supervisor writes from here on, in order: (its name, its content, whether its folder was
        fsynced too, what `seen()` gave at that moment)."""
        writes, atomic, durable = [], desktop.write_atomic, desktop.write_durable

        def write(path, data, mode=0o644):
            writes.append([os.path.basename(path), json.loads(data), False, seen()])
            atomic(path, data, mode)

        def write_and_sync(path, data, mode=0o644):
            durable(path, data, mode)
            writes[-1][2] = True

        self.enterContext(mock.patch.object(desktop, 'write_atomic', write))
        self.enterContext(mock.patch.object(desktop, 'write_durable', write_and_sync))
        return writes

    def full_disk(self, *names):
        """desktop.json (or the files named) cannot be written inside this context."""
        names, atomic = names or ('desktop.json',), desktop.write_atomic

        def write(path, data, mode=0o644):
            if os.path.basename(path) in names:
                raise self.FULL
            atomic(path, data, mode)

        return mock.patch.object(desktop, 'write_atomic', write)

    def test_a_request_waiting_for_a_report_keeps_its_choice_before_a_replacement(self):
        for kind in ('stop', 'logout', 'shutdown', 'restart'):
            with self.subTest(kind=kind):
                sup, pid, _ = self.session()
                self.runner.system = True
                self.runner.processes.pop(pid)
                self.runner.lock_held = True
                sup.on_jvm_gone()
                with mock.patch.object(desktop, 'write_durable', wraps=desktop.write_durable) as durable:
                    replies = self.stop(sup, kind)
                self.assertEqual((sup.stop.phase, replies, self.record()), ('prior', [], None))
                if kind == 'restart':
                    durable.assert_not_called()
                    self.assertNotIn('choice', self.stored())
                else:
                    durable.assert_called_once()
                    self.assertEqual(self.stored().get('choice'), self.closed(sup))
                self.runner.system = False
                self.write_record(launch=sup.launch.id, status=1, pid=pid, ticks=pid * 7)
                self.runner.lock_held = False
                again = self.successor()
                self.assertEqual(again.reason, 'restarting' if kind == 'restart' else 'quit')

    def test_a_request_waiting_for_the_old_lock_already_keeps_the_world_closed(self):
        sup, pid, _ = self.session()
        self.end_game(sup, pid, 1)
        self.runner.lock_held = True
        replies = self.stop(sup)
        self.assertEqual((sup.stop.phase, replies, self.record()), ('prior', [], None))
        self.assertEqual(self.stored().get('choice'), self.closed(sup))
        self.runner.lock_held = False
        self.assertEqual(self.successor().reason, 'quit')

    def test_a_stop_joining_a_restart_in_prior_drops_the_start_and_keeps_closed(self):
        sup, pid, _ = self.session()
        self.end_game(sup, pid, 1)
        self.runner.lock_held = True
        restart = self.stop(sup, 'restart')
        self.assertEqual(sup.stop.phase, 'prior')
        stop = self.stop(sup)
        self.assertEqual(self.stored().get('choice'), self.closed(sup))
        self.runner.lock_held = False
        self.advance(desktop.STOP_LOCK_CHECK)
        sup.tick()
        self.assertEqual((restart[0]['ok'], restart[0]['restart'], stop[0]['ok']), (False, 'dropped', True))
        self.assertEqual((sup.reason, len(self.runner.prisms)), ('quit', 1))

    def test_a_shutdown_joining_in_prior_finishes_as_a_shutdown(self):
        sup, pid, _ = self.session()
        self.end_game(sup, pid, 1)
        self.runner.lock_held = True
        first = self.stop(sup)
        self.runner.system = True
        shutdown = self.stop(sup, 'shutdown')
        self.assertEqual((sup.stop.phase, sup.stop.kind, self.runner.black_up), ('prior', 'shutdown', True))
        self.runner.lock_held = False
        self.advance(desktop.STOP_LOCK_CHECK)
        sup.tick()
        self.assertEqual([reply[0]['kind'] for reply in (first, shutdown)], ['shutdown', 'shutdown'])
        self.assertEqual(self.block()['kind'], 'shutdown')

    def test_door_two_cancels_the_watch_of_an_ended_java_even_when_it_refuses_the_click(self):
        sup, pid, _ = self.session()
        with mock.patch.object(self.runner, 'watch_jvm', return_value=False):
            again = self.successor()
        self.assertIsNotNone(again.launch.watch_at)
        self.runner.processes.pop(pid)
        self.runner.lock_held = True
        self.assertFalse(again.on_jvm_start(self.jvm_request())[0])
        self.assertEqual(again.reason, 'killed')
        with mock.patch.object(self.runner, 'watch_jvm') as watch:
            self.advance(desktop.JVM_WATCH_AGAIN)
            again.tick()
        watch.assert_not_called()

    def test_an_overrun_waiting_only_for_the_wrapper_does_not_show_stuck(self):
        sup, pid, peer = self.session()
        replies = self.stop(sup)
        self.confirm(sup, peer)
        self.runner.lock_held = True
        self.end_game(sup, pid, 143)
        self.assertFalse(sup.live())
        self.advance(desktop.STOP_BUDGET)
        sup.tick()
        self.assertEqual((replies[0]['close'], sup.reason), ('overrun', 'quit'))

    def test_a_reported_exit_before_the_pidfd_does_not_open_a_new_stop(self):
        sup, pid, peer = self.session()
        self.runner.processes.pop(pid)
        sup.on_jvm_report(pid, 0)
        replies = self.stop(sup)
        self.assertEqual((sup.stop.phase, self.record(), peer.sent), ('prior', None, []))
        sup.tick()
        self.assertEqual((replies[0]['save'], replies[0]['close'], sup.reason), ('nothing', 'none', 'quit'))

    def test_a_save_never_records_sigterm_while_java_is_unwatched(self):
        sup, pid, _ = self.session()
        with mock.patch.object(self.runner, 'watch_jvm', return_value=False):
            again = self.successor()
        peer = FakePeer(pid)
        self.assertTrue(again.on_lifecycle_hello(peer, self.hello(again)))
        self.stop(again)
        self.confirm(again, peer)
        self.assertEqual((again.stop.phase, self.record()['sigterm'], self.runner.signals), ('close', False, []))
        self.advance(desktop.JVM_WATCH_AGAIN)
        again.tick()
        self.assertEqual((self.record()['sigterm'], self.runner.signals), (True, ['SIGTERM']))

    def test_an_expired_stop_of_a_java_that_is_gone_keeps_the_choice(self):
        sup, pid, _ = self.session()
        self.stop(sup)
        self.runner.processes.pop(pid)
        self.runner.lock_held = True
        self.advance(desktop.STOP_BUDGET)
        again = self.successor()
        replies = self.stop(again)
        again.tick()
        self.assertEqual((replies[0]['close'], self.record()['open'], self.stored().get('choice')),
                         ('overrun', True, self.closed(again)))
        self.assertNotIn('keeps running', replies[0]['message'])
        self.runner.lock_held = False
        again.on_jvm_report(pid, 1)
        again.tick()
        self.assertEqual((self.record()['open'], again.reason), (False, 'unsaved'))

    def test_a_replacement_resumes_an_ended_stop_before_sigterm_for_the_join(self):
        sup, pid, _ = self.session()
        self.stop(sup)
        self.runner.processes.pop(pid)
        self.runner.lock_held = True
        again = self.successor()
        replies = self.stop(again)
        self.assertTrue(self.record()['open'])
        self.assertFalse(self.record()['sigterm'])
        again.on_jvm_report(pid, 1)
        self.runner.lock_held = False
        again.tick()
        self.assertEqual((replies[0]['result'], self.record()['open'], again.reason), ('unsaved', False, 'unsaved'))
        self.assertEqual(again.status()['failures'], 0)

    def test_a_shutdown_rechecks_systemd_before_closing_after_a_save_refusal(self):
        for answer, seconds_left, evidence, calls in (
                (False, 50, None, 1), (None, 50, None, 1), (True, 50, None, 1),
                (False, desktop.SYSTEM_STATE_WAIT, None, 1),
                (False, desktop.SYSTEM_STATE_WAIT / 2, None, 0),
                (False, 50, 'signal', 0), (False, 50, 'labwc', 0)):
            with self.subTest(answer=answer, seconds_left=seconds_left, evidence=evidence):
                sup, pid, peer = self.session()
                self.runner.system = True
                replies = self.stop(sup, 'shutdown')
                self.advance(desktop.STOP_BUDGET - seconds_left)
                self.runner.system = answer
                if evidence == 'signal':
                    sup.session_over = 'SIGTERM'
                elif evidence == 'labwc':
                    sup.on_labwc_gone()
                with mock.patch.object(self.runner, 'system_stopping', wraps=self.runner.system_stopping) as system:
                    sup.on_lifecycle_message(peer, self.refused(1, 'error'))
                    sup.tick()
                self.assertEqual(system.call_count, calls)
                if answer is False and calls:
                    self.assertEqual((replies[0]['kind'], replies[0]['close'], sup.reason),
                                     ('stop', 'called_off', 'save_failed'))
                    self.assertEqual(self.runner.signals, [])
                    self.assertFalse(sup.blocked() or self.runner.black_up or self.runner.lid_up)
                    self.assertFalse(os.path.exists(self.paths.stop_block))
                else:
                    self.assertEqual((replies, self.runner.signals), ([], ['SIGTERM']))

    def test_a_called_off_plain_stop_preserves_an_earlier_shutdown_reminder(self):
        sup, pid, _ = self.session()
        sup.block_admission('shutdown')
        self.runner.system = None
        again = self.successor()
        self.assertEqual(again.block_kind, desktop.UNCONFIRMED)
        peer = FakePeer(pid)
        self.assertTrue(again.on_lifecycle_hello(peer, self.hello(again)))
        replies = self.stop(again)
        again.on_lifecycle_message(peer, self.refused(1, 'error'))
        again.tick()
        self.assertEqual(replies[0]['close'], 'called_off')
        self.assertEqual(again.block_kind, desktop.UNCONFIRMED)
        self.assertEqual(self.block()['kind'], 'shutdown')

    def test_door_two_reads_the_exit_record_for_an_unresolved_end(self):
        sup, pid, _ = self.session()
        launch = sup.launch.id
        self.runner.processes.pop(pid)
        sup.on_jvm_gone()
        self.advance(desktop.EXIT_REPORT_WAIT)
        sup.tick()
        self.assertEqual(sup.reason, 'killed')
        self.write_record(launch=launch, status=1, pid=pid, ticks=pid * 7)
        self.runner.lock_held = True
        self.assertTrue(sup.on_jvm_start(self.jvm_request())[0])
        self.assertEqual(sup.status()['failures'], 1)

    def test_an_old_unresolved_end_cannot_replace_an_adopted_game(self):
        sup, pid, _ = self.session()
        old = sup.launch.id
        self.runner.processes.pop(pid)
        sup.on_jvm_gone()
        self.advance(desktop.EXIT_REPORT_WAIT)
        sup.tick()
        self.assertEqual(self.stored()['unresolved']['launch'], old)
        self.runner.pressure = 0.0
        sup.pressure_clear_since = self.now[0] - desktop.PRESSURE_CLEAR_FOR
        sup.pressure_checked = self.now[0]
        with self.full_disk():
            self.assertTrue(sup.retry()[0])
            pid, _ = self.run_game(sup)
        launch = sup.launch.id
        self.assertEqual(self.stored()['unresolved']['launch'], old)

        again = self.successor()
        self.assertTrue(again.launch.adopted)
        again.tick()
        self.assertEqual((again.launch.id, again.status()['jvm_pid']), (launch, pid))
        peer = FakePeer(pid)
        self.assertTrue(again.on_lifecycle_hello(peer, self.hello(again)))
        self.stop(again)
        self.assertEqual(peer.sent[0]['op'], 'save_world')

    def test_a_restart_that_overruns_after_java_exits_does_not_start_again(self):
        sup, pid, peer = self.session()
        starts = len(self.runner.prisms)
        replies = self.stop(sup, 'restart')
        self.confirm(sup, peer)
        self.runner.lock_held = True
        self.end_game(sup, pid, 143)
        self.assertFalse(sup.live())
        self.advance(desktop.STOP_BUDGET)
        sup.tick()
        self.assertEqual(replies[0]['close'], 'overrun')
        self.assertNotIn('restart', replies[0])
        self.runner.lock_held = False
        self.advance(desktop.LOST_HANDOFF_WAIT)
        sup.tick()
        self.assertEqual((len(self.runner.prisms), sup.chosen(), sup.reason), (starts, desktop.CLOSED, 'quit'))

    def test_logout_deadlines_survive_prisms_grace_and_the_other_session_timers(self):
        histories = ('hub grace', 'setup grace', 'crash deadline', 'lock wait', 'lost wrapper', 'late exit', 'save')
        for history, reply_windows in itertools.product(histories, (False, True)):
            with self.subTest(history=history, reply_windows=reply_windows):
                world = pathlib.Path(self.paths.worlds, self.lock['world'])
                if history == 'setup grace':
                    shutil.rmtree(world, ignore_errors=True)
                elif not world.exists():
                    base.make_world(self.paths, self.lock)
                sup, pid, peer = self.session(game=history in ('crash deadline', 'lock wait', 'late exit', 'save'))
                if history.endswith('grace'):
                    sup.on_prism_exit(0)
                    self.advance(desktop.PRISM_GRACE - 1)
                elif history == 'crash deadline':
                    self.end_game(sup, pid, 1)
                    self.assertIsNotNone(sup.retry_at)
                elif history == 'lock wait':
                    self.end_game(sup, pid, 0)
                    self.runner.lock_held = True
                    sup.retry()
                    self.assertIsNotNone(sup.lock_at)
                elif history == 'lost wrapper':
                    self.assertTrue(sup.on_jvm_start(self.jvm_request())[0])
                    self.runner.lock_held = True
                    sup = self.successor()
                    self.advance(desktop.LOST_HANDOFF_WAIT - 1)
                    self.write_record(launch=sup.launch.id, reason='Java could not start')
                elif history == 'late exit':
                    self.runner.processes.pop(pid)
                    sup.on_jvm_gone()
                    self.advance(desktop.EXIT_REPORT_WAIT)
                    sup.tick()
                    self.assertEqual(sup.reason, 'killed')
                    self.write_record(launch=sup.launch.id, pid=pid, ticks=pid * 7, status=1)
                    self.advance(desktop.UNRESOLVED_CHECK - 1)

                def windows(request):
                    if reply_windows:
                        sup.on_helper_status(dict(event='windows', count=0, names=[], request=request))
                    return True

                sup.on_helper_status(dict(event='windows', count=0, names=[]))
                self.runner.request_windows = windows
                self.runner.ack_helper = False
                started = sup.clock()
                replies = self.stop(sup, 'logout')
                if history == 'save':
                    self.close_game(sup, pid, peer)
                self.runner.lock_held = False
                while not replies and sup.clock() < started + desktop.STOP_BUDGET:
                    self.advance(0.5)
                    sup.tick()
                    self.assertGreater(sup.deadline(), 0)
                self.assertEqual(replies[0]['logout'], 'stayed' if reply_windows else 'apps_unknown')
                self.assertLessEqual(sup.clock() - started, desktop.STOP_BUDGET)
                self.assertIsNone(sup.stop)

    def test_handoff_report_cannot_undo_a_save_that_was_refused_or_still_owed(self):
        for adopted, answered in itertools.product((False, True), repeat=2):
            with self.subTest(adopted=adopted, answered=answered):
                sup, pid, peer = self.session()
                if adopted:
                    sup = self.successor()
                    peer = FakePeer(pid)
                    self.assertTrue(sup.on_lifecycle_hello(peer, self.hello(sup)))
                self.runner.system = True
                replies = self.stop(sup, 'shutdown')
                if answered:
                    sup.on_lifecycle_message(peer, self.refused(1, 'error'))
                sup.on_jvm_failed(sup.launch.id, desktop.End(143, 'hand-off reply lost', (15,)))
                self.runner.processes.pop(pid)
                sup.on_jvm_gone()
                sup.tick()
                self.assertFalse(replies[0]['ok'])
                self.assertEqual(sup.persisted.reason, 'unsaved')
                if answered:
                    self.assertEqual(replies[0]['save'], 'error')

    def test_a_java_its_wrapper_ended_in_the_hand_off_had_no_home_open_unless_it_was_seen(self):
        for seen, expected in ((None, ('confirmed', None)), ('reported', ('confirmed', None)),
                               ('hello', ('unsaved', 'unsaved')), ('hello, gone', ('unsaved', 'unsaved')),
                               ('ready', ('unsaved', 'unsaved'))):
            with self.subTest(seen=seen):
                sup, _, _ = self.session(game=False)
                ok, answer = sup.on_jvm_start(self.jvm_request())
                self.assertTrue(ok)
                if seen is not None:
                    pid = 4321
                    self.runner.processes[pid] = (4320, 4321, '')
                    self.assertTrue(sup.on_jvm_started(4320, pid, answer['launch'])[0])
                    if seen.startswith('hello'):
                        peer = FakePeer(pid)
                        self.assertTrue(sup.on_lifecycle_hello(peer, self.hello(sup)))
                        if seen == 'hello, gone':
                            sup.on_lifecycle_gone(peer)
                    elif seen == 'ready':
                        self.ready(sup)
                self.runner.system = True
                replies = self.stop(sup, 'shutdown')
                sup.on_jvm_failed(answer['launch'], desktop.End(143, 'hand-off reply lost', (15,)))
                if seen is not None:
                    self.runner.processes.pop(pid)
                    sup.on_jvm_gone()
                sup.tick()
                self.assertEqual((replies[0]['result'], sup.persisted.reason), expected)

    def test_pidfd_requires_a_positive_tick_match_after_open(self):
        runner = desktop.Runner(self.paths, mock.Mock())
        with (mock.patch.object(desktop.os, 'pidfd_open', return_value=123) as opened,
              mock.patch.object(desktop.os, 'close') as closed,
              mock.patch.object(desktop.signal, 'pidfd_send_signal') as send):
            def unreadable(pid):
                opened.assert_called_once_with(pid)
                raise PermissionError()
            with mock.patch.object(desktop, 'process_ticks', side_effect=unreadable):
                self.assertFalse(runner.watch_jvm(456, 789))
            closed.assert_called_once_with(123)
            self.assertFalse(runner.signal_jvm())
            send.assert_not_called()
            with mock.patch.object(desktop, 'process_ticks', return_value=789):
                self.assertTrue(runner.watch_jvm(456, 789))
            self.assertTrue(runner.signal_jvm())
            send.assert_called_once_with(123, desktop.signal.SIGTERM)

    def test_retry_over_signalled_java_leaves_an_independent_latch(self):
        sup, pid, peer = self.session()
        sup.latch('world_damaged', 'invalid saved world')
        self.stop(sup)
        self.confirm(sup, peer)
        self.advance(desktop.STOP_BUDGET)
        sup.tick()
        self.assertEqual(sup.reason, 'stuck')
        self.assertTrue(sup.retry()[0])
        self.assertEqual(sup.state, 'STARTING')
        self.end_game(sup, pid, 143)
        self.assertEqual((sup.reason, self.stored()['reason']), ('world_damaged', 'world_damaged'))

    def test_a_full_disk_still_shows_why_a_start_failed(self):
        sup = self.supervisor()
        with self.full_disk(), mock.patch.object(desktop, 'verify_inputs', return_value=['damaged input']):
            sup.start()
            self.assertEqual(self.shows(sup), ('RECOVERY', 'inputs'))
            self.assertIn('damaged input', sup.view)
            self.assertIn('could not be recorded', sup.retry()[1])
            self.assertEqual(sup.reason, 'inputs')

    def test_a_clear_no_restores_the_latch_before_retry_can_refuse_for_pressure(self):
        sup, pid, _ = self.session()
        self.end_game(sup, pid, 137)
        self.runner.system = None
        self.stop(sup, 'shutdown')
        self.assertEqual(sup.state, 'STOPPING')
        self.runner.system = False
        self.runner.pressure = None
        self.assertFalse(sup.retry()[0])
        self.assertEqual(self.shows(sup), ('RECOVERY', 'killed'))
        self.assertTrue(sup.home_wanted())
        self.assertIsNotNone(sup.view)

    def test_prism_rechecks_a_shutdown_block_at_its_own_door(self):
        sup, pid, peer = self.session()
        self.runner.system = None
        self.stop(sup, 'shutdown')
        self.close_game(sup, pid, peer)
        self.assertFalse(sup.on_jvm_start(self.jvm_request())[0])
        self.runner.system = False
        self.assertTrue(sup.on_jvm_start(self.jvm_request())[0])
        self.assertEqual(len(self.runner.prisms), 1)

    def test_a_shutdown_record_outlasts_a_missing_or_logout_block_and_a_failed_logout(self):
        for previous in (None, 'logout'):
            with self.subTest(previous=previous):
                sup, pid, _ = self.session()
                self.runner.system = None
                if previous:
                    self.stop(sup, previous)
                with mock.patch.object(sup, 'block_admission'):  # replacement before the block write
                    self.stop(sup, 'shutdown')
                first = self.successor()
                self.assertEqual(first.block_kind, desktop.UNCONFIRMED)
                self.assertFalse(first.retry()[0])
                peer = FakePeer(pid)
                self.assertTrue(first.on_lifecycle_hello(peer, self.hello(first)))
                first.tick()
                self.close_game(first, pid, peer)
                self.assertEqual(first.reason, 'quit')
                again = self.successor()
                self.assertIn('cannot tell whether', again.retry()[1])
                again.on_helper_status(dict(event='windows', count=0, names=[]))
                self.runner.request_windows = lambda request: False
                self.assertFalse(self.stop(again, 'logout')[0]['ok'])
                for current in (again, self.successor()):
                    self.assertIn('cannot tell whether', current.retry()[1])
                self.assertEqual(len(self.runner.prisms), 1)

    def test_shutdown_answers_inside_one_budget_including_systemds_silence(self):
        sup, _, _ = self.session()
        def silent(timeout=desktop.SYSTEM_STATE_WAIT):
            self.advance(timeout)
            return None
        self.runner.system_stopping = silent
        started, wall = sup.clock(), sup.wall()
        replies = []
        sup.request_stop('shutdown', lambda reply: replies.append((sup.clock() - started, reply)))
        self.assertEqual(self.record()['started'], wall)
        self.advance(started + desktop.STOP_BUDGET - sup.clock())
        sup.tick()
        self.assertEqual(replies[0][0], desktop.STOP_BUDGET)
        self.assertEqual(replies[0][1]['close'], 'overrun')

    def test_a_second_guard_question_fits_the_first_callers_remaining_time(self):
        sup, _, _ = self.session()

        def silent(timeout=desktop.SYSTEM_STATE_WAIT):
            self.advance(timeout)
            return None

        self.runner.system_stopping = silent
        started = sup.clock()
        answered = []
        done = lambda reply: answered.append((sup.clock() - started, reply['close']))
        sup.request_stop('shutdown', done)
        self.advance(started + desktop.STOP_BUDGET - 0.5 - sup.clock())
        sup.request_stop('shutdown', done)
        sup.tick()
        self.assertEqual(answered, [(desktop.STOP_BUDGET, 'overrun')] * 2)

    def test_joined_callers_get_their_own_exit_status(self):
        for shutdown in (True, False):
            with self.subTest(shutdown=shutdown):
                sup, pid, peer = self.session()
                self.runner.system = shutdown
                logout = self.stop(sup, 'logout')
                restart = self.stop(sup, 'restart')
                plain = self.stop(sup)
                if shutdown:
                    self.stop(sup, 'shutdown')
                self.close_game(sup, pid, peer)
                self.advance(desktop.STOP_BUDGET)
                sup.tick()
                self.assertEqual([r[0]['ok'] for r in (logout, restart, plain)], [shutdown, False, True])

    def test_restart_after_cancelled_setup_starts_prism_again(self):
        shutil.rmtree(os.path.join(self.paths.worlds, self.lock['world']))
        sup, _, _ = self.session(game=False)
        sup.on_prism_exit(0)
        self.advance(desktop.PRISM_GRACE)
        sup.tick()
        self.stop(sup)
        self.assertEqual(sup.reason, 'setup_cancelled')
        reply, = self.stop(sup, 'restart')
        self.assertEqual((reply['restart'], len(self.runner.prisms), sup.chosen()), ('started', 2, None))

    def test_restart_that_waits_for_the_wrapper_reports_starting(self):
        sup, pid, _ = self.session()
        self.end_game(sup, pid, 0)
        with mock.patch.object(self.runner, 'jvm_lock_state', side_effect=['free', 'held']):
            reply, = self.stop(sup, 'restart')
        self.assertEqual((reply['restart'], reply['ok']), ('starting', True))
        self.advance(desktop.STOP_LOCK_CHECK)
        sup.tick()
        self.assertEqual(len(self.runner.prisms), 2)

    def test_failed_last_stop_writes_are_reported_and_replayable(self):
        for phase in ('ended', 'overrun', 'called_off'):
            with self.subTest(phase=phase):
                sup, pid, peer = self.session()
                replies = self.stop(sup)
                if phase != 'called_off':
                    self.confirm(sup, peer)
                with self.full_disk():
                    if phase == 'ended':
                        self.write_record(launch=sup.launch.id, pid=pid, ticks=pid * 7, status=143)
                        self.end_game(sup, pid, 143)
                    elif phase == 'overrun':
                        self.advance(desktop.STOP_BUDGET)
                        sup.tick()
                    else:
                        sup.on_lifecycle_message(peer, self.refused(1, 'error'))
                        sup.tick()
                self.assertFalse(replies[0]['recorded'])
                self.assertIn('could not be recorded', replies[0]['message'])
                self.assertTrue(self.record()['open'])
                self.assertEqual(self.runtime()['jvm_pid'], pid)
                again = self.successor()
                if phase == 'overrun':
                    self.end_game(again, pid, 143)
                self.assertFalse(self.record()['open'])
                self.assertEqual(self.record()['save'], None if phase == 'called_off' else 'saved')

    def test_prism_settles_the_previous_exit_before_admission(self):
        for status, accept in ((1, True), (137, False), (None, False)):
            for notified in (False, True):
                with self.subTest(status=status, notified=notified):
                    sup, pid, _ = self.session()
                    old = sup.launch.id
                    self.runner.processes.pop(pid)
                    if notified:
                        sup.on_jvm_gone()
                    if status is not None:
                        self.write_record(launch=old, pid=pid, ticks=pid * 7, status=status)
                    self.runner.lock_held = True
                    ok, _ = sup.on_jvm_start(self.jvm_request())
                    self.assertEqual((ok, sup.persisted.accounted), (accept, old))
                    self.assertEqual(sup.persisted.consecutive, int(status == 1))
                    if not accept:
                        self.assertEqual((sup.reason, sup.launch.id), ('killed', old))

    def test_old_pidfd_event_after_prism_admission_belongs_only_to_the_old_launch(self):
        sup, pid, _ = self.session()
        self.runner.processes.pop(pid)
        self.write_record(launch=sup.launch.id, pid=pid, ticks=pid * 7, status=0)
        allowed, answer = sup.on_jvm_start(self.jvm_request())
        self.assertTrue(allowed)
        loop = mock.Mock(supervisor=sup)
        old, new = 123, 124
        loop.runner.jvm_fd = old
        # The selector delivers the old exit after door 2 replied and before the new wrapper reports Java.
        desktop.Loop.on_jvm(loop, mock.Mock(fd=old), None)
        self.assertIsNone(sup.launch.jvm_ended)
        self.runner.processes[5001] = (5000, 5001 * 7, '')
        self.assertTrue(sup.on_jvm_started(5000, 5001, answer['launch'])[0])
        # If the new watch was installed first, the old registration has already been closed.
        loop.runner.jvm_fd = new
        loop.forget_fd.reset_mock()
        desktop.Loop.on_jvm(loop, mock.Mock(fd=old), None)
        loop.forget_fd.assert_not_called()
        self.advance(desktop.EXIT_REPORT_WAIT)
        sup.tick()
        self.assertEqual((sup.launch.jvm_pid, sup.launch.jvm_ended), (5001, None))

    def test_requests_join_a_replacements_saved_close_while_it_waits_for_the_wrapper(self):
        for kind in ('stop', 'restart', 'logout', 'shutdown'):
            with self.subTest(kind=kind):
                sup, pid, peer = self.session()
                self.stop(sup)
                self.confirm(sup, peer)
                saved = self.record()
                self.runner.processes.pop(pid)
                self.runner.lock_held = True
                again = self.successor()
                self.runner.system = kind == 'shutdown'
                replies = self.stop(again, kind)
                for key in ('launch', 'sigterm', 'save', 'why'):
                    self.assertEqual(self.record()[key], saved[key])
                again.on_jvm_report(pid, 143)
                self.runner.lock_held = False
                again.tick()
                reply, = replies
                self.assertEqual((reply['ok'], reply['save'], reply['close']),
                                 (kind in ('stop', 'shutdown'), 'saved', 'exited'))
                self.assertFalse(again.persisted.latched)
                self.assertEqual((len(self.runner.signals), len(self.runner.prisms)), (1, 1))

    def test_empty_request_after_a_crash_uses_the_remaining_budget_and_its_own_choice(self):
        for kind in ('stop', 'restart', 'logout', 'shutdown'):
            with self.subTest(kind=kind):
                sup, pid, _ = self.session()
                self.runner.system = kind == 'shutdown'
                self.runner.processes.pop(pid)
                self.runner.lock_held = True
                sup.on_jvm_gone()
                began = sup.clock()
                replies = self.stop(sup, kind)
                self.assertIsNone(self.record())
                sup.on_jvm_report(pid, 1)
                sup.tick()
                self.assertEqual((replies, sup.persisted.consecutive), ([], 1))
                self.advance(desktop.BACKOFF + 1)
                sup.tick()
                self.assertEqual((replies, len(self.runner.prisms)), ([], 1))
                self.runner.lock_held = False
                self.advance(desktop.STOP_LOCK_CHECK)
                sup.tick()
                if kind == 'logout':
                    self.advance(began + desktop.STOP_BUDGET - sup.clock())
                    sup.tick()
                reply, = replies
                self.assertEqual((reply['save'], reply['close']), ('nothing', 'none'))
                self.assertEqual(len(self.runner.prisms), 2 if kind == 'restart' else 1)
                self.assertEqual(sup.chosen(), None if kind == 'restart' else 'closed')
                self.assertTrue(reply['seconds'] <= desktop.STOP_BUDGET)

    def test_late_failed_handoff_after_called_off_stop_keeps_the_owners_close(self):
        sup, _, _ = self.session(game=False)
        _, reply = sup.on_jvm_start(self.jvm_request())
        self.stop(sup)
        pid = 4001
        self.runner.processes[pid] = (4000, pid * 7, '')
        self.assertTrue(sup.on_jvm_started(4000, pid, reply['launch'])[0])
        again = self.successor()
        self.assertEqual(self.record()['close'], 'called_off')
        self.runner.processes.pop(pid)
        self.runner.lock_held = True
        again.on_jvm_gone()
        self.advance(desktop.EXIT_REPORT_WAIT)
        again.tick()
        replies = self.stop(again)
        self.assertEqual(self.record()['launch'], reply['launch'])
        again.on_jvm_failed(reply['launch'], desktop.End(143, 'hand-off reply lost', (15,)))
        self.runner.lock_held = False
        self.advance(desktop.STOP_LOCK_CHECK)
        again.tick()
        self.assertEqual((replies[0]['ok'], again.reason, len(self.runner.prisms)), (True, 'quit', 1))

    def test_prism_click_consumes_the_old_window_before_the_new_game_ends(self):
        for setup, status in itertools.product((False, True), (0, 1)):
            with self.subTest(setup=setup, status=status):
                if setup:
                    shutil.rmtree(os.path.join(self.paths.worlds, self.lock['world']), ignore_errors=True)
                sup, _, _ = self.session(game=False)
                sup.on_prism_exit(0)
                self.advance(desktop.PRISM_GRACE)
                sup.tick()
                self.assertEqual(sup.reason, 'setup_cancelled' if setup else 'auth')
                pid, _ = self.run_game(sup)
                self.assertIsNone(self.stored()['disposition'])
                if setup:
                    base.make_world(self.paths, self.lock)
                self.ready(sup)
                self.end_game(sup, pid, status)
                self.assertEqual(self.successor().reason, 'quit' if status == 0 else 'restarting')

    def test_called_off_unseen_stop_after_quit_keeps_quit_on_replacement(self):
        sup, pid, _ = self.session()
        self.end_game(sup, pid, 0)
        self.runner.lock_held = True
        replies = self.stop(sup)
        self.assertEqual(replies, [])
        self.advance(desktop.LOST_HANDOFF_WAIT)
        sup.tick()
        self.assertEqual(replies[0]['close'], 'called_off')
        self.runner.lock_held = False
        self.assertEqual((self.successor().reason, len(self.runner.prisms)), ('quit', 1))

    def test_third_failed_start_during_a_stop_latches_across_replacement(self):
        sup, pid, _ = self.session()
        for failure in (1, 2):
            self.end_game(sup, pid, 1)
            self.advance(sup.retry_at - sup.clock())
            sup.tick()
            if failure == 1:
                pid, _ = self.run_game(sup)
        allowed, answer = sup.on_jvm_start(self.jvm_request())
        self.assertTrue(allowed)
        # No possible unsaved world on this last hand-off. Its crash count alone must hold the next launch.
        shutil.rmtree(os.path.join(self.paths.worlds, self.lock['world']))
        self.stop(sup)
        sup.on_jvm_failed(answer['launch'], desktop.End(143, 'hand-off failed', (15,)))
        sup.tick()
        self.assertEqual((sup.reason, self.stored()['consecutive']), ('crashes', 3))
        self.assertEqual((self.successor().reason, len(self.runner.prisms)), ('crashes', 3))

    def test_a_replacement_caps_the_backoff_when_the_wall_clock_moves_back(self):
        sup, pid, _ = self.session()
        self.end_game(sup, pid, 1)
        self.wall[0] -= 3600
        again = self.successor()
        self.assertEqual(again.retry_at, again.clock() + desktop.MAX_BACKOFF)
        self.advance(desktop.MAX_BACKOFF)
        again.tick()
        self.assertEqual(len(self.runner.prisms), 2)

    def test_lifting_a_shutdown_block_with_no_choice_starts_only_once(self):
        self.session(game=False)
        self.runner.system = True
        sup = self.successor()
        self.assertEqual((sup.state, sup.chosen()), ('STOPPING', None))
        self.runner.system = False
        count = len(self.runner.prisms)
        self.assertTrue(sup.retry()[0])
        self.assertEqual(len(self.runner.prisms), count + 1)

    def test_refused_prism_click_still_settles_a_disproved_shutdown(self):
        self.session(game=False)
        self.runner.system = True
        sup = self.successor()
        self.assertEqual((sup.state, sup.chosen()), ('STOPPING', None))
        self.runner.system = False
        self.runner.lock_held = True
        self.assertFalse(sup.on_jvm_start(self.jvm_request(instance='another'))[0])
        self.assertEqual(self.shows(sup), ('RECOVERY', 'locked'))
        self.assertTrue(sup.home_wanted())

    def test_restart_keeps_the_exit_identity_when_the_final_write_fails(self):
        sup, pid, peer = self.session()
        replies = self.stop(sup, 'restart')
        self.confirm(sup, peer)
        self.write_record(launch=sup.launch.id, pid=pid, ticks=pid * 7, status=143)
        with self.full_disk():
            self.end_game(sup, pid, 143)
        self.assertFalse(replies[0]['recorded'])
        self.assertEqual((self.record()['open'], self.runtime()['jvm_pid']), (True, pid))
        self.assertEqual((self.successor().reason, self.record()['save'], self.record()['open']),
                         ('quit', 'saved', False))

    # -- the records

    def test_every_record_of_one_login_names_it(self):
        sup, _, _ = self.session(game=False)
        self.assertEqual(sup.login, {'instance': sup.instance, 'labwc': None})  # a labwc nobody could look at
        self.runner.processes[77] = self.LABWC
        sup = self.successor()
        login = {'instance': sup.instance, 'labwc': [77, 770]}
        self.assertEqual(sup.login, login)
        pid, _ = self.run_game(sup)
        self.assertEqual(self.runtime()['login'], login)
        # An open stop and its block, and his choice.
        sup.on_helper_status({'event': 'windows', 'count': 0, 'names': []})
        replies = self.stop(sup, 'logout')
        stored = self.stored()
        self.assertEqual((stored['stop']['login'], stored['choice']), (login, self.closed(sup)))
        block = self.block()
        self.assertEqual((block.pop('since'), block), (self.wall[0], dict(login, kind='logout')))
        self.advance(desktop.STOP_BUDGET)
        sup.tick()
        self.assertEqual(replies[0]['result'], 'called_off')
        # It keeps its name when that labwc has ended, also for an adopted game.
        self.runner.processes.pop(77)
        sup.on_labwc_gone()
        self.assertEqual(sup.login, login)
        self.runner.processes[77] = self.LABWC
        sup = self.successor()
        self.assertEqual((sup.launch.adopted, sup.launch.login), (True, login))
        # A restart after a crash, an end nobody explained, and a window.
        self.end_game(sup, pid, 1)
        self.assertEqual((self.stored()['disposition']['login'], self.shows(sup)), (login, ('STARTING', 'restarting')))
        self.advance(desktop.BACKOFF)
        sup.tick()
        self.assertEqual((self.stored()['disposition'], self.runtime()['login']), (None, login))
        sup.on_prism_exit(7)
        self.assertEqual((self.stored()['disposition']['login'], self.shows(sup)),
                         (login, ('RECOVERY', 'prism_failed')))
        self.assertTrue(sup.retry()[0])
        pid, _ = self.run_game(sup)
        self.runner.processes.pop(pid)
        sup.on_jvm_gone()
        self.advance(desktop.EXIT_REPORT_WAIT)
        sup.tick()
        self.assertEqual(self.stored()['unresolved']['login'], login)

    def test_a_login_is_compared_whole(self):
        other, unseen = (1, 771, ''), None
        for before, after, same in ((self.LABWC, self.LABWC, True), (self.LABWC, other, False),
                                    (self.LABWC, unseen, False), (unseen, self.LABWC, False),
                                    (unseen, unseen, True)):  # known limit 9
            with self.subTest(before=before, after=after):
                # His quit, a window that waits for him, and the restart after a crash.
                for status, kept in ((0, ('RECOVERY', 'quit')), (1, ('STARTING', 'restarting')),
                                     (None, ('AUTH_REQUIRED', 'auth'))):
                    self.session(game=False)
                    sup = self.successor(before)
                    if status is None:
                        sup.prism_gave_up()
                    else:
                        pid, _ = self.run_game(sup)
                        self.end_game(sup, pid, status)
                    self.assertEqual(self.shows(sup), kept)
                    prisms = len(self.runner.prisms)
                    again = self.successor(after)
                    self.assertEqual(self.shows(again), kept if same else ('STARTING', None))
                    self.assertEqual(len(self.runner.prisms), prisms + (not same))
                    # The crash is counted once, whoever it belonged to.
                    self.assertEqual(self.stored()['consecutive'], 1 if status == 1 else 0)
                # A block: one that has another name is never read, whatever systemd says or does not say.
                self.session(game=False)
                sup = self.successor(before)
                self.runner.system = None
                self.stop(sup, 'shutdown')
                again = self.successor(after)
                self.assertEqual((again.block_kind, self.shows(again)),
                                 (desktop.UNCONFIRMED, ('RECOVERY', 'quit')) if same else (None, ('STARTING', None)))

    def test_a_record_without_a_login_or_with_an_unknown_choice_is_no_word_of_his(self):
        def left(**changes):
            sup, _, _ = self.session(game=False)
            sup.save()
            stored = dict(self.stored(), **{key: value(sup) for key, value in changes.items()})
            pathlib.Path(self.paths.state_file).write_text(json.dumps(stored))
            return self.successor()

        self.assertEqual(self.shows(left(choice=self.closed)), ('RECOVERY', 'quit'))
        for choice in (lambda sup: dict(self.closed(sup), what='waits'),  # a later version's
                       lambda sup: dict(self.closed(sup), what=['closed']), lambda sup: {'what': 'closed'},
                       lambda sup: {'login': sup.login}, lambda sup: dict(self.closed(sup), login=sup.instance),
                       lambda sup: [self.closed(sup)], lambda sup: 'closed'):
            self.assertEqual(self.shows(left(choice=choice)), ('STARTING', None))
        window = dict(launch='a', state='RECOVERY', reason='prism_failed', detail='', retry_after=None)
        self.assertEqual(self.shows(left(disposition=lambda sup: dict(window, login=sup.login))),
                         ('RECOVERY', 'prism_failed'))
        # R29's, with the instance alone: never given the reader's name.
        self.assertEqual(self.shows(left(disposition=lambda sup: dict(window, instance=sup.instance))),
                         ('STARTING', None))
        self.assertEqual(self.shows(left(disposition=lambda sup: dict(
            window, instance=sup.instance, state='STARTING', reason='restarting', retry_after=self.wall[0] + 5))),
            ('STARTING', None))
        # A launch without one is accounted for, and decides nothing here.
        for status, counted in ((0, 0), (1, 1)):
            sup, pid, _ = self.session()
            runtime = self.runtime()
            del runtime['login']
            pathlib.Path(self.paths.runtime_file).write_text(json.dumps(runtime))
            self.write_record(launch=sup.launch.id, pid=pid, ticks=pid * 7, status=status, sent=[])
            self.runner.processes.pop(pid)
            again = self.successor()
            stored = self.stored()
            self.assertEqual((self.shows(again), stored['accounted'], stored['consecutive'], stored.get('choice')),
                             (('STARTING', None), sup.launch.id, counted, None))

    def test_release_29_reads_these_files_and_they_come_back(self):
        def through_r29():
            stored = self.stored()
            self.assertEqual(stored['schema'], 1)
            self.assertLessEqual(set(stored), {*R28_KEYS, *R29_OPTIONAL, 'choice'})
            state = r29_load(stored)
            mine = desktop.Persisted.load(self.paths.state_file)
            self.assertEqual(state, {key: getattr(mine, key) for key in (*R28_KEYS[1:], *R29_OPTIONAL)})
            pathlib.Path(self.paths.state_file).write_text(json.dumps(r29_save(state)))
            return state

        # R29 reads past his choice and drops it when it saves. Back here that login's quit is gone, nothing else.
        sup, pid, peer = self.session()
        self.end_game(sup, pid, 0)
        state = through_r29()
        self.assertEqual((state['latched'], state['disposition'], state['accounted']), (False, None, sup.launch.id))
        self.assertEqual(self.shows(self.successor()), ('STARTING', None))
        # A window and a deadline carry the instance R29 asks for, and come back with their login.
        for status, kept in ((7, ('RECOVERY', 'prism_failed')), (None, ('STARTING', 'restarting'))):
            sup, pid, peer = self.session(game=status is None)
            if status is None:
                self.end_game(sup, pid, 1)
            else:
                sup.on_prism_exit(status)
            state = through_r29()
            self.assertEqual((state['disposition']['instance'], state['disposition']['state']), (sup.instance, kept[0]))
            self.assertEqual(self.shows(self.successor()), kept)
        # An open stop with its save: R29 finds the launch, the instance and the save it knows, and here it closes
        # as confirmed. His world is not held closed any more, because R29 dropped his choice.
        sup, pid, peer = self.session()
        self.stop(sup)
        self.confirm(sup, peer)
        state = through_r29()
        self.assertEqual({key: state['stop'][key] for key in ('open', 'launch', 'instance', 'kind', 'save', 'sigterm')},
                         dict(open=True, launch=sup.launch.id, instance=sup.instance, kind='stop', save='saved',
                              sigterm=True))
        self.runner.processes.pop(pid)
        again = self.successor()
        self.assertEqual((self.record()['open'], self.record()['save'], self.stored()['latched'], self.shows(again)),
                         (False, 'saved', False, ('STARTING', None)))
        # A latch is the same latch on both sides.
        sup, pid, peer = self.session()
        self.end_game(sup, pid, 137)
        self.assertEqual((through_r29()['reason'], self.shows(self.successor())), ('killed', ('RECOVERY', 'killed')))

    # -- the order of the writes

    def test_a_stop_and_his_choice_are_one_durable_write_before_anything_else(self):
        for kind in ('stop', 'restart', 'logout', 'shutdown'):
            with self.subTest(kind):
                sup, pid, peer = self.session()
                self.runner.system = None
                writes = self.written(lambda: (len(peer.sent), list(self.runner.signals)))
                self.stop(sup, kind)
                name, state, durable, seen = writes[0]
                self.assertEqual((name, durable, seen), ('desktop.json', True, (0, [])))
                self.assertEqual((state['stop']['open'], state['stop']['login'], state['choice']),
                                 (True, sup.login, self.closed(sup)))
                self.assertEqual([entry[0] for entry in writes[1:]],
                                 ['desktop-stopping.json'] if kind in ('logout', 'shutdown') else [])
                if kind == 'shutdown':
                    continue
                # Called off: the record closes and the choice goes, in one write as well.
                del writes[:]
                sup.on_lifecycle_message(peer, self.refused(1, 'error'))
                sup.tick()
                (name, state, durable, _), = writes
                self.assertEqual((name, durable, state['stop']['close'], 'choice' in state),
                                 ('desktop.json', True, 'called_off', False))

    def test_with_nothing_running_his_choice_is_durable_before_the_block_and_the_answer(self):
        for kind in ('stop', 'logout', 'shutdown'):
            with self.subTest(kind):
                sup, pid, _ = self.session()
                self.runner.system = None
                self.end_game(sup, pid, 1)
                self.assertIsNotNone(sup.retry_at)
                replies = []
                writes = self.written(lambda: len(replies))
                sup.request_stop(kind, replies.append)
                name, state, durable, answered = writes[0]
                self.assertEqual((name, durable, answered, state['choice'], 'stop' in state),
                                 ('desktop.json', True, 0, self.closed(sup), False))
                self.assertEqual([entry[0] for entry in writes[1:]],
                                 ['desktop-stopping.json'] if kind != 'stop' else [])
                # The restart that was due is off, also for a replacement.
                self.assertIsNone(sup.retry_at)
                if kind == 'stop':
                    self.assertEqual((len(replies), self.shows(sup)), (1, ('RECOVERY', 'quit')))
                    self.assertEqual(self.shows(self.successor()), ('RECOVERY', 'quit'))

    def test_a_late_word_on_an_older_launch_changes_nothing_he_asked_for_since(self):
        for mode in ('hub', 'setup'):
            for status, counted in ((0, 0), (1, 1)):
                with self.subTest(mode=mode, status=status):
                    sup, pid, _ = self.session()
                    sup.launch.mode = mode
                    self.runner.processes.pop(pid)
                    sup.on_jvm_gone()
                    self.advance(desktop.EXIT_REPORT_WAIT)
                    sup.tick()
                    self.assertEqual(self.shows(sup), ('RECOVERY', 'killed'))
                    self.stop(sup)
                    self.assertEqual(self.shows(sup), ('RECOVERY', 'killed'))  # a stop never clears a latch
                    self.write_record(launch=sup.launch.id, pid=pid, ticks=pid * 7, status=status, sent=[])
                    self.advance(desktop.UNRESOLVED_CHECK)
                    sup.tick()
                    stored = self.stored()
                    self.assertEqual((self.shows(sup), stored['latched'], stored['disposition'], stored['consecutive']),
                                     (('RECOVERY', 'quit'), False, None, counted))
                    self.assertEqual((stored['choice'], len(self.runner.prisms)), (self.closed(sup), 1))

    def test_a_window_that_waits_for_him_outlasts_a_stop_with_nothing_running(self):
        sup, _, _ = self.session(game=False)
        sup.prism_gave_up()
        self.assertEqual(self.stop(sup)[0]['message'], 'Nothing to stop: Minecraft is not running.')
        self.assertEqual((self.shows(sup), self.stored()['choice']), (('AUTH_REQUIRED', 'auth'), self.closed(sup)))
        self.assertEqual(self.shows(self.successor()), ('AUTH_REQUIRED', 'auth'))

    def test_a_start_he_asks_for_ends_his_choice_before_anything_is_launched(self):
        def quit_session():
            sup, pid, _ = self.session()
            self.end_game(sup, pid, 0)
            self.assertEqual((self.shows(sup), self.stored()['choice']), (('RECOVERY', 'quit'), self.closed(sup)))
            return sup

        for ask in ('retry', 'restart'):
            sup = quit_session()
            writes = self.written(lambda: len(self.runner.prisms))
            self.assertTrue(sup.retry()[0] if ask == 'retry' else self.stop(sup, ask)[0]['ok'])
            name, state, _, prisms = writes[0]
            self.assertEqual((name, 'choice' in state, state['disposition'], prisms, len(self.runner.prisms)),
                             ('desktop.json', False, None, 1, 2))
        # His click in Prism: the launch is on the disk as accepted first, then his choice goes (section 7).
        sup = quit_session()
        writes = self.written()
        self.assertTrue(sup.on_jvm_start(self.jvm_request())[0])
        self.assertEqual([entry[0] for entry in writes[:2]], ['desktop-runtime.json', 'desktop.json'])
        self.assertTrue(writes[0][1]['accepted'])
        self.assertNotIn('choice', writes[1][1])

    # -- the answers

    def test_a_dropped_restart_is_what_every_caller_hears(self):
        for kind in ('stop', 'logout', 'shutdown'):
            with self.subTest(kind):
                sup, pid, peer = self.session()
                self.runner.system = None
                first = self.stop(sup, 'restart')
                second = self.stop(sup, kind)
                self.assertEqual((sup.stop.kind, self.record()['kind'], self.stored()['choice']),
                                 ('shutdown' if kind == 'shutdown' else 'stop',) * 2 + (self.closed(sup),))
                self.close_game(sup, pid, peer)
                done = 'Stopped: the home was saved first; Minecraft closed. Minecraft is not started again.'
                self.assertEqual((first[0]['ok'], first[0]['restart'], first[0]['message']), (False, 'dropped', done))
                self.assertEqual((second[0]['ok'], second[0]['restart'], second[0]['message']),
                                 (kind != 'logout', 'dropped', done + (' Not logged out.' if kind == 'logout' else '')))
                self.assertEqual((len(self.runner.prisms), self.runner.labwc_signals), (1, 0))
                self.assertEqual(self.shows(sup), ('STOPPING', 'session') if kind == 'shutdown' else
                                 ('RECOVERY', 'quit'))
        # A restart that joins a stop adds no start, and is told so.
        sup, pid, peer = self.session()
        first, second = self.stop(sup), self.stop(sup, 'restart')
        self.close_game(sup, pid, peer)
        self.assertEqual((first[0]['ok'], first[0]['message'], second[0]['ok'], second[0]['message']),
                         (True, 'Stopped: the home was saved first; Minecraft closed.', False,
                          'Stopped: the home was saved first; Minecraft closed. Minecraft is not started again.'))

    def test_a_logout_that_joins_a_stop_hears_whether_it_happened(self):
        sup, pid, peer = self.session()
        first, second = self.stop(sup), self.stop(sup, 'logout')
        self.close_game(sup, pid, peer)
        self.assertEqual((first[0]['ok'], second[0]['ok'], self.runner.labwc_signals), (True, False, 0))
        self.assertTrue(second[0]['message'].endswith('Minecraft closed. Not logged out.'))
        # A shutdown that joins the logout ends the session he asked to leave; systemd's clear no means it stays.
        for system, ok in ((None, True), (False, False)):
            sup, pid, peer = self.session()
            self.runner.system = None
            first, second = self.stop(sup, 'logout'), self.stop(sup, 'shutdown')
            self.assertEqual((sup.stop.kind, self.block()['kind']), ('shutdown', 'shutdown'))
            self.confirm(sup, peer)
            self.runner.system = system
            self.end_game(sup, pid, 143)
            self.assertEqual((first[0]['ok'], first[0]['logout'], sup.blocked()),
                             (ok, 'ending' if ok else 'stayed', ok))
            self.assertEqual(self.shows(sup), ('STOPPING', 'session') if ok else ('RECOVERY', 'quit'))

    def test_a_request_after_the_overrun_is_answered_at_once_and_keeps_the_close(self):
        for began in ('stop', 'restart'):
            for kind, sent in (('stop', 2), ('logout', 1), ('restart', 1), ('shutdown', 2)):
                with self.subTest(began=began, then=kind):
                    sup, pid, peer = self.session()
                    self.runner.system = None
                    self.stop(sup, began)
                    self.confirm(sup, peer)
                    self.advance(desktop.STOP_BUDGET)
                    sup.tick()
                    self.assertEqual(self.shows(sup), ('RECOVERY', 'stuck'))
                    (reply,) = self.stop(sup, kind)  # no second wait of 60 s
                    self.assertEqual((reply['ok'], reply['save'], reply['close'], sup.stop),
                                     (False, 'saved', 'overrun', None))
                    self.assertEqual('Minecraft is not started again.' in reply['message'],
                                     'restart' in (began, kind))
                    self.assertEqual('Not logged out.' in reply['message'], kind == 'logout')
                    self.assertEqual((len(peer.sent), self.runner.signals), (1, ['SIGTERM'] * sent))
                    record = self.record()
                    self.assertEqual((record['open'], record['save'], record['sigterm'], record['close']),
                                     (True, 'saved', True, 'overrun'))
                    self.assertEqual((self.stored()['choice'], sup.blocked()), (self.closed(sup), kind == 'shutdown'))
                    self.assertEqual(self.shows(sup), ('STOPPING', 'overrun') if kind == 'shutdown' else
                                     ('RECOVERY', 'stuck'))
                    self.end_game(sup, pid, 143)
                    self.assertEqual((self.record()['open'], self.stored()['latched'], self.stored()['consecutive'],
                                      len(self.runner.prisms)), (False, False, 0, 1))
                    self.assertEqual(self.shows(sup), ('STOPPING', 'session') if kind == 'shutdown' else
                                     ('RECOVERY', 'quit'))

    def test_a_stop_of_an_earlier_login_gets_this_logins_choice_only_when_he_asks_here(self):
        for asks in (False, True):
            self.session(game=False)
            sup = self.successor(self.LABWC)
            pid, _ = self.run_game(sup)
            peer = FakePeer(pid)
            self.assertTrue(sup.on_lifecycle_hello(peer, self.hello(sup)))
            self.ready(sup)
            self.stop(sup)
            self.confirm(sup, peer)
            again = self.successor((1, 771, ''))
            self.assertEqual((self.shows(again), again.chosen()), (('STOPPING', 'stop'), None))
            if asks:
                self.stop(again)
                self.assertEqual((self.stored()['choice'], self.record()['login']), (self.closed(again), sup.login))
            self.end_game(again, pid, 143)
            self.assertEqual(self.shows(again), ('RECOVERY', 'quit') if asks else ('STARTING', None))

    def test_a_shutdown_nobody_can_confirm_leaves_the_home_usable_and_the_world_closed(self):
        unsure = ('AresOS cannot tell whether the laptop is shutting down (the system did not answer), so Minecraft is '
                  'not started. Type retry to ask again.')
        for word, answer, shows in (
                (False, (True, 'State: STARTING'), ('STARTING', None)),
                (True, (False, 'AresOS is shutting down or logging out, so nothing is started any more.'),
                 ('STOPPING', 'session')),
                (None, (False, unsure), ('RECOVERY', 'quit'))):
            with self.subTest(word=word):
                sup, pid, peer = self.session()
                self.runner.system = None
                self.stop(sup, 'shutdown')
                self.close_game(sup, pid, peer)
                self.assertEqual(self.shows(sup), ('STOPPING', 'session'))  # it ran the shutdown: it keeps its word
                again = self.successor()
                self.assertEqual((self.shows(again), again.blocked(), again.home_wanted()),
                                 (('RECOVERY', 'quit'), False, True))
                self.assertEqual(again.on_jvm_start(self.jvm_request()), (False, {'message': unsure}))
                (reply,) = self.stop(again, 'restart')
                self.assertEqual((reply['ok'], reply['restart']), (False, 'refused'))
                self.assertTrue(reply['message'].endswith(f'Minecraft is not started again. {unsure}'))
                self.runner.system = word
                prisms = len(self.runner.prisms)
                self.assertEqual(again.retry(), answer)
                self.assertEqual((self.shows(again), os.path.exists(self.paths.stop_block)), (shows, word is not False))
                self.assertEqual(len(self.runner.prisms) - prisms, 1 if word is False else 0)

    def test_the_supervisor_that_ran_the_shutdown_goes_on_only_on_systemds_clear_no(self):
        sup, pid, peer = self.session()
        self.runner.system = None
        self.stop(sup, 'shutdown')
        self.close_game(sup, pid, peer)
        self.assertEqual((sup.retry()[0], self.shows(sup)), (False, ('STOPPING', 'session')))
        self.assertEqual((self.runner.black_up, self.runner.lid_up), (True, True))
        self.runner.system = False
        self.assertEqual((sup.retry()[0], self.shows(sup), os.path.exists(self.paths.stop_block)),
                         (True, ('STARTING', None), False))
        self.assertEqual((self.runner.black_up, self.runner.lid_up), (False, False))  # what the stop held (3.4)

    def test_an_unconfirmed_shutdown_whose_save_fails_leaves_an_ordinary_game(self):
        sup, pid, peer = self.session()
        self.runner.system = None
        self.stop(sup, 'shutdown')
        again = self.successor()
        self.assertEqual((again.stop.kind, again.stop.phase, again.blocked()), ('stop', 'save', False))
        peer = FakePeer(pid)
        self.assertTrue(again.on_lifecycle_hello(peer, self.hello(again)))
        self.advance(desktop.STOP_ASK_AGAIN)
        again.tick()
        again.on_lifecycle_message(peer, self.refused(1, 'error'))
        again.tick()
        self.assertEqual((self.shows(again), self.runner.signals, 'choice' in self.stored()),
                         (('RECOVERY', 'save_failed'), [], False))
        self.assertFalse(os.path.exists(self.paths.stop_block))
        self.end_game(again, pid, 1)  # a crash is a crash again
        self.assertEqual(self.shows(again), ('STARTING', 'restarting'))

    def test_retry_over_a_stuck_game_clears_the_window_and_nothing_else(self):
        sup, pid, peer = self.session()
        self.runner.system = None
        self.stop(sup, 'shutdown')
        self.confirm(sup, peer)
        again = self.successor()  # finishes it as a plain stop
        self.advance(desktop.STOP_BUDGET)
        again.tick()
        self.assertEqual(self.shows(again), ('RECOVERY', 'stuck'))
        before = self.stored()
        self.assertEqual(again.retry(), (True, 'Minecraft is still running; the recovery state is cleared.'))
        self.assertEqual((again.state, self.stored()), ('STARTING', before))
        self.assertEqual((before['stop']['open'], before['choice']), (True, self.closed(again)))
        self.end_game(again, pid, 143)
        self.assertEqual((self.shows(again), len(self.runner.prisms)), (('RECOVERY', 'quit'), 1))

    def test_retry_waits_for_an_end_that_is_still_being_accounted_for(self):
        moment = (False, 'Minecraft is starting or has just ended. Type retry again in a moment.')
        sup, pid, _ = self.session()
        self.runner.processes.pop(pid)
        sup.on_jvm_gone()
        self.assertEqual((sup.retry(), len(self.runner.prisms)), (moment, 1))
        self.write_record(launch=sup.launch.id, pid=pid, ticks=pid * 7, status=1, sent=[])
        self.advance(desktop.EXIT_REPORT_WAIT)
        sup.tick()
        self.assertEqual((self.shows(sup), self.stored()['consecutive']), (('STARTING', 'restarting'), 1))
        sup, _, _ = self.session(game=False)
        self.assertTrue(sup.on_jvm_start(self.jvm_request())[0])  # in the hand-off
        self.assertEqual((sup.retry(), len(self.runner.prisms)), (moment, 1))

    def test_what_prism_does_after_he_closed_the_world_opens_no_window(self):
        for code in (7, 1, -9):
            for waiting in (True, False):  # a Prism that is only a wait is ended; one he sees (setup) is his to close
                sup, _, _ = self.session(game=False)
                sup.launch.waiting = waiting
                self.stop(sup)
                self.assertEqual(len(self.runner.prisms_ended), waiting)
                sup.on_prism_exit(code)
                self.advance(desktop.PRISM_GRACE)
                sup.tick()
                self.assertEqual((self.shows(sup), self.stored()['latched']), (('RECOVERY', 'quit'), False), code)

    # -- a write that fails

    def test_a_choice_that_cannot_be_written_still_holds_and_is_said(self):
        sup, pid, _ = self.session()
        self.end_game(sup, pid, 1)
        with self.full_disk():
            (reply,) = self.stop(sup)
            self.assertEqual((reply['ok'], reply['recorded'], reply['message']),
                             (False, False, 'Nothing to stop: Minecraft is not running. That it stays closed could not '
                                            'be recorded on the disk.'))
            self.advance(3600)
            sup.tick()
            self.assertEqual((self.shows(sup), len(self.runner.prisms)), (('RECOVERY', 'quit'), 1))
            # A logout goes on as well.
            replies = self.stop(sup, 'logout')
            self.assertEqual((replies, self.runner.labwc_signals, self.block()['kind']), ([], 1, 'logout'))
        # The disk knows only the restart that was due. After a shutdown nobody can confirm no timer starts it.
        sup, pid, _ = self.session()
        self.runner.system = None
        self.end_game(sup, pid, 1)
        with self.full_disk():
            self.stop(sup, 'shutdown')
        again = self.successor()
        self.assertEqual((self.shows(again), again.retry_at, 'choice' in self.stored()),
                         (('RECOVERY', 'quit'), None, False))

    def test_a_stop_that_cannot_be_recorded_leaves_the_record_and_the_choice_before_it(self):
        sup, pid, peer = self.session()
        self.stop(sup)
        sup.on_lifecycle_message(peer, self.refused(1, 'error'))
        sup.tick()
        before = self.stored()
        with self.full_disk():
            for kind in ('stop', 'restart', 'logout'):
                (reply,) = self.stop(sup, kind)
                self.assertEqual((reply['result'], reply['recorded']), ('called_off', False))
                self.assertTrue(reply['message'].endswith('The stop could not be recorded on the disk.'))
        self.assertEqual((sup.persisted.stop, sup.persisted.choice, self.stored()), (before['stop'], None, before))
        self.assertFalse(os.path.exists(self.paths.stop_block))

    def test_a_join_that_cannot_be_recorded_is_said_and_the_stop_goes_on(self):
        for kind in ('stop', 'shutdown'):
            sup, pid, peer = self.session()
            self.runner.system = None
            first = self.stop(sup, 'restart')
            with self.full_disk():
                second = self.stop(sup, kind)
            self.assertEqual((sup.stop.kind, sup.blocked()), (kind, kind == 'shutdown'))
            self.close_game(sup, pid, peer)
            for (reply,) in (first, second):
                self.assertEqual((reply['ok'], reply['recorded'], reply['restart']), (False, False, 'dropped'))
                self.assertTrue(reply['message'].endswith('The stop could not be recorded on the disk. Minecraft is '
                                                          'not started again.'))
            self.assertEqual(len(self.runner.prisms), 1)

    def test_a_start_that_cannot_be_recorded_goes_on_and_is_said(self):
        for ask in ('retry', 'restart'):
            sup, pid, _ = self.session()
            self.end_game(sup, pid, 0)
            with self.full_disk():
                text = sup.retry()[1] if ask == 'retry' else self.stop(sup, ask)[0]['message']
            self.assertEqual(text, 'State: STARTING. That you started it could not be recorded on the disk.'
                             if ask == 'retry' else 'Nothing to stop: Minecraft is not running. Minecraft is starting '
                                                    'again. That it starts again could not be recorded on the disk.')
            self.assertEqual((self.shows(sup), len(self.runner.prisms)), (('STARTING', None), 2))
            # The game he gets is his, whatever the old word on the disk says.
            pid, _ = self.run_game(sup)
            self.assertNotIn('choice', self.stored())

    def test_an_end_that_cannot_be_recorded_is_accounted_for_by_the_next_supervisor(self):
        for status, shows in ((0, ('RECOVERY', 'quit')), (1, ('STARTING', 'restarting')),
                              (137, ('RECOVERY', 'killed'))):
            sup, pid, _ = self.session()
            launch = sup.launch.id
            self.write_record(launch=launch, pid=pid, ticks=pid * 7, status=status, sent=[])
            with self.full_disk():
                self.end_game(sup, pid, status)
                self.assertEqual(self.shows(sup), shows)
            self.assertEqual((self.runtime()['launch'], self.runtime()['jvm_pid']), (launch, pid))
            again = self.successor()
            self.assertEqual((self.shows(again), self.stored()['accounted'], self.stored()['consecutive']),
                             (shows, launch, 1 if status == 1 else 0))
            self.assertEqual(len(self.runner.prisms), 1)

    def test_a_call_off_that_cannot_be_recorded_is_done_again_by_the_next_supervisor(self):
        sup, pid, peer = self.session()
        self.stop(sup)
        with self.full_disk():
            sup.on_lifecycle_message(peer, self.refused(1, 'error'))
            sup.tick()
        self.assertEqual((self.shows(sup), sup.chosen()), (('RECOVERY', 'save_failed'), None))
        self.assertTrue(self.record()['open'])
        again = self.successor()
        self.assertEqual((again.stop, self.record()['close'], 'choice' in self.stored(), again.launch.jvm_pid),
                         (None, 'called_off', False, pid))

    def test_a_block_that_cannot_be_written_or_removed_holds_and_goes_in_this_supervisor(self):
        sup, _, _ = self.session(game=False)
        self.runner.system = None
        with self.full_disk('desktop-stopping.json'):
            (reply,) = self.stop(sup, 'shutdown')
        self.assertEqual((reply['ok'], sup.blocked(), self.shows(sup)), (True, True, ('STOPPING', 'session')))
        self.assertFalse(os.path.exists(self.paths.stop_block))
        sup, pid, peer = self.session()
        self.stop(sup, 'logout')
        with mock.patch.object(desktop.os, 'unlink', side_effect=self.FULL):
            sup.on_lifecycle_message(peer, self.refused(1, 'error'))
            sup.tick()
        self.assertEqual((sup.blocked(), self.shows(sup)), (False, ('RECOVERY', 'save_failed_logout')))
        self.assertEqual(self.block()['kind'], 'logout')
        self.runner.system = None
        self.assertFalse(self.successor().blocked())  # a logout's block ends with its supervisor, whatever systemd says
        self.assertFalse(os.path.exists(self.paths.stop_block))

    # -- settling what the last supervisor left

    def test_a_start_that_is_owed_waits_for_the_wrapper_to_let_go_of_the_lock(self):
        def owed():
            self.session(game=False)
            sup = self.successor(self.LABWC)
            pid, _ = self.run_game(sup)
            self.write_record(launch=sup.launch.id, pid=pid, ticks=pid * 7, status=0, sent=[])
            self.runner.processes.pop(pid)
            self.runner.lock_held = True
            del self.runner.prisms[:]
            sup = self.successor((1, 771, ''))  # another login: his quit was the last one's, so a start is owed here
            self.assertEqual((self.shows(sup), self.runner.prisms, sup.retry_at), (('STARTING', None), [], None))
            self.advance(desktop.STOP_LOCK_CHECK)
            sup.tick()
            self.assertEqual(self.runner.prisms, [])
            return sup

        sup = owed()
        self.runner.lock_held = False
        self.advance(desktop.STOP_LOCK_CHECK)
        sup.tick()
        self.assertEqual((self.shows(sup), len(self.runner.prisms)), (('STARTING', None), 1))
        sup = owed()  # a Minecraft nobody knows about: the window, after the wrapper's whole time
        self.advance(desktop.LOST_HANDOFF_WAIT)
        sup.tick()
        self.assertEqual((self.shows(sup), self.runner.prisms), (('RECOVERY', 'locked'), []))
        sup = owed()  # he closes the world meanwhile
        self.runner.lock_held = False
        self.stop(sup)
        self.advance(desktop.LOST_HANDOFF_WAIT)
        sup.tick()
        self.assertEqual((self.shows(sup), self.runner.prisms), (('RECOVERY', 'quit'), []))

    def test_an_error_while_looking_at_java_proves_no_end(self):
        runner = desktop.Runner.__new__(desktop.Runner)
        for error, there in ((FileNotFoundError(), False), (ProcessLookupError(), False),
                             (PermissionError(), True), (OSError(24, 'Too many open files'), True),
                             (ValueError(), True)):
            with mock.patch.object(desktop, 'process_ticks', side_effect=error):
                self.assertIs(runner.alive(4001, 7), there, error)
        with mock.patch.object(desktop, 'process_ticks', return_value=8):
            self.assertFalse(runner.alive(4001, 7))  # another process under its PID
        # An adopted game that cannot be watched is adopted and looked at again, never accounted for.
        sup, pid, _ = self.session()
        self.runner.watch_jvm = lambda pid, ticks: False
        again = self.successor()
        self.assertEqual((again.launch.adopted, again.launch.jvm_pid, again.state), (True, pid, 'STARTING'))
        self.advance(desktop.JVM_WATCH_AGAIN)
        again.tick()
        self.assertEqual((again.launch.jvm_pid, again.launch.watch_at is None), (pid, False))
        self.write_record(launch=sup.launch.id, pid=pid, ticks=pid * 7, status=0, sent=[])
        self.runner.processes.pop(pid)
        self.advance(desktop.JVM_WATCH_AGAIN)
        again.tick()
        self.advance(desktop.EXIT_REPORT_WAIT)
        again.tick()
        self.assertEqual((self.shows(again), len(self.runner.prisms)), (('RECOVERY', 'quit'), 1))
        # One that can be watched the next time is simply watched.
        sup, pid, _ = self.session()
        del self.runner.watched[:]
        with mock.patch.object(self.runner, 'watch_jvm', return_value=False):
            again = self.successor()
        self.advance(desktop.JVM_WATCH_AGAIN)
        again.tick()
        self.assertEqual((self.runner.watched, again.launch.watch_at), ([pid], None))

    def test_the_guards_record_waits_until_nothing_can_write_any_more(self):
        def record(launch):
            pathlib.Path(self.paths.guard_file).write_text(json.dumps(dict(launch=launch, lock='held')))

        # A wrapper that may still report: first its word on the start, then the guard's, and only then a decision.
        sup, _, _ = self.session(game=False)
        launch = sup.on_jvm_start(self.jvm_request())[1]['launch']
        record(launch)
        self.runner.lock_held = True
        again = self.successor()
        self.assertEqual((self.shows(again), os.path.exists(self.paths.guard_file)), (('STARTING', None), True))
        self.runner.lock_held = False
        again.on_jvm_failed(launch, desktop.failed_start({'reason': 'Java could not be started'}))
        again.tick()
        self.assertEqual((self.shows(again), os.path.exists(self.paths.guard_file), len(self.runner.prisms)),
                         (('RECOVERY', 'unsaved'), False, 1))
        # An adopted game: his stop of it is the better word on the same launch.
        sup, pid, _ = self.session()
        record(sup.launch.id)
        again = self.successor()
        self.assertTrue(os.path.exists(self.paths.guard_file))
        peer = FakePeer(pid)
        self.assertTrue(again.on_lifecycle_hello(peer, self.hello(again)))
        self.stop(again)
        again.on_lifecycle_message(peer, self.refused(1, 'error'))
        again.tick()
        self.assertEqual((self.shows(again), os.path.exists(self.paths.guard_file)), (('RECOVERY', 'save_failed'), True))
        self.stop(again)
        self.close_game(again, pid, peer, ident=2)
        self.assertEqual((self.shows(again), self.stored()['latched'], os.path.exists(self.paths.guard_file)),
                         (('RECOVERY', 'quit'), False, False))


class BlackTest(SessionBase):
    """3.4 (the owner's answer on board #379): the black screen and the lid block."""
    LIMIT = desktop.STOP_BUDGET + desktop.BLACK_EXTRA
    NONE = {'event': 'windows', 'count': 0, 'names': []}

    def logged(self, level):
        """The supervisor's log lines from this level up (the tests keep its logger switched off otherwise)."""
        desktop.LOG.disabled = False
        self.addCleanup(setattr, desktop.LOG, 'disabled', True)
        return self.assertLogs('aresos-desktop', level)

    def test_a_shutdown_a_logout_and_a_restart_go_black_at_their_start_and_a_plain_stop_never(self):
        for kind in ('shutdown', 'logout', 'restart'):
            sup, pid, peer = self.session()
            self.stop(sup, kind)
            self.assertEqual((self.runner.blacks, self.runner.black_up, sup.black, sup.state),
                             ([self.LIMIT], True, True, 'STOPPING'), kind)
            self.assertEqual((self.runner.lid_blocks, self.runner.lid_up), ([self.LIMIT], True), kind)
            status = sup.status()
            self.assertEqual((status['black'], status['lid_block']), (True, True), kind)
            # The save and the close run on behind it: nothing is closed before the save is in.
            self.assertEqual((self.runner.signals, sup.stop.phase), ([], 'save'), kind)
        self.assertEqual(self.LIMIT, 90.0)  # the stop's deadline and half a minute: its own limit (the cover's --limit)
        sup, pid, peer = self.session()
        self.stop(sup)
        self.assertEqual((self.runner.blacks, sup.black, self.runner.lid_blocks), ([], False, [self.LIMIT]))
        # A shutdown that systemd clearly says is none is a plain stop: the quit window, never black.
        sup, pid, peer = self.session()
        self.runner.system = False
        self.stop(sup, 'shutdown')
        self.assertEqual((sup.stop.kind, self.runner.blacks, self.runner.lid_up), ('stop', [], True))

    def test_with_an_app_window_open_or_no_report_the_screens_stay_as_they_are(self):
        for windows in (1, None):
            for kind in ('shutdown', 'restart'):  # a logout is refused then
                sup, pid, peer = self.session(windows=windows, names=['Mail'])
                with self.logged('INFO') as logs:
                    self.stop(sup, kind)
                self.assertEqual((self.runner.blacks, sup.black, self.runner.lid_up), ([], False, True))
                self.assertTrue(any('the screens stay as they are' in line for line in logs.output), logs.output)
        # A helper that is gone tracks nothing: its last count of zero is no count.
        sup, pid, peer = self.session()
        self.runner.helper_alive = False
        self.stop(sup, 'shutdown')
        self.assertEqual(self.runner.blacks, [])
        # Black comes only at the start: an app that closes during the stop does not bring it.
        sup, pid, peer = self.session(windows=1, names=['Mail'])
        self.stop(sup, 'shutdown')
        sup.on_helper_status(self.NONE)
        self.assertEqual((sup.app_windows(), self.runner.blacks), ([], []))

    def test_an_app_window_that_appears_during_the_stop_takes_the_black_screen_away_at_once(self):
        for report in ({'count': 1, 'names': ['Mail']}, {'count': None}, None):
            sup, pid, peer = self.session()
            replies = self.stop(sup, 'shutdown')
            self.assertTrue(self.runner.black_up)
            if report is None:  # the helper ends: nobody can tell any more
                self.runner.helper_alive = False
                sup.on_helper_exit(1)
            else:
                sup.on_helper_status(dict(report, event='windows'))
            kill_at = self.now[0] + desktop.COVER_STOP_WAIT
            self.assertEqual((self.runner.black_up, sup.black, self.runner.black_stops), (False, False, [kill_at]))
            # SIGTERM now and SIGKILL after two seconds if it is still there: never waited for.
            self.assertIn((kill_at, sup.kill_covers), sup.pending())
            # The stop itself goes on, with its lid block.
            self.assertEqual((sup.stop.kind, sup.state, self.runner.lid_up, replies), ('shutdown', 'STOPPING', True, []))
            # It does not come back when that window closes again.
            sup.on_helper_status(self.NONE)
            self.close_game(sup, pid, peer)
            self.assertEqual((len(self.runner.blacks), replies[0]['result'], replies[0]['close']),
                             (1, 'confirmed', 'exited'))

    def test_the_black_screen_ends_before_a_window_that_must_be_seen(self):
        # Called off: the save failed, and the window says so.
        sup, pid, peer = self.session()
        replies = self.stop(sup, 'restart')
        sup.on_lifecycle_message(peer, self.refused(1, 'error'))
        sup.tick()
        self.assertEqual((sup.reason, replies[0]['result']), ('save_failed_restart', 'called_off'))
        self.assertEqual((self.runner.black_up, sup.black, self.runner.lid_up, self.runner.behind_black[-1]),
                         (False, False, False, False))
        self.assertEqual((len(self.runner.black_stops), len(self.runner.lid_stops)), (1, 1))
        # Overrun: Java had its SIGTERM and is still there at the deadline.
        sup, pid, peer = self.session()
        replies = self.stop(sup, 'logout')
        self.confirm(sup, peer)
        self.assertTrue(self.runner.black_up)
        self.advance(desktop.STOP_BUDGET)
        sup.tick()
        self.assertEqual((sup.reason, replies[0]['close']), ('stuck', 'overrun'))
        self.assertEqual((self.runner.black_up, self.runner.lid_up, self.runner.behind_black[-1]), (False, False, False))
        # A logout whose session stays: black while labwc is asked to end, then the quit window.
        sup, pid, peer = self.session()
        replies = self.stop(sup, 'logout')
        self.close_game(sup, pid, peer)
        self.assertEqual((self.runner.labwc_signals, self.runner.black_up, replies), (1, True, []))
        self.advance(desktop.STOP_BUDGET)
        sup.tick()
        self.assertEqual((sup.reason, replies[0]['logout']), ('quit', 'stayed'))
        self.assertEqual((self.runner.black_up, self.runner.lid_up, self.runner.behind_black[-1]), (False, False, False))
        # Java gone before the save was confirmed: the restart ends at the `unsaved` window.
        sup, pid, peer = self.session()
        replies = self.stop(sup, 'restart')
        self.end_game(sup, pid, 1)
        self.assertEqual((sup.reason, replies[0]['result']), ('unsaved', 'unsaved'))
        self.assertEqual((self.runner.black_up, self.runner.lid_up, self.runner.behind_black[-1]), (False, False, False))

    def test_at_a_shutdown_they_stay_until_the_session_is_torn_down(self):
        sup, pid, peer = self.session()
        views = len(self.runner.views)
        replies = self.stop(sup, 'shutdown')
        self.close_game(sup, pid, peer)
        self.assertEqual((replies[0]['result'], replies[0]['close'], sup.state), ('confirmed', 'exited', 'STOPPING'))
        self.assertEqual((self.runner.black_up, sup.black, sup.black_end_at, self.runner.lid_up, sup.lid_held),
                         (True, True, None, True, True))
        self.assertEqual((self.runner.black_stops, self.runner.lid_stops, len(self.runner.views)), ([], [], views))
        self.assertNotIn(sup.hide_black, [action for _, action in sup.pending()])
        # Their own limit ends them, if the session is not torn down after all: nothing is stopped twice.
        sup.on_black_exit(0)
        sup.on_lid_block_exit(0)
        self.assertEqual((sup.black, sup.lid_held, self.runner.black_stops, self.runner.lid_stops),
                         (False, False, [], []))
        # Unsaved and overrun too: a shutdown shows no window, so nothing has to be seen.
        sup, pid, peer = self.session()
        replies = self.stop(sup, 'shutdown')
        self.advance(desktop.STOP_SAVE_WAIT)
        sup.tick()
        self.assertEqual(self.runner.signals, ['SIGTERM'])
        self.advance(desktop.STOP_BUDGET - desktop.STOP_SAVE_WAIT)
        sup.tick()
        self.assertEqual((replies[0]['result'], replies[0]['close'], sup.state), ('unsaved', 'overrun', 'STOPPING'))
        self.assertEqual((self.runner.black_up, self.runner.lid_up), (True, True))
        # A logout that goes through: labwc's end takes the black screen with it, and nothing goes black again.
        sup, pid, peer = self.session()
        replies = self.stop(sup, 'logout')
        self.close_game(sup, pid, peer)
        sup.on_labwc_gone()
        self.assertEqual((self.runner.black_up, sup.black), (False, False))
        self.end(sup, 'labwc ended')
        self.assertEqual((replies[0]['logout'], self.runner.blacks, self.runner.lid_up), ('exited', [self.LIMIT], True))

    def test_a_restart_hands_the_black_screen_over_to_its_startup_cover(self):
        sup, pid, peer = self.session()
        covers = len(self.runner.covers)
        replies = self.stop(sup, 'restart')
        self.close_game(sup, pid, peer)
        self.assertEqual((replies[0]['restart'], sup.state, self.runner.covers[covers:], self.runner.cover_up),
                         ('started', 'STARTING', [True], True))
        # The startup cover has only been started: the black screen stays below it until it is up.
        self.assertEqual((self.runner.black_up, sup.black_end_at), (True, self.now[0] + desktop.BLACK_HANDOVER))
        self.assertEqual((self.runner.lid_up, len(self.runner.lid_stops)), (False, 1))  # the stop has ended
        self.advance(desktop.BLACK_HANDOVER - 0.1)
        sup.tick()
        self.assertTrue(self.runner.black_up)
        self.advance(0.1)
        sup.tick()
        self.assertEqual((self.runner.black_up, sup.black, sup.black_end_at, self.runner.cover_up),
                         (False, False, None, True))
        # A home that is ready sooner is never behind it.
        sup, pid, peer = self.session()
        self.stop(sup, 'restart')
        self.close_game(sup, pid, peer)
        self.run_game(sup)
        self.assertTrue(self.runner.black_up)
        self.ready(sup)
        self.assertEqual((sup.state, self.runner.black_up, sup.black_end_at), ('IN_WORLD', False, None))
        # No startup cover (it did not start): what the start shows must be seen at once.
        sup, pid, peer = self.session()
        self.runner.cover_error = OSError('no cover')
        replies = self.stop(sup, 'restart')
        self.close_game(sup, pid, peer)
        self.assertEqual((replies[0]['restart'], self.runner.black_up, sup.black_end_at), ('started', False, None))

    def test_a_shutdown_that_joins_a_plain_stop_goes_black_then(self):
        sup, pid, peer = self.session()
        self.stop(sup)
        self.assertEqual(self.runner.blacks, [])
        self.stop(sup, 'shutdown')
        self.assertEqual((sup.stop.kind, self.runner.blacks, self.runner.lid_blocks),
                         ('shutdown', [self.LIMIT], [self.LIMIT]))
        # The session's signal joins the same way, and begins a stop of its own the same way.
        sup, pid, peer = self.session()
        self.stop(sup)
        self.end(sup)
        self.assertEqual((sup.stop.kind, self.runner.black_up), ('shutdown', True))
        sup, pid, peer = self.session()
        self.end(sup)
        self.assertEqual((sup.stop.kind, self.runner.black_up, self.runner.lid_up), ('shutdown', True, True))
        # labwc's own end leaves no screen to go black on.
        sup, pid, peer = self.session()
        sup.on_labwc_gone()
        self.end(sup, 'labwc ended')
        self.assertEqual((sup.stop.kind, self.runner.blacks, self.runner.lid_up), ('shutdown', [], True))

    def test_every_stop_holds_the_lid_block_and_lets_go_when_the_session_goes_on(self):
        sup, pid, peer = self.session()
        replies = self.stop(sup)
        self.assertEqual((self.runner.lid_blocks, self.runner.lid_up, self.runner.signals), ([self.LIMIT], True, []))
        self.close_game(sup, pid, peer)
        self.assertEqual((replies[0]['ok'], self.runner.lid_up, self.runner.lid_stops),
                         (True, False, [self.now[0] + desktop.COVER_STOP_WAIT]))
        self.assertIs(sup.status()['lid_block'], False)
        # With nothing running the stop ends at once, and its block with it.
        sup, _, _ = self.session(game=False)
        self.stop(sup)
        self.assertEqual((self.runner.lid_blocks, self.runner.lid_up), ([self.LIMIT], False))
        # A supervisor that replaces one in the middle of a stop holds a block of its own (the first one's went
        # with it); the black screen went too, and no helper has reported to the new one.
        sup, pid, peer = self.session()
        self.stop(sup, 'shutdown')
        self.runner.system = True
        second = self.supervisor()
        second.start()
        self.assertEqual((second.stop.kind, second.lid_held, second.black), ('shutdown', True, False))
        self.assertEqual((self.runner.lid_blocks, self.runner.blacks), ([self.LIMIT, self.LIMIT], [self.LIMIT]))

    def test_a_black_screen_or_a_lid_block_that_fails_is_one_log_line_and_changes_nothing_else(self):
        sup, pid, peer = self.session()
        self.runner.black_error = OSError('no cover')
        self.runner.lid_error = OSError('no systemd-inhibit')
        with self.logged('WARNING') as logs:
            replies = self.stop(sup, 'shutdown')
        self.assertEqual(len(logs.output), 2, logs.output)
        self.assertEqual((sup.black, sup.lid_held, sup.stop.kind, sup.stop.phase), (False, False, 'shutdown', 'save'))
        self.close_game(sup, pid, peer)
        self.assertEqual((replies[0]['ok'], replies[0]['result'], replies[0]['close']), (True, 'confirmed', 'exited'))
        self.assertEqual((self.runner.black_stops, self.runner.lid_stops), ([], []))
        # One that ends by itself (logind refused the block, the black screen lost its display): one line each.
        sup, pid, peer = self.session()
        replies = self.stop(sup, 'restart')
        with self.logged('WARNING') as logs:
            sup.on_lid_block_exit(1)
            sup.on_black_exit(1)
        self.assertEqual(len(logs.output), 2, logs.output)
        self.assertEqual((sup.black, sup.lid_held), (False, False))
        self.close_game(sup, pid, peer)
        self.assertEqual((replies[0]['restart'], self.runner.black_stops, self.runner.lid_stops), ('started', [], []))

    def test_hide_cover_takes_the_black_screen_away_too(self):
        sup, pid, peer = self.session()
        self.stop(sup, 'shutdown')
        self.assertEqual(sup.owner_hides_cover(), 'The black screen is gone.')
        self.assertEqual((self.runner.black_up, sup.black, sup.stop.kind), (False, False, 'shutdown'))
        self.assertEqual(sup.owner_hides_cover(), 'No startup cover is up.')


class HomeBase(StopBase):
    """Section 4, package 48's leftovers. A test starts with no home at all and makes the folders it needs, all of
    them in its own temporary home."""
    OLD = 'AresHub-2026-11-19_10-00-00-000'
    NEW = 'AresHub-new-2026-11-19_10-00-00-250'

    def setUp(self):
        base.Base.setUp(self)  # not GuardianBase's: it makes the home
        self.runner = StopRunner()
        desktop.provision(self.paths, self.lock)
        self.worlds = pathlib.Path(self.paths.worlds)

    def world(self, name='AresHub', **changes):
        return base.make_world(self.paths, dict(self.lock, world=name), **changes)

    def listing(self):
        """Every entry under the worlds folder with its inode and, for a file, its size. A move keeps every inode,
        and nothing may ever vanish or change. Links are listed, never followed."""
        found = []
        for folder, folders, files in os.walk(self.worlds, followlinks=False):
            for name in folders + files:
                path = pathlib.Path(folder, name)
                entry = path.lstat()
                found.append((str(path.relative_to(self.worlds)), entry.st_ino,
                              entry.st_size if path.is_file() and not path.is_symlink() else None))
        return sorted(found)

    @staticmethod
    def renamed(listing, old, new):
        """What a listing must be after the one folder `old` was renamed to `new`: nothing else differs."""
        return sorted((new + name[len(old):] if name == old or name.startswith(old + '/') else name, *rest)
                      for name, *rest in listing)

    def logged(self, level):
        desktop.LOG.disabled = False
        self.addCleanup(setattr, desktop.LOG, 'disabled', True)
        return self.assertLogs('aresos-desktop', level)

    @contextlib.contextmanager
    def lock_held(self):
        """The desktop lock held as a game's wrapper holds it, by a descriptor of the test's own."""
        os.makedirs(self.paths.run_dir, exist_ok=True)
        fd = os.open(self.paths.jvm_lock, os.O_RDWR | os.O_CREAT, 0o600)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            yield
        finally:
            os.close(fd)

    def setup_game(self):
        """A first start with no home and no state yet: (the supervisor, the PID of its setup launch's game)."""
        self.runner = StopRunner()
        for path in (self.paths.runtime_file, self.paths.stop_block, self.paths.state_file):
            pathlib.Path(path).unlink(missing_ok=True)
        sup = self.supervisor()
        sup.start()
        self.assertEqual((sup.state, sup.reason), ('SETUP', 'setup'))
        pid, _ = self.run_game(sup)
        self.assertEqual(sup.launch.mode, 'setup')
        return sup, pid

    def missing(self):
        """His home was there once and is gone: the supervisor at its `world_missing` window."""
        desktop.Persisted(hub_seen=True).save(self.paths.state_file)
        sup = self.next_session()
        self.assertEqual((sup.state, sup.reason, sup.persisted.latched), ('RECOVERY', 'world_missing', True))
        return sup


class FirstHomeTest(HomeBase):
    """4.1: the first home died while it was made."""
    UNFINISHED = r'AresHub-unfinished-[0-9]{4}-[0-9]{2}-[0-9]{2}_[0-9]{2}-[0-9]{2}-[0-9]{2}-[0-9]{3}'

    def died_while_made(self, heartbeat=True):
        """The home's folder appears during a setup launch that started without one, and the game dies before the
        home is finished: (the supervisor, the half-made folder)."""
        sup, pid = self.setup_game()
        self.assertIsNone(sup.persisted.first_home)
        half = self.world(provisioned=None)  # the hub build never finished
        if heartbeat:
            self.heartbeat(sup, ready=False)
        self.end_game(sup, pid, 1)
        self.assertEqual((sup.state, sup.reason), ('SETUP', 'setup_crashed'))
        return sup, half

    def unfinished(self):
        """A later session's start at the `setup_unfinished` window: (the supervisor, the half-made folder)."""
        _, half = self.died_while_made()
        sup = self.next_session()
        self.assertEqual((sup.state, sup.reason, sup.persisted.latched), ('SETUP', 'setup_unfinished', False))
        return sup, half

    def test_cold_reboot_shows_unfinished_home_and_first_retry_moves_it(self):
        first, half = self.unfinished()
        original_text = first.message()
        inode = half.stat().st_ino
        self.runner = StopRunner()
        pathlib.Path(self.paths.runtime_file).unlink()
        sup = self.supervisor()
        sup.lock = None
        sup.start()
        self.assertEqual((sup.state, sup.reason, self.runner.prisms), (desktop.SETUP, 'setup_unfinished', []))
        self.assertEqual(self.runner.views[-1], original_text)
        self.assertTrue(sup.retry()[0])
        aside, = self.worlds.glob('AresHub-unfinished-*')
        self.assertEqual(aside.stat().st_ino, inode)
        self.assertFalse(half.exists())
        self.assertEqual((sup.launch.mode, len(self.runner.prisms)), ('setup', 1))

    def test_replacement_reads_pins_for_a_kept_setup_window(self):
        first, _ = self.died_while_made()
        sup = self.supervisor()
        sup.lock = None
        with mock.patch.object(desktop, 'load_lock', wraps=desktop.load_lock) as read:
            sup.start()
            read.assert_called_once()
        self.assertEqual((sup.state, sup.reason), (desktop.SETUP, 'setup_crashed'))
        self.assertEqual(self.runner.views[-1], first.message())

    def test_a_first_home_that_died_while_it_was_made_is_moved_aside_by_retry_and_setup_starts_again(self):
        sup, half = self.died_while_made()
        found = half.lstat()
        self.assertEqual(self.stored()['first_home'], {'launch': sup.launch.id, 'device': found.st_dev,
                                                       'inode': found.st_ino, 'seen': self.wall[0]})
        before, prisms, views = self.listing(), len(self.runner.prisms), len(self.runner.views)
        self.assertEqual(sup.retry(), (True, 'State: SETUP'))  # a later start: it only says what it found
        self.assertEqual((sup.state, sup.reason, sup.persisted.latched), ('SETUP', 'setup_unfinished', False))
        self.assertEqual((len(self.runner.prisms), self.listing()), (prisms, before))  # nothing started or moved
        self.assertEqual(len(self.runner.views), views + 1)
        text = self.runner.views[-1]
        self.assertEqual(text, sup.status()['message'])
        for words in ('AresOS: your first home was not finished', 'this folder is only half made:',
                      '  ~/.local/share/aresos/worlds/AresHub\n',
                      '(the hub build has no completion record (aresos-home.provisioned))',
                      'Type  retry  and press Enter: AresOS moves that folder aside, as\n'
                      'AresHub-unfinished-<date> beside it (nothing is deleted), and makes your home again.'):
            self.assertIn(words, text)
        self.assertNotIn('damaged', text)
        self.assertNotIn('backup', text)
        self.assertLessEqual(max(len(line) for line in text.splitlines()), 104)  # the window's width
        name = desktop.dated_names('AresHub-unfinished-', self.wall[0])[0]
        self.assertRegex(name, rf'\A{self.UNFINISHED}\Z')
        self.assertEqual(sup.retry(), (True, f'Moved the unfinished home to {name} (nothing was deleted). '
                                             'State: SETUP'))
        self.assertEqual(self.listing(), self.renamed(before, 'AresHub', name))  # every file, by its inode
        self.assertFalse(os.path.lexists(self.worlds / 'AresHub'))
        self.assertEqual((sup.state, sup.reason), ('SETUP', 'setup'))
        self.assertEqual(len(self.runner.prisms), prisms + 1)  # setup starts again
        self.assertNotIn('--world', self.runner.prisms[-1][0])
        self.assertNotIn('first_home', self.stored())
        self.assertIsNone(desktop.dated_home(name, 'AresHub'))  # never offered as a home, never a leftover
        self.assertEqual(sup.status()['leftovers'], [])

    def test_the_folder_is_looked_for_at_the_launchs_end_and_the_record_survives_a_reboot_and_r28(self):
        sup, half = self.died_while_made(heartbeat=False)  # it appeared after the last heartbeat
        self.assertEqual(self.stored()['first_home']['inode'], half.lstat().st_ino)
        stored = self.stored()
        self.assertEqual(stored['schema'], 1)
        self.assertEqual(set(stored) - set(R28_KEYS), {'first_home'})  # the one new key, which R28 never reads
        mine = desktop.Persisted.load(self.paths.state_file)
        self.assertEqual(r28_load(stored), {key: getattr(mine, key) for key in R28_KEYS[1:]})
        self.assertEqual(mine.first_home, stored['first_home'])
        before = self.listing()
        sup = self.next_session()
        self.assertEqual((sup.state, sup.reason, sup.persisted.latched), ('SETUP', 'setup_unfinished', False))
        self.assertEqual((self.runner.prisms, self.listing()), ([], before))
        self.assertFalse(self.stored()['latched'])
        # Prism started by hand gets no game either, and still nothing is latched.
        ok, reply = sup.on_jvm_start(self.jvm_request())
        self.assertEqual((ok, reply), (False, {'message': 'Your first home was not finished; the AresOS window '
                                                          'says what to do.'}))
        self.assertEqual((sup.state, sup.reason, sup.persisted.latched), ('SETUP', 'setup_unfinished', False))
        # `restart` starts nothing and moves nothing: only the window's `retry` moves the folder.
        self.stop(sup, 'restart')
        sup.tick()
        self.assertEqual((sup.state, sup.reason, self.runner.prisms, self.listing()),
                         ('SETUP', 'setup_unfinished', [], before))

    def test_a_replacement_supervisor_goes_on_looking(self):
        first, pid = self.setup_game()
        sup = self.supervisor()
        sup.start()  # the game still runs: adopted, with the runtime file's word that it is a setup launch
        self.assertEqual((sup.launch.adopted, sup.launch.mode, sup.launch.id), (True, 'setup', first.launch.id))
        half = self.world(level=None)
        self.heartbeat(sup, ready=False)
        self.assertEqual(self.stored()['first_home']['inode'], half.lstat().st_ino)
        self.end_game(sup, pid, 137)
        self.assertEqual((sup.state, sup.reason), ('RECOVERY', 'killed'))  # a kill stays a kill
        self.assertEqual(self.next_session().reason, 'killed')

    def test_every_other_damaged_world_stays_exactly_as_today(self):
        def damaged(sup, before):
            self.assertEqual((sup.state, sup.reason, sup.persisted.latched), ('RECOVERY', 'world_damaged', True))
            self.assertIn('Restore it from a backup', self.runner.views[-1])
            sup.retry()  # moves nothing, starts nothing
            self.assertEqual((sup.state, sup.reason, self.runner.prisms, self.listing()),
                             ('RECOVERY', 'world_damaged', [], before))

        with self.subTest('a half-made home the supervisor never saw appear'):
            half = self.world(provisioned=None)
            damaged(self.next_session(), self.listing())
            half.rename(self.worlds / 'kept-1')
        with self.subTest('a home that was seen ready once'):
            sup, half = self.died_while_made()
            sup.persisted.hub_seen = True
            sup.save()
            damaged(self.next_session(), self.listing())
            half.rename(self.worlds / 'kept-2')
        with self.subTest('another folder under the home\'s name'):
            sup, half = self.died_while_made()
            half.rename(self.worlds / 'kept-3')
            self.world(marker=None)  # not the folder that was seen: another inode
            damaged(self.next_session(), self.listing())
            (self.worlds / 'AresHub').rename(self.worlds / 'kept-4')
        with self.subTest('a link under the home\'s name'):
            sup, half = self.died_while_made()
            half.rename(self.worlds / 'kept-5')
            os.symlink(self.worlds / 'kept-5', self.worlds / 'AresHub')
            damaged(self.next_session(), self.listing())

    def test_a_start_that_finds_the_first_home_sound_forgets_it_so_later_damage_is_damage(self):
        sup, half = self.died_while_made()
        (half / 'aresos-home.provisioned').write_text('complete\n')  # it was finished after all
        sup = self.next_session()
        self.assertEqual(sup.state, 'STARTING')
        self.assertIn('--world', self.runner.prisms[-1][0])
        self.assertNotIn('first_home', self.stored())
        (half / 'data/aresos/desktop.dat').write_bytes(b'not a marker')  # damage, with hub_seen still false
        before = self.listing()
        sup = self.next_session()
        self.assertEqual((sup.state, sup.reason, sup.persisted.latched), ('RECOVERY', 'world_damaged', True))
        sup.retry()
        self.assertEqual(self.listing(), before)

    def test_a_first_home_that_was_finished_and_seen_ready_is_forgotten(self):
        sup, pid = self.setup_game()
        home = self.world()
        self.heartbeat(sup, ready=False)
        self.assertEqual(self.stored()['first_home']['inode'], home.lstat().st_ino)
        self.ready(sup)
        stored = self.stored()
        self.assertEqual((stored['hub_seen'], 'first_home' in stored, sup.state), (True, False, 'IN_WORLD'))

    def test_retry_moves_nothing_while_the_lock_is_held_the_rename_fails_or_the_folder_changed(self):
        sup, half = self.unfinished()
        before = self.listing()
        with self.lock_held():  # a game this supervisor cannot see
            ok, text = sup.retry()
        self.assertEqual((ok, text), (False, 'The unfinished home was not moved: A Minecraft that AresOS cannot '
                                             'see holds the desktop lock. Close it first. Nothing is changed. '
                                             'Type retry to try again.'))
        self.assertEqual((sup.state, sup.reason, self.runner.prisms, self.listing()),
                         ('SETUP', 'setup_unfinished', [], before))
        with mock.patch.object(desktop, 'rename_noreplace', side_effect=OSError(22, 'Invalid argument')):
            ok, text = sup.retry()
        self.assertEqual((ok, 'could not be moved ([Errno 22] Invalid argument)' in text), (False, True))
        self.assertEqual((sup.state, sup.reason, self.runner.prisms, self.listing()),
                         ('SETUP', 'setup_unfinished', [], before))
        self.assertIn('first_home', self.stored())
        # He put a sound home there himself: nothing is moved, and the start decides anew.
        half.rename(self.worlds / 'kept-by-him')
        self.world()
        before = self.listing()
        self.assertEqual(sup.retry(), (True, 'State: STARTING'))
        self.assertEqual(self.listing(), before)
        self.assertIn('--world', self.runner.prisms[-1][0])

    def test_a_name_that_is_taken_gets_a_suffix_and_what_has_it_is_never_replaced(self):
        sup, half = self.unfinished()
        names = desktop.dated_names('AresHub-unfinished-', self.wall[0])
        self.assertEqual(names[1:3], [names[0] + '-1', names[0] + '-2'])  # as HomeSwap.datedName counts
        (self.worlds / names[0]).mkdir()  # an empty folder: os.rename would have replaced it
        (self.worlds / names[1]).write_text('his')
        before = self.listing()
        self.assertEqual(sup.retry(), (True, f'Moved the unfinished home to {names[2]} (nothing was deleted). '
                                             'State: SETUP'))
        self.assertEqual(self.listing(), self.renamed(before, 'AresHub', names[2]))
        self.assertEqual(((self.worlds / names[1]).read_text(), list((self.worlds / names[0]).iterdir())),
                         ('his', []))


class UseHomeTest(HomeBase):
    """4.2: one way to move a home, and `aresos-desktop use-home <folder>`."""
    MOVED = ' is your home AresHub now (the folder was renamed; nothing was deleted). Type retry.'

    def test_use_home_makes_a_dated_home_the_home_and_retry_opens_it(self):
        for name in (self.OLD, self.NEW, self.OLD + '-2'):
            with self.subTest(name):
                self.world(name)
                sup = self.missing()
                before = self.listing()
                self.assertEqual(sup.use_home(name), (True, name + self.MOVED))
                self.assertEqual(self.listing(), self.renamed(before, name, 'AresHub'))
                self.assertEqual((sup.reason, self.runner.prisms), ('world_missing', []))  # nothing starts by itself
                self.assertEqual(sup.retry(), (True, 'State: STARTING'))
                self.assertIn('--world', self.runner.prisms[-1][0])
                (self.worlds / 'AresHub').rename(self.worlds / f'kept-{name}')

    def test_only_a_dated_home_that_passes_the_checks_and_only_while_no_home_exists(self):
        self.world(self.OLD)
        self.world('AresHub-unfinished-2026-11-19_10-00-00-000')
        self.world('Other')
        sup = self.missing()
        before = self.listing()
        for name in ('AresHub', 'Other', 'AresHub-unfinished-2026-11-19_10-00-00-000', '../' + self.OLD,
                     self.OLD + '/', str(self.worlds / self.OLD), 'AresHub-2026-11-19', self.OLD + '-0',
                     self.OLD + 'x', self.OLD.replace('2026', '२०२६'), '', '.', None, 7, [self.OLD]):
            with self.subTest(name):
                self.assertEqual(sup.use_home(name), (False, 'Not moved: use-home takes the name of a dated home in '
                                 '~/.local/share/aresos/worlds: AresHub-<date> or AresHub-new-<date>.'))
        self.assertEqual(sup.use_home(self.NEW), (False, f'Not moved: There is no folder {self.NEW} in '
                                                         '~/.local/share/aresos/worlds.'))
        damaged = 'AresHub-2026-11-20_10-00-00-000'
        self.world(damaged, home=None)
        self.assertEqual(sup.use_home(damaged), (False, f'Not moved: {damaged} does not pass AresOS\'s checks of a '
                                                 'home (the saved Nether home (data/aresos/nether_home.dat) is '
                                                 'missing).'))
        link = 'AresHub-2026-11-21_10-00-00-000'
        os.symlink(self.worlds / self.OLD, self.worlds / link)
        self.assertEqual(sup.use_home(link), (False, f'Not moved: {link} is not a folder.'))
        before = self.listing()
        for what, make, remove in (('a home', self.world, lambda: (self.worlds / 'AresHub').rename(
                                        self.worlds / 'kept')),
                                   ('an empty folder', (self.worlds / 'AresHub').mkdir,
                                    (self.worlds / 'AresHub').rmdir),
                                   ('a file', (self.worlds / 'AresHub').touch, (self.worlds / 'AresHub').unlink),
                                   ('a link to nothing', lambda: os.symlink('nowhere', self.worlds / 'AresHub'),
                                    (self.worlds / 'AresHub').unlink)):
            with self.subTest(what):
                make()  # the test's own stand-in, taken away again below
                there = self.listing()
                self.assertEqual(sup.use_home(self.OLD), (False, 'Not moved: AresHub exists. use-home only fills '
                                 'the place of a missing home and never replaces one.'))
                self.assertEqual(self.listing(), there)
                remove()
        self.assertEqual(sup.use_home(self.OLD), (True, self.OLD + self.MOVED))

    def test_no_home_is_moved_while_a_game_starts_runs_or_is_being_stopped(self):
        starting = 'Not moved: Minecraft is starting right now. Try again once it runs or has closed.'
        self.world(self.OLD)
        before = self.listing()
        sup = self.next_session()  # no home was ever seen: setup, and Prism is up
        self.assertEqual((sup.state, len(self.runner.prisms)), ('SETUP', 1))
        self.assertEqual(sup.use_home(self.OLD), (False, starting))
        self.assertTrue(sup.on_jvm_start(self.jvm_request())[0])
        self.assertTrue(sup.in_handoff())
        self.assertEqual(sup.use_home(self.OLD), (False, starting))
        sup, pid = self.setup_game()
        self.assertEqual(sup.use_home(self.OLD), (False, 'Not moved: Minecraft is running. Stop it first '
                                                         '(aresos-desktop stop), then try again.'))
        self.runner.processes.pop(pid)  # gone, but its end is not accounted for yet
        sup.on_jvm_gone()
        self.assertEqual(sup.use_home(self.OLD)[0], False)
        sup, pid = self.setup_game()
        self.stop(sup)
        self.assertIsNotNone(sup.stop)
        self.assertEqual(sup.use_home(self.OLD), (False, 'Not moved: AresOS is stopping Minecraft right now. Try '
                                                         'again when that is done.'))
        self.assertEqual(self.listing(), before)
        sup, pid = self.setup_game()
        self.end_game(sup, pid, 0)  # the game is gone and accounted for
        self.assertEqual(sup.use_home(self.OLD), (True, self.OLD + self.MOVED))

    def test_no_home_is_moved_once_the_session_is_ending_or_while_the_lock_is_held_or_unknown(self):
        self.world(self.OLD)
        before = self.listing()
        sup = self.missing()
        with self.lock_held():
            self.assertEqual(sup.use_home(self.OLD), (False, 'Not moved: A Minecraft that AresOS cannot see holds '
                                                             'the desktop lock. Close it first.'))
        with mock.patch.object(desktop, 'take_desktop_lock', side_effect=PermissionError(13, 'Permission denied')):
            self.assertEqual(sup.use_home(self.OLD), (False, 'Not moved: AresOS cannot tell whether Minecraft is '
                             'running (the desktop lock: [Errno 13] Permission denied).'))
        self.stop(sup, 'shutdown')
        sup.tick()
        self.assertEqual((sup.stop, sup.blocked()), (None, True))
        self.assertEqual(sup.use_home(self.OLD), (False, 'Not moved: AresOS is shutting down or logging out.'))
        self.assertEqual(self.listing(), before)

    def test_the_lock_is_held_from_the_checks_to_the_rename_and_free_again_afterwards(self):
        self.world(self.OLD)
        sup = self.missing()
        seen = []

        def proof(found):
            seen.append(desktop.take_desktop_lock(self.paths))  # what a wrapper that starts right now would get
            return None

        self.assertEqual(sup.move_home(self.OLD, ['AresHub'], proof), ('AresHub', ''))
        self.assertEqual(seen, [None])
        for outcome in (sup.move_home('AresHub', [self.OLD], lambda found: 'no'),
                        sup.move_home('none', [self.OLD], lambda found: None)):
            self.assertIsNone(outcome[0])
            fd = desktop.take_desktop_lock(self.paths)  # free again after a refusal too
            self.assertIsNotNone(fd)
            os.close(fd)

    def test_a_name_that_is_taken_is_never_replaced_whatever_the_checks_said(self):
        old = self.world(self.OLD)
        sup = self.missing()
        (self.worlds / 'AresHub').mkdir()  # it appeared after the checks: os.rename would replace an empty folder
        before = self.listing()
        self.assertEqual(sup.move_home(self.OLD, ['AresHub'], lambda found: None),
                         (None, 'AresHub exists already.'))
        self.assertEqual(self.listing(), before)
        (self.worlds / 'AresHub').rmdir()

        def swap(found):  # another folder took the name while it was checked
            old.rename(self.worlds / 'aside')
            self.world(self.OLD)
            return None

        self.assertEqual(sup.move_home(self.OLD, ['AresHub'], swap),
                         (None, f'{self.OLD} changed while it was checked.'))
        self.assertFalse(os.path.lexists(self.worlds / 'AresHub'))
        for source, target in (('../' + self.OLD, 'AresHub'), (self.OLD, '../AresHub'), (self.OLD, 'a/b'),
                               (self.OLD, '..'), ('', 'AresHub')):
            self.assertEqual(sup.move_home(source, [target], lambda found: None),
                             (None, 'A home is one folder inside the worlds folder.'))

    def test_the_rename_itself_refuses_a_target_that_exists(self):
        folder = os.open(self.worlds, os.O_RDONLY | os.O_DIRECTORY)
        self.addCleanup(os.close, folder)
        (self.worlds / 'a').mkdir()
        (self.worlds / 'a/keep').write_text('a')
        (self.worlds / 'b').mkdir()
        (self.worlds / 'f').write_text('f')
        for target in ('b', 'f', 'a'):
            with self.assertRaises(FileExistsError):
                desktop.rename_noreplace(folder, 'a', target)
        with self.assertRaises(FileNotFoundError):
            desktop.rename_noreplace(folder, 'none', 'c')
        desktop.rename_noreplace(folder, 'a', 'c')
        self.assertEqual(((self.worlds / 'c/keep').read_text(), list((self.worlds / 'b').iterdir()),
                          (self.worlds / 'f').read_text(), (self.worlds / 'a').exists()), ('a', [], 'f', False))

    def test_one_function_moves_a_world_folder_and_nothing_deletes_one(self):
        source = (base.CONFIG / 'usr/libexec/aresos-desktop').read_text(encoding='utf-8')
        callers = {}
        for function in ast.walk(ast.parse(source)):
            if isinstance(function, ast.FunctionDef):
                for node in ast.walk(function):
                    if isinstance(node, ast.Call):
                        name = getattr(node.func, 'id', getattr(node.func, 'attr', None))
                        callers.setdefault(name, set()).add(function.name)
        self.assertEqual(callers['rename_noreplace'], {'move_home'})
        self.assertEqual(callers['move_home'], {'move_unfinished', 'use_home'})
        self.assertEqual(callers['renameat2'], {'rename_noreplace'})
        self.assertEqual(desktop.RENAME_NOREPLACE, 1)
        # Every other call that renames or removes anything, as before this package: the instance's staging copy,
        # `reset-instance` (the instance, and its link to the worlds), and the supervisor's own small files.
        self.assertEqual(re.findall(r'os\.rename\((.*?)\)', source), ['staging, target', 'root, aside'])
        self.assertEqual(re.findall(r'os\.replace\((.*?)\)', source), ['temporary, path'])
        self.assertEqual(re.findall(r'shutil\.\w+\((.*?)\)', source), ['staging'])
        # Step 7 added one: the shutdown guard's fallback record, removed once the start has applied it.
        self.assertEqual(re.findall(r'os\.(?:unlink|remove)\((.*?)\)', source),
                         ['temporary', 'self.paths.guard_file', 'self.paths.stop_block', 'path', 'self.paths.socket',
                          'paths.keeper_pick', 'saves'])
        for call in ('os.rmdir(', 'os.removedirs(', 'os.renames(', '.rmtree(self', '.unlink()', '.rmdir()',
                     'os.truncate(', 'os.system('):
            self.assertNotIn(call, source)


class MissingHomeTest(HomeBase):
    """4.3: `world_missing` says where the home is."""

    def test_the_names_and_the_date_pattern_equal_homeswaps(self):
        swap = (ROOT / 'mod/src/main/java/dev/aresos/world/HomeSwap.java').read_text(encoding='utf-8')
        nether = (ROOT / 'mod/src/main/java/dev/aresos/world/NetherHome.java').read_text(encoding='utf-8')
        self.assertEqual(re.search(r'String SAVE_FOLDER = "([^"]+)";', nether).group(1), base.LOCK['world'])
        self.assertEqual(re.search(r'String ARCHIVE_PREFIX = NetherHome\.SAVE_FOLDER \+ "([^"]+)";', swap).group(1),
                         desktop.HOME_ARCHIVE)
        self.assertEqual(re.search(r'String STAGING_PREFIX = NetherHome\.SAVE_FOLDER \+ "([^"]+)";', swap).group(1),
                         desktop.HOME_STAGING)
        pattern = re.search(r'DATE = DateTimeFormatter\.ofPattern\("([^"]+)"\);', swap).group(1)
        self.assertEqual(re.sub('[A-Za-z]+', lambda run: f'[0-9]{{{len(run.group())}}}', pattern),
                         desktop.HOME_DATE)
        # Its -1, -2 suffix: counted from 1 behind the dated name, without leading zeros.
        self.assertIn('for (int suffix = 1; Files.exists(target, LinkOption.NOFOLLOW_LINKS); suffix++) '
                      'target = saves.resolve(name + "-" + suffix);', swap)
        # The supervisor's own dated names are written the same way.
        python = {'yyyy': '%Y', 'MM': '%m', 'dd': '%d', 'HH': '%H', 'mm': '%M', 'ss': '%S', 'SSS': '250'}
        at = 1_800_000_000.25
        stamp = desktop.time.strftime(re.sub('[A-Za-z]+', lambda run: python[run.group()], pattern),
                                      desktop.time.localtime(at))
        self.assertEqual(desktop.dated_names('AresHub-', at)[:3],
                         [f'AresHub-{stamp}', f'AresHub-{stamp}-1', f'AresHub-{stamp}-2'])
        for name, kind in ((f'AresHub-{stamp}', 'archive'), (f'AresHub-{stamp}-1', 'archive'),
                           (f'AresHub-{stamp}-12', 'archive'), (f'AresHub-new-{stamp}', 'staging'),
                           (f'AresHub-new-{stamp}-3', 'staging'), (f'AresHub-unfinished-{stamp}', None),
                           (f'AresHub-{stamp}-0', None), (f'AresHub-{stamp}-01', None), (f'AresHub-{stamp}-', None),
                           (f'AresHub-{stamp[:-4]}', None), (f'AresHub-new-new-{stamp}', None),
                           (f'aresHub-{stamp}', None), (f'AresHub{stamp}', None), (f'AresHub-{stamp}\n', None),
                           ('AresHub', None), ('AresHub-', None), ('AresHub-new-', None)):
            with self.subTest(name):
                found = desktop.dated_home(name, 'AresHub')
                self.assertEqual(found and found[0], kind)

    def test_world_missing_names_the_newest_dated_home_and_the_new_home_that_pass_the_checks(self):
        newest, new = 'AresHub-2026-11-18_08-00-00-000-2', 'AresHub-new-2026-11-19_08-00-01-000'
        self.world('AresHub-2026-11-17_08-00-00-000')
        self.world('AresHub-2026-11-18_08-00-00-000')
        self.world('AresHub-2026-11-18_08-00-00-000-1')
        self.world(newest)  # the same moment, taken three times: the highest suffix is the newest
        self.world('AresHub-2026-11-19_08-00-00-000', home=None)  # newer, but no home
        os.symlink(self.worlds / newest, self.worlds / 'AresHub-2026-11-20_08-00-00-000')  # a link is no home
        self.world('AresHub-new-2026-11-18_08-00-00-000')
        self.world(new)
        self.world('AresHub-new-2026-11-19_09-00-00-000', provisioned=None)  # never finished
        self.world('AresHub-unfinished-2026-11-21_08-00-00-000')
        self.world('AresHub-backup')
        before = self.listing()
        sup = self.missing()
        text = self.runner.views[-1]
        self.assertEqual(text, sup.status()['message'])
        self.assertEqual(text, (
            'AresOS: recovery\n\n'
            'Your hub world is missing: ~/.local/share/aresos/worlds/AresHub\n'
            'AresOS opened it before and never creates a replacement by itself.\n\n'
            'In the same folder AresOS found (it moves nothing by itself):\n\n'
            'The newest home under a dated name that passes its checks, most likely the home you had:\n'
            f'  {newest}\n'
            'To make it your home again (the folder is renamed, nothing else changes):\n'
            f'  aresos-desktop use-home {newest}\n'
            'then  retry\n\n'
            'A new home that was still being made, and is complete:\n'
            f'  {new}\n'
            'To make that one your home instead:\n'
            f'  aresos-desktop use-home {new}\n'
            'then  retry\n\n'
            'Or put the folder back (from a backup), then type  retry  and press enter to try again.\n'
            'To start a new hub instead:  aresos-desktop forget-hub  then  retry\n'))
        self.assertLessEqual(max(len(line) for line in text.splitlines()), 104)
        self.assertLessEqual(len(text.splitlines()), 30)  # the window's 32 rows, with its prompt
        self.assertEqual(sup.found_homes(), (newest, new))
        sup.retry()
        self.assertEqual((sup.reason, self.runner.prisms, self.listing()), ('world_missing', [], before))
        # The window's line works as written, and the other home is then only a leftover.
        self.assertTrue(sup.use_home(newest)[0])
        self.assertEqual(sup.retry(), (True, 'State: STARTING'))

    def test_world_missing_with_one_of_them_or_none(self):
        sup = self.missing()
        self.assertEqual(self.runner.views[-1], (
            'AresOS: recovery\n\n'
            'Your hub world is missing: ~/.local/share/aresos/worlds/AresHub\n'
            'AresOS opened it before and never creates a replacement by itself.\n\n'
            'Put the folder back (from a backup), then type  retry  and press enter to try again.\n'
            'To start a new hub instead:  aresos-desktop forget-hub  then  retry\n'))  # as before this package
        self.world(self.NEW)
        self.world(self.OLD, level=None)
        text = self.missing().message()
        self.assertIn('In the same folder AresOS found (it moves nothing by itself):\n\n'
                      'A new home that was still being made, and is complete:\n'
                      f'  {self.NEW}\nTo make it your home:\n  aresos-desktop use-home {self.NEW}\nthen  retry\n\n'
                      'Or put the folder back', text)
        self.assertEqual(text.count('use-home'), 1)
        self.assertNotIn(self.OLD, text)
        # More dated folders than are ever read: the newest are read, and the folder is only listed.
        for day in range(desktop.HOMES_CHECKED + 4):
            self.world(f'AresHub-2026-12-{day + 1:02d}_08-00-00-000', marker=None)
        with mock.patch.object(desktop, 'check_world', wraps=desktop.check_world) as checks:
            self.assertEqual(self.missing().found_homes(), (None, self.NEW))
        self.assertLessEqual(checks.call_count, 2 * (desktop.HOMES_CHECKED + 2))


class DatedHomeReadyTest(HomeBase):
    """4.4: a dated home reported ready."""

    def test_a_dated_home_reported_ready_is_checked_becomes_the_active_world_and_sets_hub_seen(self):
        self.world(self.OLD)
        sup, pid = self.setup_game()  # no AresHub, and no home was ever seen
        self.ready(sup, self.OLD)
        self.assertEqual((sup.state, sup.launch.ready, sup.active_world()), ('IN_WORLD', True, self.OLD))
        self.assertTrue(self.stored()['hub_seen'])
        self.end_game(sup, pid, 0)
        self.assertEqual((sup.state, sup.reason), ('RECOVERY', 'quit'))
        prisms = len(self.runner.prisms)
        sup = self.next_session()  # never a silent new setup beside his old home
        self.assertEqual((sup.state, sup.reason, self.runner.prisms), ('RECOVERY', 'world_missing', []))
        self.assertIn(f'  aresos-desktop use-home {self.OLD}\n', self.runner.views[-1])
        self.assertEqual(prisms, 1)

    def test_a_world_that_is_damaged_missing_or_outside_is_never_declared_ready(self):
        self.world()
        self.world('AresHub-damaged', marker=None)
        outside = self.root / 'outside'
        base.make_world(desktop.Paths(str(outside), self.paths.runtime, self.paths.share), self.lock)
        real = pathlib.Path(outside, '.local/share/aresos/worlds/AresHub')
        os.symlink(real, self.worlds / 'AresHub-link')
        names = ('AresHub-damaged', 'AresHub-missing', 'AresHub-link', '../AresHub', str(real), '.', '..', '',
                 'AresHub/../AresHub', 'a\0b')
        sup, pid = self.game()
        sup.persisted.hub_seen = False
        with self.logged('ERROR') as logs:
            for name in names:
                with self.subTest(name):
                    self.heartbeat(sup, world=name)
                    self.heartbeat(sup, world=name)
                    self.assertEqual((sup.state, sup.launch.ready, sup.launch.ever_ready, sup.healthy_since),
                                     ('STARTING', False, False, None))
                    self.assertEqual((sup.persisted.latched, sup.persisted.hub_seen, self.runner.views),
                                     (False, False, []))
        self.assertEqual(len(logs.output), len(names))  # each said once, not at every heartbeat
        self.assertIn('the world AresHub-damaged reported ready, but it is damaged (the AresOS desktop marker '
                      '(data/aresos/desktop.dat) is missing); it is not declared ready', logs.output[0])
        # From a ready home straight to one that is not: no longer in a world, and the home stays what a save is
        # about. Back in the home it is ready again.
        self.ready(sup)
        self.assertEqual((sup.state, sup.active_world()), ('IN_WORLD', 'AresHub'))
        with self.logged('ERROR'):
            self.heartbeat(sup, world='AresHub-damaged')
        self.assertEqual((sup.state, sup.launch.ready, sup.active_world(), sup.persisted.latched),
                         ('STARTING', False, 'AresHub', False))
        self.heartbeat(sup)
        self.assertEqual((sup.state, sup.launch.ready), ('IN_WORLD', True))

    def test_the_home_is_checked_again_when_it_becomes_the_ready_world_after_another(self):
        home = self.world()
        self.world(self.OLD)
        sup, pid = self.game()
        self.ready(sup, self.OLD)
        self.assertEqual((sup.state, sup.active_world()), ('IN_WORLD', self.OLD))
        with mock.patch.object(desktop, 'check_world', wraps=desktop.check_world) as checks:
            for _ in range(5):
                self.heartbeat(sup, world=self.OLD)
        self.assertEqual(checks.call_count, 0)  # checked when it became the ready world, not at every heartbeat
        (home / 'data/aresos/nether_home.dat').write_bytes(b'cut off')
        self.heartbeat(sup)  # straight from the dated home to the home, with no "not ready" in between
        self.assertEqual((sup.state, sup.reason, sup.persisted.latched, sup.launch.ready),
                         ('RECOVERY', 'world_damaged', True, False))


class LeftoversTest(HomeBase):
    """4.5: `AresHub-new-<date>` leftovers are counted and listed, never deleted."""

    def test_leftovers_are_logged_once_at_start_listed_by_status_and_never_touched(self):
        older, newer = 'AresHub-new-2026-11-18_08-00-00-000', 'AresHub-new-2026-11-19_08-00-00-000-1'
        self.world()
        half = self.world(older, provisioned=None)
        self.world(newer)  # may be the home he just made
        (half / 'region').mkdir()
        (half / 'region/r.0.0.mca').write_bytes(b'x' * 300_000)
        os.symlink(self.root / 'share', half / 'link')  # never followed
        before = self.listing()
        with self.logged('INFO') as logs:
            sup = self.next_session()
        lines = [line for line in logs.output if 'never became the home' in line]
        self.assertEqual(len(lines), 1)
        self.assertTrue(lines[0].endswith(f'2 new homes that never became the home are in the worlds folder '
                                          f'(0.3 MB: {newer}, {older}); AresOS never deletes them'), lines[0])
        self.assertEqual(sup.status()['leftovers'], [newer, older])
        self.assertEqual(sup.state, 'STARTING')  # the home opens as ever
        pid, _ = self.run_game(sup)
        self.ready(sup)
        self.stop(sup, 'shutdown')
        sup.tick()
        self.end_game(sup, pid, 143)
        sup = self.next_session()
        sup.retry()
        self.assertEqual(self.listing(), before)
        self.assertEqual(desktop.folder_size(str(half), limit=0), (0, False))  # past the limit: "at least"
        self.assertEqual(desktop.folder_size(str(self.worlds / 'none')), (0, False))

    def test_one_leftover_and_none(self):
        self.world()
        with self.logged('INFO') as logs:
            sup = self.next_session()
        self.assertEqual([line for line in logs.output if 'never became the home' in line], [])
        self.assertEqual(sup.status()['leftovers'], [])
        self.world(self.NEW)
        with self.logged('INFO') as logs:
            sup = self.next_session()
        self.assertEqual(len([line for line in logs.output if '1 new home that never became the home is in the '
                              'worlds folder (0.0 MB: ' + self.NEW in line]), 1)


class GuardTest(SessionBase):
    """3.1: the shutdown guard. Armed first; the unit and its order; the guard's command and its fallback record."""

    UNITS = base.CONFIG / 'usr/lib/systemd/system'

    def held_lock(self):
        """The desktop lock, held as a game's wrapper holds it, until the test ends."""
        fd = desktop.take_desktop_lock(self.paths)
        self.assertIsNotNone(fd)
        self.addCleanup(os.close, fd)
        return fd

    def command(self, answers, **numbers):
        """The guard's command with the supervisor's answers in turn (a dict, or an error to raise; the last one
        repeats): (exit code, stdout, stderr, how often it asked, the fallback record or None)."""
        asked = []

        def request(paths, message, timeout=None):
            self.assertEqual(message, {'op': 'stop', 'reason': 'shutdown'})
            asked.append(timeout)
            answer = answers[min(len(asked), len(answers)) - 1]
            if isinstance(answer, Exception):
                raise answer
            return answer
        out, err = io.StringIO(), io.StringIO()
        patches = [mock.patch.object(desktop, 'request', request),
                   *(mock.patch.object(desktop, name, value) for name, value in numbers.items())]
        with contextlib.ExitStack() as stack, contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            for patch in patches:
                stack.enter_context(patch)
            code = desktop.guard_command(self.paths)
        try:
            record = json.loads(pathlib.Path(self.paths.guard_file).read_text())
        except FileNotFoundError:
            record = None
        return code, out.getvalue(), err.getvalue(), asked, record

    # -- armed first

    def test_no_game_is_started_or_authorized_unless_the_guard_is_active(self):
        self.runner.guard = (False, 'inactive')
        sup = self.supervisor()
        sup.start()
        self.assertEqual((sup.state, sup.reason, sup.detail), ('RECOVERY', 'guard', 'inactive'))
        self.assertEqual((self.runner.prisms, sup.persisted.latched), ([], False))
        self.assertIn('aresos-guardian.service: inactive', self.runner.views[-1])
        self.assertIn('Type  retry  and press Enter to try again.', self.runner.views[-1])
        # A game started from Prism by hand passes the same gate.
        ok, reply = sup.on_jvm_start(self.jvm_request())
        self.assertEqual((ok, sup.reason), (False, 'guard'))
        self.assertIn('Minecraft is not', reply['message'])
        # The window is no latch, and a heartbeat or the start timeout must not close it (2.9).
        self.assertIn('guard', desktop.STICKY)
        self.assertTrue(sup.held())
        self.advance(desktop.START_TIMEOUT + 1)
        sup.tick()
        self.assertEqual((sup.state, sup.reason), ('RECOVERY', 'guard'))
        # `retry` asks again: still not active, then active.
        self.runner.guard = (False, 'failed')
        self.assertTrue(sup.retry()[0])
        self.assertEqual((sup.reason, sup.detail, self.runner.prisms), ('guard', 'failed', []))
        self.runner.guard = (True, 'active')
        self.assertTrue(sup.retry()[0])
        self.assertEqual((sup.state, len(self.runner.prisms)), ('STARTING', 1))
        pid, _ = self.run_game(sup)
        # A guard that goes away later stops nothing that runs; only the next start is refused.
        self.runner.guard = (False, 'inactive')
        sup.tick()
        self.assertEqual((sup.state, sup.launch.jvm_pid), ('STARTING', pid))
        self.assertEqual(self.runner.signals, [])

    def test_systemd_s_word_decides_and_only_active_counts(self):
        runner = desktop.Runner(self.paths, None)
        script = self.root / 'systemctl'
        for text, expected in (('echo active', (True, 'active')), ('echo inactive; exit 3', (False, 'inactive')),
                               ('echo failed; exit 3', (False, 'failed')),
                               ('exit 1', (False, 'systemd gave no answer')),
                               ('sleep 5', (False, 'systemd did not answer within 0 s'))):
            script.write_text(f'#!/bin/sh\ntest "$1 $2" = "is-active aresos-guardian.service" || exit 9\n{text}\n')
            script.chmod(0o755)
            with mock.patch.object(desktop, 'SYSTEMCTL', str(script)), \
                    mock.patch.object(desktop, 'GUARD_STATE_WAIT', 0.3 if 'sleep' in text else 2.0):
                self.assertEqual(runner.guard_active(), expected, text)
        # A guard that is just starting is asked again inside the same wait: active then, or still not.
        script.write_text(f'#!/bin/sh\nif test -e {self.root}/asked; then echo active; else : > {self.root}/asked; '
                          'echo activating; fi\n')
        with mock.patch.object(desktop, 'SYSTEMCTL', str(script)):
            self.assertEqual(runner.guard_active(), (True, 'active'))
        script.write_text('#!/bin/sh\necho activating\n')
        with mock.patch.object(desktop, 'SYSTEMCTL', str(script)), mock.patch.object(desktop, 'GUARD_STATE_WAIT', 0.5):
            began = time.monotonic()
            self.assertEqual(runner.guard_active(), (False, 'activating'))
            self.assertLess(time.monotonic() - began, 1.5)
        with mock.patch.object(desktop, 'SYSTEMCTL', str(self.root / 'missing')):
            active, state = runner.guard_active()
        self.assertEqual((active, state.startswith('systemd could not be asked')), (False, True))
        self.assertEqual((desktop.GUARD_UNIT, desktop.GUARD_STATE_WAIT), ('aresos-guardian.service', 2.0))

    # -- the unit

    def test_the_unit_is_ordered_after_everything_that_must_outlive_the_save(self):
        unit = configparser.ConfigParser(interpolation=None, strict=True)
        unit.optionxform = str
        self.assertTrue(unit.read(self.UNITS / 'aresos-guardian.service'))
        self.assertEqual({section: dict(unit[section]) for section in unit.sections()}, {
            'Unit': {'Description': 'AresOS guardian: save the Minecraft home before the system stops',
                     'Documentation': 'file:/usr/libexec/aresos-desktop',
                     'Wants': 'polkit.service',
                     'After': 'greetd.service user@1001.service user-runtime-dir@1001.service polkit.service getty@tty3.service',
                     'RequiresMountsFor': '/var/home/ares'},
            'Service': {'Type': 'oneshot', 'RemainAfterExit': 'yes', 'User': 'ares',
                        'Environment': 'XDG_RUNTIME_DIR=/run/user/1001', 'ExecStart': '/usr/bin/true',
                        'ExecStop': '/usr/libexec/aresos-desktop stop --reason shutdown', 'TimeoutStopSec': '85'},
            'Install': {'WantedBy': 'graphical.target'}})
        # The lead's fix 1: the supervisor's stop, the command's wait for it, one recovery attempt, and room for the
        # fallback record, all inside the unit's limit; the worst case to power-off adds the game scope's limit.
        self.assertEqual((desktop.STOP_BUDGET, desktop.GUARD_REPLY_WAIT, desktop.GUARD_RECOVERY_WAIT), (60.0, 62.0, 10.0))
        limit = float(unit['Service']['TimeoutStopSec'])
        self.assertGreaterEqual(limit - desktop.GUARD_REPLY_WAIT - desktop.GUARD_RECOVERY_WAIT, 10.0)
        self.assertEqual((desktop.GAME_STOP_TIMEOUT, desktop.game_scope('abc')[-2]), ('15s', '--property=TimeoutStopSec=15s'))
        # Every login session is ordered before the guard, beside the memory drop-in, which is unchanged.
        drop_in = [line for line in (self.UNITS / 'session-.scope.d/50-aresos-guardian.conf').read_text().splitlines()
                   if line and not line.startswith('#')]
        self.assertEqual(drop_in, ['[Unit]', 'Before=aresos-guardian.service'])
        self.assertTrue((self.UNITS / 'session-.scope.d/50-aresos-recovery.conf').is_file())
        # Enabled in the image; the supervisor asks about the same unit; the command is the guard's.
        build = (base.CONFIG.parent / 'build.sh').read_text()
        self.assertIn('\nsystemctl enable aresos-guardian.service\n', build)
        self.assertEqual(unit['Service']['ExecStop'].split()[0], desktop.SELF)
        with mock.patch.object(desktop, 'guard_command', lambda paths: 41), \
                mock.patch.object(desktop, 'stop_command', lambda paths, word, reason=None: 42), \
                mock.patch.dict(os.environ, {'HOME': self.paths.home, 'XDG_RUNTIME_DIR': self.paths.runtime}):
            self.assertEqual(desktop.main(unit['Service']['ExecStop'].split()[1:]), 41)
            self.assertEqual([desktop.main(words) for words in (['stop'], ['stop', '--reason', 'manual'],
                                                                 ['restart'], ['logout'])], [42] * 4)

    # -- the guard's command

    def test_the_command_passes_the_supervisors_answer_on(self):
        done = {'ok': True, 'result': 'confirmed', 'recorded': True, 'message': 'Stopped: the home was saved first; '
                                                                              'Minecraft closed.'}
        self.assertEqual(self.command([done]), (0, done['message'] + '\n', '', [desktop.GUARD_REPLY_WAIT], None))
        unsaved = {'ok': False, 'result': 'unsaved', 'recorded': True, 'message': 'Not a confirmed stop: …'}
        self.held_lock()  # an overrun: the game is still there, and the supervisor's own record says so
        self.assertEqual(self.command([unsaved]), (1, '', unsaved['message'] + '\n', [62.0], None))

    def test_no_session_and_no_game_are_positive_evidence_and_end_at_once(self):
        gone = desktop.Paths(self.paths.home, str(self.root / 'no-runtime'), self.paths.share)
        with contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(desktop.guard_command(gone), 0)  # it never asks: there is no socket to ask
        self.assertEqual(out.getvalue(), 'Nothing to stop: no AresOS session is running.\n')
        # No supervisor answers and nobody holds the lock: no game runs. No ten seconds of waiting at a shutdown.
        code, out, err, asked, record = self.command([ConnectionRefusedError('refused')])
        self.assertEqual((code, err, asked, record), (0, '', [62.0], None))
        self.assertIn('did not answer (refused), and no Minecraft holds the desktop lock', out)
        self.assertEqual(desktop.desktop_lock_state(self.paths), 'free')  # the guard let go of the lock again

    def test_no_answer_while_a_game_may_be_writing_is_one_recovery_attempt_and_then_the_fallback_record(self):
        pathlib.Path(self.paths.run_dir).mkdir(parents=True, exist_ok=True)
        pathlib.Path(self.paths.runtime_file).write_text(json.dumps({'launch': 'abc123', 'nonce': 'never-copied'}))
        self.held_lock()
        began = time.monotonic()
        code, out, err, asked, record = self.command([TimeoutError('no reply within 62 s'), FileNotFoundError(2, 'gone')],
                                                     GUARD_RECOVERY_WAIT=0.5, GUARD_ASK_AGAIN=0.2)
        self.assertLess(time.monotonic() - began, 3)
        self.assertEqual((code, out, asked[0]), (1, '', 62.0))
        self.assertTrue(3 <= len(asked) <= 5 and all(0 < wait <= 0.5 for wait in asked[1:]), asked)
        self.assertIn('did not answer', err)
        self.assertIn('Minecraft is still running. The next start of AresOS says so.', err)
        self.assertEqual({key: record[key] for key in ('schema', 'why', 'lock', 'save', 'launch')},
                         {'schema': 1, 'why': 'no_answer', 'lock': 'held', 'save': None, 'launch': 'abc123'})
        self.assertEqual(sorted(record), ['launch', 'lock', 'save', 'schema', 'why', 'written'])  # never the nonce
        self.assertEqual(os.stat(self.paths.guard_file).st_mode & 0o777, 0o600)
        # A new supervisor that answers inside the recovery attempt: its answer counts, and no record is written.
        os.unlink(self.paths.guard_file)
        done = {'ok': True, 'result': 'confirmed', 'recorded': True, 'message': 'Stopped.'}
        code, out, err, asked, record = self.command([ConnectionRefusedError('refused'), ConnectionRefusedError('refused'),
                                                      done], GUARD_RECOVERY_WAIT=2.0, GUARD_ASK_AGAIN=0.1)
        self.assertEqual((code, out, err, len(asked), record), (0, 'Stopped.\n', '', 3, None))

    def test_a_lock_nobody_can_read_is_unknown_and_never_free(self):
        pathlib.Path(self.paths.run_dir).mkdir(parents=True, exist_ok=True)
        os.mkdir(self.paths.jvm_lock)  # the lock cannot be opened: nobody can tell
        self.assertTrue(desktop.desktop_lock_state(self.paths).startswith('unknown: '))
        code, out, err, asked, record = self.command([ConnectionRefusedError('refused')],
                                                     GUARD_RECOVERY_WAIT=0.3, GUARD_ASK_AGAIN=0.1)
        self.assertEqual((code, out, record['why'], record['lock'], record['launch']),
                         (1, '', 'no_answer', 'unknown', None))
        self.assertIn('nobody can tell whether Minecraft is still running', err)

    def test_a_stop_the_supervisor_could_not_record_takes_the_fallback_path(self):
        unsaved = {'ok': False, 'result': 'unsaved', 'save': 'timeout', 'close': 'exited', 'recorded': False,
                   'message': 'Not a confirmed stop: … The stop could not be recorded on the disk.'}
        code, out, err, asked, record = self.command([unsaved])
        self.assertEqual((code, out, len(asked)), (1, '', 1))  # it answered: nothing is asked again
        self.assertEqual((record['why'], record['lock'], record['save']), ('unrecorded', 'free', 'timeout'))
        self.assertTrue(err.startswith(unsaved['message'] + ' The next start of AresOS says so.'))
        os.unlink(self.paths.guard_file)
        # Saved and closed: only the supervisor's record is missing. Exit 1 as its answer says, and nothing to add.
        saved = dict(unsaved, result='confirmed', save='saved')
        self.assertEqual(self.command([saved])[::4], (1, None))
        # Saved, but the game is still there: the record carries the supervisor's word that the home was saved.
        self.held_lock()
        record = self.command([saved])[4]
        self.assertEqual((record['why'], record['lock'], record['save']), ('unrecorded', 'held', 'saved'))
        # A state folder that cannot be written: said, and still exit 1.
        os.unlink(self.paths.guard_file)
        with mock.patch.object(desktop, 'write_durable', mock.Mock(side_effect=OSError(28, 'No space left'))):
            code, out, err, asked, record = self.command([unsaved])
        self.assertEqual((code, record), (1, None))
        self.assertIn('That could not be recorded either', err)

    # -- the next supervisor applies the fallback once

    def fallback(self, **record):
        os.makedirs(self.paths.state_dir, exist_ok=True)
        pathlib.Path(self.paths.guard_file).write_text(json.dumps(dict(schema=1, **record)))

    def test_the_next_start_latches_unsaved_from_the_fallback_record_once(self):
        for record, detail in (
                (dict(why='no_answer', lock='held', launch='abc123', save=None), desktop.GUARD_FALLBACK['held']),
                (dict(why='no_answer', lock='unknown', launch=None, save=None), desktop.GUARD_FALLBACK['unknown']),
                (dict(why='unrecorded', lock='free', launch='abc123', save='timeout'),
                 'The stop could not be recorded on the disk.')):
            with self.subTest(record):
                pathlib.Path(self.paths.state_file).unlink(missing_ok=True)
                self.fallback(**record)
                sup = self.next_session()
                self.assertEqual((sup.state, sup.reason, sup.detail), ('RECOVERY', 'unsaved', detail))
                self.assertEqual((self.stored()['latched'], self.stored()['reason']), (True, 'unsaved'))
                self.assertIn(detail, self.runner.views[-1])
                self.assertEqual((self.runner.prisms, os.path.exists(self.paths.guard_file)), ([], False))
                # Once: `retry` clears the latch, and the next start says nothing more.
                self.assertTrue(sup.retry()[0])
                self.assertEqual(len(self.runner.prisms), 1)
                again = self.next_session()
                self.assertEqual((again.persisted.latched, again.state), (False, 'STARTING'))
        # A record that cannot be read was still written by a guard that had no answer.
        pathlib.Path(self.paths.state_file).unlink(missing_ok=True)
        os.makedirs(self.paths.state_dir, exist_ok=True)
        pathlib.Path(self.paths.guard_file).write_text('{"schema": 1, "why"')
        sup = self.next_session()
        self.assertEqual((sup.reason, sup.detail, os.path.exists(self.paths.guard_file)),
                         ('unsaved', desktop.GUARD_FALLBACK['unknown'], False))

    def next_session(self):
        self.runner = StopRunner()
        for path in (self.paths.runtime_file, self.paths.stop_block):
            pathlib.Path(path).unlink(missing_ok=True)
        sup = self.supervisor()
        sup.start()
        return sup

    def test_the_supervisors_own_word_that_the_home_was_saved_stands(self):
        # Its own stop record of that launch says saved: the guard merely got no answer in time.
        sup, pid, peer = self.session()
        replies = []
        sup.request_stop('shutdown', replies.append)
        self.close_game(sup, pid, peer)
        self.assertEqual((replies[0]['result'], self.stored()['stop']['save']), ('confirmed', 'saved'))
        self.fallback(why='no_answer', lock='held', launch=self.stored()['stop']['launch'], save=None)
        sup = self.next_session()
        self.assertEqual((sup.persisted.latched, os.path.exists(self.paths.guard_file)), (False, False))
        # Another launch's record does not speak for this one.
        self.fallback(why='no_answer', lock='held', launch='another', save=None)
        self.assertEqual(self.next_session().reason, 'unsaved')
        # The answer the guard passed on (the supervisor could not write its own record).
        pathlib.Path(self.paths.state_file).unlink()
        self.fallback(why='unrecorded', lock='held', launch='abc123', save='saved')
        sup = self.next_session()
        self.assertEqual((sup.persisted.latched, os.path.exists(self.paths.guard_file)), (False, False))

    def test_a_supervisor_that_adopts_the_game_leaves_the_record_for_the_start_that_finds_none(self):
        sup, pid, peer = self.session()
        self.fallback(why='no_answer', lock='held', launch=sup.launch.id, save=None)
        runner, self.runner = self.runner, StopRunner()
        self.runner.processes = dict(runner.processes)
        replacement = self.supervisor()
        replacement.start()
        self.assertTrue(replacement.launch.adopted)
        self.assertEqual((replacement.persisted.latched, os.path.exists(self.paths.guard_file)), (False, True))
        self.assertEqual(self.next_session().reason, 'unsaved')

    # -- linux-aresos's read checklist, 1: the black screen never outlives its stop

    def test_a_save_that_hangs_takes_the_black_screen_away_when_the_stop_is_called_off(self):
        for kind, window in (('restart', 'save_failed_restart'), ('logout', 'save_failed_logout')):
            with self.subTest(kind):
                sup, pid, peer = self.session()
                replies = []
                sup.request_stop(kind, replies.append)
                self.assertEqual((self.runner.black_up, self.runner.lid_up, replies), (True, True, []))
                self.advance(desktop.STOP_SAVE_WAIT - 1)
                sup.tick()
                self.assertEqual((self.runner.black_up, replies), (True, []))  # the game never answers
                self.advance(1)
                sup.tick()
                self.assertEqual((replies[0]['result'], sup.state, sup.reason), ('called_off', 'RECOVERY', window))
                self.assertEqual((self.runner.black_up, sup.black, self.runner.lid_up, self.runner.behind_black[-1]),
                                 (False, False, False, False))
                self.assertEqual((self.runner.signals, sup.launch.jvm_pid), ([], pid))  # the game keeps running
                # The black screen's own limit is past every stop: it can never stay when a supervisor dies.
                self.assertEqual(self.runner.blacks, [desktop.STOP_BUDGET + desktop.BLACK_EXTRA])


class CommandTest(unittest.TestCase):
    def test_supervisor_runtime_lock_timeout_is_logged(self):
        with tempfile.TemporaryDirectory() as folder:
            logfile = pathlib.Path(folder, 'desktop.log')
            paths = types.SimpleNamespace(run_dir=folder, log_file=logfile)

            def logging_first(paths, foreground):
                handler = logging.FileHandler(paths.log_file)
                desktop.LOG.addHandler(handler)
                self.addCleanup(handler.close)
                self.addCleanup(desktop.LOG.removeHandler, handler)

            timeout = TimeoutError('Timed out waiting to start the desktop supervisor.')
            with mock.patch.object(desktop.LOG, 'disabled', False), \
                    mock.patch.object(desktop, 'setup_logging', side_effect=logging_first), \
                    mock.patch.object(desktop, 'keeper_lock', side_effect=timeout), \
                    mock.patch.object(desktop, 'Loop') as loop, self.assertRaises(TimeoutError):
                desktop.supervise(paths)
            loop.assert_not_called()
            self.assertIn(str(timeout), logfile.read_text())

    def test_use_home_takes_one_folder_and_no_other_command_takes_one(self):
        for words in (['use-home'], ['status', 'AresHub-2026-11-19_10-00-00-000'], ['use-home', 'a', 'b']):
            with self.subTest(words), self.assertRaises(SystemExit) as stopped:
                with contextlib.redirect_stderr(io.StringIO()):
                    desktop.main(words)
            self.assertEqual(stopped.exception.code, 2)
        source = (base.CONFIG / 'usr/libexec/aresos-desktop').read_text(encoding='utf-8')
        self.assertIn("request(paths, {'op': 'use_home', 'folder': folder.rstrip('/')})", source)

    def test_one_deadline_covers_connecting_and_waiting(self):
        self.assertEqual((desktop.SAVE_WAIT, desktop.COMMAND_WAIT), (60.0, 70.0))
        source = (base.CONFIG / 'usr/libexec/aresos-desktop').read_text(encoding='utf-8')
        self.assertIn("request(paths, {'op': 'save', 'reason': reason}, timeout=COMMAND_WAIT)", source)
        self.assertNotIn('settimeout(2)', source)  # no reply waits for its peer any more


if __name__ == '__main__':
    unittest.main()
