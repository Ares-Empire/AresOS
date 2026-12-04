"""The Gate 2 pass at its two boundaries. All session commands and signals in these tests are stand-ins."""
import contextlib
import copy
import importlib.util
import fcntl
import json
import pathlib
import sys
import tempfile
import unittest
from unittest import mock

ROOT = pathlib.Path(__file__).resolve().parents[2]
CI = ROOT / 'os/ci'
sys.path[:0] = [str(CI), str(CI / 'overlay')]

import world_off as guest
import world_off_host as host


BOOT1, BOOT2 = 'a' * 32, 'b' * 32
SESSION = dict(labwc=[101, 1000], keeper=[102, 1100], supervisor=[103, 1200], helper=[104, 1300],
               scope='session-1.scope')
NEW = dict(SESSION, supervisor=[203, 2200], helper=[204, 2300])
AFTER_CUT = dict(SESSION, supervisor=[303, 3200], helper=[304, 3300])
JVMS = [[400, 1500], [400, 2350], [500, 3000]]


def game_rows(boot, pid, began):
    # The identifier, UID, stream and monotonic stamp are the shapes from run 47056774965. The new
    # fixture mode adds its own JVM PID (journald's _PID can be its wrapper) and a SIGTERM marker.
    return [
        dict(_BOOT_ID=boot, SYSLOG_IDENTIFIER=host.GAME_ID, _UID='1001', _PID='3436', _STREAM_ID='5fb966e5',
             __MONOTONIC_TIMESTAMP=str(began + ix), MESSAGE=f'GUARDIAN_GAME pid={pid} {marker}')
        for ix, marker in enumerate(('started mode=world', 'hello_sent', 'save_asked id=1',
                                     'save_answered id=1', 'sigterm'))
    ]


def launcher_row(at):
    return dict(_BOOT_ID=BOOT2, SYSLOG_IDENTIFIER='aresos-ci-world-launch', _UID='1001',
                MESSAGE='WORLD_OFF_LAUNCH settings=minecraft choice=consumed', __MONOTONIC_TIMESTAMP=str(at))


def reply(state, reason=None, jvm=None):
    return dict(ok=True, labwc=True, helper=True, state=state, reason=reason, stopping=False, latched=False,
                ready=jvm is not None, jvm_pid=jvm, lifecycle=jvm is not None, home_healthy=False)


def command(message):
    return dict(returncode=0, stdout=message)


def saved_files(home='picture', choice=None, kind='stop'):
    stop = dict(open=False, kind=kind, phase='ended', save='saved', close='exited', status=143, sigterm=True,
                style='picture' if kind == 'stop' else None)
    return dict(settings=dict(version=1, home=home), desktop=dict(schema=1, choice=choice, stop=stop))


def game(boot, jvm, launcher, starts):
    return dict(boot_id=boot, jvm=jvm, status=reply('IN_WORLD', jvm=jvm[0]), lock='held',
                starts=dict(launcher=launcher, jvm=starts))


def home(session, state, files, starts):
    return dict(boot_id=BOOT2, session=session, status=state, files=files, starts=starts, home_scope='active',
                java=[], prism=[], home=dict(pid=1234, started='56', lines=dict(keyboard=0)))


def stage_results():
    armed = game(BOOT1, JVMS[0], 1, 1)
    prism = dict(count=1, rss_kib=42, processes=[dict(pid=8, rss_kib=42)])
    off = dict(boot_id=BOOT1, status=reply('OFF', 'off'), files=saved_files(), starts=armed['starts'],
               command=command(host.OFF_REPLY), jvm_gone=True, lock='free', prism=prism)
    picture = home(SESSION, dict(reply('OFF', 'off'), home_healthy=True), saved_files(choice=None), armed['starts'])
    picture.update(health='healthy', after_update_unit=dict(Result='success', ExecMainStatus='0'))
    replacement = dict(picture, session=NEW, before=SESSION, after=NEW)
    on = dict(game(BOOT2, JVMS[1], 2, 2), before=armed['starts'], files=saved_files('minecraft', None),
              psi=0, command=command(host.ON_REPLY))
    off_again = dict(off, boot_id=BOOT2, starts=on['starts'])
    waited = dict(status=reply('OFF', 'waits'), files=saved_files('minecraft', 'waits'),
                  command=command(host.WAIT_REPLY))
    post_wait = dict(game(BOOT2, JVMS[2], 3, 3), before=on['starts'], files=saved_files('minecraft', None))
    pressure = dict(post_wait, outcome='passed', hold_samples=[18.2, 18.5], hold_seconds=6, allocated_mib=256, clear_psi=8,
                    waited=waited)
    logged_out = saved_files('minecraft', 'closed', 'logout')
    cut = dict(boot_id=BOOT2, before=NEW, after=AFTER_CUT, jvm=JVMS[2], jvm_gone=True, lock='free',
               interrupted=True, labwc_signals=0, files=logged_out, supervisor_stopped=True,
               close_accounted=True, caller_waiting=True, labwc_alive=True, labwc_unsignalled=True,
               logout_pending=True, helper_paused=True)
    recovered = home(AFTER_CUT, reply('OFF', 'quit'), logged_out, post_wait['starts'])
    ended = dict(boot_id=BOOT2, session=AFTER_CUT, labwc_gone=True, scope_gone=True, labwc_signals=1,
                 command=command(host.LOGOUT_REPLY))
    return {'world-arm': armed, 'world-off-first': off, 'world-reboot': dict(boot_id=BOOT1),
            'world-picture': picture, 'world-replace': replacement, 'world-on-free': on,
            'world-off-second': off_again, 'world-wait': pressure, 'world-logout-cut': cut,
            'world-logout-home': recovered, 'world-logout-again': ended,
            'world-on-after-pressure-attempt': dict(post_wait, psi=0, command=command(host.ON_REPLY))}


