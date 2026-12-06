import asyncio
from importlib.util import find_spec
import json
import os
from pathlib import Path
import queue
import shutil
import signal
import socket
import subprocess
import time
import unittest
from unittest import mock

from home_headless import HomeHeadless, PROGRAM, PROTOCOL, ScreensHelper, screens, wire
from laptop_home_headless import (ROOT, cairo_available, headless_available, layer_library, load_program, needs,
                                   scratch, wait_for)
from laptop_home_helper import INSTANCE, TOKEN, StandIn

load_program(PROGRAM)
from aresos_home import helper, search, surfaces
from aresos_home.look import _A_CELLS, _A_COLOURS, _A_PIXELS
from aresos_home.surfaces import home_monitor, picture_monitor
import test_aresos_shell as shell_tests
import test_aresos_shell_views as shell_views

# What the real helper grants the native home's hello (package 366), in its reply's sorted order.
GRANTS = ['activate_app', 'app_details', 'app_state', 'apps_changed', 'home_state', 'list_apps', 'list_paging',
          'notices', 'open_app', 'screens', 'search_view', 'view_alive', 'views']
NOTICE = 'The search stopped responding, so it was restarted.'


class MonitorTest(unittest.TestCase):
    def test_picture_monitor(self):
        connectors = ['HDMI-1', 'eDP-1', 'DP-2']
        named = screens('DP-2', 'awake', on_output=True)
        second = screens('HDMI-1')['screens'][0]
        for case, outputs, message, expected in (
            ('panel fallback', connectors, None, 1),
            ('first fallback', ['HDMI-1', None], None, 0),
            ('unnamed fallback', [None], None, 0),
            ('no monitors', [], named, None),
            ('empty entry list', connectors, dict(named, screens=[]), 1),
            ('named monitor, world off', connectors, dict(named, world='off'), 2),
            ('named monitor, world starting', connectors, dict(named, world='starting'), 2),
            ('unknown world', connectors, dict(named, world='future'), 2),
            ('world on another output', connectors, screens('DP-2', 'awake'), 2),
            ('awake on this output', connectors, named, None),
            ('named output gone', connectors[:2], named, 1),
            ('prefer home entry', connectors, dict(named, screens=[dict(second, home=False), *named['screens']]), None),
            ('first if none marked home', connectors,
             dict(named, screens=[dict(second, home=False), dict(named['screens'][0], home=False)]), 0),
            ('unmatched home entry', connectors, dict(named, screens=[dict(second, home=False),
                                                                      dict(second, name='missing')]), 1),
        ):
            with self.subTest(case=case):
                self.assertEqual(picture_monitor(outputs, message), expected)


class ViewTest(unittest.TestCase):
    def setUp(self):
        path = Path(self.enterContext(scratch())) / 'helper.sock'
        self.server = self.enterContext(ScreensHelper(path))
        self.updates = queue.Queue()
        self.view = helper.HomeView(path, INSTANCE, TOKEN, self.updates.put, lambda send, value: send(value))

    def start(self):
        self.view.start()
        self.addCleanup(self.stop)

    def stop(self):
        if self.view.thread.is_alive():
            self.view.stop()

    def next(self):
        return self.updates.get(timeout=4)

    def test_exact_hello_and_writes_over_whole_connection(self):
        # Package 366: the hello asks for the search's grants, and its current view_focus follows it. A helper that
        # grants screens only gets no catalogue read.
        self.server.first = first = screens()
        self.start()
        self.assertEqual(self.next(), first)
        self.server.send_screens(second := screens(world='starting'))
        self.assertEqual(self.next(), second)
        self.stop()
        self.assertEqual(len(self.server.requests), 2)
        # Keep the token out of any assertion's displayed payload.
        request = self.server.requests[0].copy()
        self.assertTrue(request.pop('token', None) == TOKEN, 'hello token differs')
        self.assertTrue(isinstance(request.pop('id', None), str))
        self.assertEqual(request, dict(protocol=PROTOCOL, op='hello', major=1, minor=3, instance=INSTANCE,
                                       role='view', view='home', capabilities=[
                                           'views', 'screens', 'search_view', 'view_alive', 'notices', 'list_apps',
                                           'list_paging', 'app_details', 'apps_changed', 'home_state', 'open_app',
                                           'app_state', 'activate_app', 'settings', 'world_power'], requires=['views']))
        focus = self.server.requests[1].copy()
        self.assertTrue(isinstance(focus.pop('id', None), str))
        self.assertEqual(focus, dict(protocol=PROTOCOL, op='view_focus', focused=False))

    def test_first_screens_in_same_write_as_hello_reply(self):
        self.server.first = state = screens('HEADLESS-2', 'awake', on_output=True)
        self.start()
        self.assertEqual(self.next(), state)

    def test_ungranted_event_is_dropped_without_reconnecting(self):
        self.server.grant = False
        self.server.first = screens()
        self.start()
        self.assertIsNone(self.next())
        self.server.send_screens(screens(world='starting'))
        with self.assertRaises(queue.Empty):
            self.updates.get(timeout=helper.RECONNECT_DELAYS[0] + 0.2)
        self.assertEqual(len(self.server.connections), 1)

    def test_drop_publishes_no_screens_then_reconnects(self):
        self.server.first = screens()
        self.start()
        self.assertEqual(self.next(), self.server.first)
        self.server.drop()
        self.assertIsNone(self.next())
        self.server.first = replacement = screens(world='starting')
        self.server.start()
        self.assertEqual(self.next(), replacement)
        self.assertEqual(len(self.server.connections), 2)

    def test_refusal_publishes_no_screens_then_reconnects(self):
        self.server.accept = False
        self.server.first = screens('discard')
        self.start()
        self.assertIsNone(self.next())
        self.server.accept = True
        self.server.first = None
        # Package 366: an accepted hello is followed at once by view_focus, so wait for the second hello itself.
        wait_for(lambda: [request['op'] for request in self.server.requests].count('hello') == 2)
        self.server.send_screens(replacement := screens())
        self.assertEqual(self.next(), replacement)

    def test_invalid_event_ends_connection(self):
        self.server.first = screens()
        self.start()
        self.assertEqual(self.next(), self.server.first)
        self.server.send_screens(dict(self.server.first, world=False))
        self.assertIsNone(self.next())
        self.assertEqual(self.next(), self.server.first)
        self.assertEqual(len(self.server.connections), 2)

    def test_each_screens_check(self):
        valid = screens()
        screen = valid['screens'][0]
        for case, message in (
            ('world missing', {'screens': []}),
            ('world type', dict(valid, world=False)),
            ('screens missing', {'world': 'off'}),
            ('screens type', dict(valid, screens={})),
            ('screens count', dict(valid, screens=[screen] * 17)),
            ('screen type', dict(valid, screens=[False])),
            ('name type', dict(valid, screens=[dict(screen, name=1)])),
            ('name empty', dict(valid, screens=[dict(screen, name='')])),
            ('name long', dict(valid, screens=[dict(screen, name='x' * 65)])),
            ('bar type', dict(valid, screens=[dict(screen, bar=False)])),
            *((field, dict(valid, screens=[dict(screen, **{field: 0})]))
              for field in ('home', 'world', 'covered', 'reserve')),
            *((f'{field} missing', dict(valid, screens=[{k: v for k, v in screen.items() if k != field}]))
              for field in screen),
        ):
            with self.subTest(case=case):
                with self.assertRaises(ValueError):
                    helper.check_screens(message)
        helper.check_screens(dict(valid, world='future', screens=[dict(screen, name='x' * 64)] * 16))
        helper.check_screens(dict(valid, screens=[]))


class PeerTest(unittest.IsolatedAsyncioTestCase):
    async def test_peer_defaults_keep_the_laptop_view_protocol_and_events(self):
        reader, writer = asyncio.StreamReader(), mock.Mock()
        peer = helper.HelperPeer(reader, writer)
        peer.refresh.clear()
        request = peer.send('get_home')
        self.assertEqual(json.loads(writer.write.call_args.args[0]),
                         dict(protocol='aresos-shell/1.2', id=request, op='get_home'))
        future = peer.requests[request] = asyncio.get_running_loop().create_future()
        reply = dict(protocol=helper.PROTOCOL, id=request, ok=True)
        reader.feed_data(wire(dict(screens(), protocol=helper.PROTOCOL),
                              dict(protocol=helper.PROTOCOL, event='apps_running', apps=['mail', '!']),
                              dict(protocol=helper.PROTOCOL, event='home_changed'), reply))
        reader.feed_eof()
        changed = mock.Mock()
        with self.assertRaises(EOFError):
            await peer.read(changed)
        changed.assert_called_once_with(peer, ['mail'])
        self.assertTrue(peer.refresh.is_set())
        self.assertEqual(future.result(), reply)


