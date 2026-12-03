"""Package 370: the check after an update's restart (aresos-after-update), with stand-ins for the owner tools' `at`
and for the desktop's status command. Every path is in the test's own folder, the clock of the long waits is made up,
and nothing here reaches the real /var/lib/ares, systemd or the supervisor."""
import configparser
import contextlib
import io
import json
import os
import pathlib
import random
import select
import shutil
import signal
import stat
import struct
import subprocess
import sys
import tempfile
import time
import types
import unittest
from unittest import mock

ROOT = pathlib.Path(__file__).resolve().parents[2]
PROGRAM = ROOT / 'os/config/usr/libexec/aresos-after-update'
UNIT = 'aresos-after-update.service'
UNIT_PATH = ROOT / 'os/config/usr/lib/systemd/system' / UNIT
sys.path[:0] = [str(ROOT / path) for path in ('os/tests', 'os/ci', 'os/ci/overlay', 'os/owner-tools')]
import after_update_probe as probe
import audit
import checks
import owner as owner_module
import release_diff as rd
from channel import MAX_FRAME

try:
    from gi.repository import GLib
except ImportError:
    GLib = None

R29, R30 = ('sha256:' + pair * 32 for pair in ('29', '30'))
CHANGE, OLDER = 'a' * 32, 'old-' + 'b' * 32
BOOT, BEFORE = '11111111-2222-3333-4444-555555555555', '99999999-8888-7777-6666-555555555555'
TOOLSET = 'tools-' + 'f' * 64
PASSED = 'echo "PASS check after-start"; echo "pin yes; transaction idle"'
# /run/ostree-booted as ostree 2026.4 writes it, whole. The two numbers are made up: device 42, inode 1234567.
BOOTED = bytes.fromhex(
    '6261636b696e672d726f6f742d6465766963652d696e6f6465000000000000002a0000000000000087d612000000000000287474291a0000'
    '726f6f742e7472616e7369656e7400000000620f00000000726f6f742e7472616e7369656e742d726f000000000000000000621200000000'
    '636f6d706f73656673000000000000000100620a00000000636f6d706f736566732e766572697479000000000000000000006211'
    '00000000737973726f6f742d726f0000000000000100620b364c6c84a4bc')
KEY = b'backing-root-device-inode'


# The same by hand, from GVariant's rules for a{sv}. `fill` and `width` make what no writer of the normal form makes.

def container(data, ends, width=None):
    """The data, then where its parts end: numbers of one byte, or of two when the whole is too long for that."""
    width = width or (1 if len(data) + len(ends) < 256 else 2)
    return data + b''.join(end.to_bytes(width, 'little') for end in ends)


def padded(data, fill=b'\0'):
    return data + fill * (-len(data) % 8)


def entry(key, kind, content, fill=b'\0', **options):
    key += b'\0'
    return container(padded(key, fill) + content + b'\0' + kind, [len(key)], **options)


def record(*entries, fill=b'\0', **options):
    data, ends = b'', []
    for one in entries:
        data = padded(data, fill) + one
        ends.append(len(data))
    return container(data, ends, **options)


def folder_entry(device, inode, **options):
    return entry(KEY, b'(tt)', struct.pack('<QQ', device, inode), **options)


OTHERS = [entry(key, b'b', value) for key, value in (
    (b'root.transient', b'\0'), (b'root.transient-ro', b'\0'), (b'composefs', b'\1'), (b'composefs.verity', b'\0'),
    (b'sysroot-ro', b'\1'))]


def booted(device, inode):
    """The record of a start from another folder."""
    return record(folder_entry(device, inode), *OTHERS)


def load():
    module = types.ModuleType('aresos_after_update')
    exec(compile(PROGRAM.read_text(), str(PROGRAM), 'exec'), module.__dict__)
    return module


class Clock:
    """Time that passes only when the program waits."""

    def __init__(self):
        self.now, self.waits = 1000.0, []

    def monotonic(self):
        return self.now

    def sleep(self, seconds):
        self.waits.append(seconds)
        self.now += seconds