class HostWalkTest(unittest.TestCase):
    def setUp(self):
        self.evidence = pathlib.Path(self.enterContext(tempfile.TemporaryDirectory()))
        (self.evidence / 'boot-1').mkdir()
        self.stages = stage_results()
        self.first = game_rows(BOOT1, JVMS[0][0], 175139058)
        self.second = [launcher_row(72000000), *game_rows(BOOT2, JVMS[1][0], 75000000),
                       launcher_row(87000000), *game_rows(BOOT2, JVMS[2][0], 90000000)]
        self.calls = []

    def drive(self, search_opened=True):
        for path, rows in (('boot-1/offline-boot.jsonl', self.first), ('offline-boot.jsonl', self.second)):
            (self.evidence / path).write_text(''.join(json.dumps(row) + '\n' for row in rows))

        def ask(action, label=None, limit=None, **options):
            self.assertGreater(limit, 0)
            self.calls.append((action, options))
            if action == 'super-open':
                return dict(opened=search_opened, lines=dict(keyboard=int(search_opened)))
            if action == 'super-closed':
                self.assertEqual(options, dict(lines=dict(keyboard=1), pid=1234, started='56'))
                return dict(returncode=0)
            return self.stages[label or action]

        with mock.patch.object(host.time, 'sleep'):
            return host.run_pass(self.evidence, ask, lambda keys: self.calls.append(keys),
                                 lambda frame: self.calls.append(frame), lambda: self.calls.append('reboot'),
                                 lambda *boots: self.calls.append(boots), began=host.time.monotonic())

    def test_orders_the_two_boots_both_searches_the_cut_and_poweroff(self):
        receipt = self.drive()
        self.assertEqual(self.calls, [
            ('world-arm', {}), ('world-off', dict(jvm=JVMS[0])), ('world-reboot', {}), 'reboot',
            ('world-picture', {}), 'picture-home.png', ['meta_l'], ('super-open', dict(lines=dict(keyboard=0))),
            ['esc'], ('super-closed', dict(lines=dict(keyboard=1), pid=1234, started='56')),
            ('world-replace', dict(session=SESSION)), ('world-on', dict(install_launcher=True)),
            ('world-off', dict(jvm=JVMS[1])), ('world-wait', {}), ('world-logout-cut', dict(jvm=JVMS[2])),
            ('world-logout-home', {}), ['meta_l'], ('super-open', dict(lines=dict(keyboard=0))), ['esc'],
            ('super-closed', dict(lines=dict(keyboard=1), pid=1234, started='56')),
            'logout-home.png', ('world-logout-again', dict(labwc_signals=0)), (BOOT2, BOOT1),
        ])
        self.assertEqual(receipt['prism']['rss_kib'], 42)
        self.assertEqual(receipt['pressure'], 'passed')

    def assert_pressure_failure(self, note):
        with mock.patch.object(host, 'print', create=True) as printed:
            with self.assertRaisesRegex(AssertionError, note):
                self.drive()
        self.assertFalse(any(call.args[0].startswith('WORLD_OFF_VM_PASSED') for call in printed.call_args_list))
        self.assertIn(('world-logout-cut', dict(jvm=JVMS[2])), self.calls)
        self.assertIn(('world-logout-again', dict(labwc_signals=0)), self.calls)
        self.assertEqual(self.calls[-1], (BOOT2, BOOT1))
        receipt = json.loads((self.evidence / 'world-off.json').read_text())
        self.assertEqual((receipt['pressure'], receipt['pressure_note']), ('unavailable', note))
        self.assertEqual(receipt['boot_ids'], [BOOT1, BOOT2])
        self.assertEqual([game['pid'] for game in receipt['games']], [jvm[0] for jvm in JVMS])

    def test_unavailable_pressure_fails_after_a_real_world_on_and_logout(self):
        note = 'pressure was never high'
        self.stages['world-wait'] = dict(outcome='unavailable', why=note, samples=[0, 0])
        self.assert_pressure_failure(note)
        self.assertEqual([call[1] for call in self.calls if isinstance(call, tuple) and call[0] == 'world-on'],
                         [dict(install_launcher=True), {}])

    def test_a_wait_that_clears_early_fails_without_repeating_world_on(self):
        note = 'pressure dropped'
        self.stages['world-wait'].update(outcome='unavailable', why=note, hold_seconds=2)
        self.assert_pressure_failure(note)
        self.assertEqual([call[1] for call in self.calls if isinstance(call, tuple) and call[0] == 'world-on'],
                         [dict(install_launcher=True)])

    def test_false_greens_are_rejected_even_with_successful_replies(self):
        changes = (
            ('world-arm', lambda r: r['status'].update(ready=False), AssertionError),
            ('world-off-first', lambda r: r.update(jvm_gone=False), AssertionError),
            ('world-off-first', lambda r: r.update(lock='held'), AssertionError),
            ('world-off-first', lambda r: r['files'].pop('settings'), KeyError),
            ('world-off-first', lambda r: r['files'].pop('desktop'), KeyError),
            ('world-off-first', lambda r: r['files']['desktop'].update(stop=None), AssertionError),
            ('world-off-first', lambda r: r['files']['desktop']['stop'].update(open=True), AssertionError),
            ('world-picture', lambda r: r.update(boot_id=BOOT1), AssertionError),
            ('world-picture', lambda r: r.update(java=[17]), AssertionError),
            ('world-picture', lambda r: r.update(home_scope='inactive'), AssertionError),
            ('world-picture', lambda r: r['status'].update(home_healthy=False), AssertionError),
            ('world-picture', lambda r: r.update(health='no-answer'), AssertionError),
            ('world-replace', lambda r: r.update(after=SESSION, session=SESSION), AssertionError),
            ('world-replace', lambda r: r.update(starts=dict(launcher=2, jvm=1)), AssertionError),
            ('world-on-free', lambda r: r['files']['desktop'].update(choice='waits'), AssertionError),
            ('world-on-free', lambda r: r.update(starts=dict(launcher=3, jvm=2)), AssertionError),
            ('world-wait', lambda r: r.update(hold_samples=[0.0, 19.0]), AssertionError),
            ('world-wait', lambda r: r.update(clear_psi=18.0), AssertionError),
            ('world-wait', lambda r: r['waited']['files']['desktop'].update(choice=None), AssertionError),
            ('world-logout-cut', lambda r: r.update(interrupted=False), AssertionError),
            ('world-logout-cut', lambda r: r.update(jvm_gone=False), AssertionError),
            ('world-logout-cut', lambda r: r.update(supervisor_stopped=False), AssertionError),
            ('world-logout-cut', lambda r: r.update(close_accounted=False), AssertionError),
            ('world-logout-cut', lambda r: r.update(labwc_unsignalled=False), AssertionError),
            ('world-logout-cut', lambda r: r.update(logout_pending=False), AssertionError),
            ('world-logout-home', lambda r: r.update(session=dict(AFTER_CUT, labwc=[9999, 1111])), AssertionError),
            ('world-logout-again', lambda r: r.update(scope_gone=False), AssertionError),
        )
        for stage, change, error in changes:
            with self.subTest(stage=stage):
                self.stages = stage_results()
                change(self.stages[stage])
                with self.assertRaises(error):
                    self.drive()
                self.assertFalse((self.evidence / 'world-off.json').exists())

    def test_super_that_never_opens_fails(self):
        with self.assertRaisesRegex(AssertionError, 'Super never opened'):
            self.drive(search_opened=False)

    def test_host_timeouts_leave_room_for_each_guest_super_wait(self):
        home = self.stages['world-picture']['home']
        limits = {}

        def request(action, *, limit, **arguments):
            limits[action] = limit
            return dict(opened=True, lines=arguments['lines'])

        host.search(home, request, mock.Mock(), 'picture')
        self.assertGreater(limits['super-open'], 3 * guest.checks.SUPER_WAIT)
        self.assertGreater(limits['super-closed'], guest.checks.SUPER_WAIT)
        self.assertGreater(host.PREPARE_POWEROFF_LIMIT, 7 * guest.checks.POWEROFF_COMMAND_WAIT)

    def test_unaccounted_fixture_start_fails(self):
        self.second.extend(game_rows(BOOT2, 999, 110000000))
        with self.assertRaisesRegex(AssertionError, 'unexpected fixture JVM start'):
            self.drive()

    def test_jvm_starts_without_both_launcher_entries_fail(self):
        self.second.remove(launcher_row(87000000))
        with self.assertRaisesRegex(AssertionError, 'exactly two launcher entries'):
            self.drive()

    def test_failed_greeter_and_session_user_manager_fail_in_either_boot(self):
        for boot, rows in ((BOOT1, self.first), (BOOT2, self.second)):
            for unit in ('greetd.service', 'user@1001.service'):
                rows.append(dict(_BOOT_ID=boot, _COMM='systemd', UNIT=unit, MESSAGE_ID=host.UNIT_FAILED,
                                 UNIT_RESULT='exit-code', __MONOTONIC_TIMESTAMP='100'))
                with self.subTest(boot=boot, unit=unit):
                    with self.assertRaisesRegex(AssertionError, 'failed AresOS units') as failure:
                        self.drive()
                    self.assertIn((unit, 'exit-code'), failure.exception.args[0][1])
                rows.pop()