class SearchHelper(StandIn):
    """A 1.3 stand-in helper for the native home's view (package 366). Its hello grants `grants`, with `first` in the
    same write; it pages the home and the catalogue (one page without list_paging, no details without app_details),
    answers view_focus and view_alive with {}, and an open from `results`, else as starting."""

    def __init__(self, path, *, grants=GRANTS, **fields):
        super().__init__(path, page_size=fields.pop('page_size', 5), **fields)
        self.grants = list(grants)
        self.first = []

    @staticmethod
    def write(peer, *messages):
        peer.wfile.write(wire(*({**message, 'protocol': PROTOCOL} for message in messages)))

    def answer(self, peer, request):
        op = request['op']
        reply = dict(id=request['id'], ok=True)
        if op == 'hello':
            self.write(peer, dict(reply, minor=3, capabilities=self.grants), *self.first)
            return
        if op in ('get_home', 'list_apps'):
            if self.before_page is not None:
                self.before_page(request)
            if op == 'get_home':
                rows = self.houses if self.revision is not None else []
                reply.update(revision=self.revision, palette=self.palette if self.revision is not None else {})
            else:
                rows = self.programs
                if 'app_details' not in self.grants:
                    rows = [{key: row[key] for key in ('id', 'name')} for row in rows]
                reply.update(revision=self.catalogue_revision)
            if request.get('cursor') == 'stale':
                reply = dict(id=request['id'], ok=False, error='invalid_cursor')
            else:
                size = self.page_size if 'list_paging' in self.grants else len(rows)
                start = int(request.get('cursor', '0'))
                if start + size < len(rows):
                    reply['next'] = str(start + size)
                reply['apps'] = rows[start:start + size]
        elif op in ('open_app', 'activate_app'):
            self.opens.append(request['app_id'])
            reply.update(self.results.get(request['app_id'], {'state': 'starting'}))
        elif op in ('set_setting', 'wake_world'):
            reply.update(state='accepted')
        elif op not in ('view_focus', 'view_alive'):
            reply = dict(id=request['id'], ok=False, error='invalid_state')
        self.write(peer, reply)

    def event(self, name, peers=None, **fields):
        # StandIn's publish and change_catalogue send their events through here, in 1.3.
        self.serial += 1
        for peer in list(self.peers if peers is None else peers):
            try:
                self.write(peer, dict(id=f'e-{self.serial}', event=name, **fields))
            except (BrokenPipeError, ConnectionResetError):
                pass

    def emit(self, name, **fields):
        with self.lock:
            self.event(name, **fields)

    def send(self, message):
        with self.lock:
            for peer in list(self.peers):
                self.write(peer, message)

    def sent(self, start=0):
        """The requests after the hello, without their IDs: the hello's token never reaches an assertion."""
        return [{key: value for key, value in request.items() if key not in ('id', 'protocol')}
                for request in self.requests[start:] if request['op'] != 'hello']

    def hellos(self):
        return [index for index, request in enumerate(self.requests) if request['op'] == 'hello']


