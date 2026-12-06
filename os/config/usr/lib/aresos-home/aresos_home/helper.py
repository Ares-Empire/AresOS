"""The hub's helper connection, catalogue and kept town."""

import asyncio
import json
import os
from pathlib import Path
import re
import string
import sys
import tempfile
import threading

from .pictures import read_regular


PROTOCOL = 'aresos-shell/1.2'
HOME_PROTOCOL = 'aresos-shell/1.3'
RECONNECT_DELAYS = (0.5, 1, 2)
CAPABILITIES = ['views', 'home_state', 'apps_running', 'apps_changed', 'app_state', 'list_apps', 'list_paging',
                'app_details', 'open_app']
MAX_MESSAGE = 64 * 1024
MAX_HOME_APPS = 200
ID = re.compile(r'[a-z0-9_-]{1,64}')
EMPTY_HOME = {'palette': {}, 'apps': []}


def encode_home(home):
    return json.dumps(home, ensure_ascii=False).encode('utf-8')


# Match the helper's publish and catalogue limits. Short names can use four-byte UTF-8 characters.
# The catalogue can retain the name of an invalid registry entry, so allow six bytes for JSON-escaped controls.
MAX_HOME_BYTES = len(encode_home({
    'palette': dict.fromkeys(string.ascii_letters + string.digits, '#000000'),
    'apps': [dict(id='a' * 64, short='\U0001f7e6' * 64, name='\0' * 64,
                  group='a' * 64, place='a' * 32, slot=8, cells='.' * 144)] * MAX_HOME_APPS,
}))
UNAVAILABLE = {'state': 'failed', 'message': 'Opening is back in a moment'}


def valid_id(value):
    return isinstance(value, str) and ID.fullmatch(value) is not None


def page_home(palette, rows, names):
    return {'palette': {
        key: value for key, value in palette.items()
        if re.fullmatch(r'[A-Za-z0-9]', key) and isinstance(value, str) and re.fullmatch(r'#[0-9A-Fa-f]{6}', value)
    }, 'apps': [
        dict({field: row[field] for field in ('id', 'short', 'group', 'place', 'slot', 'cells') if field in row},
             name=names.get(row['id'], row['short'])) for row in rows
    ]}


def cached_home(raw):
    rows = raw['apps']
    if not isinstance(rows, list) or len(rows) > MAX_HOME_APPS:
        raise ValueError('invalid saved town')
    for row in rows:
        if (not valid_id(row['id'])
                or not all(isinstance(row[key], str) for key in ('name', 'short', 'group', 'cells'))
                or len(row['cells']) != 144 or ('place' in row and not isinstance(row['place'], str))
                or ('slot' in row and (type(row['slot']) is not int or not 0 <= row['slot'] <= 8))):
            raise ValueError('invalid saved house')
    return page_home(raw['palette'], rows, {row['id']: row['name'] for row in rows})


def load_home(path):
    try:
        return cached_home(json.loads(read_regular(path, limit=MAX_HOME_BYTES)))
    except (OSError, ValueError, KeyError, TypeError, AttributeError, RecursionError):
        return EMPTY_HOME


def save_home(path, home):
    data = encode_home(cached_home(home))
    if len(data) > MAX_HOME_BYTES:
        raise ValueError('saved town is too large')
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix='.home-', dir=path.parent)
    try:
        with os.fdopen(fd, 'wb') as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        Path(temporary).unlink(missing_ok=True)


def catalogue(rows):
    programs, icons = [], {}
    for row in rows:
        app_id = row['id']
        icon = row.get('icon')
        if isinstance(icon, str) and os.path.isabs(icon):
            icons[app_id] = icon
        programs.append({'id': app_id, 'name': row['name'], 'generic_name': row.get('generic_name'),
                         'keywords': row.get('keywords', []), 'has_icon': app_id in icons})
    return programs, icons


def launch_result(reply):
    if reply['ok'] and reply.get('state') in ('starting', 'focused', 'background', 'closed'):
        return {'state': reply['state']}
    # The helper's current failures use fixed text or these reason codes. Never forward arbitrary diagnostics.
    message = reply.get('message')
    if message not in ('no reviewed launch definition', 'could not start the app', 'not_installed', 'invalid_entry',
                       'duplicate_entry', 'duplicate_window_identity', 'checks_busy', 'not_responding',
                       'too many launches in the last few minutes; try again shortly'):
        message = 'Could not open the app'
    return {'state': 'failed', 'message': message}