class JournalTest(unittest.TestCase):
    def test_guest_reset_requires_qmp_guest_reset(self):
        reset = dict(event='SHUTDOWN', data=dict(guest=True, reason='guest-reset'))
        self.assertEqual(host.reboot_event([reset]), reset)
        for events in ([], [reset, reset], [dict(event='RESET', data=reset['data'])],
                       [dict(reset, data=dict(guest=True, reason='guest-shutdown'))],
                       [dict(reset, data=dict(guest=False, reason='host-signal'))]):
            with self.subTest(events=events), self.assertRaises(AssertionError):
                host.reboot_event(events)

    def test_boot_must_exist_and_match_every_record(self):
        with tempfile.TemporaryDirectory() as folder:
            path = pathlib.Path(folder) / 'boot.jsonl'
            with self.assertRaises(FileNotFoundError):
                host.boot_rows(path, BOOT1)
            for rows in ([], game_rows(BOOT2, 400, 10), game_rows(BOOT1, 400, 10) + game_rows(BOOT2, 500, 10)):
                path.write_text(''.join(json.dumps(row) + '\n' for row in rows))
                with self.subTest(rows=len(rows)), self.assertRaises(AssertionError):
                    host.boot_rows(path, BOOT1)
            rows = game_rows(BOOT1, 400, 10)
            path.write_text(''.join(json.dumps(row) + '\n' for row in reversed(rows)))
            self.assertEqual(host.boot_rows(path, BOOT1), rows)

    def test_game_save_answer_and_signal_are_one_ordered_exchange_from_the_jvm(self):
        rows = game_rows(BOOT1, 400, 10)
        self.assertEqual(host.game_events(rows, JVMS[0]), dict(pid=400, started_us=10, asked_us=12, answered_us=13,
                                                            terminated_us=14))
        swapped = copy.deepcopy(rows)
        swapped[-1]['MESSAGE'], swapped[-2]['MESSAGE'] = swapped[-2]['MESSAGE'], swapped[-1]['MESSAGE']
        for changed in ([], rows[1:], rows[:-1], rows + rows[-1:], swapped,
                        rows[:3] + [dict(rows[3], MESSAGE='GUARDIAN_GAME pid=400 save_answered id=2'), rows[4]],
                        rows[:3] + [dict(rows[3], _STREAM_ID='different'), rows[4]],
                        rows[:3] + [dict(rows[3], _UID='0'), rows[4]],
                        rows[:3] + [dict(rows[3], SYSLOG_IDENTIFIER='aresos-desktop'), rows[4]]):
            with self.subTest(changed=changed), self.assertRaises(AssertionError):
                host.game_events(changed, JVMS[0])

    def test_failed_system_and_user_units_use_the_recorded_systemd_fields(self):
        result = dict(_COMM='systemd', MESSAGE_ID=host.UNIT_FAILED, UNIT_RESULT='exit-code')
        unrelated = dict(result, UNIT='nvidia-cdi-refresh.service')
        other_manager = dict(result, UNIT='user@42.service')
        fixture_log = dict(result, _COMM='python3', UNIT='aresos-home.scope')
        self.assertEqual(host.failed_units([unrelated, other_manager, fixture_log]), [])
        self.assertEqual(host.failed_units([dict(result, UNIT='aresos-guardian.service'),
                                           dict(result, USER_UNIT='aresos-home.scope', UNIT_RESULT='oom-kill'),
                                           dict(_COMM='systemd', USER_UNIT='aresos-test.scope', JOB_RESULT='dependency')]),
                         [('aresos-guardian.service', 'exit-code'), ('aresos-home.scope', 'oom-kill'),
                          ('aresos-test.scope', 'dependency')])


