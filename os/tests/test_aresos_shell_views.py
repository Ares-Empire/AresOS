"""Package 53a: authenticated views, home snapshots and two-screen window behavior."""
from itertools import product
import json
import os
import pathlib
import queue
import secrets
import stat
import subprocess
import threading
import unittest
from unittest import mock

from test_aresos_shell import (ALL, Base, Conn, FakeCompositor, INSTANCE, NONCE, REGISTRY, ROOT, shell,
                               wire_state, wire_toplevel)

EXAMPLES = ROOT / 'mod/src/test/resources/shell-1.2'
TOKEN = 'A' * 43
WIRE = 'aresos-shell/1.2'
WEB = shell.App('test-web', 'Test Web', argv=('/usr/bin/test-web',), discovered=True, instance='single',
                app_ids=('org.test.Web',))
GAME = 'aresos-desktop'
NOTEPAD = 'org.kde.kwrite'
TERMINAL = 'aresos.terminal'


def example(name):
    return json.loads((EXAMPLES / f'{name}.json').read_text())


def house(app_id='notepad', **changes):
    return dict({'id': app_id, 'short': 'test', 'group': 'system_tools', 'cells': 'a' * 144}, **changes)


class ViewBase(Base):
    @staticmethod
    def discovery():
        return shell.Discovery(shell.Catalogue(REGISTRY, entry_dirs=(), deployments=(), executable=lambda _: True))

    def start(self, *, tracked=False, token=TOKEN, status=shell.no_status, catalogue=None, windows=None,
              nonce=NONCE, home_file=None):
        if tracked and windows is None:
            windows = shell.Windows(self.clock)
        registry = (catalogue.apps, catalogue.revision) if catalogue is not None else shell.load_registry(REGISTRY)
        if catalogue is None:
            registry[0][WEB.id] = WEB
        helper = shell.Helper(REGISTRY, INSTANCE, nonce, self.journal, launcher=self.launcher(), windows=windows,
                              activate=self.activate, clock=self.clock, executable=lambda _: True,
                              registry=registry, status=status, view_token=token, catalogue=catalogue,
                              home_file=home_file)
        self.addCleanup(helper.watcher.stop)
        if home_file is not None:
            self.addCleanup(helper.home_writer.stop)
        return helper

    def call(self, helper, conn, op, request_id='r-1', **fields):
        return self.send(helper, conn, dict(protocol=WIRE, op=op, id=request_id, **fields))

    @staticmethod
    def send(helper, conn, message):
        previous = len(conn.sent)
        helper.receive(conn, json.dumps(message, ensure_ascii=False).encode() + b'\n')
        return next((reply for reply in conn.sent[previous:] if 'ok' in reply), None)

    def desktop(self, helper, minor=2):
        conn = Conn()
        helper.connected(conn)
        reply = self.call(helper, conn, 'hello', major=1, minor=minor, instance=INSTANCE, nonce=NONCE,
                          capabilities=[*ALL, 'apps_changed', 'shell_covered', 'home_changed', 'apps_running'])
        self.assertTrue(reply['ok'], reply)
        return conn

    def view(self, helper, name='laptop-home'):
        conn = Conn()
        helper.connected(conn)
        reply = self.send(helper, conn, dict(example('view-hello-request'), view=name))
        self.assertTrue(reply['ok'], reply)
        self.assertEqual(conn.sent[1]['event'], 'apps_running')
        return conn

    def publish(self, helper, conn, apps, *, revision='17', part=0, last=True, **fields):
        if part == 0:
            fields.setdefault('palette', {'a': '#aabbcc'})
        return self.call(helper, conn, 'publish_home', revision=revision, part=part, last=last, apps=apps, **fields)

    @staticmethod
    def show(windows, handle, app_id, *, active=False, outputs=(), maximized=False, parent=0):
        windows.new(handle)
        windows.app_id(handle, app_id)
        windows.state(handle, active, maximized=maximized)
        windows.parent(handle, parent)
        for output in outputs:
            windows.output(handle, output, True)
        windows.done(handle)


