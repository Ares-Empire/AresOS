"""The desktop settings and their writer (packages 320 and 372d).

The program is loaded as a module for most tests, with its path to aresos-level pointed at a recording stand-in. Every
run of the command that can show the plate (`set`) uses level_sandbox: the program at its image path, a stand-in or
the branch's aresos-level, stand-in tools, a scratch HOME and a private bus in a private namespace.
"""
import concurrent.futures
import contextlib
import fcntl
import importlib.machinery
import importlib.util
import io
import json
import os
import pathlib
import re
import runpy
import socket
import stat
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest import mock

import level_sandbox as sandbox
from level_sandbox import Sandbox

ROOT = pathlib.Path(__file__).resolve().parents[2]
PROGRAM = ROOT / 'os/config/usr/libexec/aresos-settings'
DESKTOP = PROGRAM.with_name('aresos-desktop')
PUBLISHED = {'indicator-place': 'top', 'indicator-size': 'medium', 'look': 'B', 'home': 'minecraft'}
DEFAULTS = dict(PUBLISHED, picture='black', **{'open-apps': 'white'})


def load_program():
    loader = importlib.machinery.SourceFileLoader('aresos_settings', str(PROGRAM))
    spec = importlib.util.spec_from_loader('aresos_settings', loader)
    module = importlib.util.module_from_spec(spec)
    # Never leave a bytecode cache in os/config (it would be read as another program naming the file).
    written, sys.dont_write_bytecode = sys.dont_write_bytecode, True
    try:
        loader.exec_module(module)
    finally:
        sys.dont_write_bytecode = written
    return module