class VMWiringTest(unittest.TestCase):
    def setUp(self):
        spec = importlib.util.spec_from_file_location('gate_two_vm', CI / 'vm.py')
        self.vm = importlib.util.module_from_spec(spec)
        with mock.patch.dict(sys.modules, PIL=mock.Mock()):
            spec.loader.exec_module(self.vm)

    def test_logout_frame_allows_a_transient_black_frame(self):
        vm = self.vm
        vm.evidence = pathlib.Path('evidence')
        with mock.patch.object(vm, 'screenshot') as screenshot, \
                mock.patch.object(vm.guardian_host, 'lit_share', side_effect=(0, 1)) as lit_share, \
                mock.patch.object(vm.time, 'monotonic', side_effect=(0, 0.1)), mock.patch.object(vm.time, 'sleep'):
            vm.picture_frame('logout-home.png')
        self.assertEqual(screenshot.call_args_list, [mock.call('logout-home.png')] * 2)
        self.assertEqual(lit_share.call_args_list, [mock.call(vm.evidence / 'logout-home.png')] * 2)

    def test_black_home_frames_fail_with_their_filename(self):
        vm = self.vm
        vm.evidence = pathlib.Path('evidence')
        for name in ('picture-home.png', 'logout-home.png'):
            with self.subTest(name=name), mock.patch.object(vm, 'screenshot') as screenshot, \
                    mock.patch.object(vm.guardian_host, 'lit_share', return_value=0), \
                    mock.patch.object(vm.time, 'monotonic', side_effect=(0, 0.1, 3)), mock.patch.object(vm.time, 'sleep'):
                with self.assertRaisesRegex(AssertionError, f'{name} stayed black'):
                    vm.picture_frame(name)
                self.assertEqual(screenshot.call_args_list, [mock.call(name)] * 2)

    def test_guest_reset_reopens_both_channels_on_the_same_disk_and_firmware(self):
        vm = self.vm
        with tempfile.TemporaryDirectory() as folder:
            root = pathlib.Path(folder)
            vm.work = vm.evidence = root
            vm.overlay = root / 'third.qcow2'
            vm.firmware = root / 'firmware.fd'
            vm.camera = root / 'camera.log'
            qemu = mock.Mock(returncode=0)
            qemu.poll.return_value = 0
            reset = dict(event='SHUTDOWN', data=dict(guest=True, reason='guest-reset'))
            monitor = mock.Mock(events=[reset])
            channel = mock.Mock()
            channel.receive.return_value = {'ready': True, 'protocol': 1}
            with mock.patch.object(vm, 'QMP', return_value=monitor), \
                    mock.patch.object(vm, 'connect', side_effect=[mock.Mock() for _ in range(8)]) as connect, \
                    mock.patch.object(vm, 'Frames', return_value=channel), \
                    mock.patch.object(vm.os, 'access', return_value=False), \
                    mock.patch.object(vm.os, 'sched_getaffinity', return_value={0, 1}), \
                    mock.patch.object(vm, 'request', side_effect=lambda *args, **kw: {'present': kw['present']}) as request, \
                    mock.patch.object(vm.subprocess, 'Popen', return_value=qemu) as launch:
                for number in ('1', '2'):
                    with mock.patch.dict(vm.os.environ, ARESOS_VM_PASS=number):
                        vm.boot(root / ('guardian-' + number))
                        vm.release()
                with mock.patch.dict(vm.os.environ, ARESOS_VM_PASS='3'):
                    vm.boot(root / 'boot-1', ready_limit=180)
                    vm.reboot()
            self.assertEqual(connect.call_args_list, [mock.call(root / name) for name in ('qmp.sock', 'checks.sock') * 4])
            self.assertEqual(channel.receive.call_count, 4)
            self.assertEqual([call.kwargs['present'] for call in request.call_args_list], [False, False, True, True])
            self.assertEqual([call.args for call in request.call_args_list], [('world-switch',)] * 4)
            self.assertEqual(qemu.wait.call_args_list, [mock.call(timeout=120)])
            for index, args in enumerate(launch.call_args_list):
                command_line = args.args[0]
                if index < 2:
                    self.assertNotIn('-smbios', command_line)
                else:
                    self.assertEqual(command_line[command_line.index('-smbios') + 1],
                                     'type=11,value=io.systemd.credential:aresos.ci.world-switch=1')
                self.assertIn(f'file={vm.overlay},format=qcow2,if=virtio', command_line)
                self.assertIn(f'if=pflash,format=raw,file={root / "vars.fd"}', command_line)
            self.assertEqual(json.loads((root / 'boot-1/qmp-events.json').read_text()), [reset])

    def test_world_switch_is_created_at_boot_before_the_session_and_checked_on_every_boot(self):
        overlay = CI / 'overlay'
        container = (overlay / 'Containerfile').read_text()
        self.assertNotIn(str(guest.checks.WORLD_SWITCH), container)
        self.assertIn('/usr/lib/systemd/system/greetd.service.wants/aresos-ci-world-switch.service', container)
        unit = (overlay / 'world-switch.service').read_text().splitlines()
        self.assertIn('ConditionCredential=aresos.ci.world-switch', unit)
        self.assertIn('Before=greetd.service', unit)
        self.assertIn('ExecStart=/usr/bin/bash /usr/libexec/aresos-ci/world-switch.sh', unit)
        self.assertIn('aresos-ci-world-switch.service',
                      next(line for line in (overlay / 'aresos-ci.service').read_text().splitlines()
                           if line.startswith('After=')))
        with tempfile.TemporaryDirectory() as folder:
            switch = pathlib.Path(folder) / 'desktop-world-switch'
            with mock.patch.object(guest.checks, 'WORLD_SWITCH', switch):
                check = guest.checks.check
                self.assertIs(check('world-switch', {'present': False})['present'], False)
                with self.assertRaisesRegex(AssertionError, 'Picture boot is missing'):
                    check('world-switch', {'present': True})
                switch.touch()
                self.assertIs(check('world-switch', {'present': True})['present'], True)
                with self.assertRaisesRegex(AssertionError, 'guardian boot has'):
                    check('world-switch', {'present': False})