class AuthenticationTest(ViewBase):
    def test_only_a_well_formed_desktop_hello_gets_not_ready_without_a_nonce(self):
        helper = self.start(nonce=None)
        view = self.view(helper)
        nonce = secrets.token_urlsafe(24)
        token = secrets.token_urlsafe(32)
        hello = dict(major=1, minor=2, instance=INSTANCE, nonce=nonce)
        cases = (({}, 'not_ready'), ({'instance': 'wrong'}, 'not_authorized'),
                 ({'role': []}, 'not_authorized'), ({'token': token}, 'not_authorized'),
                 ({'nonce': None}, 'not_authorized'), ({'nonce': 4}, 'not_authorized'),
                 ({'nonce': 'short'}, 'not_authorized'), ({'nonce': 'a' * 129}, 'not_authorized'))
        with mock.patch.object(shell.LOG, 'disabled', False), self.assertLogs(shell.LOG, 'INFO') as logs:
            for overrides, error in cases:
                conn = Conn()
                helper.connected(conn)
                reply = self.call(helper, conn, 'hello', **(hello | overrides))
                self.assertEqual(reply['error'], error)
                self.assertTrue(conn.closing)
            conn = Conn()
            helper.connected(conn)
            self.assertEqual(self.call(helper, conn, 'hello', major=1, minor=2, instance=INSTANCE)['error'],
                             'not_authorized')
        self.assertFalse(any(secret in line for secret in (nonce, token) for line in logs.output))
        self.assertIsNone(self.call(helper, view, 'get_home')['revision'])
        helper.apply_session_state(shell.SessionState(1, NONCE, False, 'starting'))
        conn = Conn()
        helper.connected(conn)
        self.assertEqual(self.call(helper, conn, 'hello', **hello)['error'], 'not_authorized')
        self.assertIsNone(helper.desktop)
        self.desktop(helper)

    def test_view_focus_requires_an_authenticated_view_and_a_boolean(self):
        helper = self.start()
        desktop, view = self.desktop(helper), self.view(helper)
        self.assertEqual(self.call(helper, desktop, 'view_focus', focused=True)['error'], 'invalid_state')
        for fields in ({}, {'focused': 1}, {'focused': 'true'}, {'focused': None}):
            with self.subTest(fields=fields):
                self.assertEqual(self.call(helper, view, 'view_focus', **fields)['error'], 'malformed')
        self.assertFalse(view.focused)

    def test_a_1_2_view_gets_nothing_of_the_native_search(self):
        # Package 366: search_view, view_alive and notices are 1.3 grants. A 1.2 view, also one named home that asks
        # for all of them, gets the reply it gets today, no search_requested, and view_alive stays invalid_state.
        for name in ('laptop-home', 'home'):
            with self.subTest(view=name):
                helper = self.start()
                plain, asking = Conn(), Conn()
                replies = []
                for conn, more in ((plain, []), (asking, ['search_view', 'view_alive', 'notices'])):
                    helper.connected(conn)
                    hello = example('view-hello-request')
                    replies.append(self.send(helper, conn, dict(hello, view=name,
                                                                capabilities=hello['capabilities'] + more)))
                self.assertEqual(replies[0], replies[1])
                self.assertTrue({'search_view', 'view_alive', 'notices'}.isdisjoint(replies[1]['capabilities']))
                self.assertEqual(self.call(helper, asking, 'view_alive')['error'], 'invalid_state')
                helper.search()
                helper.emit_to(asking, 'search_requested')
                self.assertEqual(asking.events('search_requested'), [])
                # Its view_focus is today's request, whatever else it carries.
                self.assertTrue(self.call(helper, asking, 'view_focus', focused=True, surface='search')['ok'])
                self.assertEqual((asking.focused, asking.focus_surface), (True, None))

    def test_only_desktop_launches_cancel_a_pending_return(self):
        helper = self.start(tracked=True)
        desktop, view = self.desktop(helper), self.view(helper)
        pending = (self.clock() + shell.HANDOFF, True, 7)
        helper.discovered_closing[WEB.id] = pending
        self.assertTrue(self.call(helper, view, 'open_app', app_id='notepad')['ok'])
        self.assertEqual(helper.discovered_closing[WEB.id], pending)
        self.assertTrue(self.call(helper, desktop, 'open_app', app_id='notepad')['ok'])
        self.assertEqual(helper.discovered_closing[WEB.id], (pending[0], False, pending[2]))

    def test_view_leaves_desktop_connection_readiness_window_rules_and_returns_alone(self):
        status = mock.Mock()
        helper = self.start(tracked=True, status=status)
        desktop = self.desktop(helper, minor=1)
        helper.tick()
        helper.discovered_closing[WEB.id] = (self.clock() + shell.HANDOFF, True, 7)
        self.assertIsNone(helper.world)
        with mock.patch.object(helper, 'cancel_returns') as cancel, \
                mock.patch.object(helper.windows, 'set_registry') as set_registry:
            view = self.view(helper)
            cancel.assert_not_called()
            set_registry.assert_not_called()
        self.assertIs(helper.desktop, desktop)
        self.assertFalse(desktop.closing)
        self.assertEqual(helper.window_minor, 1)
        self.assertFalse(helper.windows_pending)
        self.assertEqual(helper.discovered_closing, {WEB.id: (self.clock() + shell.HANDOFF, True, 7)})
        # The helper's own `windows` report at its start (package 25) and the desktop's connection: the view
        # added no line.
        self.assertEqual(status.call_args_list, [mock.call(event='windows', count=0, names=[]),
                                                 mock.call(event='desktop_connected')])
        for op in ('world_ready', 'heartbeat', 'publish_home', 'request_power', 'future_op'):
            reply = self.call(helper, view, op, instance=INSTANCE, nonce=NONCE, ready=True,
                              world={'desktop': True, 'id': 'world'})
            self.assertEqual(reply['error'], 'invalid_state')
        self.assertIsNone(helper.world)
        self.assertIsNone(helper.last_heartbeat)
        self.assertEqual(status.call_count, 2)
        replacement = self.desktop(helper, minor=2)
        self.assertFalse(view.closing)
        self.assertTrue(desktop.closing)
        self.assertTrue(self.call(helper, replacement, 'world_ready', instance=INSTANCE, nonce=NONCE,
                                  world={'desktop': True, 'id': 'world'})['ok'])
        status.assert_called_with(event='world_ready', world='world')

    def test_role_credentials_and_view_names(self):
        helper = self.start()
        view = example('view-hello-request')
        game = {key: val for key, val in view.items() if key not in {'role', 'view', 'token', 'requires'}}
        game['nonce'] = NONCE
        refusals = [
            (dict(game, instance='wrong'), 'not_authorized'),
            (dict(game, role='view', view='laptop-home'), 'not_authorized'),
            (dict(game, role='other'), 'not_authorized'),
            (dict(view, role='desktop'), 'not_authorized'),
            (dict(view, nonce=None), 'not_authorized'),
            (dict(view, token='ü' * 43), 'not_authorized'),
            (dict(view, view=None), 'malformed'),
            (dict(view, view='x' * 33), 'malformed'),
            (dict(view, minor=1), 'incompatible_version'),
        ]
        for message, error in refusals:
            with self.subTest(error=error, fields=set(message)):
                conn = Conn()
                helper.connected(conn)
                self.assertEqual(self.send(helper, conn, message)['error'], error)
                self.assertTrue(conn.closing)
                self.assertFalse(conn.authenticated)
                self.assertIsNone(helper.desktop)
                self.assertEqual(helper.views, {})
        conn = Conn()
        helper.connected(conn)
        self.assertTrue(self.send(helper, conn, dict(game, role='desktop'))['ok'])
        self.assertIs(helper.desktop, conn)

    def test_missing_empty_malformed_and_wrong_token_have_the_same_wire_refusal(self):
        wrong = example('view-hello-wrong-token-request')
        expected = example('view-hello-wrong-token-reply')
        for token in (None, '', 'malformed-synthetic-value', TOKEN):
            with self.subTest(configured=bool(token)), mock.patch.object(shell.LOG, 'disabled', False), \
                    self.assertLogs(shell.LOG, level='WARNING') as logs:
                helper = self.start(token=token)
                for _ in range(2):
                    conn = Conn()
                    helper.connected(conn)
                    self.assertEqual(self.send(helper, conn, wrong), expected)
                    self.assertTrue(conn.closing)
                malformed = sum('ignoring a malformed ARESOS_VIEW_TOKEN' in line for line in logs.output)
                self.assertEqual(malformed, int(token == 'malformed-synthetic-value'))
                self.assertNotIn('malformed-synthetic-value', '\n'.join(logs.output))
                self.assertNotIn(wrong['token'], '\n'.join(logs.output))

    def test_build_reads_the_token_once_and_children_get_only_public_environment(self):
        env = dict(os.environ, ARESOS_VIEW_TOKEN=TOKEN, ARESOS_LAUNCH_NONCE=NONCE,
                   ARESOS_DESKTOP_INSTANCE=INSTANCE, NOTIFY_SOCKET='/run/fake', WAYLAND_DISPLAY='test-display')
        launcher = shell.ScopeLauncher(popen=self.popen, run=self.systemctl, environ=env)
        with mock.patch.object(shell, 'desktop_directories', return_value=()), \
                mock.patch.object(shell, 'flatpak_deployments', return_value=()):
            helper, _ = shell.build(REGISTRY, INSTANCE, NONCE, self.journal, environ=env, launcher=launcher,
                                    connect=mock.Mock(side_effect=shell.WaylandError('test has no compositor')))
        self.addCleanup(helper.catalogue.stop)
        self.addCleanup(helper.watcher.stop)
        helper.icons.stop()
        helper.icons = None
        helper.executable = lambda _: True
        env['ARESOS_VIEW_TOKEN'] = 'B' * 43
        view = self.view(helper)
        self.assertTrue(self.call(helper, view, 'open_app', app_id='terminal')['ok'])
        app_env = self.popen.call_args.kwargs['env']
        systemctl = mock.Mock(return_value=mock.Mock(returncode=0, stdout=''))
        with mock.patch.dict(os.environ, env, clear=True):
            self.assertEqual(shell.query_scopes({'example.scope'}, systemctl), {'example.scope': shell.GONE})
        scope_env = systemctl.call_args.kwargs['env']
        for child in (app_env, scope_env):
            self.assertTrue(set(child).isdisjoint(shell.PRIVATE_ENVIRONMENT))
            self.assertEqual(child['WAYLAND_DISPLAY'], 'test-display')

    def test_same_name_replaces_only_that_view_and_a_fifth_name_is_busy(self):
        helper = self.start()
        desktop = self.desktop(helper)
        first = self.view(helper)
        others = [self.view(helper, f'view-{index}') for index in range(3)]
        refused = Conn()
        helper.connected(refused)
        self.assertEqual(self.send(helper, refused, example('view-hello-busy-request')),
                         example('view-hello-busy-reply'))
        self.assertTrue(refused.closing)
        latest = self.view(helper)
        self.assertTrue(first.closing)
        self.assertIs(helper.views['view:laptop-home'], latest)
        helper.disconnected(first)
        self.assertIs(helper.views['view:laptop-home'], latest)
        self.assertFalse(desktop.closing)
        self.assertTrue(all(not conn.closing for conn in others))

    def test_a_view_name_in_use_never_gives_way_and_a_ninth_name_is_busy(self):
        helper = self.start()
        laptop = self.view(helper)  # connected throughout, with no record of its own
        launched = {}
        for number in range(shell.MAX_VIEW_NAMES - 1):
            conn = self.view(helper, f'name-{number}')
            launched[number] = self.call(helper, conn, 'open_app', 'same', app_id='terminal')['launch_id']
            helper.disconnected(conn)
        late = Conn()
        helper.connected(late)
        refused = self.send(helper, late, dict(example('view-hello-request'), view='one-more'))
        self.assertEqual((refused['ok'], refused['error']), (False, 'busy'))
        self.assertTrue(late.closing)
        self.assertEqual(len(helper.journal.view_clients), shell.MAX_VIEW_NAMES)
        # No other name's records count against a name that is let in.
        self.assertEqual(self.call(helper, laptop, 'open_app', 'mine', app_id='notepad')['state'], 'starting')
        self.now[0] += 1
        again = self.view(helper, 'name-0')
        self.assertEqual(self.call(helper, again, 'open_app', 'same', app_id='terminal')['launch_id'], launched[0])
        helper.disconnected(again)
        # Gone for longer than any request ID can be resent: the name longest away gives way, and only then.
        self.now[0] += shell.REPLAY_HORIZON
        self.view(helper, 'one-more')
        self.assertNotIn('view:name-1', helper.journal.view_clients)
        self.assertFalse(any(client == 'view:name-1' for client, _ in helper.journal.entries))
        self.assertIn('view:laptop-home', helper.journal.view_clients)
        self.assertIn(launched[1], helper.app_launches['terminal'].running)
        self.assertEqual(self.popen.call_count, len(launched) + 1)