class SearchViewTest(unittest.TestCase):
    """Package 366, part E: HomeView's grants, catalogue, focus, beat and opens against a 1.3 stand-in."""

    def setUp(self):
        self.folder = Path(self.enterContext(scratch()))
        self.got = queue.Queue()
        self.skipped = []

    def helper(self, name='helper', **fields):
        server = SearchHelper(self.folder / f'{name}.sock', **fields)
        self.addCleanup(server.drop)
        return server

    def view(self, server, *, world=None):
        view = helper.HomeView(server.path, INSTANCE, TOKEN, lambda message: self.got.put(('screens', message)),
                               lambda callback, *args: callback(*args),
                               apps=lambda pair: self.got.put(('apps', pair)),
                               search_requested=lambda: self.got.put(('search',)),
                               notice=lambda text: self.got.put(('notice', text)), world=world)
        view.start()
        self.addCleanup(lambda: view.thread.is_alive() and view.stop())
        return view

    def until(self, kind, live=False):
        """The next callback of this kind (with live, the next that is not None) within 8 s; the others before it are
        kept in self.skipped. A deadline of its own: a view that keeps reconnecting keeps publishing."""
        deadline = time.monotonic() + 8
        while (left := deadline - time.monotonic()) > 0:
            try:
                item = self.got.get(timeout=left)
            except queue.Empty:
                break
            value = item[1] if len(item) > 1 else None
            if item[0] == kind and (value is not None or not live):
                return value
            self.skipped.append(item)
        self.fail(f'no {kind} callback within 8 s')

    def open(self, view, app_id='test-web-1'):
        results = queue.Queue()
        view.open(app_id, results.put)
        return results.get(timeout=6)

    def connected(self, server, count=1):
        """Wait for the count-th accepted hello: the view_focus that follows it."""
        def ready():
            hellos = server.hellos()
            return len(hellos) >= count and any(
                request['op'] == 'view_focus' for request in server.requests[hellos[count - 1]:])
        wait_for(ready, duration=5)

    def test_hello_reads_the_catalogue_and_home_as_one_pair(self):
        server = self.helper()
        server.first = [screens()]
        server.start()
        view = self.view(server)
        self.assertEqual(self.until('screens'), screens())
        programs, houses = self.until('apps')
        self.assertEqual(len(programs), 12)
        self.assertEqual(programs[0], dict(id='test-game-1', name='Test Game 1', generic_name='Test Program',
                                           keywords=['keyword-1']))
        self.assertEqual(len(houses), 12)
        self.assertEqual(houses[0], dict(id='test-game-1', short='game-1', name='Test Game 1'))
        self.assertEqual([request['op'] for request in server.sent()][:2], ['view_focus', 'get_home'])
        self.assertEqual(server.sent()[0], dict(op='view_focus', focused=False))
        self.assertTrue(view.granted == frozenset(GRANTS))

    def test_each_grant_missing_in_turn(self):
        for missing in GRANTS:
            if missing == 'views':
                continue
            with self.subTest(missing=missing):
                self.got, self.skipped = queue.Queue(), []
                grants = [name for name in GRANTS if name != missing]
                server = self.helper(missing, grants=grants)
                server.first = [screens()]
                server.start()
                view = self.view(server)
                self.connected(server)
                self.assertEqual(self.until('screens'), None if missing == 'screens' else screens())
                if missing != 'list_apps':
                    programs, houses = self.until('apps', live=True)
                    self.assertEqual(len(programs), 12)
                    self.assertEqual(len(houses), 0 if missing == 'home_state' else 12)
                    self.assertEqual((programs[0]['generic_name'], programs[0]['keywords']),
                                     (None, []) if missing == 'app_details' else ('Test Program', ['keyword-1']))
                # The missing grant's event first: the open's reply behind them shows that it was dropped.
                moved = dict(screens(world='starting'), id='e-3')
                events = [('search_view', dict(id='e-1', event='search_requested'), ('search',)),
                          ('notices', dict(id='e-2', event='notice', text=NOTICE), ('notice', NOTICE)),
                          ('screens', moved, ('screens', moved))]
                events.sort(key=lambda event: event[0] != missing)
                for _grant, message, _callback in events:
                    server.send(message)
                view.focus_changed(True, 'search')
                view.alive()
                self.assertEqual(self.open(view), {'state': 'starting'})
                wanted = [callback for grant, _message, callback in events if grant != missing]
                delivered = []
                while not self.got.empty():
                    delivered.append(self.got.get_nowait())
                self.assertEqual(self.skipped + delivered, wanted)
                sent = server.sent()
                self.assertEqual(sent[0], dict(op='view_focus', focused=False))
                self.assertEqual([request for request in sent if request['op'] not in ('get_home', 'list_apps')][1:], [
                    dict(op='view_focus', focused=True, **({} if missing == 'search_view' else {'surface': 'search'})),
                    *([] if missing == 'view_alive' else [dict(op='view_alive')]),
                    dict(op='open_app' if missing == 'activate_app' else 'activate_app', app_id='test-web-1',
                         **({} if missing == 'search_view' else {'screen': 'world'})),
                ])
                reads = {request['op'] for request in sent} & {'get_home', 'list_apps'}
                self.assertEqual(reads, set() if missing == 'list_apps' else {'list_apps'} if missing == 'home_state'
                                 else {'get_home', 'list_apps'})
                pages = sum(request['op'] == 'list_apps' for request in sent)
                self.assertEqual(pages, 0 if missing == 'list_apps' else 1 if missing == 'list_paging' else 3)
                self.assertEqual(len(server.connections), 1, 'a missing grant never ends the connection')
                view.stop()
                server.drop()

    def test_no_open_grant_answers_unavailable(self):
        server = self.helper(grants=[name for name in GRANTS if name not in ('open_app', 'activate_app')])
        server.start()
        view = self.view(server)
        self.connected(server)
        self.assertEqual(self.open(view), helper.UNAVAILABLE)
        self.assertEqual(server.opens, [])

    def test_old_helper_can_send_a_style_without_enabling_world_rows(self):
        server = self.helper()
        server.first = [dict(screens(), style='minecraft', start='closed', start_id=17)]
        server.start()
        self.view(server, world=lambda state, wake: self.got.put(('world', (state, wake))))
        self.assertEqual(self.until('world'), (None, False))
        self.assertIsNotNone(self.until('apps'))

    def test_ping_waits_for_the_first_catalogue_to_reach_the_search_model(self):
        server = self.helper()
        server.first = [dict(id='e-1', event='view_ping', ping=71)]
        server.start()
        gtk = queue.Queue()
        model = search.Search()
        view = helper.HomeView(server.path, INSTANCE, TOKEN, lambda _: None,
                               lambda callback, *args: gtk.put((callback, args)), apps=model.set_catalogue)
        view.start()
        self.addCleanup(view.stop)
        self.connected(server)

        def dispatch():
            callback, args = gtk.get(timeout=3)
            self.assertFalse(callback(*args))

        self.assertEqual(model.hint, search.OFFLINE)
        dispatch()  # ping during hello, before the first publication to the search
        self.assertEqual(model.hint, search.OFFLINE)
        view.focus_changed(False, 'icons')  # worker barrier behind an echo, if there was one
        wait_for(lambda: dict(op='view_focus', focused=False, surface='icons') in server.sent(), duration=3)
        self.assertFalse(any('ping' in request for request in server.sent()))

        dispatch()  # publish the first complete catalogue on GTK
        self.assertIsNotNone(model.by_id)
        self.assertFalse(view.focus[0])
        server.emit('view_ping', ping=72)
        dispatch()
        wait_for(lambda: dict(op='view_alive', ping=72) in server.sent(), duration=3)

    @needs(find_spec('gi') is not None, 'PyGObject')
    def test_private_main_context_echoes_only_after_the_current_catalogue(self):
        from gi.repository import GLib
        model = search.Search()
        view = helper.HomeView(None, None, None, None, None, apps=model.set_catalogue)
        old, view.peer = mock.Mock(), mock.Mock()
        context = GLib.MainContext.new()

        def dispatch(callback, *args):
            source = GLib.idle_source_new()
            source.set_callback(lambda *_: callback(*args))
            source.attach(context)
            self.assertTrue(context.iteration(False))

        with mock.patch.object(view, '_hop', side_effect=lambda fn, *args: fn(*args)):
            dispatch(view._ping_on_gtk, view.peer, 1)
            view.peer.send.assert_not_called()
            dispatch(view._catalogue_on_gtk, view.peer, ([], []))
            self.assertIsNotNone(model.by_id)
            dispatch(view._ping_on_gtk, old, 2)
            dispatch(view._ping_on_gtk, view.peer, 3)
            view.peer.send.assert_called_once_with('view_alive', ping=3)
            old.send.assert_not_called()

    def test_drawing_callback_cannot_reply_on_a_replacement_connection(self):
        server = self.helper()
        server.start()
        drawing = queue.Queue()
        view = helper.HomeView(server.path, INSTANCE, TOKEN, lambda _: None,
                               lambda callback, *args: drawing.put((callback, args)), apps=lambda _: None)
        view.start()
        self.addCleanup(view.stop)
        self.connected(server)
        publish, args = drawing.get(timeout=3)
        publish(*args)
        server.emit('view_ping', ping=71)
        callback, args = drawing.get(timeout=2)
        server.drop()
        server.start()
        self.connected(server, 2)
        self.assertFalse(callback(*args))
        view.focus_changed(True, 'icons')  # barrier behind the old callback on the worker
        wait_for(lambda: dict(op='view_focus', focused=True, surface='icons') in server.sent(), duration=3)
        self.assertFalse(any('ping' in request for request in server.sent()))

    def test_view_focus_is_sent_again_after_a_reconnect_while_the_search_is_open(self):
        server = self.helper()
        server.start()
        view = self.view(server)
        self.until('apps')
        view.focus_changed(True, 'search')
        wait_for(lambda: dict(op='view_focus', focused=True, surface='search') in server.sent(), duration=5)
        server.drop()
        self.assertIsNone(self.until('apps'), 'no catalogue while the helper is away')
        server.start()
        self.connected(server, 2)
        second = server.hellos()[1]
        self.assertEqual(server.sent(second)[0], dict(op='view_focus', focused=True, surface='search'))
        self.until('apps', live=True)
        view.focus_changed(False, 'search')
        wait_for(lambda: server.sent(second)[-1] == dict(op='view_focus', focused=False, surface='search'),
                 duration=5)
        view.focus_changed(True, 'icons')
        wait_for(lambda: server.sent(second)[-1] == dict(op='view_focus', focused=True, surface='icons'),
                 duration=5)
        with self.assertRaises(ValueError):
            view.focus_changed(True, 'bar')
        with self.assertRaises(ValueError):
            view.focus_changed(1, 'search')

    def test_pages_that_move_restart_the_read(self):
        server = self.helper(page_size=2)
        server.start()

        def change(request):
            if request['op'] == 'get_home' and 'cursor' in request:
                server.before_page = None
                server.revision = 'new'
                server.houses, server.programs = server.houses[:4], server.programs[:5]

        server.before_page = change
        self.view(server)
        programs, houses = self.until('apps')
        self.assertEqual((len(programs), len(houses)), (5, 4), 'only the whole read after the change is handed over')
        first_pages = [request for request in server.sent() if request['op'] == 'get_home' and 'cursor' not in request]
        self.assertEqual(len(first_pages), 2)

        # A catalogue that changes between its pages, and a cursor the helper no longer knows, start the read again.
        def stale(request):
            if request['op'] == 'list_apps' and 'cursor' in request:
                server.before_page = None
                request['cursor'] = 'stale'

        server.before_page = stale
        before = len(server.requests)
        server.change_catalogue('second', server.programs[:3], server.houses[:2])
        programs, houses = self.until('apps')
        self.assertEqual(([row['id'] for row in programs], len(houses)), ([row['id'] for row in server.programs], 2))
        self.assertGreaterEqual(sum(request['op'] == 'list_apps' and 'cursor' not in request
                                    for request in server.requests[before:]), 2)

        server.publish('third', server.houses[:1])
        programs, houses = self.until('apps')
        self.assertEqual((len(programs), houses), (3, [dict(id=server.houses[0]['id'], short=server.houses[0]['short'],
                                                           name=programs[0]['name'])]))
        # A change event during the read, with pages that still agree with each other: the read starts again, so
        # no pair mixes the old first page with a new second one.
        def renamed(request):
            if request['op'] == 'list_apps' and 'cursor' in request:
                server.before_page = None
                server.programs = [dict(row, name=row['name'] + ' renamed') for row in server.programs]
                server.event('apps_changed', revision=server.catalogue_revision)

        server.before_page = renamed
        server.emit('apps_changed', revision=server.catalogue_revision)
        programs, _houses = self.until('apps')
        self.assertEqual([row['name'].endswith(' renamed') for row in programs], [True] * 3)
        server.publish(None, [])
        self.assertEqual(self.until('apps')[1], [], 'no home yet is no house')

    def test_a_house_the_catalogue_does_not_list_is_named_by_its_short_name(self):
        server = self.helper()
        server.programs = [row for row in server.programs if row['id'] != 'test-web-1']
        server.start()
        self.view(server)
        programs, houses = self.until('apps')
        self.assertEqual(next(house for house in houses if house['id'] == 'test-web-1'),
                         dict(id='test-web-1', short='web-1', name='web-1'))

    def test_bad_catalogue_rows_end_the_connection(self):
        for case, change in (('name', lambda rows: rows[0].update(name=7)),
                             ('short', lambda rows: rows[0].update(short=None))):
            with self.subTest(case=case):
                self.got, self.skipped = queue.Queue(), []
                server = self.helper(case)
                change(server.programs if case == 'name' else server.houses)
                server.start()
                view = self.view(server)
                wait_for(lambda: len(server.connections) >= 2, duration=5)
                self.assertEqual([item for item in list(self.got.queue) if item[0] == 'apps' and item[1] is not None],
                                 [])
                view.stop()

    def test_the_cases_file_through_the_view_and_the_model(self):
        """The pair HomeView hands over is the one the model's test builds from search-cases.json."""
        cases = json.loads((ROOT / 'mod/src/test/resources/search-cases.json').read_text())
        server = self.helper()
        server.programs = sorted(cases['catalogue'], key=lambda row: row['id'])
        server.houses = sorted((dict(row, group='internet', place='N0L0', cells='.' * 144) for row in cases['home']),
                               key=lambda row: row['id'])
        server.start()
        self.view(server)
        found = search.Search()
        found.set_catalogue(self.until('apps'))
        for case in cases['cases']:
            with self.subTest(query=case['query']):
                found.reset()
                found.add_text(case['query'])
                self.assertEqual(found.ranked, case['expected'])

    def test_order_of_view_focus_and_activate_app_on_the_socket(self):
        server = self.helper()
        server.start()
        view = self.view(server)
        self.until('apps')
        start = len(server.requests)
        results = queue.Queue()
        # Enter's close order (part F): view_focus false, then the open. And the other way round: the open is written
        # in the hop itself, so a later focus report never passes it.
        view.focus_changed(False, 'search')
        view.open('test-web-1', results.put)
        view.open('test-web-2', results.put)
        view.focus_changed(True, 'search')
        view.alive()
        view.open('test-web-3', results.put)
        for _ in range(3):
            self.assertEqual(results.get(timeout=6), {'state': 'starting'})
        wait_for(lambda: len(server.requests) >= start + 6, duration=5)
        self.assertEqual(server.sent(start), [
            dict(op='view_focus', focused=False, surface='search'),
            dict(op='activate_app', app_id='test-web-1', screen='world'),
            dict(op='activate_app', app_id='test-web-2', screen='world'),
            dict(op='view_focus', focused=True, surface='search'),
            dict(op='view_alive'),
            dict(op='activate_app', app_id='test-web-3', screen='world'),
        ])

    def test_open_app_to_a_helper_without_activate_app(self):
        server = self.helper(grants=[name for name in GRANTS if name != 'activate_app'])
        server.results['test-web-1'] = dict(ok=False, state='failed', message='not_installed')
        server.start()
        view = self.view(server)
        self.until('apps')
        self.assertEqual(self.open(view, 'test-web-2'), {'state': 'starting'})
        self.assertEqual(self.open(view), {'state': 'failed', 'message': 'not_installed'})
        self.assertEqual([request for request in server.sent() if request['op'] in ('open_app', 'activate_app')], [
            dict(op='open_app', app_id='test-web-2', screen='world'),
            dict(op='open_app', app_id='test-web-1', screen='world')])

    def test_an_app_that_is_already_open_shows_no_failure(self):
        server = self.helper()
        server.results['test-web-1'] = dict(state='activated')
        server.results['test-web-2'] = dict(ok=False, state='failed', error='activation_timeout',
                                            message='the compositor did not activate the app window')
        server.results['test-web-3'] = dict(state='future')
        server.start()
        view = self.view(server)
        found = search.Search()
        found.set_catalogue(self.until('apps'))
        result = self.open(view)
        self.assertEqual(result, {'state': 'activated'})
        self.assertIsNone(found.toast('test-web-1', result))
        failed = self.open(view, 'test-web-2')
        self.assertEqual(failed, {'state': 'failed', 'message': 'Could not open the app'})
        self.assertEqual(found.toast('test-web-2', failed), "Couldn't open Test Web 2: Could not open the app")
        self.assertEqual(self.open(view, 'test-web-3'), {'state': 'failed', 'message': 'Could not open the app'})
        # The old laptop home's reading of an open is unchanged: it never asks activate_app.
        self.assertEqual(helper.launch_result(dict(ok=True, state='activated')),
                         {'state': 'failed', 'message': 'Could not open the app'})

    def test_beats_dropped_and_opens_unavailable_while_offline(self):
        server = self.helper()
        unstarted = helper.HomeView(server.path, INSTANCE, TOKEN, lambda _: None, lambda callback, *args: callback(*args))
        results = queue.Queue()
        unstarted.open('test-web-1', results.put)
        self.assertEqual(results.get_nowait(), helper.UNAVAILABLE)
        unstarted.alive()
        unstarted.focus_changed(True, 'search')

        view = self.view(server)
        self.assertIsNone(self.until('screens'), 'no helper yet')
        for _ in range(3):
            view.alive()
        view.focus_changed(True, 'search')
        began = time.monotonic()
        self.assertEqual(self.open(view), helper.UNAVAILABLE)
        self.assertLess(time.monotonic() - began, 1, 'an open while offline is answered at once')
        server.start()
        self.connected(server)
        self.assertEqual(server.sent()[0], dict(op='view_focus', focused=True, surface='search'))
        self.until('apps', live=True)
        server.drop()
        self.assertIsNone(self.until('apps'))
        view.alive()
        self.assertEqual(self.open(view), helper.UNAVAILABLE)
        server.start()
        self.connected(server, 2)
        self.until('apps', live=True)
        view.alive()
        self.assertEqual(self.open(view), {'state': 'starting'})
        self.assertEqual([request['op'] for request in server.sent()].count('view_alive'), 1,
                         'only the beat sent while connected')
        self.assertEqual(server.opens, ['test-web-1'])
        view.stop()
        results = queue.Queue()
        view.open('test-web-1', results.put)
        self.assertEqual(results.get_nowait(), helper.UNAVAILABLE)
        view.alive()

    def test_events_before_the_hello_check_wait_for_it(self):
        server = self.helper()
        server.first = [dict(id='e-1', event='search_requested'), dict(id='e-2', event='notice', text=NOTICE),
                        screens()]
        server.start()
        self.view(server)
        # Sorted: whether they come in the hello reply's read or just after it, each is handed over once.
        self.assertEqual(sorted(self.got.get(timeout=5) for _ in range(3)),
                         sorted([('screens', screens()), ('search',), ('notice', NOTICE)]))
        server.grants = [name for name in GRANTS if name not in ('search_view', 'notices')]
        server.drop()
        server.start()
        self.assertEqual(self.until('screens', live=True), screens())
        self.until('apps', live=True)
        self.assertEqual([item for item in self.skipped if item[0] in ('search', 'notice')], [])

    def test_bad_notices_are_dropped_and_the_connection_stays(self):
        server = self.helper()
        server.start()
        view = self.view(server)
        self.until('apps')
        for text in ('', 'x' * 201, 'bell\x07', 'c1\x85', 'del\x7f', 7, None, ['a']):
            server.emit('notice', text=text)
        server.emit('notice', text='x' * 200)
        server.emit('notice', text='Line with a non-breaking\u00a0space and \u00e9')
        self.assertEqual(self.until('notice'), 'x' * 200)
        self.assertEqual(self.until('notice'), 'Line with a non-breaking\u00a0space and \u00e9')
        self.assertEqual(self.skipped, [])
        self.assertEqual(self.open(view), {'state': 'starting'})
        self.assertEqual(len(server.connections), 1)

    def test_no_new_public_name_in_helper(self):
        # The old laptop home star-imports helper.py: a new public name could shadow one of its own.
        self.assertEqual(sorted(name for name in vars(helper) if not name.startswith('_')), [
            'CAPABILITIES', 'EMPTY_HOME', 'HOME_PROTOCOL', 'HelperPeer', 'HelperView', 'HomeView', 'ID',
            'MAX_HOME_APPS', 'MAX_HOME_BYTES', 'MAX_MESSAGE', 'PROTOCOL', 'Path', 'RECONNECT_DELAYS', 'UNAVAILABLE',
            'asyncio', 'cached_home', 'catalogue', 'check_screens', 'encode_home', 'json', 'launch_result',
            'load_home', 'os', 'page_home', 're', 'read_regular', 'save_home', 'string', 'sys', 'tempfile',
            'threading', 'valid_id'])