class HelperPeer:
    def __init__(self, reader, writer, *, protocol=PROTOCOL, events=None):
        self.reader, self.writer = reader, writer
        self.protocol, self.events = protocol, events or {}
        self.prefix = os.urandom(8).hex()
        self.serial = 0
        self.requests = {}
        self.setting_results = {}
        self.authenticated = False
        self.running = None
        self.refresh = asyncio.Event()
        self.refresh.set()

    def send(self, op, **fields):
        self.serial += 1
        request_id = f'{self.prefix}-{self.serial}'
        message = dict(protocol=self.protocol, id=request_id, op=op, **fields)
        self.writer.write(json.dumps(message).encode() + b'\n')
        return request_id

    async def request(self, op, **fields):
        request_id = self.send(op, **fields)
        future = self.requests[request_id] = asyncio.get_running_loop().create_future()
        try:
            await asyncio.wait_for(self.writer.drain(), 5)
            return await asyncio.wait_for(future, 5)
        finally:
            self.requests.pop(request_id, None)

    async def read(self, running_changed):
        while line := await self.reader.readline():
            if not line.endswith(b'\n') or len(line) > MAX_MESSAGE:
                raise ValueError('invalid helper message')
            message = json.loads(line)
            if message.get('protocol') != self.protocol:
                raise ValueError('incompatible helper')
            event = message.get('event')
            if self.events and event in self.events:
                self.events[event](message)
            elif event == 'apps_running':
                self.running = [app_id for app_id in message['apps'] if valid_id(app_id)]
                running_changed(self, self.running)
            elif event in ('home_changed', 'apps_changed'):
                self.refresh.set()
            elif (future := self.requests.get(message.get('id'))) is not None and not future.done():
                future.set_result(message)
        raise EOFError

    async def pages(self, op):
        rows, seen, fields = [], set(), {}
        cursor = None
        while True:
            page = await self.request(op, **({'cursor': cursor} if cursor else {}))
            if not page['ok']:
                if page.get('error') == 'invalid_cursor':
                    return None
                raise ValueError('helper refused the list')
            page_fields = {key: page[key] for key in ('revision', 'palette') if key in page}
            if cursor is None:
                fields = page_fields
            elif page_fields != fields:
                return None
            for row in page['apps']:
                app_id = row['id']
                if not valid_id(app_id) or app_id in seen or len(rows) >= 256:
                    if app_id in seen:
                        return None
                    raise ValueError('invalid catalogue row')
                seen.add(app_id)
                rows.append(row)
            cursor = page.get('next')
            if cursor is None:
                return fields, rows
            if not isinstance(cursor, str) or not page['apps']:
                raise ValueError('invalid helper cursor')


class _HelperWorker:
    def start(self):
        self.loop = asyncio.new_event_loop()
        self.task = self.loop.create_task(self.run())
        self.thread = threading.Thread(target=self.serve, daemon=True)
        self.thread.start()

    def serve(self):
        asyncio.set_event_loop(self.loop)
        try:
            self.loop.run_until_complete(self.task)
        except asyncio.CancelledError:
            pass
        finally:
            tasks = asyncio.all_tasks(self.loop)
            for task in tasks:
                task.cancel()
            self.loop.run_until_complete(asyncio.gather(*tasks, return_exceptions=True))
            self.loop.close()
            asyncio.set_event_loop(None)

    def stop(self):
        self.loop.call_soon_threadsafe(self.task.cancel)
        self.thread.join(timeout=2)


