"""Package 371: aresos-prism-start, what waits for the internet in front of Prism, and how the supervisor uses it.

The script runs as a private copy whose only change is the path of nmcli, with stand-ins for nmcli and for Prism. The
real 10 s limit is kept: the starts that run into it run side by side. The real supervisor loop around the script is in
test_aresos_desktop (LoopTest).
"""
import contextlib
import json
import os
import pathlib
import re
import shutil
import signal
import stat
import subprocess
import tempfile
import textwrap
import time
import unittest
from unittest import mock

import test_aresos_desktop as base
import test_aresos_guardian as guardian

desktop = base.desktop
SCRIPT = base.CONFIG / 'usr/libexec/aresos-prism-start'
NMCLI = '/usr/bin/nmcli'
VARIABLE = 'ARESOS_PRISM_OFFLINE_NAME'
NAME = 'Some_Player_9'
ARGUMENTS = ['--launch', 'AresDesktop', '--world', 'a world  with spaces', '', '*', '$HOME']
LIMIT = 10.0

# Stands in for Prism: what it was started with, and when. The environment is the one it was given: where the locale is
# missing (as on the hosted runner), Python adds LC_CTYPE to its own.
COMMAND = textwrap.dedent('''\
    #!/usr/bin/python3
    import json, os, sys, time
    with open('/proc/self/environ', 'rb') as source:
        given = dict(os.fsdecode(entry).split('=', 1) for entry in source.read().split(b'\\0') if entry)
    facts = dict(pid=os.getpid(), argv=sys.argv[1:], env=given, at=time.monotonic())
    with open(sys.argv[0] + '.part', 'w') as output:
        json.dump(facts, output)
    os.rename(sys.argv[0] + '.part', sys.argv[0] + '.ran')
''')
# Each stand-in for nmcli notes that it was asked. ANSWER answers with the file `answer`, as nmcli does in plain words:
# only for the exact question and only untranslated. Each also leaves its environment, which is the whole wait's.
# The rename keeps that file whole: the limit kills a stand-in at any moment, also between emptying and writing it.
NOTED = 'env > "$0.env.part" && mv "$0.env.part" "$0.env"\n'
ANSWER = NOTED + 'echo x >> "$0.asked"\n[ "$LC_ALL $*" = "C -g CONNECTIVITY general status" ] || exit 2\ncat "$0.answer"\n'
HANGS = NOTED + 'echo x >> "$0.asked"\ntrap "" TERM INT HUP\nwhile :; do sleep 60; done\n'
FAILS = NOTED + 'echo x >> "$0.asked"\necho "Error: NetworkManager is not running." >&2\nexit 8\n'
FAILS_WITH_FULL = NOTED + 'echo x >> "$0.asked"\necho full\nexit 8\n'
MISSING = None


def members(session):
    """The live processes of a session (the script is started as the leader of its own, as the supervisor does)."""
    found = {}
    for entry in pathlib.Path('/proc').iterdir():
        if entry.name.isdigit():
            try:
                state, _, _, sid = (entry / 'stat').read_text().rsplit(')', 1)[1].split()[:4]
                if int(sid) == session and state != 'Z':
                    found[int(entry.name)] = (entry / 'cmdline').read_bytes()
            except OSError:
                continue
    return found