class RealHelperTest(shell_views.ViewBase):
    """HomeView against the real helper in this process (package 366): Super's search_requested, the beat, the
    supervisor's notice, and an open that brings a window back. No compositor: the windows are the helper's model."""

    def test_picture_waits_for_one_unfocused_drawing_turn_then_saves_and_closes(self):
        import test_aresos_guardian as guardian

        game = guardian.WorldOffTest()
        self.addCleanup(game.doCleanups)
        game.setUp()
        sup, pid, lifecycle = game.connected()
        game.runner.lock_held = True
        service = self.start(tracked=True, token=TOKEN)
        parent, child = socket.socketpair(socket.AF_UNIX, socket.SOCK_SEQPACKET)
        for end in (parent, child):
            self.addCleanup(end.close)
            end.setblocking(False)
        shell = shell_tests.shell
        service.status = shell.StatusPipe(child.fileno())
        path = os.path.join(self.folder.name, 'ping.sock')
        server = shell.Server(path, service, status_fd=child.fileno(), managed=True)
        self.addCleanup(server.close)
        drawing = queue.Queue()
        model = search.Search()
        view = helper.HomeView(path, shell_tests.INSTANCE, TOKEN, lambda _: None,
                               lambda callback, *args: drawing.put((callback, args)), apps=model.set_catalogue)

        def step():
            server.step(timeout=.01)
            while True:
                try:
                    packet = parent.recv(4096)
                except BlockingIOError:
                    break
                sup.on_helper_status(json.loads(packet))
            sup.tick()
            return True

        def queued_draw():
            step()
            return not drawing.empty()

        def send(packet):
            return parent.send(packet) == len(packet)

        with mock.patch.object(game.runner, 'send_helper', side_effect=send):
            sup.send_helper_state()
            step()
            view.start()
            self.addCleanup(view.stop)
            wait_for(queued_draw, duration=3)
            publish, args = drawing.get_nowait()
            self.assertEqual(args[0]['style'], 'minecraft')
            publish(*args)
            wait_for(queued_draw, duration=3)
            publish, args = drawing.get_nowait()
            publish(*args)
            self.assertIn('browser', model.by_id)

            answers = game.off(sup)
            wait_for(queued_draw, duration=3)
            view.focus_changed(False, 'icons')  # the worker still serves the socket while drawing waits
            wait_for(lambda: step() and service.search_view().focus_surface == 'icons', duration=3)
            self.assertEqual((answers, lifecycle.sent, game.record()), ([], [], None))
            self.assertFalse(service.search_view().focused)
            callback, args = drawing.get_nowait()
            self.assertFalse(callback(*args), 'a GLib idle callback must run just once')
            wait_for(lambda: step() and lifecycle.sent, duration=3)
            self.assertEqual([msg['op'] for msg in lifecycle.sent], ['save_world'])
            self.assertIsNone(service.search_view().alive_at)
            game.confirm(sup, lifecycle)
            game.end_game(sup, pid, 143)
            game.unlock(sup)
            self.assertEqual([reply['pick'] for reply in answers], ['saved'])
            game.assert_picture(sup)

    def test_search_requested_notice_and_an_open(self):
        service = self.start(tracked=True, token=TOKEN)
        supervisor, status = socket.socketpair(socket.AF_UNIX, socket.SOCK_SEQPACKET)
        for end in (supervisor, status):
            self.addCleanup(end.close)
            end.setblocking(False)
        service.status = shell_tests.shell.StatusPipe(status.fileno())
        super_key = shell_tests.shell.SearchSignal()
        path = os.path.join(self.folder.name, 'shell.sock')
        server = shell_tests.shell.Server(path, service, search=super_key, status_fd=status.fileno(), managed=True)
        self.addCleanup(server.close)
        got = queue.Queue()
        view = helper.HomeView(path, shell_tests.INSTANCE, TOKEN, lambda _screens: None,
                               lambda callback, *args: callback(*args),
                               apps=lambda pair: got.put(('apps', pair)),
                               search_requested=lambda: got.put(('search',)),
                               notice=lambda text: got.put(('notice', text)))
        view.start()
        self.addCleanup(view.stop)

        def pump(predicate, duration=5):
            def step():
                server.step(timeout=0.025)
                return predicate()
            return wait_for(step, duration=duration)

        def callback(kind):
            def arrived():
                while not got.empty():
                    item = got.get_nowait()
                    if item[0] == kind:
                        return item
            return pump(arrived)

        shell = shell_tests.shell
        with mock.patch.object(shell.LOG, 'disabled', False), self.assertLogs(shell.LOG, 'INFO') as logs:
            programs, houses = callback('apps')[1]
            self.assertIn('browser', [program['id'] for program in programs])
            home = service.views['view:home']
            self.assertTrue({'search_view', 'view_alive', 'notices', 'activate_app'} <= home.granted)

            super_key.record(signal.SIGUSR1, None)
            callback('search')
            self.assertIsNotNone(service.native_request)
            view.focus_changed(True, 'search')
            pump(lambda: service.native_request is None and home.focused and home.focus_surface == 'search')
            self.now[0] += 1
            view.alive()
            pump(lambda: home.alive_at == self.now[0])

            supervisor.send(json.dumps(dict(op='notice', text=NOTICE)).encode())
            self.assertEqual(callback('notice')[1], NOTICE)

            self.show(service.windows, 30, 'google-chrome')
            service.windows_changed()
            results = queue.Queue()
            view.focus_changed(False, 'search')
            view.open('browser', results.put)
            pump(lambda: self.activations == [30])
            service.windows.state(30, True)
            service.windows.done(30)
            service.windows_changed()
            self.assertEqual(pump(lambda: None if results.empty() else results.get_nowait()), {'state': 'activated'})
            self.assertFalse(home.focused)
        lines = [line.split(':', 2)[2] for line in logs.output]
        for line in ('Super: asked the native search', 'Super: the native search has the keyboard',
                     'Super: the native search closed', 'a notice from the supervisor went to 1 view(s)'):
            self.assertIn(line, lines)
        self.assertFalse(any(TOKEN in line for line in logs.output))
        self.assertEqual(self.popen.call_count, 0, 'a window was brought back, nothing was started')


