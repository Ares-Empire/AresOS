"""The AresOS desktop supervisor and its Java wrapper (package 23; OS-BASE.md section 5, B1, B2, B5)."""
import collections
import contextlib
import gzip
import hashlib
import importlib.machinery
import itertools
import json
import math
import os
import pathlib
import re
import shutil
import signal
import struct
import socket
import stat
import subprocess
import sys
import tempfile
import textwrap
import threading
import time
import types
import unittest
from unittest import mock

ROOT = pathlib.Path(__file__).resolve().parents[2]
CONFIG = ROOT / 'os/config'
LOCK = json.loads((ROOT / 'os/minecraft/desktop.lock.json').read_text())


def load(name, path):
    loader = importlib.machinery.SourceFileLoader(name, str(path))
    module = types.ModuleType(loader.name)
    sys.modules[loader.name] = module
    loader.exec_module(module)
    return module


desktop = load('aresos_desktop', CONFIG / 'usr/libexec/aresos-desktop')
wrapper = load('aresos_desktop_java', CONFIG / 'usr/libexec/aresos-desktop-java')
desktop.LOG.disabled = True
LINUX = sys.platform.startswith('linux')
TERM, KILL = int(signal.SIGTERM), 9


def end(status=None, reason=None, sent=()):
    """How Java ended, as the wrapper reports it (desktop.End)."""
    return desktop.End(status, reason, tuple(sent))


def settings_program(folder, switch):
    """Run the real settings reader with a marker inside the test's own folder."""
    source = CONFIG / 'usr/libexec/aresos-settings'
    program = folder / source.name
    program.write_text(source.read_text() + f'\nWORLD_SWITCH = {str(switch)!r}\n')
    return program


def fake_share(folder, lock=LOCK):
    """A stand-in for /usr/share/aresos/minecraft whose jars and metadata are random bytes, with a lock pinning them."""
    share = pathlib.Path(folder)
    lock = json.loads(json.dumps(lock))
    for name in ('libraries', 'mods', 'patches'):
        (share / name).mkdir(parents=True)
    for library in lock['fabric_loader']['libraries']:
        data = os.urandom(64)
        (share / 'libraries' / desktop.library_file(library)).write_bytes(data)
        library['sha256'] = hashlib.sha256(data).hexdigest()
    for mod in lock['mods']:
        data = os.urandom(64)
        (share / 'mods' / mod['file']).write_bytes(data)
        mod['sha256'] = hashlib.sha256(data).hexdigest()
    for component in lock['components']:
        data = json.dumps({'uid': component['uid'], 'version': component['version'], 'n': os.urandom(4).hex()})
        (share / 'patches' / component['file']).write_text(data)
        component['sha256'] = hashlib.sha256(data.encode()).hexdigest()
    (share / 'patches' / (desktop.LOADER_UID + '.json')).write_text(json.dumps(desktop.loader_patch(lock)))
    (share / desktop.LOCK_NAME).write_text(json.dumps(lock))
    return str(share), lock


# Minimal NBT writer for real-format saved data (tag, value) pairs, as Minecraft writes them.
BYTE, SHORT, INT, LONG, FLOAT, DOUBLE, STRING, LIST, COMPOUND = 1, 2, 3, 4, 5, 6, 8, 9, 10


def nbt_payload(tag, value):
    if tag in (BYTE, SHORT, INT, LONG, FLOAT, DOUBLE):
        return struct.pack({BYTE: '>b', SHORT: '>h', INT: '>i', LONG: '>q', FLOAT: '>f', DOUBLE: '>d'}[tag], value)
    if tag == STRING:
        data = value.encode()
        return struct.pack('>H', len(data)) + data
    if tag == LIST:
        element, items = value
        return struct.pack('>bi', element, len(items)) + b''.join(nbt_payload(element, item) for item in items)
    if tag == COMPOUND:
        out = b''
        for name, (child, item) in value.items():
            out += struct.pack('>b', child) + nbt_payload(STRING, name) + nbt_payload(child, item)
        return out + b'\0'
    raise ValueError(tag)


def nbt_file(root):
    return gzip.compress(struct.pack('>b', COMPOUND) + nbt_payload(STRING, '') + nbt_payload(COMPOUND, root))


def saved(data):
    return {'data': (COMPOUND, data), 'DataVersion': (INT, 4903)}


MARKER = saved({'enabled': (BYTE, 1)})
HOME = saved({'seed': (LONG, 49), 'x': (INT, -64), 'y': (INT, 56), 'z': (INT, 32), 'yaw': (FLOAT, 0.0)})
LEVEL = {'Data': (COMPOUND, {'LevelName': (STRING, 'AresOS'), 'version': (INT, 19133)})}


def make_world(paths, lock, provisioned='complete\n', marker=MARKER, home=HOME, level=LEVEL, manifest=True):
    world = pathlib.Path(paths.worlds) / lock['world']
    (world / 'data/aresos').mkdir(parents=True)
    if level is not None:
        (world / 'level.dat').write_bytes(nbt_file(level))
    if marker is not None:
        (world / 'data/aresos/desktop.dat').write_bytes(nbt_file(marker))
    if home is not None:
        (world / 'data/aresos/nether_home.dat').write_bytes(nbt_file(home))
    if manifest:
        (world / 'aresos-home.properties').write_text('version=1\nseed=49\n')
    if provisioned is not None:
        (world / 'aresos-home.provisioned').write_text(provisioned)
    return world


def systemctl_stand_in(folder):
    """A stand-in for systemctl for the loops that use the real Runner: the shutdown guard is active and the system
    is running. No test asks the laptop's own systemd about the guard (package 25, the machine rules)."""
    path = pathlib.Path(folder) / 'systemctl'
    path.write_text('#!/bin/sh\ncase "$1" in is-active) echo active ;; is-system-running) echo running ;; esac\n')
    path.chmod(0o755)
    return str(path)


class FakeHomeChild:
    def __init__(self, pid):
        self.pid = pid
        self.code = None
        self.killed = False

    def poll(self):
        return self.code

    def kill(self):
        self.killed = True


class FakeRunner:
    real = False

    def __init__(self):
        # The shutdown guard (package 25, 3.1): (active, systemd's word).
        self.guard = (True, 'active')
        self.helpers = []
        self.helper_packets = []
        self.on_status = None
        self.home_pings = []
        self.ping_reply = True  # None models a helper that never answers
        self.ack_helper = True
        self.helper_error = None
        self.helper_kills = []
        self.helper_alive = False
        self.prisms = []
        self.prisms_ended = []
        self.views = []
        self.closed_views = 0
        self.processes = {}
        self.watched = []
        self.lock_held = False
        self.stops = 0
        self.scope = None
        self.scopes_asked = []
        self.pressure = None
        # The startup cover (package 23b): each start's --again flag, the kill time of each stop, kill_covers calls.
        self.covers = []
        self.cover_up = False
        self.cover_stops = []
        self.cover_kills = []
        self.cover_error = None
        self.events = []  # the order of covers, Prism starts and message windows
        self.home_steps = []
        self.home_group = None
        self.home_members = []
        self.home_matches = set()
        self.home_token = None
        self.home_gone = False
        self.home_watched = set()
        self.home_closed = []
        self.home_signals = []
        # The notice packets the supervisor sent the helper (package 366).
        self.notices = []

    def start_home_step(self, step, command, env):
        child = FakeHomeChild(100 + len(self.home_steps))
        self.home_steps.append((step, command, env, child))
        return child

    def home_query_group(self, child):
        return self.home_group

    def offer_running_home(self, pid, token):
        self.home_group = '/fixture/aresos.slice/aresos-home.scope'
        self.home_members = [pid]
        self.home_matches = {pid}
        self.home_token = token.encode()

    def home_pids(self, group):
        return self.home_members

    def open_home_pidfd(self, pid):
        return pid

    def home_process_matches(self, pid, group=None):
        return pid in self.home_matches

    def home_ticks(self, pid):
        if pid not in self.processes:
            raise FileNotFoundError
        return self.processes[pid][1]

    def home_initial_token(self, pid):
        return self.home_token

    def home_pidfd_alive(self, fd):
        return not self.home_gone

    def close_home_pidfd(self, fd):
        self.home_closed.append(fd)

    def watch_home(self, fd):
        self.home_watched.add(fd)

    def unwatch_home(self, fd):
        self.home_watched.remove(fd)
        self.close_home_pidfd(fd)

    def signal_home(self, fd, signum):
        self.home_signals.append((fd, signum))

    def watch_labwc(self, pid, runtime):
        return 'watched'

    def start_lid_block(self, limit):
        pass

    def stop_lid_block(self, kill_at):
        return False

    def guard_active(self):
        return self.guard

    def system_stopping(self, timeout=desktop.SYSTEM_STATE_WAIT):
        return None  # no clear answer

    def helper_running(self):
        return self.helper_alive

    def signal_helper_search(self):
        return self.helper_running()

    def start_helper(self, instance, env):
        if self.helper_error is not None:
            raise self.helper_error
        self.helpers.append((instance, env))
        self.helper_packets.append([])
        self.helper_alive = True

    def send_helper(self, packet):
        state = json.loads(packet)
        if state.get('op') == 'view_ping':
            self.home_pings.append(state['ping'])
            if self.ping_reply is not None:
                self.on_status(dict(event='view_alive', ping=state['ping'], alive=self.ping_reply))
            return True
        if state.get('op') == 'notice':
            self.notices.append(state)
            return True
        self.helper_packets[-1].append(state)
        if state['op'] == 'state' and self.ack_helper and self.on_status is not None:
            self.on_status(dict(event='ack', seq=state['seq']))
        return True

    def drain_helper(self):
        pass

    def end_helper(self, kill_at):
        self.stops += 1
        self.helper_alive = False

    def kill_helper(self, now):
        self.helper_kills.append(now)

    def start_prism(self, command, env):
        self.prisms.append((command, env))
        self.events.append('prism')
        return object()

    def end_prism(self, process):
        self.prisms_ended.append(process)

    def start_cover(self, again):
        if self.cover_error is not None:
            raise self.cover_error
        self.covers.append(again)
        self.cover_up = True
        self.events.append('cover --again' if again else 'cover')

    def stop_cover(self, kill_at):
        running, self.cover_up = self.cover_up, False
        if running:
            self.cover_stops.append(kill_at)
            self.events.append('stop cover')
        return running

    def kill_covers(self, now):
        self.cover_kills.append(now)
        return None

    def identify(self, pid):
        if pid not in self.processes:
            return None
        parent, ticks, *cgroup = self.processes[pid]
        return parent, ticks, cgroup[0] if cgroup else ''

    def alive(self, pid, ticks):
        return pid in self.processes and self.processes[pid][1] == ticks

    def watch_jvm(self, pid, ticks):
        self.watched.append(pid)
        return True

    def jvm_lock_state(self):
        return 'held' if self.lock_held else 'free'

    def scope_result(self, unit):
        self.scopes_asked.append(unit)
        return self.scope

    def memory_pressure(self):
        return self.pressure

    def show_view(self, text):
        self.views.append(text)
        self.events.append('view')

    def close_view(self, wait=False):
        self.closed_views += 1


class Base(unittest.TestCase):
    def setUp(self):
        if not LINUX:
            self.skipTest('the managed instance is made of symlinks; run on Linux (CI, WSL)')
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = pathlib.Path(folder.name)
        self.settings_program = settings_program(self.root, self.root / 'world-switch')
        self.enterContext(mock.patch.object(desktop, 'SETTINGS', self.settings_program))
        self.enterContext(mock.patch.object(desktop, 'WORLD_SWITCH', self.root / 'world-switch'))
        share, self.lock = fake_share(self.root / 'share')
        self.paths = desktop.Paths(str(self.root / 'home'), str(self.root / 'run'), share)
        os.makedirs(self.paths.home)
        os.makedirs(self.paths.runtime)
        self.now = [1000.0]
        self.wall = [1_800_000_000.0]
        self.runner = FakeRunner()
        self.next_pid = 4000

    def advance(self, seconds):
        self.now[0] += seconds
        self.wall[0] += seconds

    def supervisor(self, nvidia=False, environ=None):
        if environ is None:
            environ = {'HOME': self.paths.home, 'XDG_RUNTIME_DIR': self.paths.runtime,
                       'WAYLAND_DISPLAY': 'test-wayland', 'PATH': 'bin:/usr/bin',
                       'ARESOS_LAUNCH_NONCE': desktop.new_token()}
        sup = desktop.Supervisor(self.paths, self.lock, self.runner, clock=lambda: self.now[0],
                                 wall=lambda: self.wall[0], nvidia=nvidia, environ=environ)
        self.runner.on_status = sup.on_helper_status
        return sup

    def adopt_running_home(self, sup):
        # These game and cover tests expect the session's already-running home to have no pending deadline.
        self.runner.offer_running_home(300, sup.view_token)
        sup.on_home_child(sup.home_child, 0)

    def jvm_request(self, **changes):
        instance = self.paths.instance('AresDesktop')
        request = {'instance': 'AresDesktop', 'java': self.lock['java']['path'], 'instance_dir': instance,
                   'cwd': os.path.join(instance, 'minecraft')}
        request.update(changes)
        return request

    def run_game(self, sup, wrapper_pid=None):
        """The wrapper asks, the JVM starts: returns (pid, the environment the game got)."""
        wrapper_pid = wrapper_pid or self.next_pid
        pid = wrapper_pid + 1
        self.next_pid += 10
        ok, reply = sup.on_jvm_start(self.jvm_request())
        self.assertTrue(ok, reply)
        self.assertEqual(reply['scope'][-3:], ['--property=MemoryHigh=2560M', '--property=TimeoutStopSec=15s', '--'])
        self.assertEqual(reply['unit'], f'aresos-game-{reply["launch"]}.scope')
        self.runner.processes[pid] = (wrapper_pid, pid * 7,
                                      f'0::/user.slice/user@1001.service/aresos.slice/{reply["unit"]}\n')
        self.assertEqual(sup.on_jvm_started(wrapper_pid, pid, reply['launch']), (True, ''))
        return pid, reply['env']

    def end_game(self, sup, pid, status):
        sup.on_jvm_report(pid, status)
        self.runner.processes.pop(pid, None)
        sup.on_jvm_gone()
        sup.tick()

    def ready(self, sup, world='AresHub'):
        sup.on_helper_status({'event': 'world_ready', 'world': world})

    def heartbeat(self, sup, ready=True, world='AresHub'):
        sup.on_helper_status({'event': 'heartbeat', 'ready': ready, 'world': world if ready else None})

    def stored(self):
        return json.loads(pathlib.Path(self.paths.state_file).read_text())

    def write_record(self, **record):
        """The wrapper's exit record, where the supervisor keeps it (its state folder)."""
        os.makedirs(os.path.dirname(self.paths.exit_file), exist_ok=True)
        pathlib.Path(self.paths.exit_file).write_text(json.dumps(record))


# ---------------------------------------------------------------- pinned inputs


class PinnedInputsTest(unittest.TestCase):
    def test_shipped_loader_patch_is_generated_from_the_lock(self):
        shipped = json.loads((CONFIG / 'usr/share/aresos/minecraft/patches/net.fabricmc.fabric-loader.json')
                             .read_text())
        self.assertEqual(shipped, desktop.loader_patch(LOCK))
        self.assertTrue(all(library['MMC-hint'] == 'local' for library in shipped['libraries']))
        self.assertEqual(shipped['requires'], [{'uid': 'net.minecraft', 'equals': '26.2'}])

    def test_every_input_is_pinned_by_sha256_and_comes_from_its_upstream(self):
        self.assertEqual(LOCK['minecraft'], '26.2')
        self.assertEqual(LOCK['java']['major'], 25)
        self.assertEqual(LOCK['fabric_loader']['version'], '0.19.5')
        entries = [LOCK['prism'], *LOCK['fabric_loader']['libraries'], *LOCK['mods']]
        for entry in entries:
            self.assertRegex(entry['sha256'], r'\A[0-9a-f]{64}\Z', entry)
        for library in LOCK['fabric_loader']['libraries']:
            self.assertTrue(library['url'].startswith('https://maven.fabricmc.net/'), library)
            desktop.library_file(library)
        self.assertTrue(LOCK['prism']['url'].startswith(
            'https://github.com/PrismLauncher/PrismLauncher/releases/download/11.1.1/'))
        # Package 52: Prism's metadata comes from one commit of its meta repository, never from
        # meta.prismlauncher.org, which Prism regenerates weekly (the 2026-11-17 update broke every build).
        for component in LOCK['components']:
            self.assertRegex(component['sha256'], r'\A[0-9a-f]{64}\Z', component)
            self.assertRegex(component['url'], r'\Ahttps://raw\.githubusercontent\.com/PrismLauncher/meta-launcher/'
                             r'[0-9a-f]{40}/' + re.escape(f"{component['uid']}/{component['version']}.json") + r'\Z')
        mods ={mod['file']: mod for mod in LOCK['mods']}
        self.assertEqual(set(mods), {'fabric-api.jar', 'aresos.jar'})
        self.assertEqual(mods['fabric-api.jar']['version'], '0.161.0+26.2')
        # The mod jar is built from this repository, never downloaded; its builder is pinned by digest.
        self.assertNotIn('url', mods['aresos.jar'])
        self.assertRegex(mods['aresos.jar']['builder'], r'@sha256:[0-9a-f]{64}\Z')
        # No Sodium or Iris yet (brief 23).
        self.assertFalse([m for m in mods if 'sodium' in m.lower() or 'iris' in m.lower()])

    def test_mod_version_matches_gradle(self):
        gradle = (ROOT / 'mod/gradle.properties').read_text()
        mod = next(m for m in LOCK['mods'] if m['file'] == 'aresos.jar')
        self.assertIn(f'version={mod["version"]}\n', gradle)
        self.assertIn(f'loader_version={LOCK["fabric_loader"]["version"]}\n', gradle)
        self.assertIn(f'minecraft_version={LOCK["minecraft"]}\n', gradle)
        self.assertIn('fabric_api_version=0.161.0+26.2\n', gradle)

    def test_mod_jar_is_reproducible(self):
        gradle = (ROOT / 'mod/build.gradle').read_text()
        self.assertIn('preserveFileTimestamps = false', gradle)
        self.assertIn('reproducibleFileOrder = true', gradle)

    def test_library_file_names_follow_prism(self):
        self.assertEqual(desktop.library_file({'name': 'net.fabricmc:sponge-mixin:0.17.4+mixin.0.8.7',
                                               'url': 'https://x/sponge-mixin-0.17.4+mixin.0.8.7.jar'}),
                         'sponge-mixin-0.17.4+mixin.0.8.7.jar')
        with self.assertRaises(ValueError):
            desktop.library_file({'name': 'a:b:1', 'url': 'https://x/c-1.jar'})


class VerifyInputsTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.share, self.lock = fake_share(folder.name)

    def test_matching_inputs_pass(self):
        self.assertEqual(desktop.verify_inputs(self.lock, self.share, java_check=False), [])

    def test_a_changed_jar_is_a_pin_mismatch(self):
        (pathlib.Path(self.share) / 'mods/aresos.jar').write_bytes(b'other')
        problems = desktop.verify_inputs(self.lock, self.share, java_check=False)
        self.assertEqual(len(problems), 1)
        self.assertIn('aresos.jar does not match its pinned SHA-256', problems[0])

    def test_missing_extra_symlinked_and_patched_inputs_are_reported(self):
        share = pathlib.Path(self.share)
        (share / 'libraries/asm-9.10.1.jar').unlink()
        (share / 'mods/sodium.jar').write_bytes(b'x')
        target = share / 'mods/fabric-api.jar'
        moved = share / 'elsewhere.jar'
        target.rename(moved)
        target.symlink_to(moved) if LINUX else moved.rename(target)
        patch = json.loads((share / 'patches/net.fabricmc.fabric-loader.json').read_text())
        patch['libraries'].append({'name': 'evil:agent:1', 'MMC-hint': 'local'})
        (share / 'patches/net.fabricmc.fabric-loader.json').write_text(json.dumps(patch))
        text = '\n'.join(desktop.verify_inputs(self.lock, self.share, java_check=False))
        self.assertIn('asm-9.10.1.jar', text)
        self.assertIn('unpinned files: sodium.jar', text)
        self.assertIn('differs from the pinned Fabric Loader', text)
        if LINUX:
            self.assertIn('fabric-api.jar is not a regular file', text)

    def test_the_pinned_component_metas_are_inputs_too(self):
        # Review 1, finding 8: the Minecraft and LWJGL metas Prism reads ship with the image and must match the pin.
        patches = pathlib.Path(self.share) / 'patches'
        meta = json.loads((patches / 'org.lwjgl3.json').read_text())
        meta['version'] = '3.4.3'
        (patches / 'org.lwjgl3.json').write_text(json.dumps(meta))
        (patches / 'org.lwjgl.json').write_text('{}')
        text = '\n'.join(desktop.verify_inputs(self.lock, self.share, java_check=False))
        self.assertIn('org.lwjgl3.json does not match its pinned SHA-256', text)
        self.assertIn('unpinned files: org.lwjgl.json', text)
        self.assertEqual(sorted(os.path.basename(path) for path, _ in desktop.pinned_files(self.lock, self.share)
                                if os.path.dirname(path) == str(patches)),
                         ['net.minecraft.json', 'org.lwjgl3.json'])

    def test_java_and_prism_must_exist(self):
        problems = desktop.verify_inputs(self.lock, self.share, java_check=True)
        if not os.access(self.lock['java']['path'], os.X_OK):
            self.assertIn(f'Java 25 is missing: {self.lock["java"]["path"]}', problems)


# ---------------------------------------------------------------- provisioning


class ProvisionTest(Base):
    def snapshot(self):
        result = {}
        for path in sorted(pathlib.Path(self.paths.home).rglob('*')):
            if path.is_symlink():
                result[str(path)] = ('link', os.readlink(path))
            elif path.is_file():
                result[str(path)] = ('file', path.read_bytes(), path.stat().st_mtime_ns)
            else:
                result[str(path)] = ('dir',)
        return result

    def test_first_start_creates_the_managed_instance_from_image_inputs(self):
        created = desktop.provision(self.paths, self.lock)
        instance = pathlib.Path(self.paths.instance('AresDesktop'))
        self.assertEqual(created, [self.paths.worlds, str(instance), self.paths.prism_config])
        self.assertEqual(sorted(p.name for p in instance.iterdir()),
                         ['.aresos-managed.json', 'instance.cfg', 'libraries', 'minecraft', 'mmc-pack.json', 'patches'])
        links = {'patches': os.path.join(self.paths.share, 'patches'),
                 'libraries': os.path.join(self.paths.share, 'libraries'),
                 'minecraft/mods': os.path.join(self.paths.share, 'mods'),
                 'minecraft/saves': self.paths.worlds}
        for link, target in links.items():
            self.assertTrue(os.path.islink(instance / link), link)
            self.assertEqual(os.readlink(instance / link), target)
        settings = desktop.parse_ini((instance / 'instance.cfg').read_text())
        self.assertEqual(settings['WrapperCommand'], '/usr/libexec/aresos-desktop-java')
        self.assertEqual(settings['JavaPath'], self.lock['java']['path'])
        self.assertEqual((settings['OverrideMemory'], settings['MinMemAlloc'], settings['MaxMemAlloc']),
                         ('true', '256', '1024'))
        self.assertEqual((settings['OverrideJavaArgs'], settings['JvmArgs']),
                         ('true', '-XX:MaxHeapFreeRatio=30 -XX:MinHeapFreeRatio=10'))
        self.assertEqual((settings['ShowConsoleOnError'], settings['UseDiscreteGpu']), ('false', 'false'))
        self.assertEqual(settings['AutomaticJava'], 'false')
        pack = json.loads((instance / 'mmc-pack.json').read_text())
        self.assertEqual([(c['uid'], c['version']) for c in pack['components']],
                         [('net.minecraft', '26.2'), ('org.lwjgl3', '3.4.1'), ('net.fabricmc.fabric-loader', '0.19.5')])
        options = (instance / 'minecraft/options.txt').read_text().splitlines()
        self.assertIn('renderDistance:8', options)
        self.assertIn('simulationDistance:5', options)
        self.assertIn('fullscreen:false', options)
        prism = desktop.parse_ini(pathlib.Path(self.paths.prism_config).read_text())
        self.assertEqual((prism['AutomaticJavaDownload'], prism['AutomaticJavaSwitch'], prism['IgnoreJavaWizard']),
                         ('false', 'false', 'true'))
        self.assertEqual(desktop.check_instance(self.paths, self.lock), [])
        self.assertFalse([p for p in pathlib.Path(self.paths.instances).iterdir() if p.name.startswith('.')])

    def test_the_jvm_arguments_are_a_plain_value_that_never_sets_the_heap(self):
        # Package 23d: G1's free-ratio flags reach the game through Prism 11.1.1's JvmArgs, which counts only with
        # OverrideJavaArgs=true. instance_config's rule: plain values (no commas, quotes or semicolons; Prism also
        # takes a single quote as a quote when it splits JvmArgs). Prism refuses a launch, with a dialog, whose
        # JvmArgs set the heap or a Java version (JavaCommon::checkJVMArgs); the heap is MinMemAlloc/MaxMemAlloc.
        config = desktop.instance_config(self.lock)
        self.assertIn('\nOverrideJavaArgs=true\nJvmArgs=-XX:MaxHeapFreeRatio=30 -XX:MinHeapFreeRatio=10\n', config)
        settings = desktop.parse_ini(config)
        for key, value in settings.items():
            # $ would be expanded by the wrapper's systemd-run, \ is an escape for QSettings (23d review 1, nit 3).
            self.assertFalse(set(value) & set(',;"\'$\\'), f'{key}={value} is not plain')
        self.assertEqual(settings['JvmArgs'], desktop.JVM_ARGS)
        self.assertEqual(desktop.JVM_ARGS.split(' '), ['-XX:MaxHeapFreeRatio=30', '-XX:MinHeapFreeRatio=10'])
        for refused in ('-Xms', '-Xmx', '-XX:PermSize=', '-XX-MaxHeapSize', '-XX:InitialHeapSize', '-version:'):
            self.assertNotIn(refused, desktop.JVM_ARGS)

    def test_an_existing_instance_keeps_the_memory_settings_it_was_created_with(self):
        # Package 23d's known limit: provisioning never changes an existing instance, and the memory keys are not
        # managed settings, so an instance made with package 23's values (3072 / 512, no JVM arguments) stays so
        # and is not reported.
        desktop.provision(self.paths, self.lock)
        cfg = pathlib.Path(self.paths.instance('AresDesktop'), 'instance.cfg')
        old = cfg.read_text()
        for line, before in (('MinMemAlloc=256\n', 'MinMemAlloc=512\n'), ('MaxMemAlloc=1024\n', 'MaxMemAlloc=3072\n'),
                             (f'OverrideJavaArgs=true\nJvmArgs={desktop.JVM_ARGS}\n', '')):
            self.assertIn(line, old)
            old = old.replace(line, before)
        cfg.write_text(old)
        self.assertEqual(desktop.provision(self.paths, self.lock), [])
        self.assertEqual(cfg.read_text(), old)
        self.assertEqual(desktop.check_instance(self.paths, self.lock), [])

    def test_provisioning_is_idempotent(self):
        desktop.provision(self.paths, self.lock)
        before = self.snapshot()
        time.sleep(0.01)
        self.assertEqual(desktop.provision(self.paths, self.lock), [])
        self.assertEqual(self.snapshot(), before)

    def test_an_existing_instance_and_prism_config_are_never_overwritten(self):
        instance = pathlib.Path(self.paths.instance('AresDesktop'))
        (instance / 'minecraft').mkdir(parents=True)
        (instance / 'instance.cfg').write_text('[General]\nWrapperCommand=\nJavaPath=/opt/java\n')
        pathlib.Path(self.paths.prism_config).write_text('[General]\nLanguage=de_DE\n')
        before = self.snapshot()
        self.assertEqual(desktop.provision(self.paths, self.lock), [self.paths.worlds])
        new = os.path.dirname(self.paths.worlds)
        after = {k: v for k, v in self.snapshot().items() if not k.startswith(new)}
        self.assertEqual(after, before)
        problems = '\n'.join(desktop.check_instance(self.paths, self.lock))
        self.assertIn("WrapperCommand is ''", problems)
        self.assertIn('minecraft/mods is not the AresOS link', problems)
        self.assertIn('mmc-pack.json', problems)

    def test_a_failed_provisioning_leaves_no_half_instance(self):
        real = os.symlink
        calls = []

        def failing(*args, **kwargs):
            calls.append(args)
            if len(calls) == 3:
                raise OSError(28, 'No space left on device')
            return real(*args, **kwargs)

        if not LINUX:
            self.skipTest('symlinks need Linux')
        with mock.patch.object(desktop.os, 'symlink', failing):
            with self.assertRaises(OSError):
                desktop.provision(self.paths, self.lock)
        self.assertEqual(os.listdir(self.paths.instances), [])
        self.assertTrue(os.listdir(os.path.join(self.paths.share, 'mods')), 'staging cleanup followed a link')
        desktop.provision(self.paths, self.lock)
        self.assertEqual(desktop.check_instance(self.paths, self.lock), [])

    def test_drift_in_the_instance_is_reported_never_repaired(self):
        if not LINUX:
            self.skipTest('symlinks need Linux')
        desktop.provision(self.paths, self.lock)
        instance = pathlib.Path(self.paths.instance('AresDesktop'))
        (instance / 'minecraft/saves').unlink()
        (instance / 'minecraft/saves').symlink_to('/tmp/elsewhere')
        config = (instance / 'instance.cfg').read_text().replace('WrapperCommand=/usr/libexec/aresos-desktop-java',
                                                                 'WrapperCommand=/usr/bin/env')
        (instance / 'instance.cfg').write_text(config + 'lastLaunchTime=5\n')
        pack = json.loads((instance / 'mmc-pack.json').read_text())
        pack['components'][0]['version'] = '26.3'
        pack['components'][1]['version'] = '3.4.3'
        pack['components'].append({'uid': 'net.neoforged', 'version': '1'})
        (instance / 'mmc-pack.json').write_text(json.dumps(pack))
        problems = desktop.check_instance(self.paths, self.lock)
        self.assertEqual(len(problems), 5, problems)
        text = '\n'.join(problems)
        self.assertIn('minecraft/saves points to /tmp/elsewhere', text)
        self.assertIn("WrapperCommand is '/usr/bin/env'", text)
        self.assertIn('Minecraft is 26.3, this AresOS pins 26.2', text)
        self.assertIn('LWJGL is 3.4.3, this AresOS pins 3.4.1', text)
        self.assertIn('unexpected components: net.neoforged', text)
        self.assertEqual((instance / 'mmc-pack.json').read_text(), json.dumps(pack))

    def test_prism_rewriting_its_own_keys_is_not_drift(self):
        if not LINUX:
            self.skipTest('symlinks need Linux')
        desktop.provision(self.paths, self.lock)
        instance = pathlib.Path(self.paths.instance('AresDesktop'))
        # As Prism's QSettings writes it back after a launch.
        (instance / 'instance.cfg').write_text(
            '[General]\nConfigVersion=1.3\nInstanceType=OneSix\nJavaPath=/usr/lib/jvm/java-25-openjdk/bin/java\n'
            'JavaVersion=25.0.5\nOverrideCommands=true\nOverrideJavaLocation=true\nlastLaunchTime=1763000000\n'
            'WrapperCommand=/usr/libexec/aresos-desktop-java\nname=AresDesktop\n')
        # And mmc-pack.json as Prism saves it: its own order and cached fields.
        pack = json.loads((instance / 'mmc-pack.json').read_text())
        pack['components'].reverse()
        for component in pack['components']:
            component['cachedRequires'] = [{'uid': 'net.minecraft'}]
        (instance / 'mmc-pack.json').write_text(json.dumps(pack))
        self.assertEqual(desktop.check_instance(self.paths, self.lock), [])

    def test_any_other_lwjgl_or_a_missing_or_doubled_component_is_drift(self):
        # Review 1, finding 8: the whole executable set is pinned, LWJGL included.
        desktop.provision(self.paths, self.lock)
        pack_file = pathlib.Path(self.paths.instance('AresDesktop')) / 'mmc-pack.json'
        original = json.loads(pack_file.read_text())
        for change, expected in ((lambda c: c.__setitem__(1, dict(c[1], version='3.4.3')), 'LWJGL is 3.4.3'),
                                 (lambda c: c.pop(1), 'LWJGL is None'),
                                 (lambda c: c.append(dict(c[1])), 'a component listed twice')):
            pack = json.loads(json.dumps(original))
            change(pack['components'])
            pack_file.write_text(json.dumps(pack))
            self.assertIn(expected, '\n'.join(desktop.check_instance(self.paths, self.lock)))


class WorldCheckTest(Base):
    # Review 1, finding 2: real saved data, not gzip-readable placeholders.

    def check(self, **world):
        shutil.rmtree(self.paths.worlds, ignore_errors=True)
        make_world(self.paths, self.lock, **world)
        return desktop.check_world(self.paths, self.lock)

    def test_the_readers_follow_the_mods_real_saved_data(self):
        # Files the mod itself wrote in a client game test (os/tests/fixtures/desktop-world/SOURCE.txt).
        fixtures = ROOT / 'os/tests/fixtures/desktop-world'
        marker = desktop.read_saved(str(fixtures / 'desktop.dat'))
        self.assertEqual(marker['data'], (COMPOUND, {'enabled': (BYTE, 1)}))
        self.assertEqual(marker['DataVersion'][0], INT)
        home = desktop.read_saved(str(fixtures / 'nether_home.dat'))['data'][1]
        self.assertEqual({name: tag for name, (tag, _) in home.items()},
                         {'seed': LONG, 'x': INT, 'y': INT, 'z': INT, 'yaw': FLOAT})
        desktop.check_marker(str(fixtures / 'desktop.dat'))
        desktop.check_home(str(fixtures / 'nether_home.dat'))
        # A hub made of exactly those files passes.
        world = make_world(self.paths, self.lock, marker=None, home=None)
        shutil.copy(fixtures / 'desktop.dat', world / 'data/aresos/desktop.dat')
        shutil.copy(fixtures / 'nether_home.dat', world / 'data/aresos/nether_home.dat')
        self.assertEqual(desktop.check_world(self.paths, self.lock), ('ok', str(world)))

    def test_a_valid_hub_passes(self):
        self.assertEqual(desktop.check_world(self.paths, self.lock)[0], 'missing')
        self.assertEqual(self.check()[0], 'ok')
        with_home = saved({**HOME['data'][1], 'home': (COMPOUND, {
            'dimension': (STRING, 'minecraft:the_nether'), 'position': (LIST, (DOUBLE, [1.5, 64.0, 2.5])),
            'yaw': (FLOAT, 90.0), 'pitch': (FLOAT, 20.0)})})
        self.assertEqual(self.check(home=with_home)[0], 'ok')

    def test_damage_is_named_and_never_repaired(self):
        cases = {
            'missing home data': (dict(home=None), 'the saved Nether home (data/aresos/nether_home.dat) is missing'),
            'disabled marker': (dict(marker=saved({'enabled': (BYTE, 0)})), 'switched off'),
            'marker without enabled': (dict(marker=saved({})), 'enabled is missing'),
            'missing marker': (dict(marker=None), 'desktop marker (data/aresos/desktop.dat) is missing'),
            'home with a wrong type': (dict(home=saved({**HOME['data'][1], 'x': (LONG, 1)})), 'x is missing'),
            'home with a bad position': (dict(home=saved({**HOME['data'][1], 'home': (COMPOUND, {
                'dimension': (STRING, 'minecraft:the_nether'), 'position': (LIST, (DOUBLE, [1.0])),
                'yaw': (FLOAT, 0.0), 'pitch': (FLOAT, 0.0)})})), 'three numbers'),
            'interrupted provisioning': (dict(provisioned='started\n'), 'the hub build was not finished'),
            'no completion record': (dict(provisioned=None), 'no completion record'),
            'no manifest': (dict(manifest=False), 'manifest'),
            'unreadable level': (dict(level=None), 'the level cannot be read'),
            'level without Data': (dict(level={'Other': (INT, 1)}), 'Data is missing'),
        }
        for name, (world, expected) in cases.items():
            with self.subTest(name):
                before = None
                state, detail = self.check(**world)
                self.assertEqual(state, 'damaged', detail)
                self.assertIn(expected, detail)
        # Never repaired: checking leaves every byte as it was.
        world = pathlib.Path(self.paths.worlds, 'AresHub')
        before = sorted((path, path.read_bytes()) for path in world.rglob('*') if path.is_file())
        desktop.check_world(self.paths, self.lock)
        self.assertEqual(sorted((path, path.read_bytes()) for path in world.rglob('*') if path.is_file()), before)

    def test_malformed_nbt_is_damage(self):
        raw = gzip.decompress(nbt_file(MARKER))
        for name, data in (('not gzip', b'not gzip'), ('truncated', gzip.compress(raw[:-3])),
                           ('trailing bytes', gzip.compress(raw + b'\0')),
                           ('unknown tag', gzip.compress(raw[:3] + b'\x63' + raw[4:])),
                           ('list root', gzip.compress(b'\x09' + raw[1:]))):
            with self.subTest(name):
                shutil.rmtree(self.paths.worlds, ignore_errors=True)
                world = make_world(self.paths, self.lock)
                (world / 'data/aresos/desktop.dat').write_bytes(data)
                state, detail = desktop.check_world(self.paths, self.lock)
                self.assertEqual(state, 'damaged', name)
                self.assertIn('unreadable', detail)
        deep = b'\x0a\x00\x00' + b'\x0a\x00\x00' * 100 + b'\x00' * 101
        with self.assertRaises(desktop.NbtError):
            desktop.read_nbt(deep)

    def test_an_older_level_copy_counts_when_the_level_file_is_damaged(self):
        world = make_world(self.paths, self.lock)
        (world / 'level.dat').write_bytes(b'not gzip')
        self.assertEqual(desktop.check_world(self.paths, self.lock)[0], 'damaged')
        (world / 'level.dat_old').write_bytes(nbt_file(LEVEL))
        self.assertEqual(desktop.check_world(self.paths, self.lock)[0], 'ok')

    def test_exact_home_data_must_be_valid_by_the_mods_codecs(self):
        # Review 2, finding 5: home.dimension is an Identifier (Level.RESOURCE_KEY_CODEC), and an exact home's yaw
        # and pitch must be numbers, or the promised arrival cannot happen.
        def home(dimension='minecraft:the_nether', yaw=90.0, pitch=20.0):
            return saved({**HOME['data'][1], 'home': (COMPOUND, {
                'dimension': (STRING, dimension), 'position': (LIST, (DOUBLE, [1.5, 64.0, 2.5])),
                'yaw': (FLOAT, yaw), 'pitch': (FLOAT, pitch)})})
        for dimension in ('minecraft:the_nether', 'the_nether', ':the_nether', 'aresos:hub/nether-1.2', 'a:'):
            with self.subTest(valid=dimension):
                self.assertEqual(self.check(home=home(dimension))[0], 'ok')
        for dimension in ('Minecraft:the_nether', 'minecraft:the nether', 'a:b:c', '..:nether', 'mine/craft:x',
                          'minecraft:nether\u00e9', ''.join(['minecraft:', 'x' * 3, '\\'])):
            with self.subTest(invalid=dimension):
                state, detail = self.check(home=home(dimension))
                self.assertEqual(state, 'damaged', detail)
                self.assertIn('home dimension is not a valid identifier', detail)
        for name, value in (('yaw', math.nan), ('yaw', math.inf), ('pitch', -math.inf), ('pitch', math.nan)):
            with self.subTest(angle=name, value=value):
                state, detail = self.check(home=home(**{name: value}))
                self.assertEqual(state, 'damaged', detail)
                self.assertIn(f'home {name} is not a number', detail)

    def test_strings_are_read_as_java_writes_them(self):
        # Review 2, finding 6: NBT strings are Java's modified UTF-8. The fixture was written by the JDK's own
        # DataOutput.writeUTF (fixtures/desktop-world/JavaStrings.java): an emoji and a NUL.
        fixture = ROOT / 'os/tests/fixtures/desktop-world/level-modified-utf8.dat'
        data = desktop.read_saved(str(fixture))['Data'][1]
        self.assertEqual(data['LevelName'], (STRING, 'AresHub \U0001f525'))
        self.assertEqual(data['Note'], (STRING, 'a\0b'))
        world = make_world(self.paths, self.lock)
        shutil.copy(fixture, world / 'level.dat')
        self.assertEqual(desktop.check_world(self.paths, self.lock)[0], 'ok')
        self.assertEqual(desktop.java_utf(b'\xed\xa0\xbd\xed\xb4\xa5\xc0\x80'), '\U0001f525\0')
        self.assertEqual(desktop.java_utf(b'\xed\xa0\xbd'), '\ud83d', 'a lone surrogate stays, as in Java')
        for bad in (b'\xf0\x9f\x94\xa5', b'\xc0', b'\xe0\x80', b'\x80', b'\xc3\x28'):
            with self.subTest(bad=bad), self.assertRaises(desktop.NbtError):
                desktop.java_utf(bad)

    def test_corrupt_compressed_data_is_damage_never_a_crash(self):
        # Review 2, finding 7: a valid gzip header followed by corrupt DEFLATE data raises zlib.error.
        raw = gzip.compress(gzip.decompress(nbt_file(MARKER)))
        corrupt = raw[:10] + b'\xff' * 24 + raw[-8:]
        cases = {'corrupt deflate': corrupt, 'bad header': b'\x1f\x8b\x09' + raw[3:],
                 'cut-off stream': raw[:-12], 'wrong checksum': raw[:-8] + b'\0' * 8,
                 'truncated nbt': gzip.compress(gzip.decompress(raw)[:-3])}
        for name, data in cases.items():
            with self.subTest(name):
                shutil.rmtree(self.paths.worlds, ignore_errors=True)
                world = make_world(self.paths, self.lock)
                (world / 'data/aresos/desktop.dat').write_bytes(data)
                state, detail = desktop.check_world(self.paths, self.lock)
                self.assertEqual(state, 'damaged', detail)
                self.assertIn('unreadable', detail)
        # The same corruption in level.dat falls back to a valid level.dat_old, or is damage without one.
        shutil.rmtree(self.paths.worlds, ignore_errors=True)
        world = make_world(self.paths, self.lock)
        (world / 'level.dat').write_bytes(nbt_file(LEVEL)[:10] + b'\xff' * 24 + nbt_file(LEVEL)[-8:])
        state, detail = desktop.check_world(self.paths, self.lock)
        self.assertEqual(state, 'damaged', detail)
        self.assertIn('level.dat: not readable gzip data', detail)
        (world / 'level.dat_old').write_bytes(nbt_file(LEVEL))
        self.assertEqual(desktop.check_world(self.paths, self.lock)[0], 'ok')
        # Through the supervisor's own gate: recovery, not an exception in the keeper's loop.
        (world / 'data/aresos/desktop.dat').write_bytes(corrupt)
        sup = self.supervisor()
        sup.start()
        self.assertEqual((sup.state, sup.reason), ('RECOVERY', 'world_damaged'))


# ---------------------------------------------------------------- launch command and environment


class LaunchTest(unittest.TestCase):
    def test_prism_runs_in_its_own_scope_with_the_b5_memory_target(self):
        self.assertEqual(desktop.prism_command(LOCK, 'abc123', 'AresHub'), [
            '/usr/bin/systemd-run', '--user', '--scope', '--quiet', '--collect', '--slice=aresos.slice',
            '--unit=aresos-desktop-abc123.scope', '--', '/usr/libexec/aresos-prism-start',
            '/usr/bin/prismlauncher', '--launch', 'AresDesktop', '--world', 'AresHub'])
        # Package 371: a setup start has no world, needs the sign-in window and is Prism alone.
        self.assertEqual(desktop.prism_command(LOCK, 'abc123'), [
            '/usr/bin/systemd-run', '--user', '--scope', '--quiet', '--collect', '--slice=aresos.slice',
            '--unit=aresos-desktop-abc123.scope', '--', '/usr/bin/prismlauncher', '--launch', 'AresDesktop'])
        # Review 1, finding 4: the memory target sits on the JVM's own scope, which the wrapper creates.
        self.assertEqual(desktop.game_scope('abc123'), [
            '/usr/bin/systemd-run', '--user', '--scope', '--quiet', '--slice=aresos.slice',
            '--unit=aresos-game-abc123.scope', '--property=MemoryHigh=2560M', '--property=TimeoutStopSec=15s',
            '--'])
        self.assertTrue(desktop.game_cgroup_matches(
            '0::/user.slice/user-1001.slice/user@1001.service/aresos.slice/aresos-game-abc123.scope\n', 'abc123'))
        for cgroup in ('0::/user.slice/user-1001.slice/user@1001.service/aresos.slice/aresos-desktop-abc123.scope\n',
                       '0::/user.slice/user-1001.slice/session-2.scope\n', '',
                       '0::/a/aresos.slice/aresos-game-abc123.scope\n0::/b\n'):
            self.assertFalse(desktop.game_cgroup_matches(cgroup, 'abc123'), cgroup)

    def test_memory_pressure_reads_the_last_ten_seconds(self):
        # Review 2, finding 2: samples of 'some avg10'; the supervisor builds the clear minute from them.
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, 'memory')
            pathlib.Path(path).write_text('some avg10=1.00 avg60=23.50 avg300=4.00 total=1\n'
                                          'full avg10=0.00 avg60=2.00 avg300=0.00 total=1\n')
            self.assertEqual(desktop.memory_pressure(path), 1.0)
            self.assertIsNone(desktop.memory_pressure(os.path.join(folder, 'none')))

    def test_prism_gets_the_system_path_and_no_launch_secrets(self):
        env = desktop.session_environment({'PATH': '/home/ares/.local/bin:/usr/bin', 'WAYLAND_DISPLAY': 'w',
                                           'ARESOS_LAUNCH_NONCE': 'x' * 20, 'ARESOS_DESKTOP_INSTANCE': 'd',
                                           'ARESOS_SHELL_STATUS_FD': '5', 'NOTIFY_SOCKET': '/run/x'})
        self.assertEqual(env, {'PATH': '/usr/local/bin:/usr/local/sbin:/usr/bin:/usr/sbin', 'WAYLAND_DISPLAY': 'w'})

    def test_the_game_runs_on_nvidia_only_when_its_driver_is_there(self):
        env = desktop.game_environment('desk-1', 'n' * 32, nvidia=True)
        self.assertEqual(env, {'ARESOS_DESKTOP_INSTANCE': 'desk-1', 'ARESOS_LAUNCH_NONCE': 'n' * 32,
                               'ARESOS_DESKTOP_LIFECYCLE': '1',  # package 25: the mod's lifecycle channel
                               'PATH': '/usr/local/bin:/usr/local/sbin:/usr/bin:/usr/sbin',
                               '__NV_PRIME_RENDER_OFFLOAD': '1', '__GLX_VENDOR_LIBRARY_NAME': 'nvidia',
                               '__VK_LAYER_NV_optimus': 'NVIDIA_only'})
        self.assertNotIn('__NV_PRIME_RENDER_OFFLOAD', desktop.game_environment('d', 'n' * 32, nvidia=False))
        with tempfile.TemporaryDirectory() as root:
            self.assertFalse(desktop.nvidia_present(root))
            os.makedirs(os.path.join(root, 'proc/driver/nvidia/gpus/0000:01:00.0'))
            self.assertTrue(desktop.nvidia_present(root))

    def test_the_wrapper_scrubs_prisms_bundle_and_gpu_variables(self):
        prism = {'HOME': '/var/home/ares', 'WAYLAND_DISPLAY': 'wayland-0', 'DISPLAY': ':0', 'INST_ID': 'AresDesktop',
                 'QT_PLUGIN_PATH': '/usr/lib/prismlauncher/shared/lib/qt6/plugins',
                 'XKB_CONFIG_ROOT': '/usr/lib/prismlauncher/share/X11/xkb', 'LD_PRELOAD': '/x.so',
                 'LD_LIBRARY_PATH': '/usr/lib/prismlauncher/shared/lib', 'DRI_PRIME': '1',
                 '__GLX_VENDOR_LIBRARY_NAME': 'mesa', 'ARESOS_LAUNCH_NONCE': 'old-nonce-from-somewhere',
                 'PATH': '/usr/lib/prismlauncher/bin:/usr/bin'}
        supplied = desktop.game_environment('desk-1', 'n' * 32, nvidia=False)
        env = wrapper.game_environment(prism, supplied)
        self.assertEqual(env, {'HOME': '/var/home/ares', 'WAYLAND_DISPLAY': 'wayland-0', 'DISPLAY': ':0',
                               'INST_ID': 'AresDesktop', **supplied})
        with self.assertRaises(ValueError):
            wrapper.game_environment(prism, {'LD_PRELOAD': '/evil.so'})

    def test_wrapper_and_supervisor_agree_on_what_the_supervisor_supplies(self):
        supplied = desktop.game_environment('d', 'n' * 32, nvidia=True)
        self.assertLessEqual(set(supplied), wrapper.SUPPLIED)
        self.assertEqual(desktop.SYSTEM_PATH, wrapper.SYSTEM_PATH)
        self.assertEqual(desktop.PRISM_ROOT, wrapper.PRISM_ROOT)


# ---------------------------------------------------------------- restart policy


class PolicyTest(unittest.TestCase):
    def test_three_failures_within_five_minutes_latch(self):
        policy = desktop.Persisted()
        self.assertEqual(policy.record_failure(0), (False, 5.0))
        policy.consecutive = 0
        self.assertEqual(policy.record_failure(100)[0], False)
        policy.consecutive = 0
        self.assertEqual(policy.record_failure(299)[0], True)

    def test_failures_outside_the_window_do_not_count_but_consecutive_ones_do(self):
        policy = desktop.Persisted()
        latched = [policy.record_failure(t)[0] for t in (0, 240, 480)]
        self.assertEqual(latched, [False, False, True])
        self.assertEqual(len(policy.failures), 2)
        self.assertEqual(policy.consecutive, 3)

    def test_backoff_grows(self):
        policy = desktop.Persisted()
        self.assertEqual([policy.record_failure(t * 1000)[1] for t in range(3)], [5.0, 10.0, 20.0])

    def test_round_trip_and_unreadable_state(self):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, 'desktop.json')
            policy = desktop.Persisted(latched=True, reason='crashes', detail='exit code 1', consecutive=3,
                                       failures=[1.0, 2.0], hub_seen=True)
            policy.save(path)
            self.assertEqual(desktop.Persisted.load(path), policy)
            pathlib.Path(path).write_text('{broken')
            broken = desktop.Persisted.load(path)
            self.assertTrue(broken.latched)
            self.assertEqual(broken.reason, 'state')
            self.assertEqual(desktop.Persisted.load(os.path.join(folder, 'none.json')), desktop.Persisted())


# ---------------------------------------------------------------- the supervisor


class FirstStartTest(Base):
    def test_first_start_is_setup_with_prisms_sign_in(self):
        sup = self.supervisor()
        sup.start()
        self.assertEqual(sup.state, 'SETUP')
        self.assertTrue(os.path.isdir(self.paths.instance('AresDesktop')))
        self.assertTrue(os.path.isdir(self.paths.worlds))
        (command, env), = self.runner.prisms
        self.assertEqual(command[-3:], ['/usr/bin/prismlauncher', '--launch', 'AresDesktop'])
        self.assertNotIn('--world', command)
        self.assertFalse('ARESOS_LAUNCH_NONCE' in env)
        self.assertEqual(env['PATH'], desktop.SYSTEM_PATH)
        (instance, helper_env), = self.runner.helpers
        self.assertEqual(instance, sup.instance)
        self.assertRegex(instance, r'\A[A-Za-z0-9._-]{1,64}\Z')
        self.assertFalse('ARESOS_LAUNCH_NONCE' in helper_env)
        self.assertEqual(helper_env['ARESOS_SHELL_HOME_FILE'], os.path.join(self.paths.state_dir, 'home.json'))
        first, setup = self.runner.helper_packets[0]
        self.assertTrue(first['launch'] is None)
        self.assertEqual((first['world'], setup['world']), ('off', 'off'))
        self.assertTrue(setup['launch']['nonce'] == sup.launch.nonce)
        self.assertEqual(len(self.runner.views), 1)
        self.assertIn('Sign in there with your own Microsoft account', self.runner.views[0])
        self.assertIn('3. Making your home… (the first start takes a moment)', self.runner.views[0])

    def test_creating_the_hub_finishes_setup(self):
        sup = self.supervisor()
        sup.start()
        pid, env = self.run_game(sup)
        self.assertEqual(sup.state, 'SETUP')
        self.assertEqual(env['ARESOS_DESKTOP_INSTANCE'], self.runner.helpers[-1][0])
        self.assertTrue(env['ARESOS_LAUNCH_NONCE'] == self.runner.helper_packets[-1][-1]['launch']['nonce'])
        # A world that is no home in the worlds folder is never declared ready (package 25, 4.4); before, any
        # world's report was taken as it came.
        self.ready(sup, 'SomeOtherDesktop')
        self.assertEqual(sup.state, 'SETUP')
        self.assertFalse(sup.persisted.hub_seen)
        make_world(self.paths, self.lock)  # the mod made the hub; its report is checked on the disk
        self.ready(sup, 'AresHub')
        self.assertEqual(sup.state, 'IN_WORLD')
        self.assertTrue(self.stored()['hub_seen'])
        self.assertEqual(self.runner.closed_views, 1)

    def test_prism_closing_without_a_game_during_setup_waits_for_the_owner(self):
        sup = self.supervisor()
        sup.start()
        self.advance(60)
        sup.on_prism_exit(1)
        sup.tick()
        self.assertEqual(sup.state, 'SETUP')
        self.advance(desktop.PRISM_GRACE)
        sup.tick()
        self.assertEqual((sup.state, sup.reason), ('SETUP', 'setup_cancelled'))
        self.assertIn('Type  retry', self.runner.views[-1])
        self.advance(3600)
        sup.tick()
        self.assertEqual(len(self.runner.prisms), 1)
        self.assertEqual(self.stored()['consecutive'] if os.path.exists(self.paths.state_file) else 0, 0)
        sup.retry()
        self.assertEqual(len(self.runner.prisms), 2)


class RestartPolicyTest(Base):
    def setUp(self):
        super().setUp()
        desktop.provision(self.paths, self.lock)
        make_world(self.paths, self.lock)

    def in_world(self, sup):
        pid, env = self.run_game(sup)
        self.ready(sup)
        self.assertEqual(sup.state, 'IN_WORLD')
        return pid, env

    def test_normal_start_goes_to_the_hub(self):
        sup = self.supervisor()
        sup.start()
        self.assertEqual(sup.state, 'STARTING')
        self.assertEqual(self.runner.prisms[0][0][-5:], ['/usr/bin/prismlauncher', '--launch', 'AresDesktop',
                                                         '--world', 'AresHub'])
        self.assertEqual(self.runner.views, [])
        self.in_world(sup)

    def test_crashes_restart_with_backoff_then_latch_recovery_that_survives_restarts(self):
        sup = self.supervisor()
        sup.start()
        nonces = []
        for crash in range(3):
            pid, env = self.in_world(sup)
            nonces.append(env['ARESOS_LAUNCH_NONCE'])
            self.advance(10)
            self.end_game(sup, pid, 1)
            if crash < 2:
                self.assertEqual((sup.state, sup.reason), ('STARTING', 'restarting'))
                self.assertEqual(len(self.runner.prisms), crash + 1)
                self.advance([5, 10][crash] - 0.5)
                sup.tick()
                self.assertEqual(len(self.runner.prisms), crash + 1)
                self.advance(0.5)
                sup.tick()
                self.assertEqual(len(self.runner.prisms), crash + 2)
        self.assertEqual(len(set(nonces)), 3)
        self.assertEqual(len(self.runner.helpers), 1)
        sent = [state['launch']['nonce'] for state in self.runner.helper_packets[0] if state['launch']]
        self.assertTrue(list(dict.fromkeys(sent)) == nonces)
        self.assertEqual((sup.state, sup.reason), ('RECOVERY', 'crashes'))
        self.assertIn('stopped unexpectedly 3 times', self.runner.views[-1])
        self.assertIn('exit code 1', self.runner.views[-1])
        stored = self.stored()
        self.assertEqual((stored['latched'], stored['consecutive'], len(stored['failures'])), (True, 3, 3))
        self.advance(3600)
        sup.tick()
        self.assertEqual(len(self.runner.prisms), 3)
        # A new supervisor (keeper restart or reboot) stays in recovery.
        restarted = self.supervisor()
        restarted.start()
        self.assertEqual((restarted.state, restarted.reason), ('RECOVERY', 'crashes'))
        self.assertEqual(len(self.runner.prisms), 3)
        ok, reply = restarted.on_jvm_start({'instance': 'AresDesktop', 'java': self.lock['java']['path']})
        self.assertFalse(ok)
        self.assertIn('in recovery', reply['message'])
        restarted.retry()
        self.assertEqual(restarted.state, 'STARTING')
        self.assertEqual(len(self.runner.prisms), 4)
        stored = self.stored()
        self.assertEqual((stored['latched'], stored['consecutive'], stored['failures']), (False, 0, []))

    def test_ready_then_crash_cycles_four_minutes_apart_latch_on_the_third(self):
        sup = self.supervisor()
        sup.start()
        for cycle in range(3):
            pid, _ = self.in_world(sup)
            for _ in range(48):  # four minutes of healthy heartbeats
                self.advance(5)
                self.heartbeat(sup)
                sup.tick()
            self.end_game(sup, pid, 255)
            if cycle < 2:
                self.advance(30)
                sup.tick()
        self.assertEqual((sup.state, sup.reason), ('RECOVERY', 'crashes'))
        self.assertEqual(self.stored()['consecutive'], 3)
        self.assertLessEqual(len(self.stored()['failures']), 2)

    def test_thirty_healthy_minutes_reset_the_counts(self):
        sup = self.supervisor()
        sup.start()
        pid, _ = self.in_world(sup)
        self.end_game(sup, pid, 1)
        self.advance(5)
        sup.tick()
        pid, _ = self.in_world(sup)
        self.assertEqual(self.stored()['consecutive'], 1)
        for _ in range(int(desktop.HEALTHY_RESET // 5) - 1):
            self.advance(5)
            self.heartbeat(sup)
            sup.tick()
        self.assertEqual(self.stored()['consecutive'], 1)
        self.advance(5)
        self.heartbeat(sup)
        sup.tick()
        self.assertEqual((self.stored()['consecutive'], self.stored()['failures']), (0, []))

    def test_missing_heartbeats_restart_the_healthy_period(self):
        sup = self.supervisor()
        sup.start()
        pid, _ = self.in_world(sup)
        self.end_game(sup, pid, 1)
        self.advance(5)
        sup.tick()
        pid, _ = self.in_world(sup)
        for minute in range(40):
            for _ in range(12):
                self.advance(5)
                if minute != 20:
                    self.heartbeat(sup)
                sup.tick()
            if minute == 29:
                self.assertEqual(self.stored()['consecutive'], 1, 'a heartbeat gap must break the healthy period')
        self.assertEqual(self.stored()['consecutive'], 1)
        for _ in range(12 * 15):
            self.advance(5)
            self.heartbeat(sup)
            sup.tick()
        self.assertEqual(self.stored()['consecutive'], 0)

    def test_leaving_the_world_is_not_healthy(self):
        sup = self.supervisor()
        sup.start()
        pid, _ = self.in_world(sup)
        self.heartbeat(sup, ready=False)
        self.assertEqual(sup.state, 'STARTING')
        self.assertIsNone(sup.healthy_since)
        self.advance(desktop.START_TIMEOUT * 2)
        sup.tick()
        self.assertEqual(sup.state, 'STARTING', 'the start timeout applies only before the first ready world')

    def test_a_deliberate_quit_never_restarts_or_counts(self):
        sup = self.supervisor()
        sup.start()
        pid, _ = self.in_world(sup)
        self.end_game(sup, pid, 0)
        self.assertEqual((sup.state, sup.reason, sup.persisted.latched), ('RECOVERY', 'quit', False))
        self.assertIn('Minecraft was closed', self.runner.views[-1])
        self.advance(3600)
        sup.tick()
        self.assertEqual(len(self.runner.prisms), 1)
        self.assertEqual(sup.persisted.consecutive, 0)
        # The owner may start it again from Prism himself.
        ok, _ = sup.on_jvm_start(self.jvm_request())
        self.assertTrue(ok)
        self.assertEqual(sup.state, 'STARTING')

    def test_a_kill_for_memory_latches_without_counting_or_restarting(self):
        sup = self.supervisor()
        sup.start()
        pid, _ = self.in_world(sup)
        self.end_game(sup, pid, -9)
        self.assertEqual((sup.state, sup.reason), ('RECOVERY', 'killed'))
        self.assertTrue(self.stored()['latched'])
        self.assertEqual(self.stored()['consecutive'], 0)
        self.advance(3600)
        sup.tick()
        self.assertEqual(len(self.runner.prisms), 1)

    def test_a_whole_scope_death_without_a_report_latches_like_a_kill(self):
        # Review 1, finding 1 (JUDGMENT-CALL 10 updated): systemd-oomd or the kernel stopping the whole scope kills
        # the wrapper too, so no exit is reported. That is never a plain crash: latched, not counted, no restart.
        self.runner.scope = 'oom-kill'
        sup = self.supervisor()
        sup.start()
        pid, _ = self.in_world(sup)
        self.runner.processes.pop(pid)
        sup.on_jvm_gone()
        sup.tick()
        self.assertEqual(sup.state, 'IN_WORLD')
        self.advance(desktop.EXIT_REPORT_WAIT)
        sup.tick()
        self.assertEqual((sup.state, sup.reason, sup.persisted.latched), ('RECOVERY', 'killed', True))
        self.assertEqual((self.stored()['consecutive'], self.stored()['failures']), (0, []))
        self.assertIn('ended together; its scope ended with oom-kill', sup.persisted.detail)
        self.assertEqual(self.runner.scopes_asked, [f'aresos-game-{sup.launch.id}.scope'])
        self.advance(3600)
        sup.tick()
        self.assertEqual(len(self.runner.prisms), 1)

    def pass_time(self, sup, seconds, pressure):
        """Let `seconds` pass in sampling steps with the given pressure reading."""
        self.runner.pressure = pressure
        for _ in range(int(seconds // desktop.PRESSURE_SAMPLE)):
            self.advance(desktop.PRESSURE_SAMPLE)
            sup.tick()

    def test_a_kill_waits_for_a_whole_clear_minute_before_retry(self):
        # B5, review 2 finding 2: relaunch only after the owner's Retry and once memory pressure has stayed clear
        # for 60 s without a break. One low reading is not enough, and a spike or an unreadable value starts over.
        sup = self.supervisor()
        sup.start()
        pid, _ = self.in_world(sup)
        self.end_game(sup, pid, -9)
        self.runner.pressure = 42.0
        ok, text = sup.retry()
        self.assertFalse(ok)
        self.assertIn('still under pressure (42%', text)
        self.runner.pressure = 3.0
        ok, text = sup.retry()
        self.assertFalse(ok, 'pressure that just dropped is not a clear minute')
        self.assertIn('free for 0 of the 60 seconds', text)
        self.pass_time(sup, 40, 3.0)
        self.pass_time(sup, 5, 20.0)  # a spike
        self.pass_time(sup, 30, 3.0)
        ok, text = sup.retry()
        self.assertFalse(ok, 'the spike started the minute again')
        self.pass_time(sup, 10, None)  # unreadable
        self.pass_time(sup, 55, 3.0)
        self.assertFalse(sup.retry()[0], 'an unreadable value started the minute again')
        self.assertTrue(self.stored()['latched'])
        self.assertEqual(len(self.runner.prisms), 1)
        self.pass_time(sup, 10, 3.0)
        ok, _ = sup.retry()
        self.assertTrue(ok)
        self.assertEqual(len(self.runner.prisms), 2)

    def test_a_supervisor_restart_never_skips_the_clear_minute(self):
        sup = self.supervisor()
        sup.start()
        pid, _ = self.in_world(sup)
        self.end_game(sup, pid, -9)
        self.pass_time(sup, 120, 0.0)
        again = self.supervisor()
        again.start()
        self.assertEqual((again.state, again.reason), ('RECOVERY', 'killed'))
        ok, text = again.retry()
        self.assertFalse(ok)
        self.assertIn('free for 0 of the 60 seconds', text)
        self.pass_time(again, 60, 0.0)
        self.assertTrue(again.retry()[0])

    def test_prism_killed_before_the_game_latches(self):
        sup = self.supervisor()
        sup.start()
        self.advance(30)
        sup.on_prism_exit(-9)
        self.assertEqual((sup.state, sup.reason, sup.persisted.latched), ('RECOVERY', 'killed', True))
        self.advance(3600)
        sup.tick()
        self.assertEqual(len(self.runner.prisms), 1)

    def test_the_wrappers_exit_file_is_read_when_its_report_was_lost(self):
        sup = self.supervisor()
        sup.start()
        pid, _ = self.in_world(sup)
        self.write_record(launch=sup.launch.id, pid=pid, ticks=pid * 7, status=0)
        self.assertNotIn(self.paths.runtime, self.paths.exit_file, 'the record is kept where a reboot leaves it')
        self.runner.processes.pop(pid)
        sup.on_jvm_gone()
        self.advance(desktop.EXIT_REPORT_WAIT)
        sup.tick()
        self.assertEqual((sup.state, sup.reason), ('RECOVERY', 'quit'))

    def test_an_exit_record_of_another_launch_or_process_is_ignored(self):
        # Review 1, finding 5: records bind to the launch ID and the process, not only a (reusable) PID.
        for record in ({'launch': 'other', 'status': 0}, {'pid': 1, 'status': 0}, {'ticks': 1, 'status': 0}):
            with self.subTest(record):
                self.runner = FakeRunner()
                sup = self.supervisor()
                desktop.Persisted().save(self.paths.state_file)
                sup = self.supervisor()
                sup.start()
                pid, _ = self.in_world(sup)
                self.write_record(**{'launch': sup.launch.id, 'pid': pid, 'ticks': pid * 7, **record})
                self.runner.processes.pop(pid)
                sup.on_jvm_gone()
                self.advance(desktop.EXIT_REPORT_WAIT)
                sup.tick()
                self.assertEqual(sup.reason, 'killed', record)

    def test_a_slow_start_shows_recovery_but_never_kills_the_game(self):
        sup = self.supervisor()
        sup.start()
        pid, _ = self.run_game(sup)
        self.advance(desktop.START_TIMEOUT - 1)
        sup.tick()
        self.assertEqual(sup.state, 'STARTING')
        self.advance(1)
        sup.tick()
        self.assertEqual((sup.state, sup.reason), ('RECOVERY', 'slow_start'))
        self.assertIn('Minecraft is still running', self.runner.views[-1])
        self.assertIn(pid, self.runner.processes)
        self.assertFalse(sup.persisted.latched)
        self.ready(sup)
        self.assertEqual(sup.state, 'IN_WORLD')
        self.assertEqual(self.runner.closed_views, 1)

    def test_prism_ending_without_the_game_is_auth_required_and_waits(self):
        sup = self.supervisor()
        sup.start()
        self.advance(30)
        sup.on_prism_exit(1)
        self.advance(desktop.PRISM_GRACE)
        sup.tick()
        self.assertEqual(sup.state, 'AUTH_REQUIRED')
        self.assertIn('sign in again', self.runner.views[-1])
        self.advance(3600)
        sup.tick()
        self.assertEqual(len(self.runner.prisms), 1)
        self.assertEqual(sup.persisted.consecutive, 0)
        # Prism forwarded the launch to a Prism he had open: the game arrives late and is accepted.
        pid, env = self.run_game(sup)
        self.assertEqual(sup.state, 'STARTING')
        self.assertTrue(env['ARESOS_LAUNCH_NONCE'] == self.runner.helper_packets[-1][-1]['launch']['nonce'])

    def test_prism_failing_right_away_is_recovery_with_its_output(self):
        sup = self.supervisor()
        sup.start()
        sup.on_prism_output(b'Failed to start transient scope unit: Access denied\n')
        self.advance(0.5)
        sup.on_prism_exit(1)
        self.assertEqual((sup.state, sup.reason), ('RECOVERY', 'prism_failed'))
        self.assertIn('Failed to start transient scope unit', self.runner.views[-1])
        self.assertFalse(sup.persisted.latched)

    def test_the_wrapper_is_refused_for_other_instances_java_or_a_second_game(self):
        sup = self.supervisor()
        sup.start()
        aside = self.paths.instance('AresDesktop') + '.aside-2026'
        for request in (self.jvm_request(instance='Gameplay'),
                        self.jvm_request(java='/usr/lib/jvm/java-21/bin/java'),
                        self.jvm_request(java=None),
                        self.jvm_request(instance_dir=aside),
                        self.jvm_request(cwd=self.paths.home),
                        self.jvm_request(instance_dir=None)):
            ok, reply = sup.on_jvm_start(request)
            self.assertFalse(ok, request)
        self.assertFalse(sup.persisted.latched)
        self.run_game(sup)
        ok, reply = sup.on_jvm_start(self.jvm_request())
        self.assertFalse(ok)
        self.assertIn('already running', reply['message'])

    def test_a_jvm_report_from_a_process_that_is_not_the_wrappers_child_is_refused(self):
        sup = self.supervisor()
        sup.start()
        ok, _ = sup.on_jvm_start(self.jvm_request())
        self.runner.processes[777] = (1, 5, '')
        self.assertEqual(sup.on_jvm_started(4000, 777)[0], False)
        self.assertIsNone(sup.launch.jvm_pid)

    def test_a_jvm_outside_its_memory_scope_is_refused(self):
        # Review 1, finding 4: in the real runner the JVM must be in this launch's game scope.
        self.runner.real = True
        with mock.patch.object(desktop, 'verify_inputs', return_value=[]):
            sup = self.supervisor()
            sup.start()
            ok, reply = sup.on_jvm_start(self.jvm_request())
        self.assertTrue(ok)
        prism_scope = f'0::/user.slice/user@1001.service/aresos.slice/aresos-desktop-{sup.launch.id}.scope\n'
        self.runner.processes[4001] = (4000, 1, prism_scope)
        ok, text = sup.on_jvm_started(4000, 4001)
        self.assertFalse(ok)
        self.assertIn('not in its memory scope', text)
        self.runner.processes[4001] = (4000, 1, f'0::/user.slice/user@1001.service/aresos.slice/{reply["unit"]}\n')
        self.assertEqual(sup.on_jvm_started(4000, 4001), (True, ''))

    def test_every_new_jvm_passes_the_same_gate(self):
        # Review 1, finding 6: a launch from Prism's own window, after the supervisor's own preflight, is checked
        # again: changed image inputs, a changed instance and a damaged or vanished world all refuse and latch.
        cases = (
            ('inputs', lambda: pathlib.Path(self.paths.share, 'mods/fabric-api.jar').write_bytes(b'changed')),
            ('instance', lambda: os.unlink(os.path.join(self.paths.instance('AresDesktop'), 'minecraft/mods'))),
            ('world_damaged', lambda: os.unlink(os.path.join(self.paths.worlds, 'AresHub/data/aresos/nether_home.dat'))),
            ('world_missing', lambda: shutil.rmtree(os.path.join(self.paths.worlds, 'AresHub'))),
        )
        for reason, damage in cases:
            with self.subTest(reason):
                shutil.rmtree(self.root / 'share')
                shutil.rmtree(self.paths.home)
                os.makedirs(self.paths.home)
                _, self.lock = fake_share(self.root / 'share')
                self.runner = FakeRunner()
                desktop.provision(self.paths, self.lock)
                make_world(self.paths, self.lock)
                sup = self.supervisor()
                sup.start()
                pid, _ = self.in_world(sup)
                self.end_game(sup, pid, 0)
                damage()
                ok, reply = sup.on_jvm_start(self.jvm_request())
                self.assertFalse(ok)
                self.assertEqual((sup.state, sup.reason, sup.persisted.latched), ('RECOVERY', reason, True))
                self.assertIn('recovery', reply['message'])

    def test_a_held_desktop_lock_never_starts_a_second_game(self):
        self.runner.lock_held = True
        sup = self.supervisor()
        sup.start()
        self.assertEqual((sup.state, sup.reason), ('RECOVERY', 'locked'))
        self.assertEqual(self.runner.prisms, [])

    def test_the_game_inherits_nvidia_offload_only_with_the_driver(self):
        sup = self.supervisor(nvidia=True)
        sup.start()
        _, env = self.run_game(sup)
        self.assertEqual(env['__NV_PRIME_RENDER_OFFLOAD'], '1')
        self.assertEqual(env['__GLX_VENDOR_LIBRARY_NAME'], 'nvidia')

    def test_deadlines_never_spin_after_their_action(self):
        sup = self.supervisor()
        sup.start()
        self.adopt_running_home(sup)
        pid, _ = self.run_game(sup)
        self.advance(desktop.START_TIMEOUT)
        sup.tick()
        self.assertGreater(sup.deadline(), 0)
        self.end_game(sup, pid, 0)
        # The slow-start view stopped the startup cover: its SIGKILL is due 2 s later, alongside the helper beat.
        self.assertEqual({action: at for at, action in sup.pending()}[sup.kill_covers],
                         self.now[0] + desktop.COVER_STOP_WAIT)
        self.advance(desktop.COVER_STOP_WAIT)
        sup.tick()
        self.assertEqual(self.runner.cover_kills, [self.now[0]])
        self.assertEqual([action for _, action in sup.pending()], [sup.beat_helper])
        self.assertEqual(sup.deadline(), desktop.HELPER_BEAT)
        # A normally ended game is never mistaken for a lost hand-off later.
        self.advance(desktop.HANDOFF_TIMEOUT * 2)
        sup.tick()
        self.assertEqual((sup.state, sup.reason), ('RECOVERY', 'quit'))
        sup.on_wrapper_gone(sup.launch.id)
        self.assertEqual((sup.state, sup.reason, sup.persisted.consecutive), ('RECOVERY', 'quit', 0))

    def authorized(self, cover=True):
        """A session's first launch, accepted (jvm_start). It starts under the startup cover (package 23b) unless
        `cover` is False: then the cover program is missing, as before 23b."""
        self.runner = FakeRunner()
        if not cover:
            self.runner.cover_error = FileNotFoundError(2, 'No such file or directory')
        desktop.Persisted().save(self.paths.state_file)
        for name in (self.paths.exit_file, self.paths.runtime_file):
            if os.path.exists(name):
                os.unlink(name)
        sup = self.supervisor()
        sup.start()
        ok, reply = sup.on_jvm_start(self.jvm_request())
        self.assertTrue(ok)
        return sup, reply['launch']

    def write_start_record(self, launch, status=None, sent=(), reason='Java could not be started'):
        self.write_record(launch=launch, pid=77, ticks=None, status=status, sent=list(sent), reason=reason)

    def test_a_death_before_the_hand_off_latches_like_a_kill(self):
        # Review 2, finding 1: a SIGKILL, or an end nobody explains, between authorization and the accepted PID is
        # treated exactly as after the hand-off: latched `killed`, not counted, never restarted by itself.
        self.runner.scope = 'oom-kill'
        for case in ('java killed', 'wrapper gone', 'hand-off timeout', 'killed, from the exit record'):
            with self.subTest(case):
                sup, launch = self.authorized()
                self.runner.scope = 'oom-kill'
                if case == 'java killed':
                    sup.on_jvm_failed(launch, end(-9, 'Java ended before it was handed to AresOS'))
                elif case == 'wrapper gone':
                    sup.on_wrapper_gone(launch)
                    sup.tick()
                    self.advance(desktop.LOST_HANDOFF_WAIT - 1)
                    sup.tick()
                    self.assertEqual(sup.state, 'STARTING', 'it waits for the wrapper\'s own report')
                    self.advance(1)
                    sup.tick()
                elif case == 'hand-off timeout':
                    self.advance(desktop.HANDOFF_TIMEOUT)
                    sup.tick()
                else:
                    sup.on_wrapper_gone(launch)
                    self.write_start_record(launch, -9, reason='Java ended before it was handed to AresOS')
                    self.advance(desktop.LOST_HANDOFF_WAIT)
                    sup.tick()
                self.assertEqual((sup.state, sup.reason, sup.persisted.latched), ('RECOVERY', 'killed', True))
                self.assertEqual((self.stored()['consecutive'], self.stored()['failures']), (0, []))
                self.assertIn('its scope ended with oom-kill', sup.persisted.detail)
                self.assertEqual(self.runner.scopes_asked, [f'aresos-game-{launch}.scope'])
                self.assertEqual(self.stored()['accounted'], launch)
                self.advance(3600)
                sup.tick()
                self.assertEqual(len(self.runner.prisms), 1, 'nothing restarts by itself')

    def test_a_failed_start_is_reported_and_counted_never_left_open(self):
        # Review 1, finding 7, with review 2 finding 1: a start that failed for a stated reason is counted like a
        # crash. That includes a report on a new connection after the first broke, and the wrapper's exit record.
        # Each case without the startup cover (as before 23b) and under it (the session's first start, 23b).
        for case, covered in [(case, covered) for case in (
                'jvm_failed', 'java ended by itself', 'report after the connection broke',
                'exit record after a timeout', 'stopped by the wrapper\'s SIGTERM') for covered in (False, True)]:
            with self.subTest(case, covered=covered):
                sup, launch = self.authorized(cover=covered)
                self.assertEqual(sup.cover, covered)
                if case == 'jvm_failed':
                    sup.on_jvm_failed(launch, end(reason='Java could not be started: no such file'))
                elif case == 'java ended by itself':
                    sup.on_jvm_failed(launch, end(1, 'Java ended before it was handed to AresOS'))
                    self.assertIn('Java ended with exit code 1', sup.detail)
                elif case == 'report after the connection broke':
                    sup.on_wrapper_gone(launch)
                    self.advance(desktop.EXIT_REPORT_WAIT / 2)
                    sup.tick()
                    sup.on_jvm_failed(launch, end(143, 'lost the supervisor during the hand-off', [TERM]))
                elif case == 'exit record after a timeout':
                    self.write_start_record(launch)
                    self.advance(desktop.HANDOFF_TIMEOUT)
                    sup.tick()
                else:
                    sup.on_wrapper_gone(launch)
                    self.write_start_record(launch, -15, [TERM], 'lost the supervisor during the hand-off')
                    self.advance(desktop.LOST_HANDOFF_WAIT)
                    sup.tick()
                self.assertEqual((sup.state, sup.reason), ('STARTING', 'restarting'))
                self.assertEqual(sup.persisted.consecutive, 1)
                self.advance(desktop.BACKOFF)
                sup.tick()
                self.assertEqual(len(self.runner.prisms), 2)
                self.assertEqual(len(self.runner.helpers), 1)
                self.assertFalse(self.runner.helper_packets[0][1]['launch']['keep_foreground'])
                if covered:
                    # Under the cover nothing of his is in front, only the cover: the restarted hub takes the focus
                    # (23b review 1, finding 3).
                    self.assertTrue(sup.cover)
                    self.assertFalse(self.runner.helper_packets[-1][-1]['launch']['keep_foreground'])
                else:
                    # The automatic restart keeps an app in front (finding 11): the helper is told so.
                    self.assertTrue(self.runner.helper_packets[-1][-1]['launch']['keep_foreground'])

    def test_a_lost_hand_off_answer_after_acceptance_is_a_failed_start(self):
        # Review 2, finding 3: the supervisor accepted the JVM, but the wrapper never got the answer, so it stopped
        # Java itself. That is a failed start (counted), not the owner's quit and not a kill.
        sup = self.supervisor()
        sup.start()
        pid, _ = self.run_game(sup)
        sup.on_jvm_failed(sup.launch.id, end(-15, 'lost the supervisor during the hand-off', [TERM]))
        self.runner.processes.pop(pid)
        sup.on_jvm_gone()
        self.advance(desktop.EXIT_REPORT_WAIT)
        sup.tick()
        self.assertEqual((sup.state, sup.reason, sup.persisted.latched), ('STARTING', 'restarting', False))
        self.assertIn('lost the supervisor during the hand-off', sup.detail)
        self.assertEqual(self.stored()['consecutive'], 1)

    def test_a_sigkill_after_acceptance_with_a_lost_answer_latches(self):
        # Review 3, finding 1: the supervisor accepted the PID, its answer was lost, and Java was SIGKILLed before
        # the wrapper acted on the loss. The wrapper reports Java's own end: a kill, latched, nothing counted,
        # never restarted. The record the wrapper writes says the same.
        self.runner.scope = 'oom-kill'
        for path in ('report', 'exit record'):
            with self.subTest(path):
                self.runner = FakeRunner()
                self.runner.scope = 'oom-kill'
                desktop.Persisted().save(self.paths.state_file)
                sup = self.supervisor()
                sup.start()
                pid, _ = self.run_game(sup)
                if path == 'report':
                    sup.on_jvm_failed(sup.launch.id, end(-9, 'lost the supervisor during the hand-off'))
                else:
                    self.write_record(launch=sup.launch.id, pid=pid, ticks=pid * 7, status=-9, sent=[],
                                      reason='lost the supervisor during the hand-off')
                self.runner.processes.pop(pid)
                sup.on_jvm_gone()
                self.advance(desktop.EXIT_REPORT_WAIT)
                sup.tick()
                self.assertEqual((sup.state, sup.reason, sup.persisted.latched), ('RECOVERY', 'killed', True))
                self.assertEqual((self.stored()['consecutive'], self.stored()['failures']), (0, []))
                self.advance(3600)
                sup.tick()
                self.assertEqual(len(self.runner.prisms), 1, 'never restarted by itself')

    def test_a_late_report_still_explains_an_unexplained_start(self):
        # Review 3, finding 2: a report that arrives after the start was latched as unexplained still counts. An
        # explained end replaces the latch with one failed start; a kill stays latched, also when the wrapper itself
        # sent a SIGKILL (review 5, finding 1); an exit 0 is his quit (finding 2).
        for sent, status, expected, counted in (([TERM], 143, ('STARTING', 'restarting', False), 1),
                                                ([], 1, ('STARTING', 'restarting', False), 1),
                                                ([], 0, ('RECOVERY', 'quit', False), 0),
                                                ([], -9, ('RECOVERY', 'killed', True), 0),
                                                ([TERM, KILL], -9, ('RECOVERY', 'killed', True), 0)):
            with self.subTest(sent=sent, status=status):
                sup, launch = self.authorized()
                sup.on_wrapper_gone(launch)
                self.advance(desktop.LOST_HANDOFF_WAIT)
                sup.tick()
                self.assertEqual((sup.state, sup.reason, sup.persisted.latched), ('RECOVERY', 'killed', True))
                sup.on_jvm_failed(launch, end(status, 'lost the supervisor during the hand-off', sent))
                self.assertEqual((sup.state, sup.reason, sup.persisted.latched), expected)
                self.assertEqual(self.stored()['consecutive'], counted)
                sup.on_jvm_failed(launch, end(status, 'the same report again', sent))
                self.assertEqual(self.stored()['consecutive'], counted, 'counted once')

    def accept(self, sup, launch, pid=4001):
        """The supervisor accepts the JVM of an authorized launch."""
        self.runner.processes[pid] = (pid - 1, pid * 7, '')
        self.assertEqual(sup.on_jvm_started(pid - 1, pid, launch), (True, ''))
        return pid

    def jvm_gone(self, sup, pid):
        self.runner.processes.pop(pid)
        sup.on_jvm_gone()
        self.advance(desktop.EXIT_REPORT_WAIT)
        sup.tick()

    def test_a_sigkilled_java_never_restarts_whoever_sent_the_signal(self):
        # Review 5, finding 1: Java ignored the wrapper's SIGTERM and died of a SIGKILL. The wrapper's own SIGKILL may
        # have been delivered (sent 15, 9), or skipped because a kill from outside came first (sent 15), or nothing
        # was sent at all. The status is the same, and a SIGKILL from outside can land a moment before the wrapper's
        # own, so the outcome is the same too: latched, nothing counted, never restarted. By the report and by the
        # exit record, before and after the PID was accepted.
        for sent in ([], [TERM], [TERM, KILL]):
            for accepted in (False, True):
                for path in ('report', 'record'):
                    with self.subTest(sent=sent, accepted=accepted, path=path):
                        sup, launch = self.authorized()
                        pid = self.accept(sup, launch) if accepted else None
                        if path == 'report':
                            sup.on_jvm_failed(launch, end(-9, 'lost the supervisor during the hand-off', sent))
                        else:
                            self.write_record(launch=launch, pid=pid, ticks=pid and pid * 7, status=-9, sent=sent,
                                              reason='lost the supervisor during the hand-off')
                            sup.on_wrapper_gone(launch)
                        if accepted:
                            self.jvm_gone(sup, pid)
                        else:
                            self.advance(desktop.LOST_HANDOFF_WAIT)
                            sup.tick()
                        self.assertEqual((sup.state, sup.reason, sup.persisted.latched), ('RECOVERY', 'killed', True))
                        self.assertEqual((self.stored()['consecutive'], self.stored()['failures']), (0, []))
                        self.assertEqual('the cause is not certain' in sup.persisted.detail, KILL in sent)
                        self.advance(3600)
                        sup.tick()
                        self.assertEqual(len(self.runner.prisms), 1, 'never restarted by itself')

    def test_no_decision_hangs_on_the_signals_the_wrapper_sent(self):
        # Review 5, finding 1, by construction: Java's status alone decides. Whatever the wrapper sent (or says it
        # sent), a SIGKILL latches, an exit 0 is his quit, and anything else counts once and restarts.
        restarts, quit_, killed = ('STARTING', 'restarting', False, 1), ('RECOVERY', 'quit', False, 0), (
            'RECOVERY', 'killed', True, 0)
        expected = {None: restarts, 0: quit_, 1: restarts, 2: restarts, 143: restarts, -15: restarts, -6: restarts,
                    137: killed, -9: killed}
        for status, outcome in expected.items():
            for sent in ([], [TERM], [KILL], [TERM, KILL]):
                with self.subTest(status=status, sent=sent):
                    sup, launch = self.authorized()
                    sup.on_jvm_failed(launch, end(status, 'the supervisor refused the game', sent))
                    self.assertEqual((sup.state, sup.reason, sup.persisted.latched, sup.persisted.consecutive),
                                     outcome)

    def test_exit_zero_is_his_quit_whenever_it_comes(self):
        # Review 5, finding 2: Java exits 0 before its PID was delivered, after the supervisor refused it, or while a
        # lost hand-off is being recovered (also when the wrapper's SIGTERM went out a moment before). It is his
        # quit every time: nothing counted, never restarted.
        for case in ('before the PID was delivered', 'after a refusal', 'lost hand-off, reported',
                     'lost hand-off, from the exit record', 'lost answer after acceptance'):
            with self.subTest(case):
                sup, launch = self.authorized()
                if case == 'before the PID was delivered':
                    sup.on_jvm_failed(launch, end(0, 'Java ended before it was handed to AresOS'))
                elif case == 'after a refusal':
                    self.assertFalse(sup.on_jvm_started(4000, 4001, launch)[0], 'Java has already ended')
                    sup.on_jvm_failed(launch, end(0, 'the supervisor refused the game: the JVM is not the '
                                                     'wrapper\'s child'))
                elif case == 'lost hand-off, reported':
                    sup.on_wrapper_gone(launch)
                    self.advance(3)
                    sup.tick()
                    sup.on_jvm_failed(launch, end(0, 'lost the supervisor during the hand-off', [TERM]))
                elif case == 'lost hand-off, from the exit record':
                    sup.on_wrapper_gone(launch)
                    self.write_start_record(launch, 0, reason='lost the supervisor during the hand-off')
                    self.advance(desktop.LOST_HANDOFF_WAIT)
                    sup.tick()
                else:
                    pid = self.accept(sup, launch)
                    sup.on_jvm_failed(launch, end(0, 'lost the supervisor during the hand-off'))
                    self.jvm_gone(sup, pid)
                self.assertEqual((sup.state, sup.reason, sup.persisted.latched), ('RECOVERY', 'quit', False))
                self.assertEqual((self.stored()['consecutive'], self.stored()['failures']), (0, []))
                self.advance(3600)
                sup.tick()
                self.assertEqual(len(self.runner.prisms), 1, 'his quit never restarts')

    def reboot(self):
        """A reboot: the runtime folder, and with it the session, is gone; the state folder stays."""
        shutil.rmtree(self.paths.runtime)
        os.makedirs(self.paths.runtime)
        self.runner = FakeRunner()
        sup = self.supervisor()
        sup.start()
        return sup

    def unresolved(self):
        """A start latched as unexplained: (supervisor, launch)."""
        sup, launch = self.authorized()
        sup.on_wrapper_gone(launch)
        self.advance(desktop.LOST_HANDOFF_WAIT)
        sup.tick()
        self.assertEqual((sup.state, sup.reason, self.stored()['unresolved']['launch']),
                         ('RECOVERY', 'killed', launch))
        return sup, launch

    def test_an_explanation_written_before_a_reboot_is_applied_after_it(self):
        # Review 5, finding 3: an end is latched as unexplained, the supervisor stops, the wrapper writes its
        # explanation and cannot deliver it, and the machine reboots. The explanation is kept where a reboot
        # leaves it, so the next session reconciles it exactly once: a crash is counted, a kill stays latched, and
        # his quit of the old session does not keep the new session's hub closed.
        for status, sent, latched, counted in ((1, [], False, 1), (143, [TERM], False, 1), (0, [], False, 0),
                                               (-9, [], True, 0), (-9, [TERM, KILL], True, 0)):
            with self.subTest(status=status, sent=sent):
                sup, launch = self.unresolved()
                self.write_record(launch=launch, session=sup.instance, pid=77, ticks=None, status=status, sent=sent,
                                  reason='lost the supervisor during the hand-off')
                again = self.reboot()
                self.assertNotEqual(again.instance, sup.instance, 'a new session')
                if latched:
                    self.assertEqual((again.state, again.reason, again.persisted.latched),
                                     ('RECOVERY', 'killed', True))
                    self.assertEqual(self.runner.prisms, [])
                else:
                    self.assertEqual((again.state, again.reason, again.persisted.latched), ('STARTING', None, False))
                    self.assertEqual(len(self.runner.prisms), 1, 'the new session starts its hub')
                self.assertEqual((self.stored()['consecutive'], len(self.stored()['failures'])), (counted, counted))
                self.assertIsNone(self.stored()['unresolved'])
                # Exactly once: another supervisor start reads the same record and counts nothing again.
                third = self.supervisor()
                third.start()
                self.assertEqual(self.stored()['consecutive'], counted)
                self.assertEqual(third.persisted.latched, latched)

    def test_a_reboot_keeps_a_latch_nothing_explains(self):
        # The other side of finding 3: without an explanation the latch survives the reboot (JUDGMENT-CALL 12), and
        # a record of another launch explains nothing.
        for record in (None, 'another launch'):
            with self.subTest(record=record):
                sup, launch = self.unresolved()
                if record:
                    self.write_record(launch='0123456789ab', session=sup.instance, pid=77, status=1, sent=[],
                                      reason='lost the supervisor during the hand-off')
                again = self.reboot()
                self.assertEqual((again.state, again.reason, again.persisted.latched), ('RECOVERY', 'killed', True))
                self.assertEqual(self.runner.prisms, [])
                self.assertEqual(self.stored()['unresolved']['launch'], launch)
                self.assertEqual(self.stored()['consecutive'], 0)

    def test_an_explanation_found_after_the_new_session_started_still_starts_the_hub(self):
        # Finding 3, the rare order: the new session's supervisor finds no record at its start, so the latch holds
        # and recovery shows; the record turns up afterwards. The old launch is settled once and the hub starts:
        # nothing waits for the old session's backoff or quit.
        for status, counted in ((1, 1), (0, 0)):
            with self.subTest(status=status):
                sup, launch = self.unresolved()
                again = self.reboot()
                self.assertEqual((again.state, again.reason, again.persisted.latched), ('RECOVERY', 'killed', True))
                self.write_record(launch=launch, session=sup.instance, pid=77, ticks=None, status=status, sent=[],
                                  reason='lost the supervisor during the hand-off')
                self.advance(desktop.UNRESOLVED_CHECK)
                again.tick()
                self.assertEqual((again.state, again.reason, again.persisted.latched), ('STARTING', None, False))
                self.assertEqual(len(self.runner.prisms), 1, 'the new session starts its hub')
                self.assertEqual((self.stored()['consecutive'], self.stored()['unresolved']), (counted, None))
                self.advance(3600)
                again.tick()
                self.assertEqual(len(self.runner.prisms), 1, 'and starts it once')

    def test_his_quit_holds_in_its_own_session_only(self):
        # Finding 3's other half: the same explanation (exit 0) read by a restarted supervisor of the same session
        # keeps the hub closed until his retry; read after a reboot it does not (the test above).
        sup, launch = self.unresolved()
        self.write_record(launch=launch, session=sup.instance, pid=77, ticks=None, status=0, sent=[],
                          reason='lost the supervisor during the hand-off')
        again = self.supervisor()
        again.start()
        self.assertEqual(again.instance, sup.instance)
        self.assertEqual((again.state, again.reason, again.persisted.latched), ('RECOVERY', 'quit', False))
        self.assertEqual(len(self.runner.prisms), 1, 'nothing starts after his quit')

    def test_an_unresolved_end_survives_a_supervisor_restart(self):
        # Review 4, finding 2: the supervisor latched an unexplained end, then restarted before the explanation came.
        for explanation, expected, counted in (('report', ('STARTING', 'restarting', False), 1),
                                               ('record', ('STARTING', 'restarting', False), 1),
                                               ('kill report', ('RECOVERY', 'killed', True), 0)):
            with self.subTest(explanation):
                sup, launch = self.authorized()
                sup.on_wrapper_gone(launch)
                self.advance(desktop.LOST_HANDOFF_WAIT)
                sup.tick()
                self.assertEqual(self.stored()['unresolved']['launch'], launch)
                if explanation == 'record':
                    self.write_start_record(launch, -15, [TERM], 'lost the supervisor')
                again = self.supervisor()
                again.start()
                if explanation == 'report':
                    again.on_jvm_failed(launch, end(-15, 'lost the supervisor', [TERM]))
                elif explanation == 'kill report':
                    again.on_jvm_failed(launch, end(-9, 'lost the supervisor'))
                self.assertEqual((again.state, again.reason, again.persisted.latched), expected)
                self.assertEqual(self.stored()['consecutive'], counted)
                self.assertIsNone(self.stored()['unresolved'])
                # Exactly once: the same explanation again, or a third supervisor, changes nothing.
                again.on_jvm_failed(launch, end(-15, 'lost the supervisor', [TERM]))
                third = self.supervisor()
                third.start()
                self.assertEqual(self.stored()['consecutive'], counted)

    def test_a_loss_late_in_the_authorization_window_gets_the_whole_wait(self):
        # Review 4, finding 3: the hand-off breaks 25 s after authorization; the wrapper still has its full
        # stop-and-report window from that moment, past the 30 s authorization limit.
        sup, launch = self.authorized()
        self.advance(25)
        sup.tick()
        sup.on_wrapper_gone(launch)
        self.advance(desktop.HANDOFF_TIMEOUT - 25 + 1)
        sup.tick()
        self.assertEqual((sup.state, sup.persisted.latched), ('STARTING', False), 'not cut at 30 s')
        self.advance(desktop.LOST_HANDOFF_WAIT - (desktop.HANDOFF_TIMEOUT - 25 + 1) - 1)
        sup.tick()
        self.assertFalse(sup.persisted.latched)
        sup.on_jvm_failed(launch, end(-15, 'lost the supervisor', [TERM]))
        self.assertEqual((sup.state, sup.reason, self.stored()['consecutive']), ('STARTING', 'restarting', 1))

    def test_the_wait_for_a_lost_hand_off_covers_the_wrappers_stop(self):
        # Review 3, finding 2: the supervisor waits at least as long as the wrapper may take to stop Java (SIGTERM,
        # then SIGKILL after STOP_WAIT) and report on a new connection.
        self.assertEqual((wrapper.STOP_WAIT, wrapper.REPORT_TIMEOUT),
                         (desktop.WRAPPER_STOP_WAIT, desktop.WRAPPER_REPORT_TIMEOUT))
        self.assertGreater(desktop.LOST_HANDOFF_WAIT, wrapper.STOP_WAIT + wrapper.REPORT_TIMEOUT)
        self.assertLess(desktop.LOST_HANDOFF_WAIT, desktop.HANDOFF_TIMEOUT)

    def test_a_gap_in_sampling_starts_the_clear_minute_again(self):
        # Review 3, finding 3: time nobody sampled is unknown, not clear.
        sup = self.supervisor()
        sup.start()
        pid, _ = self.in_world(sup)
        self.end_game(sup, pid, -9)
        self.pass_time(sup, 10, 0.0)
        self.advance(70)  # the supervisor was stalled: no sampling ticks
        self.runner.pressure = 0.0
        ok, text = sup.retry()
        self.assertFalse(ok)
        self.assertIn('free for 0 of the 60 seconds', text)
        self.pass_time(sup, 60, 0.0)
        self.assertTrue(sup.retry()[0])

    def test_lost_heartbeats_show_without_touching_the_game(self):
        # Review 1, finding 10.
        sup = self.supervisor()
        sup.start()
        pid, _ = self.in_world(sup)
        self.advance(desktop.HEARTBEAT_GAP)
        sup.tick()
        self.assertEqual((sup.state, sup.reason, sup.persisted.latched), ('RECOVERY', 'unready', False))
        self.assertFalse(sup.launch.ready)
        self.assertIn('stopped reporting', self.runner.views[-1])
        self.assertIn(pid, self.runner.processes)
        self.heartbeat(sup)
        self.assertEqual(sup.state, 'IN_WORLD')

    def test_a_helper_with_repeated_failures_after_the_hub_was_ready_shows_until_ready(self):
        sup = self.supervisor()
        sup.start()
        pid, _ = self.in_world(sup)
        for attempt in range(desktop.HELPER_BUDGET[0]):
            self.runner.helper_alive = False
            sup.on_helper_exit(1)
            if attempt < desktop.HELPER_BUDGET[0] - 1:
                self.advance(desktop.HELPER_RESTART)
                sup.tick()
        self.assertEqual((sup.state, sup.reason), ('RECOVERY', 'helper'))
        self.assertFalse(sup.launch.ready)
        self.assertIn(pid, self.runner.processes)
        self.advance(desktop.HELPER_SLOW_RESTART)
        sup.tick()
        self.ready(sup)
        self.assertEqual(sup.state, 'IN_WORLD')

    def test_a_damaged_hub_is_never_declared_ready(self):
        # Review 1, finding 2: the mod reports the marked world, but its home data is gone: not IN_WORLD.
        sup = self.supervisor()
        sup.start()
        pid, _ = self.run_game(sup)
        os.unlink(os.path.join(self.paths.worlds, 'AresHub/data/aresos/nether_home.dat'))
        self.ready(sup)
        self.assertEqual((sup.state, sup.reason, sup.persisted.latched), ('RECOVERY', 'world_damaged', True))
        self.assertFalse(sup.launch.ready)
        self.assertIn(pid, self.runner.processes)

    def test_malformed_exact_home_data_is_refused_before_the_start_and_at_readiness(self):
        # Review 2, finding 5, through both gates: the preflight and the readiness report.
        home = saved({**HOME['data'][1], 'home': (COMPOUND, {
            'dimension': (STRING, 'minecraft:the nether'), 'position': (LIST, (DOUBLE, [1.5, 64.0, 2.5])),
            'yaw': (FLOAT, 0.0), 'pitch': (FLOAT, math.nan)})})
        shutil.rmtree(self.paths.worlds)
        world = make_world(self.paths, self.lock, home=home)
        sup = self.supervisor()
        sup.start()
        self.assertEqual((sup.state, sup.reason), ('RECOVERY', 'world_damaged'))
        self.assertIn('home dimension is not a valid identifier', sup.detail)
        shutil.rmtree(world)
        make_world(self.paths, self.lock)
        desktop.Persisted().save(self.paths.state_file)
        sup = self.supervisor()
        sup.start()
        pid, _ = self.run_game(sup)
        (world / 'data/aresos/nether_home.dat').write_bytes(nbt_file(home))
        self.ready(sup)
        self.assertEqual((sup.state, sup.reason, sup.persisted.latched), ('RECOVERY', 'world_damaged', True))
        self.assertFalse(sup.launch.ready)
        self.assertIn(pid, self.runner.processes)


class ModelOS:
    """The wrapper module's `os` while the model runs: the wrapper's real send() looks at the model's Java (waitid)
    and signals it (kill) through this; everything else is the real os."""

    def __init__(self):
        self.run = None

    def __getattr__(self, name):
        return getattr(os, name)

    def waitid(self, idtype, pid, options):
        assert (idtype, pid) == (os.P_PID, HandOffRun.PID), 'the wrapper looks at its own child only'
        assert options == os.WEXITED | os.WNOHANG | os.WNOWAIT, 'looking at Java never reaps it and never blocks'
        return self.run.wrapper_looks()

    def kill(self, pid, signum):
        assert pid == HandOffRun.PID
        self.run.wrapper_signals(signum)


class HandOffRun:
    """One order of events around a launch's hand-off and end. The real supervisor (fake clock and runner) is
    talked to through the real Loop.handle, in JSON lines as the wrapper sends them. The wrapper's steps are its
    real send(), end_report() and write_exit(). The model plays Java, the connection, the clock and the order, and
    keeps its own ledger of what really happened: how Java ended, who ended it, and what the wrapper wrote down.

    The supervisor
      P  handles jvm_started, and the wrapper gets the answer     H  handles jvm_started; the answer never arrives
      B  its end of the connection drops (it sees the wrapper go)  R  restarts
      T  40 s pass in 5 s steps (every deadline)                   Z  the machine reboots: every process is gone,
                                                                      the runtime folder is cleared, a new session
    Java
      q  exits 0 (his quit)        c  exits 1 (a crash)        k  is SIGKILLed from outside
    The wrapper, one step at a time (review 5, finding 4)
      O  its wait for the answer times out after 10 s; the supervisor sees nothing
      S  it stops Java: one look, SIGTERM, and Java exits 143     s  the same, and Java ignores the SIGTERM
      r  the same, and a SIGKILL from outside lands right after the look
      E  the stop window (10 s) has passed: one look, SIGKILL     e  the same, and a SIGKILL from outside lands
                                                                      right after the look
      F  it has waited for Java and writes its exit record        N  it reports to the supervisor running now, and
      X  it dies (Java dies with it)                                 exits
    """
    PID, WRAPPER, TICKS = 5001, 5000, 35007
    ASK_TIMEOUT = 10.0  # the wrapper's socket timeout (aresos-desktop-java, class Supervisor)
    BEFORE_RECORD = ('waiting', 'stopping', 'window', 'ending')
    LOST, REFUSED, EARLY = ('lost the supervisor during the hand-off', 'the supervisor refused the game',
                            'Java ended before it was handed to AresOS')

    def __init__(self, test, delay=0):
        self.test = test
        test.reset_run()
        test.model_os.run = self
        self.runner = test.runner
        self.sup = test.supervisor()
        self.sup.start()
        self.peer, self.peer_sup = desktop.Peer(None, self.WRAPPER, os.getuid()), self.sup
        reply = self.ask(self.peer, dict(test.jvm_request(), op='jvm_start', pid=self.WRAPPER))
        assert reply['ok'], reply
        self.launch, self.session, self.record_path = reply['launch'], reply['session'], reply['record']
        self.runner.processes[self.PID] = (self.WRAPPER, self.TICKS,
                                           f'0::/user.slice/user@1001.service/aresos.slice/{reply["unit"]}\n')
        self.java = types.SimpleNamespace(pid=self.PID, returncode=None)  # as the wrapper's send() sees its child
        # The ledger: Java, its wrapper, and the connection, as they really are.
        self.java_alive, self.java_status, self.java_cause = True, None, None
        self.wrapper, self.reason, self.sent, self.variant = 'waiting', None, [], None
        self.conn, self.handled = 'open', False
        self.facts = self.message = None  # what the wrapper wrote into its exit record, and its report
        self.rebooted = None  # the supervisor's state right before a reboot
        self.restarted = False  # the supervisor was restarted (R)
        # What the supervisor did, looked at only to know which of its own deadline rules applies.
        self.accepted, self.loss_at, self.latched_before_loss = False, None, False
        self.lock()
        if delay:
            test.advance(delay)
            self.sup.tick()

    # -- talking to the supervisor as the wrapper does

    def ask(self, peer, message):
        return desktop.Loop.handle(types.SimpleNamespace(supervisor=self.sup), peer, json.dumps(message).encode())

    def handle_started(self):
        self.handled = True
        answer = self.ask(self.peer, {'op': 'jvm_started', 'pid': self.PID})
        self.accepted = self.accepted or answer['ok']
        return answer

    def lock(self):
        # The wrapper holds the desktop lock, and Java inherits it.
        self.runner.lock_held = self.wrapper not in ('done', 'dead') or self.java_alive

    # -- Java

    def java_ends(self, status, cause):
        self.java_alive, self.java_status, self.java_cause = False, status, cause
        self.runner.processes.pop(self.PID, None)
        if self.sup.launch is not None and self.sup.launch.jvm_pid == self.PID:
            self.sup.on_jvm_gone()  # the pidfd of a JVM this supervisor watches
        self.lock()

    def wrapper_looks(self):
        """The wrapper's look at Java in send() (waitid without reaping): None while Java runs."""
        if not self.java_alive:
            return types.SimpleNamespace(si_pid=self.PID)
        if self.variant in ('r', 'e'):
            self.java_ends(-9, 'outside')  # right after the look: the wrapper saw Java running
        return None

    def wrapper_signals(self, signum):
        """The wrapper's kill(): the kernel takes a signal for a Java that has ended too (a zombie)."""
        if not self.java_alive:
            return
        if signum == signal.SIGKILL:
            self.java_ends(-9, 'wrapper')
        elif signum == signal.SIGTERM and self.variant == 'S':
            self.java_ends(128 + TERM, 'wrapper')  # the JVM's exit status after SIGTERM

    # -- the events

    def P(self):
        answer = self.handle_started()
        if answer['ok']:
            self.wrapper = 'game'
        else:
            self.wrapper, self.reason = 'stopping', self.REFUSED + ': ' + answer['message']

    def H(self):
        self.handle_started()

    def lost(self):
        """A supervisor learns that the hand-off of a start it has not accepted is lost, while the wrapper is alive
        and has not written its record: from now on the wrapper has the whole stop-and-report window, and no
        supervisor may latch the start as unexplained before it ends (one deadline rule, review 4)."""
        if self.loss_at is None and not self.accepted and self.wrapper in self.BEFORE_RECORD:
            self.loss_at = self.test.now[0]
            # A latch from before the loss (30 s without any report) is the authorization limit, not this rule.
            self.latched_before_loss = self.sup.persisted.latched

    def give_up(self):
        if self.wrapper == 'waiting':
            self.wrapper, self.reason = 'stopping', self.LOST

    def B(self):
        self.lost()
        self.conn = 'broken'
        if self.peer_sup is self.sup:
            self.sup.on_wrapper_gone(self.peer.launch)
        self.give_up()

    def O(self):
        self.pass_time(self.ASK_TIMEOUT)
        self.conn = 'abandoned'
        self.give_up()

    def R(self):
        self.lost()
        self.conn = 'broken'
        self.give_up()
        self.restarted = True
        self.sup = self.test.supervisor()
        self.sup.start()

    def q(self):
        self.java_ends(0, 'itself')

    def c(self):
        self.java_ends(1, 'itself')

    def k(self):
        self.java_ends(-9, 'outside')

    def X(self):
        self.wrapper = 'dead'
        if self.java_alive:
            self.java_ends(-9, 'orphaned')  # PR_SET_PDEATHSIG
        if self.conn != 'broken':
            self.conn = 'broken'
            if self.peer_sup is self.sup:
                self.sup.on_wrapper_gone(self.peer.launch)
        self.lock()

    def send(self, signum):
        """The wrapper's real send(). A signal counts as sent exactly when Java had not ended at the wrapper's
        look: a skipped send is never noted (review 5, finding 1)."""
        running, before = self.java_alive, list(self.sent)
        confirmed = wrapper.send(self.java, signum, self.sent)
        assert (confirmed, self.sent) == (running, before + [int(signum)] * running), (
            'a signal was noted that no running Java took', int(signum), running, self.sent)

    def stop_term(self):
        self.send(signal.SIGTERM)
        self.wrapper = 'window' if self.java_alive else 'ending'

    def stop_kill(self):
        self.pass_time(wrapper.STOP_WAIT)
        self.send(signal.SIGKILL)
        assert not self.java_alive
        self.wrapper = 'ending'

    S = s = r = stop_term
    E = e = stop_kill

    def F(self):
        early = self.wrapper == 'waiting'
        reason = self.EARLY if early else self.reason
        self.facts, self.message = wrapper.end_report(self.launch, self.session, reason, self.java_status, self.PID,
                                                      None if early else self.TICKS, self.sent)
        wrapper.write_exit(self.record_path, self.facts)
        self.wrapper = 'recorded'

    def N(self):
        if self.conn != 'broken' and self.peer_sup is self.sup:
            if not self.handled:
                self.handle_started()  # on that connection its jvm_started comes first
            self.ask(self.peer, self.message)
            self.sup.on_wrapper_gone(self.peer.launch)  # the connection closes as the wrapper exits
        else:
            self.ask(desktop.Peer(None, self.WRAPPER, os.getuid()), self.message)  # a new connection
        self.conn, self.wrapper = 'broken', 'done'
        self.lock()

    def T(self):
        self.pass_time(40)

    def Z(self):
        persisted = self.sup.persisted
        self.rebooted = dict(latched=persisted.latched, counted=persisted.consecutive, truth=self.truth())
        if self.java_alive:
            self.java_alive, self.java_cause = False, 'reboot'
        self.wrapper, self.conn = 'dead', 'broken'
        shutil.rmtree(self.test.paths.runtime)
        os.makedirs(self.test.paths.runtime)
        self.runner = self.test.runner = FakeRunner()
        self.sup = self.test.supervisor()
        self.sup.start()

    def enabled(self):
        """The events that can happen next, by the model's own state."""
        events = []
        if self.wrapper == 'waiting' and self.conn == 'open':
            events += ['B', 'O'] + ([] if self.handled else ['P'])
        if not self.handled and (self.wrapper == 'waiting' or self.conn == 'abandoned') and self.wrapper not in (
                'done', 'dead'):
            events.append('H')
        if self.java_alive:
            events += ['q', 'c', 'k']
        if self.wrapper == 'stopping':
            events += ['S', 's', 'r'] if self.java_alive else ['S']
        if self.wrapper == 'window' and self.java_alive:
            events += ['E', 'e']
        if not self.java_alive and (self.wrapper in ('game', 'window', 'ending')
                                    or (self.wrapper == 'waiting' and not self.handled)):
            events.append('F')
        if self.wrapper == 'recorded':
            events.append('N')
        if self.wrapper not in ('done', 'dead'):
            events.append('X')
        return events

    # -- time and the invariants that hold at every moment

    def pass_time(self, seconds):
        for _ in range(int(seconds // 5)):
            self.test.advance(5)
            self.sup.tick()
            self.check()

    def play(self, order):
        self.check()
        for event in order:
            self.variant = event
            getattr(self, event)()
            self.check()

    def settle(self):
        self.pass_time(120)

    def truth(self):
        """How the launch really ended, from the ledger alone: what ended Java, and whether its wrapper wrote that
        down. Only `crash` may ever be counted or restarted (JUDGMENT-CALL 10): Java ended by itself or by the
        wrapper's SIGTERM, with a status that is neither 0 nor a SIGKILL, and the wrapper recorded it."""
        if self.java_alive:
            return 'running'
        if self.facts is None:
            return 'unwitnessed'  # an uncertain end: nobody wrote down how Java ended
        assert self.facts['status'] == self.java_status
        if self.java_status == -9:
            assert self.java_cause in ('outside', 'wrapper'), self.java_cause
            return 'killed'  # from outside, or the wrapper's own: the status cannot tell which
        if self.java_cause == 'itself' and self.java_status == 0:
            return 'quit'
        assert (self.java_cause, self.java_status) in (('itself', 1), ('wrapper', 128 + TERM))
        return 'crash'

    def check(self):
        persisted = self.sup.persisted
        counted = (persisted.consecutive, len(persisted.failures))
        assert counted in ((0, 0), (1, 1)), ('counted twice', counted)
        starts = len(self.runner.prisms)
        if self.rebooted is None:
            # An end that is not certain to be an ordinary crash is never counted and never restarts. A certain
            # crash restarts once; a restarted supervisor that finds that new start without a game begins it again.
            assert starts <= (3 if self.restarted else 2), ('restarted more than once', starts)
            if counted != (0, 0) or starts > 1:
                assert self.truth() == 'crash', ('counted or restarted an end that is not a certain crash',
                                                 self.truth(), counted, starts)
            if (self.loss_at is not None and not self.latched_before_loss and self.wrapper in self.BEFORE_RECORD
                    and self.test.now[0] - self.loss_at < desktop.LOST_HANDOFF_WAIT):
                assert not (persisted.latched and persisted.reason == 'killed'), (
                    'latched while the wrapper may still be stopping Java', self.test.now[0] - self.loss_at)
        else:
            assert starts in (0, 1), ('the new session started the hub more than once', starts)
            if counted != (0, 0):
                assert self.rebooted['truth'] == 'crash', ('counted after a reboot', self.rebooted)

    def check_settled(self):
        """After every deadline has passed, in the session of the launch."""
        truth, persisted = self.truth(), self.sup.persisted
        outcome = dict(latched=persisted.reason if persisted.latched else None, counted=persisted.consecutive,
                       restarts=len(self.runner.prisms) - 1)
        if truth == 'crash':
            # Counted exactly once, and nothing stays latched when a full explanation exists. (The restart itself
            # waits while a wrapper that has not exited holds the desktop lock.)
            expected = dict(latched=None, counted=1, restarts=outcome['restarts'])
        elif truth == 'quit':
            expected = dict(latched=None, counted=0, restarts=0)
        elif truth in ('killed', 'unwitnessed'):
            expected = dict(latched='killed', counted=0, restarts=0)
        else:
            expected = dict(latched=outcome['latched'], counted=0, restarts=0)
        assert outcome == expected, (truth, outcome, expected)

    def check_rebooted(self):
        """After a reboot and every deadline of the new session. A latch outlives the reboot unless the wrapper
        wrote down an end that explains it (then it is reconciled exactly once); a crash the old session's
        supervisor knew of or had latched is counted once; and the new session starts its hub unless latched: his
        quit of the old session never keeps it closed."""
        before, persisted = self.rebooted, self.sup.persisted
        explained = before['truth'] in ('crash', 'quit')
        latched = before['latched'] and not explained
        counted = 1 if before['truth'] == 'crash' and (before['counted'] or before['latched']) else 0
        outcome = (persisted.latched, persisted.consecutive, len(self.runner.prisms))
        assert outcome == (latched, counted, 0 if latched else 1), (before, outcome)


class HandOffModelTest(Base):
    """Reviews 4 and 5: the hand-off and the end of a launch, checked over every order of events (HandOffRun), each
    with and without a reboot right after it. The expected outcome comes from the model's own ledger."""

    def setUp(self):
        super().setUp()
        desktop.provision(self.paths, self.lock)
        make_world(self.paths, self.lock)
        # The model is about the hand-off: the image's inputs, the instance and the world are taken as valid here
        # (other tests cover them), which keeps the many runs fast.
        for name, value in (('validate', lambda sup, inputs=True: (None, 'hub')),
                            ('preflight', lambda sup: (None, 'hub'))):
            patch = mock.patch.object(desktop.Supervisor, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        # Durability is not what this test is about: the state files are written without fsync here.
        patch = mock.patch.object(desktop.os, 'fsync', lambda fd: None)
        patch.start()
        self.addCleanup(patch.stop)
        self.model_os = ModelOS()
        patch = mock.patch.object(wrapper, 'os', self.model_os)
        patch.start()
        self.addCleanup(patch.stop)

    def reset_run(self):
        for name in (self.paths.state_file, self.paths.runtime_file, self.paths.exit_file):
            if os.path.exists(name):
                os.unlink(name)
        self.runner = FakeRunner()

    def explore(self, delay, seen, failures):
        """Every order of events that can happen, each played from the start on a fresh run and checked: once left
        to settle in its session, once with a reboot right after it. `seen` counts what the orders reached."""
        todo = ['']
        while todo:
            order = todo.pop()
            seen['orders'] += 1
            played = order
            try:
                run = HandOffRun(self, delay)
                run.play(order)
                events = run.enabled()
                if 'R' not in order:
                    events.append('R')
                if 'T' not in order:
                    events.append('T')
                todo.extend(order + event for event in events)
                run.settle()
                run.check_settled()
                seen[run.truth()] += 1
                seen['restarted after a crash'] += len(self.runner.prisms) > 1
                played = order + 'Z'
                run = HandOffRun(self, delay)
                run.play(played)
                run.settle()
                run.check_rebooted()
                before = run.rebooted
                if before['latched']:
                    seen['latch kept over a reboot' if run.sup.persisted.latched else
                         f'{before["truth"]} reconciled after a reboot'] += 1
            except AssertionError as error:
                # An order that breaks an invariant is not extended: its longer orders would only repeat it.
                failures.append(f'after {delay} s, {played}: {error}')

    def test_every_order_keeps_the_invariants(self):
        seen, failures = collections.Counter(), []
        for delay in (0, 25):
            self.explore(delay, seen, failures)
        if os.environ.get('ARESOS_MODEL_REPORT'):
            print(f'model: {len(failures)} failing; {dict(seen)}', file=sys.stderr)
        if failures:
            self.fail(f'{len(failures)} of {seen["orders"]} orders fail; the shortest:\n  '
                      + '\n  '.join(sorted(failures, key=lambda text: len(text.split(':')[0]))[:12]))
        # The model reaches every kind of end, the restart, and both sides of a reboot (so it cannot pass by
        # having lost its orders).
        self.assertGreater(seen['orders'], 40000)
        for kind in ('running', 'unwitnessed', 'killed', 'quit', 'crash', 'restarted after a crash',
                     'latch kept over a reboot', 'crash reconciled after a reboot', 'quit reconciled after a reboot'):
            self.assertGreater(seen[kind], 100, kind)


class RecoveryReasonsTest(Base):
    def test_a_missing_hub_that_existed_is_recovery_never_a_new_world(self):
        desktop.Persisted(hub_seen=True).save(self.paths.state_file)
        sup = self.supervisor()
        sup.start()
        self.assertEqual((sup.state, sup.reason), ('RECOVERY', 'world_missing'))
        self.assertEqual(self.runner.prisms, [])
        self.assertIn('never creates a replacement', self.runner.views[-1])
        self.assertIn('To start a new hub instead:  aresos-desktop forget-hub  then  retry', self.runner.views[-1])
        self.assertTrue(self.stored()['latched'])
        sup.retry()
        self.assertEqual(sup.reason, 'world_missing')
        ok, text = sup.forget_hub()
        self.assertTrue(ok)
        self.assertEqual(text, 'The next start makes a fresh flat home by itself. Type retry.')
        sup.retry()
        self.assertEqual(sup.state, 'SETUP')
        self.assertNotIn('--world', self.runner.prisms[-1][0])

    def test_forget_hub_refuses_while_the_hub_exists(self):
        make_world(self.paths, self.lock)
        sup = self.supervisor()
        sup.start()
        ok, text = sup.forget_hub()
        self.assertFalse(ok)
        self.assertIn('still exists', text)

    def test_a_damaged_hub_is_left_alone(self):
        world = make_world(self.paths, self.lock)
        (world / 'level.dat').write_bytes(b'garbage')
        before = sorted((p, p.read_bytes()) for p in world.rglob('*') if p.is_file())
        sup = self.supervisor()
        sup.start()
        self.assertEqual((sup.state, sup.reason), ('RECOVERY', 'world_damaged'))
        self.assertEqual(sorted((p, p.read_bytes()) for p in world.rglob('*') if p.is_file()), before)
        self.assertEqual(self.runner.prisms, [])

    def test_an_input_pin_mismatch_stops_before_anything_is_created(self):
        (pathlib.Path(self.paths.share) / 'libraries/fabric-loader-0.19.5.jar').write_bytes(b'tampered')
        sup = self.supervisor()
        sup.start()
        self.assertEqual((sup.state, sup.reason), ('RECOVERY', 'inputs'))
        self.assertIn('fabric-loader-0.19.5.jar does not match its pinned SHA-256', self.runner.views[-1])
        self.assertIn(desktop.PINS_REPAIR, self.stored()['detail'])
        self.assertEqual(self.runner.views[-1].count(desktop.PINS_REPAIR), 1)
        self.assertFalse(os.path.exists(self.paths.instances))
        self.assertEqual(self.runner.prisms, [])
        self.assertEqual(len(self.runner.helpers), 1)
        self.assertTrue(self.runner.helper_packets[0][0]['launch'] is None)

    def test_a_changed_instance_stops_into_recovery_and_is_not_touched(self):
        desktop.provision(self.paths, self.lock)
        cfg = pathlib.Path(self.paths.instance('AresDesktop')) / 'instance.cfg'
        cfg.write_text(cfg.read_text().replace('JavaPath=/usr/lib/jvm/java-25-openjdk/bin/java', 'JavaPath=/x/java'))
        before = cfg.read_bytes()
        sup = self.supervisor()
        sup.start()
        self.assertEqual((sup.state, sup.reason), ('RECOVERY', 'instance'))
        self.assertIn('aresos-desktop reset-instance', self.runner.views[-1])
        self.assertEqual(cfg.read_bytes(), before)

    def test_an_unreadable_state_file_stops_into_recovery(self):
        os.makedirs(self.paths.state_dir)
        pathlib.Path(self.paths.state_file).write_text('not json')
        sup = self.supervisor()
        sup.start()
        self.assertEqual((sup.state, sup.reason), ('RECOVERY', 'state'))
        sup.retry()
        self.assertEqual(sup.state, 'SETUP')


class ViewTokenTest(Base):
    def test_the_token_is_minted_once_across_retry_game_start_and_helper_recycle(self):
        desktop.Persisted(latched=True, reason='state').save(self.paths.state_file)
        sup = self.supervisor()
        with mock.patch.object(desktop.secrets, 'token_urlsafe', wraps=desktop.secrets.token_urlsafe) as mint:
            sup.start()
            self.assertIsNone(sup.launch)
            token = sup.read_runtime()['view_token']
            self.assertTrue(bool(desktop.VIEW_TOKEN.fullmatch(token)))
            self.assertTrue(self.runner.helpers[0][1]['ARESOS_VIEW_TOKEN'] == token)
            self.assertTrue(sup.retry()[0])
            self.assertTrue(sup.read_runtime()['view_token'] == token)
            self.assertFalse('ARESOS_VIEW_TOKEN' in self.runner.prisms[-1][1])
            _, env = self.run_game(sup)
            self.assertFalse('ARESOS_VIEW_TOKEN' in env)
            self.assertTrue(sup.read_runtime()['view_token'] == token)

            self.runner.ack_helper = False
            self.advance(desktop.HELPER_BEAT)
            sup.tick()
            self.advance(desktop.HELPER_SILENT)
            sup.tick()
            self.assertEqual(self.runner.stops, 1)
            self.runner.ack_helper = True
            self.advance(desktop.HELPER_RESTART)
            sup.tick()
            self.assertEqual(len(self.runner.helpers), 2)
            self.assertTrue(self.runner.helpers[1][1]['ARESOS_VIEW_TOKEN'] == token)
            self.assertTrue(sup.read_runtime()['view_token'] == token)
        self.assertEqual([call for call in mint.call_args_list if call.args == (32,)], [mock.call(32)])

    def test_first_runtime_write_keeps_all_adoption_fields_before_starting_the_helper(self):
        sup = self.supervisor()
        path = pathlib.Path(self.paths.runtime_file)
        nonce = desktop.new_token()
        prior = dict(launch='old-launch', mode='hub', automatic=True, accepted=True, reported=True, failed=False,
                     jvm_pid=99, jvm_ticks=42, nonce=nonce, future_field={'saved': True})
        desktop.write_atomic(self.paths.runtime_file, json.dumps(prior), 0o600)
        self.runner.processes[99] = (98, 42, '')
        start_helper = self.runner.start_helper

        def check_before_start(instance, env):
            data = sup.read_runtime()
            self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
            self.assertEqual(data.pop('instance'), instance)
            self.assertTrue(data.pop('view_token') == env['ARESOS_VIEW_TOKEN'])
            self.assertTrue(data == prior, 'the first write changed fields needed for adoption')
            self.assertEqual(self.runner.watched, [99])
            start_helper(instance, env)

        with mock.patch.object(self.runner, 'start_helper', side_effect=check_before_start):
            sup.start()
        self.assertTrue(sup.launch.adopted)
        self.assertEqual(self.runner.prisms, [])
        self.assertTrue(sup.read_runtime()['nonce'] == nonce)

    def test_restart_replaces_only_missing_or_malformed_tokens_without_changing_instance(self):
        path = pathlib.Path(self.paths.runtime_file)
        valid = desktop.secrets.token_urlsafe(32)
        nonce = desktop.new_token()
        for label, fields, mode, replaced in (
                ('missing', {}, 0o600, True), ('null', {'view_token': None}, 0o600, True),
                ('number', {'view_token': 42}, 0o600, True), ('wrong length', {'view_token': nonce}, 0o600, True),
                ('wrong character', {'view_token': valid[:-1] + '!'}, 0o600, True),
                ('valid', {'view_token': valid}, 0o600, False),
                ('incorrect mode', {'view_token': valid}, 0o644, False)):
            with self.subTest(case=label):
                self.runner = FakeRunner()
                self.runner.processes[99] = (98, 42, '')
                sup = self.supervisor(environ={'ARESOS_VIEW_TOKEN': valid})
                stored = dict(instance='desk-old', launch='old-launch', mode='hub', nonce=nonce,
                              jvm_pid=99, jvm_ticks=42, **fields)
                desktop.write_atomic(self.paths.runtime_file, json.dumps(stored), mode)
                with mock.patch.object(desktop.secrets, 'token_urlsafe', wraps=desktop.secrets.token_urlsafe) as mint:
                    sup.start()
                self.assertEqual(mint.call_args_list, [mock.call(32)] if replaced else [])
                data = sup.read_runtime()
                self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
                self.assertEqual((data['instance'], data['launch'], data['jvm_pid']), ('desk-old', 'old-launch', 99))
                self.assertTrue(data['nonce'] == nonce)
                token = data['view_token']
                self.assertTrue(bool(desktop.VIEW_TOKEN.fullmatch(token)))
                self.assertEqual(token != valid, replaced)
                self.assertTrue(self.runner.helpers[-1][1]['ARESOS_VIEW_TOKEN'] == token)
                self.assertEqual(self.runner.prisms, [])


    def test_a_runtime_file_gone_before_its_mode_check_is_rewritten_with_its_token(self):
        valid = desktop.secrets.token_urlsafe(32)
        stored = dict(instance='desk-old', view_token=valid)
        desktop.write_atomic(self.paths.runtime_file, json.dumps(stored), 0o600)
        sup = self.supervisor()
        real_stat = desktop.os.stat

        def vanished(path, *args, **kwargs):
            if os.fspath(path) == os.fspath(self.paths.runtime_file):
                raise FileNotFoundError(path)
            return real_stat(path, *args, **kwargs)

        with mock.patch.object(desktop.os, 'stat', side_effect=vanished):
            sup.start()
        data = sup.read_runtime()
        self.assertEqual(data['instance'], 'desk-old')
        self.assertTrue(data['view_token'] == valid)
        self.assertEqual(stat.S_IMODE(os.stat(self.paths.runtime_file).st_mode), 0o600)
        self.assertTrue(self.runner.helpers[-1][1]['ARESOS_VIEW_TOKEN'] == valid)

class AdoptionTest(Base):
    def test_a_restarted_supervisor_watches_the_game_and_starts_only_a_helper(self):
        desktop.provision(self.paths, self.lock)
        make_world(self.paths, self.lock)
        first = self.supervisor()
        first.start()
        first.launch.automatic = True
        pid, env = self.run_game(first)
        self.ready(first)
        prisms = len(self.runner.prisms)
        self.runner.helper_alive = False
        second = self.supervisor()
        second.start()
        self.assertEqual(second.state, 'STARTING')
        self.assertEqual(len(self.runner.prisms), prisms)
        self.assertEqual(self.runner.helpers[-1][0], first.instance)
        packet = self.runner.helper_packets[-1][0]
        self.assertTrue(packet['launch']['nonce'] == env['ARESOS_LAUNCH_NONCE'])
        self.assertEqual(packet['world'], 'starting')
        self.assertTrue(packet['launch']['keep_foreground'])
        runtime = second.read_runtime()
        self.assertTrue(runtime['automatic'])
        self.assertTrue(runtime['nonce'] == env['ARESOS_LAUNCH_NONCE'])
        self.ready(second)
        self.assertEqual(second.state, 'IN_WORLD')
        self.end_game(second, pid, 1)
        self.assertEqual((second.state, second.reason), ('STARTING', 'restarting'))

    def dead_launch(self, status=None, record=True, consecutive=0):
        # Review 1, finding 5: the previous supervisor recorded a running JVM; it ended while none ran.
        desktop.provision(self.paths, self.lock)
        make_world(self.paths, self.lock)
        desktop.Persisted(consecutive=consecutive, failures=[self.wall[0] - 1000] * consecutive).save(
            self.paths.state_file)
        os.makedirs(self.paths.run_dir, exist_ok=True)
        pathlib.Path(self.paths.runtime_file).write_text(json.dumps(
            {'instance': 'desk-old', 'nonce': 'n' * 32, 'launch': 'a', 'mode': 'hub', 'jvm_pid': 99, 'jvm_ticks': 1,
             'login': {'instance': 'desk-old', 'labwc': None}}))
        if record:
            self.write_record(launch='a', pid=99, ticks=1, status=status)
        sup = self.supervisor()
        sup.start()
        return sup

    def test_a_game_that_ended_while_no_supervisor_ran_is_accounted_for_once(self):
        cases = {'normal exit': (0, True, ('RECOVERY', 'quit', False), 0),
                 'crash': (1, True, ('STARTING', 'restarting', False), 1),
                 'SIGKILL': (-9, True, ('RECOVERY', 'killed', True), 0),
                 'no exit record': (None, False, ('RECOVERY', 'killed', True), 0)}
        for name, (status, record, expected, counted) in cases.items():
            with self.subTest(name):
                shutil.rmtree(self.paths.home)
                os.makedirs(self.paths.home)
                shutil.rmtree(self.paths.runtime)
                os.makedirs(self.paths.runtime)
                self.runner = FakeRunner()
                sup = self.dead_launch(status, record)
                self.assertEqual(sup.instance, 'desk-old')
                self.assertEqual((sup.state, sup.reason, sup.persisted.latched), expected)
                self.assertEqual(self.stored()['consecutive'], counted)
                self.assertEqual(self.stored()['accounted'], 'a')
                self.assertEqual(self.runner.prisms, [], 'nothing starts before the old launch is accounted for')
                # A second supervisor start never counts the same end again, and keeps its decision (finding 4).
                again = self.supervisor()
                again.start()
                self.assertEqual(self.stored()['consecutive'], counted)
                self.assertEqual((again.state, again.reason, again.persisted.latched), expected)
                self.assertEqual(self.runner.prisms, [])
        # A crash after two earlier failures latches, as if the supervisor had seen it.
        shutil.rmtree(self.paths.home)
        os.makedirs(self.paths.home)
        shutil.rmtree(self.paths.runtime)
        os.makedirs(self.paths.runtime)
        self.runner = FakeRunner()
        sup = self.dead_launch(1, True, consecutive=2)
        self.assertEqual((sup.state, sup.reason, sup.persisted.latched), ('RECOVERY', 'crashes', True))

    def test_a_crash_accounted_after_downtime_restarts_after_its_backoff(self):
        sup = self.dead_launch(1, True)
        self.assertEqual(self.runner.prisms, [])
        self.advance(desktop.BACKOFF)
        sup.tick()
        self.assertEqual(len(self.runner.prisms), 1)
        self.assertFalse(sup.launch.nonce == 'n' * 32)

    def test_the_decision_after_an_end_survives_supervisor_restarts(self):
        # Review 2, finding 4: his quit stays stopped across two supervisor restarts; a pending crash restart keeps
        # its deadline; a new session (another instance, as after a reboot) starts the hub as usual.
        desktop.provision(self.paths, self.lock)
        make_world(self.paths, self.lock)
        first = self.supervisor()
        first.start()
        pid, _ = self.run_game(first)
        self.ready(first)
        self.end_game(first, pid, 0)
        self.assertEqual((first.state, first.reason), ('RECOVERY', 'quit'))
        for _ in range(2):
            again = self.supervisor()
            again.start()
            self.assertEqual((again.state, again.reason, again.persisted.latched), ('RECOVERY', 'quit', False))
            self.assertEqual(len(self.runner.prisms), 1, 'nothing starts after his quit')
        self.assertTrue(again.retry()[0])
        self.assertEqual(len(self.runner.prisms), 2)
        pid, _ = self.run_game(again)
        self.ready(again)
        self.end_game(again, pid, 1)
        self.assertEqual((again.state, again.reason), ('STARTING', 'restarting'))
        self.advance(desktop.BACKOFF - 2)
        restarted = self.supervisor()
        restarted.start()
        self.assertEqual((restarted.state, restarted.reason), ('STARTING', 'restarting'))
        self.assertEqual(len(self.runner.prisms), 2)
        self.advance(1)
        restarted.tick()
        self.assertEqual(len(self.runner.prisms), 2, 'the deadline is kept, not restarted from zero or skipped')
        self.advance(1)
        restarted.tick()
        self.assertEqual(len(self.runner.prisms), 3)
        self.assertEqual(self.stored()['consecutive'], 1, 'the crash was counted once')
        # A new session: the quit of the last one does not keep the hub closed.
        pid, _ = self.run_game(restarted)
        self.end_game(restarted, pid, 0)
        os.unlink(self.paths.runtime_file)
        fresh = self.supervisor()
        fresh.start()
        self.assertEqual(fresh.state, 'STARTING')
        self.assertEqual(len(self.runner.prisms), 4)

    def test_a_start_authorized_before_a_supervisor_restart_is_accounted_for(self):
        # Review 2, findings 1 and 3: the previous supervisor authorized a JVM that never reported to it.
        cases = {'no record, nothing running': (None, False, ('RECOVERY', 'killed', True), 0),
                 'killed, from the record': ({'status': -9, 'reason': 'Java ended'}, False,
                                             ('RECOVERY', 'killed', True), 0),
                 'failed, from the record': ({'status': None, 'reason': 'Java could not be started'}, False,
                                             ('STARTING', 'restarting', False), 1),
                 'its wrapper still runs': (None, True, ('STARTING', None, False), 0)}
        for name, (record, held, expected, counted) in cases.items():
            with self.subTest(name):
                shutil.rmtree(self.paths.home)
                os.makedirs(self.paths.home)
                shutil.rmtree(self.paths.runtime)
                os.makedirs(self.paths.run_dir)
                desktop.provision(self.paths, self.lock)
                make_world(self.paths, self.lock)
                self.runner = FakeRunner()
                self.runner.lock_held = held
                pathlib.Path(self.paths.runtime_file).write_text(json.dumps(
                    {'instance': 'desk-old', 'nonce': 'n' * 32, 'launch': 'b', 'mode': 'hub', 'accepted': True,
                     'jvm_pid': None, 'jvm_ticks': None, 'login': {'instance': 'desk-old', 'labwc': None}}))
                if record:
                    self.write_record(**dict(record, launch='b', pid=5))
                sup = self.supervisor()
                sup.start()
                self.assertEqual((sup.state, sup.reason, sup.persisted.latched), expected)
                self.assertEqual(self.stored()['consecutive'] if os.path.exists(self.paths.state_file) else 0,
                                 counted)
                self.assertEqual(self.runner.prisms, [])
                if held:
                    # The wrapper reports on a new connection, naming the launch.
                    sup.on_jvm_failed('b', end(143, 'lost the supervisor during the hand-off', [TERM]))
                    self.assertEqual((sup.state, sup.reason), ('STARTING', 'restarting'))

    def test_an_adopted_game_that_never_becomes_ready_shows_after_the_timeout(self):
        # Review 1, finding 10: adoption keeps a bounded readiness check.
        desktop.provision(self.paths, self.lock)
        make_world(self.paths, self.lock)
        self.runner.processes[99] = (98, 1, '')
        os.makedirs(self.paths.run_dir, exist_ok=True)
        pathlib.Path(self.paths.runtime_file).write_text(json.dumps(
            {'instance': 'desk-old', 'nonce': 'n' * 32, 'launch': 'a', 'mode': 'hub', 'jvm_pid': 99, 'jvm_ticks': 1}))
        sup = self.supervisor()
        sup.start()
        self.assertEqual(sup.state, 'STARTING')
        self.advance(desktop.START_TIMEOUT)
        sup.tick()
        self.assertEqual((sup.state, sup.reason), ('RECOVERY', 'slow_start'))
        self.assertIn(99, self.runner.processes)


class HelperTest(Base):
    def test_search_signals_only_after_this_helpers_ack_in_every_state(self):
        sup = self.supervisor()
        loop = types.SimpleNamespace(supervisor=sup)
        self.runner.ack_helper = False
        signals = self.enterContext(mock.patch.object(self.runner, 'signal_helper_search', return_value=True))

        def search():
            self.assertEqual(desktop.Loop.handle(loop, None, b'{"op":"search"}'), {'ok': True})

        search()
        sup.start()
        search()
        signals.assert_not_called()
        sup.helper_ack(sup.helper_seq + 1)
        search()
        signals.assert_not_called()
        sup.helper_ack(sup.helper_seq)
        for state in (desktop.SETUP, desktop.STARTING, desktop.IN_WORLD, desktop.AUTH_REQUIRED,
                      desktop.RECOVERY, desktop.STOPPING):
            with self.subTest(state=state):
                sup.state = state
                signals.reset_mock()
                search()
                signals.assert_called_once_with()

        sup.start_helper()
        self.assertIsNotNone(sup.helper_first_ack)
        signals.reset_mock()
        search()
        signals.assert_not_called()
        sup.helper_ack(sup.helper_seq)
        search()
        signals.assert_called_once_with()

    def test_search_field_sends_a_new_seq_even_when_the_world_stays_awake(self):
        sup = self.supervisor()
        sup.start()
        sup.launch.accepted, sup.launch.jvm_pid, sup.launch.ready = True, 42, True
        for state, expected in ((desktop.SETUP, 'view'), (desktop.STARTING, 'view'),
                                (desktop.AUTH_REQUIRED, 'view'), (desktop.RECOVERY, 'view'),
                                (desktop.IN_WORLD, 'world'), (desktop.STOPPING, 'none')):
            with self.subTest(state=state):
                sup.state = state
                sup.tick()
                packet = self.runner.helper_packets[0][-1]
                self.assertEqual((packet['world'], packet['search']), ('awake', expected))
                if state == desktop.IN_WORLD:
                    awake_seq = packet['seq']
                if state == desktop.STOPPING:
                    self.assertEqual(packet['seq'], awake_seq + 1)

    def test_search_sends_a_changed_state_before_it_signals(self):
        # A stop and a Super in the same loop round, before tick sends the new state (B366 REVIEW-1, should-fix 2):
        # the helper must already hold `none` when the signal comes, so the state packet goes out first.
        sup = self.supervisor()
        sup.start()
        sup.launch.accepted, sup.launch.jvm_pid, sup.launch.ready = True, 42, True
        sup.state = desktop.IN_WORLD
        sup.tick()
        self.assertGreater(sup.helper_acked, 0)
        self.assertEqual(self.runner.helper_packets[0][-1]['search'], 'world')
        loop = types.SimpleNamespace(supervisor=sup)
        seen = []
        self.enterContext(mock.patch.object(self.runner, 'signal_helper_search', side_effect=lambda: seen.append(
            self.runner.helper_packets[0][-1]['search']) or True))
        sup.state = desktop.STOPPING
        self.assertEqual(desktop.Loop.handle(loop, None, b'{"op":"search"}'), {'ok': True})
        self.assertEqual(seen, ['none'])

    def test_runner_search_signals_only_its_live_current_helper_without_waiting(self):
        runner = desktop.Runner(self.paths, mock.Mock())
        live, ending, exited = mock.Mock(), mock.Mock(), mock.Mock()
        live.poll.return_value = ending.poll.return_value = None
        exited.poll.return_value = 0
        runner.helper_ending = (ending, 10)
        self.assertFalse(runner.signal_helper_search())
        runner.helper = exited
        self.assertFalse(runner.signal_helper_search())
        runner.helper = live
        self.assertTrue(runner.signal_helper_search())
        live.send_signal.assert_called_once_with(signal.SIGUSR1)
        for process in (live, ending, exited):
            process.wait.assert_not_called()
        ending.send_signal.assert_not_called()
        exited.send_signal.assert_not_called()

    def test_only_the_helper_preexec_ignores_sigusr1(self):
        runner = desktop.Runner(self.paths, mock.Mock())
        with mock.patch.object(desktop, 'die_with_parent') as death, \
                mock.patch.object(desktop.signal, 'signal') as disposition, \
                mock.patch.object(desktop.subprocess, 'Popen') as popen:
            popen.return_value.stdout = None
            runner.start_helper('fixture', {})
            self.addCleanup(runner.helper_pipe.close)
            prepare = popen.call_args.kwargs['preexec_fn']
            disposition.assert_not_called()
            prepare()
            disposition.assert_called_once_with(signal.SIGUSR1, signal.SIG_IGN)
            death.return_value.assert_called_once_with()
            disposition.reset_mock()
            runner.start_prism(['prism'], {})
            self.assertNotIn('preexec_fn', popen.call_args.kwargs)
            runner.start_home_step('launch', ['home'], {})
            self.assertIsNone(popen.call_args.kwargs['preexec_fn'])
            disposition.assert_not_called()

    def test_snapshot_shapes_and_world_mapping_pass_the_helpers_parser(self):
        shell = load('aresos_shell_for_desktop', CONFIG / 'usr/libexec/aresos-shell')
        sup = self.supervisor()
        sup.start()
        for state, accepted, pid, ready, failed, prism_exit, world, live in (
                (desktop.SETUP, False, None, False, False, None, 'off', True),
                (desktop.STARTING, False, None, False, False, None, 'starting', True),
                (desktop.SETUP, True, None, False, False, None, 'starting', True),
                (desktop.IN_WORLD, True, 42, True, False, 0, 'awake', True),
                (desktop.STOPPING, True, 42, False, False, 0, 'starting', True),
                (desktop.STOPPING, False, None, False, False, 0, 'off', False),
                (desktop.AUTH_REQUIRED, False, None, False, False, 1, 'off', False),
                (desktop.RECOVERY, True, None, False, True, None, 'off', False)):
            with self.subTest(state=state, accepted=accepted, world=world):
                sup.state = state
                sup.launch.accepted, sup.launch.jvm_pid, sup.launch.ready = accepted, pid, ready
                sup.launch.failed, sup.launch.prism_exit = failed, prism_exit
                sup.sync_helper()
                packet = self.runner.helper_packets[0][-1]
                parsed = shell.parse_status(json.dumps(packet).encode())
                self.assertEqual(parsed.world, world)
                self.assertEqual(parsed.search, {desktop.IN_WORLD: 'world', desktop.STOPPING: 'none'}.get(state, 'view'))
                self.assertEqual(parsed.nonce is not None, live)
                self.assertTrue(parsed.nonce == (sup.launch.nonce if live else None))

    def test_startup_cap_leaves_half_again_for_the_first_ack(self):
        shell = load('aresos_shell_for_budget', CONFIG / 'usr/libexec/aresos-shell')
        self.assertEqual(shell.STARTUP_TIMEOUT, 20)
        self.assertEqual(desktop.HELPER_FIRST_ACK, 30)
        self.assertGreaterEqual(desktop.HELPER_FIRST_ACK, 1.5 * shell.STARTUP_TIMEOUT)

    def test_starting_in_stopping_still_starts_the_helper(self):
        sup = self.supervisor()
        with mock.patch.object(sup, 'blocked', return_value=True):
            sup.start()
        self.assertEqual(sup.state, desktop.STOPPING)
        self.assertEqual((len(self.runner.helpers), len(self.runner.prisms)), (1, 0))
        self.assertEqual(self.runner.helper_packets[0][0]['world'], 'off')

    def test_the_helper_recovers_after_five_failures_without_a_launch(self):
        desktop.Persisted(latched=True, reason='state').save(self.paths.state_file)
        sup = self.supervisor()
        self.runner.helper_error = OSError('stand-in spawn error')
        sup.start()
        self.assertIsNone(sup.launch)
        self.assertEqual(len(sup.helper_failures), 1)
        for failures in range(2, 6):
            self.advance(desktop.HELPER_RESTART)
            sup.tick()
            self.assertEqual(len(sup.helper_failures), failures)
        self.assertTrue(sup.helper_slow)
        self.assertEqual((sup.state, sup.reason), (desktop.RECOVERY, 'state'))
        self.runner.helper_error = None
        self.advance(desktop.HELPER_SLOW_RESTART - 1)
        sup.tick()
        self.assertFalse(self.runner.helper_running())
        self.advance(1)
        sup.tick()
        self.assertTrue(self.runner.helper_running())
        self.assertTrue(self.runner.helper_packets[0][0]['launch'] is None)
        self.advance(desktop.HELPER_HEALTHY - 1)
        sup.tick()
        self.assertTrue(sup.helper_slow)
        self.advance(1)
        sup.tick()
        self.assertFalse(sup.helper_slow)
        self.assertEqual(sup.helper_failures, [])
        self.runner.helper_alive = False
        sup.on_helper_exit(1)
        self.assertEqual(sup.helper_restart_at, self.now[0] + desktop.HELPER_RESTART)

    def test_no_first_ack_gets_the_full_allowance_then_kill_precedes_restart(self):
        sup = self.supervisor()
        self.runner.ack_helper = False
        sup.start()
        self.advance(desktop.HELPER_FIRST_ACK - 0.25)
        sup.tick()
        self.assertEqual(self.runner.stops, 0)
        self.advance(0.25)
        sup.tick()
        self.assertEqual(self.runner.stops, 1)
        self.assertEqual(len(sup.helper_failures), 1)
        self.assertFalse(sup.helper_has_nonce())
        self.assertLess(desktop.HELPER_KILL_WAIT, desktop.HELPER_RESTART)
        # Both deadlines were overdue at the same tick, along with a cover's kill.
        sup.cover_kill_at = self.now[0] + desktop.HELPER_KILL_WAIT
        self.advance(desktop.HELPER_RESTART)
        start = self.runner.start_helper
        def check_order(*args):
            self.assertEqual(self.runner.helper_kills, [self.now[0]])
            start(*args)
        with mock.patch.object(self.runner, 'start_helper', side_effect=check_order):
            sup.tick()
        self.assertEqual(self.runner.cover_kills, [self.now[0]])
        self.assertEqual(len(self.runner.helpers), 2)
        self.assertEqual(len(sup.helper_failures), 1)

    def test_silence_is_measured_from_the_first_unanswered_send_attempt(self):
        sup = self.supervisor()
        sup.start()
        with mock.patch.object(self.runner, 'send_helper', return_value=False):
            self.advance(desktop.HELPER_BEAT)
            sup.tick()
            unanswered = self.now[0]
            self.advance(desktop.HELPER_SILENT - 0.25)
            sup.tick()
            self.assertEqual(sup.helper_waiting, unanswered)
            self.assertEqual(self.runner.stops, 0)
            self.advance(0.25)
            sup.tick()
        self.assertEqual(self.runner.stops, 1)
        self.assertIsNone(sup.app_windows())

    def test_a_cleared_and_reused_nonce_waits_for_another_ack(self):
        desktop.provision(self.paths, self.lock)
        make_world(self.paths, self.lock)
        sup = self.supervisor()
        sup.start()
        self.run_game(sup)
        launch, old_seq = sup.launch, sup.helper_seq
        self.assertTrue(sup.helper_has_nonce())
        self.runner.ack_helper = False
        sup.launch = None
        sup.sync_helper()
        self.assertFalse(sup.helper_has_nonce())
        sup.launch = launch
        sup.sync_helper()
        self.assertFalse(sup.helper_has_nonce())
        sup.helper_ack(old_seq)
        sup.helper_ack(sup.helper_seq + 1)
        self.ready(sup)
        self.assertFalse(sup.launch.ready)
        self.assertFalse(sup.helper_has_nonce())
        state = self.runner.helper_packets[0][-1]
        self.runner.ack_helper = True
        self.advance(desktop.HELPER_BEAT)
        sup.tick()
        self.assertEqual(self.runner.helper_packets[0][-1]['seq'], state['seq'])
        self.assertTrue(sup.helper_has_nonce())
        self.ready(sup)
        self.assertTrue(sup.launch.ready)
        # A replacement may only count its own packets, including when the nonce is unchanged.
        self.runner.helper_alive = False
        sup.on_helper_exit(1)
        self.runner.ack_helper = False
        self.advance(desktop.HELPER_RESTART)
        sup.tick()
        sup.helper_ack(state['seq'])
        self.assertFalse(sup.helper_has_nonce())

    def test_the_ack_behind_windows_is_drained_before_recycle_and_old_socket_is_ignored(self):
        sup = self.supervisor()
        sup.start()
        self.runner.ack_helper = False
        self.advance(desktop.HELPER_BEAT)
        sup.tick()
        self.advance(desktop.HELPER_SILENT)
        loop = object.__new__(desktop.Loop)
        loop.supervisor = sup
        with desktop.selectors.DefaultSelector() as loop.selector:
            loop.runner = desktop.Runner(self.paths, loop)
            current, peer = socket.socketpair(socket.AF_UNIX, socket.SOCK_SEQPACKET)
            old, old_peer = socket.socketpair(socket.AF_UNIX, socket.SOCK_SEQPACKET)
            with current, peer, old, old_peer:
                for pipe in (current, old):
                    pipe.setblocking(False)
                    loop.selector.register(pipe, desktop.selectors.EVENT_READ, ('helper-status', [b'']))
                loop.runner.helper_pipe = current
                ack = (json.dumps(dict(event='ack', seq=sup.helper_seq)) + '\n').encode()
                old_peer.sendall(ack)
                old_peer.close()
                loop.drain_helper(old)
                self.assertEqual(old.fileno(), -1)
                self.assertIsNotNone(sup.helper_waiting)
                peer.sendall(b'{"event": "windows", "count": 0}\n')
                peer.sendall(ack)
                self.runner.drain_helper = lambda: loop.drain_helper(current)
                sup.tick()
        self.assertEqual(self.runner.stops, 0)
        self.assertEqual(sup.app_windows(), [])

    def test_a_flooding_helper_cannot_hold_the_loop_and_a_full_backlog_still_drains(self):
        loop = object.__new__(desktop.Loop)
        loop.supervisor = mock.Mock()
        loop.runner = mock.Mock()
        line = b'{"event": "heartbeat", "ready": false, "world": null}\n'
        # A helper that never stops writing: one wake reads at most HELPER_DRAIN_PACKETS packets, then returns.
        flood = mock.Mock()
        flood.fileno.return_value = 7
        flood.recv.return_value = line
        loop.runner.helper_pipe = flood
        loop.on_helper_status(mock.Mock(fileobj=flood), [b''])
        self.assertEqual(flood.recv.call_count, desktop.HELPER_DRAIN_PACKETS)
        self.assertEqual(loop.supervisor.on_helper_status.call_count, desktop.HELPER_DRAIN_PACKETS)
        # A real packet socket filled until the sender would block holds fewer, so one wake drains all of it.
        loop.supervisor.reset_mock()
        sender, pipe = socket.socketpair(socket.AF_UNIX, socket.SOCK_SEQPACKET)
        with sender, pipe:
            sender.setblocking(False)
            pipe.setblocking(False)
            queued = 0
            with contextlib.suppress(BlockingIOError):
                while True:
                    sender.send(line)
                    queued += 1
            self.assertLess(queued, desktop.HELPER_DRAIN_PACKETS)
            loop.runner.helper_pipe = pipe
            loop.on_helper_status(mock.Mock(fileobj=pipe), [b''])
            self.assertEqual(loop.supervisor.on_helper_status.call_count, queued)
            with self.assertRaises(BlockingIOError):
                pipe.recv(65536)

    def test_ending_a_helper_signals_without_waiting_for_it(self):
        loop = mock.Mock()
        runner = desktop.Runner(self.paths, loop)
        process = mock.Mock()
        process.poll.return_value = None
        runner.helper = process
        peer, runner.helper_pipe = socket.socketpair()
        pipe = runner.helper_pipe
        self.addCleanup(peer.close)
        self.addCleanup(pipe.close)
        runner.end_helper(4)
        loop.drain_helper.assert_called_once_with(pipe, ended=True)
        process.terminate.assert_called_once_with()
        process.wait.assert_not_called()
        self.assertFalse(runner.helper_running())
        self.assertIsNone(runner.helper_pipe)
        loop.forget.assert_not_called()
        runner.kill_helper(3)
        process.kill.assert_not_called()
        runner.kill_helper(4)
        process.kill.assert_called_once_with()
        process.wait.assert_not_called()


class NativeHomeBase(Base):
    GROUP = '/fixture/aresos.slice/aresos-home.scope'
    HOME_PID, LABWC_PID = 403, 402

    def setUp(self):
        super().setUp()
        desktop.provision(self.paths, self.lock)
        make_world(self.paths, self.lock)
        self.log = self.enterContext(mock.patch.object(desktop, 'LOG'))

    def start(self, runner=None):
        if runner is not None:
            self.runner = runner
        self.runner.processes.update({self.LABWC_PID: (1, 10), self.HOME_PID: (1, 11)})
        sup = self.supervisor(environ={'LABWC_PID': str(self.LABWC_PID), 'LD_PRELOAD': 'fixture-preload',
                                       'ARESOS_VIEW_TOKEN': 'inherited', 'ARESOS_LAUNCH_NONCE': 'inherited',
                                       'ARESOS_SHELL_STATUS_FD': '99', 'ARESOS_SHELL_HOME_FILE': 'fixture'})
        sup.start()
        return sup

    def answer(self, sup, code=0):
        child = sup.home_child
        child.code = code
        sup.on_home_child(child, code)
        return child

    def active_scope(self, sup):
        self.runner.offer_running_home(self.HOME_PID, sup.view_token)

    def steps(self):
        return [step for step, _, _, _ in self.runner.home_steps]

    def assert_no_due(self, sup):
        self.assertNotIn(sup.home_attempt, [action for _, action in sup.pending()])

    def retries_logged(self):
        """(home ends logged with a retry, home ends logged with the retry held) since the log mock was reset."""
        promised = sum(call.args[0].startswith('the native home ') and '; retry in ' in call.args[0]
                       for call in self.log.warning.call_args_list)
        held = sum(call.args[0].endswith('; no retry while the session stops or ends')
                   for call in self.log.info.call_args_list)
        return promised, held

    def assert_logs_clean(self, sup):
        logs = str(self.log.mock_calls)
        nonce = sup.launch.nonce if sup.launch is not None else None
        self.assertFalse(any(value and value in logs for value in (sup.view_token, nonce)),
                         'native home logged a credential')


class NativeHomeTest(NativeHomeBase):
    def test_only_switch_status_reports_a_live_home_after_the_health_interval(self):
        sup = self.start()
        original = sup.status()
        self.assertNotIn('home_healthy', original)
        sup.world_switch = True
        self.assertEqual(sup.status(), dict(original, home_healthy=False))

        self.answer(sup)
        child = sup.home_child
        self.runner.home_matches.add(child.pid)
        self.advance(desktop.HOME_SCOPE_WAIT)
        sup.tick()
        self.advance(desktop.HOME_HEALTHY - desktop.HOME_SCOPE_WAIT - 1)
        self.assertIs(sup.status()['home_healthy'], False)
        self.advance(1)
        self.assertIs(sup.status()['home_healthy'], True)
        child.code = 1  # already dead, before the event loop reaps it
        self.assertIs(sup.status()['home_healthy'], False)

    def test_adopted_home_status_uses_its_actual_age_and_rejects_rotation(self):
        (self.root / 'world-switch').touch()
        sup = self.start()
        self.active_scope(sup)
        self.answer(sup)
        self.assertEqual(sup.home_pidfd, self.HOME_PID)
        started = self.runner.home_ticks(self.HOME_PID) / os.sysconf('SC_CLK_TCK')
        with mock.patch.object(desktop.time, 'clock_gettime', return_value=started + desktop.HOME_HEALTHY - 1) as now:
            self.assertIs(sup.status()['home_healthy'], False)
            now.return_value += 2
            self.assertIs(sup.status()['home_healthy'], True)
            sup.rotate_home(None)
            self.assertIs(sup.status()['home_healthy'], False)
            sup.home_rotating = False
            self.runner.home_gone = True
            self.assertIs(sup.status()['home_healthy'], False)

    def test_start_orders_the_query_and_only_its_result_launches_a_home(self):
        order = []
        for method, label in ((self.runner.start_helper, 'helper'), (self.runner.watch_labwc, 'labwc'),
                              (self.runner.start_home_step, 'home'), (self.runner.start_prism, 'Prism')):
            def note(*args, method=method, label=label):
                order.append(label)
                return method(*args)
            self.enterContext(mock.patch.object(self.runner, method.__name__, side_effect=note))
        sup = self.start()
        self.assertEqual(order, ['helper', 'labwc', 'home', 'Prism'])
        self.assertEqual(self.steps(), ['query'])
        _, command, env, _ = self.runner.home_steps[0]
        self.assertTrue(command == [desktop.SYSTEMCTL, '--user', 'show', desktop.HOME_UNIT,
                                    '--property=ActiveState', '--property=ControlGroup'],
                        'unexpected home scope query command')
        self.assertFalse(any(key in env for key in (*desktop.PRIVATE_ENVIRONMENT, 'LD_PRELOAD')))
        sup.start_helper()
        sup.tick()
        self.assert_no_due(sup)
        self.assertEqual(self.steps(), ['query'])
        with mock.patch.object(desktop.os.path, 'isfile', return_value=True):
            self.answer(sup)
        _, command, env, _ = self.runner.home_steps[-1]
        self.assertTrue(command == [
            desktop.SYSTEMD_RUN, '--user', '--scope', '--quiet', '--collect', '--slice=aresos.slice',
            '--unit=aresos-home.scope', '--property=MemoryHigh=640M', '--', '/usr/bin/env',
            'LD_PRELOAD=/usr/lib64/libgtk4-layer-shell.so.0', '/usr/libexec/aresos-home'],
            'unexpected home scope launch command')
        self.assertTrue(env['ARESOS_VIEW_TOKEN'] == sup.view_token)
        self.assertTrue(env['ARESOS_DESKTOP_INSTANCE'] == sup.instance)
        self.assertFalse(any(key in env for key in ('ARESOS_LAUNCH_NONCE', 'ARESOS_SHELL_STATUS_FD',
                                                   'ARESOS_SHELL_HOME_FILE', 'LD_PRELOAD')))
        self.assertEqual(env['__EGL_VENDOR_LIBRARY_FILENAMES'], '/usr/share/glvnd/egl_vendor.d/50_mesa.json')
        self.assertEqual(env['VK_DRIVER_FILES'], '/usr/share/vulkan/icd.d/intel_icd.x86_64.json')
        with mock.patch.object(desktop.os.path, 'isfile', return_value=False):
            self.assertEqual(desktop.home_command()[-2:], ['--', '/usr/libexec/aresos-home'])
        sup.retry()
        self.assert_no_due(sup)
        self.assertEqual(self.steps(), ['query', 'launch'])
        self.assert_logs_clean(sup)

    def test_ends_back_off_forever_and_a_healthy_run_resets_the_count(self):
        sup = self.start()
        for delay in (2, 10, 30, 60, 60):
            self.answer(sup)
            child = self.answer(sup, 1)
            self.assertEqual(sup.home_due, self.now[0] + delay)
            self.assertIsNone(sup.home_step_by)
            before = self.steps()
            self.advance(delay - 0.25)
            with mock.patch.object(self.runner, 'home_process_matches') as matches:
                sup.tick()
                matches.assert_not_called()
            self.assertEqual(self.steps(), before)
            self.advance(0.25)
            sup.tick()
            sup.on_home_child(child, 1)
            self.assertEqual(self.steps(), before + ['query'])
        self.answer(sup)
        self.runner.home_matches.add(sup.home_child.pid)
        self.advance(desktop.HOME_SCOPE_WAIT)
        sup.tick()
        self.assertIsNone(sup.home_step_by)
        self.assert_no_due(sup)
        self.advance(desktop.HOME_HEALTHY - desktop.HOME_SCOPE_WAIT)
        self.answer(sup)
        self.assertEqual((sup.home_ends, sup.home_due), (1, self.now[0] + 2))

    def test_each_timeout_releases_its_step_and_late_exits_do_nothing(self):
        for held, bound in (('query', 2), ('kill', 2), ('launch', 10)):
            with self.subTest(held=held):
                sup = self.start(FakeRunner())
                if held == 'kill':
                    self.runner.home_group = self.GROUP
                if held != 'query':
                    self.answer(sup)
                self.assertEqual(sup.home_step_by, self.now[0] + bound)
                child = sup.home_child
                self.advance(bound)
                sup.tick()
                self.assertTrue(child.killed)
                self.assertEqual(sup.home_ends, int(held != 'query'))
                expected = self.now[0] + 10 if held == 'query' else None
                self.assertEqual(sup.home_step_by, expected)
                sup.on_home_child(child, -KILL)
                self.assertEqual(sup.home_step_by, expected)
                self.assertEqual(sup.home_ends, int(held != 'query'))
                self.assertEqual(self.steps(), ['query'] + ['kill' if held == 'kill' else 'launch'])

    def test_a_child_already_exited_at_its_bound_is_never_inspected_or_counted_twice(self):
        sup = self.start()
        self.answer(sup)
        child = sup.home_child
        child.code = 1
        self.advance(desktop.HOME_SCOPE_WAIT)
        with mock.patch.object(self.runner, 'home_process_matches') as matches:
            sup.tick()
            matches.assert_not_called()
        sup.on_home_child(child, 1)
        self.assertEqual(sup.home_ends, 1)
        self.assertIsNone(sup.home_step_by)
        self.assertFalse(child.killed)

    def test_a_query_result_or_timeout_is_gated_when_the_session_cannot_start(self):
        for gate in ('labwc_gone', 'session_over', 'state'):
            for timeout in (False, True):
                with self.subTest(gate=gate, timeout=timeout):
                    sup = self.start(FakeRunner())
                    self.active_scope(sup)
                    setattr(sup, gate, desktop.STOPPING)
                    if timeout:
                        self.advance(desktop.HOME_CONTROL_WAIT)
                        sup.tick()
                    else:
                        self.answer(sup)
                    self.assertEqual(self.steps(), ['query'])
                    self.assertEqual(sup.home_ends, 0)
                    self.assertEqual(sup.home_due, self.now[0])
                    self.assert_no_due(sup)
                    self.assertFalse(self.runner.home_watched or self.runner.home_signals)

    def test_labwc_already_gone_skips_the_initial_query(self):
        with mock.patch.object(self.runner, 'watch_labwc', return_value='gone'):
            sup = self.start()
        self.assert_no_due(sup)
        self.assertEqual(self.steps(), [])

    def test_home_death_during_stop_defers_the_retry_to_the_quit_window(self):
        sup = self.start()
        self.answer(sup)
        pid, _ = self.run_game(sup)
        replies = []
        with (mock.patch.object(self.runner, 'signal_jvm', return_value=True, create=True),
              mock.patch.object(sup, 'no_world_folder', return_value=True)):
            sup.request_stop('stop', replies.append)
            sup.tick()
            self.assertEqual(sup.state, desktop.STOPPING)
            self.log.reset_mock()
            self.answer(sup, 1)
            # Review 1, NIT 1: no retry is promised while the gate holds it.
            self.assertEqual(self.retries_logged(), (0, 1))
            due = sup.home_due
            for _ in range(3):
                self.advance(2)
                sup.tick()
                self.assert_no_due(sup)
                self.assertEqual(sup.home_due, due)
            self.end_game(sup, pid, 143)
        self.assertEqual((sup.state, sup.reason), (desktop.RECOVERY, 'quit'))
        self.assertEqual(self.steps(), ['query', 'launch', 'query'])
        self.answer(sup)
        self.log.reset_mock()
        self.answer(sup, 1)
        self.assertEqual(self.retries_logged(), (1, 0))
        self.advance(10)
        sup.tick()
        self.assertEqual(self.steps()[-2:], ['launch', 'query'])

    def test_replacement_queries_before_a_saved_logout_is_resumed_or_called_off(self):
        for sent in (False, True):
            with self.subTest(sigterm_sent=sent):
                first = self.start(FakeRunner())
                pid, _ = self.run_game(first)
                first.choose(desktop.CLOSED)
                first.record_stop(open=True, kind='logout', launch=first.launch.id, login=first.login,
                                  started=self.wall[0], sigterm=sent, save='saved')
                first.block_admission('logout')
                second = self.supervisor(environ=first.environ)
                second.start()
                self.assertEqual(self.steps(), ['query', 'query'])
                self.assertFalse(second.blocked())
                self.answer(second)
                if sent:
                    self.assertEqual(second.state, desktop.STOPPING)
                    self.assertEqual(self.steps(), ['query', 'query'])
                    self.assert_no_due(second)
                    self.end_game(second, pid, 143)
                    self.assertEqual(second.state, desktop.RECOVERY)
                    self.assertEqual(self.steps(), ['query', 'query', 'query'])
                else:
                    self.assertEqual(self.steps(), ['query', 'query', 'launch'])
                    self.assertTrue(second.launch.adopted)
                    self.assertEqual(second.open_stop(), None)
                    self.end_game(second, pid, 0)

    def test_home_is_restarted_in_setup_and_auth_required(self):
        sup = self.start()
        for state in (desktop.SETUP, desktop.AUTH_REQUIRED):
            sup.enter(state)
            self.answer(sup)
            self.answer(sup, 1)
            self.advance(sup.home_due - self.now[0])
            sup.tick()
            self.assertEqual(sup.state, state)
            self.assertEqual(self.steps()[-2:], ['launch', 'query'])

    def test_matching_token_adopts_and_the_end_restarts_with_unknown_status(self):
        sup = self.start()
        self.active_scope(sup)
        sup.home_ends = 4
        self.answer(sup)
        self.assert_no_due(sup)
        self.assertEqual(self.steps(), ['query'])
        self.assertEqual(self.runner.home_watched, {self.HOME_PID})
        self.assertEqual(self.runner.home_signals, [])
        sup.on_home_pidfd(self.HOME_PID)
        self.assertEqual(sup.home_due, self.now[0] + 2)
        self.assertTrue('status unknown' in str(self.log.warning.call_args), 'adopted home had no exit status')
        self.assert_logs_clean(sup)
        self.advance(2)
        sup.tick()
        self.assertEqual(self.steps(), ['query', 'query'])

    def test_a_stale_missing_or_unreadable_token_rotates_without_counting_an_end(self):
        for token in ('stale', 'missing', 'unreadable'):
            with self.subTest(token=token):
                saved_token = desktop.secrets.token_urlsafe(32)
                desktop.write_atomic(self.paths.runtime_file,
                                     json.dumps(dict(view_token=saved_token, instance='fixture')), 0o600)
                sup = self.start(FakeRunner())
                self.assertTrue(sup.view_token == saved_token)
                self.active_scope(sup)
                self.runner.home_token = desktop.secrets.token_urlsafe(32).encode() if token == 'stale' else None
                with contextlib.ExitStack() as stack:
                    if token == 'unreadable':
                        stack.enter_context(mock.patch.object(self.runner, 'home_initial_token',
                                                             side_effect=PermissionError))
                    self.answer(sup)
                self.assertEqual(self.runner.home_signals, [(self.HOME_PID, TERM)])
                self.assert_no_due(sup)
                self.advance(1)
                sup.tick()
                self.assertEqual(self.runner.home_signals, [(self.HOME_PID, TERM), (self.HOME_PID, KILL)])
                self.assertIsNone(sup.home_kill_at)
                self.assert_no_due(sup)
                sup.on_home_pidfd(self.HOME_PID)
                sup.tick()
                self.assertEqual(self.steps(), ['query', 'query'])
                self.assertEqual(sup.home_ends, 0)
                self.assert_logs_clean(sup)

    def test_failed_rotation_signals_and_releases_keep_backing_off(self):
        # linux-aresos's read of step 3 (2026-11-30): adoption counts a home as healthy, but a SIGTERM, a SIGKILL or a
        # pidfd release that fails is no healthy run, so a second failure waits 10 s instead of 2 s again.
        for case in ('sigterm', 'sigkill', 'release'):
            with self.subTest(case=case):
                sup = self.start(FakeRunner())
                delays = []
                for attempt in range(2):
                    if attempt:
                        self.advance(delays[-1])
                        sup.tick()
                        self.assertEqual(sup.home_step, 'query')
                    self.active_scope(sup)
                    self.runner.home_token = None
                    if case == 'sigterm':
                        with mock.patch.object(self.runner, 'signal_home', side_effect=PermissionError):
                            self.answer(sup)
                    else:
                        self.answer(sup)
                        self.assertTrue(sup.home_rotating)
                        if case == 'sigkill':
                            self.advance(desktop.HOME_KILL_WAIT)
                            with mock.patch.object(self.runner, 'signal_home', side_effect=PermissionError):
                                sup.tick()
                        else:
                            with mock.patch.object(self.runner, 'unwatch_home', side_effect=OSError):
                                sup.on_home_pidfd(self.HOME_PID)
                    self.assertIsNone(sup.home_pidfd)
                    self.assertFalse(sup.home_rotating)
                    delays.append(sup.home_due - self.now[0])
                self.assertEqual(delays, [2, 10])
                self.assertEqual(sup.home_ends, 2)
                self.assert_logs_clean(sup)

    def test_a_gone_home_is_counted_without_a_signal_or_scope_kill(self):
        for vanished in ('home_pids', 'open_home_pidfd', 'home_process_matches', 'home_ticks',
                         'home_initial_token', 'pidfd', 'signal_home'):
            with self.subTest(vanished=vanished):
                sup = self.start(FakeRunner())
                self.active_scope(sup)
                with contextlib.ExitStack() as stack:
                    if vanished == 'pidfd':
                        self.runner.home_gone = True
                    elif vanished == 'signal_home':
                        self.runner.home_token = None
                        stack.enter_context(mock.patch.object(self.runner, vanished, side_effect=ProcessLookupError))
                    else:
                        stack.enter_context(mock.patch.object(self.runner, vanished, side_effect=FileNotFoundError))
                    self.answer(sup)
                expected_close = [] if vanished in ('home_pids', 'open_home_pidfd') else [self.HOME_PID]
                self.assertEqual(self.runner.home_closed, expected_close)
                self.assertEqual(self.runner.home_signals, [])
                self.assertEqual(self.steps(), ['query'])
                self.assertEqual(sup.home_due, self.now[0] + 2)
                self.assertEqual(sup.home_ends, 1)

    def test_a_live_nonadoptable_scope_is_killed_by_unit_name_and_counted(self):
        for wrong in ('members', 'command', 'session'):
            with self.subTest(wrong=wrong):
                sup = self.start(FakeRunner())
                self.active_scope(sup)
                if wrong == 'members':
                    self.runner.home_members.append(404)
                elif wrong == 'command':
                    self.runner.home_matches.clear()
                else:
                    self.runner.processes[self.HOME_PID] = (1, 9)
                self.answer(sup)
                self.assertEqual(self.steps(), ['query', 'kill'])
                _, command, env, _ = self.runner.home_steps[-1]
                self.assertTrue(command == [desktop.SYSTEMCTL, '--user', 'kill', '--signal=SIGKILL', desktop.HOME_UNIT],
                                'unexpected home scope kill command')
                self.assertFalse(any(key in env for key in (*desktop.PRIVATE_ENVIRONMENT, 'LD_PRELOAD')))
                self.assert_no_due(sup)
                self.answer(sup, 1)
                self.assertEqual(sup.home_due, self.now[0] + 2)

    def test_failed_queries_launch_without_counting_an_end(self):
        for failure in ('spawn', 'status', 'parse'):
            with self.subTest(failure=failure):
                runner = FakeRunner()
                if failure == 'spawn':
                    with mock.patch.object(runner, 'start_home_step', side_effect=OSError):
                        sup = self.start(runner)
                    self.assertEqual(self.steps(), [])
                    sup.tick()
                else:
                    sup = self.start(runner)
                    with mock.patch.object(runner, 'home_query_group', side_effect=ValueError):
                        self.answer(sup, int(failure == 'status'))
                self.assertEqual(self.steps()[-1], 'launch')
                self.assertEqual(sup.home_ends, 0)
                self.assertTrue(self.runner.prisms)

    def test_process_identity_checks_cgroup_before_the_exact_command_line(self):
        runner = desktop.Runner(self.paths, None)
        group = self.GROUP
        command = b'/usr/bin/python3\0/usr/libexec/aresos-home\0'
        with mock.patch.object(runner, 'home_proc', side_effect=[f'0::{group}\n'.encode(), command]) as read:
            self.assertTrue(runner.home_process_matches(self.HOME_PID, group))
        self.assertEqual(read.call_args_list, [mock.call(self.HOME_PID, 'cgroup'),
                                               mock.call(self.HOME_PID, 'cmdline')])
        with mock.patch.object(runner, 'home_proc', return_value=b'0::/aresos.slice/other.scope\n') as read:
            self.assertFalse(runner.home_process_matches(self.HOME_PID))
            read.assert_called_once_with(self.HOME_PID, 'cgroup')
        runner.real = False
        with mock.patch.object(runner, 'home_proc', return_value=command + b'argument\0') as read:
            self.assertFalse(runner.home_process_matches(self.HOME_PID))
            read.assert_called_once_with(self.HOME_PID, 'cmdline')

    def test_errors_in_attempt_actions_are_caught_and_logged_without_secrets(self):
        fault = OSError('private fixture data')
        for operation, next_step in (
                ('home_pids', 'kill'), ('open_home_pidfd', 'kill'), ('home_process_matches', 'kill'),
                ('home_ticks', 'kill'), ('home_pidfd_alive', None), ('watch_home', None),
                ('home_initial_token', 'rotate'), ('signal_home', None),
                ('start-kill', None), ('start-launch', None), ('bound-match', None),
                ('bound-query-kill', 'launch'), ('bound-kill-kill', None), ('bound-launch-kill', None),
                ('bound-child-poll', 'launch'), ('rotation-kill', None)):
            with self.subTest(operation=operation):
                sup = self.start(FakeRunner())
                self.active_scope(sup)
                self.log.reset_mock()
                kind, _, action = operation.partition('-')
                if kind == 'start':
                    if action == 'kill':
                        self.runner.home_members = []
                    else:
                        self.runner.home_group = None
                    with mock.patch.object(self.runner, 'start_home_step', side_effect=subprocess.SubprocessError):
                        self.answer(sup)
                elif kind == 'bound':
                    if action == 'kill-kill':
                        self.runner.home_members = []
                        self.answer(sup)
                    elif action in ('match', 'launch-kill'):
                        self.runner.home_group = None
                        self.answer(sup)
                    target, method = {
                        'match': (self.runner, 'home_process_matches'),
                        'child-poll': (sup.home_child, 'poll'),
                    }.get(action, (sup.home_child, 'kill'))
                    self.advance(sup.home_step_by - self.now[0])
                    self.runner.home_group = None
                    with mock.patch.object(target, method, side_effect=fault):
                        sup.tick()
                elif kind == 'rotation':
                    self.runner.home_token = None
                    self.answer(sup)
                    self.log.reset_mock()
                    self.advance(desktop.HOME_KILL_WAIT)
                    with mock.patch.object(self.runner, 'signal_home', side_effect=fault):
                        sup.tick()
                else:
                    if operation == 'signal_home':
                        self.runner.home_token = None
                    with mock.patch.object(self.runner, operation, side_effect=fault):
                        self.answer(sup)
                    if next_step == 'kill':
                        self.assertEqual(sup.home_step, 'kill')
                        self.answer(sup, 1)
                expected = 'launch' if next_step == 'launch' else None
                self.assertEqual(sup.home_step, expected)
                if next_step == 'rotate':
                    self.assertEqual(self.log.info.call_count, 1)
                    self.assertEqual(sup.home_kill_at, self.now[0] + 1)
                else:
                    self.assertEqual(self.log.warning.call_count, 1)
                    self.assertIsNone(sup.home_kill_at)
                self.assertEqual(sup.home_ends, int(next_step not in ('rotate', 'launch')))
                self.assertTrue(self.runner.prisms)
                self.assertFalse('private fixture data' in str(self.log.mock_calls),
                                 'native home logged an exception message')
                self.assert_logs_clean(sup)


class SilentHomeTest(NativeHomeBase):
    """Package 366, step 2b: the helper's home_silent ends the home the supervisor watches, once per higher value."""
    NOTICE = dict(op='notice', text='The search stopped responding, so it was restarted.')

    def silent(self, sup, value):
        sup.on_helper_status(dict(event='ack', seq=sup.helper_seq, home_silent=value))

    def launched(self, sup):
        """Answer the query that runs now with no active scope: the launched home's child."""
        self.runner.home_group = None
        self.answer(sup)
        self.assertEqual(sup.home_step, 'launch')
        return sup.home_child

    def not_ended(self, busy):
        return mock.call('the native search went silent; the home is not ended (%s)', busy)

    def test_a_higher_value_ends_a_launched_home_through_its_popen_once(self):
        sup = self.start()
        child = self.launched(sup)
        self.log.reset_mock()
        self.silent(sup, 1)
        self.assertTrue(child.killed)
        self.assertEqual(self.log.warning.call_args_list,
                         [mock.call('the native search went silent; %s', 'sent the native home SIGKILL')])
        self.assertEqual(self.runner.notices, [self.NOTICE])
        # Through the Popen it holds: no scope command, no pidfd signal, and nothing counted before the end lands.
        self.assertEqual((self.steps(), self.runner.home_signals, sup.home_ends), (['query', 'launch'], [], 0))
        child.killed = False
        for value in (1, 0):
            self.silent(sup, value)
        self.assertFalse(child.killed)
        self.assertEqual(len(self.runner.notices), 1)
        child.code = -KILL
        self.log.reset_mock()
        sup.on_home_child(child, -KILL)
        self.assertEqual((sup.home_ends, sup.home_due), (1, self.now[0] + 2))
        self.assertEqual(self.log.warning.call_args_list,
                         [mock.call('the native home %s; retry in %g s', 'ended (signal 9)', 2.0)])
        # The fresh home: the value already used does nothing; the next higher one ends it, with the next wait.
        self.advance(2)
        sup.tick()
        second = self.launched(sup)
        self.silent(sup, 1)
        self.assertFalse(second.killed)
        self.silent(sup, 2)
        self.assertTrue(second.killed)
        sup.on_home_child(second, -KILL)
        self.assertEqual((sup.home_ends, sup.home_due), (2, self.now[0] + 10))
        self.assertEqual(len(self.runner.notices), 2)
        self.assert_logs_clean(sup)

    def test_a_higher_value_ends_an_adopted_home_through_its_pidfd_once(self):
        sup = self.start()
        self.active_scope(sup)
        self.answer(sup)
        self.assertEqual(self.runner.home_watched, {self.HOME_PID})
        self.silent(sup, 1)
        self.assertEqual(self.runner.home_signals, [(self.HOME_PID, KILL)])
        self.assertEqual(self.runner.notices, [self.NOTICE])
        self.silent(sup, 1)
        self.assertEqual(self.runner.home_signals, [(self.HOME_PID, KILL)])
        self.assertEqual(self.steps(), ['query'])
        sup.on_home_pidfd(self.HOME_PID)
        self.assertEqual((sup.home_ends, sup.home_due), (1, self.now[0] + 2))
        self.assertEqual(self.runner.home_watched, set())
        self.assert_logs_clean(sup)

    def test_a_home_already_gone_or_a_failed_signal_adds_no_second_end(self):
        for fault in (ProcessLookupError, PermissionError):
            with self.subTest(fault=fault.__name__):
                sup = self.start(FakeRunner())
                self.active_scope(sup)
                self.answer(sup)
                self.log.reset_mock()
                with mock.patch.object(self.runner, 'signal_home', side_effect=fault):
                    self.silent(sup, 1)
                self.assertEqual(sup.home_pidfd, self.HOME_PID)
                self.assertEqual(sup.home_ends, 0)
                gone = fault is ProcessLookupError
                self.assertEqual(self.runner.notices, [self.NOTICE] if gone else [])
                self.assertEqual(self.log.warning.call_args_list, [mock.call(
                    'the native search went silent; %s', 'the native home had ended already') if gone else mock.call(
                    'the native search went silent; SIGKILL to the home failed (%s)', 'PermissionError')])

    def test_a_value_seen_while_it_cannot_act_only_logs_and_never_ends_the_next_home(self):
        for case in ('query', 'kill', 'rotation', 'none'):
            with self.subTest(case=case):
                sup = self.start(FakeRunner())
                if case in ('kill', 'rotation'):
                    self.active_scope(sup)
                    if case == 'kill':
                        self.runner.home_members.append(404)
                    else:
                        self.runner.home_token = None
                    self.answer(sup)
                elif case == 'none':
                    self.answer(sup, 1)
                    self.answer(sup, 1)
                self.log.reset_mock()
                signals = list(self.runner.home_signals)
                self.silent(sup, 1)
                busy = {'query': 'a scope query runs', 'kill': 'a scope kill runs', 'rotation': 'a rotation runs',
                        'none': 'no home is watched'}[case]
                self.assertEqual(self.log.warning.call_args_list, [self.not_ended(busy)])
                self.assertEqual(self.runner.home_signals, signals)
                self.assertFalse(any(child.killed for *_, child in self.runner.home_steps))
                self.assertEqual(self.runner.notices, [])
                # The step ends as it would have, and the home after it is never ended by that value.
                if case == 'kill':
                    self.answer(sup, 1)
                elif case == 'rotation':
                    self.advance(desktop.HOME_KILL_WAIT)
                    sup.tick()
                    sup.on_home_pidfd(self.HOME_PID)
                if case != 'query':
                    self.advance(sup.home_due - self.now[0])
                    sup.tick()
                child = self.launched(sup)
                self.silent(sup, 1)
                self.assertFalse(child.killed)
                self.assertEqual(self.runner.notices, [])
                self.silent(sup, 2)
                self.assertTrue(child.killed)
                self.assertEqual(self.runner.notices, [self.NOTICE])

    def test_a_malformed_value_logs_once_and_the_acks_seq_still_counts(self):
        sup = self.start()
        child = self.launched(sup)
        self.runner.ack_helper = False
        for value in ('1', 1.0, True, -1, None, [1], {'k': 1}):
            with self.subTest(value=value):
                sup.sync_helper(first=True)
                self.assertLess(sup.helper_acked, sup.helper_seq)
                self.log.reset_mock()
                self.silent(sup, value)
                self.assertEqual(self.log.warning.call_args_list,
                                 [mock.call('ignored a malformed home_silent from the app helper')])
                self.assertEqual(sup.helper_acked, sup.helper_seq)
                self.assertIsNone(sup.helper_waiting)
        self.assertFalse(child.killed)
        self.assertEqual((sup.helper_silent, self.runner.notices), (0, []))
        # From a helper that is gone, nothing is read.
        self.runner.helper_alive = False
        self.silent(sup, 5)
        self.assertEqual(sup.helper_silent, 0)
        self.assertFalse(child.killed)

    def test_the_count_starts_again_with_each_new_helper(self):
        sup = self.start()
        first = self.launched(sup)
        self.silent(sup, 3)
        self.assertTrue(first.killed)
        sup.on_home_child(first, -KILL)
        self.advance(2)
        sup.tick()
        second = self.launched(sup)
        sup.start_helper()
        self.assertEqual(sup.helper_silent, 0)
        self.silent(sup, 1)
        self.assertTrue(second.killed)
        self.assertEqual(len(self.runner.notices), 2)

    def test_it_applies_in_every_state_and_stopping_holds_the_restart(self):
        for state in (desktop.SETUP, desktop.STARTING, desktop.IN_WORLD, desktop.AUTH_REQUIRED, desktop.RECOVERY,
                      desktop.STOPPING):
            with self.subTest(state=state):
                sup = self.start(FakeRunner())
                child = self.launched(sup)
                sup.state = state
                self.log.reset_mock()
                self.silent(sup, 1)
                self.assertTrue(child.killed)
                self.assertEqual(self.runner.notices, [self.NOTICE])
                sup.on_home_child(child, -KILL)
                self.assertEqual(sup.home_ends, 1)
                self.assertEqual(self.retries_logged(), (0, 1) if state == desktop.STOPPING else (1, 0))


class CoverTest(Base):
    """Package 23b: the startup cover over the session's first hub launch and the owner's retry, and only there."""

    def setUp(self):
        super().setUp()
        desktop.provision(self.paths, self.lock)
        self.world = make_world(self.paths, self.lock)

    def in_world(self, sup):
        pid, _ = self.run_game(sup)
        self.ready(sup)
        self.assertEqual(sup.state, 'IN_WORLD')
        return pid

    def fresh(self, cover_error=None):
        """A new session from scratch: home, runtime folder and runner as at the first login."""
        shutil.rmtree(self.paths.home)
        shutil.rmtree(self.paths.runtime)
        os.makedirs(self.paths.home)
        os.makedirs(self.paths.runtime)
        desktop.provision(self.paths, self.lock)
        make_world(self.paths, self.lock)
        self.runner = FakeRunner()
        self.runner.cover_error = cover_error

    def test_session_start_covers_the_first_hub_launch_before_prism(self):
        sup = self.supervisor()
        sup.start()
        self.assertEqual((sup.state, sup.reason), ('STARTING', None))
        self.assertEqual(self.runner.events, ['cover', 'prism'])
        self.assertEqual(self.runner.covers, [False])
        self.assertTrue(sup.cover)
        self.assertTrue(sup.status()['cover'])
        # The game starting changes nothing: the cover stays over Mojang's loading screen and joining the world.
        pid, _ = self.run_game(sup)
        self.advance(60)
        sup.tick()
        self.assertEqual(self.runner.cover_stops, [])

    def test_world_ready_stops_the_cover_with_sigkill_two_seconds_later(self):
        sup = self.supervisor()
        sup.start()
        self.run_game(sup)
        self.advance(30)
        self.ready(sup)
        self.assertEqual(sup.state, 'IN_WORLD')
        self.assertEqual(self.runner.cover_stops, [self.now[0] + desktop.COVER_STOP_WAIT])
        self.assertFalse(sup.cover)
        self.assertEqual({action: at for at, action in sup.pending()}[sup.kill_covers],
                         self.now[0] + desktop.COVER_STOP_WAIT)
        self.advance(desktop.COVER_STOP_WAIT - 0.1)
        sup.tick()
        self.assertEqual(self.runner.cover_kills, [])
        self.advance(0.1)
        sup.tick()
        self.assertEqual(self.runner.cover_kills, [self.now[0]])
        self.assertIsNone(sup.cover_kill_at)
        # Heartbeats and later readiness never touch a cover again.
        self.heartbeat(sup)
        self.assertEqual(len(self.runner.cover_stops), 1)

    def test_retry_covers_the_new_start_with_its_own_line(self):
        sup = self.supervisor()
        sup.start()
        pid = self.in_world(sup)
        self.end_game(sup, pid, 0)
        self.assertEqual((sup.state, sup.reason), ('RECOVERY', 'quit'))
        self.runner.events.clear()
        ok, _ = sup.retry()
        self.assertTrue(ok)
        self.assertEqual(sup.state, 'STARTING')
        self.assertEqual(self.runner.events, ['cover --again', 'prism'])
        self.assertEqual(self.runner.covers, [False, True])

    def test_retry_while_the_game_still_runs_starts_no_cover(self):
        sup = self.supervisor()
        sup.start()
        self.in_world(sup)
        sup.heartbeats_stopped()
        self.assertEqual((sup.state, sup.reason), ('RECOVERY', 'unready'))
        self.assertTrue(sup.retry()[0])
        self.assertEqual(self.runner.covers, [False])

    def test_an_automatic_restart_after_a_crash_is_never_covered(self):
        sup = self.supervisor()
        sup.start()
        pid = self.in_world(sup)
        self.advance(60)
        self.end_game(sup, pid, 1)
        self.assertEqual((sup.state, sup.reason), ('STARTING', 'restarting'))
        self.advance(desktop.BACKOFF)
        sup.tick()
        self.assertEqual(len(self.runner.prisms), 2)
        self.assertTrue(self.runner.helper_packets[-1][-1]['launch']['keep_foreground'])
        self.assertEqual(self.runner.covers, [False])
        self.assertFalse(sup.cover)

    def test_a_restart_under_the_cover_lets_the_restarted_hub_take_the_focus(self):
        # Review 1, finding 3 (option a): a crash before the hub was ready restarts under the session's cover. Then
        # nothing of his is in front, only the cover, and keeping the focus there would leave the restarted game
        # without it (Minecraft pauses itself). So the restarted helper is not told to keep the window in front.
        sup = self.supervisor()
        sup.start()
        pid, _ = self.run_game(sup)
        self.advance(10)
        self.end_game(sup, pid, 1)
        self.assertEqual((sup.state, sup.reason), ('STARTING', 'restarting'))
        self.assertTrue(sup.cover)
        self.advance(desktop.BACKOFF)
        sup.tick()
        self.assertEqual(len(self.runner.prisms), 2)
        self.assertTrue(sup.launch.automatic)
        self.assertEqual(len(self.runner.helpers), 1)
        self.assertFalse(self.runner.helper_packets[-1][-1]['launch']['keep_foreground'])
        # A helper that fails and is started again while the cover is up: the same.
        self.runner.helper_alive = False
        sup.on_helper_exit(1)
        self.advance(desktop.HELPER_RESTART)
        sup.tick()
        self.assertEqual(len(self.runner.helpers), 2)
        self.assertFalse(self.runner.helper_packets[-1][0]['launch']['keep_foreground'])
        # The restarted hub ends the cover as usual; nothing else about the restart changed.
        self.in_world(sup)
        self.assertFalse(sup.cover)
        self.assertEqual((self.runner.covers, len(self.runner.cover_stops)), ([False], 1))
        self.assertEqual(self.stored()['consecutive'], 1)

    def test_a_restart_without_the_cover_keeps_the_window_in_front(self):
        # Finding 3's other half: with the cover already gone, something of his may be in front (the recovery
        # terminal after Super+Ctrl+Escape, Prism's dialog after the Prism wait, an app once the hub was ready), so
        # the restarted helper keeps it in front exactly as before 23b (B2). The same when no cover ever started.
        for gone in ('shortcut', 'prism wait', 'hub ready', 'never started'):
            with self.subTest(gone=gone):
                self.fresh(FileNotFoundError(2, 'No such file or directory') if gone == 'never started' else None)
                sup = self.supervisor()
                sup.start()
                if gone == 'shortcut':
                    self.assertEqual(sup.owner_hides_cover(), 'The startup cover is gone.')
                elif gone == 'prism wait':
                    self.advance(desktop.COVER_PRISM_WAIT)
                    sup.tick()
                pid, _ = self.run_game(sup)
                if gone == 'hub ready':
                    self.ready(sup)
                    self.advance(60)
                self.assertFalse(sup.cover)
                self.advance(10)
                self.end_game(sup, pid, 1)
                self.assertEqual((sup.state, sup.reason), ('STARTING', 'restarting'))
                self.advance(desktop.BACKOFF)
                sup.tick()
                self.assertEqual(len(self.runner.prisms), 2)
                self.assertTrue(sup.launch.automatic)
                self.assertEqual(len(self.runner.helpers), 1)
                self.assertTrue(self.runner.helper_packets[-1][-1]['launch']['keep_foreground'])
                self.assertFalse(sup.cover)
                self.assertEqual(self.runner.covers, [] if gone == 'never started' else [False])

    def test_setup_is_never_covered(self):
        shutil.rmtree(self.world)
        sup = self.supervisor()
        sup.start()
        self.assertEqual((sup.state, sup.reason), ('SETUP', 'setup'))
        self.advance(60)
        sup.on_prism_exit(1)
        self.advance(desktop.PRISM_GRACE)
        sup.tick()
        self.assertEqual((sup.state, sup.reason), ('SETUP', 'setup_cancelled'))
        sup.retry()
        self.assertEqual(len(self.runner.prisms), 2)
        self.assertEqual(self.runner.covers, [])

    def test_a_restarted_supervisor_covers_nothing(self):
        sup = self.supervisor()
        sup.start()
        self.assertEqual(self.runner.covers, [False])
        # The keeper restarts the supervisor before Java started: the session goes on, without a new cover.
        again = self.supervisor()
        again.start()
        self.assertEqual(again.state, 'STARTING')
        self.assertEqual(len(self.runner.prisms), 2)
        self.assertEqual(self.runner.covers, [False])

    def test_entering_setup_stops_the_cover(self):
        sup = self.supervisor()
        sup.start()
        # The hub disappears before Java asks (it was never seen): the start becomes setup, on the title screen.
        shutil.rmtree(self.world)
        self.run_game(sup)
        self.assertEqual((sup.state, sup.reason), ('SETUP', 'setup'))
        self.assertEqual(self.runner.events, ['cover', 'prism', 'stop cover', 'view'])

    def test_auth_required_stops_the_cover_before_its_window_opens(self):
        sup = self.supervisor()
        sup.start()
        # Prism gives up within the cover's Prism wait, so AUTH_REQUIRED itself (not that wait) ends the cover.
        self.advance(desktop.COVER_PRISM_WAIT - desktop.PRISM_GRACE - 1)
        sup.on_prism_exit(1)
        self.advance(desktop.PRISM_GRACE)
        self.assertTrue(sup.cover)
        sup.tick()
        self.assertEqual((sup.state, sup.reason), ('AUTH_REQUIRED', 'auth'))
        self.assertEqual(self.runner.events, ['cover', 'prism', 'stop cover', 'view'])

    def prism_gives_up(self, sup):
        sup.on_prism_exit(1)
        self.advance(desktop.PRISM_GRACE)
        sup.tick()
        self.assertEqual((sup.state, sup.reason), ('AUTH_REQUIRED', 'auth'))

    def test_a_retry_from_auth_required_is_never_covered(self):
        # Review 1, finding 2: AUTH_REQUIRED's retry is the moment Prism shows its sign-in ("Prism opens again"),
        # which must be seen; the brief never covers AUTH_REQUIRED.
        sup = self.supervisor()
        sup.start()
        self.advance(10)
        self.prism_gives_up(sup)
        self.runner.events.clear()
        self.assertTrue(sup.retry()[0])
        self.assertEqual((sup.state, sup.reason), ('STARTING', None))
        self.assertEqual(self.runner.events, ['prism'])
        self.assertFalse(sup.cover)
        self.assertNotIn('uncover_prism', self.timers(sup))
        # A sign-in loop: Prism gives up again, every retry stays uncovered, then the hub comes as usual.
        self.advance(60)
        self.prism_gives_up(sup)
        self.assertTrue(sup.retry()[0])
        pid = self.in_world(sup)
        # The same for AUTH_REQUIRED kept across a supervisor restart (the keeper started a new one meanwhile).
        self.end_game(sup, pid, 0)
        self.assertEqual((sup.state, sup.reason), ('RECOVERY', 'quit'))
        self.assertTrue(sup.retry()[0])
        self.advance(10)
        self.prism_gives_up(sup)
        again = self.supervisor()
        again.start()
        self.assertEqual((again.state, again.reason), ('AUTH_REQUIRED', 'auth'))
        self.assertTrue(again.retry()[0])
        self.assertEqual(again.state, 'STARTING')
        self.assertFalse(again.cover)
        # Only the session's first start and the retry after the quit were covered; no other cover ever started.
        self.assertEqual(self.runner.covers, [False, True])

    def test_recovery_stops_the_cover_before_its_window_opens(self):
        sup = self.supervisor()
        self.runner.start_prism = mock.Mock(side_effect=OSError(2, 'No such file or directory'))
        sup.start()
        self.assertEqual((sup.state, sup.reason), ('RECOVERY', 'prism_failed'))
        self.assertEqual(self.runner.events, ['cover', 'stop cover', 'view'])

    def test_the_slow_start_view_stops_the_cover(self):
        sup = self.supervisor()
        sup.start()
        self.run_game(sup)
        self.advance(desktop.START_TIMEOUT)
        sup.tick()
        self.assertEqual((sup.state, sup.reason), ('RECOVERY', 'slow_start'))
        self.assertEqual(self.runner.events, ['cover', 'prism', 'stop cover', 'view'])

    def run_session(self, sup):
        """Start, the game, the hub, a crash and its restart, the hub again: what the session did."""
        trace = []
        sup.start()
        trace.append((sup.state, sup.reason))
        pid = self.in_world(sup)
        trace.append((sup.state, sup.reason, sup.launch.mode))
        self.advance(60)
        self.end_game(sup, pid, 1)
        trace.append((sup.state, sup.reason))
        self.advance(desktop.BACKOFF)
        sup.tick()
        self.in_world(sup)
        stored = self.stored()
        trace.append((sup.state, stored['consecutive'], len(stored['failures']), stored['latched']))
        trace.append(([command[-5:] for command, _ in self.runner.prisms], len(self.runner.helpers),
                      self.runner.views))
        return trace

    def test_a_cover_that_fails_to_start_changes_nothing(self):
        with_cover = self.run_session(self.supervisor())
        for error in (FileNotFoundError(2, 'No such file or directory'), PermissionError(13, 'Permission denied'),
                      subprocess.SubprocessError('Exception occurred in preexec_fn.')):
            with self.subTest(error=error):
                self.fresh(error)
                sup = self.supervisor()
                self.assertEqual(self.run_session(sup), with_cover)
                self.assertFalse(sup.cover)
                self.assertEqual((self.runner.covers, self.runner.cover_stops), ([], []))

    def test_a_cover_that_dies_changes_nothing(self):
        sup = self.supervisor()
        sup.start()
        sup.on_cover_exit(-11)
        self.assertFalse(sup.cover)
        self.assertEqual((sup.state, sup.reason), ('STARTING', None))
        self.in_world(sup)
        self.assertEqual(self.runner.cover_stops, [])
        self.assertIsNone(sup.cover_kill_at)

    # PLAN-GAP 1, option (b): a Prism that has not handed the game over after COVER_PRISM_WAIT may be waiting for him
    # in a dialog of its own (sign-in, offline, "Continue launch?"), so the cover ends; the launch goes on unchanged.

    def timers(self, sup):
        return sorted(action.__name__ for _, action in sup.pending() if action != sup.beat_helper)

    def dialog_session(self, sup):
        """Prism waits for him 40 s before it hands over, then the hub: what the session did, step by step."""
        trace = []
        sup.start()
        for _ in range(40):
            self.advance(1)
            sup.tick()
            trace.append((sup.state, sup.reason, sup.launch.id, len(self.runner.prisms), len(self.runner.views)))
        self.in_world(sup)
        trace.append((sup.state, sup.reason, sup.launch.id, sup.launch.accepted, self.stored()['consecutive'],
                      len(self.runner.prisms), len(self.runner.helpers), self.runner.views))
        return trace

    def test_a_prism_that_waits_for_him_is_uncovered_after_the_prism_wait(self):
        sup = self.supervisor()
        sup.start()
        self.adopt_running_home(sup)
        self.assertIn('uncover_prism', self.timers(sup))
        self.assertEqual({action: at for at, action in sup.pending()}[sup.uncover_prism],
                         self.now[0] + desktop.COVER_PRISM_WAIT)
        self.advance(desktop.COVER_PRISM_WAIT - 0.1)
        sup.tick()
        self.assertTrue(sup.cover)
        self.assertEqual(self.runner.cover_stops, [])
        self.advance(0.1)
        sup.tick()
        # SIGTERM now, SIGKILL due COVER_STOP_WAIT later, as for every other stop; nothing else happened.
        self.assertFalse(sup.cover)
        self.assertEqual(self.runner.cover_stops, [self.now[0] + desktop.COVER_STOP_WAIT])
        self.assertEqual(self.runner.events, ['cover', 'prism', 'stop cover'])
        self.assertEqual((sup.state, sup.reason, sup.launch.accepted), ('STARTING', None, False))
        self.assertEqual(self.timers(sup), ['kill_covers'])
        # His dialog answered, the game starts and the hub is ready as without a cover; no second stop.
        self.advance(30)
        sup.tick()
        self.in_world(sup)
        self.assertEqual(len(self.runner.cover_stops), 1)
        self.assertEqual(self.runner.covers, [False])

    def test_the_prism_wait_leaves_the_launch_as_without_a_cover(self):
        started = self.now[0]
        with_cover = self.dialog_session(self.supervisor())
        self.assertEqual(self.runner.covers, [False])
        # Ended by the Prism wait (not by the hub 15 s later).
        self.assertEqual(self.runner.cover_stops, [started + desktop.COVER_PRISM_WAIT + desktop.COVER_STOP_WAIT])
        self.fresh(FileNotFoundError(2, 'No such file or directory'))
        without_cover = self.dialog_session(self.supervisor())
        self.assertEqual([step[:2] + step[3:] for step in without_cover], [step[:2] + step[3:] for step in with_cover])
        self.assertEqual((self.runner.covers, self.runner.cover_stops), ([], []))

    def test_a_prism_that_hands_over_in_time_keeps_the_cover_until_world_ready(self):
        sup = self.supervisor()
        sup.start()
        self.advance(desktop.COVER_PRISM_WAIT - 1)
        self.run_game(sup)
        self.assertNotIn('uncover_prism', self.timers(sup))
        # Long past the Prism wait, over Mojang's loading screen and joining the world: still covered.
        self.advance(60)
        sup.tick()
        self.assertTrue(sup.cover)
        self.assertEqual(self.runner.cover_stops, [])
        self.ready(sup)
        self.assertEqual(sup.state, 'IN_WORLD')
        self.assertEqual(self.runner.cover_stops, [self.now[0] + desktop.COVER_STOP_WAIT])

    def test_the_prism_wait_ends_cleanly(self):
        sup = self.supervisor()
        sup.start()
        self.run_game(sup)
        self.assertNotIn('uncover_prism', self.timers(sup))
        self.assertEqual({action: at for at, action in sup.pending()}[sup.start_timed_out],
                         self.now[0] + desktop.START_TIMEOUT)
        # Fired once: after its stop and the SIGKILL timer, no cover timer is left and nothing fires again.
        sup = self.supervisor()
        self.runner.events.clear()
        shutil.rmtree(self.paths.runtime)
        os.makedirs(self.paths.runtime)
        sup.start()
        self.advance(desktop.COVER_PRISM_WAIT)
        sup.tick()
        self.advance(desktop.COVER_STOP_WAIT)
        sup.tick()
        self.assertNotIn('uncover_prism', self.timers(sup))
        self.assertNotIn('kill_covers', self.timers(sup))
        self.advance(desktop.COVER_PRISM_WAIT)
        sup.tick()
        self.assertEqual(self.runner.events.count('stop cover'), 1)
        # A cover that ended by itself, or never started, leaves no Prism wait behind.
        for end in ('died', 'failed'):
            with self.subTest(end=end):
                shutil.rmtree(self.paths.runtime)
                os.makedirs(self.paths.runtime)
                self.runner.cover_error = OSError(2, 'No such file') if end == 'failed' else None
                sup = self.supervisor()
                sup.start()
                if end == 'died':
                    sup.on_cover_exit(1)
                self.assertFalse(sup.cover)
                self.assertNotIn('uncover_prism', self.timers(sup))

    def test_a_restart_under_the_cover_gives_the_new_prism_its_own_wait(self):
        # JUDGMENT-CALL 2: a crash before the hub was ready keeps the cover through the automatic restart; the
        # restarted Prism gets the whole Prism wait from its own start.
        sup = self.supervisor()
        sup.start()
        pid, _ = self.run_game(sup)
        self.advance(10)
        self.end_game(sup, pid, 1)
        self.assertEqual((sup.state, sup.reason), ('STARTING', 'restarting'))
        self.assertTrue(sup.cover)
        self.assertNotIn('uncover_prism', self.timers(sup))
        self.advance(desktop.BACKOFF)
        sup.tick()
        self.assertEqual(len(self.runner.prisms), 2)
        restarted = self.now[0]
        self.advance(desktop.COVER_PRISM_WAIT - 0.1)
        sup.tick()
        self.assertTrue(sup.cover)
        self.advance(0.1)
        sup.tick()
        self.assertFalse(sup.cover)
        self.assertEqual(self.runner.cover_stops, [restarted + desktop.COVER_PRISM_WAIT + desktop.COVER_STOP_WAIT])

    # PLAN-GAP 2: Super+Ctrl+Escape opens the recovery terminal, and `aresos-desktop hide-cover` ends the cover.

    def test_the_shortcut_ends_the_cover_and_nothing_else(self):
        sup = self.supervisor()
        sup.start()
        self.adopt_running_home(sup)
        before = (sup.state, sup.reason, repr(sup.launch), repr(sup.persisted), sup.read_runtime(),
                  len(self.runner.prisms), len(self.runner.helpers), list(self.runner.views))
        self.advance(3)
        self.assertEqual(sup.owner_hides_cover(), 'The startup cover is gone.')
        self.assertFalse(sup.cover)
        self.assertEqual(self.runner.cover_stops, [self.now[0] + desktop.COVER_STOP_WAIT])
        self.assertEqual((sup.state, sup.reason, repr(sup.launch), repr(sup.persisted), sup.read_runtime(),
                          len(self.runner.prisms), len(self.runner.helpers), list(self.runner.views)), before)
        self.assertEqual(self.timers(sup), ['kill_covers'])
        # Pressed again, or with no cover up: nothing at all.
        self.assertEqual(sup.owner_hides_cover(), 'No startup cover is up.')
        self.assertEqual(len(self.runner.cover_stops), 1)
        self.in_world(sup)
        self.assertEqual(sup.owner_hides_cover(), 'No startup cover is up.')
        self.assertEqual((sup.state, len(self.runner.cover_stops), self.runner.covers), ('IN_WORLD', 1, [False]))


class MessagesTest(Base):
    def test_setup_makes_the_home_by_itself_with_clicks_only_as_a_fallback(self):
        for reason in ('setup', 'setup_cancelled', 'setup_closed', 'setup_crashed'):
            with self.subTest(reason=reason):
                text = desktop.message('SETUP', reason, 'detail', self.lock, desktop.Persisted())
                steps = [line for line in text.splitlines() if line.startswith(('1.', '2.', '3.'))]
                self.assertEqual(steps, [
                    '1. Prism Launcher opens. Sign in there with your own Microsoft account.',
                    '2. Minecraft is downloaded (a few minutes the first time) and starts.',
                    '3. Making your home… (the first start takes a moment)',
                ])
                self.assertNotIn('click', '\n'.join(steps).lower())
                self.assertNotIn('Create', '\n'.join(steps))
                self.assertIn('\n   If that fails and the title screen shows, click AresOS: click Create if it is\n'
                              '   offered, otherwise follow the message it shows.\n', text)
                self.assertIn(f'   Your hub is built and saved in ~/.local/share/aresos/worlds/{self.lock["world"]}.\n',
                              text)
                if reason == 'setup_closed':
                    self.assertTrue(text.startswith('AresOS: Minecraft closed before your hub was created.\n\n'))

    def test_every_view_tells_him_what_to_do(self):
        persisted = desktop.Persisted(consecutive=3)
        for state, reason in (('SETUP', 'setup_cancelled'), ('SETUP', 'setup_closed'), ('SETUP', 'setup_crashed'),
                              ('AUTH_REQUIRED', 'auth'), ('RECOVERY', 'quit'), ('RECOVERY', 'prism_failed'),
                              ('RECOVERY', 'crashes'), ('RECOVERY', 'killed'), ('RECOVERY', 'world_missing'),
                              ('RECOVERY', 'world_damaged'), ('RECOVERY', 'state'), ('RECOVERY', 'locked')):
            text = desktop.message(state, reason, 'detail', self.lock, persisted)
            self.assertIn('retry', text, (state, reason))
        for reason in ('instance', 'inputs', 'slow_start'):
            self.assertTrue(desktop.message('RECOVERY', reason, 'detail', self.lock, persisted).strip())
        self.assertLessEqual(max(len(line) for state in ('SETUP',)
                                 for line in desktop.message(state, 'setup', '', self.lock, persisted).splitlines()),
                             104)


class ImageBuildTest(unittest.TestCase):
    """Review 1, finding 3: every image build builds the mod jar from its own commit and requires its pin. Run
    42854477440 found the JDK stage calling curl, which the pinned JDK image does not have: now the source stage
    (pinned base, with curl) fetches the commit and the JDK stage runs only Gradle, with only the image's tools."""

    def test_no_image_includes_the_world_switch(self):
        switch = '/usr/share/aresos/desktop-world-switch'
        overlay = (ROOT / 'os/ci/overlay/Containerfile').read_text()
        checks = (ROOT / 'os/ci/image-checks.sh').read_text()
        self.assertNotIn(switch, overlay)
        self.assertIn(f'world_switch={switch}', checks)
        self.assertIn('test ! -e "$world_switch"', checks)
        self.assertIn('test ! -L "$world_switch"', checks)
        self.assertNotIn(switch, (ROOT / 'os/build.sh').read_text())
        self.assertFalse((CONFIG / switch.lstrip('/')).exists())

    BUILDER = next(mod['builder'] for mod in LOCK['mods'] if mod['file'] == 'aresos.jar')

    def test_the_containerfile_fetches_in_the_base_builds_in_the_pinned_jdk_and_configure_checks_it(self):
        containerfile = (ROOT / 'os/Containerfile').read_text()
        stages = [line.split() for line in containerfile.splitlines() if line.startswith('FROM ')]
        base = json.loads((ROOT / 'os/manifest/base.json').read_text())['reference']
        labwc_base = json.loads((ROOT / 'os/labwc/labwc.lock.json').read_text())['base']['reference']
        portal_toolchain = (ROOT / 'os/input-portal/toolchain.env').read_text()
        portal_builder, = re.findall(r'^BUILDER_IMAGE=(\S+)$', portal_toolchain, re.M)
        store, = re.findall(r'^FROM (ghcr\.io/ares-empire/aresos@sha256:[0-9a-f]{64}) AS locked-packages$', containerfile, re.M)
        # The workflow checks the first FROM against the pinned base; it stays first.
        self.assertEqual(stages, [['FROM', base, 'AS', 'source'],
                                  ['FROM', self.BUILDER, 'AS', 'mod-throwaway'],
                                  ['FROM', 'scratch', 'AS', 'mod-store-input'],
                                  ['FROM', 'source', 'AS', 'mod-release'],
                                  ['FROM', 'mod-${ARESOS_BUILD_KIND}', 'AS', 'mod'],
                                  ['FROM', base, 'AS', 'labwc-inputs'],
                                  ['FROM', labwc_base, 'AS', 'labwc'],
                                  ['FROM', portal_builder, 'AS', 'input-portal'], ['FROM', store, 'AS', 'locked-packages'],
                                  ['FROM', base, 'AS', 'packages'],
                                  ['FROM', 'packages', 'AS', 'aresos']])
        source_stage = containerfile.split(' AS source\n', 1)[1].split('\nFROM ', 1)[0]
        self.assertIn('RUN bash /tmp/aresos-mod/mod-build.sh source "$ARESOS_SOURCE_REVISION" /source', source_stage)
        mod_stage = containerfile.split(' AS mod-throwaway\n', 1)[1].split('\nFROM ', 1)[0]
        # Only mod/ crosses into the JDK stage, which runs only Gradle.
        self.assertEqual([line for line in mod_stage.splitlines() if line.startswith(('COPY', 'RUN'))],
                         ['COPY mod-build.sh /tmp/aresos-mod/mod-build.sh',
                          'COPY --from=source /source/mod /tmp/aresos-mod/mod',
                          'RUN bash /tmp/aresos-mod/mod-build.sh mod /tmp/aresos-mod/mod /out "$ARESOS_SOURCE_REVISION" throwaway'])
        portal_stage = containerfile.split(' AS input-portal\n', 1)[1].split('\nFROM ', 1)[0]
        self.assertEqual(portal_stage.splitlines(),
                         ['COPY --from=source /source/os/input-portal/ /src/', 'RUN bash /src/build.sh /src /out'])
        final = containerfile.split('FROM packages AS aresos', 1)[1]
        copy = final.index('COPY --from=mod /out/aresos.jar /tmp/aresos/minecraft/aresos.jar')
        self.assertLess(copy, final.index('build.sh configure'))
        build = (ROOT / 'os/build.sh').read_text()
        configure = build.split('if [[ $1 == packages ]]', 1)[1]
        # The mod jar step that ModJarPinTest runs is the configure step's own.
        self.assertIn(ModJarPinTest.CONFIGURE, configure.split('\nfi\n', 1)[1])
        self.assertIn("MOD_JAR_PINNED", configure)
        self.assertNotIn('aresos.jar', configure.split('\nfi\n', 1)[0])

    def test_check_build_and_the_pin_renewal_use_the_same_stages_as_every_image_build(self):
        script = (ROOT / 'os/ci/check-build.sh').read_text()
        build = script.split('build)', 1)[1].split(';;', 1)[0]
        self.assertNotIn('build-mod.sh', build)
        self.assertIn('test ! -e os/minecraft/aresos.jar', build)
        self.assertIn('--build-arg "ARESOS_SOURCE_REVISION=$revision"', build)
        self.assertIn('^MOD_SOURCE $revision [0-9a-f]{64}', build)
        self.assertIn('MOD_JAR_BUILT [0-9a-f]{64} from $revision', build)
        renew = (ROOT / 'os/ci/build-mod.sh').read_text()
        self.assertIn('sudo podman build --no-cache --target mod --format=oci --build-arg ARESOS_BUILD_KIND=throwaway', renew)
        self.assertIn('--file os/Containerfile os', renew)
        self.assertIn('python3 os/ci/builder-tools.py --check', renew)
        self.assertNotIn('podman run', renew, 'no second way to build the jar')

    def test_the_builder_tool_list_is_the_pinned_image(self):
        lines = (ROOT / 'os/minecraft/builder-tools.txt').read_text().splitlines()
        self.assertEqual(lines[0], f'# builder {self.BUILDER}', 'a new builder pin needs os/ci/builder-tools.py')
        tools = set(lines[3:])
        self.assertIn('java', tools)
        self.assertTrue({'curl', 'wget'}.isdisjoint(tools), 'the JDK image fetches nothing by itself')

    @unittest.skipUnless(LINUX, 'runs build.sh with the builder image\'s tools')
    def test_the_jdk_stage_needs_only_what_the_builder_image_has(self):
        # The mod stage's real script and the real gradlew, with a PATH of exactly the image's executables (from
        # minecraft/builder-tools.txt, linked to this system's copies). Java itself is a stand-in in JAVA_HOME.
        lines = (ROOT / 'os/minecraft/builder-tools.txt').read_text().splitlines()
        with tempfile.TemporaryDirectory() as folder:
            root = pathlib.Path(folder)
            tools = root / 'bin'
            tools.mkdir()
            for name in lines[3:]:
                host = shutil.which(name, path='/usr/bin:/bin:/usr/sbin:/sbin')
                if host and name != 'java':
                    (tools / name).symlink_to(host)
            jdk = root / 'jdk/bin'
            jdk.mkdir(parents=True)
            (jdk / 'java').write_text('#!/bin/sh\nprintf "%s\\n" "$@" > ../java-args\n'
                                      'mkdir -p build/libs\nprintf jar-bytes > build/libs/aresos-0.1.0.jar\n')
            (jdk / 'java').chmod(0o755)
            src = root / 'mod'
            (src / 'gradle/wrapper').mkdir(parents=True)
            shutil.copy(ROOT / 'mod/gradlew', src / 'gradlew')
            for name in ('gradle-wrapper.jar', 'gradle-wrapper.properties'):
                shutil.copy(ROOT / 'mod/gradle/wrapper' / name, src / 'gradle/wrapper' / name)
            (src / 'gradle.properties').write_text('version=0.1.0\n')
            env = {'PATH': str(tools), 'JAVA_HOME': str(root / 'jdk'), 'HOME': str(root)}
            bash = str(tools / 'bash')
            revision = 'cd' * 20
            result = subprocess.run([bash, str(ROOT / 'os/mod-build.sh'), 'mod', str(src), str(root / 'out'), revision, 'throwaway'],
                                    env=env, capture_output=True, text=True, timeout=60)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn(f'MOD_JAR_BUILT {hashlib.sha256(b"jar-bytes").hexdigest()} from {revision}', result.stdout)
            args = (root / 'java-args').read_text().splitlines()
            # The real gradlew ran to Java: it starts the wrapper jar with the task.
            self.assertEqual(args[args.index('-jar') + 1], str(src / 'gradle/wrapper/gradle-wrapper.jar'))
            self.assertEqual(args[-3:], ['--no-daemon', '--console=plain', 'jar'])
            # The same sandbox refuses what the image cannot do: fetching (run 42854477440's failure).
            fetch = subprocess.run([bash, str(ROOT / 'os/mod-build.sh'), 'source', revision, str(root / 'source')],
                                   env=env, capture_output=True, text=True, timeout=60)
            self.assertEqual(fetch.returncode, 127, fetch.stderr)
            self.assertIn('curl: command not found', fetch.stderr)

    @unittest.skipUnless(LINUX, 'runs build.sh with a stand-in for the network')
    def test_the_source_stage_fetches_only_build_inputs_from_the_named_commit(self):
        with tempfile.TemporaryDirectory() as folder:
            root = pathlib.Path(folder)
            revision = 'ab' * 20
            tree = root / f'AresOS-{revision}'
            (tree / 'mod/gradle/wrapper').mkdir(parents=True)
            (tree / 'mod/gradlew').write_text('#!/bin/sh\n')
            (tree / 'mod/gradlew').chmod(0o755)
            (tree / 'os').mkdir()
            (tree / 'os/unrelated').write_text('not extracted')
            portal = tree / 'os/input-portal'
            for directory in ('data', 'src', 'dev', 'harness'):
                (portal / directory).mkdir(parents=True)
                (portal / directory / 'sample').touch()
            for name in ('build.sh', 'toolchain.env', 'Cargo.toml', 'Cargo.lock', 'LICENSE', 'README.md'):
                (portal / name).touch()
            # Package 18c: control/ comes from the same fetch; docs/control/ is not it.
            (tree / 'control/aresos_control').mkdir(parents=True)
            (tree / 'control/launch.py').write_text('launcher')
            (tree / 'control/aresos_control/cli.py').write_text('cli')
            (tree / 'docs/control').mkdir(parents=True)
            (tree / 'docs/control/PLAN.md').write_text('not extracted')
            archive = root / 'source.tar.gz'
            subprocess.run(['tar', '-czf', str(archive), '-C', str(root), tree.name], check=True)
            stubs = root / 'bin'
            stubs.mkdir()
            # A stand-in for the network only: the pinned base has the real curl (build.sh packages uses it too).
            (stubs / 'curl').write_text('#!/bin/sh\nfor a; do case $prev in -o) out=$a;; esac; prev=$a; '
                                        f'url=$a; done\necho "$@" > {root}/curl-args\ncp {archive} "$out"\n')
            (stubs / 'curl').chmod(0o755)
            env = dict(os.environ, PATH=f'{stubs}:/usr/bin:/bin')
            result = subprocess.run(['bash', str(ROOT / 'os/mod-build.sh'), 'source', revision, str(root / 'out')],
                                    env=env, capture_output=True, text=True, timeout=60)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual((root / 'curl-args').read_text().split(),
                             ['-fsSL', '--proto', '=https', '--tlsv1.2', '--retry', '3', '-o',
                              (root / 'curl-args').read_text().split()[7],
                              f'https://codeload.github.com/Ares-Empire/AresOS/tar.gz/{revision}'])
            self.assertEqual(sorted(p.name for p in (root / 'out').iterdir()), ['control', 'mod', 'os'])
            self.assertEqual(sorted(str(p.relative_to(root / 'out/os')) for p in (root / 'out/os').rglob('*')),
                             ['input-portal', 'input-portal/Cargo.lock', 'input-portal/Cargo.toml',
                              'input-portal/LICENSE', 'input-portal/build.sh', 'input-portal/data',
                              'input-portal/data/sample', 'input-portal/src', 'input-portal/src/sample',
                              'input-portal/toolchain.env'])
            self.assertEqual(sorted(str(p.relative_to(root / 'out/control')) for p in (root / 'out/control').rglob('*')),
                             ['aresos_control', 'aresos_control/cli.py', 'launch.py'])
            self.assertTrue(os.access(root / 'out/mod/gradlew', os.X_OK))
            digest = hashlib.sha256(archive.read_bytes()).hexdigest()
            self.assertIn(f'MOD_SOURCE {revision} {digest}', result.stdout)
            for mode in ('source', 'mod'):
                for bad in ('unrecorded', 'main', 'ab' * 19, 'AB' * 20):
                    args = [bad, str(root / 'out2')] if mode == 'source' else [str(root / 'out/mod'), str(root / 'o'),
                                                                                bad]
                    refused = subprocess.run(['bash', str(ROOT / 'os/mod-build.sh'), mode, *args], env=env,
                                             capture_output=True, text=True, timeout=60)
                    self.assertNotEqual(refused.returncode, 0, (mode, bad))
                    self.assertIn('exact commit', refused.stderr)


def sha256(data):
    return hashlib.sha256(data).hexdigest()


class ModJarPinTest(unittest.TestCase):
    """The mod jar's pin binds releases only (integrator, 2026-11-13). A release build, the default everywhere, stops
    on a jar that is not its pin. A throwaway check build goes on, says so in one line and records the jar it carries.
    Both record it in the image's manifest, and the image check fails when the jar is not the recorded one. The
    tests run the real steps: build.sh configure's mod jar step, the checks of image-checks.sh and check-image.sh,
    and check-build.sh with stand-ins for podman and git."""

    CONFIGURE = "python3 - /tmp/aresos /usr/share/aresos <<'PY'\n"
    IMAGE_CHECK = "python3 - /usr/share/aresos <<'PY'\n"
    LOCK_CHECK = 'python3 - "$out/manifest" "$kind" <<\'PY\'\n'
    PIN = next(mod['sha256'] for mod in LOCK['mods'] if mod['file'] == 'aresos.jar')
    REVISION = 'ab' * 20
    UNPINNED = 'MOD_JAR_UNPINNED pin {pin}, built {built} from {revision}: throwaway mod jar differs from the desktop lock'

    def setUp(self):
        self.root = pathlib.Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.root)

    def heredoc(self, path, start):
        """The Python of the one heredoc that `start` opens in `path`."""
        text = (ROOT / path).read_text()
        self.assertEqual(text.count(start), 1, (path, start))
        return text.split(start, 1)[1].split('\nPY\n', 1)[0]

    def python(self, code, *args, env=None, cwd=None):
        env = {'PATH': os.environ.get('PATH', '/usr/bin:/bin'), **(env or {})}
        return subprocess.run([sys.executable, '-I', '-c', code, *map(str, args)], cwd=cwd, env=env,
                              capture_output=True, text=True, timeout=60)

    def configure(self, jar, pin=PIN, **env):
        """build.sh configure's mod jar step on a stand-in /tmp/aresos and /usr/share/aresos (after build.sh
        packages, which copies the desktop lock into the share). Returns the result, the share and the lock text."""
        work = pathlib.Path(tempfile.mkdtemp(dir=self.root))
        source, share = work / 'source', work / 'share'
        for folder in (source / 'minecraft', share / 'minecraft/mods', share / 'manifest'):
            folder.mkdir(parents=True)
        lock = json.loads(json.dumps(LOCK))
        next(mod for mod in lock['mods'] if mod['file'] == 'aresos.jar')['sha256'] = pin
        text = json.dumps(lock, indent=2) + '\n'
        (source / 'minecraft/desktop.lock.json').write_text(text)
        (share / 'minecraft/desktop.lock.json').write_text(text)
        (source / 'minecraft/aresos.jar').write_bytes(jar)
        result = self.python(self.heredoc('os/build.sh', self.CONFIGURE), source, share,
                             env={'ARESOS_SOURCE_REVISION': self.REVISION, **env})
        return result, share, text

    def record(self, share):
        return json.loads((share / 'manifest/aresos-mod.json').read_text())

    def test_a_release_build_stops_on_a_jar_that_is_not_its_pin(self):
        built = sha256(b'other bytes')
        # {} is the default (the Containerfile always passes the argument; build.sh treats a missing one alike).
        for env in ({}, {'ARESOS_BUILD_KIND': 'release'}):
            result, share, _ = self.configure(b'other bytes', **env)
            self.assertNotEqual(result.returncode, 0, env)
            self.assertIn(f'The AresOS mod jar is {built}; desktop.lock.json pins {self.PIN}',
                          result.stderr)
            self.assertNotIn('MOD_JAR', result.stdout)
            self.assertEqual(os.listdir(share / 'minecraft/mods'), [])
            self.assertEqual(os.listdir(share / 'manifest'), [])
        for kind in ('', 'lenient', 'Throwaway', 'throwaway '):
            result, share, _ = self.configure(b'other bytes', ARESOS_BUILD_KIND=kind)
            self.assertNotEqual(result.returncode, 0, kind)
            self.assertIn('release or throwaway', result.stderr)
            self.assertEqual(os.listdir(share / 'minecraft/mods'), [])
        for revision in ('unrecorded', 'ab' * 19, 'AB' * 20):
            result, share, _ = self.configure(b'jar', pin=sha256(b'jar'), ARESOS_SOURCE_REVISION=revision)
            self.assertNotEqual(result.returncode, 0, revision)
            self.assertIn('exact commit', result.stderr)

    def test_a_pinned_jar_is_installed_and_recorded_in_either_build(self):
        pin = sha256(b'jar bytes')
        for env in ({}, {'ARESOS_BUILD_KIND': 'release'}, {'ARESOS_BUILD_KIND': 'throwaway'}):
            result, share, text = self.configure(b'jar bytes', pin=pin, **env)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(result.stdout.splitlines(), [f'MOD_JAR_PINNED {pin}'])
            jar = share / 'minecraft/mods/aresos.jar'
            self.assertEqual(jar.read_bytes(), b'jar bytes')
            self.assertEqual(jar.stat().st_mode & 0o7777, 0o644)
            self.assertEqual(self.record(share), dict(sha256=pin, source_revision=self.REVISION, pinned_sha256=pin))
            self.assertEqual((share / 'minecraft/desktop.lock.json').read_text(), text, 'the lock is left as reviewed')

    def test_a_throwaway_build_goes_on_says_so_and_records_its_jar(self):
        built = sha256(b'other bytes')
        result, share, _ = self.configure(b'other bytes', ARESOS_BUILD_KIND='throwaway')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.splitlines(),
                         [self.UNPINNED.format(pin=self.PIN, built=built, revision=self.REVISION)])
        self.assertEqual((share / 'minecraft/mods/aresos.jar').read_bytes(), b'other bytes')
        self.assertEqual(self.record(share), dict(sha256=built, source_revision=self.REVISION, pinned_sha256=self.PIN))
        # The image's lock names the jar it carries and nothing else changes, so the desktop, which checks every
        # input against that lock before a start, accepts the jar the image really has.
        image_lock = json.loads((share / 'minecraft/desktop.lock.json').read_text())
        expected = json.loads(json.dumps(LOCK))
        next(mod for mod in expected['mods'] if mod['file'] == 'aresos.jar')['sha256'] = built
        self.assertEqual(image_lock, expected)
        self.assertIn((str(share / 'minecraft/mods/aresos.jar'), built),
                      desktop.pinned_files(image_lock, str(share / 'minecraft')))

    def test_the_image_check_fails_when_the_jar_is_not_the_recorded_one(self):
        check = self.heredoc('os/ci/image-checks.sh', self.IMAGE_CHECK)
        for jar, pin, kind, says in ((b'jar bytes', sha256(b'jar bytes'), 'release', 'its pin'),
                                     (b'other bytes', self.PIN, 'throwaway',
                                      f'NOT its pin {self.PIN} (throwaway build)')):
            _, share, _ = self.configure(jar, pin=pin, ARESOS_BUILD_KIND=kind)
            result = self.python(check, share)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(result.stdout.splitlines(),
                             [f'MOD_JAR_RECORDED {sha256(jar)} from {self.REVISION} {says}'])
        jar = share / 'minecraft/mods/aresos.jar'
        jar.write_bytes(b'changed after the record')
        result = self.python(check, share)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn(f'The mod jar in the image is {sha256(b"changed after the record")}; the image records '
                      f'{sha256(b"other bytes")}', result.stderr)
        jar.write_bytes(b'other bytes')
        record = self.record(share)
        for broken in (dict(record, source_revision='unrecorded'),
                       {k: record[k] for k in ('sha256', 'source_revision')}, dict(record, sha256=self.PIN)):
            (share / 'manifest/aresos-mod.json').write_text(json.dumps(broken))
            self.assertNotEqual(self.python(check, share).returncode, 0, broken)
        (share / 'manifest/aresos-mod.json').unlink()
        self.assertNotEqual(self.python(check, share).returncode, 0, 'no record')

    def test_check_image_holds_a_release_image_to_the_reviewed_locks(self):
        check = self.heredoc('os/ci/check-image.sh', self.LOCK_CHECK)

        def run(share, kind):
            manifest = pathlib.Path(tempfile.mkdtemp(dir=self.root))
            shutil.copytree(share / 'manifest', manifest, dirs_exist_ok=True)
            shutil.copy(share / 'minecraft/desktop.lock.json', manifest / 'desktop.lock.json')
            for name in ('packages.lock.json', 'google-chrome.lock.json'):
                shutil.copy(ROOT / 'os' / name, manifest / name)
            shutil.copy(ROOT / 'os/labwc/labwc.lock.json', manifest / 'labwc.lock.json')
            return self.python(check, manifest, kind, cwd=ROOT)

        _, share, _ = self.configure(b'other bytes', ARESOS_BUILD_KIND='throwaway')
        result = run(share, 'throwaway')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(f'Throwaway image: mod jar {sha256(b"other bytes")}, pin {self.PIN}', result.stdout)
        result = run(share, 'release')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn(f'A release image carries mod jar {sha256(b"other bytes")}, not its pin {self.PIN}',
                      result.stderr)
        # Anything else that differs from the reviewed lock still stops, in a throwaway build too.
        lock = json.loads((share / 'minecraft/desktop.lock.json').read_text())
        lock['prism']['version'] += '-changed'
        (share / 'minecraft/desktop.lock.json').write_text(json.dumps(lock))
        self.assertNotEqual(run(share, 'throwaway').returncode, 0)
        # A release image with its pin and the reviewed lock passes.
        shutil.copy(ROOT / 'os/minecraft/desktop.lock.json', share / 'minecraft/desktop.lock.json')
        (share / 'manifest/aresos-mod.json').write_text(json.dumps(
            dict(sha256=self.PIN, source_revision=self.REVISION, pinned_sha256=self.PIN)))
        for kind in ('release', 'throwaway'):
            result = run(share, kind)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertNotIn('Throwaway image', result.stdout)

    @unittest.skipUnless(LINUX, 'runs check-build.sh with stand-ins for podman and git')
    def test_only_the_check_build_job_builds_a_throwaway_image(self):
        built = sha256(b'other bytes')
        pinned = f'MOD_JAR_PINNED {self.PIN}'
        unpinned = self.UNPINNED.format(pin=self.PIN, built=built, revision=self.REVISION)

        def run(job, line, *, omit=None, count=2, verified_kind=None, release_receipt=True, gradle=False):
            work = pathlib.Path(tempfile.mkdtemp(dir=self.root))
            (work / 'os/ci').mkdir(parents=True)
            shutil.copy(ROOT / 'os/ci/check-build.sh', work / 'os/ci/check-build.sh')
            (work / 'os/manifest').mkdir()
            shutil.copy(ROOT / 'os/manifest/base.json', work / 'os/manifest/base.json')
            (work / 'os/packages.lock.json').write_text('{"packages": [{}, {}]}\n')
            (work / 'os/ci/pull-package-store.sh').write_text('test "$1" = check\necho "package-store check" >> sudo-args\n')
            # The image checks are where these stand-ins stop the script.
            (work / 'os/ci/check-image.sh').write_text('echo "$@" > check-image-args\nexit 3\n')
            stubs = work / 'bin'
            stubs.mkdir()
            receipt = f'MOD_JAR_PREBUILT {self.PIN} tree {"f" * 40} from {"1" * 40} run 42'
            built_line = f'MOD_JAR_BUILT {built} from {self.REVISION}'
            mod_lines = [built_line] if job == 'check-build' else ([receipt] if release_receipt else [])
            if gradle:
                mod_lines.append(built_line)
            for name, body in (('git', f'echo {self.REVISION}'),
                               ('python3', f'if [ "$4" = log ]; then echo "{receipt}"; fi'),
                               ('sudo', 'echo "$@" >> sudo-args\nif [ "$2" = build ]; then\n'
                                        f'echo "MOD_SOURCE {self.REVISION} {"c" * 64}"\n'
                                        + ''.join(f'echo "{marker}"\n' for marker in mod_lines)
                                        + 'printf "%s\\n" "$STUB_LINE" "$STUB_PACKAGES"\nfi\n')):
                (stubs / name).write_text('#!/bin/sh\n' + body)
                (stubs / name).chmod(0o755)
            kind = verified_kind or ('throwaway' if job == 'check-build' else 'release')
            markers = {
                'LOCKED_RPMS_CHECKED': f'{count} files, all signed by {"e" * 40} kind={kind}',
                'LOCKED_RPM_TRANSACTION': '3 additions (including Chrome), 1 older replacements',
                'DESKFLOW_STABLE_RECEIPT': 'run=123 nevra=deskflow-0:1.0-1.fc44.x86_64',
            }
            if job == 'check-build':
                del markers['DESKFLOW_STABLE_RECEIPT']
            packages = '\n'.join(f'{marker} {value}' for marker, value in markers.items() if marker != omit)
            env = {'PATH': f'{stubs}:/usr/bin:/bin', 'STUB_LINE': line, 'STUB_PACKAGES': packages,
                   **({'GITHUB_JOB': job} if job else {})}
            result = subprocess.run(['bash', 'os/ci/check-build.sh', 'build'], cwd=work, env=env, capture_output=True,
                                    text=True, timeout=60)
            preflight, build, *_ = (work / 'sudo-args').read_text().splitlines()
            self.assertEqual(preflight, 'package-store check')
            self.assertTrue(build.startswith('podman build --pull=missing '))
            images = work / 'check-image-args'
            return result, build, images.read_text().split() if images.exists() else None

        for options, missing in (({'omit': 'LOCKED_RPMS_CHECKED'}, 'LOCKED_RPMS_CHECKED'),
                                 ({'count': 32}, 'LOCKED_RPMS_CHECKED'),
                                 ({'verified_kind': 'throwaway'}, 'LOCKED_RPMS_CHECKED'),
                                 ({'omit': 'LOCKED_RPM_TRANSACTION'}, 'LOCKED_RPM_TRANSACTION'),
                                 ({'omit': 'DESKFLOW_STABLE_RECEIPT'}, 'DESKFLOW_STABLE_RECEIPT')):
            with self.subTest(options=options):
                result, _, images = run('release-27', pinned, **options)
                self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
                self.assertIn(f'missing {missing}', result.stderr)
                self.assertIsNone(images)

        for job in (None, 'release-27', 'regressions'):
            # Every caller but the check-build job builds a release: with the pin it goes on to the image checks...
            result, build, images = run(job, pinned)
            self.assertEqual(result.returncode, 3, (job, result.stderr))
            self.assertIn('--build-arg ARESOS_BUILD_KIND=release', build)
            self.assertEqual(images, ['localhost/aresos:check', 'release'])
            # ...and without it (no MOD_JAR_PINNED line) it stops before them.
            result, build, images = run(job, unpinned)
            self.assertNotIn(result.returncode, (0, 3), job)
            self.assertIn('--build-arg ARESOS_BUILD_KIND=release', build)
            self.assertIsNone(images)
            self.assertNotIn('::warning', result.stdout)
        for options, refusal in (({'release_receipt': False}, 'missing the pinned MOD_JAR_PREBUILT'),
                                 ({'gradle': True}, 'contains MOD_JAR_BUILT')):
            with self.subTest(options=options):
                result, _, images = run('release-30-dry-run', pinned, **options)
                self.assertEqual(result.returncode, 1)
                self.assertIn(refusal, result.stderr)
                self.assertIsNone(images)
        for line in (pinned, unpinned):
            result, build, images = run('check-build', line)
            self.assertEqual(result.returncode, 3, result.stderr)
            self.assertIn('--build-arg ARESOS_BUILD_KIND=throwaway', build)
            self.assertEqual(images, ['localhost/aresos:check', 'throwaway'])
            warnings = [l for l in result.stdout.splitlines() if l.startswith('::warning')]
            self.assertEqual(warnings,
                             [f'::warning title=Mod jar is not its pin::{unpinned}'] if line == unpinned else [])

    def test_a_release_is_the_default_and_only_the_job_that_cannot_publish_throws_away(self):
        import yaml
        containerfile = (ROOT / 'os/Containerfile').read_text()
        packages, final = containerfile.split('FROM packages AS aresos\n', 1)
        packages = packages.rsplit(' AS packages\n', 1)[1]
        self.assertIn('ARG ARESOS_BUILD_KIND=release\n', packages)
        self.assertIn('build.sh packages "$ARESOS_BUILD_KIND"', packages)
        self.assertIn('\nARG ARESOS_BUILD_KIND=release\n', final)
        self.assertIn('ARG ARESOS_BUILD_KIND=release\n', containerfile.split('FROM ', 1)[0])
        self.assertIn('FROM mod-${ARESOS_BUILD_KIND} AS mod\n', containerfile)
        self.assertEqual(containerfile.count('ARESOS_BUILD_KIND='), 3, 'the selector, packages and final stages default to release')
        workflow = (ROOT / '.github/workflows/os-image.yml').read_text()
        jobs = yaml.load(workflow, Loader=yaml.BaseLoader)['jobs']
        # Read-only: no write permission and no id-token, so it cannot push or sign. actions and packages read are
        # what package 42's guard step may reach (review 1 of package 42, S3); the checkout keeps no token.
        self.assertEqual(jobs['check-build']['permissions'], {'contents': 'read', 'packages': 'read', 'actions': 'read'})
        self.assertEqual(jobs['check-build']['steps'][0]['with'], {'persist-credentials': 'false'})
        callers = sorted(name for name, job in jobs.items()
                         if any('os/ci/check-build.sh' in step.get('run', '') for step in job.get('steps', [])))
        self.assertEqual(callers, ['check-build', 'release-dry-run', 'release-publish'])
        for name in ('ARESOS_BUILD_KIND', 'GITHUB_JOB'):
            self.assertNotIn(name, workflow, 'no job chooses the build kind by itself')


class MemoryProtectionFilesTest(unittest.TestCase):
    """Review 1, finding 9: the session (compositor, supervisor, recovery terminal) and every ancestor are protected;
    systemd-oomd avoids the session scope. The VM check reads the effective values."""

    def test_drop_ins(self):
        units = CONFIG / 'usr/lib/systemd/system'
        for slice_ in ('user.slice', 'user-1001.slice'):
            lines = [l for l in (units / f'{slice_}.d/50-aresos-recovery.conf').read_text().splitlines()
                     if l and not l.startswith('#')]
            self.assertEqual(lines, ['[Slice]', 'MemoryLow=1G'], slice_)
        lines = [l for l in (units / 'session-.scope.d/50-aresos-recovery.conf').read_text().splitlines()
                 if l and not l.startswith('#')]
        self.assertEqual(lines, ['[Scope]', 'MemoryLow=1G', 'ManagedOOMPreference=avoid'])
        checks = (ROOT / 'os/ci/overlay/checks.py').read_text()
        for name in ('def memory_protection', 'def memory_pressure', 'def desktop_jvm'):
            self.assertIn(name, checks)


@unittest.skipUnless(LINUX, 'runs stand-in pressure sources')
class DesktopCredentialCheckTest(unittest.TestCase):
    def setUp(self):
        paths = [str(ROOT / 'os/ci'), str(ROOT / 'os/ci/overlay')]
        sys.path[:0] = paths
        self.addCleanup(lambda: [sys.path.remove(path) for path in paths])
        import checks
        self.checks = checks

    def test_raw_excerpts_fail_with_only_the_excerpt_name(self):
        nonce, token = desktop.new_token(), desktop.secrets.token_urlsafe(32)
        credentials = self.checks.desktop_credentials(dict(nonce=nonce, view_token=token))
        for name, as_bytes in (('supervisor_log', False), ('prism_log', False), ('wrapper_output', True),
                               ('wrapper communicate output', True)):
            for kind, value in (('nonce', nonce), ('view_token', token)):
                with self.subTest(name=name, field=kind), self.assertRaises(AssertionError) as failure:
                    text = f'before{value}after'
                    self.checks.checked_excerpt(name, text.encode() if as_bytes else text, credentials)
                self.assertTrue(str(failure.exception) == f'{name} contains a desktop credential')
        self.assertEqual(self.checks.checked_excerpt('wrapper_output', b'clean', credentials), 'clean')

    def test_status_guard_reads_both_credentials_from_the_runtime_file(self):
        nonce, token = desktop.new_token(), desktop.secrets.token_urlsafe(32)
        with tempfile.TemporaryDirectory() as root:
            runtime = pathlib.Path(root) / 'desktop-runtime.json'
            desktop.write_atomic(str(runtime), json.dumps(dict(nonce=nonce, view_token=token)), 0o600)
            with mock.patch.object(self.checks, 'DESKTOP_RUNTIME', runtime), mock.patch.object(self.checks, 'run') as run:
                for field in ('stdout', 'stderr'):
                    for kind, value in (('nonce', nonce), ('view_token', token)):
                        with self.subTest(excerpt=field, field=kind):
                            run.return_value = dict(returncode=1, stdout='', stderr='')
                            run.return_value[field] = value
                            with self.assertRaises(AssertionError) as failure:
                                self.checks.desktop_status()
                            self.assertTrue(str(failure.exception) == f'status {field} contains a desktop credential')

    def test_process_assertion_details_include_only_pids_and_commands(self):
        helper = dict(pid=10, cmdline=['python3', '/usr/libexec/aresos-shell'],
                      env={'ARESOS_VIEW_TOKEN': desktop.secrets.token_urlsafe(32)})
        self.assertTrue(self.checks.process_commands([helper]) == [(helper['pid'], helper['cmdline'])])


class DesktopJvmCheckTest(unittest.TestCase):
    def test_wait_for_the_locked_java(self):
        paths = [str(ROOT / 'os/ci'), str(ROOT / 'os/ci/overlay')]
        sys.path[:0] = paths
        self.addCleanup(lambda: [sys.path.remove(path) for path in paths])
        import checks

        java = '/fixture/bin/java'
        launcher = '/fixture/bin/systemd-run'
        cases = [
            ('already Java', [java], [0], None, []),
            ('execs Java', [launcher, java], [0, 0], None, [mock.call(0.1)]),
            ('stays systemd-run', [launcher, launcher], [0, 9.95, 10], launcher, [mock.call(10 - 9.95)]),
            ('is gone at once', [FileNotFoundError], [0], 'ended before it became', []),
            ('exits while waiting', [launcher, FileNotFoundError], [0, 0], 'ended before it became', [mock.call(0.1)]),
        ]
        for label, executables, times, error, sleeps in cases:
            with (self.subTest(label=label), mock.patch.object(checks.os, 'readlink', side_effect=executables) as exe,
                  mock.patch.object(checks.time, 'monotonic', side_effect=times),
                  mock.patch.object(checks.time, 'sleep') as sleep):
                if error:
                    with self.assertRaisesRegex(AssertionError, error):
                        checks.wait_for_java(42, java)
                else:
                    checks.wait_for_java(42, java)
                self.assertEqual(exe.call_args_list, [mock.call('/proc/42/exe')] * len(executables))
                self.assertEqual(sleep.call_args_list, sleeps)
        with self.subTest(label='a real process, its program named by a link'):
            checks.wait_for_java(os.getpid(), sys.executable)


class PressureCheckTest(unittest.TestCase):
    """Review 2, finding 9: the VM check passes only with real, proven pressure (checks.py, run in the VM)."""

    def setUp(self):
        sys.path[:0] = [str(ROOT / 'os/ci'), str(ROOT / 'os/ci/overlay')]
        self.addCleanup(lambda: [sys.path.remove(p) for p in (str(ROOT / 'os/ci'), str(ROOT / 'os/ci/overlay'))])
        import checks
        self.checks = checks
        alive = {'labwc': (10, '0::/s'), 'supervisor': (11, '0::/s'), 'keeper': (12, '0::/s'),
                 'recovery terminal': (13, '0::/s')}
        self.evidence = {'kernel': ['Out of memory: Killed process 1 (python3)'], 'oomd': [], 'unit': '',
                         'proven': True}
        for name, value in (('survivors', lambda: dict(alive)), ('timed_status', lambda: 0.1),
                            ('desktop_status', lambda: {'state': 'RECOVERY'}),
                            ('oom_evidence', lambda pid: self.evidence), ('PRESSURE_MIN_MIB', 128)):
            patch = mock.patch.object(checks, name, value)
            patch.start()
            self.addCleanup(patch.stop)

    def source(self, script):
        patch = mock.patch.object(self.checks, 'pressure_command', lambda: ['/bin/sh', '-c', script])
        patch.start()
        self.addCleanup(patch.stop)

    SCOPE = 'echo "SCOPE $$ 0::/user.slice/user-1001.slice/user@1001.service/aresos.slice/aresos-ci-pressure.scope"; '
    GROW = 'for n in 64 128 192 256; do echo "ALLOCATED $n"; sleep 0.6; done; '

    def test_real_pressure_passes(self):
        self.source(self.SCOPE + self.GROW + 'kill -9 $$')
        result = self.checks.memory_pressure()
        self.assertEqual((result['allocated_mib'], result['hog_exit']), (256, -9))
        self.assertTrue(result['status_seconds'])

    def test_anything_short_of_proven_pressure_fails(self):
        cases = {
            'the launcher fails': ('echo "Failed to start transient scope unit: Access denied" >&2; exit 1',
                                   'never ran in its scope'),
            'another scope': ('echo "SCOPE $$ 0::/user.slice/session-2.scope"; ' + self.GROW + 'kill -9 $$',
                              'ran elsewhere'),
            'python fails at once': (self.SCOPE + 'echo "Traceback"; exit 1', 'ended before it made pressure'),
            'ends by itself': (self.SCOPE + self.GROW + 'exit 1', 'was not killed'),
        }
        for name, (script, expected) in cases.items():
            with self.subTest(name):
                self.source(script)
                with self.assertRaises(AssertionError) as caught:
                    self.checks.memory_pressure()
                self.assertIn(expected, str(caught.exception))
        with self.subTest('killed without OOM evidence'):
            self.source(self.SCOPE + self.GROW + 'kill -9 $$')
            self.evidence = {'kernel': [], 'oomd': [], 'unit': 'Result=success', 'proven': False}
            with self.assertRaises(AssertionError) as caught:
                self.checks.memory_pressure()
            self.assertIn('no kernel or systemd-oomd record', str(caught.exception))
        with self.subTest('the supervisor does not answer'):
            self.evidence = dict(self.evidence, proven=True)
            with mock.patch.object(self.checks, 'timed_status', lambda: None):
                with self.assertRaises(AssertionError) as caught:
                    self.checks.memory_pressure()
            self.assertIn('did not answer', str(caught.exception))


class CoverFontCheckTest(unittest.TestCase):
    """Package 23b, review 1 finding 1: the VM's cover step requires Space Grotesk from fontconfig as ares in the real
    session, for both faces the cover draws (checks.py, run in the VM)."""

    ENV = ['runuser', '-u', 'ares', '--', 'env', '-i', 'HOME=/var/home/ares', 'WAYLAND_DISPLAY=wayland-0']

    def setUp(self):
        sys.path[:0] = [str(ROOT / 'os/ci'), str(ROOT / 'os/ci/overlay')]
        self.addCleanup(lambda: [sys.path.remove(p) for p in (str(ROOT / 'os/ci'), str(ROOT / 'os/ci/overlay'))])
        import checks
        self.checks = checks
        self.calls = []

    def answer(self, files, returncode=0):
        def run(*args, **kwargs):
            self.calls.append(list(args))
            if args[-3:-1] == ('-f', '%{file}'):
                return dict(returncode=returncode, stdout=files[args[-1]], stderr='')
            return dict(returncode=0, stdout='/usr/share/fonts 0\n/usr/share/fonts/aresos 0\n', stderr='')
        patch = mock.patch.object(self.checks, 'run', run)
        patch.start()
        self.addCleanup(patch.stop)

    def test_both_faces_from_the_aresos_font_pass(self):
        font = '/usr/share/fonts/aresos/SpaceGrotesk-Variable.ttf'
        self.assertEqual(self.checks.SPACE_GROTESK, font)
        self.answer({'Space Grotesk:bold': font, 'Space Grotesk': font})
        self.assertEqual(self.checks.session_fonts(self.ENV), {'Space Grotesk:bold': font, 'Space Grotesk': font})
        self.assertEqual(self.calls, [[*self.ENV, '/usr/bin/fc-match', '-f', '%{file}', 'Space Grotesk:bold'],
                                      [*self.ENV, '/usr/bin/fc-match', '-f', '%{file}', 'Space Grotesk']])

    def test_any_other_font_fails(self):
        font, noto = self.checks.SPACE_GROTESK, '/usr/share/fonts/google-noto-vf/NotoSans[wght].ttf'
        for files in ({'Space Grotesk:bold': noto, 'Space Grotesk': noto},
                      {'Space Grotesk:bold': font, 'Space Grotesk': noto},
                      {'Space Grotesk:bold': noto, 'Space Grotesk': font},
                      {'Space Grotesk:bold': '', 'Space Grotesk': ''}):
            with self.subTest(files=files):
                self.answer(files)
                with self.assertRaises(AssertionError) as caught:
                    self.checks.session_fonts(self.ENV)
                self.assertIn('does not give the cover Space Grotesk', str(caught.exception))
                self.assertIn(noto if noto in files.values() else "''", str(caught.exception))
        with self.subTest('fc-match fails'):
            self.answer({'Space Grotesk:bold': font, 'Space Grotesk': font}, returncode=1)
            with self.assertRaises(AssertionError):
                self.checks.session_fonts(self.ENV)


class SessionFilesTest(unittest.TestCase):
    def test_autostart_runs_the_supervisor_instead_of_a_terminal(self):
        lines = [l for l in (CONFIG / 'usr/share/aresos/labwc/autostart').read_text().splitlines()
                 if l and not l.startswith('#')]
        self.assertEqual(lines, ['/usr/bin/dbus-update-activation-environment WAYLAND_DISPLAY XDG_CURRENT_DESKTOP',
                                 '/usr/libexec/kf6/polkit-kde-authentication-agent-1 &',
                                 '/usr/libexec/aresos-deskflow-login &',
                                 '/usr/libexec/aresos-desktop session &'])

    def test_recovery_terminal_shortcut_is_kept(self):
        rc = (CONFIG / 'usr/share/aresos/labwc/rc.xml').read_text()
        self.assertIn('<keybind key="W-C-Escape" allowWhenInhibited="yes">', rc)
        import xml.etree.ElementTree as ET
        recovery = ET.fromstring(rc).find(".//keybind[@key='W-C-Escape']")
        self.assertIn("/usr/bin/sh -c '/usr/libexec/aresos-input-portal --release; exec /usr/bin/aresos-terminal --recovery'", [action.get('command') for action in recovery])
        self.assertIn('<windowRule identifier="aresos-desktop" serverDecoration="no"><action name="Maximize" />', rc)
        # Package 40: the desktop stays below every app window. Never skipTaskbar: the helper tracks the desktop by
        # its foreign-toplevel handle.
        self.assertIn('<windowRule identifier="aresos-desktop"><action name="ToggleAlwaysOnBottom" /></windowRule>', rc)
        self.assertEqual(rc.count('ToggleAlwaysOnBottom'), 1)
        self.assertNotIn('skipTaskbar', rc)

    def test_the_recovery_shortcut_also_ends_the_cover(self):
        # Release the native home's keyboard grab even if the supervisor is stuck. Release a Deskflow capture
        # before the terminal starts. A separate action hides the cover.
        import xml.etree.ElementTree as ET
        root = ET.parse(CONFIG / 'usr/share/aresos/labwc/rc.xml').getroot()
        binds = [bind for bind in root.iter('keybind') if bind.get('key') == 'W-C-Escape']
        self.assertEqual(len(binds), 1)
        self.assertEqual([(action.get('name'), action.get('command')) for action in binds[0]],
                         [('Execute', '/usr/bin/systemctl --user kill --signal=SIGKILL aresos-home.scope'),
                          ('Execute', "/usr/bin/sh -c '/usr/libexec/aresos-input-portal --release; exec /usr/bin/aresos-terminal --recovery'"),
                          ('Execute', '/usr/libexec/aresos-desktop hide-cover')])
        self.assertTrue(os.access(CONFIG / 'usr/libexec/aresos-desktop', os.X_OK))

    def test_the_cover_is_borderless_fullscreen_and_on_top(self):
        import xml.etree.ElementTree as ET
        root = ET.parse(CONFIG / 'usr/share/aresos/labwc/rc.xml').getroot()
        rules = [rule for rule in root.iter('windowRule') if rule.get('identifier') == 'aresos.cover']
        self.assertEqual(len(rules), 1)
        self.assertEqual(rules[0].get('serverDecoration'), 'no')
        self.assertEqual([action.get('name') for action in rules[0]], ['ToggleFullscreen', 'ToggleAlwaysOnTop'])
        # The hub's own rule stays byte for byte as the image checks grep it.
        self.assertIn('<windowRule identifier="aresos-desktop" serverDecoration="no"><action name="Maximize" />'
                      '</windowRule>\n', (CONFIG / 'usr/share/aresos/labwc/rc.xml').read_text())
        self.assertTrue(os.access(CONFIG / 'usr/libexec/aresos-cover', os.X_OK))
        self.assertIn('/usr/libexec/aresos-cover', (ROOT / 'os/build.sh').read_text())

    def test_the_image_rebuilds_its_font_cache_after_config_is_copied(self):
        # Review 1, finding 1: on the deployed image (/usr at mtime 0) fontconfig keeps any cache it has, so the
        # cache is rebuilt in the configure step, which runs after the Containerfile copied config/ (the fonts).
        script = (ROOT / 'os/build.sh').read_text()
        lines = script.splitlines()
        self.assertEqual(lines.count('fc-cache --system-only --really-force'), 1)
        configure = script.index('\n' + ModJarPinTest.CONFIGURE)
        self.assertGreater(script.index('\nfc-cache --system-only --really-force\n'), configure)
        containerfile = (ROOT / 'os/Containerfile').read_text()
        self.assertLess(containerfile.index('cp -a /tmp/aresos/config/. /'), containerfile.index('build.sh configure'))

    def test_supervisor_and_wrapper_run_absolute_commands_only(self):
        for name in ('aresos-desktop', 'aresos-desktop-java'):
            text = (CONFIG / 'usr/libexec' / name).read_text()
            self.assertTrue(text.startswith('#!/usr/bin/python3\n'), name)
            self.assertNotIn('shell=True', text)
            self.assertNotIn('execvp', text)
        for command in desktop.VIEW_COMMAND + [desktop.PRISM, desktop.SYSTEMD_RUN, desktop.HELPER, desktop.SELF,
                                               desktop.WRAPPER, desktop.COVER, desktop.PRISM_START]:
            if command.startswith('-'):
                continue
            self.assertTrue(command.startswith('/usr/'), command)
        self.assertEqual(desktop.prism_command(LOCK, 'x')[0], '/usr/bin/systemd-run')

    def test_the_view_is_set_up_like_the_recovery_terminal(self):
        rc = (CONFIG / 'usr/share/aresos/desktop-view.bashrc').read_text()
        self.assertIn('. /usr/share/aresos/bashrc\n', rc)
        self.assertNotIn('.bashrc"', rc)
        self.assertIn('retry() { /usr/libexec/aresos-desktop retry; }', rc)
        source = (CONFIG / 'usr/libexec/aresos-desktop').read_text()
        self.assertIn("env['ARESOS_TERMINAL'] = 'recovery'", source)


# ---------------------------------------------------------------- Linux: the real wrapper and the real loop


def kill_unreaped(child):
    """SIGKILL the wrapper's child from outside and wait until it has ended, without reaping it."""
    os.kill(child.pid, signal.SIGKILL)
    os.waitid(os.P_PID, child.pid, os.WEXITED | os.WNOWAIT)


def outside_kill(step, when):
    """Stand-ins for the real wrapper's functions that let a SIGKILL from outside land at an exact point of its
    stop, without sleeps. Step 1 is the wrapper's SIGTERM, step 2 its SIGKILL after the stop window. The kill lands
    right `before` that step (the wrapper then finds that Java has ended and sends nothing: review 5, finding 1), or
    `after` the wrapper's look at Java inside that step (it saw Java running, and its signal reaches a Java that
    has just been killed: review 4, finding 1)."""
    real_send, real_ended, steps = wrapper.send, wrapper.ended, [0]

    def send(child, signum, sent):
        steps[0] += 1
        if steps[0] == step and when == 'before':
            kill_unreaped(child)
        return real_send(child, signum, sent)

    def ended(child):
        result = real_ended(child)
        if steps[0] == step and when == 'after' and not result:
            steps[0] += 1  # once
            kill_unreaped(child)
        return result
    return dict(send=send, ended=ended)


def run_wrapper_here(java, environ, cwd):
    """The real wrapper's main() in this process. What the end of its own process would undo is undone here: its
    signal handlers are put back, and the desktop lock it holds until then is released."""
    handlers = {number: signal.getsignal(number) for number in wrapper.FORWARDED}
    lock = os.path.join(environ['XDG_RUNTIME_DIR'], 'aresos/desktop.lock')
    old = os.getcwd()
    os.chdir(cwd)
    try:
        return wrapper.main([str(CONFIG / 'usr/libexec/aresos-desktop-java'), str(java)], environ=environ)
    finally:
        os.chdir(old)
        for number, handler in handlers.items():
            signal.signal(number, handler)
        for name in os.listdir('/proc/self/fd'):
            try:
                if os.readlink(f'/proc/self/fd/{name}') == lock:
                    os.close(int(name))
            except OSError:
                pass


FAKE_JAVA = textwrap.dedent('''\
    #!/usr/bin/python3
    import json, os, signal, sys, threading, time
    if os.environ.get('FAKE_JAVA_TERM') == 'ignore':
        signal.signal(signal.SIGTERM, signal.SIG_IGN)
    if os.environ.get('FAKE_JAVA_KILL_AFTER'):
        threading.Timer(float(os.environ['FAKE_JAVA_KILL_AFTER']), lambda: os.kill(os.getpid(), 9)).start()
    record = os.environ.get('FAKE_JAVA_RECORD')
    if record:
        with open('/proc/self/cgroup') as source:
            cgroup = source.read()
        with open(record, 'w') as output:
            line = [l for l in cgroup.splitlines() if l.startswith('0::')][0]
            try:
                high = open('/sys/fs/cgroup' + line[3:] + '/memory.high').read().strip()
            except OSError:
                high = None
            json.dump({'argv': sys.argv, 'env': dict(os.environ), 'stdin': sys.stdin.readline(), 'cgroup': cgroup,
                       'pid': os.getpid(), 'memory_high': high}, output)
    time.sleep(float(os.environ.get('FAKE_JAVA_SLEEP', '0')))
    sys.exit(int(os.environ.get('FAKE_JAVA_EXIT', '0')))
''')


@unittest.skipUnless(LINUX, 'Unix sockets, pidfds and prctl')
class WrapperTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = pathlib.Path(folder.name)
        self.run_dir = self.root / 'aresos'
        self.run_dir.mkdir(mode=0o700)
        self.java = self.root / 'java'
        self.java.write_text(FAKE_JAVA)
        self.java.chmod(0o755)
        self.requests = []
        # The exit record goes where the supervisor says: its state folder, outside the runtime folder.
        self.record = self.root / 'state/aresos/desktop-exit.json'
        self.reply = {'ok': True, 'launch': 'L1', 'env': {'ARESOS_LAUNCH_NONCE': 'n' * 32,
                                                          'ARESOS_DESKTOP_INSTANCE': 'desk-1',
                                                          'PATH': desktop.SYSTEM_PATH},
                      'scope': [], 'unit': None, 'session': 'desk-1', 'record': str(self.record)}
        self.started_reply = {'ok': True}
        self.drop_started = False
        self.drop_delay = 0.0
        self.connections = 0
        self.listener = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.listener.bind(str(self.run_dir / 'desktop.sock'))
        self.listener.listen(4)
        self.serving = threading.Thread(target=self.serve, daemon=True)
        self.serving.start()

    def serve(self):
        while True:
            try:
                conn, _ = self.listener.accept()
            except OSError:
                return
            self.connections += 1
            number = self.connections
            with conn:
                buffer, open_ = b'', True
                while open_:
                    data = conn.recv(65536)
                    if not data:
                        break
                    buffer += data
                    while b'\n' in buffer:
                        line, buffer = buffer.split(b'\n', 1)
                        request = json.loads(line)
                        self.requests.append(dict(request, connection=number))
                        if request['op'] == 'jvm_started' and self.drop_started:
                            time.sleep(self.drop_delay)
                            open_ = False  # the hand-off breaks: no answer, the connection closes
                            break
                        reply = {'jvm_start': self.reply, 'jvm_started': self.started_reply}.get(request['op'],
                                                                                                 {'ok': True})
                        conn.sendall((json.dumps(reply) + '\n').encode())

    def tearDown(self):
        self.listener.close()

    def wrap(self, *args, env=None, stdin=b'launch\n'):
        environ = {'XDG_RUNTIME_DIR': str(self.root), 'INST_ID': 'AresDesktop', 'HOME': str(self.root),
                   'INST_DIR': str(self.root / 'instance'),
                   'FAKE_JAVA_RECORD': str(self.root / 'record.json'), 'PATH': '/usr/lib/prismlauncher/bin:/usr/bin',
                   'LD_PRELOAD': '', 'QT_PLUGIN_PATH': '/usr/lib/prismlauncher/shared/lib/plugins'}
        environ.update(env or {})
        return subprocess.run([sys.executable, str(CONFIG / 'usr/libexec/aresos-desktop-java'), str(self.java),
                               *args], env=environ, input=stdin, capture_output=True, timeout=60, cwd=self.root)

    def test_the_game_gets_the_supervisors_environment_and_its_exit_is_reported(self):
        result = self.wrap('-Xmx3072m', 'org.prismlauncher.EntryPoint',
                           env={'FAKE_JAVA_EXIT': '3', 'ARESOS_VIEW_TOKEN': desktop.new_token()})
        self.assertEqual(result.returncode, 3, result.stderr)
        record = json.loads((self.root / 'record.json').read_text())
        self.assertEqual(record['argv'][1:], ['-Xmx3072m', 'org.prismlauncher.EntryPoint'])
        self.assertEqual(record['stdin'], 'launch\n')
        self.assertEqual(record['env']['ARESOS_LAUNCH_NONCE'], 'n' * 32)
        self.assertEqual(record['env']['PATH'], desktop.SYSTEM_PATH)
        self.assertNotIn('QT_PLUGIN_PATH', record['env'])
        self.assertFalse('ARESOS_VIEW_TOKEN' in record['env'])
        self.assertNotIn('LD_PRELOAD', record['env'])
        ops = [r['op'] for r in self.requests]
        self.assertEqual(ops, ['jvm_start', 'jvm_started', 'jvm_exited'])
        start, started, exited = self.requests
        self.assertEqual((start['java'], start['instance']), (str(self.java), 'AresDesktop'))
        self.assertEqual((start['instance_dir'], start['cwd']), (str(self.root / 'instance'), str(self.root)))
        self.assertEqual(started['pid'], exited['pid'])
        self.assertEqual((exited['status'], exited['launch']), (3, 'L1'))
        # The same facts are in the exit record, bound to the launch, the session and the process. It is not in
        # the runtime folder, which a reboot clears (review 5, finding 3).
        record = json.loads(self.record.read_text())
        self.assertEqual({key: exited[key] for key in record}, record)
        self.assertEqual((record['launch'], record['session'], record['pid'], record['status'], record['sent'],
                          record['reason']), ('L1', 'desk-1', started['pid'], 3, [], None))
        self.assertIsInstance(record['ticks'], int)
        self.assertEqual(oct(self.record.stat().st_mode & 0o777), '0o600')
        self.assertFalse((self.run_dir / 'desktop-exit.json').exists())

    def test_a_start_that_fails_is_reported(self):
        # Review 1, finding 7: Java that cannot start, and a JVM the supervisor refuses, end as jvm_failed.
        self.java.chmod(0o644)
        result = self.wrap()
        self.assertEqual(result.returncode, wrapper.REFUSED, result.stderr)
        self.assertEqual([r['op'] for r in self.requests], ['jvm_start', 'jvm_failed'])
        self.assertIn('Java could not be started', self.requests[-1]['reason'])
        self.java.chmod(0o755)
        self.requests.clear()
        self.started_reply = {'ok': False, 'message': 'the JVM is not in its memory scope x'}
        result = self.wrap(env={'FAKE_JAVA_SLEEP': '30'})
        self.assertEqual(result.returncode, wrapper.REFUSED, result.stderr)
        self.assertEqual([r['op'] for r in self.requests], ['jvm_start', 'jvm_started', 'jvm_failed'])
        self.assertIn('refused the game: the JVM is not in its memory scope', self.requests[-1]['reason'])
        game = self.requests[1]['pid']
        self.assertFalse(os.path.exists(f'/proc/{game}') and
                         pathlib.Path(f'/proc/{game}/stat').read_text().split(')')[1].split()[0] != 'Z')

    def test_java_killed_before_the_hand_off_is_reported_with_its_status(self):
        # Review 2, finding 1: Java dies (SIGKILL) while the wrapper waits for its scope, before jvm_started.
        killer = self.root / 'fake-systemd-run'
        killer.write_text('#!/bin/sh\nkill -9 $$\n')
        killer.chmod(0o755)
        self.reply = dict(self.reply, scope=[str(killer)], unit='aresos-game-L1.scope')
        result = self.wrap()
        self.assertEqual(result.returncode, wrapper.REFUSED, result.stderr)
        self.assertEqual([r['op'] for r in self.requests], ['jvm_start', 'jvm_failed'])
        self.assertEqual((self.requests[-1]['status'], self.requests[-1]['launch']), (-9, 'L1'))
        self.assertEqual(self.requests[-1]['sent'], [], 'this wrapper sent Java nothing')
        record = json.loads(self.record.read_text())
        self.assertEqual((record['launch'], record['status'], record['sent']), ('L1', -9, []))

    def test_a_lost_hand_off_stops_java_and_reports_on_a_new_connection(self):
        # Review 2, finding 3: the connection breaks during jvm_started while Java runs. Java must not be left
        # running untracked: the wrapper stops it and reports on a new connection, naming the launch.
        self.drop_started = True
        started = time.monotonic()
        result = self.wrap(env={'FAKE_JAVA_SLEEP': '60'})
        self.assertEqual(result.returncode, wrapper.REFUSED, result.stderr)
        self.assertLess(time.monotonic() - started, 30)
        self.assertEqual([r['op'] for r in self.requests], ['jvm_start', 'jvm_started', 'jvm_failed'])
        failed = self.requests[-1]
        self.assertNotEqual(failed['connection'], self.requests[0]['connection'])
        self.assertEqual(failed['launch'], 'L1')
        self.assertIn('lost the supervisor during the hand-off', failed['reason'])
        self.assertEqual((failed['status'], failed['sent']), (-15, [TERM]), 'Java ended by the wrapper\'s SIGTERM')
        game = self.requests[1]['pid']
        self.assertFalse(os.path.exists(f'/proc/{game}') and
                         pathlib.Path(f'/proc/{game}/stat').read_text().split(')')[1].split()[0] != 'Z')
        record = json.loads(self.record.read_text())
        self.assertEqual((record['launch'], record['pid'], record['status'], record['sent']),
                         ('L1', game, -15, [TERM]))
        import fcntl
        lock = os.open(self.run_dir / 'desktop.lock', os.O_RDWR)
        self.addCleanup(os.close, lock)
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)  # nothing holds the desktop lock any more

    def test_java_killed_after_a_lost_answer_reports_its_own_end(self):
        # Review 3, finding 1: the answer to jvm_started never comes, and Java is SIGKILLed before the wrapper notices.
        self.drop_started, self.drop_delay = True, 1.5
        result = self.wrap(env={'FAKE_JAVA_SLEEP': '30', 'FAKE_JAVA_KILL_AFTER': '0.3'})
        self.assertEqual(result.returncode, wrapper.REFUSED, result.stderr)
        failed = self.requests[-1]
        self.assertEqual((failed['op'], failed['status'], failed['sent']), ('jvm_failed', -9, []))
        record = json.loads(self.record.read_text())
        self.assertEqual((record['status'], record['sent']), (-9, []))

    def test_java_that_ignores_sigterm_is_killed_and_reported_with_both_signals(self):
        # Review 3, finding 2: the wrapper's stop window (SIGTERM, SIGKILL after STOP_WAIT), then its report. The
        # answer is lost a moment after jvm_started, once the stand-in has set its SIGTERM handling.
        self.drop_started, self.drop_delay = True, 1.0
        started = time.monotonic()
        result = self.wrap(env={'FAKE_JAVA_SLEEP': '60', 'FAKE_JAVA_TERM': 'ignore'})
        took = time.monotonic() - started
        self.assertEqual(result.returncode, wrapper.REFUSED, result.stderr)
        self.assertGreaterEqual(took, wrapper.STOP_WAIT)
        self.assertLess(took, desktop.LOST_HANDOFF_WAIT, 'the report comes within the supervisor\'s wait')
        failed = self.requests[-1]
        self.assertEqual((failed['op'], failed['status'], failed['sent']), ('jvm_failed', -9, [TERM, KILL]))
        game = self.requests[1]['pid']
        self.assertFalse(os.path.exists(f'/proc/{game}') and
                         pathlib.Path(f'/proc/{game}/stat').read_text().split(')')[1].split()[0] != 'Z')

    def test_a_kill_from_outside_at_each_point_of_the_wrappers_stop(self):
        # Reviews 4 and 5, finding 1, with the real wrapper (run in this process, a hook at the exact point, no
        # sleeps): the answer to jvm_started is lost, the wrapper stops Java, and a SIGKILL from outside lands
        #   before the wrapper's SIGTERM, or right after the wrapper saw Java running and before the SIGTERM went out;
        #   or, with a Java that ignores SIGTERM, after the stop window and before the wrapper's SIGKILL (review 5),
        #   or right after the wrapper's last look, so its SIGKILL reaches a Java that is already dead.
        # A signal counts as sent only when a Java that had not ended took it. Java's real status is -9 every time;
        # the report and the record say the same.
        environ = {'XDG_RUNTIME_DIR': str(self.root), 'INST_ID': 'AresDesktop', 'HOME': str(self.root),
                   'INST_DIR': str(self.root / 'instance'), 'PATH': '/usr/bin:/bin', 'FAKE_JAVA_SLEEP': '60'}
        for step, when, ignores, sent in ((1, 'before', False, []), (1, 'after', False, [TERM]),
                                          (2, 'before', True, [TERM]), (2, 'after', True, [TERM, KILL])):
            with self.subTest(step=step, when=when):
                self.requests.clear()
                # A Java that ignores SIGTERM gets a moment to say so before the hand-off breaks.
                self.drop_started, self.drop_delay = True, 1.0 if ignores else 0.0
                env = dict(environ, FAKE_JAVA_TERM='ignore') if ignores else environ
                with mock.patch.multiple(wrapper, STOP_WAIT=0.3, **outside_kill(step, when)):
                    code = run_wrapper_here(self.java, env, self.root)
                self.assertEqual(code, wrapper.REFUSED)
                failed = self.requests[-1]
                self.assertEqual((failed['op'], failed['status'], failed['sent']), ('jvm_failed', -9, sent))
                record = json.loads(self.record.read_text())
                self.assertEqual((record['status'], record['sent']), (-9, sent))
                self.assertEqual({key: failed[key] for key in record}, record)

    def test_a_signal_counts_as_sent_only_when_a_running_java_took_it(self):
        # Review 5, finding 1: send() never notes a signal for a Java that has ended, reaped or not, and never reaps.
        running = subprocess.Popen(['/usr/bin/sleep', '60'])
        self.addCleanup(running.wait)
        self.addCleanup(running.kill)
        sent = []
        self.assertFalse(wrapper.ended(running))
        self.assertTrue(wrapper.send(running, signal.SIGTERM, sent))
        self.assertEqual(sent, [TERM])
        self.assertEqual(running.wait(10), -TERM)
        self.assertFalse(wrapper.send(running, signal.SIGKILL, sent), 'reaped: nothing is sent')
        self.assertEqual(sent, [TERM])
        zombie = subprocess.Popen(['/usr/bin/true'])
        os.waitid(os.P_PID, zombie.pid, os.WEXITED | os.WNOWAIT)  # it has ended and is not reaped
        self.assertTrue(wrapper.ended(zombie))
        self.assertFalse(wrapper.send(zombie, signal.SIGKILL, sent), 'ended: the kernel would take it, it does not count')
        self.assertEqual(sent, [TERM])
        self.assertIsNone(zombie.returncode, 'looking at Java never reaps it')
        self.assertEqual(zombie.wait(10), 0, 'its real status is still there for the wrapper')

    def test_the_exit_record_is_written_durably(self):
        # Review 5, finding 3: the record is synced (the file, then its folder after the rename) before the report.
        synced = []
        real_fsync = os.fsync

        def fsync(fd):
            synced.append(os.path.basename(os.readlink(f'/proc/self/fd/{fd}')))
            return real_fsync(fd)
        with mock.patch.object(wrapper.os, 'fsync', fsync):
            wrapper.write_exit(str(self.record), {'launch': 'L1', 'status': 1})
        self.assertEqual(json.loads(self.record.read_text()), {'launch': 'L1', 'status': 1})
        self.assertEqual(len(synced), 2)
        self.assertTrue(synced[0].startswith('.desktop-exit.'), synced)
        self.assertEqual(synced[1], 'aresos')
        self.assertEqual(os.listdir(self.record.parent), ['desktop-exit.json'])

    def test_without_a_place_for_the_exit_record_java_never_runs(self):
        for record in (None, 'relative/desktop-exit.json', 7):
            with self.subTest(record=record):
                self.requests.clear()
                self.reply = dict(self.reply, record=record)
                result = self.wrap()
                self.assertEqual(result.returncode, wrapper.REFUSED)
                self.assertFalse((self.root / 'record.json').exists())
                self.assertEqual(self.requests[-1]['op'], 'jvm_failed')
                self.assertIn('no file for the exit record', self.requests[-1]['reason'])

    def test_a_scope_that_is_not_usable_is_refused_before_java_runs(self):
        for scope, unit in (('systemd-run', None), (['relative/systemd-run', '--'], 'u.scope'), ([], 'u.scope'),
                            (['/usr/bin/systemd-run', '--'], None)):
            with self.subTest(scope=scope, unit=unit):
                self.requests.clear()
                self.reply = dict(self.reply, scope=scope, unit=unit)
                result = self.wrap()
                self.assertEqual(result.returncode, wrapper.REFUSED)
                self.assertFalse((self.root / 'record.json').exists())
                self.assertEqual(self.requests[-1]['op'], 'jvm_failed')

    def test_the_game_waits_for_its_scope_and_is_reported_only_inside_it(self):
        # A stand-in for systemd-run that never puts Java into the named scope: the wrapper must not report it.
        fake = self.root / 'fake-systemd-run'
        fake.write_text('#!/bin/sh\nwhile [ "$1" != "--" ]; do shift; done\nshift\nexec "$@"\n')
        fake.chmod(0o755)
        self.reply = dict(self.reply, scope=[str(fake), '--unit=aresos-game-L1.scope', '--'],
                          unit='aresos-game-L1.scope')
        started = time.monotonic()
        result = self.wrap(env={'FAKE_JAVA_SLEEP': '30'})
        self.assertEqual(result.returncode, wrapper.REFUSED, result.stderr)
        self.assertLess(time.monotonic() - started, 25)
        self.assertEqual([r['op'] for r in self.requests], ['jvm_start', 'jvm_failed'])
        self.assertIn('did not reach its scope aresos-game-L1.scope', self.requests[-1]['reason'])

    def test_the_real_jvm_runs_in_its_own_scope_with_the_memory_target(self):
        # Review 1, finding 4: Prism (here: this test) runs outside any desktop scope; Java still lands in the
        # game's scope with MemoryHigh=2560M, because the wrapper starts it there. Needs a user systemd manager.
        bus = f'unix:path=/run/user/{os.getuid()}/bus'
        probe_env = {'PATH': '/usr/bin:/bin', 'XDG_RUNTIME_DIR': str(self.root), 'DBUS_SESSION_BUS_ADDRESS': bus}
        try:
            probe = subprocess.run(['/usr/bin/systemd-run', '--user', '--scope', '--quiet', '/bin/true'],
                                   env=probe_env, capture_output=True, timeout=20)
        except (OSError, subprocess.TimeoutExpired):
            probe = None
        if probe is None or probe.returncode != 0:
            self.skipTest('no user systemd manager reachable here (CI runner); WSL and the image have one')
        launch = 'pkg23t' + os.urandom(3).hex()
        self.reply = dict(self.reply, launch=launch, scope=desktop.game_scope(launch), unit=desktop.game_unit(launch))
        # Java lives a moment, so it is handed over before it ends (one that ends first is a failed start).
        result = self.wrap(env={'DBUS_SESSION_BUS_ADDRESS': bus, 'FAKE_JAVA_SLEEP': '2', 'FAKE_JAVA_EXIT': '0'})
        self.assertEqual(result.returncode, 0, result.stderr)
        record = json.loads((self.root / 'record.json').read_text())
        line = next(l for l in record['cgroup'].splitlines() if l.startswith('0::'))
        self.assertTrue(line.endswith(f'/aresos.slice/aresos-game-{launch}.scope'), line)
        self.assertEqual(record['memory_high'], str(2560 * 1024 ** 2))
        started = next(r for r in self.requests if r['op'] == 'jvm_started')
        self.assertEqual(started['pid'], record['pid'], 'the reported PID is the JVM itself, inside the scope')

    def test_a_refused_launch_never_runs_java(self):
        self.reply = {'ok': False, 'message': 'The AresOS desktop is in recovery.'}
        result = self.wrap()
        self.assertEqual(result.returncode, wrapper.REFUSED)
        self.assertIn(b'in recovery', result.stderr)
        self.assertFalse((self.root / 'record.json').exists())

    def test_without_the_supervisor_the_desktop_does_not_start(self):
        self.listener.close()
        os.unlink(self.run_dir / 'desktop.sock')
        result = self.wrap()
        self.assertEqual(result.returncode, wrapper.REFUSED)
        self.assertIn(b'only through its session supervisor', result.stderr)
        self.assertFalse((self.root / 'record.json').exists())

    def test_the_lock_is_held_until_the_jvm_ends_so_a_second_desktop_cannot_start(self):
        first = subprocess.Popen([sys.executable, str(CONFIG / 'usr/libexec/aresos-desktop-java'), str(self.java)],
                                 env={'XDG_RUNTIME_DIR': str(self.root), 'INST_ID': 'AresDesktop',
                                      'FAKE_JAVA_SLEEP': '4'}, stdin=subprocess.DEVNULL)
        self.addCleanup(first.kill)
        deadline = time.monotonic() + 10
        while len([r for r in self.requests if r['op'] == 'jvm_started']) < 1 and time.monotonic() < deadline:
            time.sleep(0.05)
        second = self.wrap()
        self.assertEqual(second.returncode, wrapper.BUSY)
        self.assertIn(b'already running', second.stderr)
        first.wait(10)
        self.assertEqual(self.wrap().returncode, 0)

    def test_killing_the_wrapper_kills_the_game(self):
        wrapper_process = subprocess.Popen([sys.executable, str(CONFIG / 'usr/libexec/aresos-desktop-java'),
                                            str(self.java)],
                                           env={'XDG_RUNTIME_DIR': str(self.root), 'INST_ID': 'AresDesktop',
                                                'FAKE_JAVA_SLEEP': '60'}, stdin=subprocess.DEVNULL)
        deadline = time.monotonic() + 10
        while not [r for r in self.requests if r['op'] == 'jvm_started'] and time.monotonic() < deadline:
            time.sleep(0.05)
        game = next(r for r in self.requests if r['op'] == 'jvm_started')['pid']
        wrapper_process.kill()
        wrapper_process.wait()
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            try:
                state = pathlib.Path(f'/proc/{game}/stat').read_text().split(')')[1].split()[0]
            except (FileNotFoundError, ProcessLookupError):
                break
            if state == 'Z':
                break
            time.sleep(0.05)
        else:
            self.fail('the game outlived its wrapper')

    def test_terminate_is_forwarded_to_the_game(self):
        process = subprocess.Popen([sys.executable, str(CONFIG / 'usr/libexec/aresos-desktop-java'), str(self.java)],
                                   env={'XDG_RUNTIME_DIR': str(self.root), 'INST_ID': 'AresDesktop',
                                        'FAKE_JAVA_SLEEP': '60'}, stdin=subprocess.DEVNULL)
        deadline = time.monotonic() + 10
        while not [r for r in self.requests if r['op'] == 'jvm_started'] and time.monotonic() < deadline:
            time.sleep(0.05)
        process.terminate()
        self.assertEqual(process.wait(10), 128 + 15)
        self.assertEqual([r for r in self.requests if r['op'] == 'jvm_exited'][-1]['status'], -15)


FAKE_PRISM = textwrap.dedent('''\
    #!/usr/bin/python3
    # Stands in for systemd-run + Prism: runs the instance's wrapper with the fake Java, like Prism does.
    import os, subprocess, sys
    log = os.environ['FAKE_LOG']
    with open(log, 'a') as output:
        output.write(' '.join(sys.argv[1:]) + '\\n')
    mode = open(os.environ['FAKE_PRISM_MODE']).read().strip()
    if mode == 'no-game':
        sys.exit(1)
    if mode == 'idle':  # the test runs the wrapper itself
        import time
        time.sleep(120)
        sys.exit(0)
    env = dict(os.environ, INST_ID='AresDesktop', INST_DIR=os.environ['FAKE_INSTANCE'])
    result = subprocess.run([os.environ['FAKE_WRAPPER'], os.environ['FAKE_JAVA'], 'org.prismlauncher.EntryPoint'],
                            env=env, input=b'launch\\n', cwd=os.path.join(os.environ['FAKE_INSTANCE'], 'minecraft'))
    sys.exit(0 if result.returncode == 0 else 1)
''')

FAKE_HELPER = textwrap.dedent('''\
    #!/usr/bin/python3
    import json, os, signal, sys, time
    fd = int(os.environ['ARESOS_SHELL_STATUS_FD'])
    os.set_blocking(fd, False)
    with open(os.environ['FAKE_LOG'], 'a') as output:
        output.write('helper ' + os.environ['ARESOS_DESKTOP_INSTANCE'] + '\\n')
    signal.signal(signal.SIGTERM, lambda *a: sys.exit(0))
    ready_file = os.environ['FAKE_READY']
    launch = None

    def send(message):
        try:
            os.write(fd, (json.dumps(message) + '\\n').encode())
        except BlockingIOError:
            pass

    while True:
        while True:
            try:
                packet = os.read(fd, 8192)
            except BlockingIOError:
                break
            if not packet:
                sys.exit(0)
            state = json.loads(packet)
            launch = state['launch']
            send(dict(event='ack', seq=state['seq']))
        if launch is not None and os.path.exists(ready_file):
            send(dict(event='world_ready', world='AresHub'))
        time.sleep(0.05)
''')

FAKE_VIEW = '#!/bin/sh\nexec sleep 300\n'

# Stands in for aresos-cover (package 23b): logs its arguments and environment, ends on SIGTERM, or ignores it when
# $FAKE_COVER_IGNORE exists.
FAKE_COVER = textwrap.dedent('''\
    #!/bin/sh
    env > "$FAKE_COVER_ENV.$$"
    echo "cover $$ $*" >> "$FAKE_LOG"
    if [ -e "$FAKE_COVER_IGNORE" ]; then trap '' TERM; else trap 'exit 0' TERM; fi
    while :; do sleep 0.05; done
''')


@unittest.skipUnless(LINUX, 'Unix sockets, pidfds and prctl')
class LoopTest(Base):
    """The real event loop, socket, pipes and pidfds, with stand-ins for Prism, the helper, Java and foot."""

    def setUp(self):
        super().setUp()
        bin_dir = self.root / 'bin'
        bin_dir.mkdir()
        self.log = self.root / 'log.txt'
        self.mode = self.root / 'prism-mode'
        self.mode.write_text('game')
        self.ready_file = self.root / 'ready'
        self.exit_file = self.root / 'java-exit'
        java = bin_dir / 'java'
        # Each fake JVM waits for its own stop file, named after its PID.
        # Flag files change how the stand-in reacts: .term-delay (SIGTERM ends it 3 s later), .term-ignore,
        # .kill (it SIGKILLs itself 0.3 s after starting).
        java.write_text('#!/bin/sh\necho $$ >> "$FAKE_JAVA_STOP.pids"\n'
                        '[ -e "$FAKE_JAVA_STOP.term-delay" ] && trap \'sleep 3; exit 143\' TERM\n'
                        '[ -e "$FAKE_JAVA_STOP.term-ignore" ] && trap \'\' TERM\n'
                        '[ -e "$FAKE_JAVA_STOP.kill" ] && { (sleep 0.3; kill -9 $$) & }\nread line\n'
                        'while [ ! -e "$FAKE_JAVA_STOP.$$" ]; do sleep 0.05; done\n'
                        'exit "$(cat "$FAKE_JAVA_STOP.$$")"\n')
        for name, text in (('prism', FAKE_PRISM), ('helper', FAKE_HELPER), ('view', FAKE_VIEW), ('cover', FAKE_COVER)):
            (bin_dir / name).write_text(text)
        for path in bin_dir.iterdir():
            path.chmod(0o755)
        self.lock['java']['path'] = str(java)
        pathlib.Path(self.paths.share, desktop.LOCK_NAME).write_text(json.dumps(self.lock))
        env = {'HOME': self.paths.home, 'XDG_RUNTIME_DIR': self.paths.runtime, 'FAKE_LOG': str(self.log),
               'FAKE_PRISM_MODE': str(self.mode), 'FAKE_READY': str(self.ready_file),
               'FAKE_WRAPPER': str(CONFIG / 'usr/libexec/aresos-desktop-java'), 'FAKE_JAVA': str(java),
               'FAKE_JAVA_STOP': str(self.exit_file), 'PATH': '/usr/bin:/bin',
               'FAKE_INSTANCE': self.paths.instance('AresDesktop'), 'FAKE_COVER_ENV': str(self.root / 'cover-env'),
               'FAKE_COVER_IGNORE': str(self.root / 'cover-ignores-sigterm'),
               'ARESOS_LAUNCH_NONCE': 'leaked-nonce-0000000000'}
        patches = [mock.patch.object(desktop, 'HELPER', str(bin_dir / 'helper')),
                   mock.patch.object(desktop, 'COVER', str(bin_dir / 'cover')),
                   mock.patch.object(desktop, 'VIEW_COMMAND', [str(bin_dir / 'view')]),
                   mock.patch.object(desktop, 'prism_command',
                                     lambda lock, launch_id, world=None: [str(bin_dir / 'prism'), '--launch',
                                                                         'AresDesktop'] + (['--world', world]
                                                                                           if world else [])),
                   mock.patch.object(desktop, 'BACKOFF', 0.2), mock.patch.object(desktop, 'PRISM_GRACE', 0.5),
                   mock.patch.object(desktop, 'SYSTEMCTL', systemctl_stand_in(bin_dir)),
                   mock.patch.object(desktop, 'SYSTEMD_RUN', '/usr/bin/false'),
                   # No user systemd here: the wrapper runs Java directly (the scope itself is tested separately).
                   mock.patch.object(desktop, 'game_scope', lambda launch_id: [])]
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)
        desktop.provision(self.paths, self.lock)
        make_world(self.paths, self.lock)
        self.environ = env
        self.prisms = []
        self.new_loop()
        self.addCleanup(self.stop)

    def new_loop(self):
        """A supervisor loop (not running yet) and its thread; every Prism stand-in it starts is reaped at the end."""
        self.loop = desktop.Loop(self.paths, self.lock, environ=self.environ, nvidia=False)
        self.loop.runner.real = False
        start_prism = self.loop.runner.start_prism

        def recorded(command, env):
            process = start_prism(command, env)
            self.prisms.append(process)
            return process
        self.loop.runner.start_prism = recorded
        self.thread = threading.Thread(target=self.loop.run, daemon=True)
        return self.loop

    def launches(self):
        return [line for line in self.log.read_text().splitlines() if line.startswith('--launch')]

    def end_jvm(self, status):
        pid = self.loop.supervisor.launch.jvm_pid
        pathlib.Path(f'{self.exit_file}.{pid}').write_text(str(status))
        return pid

    def stop(self):
        self.loop.stopping = True
        launch = self.loop.supervisor.launch
        if launch is not None and launch.jvm_pid is not None:
            self.end_jvm(0)
        if self.thread.is_alive():
            # A loop with nothing due sleeps for up to 30 s: any request wakes it, and it sees that it must stop.
            try:
                desktop.request(self.paths, {'op': 'status'}, timeout=5)
            except (OSError, ValueError):
                pass
        self.thread.join(10)
        self.assertFalse(self.thread.is_alive(), 'the supervisor loop did not stop')
        # The supervisor leaves a running game alone when it stops; the test reaps its stand-ins (own sessions).
        for process in self.prisms:
            if process.poll() is None:
                try:
                    os.killpg(process.pid, 9)
                except ProcessLookupError:
                    pass
            process.wait(10)
            if process.stdout is not None:
                process.stdout.close()

    def wait(self, condition, timeout=15):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if condition():
                return
            time.sleep(0.05)
        self.fail(f'timed out; state {self.loop.supervisor.state} {self.loop.supervisor.reason}; '
                  f'log {self.log.read_text() if self.log.exists() else ""}')

    def wait_until_the_launch_has_ended(self):
        """Wait until the ended launch's Prism stand-in, and so its wrapper, has exited, as before any retry the owner
        types. The wrapper says how Java ended and only then exits; it holds the desktop lock until it exits (a held
        lock means its wrapper may still report: account_for_start), so a retry sent in those few milliseconds finds
        the lock held and is answered RECOVERY locked, the safe answer (package 23b, step 2: the flaky retry test,
        which failed this way on main too)."""
        launch = self.loop.supervisor.launch
        self.wait(lambda: launch.prism_ended is not None)
        # Nothing else may keep the lock once the launch's processes are gone (no child of the supervisor, the
        # cover among them, holds it across a fork).
        self.assertEqual(self.loop.runner.jvm_lock_state(), 'free', 'the ended launch left the desktop lock held')

    def covers(self):
        if not self.log.exists():
            return []
        return [line.split()[1:] for line in self.log.read_text().splitlines() if line.startswith('cover ')]

    @staticmethod
    def alive(pid):
        try:
            with open(f'/proc/{pid}/stat', encoding='ascii') as source:
                return source.read().rsplit(')', 1)[1].split()[0] != 'Z'
        except OSError:
            return False

    def test_the_cover_runs_beside_the_supervisor_with_the_views_environment(self):
        # Package 23b: a child of the supervisor (its scope, not the game's), with the cleaned environment.
        sup = self.loop.supervisor
        self.thread.start()
        self.wait(lambda: self.covers() and sup.launch is not None and sup.launch.jvm_pid is not None)
        (pid, *args), = self.covers()
        self.assertEqual(args, [])
        with open(f'/proc/{pid}/status', encoding='ascii') as source:
            self.assertIn(f'PPid:\t{os.getpid()}\n', source.read())
        self.assertEqual(pathlib.Path(f'/proc/{pid}/cgroup').read_text(), pathlib.Path('/proc/self/cgroup').read_text())
        env = dict(line.split('=', 1) for line in pathlib.Path(f'{self.root}/cover-env.{pid}').read_text().splitlines()
                   if '=' in line)
        self.assertEqual(env['PATH'], desktop.SYSTEM_PATH)
        for name in desktop.PRIVATE_ENVIRONMENT:
            self.assertNotIn(name, env)
        self.assertEqual(env['HOME'], self.paths.home)
        self.assertTrue(sup.cover)
        # The hub is ready: the cover ends (SIGTERM) while the game goes on.
        self.ready_file.touch()
        self.wait(lambda: sup.state == 'IN_WORLD' and not self.alive(int(pid)))
        self.assertFalse(sup.cover)
        self.assertIsNotNone(sup.launch.jvm_pid)

    def test_a_cover_that_ignores_sigterm_is_killed_and_never_waited_for(self):
        sup = self.loop.supervisor
        pathlib.Path(self.environ['FAKE_COVER_IGNORE']).touch()
        self.thread.start()
        self.wait(lambda: self.covers() and sup.launch is not None and sup.launch.jvm_pid is not None)
        (pid, *_), = self.covers()
        self.ready_file.touch()
        self.wait(lambda: sup.state == 'IN_WORLD')
        stopped = time.monotonic()
        # The supervisor answers at once while the cover still runs (it ignored SIGTERM)...
        self.assertEqual(desktop.request(self.paths, {'op': 'status'}, timeout=1)['state'], 'IN_WORLD')
        self.assertTrue(self.alive(int(pid)))
        # ...and SIGKILL ends it about COVER_STOP_WAIT later.
        self.wait(lambda: not self.alive(int(pid)), timeout=10)
        self.assertGreater(time.monotonic() - stopped, desktop.COVER_STOP_WAIT - 0.5)
        self.assertLess(time.monotonic() - stopped, desktop.COVER_STOP_WAIT + 2.0)
        self.assertEqual(sup.state, 'IN_WORLD')

    def test_the_cover_ends_when_the_supervisor_stops(self):
        sup = self.loop.supervisor
        self.thread.start()
        self.wait(lambda: self.covers() and sup.launch is not None and sup.launch.jvm_pid is not None)
        (pid, *_), = self.covers()
        self.stop()
        self.assertFalse(self.alive(int(pid)))

    def test_a_missing_cover_leaves_the_start_as_it_was(self):
        (self.root / 'bin/cover').unlink()
        sup = self.loop.supervisor
        self.thread.start()
        self.wait(lambda: sup.launch is not None and sup.launch.jvm_pid is not None)
        self.assertFalse(sup.cover)
        self.ready_file.touch()
        self.wait(lambda: sup.state == 'IN_WORLD')
        self.assertEqual(self.launches(), ['--launch AresDesktop --world AresHub'])

    def test_a_cover_that_crashes_leaves_the_start_as_it_was(self):
        sup = self.loop.supervisor
        self.thread.start()
        self.wait(lambda: self.covers() and sup.launch is not None and sup.launch.jvm_pid is not None)
        (pid, *_), = self.covers()
        os.kill(int(pid), signal.SIGSEGV)
        self.wait(lambda: not sup.cover)
        self.assertEqual((sup.state, sup.reason), ('STARTING', None))
        self.ready_file.touch()
        self.wait(lambda: sup.state == 'IN_WORLD')
        self.assertEqual(self.launches(), ['--launch AresDesktop --world AresHub'])

    def test_the_shortcut_command_ends_the_cover_through_the_socket(self):
        # PLAN-GAP 2: the second action of Super+Ctrl+Escape, the real script against the real loop. It ends the
        # cover and nothing else: the start goes on, and the hub is ready as before.
        sup = self.loop.supervisor
        self.thread.start()
        self.wait(lambda: self.covers() and sup.launch is not None and sup.launch.jvm_pid is not None)
        (pid, *_), = self.covers()
        launch, jvm = sup.launch.id, sup.launch.jvm_pid
        command = [sys.executable, str(CONFIG / 'usr/libexec/aresos-desktop'), 'hide-cover']
        env = {'HOME': self.paths.home, 'XDG_RUNTIME_DIR': self.paths.runtime, 'PATH': '/usr/bin:/bin'}
        result = subprocess.run(command, env=env, capture_output=True, text=True, timeout=30)
        self.assertEqual((result.returncode, result.stdout, result.stderr), (0, 'The startup cover is gone.\n', ''))
        self.wait(lambda: not self.alive(int(pid)))
        self.assertEqual((sup.state, sup.reason, sup.launch.id, sup.launch.jvm_pid, sup.cover),
                         ('STARTING', None, launch, jvm, False))
        again = subprocess.run(command, env=env, capture_output=True, text=True, timeout=30)
        self.assertEqual((again.returncode, again.stdout), (0, 'No startup cover is up.\n'))
        self.ready_file.touch()
        self.wait(lambda: sup.state == 'IN_WORLD')
        self.assertEqual(len(self.covers()), 1)
        self.assertEqual(self.launches(), ['--launch AresDesktop --world AresHub'])
        # Without a supervisor (the keybind works in any session state): it says so and changes nothing.
        self.stop()
        gone = subprocess.run(command, env=env, capture_output=True, text=True, timeout=30)
        self.assertEqual(gone.returncode, 1)
        self.assertIn('supervisor is not running', gone.stderr)

    def test_retry_through_the_real_loop_covers_with_again(self):
        sup = self.loop.supervisor
        self.thread.start()
        self.wait(lambda: sup.launch is not None and sup.launch.jvm_pid is not None)
        self.ready_file.touch()
        self.wait(lambda: sup.state == 'IN_WORLD')
        self.ready_file.unlink()
        pid = self.end_jvm(0)
        self.wait(lambda: sup.state == 'RECOVERY' and sup.reason == 'quit')
        self.wait_until_the_launch_has_ended()
        self.assertTrue(desktop.request(self.paths, {'op': 'retry'})['ok'])
        self.wait(lambda: len(self.covers()) == 2 and sup.launch.jvm_pid not in (None, pid))
        self.assertEqual([args for _, *args in self.covers()], [[], ['--again']])

    def test_crash_restart_latch_and_retry_through_the_real_loop(self):
        sup = self.loop.supervisor
        self.thread.start()
        for crash in range(3):
            self.wait(lambda: sup.launch is not None and sup.launch.jvm_pid is not None)
            self.ready_file.touch()
            self.wait(lambda: sup.state == 'IN_WORLD')
            self.assertTrue(sup.helper_has_nonce())
            self.assertEqual(self.log.read_text().splitlines().count(f'helper {sup.instance}'), 1)
            self.ready_file.unlink()
            pid = self.end_jvm(2)
            self.wait(lambda: sup.launch.jvm_pid != pid)
            if crash < 2:
                self.wait(lambda: sup.launch.jvm_pid is not None and sup.launch.jvm_pid != pid)
        self.wait(lambda: sup.state == 'RECOVERY')
        self.assertEqual(sup.reason, 'crashes')
        self.assertIn('exit code 2', sup.detail)
        status = desktop.request(self.paths, {'op': 'status'})
        self.assertEqual((status['state'], status['latched'], status['consecutive']), ('RECOVERY', True, 3))
        launches = [l for l in self.log.read_text().splitlines() if l.startswith('--launch')]
        self.assertEqual(launches, ['--launch AresDesktop --world AresHub'] * 3)
        self.wait_until_the_launch_has_ended()
        reply = desktop.request(self.paths, {'op': 'retry'})
        self.assertTrue(reply['ok'])
        self.wait(lambda: sup.launch.jvm_pid is not None)
        self.assertFalse(sup.persisted.latched)

    def test_a_whole_scope_kill_latches_and_nothing_restarts(self):
        # Review 1, finding 1: kill the wrapper and Java together, as systemd-oomd or the kernel does to a whole
        # scope. No exit is reported; the supervisor latches recovery and never starts Minecraft again by itself.
        sup = self.loop.supervisor
        self.thread.start()
        self.wait(lambda: sup.launch is not None and sup.launch.jvm_pid is not None)
        jvm = sup.launch.jvm_pid
        wrapper_pid = int(pathlib.Path(f'/proc/{jvm}/stat').read_text().rsplit(')', 1)[1].split()[1])
        for pid in (wrapper_pid, jvm):
            os.kill(pid, 9)
        self.wait(lambda: (sup.state, sup.reason) == ('RECOVERY', 'killed'))  # latch() persists, then enters
        self.assertTrue(sup.persisted.latched)
        self.assertIn('ended together', sup.persisted.detail)
        time.sleep(1.5)  # far beyond the patched 0.2 s backoff
        launches = [l for l in self.log.read_text().splitlines() if l.startswith('--launch')]
        self.assertEqual(len(launches), 1)
        self.assertEqual(desktop.request(self.paths, {'op': 'status'})['consecutive'], 0)

    def kill_before_the_hand_off(self, script):
        # Review 2, finding 1, through the real loop and wrapper: SIGKILL right after authorization, before the PID
        # is accepted. A stand-in for systemd-run kills Java (and maybe the wrapper) before Java reaches its scope.
        killer = self.root / 'killer'
        killer.write_text(script)
        killer.chmod(0o755)
        sup = self.loop.supervisor
        with mock.patch.object(desktop, 'game_scope', lambda launch_id: [str(killer)]):
            self.thread.start()
            # The supervisor first waits LOST_HANDOFF_WAIT for a report from a wrapper that may still be stopping Java.
            self.wait(lambda: (sup.state, sup.reason) == ('RECOVERY', 'killed'), timeout=desktop.LOST_HANDOFF_WAIT + 20)
            self.assertTrue(sup.persisted.latched)
            time.sleep(1.5)  # far beyond the patched 0.2 s backoff
        self.assertEqual(len([l for l in self.log.read_text().splitlines() if l.startswith('--launch')]), 1)
        self.assertEqual(desktop.request(self.paths, {'op': 'status'})['consecutive'], 0)
        return sup

    def test_java_killed_before_the_hand_off_latches(self):
        sup = self.kill_before_the_hand_off('#!/bin/sh\nkill -9 $$\n')
        self.assertIn('killed by SIGKILL while it started', sup.persisted.detail)

    def test_java_and_wrapper_killed_before_the_hand_off_latch(self):
        sup = self.kill_before_the_hand_off('#!/bin/sh\nkill -9 $PPID\nkill -9 $$\n')
        self.assertIn('ended before the game was handed to AresOS', sup.persisted.detail)

    def test_a_lost_hand_off_never_leaves_java_running(self):
        # Review 2, finding 3, through the real loop: the supervisor's connection to the wrapper breaks while it
        # handles jvm_started, with Java alive. Java is stopped, the lock is free, and the start counts as failed.
        self.lost_hand_off()

    def test_a_lost_hand_off_with_a_java_that_delays_sigterm(self):
        # Review 3, finding 2: Java takes 3 s to stop, longer than the old 2 s wait: still one failed start.
        pathlib.Path(f'{self.exit_file}.term-delay').touch()
        self.lost_hand_off()

    def test_a_lost_hand_off_with_a_java_that_ignores_sigterm(self):
        # Review 3, finding 2: Java ignores SIGTERM; the wrapper kills it after its stop window and still reports.
        # Review 5, finding 1: Java died of a SIGKILL, and the status cannot tell whose, so this latches and never
        # restarts by itself (JUDGMENT-CALL 10).
        pathlib.Path(f'{self.exit_file}.term-ignore').touch()
        sup = self.lost_hand_off(('RECOVERY', 'killed'))
        self.assertEqual((sup.persisted.consecutive, sup.persisted.latched), (0, True))
        self.assertIn('its launcher wrapper sent a SIGKILL too', sup.persisted.detail)
        time.sleep(1.5)
        self.assertEqual(len(self.launches()), 1, 'nothing restarts by itself')

    def test_a_kill_after_acceptance_with_a_lost_answer_latches(self):
        # Review 3, finding 1, through the real loop: the supervisor accepts the PID, its answer is lost (the loop
        # handles jvm_started, then drops the connection a moment later), and Java is SIGKILLed meanwhile.
        pathlib.Path(f'{self.exit_file}.kill').touch()
        handle = desktop.Loop.handle

        def losing(loop, peer, line):
            answer = handle(loop, peer, line)
            if json.loads(line).get('op') == 'jvm_started':
                time.sleep(1.0)
                loop.drop(peer)
            return answer
        sup = self.loop.supervisor
        with mock.patch.object(desktop.Loop, 'handle', losing):
            self.thread.start()
            self.wait(lambda: (sup.state, sup.reason) == ('RECOVERY', 'killed'), timeout=30)
            self.assertTrue(sup.persisted.latched)
            time.sleep(1.5)  # far beyond the patched 0.2 s backoff
        self.assertEqual(len([l for l in self.log.read_text().splitlines() if l.startswith('--launch')]), 1)
        self.assertEqual(desktop.request(self.paths, {'op': 'status'})['consecutive'], 0)

    def wrapper_here(self, **patches):
        """The real wrapper in this process (Prism idles), with stand-ins for some of its functions."""
        environ = dict(self.loop.environ, INST_ID='AresDesktop', INST_DIR=self.paths.instance('AresDesktop'))
        with mock.patch.multiple(wrapper, **patches):
            return run_wrapper_here(pathlib.Path(self.lock['java']['path']), environ,
                                    os.path.join(self.paths.instance('AresDesktop'), 'minecraft'))

    def test_a_kill_between_the_wrappers_check_and_its_signal_latches(self):
        # Review 4, finding 1, through the real loop and the real wrapper: the supervisor accepts the PID, the answer
        # is lost, and Java is SIGKILLed right after the wrapper saw it running, before its SIGTERM (a hook, no
        # sleeps).
        self.mode.write_text('idle')
        handle = desktop.Loop.handle

        def losing(loop, peer, line):
            answer = handle(loop, peer, line)
            if json.loads(line).get('op') == 'jvm_started':
                loop.drop(peer)
            return answer
        sup = self.loop.supervisor
        with mock.patch.object(desktop.Loop, 'handle', losing):
            self.thread.start()
            self.wait(lambda: sup.launch is not None and sup.launch.prism is not None)
            self.assertEqual(self.wrapper_here(**outside_kill(1, 'after')), wrapper.REFUSED)
            self.wait(lambda: (sup.state, sup.reason) == ('RECOVERY', 'killed'))
            self.assertTrue(sup.persisted.latched)
            self.assertEqual(desktop.request(self.paths, {'op': 'status'})['consecutive'], 0)

    def outside_kill_during_the_stop(self, when, record_only=False):
        """Review 5, finding 1, through the real loop and the real wrapper: the hand-off breaks, Java ignores the
        wrapper's SIGTERM, and after the stop window a SIGKILL from outside lands right before or right after the
        wrapper's last look at Java (a hook at that exact point). By the wrapper's report, or by its exit record
        alone. Whatever the wrapper then counts as sent, the kill latches and nothing restarts."""
        self.mode.write_text('idle')
        pathlib.Path(f'{self.exit_file}.term-ignore').touch()
        patches = dict(outside_kill(2, when), STOP_WAIT=0.3)
        if record_only:
            patches['report_again'] = lambda path, message: None  # no report reaches the supervisor
        sup = self.loop.supervisor
        with mock.patch.object(desktop.Loop, 'handle', self.breaking), \
                mock.patch.object(desktop, 'LOST_HANDOFF_WAIT', 3.0):
            self.thread.start()
            self.wait(lambda: sup.launch is not None and sup.launch.prism is not None)
            self.assertEqual(self.wrapper_here(**patches), wrapper.REFUSED)
            record = json.loads(pathlib.Path(self.paths.exit_file).read_text())
            self.assertEqual((record['launch'], record['status'], record['sent']),
                             (sup.launch.id, -9, [TERM] if when == 'before' else [TERM, KILL]))
            self.wait(lambda: (sup.state, sup.reason) == ('RECOVERY', 'killed'))
            self.assertTrue(sup.persisted.latched)
            # Decided from the wrapper's facts (a SIGKILL), not left as an end nobody explained.
            self.assertIn('killed by SIGKILL while it started', sup.persisted.detail)
            self.assertIsNone(sup.persisted.unresolved)
            self.assertEqual('the cause is not certain' in sup.persisted.detail, when == 'after')
            time.sleep(1.5)  # far beyond the patched 0.2 s backoff
        self.assertEqual(len(self.launches()), 1)
        self.assertEqual(desktop.request(self.paths, {'op': 'status'})['consecutive'], 0)

    def test_a_kill_from_outside_before_the_wrappers_sigkill_latches(self):
        self.outside_kill_during_the_stop('before')

    def test_a_kill_from_outside_before_the_wrappers_sigkill_latches_by_the_record_alone(self):
        self.outside_kill_during_the_stop('before', record_only=True)

    def test_a_kill_from_outside_right_after_the_wrappers_last_look_latches(self):
        self.outside_kill_during_the_stop('after')

    def test_a_java_that_exits_zero_before_the_hand_off_is_his_quit(self):
        # Review 5, finding 2, through the real loop and wrapper: Java exits 0 right after authorization, before its
        # PID is delivered (a stand-in for systemd-run does it). His quit: nothing counted, nothing restarts.
        quitter = self.root / 'quitter'
        quitter.write_text('#!/bin/sh\nexit 0\n')
        quitter.chmod(0o755)
        sup = self.loop.supervisor
        with mock.patch.object(desktop, 'game_scope', lambda launch_id: [str(quitter)]):
            self.thread.start()
            self.wait(lambda: (sup.state, sup.reason) == ('RECOVERY', 'quit'))
            self.assertFalse(sup.persisted.latched)
            time.sleep(1.5)  # far beyond the patched 0.2 s backoff
        self.assertEqual(len(self.launches()), 1)
        status = desktop.request(self.paths, {'op': 'status'})
        self.assertEqual((status['consecutive'], status['failures']), (0, 0))

    def test_an_explanation_the_wrapper_could_not_deliver_survives_a_reboot(self):
        # Review 5, finding 3, through the real loop and wrapper: the hand-off breaks, the supervisor's wait runs out
        # (latched as unexplained), the supervisor stops, the wrapper then stops Java and writes its explanation but
        # finds no supervisor to tell, and the machine reboots: the runtime folder is gone. The next session's
        # supervisor reads the explanation from the state folder: one failed start, no latch, and its hub starts.
        self.mode.write_text('idle')
        latched, stopped = threading.Event(), threading.Event()
        real_stop = wrapper.stop

        def slow_stop(child, sent):
            latched.wait(30)
            stopped.wait(30)
            return real_stop(child, sent)
        first = self.loop
        with mock.patch.object(desktop.Loop, 'handle', self.breaking), \
                mock.patch.object(desktop, 'LOST_HANDOFF_WAIT', 0.5), mock.patch.object(desktop, 'BACKOFF', 60):
            self.thread.start()
            self.wait(lambda: first.supervisor.launch is not None and first.supervisor.launch.prism is not None)
            launch = first.supervisor.launch.id

            def stop_supervisor():
                self.wait(lambda: first.supervisor.persisted.unresolved is not None)
                latched.set()
                first.stopping = True
                self.thread.join(10)
                stopped.set()
            helper = threading.Thread(target=stop_supervisor, daemon=True)
            helper.start()
            self.assertEqual(self.wrapper_here(stop=slow_stop), wrapper.REFUSED)
            helper.join(30)
            record = json.loads(pathlib.Path(self.paths.exit_file).read_text())
            self.assertEqual((record['launch'], record['session'], record['status'], record['sent']),
                             (launch, first.supervisor.instance, -TERM, [TERM]))
            self.assertTrue(json.loads(pathlib.Path(self.paths.state_file).read_text())['latched'])
            # The reboot: the session's processes are gone and the runtime folder is a new, empty one.
            for process in self.prisms:
                os.killpg(process.pid, 9)
            shutil.rmtree(self.paths.runtime)
            os.makedirs(self.paths.runtime)
            sup = self.new_loop().supervisor
            self.thread.start()
            self.wait(lambda: sup.state is not None and len(self.launches()) == 2)
            self.assertNotEqual(sup.instance, first.supervisor.instance)
            self.assertEqual((sup.state, sup.persisted.latched, sup.persisted.consecutive, sup.persisted.unresolved),
                             ('STARTING', False, 1, None))

    def test_an_unexplained_end_is_settled_after_a_supervisor_restart(self):
        # Review 4, finding 2, through the real loop and wrapper: the hand-off breaks, the supervisor's wait runs out
        # while the wrapper is still stopping Java (latched as unexplained), the supervisor restarts, and only then
        # does the wrapper report: the new supervisor settles it as one failed start. Events gate each step.
        self.mode.write_text('idle')
        latched, restarted = threading.Event(), threading.Event()
        handle = desktop.Loop.handle

        def breaking(loop, peer, line):
            if json.loads(line).get('op') == 'jvm_started':
                loop.drop(peer)
                return {'ok': True}
            return handle(loop, peer, line)

        real_stop = wrapper.stop

        def slow_stop(child, sent):
            latched.wait(30)
            restarted.wait(30)
            return real_stop(child, sent)
        first = self.loop
        with mock.patch.object(desktop.Loop, 'handle', breaking), mock.patch.object(desktop, 'LOST_HANDOFF_WAIT', 0.5), \
                mock.patch.object(desktop, 'BACKOFF', 60):
            self.thread.start()
            self.wait(lambda: first.supervisor.launch is not None and first.supervisor.launch.prism is not None)

            def restart():
                self.wait(lambda: first.supervisor.persisted.unresolved is not None)
                latched.set()
                first.stopping = True
                self.thread.join(10)
                self.new_loop()
                self.thread.start()
                self.wait(lambda: os.path.exists(self.paths.socket) and self.loop.supervisor.state is not None)
                restarted.set()
            helper = threading.Thread(target=restart, daemon=True)
            helper.start()
            self.assertEqual(self.wrapper_here(stop=slow_stop), wrapper.REFUSED)
            helper.join(30)
            sup = self.loop.supervisor
            self.wait(lambda: not sup.persisted.latched)
            self.assertEqual((sup.state, sup.reason, sup.persisted.consecutive), ('STARTING', 'restarting', 1))
            self.assertIsNone(sup.persisted.unresolved)

    @staticmethod
    def breaking(loop, peer, line, handle=desktop.Loop.handle):
        """Loop.handle with a hand-off that breaks: the connection closes while jvm_started is handled."""
        if json.loads(line).get('op') == 'jvm_started':
            time.sleep(0.5)  # the stand-in Java has recorded its PID and set its SIGTERM handling by now
            loop.drop(peer)
            return {'ok': True}
        return handle(loop, peer, line)

    def lost_hand_off(self, expected=('STARTING', 'restarting')):
        sup = self.loop.supervisor
        # A long backoff keeps the counted failure in view (no automatic restart during the test).
        with mock.patch.object(desktop.Loop, 'handle', self.breaking), mock.patch.object(desktop, 'BACKOFF', 60):
            self.thread.start()
            self.wait(lambda: (sup.state, sup.reason) == expected, timeout=40)
            if expected == ('STARTING', 'restarting'):
                self.assertIn('lost the supervisor during the hand-off', sup.detail)
                self.assertEqual((sup.persisted.consecutive, sup.persisted.latched), (1, False))
            java = int(pathlib.Path(f'{self.exit_file}.pids').read_text().split()[0])

            def gone():
                try:
                    return pathlib.Path(f'/proc/{java}/stat').read_text().split(')')[1].split()[0] == 'Z'
                except OSError:
                    return True
            self.wait(gone)
            self.wait(lambda: self.loop.runner.jvm_lock_state() == 'free')
        return sup

    def test_prism_without_a_game_waits_in_auth_required(self):
        self.mode.write_text('no-game')
        patch = mock.patch.object(desktop, 'EARLY_PRISM_FAILURE', 0.0)
        patch.start()
        self.addCleanup(patch.stop)
        sup = self.loop.supervisor
        self.thread.start()
        self.wait(lambda: sup.state == 'AUTH_REQUIRED')
        time.sleep(1)
        self.assertEqual(len([l for l in self.log.read_text().splitlines() if l.startswith('--launch')]), 1)

    def prism_waits_for_the_internet(self, limit='10'):
        """Package 371: the real aresos-prism-start in front of the Prism stand-in, as prism_command() puts it. Only its
        nmcli is a stand-in, which answers with the returned file (and, for one test, its limit is shorter)."""
        answer = self.root / 'connectivity'
        answer.write_text('limited\n')
        nmcli, script = self.root / 'bin/nmcli', self.root / 'bin/aresos-prism-start'
        nmcli.write_text(f'#!/bin/sh\ncat {answer}\n')
        source = (CONFIG / 'usr/libexec/aresos-prism-start').read_text()
        for old, new in (('/usr/bin/nmcli', str(nmcli)), ('timeout -s KILL 10 ', f'timeout -s KILL {limit} ')):
            self.assertEqual(source.count(old), 1)
            source = source.replace(old, new)
        script.write_text(source)
        for path in (nmcli, script):
            path.chmod(0o755)
        stand_in = desktop.prism_command
        patch = mock.patch.object(desktop, 'prism_command',
                                  lambda *args: [str(script)] + stand_in(*args))
        patch.start()
        self.addCleanup(patch.stop)
        with open(self.paths.prism_config, 'a') as output:
            output.write('LastOfflinePlayerName=Some_Player_9\n')
        return answer

    def process(self, pid):
        """(its command line, its parent's PID, its environment)"""
        parts = [pathlib.Path(f'/proc/{pid}/{name}').read_bytes().decode() for name in ('cmdline', 'stat', 'environ')]
        return parts[0].split('\0')[:-1], int(parts[1].rsplit(')', 1)[1].split()[1]), parts[2]

    def test_the_process_that_waits_for_the_internet_becomes_prism(self):
        answer = self.prism_waits_for_the_internet()
        sup = self.loop.supervisor
        self.thread.start()
        self.wait(lambda: sup.launch is not None and sup.launch.prism is not None)
        launch, pid = sup.launch, sup.launch.prism.pid
        self.wait(lambda: str(self.root / 'bin/aresos-prism-start') in self.process(pid)[0])
        time.sleep(0.5)
        self.assertEqual((sup.state, launch.accepted, self.launches()), ('STARTING', False, []))
        self.assertTrue(sup.cover)
        answer.write_text('full\n')
        self.wait(lambda: launch.jvm_pid is not None)
        self.assertIs(sup.launch, launch)
        self.assertEqual(self.launches(), ['--launch AresDesktop --world AresHub'])
        # The PID the supervisor follows is Prism now, and the game's wrapper is its child.
        self.assertEqual(launch.prism.pid, pid)
        self.assertIn(str(self.root / 'bin/prism'), self.process(pid)[0])
        self.assertEqual(self.process(self.process(launch.jvm_pid)[1])[1], pid)
        self.ready_file.touch()
        self.wait(lambda: sup.state == 'IN_WORLD')
        self.assertEqual(json.loads(pathlib.Path(self.paths.runtime_file).read_text())['jvm_pid'], launch.jvm_pid)
        self.end_jvm(0)
        self.wait(lambda: launch.prism_ended is not None)
        self.assertEqual(launch.prism_exit, 0)
        self.assertIn(b'aresos-prism-start: the internet is there', launch.output)

    def test_without_the_internet_prism_gets_the_saved_name_and_nothing_inherits_it(self):
        self.prism_waits_for_the_internet(limit='1')
        sup = self.loop.supervisor
        self.thread.start()
        self.wait(lambda: sup.launch is not None and sup.launch.jvm_pid is not None)
        self.assertEqual(self.launches(), ['--launch AresDesktop --world AresHub --offline Some_Player_9'])
        for pid in (sup.launch.prism.pid, sup.launch.jvm_pid):
            environment = self.process(pid)[2]
            self.assertIn('FAKE_LOG=', environment)
            self.assertNotIn(desktop.OFFLINE_NAME_VARIABLE, environment)
            self.assertNotIn('Some_Player_9', environment)

    def test_sigterm_during_the_wait_for_the_internet_is_prisms_own_end(self):
        answer = self.prism_waits_for_the_internet()
        sup = self.loop.supervisor
        self.thread.start()
        self.wait(lambda: sup.launch is not None and sup.launch.prism is not None)
        pid = sup.launch.prism.pid
        self.wait(lambda: str(self.root / 'bin/aresos-prism-start') in self.process(pid)[0])
        time.sleep(0.3)
        os.kill(pid, signal.SIGTERM)
        self.wait(lambda: sup.state == 'RECOVERY', timeout=3)
        self.assertEqual((sup.reason, sup.detail, sup.launch.prism_exit), ('prism_failed', 'exit -15', -15))
        self.assertEqual(self.launches(), [])
        answer.write_text('full\n')
        self.assertTrue(desktop.request(self.paths, {'op': 'retry'})['ok'])
        self.wait(lambda: sup.launch.jvm_pid is not None)
        self.assertEqual(self.launches(), ['--launch AresDesktop --world AresHub'])

    def test_other_users_and_malformed_requests_are_refused(self):
        self.thread.start()
        self.wait(lambda: os.path.exists(self.paths.socket))
        self.assertEqual(oct(os.stat(self.paths.socket).st_mode & 0o777), '0o600')
        self.assertEqual(oct(os.stat(self.paths.run_dir).st_mode & 0o777), '0o700')
        sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        sock.connect(self.paths.socket)
        sock.sendall(b'not json\n{"op": "jvm_start", "pid": 1}\n{"op": "nothing"}\n')
        replies = []
        buffer = b''
        while len(replies) < 3:
            buffer += sock.recv(65536)
            while b'\n' in buffer:
                line, buffer = buffer.split(b'\n', 1)
                replies.append(json.loads(line))
        sock.close()
        self.assertEqual([r.get('error') for r in replies], ['malformed', 'not_authorized', 'unknown_operation'])
        # A request that hits an unexpected error answers 'internal'; the supervisor keeps running.
        with mock.patch.object(self.loop.supervisor, 'status', side_effect=RuntimeError('boom')):
            self.assertEqual(desktop.request(self.paths, {'op': 'status'})['error'], 'internal')
        self.assertTrue(self.thread.is_alive())
        self.assertTrue(desktop.request(self.paths, {'op': 'status'})['ok'])


if __name__ == '__main__':
    unittest.main()