class LaunchIsolationTest(ViewBase):
    def test_pending_and_replayed_request_ids_are_scoped_to_the_client(self):
        helper = self.start()
        desktop, view = self.desktop(helper), self.view(helper)
        game_check, view_check = shell.LaunchCheck(), shell.LaunchCheck()
        with mock.patch.object(shell, 'CHECK_WAIT', 0), \
                mock.patch.object(helper.checks, 'start', side_effect=[game_check, view_check]):
            self.assertIsNone(self.call(helper, desktop, 'open_app', 'same', app_id='terminal'))
            self.assertIsNone(self.call(helper, view, 'open_app', 'same', app_id='notepad'))
            self.assertEqual(self.call(helper, view, 'open_app', 'same', app_id='terminal')['error'],
                             'request_id_reused')
        self.assertEqual(set(dict(helper.pending_checks())), {(shell.DESKTOP, 'same'), ('view:laptop-home', 'same')})
        for check, argv in ((game_check, ('/usr/bin/foot',)), (view_check, ('/usr/bin/kwrite',))):
            check.result = (argv, '~', None)
            check.done.set()
        helper.tick()
        launched_game, launched_view = desktop.sent[-1], view.sent[-1]
        for conn, reply, app_id in ((desktop, launched_game, 'terminal'), (view, launched_view, 'notepad')):
            self.assertEqual((reply['ok'], reply['request_id'], reply['app_id']), (True, 'same', app_id))
            self.assertEqual(self.call(helper, conn, 'open_app', 'same', app_id=app_id), reply)
        self.assertNotEqual(launched_game['launch_id'], launched_view['launch_id'])
        self.assertEqual(self.popen.call_count, 2)

    def test_rotating_view_names_never_pass_the_launch_cap_or_grow_the_saved_state(self):
        helper = self.start()
        desktop = self.desktop(helper)
        busy = started = 0
        for number in range(shell.MAX_VIEW_NAMES + 2):
            conn = Conn()
            helper.connected(conn)
            hello = self.send(helper, conn, dict(example('view-hello-request'), view=f'rotating-{number}'))
            if not hello['ok']:
                self.assertEqual(hello['error'], 'busy')
                busy += 1
                continue
            for index in range(shell.VIEW_JOURNAL_LIMIT):
                reply = self.call(helper, conn, 'open_app', f'o-{index}', app_id='terminal')
                self.assertIn(reply.get('error'), (None, 'journal_full'))
                started += reply['ok']
                if reply['ok']:
                    self.active_units.add(self.launch_for(helper, conn.client, f'o-{index}').entry['unit'])
            helper.disconnected(conn)
        self.assertEqual(busy, 2)
        self.assertEqual(started, shell.MAX_VIEW_LAUNCHES)
        self.assertEqual(self.popen.call_count, shell.MAX_VIEW_LAUNCHES)
        self.assertEqual(len(list(helper.launch_entries())), shell.MAX_VIEW_LAUNCHES)
        with pathlib.Path(self.journal).open() as handle:
            saved = json.load(handle)
        self.assertEqual(len(saved['active_launches']), shell.MAX_VIEW_LAUNCHES)
        self.assertEqual(saved['scope_owners'], dict.fromkeys(self.active_units, 'view'))
        self.assertEqual(list(saved['view_launches']), ['rotating-0'])
        # The desktop's room is its own.
        self.assertEqual(self.call(helper, desktop, 'open_app', 'own', app_id='terminal')['state'], 'starting')
        # Scope ownership survives a restart, and the next admission sees an ended scope without a watcher pass.
        self.active_units.add(self.launch_for(helper, desktop.client, 'own').entry['unit'])
        restarted = self.start()
        late = self.view(restarted, 'rotating-1')
        refusal = self.call(restarted, late, 'open_app', 'late', app_id='terminal')
        self.assertEqual(refusal['protocol'], WIRE)
        self.assertEqual((refusal['ok'], refusal['error'], refusal['message']),
                         (False, 'journal_full', 'too many launches in the last few minutes; try again shortly'))
        self.assertEqual(self.popen.call_count, shell.MAX_VIEW_LAUNCHES + 1)
        ended = next(launch for launch in helper.launch_entries() if launch.origin[0] != shell.DESKTOP)
        self.active_units.remove(ended.entry['unit'])
        self.assertEqual(self.call(restarted, late, 'open_app', 'late', app_id='terminal')['state'], 'starting')

    def test_a_reviewed_launch_holds_a_view_slot_after_its_launcher_exits(self):
        helper = self.start(tracked=True)
        laptop, other = self.view(helper), self.view(helper, 'another-view')
        reply = self.call(helper, laptop, 'open_app', 'launcher', app_id='terminal')
        self.assertEqual(reply.get('state'), 'starting', reply)
        launch = self.launch_for(helper, laptop.client, 'launcher')
        unit = launch.entry['unit']

        # The launcher's child maps a window and stays in the launcher's scope.
        self.active_units.add(unit)
        self.show(helper.windows, 3, TERMINAL, active=True)
        helper.windows_changed()
        self.assertEqual((launch.entry['state'], launch.handles), ('focused', {3}))

        for number in range(shell.MAX_VIEW_LAUNCHES - 1):
            reply = self.call(helper, laptop, 'open_app', f'filler-{number}', app_id='notepad')
            self.assertEqual(reply.get('state'), 'starting', reply)
            self.active_units.add(self.launch_for(helper, laptop.client, f'filler-{number}').entry['unit'])
        launch.process.code = 0
        helper.tick()
        self.assertIsNone(launch.process)

        # The second view has replay room. Admission sees the child before any watcher pass sees its scope.
        reply = self.call(helper, other, 'open_app', 'next', app_id='notepad')
        self.assertEqual((reply['ok'], reply.get('error'), reply.get('message')),
                         (False, 'journal_full', 'too many launches in the last few minutes; try again shortly'))
        self.assertEqual(self.popen.call_count, shell.MAX_VIEW_LAUNCHES)

        self.active_units.remove(unit)
        reply = self.call(helper, other, 'open_app', 'next', app_id='notepad')
        self.assertEqual(reply.get('state'), 'starting', reply)
        self.assertEqual(self.popen.call_count, shell.MAX_VIEW_LAUNCHES + 1)
        self.assertEqual((launch.entry['state'], launch.handles), ('focused', {3}))

    def test_unreadable_scope_list_refuses_a_view_and_allows_the_desktop(self):
        helper = self.start()
        laptop, desktop = self.view(helper), self.desktop(helper)
        run = mock.Mock(wraps=helper.watcher.run)
        helper.watcher.run = run
        answers = ((1, ''), (0, 'not a scope list'), OSError('busy'),
                   (0, 'app-aresos-other.scope loaded unexpected running'),
                   subprocess.TimeoutExpired(shell.LIST_SCOPES, 1.0))
        for number, answer in enumerate(answers):
            with self.subTest(answer=answer):
                self.scope_answer = answer
                run.reset_mock()
                reply = self.call(helper, laptop, 'open_app', 'retry', app_id='terminal')
                self.assertEqual((reply['protocol'], reply['ok'], reply.get('error'), reply.get('message')),
                                 (WIRE, False, 'journal_full',
                                  'too many launches in the last few minutes; try again shortly'))
                self.assertNotIn((laptop.client, 'retry'), helper.journal.entries)
                self.assertEqual(self.popen.call_count, number)
                reply = self.call(helper, desktop, 'open_app', f'desktop-{number}', app_id='terminal')
                self.assertEqual(reply.get('state'), 'starting', reply)
                self.assertEqual([call.kwargs['timeout'] for call in run.call_args_list], [1.0, 1.0])
        run.reset_mock()
        unit = 'app-aresos-test.scope'
        helper.watcher.watch({unit})
        helper.watcher.check()
        run.assert_called_once()
        self.assertEqual(run.call_args.kwargs['timeout'], shell.SCOPE_TIMEOUT)
        self.assertEqual(helper.watcher.take(), [{unit: shell.UNKNOWN}])
        self.scope_answer = None
        reply = self.call(helper, laptop, 'open_app', 'retry', app_id='terminal')
        self.assertEqual(reply.get('state'), 'starting', reply)
        self.assertEqual(self.popen.call_count, len(answers) + 1)

    def test_ended_single_instance_handoffs_leave_room_for_laptop_home(self):
        helper = self.start(tracked=True)
        laptop, other = self.view(helper), self.view(helper, 'another-view')
        self.show(helper.windows, 3, WEB.app_ids[0], active=True)
        helper.windows_changed()

        # Use two view names so the 32-entry replay table for either name still has room.
        for number in range(shell.MAX_VIEW_LAUNCHES + 1):
            view = laptop if number % 2 == 0 else other
            request_id = f'handoff-{number}'
            reply = self.call(helper, view, 'open_app', request_id, app_id=WEB.id)
            self.assertEqual(reply.get('state'), 'starting', reply)
            launch = self.launch_for(helper, view.client, request_id)
            self.active_units.add(launch.entry['unit'])
            launch.process.code = 0
            self.active_units.remove(launch.entry['unit'])
            helper.tick()
            self.assertIsNone(launch.process)
            self.assertEqual(launch.handles, {3})
            self.assertIn(launch.entry['state'], ('focused', 'background'))

        next_open = self.call(helper, laptop, 'open_app', 'another-app', app_id='terminal')
        self.assertEqual(next_open.get('state'), 'starting', next_open)
        self.assertEqual(self.popen.call_count, shell.MAX_VIEW_LAUNCHES + 2)
        self.assertEqual(self.call(helper, laptop, 'open_app', 'handoff-0', app_id=WEB.id)['state'], 'focused')

        # The watcher can retire the ended trackers after their replay histories give way.
        self.scope_pass(helper)
        helper.disconnected(other)
        self.now[0] += shell.REPLAY_HORIZON
        for number in range(shell.MAX_VIEW_NAMES - 1):
            helper.disconnected(self.view(helper, f'new-{number}'))
        helper.tick()
        self.assertNotIn(other.client, helper.journal.view_clients)
        self.assertNotIn(other.client, {launch.origin[0] for launch in helper.launch_entries()})
        with pathlib.Path(self.journal).open() as handle:
            self.assertNotIn(other.client, {client for client, _, _ in json.load(handle)['active_launches']})

    def test_view_cannot_fill_desktop_journal(self):
        helper = self.start()
        view, desktop = self.view(helper), self.desktop(helper)
        for index in range(32):
            self.assertTrue(self.call(helper, view, 'open_app', f'v-{index}', app_id='terminal')['ok'])
        self.assertEqual(self.call(helper, view, 'open_app', 'v-32', app_id='terminal')['error'], 'journal_full')
        self.assertTrue(self.call(helper, desktop, 'open_app', 'v-0', app_id='notepad')['ok'])
        self.assertEqual(self.popen.call_count, 33)

    def test_a_fifth_view_name_evicts_nothing_and_every_reply_still_replays(self):
        helper = self.start()
        desktop = self.desktop(helper)
        self.assertTrue(self.call(helper, desktop, 'open_app', 'same', app_id='notepad')['ok'])
        names = ('a', 'b', 'c', 'd', 'e')
        first = {}
        for name in names:
            conn = self.view(helper, name)
            first[name] = self.call(helper, conn, 'open_app', 'same', app_id='terminal')
            self.assertTrue(first[name]['ok'])
            helper.disconnected(conn)
        self.assertEqual(self.popen.call_count, 6)
        with pathlib.Path(self.journal).open() as handle:
            saved = json.load(handle)
        self.assertEqual(list(saved['view_launches']), list(names))
        self.assertNotIn('view_replays', saved)
        self.assertIn('same', saved['launches'])
        self.active_units = {launch.entry['unit'] for launch in helper.launch_entries()}
        for current in (helper, self.start()):
            for name in names:
                conn = self.view(current, name)
                again = self.call(current, conn, 'open_app', 'same', app_id='terminal')
                self.assertEqual((again['launch_id'], again['state']), (first[name]['launch_id'], 'starting'))
                self.assertEqual(self.call(current, conn, 'open_app', 'same', app_id='notepad')['error'],
                                 'request_id_reused')
                current.disconnected(conn)
        self.assertEqual(self.popen.call_count, 6)

    def test_app_state_only_reaches_its_client_after_reconnect_and_restart(self):
        helper = self.start(tracked=True)
        desktop, view, unrelated = self.desktop(helper), self.view(helper), self.view(helper, 'another')
        game = self.call(helper, desktop, 'open_app', 'same', app_id='notepad')
        launch = self.call(helper, view, 'open_app', 'same', app_id=WEB.id)
        windows = helper.windows
        self.show(windows, 1, GAME)
        self.show(windows, 2, NOTEPAD)
        self.show(windows, 3, WEB.app_ids[0], active=True)
        helper.windows_changed()
        self.assertEqual([event['launch_id'] for event in view.events('app_state')], [launch['launch_id']])
        self.assertEqual([event['launch_id'] for event in desktop.events('app_state')], [game['launch_id']])
        self.assertEqual(unrelated.events('app_state'), [])

        self.active_units = {entry['unit'] for entry in helper.journal.entries.values()}
        restarted = self.start(windows=windows)
        self.assertEqual(restarted.window_minor, 0)
        self.assertIsNone(windows.toplevels[3].owner)
        reconnected = self.view(restarted)
        other = self.view(restarted, 'another')
        game_conn = self.desktop(restarted, minor=0)
        self.assertEqual(self.call(restarted, reconnected, 'open_app', 'same', app_id=WEB.id)['launch_id'],
                         launch['launch_id'])
        windows.gone(3)
        restarted.windows_changed()
        self.now[0] += shell.HANDOFF + 0.01
        restarted.tick()
        events = reconnected.events('app_state')
        self.assertEqual([(event['request_id'], event['launch_id'], event['state']) for event in events],
                         [('same', launch['launch_id'], 'closed')])
        self.assertEqual(other.events('app_state'), [])
        self.assertEqual(game_conn.events('app_state'), [])

    def test_restart_waits_to_adopt_a_discovered_window_until_the_catalogue_is_complete(self):
        helper = self.start(tracked=True)
        view = self.view(helper)
        launch = self.call(helper, view, 'open_app', 'web', app_id=WEB.id)
        self.show(helper.windows, 3, WEB.app_ids[0], active=True)
        helper.windows_changed()
        self.assertEqual(view.events('app_state')[-1]['state'], 'focused')

        catalogue = self.discovery()
        restarted = self.start(windows=helper.windows, catalogue=catalogue)
        view = self.view(restarted)
        before_scan = self.call(restarted, view, 'open_app', 'web', app_id=WEB.id)
        self.assertEqual((before_scan['launch_id'], before_scan['state']), (launch['launch_id'], 'focused'))
        self.assertEqual(view.events('apps_running')[-1]['apps'], [])
        catalogue.finished = ({**catalogue.apps, WEB.id: WEB}, 'complete', catalogue.legacy)
        restarted.tick()
        self.assertEqual(view.events('apps_running')[-1]['apps'], [WEB.id])
        self.assertEqual(self.launch_for(restarted, 'view:laptop-home', 'web').handles, {3})
        restarted.windows.gone(3)
        restarted.windows_changed()
        self.now[0] += shell.HANDOFF + 0.01
        restarted.tick()
        self.assertEqual([event['state'] for event in view.events('app_state')], ['closed'])

    def test_restart_with_slow_discovery_preserves_the_window_wait(self):
        helper = self.start(tracked=True)
        launch = self.call(helper, self.view(helper), 'open_app', 'web', app_id=WEB.id)
        self.active_units.add(self.launch_for(helper, 'view:laptop-home', 'web').entry['unit'])
        catalogue = self.discovery()
        restarted = self.start(tracked=True, catalogue=catalogue)
        view = self.view(restarted)
        self.scope_pass(restarted)
        self.now[0] += shell.WINDOW_TIMEOUT + 0.01
        restarted.tick()
        replay = self.call(restarted, view, 'open_app', 'web', app_id=WEB.id)
        self.assertEqual((replay['launch_id'], replay['state']), (launch['launch_id'], 'starting'))
        self.show(restarted.windows, 3, WEB.app_ids[0], active=True)
        restarted.windows_changed()
        catalogue.finished = ({**catalogue.apps, WEB.id: WEB}, 'complete', catalogue.legacy)
        restarted.tick()
        self.assertEqual([event['state'] for event in view.events('app_state')], ['focused'])