class HelperView(_HelperWorker):
    """The socket and its timeouts run on one worker. All page state is published on the GTK thread."""

    def __init__(self, socket_path, instance, token, home_path, publish, schedule):
        self.socket_path, self.instance, self.token = socket_path, instance, token
        self.home_path, self.publish, self.schedule = home_path, publish, schedule
        self.focused = False
        self.connected_peer = None
        self.peer = None
        self.kept_home = None

    async def run(self):
        attempt = 0
        while True:
            try:
                reader, writer = await asyncio.wait_for(
                    asyncio.open_unix_connection(self.socket_path, limit=MAX_MESSAGE), 5)
                peer = HelperPeer(reader, writer)
                self.connected_peer = peer
                read = asyncio.create_task(peer.read(self.running_changed))
                sync = asyncio.create_task(self.sync(peer))
                try:
                    done, _ = await asyncio.wait((read, sync), return_when=asyncio.FIRST_COMPLETED)
                    for task in done:
                        await task
                finally:
                    was_online = self.peer is peer
                    self.connected_peer = None
                    self.peer = None
                    if was_online:
                        attempt = 0
                    read.cancel()
                    sync.cancel()
                    writer.close()
                    await asyncio.gather(read, sync, writer.wait_closed(), return_exceptions=True)
            except (OSError, EOFError, ValueError, TypeError, KeyError, AttributeError, RecursionError):
                pass
            if attempt == 0:
                self.schedule(self.publish, None, {'helper': False}, None)
            await asyncio.sleep(RECONNECT_DELAYS[min(attempt, len(RECONNECT_DELAYS) - 1)])
            attempt += 1

    async def sync(self, peer):
        hello = await peer.request('hello', major=1, minor=2, instance=self.instance, role='view', view='laptop-home',
                                   token=self.token, capabilities=CAPABILITIES, requires=CAPABILITIES[:3])
        if not hello['ok'] or hello.get('minor') != 2:
            raise ValueError('helper rejected view')
        peer.authenticated = True
        peer.send('view_focus', focused=self.focused)
        if peer.running is not None:
            self.running_changed(peer, peer.running)
        while True:
            await peer.refresh.wait()
            peer.refresh.clear()
            home = await peer.pages('get_home')
            apps = await peer.pages('list_apps')
            if peer.refresh.is_set() or home is None or apps is None:
                # Revisions and row offsets can move while we page. Discard the whole read and start again.
                peer.refresh.set()
                await asyncio.sleep(0.05)
                continue
            fields, rows = home
            programs, icons = catalogue(apps[1])
            changed = {'programs': programs, 'running': peer.running or [], 'helper': True}
            if fields['revision'] is not None:
                if not isinstance(fields['revision'], str) or not fields['revision'] or len(rows) > MAX_HOME_APPS:
                    raise ValueError('invalid home revision')
                changed['home'] = page_home(fields['palette'], rows, {row['id']: row['name'] for row in programs})
                try:
                    if changed['home'] != self.kept_home:
                        save_home(self.home_path, changed['home'])
                        self.kept_home = changed['home']
                except (OSError, ValueError):
                    print('aresos-laptop-home: could not keep the town', file=sys.stderr)
            self.peer = peer
            self.schedule(self.publish, peer, changed, icons)

    def running_changed(self, peer, apps):
        if peer.authenticated:
            # The page can light the kept town while opening waits for both paged reads.
            self.schedule(self.publish, self.peer, {'running': apps}, None)

    def focus_changed(self, focused):
        self.loop.call_soon_threadsafe(self.report_focus, focused)

    def report_focus(self, focused):
        self.focused = focused
        if (peer := self.connected_peer) is not None and peer.authenticated:
            # A focus snapshot is replayed on reconnect. It does not need an acknowledgement.
            peer.send('view_focus', focused=focused)

    def open(self, peer, app_id, callback):
        async def ask():
            result = UNAVAILABLE
            if peer is not None and peer is self.peer:
                try:
                    result = launch_result(await peer.request('open_app', app_id=app_id))
                except (OSError, ValueError, TypeError, KeyError):
                    pass
            self.schedule(callback, result)

        asyncio.run_coroutine_threadsafe(ask(), self.loop)


def check_screens(message):
    screens = message.get('screens')
    if not isinstance(message.get('world'), str) or not isinstance(screens, list) or len(screens) > 16:
        raise ValueError('invalid screens event')
    for screen in screens:
        if (not isinstance(screen, dict)
                or not isinstance(name := screen.get('name'), str) or not 1 <= len(name) <= 64
                or not isinstance(screen.get('bar'), str)
                or not all(isinstance(screen.get(key), bool) for key in ('home', 'world', 'covered', 'reserve'))):
            raise ValueError('invalid screen entry')


# Package 366: what the native home asks for. It requires views only; each grant read from the reply turns on only
# what needs it.
_HOME_CAPABILITIES = ['views', 'screens', 'search_view', 'view_alive', 'notices', 'list_apps', 'list_paging',
                      'app_details', 'apps_changed', 'home_state', 'open_app', 'app_state', 'activate_app',
                      'settings', 'world_power']
_SURFACES = (None, 'search', 'icons')
_NOTICE_TEXT = 200


def _plain_text(text, limit=_NOTICE_TEXT):
    """One line for the toast, with the wire limit and no controls or lone surrogates."""
    return (isinstance(text, str) and 0 < len(text) <= limit
            and not any(ord(c) < 0x20 or 0x7f <= ord(c) < 0xa0 or 0xd800 <= ord(c) < 0xe000 for c in text))