class EntryTest(unittest.TestCase):
    def test_missing_runtime(self):
        result = subprocess.run([PROGRAM], env={}, capture_output=True, text=True, timeout=5)
        self.assertEqual((result.returncode, result.stdout, result.stderr),
                         (1, '', 'aresos-home: runtime directory unavailable\n'))


@needs(headless_available() and layer_library()
       and all(shutil.which(tool, path='/usr/bin') for tool in ('grim', 'foot'))
       and find_spec('PIL') is not None,
       'private labwc, the layer library, grim, Pillow and foot')
class HeadlessTest(unittest.TestCase):
    def setUp(self):
        self.work = Path(self.enterContext(scratch()))
        self.socket_path = self.work / 'helper.sock'

    def fixture(self, **fields):
        path = self.work / 'fixture'
        path.mkdir()
        gui = self.enterContext(HomeHeadless(path, self.socket_path, **fields))
        gui.parent()
        return gui

    def wait_layer(self, gui):
        layers = wait_for(gui.layers)
        self.assertEqual(len(layers), 1)
        layer, (output, level) = next(iter(layers.items()))
        wait_for(lambda: f'zwlr_layer_surface_v1{layer}.ack_configure(' in gui.log_text())
        return layer, output, level

    def test_home_view_receives_screens_from_the_real_helper(self):
        from test_aresos_shell import REGISTRY, shell

        gui = self.fixture()
        windows = shell.Windows()
        wayland = shell.ForeignToplevels.connect(windows, {'WAYLAND_DISPLAY': gui.parent()['display']})
        self.enterContext(wayland.sock)
        launcher = shell.ScopeLauncher(environ=gui.env)
        service = shell.Helper(REGISTRY, INSTANCE, None, self.work / 'journal.json',
                               windows=windows, launcher=launcher, view_token=TOKEN)
        self.addCleanup(service.watcher.stop)
        supervisor, status = socket.socketpair(socket.AF_UNIX, socket.SOCK_SEQPACKET)
        self.enterContext(supervisor)
        self.enterContext(status)
        # Since package 366 the helper drains its status socket until it would block; in the program StatusPipe makes
        # the fd non-blocking first (aresos-shell, STATUS_DRAIN_PACKETS). A blocking end here would hang the read.
        status.setblocking(False)
        server = shell.Server(str(self.socket_path), service, wayland=wayland, status_fd=status.fileno(), managed=True)
        self.addCleanup(server.close)
        updates = queue.Queue()
        view = helper.HomeView(self.socket_path, INSTANCE, TOKEN, updates.put, lambda send, value: send(value))
        view.start()
        self.addCleanup(view.stop)

        def next_update():
            def get():
                server.step(timeout=0.025)
                return (updates.get_nowait(),) if not updates.empty() else None

            message, = wait_for(get, duration=5)
            self.assertIsNotNone(message)
            return {key: value for key, value in message.items() if key != 'id'}

        self.assertEqual(next_update(), screens())
        supervisor.sendall(json.dumps(dict(op='state', seq=1, world='starting', launch=None)).encode())
        self.assertEqual(next_update(), screens(world='starting'))

    def test_surface_and_release_of_wayland_buffers(self):
        from PIL import Image

        with ScreensHelper(self.socket_path, screens()) as server:
            gui = self.fixture()
            gui.start_home(environment_probe=True)
            layer, _output, level = self.wait_layer(gui)
            self.assertEqual(gui.layer_output(), 'HEADLESS-1')
            self.assertEqual(level, 0)
            for call in ('set_anchor(15)', 'set_keyboard_interactivity(0)', 'set_exclusive_zone(-1)'):
                self.assertIn(f'zwlr_layer_surface_v1{layer}.{call}', gui.log_text())
            env = json.loads((gui.path / 'environment.json').read_text())
            self.assertEqual(env, dict(before=[False] * 5, after=[True] * 5, token_read=True))
            smaps = Path(f'/proc/{gui.pid}/smaps')
            wait_for(lambda: 'gdk-wayland' in smaps.read_text())

            def black():
                with Image.open(gui.capture()) as image:
                    return (image.size == (1920, 1080)
                            and image.convert('RGB').getextrema() == ((13, 13), (13, 13), (16, 16)))

            wait_for(black, duration=5)
            if destination := os.environ.get('ARESOS_HOME_TEST_SCREENSHOT'):
                shutil.copyfile(gui.path / 'picture.png', destination)
            server.send_screens(screens(world='awake', on_output=True))
            wait_for(lambda: not gui.layers() and 'gdk-wayland' not in smaps.read_text())
            self.assertIsNone(gui.request('status'))
            server.send_screens(screens())
            self.wait_layer(gui)
            self.assertEqual(gui.layer_output(), 'HEADLESS-1')
            wait_for(black, duration=5)

    def test_no_helper_uses_fallback(self):
        gui = self.fixture()
        gui.start_home()
        self.wait_layer(gui)
        self.assertEqual(gui.layer_output(), 'HEADLESS-1')

    def test_lost_helper_restores_fallback(self):
        with ScreensHelper(self.socket_path, screens(world='awake', on_output=True)) as server:
            gui = self.fixture()
            gui.start_home()
            wait_for(lambda: 'removed from HEADLESS-1' in gui.log_text() and not gui.layers())
            server.drop()
            self.wait_layer(gui)
            self.assertEqual(gui.layer_output(), 'HEADLESS-1')

    def test_ungranted_screens_keep_fallback(self):
        with ScreensHelper(self.socket_path, screens(world='awake', on_output=True), grant=False) as server:
            gui = self.fixture()
            gui.start_home()
            # Package 366: an accepted hello is followed at once by view_focus, so wait for the hello itself.
            wait_for(lambda: [request['op'] for request in server.requests].count('hello') == 1)
            gui.request('capture', output='HEADLESS-1')
            self.wait_layer(gui)
            self.assertEqual(gui.layer_output(), 'HEADLESS-1')

    def test_two_outputs_move_the_single_surface(self):
        with ScreensHelper(self.socket_path, screens('HEADLESS-2')) as server:
            gui = self.fixture(outputs=2)
            gui.start_home()
            wait_for(lambda: gui.layer_output() == 'HEADLESS-2')
            # The fallback picture can already be on HEADLESS-2 before the hello is answered, and a screens event
            # sent then is replaced by the hello's newer one. The view_focus that follows an accepted hello (package
            # 366) says the next event goes straight through.
            wait_for(lambda: 'view_focus' in [request['op'] for request in server.requests])
            server.send_screens(screens('HEADLESS-1'))
            wait_for(lambda: gui.layer_output() == 'HEADLESS-1')
            gui.request('output-off', output='HEADLESS-1')
            wait_for(lambda: gui.layer_output() == 'HEADLESS-2')

    def test_click_on_picture_leaves_foot_the_keyboard(self):
        from test_aresos_shell import shell

        gui = self.fixture()
        gui.start_home()
        self.wait_layer(gui)
        windows = shell.Windows()
        connection, client = gui.watch_windows(windows)
        with connection:
            gui.request('foot')

            def focused():
                client.roundtrip()
                return (active := windows.active()) and active.app_id == 'home-test-foot'

            wait_for(focused)
            with gui.virtual_input() as device:
                device.click(1850, 1020)
                self.assertTrue(focused(), 'foot lost keyboard focus')
                device.press('a', 'Return')
            typed = gui.path / 'typed'
            wait_for(lambda: typed.exists() and typed.read_text() == 'a')

    def test_wrong_or_missing_preload_creates_no_window(self):
        from test_aresos_shell import shell

        class Announcements(shell.Windows):
            def __init__(self):
                super().__init__()
                self.reported = []

            def new(self, handle):
                self.reported.append(handle)
                super().new(handle)

        gui = self.fixture()
        windows = Announcements()
        connection, client = gui.watch_windows(windows)
        with connection:
            for preload in ('none', 'libm'):
                with self.subTest(preload=preload):
                    gui.start_home(preload)
                    self.assertEqual(wait_for(lambda: gui.request('status')), 1)
                    self.assertEqual(gui.log_text().splitlines(),
                                     ['aresos-home: GTK or gtk4-layer-shell unavailable'])
                    client.roundtrip()
                    self.assertEqual(windows.reported, [])
                    self.assertFalse(gui.layers())

    def test_sigterm_exits_zero(self):
        gui = self.fixture()
        gui.start_home()
        self.wait_layer(gui)
        gui.request('terminate')
        self.assertEqual(wait_for(lambda: (status,) if (status := gui.request('status')) is not None else None), (0,))
        self.assertNotIn('GLib-CRITICAL', gui.log_text())

    def test_no_wayland_display_exits_without_fallback(self):
        gui = self.fixture()
        gui.request('spawn', command=[str(PROGRAM)], settings=dict(
            gui.layer_env, WAYLAND_DISPLAY=str(gui.runtime / 'missing-display')))
        self.assertEqual(wait_for(lambda: gui.request('status')), 1)
        self.assertEqual(gui.log_text().splitlines(), ['aresos-home: Wayland layer-shell unavailable'])

    def test_display_ends_with_labwc(self):
        gui = self.fixture()
        gui.start_home()
        self.wait_layer(gui)
        self.assertIsInstance(gui.request('end-labwc'), int)


