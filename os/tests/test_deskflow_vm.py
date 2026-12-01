"""Regressions in the Deskflow output gate without a QEMU boot."""
import contextlib
import errno
import io
import json
import os
import pathlib
import sys
import tempfile
import unittest
from unittest.mock import Mock, call, patch

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / 'ci/deskflow'))
import actions  # noqa: E402
import daily_vm as daily  # noqa: E402
import deskflow_vm as vm  # noqa: E402


PRIMARY = {'enabled': True, 'modes': []}
CUSTOM = {'width': 1022, 'height': 766, 'current': True}
HOSTED = dict(GITHUB_ACTIONS='true', RUNNER_ENVIRONMENT='github-hosted', GITHUB_JOB='check-build')


def setUpModule():
    # Guest actions can stop the VM or its login. Every command in these unit tests must be a stand-in.
    for module, name in ((actions.subprocess, 'Popen'), (actions.os, 'system')):
        guard = patch.object(module, name, side_effect=AssertionError('unexpected host command in Deskflow VM test'))
        guard.start()
        unittest.addModuleCleanup(guard.stop)


class DeskflowVMTest(unittest.TestCase):
    def test_entry_requires_all_hosted_job_markers_before_accessing_vm_work(self):
        for env in ({}, dict(HOSTED, GITHUB_ACTIONS='false'), dict(HOSTED, RUNNER_ENVIRONMENT='self-hosted'),
                    dict(HOSTED, GITHUB_JOB='image')):
            with self.subTest(env=env), patch.dict(os.environ, env, clear=True), patch.object(vm.pathlib, 'Path') as path:
                with self.assertRaisesRegex(SystemExit, '^Deskflow requires the hosted check-build job$'):
                    vm.main()
                path.assert_not_called()

    def test_off_refusal_records_the_allowed_deskflow_app_id_at_create_session(self):
        log = ('DEBUG aresos_input_portal::portal: Deskflow requested a session while sharing is off'
               ' app_id="org.deskflow.deskflow"\n'
               'WARN aresos_input_portal::portal: refused: sharing is off method="Enable"\n'
               'DEBUG aresos_input_portal::portal: Deskflow requested a session while sharing is off'
               ' app_id="org.aresos.other"\n')
        self.assertEqual(actions.off_refusals(log), 1)

    def test_guarded_record_must_name_the_only_core_and_its_live_parent(self):
        guard, core = 120, 121
        with tempfile.TemporaryDirectory() as folder:
            root = pathlib.Path(folder)
            for pid, ppid, start in ((guard, 1, 200), (core, guard, 201)):
                proc = root / str(pid)
                proc.mkdir()
                (proc / 'stat').write_text(f'{pid} (process) S {ppid} ' + '0 ' * 17 + f'{start}\n')
            (root / str(guard) / 'cmdline').write_text(f'/usr/bin/python3\0-I\0{actions.GUARD}\0')
            record = root / 'aresos-deskflow.pid'
            record.write_text(f'{guard} 200\n{core} 201\n')
            with (patch.object(actions, 'PROC', root),
                  patch.object(actions, 'session', {'runtime': root, 'uid': os.getuid()}),
                  patch.object(actions, 'core_pids', return_value=[core]) as pids):
                self.assertEqual(actions.guarded_processes(), (guard, core))
                pids.return_value = [core, 122]
                with self.assertRaises(AssertionError):
                    actions.guarded_processes()
                pids.return_value = [core]
                record.write_text(f'{guard} 199\n{core} 201\n')
                with self.assertRaises(AssertionError):
                    actions.guarded_processes()

    def test_takeover_samples_old_core_before_hub_and_requires_its_exit(self):
        for alive_before_hub in (True, False):
            with self.subTest(alive_before_hub=alive_before_hub):
                pidfd = 10
                ready = [[], [] if alive_before_hub else [pidfd], [pidfd]]
                poll = Mock(side_effect=[(fds, [], []) for fds in ready])
                os_api = Mock(wraps=actions.os)
                os_api.pidfd_open.return_value = pidfd
                os_api.close.return_value = None
                with (
                    patch.object(actions, 'daily_state', {'processes': {}}) as state,
                    patch.object(actions, 'guarded_processes', side_effect=[(42, 43), (44, 45)]),
                    patch.object(actions, 'backend_session', return_value='/session/old'),
                    patch.object(actions, 'stop_pid'),
                    patch.object(actions, 'os', os_api),
                    patch.object(actions, 'select', Mock(select=poll)),
                    patch.object(actions, 'hub_launch'),
                    patch.object(actions, 'start_probe', side_effect=lambda *_: self.assertEqual(poll.call_count, 2)),
                ):
                    killed = actions.daily_server({'op': 'kill-guard'})
                    self.assertTrue(killed['core_outlived_guard'])
                    self.assertEqual(killed['session'], '/session/old')
                    os_api.pidfd_open.assert_called_once_with(43)
                    hub = actions.daily_server({'op': 'hub'})
                    self.assertEqual(hub['old_core_alive_before_hub'], alive_before_hub)
                    os_api.close.assert_not_called()
                    actions.daily_server({'op': 'wait-takeover'})
                    self.assertEqual(poll.call_args_list, [call([pidfd], [], [], 0)] * 2 + [call([pidfd], [], [], 15)])
                    self.assertNotIn('takeover_core_fd', state)
                    os_api.close.assert_called_once_with(pidfd)
                    self.assertEqual(actions.daily_server({'op': 'recorded-pair'}),
                                     {'returncode': 0, 'guard': 44, 'core': 45})

    def test_takeover_timeout_includes_filtered_hub_probe_tail(self):
        with tempfile.TemporaryDirectory() as folder:
            root = pathlib.Path(folder)
            refusal = 'Could not start Deskflow. The earlier Deskflow process record is invalid.'
            (root / 'server.log').write_text('old output\n' + '\n' * 24 + 'DEBUG keycode=15\naresosclip321\n'
                                             f'{refusal}\n')
            state = {'root': root, 'processes': {}, 'takeover_core_fd': 10}
            with (patch.object(actions, 'daily_state', state),
                  patch.object(actions.select, 'select', return_value=([], [], [])) as poll,
                  patch.object(actions.os, 'close') as close):
                with self.assertRaisesRegex(TimeoutError, 'the old core survived the hub relaunch') as timeout:
                    actions.daily_server({'op': 'wait-takeover'})
                tail = actions.daily_server({'op': 'takeover-log'})['server_log_tail']
                self.assertIn(refusal, tail)
                self.assertIn(tail, str(timeout.exception))
                for hidden in ('old output', 'keycode=15', 'aresosclip321'):
                    self.assertNotIn(hidden, tail)
                    self.assertNotIn(hidden, str(timeout.exception))
                poll.assert_called_once_with([10], [], [], 15)
                close.assert_called_once_with(10)
                self.assertNotIn('takeover_core_fd', state)

    def test_takeover_log_finds_exact_filtered_line_before_the_tail(self):
        line = 'aresos-deskflow: stopped an earlier Deskflow server (pid 43) left by a guard that ended'
        hidden = 'DEBUG keycode=15'
        with tempfile.TemporaryDirectory() as folder:
            root = pathlib.Path(folder)
            (root / 'server.log').write_text(f'{line}\n' + 'new core output\n' * 24 + f'{hidden}\n')
            with patch.object(actions, 'daily_state', {'root': root}):
                result = actions.daily_server({'op': 'takeover-log', 'takeover_line': line})
                self.assertTrue(result['takeover_seen'])
                self.assertEqual(result['server_log_tail'].splitlines(), ['new core output'] * 23)
                for missing in (line.replace('(pid 43)', '(pid 4)'), line + ' extra', hidden):
                    with self.subTest(line=missing):
                        result = actions.daily_server({'op': 'takeover-log', 'takeover_line': missing})
                        self.assertFalse(result['takeover_seen'])

    def test_daily_takeover_waits_before_arming_and_requires_the_old_core_in_guard_output(self):
        line = 'aresos-deskflow: stopped an earlier Deskflow server (pid 43) left by a guard that ended'
        for seen, tail in ((True, 'Deskflow is running'), (False, line.replace('(pid 43)', '(pid 430)')),
                           (False, '')):
            with self.subTest(seen=seen, tail=tail):
                checks = daily.Checks(None, None)
                results = [dict(guard=42, core=43, core_outlived_guard=True, session='/session/old'),
                           dict(old_core_alive_before_hub=True), {}, dict(pid=45), dict(guard=44, core=45),
                           dict(server_log_tail=tail, takeover_seen=seen)]
                with (patch.object(checks, 'server', side_effect=results) as server,
                      patch.object(checks, 'peer'), patch.object(checks, 'check') as check):
                    if seen:
                        checks.takeover()
                        self.assertEqual(check.call_args.kwargs,
                                         dict(guard=44, core=45, core_outlived_guard=True,
                                              old_core_alive_before_hub=True, takeover_line=line))
                    else:
                        with self.assertRaisesRegex(AssertionError, 'missing takeover message for old core 43'):
                            checks.takeover()
                        self.assertEqual(check.call_count, 1)
                    self.assertEqual(server.call_args_list, [
                        call('kill-guard'), call('hub'), call('wait-takeover'),
                        call('armed', previous_session='/session/old'), call('recorded-pair'),
                        call('takeover-log', takeover_line=line),
                    ])

    def test_daily_takeover_keeps_the_hub_log_when_armed_or_recorded_pair_fails(self):
        for op in ('armed', 'recorded-pair'):
            with self.subTest(op=op):
                checks = daily.Checks(None, None)
                error = vm.GuestFailure(f'{op} failed')
                tail = 'Deskflow startup output'
                results = [dict(session='/session/old'), {}, {}]
                if op == 'recorded-pair':
                    results.append(dict(pid=45))
                results.extend((error, dict(server_log_tail=tail)))
                with (patch.object(checks, 'server', side_effect=results) as server,
                      patch.object(checks, 'peer'), patch.object(checks, 'check')):
                    with self.assertRaisesRegex(AssertionError, f'{op} failed') as failure:
                        checks.takeover()
                    self.assertIs(failure.exception.__cause__, error)
                    self.assertIn(tail, str(failure.exception))
                    server.assert_called_with('takeover-log')

    def test_daily_diagnostics_keep_only_current_server_and_redact_session_tail(self):
        log = 'old line\n' * 40 + (
            'WARN refused: the caller is not the portal frontend method="Enable"\n'
            'WARN refused: the application has no ID\n'
            'WARN refused: the application has no ID\n'
            'DEBUG keycode=15\n'
            'Traceback\n'
        )
        with (
            patch.object(actions, 'session', {'daily': True, 'home': pathlib.Path('/fixture')}),
            patch.object(actions, 'daily_state', {'processes': {}}),
            patch.object(actions, 'session_log', return_value=log),
            patch.object(actions, 'probe_log', return_value='Could not start Deskflow') as probe,
            patch.object(actions, 'core_pids', return_value=[]),
            patch.object(actions, 'backend_connections', return_value=0),
            patch.object(actions, 'guest_command', return_value=Mock(stdout='no sessions\n', returncode=0)),
        ):
            evidence = actions.diagnostics({})
            probe.assert_not_called()
            self.assertFalse(evidence['could_not_start'])
            self.assertTrue(evidence['traceback'])
            self.assertEqual(evidence['refusals'], {
                'the caller is not the portal frontend': 1, 'the application has no ID': 2,
            })
            self.assertEqual(evidence['status'], 'no sessions\n')
            tail = evidence['session_log_tail'].splitlines()
            self.assertEqual(len(tail), 40)
            self.assertEqual(tail[-2:], ['', 'Traceback'])
            actions.daily_state['processes']['server'] = Mock()
            self.assertTrue(actions.diagnostics({})['could_not_start'])
            probe.assert_called_once_with('server')

    def test_failed_daily_request_records_diagnostics_once_and_keeps_original_failure(self):
        guest = Mock()
        guest.request.side_effect = [vm.GuestFailure('failed step'), OSError('diagnostics unavailable')]
        with tempfile.TemporaryDirectory() as folder, contextlib.redirect_stdout(io.StringIO()):
            evidence = pathlib.Path(folder)
            checks = daily.Checks(guest, evidence)
            self.assertFalse(checks.attempt(2, 'example', lambda: checks.ask('prepare', mode='initial')))
            result = json.loads((evidence / 'daily-checks.jsonl').read_text())
        self.assertEqual(result, dict(case=2, check='example', status='failed', detail='failed step'))
        self.assertEqual([call.args for call in guest.request.call_args_list], [('daily-prepare',), ('diagnostics',)])

    def test_kdialog_matching_accepts_a_title_suffix(self):
        named = [1, 'Mouse and keyboard sharing — KDialog', True]
        with patch.object(actions, 'windows', return_value=[named, [2, 'Other window', False]]):
            self.assertEqual(actions.windows_with(actions.SHARING_TITLE), [named])

    def test_invalid_profile_waits_for_the_dialog_even_with_the_recorder_focused(self):
        recorder = [1, 'Deskflow CI laptop', True]
        dialog = [2, 'Deskflow — KDialog', True]
        with patch.object(actions, 'windows', return_value=[recorder, dialog]):
            self.assertTrue(actions.daily_dialog({'name': 'invalid-profile'})['mapped'])
        with patch.object(actions, 'windows', return_value=[recorder]):
            self.assertFalse(actions.daily_dialog({'name': 'invalid-profile', 'absent': True})['mapped'])

    def test_rejected_peer_clipboard_must_stay_unchanged(self):
        state = {'clip_marker': 'fixture marker'}
        initial = Mock(returncode=0, stdout='original value')
        changed = Mock(returncode=0, stdout='fixture marker')
        with patch.object(actions, 'daily_state', state), patch.object(actions, 'x_command') as x_command:
            x_command.side_effect = [initial, initial, changed]
            actions.daily_clip({'op': 'mark-recipient'})
            self.assertTrue(actions.daily_clip({'op': 'unchanged-recipient'})['clipboard_unchanged'])
            with self.assertRaisesRegex(AssertionError, 'rejected peer clipboard changed'):
                actions.daily_clip({'op': 'unchanged-recipient'})

    def test_reboot_checks_prepare_the_real_login_without_an_x11_recorder(self):
        session = {'home': pathlib.Path('/home/owner'), 'pid': 101}
        with (patch.object(actions, 'session', None), patch.object(actions, 'daily_state', {}),
              patch.object(actions, 'connect_session', return_value=session),
              patch.object(actions, 'active_primary', return_value=True), patch.object(actions, 'randr', return_value={}),
              patch.object(actions, 'guest_command', return_value=Mock(returncode=0, stdout='on\n')),
              patch.object(actions, 'current_owner', return_value=None), patch.object(actions, 'start_tools') as tools):
            result = actions.daily_prepare({'mode': 'reboot'})
        tools.assert_not_called()
        self.assertEqual(result['switch'], 'on')
        self.assertEqual(result['labwc_pid'], 101)

    def test_hotplug_fails_if_drm_moves_without_labwc(self):
        for connected in (True, False):
            for original in (None, {'card1-Virtual-1'}):
                with self.subTest(connected=connected, original=original):
                    guest = Mock()
                    secondary = 'card1-Virtual-2' if original is None else 'card2-Virtual-1'
                    name = 'Virtual-2' if original is None else 'Virtual-3'
                    outputs = {vm.PRIMARY: PRIMARY}
                    if not connected:
                        outputs[name] = PRIMARY
                    guest.request.return_value = dict(outputs=outputs, connectors={
                        'card1-Virtual-1': 'connected', secondary: 'connected' if connected else 'disconnected',
                    })
                    with patch.object(vm.time, 'monotonic', side_effect=(0, 1, 13)), patch.object(vm.time, 'sleep'):
                        with self.assertRaisesRegex(AssertionError, 'labwc did not reflect'):
                            vm.wait_connector(guest, connected, original)

    def test_unverified_hotplug_requires_neither_probe_to_move_drm(self):
        guest = Mock()
        guest.request.return_value = {'connectors': {'card1-Virtual-1': 'connected'}}
        with patch.object(vm, 'wait_connector', side_effect=(None, None)) as wait:
            result = vm.hotplug(guest)
        guest.ui_info.assert_called_once_with(True)
        guest.qmp.command.assert_called_once()
        self.assertEqual(wait.call_count, 2)
        self.assertEqual(result['hotplug'], 'unverified')
        self.assertIn("the owner's direct OK", result['publication_requires'])

    def test_hotplug_fails_if_a_connected_status_node_disappears_but_labwc_keeps_output(self):
        guest = Mock()
        outputs = {vm.PRIMARY: PRIMARY, vm.SECONDARY: PRIMARY}
        primary = {'card1-Virtual-1': 'connected'}
        before = dict(outputs=outputs, connectors={**primary, 'card1-Virtual-2': 'connected'})
        after = dict(outputs=outputs, connectors=primary)
        guest.request.side_effect = (before, before, after)
        with patch.object(vm.time, 'monotonic', side_effect=(0, 1, 13)), patch.object(vm.time, 'sleep'):
            with self.assertRaisesRegex(AssertionError, 'labwc did not reflect'):
                vm.hotplug(guest)
        guest.ui_info.assert_called_once_with(False)
        guest.qmp.command.assert_not_called()

    def test_vt_checks_the_original_bus_owner_and_listener(self):
        for vt in ('tty3', 'tty1'):
            with (
                self.subTest(vt=vt),
                patch.object(actions, 'labwc_pid', return_value=1),
                patch.object(actions, 'session_log', return_value=''),
                patch.object(actions.subprocess, 'run', return_value=Mock(stdout='')),
                patch.object(actions, 'VT', Mock(**{'read_text.return_value': vt})),
            ):
                with (
                    patch.object(actions, 'session', {'uid': 1000, 'pid': 1, 'backend_owner': ':1.2'}),
                    patch.object(actions, 'backend_owner', return_value=':1.3'),
                ):
                    with self.assertRaisesRegex(AssertionError, 'original backend lost its bus name'):
                        actions.vt({'expected': vt})
                with (
                    patch.object(actions, 'session', {'uid': 1000, 'pid': 1}),
                    patch.object(actions, 'listener', Mock(**{'poll.return_value': 2})),
                ):
                    with self.assertRaisesRegex(AssertionError, 'listen-only Wayland connection ended'):
                        actions.vt({'expected': vt})

    def test_daily_vt_waits_for_logind_after_the_kernel_switch(self):
        with (
            patch.object(actions, 'session', {'daily': True, 'pid': 42}),
            patch.object(actions, 'environ', return_value={'XDG_SESSION_ID': 'fixture'}),
            patch.object(actions, 'VT', Mock(**{'read_text.return_value': 'tty3\n'})),
            patch.object(actions.subprocess, 'run', side_effect=[
                Mock(stdout='yes\n', returncode=0), Mock(stdout='no\n', returncode=0),
            ]) as loginctl,
            patch.object(actions.time, 'sleep'),
            patch.object(actions, 'check_compositor') as compositor,
        ):
            self.assertEqual(actions.vt({'expected': 'tty3'})['vt'], 'tty3')
        self.assertEqual(loginctl.call_count, 2)
        self.assertEqual(loginctl.call_args.args[0], ['loginctl', 'show-session', 'fixture', '-p', 'Active', '--value'])
        compositor.assert_called_once_with()

    def test_drm_control_never_accepts_a_backend_on_wayland(self):
        for state in ('none', 'listener'):
            base = (
                patch.object(actions, 'session', {'uid': 1000, 'pid': 1, 'state': state}),
                patch.object(actions, 'labwc_pid', return_value=1),
                patch.object(actions, 'session_log', return_value=''),
                patch.object(actions, 'listener', None),
                patch.object(actions.subprocess, 'run', return_value=Mock(stdout='')),
            )
            with self.subTest(state=state), contextlib.ExitStack() as stack:
                for context in base:
                    stack.enter_context(context)
                # Activated by the frontend with sharing off: running, and no Wayland connection, is fine.
                for connections in (None, 0):
                    with patch.object(actions, 'backend_connections', return_value=connections):
                        actions.check_compositor()
                with patch.object(actions, 'backend_connections', return_value=1):
                    with self.assertRaisesRegex(AssertionError, 'input portal held a Wayland connection during a DRM control case'):
                        actions.check_compositor()

    def test_the_backend_state_needs_its_worker_until_sharing_goes_off(self):
        session = {'uid': 1000, 'pid': 1, 'state': 'backend', 'backend_owner': ':1.2', 'worker': True}
        with (
            patch.object(actions, 'session', session),
            patch.object(actions, 'labwc_pid', return_value=1),
            patch.object(actions, 'session_log', return_value=''),
            patch.object(actions, 'listener', None),
            patch.object(actions.subprocess, 'run', return_value=Mock(stdout='')),
            patch.object(actions, 'backend_owner', return_value=':1.2'),
        ):
            with patch.object(actions, 'backend_connections', return_value=1):
                actions.check_compositor()
            with patch.object(actions, 'backend_connections', return_value=0):
                with self.assertRaisesRegex(AssertionError, 'Wayland worker stopped during the run'):
                    actions.check_compositor()
                del session['backend_owner']
                session['worker'] = False
                actions.check_compositor()

    def test_only_a_closed_descriptor_can_be_ignored_by_pidfd_getfd(self):
        for error in (errno.EBADF, errno.EPERM, errno.ESRCH, errno.ENOSYS):
            def failed_getfd(*_):
                actions.ctypes.set_errno(error)
                return -1

            with (
                self.subTest(error=error),
                patch.object(actions, 'session', {'runtime': pathlib.Path('/fixture'), 'wayland': 'wayland-1'}),
                patch.object(actions.os, 'pidfd_open', return_value=10),
                patch.object(actions.os, 'listdir', return_value=['7']),
                patch.object(actions.os, 'readlink', return_value='socket:[1]'),
                patch.object(actions.os, 'close') as close,
                patch.object(actions.ctypes, 'CDLL', return_value=Mock(syscall=failed_getfd)),
            ):
                if error == errno.EBADF:
                    self.assertEqual(actions.wayland_connections(42), 0)
                else:
                    with self.assertRaises(OSError) as failed:
                        actions.wayland_connections(42)
                    self.assertEqual(failed.exception.errno, error)
                close.assert_called_once_with(10)

    def test_wayland_connections_are_read_from_the_outside(self):
        import socket
        import os
        with tempfile.TemporaryDirectory() as folder:
            path = pathlib.Path(folder) / 'wayland-1'
            server = socket.socket(socket.AF_UNIX)
            server.bind(str(path))
            server.listen(2)
            with patch.object(actions, 'session', {'runtime': pathlib.Path(folder), 'wayland': 'wayland-1'}):
                before = actions.wayland_connections(os.getpid())
                client = socket.socket(socket.AF_UNIX)
                client.connect(str(path))
                during = actions.wayland_connections(os.getpid())
                client.close()
                after = actions.wayland_connections(os.getpid())
            server.close()
        self.assertEqual((before, during, after), (0, 1, 0))

    def test_custom_verifies_each_transition(self):
        on = {'outputs': {vm.PRIMARY: {'enabled': True, 'modes': [CUSTOM]}}}
        off = {'outputs': {vm.PRIMARY: {'enabled': False}}}
        diagnostics = {'session_log': ''}
        abort = vm.GuestFailure("head_send_state: Assertion `found' failed")
        for responses, status, completed in (
            (({}, on, {}, off, {}, on), 'passed', 3),
            (({}, {'outputs': {vm.PRIMARY: PRIMARY}}, diagnostics), 'unverified', 1),
            (({}, on, {}, on, diagnostics), 'unverified', 2),
            (({}, on, {}, off, abort, diagnostics), 'compositor-assertion', 3),
        ):
            with self.subTest(status=status, completed=completed):
                guest = Mock()
                guest.request.side_effect = responses
                result = vm.custom(guest, {'outputs': {vm.PRIMARY: PRIMARY}})
                self.assertEqual(result['status'], status)
                operations = ['set-custom-mode', 'disable-output', 'reenable-custom-mode'][:completed]
                self.assertEqual([transition['operation'] for transition in result['transitions']], operations)
                if status != 'passed':
                    self.assertEqual(result['operation'], operations[-1])

    def test_incomplete_custom_evidence_is_reported_separately(self):
        @contextlib.contextmanager
        def boot(_disk, work, _evidence):
            guest = Mock()
            guest.request.return_value = {'first_boot_backend': 0, 'worker_connections': 1}
            if work.name == 'custom-none':
                guest.request.side_effect = vm.GuestFailure('not ready')
            yield guest

        with tempfile.TemporaryDirectory() as directory, contextlib.chdir(directory):
            disk = pathlib.Path('vm-work/output/disk.raw')
            disk.parent.mkdir(parents=True)
            disk.touch()
            log = io.StringIO()
            with (
                patch.object(vm, 'boot', boot),
                patch.object(vm, 'regular', return_value={'status': 'passed'}) as regular,
                patch.object(vm, 'custom', side_effect=[{'status': 'unverified'}, {'status': 'compositor-assertion'}]) as custom,
                patch.object(vm, 'daily', return_value=[]),
                patch.dict(os.environ, HOSTED, clear=True),
                contextlib.redirect_stdout(log),
            ):
                regular.__name__ = 'regular'
                custom.__name__ = 'custom'
                vm.main()
            result = json.loads(pathlib.Path('evidence/deskflow/result.json').read_text())
        self.assertEqual(result['gate'], 'passed')
        self.assertEqual(set(result['custom_incomplete']), {'custom-none', 'custom-listener'})
        self.assertEqual(result['custom_incomplete']['custom-none']['phase'], 'readiness')
        self.assertIn('DESKFLOW_CUSTOM_EVIDENCE_INCOMPLETE', log.getvalue())

    def test_daily_failure_fails_the_check_build_after_the_drm_runs(self):
        @contextlib.contextmanager
        def boot(_disk, _work, _evidence):
            guest = Mock()
            guest.request.return_value = {'first_boot_backend': 0, 'worker_connections': 1}
            yield guest

        with tempfile.TemporaryDirectory() as directory, contextlib.chdir(directory):
            disk = pathlib.Path('vm-work/output/disk.raw')
            disk.parent.mkdir(parents=True)
            disk.touch()
            with (
                patch.object(vm, 'boot', boot),
                patch.object(vm, 'regular', side_effect=lambda *_: {'status': 'passed'}) as regular,
                patch.object(vm, 'custom', side_effect=lambda *_: {'status': 'passed'}) as custom,
                patch.object(vm, 'daily', return_value=['log privacy']),
                patch.dict(os.environ, HOSTED, clear=True),
                contextlib.redirect_stdout(io.StringIO()),
            ):
                regular.__name__ = 'regular'
                custom.__name__ = 'custom'
                with self.assertRaisesRegex(SystemExit, 'DESKFLOW_VM_GATE_FAILED'):
                    vm.main()
            result = json.loads(pathlib.Path('evidence/deskflow/result.json').read_text())
        self.assertEqual(len(result['boots']), 6)
        self.assertEqual(result['daily'], {'status': 'failed', 'failed_checks': ['log privacy']})


