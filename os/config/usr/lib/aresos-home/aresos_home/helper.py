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


class HomeView(_HelperWorker):
    """Read the helper's screen state and publish it on the GTK thread."""

    def __init__(self, socket_path, instance, token, publish, schedule):
        self.socket_path, self.instance, self.token = socket_path, instance, token
        self.publish, self.schedule = publish, schedule

    async def run(self):
        attempt = 0
        while True:
            self.connected = False
            try:
                reader, writer = await asyncio.wait_for(
                    asyncio.open_unix_connection(self.socket_path, limit=MAX_MESSAGE), 5)
                await self.read_screens(reader, writer)
            except (OSError, EOFError, ValueError, TypeError, KeyError, AttributeError, RecursionError):
                pass
            if self.connected:
                attempt = 0
            self.schedule(self.publish, None)
            await asyncio.sleep(RECONNECT_DELAYS[min(attempt, len(RECONNECT_DELAYS) - 1)])
            attempt += 1

    async def read_screens(self, reader, writer):
        granted = None
        kept = None

        def screens(message):
            nonlocal kept
            check_screens(message)
            # The reader can consume the first event before the hello's waiter resumes.
            if granted is None:
                kept = message
            elif granted:
                self.schedule(self.publish, message)

        peer = HelperPeer(reader, writer, protocol=HOME_PROTOCOL, events={'screens': screens})
        read = asyncio.create_task(peer.read(lambda *_: None))
        hello = asyncio.create_task(peer.request(
            'hello', major=1, minor=3, instance=self.instance, role='view', view='home',
            token=self.token, capabilities=['views', 'screens'], requires=['views']))
        try:
            done, _ = await asyncio.wait((read, hello), return_when=asyncio.FIRST_COMPLETED)
            if hello not in done:
                await read
            reply = hello.result()
            if reply.get('ok') is not True or reply.get('minor') != 3:
                raise ValueError('helper rejected home view')
            capabilities = reply.get('capabilities')
            granted = isinstance(capabilities, list) and 'screens' in capabilities
            self.connected = True
            if not granted or kept is not None:
                self.schedule(self.publish, kept if granted else None)
            kept = None
            await read
        finally:
            read.cancel()
            hello.cancel()
            writer.close()
            await asyncio.gather(read, hello, writer.wait_closed(), return_exceptions=True)