class Journal:
    """Stand-ins for HomeView, GLib's timers, the Wayland round trip and the surfaces, writing one shared journal."""

    def __init__(self):
        self.entries, self.timers, self.serial, self.toasts = [], {}, 0, []

    def focus_changed(self, focused, surface=None):
        self.entries.append(('view_focus', focused, surface))

    def alive(self):
        self.entries.append(('alive',))

    def open(self, app_id, callback):
        self.entries.append(('open', app_id))
        self.callback = callback

    def timeout(self, milliseconds, callback):
        self.serial += 1
        self.timers[self.serial] = (milliseconds, callback)
        return self.serial

    def cancel(self, source):
        milliseconds, _ = self.timers.pop(source)
        self.entries.append(('cancel', milliseconds))

    def fire(self, milliseconds):
        """Run every timer of that length once, as GLib would when it falls due; a True return keeps it."""
        for source, (length, callback) in list(self.timers.items()):
            if length == milliseconds and not callback():
                self.timers.pop(source, None)

    def sync(self):
        self.entries.append(('sync',))

    def surface(self, *_):
        journal = self

        class Surface:
            connector = 'eDP-1'

            def redraw(self):
                pass

            def destroy(self):
                journal.entries.append(('destroy',))

        return Surface()

    def control(self):
        model = search.Search()
        model.set_catalogue(([dict(id='notes', name='Notepad', generic_name='Text Editor', keywords=[]),
                              dict(id='paint', name='Paint', generic_name=None, keywords=[])], []))
        return surfaces.SearchControl(self, model, self.surface, self.timeout, self.cancel, self.sync,
                                      self.toasts.append)