class Case(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = pathlib.Path(folder.name).resolve()
        self.addCleanup(os.umask, os.umask(0o022))
        self.program = load()
        self.real = {name: getattr(self.program, name) for name in ('run', 'AS_ARES', 'ask_guardian')}
        self.home, self.changes = self.root / 'lib/ares', self.root / 'lib/aresos-change'
        self.records = self.home / 'records'
        self.latest = self.records / 'last-change.json'
        self.records.mkdir(parents=True)
        for path in (self.home, self.records):
            path.chmod(0o700)
        self.deployments = self.root / 'sysroot/ostree/deploy/default/deploy'
        self.deployments.mkdir(parents=True)
        self.install('c' * 64 + '.1', R29)
        self.booted, boot_id = self.root / 'run/ostree-booted', self.root / 'boot_id'
        self.booted.parent.mkdir()
        self.starts(self.install('d' * 64 + '.0', R30))
        boot_id.write_text(BOOT + '\n')
        self.desktop = self.root / 'desktop'
        self.clock = Clock()
        self.patch(ROOT=os.getuid(), HOME=str(self.home), JOURNAL=str(self.home / 'records/outcome-pending.json'),
                   CHANGES=str(self.changes), BOOTED=str(self.booted), DEPLOYMENTS=str(self.deployments),
                   BOOT_ID=str(boot_id), DESKTOP=str(self.desktop), AS_ARES=dict(env=self.program.AS_ARES['env']),
                   time=self.clock, run=self.guarded_run, ask_guardian=lambda: 'active')
        self.install_tools(8)
        self.answers(dict(ok=True, state='IN_WORLD', reason=None))
        self.check_does(PASSED)

    def patch(self, **values):
        for name, value in values.items():
            self.assertTrue(hasattr(self.program, name), name)
            setattr(self.program, name, value)

    def guarded_run(self, argv, *args, **options):
        started = argv[1] if argv[0] == '/usr/bin/bash' else argv[0]
        self.assertTrue(started.startswith(str(self.root) + '/'), f'a test reached the real system: {argv}')
        return self.real['run'](argv, *args, **options)

    # --- what the program finds

    def install(self, name, digest):
        """An installed system: its folder and the .origin file beside it."""
        folder = self.deployments / name
        folder.mkdir()
        self.origin_of(folder).write_text('[origin]\ncontainer-image-reference=ostree-unverified-registry:'
                                          f'ghcr.io/ares-empire/aresos@{digest}\n')
        return folder

    def origin_of(self, folder):
        return folder.with_name(folder.name + '.origin')

    def starts(self, folder):
        """This start of the system runs the one in `folder`."""
        info = folder.stat()
        self.booted.write_bytes(booted(info.st_dev, info.st_ino))
        self.deployment, self.origin = folder, self.origin_of(folder)

    def publish(self, name, value, mode=0o644):
        self.changes.mkdir(exist_ok=True)
        path = self.changes / name
        path.write_text(value if isinstance(value, str) else json.dumps(value))
        path.chmod(mode)
        return path

    def changed(self, status='confirmed', **fields):
        """The tools' private record of the latest change. Its public copy could not be written: there is an older one."""
        value = dict(schema='aresos-change1', change=CHANGE, word='update', reference='ghcr.io/ares-empire/aresos@' + R30,
                     digest=R30, status=status, made_in=BEFORE, boot=BEFORE, time='2026-12-10T19:04:00Z', finish=None)
        self.copy = self.publish('outcome.json', dict(value, change=OLDER, status='confirmed'))
        self.latest.write_text(json.dumps(dict(value, **fields)))
        self.latest.chmod(0o600)
        return self.latest

    def good_health(self, **fields):
        return self.publish('health.json', dict(dict(
            schema='aresos-health1', change=CHANGE, digest=R30, boot=BEFORE, time='2026-12-10T19:09:00Z', result='pass',
            check='pass', desktop='healthy', guardian='active', lines=[]), **fields))

    def open_journal(self):
        (self.home / 'records/outcome-pending.json').write_text('{}')

    def health(self):
        return json.loads((self.changes / 'health.json').read_text())

    # --- the stand-ins: the n-th call runs the n-th body, the last one stays

    def stand_in(self, path, bodies):
        calls = path.with_name(path.name + '.calls')
        calls.unlink(missing_ok=True)
        cases = ''.join(f'{"*" if n == len(bodies) else n})\n{body}\n;;\n' for n, body in enumerate(bodies, 1))
        path.write_text(f'#!/usr/bin/bash\necho "$0 $*" >> {calls}\ncase $(wc -l < {calls}) in\n{cases}esac\n')
        path.chmod(0o700)

    def calls(self, path):
        calls = path.with_name(path.name + '.calls')
        return calls.read_text().splitlines() if calls.exists() else []

    def install_tools(self, version, name=TOOLSET):
        self.at = self.home / name / 'at'
        self.at.parent.mkdir(mode=0o700)
        history = self.at.parent / 'history.json'
        history.write_text(json.dumps(dict(tools_version=version, releases=[])))
        history.chmod(0o600)
        (self.home / 'at').unlink(missing_ok=True)
        (self.home / 'at').symlink_to(name + '/at')

    def check_does(self, *bodies):
        self.stand_in(self.at, bodies)

    def answers(self, *replies):
        """Each reply is the supervisor's JSON value, raw text, or None for a supervisor that does not answer."""
        bodies = []
        for number, reply in enumerate(replies):
            if reply is None:
                bodies.append('echo "The AresOS desktop supervisor is not running." >&2; exit 1')
                continue
            path = self.root / f'reply-{number}'
            path.write_text(reply if isinstance(reply, str) else json.dumps(reply, indent=2) + '\n')
            bodies.append(f'cat {path}')
        self.stand_in(self.desktop, bodies)

    def start(self):
        """One start of the system: (exit status, the log's lines)."""
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            status = self.program.main()
        self.log = output.getvalue()
        return status, self.log.splitlines()


class DueTest(Case):
    """The due table, row by row, from the top."""

    def due(self, digest=R30):
        return self.program.due(digest)

    def test_an_existing_journal_is_due_whatever_the_public_files_say(self):
        self.changed()
        self.good_health()
        self.assertFalse(self.due()[0])
        self.open_journal()
        self.assertEqual(self.due(), (True, 'the tools have an open change'))
        # A journal that is no ordinary file is still not "no journal".
        journal = self.home / 'records/outcome-pending.json'
        journal.unlink()
        journal.symlink_to('/nowhere')
        self.assertTrue(self.due()[0])

    def test_a_journal_that_cannot_be_looked_for_is_due(self):
        self.changed()
        self.good_health()
        with mock.patch.object(self.program.os, 'lstat', side_effect=PermissionError(13, 'denied')):
            self.assertTrue(self.due()[0])

    def test_the_public_copy_decides_nothing(self):
        """It can be out of date, broken or missing: the private record decides, and the copy is left as it is."""
        current = self.changed().read_text()
        self.good_health(change=OLDER)
        # As it stands in every other test too: the copy names an older change that was confirmed and checked.
        self.assertEqual(self.due(), (True, f'change {CHANGE} has no good result for the running release'))
        self.changed('open')
        self.good_health()
        for text in (current, 'not json', None):
            self.copy.unlink()
            if text is not None:
                self.copy.write_text(text)
            with self.subTest(text=text):
                self.assertEqual(self.due(), (True, f'change {CHANGE} is open'))
                self.start()
                self.assertEqual(self.health()['change'], CHANGE)
                self.assertEqual(self.copy.read_text() if self.copy.exists() else None, text)
            self.copy.write_text('')
        self.changed()
        self.good_health()
        self.copy.write_text(current.replace('confirmed', 'open'))
        self.assertFalse(self.due()[0])
        self.latest.unlink()
        self.assertEqual(self.due(), (False, 'no change was ever recorded'))

    def test_an_open_or_unknown_change_is_due_even_with_a_good_result(self):
        self.good_health()
        for status in ('open', 'unknown'):
            self.changed(status)
            self.assertEqual(self.due(), (True, f'change {CHANGE} is {status}'))

    def test_a_change_that_cannot_be_used_is_due(self):
        self.good_health()
        for text in ('', 'not json', '[]', '"text"', '{}', '[' * 100_000, '\udcff'.encode('utf-8', 'surrogateescape'),
                     ' ' * (64 * 1024) + '{}'):
            with self.subTest(text=text[:20]):
                self.changed().write_bytes(text if isinstance(text, bytes) else text.encode())
                needed, why = self.due()
                self.assertTrue(needed)
                self.assertIn('last-change.json cannot be used', why)
        for fields in (dict(schema='aresos-change2'), dict(change=None), dict(change='a' * 31), dict(change='../' + 'a' * 32),
                       dict(change=CHANGE + '\n'), dict(status=None), dict(status=''), dict(status='Open'),
                       dict(status='open '), dict(status=['open']), dict(made_in=None), dict(made_in=''),
                       dict(made_in='yesterday'), dict(made_in=BEFORE + '\n'), dict(made_in=[BEFORE])):
            with self.subTest(fields=fields):
                self.changed(**fields)
                needed, why = self.due()
                self.assertTrue(needed)
                self.assertIn('last-change.json cannot be used', why)
        for field in ('schema', 'change', 'status', 'made_in'):
            with self.subTest(missing=field):
                path = self.changed()
                self.assertFalse(self.due()[0])
                value = json.loads(path.read_text())
                del value[field]
                path.write_text(json.dumps(value))
                self.assertTrue(self.due()[0])

    def test_a_record_or_folder_that_is_not_only_roots_is_due(self):
        self.good_health()
        path = self.changed()
        # Nobody else may even read it or enter its folders.
        for change, undo in ((lambda: path.chmod(0o640), lambda: path.chmod(0o600)),
                             (lambda: path.chmod(0o604), lambda: path.chmod(0o600)),
                             (lambda: self.records.chmod(0o750), lambda: self.records.chmod(0o700)),
                             (lambda: self.records.chmod(0o701), lambda: self.records.chmod(0o700)),
                             (lambda: self.home.chmod(0o750), lambda: self.home.chmod(0o700)),
                             (lambda: self.home.chmod(0o701), lambda: self.home.chmod(0o700)),
                             (lambda: self.patch(ROOT=os.getuid() + 1), lambda: self.patch(ROOT=os.getuid()))):
            self.assertFalse(self.due()[0])
            change()
            needed, why = self.due()
            self.assertTrue(needed)
            self.assertIn('only root\'s', why)
            undo()

    def test_a_link_a_pipe_or_a_folder_in_place_of_the_record_is_due(self):
        self.good_health()
        path = self.changed()
        elsewhere = self.root / 'elsewhere.json'
        path.rename(elsewhere)
        for make in (lambda: path.symlink_to(elsewhere), lambda: path.symlink_to('/nowhere'), lambda: os.mkfifo(path),
                     path.mkdir):
            make()
            self.assertTrue(self.due()[0])
            path.rmdir() if path.is_dir() else path.unlink()

    def test_a_link_in_place_of_a_folder_is_due(self):
        self.good_health()
        self.changed()
        for folder in (self.records, self.home):
            folder.rename(self.root / 'elsewhere')
            folder.symlink_to(self.root / 'elsewhere')
            needed, why = self.due()
            self.assertTrue(needed)
            self.assertIn('not an ordinary folder', why)
            folder.unlink()
            (self.root / 'elsewhere').rename(folder)
            self.assertFalse(self.due()[0])

    def test_a_good_result_for_this_change_and_this_release_is_enough(self):
        self.good_health()
        for status in ('confirmed', 'confirmed-with-finish-error', 'not-applied', 'stopped-not-applied',
                       'refused-before-change', 'applied-not-restarted', 'in-place-not-started'):
            self.changed(status)
            self.assertEqual(self.due(), (False, f'change {CHANGE} was checked in boot {BEFORE}'))

    def test_any_other_result_is_due(self):
        self.changed()
        self.assertEqual(self.due(), (True, f'change {CHANGE} was never checked after a start'))
        for fields in (dict(result='stop'), dict(result='not-yet'), dict(result=True), dict(change=OLDER), dict(digest=R29),
                       dict(digest=None), dict(schema='aresos-health2'), dict(change=None), dict(boot='yesterday'),
                       dict(boot=None)):
            with self.subTest(fields=fields):
                self.good_health(**fields)
                self.assertTrue(self.due()[0])
        self.good_health()
        self.assertTrue(self.due(R29)[0])
        self.good_health(digest=None)
        self.assertTrue(self.due(None)[0], 'an unknown release must not match an unknown release')

    def test_a_result_that_is_not_only_roots_is_due(self):
        self.changed()
        path = self.good_health()
        for wrong, mode, right in ((path, 0o666, 0o644), (self.changes, 0o775, 0o755), (self.changes, 0o757, 0o755)):
            self.assertFalse(self.due()[0])
            wrong.chmod(mode)
            needed, why = self.due()
            self.assertTrue(needed)
            self.assertIn('has no usable health.json', why)
            wrong.chmod(right)
        path.rename(self.root / 'elsewhere.json')
        path.symlink_to(self.root / 'elsewhere.json')
        self.assertTrue(self.due()[0])

    def test_nothing_recorded_is_not_due(self):
        self.assertEqual(self.due(), (False, 'no change was ever recorded'))
        self.good_health()  # alone it says nothing
        self.assertEqual(self.due(), (False, 'no change was ever recorded'))
        for path in (self.home / 'records', self.home):  # an image without installed tools
            path.rmdir() if path.name == 'records' else path.rename(self.root / 'gone')
        self.assertEqual(self.due(), (False, 'no change was ever recorded'))

    def test_a_start_with_nothing_due_asks_nobody_and_writes_one_line(self):
        self.assertEqual(self.start(), (0, ['nothing due: no change was ever recorded']))
        self.assertFalse(self.changes.exists())
        self.changed()
        before = self.good_health().read_bytes()
        self.assertEqual(self.start(), (0, [f'nothing due: change {CHANGE} was checked in boot {BEFORE}']))
        self.assertEqual((self.changes / 'health.json').read_bytes(), before)
        self.assertEqual((self.calls(self.at), self.calls(self.desktop), self.clock.waits), ([], [], []))


class RunningReleaseTest(Case):
    def test_the_digest_comes_from_the_folder_that_ostree_started(self):
        self.assertEqual(self.program.running_digest(), R30)
        self.starts(self.deployments / ('c' * 64 + '.1'))
        self.assertEqual(self.program.running_digest(), R29)

    def test_another_folder_never_counts_as_the_running_one(self):
        """Both numbers decide: an inode of another file system is another folder, and so is a .origin file's."""
        info = self.deployment.stat()
        for numbers in ((info.st_dev + 1, info.st_ino), (info.st_dev, info.st_ino + 10 ** 12), (0, 0),
                        (info.st_ino, info.st_dev), (info.st_dev, self.origin.stat().st_ino),
                        (info.st_dev, self.deployments.stat().st_ino)):
            self.booted.write_bytes(booted(*numbers))
            with self.subTest(numbers=numbers), self.assertRaisesRegex(self.program.Unusable, 'no single deployment'):
                self.program.running_digest()

    def test_the_record_as_ostree_writes_it(self):
        self.assertEqual(len(BOOTED), 194)
        self.assertEqual(booted(42, 1234567), BOOTED)  # the rules by hand, and what ostree wrote
        self.assertEqual(self.program.started_folder(BOOTED), (42, 1234567))

    def refused(self, raw):
        with self.assertRaisesRegex(self.program.Unusable, 'is not a record as ostree writes it'):
            self.program.started_folder(raw)

    def test_the_entry_counts_wherever_it_stands_and_however_long_the_record_is(self):
        """One byte or two for the numbers, in the record and in its entries, and the lengths where that changes."""
        own = folder_entry(7, 8)
        for entries in ([own], [*OTHERS, own], [*OTHERS[:2], own, *OTHERS[2:]], [own, *OTHERS * 8], [*OTHERS * 40, own]):
            self.assertEqual(self.program.started_folder(record(*entries)), (7, 8))
        for length in range(150, 310):
            raw = record(own, entry(b'x', b'ay', b'\xff' * length), OTHERS[0])
            with self.subTest(length=length):
                self.assertEqual(self.program.started_folder(raw), (7, 8))
        self.assertLess(len(record(own, entry(b'x', b'ay', b'\xff' * 150))), 256)

    def test_what_looks_like_the_entry_inside_another_value_never_counts(self):
        """The fix check's record: the other release's folder stands in a value of bytes, aligned like an entry."""
        other = (self.deployments / ('c' * 64 + '.1')).stat()
        for decoy in (folder_entry(other.st_dev, other.st_ino), booted(other.st_dev, other.st_ino)):
            hidden = entry(b'note', b'ay', decoy)
            self.assertEqual(hidden.index(KEY) % 8, 0)
            info = self.deployment.stat()
            for entries in ([hidden, folder_entry(info.st_dev, info.st_ino)], [folder_entry(info.st_dev, info.st_ino), hidden]):
                self.booted.write_bytes(record(*entries, *OTHERS))
                self.assertEqual(self.program.running_digest(), R30)
            self.refused(record(hidden, *OTHERS))

    def test_a_record_of_the_start_of_another_form_is_no_digest(self):
        own, value = folder_entry(7, 8), struct.pack('<QQ', 7, 8)
        good = record(own, *OTHERS)
        self.assertEqual(self.program.started_folder(good), (7, 8))
        table = len(good) - 6
        self.assertEqual(list(good[table:]), [54, 76, 108, 132, 164, 188])

        def ends(*numbers):
            return good[:table] + bytes(numbers)
        bad = {
            'empty': b'', 'zeros': bytes(64), 'no entry for the folder': record(*OTHERS),
            'a second one': record(own, *OTHERS, own), 'a second one with other numbers': record(own, folder_entry(7, 9)),
            'another type': record(entry(KEY, b'(xx)', value), *OTHERS), 'two types': record(entry(KEY, b'tt', value)),
            'a right and a wrong one': record(own, entry(KEY, b'b', b'\1')),
            'half the numbers': record(entry(KEY, b'(tt)', value[:8])), 'a longer value': record(entry(KEY, b'(tt)', value * 2)),
            'no type': record(own, entry(b'x', b'', b'\1')), 'a type of no letters': record(own, entry(b'x', b'\1', b'b')),
            'another key': good.replace(KEY, KEY.upper()), 'a longer key': record(entry(KEY + b'2', b'(tt)', value)),
            'a key with a zero in it': record(own, entry(b'x\0x', b'b', b'\1')),
            'a key without its zero': good[:53] + bytes([25]) + good[54:],
            'a key without text': record(own, entry(b'', b'b', b'\1')),
            'a key\'s end after its entry': good[:53] + bytes([200]) + good[54:],
            'a key\'s end at its start': good[:53] + bytes([0]) + good[54:],
            'no table of ends': good[:table], 'cut short': good[:-1], 'one byte more': good + b'\0',
            'ends out of order': ends(54, 108, 76, 132, 164, 188), 'an end twice': ends(54, 54, 108, 132, 164, 188),
            'an end after the data': ends(54, 76, 108, 132, 250, 188), 'the last end after the file': ends(54, 76, 108, 132, 164, 255),
            'an end left out': ends(54, 76, 108, 132, 188), 'the last end left out': ends(54, 76, 108, 132, 164),
            # Its last two bytes say that the table begins one byte before the end, and that byte is the entry's true end.
            'something after the last entry': own.ljust(54 * 256, b'\0') + bytes([54]),
            'something between the entries': record(own, *OTHERS, fill=b'\1'),
            'something between a key and its value': record(folder_entry(7, 8, fill=b'\1'), *OTHERS),
            'the same in another entry': record(own, entry(b'x', b'b', b'\1', fill=b'\1')),
            'a byte before it': b'\0' + good, 'zeros before it': bytes(8) + good, 'twice': padded(good) + good,
            # Both are 256 bytes long, so their numbers are read as two bytes, and 255 with one byte each would do.
            'wider ends than it needs': record(own, entry(b'x', b'ay', bytes(184)), width=2),
            'a wider end of a key than it needs': record(own, entry(b'x', b'ay', bytes(243), width=2)),
        }
        self.assertEqual(len(bad['wider ends than it needs']), 256)
        self.assertEqual(len(entry(b'x', b'ay', bytes(243), width=2)), 256)
        for name, raw in bad.items():
            with self.subTest(name=name):
                self.refused(raw)
        self.booted.write_bytes(good + bytes(64 * 1024))
        with self.assertRaisesRegex(self.program.Unusable, 'too large'):
            self.program.running_digest()

    def test_only_a_folder_can_be_the_running_one(self):
        """A file with the name and the .origin of a deployment, and its own two numbers in the record."""
        name = self.deployments / ('e' * 64 + '.0')
        name.write_text('')
        shutil.copy2(self.origin, self.origin_of(name))
        info = name.stat()
        self.booted.write_bytes(booted(info.st_dev, info.st_ino))
        with self.assertRaisesRegex(self.program.Unusable, 'no single deployment'):
            self.program.running_digest()

    @unittest.skipIf(GLib is None, 'GLib through gi')
    def test_the_program_reads_what_glib_writes(self):
        chance = random.Random(370)
        values = dict(b=lambda: chance.random() < 0.5, u=lambda: chance.getrandbits(32), t=lambda: chance.getrandbits(64),
                      s=lambda: 'x' * chance.randrange(300), ay=lambda: chance.randbytes(chance.randrange(300)))
        for _ in range(300):
            numbers = chance.getrandbits(64), chance.getrandbits(64)
            entries = [(f'key-{number}' * chance.randrange(1, 4), kind, values[kind]())
                       for number, kind in enumerate(chance.choices(list(values), k=chance.randrange(12)))]
            entries.insert(chance.randrange(len(entries) + 1), (KEY.decode(), '(tt)', numbers))
            variant = GLib.Variant('a{sv}', {key: GLib.Variant(kind, value) for key, kind, value in entries})
            raw = variant.get_data_as_bytes().get_data()
            self.assertEqual(self.program.started_folder(raw), numbers)
            # And this module's own builder follows the same rules.
            self.assertEqual(record(*(entry(key.encode(), kind.encode(), GLib.Variant(kind, value).get_data_as_bytes().get_data()
                                            or b'') for key, kind, value in entries)), raw)

    @unittest.skipIf(GLib is None, 'GLib through gi')
    def test_the_program_never_reads_another_folder_than_glib(self):
        """Every byte of the record changed in turn: what the program still accepts, GLib reads in the same way."""
        accepted = 0
        for at in range(len(BOOTED)):
            for change in (1, 2, 4, 8, 16, 32, 64, 128, 255):
                raw = BOOTED[:at] + bytes([BOOTED[at] ^ change]) + BOOTED[at + 1:]
                variant = GLib.Variant.new_from_bytes(GLib.VariantType('a{sv}'), GLib.Bytes.new(raw), False)
                said = variant.lookup_value(KEY.decode(), GLib.VariantType('(tt)'))
                try:
                    found = self.program.started_folder(raw)
                except self.program.Unusable:
                    # Of what GLib finds sound it refuses only a control character in another entry's key.
                    self.assertTrue(not variant.is_normal_form() or said is None or not 32 <= raw[at] <= 126, (at, change))
                    continue
                accepted += 1
                self.assertEqual(found, said.unpack() if said is not None else None, (at, change))
        self.assertGreater(accepted, 16 * 9)

    def test_a_record_of_the_start_that_is_not_only_roots_is_no_digest(self):
        self.booted.chmod(0o666)
        with self.assertRaisesRegex(self.program.Unusable, 'only root\'s'):
            self.program.running_digest()
        self.booted.rename(self.root / 'elsewhere')
        with self.assertRaises(FileNotFoundError):
            self.program.running_digest()
        self.booted.symlink_to(self.root / 'elsewhere')
        with self.assertRaises(self.program.Unusable):
            self.program.running_digest()

    def test_an_origin_that_cannot_be_read_for_certain_is_no_digest(self):
        line = f'container-image-reference=ostree-unverified-registry:ghcr.io/ares-empire/aresos@{R30}\n'
        for text in ('', '[origin]\n', line + line, line.replace(R30, 'sha256:30'), line.replace('@' + R30, ':stable'),
                     'x' * (64 * 1024) + '\n' + line):
            with self.subTest(text=text[:60]), self.assertRaises(self.program.Unusable):
                self.origin.write_text(text)
                self.program.running_digest()
        self.origin.write_text(line)
        self.assertEqual(self.program.running_digest(), R30)
        self.origin.chmod(0o666)
        with self.assertRaises(self.program.Unusable):
            self.program.running_digest()
        self.origin.unlink()
        with self.assertRaises(FileNotFoundError):
            self.program.running_digest()
        (self.root / 'elsewhere').write_text(line)
        self.origin.symlink_to(self.root / 'elsewhere')
        with self.assertRaises(self.program.Unusable):
            self.program.running_digest()

    def test_an_unknown_release_is_due_and_never_passes(self):
        self.changed()
        self.good_health()
        self.origin.unlink()
        status, log = self.start()
        self.assertEqual(status, 0)
        self.assertIn('the running release is not known: [Errno 2] No such file or directory: '
                      f"'{self.origin.name}'", log)
        self.assertEqual({key: self.health()[key] for key in ('result', 'check', 'desktop', 'digest', 'change')},
                         dict(result='not-yet', check='pass', desktop='healthy', digest=None, change=CHANGE))


class ReplyTest(Case):
    """The reply table. The program runs the stand-in and judges what it prints."""

    def asked(self, reply):
        self.answers(reply)
        return self.program.ask_desktop()

    def test_every_row(self):
        for reply, word in (
                (dict(ok=True, state='IN_WORLD'), 'healthy'),
                (dict(ok=True, state='SETUP', reason='setup'), 'healthy'),
                (dict(ok=True, state='SETUP', reason='setup_cancelled'), 'healthy'),
                (dict(ok=True, state='SETUP', reason='setup_closed'), 'healthy'),
                (dict(ok=True, state='SETUP', reason='setup_crashed'), 'setup-failed'),
                (dict(ok=True, state='SETUP', reason='setup_unfinished'), 'setup-failed'),
                (dict(ok=True, state='SETUP', reason='setup_of_a_later_desktop'), 'setup-failed'),
                (dict(ok=True, state='SETUP', reason=None), 'setup-failed'),
                (dict(ok=True, state='SETUP', reason=['setup']), 'setup-failed'),
                (dict(ok=True, state='SETUP'), 'setup-failed'),
                (dict(ok=True, state='AUTH_REQUIRED', reason='expired'), 'healthy'),
                (dict(ok=True, state='RECOVERY', reason='quit'), 'healthy'),
                (dict(ok=True, state='OFF', reason='off', latched=True, helper=True, home_healthy=True), 'healthy'),
                (dict(ok=True, state='OFF', reason='quit', helper=True, home_healthy=True), 'healthy'),
                (dict(ok=True, state='OFF', reason='waits', helper=True, home_healthy=True), 'healthy'),
                (dict(ok=True, state='OFF', reason='off', helper=True), 'home-failing'),
                (dict(ok=True, state='OFF', reason='quit', helper=False, home_healthy=True), 'home-failing'),
                (dict(ok=True, state='OFF', reason='waits', helper=1, home_healthy=True), 'home-failing'),
                (dict(ok=True, state='OFF', reason='waits', helper=True, home_healthy=1), 'home-failing'),
                (dict(ok=True, state='OFF', reason='asleep'), 'unknown-state'),
                (dict(ok=True, state='OFF', reason=['off']), 'unknown-state'),
                (dict(ok=True, state='OFF'), 'unknown-state'),
                (dict(ok=True, state='STARTING'), 'starting'),
                (dict(ok=True, state='RECOVERY', reason='start_timeout'), 'recovery'),
                (dict(ok=True, state='RECOVERY', reason=None), 'recovery'),
                (dict(ok=True, state='RECOVERY', reason=['quit']), 'recovery'),
                (dict(ok=True, state='STOPPING'), 'stopping'),
                (dict(ok=False, state='IN_WORLD'), 'refused'),
                (dict(ok='true', state='IN_WORLD'), 'refused'),
                (dict(ok=1, state='IN_WORLD'), 'refused'),
                (dict(state='IN_WORLD'), 'refused'),
                (dict(ok=False, error='malformed', message='quit'), 'refused'),
                (dict(ok=True), 'unknown-state'),
                (dict(ok=True, state=''), 'unknown-state'),
                (dict(ok=True, state=['IN_WORLD']), 'unknown-state'),
                (dict(ok=True, state=dict(IN_WORLD=True)), 'unknown-state'),
                (dict(ok=True, state='in_world'), 'unknown-state'),
                (None, 'no-answer'), ('', 'no-answer'), ('IN_WORLD\n', 'no-answer'), ('["ok"]', 'no-answer'),
                ('true', 'no-answer'), ('[' * 100_000, 'no-answer')):
            with self.subTest(reply=str(reply)[:80]):
                self.assertEqual(self.asked(reply), word)

    def test_a_reply_that_is_too_long_is_no_answer(self):
        good = dict(ok=True, state='IN_WORLD', windows=[])
        self.assertEqual(self.asked(dict(good, windows=['x' * 100_000])), 'healthy')
        self.assertEqual(self.asked(dict(good, windows=['x' * 300_000])), 'no-answer')
        self.assertEqual(self.asked('\n' * 300_000 + json.dumps(good)), 'no-answer')

    def test_a_status_command_that_failed_is_no_answer_whatever_it_printed(self):
        self.stand_in(self.desktop, ['echo \'{"ok": true, "state": "IN_WORLD"}\'; exit 1'])
        self.assertEqual(self.program.ask_desktop(), 'no-answer')
        self.desktop.unlink()
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(self.program.ask_desktop(), 'no-answer')

    def test_the_command_runs_as_the_ordinary_user_with_a_fixed_environment(self):
        self.assertEqual(self.real['AS_ARES'], dict(user=1001, group=1001, extra_groups=[], env=dict(
            PATH='/usr/sbin:/usr/bin:/sbin:/bin', HOME='/var/home/ares', XDG_RUNTIME_DIR='/run/user/1001',
            LANG='C.UTF-8', PYTHONNOUSERSITE='1')))
        self.assertEqual(load().DESKTOP, '/usr/libexec/aresos-desktop')
        with mock.patch.object(self.program, 'run', return_value=(1, b'')) as run:
            self.program.ask_desktop()
        self.assertEqual(run.call_args.args, ([str(self.desktop), 'status'], 15, 256 * 1024))
        self.assertEqual(run.call_args.kwargs, dict(stderr=-3, env=self.real['AS_ARES']['env']))

    def test_the_guardian_must_be_active(self):
        ask = self.real['ask_guardian']
        for answer, word in (((0, b'active\n'), 'active'), ((0, b'inactive\n'), 'not-active'), ((0, b'failed\n'), 'not-active'),
                             ((0, b''), 'not-active'), ((1, b'active\n'), 'not-active'), ((None, b'active\n'), 'not-active')):
            with mock.patch.object(self.program, 'run', return_value=answer) as run:
                self.assertEqual(ask(), word)
            self.assertEqual(run.call_args.args[0], ['/usr/bin/systemctl', 'show', '--property=ActiveState', '--value',
                                                     'aresos-guardian.service'])


class RunTest(Case):
    """run() with real children and the real clock."""

    def setUp(self):
        super().setUp()
        self.patch(time=time, KILL_GRACE=1)

    def bash(self, body, seconds=20, limit=100):
        path = self.root / 'child'
        path.write_text(body)
        return self.program.run(['/usr/bin/bash', str(path)], seconds, limit)

    def test_output_and_status(self):
        self.assertEqual(self.bash('cat; echo out; pwd; exit 7'), (7, b'out\n/\n'))

    def test_only_the_end_of_a_long_output_is_kept(self):
        status, output = self.bash('head -c 3000000 /dev/zero; echo end', limit=10)
        self.assertEqual((status, len(output), output[-4:]), (0, 11, b'end\n'))

    def test_the_time_limit_ends_the_program_and_what_it_started(self):
        for trap in ('', 'trap "" TERM; '):
            with self.subTest(trap=trap):
                pid = self.root / 'pid'
                begun = time.monotonic()
                status, output = self.bash(f'{trap}echo begun; sleep 60 & echo $! > {pid}; wait; sleep 60', seconds=0.5)
                self.assertEqual((status, output), (None, b'begun\n'))
                self.assertLess(time.monotonic() - begun, 10)
                self.assertTrue(self.gone(int(pid.read_text())))

    def gone(self, pid):
        for _ in range(100):
            try:
                if pathlib.Path(f'/proc/{pid}/stat').read_text().rsplit(')', 1)[1].split()[0] == 'Z':
                    return True
            except OSError:
                return True
            time.sleep(0.02)
        return False

    def test_a_program_that_ended_counts_although_something_holds_its_output_open(self):
        begun = time.monotonic()
        pid = self.root / 'pid'
        self.assertEqual(self.bash(f'sleep 30 & echo $! > {pid}; echo done; exit 3')[0], 3)
        self.assertLess(time.monotonic() - begun, 10)
        os.kill(int(pid.read_text()), signal.SIGKILL)

    def test_a_thief_at_the_pipe_does_not_defeat_the_time_limit(self):
        """Another process of the same user can open the pipe and take the bytes after select announced them."""
        def stolen(readers, writers, errors, seconds):
            ready = select.select(readers, writers, errors, seconds)
            if ready[0]:
                os.read(readers[0].fileno(), 65536)
            return ready
        self.patch(select=types.SimpleNamespace(select=stolen))
        begun = time.monotonic()
        self.assertEqual(self.bash('echo taken; exec sleep 4', seconds=0.5), (None, b''))
        self.assertLess(time.monotonic() - begun, 3)

    def test_a_program_that_cannot_be_started(self):
        with contextlib.redirect_stdout(io.StringIO()) as output:
            self.assertEqual(self.program.run([str(self.root / 'missing')], 1, 1), (127, b''))
        self.assertIn('could not be started', output.getvalue())


class ToolsTest(Case):
    """Which installed tools are called at all."""

    def checked(self):
        with contextlib.redirect_stdout(io.StringIO()) as output:
            word = self.program.run_check(self.clock.now)[0]
        self.log = output.getvalue()
        return word

    def refused(self, reason):
        self.assertEqual(self.checked(), 'not-supported')
        self.assertEqual(self.calls(self.at), [])
        self.assertEqual(self.log.count('\n'), 1)
        self.assertIn(reason, self.log)

    def test_version_8_and_later_are_called_by_their_own_entry(self):
        self.assertEqual(self.checked(), 'pass')
        # Not through the link: what was judged is what starts.
        self.assertEqual(self.calls(self.at), [f'{self.home}/{TOOLSET}/at check after-start'])
        self.install_tools(9, 'tools-' + '0' * 64)
        self.check_does(PASSED)
        self.assertEqual(self.checked(), 'pass')

    def test_the_check_runs_as_root_with_a_fixed_environment(self):
        with mock.patch.object(self.program, 'run', return_value=(0, b'PASS check after-start\n')) as run:
            self.assertEqual(self.checked(), 'pass')
        self.assertEqual(run.call_args.args, (['/usr/bin/bash', str(self.at), 'check', 'after-start'], 240, 64 * 1024))
        # No other user, and nothing of the caller's environment.
        self.assertEqual(run.call_args.kwargs, dict(stderr=subprocess.STDOUT, env=dict(
            PATH='/usr/sbin:/usr/bin:/sbin:/bin', HOME='/root', LANG='C.UTF-8')))

    def test_a_busy_check_is_repeated_with_the_same_toolset(self):
        """The link is followed once. Another toolset that is installed meanwhile waits for the next start."""
        newer = 'tools-' + '0' * 64
        self.check_does(f'ln -sfn {newer}/at {self.home}/at; exit 75', PASSED)
        old = self.at
        self.install_tools(9, newer)
        self.check_does(PASSED)
        (self.home / 'at').unlink()
        (self.home / 'at').symlink_to(TOOLSET + '/at')
        self.assertEqual(self.checked(), 'pass')
        self.assertEqual(os.readlink(self.home / 'at'), newer + '/at')
        self.assertEqual((len(self.calls(old)), self.calls(self.at)), (2, []))

    def test_version_7_is_never_called(self):
        for version in (7, 2, 0, -8):
            (self.at.parent / 'history.json').write_text(json.dumps(dict(tools_version=version, releases=[])))
            self.refused(f'version {version} cannot check after a start')

    def test_a_history_that_names_no_version_is_never_called(self):
        history = self.at.parent / 'history.json'
        for text in ('', '{}', '[8]', '{"tools_version": "8"}', '{"tools_version": true}', '{"tools_version": 8.0}',
                     '{"tools_version": null}', 'x' * 100_000):
            history.write_text(text)
            self.refused('the installed tools were not called')
        history.write_text('{"tools_version": 8}')
        history.chmod(0o644)
        self.refused('only root\'s')
        history.unlink()
        self.refused('not installed completely')  # as the first tools, which had no history
        (self.root / 'elsewhere').write_text('{"tools_version": 8}')
        history.symlink_to(self.root / 'elsewhere')
        self.refused('cannot be opened')

    def test_an_entry_of_another_form_is_never_called(self):
        entry = self.home / 'at'
        for target in ('tools/at', TOOLSET + '/owner.py', TOOLSET + '/../' + TOOLSET + '/at', f'{self.home}/{TOOLSET}/at',
                       f'{self.root}/elsewhere/at', 'tools-ffff/at'):
            entry.unlink()
            entry.symlink_to(target)
            self.refused('not root\'s link to a toolset')
        entry.unlink()
        self.refused('not installed completely')
        self.stand_in(entry, [PASSED])  # no link but a program
        self.refused('not root\'s link to a toolset')
        self.assertEqual(self.calls(entry), [])

    def test_a_toolset_that_is_not_only_roots_is_never_called(self):
        for path, mode in ((self.home, 0o755), (self.at.parent, 0o770), (self.at, 0o755)):
            before = stat.S_IMODE(path.stat().st_mode)
            path.chmod(mode)
            self.refused('only root\'s')
            path.chmod(before)
        self.patch(ROOT=os.getuid() + 1)
        self.refused('only root\'s')
        self.patch(ROOT=os.getuid())
        self.at.parent.rename(self.root / 'elsewhere')
        self.at.parent.symlink_to(self.root / 'elsewhere')
        self.refused('not an ordinary folder')
        self.at.parent.unlink()
        (self.root / 'elsewhere').rename(self.at.parent)
        self.home.rename(self.root / 'elsewhere')
        self.home.symlink_to(self.root / 'elsewhere')
        self.refused('not an ordinary folder')

    def test_a_start_with_old_tools_is_not_confirmed_and_stays_due(self):
        self.changed('open')
        (self.at.parent / 'history.json').write_text('{"tools_version": 7, "releases": []}')
        status, log = self.start()
        self.assertEqual(status, 0)
        self.assertEqual(self.calls(self.at), [])
        self.assertEqual({key: self.health()[key] for key in ('result', 'check', 'desktop', 'lines')},
                         dict(result='not-yet', check='not-supported', desktop='healthy', lines=[]))
        self.assertTrue(self.program.due(R30)[0])


class StartTest(Case):
    """Whole starts after a change."""

    def setUp(self):
        super().setUp()
        self.changed('open')
        self.closes = (f"sed -i 's/\"status\": \"open\"/\"status\": \"confirmed\"/' {self.latest}; " + PASSED)
        self.check_does(self.closes)

    def result(self, *keys):
        return {key: self.health()[key] for key in keys or ('result', 'check', 'desktop', 'guardian')}

    def test_a_good_start(self):
        self.assertEqual(self.start(), (0, [
            f'check due: change {CHANGE} is open', 'desktop before the check: healthy', 'check: pass (exit status 0)',
            'desktop after the check: healthy; guardian: active', f'health.json: pass for change {CHANGE}']))
        health = self.health()
        self.assertEqual(list(health), ['schema', 'change', 'digest', 'boot', 'time', 'result', 'check', 'desktop',
                                        'guardian', 'lines'])
        self.assertRegex(health.pop('time'), r'^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$')
        self.assertEqual(health, dict(schema='aresos-health1', change=CHANGE, digest=R30, boot=BOOT, result='pass',
                                      check='pass', desktop='healthy', guardian='active',
                                      lines=['PASS check after-start', 'pin yes; transaction idle']))
        self.assertEqual(stat.S_IMODE((self.changes / 'health.json').stat().st_mode), 0o644)
        self.assertEqual(sorted(os.listdir(self.changes)), ['health.json', 'outcome.json'])
        self.assertEqual(json.loads(self.copy.read_text())['change'], OLDER)  # the copy is the tools' to renew
        # The next start has nothing to do; another release does.
        self.assertEqual(self.start()[1], [f'nothing due: change {CHANGE} was checked in boot {BOOT}'])
        self.starts(self.deployments / ('c' * 64 + '.1'))
        self.assertIn('has no good result for the running release', self.start()[1][0])

    def test_the_first_run_makes_the_folder_readable_and_only_roots(self):
        """A journal of older tools: no public file exists, and the caller's umask is the tools' strict one."""
        self.latest.unlink()
        self.copy.unlink()
        self.changes.rmdir()
        self.open_journal()
        os.umask(0o077)
        self.check_does('echo "STOP: the change is not in place"; exit 1')
        self.assertEqual(self.start()[0], 0)
        self.assertEqual(stat.S_IMODE(self.changes.stat().st_mode), 0o755)
        self.assertEqual(stat.S_IMODE((self.changes / 'health.json').stat().st_mode), 0o644)
        self.assertEqual(self.result('result', 'check', 'change', 'lines'),
                         dict(result='stop', check='stop', change=None, lines=['STOP: the change is not in place']))

    def test_a_passed_check_without_a_known_change_is_not_a_pass(self):
        self.latest.unlink()
        self.open_journal()
        self.check_does(PASSED)
        self.start()
        self.assertEqual(self.result('result', 'check', 'change'), dict(result='not-yet', check='pass', change=None))

    def test_a_supervisor_that_never_answers(self):
        self.answers(None)
        status, log = self.start()
        self.assertEqual(status, 0)
        self.assertEqual(self.result(), dict(result='not-yet', check='pass', desktop='no-answer', guardian='active'))
        self.assertEqual(self.clock.waits, [5] * 60)          # five minutes, and the check runs all the same
        self.assertEqual(len(self.calls(self.desktop)), 62)   # and it is asked once more after the check
        self.assertEqual(len(self.calls(self.at)), 1)
        self.assertEqual(json.loads(self.latest.read_text())['status'], 'confirmed')
        self.assertTrue(self.program.due(R30)[0])

    def test_a_slow_start_that_settles_in_time(self):
        starting = dict(ok=True, state='STARTING')
        self.answers(*[None] * 10, *[starting] * 12, dict(ok=True, state='IN_WORLD'))
        self.start()
        self.assertEqual(self.result(), dict(result='pass', check='pass', desktop='healthy', guardian='active'))
        self.assertEqual(self.clock.waits, [5] * 21)

    def test_picture_health_waits_for_the_home_and_helper(self):
        picture = dict(ok=True, state='OFF', reason='off', home_healthy=False, helper=True)
        self.answers(picture, picture, dict(picture, home_healthy=True, helper=False), dict(picture, home_healthy=True))
        self.start()
        self.assertEqual(self.result(), dict(result='pass', check='pass', desktop='healthy', guardian='active'))
        self.assertEqual(self.clock.waits, [5, 5])

    def test_a_start_that_never_settles_or_breaks_after_the_first_answer(self):
        for reply, word in ((dict(ok=True, state='STARTING'), 'starting'), (dict(ok=False), 'refused'),
                            (dict(ok=True, state='RECOVERY', reason='start_timeout'), 'recovery'),
                            (dict(ok=True, state='SETUP', reason='setup_crashed'), 'setup-failed'),
                            (dict(ok=True, state='OFF', reason='off', helper=True, home_healthy=False), 'home-failing'),
                            (dict(ok=True, state='STOPPING'), 'stopping')):
            with self.subTest(word=word):
                self.changed('open')
                self.clock.waits.clear()
                # Healthy before the check is not enough.
                self.answers(dict(ok=True, state='IN_WORLD'), reply)
                self.start()
                self.assertEqual(self.result()['desktop'], word)
                self.assertEqual(self.result()['result'], 'not-yet')
                self.assertEqual(self.clock.waits, [5] * 60)
                self.assertTrue(self.program.due(R30)[0])

    def test_an_inactive_guardian_is_not_a_pass(self):
        self.patch(ask_guardian=lambda: 'not-active')
        self.start()
        self.assertEqual(self.result(), dict(result='not-yet', check='pass', desktop='healthy', guardian='not-active'))

    def test_busy_then_pass(self):
        busy = 'echo "STOP: Another owner command is running"; exit 75'
        self.check_does(busy, busy, self.closes)
        status, log = self.start()
        self.assertEqual(self.result()['result'], 'pass')
        self.assertEqual(self.clock.waits, [60, 60])
        self.assertIn('check: another owner command is running (call 1 of 5)', log)
        self.assertNotIn('STOP', json.dumps(self.health()))

    def test_five_times_busy(self):
        self.check_does('echo "STOP: Another owner command is running"; exit 75')
        self.start()
        self.assertEqual(len(self.calls(self.at)), 5)
        self.assertEqual(self.clock.waits, [60] * 4)
        self.assertEqual(self.result(), dict(result='not-yet', check='busy', desktop='healthy', guardian='active'))
        self.assertTrue(self.program.due(R30)[0])

    def test_a_stop_is_called_once_and_kept_with_its_lines(self):
        self.check_does('echo "STOP: Loaded console keys differ from system layout"; echo "from stderr" >&2; exit 1')
        self.start()
        self.assertEqual(len(self.calls(self.at)), 1)
        self.assertEqual(self.result('result', 'check', 'lines'), dict(
            result='stop', check='stop', lines=['STOP: Loaded console keys differ from system layout', 'from stderr']))
        self.assertTrue(self.program.due(R30)[0])

    def test_a_zero_exit_without_the_tools_own_pass_is_not_a_pass(self):
        """A toolset file that a power cut emptied also ends with 0."""
        for body in ('', 'echo "PASS check"', 'echo "x PASS check after-start"'):
            with self.subTest(body=body):
                self.changed('open')
                self.check_does(body or ':')
                self.start()
                self.assertEqual(self.result('result', 'check'), dict(result='stop', check='stop'))

    def test_the_tools_own_pass_with_a_failing_exit_status_is_not_a_pass(self):
        """`at` printed it and failed afterwards: at the copy of the record, for one."""
        for status in (1, 2, 127, 137):
            with self.subTest(status=status):
                self.changed('open')
                self.check_does(f'echo "PASS check after-start"; exit {status}')
                self.start()
                self.assertEqual(self.result('result', 'check', 'lines'),
                                 dict(result='stop', check='stop', lines=['PASS check after-start']))

    def test_the_checks_time_limit(self):
        for said in ('looking at the disks', 'PASS check after-start'):
            with self.subTest(said=said):
                self.changed('open')
                self.patch(time=time, CHECK_LIMIT=0.5, KILL_GRACE=1)
                self.check_does(f'echo "{said}"; sleep 60')
                status, log = self.start()
                self.assertEqual(status, 0)
                self.assertIn('check: time-limit (exit status None)', log)
                self.assertEqual(self.result('result', 'check', 'lines'),
                                 dict(result='not-yet', check='time-limit', lines=[said]))

    def longest(self, answers, busy, took):
        """A whole start in made-up time: the desktop is silent up to its limit or answers at once, `busy` calls find
        another owner command after `took` seconds each, the next one never ends. (seconds, calls of the check)."""
        calls = []

        def run(argv, seconds, limit, **options):
            asked = argv[0] != '/usr/bin/bash'
            calls.append(asked)
            if asked and answers:
                return 0, b'{"ok": true, "state": "IN_WORLD"}'
            if not asked and calls.count(False) <= busy:
                self.clock.now += took
                return 75, b''
            self.clock.now += seconds + 2 * self.program.KILL_GRACE  # neither its time nor SIGTERM ends it
            return None, b''
        self.patch(run=run, ask_guardian=self.real['ask_guardian'])
        begun = self.clock.now
        self.assertEqual(self.start()[0], 0)
        self.assertEqual(self.health()['result'], 'not-yet')
        return self.clock.now - begun, calls.count(False)

    def test_every_way_ends_inside_the_units_time_limit(self):
        """One end for the whole program: the time that busy calls take is not added to the rest."""
        self.assertIn('\nTimeoutStartSec=15min\n', UNIT_PATH.read_text())
        for answers in (True, False):
            for busy in range(6):
                for took in range(0, 241, 10):
                    seconds, calls = self.longest(answers, busy, took)
                    with self.subTest(answers=answers, busy=busy, took=took, seconds=seconds):
                        self.assertLessEqual(seconds, 14 * 60)
                        self.assertGreaterEqual(calls, 1)
        # Quick answers leave the time for every call.
        self.assertEqual(self.longest(True, 5, 10)[1], 5)

    def test_the_check_always_gets_its_whole_time(self):
        """After a desktop that never answered, and after busy calls."""
        given = []

        def run(argv, seconds, limit, **options):
            if argv[0] == '/usr/bin/bash':
                given.append((seconds, self.clock.now))
                self.clock.now += 70
                return 75, b''
            self.clock.now += seconds
            return None, b''
        self.patch(run=run)
        begun = self.clock.now
        self.start()
        self.assertGreater(len(given), 1)
        for seconds, at in given:
            self.assertEqual(seconds, 240)
            self.assertLessEqual(at + seconds - begun, self.program.LIMIT)

    def test_no_pause_before_a_check_that_cannot_come(self):
        def run(argv, seconds, limit, **options):
            if argv[0] != '/usr/bin/bash':
                return 0, b'{"ok": true, "state": "IN_WORLD"}'
            self.clock.now += 230
            return 75, b''
        self.patch(run=run)
        self.start()
        self.assertEqual(self.clock.waits, [60])
        self.assertEqual(self.result('result', 'check'), dict(result='not-yet', check='busy'))

    def test_a_pause_that_lasts_too_long_starts_no_check_that_no_longer_fits(self):
        given = []

        def run(argv, seconds, limit, **options):
            if argv[0] != '/usr/bin/bash':
                return 0, b'{"ok": true, "state": "IN_WORLD"}'
            given.append(self.clock.now - begun + seconds)
            self.clock.now += 10
            return 75, b''

        def sleep(seconds):
            self.clock.now += seconds + late
        self.patch(run=run)
        self.clock.sleep = sleep
        calls = {}
        for late in range(0, 1001, 10):
            begun = self.clock.now
            given.clear()
            self.start()
            with self.subTest(late=late):
                self.assertLessEqual(max(given), self.program.LIMIT)
                self.assertEqual(self.result('result', 'check'), dict(result='not-yet', check='busy'))
            calls[late] = len(given)
        # A second check ends exactly at the limit after a pause of 530 s, 470 more than asked.
        self.assertEqual((calls[0], calls[470], calls[480]), (5, 2, 1))

    def test_what_the_tools_print_is_kept_short_and_plain(self):
        self.check_does('printf "a\\tb\\033[31m\\n"; for i in $(seq 300); do echo "line $i"; done; '
                        'head -c 2000 /dev/zero | tr "\\\\0" x; echo; printf "\\377\\n"; exit 1')
        self.start()
        lines = self.health()['lines']
        self.assertEqual(len(lines), 100)
        self.assertEqual((len(lines[-2]), lines[0]), (500, 'line 203'))
        self.check_does('printf "a\\tb\\033[31m\\n"; exit 1')
        self.start()
        self.assertEqual(self.health()['lines'], ['a?b?[31m'])

    def test_nothing_of_a_strange_reply_reaches_the_file_or_the_log(self):
        mark = 'MARK-OF-THE-ORDINARY-USER'
        for reply in (dict(ok=True, state=mark, reason=mark, windows=[mark], message=mark),
                      dict(ok=mark, state='IN_WORLD'), dict(ok=True, state='RECOVERY', reason=mark),
                      dict(ok=True, state='IN_WORLD', instance=mark), {mark: mark},
                      dict(ok=True, state=mark * 100_000), mark, mark * 100_000, '{"ok": true, "' + mark):
            with self.subTest(reply=str(reply)[:60]):
                self.changed('open')
                self.answers(reply)
                self.start()
                self.assertNotIn(mark, (self.changes / 'health.json').read_text())
                self.assertNotIn(mark, self.log)
                self.assertLess((self.changes / 'health.json').stat().st_size, 2000)
        self.stand_in(self.desktop, [f'echo {mark} >&2; exit 1'])
        self.start()
        self.assertNotIn(mark, (self.changes / 'health.json').read_text() + self.log)

    def test_a_change_that_begins_while_this_runs_gets_no_pass(self):
        """An owner command after the check: this start says nothing about its change."""
        newer = 'c' * 32
        self.check_does(f"sed -i -e 's/{CHANGE}/{newer}/' -e 's/{BEFORE}/{BOOT}/' {self.latest}; " + PASSED)
        self.start()
        self.assertEqual(self.result('result', 'check', 'change'), dict(result='not-yet', check='pass', change=newer))

    def test_the_change_is_the_one_the_check_left(self):
        """A cut left the record at an older change; the check closes the real one and renews the record."""
        self.changed('confirmed', change=OLDER)
        self.open_journal()
        self.check_does(f"rm {self.program.JOURNAL}; sed -i 's/{OLDER}/{CHANGE}/' {self.latest}; " + PASSED)
        self.start()
        self.assertEqual(self.result('result', 'change'), dict(result='pass', change=CHANGE))

    def test_a_record_that_breaks_during_the_check_gets_no_pass(self):
        self.check_does(f'echo x > {self.latest}; ' + PASSED)
        status, log = self.start()
        self.assertIn('last-change.json cannot be used: it is not JSON', log)
        self.assertEqual(self.result('result', 'change'), dict(result='not-yet', change=None))

    def test_only_root_runs_it(self):
        self.patch(ROOT=os.getuid() + 1)
        self.assertEqual(self.start(), (1, ['This program belongs to aresos-after-update.service']))
        self.assertEqual((self.calls(self.at), self.calls(self.desktop)), ([], []))


class WriteTest(Case):
    def test_a_folder_that_is_not_only_roots_is_never_written(self):
        self.changed('open')
        for prepare in (lambda: self.changes.chmod(0o777), self.linked):
            prepare()
            before = sorted(os.listdir(self.changes))
            status, log = self.start()
            self.assertEqual(status, 1)
            self.assertEqual(len(self.calls(self.at)), 1)  # it was due, and the tools were asked
            self.assertIn('health.json was not written: its folder is not', log[-1])
            self.assertEqual(sorted(os.listdir(self.changes)), before)
            self.check_does(PASSED)

    def linked(self):
        self.changes.chmod(0o755)
        self.changes.rename(self.root / 'elsewhere')
        self.changes.symlink_to(self.root / 'elsewhere')

    def test_a_foreign_folder_is_never_written(self):
        self.changed('open')
        self.patch(ROOT=os.getuid() + 1)
        with self.assertRaises(self.program.Unusable):
            self.program.write_health(dict(result='pass'))
        self.assertEqual(os.listdir(self.changes), ['outcome.json'])

    def test_links_in_the_folder_are_replaced_and_never_followed(self):
        self.changed('open')
        elsewhere = self.root / 'elsewhere'
        elsewhere.write_text('untouched')
        for name in ('health.json', '.health.json.new'):
            (self.changes / name).symlink_to(elsewhere)
        self.assertEqual(self.start()[0], 0)
        self.assertEqual(elsewhere.read_text(), 'untouched')
        self.assertFalse((self.changes / 'health.json').is_symlink())
        self.assertEqual(sorted(os.listdir(self.changes)), ['health.json', 'outcome.json'])

    def killed_at(self, name, call):
        """Write in a child that kills itself at the n-th call of os.<name>."""
        child = os.fork()
        if child == 0:
            seen = 0

            def kill(*args, **options):
                nonlocal seen
                seen += 1
                if seen == call:
                    os.kill(os.getpid(), signal.SIGKILL)
                return real(*args, **options)
            real = getattr(os, name)
            setattr(os, name, kill)
            try:
                self.program.write_health(dict(result='new'))
            finally:
                os._exit(0)
        return os.waitstatus_to_exitcode(os.waitpid(child, 0)[1])

    def test_a_kill_while_writing_keeps_the_old_file(self):
        old = self.good_health().read_bytes()
        for name in ('fchmod', 'fsync', 'rename'):
            with self.subTest(name=name):
                self.assertEqual(self.killed_at(name, 1), -signal.SIGKILL)
                self.assertEqual((self.changes / 'health.json').read_bytes(), old)
        self.assertEqual(self.killed_at('fsync', 2), -signal.SIGKILL)  # after the rename the new one is whole
        self.assertEqual(self.health(), dict(result='new'))
        self.program.write_health(dict(result='newer'))  # what the kills left behind is no obstacle
        self.assertEqual(self.health(), dict(result='newer'))
        self.assertEqual(os.listdir(self.changes), ['health.json'])

    def test_a_full_disk_keeps_the_old_file_and_is_said(self):
        self.changed('open')
        old = self.good_health().read_bytes()
        with mock.patch.object(self.program.os, 'fsync', side_effect=OSError(28, 'No space left on device')):
            status, log = self.start()
        self.assertEqual(status, 1)
        self.assertIn('No space left', log[-1])
        self.assertEqual((self.changes / 'health.json').read_bytes(), old)
        self.assertEqual(sorted(os.listdir(self.changes)), ['health.json', 'outcome.json'])


class ImageTest(unittest.TestCase):
    """The unit, its row in the image checks and what the next release's comparison needs."""

    def test_the_real_places(self):
        """Every other test replaces them."""
        program = load()
        self.assertEqual((program.ROOT, program.HOME, program.JOURNAL),
                         (0, '/var/lib/ares', '/var/lib/ares/records/outcome-pending.json'))
        self.assertEqual((program.CHANGES, program.HEALTH), ('/var/lib/aresos-change', 'health.json'))
        self.assertEqual((program.BOOTED, program.DEPLOYMENTS), ('/run/ostree-booted', '/sysroot/ostree/deploy/default/deploy'))
        self.assertEqual(program.BOOT_ID, '/proc/sys/kernel/random/boot_id')
        # The journal is the tools' own, and so is the record of the latest change beside it (step 2 writes it).
        self.assertEqual(f'{program.HOME}/{program.RECORDS}/{program.LATEST}', f'{owner_module.HOME}/records/last-change.json')
        self.assertEqual(program.HOME, str(owner_module.HOME))
        self.assertEqual(program.JOURNAL, f'{owner_module.HOME}/records/{owner_module.OUTCOME}.json')

    def block(self, name):
        return (ROOT / 'os/ci/image-checks.sh').read_text().split(f"<<'{name}'\n", 1)[1].split(f'\n{name}', 1)[0]

    def execute(self, name, argument):
        with mock.patch.object(sys, 'argv', ['check', str(argument)]):
            exec(compile(self.block(name), name, 'exec'), {})

    def check_content(self, text):
        with tempfile.TemporaryDirectory() as folder:
            path = pathlib.Path(folder) / UNIT
            path.write_text(text)
            self.execute('AFTER_UPDATE_UNIT', path)

    def test_the_shipped_unit_is_the_reviewed_one(self):
        self.check_content(UNIT_PATH.read_text())
        self.assertEqual(stat.S_IMODE(UNIT_PATH.stat().st_mode), 0o644)
        self.assertEqual(stat.S_IMODE(PROGRAM.stat().st_mode), 0o755)
        self.assertEqual(PROGRAM.read_text().splitlines()[0], '#!/usr/bin/python3 -I')
        self.assertIn('\nsystemctl enable ' + UNIT + '\n', (ROOT / 'os/build.sh').read_text())

    def test_a_unit_that_could_hold_something_up_is_refused(self):
        text = UNIT_PATH.read_text()
        for changed in (text.replace('DefaultDependencies=no\n', ''), text.replace('After=graphical.target ', 'After='),
                        text.replace('Conflicts=shutdown.target\n', ''), text.replace('Before=shutdown.target\n', ''),
                        text.replace('TimeoutStartSec=15min', 'TimeoutStartSec=infinity'),
                        text.replace('TimeoutStopSec=10s\n', ''), text.replace('WantedBy=', 'RequiredBy='),
                        text.replace('[Service]', '[Service]\nRestart=on-failure'),
                        text.replace('[Service]', '[Service]\nUser=ares'),
                        text.replace('[Unit]', '[Unit]\nConditionPathExists=/x'),
                        text.replace('ExecStart=', 'ExecStart=-'), text + '\n[Timer]\nOnBootSec=1\n'):
            self.assertNotEqual(changed, text)
            with self.subTest(unit=changed), self.assertRaises((AssertionError, configparser.Error)):
                self.check_content(changed)

    def test_nothing_else_may_name_it(self):
        with tempfile.TemporaryDirectory() as folder:
            root = pathlib.Path(folder)
            units, wants = root / 'usr/lib/systemd/system', root / 'etc/systemd/system/graphical.target.wants'
            units.mkdir(parents=True)
            wants.mkdir(parents=True)
            (units / UNIT).write_text(UNIT_PATH.read_text())
            (units / 'greetd.service').write_text('[Unit]\nAfter=network.target\n')
            (wants / UNIT).symlink_to('/usr/lib/systemd/system/' + UNIT)
            self.execute('AFTER_UPDATE_ALONE', root)
            for path, text in ((units / 'greetd.service', f'[Unit]\nAfter={UNIT}\n'),
                               (units / 'x.service.d/x.conf', f'[Unit]\nWants={UNIT}\n'),
                               (units / (UNIT + '.d') / 'x.conf', '[Service]\nTimeoutStartSec=1h\n')):
                before = path.read_text() if path.exists() else None
                path.parent.mkdir(exist_ok=True)
                path.write_text(text)
                with self.subTest(path=path), self.assertRaises(AssertionError):
                    self.execute('AFTER_UPDATE_ALONE', root)
                if before is None:
                    path.unlink()
                    path.parent.rmdir()
                else:
                    path.write_text(before)
            self.execute('AFTER_UPDATE_ALONE', root)
            (units / 'multi-user.target.wants').mkdir()
            (units / 'multi-user.target.wants' / UNIT).symlink_to('../' + UNIT)
            with self.assertRaises(AssertionError):
                self.execute('AFTER_UPDATE_ALONE', root)

    def test_the_updater_audit_knows_it_and_the_next_release_diff_has_its_reasons(self):
        """Its name matches the audit's pattern for updaters, so it needs its reviewed row there."""
        def unit_files(args, *, text):
            return '' if '--global' in args else UNIT + ' enabled\n'
        with tempfile.TemporaryDirectory() as folder:
            root = pathlib.Path(folder)
            path = root / rd.AFTER_UPDATE_UNIT
            path.parent.mkdir(parents=True)
            path.write_text(UNIT_PATH.read_text())
            with mock.patch.object(audit.subprocess, 'check_output', side_effect=unit_files):
                row, = audit.inventory(root)
            row['sources'] = [source.removeprefix(str(root)) for source in row['sources']]
        self.assertEqual(row, rd.AFTER_UPDATE_AUDIT)
        allowlist = json.loads((ROOT / 'os/policy/updater-allowlist.json').read_text())
        self.assertEqual(audit.offenders([row], {}), [row])
        self.assertEqual(audit.offenders([row], allowlist), [])
        self.assertEqual(rd.AFTER_UPDATE_LINK, ('etc/systemd/system/graphical.target.wants/' + UNIT,
                                                '/usr/lib/systemd/system/' + UNIT))
        for rel, reason in rd.AFTER_UPDATE_REASONS.items():
            self.assertTrue(reason.startswith('370: '), rel)
        self.assertEqual({rel for rel in rd.AFTER_UPDATE_REASONS if (ROOT / 'os/config' / rel).is_file()},
                         {rd.AFTER_UPDATE_UNIT, 'usr/libexec/aresos-after-update'})


def guest(unit=UNIT_PATH, port='/dev/null'):
    """The two marks of the CI guest: a file, and a character device."""
    return mock.patch.multiple(probe, GUEST_UNIT=pathlib.Path(unit), GUEST_PORT=pathlib.Path(port))


class ProbeTest(unittest.TestCase):
    """The VM pass's probe, with a stand-in for every command it runs."""
    DISKS = dict(blockdevices=[
        dict(path='/dev/zram0', type='disk', mountpoints=['[SWAP]']),
        dict(path='/dev/vda', type='disk', mountpoints=[None], children=[
            dict(path='/dev/vda1', type='part', mountpoints=['/boot/efi']),
            dict(path='/dev/vda3', type='part', mountpoints=['/var', '/sysroot', '/etc'])])])

    ENTRY = 'title AresOS\noptions root=UUID=x ostree=/ostree/boot.1/0 rw\n'

    def asked(self, entries=(ENTRY, ENTRY), **answers):
        """main() in the transient service; answers replace a command's (exit status, stdout, stderr)."""
        calls, output = [], io.StringIO()
        good = {'rpm-ostree': (0, '{}', ''), 'bootc': (0, '{}', ''), 'dumpkeys': (0, 'keycode 21 = +z', ''),
                'efibootmgr': (0, 'BootCurrent: 0001', ''), 'lsblk': (0, json.dumps(self.DISKS), ''),
                'sfdisk': (0, '{}', ''), 'findmnt': (0, '{}', ''), 'busctl': (0, '{}', ''), 'pgrep': (0, '4711', '')}
        good.update({name.replace('_', '-'): answer for name, answer in answers.items()})

        def run(argv, **options):
            calls.append((argv, options))
            answer = good[argv[0]]
            if isinstance(answer, Exception):
                raise answer
            return subprocess.CompletedProcess(argv, *answer)
        # The shipped program, with stand-ins for its two questions and a clock whose every look is 10 s later.
        source = PROGRAM.read_text() + (
            f'\nask_desktop = lambda: {answers.get("desktop", "healthy")!r}\n'
            f'ask_guardian = lambda: {answers.get("guardian", "active")!r}\n'
            'ticks = iter(range(0, 1000, 10))\n'
            'time = type("Clock", (), dict(monotonic=lambda: next(ticks), sleep=lambda seconds: None))\n')
        files = {probe.PROGRAM: source, '/sys/fs/selinux/enforce': '1', '/proc/self/attr/current': 'a:b:c:s0\0'}
        real = pathlib.Path.read_text
        with tempfile.TemporaryDirectory() as folder, guest(), mock.patch.object(probe.subprocess, 'run', run), \
                mock.patch.object(probe, 'SYSROOT', pathlib.Path(folder)), \
                mock.patch.object(probe, 'ENTRIES', pathlib.Path(folder) / 'entries'), \
                mock.patch.object(probe.pathlib.Path, 'read_text', lambda path: files.get(str(path)) or real(path)), \
                contextlib.redirect_stdout(output):
            (probe.SYSROOT / 'ostree/boot.1/0').mkdir(parents=True)
            probe.ENTRIES.mkdir()
            for number, text in enumerate(entries):
                (probe.ENTRIES / f'ostree-{number}.conf').write_text(text)
            path = probe.SYSROOT / 'result.json'
            with mock.patch.object(sys, 'argv', [probe.__file__, str(path)]):
                probe.main()
            self.result_text = path.read_text()
            found = json.loads(self.result_text)
            self.result_size = path.stat().st_size
        self.calls = calls
        self.assertEqual(output.getvalue(), '')
        self.assertEqual((found['enforcing'], found['context']), ('1', 'a:b:c:s0'))
        return {row['command']: row['refused'] for row in found['rows'] if row['refused'] is not None}

    def test_every_command_of_the_check_is_asked_with_the_programs_environment(self):
        self.assertEqual(self.asked(), {})
        self.assertEqual([argv[0] for argv, _ in self.calls], [
            'rpm-ostree', 'bootc', 'dumpkeys', 'efibootmgr', 'lsblk', 'findmnt', 'findmnt', 'findmnt', 'busctl', 'pgrep',
            'sfdisk'])
        self.assertEqual(self.calls[-1][0], ('sfdisk', '--json', '/dev/vda'))
        for _, options in self.calls:
            self.assertEqual((options['env'], options['cwd'], options['stdin']), (load().AS_ROOT['env'], '/', -3))
            self.assertEqual(options['timeout'], 25)
        owner = (ROOT / 'os/owner-tools/owner.py').read_text()
        for argv in (*[argv for argv, _ in self.calls[:4]], self.calls[9][0]):
            self.assertIn(', '.join(repr(word) for word in argv), owner)
        # These two are called with variables or over several lines: the tools' own code gives the words.
        host = mock.Mock()
        host.json.return_value = dict(filesystems=[dict(source='/dev/vda1', target='/boot', fstype='ext4')])
        owner_module.mount_record(host, '--mountpoint', '/boot')
        self.assertEqual(host.json.call_args.args, self.calls[6][0])
        names = ('VConsoleKeymap', 'VConsoleKeymapToggle', 'X11Layout', 'X11Model', 'X11Variant', 'X11Options')
        host.json.return_value = dict(data=[{name: dict(data='') for name in names}])
        owner_module.Tools.keyboard(types.SimpleNamespace(host=host))
        self.assertEqual(host.json.call_args.args, self.calls[8][0])

    def test_the_refused_command_is_named(self):
        for answers, name, reason in (
                (dict(rpm_ostree=(1, '', 'Permission denied')), 'rpm-ostree status --json', 'Permission denied'),
                (dict(bootc=(0, 'x', '')), 'bootc status --json', 'not JSON'),
                (dict(dumpkeys=(0, '', 'Couldn\'t get a file descriptor')), 'dumpkeys -C /dev/tty3 --keys-only', 'no output'),
                (dict(efibootmgr=(0, 'BootCurrent', 'Skipping')), 'efibootmgr -v', 'stderr'),
                (dict(sfdisk=(1, '', 'cannot open')), 'sfdisk --json /dev/vda', 'cannot open'),
                (dict(sfdisk=FileNotFoundError(2, 'gone')), 'sfdisk --json /dev/vda', 'gone'),
                (dict(lsblk=(0, '{"blockdevices": []}', '')), 'sfdisk --json', 'no single system disk'),
                (dict(lsblk=(0, json.dumps(self.DISKS).replace('"/dev/vda"', 'null'), '')),
                 'sfdisk --json', 'has no device path'),
                (dict(busctl=(0, 'a{sv} 1', '')), ' '.join(probe.COMMANDS[8]), 'not JSON'),
                (dict(pgrep=(1, '', '')), 'pgrep -u ares -x labwc', 'exit status 1'),
                (dict(entries=()), 'the boot entries', 'there are none'),
                (dict(entries=(self.ENTRY, 'options quiet')), 'the boot entries', 'ostree-1.conf: '),
                (dict(entries=(self.ENTRY.replace('boot.1', 'boot.0'),)), 'the boot entries', 'No such file'),
                (dict(desktop='no-answer'), 'aresos-desktop status as ares', 'no-answer'),
                (dict(guardian='not-active'), 'systemctl show aresos-guardian.service', 'not-active')):
            with self.subTest(name=name):
                refused = self.asked(**answers)
                self.assertEqual(list(refused), [name])
                self.assertIn(reason, refused[name])

    def test_the_transient_service_has_exactly_the_shipped_settings(self):
        self.assertEqual(probe.settings(UNIT_PATH), ['--property=' + line for line in UNIT_PATH.read_text().splitlines()
                                                     if '=' in line and not line.startswith('#') and line.split('=')[0] not in
                                                     ('Description', 'Documentation', 'ExecStart', 'WantedBy')])
        self.assertIn('--property=DefaultDependencies=no', probe.settings(UNIT_PATH))

    def check(self, rows, enforcing='1', said='nothing due: no change was ever recorded\n', status='0', target='4',
              failure=None, file_text=None, journal=''):
        temporary = tempfile.TemporaryDirectory
        service = None
        labeled = []
        self.stopped = []

        def run(args, *, stdin, capture_output, text, timeout):
            nonlocal service
            self.assertIs(stdin, subprocess.DEVNULL)
            output = ''
            if args[:3] == ('systemctl', 'show', 'graphical.target'):
                output = f'ActiveEnterTimestampMonotonic={target}\n'
            elif args[:3] == ('systemctl', 'show', UNIT):
                output = (f'Result=success\nExecMainStatus={status}\nExecMainStartTimestampMonotonic=4\n'
                          'ExecMainExitTimestampMonotonic=5\n')
            elif args[:3] == ('systemctl', 'show', service):
                output = 'Result=exit-code\nExecMainCode=1\nExecMainStatus=17\n'
            elif args[:2] == ('systemctl', 'stop'):
                self.stopped.append(args[2])
            elif args[0] == 'journalctl':
                if '-u' in args:
                    unit = args[args.index('-u') + 1]
                    self.assertIn(unit, (UNIT, service))
                    output = said if unit == UNIT else journal
                else:
                    self.assertEqual(args, ('journalctl', '--sync'))
            elif args[:2] == ('restorecon', '-R'):
                folder = pathlib.Path(args[2])
                file = folder / 'result.json'
                self.assertEqual((stat.S_IMODE(folder.stat().st_mode), stat.S_IMODE(file.stat().st_mode)), (0o700, 0o600))
                labeled.append(file)
            elif args[0] == 'systemd-run':
                file = pathlib.Path(args[-1])
                service = file.parent.name + '.service'
                self.assertEqual(labeled, [file])
                self.assertEqual(args, ('systemd-run', '--quiet', '--wait', f'--unit={service}',
                                       '--property=StandardInput=null', *probe.settings(UNIT_PATH),
                                       '/usr/bin/python3', '-I', '-B', probe.__file__, str(file)))
                self.assertEqual(timeout, 420)
                file.write_text(json.dumps(dict(enforcing=enforcing, context='c', rows=rows))
                                if file_text is None else file_text)
                if isinstance(failure, Exception):
                    raise failure
                if failure is not None:
                    return subprocess.CompletedProcess(args, failure, 'last stdout', 'last stderr')
            else:
                self.fail(f'unexpected command {args}')
            return subprocess.CompletedProcess(args, 0, output, '')

        with temporary() as test_run, guest(), mock.patch.object(probe.subprocess, 'run', run), \
                mock.patch.object(probe.tempfile, 'TemporaryDirectory',
                                  side_effect=lambda **opts: temporary(dir=test_run, prefix=opts['prefix'])) as work, \
                mock.patch.object(probe.settings, '__defaults__', (str(UNIT_PATH),)), \
                mock.patch.object(probe, 'due_run', return_value=dict(health=dict(result='pass'))) as due:
            try:
                result = probe.check()
            except Exception:
                due.assert_not_called()
                raise
            finally:
                self.assertEqual(list(pathlib.Path(test_run).iterdir()), [])
                if service:
                    self.assertEqual(work.call_args.kwargs['dir'], '/run')
        due.assert_called_once_with()
        return result

    def test_the_action_fails_naming_the_command_and_never_passes_without_proof(self):
        good = [dict(command='bootc status --json', refused=None)]
        self.assertTrue(self.check(good)['stdout'].startswith('AFTER_UPDATE_PROBE_PASSED 1 '))
        with self.assertRaisesRegex(AssertionError, 'was refused: dumpkeys -C: exit status 1'):
            self.check([*good, dict(command='dumpkeys -C', refused='exit status 1')])
        # The last two: started before graphical.target was reached, or it never was.
        for changes in (dict(enforcing='0'), dict(said=''), dict(status='1'), dict(target='5'), dict(target='0')):
            with self.subTest(changes=changes), self.assertRaises(AssertionError):
                self.check(good, **changes)

    def test_questions_continue_after_a_timeout_an_unreadable_reply_and_a_malformed_disk_tree(self):
        refused = self.asked(rpm_ostree=subprocess.TimeoutExpired('rpm-ostree', 25),
                             bootc=UnicodeDecodeError('utf-8', b'\xff', 0, 1, 'invalid byte'),
                             lsblk=(0, '{"blockdevices": [null]}', ''), entries=(),
                             desktop='no-answer', guardian='not-active')
        self.assertEqual(list(refused), ['rpm-ostree status --json', 'bootc status --json', 'sfdisk --json',
                                         'the boot entries', 'aresos-desktop status as ares',
                                         'systemctl show aresos-guardian.service'])
        with self.assertRaises(AssertionError) as error:
            self.check([dict(command=name, refused=reason) for name, reason in refused.items()])
        for name, reason in refused.items():
            self.assertIn(f'{name}: {reason}', str(error.exception))

    def test_a_failed_boot_entry_listing_does_not_hide_the_desktop_and_guardian(self):
        with mock.patch.object(pathlib.Path, 'glob', side_effect=OSError('cannot list entries')):
            refused = self.asked(desktop='no-answer', guardian='not-active')
        self.assertIn('cannot list entries', refused['the boot entries'])
        self.assertEqual(list(refused), ['the boot entries', 'aresos-desktop status as ares',
                                         'systemctl show aresos-guardian.service'])

    def test_the_result_can_exceed_a_journal_message(self):
        # JSON escapes these bytes, so all refusals together exceed journald's default line limit.
        answer = (1, '', '\0' * 1000)
        self.asked(**{command[0].replace('-', '_'): answer for command in probe.COMMANDS})
        self.assertGreater(self.result_size, 48 * 1024)
        with self.assertRaisesRegex(AssertionError, 'sfdisk --json: lsblk shows no single system disk'):
            self.check([], file_text=self.result_text)

    def test_service_failure_includes_the_status_output_tail_and_unit_journal(self):
        with self.assertRaises(AssertionError) as error:
            self.check([], failure=1, file_text='old output' + 'x' * 10000 + 'end of partial result',
                       journal='y' * MAX_FRAME + '\nunit journal line')
        message = str(error.exception)
        for text in ('exit status 1', "'ExecMainStatus': '17'", 'last stdout', 'last stderr',
                     'end of partial result', 'unit journal line'):
            self.assertIn(text, message)
        self.assertNotIn('old output', message)
        checks.frame(dict(stderr=message))

    def test_service_timeout_stops_the_unit_and_reports_its_journal(self):
        with self.assertRaisesRegex(AssertionError, 'timed out.*unit was stopped'):
            self.check([], failure=subprocess.TimeoutExpired('systemd-run', 420), journal='unit was stopped')
        self.assertEqual(len(self.stopped), 1)
        self.assertRegex(self.stopped[0], r'^aresos-ci-after-update-probe-.*\.service$')

    def test_a_missing_result_after_success_reports_the_unit_journal(self):
        with self.assertRaisesRegex(AssertionError, 'Expecting value.*no result was written'):
            self.check([], file_text='', journal='no result was written')

    def test_the_due_run_uses_the_programs_real_places_and_expects_its_environment(self):
        program = load()
        self.assertEqual((str(probe.TOOLS), str(probe.CHANGES), str(probe.BOOT_ID), probe.OWNER),
                         (program.HOME, program.CHANGES, program.BOOT_ID, (0, 0)))
        self.assertEqual((str(probe.SYSROOT) + '/ostree/deploy/default/deploy', str(probe.ENTRIES)),
                         (program.DEPLOYMENTS, '/boot/loader/entries'))
        self.assertEqual(probe.SAID, ['PASS check after-start', '0 {HOME} {PATH}'.format(**program.AS_ROOT['env'])])

    def test_it_asks_and_changes_nothing_outside_the_guest(self):
        for marks in (dict(unit='/nowhere'), dict(port='/nowhere'), dict(port=UNIT_PATH), dict(unit='/'), dict(unit='/dev/null')):
            for action in (probe.check, probe.due_run, probe.main):
                with self.subTest(marks=marks, action=action.__name__), guest(**marks), \
                        mock.patch.object(probe, 'command') as command, mock.patch.object(probe, 'shipped') as shipped, \
                        self.assertRaisesRegex(RuntimeError, 'not the disposable CI guest'):
                    action()
                command.assert_not_called()
                shipped.assert_not_called()
        # The marks are the ones that the CI makes.
        overlay = (ROOT / 'os/ci/overlay/Containerfile').read_text()
        self.assertIn(f'install -Dm0644 /tmp/aresos-ci/aresos-ci.service {probe.GUEST_UNIT} ', overlay)
        self.assertIn(f"pathlib.Path('{probe.GUEST_PORT}')", (ROOT / 'os/ci/overlay/checks.py').read_text())
        self.assertIn(f'virtserialport,chardev=checks,name={probe.GUEST_PORT.name}\'', (ROOT / 'os/ci/vm.py').read_text())

    def test_the_family_of_a_process(self):
        line = '  some name-%s [001] d..2. 12.5: sched_process_fork: comm=a b pid=%s child_comm=pid=9 x child_pid=%s\n'
        trace = '# tracer: nop\n# entries-in-buffer/entries-written: 7/7   #P:2\n' + ''.join(
            line % (parent, parent, child) for parent, child in (
                ('72', '73'), ('1', '7'), ('7', '71'), ('1', '70'), ('70', '700'), ('71', '72'), ('1', '8')))
        self.assertEqual(probe.family('7', trace), {'7', '71', '72', '73'})  # the order of two processors' lines is not certain
        for main in ('9', '', '0'):
            with self.subTest(main=main), self.assertRaisesRegex(AssertionError, 'lacks the start'):
                probe.family(main, trace)
        for header in ('7/8', '8/8', 'unreadable'):
            with self.subTest(header=header), self.assertRaisesRegex(AssertionError, 'incomplete log of forks'):
                probe.family('7', trace.replace('7/7', header))

    def test_the_wiring(self):
        with mock.patch.object(probe, 'check', return_value=dict(fixture=True)):
            self.assertEqual(checks.check('after-update-probe', {}), dict(fixture=True))
        self.assertIn('COPY os/ci/overlay/after_update_probe.py /usr/libexec/aresos-ci/\n',
                      (ROOT / 'os/ci/overlay/Containerfile').read_text())
        vm = (ROOT / 'os/ci/vm.py').read_text()
        self.assertLess(vm.index("request('after-update-probe')"), vm.index("keys(['meta_l'])"))


class DueRunTest(Case):
    """The VM pass's due run: the probe's own stand-in tools and records, the shipped program, and stand-ins for systemd,
    mount, the journal and bootc."""
    CONTEXT = 'system_u:system_r:unconfined_service_t:s0'

    def setUp(self):
        super().setUp()
        shutil.rmtree(self.home)
        self.origin.write_text('[origin]\ncontainer-image-reference=ostree-unverified-registry:localhost/aresos:vm\n')
        self.before = self.origin.read_bytes()
        self.reply = dict(ok=True, state='SETUP', reason='setup')
        self.asked = None  # what the desktop answers the probe, when it is not what it answered the unit
        self.denied, self.after_the_run, self.commands = [], lambda: None, []
        self.mounts, self.trace = self.root / 'mountinfo', self.root / 'tracing/aresos-ci'
        self.trace.parent.mkdir()
        # One more on a file beside it, with a name that begins in the same way.
        self.mounts.write_text('51 50 0:37 /root /sysroot ro,relatime shared:3 - btrfs /dev/vda3 rw\n'
                               f'98 51 0:37 /x {self.origin}.old rw shared:4 - btrfs /dev/vda3 rw\n')
        self.patch(AS_ROOT=dict(env=dict(self.program.AS_ROOT['env'], PATH=f'{self.root}/bin:/usr/bin')))
        # What `id` says there: the stand-in runs as root in the unit's domain.
        (self.root / 'bin').mkdir()
        self.stand_in(self.root / 'bin/id', [f'test "$1" = -u && echo 0 || echo {self.CONTEXT}'])
        for name, value in dict(TOOLS=self.home, CHANGES=self.changes, SYSROOT=self.root / 'sysroot',
                                BOOT_ID=self.root / 'boot_id', MOUNTS=self.mounts, TRACE=self.trace, PROGRAM=str(PROGRAM),
                                GUEST_UNIT=UNIT_PATH, GUEST_PORT=pathlib.Path('/dev/null'), OWNER=(os.getuid(), os.getgid()), command=self.command,
                                SAID=['PASS check after-start', f'0 /root {self.root}/bin:/usr/bin']).items():
            patcher = mock.patch.object(probe, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def command(self, *args, timeout=30):
        self.commands.append(args)
        if args[0] == 'bootc':
            name, serial = self.deployment.name.split('.')
            return json.dumps(dict(status=dict(booted=dict(
                image=dict(imageDigest=R30), ostree=dict(checksum=name, deploySerial=int(serial), stateroot='default')))))
        if args[0] == 'cp':
            return subprocess.run(args, check=True, capture_output=True, text=True).stdout
        if args[0] == 'mount':
            self.assertEqual(args, ('mount', '--bind', str(self.home / 'origin'), str(self.origin)))
            self.origin.rename(self.root / 'under the mount')
            shutil.copy2(self.home / 'origin', self.origin)
            with self.mounts.open('a') as stream:
                stream.write(f'99 51 0:37 /origin {self.origin} rw,relatime shared:5 - btrfs /dev/vda3 rw\n')
            return ''
        if args[0] == 'umount':
            (self.root / 'under the mount').replace(self.origin)
            self.mounts.write_text(''.join(self.mounts.read_text().splitlines(True)[:-1]))
            return ''
        if args == ('mkdir', str(self.trace)):  # the kernel fills such a folder by itself
            (self.trace / 'events/sched/sched_process_fork').mkdir(parents=True)
            (self.trace / 'events/sched/sched_process_fork/enable').write_text('0\n')
            (self.trace / 'trace').write_text('# tracer: nop\n')
            return ''
        if args == ('rmdir', str(self.trace)):
            shutil.rmtree(self.trace)
            return ''
        if args[0] == 'journalctl':
            return ('a line\n-- cursor: s=1;i=2\n' if '--show-cursor' in args else
                    '\n'.join([*self.log.splitlines(), *([] if '--unit=' + UNIT in args else self.denied)])
                    if '--after-cursor=s=1;i=2' in args else '')
        if args[:2] == ('systemctl', 'start'):
            self.answers(self.reply)
            self.ended = self.start()[0]
            if (self.trace / 'events/sched/sched_process_fork/enable').read_text().strip() == '1':
                header = '# tracer: nop\n# entries-in-buffer/entries-written: 5/5   #P:2\n'
                (self.trace / 'trace').write_text(header + ''.join(
                    f'  x-{parent} [000] d..2. 9.5: sched_process_fork: comm=x pid={parent} child_comm=x child_pid={child}\n'
                    for parent, child in ((1, 700), (1, 800), (700, 701), (800, 801), (701, 702))))
            self.after_the_run()
            return ''
        if args[:2] == ('systemctl', 'show'):
            self.assertEqual((self.trace / 'events/sched/sched_process_fork/enable').read_text(), '0')
            return f'Result={"exit-code" if self.ended else "success"}\nExecMainStatus={self.ended}\nExecMainPID=700\n'
        if args[0] == 'runuser':
            return json.dumps(self.reply if self.asked is None else self.asked)
        self.assertEqual(args, ('systemctl', 'stop', UNIT))
        return ''

    def gone(self):
        self.assertEqual((self.home.exists(), self.changes.exists(), self.trace.exists()), (False, False, False))
        self.assertEqual(self.origin.read_bytes(), self.before)
        self.assertEqual(len(self.mounts.read_text().splitlines()), 2)

    def test_the_shipped_program_writes_a_pass_for_the_stand_ins_and_nothing_is_left(self):
        found = probe.due_run()
        self.gone()
        self.assertEqual({key: found['health'][key] for key in ('change', 'digest', 'boot', 'result', 'check', 'desktop')},
                         dict(change=probe.CHANGE, digest=R30, boot=BOOT, result='pass', check='pass', desktop='healthy'))
        self.assertEqual(found['health']['lines'][-1], self.CONTEXT)
        self.assertIn(f'check due: change {probe.CHANGE} was never checked after a start', found['said'])
        self.assertIn(('systemctl', 'start', UNIT), self.commands)
        # The program is over before its records go, and the mount goes before the file it shows.
        self.assertEqual([args[:2] for args in self.commands[-3:]], [
            ('systemctl', 'stop'), ('rmdir', str(self.trace)), ('umount', str(self.origin))])

    def test_anything_else_than_the_whole_result_fails_and_nothing_is_left(self):
        def edited(**fields):
            return lambda: self.publish('health.json', dict(self.health(), **fields))

        def wrong(**reply):
            return lambda: setattr(self, 'asked', dict(dict(ok=True, state='SETUP', reason='setup'), **reply))

        before, after = {
            'a crashed setup': lambda: self.reply.update(reason='setup_crashed'),
            'a desktop in recovery': lambda: self.reply.update(state='RECOVERY'),
            'a desktop that refused the probe': wrong(ok=False),
            'a desktop that tells the probe of a crashed setup': wrong(reason='setup_crashed'),
            'a desktop that tells the probe of another state': wrong(state='RECOVERY'),
            'no guardian': lambda: self.patch(ask_guardian=lambda: 'not-active'),
            'another running system than bootc\'s': lambda: self.booted.write_bytes(booted(0, 0)),
            'the program refused something': lambda: self.denied.append(self.avc(700, 'system_u:system_r:init_t:s0')),
            'what it started refused something': lambda: self.denied.append(self.avc(701)),
            'what that started refused something': lambda: self.denied.append(self.avc(702)),
        }, {
            'another word for the desktop than the true one': edited(desktop='recovery'),
            'no log of the processes': lambda: (self.trace / 'trace').write_text('# tracer: nop\n'),
            'another digest': edited(digest=R29),
            'another change': edited(change=CHANGE),
            'another boot': edited(boot=BEFORE),
            'another user': edited(lines=['PASS check after-start', '1001 /root /usr/bin', self.CONTEXT]),
            'a closed file': lambda: (self.changes / 'health.json').chmod(0o600),
            'a closed folder': lambda: self.changes.chmod(0o700),
            'a file left over': lambda: (self.changes / '.health.json.new').touch(),
            'a failed unit': lambda: setattr(self, 'ended', 1),
        }
        for name, change in {**before, **after}.items():
            with self.subTest(name=name):
                self.setUp()
                if name in before:
                    change()
                else:
                    self.after_the_run = change
                with self.assertRaises(AssertionError):
                    probe.due_run()
                self.gone()
        self.setUp()
        self.after_the_run = lambda: (self.changes / 'health.json').unlink()
        with self.assertRaises(FileNotFoundError):
            probe.due_run()
        self.gone()

    def avc(self, pid, context=CONTEXT):
        return (f'AVC avc:  denied  {{ write }} for  pid={pid} comm="aresos" name="ares" scontext={context} '
                'tclass=file permissive=0')

    def test_what_other_programs_are_refused_does_not_count(self):
        """Also not in the same SELinux domain, at the same time, with the same names."""
        for pid in (1, 7, 70, 800, 801, 7000, 1700):
            self.denied.append(self.avc(pid))
        self.denied.append('AVC avc:  granted  { write } for  pid=700 comm="x"')
        probe.due_run()
        self.gone()

    def test_only_enforced_denials_count(self):
        self.denied.extend(self.avc(701).replace(' permissive=0', suffix) for suffix in (' permissive=1', ''))
        probe.due_run()
        self.gone()

    def test_an_overwritten_fork_log_fails_even_with_the_main_process_present(self):
        def lose_a_fork():
            path = self.trace / 'trace'
            path.write_text(path.read_text().replace('5/5', '5/6'))

        self.after_the_run = lose_a_fork
        with self.assertRaisesRegex(AssertionError, 'incomplete log of forks'):
            probe.due_run()
        self.gone()

    def test_every_healthy_desktop_is_one(self):
        """The program's own rule judges the answer, not the one state that the pass usually finds."""
        for reply in (dict(reason='setup_cancelled'), dict(reason='setup_closed'), dict(state='IN_WORLD', reason=None),
                      dict(state='AUTH_REQUIRED', reason=None), dict(state='RECOVERY', reason='quit'),
                      dict(state='OFF', reason='off', latched=True, helper=True, home_healthy=True),
                      dict(state='OFF', reason='quit', helper=True, home_healthy=True),
                      dict(state='OFF', reason='waits', helper=True, home_healthy=True)):
            with self.subTest(reply=reply):
                self.setUp()
                self.reply.update(reply)
                found = probe.due_run()
                self.assertEqual((found['desktop'], found['health']['desktop']), ('healthy', 'healthy'))
                self.assertEqual(found['reply'], [True, self.reply['state'], self.reply['reason']])

    def test_records_that_are_already_there_are_never_touched(self):
        for folder in (self.home, self.changes):
            folder.mkdir()
            with self.assertRaisesRegex(AssertionError, 'of its own'):
                probe.due_run()
            self.assertEqual(os.listdir(folder), [])
            folder.rmdir()
        with self.mounts.open('a') as stream:
            stream.write(f'99 51 0:37 /x {self.origin} rw shared:5 - btrfs /dev/vda3 rw\n')
        with self.assertRaisesRegex(AssertionError, 'of its own'):
            probe.due_run()
        self.assertEqual({args[0] for args in self.commands}, {'bootc'})

    def test_what_stays_behind_fails_the_pass(self):
        def same_bytes():  # the mount is gone from the list, and another file with the same content is there
            self.origin.write_bytes(self.before)
            self.mounts.write_text(''.join(line for line in self.mounts.read_text().splitlines(True)
                                           if line.split()[4] != str(self.origin)))

        def still_listed():  # its own file again, and a mount on it
            underlying = self.root / 'under the mount'
            if underlying.exists():
                underlying.replace(self.origin)

        def other_bytes():  # its own file without a mount, but written to
            still_listed()
            same_bytes()
            self.origin.write_bytes(self.before + b'x')

        def nothing():
            pass
        for unmount in (nothing, same_bytes, still_listed, other_bytes):
            self.setUp()
            real = self.command

            def command(*args, timeout=30):
                if args[0] == 'umount':
                    self.commands.append(args)
                    unmount()
                    return ''
                return real(*args, timeout=timeout)
            with self.subTest(unmount=unmount.__name__), mock.patch.object(probe, 'command', command), \
                    self.assertRaisesRegex(AssertionError, 'not gone'):
                probe.due_run()
            self.assertEqual(self.origin.read_bytes() == self.before, unmount in (same_bytes, still_listed))
            self.assertEqual(self.commands.count(('umount', str(self.origin))), 2)
            self.assertTrue((self.home / 'origin').is_file())
            self.assertFalse(self.changes.exists())

    def test_a_timed_out_unmount_is_retried_before_removing_its_source(self):
        attempts = 0

        def command(*args, timeout=30):
            nonlocal attempts
            if args[0] == 'umount':
                self.assertTrue((self.home / 'origin').is_file())
                attempts += 1
                if attempts == 1:
                    raise subprocess.TimeoutExpired(args, timeout)
            return self.command(*args, timeout=timeout)

        with mock.patch.object(probe, 'command', command):
            probe.due_run()
        self.assertEqual(attempts, 2)
        self.gone()

    def test_a_mount_that_times_out_after_binding_is_still_undone(self):
        def command(*args, timeout=30):
            output = self.command(*args, timeout=timeout)
            if args[0] == 'mount':
                raise subprocess.TimeoutExpired(args, timeout)
            return output

        with mock.patch.object(probe, 'command', command), self.assertRaises(subprocess.TimeoutExpired):
            probe.due_run()
        self.assertIn(('umount', str(self.origin)), self.commands)
        self.gone()


if __name__ == '__main__':
    unittest.main()