class GuestTest(unittest.TestCase):
    def setUp(self):
        self.root = pathlib.Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.settings = self.root / 'settings.json'
        self.desktop = self.root / 'desktop.json'
        self.lock = self.root / 'desktop.lock'
        self.log = self.root / 'desktop.log'
        self.enterContext(mock.patch.multiple(guest, SETTINGS=self.settings, STATE=self.desktop,
                                             LOCK=self.lock, LAUNCH_LOG=self.log))
        self.settings.write_text('{"version":1,"home":"picture"}')
        self.desktop.write_text(json.dumps(dict(schema=1, stop=saved_files()['desktop']['stop'] |
                                               {'launch': 'private', 'login': 'private'})))
        self.lock.touch()
        self.log.write_text('time aresos-desktop: INFO launch 010abc: Prism started (--world AresHub)\n'
                            'time aresos-desktop: INFO launch 010abc: the game is starting\n')
        self.enterContext(mock.patch.object(guest, 'boot_id', return_value=BOOT1))

    def test_reads_real_files_and_only_exports_the_named_fields(self):
        self.assertEqual(guest.disk(), saved_files())
        self.assertEqual(guest.starts(), dict(launcher=1, jvm=1))
        for path, read in ((self.settings, guest.disk), (self.desktop, guest.disk), (self.log, guest.starts),
                           (self.lock, guest.lock_state)):
            old = path.read_bytes()
            path.unlink()
            with self.subTest(name=path.name), self.assertRaises(FileNotFoundError):
                read()
            path.write_bytes(old)

    def test_lock_probe_uses_an_existing_file_and_contends_with_the_wrapper(self):
        self.assertEqual(guest.lock_state(), 'free')
        with self.lock.open() as wrapper:
            fcntl.flock(wrapper, fcntl.LOCK_EX | fcntl.LOCK_NB)
            self.assertEqual(guest.lock_state(), 'held')
        self.assertEqual(guest.lock_state(), 'free')

    def test_world_off_runs_through_the_cli_then_checks_state_and_lock(self):
        java = JVMS[0]
        with mock.patch.object(guest, 'still_in_world', return_value=dict(jvm=java)), \
                mock.patch.object(guest, 'cli', return_value=command(host.OFF_REPLY)) as cli, \
                mock.patch.object(guest, 'identity', return_value=None), \
                mock.patch.object(guest, 'status', return_value=reply('OFF', 'off')), \
                mock.patch.object(guest.guardian, 'ours', return_value=[]):
            snapshot = guest.world_off(java)
        cli.assert_called_once_with('world', 'off')
        self.assertEqual(snapshot['files'], saved_files())
        self.assertTrue(snapshot['jvm_gone'])
        self.assertEqual((snapshot['lock'], snapshot['prism']['count']), ('free', 0))

    def test_status_omits_runtime_identifiers_and_secrets(self):
        raw = dict(reply('OFF', 'off'), launch='private', nonce='private', instance='private')
        with mock.patch.object(guest.guardian, 'run', return_value=command(json.dumps(raw))):
            self.assertEqual(guest.status(), reply('OFF', 'off'))

    def test_fixture_launcher_checks_the_consumed_choice_before_starting_the_wrapper(self):
        argv = ['--launch', 'AresDesktop', '--world', 'AresHub']
        with mock.patch.object(guest, 'game_command', return_value=['fixture-wrapper']), \
                mock.patch.object(guest.os, 'chdir'), mock.patch.object(guest.os, 'execv') as start, \
                mock.patch.dict(guest.os.environ), mock.patch.object(guest.guardian, 'run', return_value=command('')):
            with self.assertRaisesRegex(AssertionError, 'before the admitted choice'):
                guest.launch(argv)
            self.settings.write_text('{"version":1,"home":"minecraft"}')
            self.desktop.write_text('{"schema":1,"choice":{"what":"waits"}}')
            with self.assertRaisesRegex(AssertionError, 'before the admitted choice'):
                guest.launch(argv)
            start.assert_not_called()
            self.desktop.write_text('{"schema":1}')
            guest.launch(argv)
            start.assert_called_once_with('/usr/bin/systemd-cat',
                                          ['/usr/bin/systemd-cat', '--identifier=aresos-ci-world-game',
                                           'fixture-wrapper'])

    def test_keeper_handoff_requires_a_different_child_and_the_same_session(self):
        with mock.patch.object(guest, 'session', side_effect=(SESSION, SESSION, NEW)), \
                mock.patch.object(guest, 'identity', return_value=None), \
                mock.patch.object(guest, 'signal_process') as signal, mock.patch.object(guest.time, 'sleep'):
            self.assertEqual(guest.handoff(SESSION['supervisor']), NEW)
        signal.assert_called_once_with(SESSION['supervisor'], guest.signal.SIGKILL)
        with mock.patch.object(guest, 'session', return_value=dict(NEW, labwc=[400, 1111])), \
                mock.patch.object(guest, 'identity', return_value=None):
            with self.assertRaisesRegex(AssertionError, 'labwc changed'):
                guest.await_replacement(SESSION)

    def run_logout_cut(self, *, changed=None):
        jvm, helper, supervisor = JVMS[0], SESSION['helper'], SESSION['supervisor']
        stop = dict(saved_files(kind='logout')['desktop']['stop'], launch='test-launch')
        self.desktop.write_text(json.dumps(dict(schema=1, accounted='test-launch', stop=stop)))
        block = self.root / 'desktop-stopping.json'
        block.write_text('{"kind":"logout"}')
        calls = []
        caller = mock.Mock(returncode=1)
        caller.poll.side_effect = (None, 1)
        caller.communicate.return_value = ('', 'Not logged out: the AresOS desktop supervisor did not answer.')

        def send(process, number):
            calls.append((process, number))
            if process == supervisor and number == guest.signal.SIGSTOP and changed:
                changed(block)

        def stat(pid):
            process = {p[0]: p for p in (helper, supervisor)}[pid]
            self.assertIn((process, guest.signal.SIGSTOP), calls)
            calls.append(('observed stopped', pid))
            return ('T', 1, process[1])

        with contextlib.ExitStack() as stack:
            stack.enter_context(mock.patch.object(guest, 'STOP_BLOCK', block))
            for name, result in dict(session=SESSION, still_in_world=dict(jvm=jvm), await_replacement=NEW).items():
                stack.enter_context(mock.patch.object(guest, name, return_value=result))
            stack.enter_context(mock.patch.object(guest, 'status', side_effect=AssertionError('live status after cut')))
            stack.enter_context(mock.patch.object(guest.checks, 'desktop_status', return_value=dict(windows=[])))
            stack.enter_context(mock.patch.object(guest.os, 'pidfd_open', return_value=72))
            stack.enter_context(mock.patch.object(guest.os, 'close'))
            stack.enter_context(mock.patch.object(guest.select, 'select', return_value=([72], [], [])))
            stack.enter_context(mock.patch.object(guest, 'identity', side_effect=lambda pid:
                                                 next(p for p in (jvm, helper, SESSION['labwc']) if p[0] == pid)))
            stack.enter_context(mock.patch.object(guest, 'process_stat', side_effect=stat))
            stack.enter_context(mock.patch.object(guest.subprocess, 'Popen', return_value=caller))
            stack.enter_context(mock.patch.object(guest, 'signal_process', side_effect=send))
            if changed:
                with self.assertRaisesRegex(AssertionError, 'missed logout cut'):
                    guest.logout_cut(jvm)
                found = None
            else:
                found = guest.logout_cut(jvm)
        return found, calls

    def test_t645_stops_and_confirms_before_inspecting_and_killing_the_supervisor(self):
        found, calls = self.run_logout_cut()
        helper, supervisor = SESSION['helper'], SESSION['supervisor']
        self.assertEqual(calls, [
            (helper, guest.signal.SIGSTOP), ('observed stopped', helper[0]),
            (supervisor, guest.signal.SIGSTOP), ('observed stopped', supervisor[0]),
            ('observed stopped', helper[0]), (supervisor, guest.signal.SIGKILL), (helper, guest.signal.SIGCONT),
        ])
        self.assertEqual(found['files']['desktop']['stop']['status'], 143)
        self.assertTrue(found['close_accounted'])
        self.assertTrue(found['interrupted'])

    def test_t645_a_missed_cut_fails_and_resumes_both_processes(self):
        def ended(_):
            with self.log.open('a') as log:
                log.write('stop (logout) ended after 2.00 s: confirmed\n')

        for changed in (ended, lambda block: block.unlink()):
            with self.subTest(changed=changed):
                found, calls = self.run_logout_cut(changed=changed)
                self.assertIsNone(found)
                self.assertNotIn((SESSION['supervisor'], guest.signal.SIGKILL), calls)
                self.assertEqual(calls[-2:], [(SESSION['supervisor'], guest.signal.SIGCONT),
                                             (SESSION['helper'], guest.signal.SIGCONT)])

    def test_picture_boot_waits_for_the_shipped_health_verdict(self):
        program = mock.Mock(HEALTHY='healthy')
        program.ask_desktop.side_effect = ('home-failing', 'no-answer', 'healthy')
        unit = {'Result': 'success'}
        with mock.patch.object(guest.after_update_probe, 'own_run', return_value=unit), \
                mock.patch.object(guest.after_update_probe, 'shipped', return_value=program), \
                mock.patch.object(guest, 'home_snapshot', return_value={'home_scope': 'active'}), \
                mock.patch.object(guest.time, 'sleep'):
            self.assertEqual(guest.picture_boot(), dict(home_scope='active', after_update_unit=unit, health='healthy'))
        self.assertEqual(program.ask_desktop.call_count, 3)

    def test_picture_boot_fails_if_health_never_settles(self):
        program = mock.Mock(HEALTHY='healthy')
        program.ask_desktop.return_value = 'home-failing'
        now = 0

        def sleep(seconds):
            nonlocal now
            now += seconds

        with mock.patch.object(guest.after_update_probe, 'own_run'), \
                mock.patch.object(guest.after_update_probe, 'shipped', return_value=program), \
                mock.patch.object(guest, 'home_snapshot') as snapshot, \
                mock.patch.object(guest.time, 'monotonic', side_effect=lambda: now), \
                mock.patch.object(guest.time, 'sleep', side_effect=sleep):
            with self.assertRaisesRegex(TimeoutError, 'after-update to judge the Picture session healthy'):
                guest.picture_boot()
        self.assertEqual(now, guest.PICTURE_HEALTH_WAIT)
        snapshot.assert_not_called()

    def test_pressure_allocator_requires_the_scope_and_records_real_allocations(self):
        with tempfile.TemporaryFile(dir=self.root) as file:
            self.assertIsNone(guest.pressure_allocation(file))
            file.write(b'SCOPE 101 0::/user.slice/aresos.slice/aresos-ci-pressure.scope\nALLOCATED 64\nALLOCATED 128\n')
            file.flush()
            self.assertEqual(guest.pressure_allocation(file), 128)
            file.seek(0)
            file.write(b'SCOPE 101 0::/wrong/aresos-ci-pressure.scope\n')
            file.flush()
            with self.assertRaisesRegex(AssertionError, 'outside its scope'):
                guest.pressure_allocation(file)

    def test_guest_observes_high_pressure_before_accepting_a_clear_zero_sample(self):
        while_high = mock.Mock()
        with mock.patch.object(guest, 'psi', side_effect=(22.5, 10.1, 0.0)), mock.patch.object(guest.time, 'sleep'):
            self.assertEqual(guest.clear_pressure(while_high), 0.0)
        self.assertEqual(while_high.call_count, 2)

    def test_guest_reports_source_exit_and_last_line_or_low_psi(self):
        for returncode, output, reason in (
            (17, b'an earlier line\nfailed to enter scope\n', 'return code 17: failed to enter scope'),
            (0, b'', 'return code 0: (no output)'),
            (None, b'', 'PSI avg10 did not stay above 10 for three samples'),
        ):
            with self.subTest(returncode=returncode), tempfile.TemporaryFile(dir=self.root) as log:
                log.write(output)
                log.flush()
                hog = mock.Mock()
                hog.poll.return_value = returncode
                job = contextlib.nullcontext((hog, log))
                with mock.patch.object(guest, 'pressure_source', return_value=job), \
                        mock.patch.object(guest, 'pressure_allocation', return_value=0), \
                        mock.patch.object(guest, 'psi', return_value=9), \
                        mock.patch.object(guest.time, 'monotonic', side_effect=(0, 1, 30)), \
                        mock.patch.object(guest.time, 'sleep'), mock.patch.object(guest, 'cli') as cli:
                    result = guest.pressure_wait()
                self.assertEqual(result['outcome'], 'unavailable')
                self.assertIn(reason, result['why'])
                self.assertNotIn('an earlier line', result['why'])
                cli.assert_not_called()

    def test_guest_waits_then_starts_without_a_second_request(self):
        hog = mock.Mock()
        hog.poll.return_value = None
        order = []

        @contextlib.contextmanager
        def pressure():
            order.append('pressure on')
            yield hog, None
            order.append('pressure off')

        game_receipt = game(BOOT1, JVMS[0], 2, 2)
        with mock.patch.object(guest, 'pressure_source', pressure), \
                mock.patch.object(guest, 'pressure_allocation', return_value=0), \
                mock.patch.object(guest, 'psi', return_value=18), \
                mock.patch.object(guest, 'clear_pressure', side_effect=lambda _: order.append('PSI clear') or 0), \
                mock.patch.object(guest, 'cli', side_effect=lambda *a: order.append(a) or command(host.WAIT_REPLY)), \
                mock.patch.object(guest, 'status', return_value=reply('OFF', 'waits')), \
                mock.patch.object(guest, 'disk', side_effect=[saved_files('minecraft', 'waits'), saved_files('minecraft')]), \
                mock.patch.object(guest, 'running_game', side_effect=lambda: order.append('ready') or {
                    key: value for key, value in game_receipt.items() if key != 'boot_id'}), \
                mock.patch.object(guest.time, 'monotonic', side_effect=(0, 1, 2, 3, 5, 7, 11, 11)), \
                mock.patch.object(guest.time, 'sleep'):
            found = guest.pressure_wait()
        self.assertEqual(order, ['pressure on', ('world', 'on'), 'pressure off', 'PSI clear', 'ready'])
        self.assertEqual(found['outcome'], 'passed')
        self.assertEqual(found['waited']['files']['desktop']['choice'], 'waits')
        self.assertIsNone(found['files']['desktop']['choice'])

    def test_wiring_leaves_the_release_guardian_in_place(self):
        build = (CI / 'check-build.sh').read_text()
        commands = [f'ARESOS_VM_PASS={number} python3 os/ci/vm.py' for number in (1, 2, 3)]
        self.assertEqual(sorted(build.index(cmd) for cmd in commands), [build.index(cmd) for cmd in commands])
        self.assertLess(build.index(commands[-1]), build.index('echo CHECK_BUILD_VM_PASSED'))
        self.assertIn('if [[ $mode == build && $kind == throwaway ]]; then\n                sudo -E env ' + commands[-1],
                      build)
        self.assertIn("world_off_host.run_pass(evidence, request, keys, picture_frame, reboot, poweroff, began=began)",
                      (CI / 'vm.py').read_text())
        self.assertIn("os/ci/overlay/world_off.py os/ci/overlay/world-launch.sh",
                      (CI / 'overlay/Containerfile').read_text())
        with mock.patch.object(guest.after_update_probe, 'require_guest', side_effect=RuntimeError('outside guest')), \
                mock.patch.object(guest, 'arm') as arm:
            with self.assertRaisesRegex(RuntimeError, 'outside guest'):
                guest.checks.check('world-arm', {})
            arm.assert_not_called()


if __name__ == '__main__':
    unittest.main()