class HomeTest(ViewBase):
    def test_bad_parts_discard_only_the_incomplete_revision(self):
        helper = self.start()
        desktop, view = self.desktop(helper), self.view(helper)
        self.assertTrue(self.publish(helper, desktop, [house()])['ok'])
        bad_parts = [
            dict(part=2, revision='18'),
            dict(part=0, revision='18'),
            dict(part=0, revision='19'),
            dict(part=1, revision='19'),
            dict(part=1, revision='18', palette={}),
            dict(part=1, revision='18', apps=[house()]),
            dict(part=1, revision='18', apps=[house('terminal', cells='z' * 144)]),
        ]
        for fields in bad_parts:
            with self.subTest(fields=fields):
                self.assertTrue(self.publish(helper, desktop, [house()], revision='18', last=False)['ok'])
                args = {'apps': [], 'last': True, **fields}
                self.assertEqual(self.call(helper, desktop, 'publish_home', **args)['error'], 'malformed')
                self.assertEqual(self.publish(helper, desktop, [], revision='18', part=1)['error'], 'malformed')
                home = self.call(helper, view, 'get_home')
                self.assertEqual((home['revision'], home['apps']), ('1', [house()]))
        self.assertEqual(len(view.events('home_changed')), 1)

    def test_bounds_and_field_shapes(self):
        helper = self.start()
        desktop, view = self.desktop(helper), self.view(helper)
        for part in range(15):
            self.assertTrue(self.publish(helper, desktop, [], part=part, last=False)['ok'])
        self.assertEqual(self.publish(helper, desktop, [], part=15, last=False)['error'], 'malformed')
        self.assertEqual(self.publish(helper, desktop, [], part=16)['error'], 'malformed')
        for part in range(16):
            self.assertTrue(self.publish(helper, desktop, [], part=part, last=part == 15)['ok'])
        self.assertEqual(self.call(helper, view, 'get_home')['revision'], '1')

        for palette in ([['a', '#aabbcc']], {'é': '#aabbcc'}, {'.': '#aabbcc'}, {'aa': '#aabbcc'},
                        {'a': '#abc'}, {'a': 1}, {str(index): '#aabbcc' for index in range(65)}):
            self.assertEqual(self.publish(helper, desktop, [], palette=palette)['error'], 'malformed')
        self.assertEqual(self.call(helper, desktop, 'publish_home', revision='18', part=0, last=True, apps=[])['error'],
                         'malformed')
        for bad in (dict(short=''), dict(short='x' * 65), dict(short='line\nfeed'), dict(short='c\x7f'),
                    dict(id='INVALID'), dict(group='different group'), dict(group='a' * 65), dict(place=None),
                    dict(place='a' * 33), dict(slot=True), dict(slot=9), dict(cells='a' * 143)):
            self.assertEqual(self.publish(helper, desktop, [house(**bad)])['error'], 'malformed')
        for bad in (dict(revision=''), dict(revision='x' * 129), dict(part=True), dict(last=1)):
            self.assertEqual(self.publish(helper, desktop, [], **bad)['error'], 'malformed')
        apps = [house(f'app-{index}') for index in range(200)]
        self.assertTrue(self.publish(helper, desktop, apps[:100], revision='18', last=False)['ok'])
        self.assertEqual(self.publish(helper, desktop, apps[100:] + [house()], revision='18', part=1)['error'],
                         'malformed')
        self.assertEqual(self.call(helper, view, 'get_home')['revision'], '1')

    def test_home_survives_desktop_reconnection_but_a_partial_publish_does_not(self):
        helper = self.start()
        desktop, view = self.desktop(helper), self.view(helper)
        self.assertTrue(self.publish(helper, desktop, [house()])['ok'])
        self.assertTrue(self.publish(helper, desktop, [house('terminal')], revision='18', last=False)['ok'])
        desktop = self.desktop(helper)
        self.assertEqual(self.publish(helper, desktop, [], revision='18', part=1)['error'], 'malformed')
        self.assertEqual(self.call(helper, view, 'get_home')['apps'], [house()])
        rebooted = self.start()
        self.assertIsNone(self.call(rebooted, self.view(rebooted), 'get_home')['revision'])

    def test_only_complete_catalogue_can_remove_unknown_apps_and_uninstalls(self):
        catalogue = self.discovery()
        helper = self.start(catalogue=catalogue)
        desktop, view = self.desktop(helper), self.view(helper)
        apps = [house(), house(WEB.id), house('not-installed')]
        self.assertTrue(self.publish(helper, desktop, apps)['ok'])
        self.assertEqual(self.call(helper, view, 'get_home')['apps'], sorted(apps, key=lambda app: app['id']))
        complete = dict(catalogue.apps, **{WEB.id: WEB})
        catalogue.finished = (complete, 'complete', catalogue.legacy)
        with mock.patch.object(shell.LOG, 'disabled', False), self.assertLogs(shell.LOG, level='WARNING') as logs:
            self.assertEqual(self.call(helper, view, 'get_home')['apps'], [house(), house(WEB.id)])
        self.assertEqual(len(logs.output), 1)
        self.assertIn('unknown app ID (13 characters)', logs.output[0])
        self.assertNotIn('not-installed', logs.output[0])
        self.assertEqual(view.events('apps_changed')[-1]['revision'], 'complete')
        with mock.patch.object(shell.LOG, 'disabled', False), self.assertLogs(shell.LOG, level='WARNING') as logs:
            self.assertTrue(self.publish(helper, desktop, apps + [house('not-installed-2')], revision='18')['ok'])
            self.call(helper, view, 'get_home')
        self.assertEqual(len(logs.output), 1)
        catalogue.finished = ({app_id: app for app_id, app in complete.items() if app_id != WEB.id},
                              'uninstalled', catalogue.legacy)
        self.assertEqual(self.call(helper, view, 'get_home')['apps'], [house()])

    def test_deferred_filter_notifies_views_even_when_catalogue_revision_is_unchanged(self):
        catalogue = self.discovery()
        helper = self.start(catalogue=catalogue)
        desktop, view = self.desktop(helper), self.view(helper)
        self.assertTrue(self.publish(helper, desktop, [house(), house('not-installed')])['ok'])
        self.assertEqual(len(self.call(helper, view, 'get_home')['apps']), 2)
        catalogue.finished = (catalogue.apps, catalogue.revision, catalogue.legacy)
        helper.tick()
        self.assertEqual(view.events('apps_changed'), [])
        self.assertEqual([event['revision'] for event in view.events('home_changed')], ['1', '1'])
        self.assertEqual(self.call(helper, view, 'get_home')['apps'], [house()])

    def test_real_wire_limit_paginates_large_unicode_home_with_palette_on_every_page(self):
        catalogue = self.discovery()
        helper = self.start(catalogue=catalogue)
        desktop, view = self.desktop(helper), self.view(helper)
        apps = [house(f'app-{index:03d}', short='🏠' * 64, group='g' * 64, place='p' * 32, slot=8)
                for index in range(200)]
        palette = {'a': '#123456', 'b': '#ABCDEF'}
        self.assertTrue(self.publish(helper, desktop, apps[:100], last=False, palette=palette)['ok'])
        self.assertTrue(self.publish(helper, desktop, apps[100:], part=1)['ok'])
        received, cursor, page_count = [], None, 0
        while True:
            page = self.call(helper, view, 'get_home', **({'cursor': cursor} if cursor else {}))
            self.assertEqual((page['revision'], page['palette']), ('1', palette))
            wire_size = len(json.dumps(page, ensure_ascii=False, separators=(',', ':')).encode()) + 1
            self.assertLessEqual(wire_size, 64 * 1024)
            page_count += 1
            self.assertLessEqual(page_count, 2)
            received.extend(page['apps'])
            cursor = page.get('next')
            if cursor is None:
                break
        self.assertEqual(page_count, 2)
        self.assertEqual(received, apps)
        self.assertEqual(self.call(helper, view, 'get_home', cursor='bad')['error'], 'invalid_cursor')
        self.assertEqual(self.call(helper, view, 'get_home', cursor=1)['error'], 'malformed')
        self.assertEqual(self.call(helper, desktop, 'get_home')['error'], 'invalid_state')