def _open_result(reply):
    """An open from the native search: activate_app's bring-back ({"state": "activated"}) is a success. launch_result
    stays exactly as the old laptop home reads open_app."""
    if reply.get('ok') is True and reply.get('state') == 'activated':
        return {'state': 'activated'}
    return launch_result(reply)


def _search_programs(rows):
    """The catalogue as the search ranks it: id, name, generic_name and keywords. A row whose name the finder could not
    read ends the connection, as a bad screens event does."""
    programs = []
    for row in rows:
        name, generic, keywords = row.get('name'), row.get('generic_name'), row.get('keywords')
        if not isinstance(name, str):
            raise ValueError('invalid catalogue name')
        programs.append({'id': row['id'], 'name': name, 'generic_name': generic if isinstance(generic, str) else None,
                         'keywords': [word for word in keywords if isinstance(word, str)]
                         if isinstance(keywords, list) else []})
    return programs


def _search_houses(fields, rows, programs):
    """My apps for the search: each house's id, short name and name, the catalogue's or else its short name, as
    page_home names them. No home yet (revision null) is no house."""
    revision = fields.get('revision')
    if revision is None:
        return []
    if not isinstance(revision, str) or not revision or len(rows) > MAX_HOME_APPS:
        raise ValueError('invalid home revision')
    names = {program['id']: program['name'] for program in programs}
    houses = []
    for row in rows:
        if not isinstance(short := row.get('short'), str):
            raise ValueError('invalid house')
        houses.append({'id': row['id'], 'short': short, 'name': names.get(row['id'], short)})
    return houses