class DeskflowSessionTest(unittest.TestCase):
    # Exact status and backend lines from run24-session-log-tail.txt.
    LIVE = '/org/freedesktop/portal/desktop/session/1_53/portal537083054'
    LEFTOVER = '/org/freedesktop/portal/desktop/session/1_53/portal1250790538'
    STATUS = (
        f'{LIVE}: app="org.deskflow.deskflow" enabled=true barriers=1 capturing=false',
        f'{LEFTOVER}: app="org.deskflow.deskflow" enabled=false barriers=0 capturing=false',
    )
    LOG = (
        f'2026-11-30T23:02:51.112534Z  INFO aresos_input_portal::portal: session started session={LEFTOVER} capabilities=3 clipboard_enabled=false\n'
        f'2026-11-30T23:02:51.127073Z  INFO aresos_input_portal::portal: session started session={LIVE} capabilities=3 clipboard_enabled=true\n'
        f'2026-11-30T23:02:51.129361Z  INFO aresos_input_portal::portal: handed EIS socket to client session={LIVE}\n'
    )
    SENDERS = {':1.53': 2934}
    CORES = (2934,)

    def test_one_session_keeps_the_original_armed_and_capture_checks(self):
        other_app = self.STATUS[0].replace('org.deskflow.deskflow', 'org.aresos.other')
        capturing = self.STATUS[0].replace('capturing=false', 'capturing=true')
        for line, armed, capture, expected in (
            (self.STATUS[0], True, None, self.LIVE),
            (self.STATUS[0], True, False, self.LIVE),
            (self.STATUS[0], True, True, None),
            (capturing, True, True, self.LIVE),
            (capturing, True, False, None),
            (self.STATUS[1], True, None, None),
            (self.STATUS[1], False, None, self.LEFTOVER),
            (self.STATUS[1], False, False, self.LEFTOVER),
            (self.STATUS[1], False, True, None),
            (self.STATUS[0].replace('enabled=true', 'enabled=false'), True, None, None),
            (self.STATUS[0].replace('barriers=1', 'barriers=0'), True, None, None),
            (other_app, False, None, None),
            ('no sessions', False, None, None),
        ):
            with self.subTest(line=line, armed=armed, capture=capture):
                result = actions.deskflow_session([line], armed=armed, capture=capture)
                self.assertEqual(result, (expected, None) if expected is not None else None)
                with patch.object(actions, 'status', return_value=line), patch.object(actions, 'core_pids') as cores:
                    self.assertEqual(actions.backend_session(armed=armed, capture=capture), expected)
                cores.assert_not_called()

    def test_run_24_inventory_returns_the_live_path_in_either_order(self):
        for lines in (self.STATUS, self.STATUS[::-1]):
            with self.subTest(lines=lines):
                self.assertEqual(actions.deskflow_session(lines, self.LOG, self.SENDERS, self.CORES, capture=False),
                                 (self.LIVE, self.LEFTOVER))
                self.assertIsNone(actions.deskflow_session(lines, self.LOG, self.SENDERS, self.CORES, capture=True))
        captured = (self.STATUS[0].replace('capturing=false', 'capturing=true'), self.STATUS[1])
        self.assertEqual(actions.deskflow_session(captured, self.LOG, self.SENDERS, self.CORES, capture=True),
                         (self.LIVE, self.LEFTOVER))

    def test_two_session_status_rejections(self):
        live, leftover = self.STATUS
        for label, lines in (
            ('leftover enabled', (live, leftover.replace('enabled=false', 'enabled=true'))),
            ('leftover armed', (live, leftover.replace('barriers=0', 'barriers=1'))),
            ('leftover capturing', (live, leftover.replace('capturing=false', 'capturing=true'))),
            ('live disabled', (live.replace('enabled=true', 'enabled=false'), leftover)),
            ('live lacks barriers', (live.replace('barriers=1', 'barriers=0'), leftover)),
            ('two live', (live, live.replace(self.LIVE, self.LEFTOVER))),
            ('three sessions', (live, leftover, leftover.replace(self.LEFTOVER, self.LEFTOVER + '3'))),
            ('different live app', (live.replace('org.deskflow.deskflow', 'org.aresos.other'), leftover)),
            ('different leftover app', (live, leftover.replace('org.deskflow.deskflow', 'org.aresos.other'))),
        ):
            for ordered in (lines, lines[::-1]):
                with self.subTest(label=label, lines=ordered):
                    self.assertIsNone(actions.deskflow_session(ordered, self.LOG, self.SENDERS, self.CORES))
                    self.assertIsNone(actions.deskflow_session(ordered, self.LOG, self.SENDERS, self.CORES, armed=False))

    def test_two_session_log_rejections(self):
        leftover_started, live_started, live_eis = self.LOG.splitlines(keepends=True)
        for label, log in (
            ('leftover clipboard true', self.LOG.replace('clipboard_enabled=false', 'clipboard_enabled=true')),
            ('leftover handed EIS', self.LOG + live_eis.replace(self.LIVE, self.LEFTOVER)),
            ('live clipboard false', self.LOG.replace('clipboard_enabled=true', 'clipboard_enabled=false')),
            ('live handed EIS twice', self.LOG + live_eis),
            ('live missing EIS', self.LOG.replace(live_eis, '')),
            ('live missing start', self.LOG.replace(live_started, '')),
            ('leftover missing start', self.LOG.replace(leftover_started, '')),
        ):
            with self.subTest(label=label):
                self.assertIsNone(actions.deskflow_session(self.STATUS, log, self.SENDERS, self.CORES))

    def test_two_session_core_rejections(self):
        other_sender = (self.STATUS[0], self.STATUS[1].replace('1_53', '1_54'))
        other_log = self.LOG.replace(self.LEFTOVER, self.LEFTOVER.replace('1_53', '1_54'))
        for label, lines, log, senders, cores in (
            ('different senders, same PID', other_sender, other_log, {':1.53': 2934, ':1.54': 2934}, self.CORES),
            ('different senders and PIDs', other_sender, other_log, {':1.53': 2934, ':1.54': 2935}, self.CORES),
            ('sender did not resolve', self.STATUS, self.LOG, {}, self.CORES),
            ('sender PID differs from core', self.STATUS, self.LOG, {':1.53': 2935}, self.CORES),
            ('no core', self.STATUS, self.LOG, self.SENDERS, ()),
            ('two cores', self.STATUS, self.LOG, self.SENDERS, (2934, 2935)),
        ):
            for ordered in (lines, lines[::-1]):
                with self.subTest(label=label, lines=ordered):
                    self.assertIsNone(actions.deskflow_session(ordered, log, senders, cores))

    def test_daily_armed_requires_a_clipboard_grant_for_its_live_path(self):
        pid, = self.CORES
        core_env = {'WAYLAND_DISPLAY': 'wayland-fixture', 'DBUS_SESSION_BUS_ADDRESS': 'fixture'}
        session = {'wayland': 'wayland-fixture', 'bus': 'fixture'}
        with (
            tempfile.TemporaryDirectory() as directory,
            patch.object(actions, 'PROC', pathlib.Path(directory)),
            patch.object(actions, 'session', session),
            patch.object(actions, 'daily_state', {}),
            patch.object(actions, 'status', return_value=self.STATUS[0]) as status,
            patch.object(actions, 'session_log') as log,
            patch.object(actions, 'core_pids', return_value=list(self.CORES)),
            patch.object(actions, 'backend_owner', return_value=':1.55'),
            patch.object(actions, 'backend_pid', side_effect={':1.53': pid, ':1.55': 2950}.__getitem__),
            patch.object(actions, 'environ', return_value=core_env),
            patch.object(actions, 'wayland_connections', return_value=1),
        ):
            core = pathlib.Path(directory) / str(pid)
            core.mkdir()
            (core / 'cgroup').write_text('0::/app-aresos-org.deskflow.deskflow-0123456789abcdef.scope\n')
            request = {'op': 'armed', 'monitor': False}
            live_started = self.LOG.splitlines(keepends=True)[1]
            for rejected in (live_started.replace('clipboard_enabled=true', 'clipboard_enabled=false'),
                             live_started.replace(self.LIVE, self.LIVE + '0')):
                with self.subTest(log=rejected), self.assertRaisesRegex(AssertionError, 'confirmed clipboard grant'):
                    log.return_value = rejected
                    actions.daily_server(request)

            log.return_value = live_started
            result = actions.daily_server(request)
            self.assertEqual(result['session'], self.LIVE)
            self.assertIsNone(result['leftover'])
            self.assertIsNone(result['clipboard_retried'])

            old_path = self.LIVE + '0'
            status.side_effect = [self.STATUS[0].replace(self.LIVE, old_path), self.STATUS[0]]
            with patch.object(actions.time, 'sleep'):
                result = actions.daily_server(dict(request, previous_session=old_path))
            self.assertEqual(result['session'], self.LIVE)
            status.side_effect = None

            status.return_value = '\n'.join(self.STATUS[::-1])
            log.return_value = self.LOG
            core_env['XDG_STATE_HOME'] = str(core)
            (core / 'Deskflow.state').write_text('[server]\nxdpClipboardRetried=true\n')
            result = actions.daily_server(request)
            self.assertEqual(result['session'], self.LIVE)
            self.assertEqual(result['leftover'], self.LEFTOVER)
            self.assertIs(result['clipboard_retried'], True)

            status.return_value = self.STATUS[0]
            self.assertIsNone(actions.daily_server(request)['leftover'])

    def test_wrapper_records_a_tolerated_path_once_in_diagnostics_and_shutdown(self):
        counts = {self.LEFTOVER: 1}
        with (
            tempfile.TemporaryDirectory() as state,
            patch.object(actions, 'status', return_value='\n'.join(self.STATUS)),
            patch.object(actions, 'core_pids', return_value=list(self.CORES)),
            patch.object(actions, 'environ', return_value={'XDG_STATE_HOME': state}),
            patch.object(actions, 'bus', return_value='u 2934') as bus,
            patch.object(actions, 'session_log', return_value=self.LOG),
            patch.object(actions, 'session', {'daily': True, 'home': pathlib.Path('/fixture')}),
            patch.object(actions, 'daily_state', {}),
            patch.object(actions, 'backend_connections', return_value=1),
            patch.object(actions, 'guest_command', return_value=Mock(stdout='\n'.join(self.STATUS), returncode=0)),
        ):
            self.assertEqual(actions.backend_session(), self.LIVE)
            bus.assert_called_once_with('call', actions.DBUS_SERVICE, actions.DBUS_PATH, actions.DBUS_SERVICE,
                                        'GetConnectionUnixProcessID', 's', ':1.53')
            self.assertEqual(actions.backend_session(), self.LIVE)
            bus.side_effect = AssertionError('sender disappeared')
            self.assertIsNone(actions.backend_session())
            (pathlib.Path(state) / 'Deskflow.state').write_text('[server]\nxdpClipboardRetried=false\n')
            evidence = actions.diagnostics({})
            self.assertEqual(evidence['leftover_sessions_tolerated'], counts)
            self.assertIs(evidence['clipboard_retried'], False)
            # Test the evidence used by poweroff without invoking the guest's shutdown action.
            self.assertEqual(actions.daily_session_evidence(self.CORES),
                             {'leftover_sessions_tolerated': counts, 'clipboard_retried': False})
            self.assertIsNone(actions.daily_session_evidence(())['clipboard_retried'])

    def test_daily_result_counts_each_boot_snapshot_once(self):
        key = 'leftover_sessions_tolerated'
        counts = {self.LEFTOVER: 1}

        @contextlib.contextmanager
        def boot(_disk, _work, _evidence):
            guest = Mock()
            guest.request.return_value = {'first_boot_backend': 0, 'worker_connections': 1}
            yield guest

        def daily_result(_disk, _work, evidence):
            for name in ('daily-use', 'reboot-on'):
                operations = evidence / name / 'operations.jsonl'
                operations.parent.mkdir()
                operations.write_text(''.join(json.dumps({'result': {key: counts}}) + '\n' for _ in range(2)))
            return []

        with tempfile.TemporaryDirectory() as directory, contextlib.chdir(directory):
            disk = pathlib.Path('vm-work/output/disk.raw')
            disk.parent.mkdir(parents=True)
            disk.touch()
            with (
                patch.object(vm, 'boot', boot),
                patch.object(vm, 'regular', return_value={'status': 'passed'}) as regular,
                patch.object(vm, 'custom', return_value={'status': 'passed'}) as custom,
                patch.object(vm, 'daily', side_effect=daily_result),
                patch.dict(os.environ, HOSTED, clear=True),
                contextlib.redirect_stdout(io.StringIO()),
            ):
                regular.__name__ = 'regular'
                custom.__name__ = 'custom'
                vm.main()
            result = json.loads(pathlib.Path('evidence/deskflow/result.json').read_text())
        self.assertEqual(result['daily'], {'status': 'passed', 'failed_checks': [], key: {self.LEFTOVER: 2}})