class PersistedHomeTest(ViewBase):
    def home_file(self):
        return shell.HomeFile(pathlib.Path(self.folder.name) / 'home.json')

    @staticmethod
    def document(revision=18, **fields):
        return json.dumps(dict(schema=1, view_revision=revision, palette={'a': '#aabbcc'},
                               apps=[house()]) | fields).encode()

    def test_home_is_loaded_without_a_game_and_delayed_filter_keeps_revision(self):
        file = self.home_file()
        rows = [house('uninstalled'), house()]
        file.write(self.document(apps=rows, future={'setting': True}))
        catalogue = self.discovery()
        helper = self.start(nonce=None, home_file=file, catalogue=catalogue)
        view = self.view(helper)
        first = self.call(helper, view, 'get_home')
        self.assertEqual((first['revision'], first['apps']), ('18', sorted(rows, key=lambda row: row['id'])))
        catalogue.finished = (catalogue.apps, catalogue.revision, catalogue.legacy)
        helper.tick()
        self.assertEqual([event['revision'] for event in view.events('home_changed')], ['18'])
        self.assertEqual(self.call(helper, view, 'get_home')['apps'], [house()])
        self.assertEqual(list(file.load().apps.values()), rows)

    def test_publish_replies_while_disk_is_held_and_only_the_latest_waiting_home_is_written(self):
        file = self.home_file()
        file.write(self.document())
        self.assertEqual(stat.S_IMODE(os.stat(file.path).st_mode), 0o600)
        helper = self.start(home_file=file)
        desktop, view = self.desktop(helper), self.view(helper)
        writes, finished = queue.Queue(), queue.Queue()
        release = threading.Event()
        write = file.write

        def held_write(document):
            writes.put((document, desktop.sent[-1]['id']))
            release.wait(2)
            write(document)
            finished.put(True)

        with mock.patch.object(file, 'write', side_effect=held_write):
            try:
                self.assertTrue(self.publish(helper, desktop, [house()], revision='game-999', request_id='home-19')['ok'])
                document, replied = writes.get(timeout=1)
                self.assertEqual((shell.HomeFile.decode(document).revision, replied), ('19', 'home-19'))
                self.assertTrue(self.publish(helper, desktop, [], revision='game-999')['ok'])
                newest = [house('uninstalled'), house('terminal')]
                self.assertTrue(self.publish(helper, desktop, newest, revision='game-1', request_id='home-21')['ok'])
                self.assertTrue(finished.empty())
                self.assertEqual(file.load().revision, '18')
                self.assertEqual([event['revision'] for event in view.events('home_changed')], ['19', '20', '21'])
                home = self.call(helper, view, 'get_home')
                self.assertEqual((home['revision'], home['apps']), ('21', [house('terminal')]))
            finally:
                release.set()
            document, replied = writes.get(timeout=1)
            saved = shell.HomeFile.decode(document)
            self.assertEqual((saved.revision, list(saved.apps.values()), replied), ('21', newest, 'home-21'))
            for _ in range(2):
                finished.get(timeout=1)
        self.assertTrue(writes.empty())
        rebooted = self.start(nonce=None, home_file=file)
        home = self.call(rebooted, self.view(rebooted), 'get_home')
        self.assertEqual((home['revision'], home['apps']), ('21', [house('terminal')]))

    def test_missing_invalid_and_unreadable_files_and_the_next_publish(self):
        file = self.home_file()
        path, broken = pathlib.Path(file.path), pathlib.Path(file.path + '.broken')
        with mock.patch.object(shell.LOG, 'disabled', False), self.assertNoLogs(shell.LOG, 'WARNING'):
            self.assertIsNone(file.load())
        invalid = (
            b'\xff', b'[]', b' ' * (shell.MAX_HOME_FILE + 1), self.document(schema=True), self.document(schema=2),
            self.document(revision=True), self.document(revision=-1), self.document(revision=shell.SEQUENCE_LIMIT),
            self.document(revision='18'), self.document(palette={'a': '#abc'}),
            self.document(apps=[house(), house()]), self.document(apps=[house(cells='z' * 144)]),
            self.document(apps=[house(short='\ud800')]), self.document(apps=[house(f'app-{i}') for i in range(201)]),
        )
        with mock.patch.object(shell.LOG, 'disabled', False), self.assertLogs(shell.LOG, 'WARNING') as logs:
            for document in invalid:
                path.write_bytes(document)
                self.assertIsNone(file.load())
                self.assertTrue(broken.read_bytes() == document)
                self.assertFalse(path.exists())
            path.write_bytes(self.document())
            with mock.patch.object(file, 'open_for_read', side_effect=PermissionError(13, 'hidden detail')):
                self.assertIsNone(file.load())
        self.assertEqual(len(logs.output), len(invalid) + 1)
        self.assertFalse(any('hidden detail' in line for line in logs.output))
        self.assertTrue(broken.read_bytes() == self.document())
        helper = self.start(home_file=file)
        written = threading.Event()
        write = file.write

        def observe(document):
            write(document)
            written.set()

        with mock.patch.object(file, 'write', side_effect=observe):
            self.assertTrue(self.publish(helper, self.desktop(helper), [house()])['ok'])
            self.assertTrue(written.wait(1))
        self.assertEqual(file.load().revision, '1')

    def test_replace_is_the_commit_point(self):
        file = self.home_file()
        file.write(self.document())
        following = self.document(revision=19)
        with mock.patch('os.replace', side_effect=OSError(5, 'hidden detail')):
            with self.assertRaises(OSError):
                file.write(following)
        self.assertEqual(file.load().revision, '18')
        self.assertEqual(os.listdir(self.folder.name), ['home.json'])
        fsync = os.fsync

        def fail_folder(fd):
            if stat.S_ISDIR(os.fstat(fd).st_mode):
                raise OSError(5, 'hidden detail')
            fsync(fd)

        with mock.patch('os.fsync', side_effect=fail_folder), mock.patch.object(shell.LOG, 'disabled', False), \
                self.assertLogs(shell.LOG, 'WARNING') as logs:
            file.write(following)
        self.assertEqual(file.load().revision, '19')
        self.assertEqual(logs.output, ['WARNING:aresos-shell:home file replaced; folder sync failed (OSError, errno 5)'])
        self.assertEqual(os.listdir(self.folder.name), ['home.json'])

    def test_the_last_safe_view_revision_wraps_to_a_valid_file(self):
        file = self.home_file()
        file.write(self.document(revision=shell.SEQUENCE_LIMIT - 1))
        helper = self.start(home_file=file)
        view = self.view(helper)
        with mock.patch.object(helper.home_writer, 'submit') as submit:
            self.assertTrue(self.publish(helper, self.desktop(helper), [])['ok'])
        [document] = submit.call_args.args
        self.assertEqual(shell.HomeFile.decode(document).revision, '0')
        self.assertEqual(self.call(helper, view, 'get_home')['revision'], '0')

    def test_writer_shutdown_waits_at_most_two_seconds_for_an_in_flight_write(self):
        writer = shell.HomeWriter(self.home_file())
        writer.thread = mock.Mock()
        writer.stop()
        writer.thread.join.assert_called_once_with(2.0)

    def test_new_documents_do_not_shorten_retry_pace_and_success_resets_it(self):
        file = mock.Mock(spec=shell.HomeFile)
        writer = shell.HomeWriter(file, self.clock)
        self.addCleanup(writer.stop)
        attempts, waits = queue.Queue(), queue.Queue()
        failures = iter((True,) * 7 + (False, True, False))
        condition_wait = writer.ready.wait

        def write(document):
            attempts.put(document)
            if next(failures):
                raise OSError(5, 'hidden detail')

        def wait(timeout=None):
            waits.put(timeout)
            return condition_wait()

        file.write.side_effect = write
        with mock.patch.object(writer.ready, 'wait', side_effect=wait), mock.patch.object(shell.LOG, 'disabled', False), \
                self.assertLogs(shell.LOG, 'INFO') as logs:
            try:
                writer.submit(b'first')
                self.assertEqual(attempts.get(timeout=1), b'first')
                self.assertEqual(waits.get(timeout=1), 5)
                self.now[0] += 1
                writer.submit(b'waiting')
                self.assertEqual(waits.get(timeout=1), 4)
                self.assertTrue(attempts.empty())
                for delay, next_delay in zip((4, 10, 20, 40, 60, 60, 60), (10, 20, 40, 60, 60, 60, None)):
                    self.now[0] += delay
                    newest = str(delay).encode()
                    writer.submit(newest)
                    self.assertEqual(attempts.get(timeout=1), newest)
                    self.assertEqual(waits.get(timeout=1), next_delay)
                writer.submit(b'new failure')
                self.assertEqual(attempts.get(timeout=1), b'new failure')
                self.assertEqual(waits.get(timeout=1), 5)
                self.now[0] += 5
                with writer.ready:
                    writer.ready.notify()
                self.assertEqual(attempts.get(timeout=1), b'new failure')
                self.assertIsNone(waits.get(timeout=1))
            finally:
                writer.stop()
        self.assertEqual(logs.output, ['WARNING:aresos-shell:home file writes failed (OSError, errno 5)',
                                       'INFO:aresos-shell:home file writes work again'] * 2)