class HomeView(_HelperWorker):
    """The native home's view: the screens, the catalogue and home for the search, Super's requests and the
    supervisor's notices, each handed to the GTK thread through schedule(callback, *args).

    The socket runs on the worker thread. focus_changed, alive and open are called on the GTK thread and hop to the
    worker with call_soon_threadsafe, so the order GTK calls them in is their order on the socket. Callbacks:
    publish(screens or None); apps((programs, houses) or None); search_requested(); notice(text);
    world(switched screens or None, wake_granted)."""

    def __init__(self, socket_path, instance, token, publish, schedule, *, apps=None, search_requested=None,
                 notice=None, world=None):
        self.socket_path, self.instance, self.token = socket_path, instance, token
        self.publish, self.schedule = publish, schedule
        self.apps, self.search_requested, self.notice = apps, search_requested, notice
        self.world = world
        self.loop = None
        # The worker's own: the connection once its hello is accepted, what that hello granted, the last focus report
        # (replayed after each accepted hello) and the opens that wait for a reply.
        self.peer = None
        self.granted = frozenset()
        self.focus = (False, None)
        self.opening = set()
        self._catalogue_peer = None  # GTK owns which connection populated the search model.
        self._world_peer = None

    # -- the GTK thread

    def focus_changed(self, focused, surface=None):
        """The view's keyboard focus and the surface that holds or held it: 'search', 'icons' or None. Sent at once
        while connected and again after each accepted hello; no reply is awaited."""
        if type(focused) is not bool or surface not in _SURFACES:
            raise ValueError('invalid view focus')
        self._hop(self._report_focus, focused, surface)

    def alive(self):
        """One keyboard beat (view_alive). HomeView keeps no timer: the search surface calls this once a second while
        it holds the keyboard. Dropped while not connected or without the view_alive grant; no reply is awaited."""
        self._hop(self._beat)

    def open(self, app_id, callback):
        """Open the app or bring its window back, on the world's screen. callback(result) runs on the GTK thread with
        {'state': 'activated' | 'starting' | 'focused' | 'background' | 'closed'} or {'state': 'failed', 'message':
        ...}; while not connected the message is "Opening is back in a moment" (UNAVAILABLE)."""
        if not self._hop(self._open, app_id, callback):
            self.schedule(callback, dict(UNAVAILABLE))

    def change_world(self, action):
        if not self._hop(self._change_world, self._world_peer, action) and self.notice is not None:
            self.notice('The settings service could not be reached.')

    def _publish_screens(self, peer, message, granted):
        self.schedule(self.publish, message)
        if self.world is not None:
            self.schedule(self._world_on_gtk, peer, message, granted)

    def _world_on_gtk(self, peer, message, granted):
        enabled = message is not None and 'settings' in granted
        self._world_peer = peer if enabled else None
        self.world(message if enabled else None, enabled and 'world_power' in granted)

    def _catalogue_on_gtk(self, peer, pair):
        self.apps(pair)
        self._catalogue_peer = peer

    def _ping_on_gtk(self, peer, ping):
        # GLib removes this idle callback after one turn. Returning _hop's True would keep it dispatching ahead of redraws.
        if self._catalogue_peer is peer:
            self._hop(self._answer_ping, peer, ping)

    # -- the worker thread

    def _hop(self, callback, *args):
        try:
            self.loop.call_soon_threadsafe(callback, *args)
        except (AttributeError, RuntimeError):
            # Not started yet, or stopped: the loop is gone.
            return False
        return True

    def _report_focus(self, focused, surface):
        self.focus = (focused, surface)
        if self.peer is not None:
            self._send_focus(self.peer)

    def _send_focus(self, peer):
        focused, surface = self.focus
        fields = {'focused': focused}
        # The helper takes "search" only from the search_view holder; without that grant the report is the plain one.
        if surface == 'icons' or (surface == 'search' and 'search_view' in self.granted):
            fields['surface'] = surface
        peer.send('view_focus', **fields)

    def _beat(self):
        if self.peer is not None and 'view_alive' in self.granted:
            self.peer.send('view_alive')

    def _answer_ping(self, peer, ping):
        if self.peer is peer:
            peer.send('view_alive', ping=ping)

    def _open(self, app_id, callback):
        peer, granted = self.peer, self.granted
        op = 'activate_app' if 'activate_app' in granted else 'open_app' if 'open_app' in granted else None
        if peer is None or op is None:
            self.schedule(callback, dict(UNAVAILABLE))
            return
        # The hint is the search_view holder's only: the helper refuses it from any other view.
        fields = {'screen': 'world'} if 'search_view' in granted else {}
        # Written here, not in a task's first step, so a later focus report cannot pass it on the socket.
        request_id = peer.send(op, app_id=app_id, **fields)
        future = peer.requests[request_id] = self.loop.create_future()
        task = self.loop.create_task(self._opened(peer, request_id, future, callback))
        self.opening.add(task)
        task.add_done_callback(self.opening.discard)

    def _change_world(self, peer, action):
        op, grant = ('wake_world', 'world_power') if action.anyway else ('set_setting', 'settings')
        if peer is None or self.peer is not peer or grant not in self.granted:
            if self.notice is not None:
                self.schedule(self.notice, 'The home has changed. Open the search again.')
            return
        fields = {'reason': 'anyway'} if action.anyway else {'name': 'home', 'value': action.value}
        if action.start_id is not None:
            fields['start_id'] = action.start_id
        try:
            request_id = peer.send(op, **fields)
        except (OSError, RuntimeError):
            if self.notice is not None:
                self.schedule(self.notice, 'The settings service could not be reached.')
            return
        reply = peer.requests[request_id] = self.loop.create_future()
        result = peer.setting_results[request_id] = self.loop.create_future()
        task = self.loop.create_task(self._changed_world(peer, request_id, reply, result))
        self.opening.add(task)
        task.add_done_callback(self.opening.discard)

    async def _changed_world(self, peer, request_id, reply, result):
        line = 'The settings change could not be confirmed.'
        try:
            await asyncio.wait_for(peer.writer.drain(), 5)
            received = await asyncio.wait_for(reply, 5)
            if received.get('ok') is True and received.get('state') == 'accepted':
                line = await asyncio.wait_for(result, 90)
            elif _plain_text(received.get('message')):
                line = received['message']
        except (OSError, EOFError, ValueError):
            pass
        finally:
            peer.requests.pop(request_id, None)
            peer.setting_results.pop(request_id, None)
        if self.peer is peer and self.notice is not None:
            self.schedule(self.notice, line)

    async def _opened(self, peer, request_id, future, callback):
        result = dict(UNAVAILABLE)
        try:
            await asyncio.wait_for(peer.writer.drain(), 5)
            result = _open_result(await asyncio.wait_for(future, 5))
        except (OSError, EOFError, ValueError, TypeError, KeyError, AttributeError):
            pass
        finally:
            peer.requests.pop(request_id, None)
        self.schedule(callback, result)

    async def run(self):
        attempt = 0
        while True:
            self.connected = False
            try:
                reader, writer = await asyncio.wait_for(
                    asyncio.open_unix_connection(self.socket_path, limit=MAX_MESSAGE), 5)
                await self._connection(reader, writer)
            except (OSError, EOFError, ValueError, TypeError, KeyError, AttributeError, RecursionError):
                pass
            if self.connected:
                attempt = 0
            self._publish_screens(None, None, frozenset())
            if self.apps is not None:
                self.schedule(self._catalogue_on_gtk, None, None)
            await asyncio.sleep(RECONNECT_DELAYS[min(attempt, len(RECONNECT_DELAYS) - 1)])
            attempt += 1

    async def _connection(self, reader, writer):
        granted = None
        kept = None
        early = []

        def deliver(capability, callback, *args):
            # The reader can take events before the hello's waiter resumes (B365 B): they wait for the reply's check,
            # on this connection only.
            if granted is None:
                early.append((capability, callback, args))
            elif capability in granted and callback is not None:
                self.schedule(callback, *args)

        def screens(message):
            nonlocal kept
            check_screens(message)
            # Before the check only the newest is kept (B365 B).
            if granted is None:
                kept = message
            elif 'screens' in granted:
                self._publish_screens(peer, message, granted)

        def notice(message):
            # Best effort, as the supervisor sends it: a notice the toast could not show is dropped, and never ends
            # the connection.
            if _plain_text(text := message.get('text')):
                deliver('notices', self.notice, text)

        def ping_home(message):
            ping = message.get('ping')
            if type(ping) is int and 1 <= ping < (1 << 53):
                deliver('search_view', self._ping_on_gtk, peer, ping)

        def setting_result(message):
            request_id, text = message.get('request_id'), message.get('text')
            if (isinstance(request_id, str) and message.get('name') == 'home'
                    and message.get('result') in ('saved', 'pending', 'unchanged', None) and _plain_text(text, 400)
                    and (future := peer.setting_results.get(request_id)) is not None and not future.done()):
                future.set_result(text)

        peer = HelperPeer(reader, writer, protocol=HOME_PROTOCOL, events={
            'screens': screens, 'notice': notice, 'view_ping': ping_home,
            'setting_result': setting_result,
            'search_requested': lambda _message: deliver('search_view', self.search_requested)})
        read = asyncio.create_task(peer.read(lambda *_: None))
        hello = asyncio.create_task(peer.request(
            'hello', major=1, minor=3, instance=self.instance, role='view', view='home',
            token=self.token, capabilities=_HOME_CAPABILITIES, requires=['views']))
        tasks = [read, hello]
        try:
            done, _ = await asyncio.wait((read, hello), return_when=asyncio.FIRST_COMPLETED)
            if hello not in done:
                await read
            reply = hello.result()
            if reply.get('ok') is not True or reply.get('minor') != 3:
                raise ValueError('helper rejected home view')
            capabilities = reply.get('capabilities')
            granted = frozenset(name for name in capabilities if isinstance(name, str)) if isinstance(
                capabilities, list) else frozenset()
            self.connected = True
            peer.authenticated = True
            self.peer, self.granted = peer, granted
            # A new helper judges a search that is still open, and does not take the next Super for "open".
            self._send_focus(peer)
            if 'screens' not in granted or kept is not None:
                self._publish_screens(peer, kept if 'screens' in granted else None, granted)
            kept = None
            for capability, callback, args in early:
                deliver(capability, callback, *args)
            early.clear()
            if 'list_apps' in granted and self.apps is not None:
                tasks.append(asyncio.create_task(self._read_apps(peer, granted)))
            done, _ = await asyncio.wait((read, *tasks[2:]), return_when=asyncio.FIRST_COMPLETED)
            for task in done:
                await task
        finally:
            if self.peer is peer:
                self.peer, self.granted = None, frozenset()
            for request_id, future in list(peer.setting_results.items()):
                future.cancel()
                if request_id in peer.requests:
                    peer.requests[request_id].cancel()
            for task in tasks:
                task.cancel()
            writer.close()
            await asyncio.gather(*tasks, writer.wait_closed(), return_exceptions=True)

    async def _read_apps(self, peer, granted):
        """The catalogue and the home, again on apps_changed and home_changed, with HelperView's rules for pages that
        move: a read during which either changed, or whose cursor the helper no longer knows, starts again."""
        while True:
            await peer.refresh.wait()
            peer.refresh.clear()
            home = await peer.pages('get_home') if 'home_state' in granted else ({'revision': None}, [])
            apps = await peer.pages('list_apps')
            if peer.refresh.is_set() or home is None or apps is None:
                peer.refresh.set()
                await asyncio.sleep(0.05)
                continue
            programs = _search_programs(apps[1])
            self.schedule(self._catalogue_on_gtk, peer, (programs, _search_houses(*home, programs)))