class SurfaceLogicTest(unittest.TestCase):
    """Package 366, part F: the search's and the toast's rules that run without a compositor."""

    def setUp(self):
        self.logged = []
        self.enterContext(mock.patch.object(surfaces, 'log', self.logged.append))

    def test_home_monitor(self):
        def entry(name, home, world=True):
            return dict(name=name, home=home, world=world, covered=False, bar='none', reserve=False)

        awake = dict(world='awake', screens=[entry('HDMI-A-1', False), entry('DP-1', True)])
        self.assertEqual(home_monitor(['eDP-1', 'DP-1'], awake), 1)
        # Unlike the picture, the search does not step aside for the world awake on its output.
        self.assertIsNone(picture_monitor(['eDP-1', 'DP-1'], awake))
        self.assertEqual(home_monitor(['HDMI-A-1', 'eDP-1'], awake), 1)
        self.assertEqual(home_monitor(['HDMI-A-1', 'DP-2'], awake), 0)
        self.assertEqual(home_monitor(['DP-2', 'eDP-1'], dict(world='off', screens=[entry('DP-1', False)])), 1)
        self.assertEqual(home_monitor(['DP-2', 'eDP-1'], None), 1)
        self.assertEqual(home_monitor([None, 'DP-2'], None), 0)
        self.assertIsNone(home_monitor([], awake))

    def test_enter_closes_in_order_and_then_opens(self):
        journal = Journal()
        control = journal.control()
        control.requested()
        self.assertEqual(list(journal.timers.values())[0][0], surfaces.DEADLINE)
        control.active(True)
        self.assertEqual(journal.entries, [('cancel', 1000), ('view_focus', True, 'search')])
        control.text('note')
        control.key('Return')
        self.assertEqual(journal.entries[2:], [('cancel', 1000), ('destroy',), ('sync',),
                                               ('view_focus', False, 'search'), ('open', 'notes')])
        self.assertEqual(self.logged, ['search opened on eDP-1', 'search closed on eDP-1'])
        self.assertIsNone(control.surface)
        self.assertEqual(journal.timers, {})

    def test_enter_with_no_hit_does_nothing(self):
        journal = Journal()
        control = journal.control()
        control.requested()
        control.active(True)
        control.text('zzz')
        control.key('KP_Enter')
        self.assertIsNotNone(control.surface)
        self.assertEqual(journal.entries, [('cancel', 1000), ('view_focus', True, 'search')])

    def test_no_keyboard_within_the_deadline_closes_and_sends_nothing(self):
        journal = Journal()
        control = journal.control()
        control.requested()
        journal.fire(surfaces.DEADLINE)
        self.assertIsNone(control.surface)
        self.assertEqual(journal.entries, [('destroy',), ('sync',)])
        self.assertEqual(journal.timers, {})
        control.active(True)   # a late activation of the destroyed window
        self.assertEqual(journal.entries, [('destroy',), ('sync',)])

    def test_the_beat_runs_only_while_open_with_the_keyboard(self):
        journal = Journal()
        control = journal.control()
        control.requested()
        self.assertEqual([length for length, _ in journal.timers.values()], [surfaces.DEADLINE])
        control.active(True)
        self.assertEqual([length for length, _ in journal.timers.values()], [surfaces.BEAT])
        journal.fire(surfaces.BEAT)
        journal.fire(surfaces.BEAT)
        self.assertEqual(journal.entries.count(('alive',)), 2)
        control.key('Escape')
        self.assertEqual(journal.entries[-4:], [('cancel', 1000), ('destroy',), ('sync',),
                                                ('view_focus', False, 'search')])
        self.assertEqual(journal.timers, {})
        journal.fire(surfaces.BEAT)
        self.assertEqual(journal.entries.count(('alive',)), 2)

    def test_each_way_to_close(self):
        for name, close in (('second Super', lambda control: control.requested()),
                            ('keyboard taken', lambda control: control.active(False)),
                            ('click outside', lambda control: control.outside()),
                            ('Escape', lambda control: control.key('Escape'))):
            with self.subTest(name):
                journal = Journal()
                control = journal.control()
                control.requested()
                control.active(True)
                close(control)
                self.assertIsNone(control.surface)
                self.assertEqual(journal.entries[1:], [('view_focus', True, 'search'), ('cancel', 1000), ('destroy',),
                                                       ('sync',), ('view_focus', False, 'search')])
                control.requested()   # the next Super opens a fresh search
                self.assertIsNotNone(control.surface)

    def test_a_second_super_before_the_keyboard_closes_and_sends_nothing(self):
        journal = Journal()
        control = journal.control()
        control.requested()
        control.requested()
        self.assertEqual(journal.entries, [('cancel', 1000), ('destroy',), ('sync',)])

    def test_failed_opens_toast_and_activated_never_does(self):
        journal = Journal()
        control = journal.control()
        for state in ('activated', 'starting', 'focused', 'background', 'closed'):
            control.opened('notes', {'state': state})
        self.assertEqual(journal.toasts, [])
        control.opened('notes', {'state': 'failed', 'message': 'Notepad is not installed'})
        control.opened('notes', dict(helper.UNAVAILABLE))
        self.assertEqual(journal.toasts, ["Couldn't open Notepad: Notepad is not installed", search.OFFLINE])

    def test_toast_replacement_and_end(self):
        journal = Journal()
        shown = []

        def surface(text):
            shown.append(text)
            return journal.surface()

        toast = surfaces.ToastControl(surface, journal.timeout, journal.cancel)
        toast.show('first')
        self.assertEqual([length for length, _ in journal.timers.values()], [surfaces.TOAST])
        toast.show('second')
        self.assertEqual(shown, ['first', 'second'])
        self.assertEqual(journal.entries, [('cancel', 5000), ('destroy',)])
        self.assertEqual(len(journal.timers), 1)
        journal.fire(surfaces.TOAST)
        self.assertEqual(journal.entries, [('cancel', 5000), ('destroy',), ('destroy',)])
        self.assertEqual(journal.timers, {})
        self.assertIsNone(toast.surface)

    @needs(cairo_available(), 'pycairo')
    def test_look_a_cells_are_the_look_packs(self):
        import cairo

        pack = ROOT / 'os/config/usr/share/aresos/look'
        colours = json.loads((pack / 'look.json').read_text())['colours']
        for name, (rows, _inset) in _A_CELLS.items():
            with self.subTest(name):
                image = cairo.ImageSurface.create_from_png(str(pack / f'sprites/{name}.png'))
                data, stride = bytes(image.get_data()), image.get_stride()
                self.assertEqual((image.get_width(), image.get_height()), (len(rows[0]), len(rows)))
                for y, row in enumerate(rows):
                    for x, pixel in enumerate(row):
                        blue, green, red, alpha = data[y * stride + 4 * x:y * stride + 4 * x + 4]
                        expected = None if pixel == '.' else _A_COLOURS[_A_PIXELS[pixel]]
                        self.assertEqual(None if alpha == 0 else f'#{red:02x}{green:02x}{blue:02x}', expected)
        for name, colour in _A_COLOURS.items():
            self.assertEqual(colours[name], colour)

    def test_no_new_public_name_in_look(self):
        from aresos_home import look

        self.assertEqual(sorted(name for name in vars(look) if not name.startswith('_')),
                         ['LookKit', 'SHADOW', 'math', 'mix', 'rgb'])


FOCUS_TRUE = dict(op='view_focus', focused=True, surface='search')
FOCUS_FALSE = dict(op='view_focus', focused=False, surface='search')
EVIDENCE = os.environ.get('HOME_TEST_EVIDENCE')


@needs(headless_available() and layer_library()
       and all(shutil.which(tool, path='/usr/bin') for tool in ('grim', 'foot'))
       and find_spec('PIL') is not None,
       'private labwc, the layer library, grim, Pillow and foot')