class WindowViewsTest(ViewBase):
    def test_apps_running_uses_all_windows_with_no_desktop_a_legacy_desktop_and_after_restart(self):
        helper = self.start(tracked=True)
        windows = helper.windows
        view = self.view(helper)
        self.assertEqual(view.events('apps_running')[-1]['apps'], [])
        self.show(windows, 1, WEB.app_ids[0])
        self.show(windows, 2, NOTEPAD)
        helper.windows_changed()
        self.show(windows, 3, WEB.app_ids[0], parent=1)
        helper.windows_changed()
        helper.tick()
        self.assertEqual([event['apps'] for event in view.events('apps_running')], [[], ['notepad', WEB.id]])
        self.assertIsNone(windows.toplevels[1].owner)
        desktop = self.desktop(helper, minor=0)
        helper.tick()
        self.assertIsNone(windows.toplevels[1].owner)
        self.assertEqual(len(view.events('apps_running')), 2)
        windows.gone(1)
        windows.gone(3)
        helper.windows_changed()
        helper.tick()
        self.assertEqual(view.events('apps_running')[-1]['apps'], ['notepad'])
        self.show(windows, 1, WEB.app_ids[0])
        self.show(windows, 3, '', parent=1)
        helper.windows_changed()
        helper.tick()
        self.assertIsNone(windows.toplevels[3].owner)
        self.assertEqual(view.events('apps_running')[-1]['apps'], ['notepad', WEB.id])
        later = self.view(helper, 'later')
        self.assertEqual(later.events('apps_running')[-1]['apps'], ['notepad', WEB.id])

        restarted = self.start(windows=windows)
        reconnected = self.view(restarted)
        self.assertEqual(reconnected.events('apps_running')[-1]['apps'], ['notepad', WEB.id])
        windows.gone(1)
        restarted.windows_changed()
        restarted.tick()
        self.assertEqual(len(reconnected.events('apps_running')), 1)
        windows.gone(3)
        restarted.windows_changed()
        restarted.tick()
        self.assertEqual(reconnected.events('apps_running')[-1]['apps'], ['notepad'])
        self.assertEqual(desktop.events('apps_running'), [])

    def test_without_window_tracking_running_event_is_sent_once(self):
        helper = self.start()
        view = self.view(helper)
        self.assertEqual(view.events(), [example('apps-running-empty-event')])
        self.call(helper, view, 'open_app', app_id='terminal')
        helper.tick()
        self.assertEqual(view.events('apps_running'), [example('apps-running-empty-event')])

    def test_view_window_observation_does_not_retain_an_uninstalled_desktop_owner(self):
        for view_launch in (False, True):
            with self.subTest(view_launch=view_launch):
                catalogue = self.discovery()
                starters = catalogue.apps
                catalogue.finished = ({**starters, WEB.id: WEB}, 'complete', catalogue.legacy)
                catalogue.refresh(self.clock())
                helper = self.start(tracked=True, catalogue=catalogue)
                self.desktop(helper, minor=0)
                view = self.view(helper)
                if view_launch:
                    self.assertTrue(self.call(helper, view, 'open_app', 'web', app_id=WEB.id)['ok'])
                self.show(helper.windows, 1, WEB.app_ids[0], active=True)
                helper.windows_changed()
                helper.tick()
                self.assertEqual(view.events('apps_running')[-1]['apps'], [WEB.id])
                catalogue.finished = (starters, 'uninstalled', catalogue.legacy)
                helper.tick()
                self.assertEqual(view.events('apps_running')[-1]['apps'], [])
                self.desktop(helper, minor=1)
                helper.tick()
                self.assertIsNone(helper.windows.toplevels[1].owner)
                if view_launch:
                    helper.windows.gone(1)
                    helper.windows_changed()
                    self.now[0] += shell.HANDOFF + 0.01
                    helper.tick()
                    self.assertEqual([e['state'] for e in view.events('app_state')], ['focused', 'closed'])

    def test_last_window_output_controls_return_for_reviewed_and_discovered_apps(self):
        for app_id in (NOTEPAD, WEB.app_ids[0]):
            for outputs, view_connected, move, returns in (
                    ((2,), True, False, False),
                    ((1,), True, False, True),
                    ((), True, False, True),
                    ((2,), False, False, True),
                    ((1,), True, True, False)):
                with self.subTest(app_id=app_id, outputs=outputs, view=view_connected, moved=move):
                    self.activations.clear()
                    helper = self.start(tracked=True)
                    desktop = self.desktop(helper, minor=1)
                    view = self.view(helper) if view_connected else None
                    windows = helper.windows
                    self.show(windows, 1, GAME, active=True, outputs=(1,))
                    helper.windows_changed()
                    windows.state(1, False)
                    windows.done(1)
                    self.show(windows, 2, app_id, active=True, outputs=outputs, maximized=True)
                    helper.windows_changed()
                    if move:
                        windows.output(2, 1, False)
                        windows.output(2, 2, True)
                        windows.done(2)
                        helper.windows_changed()
                    windows.gone(2)
                    helper.windows_changed()
                    self.now[0] += shell.HANDOFF + 0.01
                    helper.tick()
                    focus = [event['reason'] for event in desktop.events('shell_focus')]
                    self.assertEqual(self.activations, [1] if returns else [])
                    self.assertEqual(focus, ['app_activated', 'app_closed'] if returns else ['app_activated'])
                    if view is not None:
                        self.assertEqual(view.events('shell_focus'), [])
                        self.assertEqual(view.events('shell_covered'), [])
                    if not returns:
                        windows.state(1, True)
                        windows.done(1)
                        helper.windows_changed()
                        self.assertEqual(desktop.events('shell_focus')[-1]['reason'], 'desktop_activated')
                        self.assertEqual(self.activations, [])

    def test_only_the_native_home_is_ignored_by_the_two_screen_return(self):
        for app_id in (NOTEPAD, WEB.app_ids[0]):
            for names in ((), ('home',), ('laptop-home',), ('laptop-home', 'home'),
                          ('bench-health',), ('bench-health', 'home')):
                for outputs, move in (((2,), False), ((1,), False), ((), False), ((1,), True)):
                    with self.subTest(app_id=app_id, views=names, outputs=outputs, moved=move):
                        self.activations.clear()
                        helper = self.start(tracked=True)
                        desktop = self.desktop(helper, minor=1)
                        views = []
                        for name in names:
                            if name == 'home':
                                view = Conn()
                                helper.connected(view)
                                reply = self.send(helper, view, dict(
                                    example('view-hello-request'), protocol='aresos-shell/1.3', minor=3,
                                    view=name, capabilities=['views', 'screens']))
                                self.assertTrue(reply['ok'])
                                self.assertIn('screens', reply['capabilities'])
                            else:
                                view = self.view(helper, name)
                            views.append(view)

                        windows = helper.windows
                        self.show(windows, 1, GAME, active=True, outputs=(1,))
                        helper.windows_changed()
                        windows.state(1, False)
                        windows.done(1)
                        self.show(windows, 2, app_id, active=True, outputs=outputs, maximized=True)
                        helper.windows_changed()
                        if move:
                            windows.output(2, 1, False)
                            windows.output(2, 2, True)
                            windows.done(2)
                            helper.windows_changed()
                        windows.gone(2)
                        helper.windows_changed()
                        self.now[0] += shell.HANDOFF + 0.01
                        helper.tick()

                        returns = not ((move or outputs == (2,)) and any(name != 'home' for name in names))
                        self.assertEqual(self.activations, [1] if returns else [])
                        focus = [event['reason'] for event in desktop.events('shell_focus')]
                        self.assertEqual(focus, ['app_activated', 'app_closed'] if returns else ['app_activated'])
                        for view in views:
                            self.assertEqual(view.events('shell_focus'), [])
                            self.assertEqual(view.events('shell_covered'), [])
                        if not returns:
                            windows.state(1, True)
                            windows.done(1)
                            helper.windows_changed()
                            self.assertEqual(desktop.events('shell_focus')[-1]['reason'], 'desktop_activated')
                            self.assertEqual(self.activations, [])

    def test_laptop_home_does_not_cover_or_interfere_with_return(self):
        helper = self.start(tracked=True)
        self.desktop(helper)
        self.view(helper)
        windows = helper.windows
        self.show(windows, 1, GAME, active=True, outputs=(1,))
        helper.windows_changed()
        self.show(windows, 2, 'aresos.laptop-home', maximized=True)  # compositor has not named the output yet
        self.assertEqual(windows.covering(), [])
        windows.output(2, 1, True)
        windows.done(2)
        self.assertEqual(windows.covering(known_screen=True), [])

        windows.state(1, False)
        windows.done(1)
        self.show(windows, 3, NOTEPAD, active=True, outputs=(1,))
        helper.windows_changed()
        windows.gone(3)
        windows.state(2, True, fullscreen=True)
        windows.done(2)
        helper.windows_changed()
        self.assertEqual(self.activations, [1])
        self.assertIsNone(windows.active())

    def test_close_uses_reported_view_focus_even_when_deactivation_and_close_arrive_separately(self):
        for app_id in (NOTEPAD, WEB.app_ids[0]):
            for view_transition, delay, returns in (
                    ('none', 0, True), ('none', 2, True),
                    ('focused', 0, False), ('focused', 0.1, False), ('focused', 60, False),
                    ('blurred', 2, True), ('disconnected', 2, True),
                    ('replaced', 2, True), ('other toplevel', 0.1, True),
                    ('other toplevel', 2, False), ('other toplevel in same batch', 0.1, True)):
                for fallback in (False, True) if view_transition != 'none' else (False,):
                    with self.subTest(app_id=app_id, transition=view_transition, delay=delay, fallback=fallback):
                        self.activations.clear()
                        helper = self.start(tracked=True)
                        desktop, view = self.desktop(helper), self.view(helper)
                        windows = helper.windows
                        self.show(windows, 1, GAME, outputs=(1,))
                        self.show(windows, 2, app_id, active=True, outputs=(1,))
                        helper.windows_changed()

                        if fallback or view_transition == 'none':
                            windows.state(2, False)
                            windows.done(2)
                        if fallback:
                            self.show(windows, 3, shell.LAPTOP_HOME_APP_ID, active=True, outputs=(2,))
                        # labwc can leave a foreign toplevel activated when a layer takes keyboard focus.
                        helper.windows_changed()
                        if view_transition != 'none':
                            self.assertTrue(self.call(helper, view, 'view_focus', focused=True)['ok'])
                            self.assertEqual(helper.foreground_app, windows.toplevels[2].owner)
                            if view_transition == 'blurred' or view_transition.startswith('other toplevel'):
                                self.assertTrue(self.call(helper, view, 'view_focus', focused=False)['ok'])
                            if view_transition == 'disconnected':
                                helper.disconnected(view)
                            if view_transition == 'replaced':
                                self.view(helper)
                                helper.disconnected(view)
                            if view_transition.startswith('other toplevel'):
                                windows.state(2, False)
                                windows.done(2)
                                self.show(windows, 4, TERMINAL, active=True, outputs=(1,))
                                if view_transition == 'other toplevel':
                                    helper.windows_changed()

                        self.now[0] += delay
                        windows.gone(2)
                        helper.windows_changed()
                        self.now[0] += shell.HANDOFF + 0.01
                        helper.tick()
                        if view_transition == 'focused':
                            self.assertIsNone(helper.foreground_app)
                            self.assertIsNone(helper.handoff)
                            self.assertTrue(self.call(helper, view, 'view_focus', focused=False)['ok'])
                            helper.tick()
                        self.assertEqual(self.activations, [1] if returns else [])
                        reasons = [event['reason'] for event in desktop.events('shell_focus')]
                        self.assertEqual(reasons, ['app_activated', 'app_closed'] if returns else ['app_activated'])

    def test_close_and_next_activation_across_reads_use_the_latest_view_focus(self):
        world, editor, terminal = 0xff000001, 0xff000002, 0xff000003
        deactivate = wire_state(editor, False)
        activate = wire_state(terminal, True)
        close = FakeCompositor.message(editor, 6)
        reads = ((deactivate + activate + close,),
                 (deactivate, activate + close),
                 (deactivate + activate, close),
                 (deactivate, activate, close))
        # 1.0 tracks only registry apps. Later desktops also return from discovered apps after their grace.
        cases = ((0, NOTEPAD), (1, NOTEPAD), (2, NOTEPAD), (1, WEB.app_ids[0]), (2, WEB.app_ids[0]))
        view_states = ('absent', 'blurred', 'disconnected', 'focused')
        for (minor, app_id), view_state, chunks in product(cases, view_states, reads):
            with self.subTest(minor=minor, app=app_id, view=view_state, reads=tuple(map(len, chunks))):
                self.activations.clear()
                helper = self.start(tracked=True)
                desktop = self.desktop(helper, minor)
                # A stand-in socket that takes every request whole: 53d's queued writes read send()'s byte count.
                sock = mock.Mock()
                sock.send.side_effect = len
                wayland = shell.ForeignToplevels(sock, helper.windows)
                wayland.kinds[50] = 'manager'
                wayland.feed(wire_toplevel(world, GAME, False) + wire_toplevel(terminal, TERMINAL, False)
                             + wire_toplevel(editor, app_id, True))
                helper.windows_changed()
                if view_state != 'absent':
                    view = self.view(helper)
                    self.assertTrue(self.call(helper, view, 'view_focus', focused=True)['ok'])
                    if view_state == 'blurred':
                        self.assertTrue(self.call(helper, view, 'view_focus', focused=False)['ok'])
                    elif view_state == 'disconnected':
                        helper.disconnected(view)

                for chunk in chunks:
                    self.now[0] += 0.01
                    wayland.feed(chunk)
                    helper.windows_changed()
                self.now[0] += shell.HANDOFF + 0.01
                helper.tick()
                returns = view_state != 'focused'
                self.assertEqual(self.activations, [world] if returns else [])
                app = 'notepad' if app_id == NOTEPAD else WEB.id
                events = [(e['focus'], e['reason'], e['app_id']) for e in desktop.events('shell_focus')]
                expected = [('background', 'app_activated', app)]
                if returns:
                    expected.append(('foreground', 'app_closed', app))
                self.assertEqual(events, expected)

    def test_discovered_close_checks_all_views_when_the_handoff_ends(self):
        for keep_focus in (False, True):
            with self.subTest(keep_focus=keep_focus):
                self.activations.clear()
                helper = self.start(tracked=True)
                desktop = self.desktop(helper)
                home, other = self.view(helper), self.view(helper, 'other')
                self.show(helper.windows, 1, GAME)
                self.show(helper.windows, 2, WEB.app_ids[0], active=True)
                helper.windows_changed()
                helper.windows.gone(2)
                helper.windows_changed()
                self.assertTrue(helper.discovered_closing[WEB.id][1])

                for view in (home, other):
                    self.assertTrue(self.call(helper, view, 'view_focus', focused=True)['ok'])
                self.assertTrue(self.call(helper, home, 'view_focus', focused=False)['ok'])
                if not keep_focus:
                    helper.disconnected(other)
                self.now[0] += shell.HANDOFF + 0.01
                with mock.patch.object(shell.LOG, 'debug') as debug:
                    helper.tick()
                    if keep_focus:
                        self.assertTrue(self.call(helper, other, 'view_focus', focused=False)['ok'])
                    helper.tick()
                    if keep_focus:
                        debug.assert_called_once()
                        self.assertIn(WEB.id, debug.call_args.args)
                    else:
                        debug.assert_not_called()
                self.assertFalse(helper.discovered_closing)
                self.assertIsNone(helper.foreground_app)
                self.assertIsNone(helper.handoff)
                self.assertEqual(self.activations, [] if keep_focus else [1])
                reasons = [e['reason'] for e in desktop.events('shell_focus')]
                self.assertEqual(reasons, ['app_activated'] if keep_focus else ['app_activated', 'app_closed'])

    def test_laptop_home_is_not_an_unknown_app(self):
        helper = self.start(tracked=True)
        self.show(helper.windows, 1, 'aresos.laptop-home')
        self.show(helper.windows, 2, 'aresos.cover')
        self.show(helper.windows, 3, 'unknown-app')
        self.assertEqual([t.handle for t in helper.unowned_windows()], [2, 3])

    def test_focus_uses_last_window_closed_in_a_batch(self):
        helper = self.start(tracked=True)
        desktop = self.desktop(helper)
        self.view(helper)
        windows = helper.windows
        self.show(windows, 1, GAME, outputs=(1,))
        self.show(windows, 2, NOTEPAD, active=True, outputs=(1,))
        self.show(windows, 3, NOTEPAD, outputs=(2,))
        helper.windows_changed()
        windows.gone(2)
        windows.gone(3)
        helper.windows_changed()
        self.assertEqual(self.activations, [])
        self.assertEqual([event['reason'] for event in desktop.events('shell_focus')], ['app_activated'])