class Start:
    """One start: its own folder with the script's copy, nmcli's and Prism's stand-ins."""

    def __init__(self, test, nmcli, answer='', name=None, arguments=ARGUMENTS, restore_signals=True, **inherited):
        folder = tempfile.TemporaryDirectory()
        test.addCleanup(folder.cleanup)
        root = pathlib.Path(folder.name)
        self.nmcli, self.command = root / 'nmcli', root / 'prism'
        if nmcli is not MISSING:
            self.nmcli.write_text('#!/bin/sh\n' + nmcli)
            self.answer(answer)
        source = SCRIPT.read_text()
        test.assertEqual(source.count(NMCLI), 1)
        (root / 'start').write_text(source.replace(NMCLI, str(self.nmcli)))
        self.command.write_text(COMMAND)
        for path in root.iterdir():
            path.chmod(0o755)
        self.env = {'PATH': '/usr/bin:/bin', 'LANG': 'de_DE.UTF-8', 'KEPT': 'a b'}
        self.given = dict(self.env, **inherited)
        env = dict(self.given) if name is None else dict(self.given, **{VARIABLE: name})
        self.began = time.monotonic()
        self.process = subprocess.Popen([str(root / 'start'), str(self.command), *arguments], env=env,
                                        stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                        start_new_session=True, restore_signals=restore_signals)
        test.addCleanup(self.end)

    def answer(self, text):
        part = pathlib.Path(f'{self.nmcli}.part')
        part.write_text(text + '\n')
        part.rename(f'{self.nmcli}.answer')

    def asked(self):
        path = pathlib.Path(f'{self.nmcli}.asked')
        return len(path.read_text().splitlines()) if path.exists() else 0

    def wait_until_asked(self):
        deadline = time.monotonic() + 5
        while not self.asked():
            assert time.monotonic() < deadline, 'nmcli was never asked'
            time.sleep(0.01)

    def ran(self):
        path = pathlib.Path(f'{self.command}.ran')
        return json.loads(path.read_text()) if path.exists() else None

    def finish(self):
        """(what the command saw, the output, the seconds until the command ran) once everything has ended, within twice
        the limit of the start."""
        output, _ = self.process.communicate(timeout=max(0.1, self.began + 2 * LIMIT - time.monotonic()))
        facts = self.ran()
        return facts, output.decode(), None if facts is None else facts['at'] - self.began

    def end(self):
        for pid in members(self.process.pid):
            try:
                os.kill(pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
        self.process.wait(5)
        self.process.stdout.close()


@unittest.skipUnless(base.LINUX, 'process groups, /proc and signals')
class ScriptTest(unittest.TestCase):
    def check_command(self, start, facts, output, arguments):
        """The command is the script's own process, with these arguments and the environment without the name."""
        self.assertEqual(start.process.returncode, 0, output)
        self.assertIsNotNone(facts, output)
        self.assertEqual(facts['pid'], start.process.pid)
        self.assertEqual(facts['argv'], arguments)
        env = {key: value for key, value in facts['env'].items() if key not in ('PWD', 'OLDPWD', 'SHLVL', '_')}
        self.assertEqual(env, start.env)
        self.assertNotIn(NAME, ' '.join(facts['env'].values()))
        self.assertNotIn(NAME, output)
        if start.asked():
            wait = pathlib.Path(f'{start.nmcli}.env').read_text()
            self.assertIn('LC_ALL=C\n', wait)
            self.assertNotIn(NAME, wait)
            self.assertNotIn(VARIABLE, wait)

    def said(self, output):
        """What the one line on the output says."""
        match = re.fullmatch(r'aresos-prism-start: (.+)\n', output)
        self.assertIsNotNone(match, output)
        self.assertRegex(output.encode(), desktop.PRISM_START_LINE)  # what the supervisor logs
        return match[1]

    def test_with_the_internet_the_command_runs_at_once_and_unchanged(self):
        for name in (None, NAME):
            with self.subTest(name=name):
                start = Start(self, ANSWER, 'full', name)
                facts, output, took = start.finish()
                self.check_command(start, facts, output, ARGUMENTS)
                self.assertEqual(self.said(output), 'the internet is there, starting as usual')
                self.assertLess(took, 3)
                self.assertEqual(start.asked(), 1)

    def test_the_internet_that_comes_during_the_wait_ends_it(self):
        start = Start(self, ANSWER, 'limited', NAME)
        time.sleep(1)
        self.assertIsNone(start.ran())
        start.answer('full')
        facts, output, took = start.finish()
        self.check_command(start, facts, output, ARGUMENTS)
        self.assertEqual(self.said(output), 'the internet is there, starting as usual')
        self.assertGreaterEqual(took, 1)
        self.assertLess(took, 5)

    def test_without_the_internet_every_start_goes_on_after_ten_seconds(self):
        # nmcli's other four answers, none at all, words that only hold `full`, and an nmcli that fails, is missing or
        # hangs (and ignores every signal but KILL): all side by side, each with a name and without one.
        kinds = {answer or 'nothing': (ANSWER, answer)
                 for answer in ('none', 'portal', 'limited', 'unknown', '', 'not full', 'full\nfull')}
        kinds.update({'fails': (FAILS, ''), 'fails, saying full': (FAILS_WITH_FULL, ''), 'hangs': (HANGS, ''),
                      'missing': (MISSING, '')})
        starts = [(kind, name, Start(self, *how, name=name)) for kind, how in kinds.items() for name in (None, NAME)]
        for kind, name, start in starts:
            with self.subTest(nmcli=kind, name=name):
                facts, output, took = start.finish()
                self.check_command(start, facts, output, ARGUMENTS + (['--offline', NAME] if name else []))
                self.assertEqual(self.said(output), 'no internet, starting offline' if name else
                                 'no internet and no saved offline name, starting as usual')
                self.assertGreaterEqual(took, LIMIT - 0.1)
                self.assertLess(took, LIMIT + 2)
                self.assertEqual(members(start.process.pid), {}, 'something of the wait is still there')
                if kind == 'hangs':
                    self.assertEqual(start.asked(), 1)
                elif kind != 'missing':
                    self.assertGreater(start.asked(), 15)  # about four times a second
                    self.assertLess(start.asked(), 42)

    def test_sigterm_during_the_wait_ends_all_of_it_at_once(self):
        for kind, how in (('no internet', (ANSWER, 'none')), ('hangs', (HANGS, ''))):
            for moment in ('at once', 'while it waits'):
                with self.subTest(nmcli=kind, moment=moment):
                    start = Start(self, *how, name=NAME)
                    if moment == 'while it waits':
                        start.wait_until_asked()
                        self.assertGreater(len(members(start.process.pid)), 1, 'the wait has no child to leave behind')
                    sent = time.monotonic()
                    start.process.send_signal(signal.SIGTERM)
                    # By the signal itself, as Prism ends: the supervisor then says the same about both.
                    self.assertEqual(start.process.wait(5), -signal.SIGTERM)
                    self.assertLess(time.monotonic() - sent, 1)
                    while members(start.process.pid) and time.monotonic() - sent < 1:
                        time.sleep(0.01)  # a killed process needs a moment to go
                    self.assertEqual(members(start.process.pid), {})
                    self.assertEqual(start.finish()[:2], (None, ''))

    def test_the_end_of_its_whole_scope_during_the_wait_leaves_no_prism(self):
        # A shutdown: the user manager sends SIGTERM to everything in the scope, in any order. Here the children first.
        for kind, how in (('no internet', (ANSWER, 'none')), ('hangs', (HANGS, ''))):
            with self.subTest(nmcli=kind):
                start = Start(self, *how, name=NAME)
                start.wait_until_asked()
                for pid in sorted(members(start.process.pid), reverse=True):
                    with contextlib.suppress(ProcessLookupError):
                        os.kill(pid, signal.SIGTERM)
                sent = time.monotonic()
                self.assertEqual(start.process.wait(5), -signal.SIGTERM)
                while members(start.process.pid) and time.monotonic() - sent < 1:
                    time.sleep(0.01)
                self.assertEqual(members(start.process.pid), {})
                self.assertIsNone(start.ran())

    def test_a_wait_whose_supervisor_has_ended_starts_nothing(self):
        # A logout or a crash during the wait: its supervisor is gone, and the next one starts a Prism of its own. Also
        # where SIGPIPE is ignored, as in the supervisor itself: a shell cannot undo that, so the failed write counts.
        self.assertEqual(signal.getsignal(signal.SIGPIPE), signal.SIG_IGN)
        for restored, end in ((True, -signal.SIGPIPE), (False, 1)):
            with self.subTest(sigpipe='default' if restored else 'ignored'):
                start = Start(self, ANSWER, 'none', NAME, restore_signals=restored)
                start.wait_until_asked()
                start.process.stdout.close()
                start.answer('full')
                self.assertEqual(start.process.wait(5), end)
                self.assertIsNone(start.ran())

    def test_an_inherited_variable_of_the_scripts_own_name_exports_nothing(self):
        start = Start(self, ANSWER, 'full', NAME, offline_name='not his')
        facts, output, _ = start.finish()
        self.check_command(start, facts, output, ARGUMENTS)

    def test_a_command_that_cannot_run_is_no_success(self):
        start = Start(self, ANSWER, 'none', NAME)
        start.wait_until_asked()
        start.command.unlink()
        start.answer('full')
        facts, output, _ = start.finish()
        self.assertIsNone(facts)
        # Neither 0 nor 1, so the supervisor says at once that Prism could not start (on_prism_exit).
        self.assertIn(start.process.returncode, (126, 127), output)

    def test_the_file(self):
        self.assertEqual(stat.S_IMODE(SCRIPT.stat().st_mode), 0o755)
        source = SCRIPT.read_text()
        self.assertTrue(source.startswith('#!/bin/sh\n'))
        subprocess.run(['/bin/sh', '-n', str(SCRIPT)], check=True)
        # Absolute commands only, and the limit leaves Prism most of the time the cover waits for it.
        code = '\n'.join(line for line in source.splitlines() if not line.startswith('#'))
        self.assertEqual(sorted(re.findall(r'[\w/]*\b(?:timeout|sh|nmcli|sleep)\b', code)),
                         ['/usr/bin/nmcli', '/usr/bin/sh', '/usr/bin/sleep', '/usr/bin/timeout'])
        self.assertEqual(re.findall(r'timeout -s KILL (\d+) ', source), ['10'])
        self.assertGreaterEqual(desktop.COVER_PRISM_WAIT, LIMIT + 15)
        self.assertEqual((str(SCRIPT).removeprefix(str(base.CONFIG)), VARIABLE),
                         (desktop.PRISM_START, desktop.OFFLINE_NAME_VARIABLE))


class SupervisorTest(base.Base):
    """What the supervisor starts, and what it knows about the name."""

    def setUp(self):
        super().setUp()
        desktop.provision(self.paths, self.lock)
        self.world = base.make_world(self.paths, self.lock)
        self.config = pathlib.Path(self.paths.prism_config)
        self.before = self.config.read_text()
        # A variable of this name from the session must never count.
        self.environ = {'HOME': self.paths.home, 'XDG_RUNTIME_DIR': self.paths.runtime, 'PATH': 'bin:/usr/bin',
                        'WAYLAND_DISPLAY': 'test-wayland', VARIABLE: 'Inherited_Name'}

    @contextlib.contextmanager
    def logs(self):
        with mock.patch.object(desktop.LOG, 'disabled', False), self.assertLogs(desktop.LOG, 'INFO') as logs:
            yield logs

    def save_name(self, name):
        self.config.write_text(self.before + f'LastOfflinePlayerName={name}\n')

    def check_started(self, name, hub=True):
        """The last start: (its command, its environment), with the name in the one variable or nowhere."""
        command, env = self.runner.prisms[-1]
        self.assertEqual(command[command.index('--') + 1:],
                         ['/usr/libexec/aresos-prism-start'] * hub + ['/usr/bin/prismlauncher', '--launch', 'AresDesktop']
                         + ['--world', 'AresHub'] * hub)
        self.assertEqual(env.get(VARIABLE), name)
        self.assertNotIn('Inherited_Name', [*command, *env.values()])
        if name:
            self.assertNotIn(name, ' '.join(command))
            self.assertEqual([key for key, value in env.items() if name in value], [VARIABLE])

    def test_a_start_with_a_world_gets_the_saved_name_outside_the_command(self):
        for name in ('abc', 'Some_Player_9', 'A234567890123456', '___'):
            with self.subTest(name=name):
                self.save_name(name)
                sup = self.supervisor(environ=self.environ)
                with self.logs() as logs:
                    sup.start()
                self.assertEqual(sup.state, 'STARTING')
                self.check_started(name)
                self.assertNotIn(name, '\n'.join(logs.output))
                for path in (self.paths.state_file, self.paths.runtime_file):
                    if os.path.exists(path):
                        self.assertNotIn(name, pathlib.Path(path).read_text())
                self.assertNotIn(VARIABLE, self.runner.helpers[-1][1])

    def test_no_usable_name_means_no_name(self):
        def unreadable():
            self.config.unlink()
            self.config.mkdir()
        cases = {name or 'empty': (lambda name=name: self.save_name(name)) for name in (
            '', 'ab', 'A2345678901234567', 'two words', '-dash', '--server', 'a;b', 'Pläyer', 'abc\\n', '"', '@Invalid()')}
        cases.update({'no line': lambda: self.config.write_text(self.before),
                      'another section': lambda: self.config.write_text(
                          self.before + '[Other]\nLastOfflinePlayerName=Some_Player_9\n'),
                      'not text': lambda: self.config.write_bytes(self.before.encode()
                                                                  + b'LastOfflinePlayerName=Player\xff\n'),
                      'unreadable': unreadable})
        for case, prepare in cases.items():
            with self.subTest(case):
                prepare()
                sup = self.supervisor(environ=self.environ)
                sup.start()
                self.assertEqual(sup.state, 'STARTING')
                self.check_started(None)

    def test_a_setup_start_is_prism_alone(self):
        shutil.rmtree(self.world)
        self.save_name(NAME)
        sup = self.supervisor(environ=self.environ)
        sup.start()
        self.assertEqual((sup.state, sup.reason), ('SETUP', 'setup'))
        self.check_started(None, hub=False)
        sup.request_stop('stop', lambda reply: None)  # his sign-in window is no wait
        self.assertEqual(self.runner.prisms_ended, [])

    def test_automatic_and_retried_starts_wait_too_and_read_the_name_again(self):
        sup = self.supervisor(environ=self.environ)
        sup.start()
        self.check_started(None)
        pid, env = self.run_game(sup)
        self.assertNotIn(VARIABLE, env)
        self.save_name(NAME)  # he answered Prism's question in this start
        self.end_game(sup, pid, 1)
        self.advance(desktop.BACKOFF)
        sup.tick()
        self.assertTrue(sup.launch.automatic)
        self.assertEqual(len(self.runner.prisms), 2)
        self.check_started(NAME)
        pid, _ = self.run_game(sup)
        self.end_game(sup, pid, 0)
        self.assertEqual((sup.state, sup.reason), ('RECOVERY', 'quit'))
        self.save_name('Another_Name')
        self.assertTrue(sup.retry()[0])
        self.assertEqual(len(self.runner.prisms), 3)
        self.check_started('Another_Name')

    def test_the_scripts_line_reaches_the_log_and_nothing_else_of_prisms_output_does(self):
        sup = self.supervisor(environ=self.environ)
        sup.start()
        line = 'aresos-prism-start: no internet, starting offline'
        with self.logs() as logs:
            sup.on_prism_output(f'{line}\nPrism says something\n'.encode())
            sup.on_prism_output(b'Prism: aresos-prism-start: not a line of its own\n\xff\xfe\n')
        self.assertEqual(logs.output, [f'INFO:aresos-desktop:launch {sup.launch.id}: {line}'])
        self.assertIn(b'Prism says something', sup.launch.output)


class StopDuringTheWaitTest(guardian.SessionBase):
    """The supervisor's own stop, logout and shutdown while the script waits: each ends that start. The real processes are
    in test_aresos_guardian_loop."""

    def waiting(self):
        sup, _, _ = self.session(game=False)
        self.assertEqual((sup.state, sup.launch.accepted, sup.launch.prism_exit), ('STARTING', False, None))
        self.assertIn(desktop.PRISM_START, self.runner.prisms[-1][0])
        return sup, sup.launch

    def refused(self, sup):
        ok, reply = sup.on_jvm_start(self.jvm_request())
        self.assertEqual((ok, reply['message']),
                         (False, 'AresOS is stopping, so Minecraft is not started now.'))

    def stopped(self, sup):
        (reply,) = self.stop(sup)
        self.assertEqual((reply['ok'], reply['save'], reply['close'], reply['message']),
                         (True, 'nothing', 'none', 'Nothing to stop: Minecraft is not running.'))
        self.assertEqual((sup.state, sup.reason, sup.blocked()), ('RECOVERY', 'quit', False))

    def test_a_stop_during_the_wait_ends_the_start(self):
        sup, launch = self.waiting()
        self.stopped(sup)
        self.assertEqual(self.runner.prisms_ended, [launch.prism])
        self.assertIsNone(sup.launch)
        self.assertIsNone(json.loads(pathlib.Path(self.paths.runtime_file).read_text())['launch'])
        for _ in range(40):  # past every deadline of the start that is gone
            self.advance(5)
            sup.tick()
        self.assertEqual((sup.state, sup.reason, len(self.runner.prisms)), ('RECOVERY', 'quit', 1))
        self.assertTrue(sup.retry()[0])
        self.assertEqual((sup.state, len(self.runner.prisms), len(self.runner.prisms_ended)), ('STARTING', 2, 1))

    def test_a_stop_after_the_wait_leaves_prism_alone_and_the_game_still_starts(self):
        # A known defect, older than the wait: a stop does not end a Prism that has not handed the game over. A known
        # limit until package 7.
        sup, launch = self.waiting()
        sup.on_prism_output(b'aresos-prism-start: no internet, starting offline\n')
        self.stopped(sup)
        self.assertEqual(self.runner.prisms_ended, [])
        self.run_game(sup)
        self.assertIs(sup.launch, launch)
        self.assertEqual((sup.state, len(self.runner.prisms)), ('STARTING', 1))

    def test_a_restart_during_the_wait_keeps_the_start_and_a_retry_replaces_it(self):
        sup, launch = self.waiting()
        (reply,) = self.stop(sup, 'restart')
        self.assertTrue(reply['ok'], reply)
        self.assertEqual((sup.state, self.runner.prisms_ended, len(self.runner.prisms)), ('STARTING', [], 1))
        self.assertIs(sup.launch, launch)
        self.assertTrue(sup.retry()[0])
        self.assertEqual((self.runner.prisms_ended, len(self.runner.prisms)), ([launch.prism], 2))
        self.assertNotEqual(sup.launch.id, launch.id)
        self.assertTrue(sup.launch.waiting)

    def test_a_game_that_took_the_launch_during_the_wait_is_no_wait_any_more(self):
        # A Prism that was open already: he pressed Launch there while the script waited.
        sup, launch = self.waiting()
        ok, reply = sup.on_jvm_start(self.jvm_request())
        self.assertTrue(ok, reply)
        self.runner.lock_held = True
        sup.retry()
        self.assertEqual(self.runner.prisms_ended, [])
        self.assertIs(sup.launch, launch)
        self.assertEqual(json.loads(pathlib.Path(self.paths.runtime_file).read_text())['launch'], launch.id)

    def test_a_start_whose_script_has_ended_is_not_ended_again(self):
        sup, launch = self.waiting()
        sup.on_prism_exit(127)
        self.assertEqual((sup.state, sup.reason), ('RECOVERY', 'prism_failed'))
        self.stop(sup)
        self.assertEqual(self.runner.prisms_ended, [])
        self.assertIs(sup.launch, launch)

    def test_a_full_disk_does_not_stop_the_stop(self):
        sup, launch = self.waiting()
        with mock.patch.object(sup, 'write_runtime', side_effect=OSError(28, 'No space left on device')), \
                mock.patch.object(desktop.LOG, 'error') as logged:
            self.stopped(sup)
            sup.tick()
        self.assertEqual((self.runner.prisms_ended, sup.launch, sup.stop), ([launch.prism], None, None))
        logged.assert_called_once()

    def test_a_logout_ends_the_session_and_no_game_starts_after_the_wait(self):
        sup, _ = self.waiting()
        replies = self.stop(sup, 'logout')
        self.assertEqual((self.runner.labwc_signals, replies, sup.blocked()), (1, [], True))
        self.assertEqual(len(self.runner.prisms_ended), 1)
        self.refused(sup)  # the wait ended before labwc did
        sup.on_labwc_gone()
        done = self.end(sup, 'labwc ended')
        self.assertEqual((done, replies[0]['ok'], replies[0]['message']),
                         (replies, True, 'Logged out: Minecraft was not running.'))
        self.refused(sup)
        self.assertEqual((sup.state, len(self.runner.prisms)), ('STOPPING', 1))

    def test_no_game_starts_after_a_shutdown_during_the_wait(self):
        for how in ('the shutdown guard', 'the session\'s signal'):
            with self.subTest(how):
                sup, _ = self.waiting()
                (reply,) = self.stop(sup, 'shutdown') if how == 'the shutdown guard' else self.end(sup)
                self.assertEqual((reply['ok'], reply['save'], reply['close']), (True, 'nothing', 'none'))
                self.refused(sup)
                self.assertEqual((sup.state, len(self.runner.prisms), len(self.runner.prisms_ended)), ('STOPPING', 1, 1))


if __name__ == '__main__':
    unittest.main()
