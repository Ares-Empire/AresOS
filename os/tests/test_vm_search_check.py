"""Package 366, part G: the VM's Super check and the recovery key's wait (os/ci/overlay/checks.py and os/ci/vm.py).

The VM runs only in CI. Here: the guest's line counting and its three answers to a Super, the wait for the home's
end, and the order of the host's keys and requests."""
import json
import pathlib
import sys
import tempfile
import unittest
from unittest import mock

ROOT = pathlib.Path(__file__).resolve().parents[2]
CI = ROOT / 'os/ci'


class SuperCheckTest(unittest.TestCase):
    def setUp(self):
        paths = [str(CI), str(CI / 'overlay')]
        sys.path[:0] = paths
        self.addCleanup(lambda: [sys.path.remove(path) for path in paths])
        import checks
        self.checks = checks
        self.state = pathlib.Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(mock.patch.object(checks, 'ARES_STATE', self.state))
        self.enterContext(mock.patch.object(checks, 'DESKTOP_RUNTIME', self.state / 'no-runtime.json'))
        self.enterContext(mock.patch.object(checks, 'SUPER_WAIT', 0.3))
        self.enterContext(mock.patch.object(checks, 'HOME_END_WAIT', 0.3))

    def log(self, name, *messages):
        with (self.state / name).open('a') as log:
            for message in messages:
                log.write(f'2026-11-30 10:00:00,000 INFO {message}\n')

    def test_lines_count_once_for_the_message_they_end_with(self):
        self.log('shell.log', 'Super: asked the native search', 'Super: asked the native search again, which has the keyboard',
                 'Super: the native search has the keyboard', 'Super ignored: its world is not ready',
                 "Super ignored: the world's search is unavailable in this session state",
                 'Super: the native search closed')
        self.log('desktop.log', 'search (Super): signalled the helper',
                 'search (Super): no live, acknowledged helper could be signalled')
        self.assertEqual(self.checks.super_lines(), dict(signalled=1, **{'not signalled': 1}, asked=1, keyboard=1,
                                                         closed=1, ignored=2))

    def test_no_logs_count_nothing(self):
        self.assertEqual(set(self.checks.super_lines().values()), {0})

    def opened(self):
        return self.checks.super_opened(dict(lines=self.checks.super_lines()))

    def test_super_opens_the_native_search(self):
        before = self.checks.super_lines()
        self.log('desktop.log', 'search (Super): signalled the helper')
        self.log('shell.log', 'Super: asked the native search', 'Super: the native search did not answer within 1 s',
                 'Super: the native search has the keyboard')
        result = self.checks.super_opened(dict(lines=before))
        self.assertEqual((result['returncode'], result['opened']), (0, True))
        self.assertEqual(result['lines']['keyboard'], 1)

    def test_super_is_pressed_again_while_the_helper_or_the_view_was_not_ready(self):
        before = self.checks.super_lines()
        self.log('desktop.log', 'search (Super): no live, acknowledged helper could be signalled')
        result = self.checks.super_opened(dict(lines=before))
        self.assertEqual((result['returncode'], result['opened']), (0, False))
        self.log('desktop.log', 'search (Super): signalled the helper')
        self.log('shell.log', "Super ignored: the world's search is unavailable in this session state")
        result = self.checks.super_opened(dict(lines=result['lines']))
        self.assertEqual((result['returncode'], result['opened']), (0, False))

    def test_an_asked_search_that_never_takes_the_keyboard_fails(self):
        before = self.checks.super_lines()
        self.log('desktop.log', 'search (Super): signalled the helper')
        self.log('shell.log', 'Super: asked the native search')
        with self.assertRaises(AssertionError):
            self.checks.super_opened(dict(lines=before))

    def test_super_that_never_reaches_the_supervisor_fails(self):
        with self.assertRaises(AssertionError):
            self.opened()

    def test_escape_closes_and_the_home_stays_the_same_process(self):
        before = self.checks.super_lines()
        self.log('shell.log', 'Super: the native search closed')
        self.log('desktop.log', 'the native home ended (signal 9); retry in 2 s')
        with mock.patch.object(self.checks, 'process_identity', return_value=(b'cmd', '42')):
            result = self.checks.super_closed(dict(lines=before, pid=7, started='42'))
            self.assertEqual((result['returncode'], result['home_ends']), (0, 1))
            with self.assertRaises(AssertionError):
                self.checks.super_closed(dict(lines=before, pid=7, started='41'))
        with mock.patch.object(self.checks, 'process_identity', return_value=None), self.assertRaises(AssertionError):
            self.checks.super_closed(dict(lines=before, pid=7, started='42'))

    def test_the_recovery_key_waits_for_a_new_home_end(self):
        self.log('desktop.log', 'the native home ended (signal 9); retry in 2 s')
        with self.assertRaises(AssertionError):
            self.checks.recovery_key_ended_the_home(1)
        with self.assertRaises(AssertionError):
            self.checks.recovery_key_ended_the_home(None)
        self.log('desktop.log', 'the native home ended (signal 9); retry in 2 s')
        self.assertEqual(self.checks.recovery_key_ended_the_home(1), dict(home_ends_before=1, home_ends=2))

    def test_no_credential_reaches_a_failure(self):
        runtime = self.state / 'no-runtime.json'
        runtime.write_text(json.dumps(dict(nonce='fixture-nonce-value', view_token='fixture-token-value')))
        self.log('shell.log', 'fixture-token-value')
        with self.assertRaises(AssertionError) as failure:
            self.opened()
        self.assertEqual(str(failure.exception), 'shell.log contains a desktop credential')


class HostOrderTest(unittest.TestCase):
    def test_keys_and_requests_in_order(self):
        vm = (CI / 'vm.py').read_text()
        steps = ["request('power-events')", "request('native-home')", "keys(['meta_l'])",
                 "request('super-open', lines=lines)", "screenshot('aresos-search.png')", "keys(['esc'])",
                 "request('super-closed', lines=lines, pid=home['pid'], started=home['started'])",
                 "keys(['ctrl', 'meta_l', 'esc'])", "request('shortcut', home_ends=closed['home_ends'])",
                 "request('cover')"]
        places = [vm.index(step) for step in steps]
        self.assertEqual(places, sorted(places))
        self.assertEqual(vm.count("keys(['ctrl', 'meta_l', 'esc'])"), 1)

    def test_the_shortcut_waits_for_the_home_end_before_the_home_wait(self):
        checks = (CI / 'overlay/checks.py').read_text()
        shortcut = checks[checks.index("    if action == 'shortcut':"):]
        places = [shortcut.index(step) for step in ("shortcut_reached_the_supervisor()",
                                                    "recovery_key_ended_the_home(request.get('home_ends'))",
                                                    "result['desktop'] = desktop_session()")]
        self.assertEqual(places, sorted(places))
        for action in ('native-home', 'super-open', 'super-closed'):
            self.assertIn(f"    if action == '{action}':\n", checks)


if __name__ == '__main__':
    unittest.main()