class ContractExamplesTest(ViewBase):
    def test_every_example_matches_the_helper(self):
        read = set()

        def fixture(stem):
            read.add(stem + '.json')
            return example(stem)

        def request(conn, stem, reply=None):
            received = self.send(helper, conn, fixture(stem + '-request'))
            self.assertEqual(received, fixture(reply or stem + '-reply'))

        helper = self.start(nonce=None)
        peer = Conn()
        helper.connected(peer)
        request(peer, 'desktop-hello-not-ready')
        self.assertTrue(peer.closing)

        helper = self.start(tracked=True)
        helper.cursor_key = bytes(32)
        desktop = self.desktop(helper)
        view = Conn()
        helper.connected(view)
        request(view, 'view-hello')
        self.assertEqual(view.events(), [fixture('apps-running-empty-event')])
        request(view, 'view-focus-in')
        request(view, 'view-focus-out')
        for refusal in ('wrong-token', 'wrong-instance', 'both-secrets', 'no-role', 'bad-name'):
            peer = Conn()
            helper.connected(peer)
            request(peer, 'view-hello-' + refusal)
            self.assertTrue(peer.closing)
        for name in ('one', 'two', 'three'):
            self.view(helper, name)
        peer = Conn()
        helper.connected(peer)
        request(peer, 'view-hello-busy')
        request(view, 'get-home', 'get-home-empty-reply')
        # These shared examples start at the 17th completed publish and include its exact wire values.
        helper.view_revision = 16
        request(desktop, 'publish-home')
        self.assertEqual(view.events('home_changed'), [fixture('home-changed-event')])
        request(view, 'get-home')
        request(desktop, 'publish-home-part-0')
        request(view, 'get-home')
        request(desktop, 'publish-home-part-1')
        self.assertEqual([event['revision'] for event in view.events('home_changed')], ['17', '18'])
        with mock.patch.object(shell, 'MAX_MESSAGE', 520):
            request(view, 'get-home', 'get-home-first-page-reply')
            request(view, 'get-home-next', 'get-home-last-page-reply')

        helper = self.start(tracked=True)
        view = self.view(helper)
        self.show(helper.windows, 2, TERMINAL)
        self.show(helper.windows, 1, NOTEPAD)
        helper.windows_changed()
        helper.tick()
        self.assertEqual(view.events('apps_running')[-1], fixture('apps-running-event'))

        # Package 53d: Super's search over the world and open_app's screen hint.
        helper = self.start(tracked=True)
        desktop = Conn()
        helper.connected(desktop)
        request(desktop, 'desktop-hello')
        self.show(helper.windows, 1, GAME, active=True, outputs=(1,))
        helper.windows_changed()
        self.assertTrue(self.call(helper, desktop, 'world_ready', instance=INSTANCE, nonce=NONCE,
                                  world={'desktop': True, 'id': 'world'})['ok'])
        helper.search()
        self.assertEqual(desktop.events(), [fixture('shell-search-event')])
        with mock.patch.object(shell.secrets, 'token_hex', return_value='0123456789abcdef'):
            request(desktop, 'open-app-world')
        request(desktop, 'open-app-bad-screen')
        self.assertEqual(read, {path.name for path in EXAMPLES.glob('*.json')})


if __name__ == '__main__':
    unittest.main()