class SettingsCase(unittest.TestCase):
    def setUp(self):
        self.program = load_program()
        self.folder = pathlib.Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.config = self.folder / 'config'
        self.file = self.config / 'aresos/settings.json'
        self.switch = self.folder / 'world-switch'
        self.program.WORLD_SWITCH = self.switch
        self.program.DESKTOP = DESKTOP
        self.runtime = self.folder / 'run'
        self.enterContext(mock.patch.dict(os.environ, {'XDG_CONFIG_HOME': str(self.config),
                                                       'XDG_RUNTIME_DIR': str(self.runtime), 'HOME': str(self.folder / 'home')}))
        self.shown = self.folder / 'shown.log'
        level = self.folder / 'aresos-level'
        level.write_text(f'#!/bin/sh\nprintf "%s\\n" "$*" >> {self.shown}\n')
        level.chmod(0o755)
        self.program.LEVEL = str(level)

    def run_main(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = self.program.main(list(argv))
        return code, out.getvalue(), err.getvalue()

    def get(self):
        code, out, err = self.run_main('get')
        self.assertEqual(code, 0, err)
        return json.loads(out), err

    def shows(self):
        return self.shown.read_text().splitlines() if self.shown.exists() else []


class DefaultsTest(SettingsCase):
    def test_no_file_means_the_defaults_and_writes_nothing(self):
        self.assertEqual(self.get(), (PUBLISHED, ''))
        self.switch.touch()
        self.assertEqual(self.get(), (DEFAULTS, ''))
        self.assertFalse(self.config.exists())

    def test_the_defaults_and_choices_are_the_briefs(self):
        self.assertEqual(self.program.DEFAULTS, DEFAULTS)
        self.assertEqual(self.program.CHOICES, {'look': ('A', 'B', 'C'), 'indicator-place': ('top', 'bottom'),
                                                'indicator-size': ('small', 'medium', 'large'),
                                                'home': ('minecraft', 'picture'), 'picture': ('black',),
                                                'open-apps': ('white', 'green', 'diamond', 'gold')})
        self.assertEqual(self.program.path(), self.file)

    def test_open_app_colours_are_ordinary_values_only_shown_with_the_switch(self):
        code, out, error = self.run_main('set', 'open-apps', 'gold')
        self.assertEqual((code, out), (2, ''))
        self.assertIn('open-apps gold is not a setting', error)
        self.assertFalse(self.file.exists())
        self.switch.touch()
        for value in ('green', 'diamond', 'gold', 'white'):
            self.assertEqual(self.run_main('set', 'open-apps', value)[0], 0)
            self.assertEqual(self.get()[0]['open-apps'], value)
        self.assertNotEqual(self.run_main('set', 'open-apps', '/gold')[0], 0)
        self.switch.unlink()
        self.assertNotIn('open-apps', self.get()[0])
        self.assertEqual(self.run_main('set', 'look', 'C')[0], 0)
        self.assertEqual(json.loads(self.file.read_bytes())['open-apps'], 'white')

    def test_first_open_app_colour_syncs_the_parent_that_names_the_settings_folder(self):
        self.switch.touch()
        self.assertFalse(self.file.parent.exists())
        with mock.patch.object(self.program, 'sync_folder', wraps=self.program.sync_folder) as sync:
            self.assertEqual(self.run_main('set', 'open-apps', 'gold')[0], 0)
        synced = [call.args[0] for call in sync.call_args_list]
        self.assertIn(self.config, synced)
        self.assertEqual(synced[-1], self.file.parent)
        self.assertEqual(json.loads(self.file.read_bytes())['open-apps'], 'gold')

    def test_xdg_config_home_is_honoured_and_a_relative_one_ignored(self):
        with mock.patch.dict(os.environ, {'XDG_CONFIG_HOME': 'relative/config'}):
            self.assertEqual(self.program.path(), self.folder / 'home/.config/aresos/settings.json')
        with mock.patch.dict(os.environ, {'XDG_CONFIG_HOME': ''}):
            self.assertEqual(self.program.path(), self.folder / 'home/.config/aresos/settings.json')

    def test_a_broken_file_means_the_defaults_and_one_journal_line(self):
        self.file.parent.mkdir(parents=True)
        for content in (b'', b'{not json', b'\xff\xfe', b'[]', b'{"look": "A"}', b'{"version": 2, "look": "A"}',
                        b'{"version": true, "look": "A"}', b' ' * (64 * 1024 + 1), b'[' * 5000,
                        b'{"version": 1, "home": "picture", "number": ' + b'9' * 5000 + b'}'):
            with self.subTest(content=content[:30]):
                self.file.write_bytes(content)
                settings, err = self.get()
                self.assertEqual(settings, PUBLISHED)
                self.assertEqual(len(err.splitlines()), 1, err)
                self.assertIn('using the defaults', err)

    def test_a_bad_value_falls_back_alone_with_one_line_for_all_problems(self):
        self.file.parent.mkdir(parents=True)
        self.file.write_text(json.dumps({'version': 1, 'look': 'A', 'indicator-size': 'huge',
                                         'indicator-place': 3, 'colour': 'red', 'home': 'video'}))
        settings, err = self.get()
        self.assertEqual(settings, dict(PUBLISHED, look='A'))
        self.assertEqual(len(err.splitlines()), 1, err)
        for word in ('indicator-size', 'huge', 'indicator-place', 'colour', 'home', 'video'):
            self.assertIn(word, err)

    def test_an_unreadable_file_means_the_defaults(self):
        self.file.mkdir(parents=True)
        settings, err = self.get()
        self.assertEqual(settings, PUBLISHED)
        self.assertIn('cannot read', err)

    def test_a_fifo_is_unreadable_without_waiting_for_a_writer(self):
        self.file.parent.mkdir(parents=True)
        os.mkfifo(self.file)
        result = subprocess.run([str(PROGRAM), 'get'], capture_output=True, text=True, timeout=3)
        self.assertEqual((result.returncode, json.loads(result.stdout)), (0, PUBLISHED))
        self.assertIn('cannot read', result.stderr)
        self.assertEqual(len(result.stderr.splitlines()), 1)

    def test_load_is_what_the_indicator_imports(self):
        self.assertEqual(self.program.load(), DEFAULTS)
        self.file.parent.mkdir(parents=True)
        self.file.write_text('{"version": 1, "indicator-place": "bottom"}')
        self.assertEqual(self.program.load(), dict(DEFAULTS, **{'indicator-place': 'bottom'}))


class KeeperCase(SettingsCase):
    def setUp(self):
        super().setUp()
        self.desktop = runpy.run_path(DESKTOP)
        self.paths = self.desktop['Paths'].from_environ()
        self.note = pathlib.Path(self.paths.keeper_note)
        self.note.parent.mkdir(parents=True)
        self.login = dict(pid=77, ticks=123)
        self.note.write_text(json.dumps(self.login))
        functions = self.desktop['labwc_identity'].__globals__
        self.enterContext(mock.patch.dict(functions, labwc_problem=lambda *args: None,
                                          process_ticks=lambda pid: 123))
        self.enterContext(mock.patch.dict(os.environ, LABWC_PID='77'))
        self.enterContext(mock.patch.object(self.program.runpy, 'run_path', return_value=self.desktop))


class SetTest(KeeperCase):
    def test_each_name_and_value_is_saved_alone_and_read_back(self):
        self.switch.touch()
        for name, values in self.program.CHOICES.items():
            for value in values:
                with self.subTest(name=name, value=value):
                    self.file.unlink(missing_ok=True)
                    code, out, err = self.run_main('set', name, value)
                    self.assertEqual((code, err), (0, ''))
                    self.assertEqual(out.startswith('saved: '), name == 'home')
                    expected = {'version': 1, name: value}
                    if name == 'home' and value == 'picture':
                        expected['picture'] = 'black'
                    self.assertEqual(json.loads(self.file.read_text()), expected)
                    self.assertEqual(self.get()[0], dict(DEFAULTS, **{name: value}))
                    self.assertFalse(pathlib.Path(self.paths.keeper_pick).exists())

    def test_values_accumulate_and_only_place_and_size_show_the_plate(self):
        self.assertEqual(self.run_main('set', 'look', 'A')[0], 0)
        self.switch.touch()
        self.assertEqual(self.run_main('set', 'home', 'picture')[0], 0)
        self.switch.unlink()
        self.assertEqual(self.shows(), [])
        self.assertEqual(self.run_main('set', 'indicator-place', 'bottom')[0], 0)
        self.assertEqual(self.run_main('set', 'indicator-size', 'large')[0], 0)
        self.assertEqual(self.shows(), ['show-volume', 'show-volume'])
        self.assertEqual(json.loads(self.file.read_text()),
                         {'version': 1, 'indicator-place': 'bottom', 'indicator-size': 'large', 'look': 'A',
                          'home': 'picture', 'picture': 'black'})
        self.assertEqual(self.get()[0]['home'], 'picture')

    def test_home_is_refused_and_hidden_from_usage_without_the_switch(self):
        message = 'Home styles are not part of this AresOS version yet.\n'
        self.assertEqual(self.run_main('set', 'home', 'picture'), (2, '', message))
        self.assertFalse(self.config.exists())
        self.file.parent.mkdir(parents=True)
        original = '{"version": 1, "home": "picture"}\n'
        self.file.write_text(original)
        self.switch.mkdir()  # A directory is not the test image's switch file.
        self.assertEqual(self.run_main('set', 'home', 'minecraft'), (2, '', message))
        self.assertEqual(self.file.read_text(), original)
        self.assertEqual(self.get()[0]['home'], 'picture')
        for argv in ((), ('set', 'look', 'Z')):
            with self.subTest(argv=argv):
                code, out, err = self.run_main(*argv)
                self.assertEqual((code, out), (2, ''))
                self.assertIn('usage: aresos-settings', err)
                self.assertNotIn('home:', err)
                self.assertNotIn('picture:', err)
        self.assertEqual(self.run_main('set', 'picture', 'black'), (2, '', message))

    def test_a_bad_name_or_value_is_refused_and_the_file_kept(self):
        self.switch.touch()
        self.file.parent.mkdir(parents=True)
        self.file.write_text('{"version": 1, "look": "C"}\n')
        for argv in (('set', 'look', 'D'), ('set', 'look', 'a'), ('set', 'colour', 'red'), ('set', 'look'),
                     ('get', 'look'), (), ('remove', 'look')):
            with self.subTest(argv=argv):
                code, out, err = self.run_main(*argv)
                self.assertEqual(code, 2)
                self.assertIn('usage: aresos-settings', err)
                self.assertIn('home: minecraft | picture (default minecraft)', err)
                self.assertEqual(self.file.read_text(), '{"version": 1, "look": "C"}\n')
        self.assertEqual(self.shows(), [])

    def test_a_broken_file_is_replaced_by_the_new_value_with_one_line(self):
        self.file.parent.mkdir(parents=True)
        self.file.write_text('{"version": 1, "look": "Z", "indicator-size": "small"}')
        code, _, err = self.run_main('set', 'indicator-place', 'bottom')
        self.assertEqual(code, 0)
        self.assertEqual(len(err.splitlines()), 1, err)
        self.assertEqual(json.loads(self.file.read_text()),
                         {'version': 1, 'indicator-place': 'bottom', 'indicator-size': 'small'})

    def test_the_folder_is_created_when_missing(self):
        self.assertFalse(self.config.exists())
        self.assertEqual(self.run_main('set', 'look', 'C')[0], 0)
        self.assertEqual(sorted(path.name for path in self.file.parent.iterdir()), ['settings.json'])

    def test_first_home_write_makes_new_config_and_settings_folders_durable(self):
        self.switch.touch()
        real_sync = self.program.sync_folder
        synced = []

        def sync(folder):
            synced.append(folder)
            real_sync(folder)

        with mock.patch.object(self.program, 'sync_folder', sync):
            self.assertEqual(self.run_main('set', 'home', 'picture')[0], 0)
        self.assertIn(self.folder, synced[:-1])
        self.assertIn(self.config, synced[:-1])
        self.assertEqual(synced[-1], self.file.parent)

    def test_home_write_skips_sync_of_a_write_only_ancestor(self):
        self.switch.touch()
        self.file.parent.mkdir(parents=True)
        real_sync = self.program.sync_folder
        real_access = os.access

        def sync(folder):
            if folder == self.config:
                raise PermissionError('ancestor cannot be opened for reading')
            real_sync(folder)

        def access(path, mode):
            return not mode & os.R_OK if path == self.config else real_access(path, mode)

        with mock.patch.object(os, 'access', access), mock.patch.object(self.program, 'sync_folder', sync):
            code, _, error = self.run_main('set', 'home', 'picture')
        self.assertEqual(code, 0, error)
        self.assertEqual(json.loads(self.file.read_bytes())['home'], 'picture')

    def test_ordinary_indicator_syncs_only_the_locked_folder_and_unlocks_before_the_plate(self):
        real_sync, real_show = self.program.sync_folder, self.program.show_plate
        for enabled, place in ((False, 'bottom'), (True, 'top')):
            with self.subTest(switch=enabled):
                if enabled:
                    self.switch.touch()

                def sync(folder):
                    self.assertEqual(folder, self.file.parent)
                    with self.assertRaises(BlockingIOError), self.program.settings_lock(self.file, 0):
                        pass
                    real_sync(folder)

                def show():
                    with self.program.settings_lock(self.file, 0):
                        real_show()

                with mock.patch.object(self.program, 'sync_folder', side_effect=sync) as synced, \
                        mock.patch.object(self.program, 'show_plate', show):
                    self.assertEqual(self.run_main('set', 'indicator-place', place), (0, '', ''))
                synced.assert_called_once_with(self.file.parent)
                self.assertEqual(json.loads(self.file.read_text())['indicator-place'], place)
        self.assertEqual(self.shows(), ['show-volume', 'show-volume'])

    def test_home_and_replay_sync_parents_even_after_an_ordinary_write(self):
        self.switch.touch()
        self.assertEqual(self.run_main('set', 'look', 'C')[0], 0)
        original = self.file.read_bytes()

        def fail_on_config(folder):
            if folder == self.config:
                raise OSError(28, 'No space')

        with mock.patch.object(self.program, 'sync_folder', side_effect=fail_on_config):
            code, _, error = self.run_main('set', 'home', 'picture')
            self.assertEqual(code, 1)
            self.assertIn('could not be confirmed', error)
            self.assertEqual(self.file.read_bytes(), original)
            with self.assertRaises(OSError):
                self.program.set_value('home', 'picture', self.file, replay=True)
            self.assertEqual(self.file.read_bytes(), original)
        with mock.patch.object(self.program, 'sync_folder', wraps=self.program.sync_folder) as sync:
            self.assertTrue(self.program.set_value('home', 'picture', self.file, replay=True))
        sync.assert_any_call(self.config)
        self.assertEqual(sync.call_args, mock.call(self.file.parent))
        self.assertEqual(json.loads(self.file.read_text()), {'version': 1, 'look': 'C', 'home': 'picture', 'picture': 'black'})

    def test_home_reports_failure_when_the_final_folder_sync_fails(self):
        self.switch.touch()

        def fail_after_rename(folder):
            if folder == self.file.parent:
                self.assertEqual(json.loads(self.file.read_text())['home'], 'picture')
                raise OSError(28, 'No space')

        with mock.patch.object(self.program, 'sync_folder', side_effect=fail_after_rename):
            code, _, error = self.run_main('set', 'home', 'picture')
        self.assertEqual(code, 1)
        self.assertIn('could not be confirmed', error)
        self.assertEqual(self.shows(), [])

    def test_only_an_explicit_pick_can_replace_a_dangling_settings_link(self):
        self.file.parent.mkdir(parents=True)
        self.file.symlink_to('absent')
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertFalse(self.program.set_value('home', 'picture', self.file, replay=True))
            self.assertEqual(self.file.readlink(), pathlib.Path('absent'))
            self.assertTrue(self.program.set_value('home', 'picture', self.file))
        self.assertFalse(self.file.is_symlink())
        self.assertEqual(json.loads(self.file.read_bytes())['home'], 'picture')

    def test_a_missing_aresos_level_still_saves(self):
        self.program.LEVEL = str(self.folder / 'missing')
        code, _, err = self.run_main('set', 'indicator-size', 'small')
        self.assertEqual(code, 0)
        self.assertIn('the plate could not be shown', err)
        self.assertEqual(self.get()[0]['indicator-size'], 'small')


class WriterLockTest(SettingsCase):
    def test_simultaneous_writers_merge_after_a_clean_or_missing_read(self):
        for existing in (True, False):
            with self.subTest(existing=existing):
                self.file.parent.mkdir(parents=True, exist_ok=True)
                self.file.unlink(missing_ok=True)
                expected = {'version': 1, 'home': 'picture', 'picture': 'black', 'look': 'A'}
                if existing:
                    expected['indicator-place'] = 'bottom'
                    self.file.write_text('{"version":1,"indicator-place":"bottom"}')
                first_read, release, second_attempt = (threading.Event() for _ in range(3))
                read, flock = self.program.chosen, fcntl.flock

                def paused_read(file):
                    result = read(file)
                    if not first_read.is_set():
                        first_read.set()
                        self.assertTrue(release.wait(3))
                    return result

                def contend(fd, flags):
                    try:
                        return flock(fd, flags)
                    except BlockingIOError:
                        second_attempt.set()
                        raise

                def other():
                    try:
                        self.program.set_value('look', 'A', self.file)
                    finally:
                        second_attempt.set()

                with mock.patch.object(self.program, 'chosen', paused_read), mock.patch.object(fcntl, 'flock', contend), \
                        concurrent.futures.ThreadPoolExecutor(2) as pool:
                    first = pool.submit(self.program.set_value, 'home', 'picture', self.file)
                    self.assertTrue(first_read.wait(3))
                    second = pool.submit(other)
                    try:
                        self.assertTrue(second_attempt.wait(3))
                    finally:
                        release.set()
                    first.result()
                    second.result()
                self.assertEqual(json.loads(self.file.read_bytes()), expected)

    def test_busy_command_stops_at_five_seconds_without_reading(self):
        self.file.parent.mkdir(parents=True)
        fd = os.open(self.file.parent, os.O_DIRECTORY)
        self.addCleanup(os.close, fd)
        fcntl.flock(fd, fcntl.LOCK_EX)
        now = [0.0]
        def advance(delay):
            now[0] += delay

        with mock.patch.object(self.program.time, 'monotonic', side_effect=lambda: now[0]), \
                mock.patch.object(self.program.time, 'sleep', side_effect=advance), \
                mock.patch.object(self.program, 'chosen', side_effect=AssertionError('unlocked read')):
            code, out, err = self.run_main('set', 'look', 'A')
        self.assertEqual((now[0], code, out), (5, 1, ''))
        self.assertIn('another change is still being saved', err.lower())
        self.assertFalse(self.file.exists())

    def test_writer_death_before_rename_leaves_old_settings_and_releases_lock(self):
        self.file.parent.mkdir(parents=True)
        old = b'{"version":1,"look":"C"}'
        self.file.write_bytes(old)
        pid = os.fork()
        if pid == 0:
            try:
                with mock.patch.object(os, 'replace', side_effect=lambda *_: os._exit(23)):
                    self.program.set_value('home', 'picture', self.file)
            finally:
                os._exit(2)
        self.assertEqual(os.waitstatus_to_exitcode(os.waitpid(pid, 0)[1]), 23)
        self.assertEqual(self.file.read_bytes(), old)
        self.program.set_value('home', 'picture', self.file, wait=0)
        self.assertEqual(json.loads(self.file.read_bytes())['look'], 'C')


class KeeperPickTest(KeeperCase):
    def setUp(self):
        super().setUp()
        self.switch.touch()

    def test_absence_of_each_proof_old_login_and_reused_pid(self):
        for case in ('no note', 'old login', 'reused pid', 'foreign labwc', 'listener', 'game', 'unknown lock'):
            with self.subTest(case=case), contextlib.ExitStack() as stack:
                self.note.write_text(json.dumps(self.login))
                if case == 'no note':
                    self.note.unlink()
                elif case == 'old login':
                    self.note.write_text('{"pid":76,"ticks":123}')
                elif case == 'reused pid':
                    self.note.write_text('{"pid":77,"ticks":122}')
                elif case == 'foreign labwc':
                    g = self.desktop['labwc_identity'].__globals__
                    stack.enter_context(mock.patch.dict(g, labwc_problem=lambda *args: 'another runtime folder'))
                elif case == 'unknown lock':
                    lock = pathlib.Path(self.paths.jvm_lock)
                    lock.unlink(missing_ok=True)
                    lock.mkdir()
                    stack.callback(lock.rmdir)
                elif case == 'listener':
                    # The socket appeared after the command first found no listener.
                    sock = stack.enter_context(socket.socket(socket.AF_UNIX))
                    sock.bind(self.paths.socket)
                    sock.listen()
                    stack.callback(os.unlink, self.paths.socket)
                    stack.enter_context(mock.patch.dict(self.desktop, request=mock.Mock(
                        side_effect=self.desktop['NoSupervisor']())))
                else:
                    fd = self.desktop['take_desktop_lock'](self.paths)
                    stack.callback(os.close, fd)
                for style in ('picture', 'minecraft'):
                    code, _, err = self.run_main('set', 'home', style)
                    self.assertEqual(code, 1)
                    self.assertIn('could not be confirmed', err)
                    self.assertFalse(self.file.exists())

    def test_client_asks_without_lock_and_reports_the_pick_even_when_game_status_differs(self):
        for style, action in [('picture', 'off'), ('minecraft', 'on')]:
            for pick, ok, code in [('pending', False, 0), ('saved', False, 0), ('unchanged', False, 1)]:
                with self.subTest(style=style, pick=pick):
                    def answer(paths, message, timeout):
                        expected = dict(op='world', action=action)
                        if action == 'off':
                            expected['style'] = style
                        self.assertEqual(message, expected)
                        with self.program.settings_lock(self.file, 0):
                            return dict(ok=ok, pick=pick, message='Supervisor answer.')
                    with mock.patch.dict(self.desktop, request=answer):
                        rc, out, err = self.run_main('set', 'home', style)
                    self.assertEqual((rc, out + err), (code, f'{pick}: Supervisor answer.\n'))
                    self.assertFalse(self.file.exists())

    def test_visible_closed_record_must_be_durable_before_the_way_out(self):
        state = pathlib.Path(self.paths.state_file)
        state.parent.mkdir(parents=True)
        state.write_text('{"schema":1,"stop":{"open":false,"launch":"old-game","style":"picture","save":"saved"}}')
        sidecar = pathlib.Path(self.paths.keeper_pick)
        sidecar.write_text('{"launch":"old-game","home":"picture"}')
        real_sync = os.fsync

        def fail_state_sync(fd):
            if os.readlink(f'/proc/self/fd/{fd}') == self.paths.state_dir:
                raise OSError('close rename was never synced')
            real_sync(fd)

        with mock.patch.object(os, 'fsync', fail_state_sync):
            self.assertEqual(self.run_main('set', 'home', 'minecraft')[0], 1)
        self.assertFalse(self.file.exists())
        self.assertTrue(sidecar.exists())
        self.assertEqual(self.run_main('set', 'home', 'minecraft')[0], 0)
        self.assertEqual(json.loads(self.file.read_bytes())['home'], 'minecraft')
        self.assertFalse(sidecar.exists())

    def test_keeper_write_failure_before_confirmation_only_promises_a_conditional_replay(self):
        self.switch.touch()
        state = pathlib.Path(self.paths.state_file)
        state.parent.mkdir(parents=True)
        state.write_text('{"schema":1,"stop":{"open":true,"launch":"old-game","style":"picture","save":null}}')
        with mock.patch.object(self.program, 'write', side_effect=OSError('settings rename failed')):
            code, out, err = self.run_main('set', 'home', 'picture')
        self.assertEqual((code, err), (0, ''))
        self.assertTrue(out.startswith('pending:'), out)
        self.assertIn('power', out.lower())
        self.assertIn('aresos-settings get', out)
        self.assertFalse(self.file.exists())
        self.assertEqual(json.loads(pathlib.Path(self.paths.keeper_pick).read_bytes()),
                         dict(launch='old-game', home='picture'))

    def test_keeper_rename_with_failed_directory_sync_has_a_replay(self):
        state = pathlib.Path(self.paths.state_file)
        state.parent.mkdir(parents=True)
        state.write_text('{"schema":1,"stop":{"open":true,"launch":"old-game","style":"picture","save":"saved"}}')
        sidecar = pathlib.Path(self.paths.keeper_pick)
        sync = os.fsync
        def fail(fd):
            if sidecar.exists() and os.readlink(f'/proc/self/fd/{fd}') == self.paths.state_dir:
                raise OSError('keeper directory sync failed')
            sync(fd)
        with mock.patch.object(os, 'fsync', fail):
            code, out, err = self.run_main('set', 'home', 'minecraft')
        self.assertEqual((code, err), (0, ''))
        self.assertTrue(out.startswith('pending:'))
        self.assertIn('aresos-settings get', out)
        self.assertFalse(self.file.exists())
        self.assertEqual(json.loads(sidecar.read_bytes()), dict(launch='old-game', home='minecraft'))

    def test_unconfirmed_write_forwards_the_reason_without_recovery(self):
        reply = dict(ok=False, pick=None, message='The settings write could not be confirmed. Repeat world on.')
        with mock.patch.dict(self.desktop, request=mock.Mock(return_value=reply)):
            code, out, err = self.run_main('set', 'home', 'minecraft')
        self.assertEqual((code, out), (1, ''))
        self.assertIn(reply['message'], err)
        self.assertFalse(self.file.exists())

    def test_failed_start_before_or_after_listen_keeps_recovery_working(self):
        supervise = self.desktop['supervise']
        for stage in ('listen', 'watch_signals'):
            with self.subTest(stage=stage):
                loop = mock.Mock()
                failure = OSError(stage)
                if stage == 'listen':
                    loop.side_effect = failure
                else:
                    loop.return_value.watch_signals.side_effect = failure
                with mock.patch.dict(supervise.__globals__, Loop=loop, setup_logging=mock.Mock()):
                    with self.assertRaisesRegex(OSError, stage):
                        supervise(self.paths)
                self.assertEqual(self.run_main('set', 'home', 'picture')[0], 0)
                self.assertEqual(json.loads(self.file.read_bytes())['home'], 'picture')

    def test_full_listener_queue_is_occupied_under_startup_lock(self):
        supervise = self.desktop['supervise']
        pathlib.Path(self.paths.socket).touch()
        probe = mock.MagicMock()
        probe.__enter__.return_value = probe
        def full(path):
            self.assertEqual(path, self.paths.socket)
            probe.setblocking.assert_called_once_with(False)
            with self.assertRaises(BlockingIOError), self.desktop['keeper_lock'](self.paths, wait=False):
                pass
            raise BlockingIOError()
        probe.connect.side_effect = full
        with mock.patch.object(socket, 'socket', return_value=probe), mock.patch.dict(
                supervise.__globals__, setup_logging=mock.Mock()):
            with self.assertRaisesRegex(SystemExit, 'already running'):
                supervise(self.paths)
        self.assertTrue(pathlib.Path(self.paths.socket).exists())
        self.assertTrue(self.note.exists())
        with self.desktop['keeper_lock'](self.paths, wait=False):
            pass

    def test_runtime_lock_deadline_precedes_loading_supervisor_state(self):
        supervise = self.desktop['supervise']
        clock = supervise.__globals__['time']
        now = [0.]
        def contend(fd, flags):
            self.assertTrue(flags & fcntl.LOCK_NB)
            raise BlockingIOError()
        def sleep(delay):
            now[0] += delay
        with mock.patch.object(fcntl, 'flock', contend), mock.patch.object(clock, 'monotonic', lambda: now[0]), \
                mock.patch.object(clock, 'sleep', sleep), mock.patch.dict(supervise.__globals__, Loop=mock.Mock()) as g:
            with self.assertRaises(TimeoutError):
                supervise(self.paths)
            g['Loop'].assert_not_called()
        self.assertEqual(now[0], 10)
        self.assertTrue(self.note.exists())

    def test_direct_supervisor_start_waits_for_the_way_out_before_loading_state(self):
        self.switch.touch()
        self.file.parent.mkdir(parents=True)
        self.file.write_text('{"version":1,"home":"minecraft"}')
        g = self.desktop['supervise'].__globals__
        startup = threading.Event()
        loaded = threading.Event()
        observed = []
        real_flock = fcntl.flock

        def lock(fd, flags):
            if flags & fcntl.LOCK_EX and os.readlink(f'/proc/self/fd/{fd}') == self.paths.run_dir:
                startup.set()
            return real_flock(fd, flags)

        def loop(paths):
            observed.append((self.note.exists(), json.loads(self.file.read_bytes())['home']))
            loaded.set()
            return mock.Mock()

        with concurrent.futures.ThreadPoolExecutor(1) as pool:
            def probe(_):
                # The next supervisor appears just as recovery sees that nothing is listening.
                started = pool.submit(self.desktop['main'], ['supervise'])
                futures.append(started)
                self.assertTrue(startup.wait(2) or loaded.is_set())
                seen_before_recovery_write.append(loaded.is_set())
                raise ConnectionRefusedError()

            futures, seen_before_recovery_write = [], []
            sock = mock.MagicMock()
            sock.__enter__.return_value.connect.side_effect = probe
            with mock.patch.dict(self.desktop, request=mock.Mock(side_effect=self.desktop['NoSupervisor']())), \
                    mock.patch.dict(g, WORLD_SWITCH=self.switch, Loop=loop, setup_logging=mock.Mock()), \
                    mock.patch.object(fcntl, 'flock', lock), mock.patch.object(socket, 'socket', return_value=sock):
                code, out, err = self.run_main('set', 'home', 'picture')
                self.assertEqual(futures[0].result(timeout=3), 0)
        self.assertEqual((code, err), (0, ''))
        self.assertTrue(out.startswith('saved:'), out)
        self.assertEqual((seen_before_recovery_write, observed), ([False], [(True, 'picture')]))

    def test_command_sends_one_world_request_over_the_socket(self):
        with socket.socket(socket.AF_UNIX) as server, concurrent.futures.ThreadPoolExecutor(1) as pool:
            server.bind(self.paths.socket)
            server.listen()
            server.settimeout(3)

            def supervisor():
                conn, _ = server.accept()
                with conn, conn.makefile('rb') as stream:
                    conn.settimeout(3)
                    message = json.loads(stream.readline())
                    with self.program.settings_lock(self.file, 0):
                        conn.sendall(b'{"ok":false,"pick":"pending","message":"Waiting for Minecraft."}\n')
                    return message

            received = pool.submit(supervisor)
            self.assertEqual(self.run_main('set', 'home', 'picture'), (0, 'pending: Waiting for Minecraft.\n', ''))
            self.assertEqual(received.result(), dict(op='world', action='off', style='picture'))
        self.assertFalse(self.file.exists())

    def test_connected_but_late_lost_or_invalid_reply_never_uses_the_note(self):
        for answer in (TimeoutError(), ConnectionResetError(), None, {}, dict(ok=True)):
            with self.subTest(answer=answer):
                request = mock.Mock(side_effect=answer) if isinstance(answer, Exception) else mock.Mock(return_value=answer)
                with mock.patch.dict(self.desktop, request=request):
                    code, out, err = self.run_main('set', 'home', 'picture')
                self.assertEqual((code, out), (1, ''))
                self.assertIn('could not be confirmed', err)
                self.assertFalse(self.file.exists())

    def test_keeper_preserves_login_note_at_spawn_and_offers_both_commands_only_on_switched_images(self):
        session = self.desktop['session']
        g = session.__globals__
        for switched, gave_up in ((True, True), (True, False), (False, False)):
            with self.subTest(switched=switched, gave_up=gave_up), contextlib.ExitStack() as stack:
                if not switched:
                    self.switch.unlink()
                if gave_up:
                    self.note.write_text(json.dumps(self.login))
                else:
                    self.note.unlink(missing_ok=True)
                starts = []
                terminals = []
                def spawn(command, **kwargs):
                    if 'supervise' in command:
                        self.assertEqual(self.note.exists(), gave_up)
                        starts.append(command)
                        return mock.Mock(wait=mock.Mock(return_value=1))
                    terminals.append(pathlib.Path(self.paths.view_text).read_text())
                    if switched:
                        self.assertEqual(json.loads(self.note.read_bytes()), self.login)
                    return mock.Mock()
                stack.enter_context(mock.patch.dict(g, WORLD_SWITCH=self.switch, setup_logging=mock.Mock()))
                stack.enter_context(mock.patch.object(g['subprocess'], 'Popen', spawn))
                stack.enter_context(mock.patch.object(g['signal'], 'signal'))
                stack.enter_context(mock.patch.object(g['time'], 'sleep'))
                self.assertEqual(session(self.paths), 1)
                self.assertEqual((len(starts), len(terminals)), (5, 1))
                for style in ('picture', 'minecraft'):
                    self.assertEqual(f'/usr/libexec/aresos-settings set home {style}' in terminals[0], switched)


class AtomicWriteTest(SettingsCase):
    def setUp(self):
        super().setUp()
        self.file.parent.mkdir(parents=True)
        self.original = '{"version": 1, "look": "A"}\n'
        self.file.write_text(self.original)

    def assert_untouched(self):
        self.assertEqual(self.file.read_text(), self.original)
        self.assertEqual([path.name for path in self.file.parent.iterdir()], ['settings.json'])

    def test_an_ordinary_file_is_flushed_and_renamed_into_place(self):
        self.switch.touch()
        events = []
        real_replace, real_fsync = os.replace, os.fsync

        def replace(source, target):
            self.assertEqual(self.file.read_text(), self.original)
            events.append(('rename', pathlib.Path(source).parent, pathlib.Path(target)))
            return real_replace(source, target)

        def fsync(fd):
            events.append('folder sync' if stat.S_ISDIR(os.fstat(fd).st_mode) else 'file sync')
            return real_fsync(fd)

        with mock.patch.object(self.program.os, 'replace', replace), \
                mock.patch.object(self.program.os, 'fsync', fsync):
            self.assertEqual(self.run_main('set', 'look', 'C')[0], 0)
        self.assertEqual(events, ['file sync', ('rename', self.file.parent, self.file), 'folder sync'])
        self.assertEqual(json.loads(self.file.read_text()), {'version': 1, 'look': 'C'})

    def test_a_failed_rename_keeps_the_old_file_and_leaves_no_temporary(self):
        with mock.patch.object(self.program.os, 'replace', side_effect=OSError(28, 'No space left on device')):
            code, _, err = self.run_main('set', 'look', 'B')
        self.assertEqual(code, 1)
        self.assertIn('could not save look', err)
        self.assert_untouched()

    def test_a_failure_while_writing_keeps_the_old_file(self):
        with mock.patch.object(self.program.json, 'dump', side_effect=OSError(5, 'Input/output error')):
            self.assertEqual(self.run_main('set', 'indicator-size', 'large')[0], 1)
        self.assert_untouched()
        self.assertEqual(self.shows(), [])


class OwnershipTest(unittest.TestCase):
    def test_no_other_program_reads_the_settings_file(self):
        # The defaults live in aresos-settings alone; everyone else asks it.
        readers = [path.relative_to(ROOT) for path in (ROOT / 'os/config').rglob('*')
                   if path.is_file() and path.name != 'aresos-settings' and '__pycache__' not in path.parts
                   and b'settings.json' in path.read_bytes()]
        self.assertEqual(readers, [])
        self.assertNotIn('indicator-', (ROOT / 'os/config/usr/libexec/aresos-level').read_text())

    def test_home_switch_is_the_marker_installed_for_the_picture_boots(self):
        boot = (ROOT / 'os/ci/overlay/world-switch.sh').read_text()
        switch = load_program().WORLD_SWITCH
        switch_path = pathlib.PurePosixPath(switch)
        self.assertIn(f'source_dir={switch_path.parent}', boot)
        self.assertIn(f'switch="$copy_dir/{switch_path.name}"', boot)
        # The supervisor looks for the same marker without running this program.
        self.assertIn(f"\nWORLD_SWITCH = '{switch}'", (ROOT / 'os/config/usr/libexec/aresos-desktop').read_text())

    def test_get_runs_as_a_command(self):
        with tempfile.TemporaryDirectory() as home:
            result = subprocess.run([str(PROGRAM), 'get'], capture_output=True, text=True, timeout=30,
                                    env={'HOME': home, 'PATH': '/usr/bin:/bin'})
            self.assertEqual((result.returncode, json.loads(result.stdout), result.stderr), (0, PUBLISHED, ''))
            self.assertEqual(os.listdir(home), [])

    def test_get_matches_the_image_check_verbatim(self):
        script = (ROOT / 'os/ci/image-checks.sh').read_text()
        expected = re.search(r"""^test "\$settings" = '([^'\n]+)'$""", script, re.MULTILINE)
        self.assertIsNotNone(expected, 'Missing the settings output check in image-checks.sh')
        with tempfile.TemporaryDirectory() as scratch:
            home = pathlib.Path(scratch) / 'nonexistent'
            result = subprocess.run([str(PROGRAM), 'get'], capture_output=True, text=True, timeout=30,
                                    env={'HOME': str(home), 'PATH': '/usr/bin'})
            self.assertEqual((result.returncode, result.stdout.rstrip('\n'), result.stderr),
                             (0, expected[1], ''))
            self.assertFalse(home.exists())


class CommandInSandboxTest(unittest.TestCase):
    def setUp(self):
        problem = sandbox.unavailable()
        if problem:
            if os.environ.get('GITHUB_ACTIONS') == 'true':
                self.fail(problem)
            self.skipTest(problem)

    def box(self, **options):
        box = Sandbox(**options)
        self.addCleanup(box.close)
        return box

    def test_set_shows_the_plate_once_through_aresos_level(self):
        box = self.box(level='stand-in')
        result = box.run('S=/usr/libexec/aresos-settings\n'
                         '$S set indicator-size large; echo "rc=$?"; $S set look A; echo "rc=$?"\n'
                         '$S set indicator-place bottom; echo "rc=$?"; $S set look Z; echo "rc=$?"; $S get\n')
        self.assertEqual(result.returncode, 0, result.stderr)
        lines = result.stdout.splitlines()
        self.assertEqual(lines[:4], ['rc=0', 'rc=0', 'rc=0', 'rc=2'])
        self.assertEqual(json.loads(lines[4]),
                         dict(PUBLISHED, **{'indicator-place': 'bottom', 'indicator-size': 'large', 'look': 'A'}))
        self.assertEqual((box.state_dir / 'level.log').read_text().splitlines(), ['show-volume', 'show-volume'])
        self.assertEqual(json.loads((box.home / '.config/aresos/settings.json').read_text()),
                         {'version': 1, 'indicator-place': 'bottom', 'indicator-size': 'large', 'look': 'A'})

    def test_set_tells_the_indicator_the_current_volume(self):
        box = self.box(indicator='crash', sink={'volume': 0.55, 'mute': True})
        result = box.run('/usr/libexec/aresos-settings set indicator-place bottom; echo "rc=$?"; settle\n')
        self.assertEqual(result.stdout.split(), ['rc=0'], result.stderr)
        self.assertEqual([row['argv'] for row in box.events('start')], [['1', 'show-volume', '55 muted']])
        self.assertEqual(box.state()['sink'], {'volume': 0.55, 'mute': True})
        self.assertEqual(box.calls(), ['/usr/bin/wpctl get-volume @DEFAULT_AUDIO_SINK@'])


if __name__ == '__main__':
    unittest.main()