class SearchSurfaceTest(unittest.TestCase):
    """Package 366, part F, in a private labwc: the search and the toast against a 1.3 stand-in helper."""

    def setUp(self):
        self.work = Path(self.enterContext(scratch()))
        self.socket_path = self.work / 'helper.sock'

    def start(self, *, rc=False, font=False, programs=(), grants=GRANTS, state=None):
        server = SearchHelper(self.socket_path, page_size=100, grants=grants)
        server.programs = [*server.programs, *programs]
        server.first = [state if state is not None else screens(world='awake', on_output=True)]
        server.start()
        self.addCleanup(server.drop)
        path = self.work / 'fixture'
        path.mkdir()
        gui = self.enterContext(HomeHeadless(path, self.socket_path, rc=rc, font_dir=(
            ROOT / 'os/config/usr/share/fonts/aresos') if font else None))
        gui.parent()
        if trace := os.environ.get('HOME_TEST_TRACE'):
            self.addCleanup(lambda: gui.trace.exists() and shutil.copyfile(gui.trace, trace))
        gui.start_home()
        wait_for(lambda: 'list_apps' in [request['op'] for request in server.sent()]
                 and server.sent()[0] == dict(op='view_focus', focused=False))
        windows = shell_tests.shell.Windows()
        connection, client = gui.watch_windows(windows)
        self.enterContext(connection)

        def active():
            client.roundtrip()
            return (window := windows.active()) and window.app_id

        def mapped(app_id):
            client.roundtrip()
            return any(window.app_id == app_id for window in windows.toplevels.values())

        active.mapped = mapped
        return server, gui, active

    def window(self, gui, active, app_id, **fields):
        gui.request('window', app_id=app_id, **fields)
        wait_for(lambda: active() == app_id)

    def typed(self, gui, app_id, text):
        wait_for(lambda: (gui.path / app_id).exists() and (gui.path / app_id).read_text() == text)

    def open_search(self, server, gui, count=1):
        before = server.sent().count(FOCUS_TRUE)
        server.emit('search_requested')
        wait_for(lambda: server.sent().count(FOCUS_TRUE) == before + 1)
        made = gui.surfaces('aresos-search')
        self.assertEqual(len(made), count)
        return made[-1]

    def close_search(self, server, count=1):
        wait_for(lambda: server.sent().count(FOCUS_FALSE) == count)

    def evidence(self, gui, name):
        if EVIDENCE:
            shutil.copyfile(gui.capture(), Path(EVIDENCE) / name)

    def test_search_surface_takes_typing_and_escape_gives_foot_the_keyboard(self):
        server, gui, active = self.start()
        self.window(gui, active, 'home-test-foot')
        with gui.virtual_input() as device:
            record = self.open_search(server, gui)
            self.assertEqual((record['output'], record['layer'], record['keyboard']), ('HEADLESS-1', 3, 1))
            self.assertIn(record['input'], (None, [(0, 0, 1920, 1080)]))
            # The search holds the keyboard without changing any window's activation.
            self.assertEqual(active(), 'home-test-foot')
            device.type('xy')
            time.sleep(2.3)
            device.press('Escape')
            self.close_search(server)
            sent = server.sent()
            self.assertGreaterEqual(sent[sent.index(FOCUS_TRUE):sent.index(FOCUS_FALSE)].count(dict(op='view_alive')), 2)
            self.assertNotIn(dict(op='view_alive'), sent[sent.index(FOCUS_FALSE):])
            self.assertIsNotNone(gui.surfaces('aresos-search')[0]['gone'])
            device.type('b')
            device.press('Return')
        self.typed(gui, 'home-test-foot', 'b')
        self.assertEqual(gui.log_lines()[-2:], ['aresos-home: search opened on HEADLESS-1',
                                                'aresos-home: search closed on HEADLESS-1'])
        self.assertEqual(gui.request('status'), None)

    def test_enter_sends_the_open_after_view_focus_false(self):
        server, gui, active = self.start()
        self.window(gui, active, 'home-test-foot')
        with gui.virtual_input() as device:
            self.open_search(server, gui)
            device.type('web')
            device.press('Return')
            wait_for(lambda: any(request['op'] == 'activate_app' for request in server.sent()))
            sent = server.sent()
            opened = next(index for index, request in enumerate(sent) if request['op'] == 'activate_app')
            self.assertLess(sent.index(FOCUS_FALSE), opened)
            self.assertTrue(sent[opened]['app_id'].startswith('test-web-'))
            self.assertEqual(sent[opened]['screen'], 'world')
            device.type('a')
            device.press('Return')
        self.typed(gui, 'home-test-foot', 'a')
        self.assertFalse(any('web' in line for line in gui.log_lines()))

    def test_world_at_the_bottom_gets_the_keyboard_back_and_a_click_outside_reaches_nothing(self):
        server, gui, active = self.start(rc=True)
        self.window(gui, active, 'aresos-desktop')
        self.window(gui, active, 'home-test-part')
        with gui.virtual_input() as device:
            device.click(60, 1000)   # the world, beside the part-screen window
            wait_for(lambda: active() == 'aresos-desktop')
            self.open_search(server, gui)
            device.press('Escape')
            self.close_search(server)
            wait_for(lambda: active() == 'aresos-desktop')
            # A click outside the box, on the part-screen window: it closes the search and focuses nothing.
            self.open_search(server, gui, 2)
            device.click(960, 700)
            self.close_search(server, 2)
            time.sleep(0.3)
            self.assertEqual(active(), 'aresos-desktop')
            device.type('w')
            device.press('Return')
        self.typed(gui, 'aresos-desktop', 'w')
        self.assertFalse((gui.path / 'home-test-part').exists())
        with gui.virtual_input() as device:
            device.click(960, 700)   # the point clicked above is on the part-screen window
            wait_for(lambda: active() == 'home-test-part')
        self.assertEqual(sorted(path.name for path in gui.path.glob('executed-*')), [])

    def test_a_window_that_maps_while_open_gets_the_keyboard_after(self):
        server, gui, active = self.start()
        self.window(gui, active, 'home-test-foot')
        with gui.virtual_input() as device:
            self.open_search(server, gui)
            gui.request('window', app_id='home-test-new')
            wait_for(lambda: active.mapped('home-test-new'))
            time.sleep(0.5)
            # labwc raises the new window but leaves the keyboard with the search while it is open.
            self.assertEqual(server.sent().count(FOCUS_FALSE), 0)
            device.press('Escape')
            self.close_search(server)
            wait_for(lambda: active() == 'home-test-new')
            device.type('n')
            device.press('Return')
        self.typed(gui, 'home-test-new', 'n')

    def test_a_second_exclusive_surface_closes_the_search(self):
        server, gui, active = self.start()
        self.window(gui, active, 'home-test-foot')
        with gui.virtual_input():
            self.open_search(server, gui)
            gui.request('barrier', settings=gui.layer_env)
            self.close_search(server)
            wait_for(lambda: (gui.path / 'barrier.json').exists()
                     and json.loads((gui.path / 'barrier.json').read_text())['active'])
            time.sleep(1.5)
            self.assertEqual(gui.request('status'), None)
            self.assertNotIn(dict(op='view_alive'), server.sent()[server.sent().index(FOCUS_FALSE):])

    def test_no_keyboard_closes_it_within_a_second_and_sends_nothing(self):
        # No virtual keyboard: this labwc's seat has no keyboard at all, so the search never gets one.
        server, gui, _active = self.start()
        start = len(server.sent())
        server.emit('search_requested')
        wait_for(lambda: (made := gui.surfaces('aresos-search')) and made[0]['gone'] is not None)
        record = gui.surfaces('aresos-search')[0]
        self.assertGreaterEqual(record['gone'] - record['made'], 950)
        self.assertLess(record['gone'] - record['made'], 1500)
        time.sleep(0.5)
        self.assertEqual(server.sent()[start:], [])

    def test_a_composed_character_through_the_input_method(self):
        server, gui, active = self.start(programs=[dict(
            id='test-fete', name='Fête', generic_name=None, keywords=[], exec_name='native-only', available=True)])
        self.window(gui, active, 'home-test-foot')
        with gui.virtual_input('de') as device:
            self.open_search(server, gui)
            device.press('f', 'dead_circumflex', 'e', 'Return')
            wait_for(lambda: any(request['op'] == 'activate_app' for request in server.sent()))
        self.assertEqual([request['app_id'] for request in server.sent() if request['op'] == 'activate_app'],
                         ['test-fete'])

    def test_toast_passes_clicks_and_ends_after_five_seconds(self):
        server, gui, active = self.start(rc=True, font=True)
        self.window(gui, active, 'foot')   # maximized by the image's rule
        self.window(gui, active, 'home-test-part')
        with gui.virtual_input() as device:
            server.emit('notice', text=NOTICE)
            wait_for(lambda: gui.surfaces('aresos-toast'))
            record = gui.surfaces('aresos-toast')[0]
            self.assertEqual((record['output'], record['layer'], record['keyboard'], record['input']),
                             ('HEADLESS-1', 2, 0, []))
            time.sleep(0.5)
            self.evidence(gui, 'toast.png')
            device.click(960, 1080 - 36 - 42)   # the toast's middle, over the maximized foot
            wait_for(lambda: active() == 'foot')
            wait_for(lambda: gui.surfaces('aresos-toast')[0]['gone'] is not None, duration=8)
            record = gui.surfaces('aresos-toast')[0]
            self.assertGreaterEqual(record['gone'] - record['made'], 4950)
            self.assertLess(record['gone'] - record['made'], 5600)

    def test_toast_over_a_full_screen_window(self):
        """Recorded, not required by the brief: labwc hides the top layer under a true full-screen window, so the
        toast does not show there (a Known limit; section 12 chose the top layer)."""
        from PIL import Image

        server, gui, active = self.start(rc=True, font=True)
        self.window(gui, active, 'home-test-full', fullscreen=True)
        server.emit('notice', text=NOTICE)
        wait_for(lambda: gui.surfaces('aresos-toast'))
        time.sleep(0.5)
        with Image.open(gui.capture()) as image:
            band = image.convert('RGB').crop((0, 900, 1920, 1080))
            data = band.tobytes()
            face = sum(data[i:i + 3] == b'\x2b\x28\x32' for i in range(0, len(data), 3))
        self.evidence(gui, 'toast-over-full-screen.png')
        self.assertLess(face, 100, f'{face} plate pixels: the toast shows over a full-screen window')
        self.assertEqual(gui.surfaces('aresos-toast')[0]['keyboard'], 0)

    def test_search_picture_in_look_a(self):
        server, gui, active = self.start(font=True)
        self.window(gui, active, 'home-test-foot')
        with gui.virtual_input() as device:
            self.open_search(server, gui)
            device.type('test')
            device.press('Down')
            time.sleep(0.5)
            self.evidence(gui, 'search-open.png')
            device.press('Escape')
            self.close_search(server)

    def test_world_rows_require_selection_and_use_the_settings_socket(self):
        state = dict(screens(world='off'), screens=[], style='minecraft', start='closed', start_id=17)
        server, gui, _ = self.start(grants=[*GRANTS, 'settings', 'world_power'], state=state)

        def choices():
            return [packet for packet in server.requests if packet['op'] in ('set_setting', 'wake_world')]

        with gui.virtual_input() as device:
            self.open_search(server, gui)
            device.press('Return')
            wait_for(lambda: dict(op='view_alive') in server.sent())
            self.assertEqual(choices(), [])
            device.press('Down')
            device.press('Return')
            self.close_search(server)
            wait_for(lambda: choices())
            start, = choices()
            self.assertEqual((start['op'], start['name'], start['value'], start['start_id']),
                             ('set_setting', 'home', 'minecraft', 17))
            server.send(dict(id='result-1', event='setting_result', name='home', request_id=start['id'],
                             result='unchanged', text='The home has changed. Open the search again.'))
            wait_for(lambda: gui.surfaces('aresos-toast'))

            server.send(dict(state, start='memory', start_id=18, waits='memory'))
            self.open_search(server, gui, 2)
            # The first painted row of the native search, at the center of the test output.
            device.click(960, 336)
            self.close_search(server, 2)
            wait_for(lambda: len(choices()) == 2)
            wake = choices()[-1]
            self.assertEqual((wake['op'], wake['reason'], wake['start_id']), ('wake_world', 'anyway', 18))
        self.assertEqual(server.opens, [])
