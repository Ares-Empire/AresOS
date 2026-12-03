"""Package 368b: the check of the locked RPM files, and the hosted job that fills our private store of them.

The check runs with the real rpm, rpmkeys and gpg, on small RPMs that are made and signed here. Nothing here uses the
network: dnf5, curl, sudo, podman, skopeo and gh are stand-ins on PATH that act on a small state file.
"""
import contextlib
import gzip
import hashlib
import io
import json
import os
import pathlib
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

import yaml

from test_owner_staged_release import condition

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'os/ci'))
import package_store
from package_store import locked_rpms

WORKFLOW = yaml.load((ROOT / '.github/workflows/os-image.yml').read_text(), Loader=yaml.BaseLoader)
STORE = 'ghcr.io/ares-empire/aresos'
PACKAGE_API = ['gh', 'api', 'orgs/Ares-Empire/packages/container/aresos']
DESKFLOW = 'deskflow-0:1.27.0-1.fc44.x86_64'


def digest(data):
    return hashlib.sha256(data).hexdigest()


# A made-up RPM: the lead, a signature header, the header and a payload, as rpm's own file format describes them.
INT32, STRING, BINARY, STRING_ARRAY, I18N_STRING = 4, 6, 7, 8, 9


def rpm_header(region, rows):
    entries, data = [], b''
    for tag, kind, value in rows:
        if kind == INT32:
            data += bytes(-len(data) % 4)
            value, count = struct.pack('>I', value), 1
        elif kind == BINARY:
            count = len(value)
        else:
            value, count = value.encode() + b'\0', 1
        entries.append(struct.pack('>IIII', tag, kind, len(data), count))
        data += value
    # The region entry covers every entry, itself included: that is the part a signature signs.
    index = struct.pack('>IIII', region, BINARY, len(data), 16) + b''.join(entries)
    data += struct.pack('>IIiI', region, BINARY, -len(index), 16)
    return b'\x8e\xad\xe8\x01' + bytes(4) + struct.pack('>II', len(entries) + 1, len(data)) + index + data


def made_up_rpm(nevra, sign=None):
    """An installable-looking RPM with this NEVRA ('name-[epoch:]version-release.arch')."""
    name, epoch, version, release, arch = locked_rpms.NEVRA.fullmatch(nevra).groups()
    payload = gzip.compress(nevra.encode(), mtime=0)
    rows = [(1000, STRING, name), (1001, STRING, version), (1002, STRING, release)]
    if epoch is not None:
        rows.append((1003, INT32, int(epoch)))
    rows += [(1004, I18N_STRING, 'made up'), (1005, I18N_STRING, 'made up'), (1009, INT32, 0), (1014, STRING, 'none'),
             (1021, STRING, 'linux'), (1022, STRING, arch), (1124, STRING, 'cpio'), (1125, STRING, 'gzip'),
             (1126, STRING, '9'), (5092, STRING_ARRAY, digest(payload)), (5093, INT32, 8)]
    header = rpm_header(63, rows)
    signature = rpm_header(62, ([(268, BINARY, sign(header))] if sign else []) + [(273, STRING, digest(header))])
    lead = struct.pack('>IBBHH66sHH16x', 0xedabeedb, 3, 0, 0, 1, f'{name}-{version}-{release}'.encode(), 1, 5)
    return lead + signature + bytes(-len(signature) % 8) + header + payload


class Signer:
    """A throwaway OpenPGP key."""

    def __init__(self, folder, name):
        home = folder / name
        home.mkdir(mode=0o700)
        self.gpg = ['gpg', '--no-options', '--homedir', str(home), '--batch', '--quiet', '--pinentry-mode', 'loopback',
                    '--passphrase', '']
        subprocess.run([*self.gpg, '--quick-gen-key', f'{name} <{name}@example.invalid>', 'rsa2048', 'sign', 'never'],
                       check=True, capture_output=True)
        self.public = folder / f'{name}.pub'
        self.public.write_bytes(self.run('--armor', '--export'))
        self.fingerprint = re.search(r'^fpr:+([0-9A-F]{40}):', self.run('--with-colons', '--list-keys').decode(), re.M)[1].lower()

    def run(self, *arguments, data=None):
        return subprocess.run([*self.gpg, *arguments], input=data, check=True, capture_output=True).stdout

    def __call__(self, data):
        return self.run('--digest-algo', 'SHA256', '--detach-sign', data=data)

    def stop(self):
        subprocess.run(['gpgconf', '--homedir', self.gpg[3], '--kill', 'all'], capture_output=True)


class LockedRpmsTest(unittest.TestCase):
    """os/locked_rpms.py with the real RPM tools. `fedora` stands in for Fedora's key, `other` is any other valid key."""

    NEVRAS = ('plain-1.0-1.fc44.x86_64', 'with-epoch-1:25.0.5.0.8-3.1.fc44.x86_64', 'plain-1.0-1.fc44.i686',
              'fonts-all-1:2.1.5-15.fc44.noarch', 'wlroots0.19-0.19.3-1.fc44.x86_64')

    @classmethod
    def setUpClass(cls):
        folder = tempfile.TemporaryDirectory(prefix='aresos-368b-')
        cls.addClassCleanup(folder.cleanup)
        cls.fedora, cls.other = (Signer(pathlib.Path(folder.name), name) for name in ('fedora', 'other'))
        cls.addClassCleanup(cls.other.stop)
        cls.addClassCleanup(cls.fedora.stop)
        cls.files = {nevra: made_up_rpm(nevra, cls.fedora) for nevra in cls.NEVRAS}

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.tmp = pathlib.Path(folder.name)
        self.folder = self.tmp / 'rpms'
        self.folder.mkdir()
        self.lock = self.tmp / 'packages.lock.json'
        for nevra, data in self.files.items():
            self.put(nevra, data)
        self.write_lock(self.files)

    def put(self, nevra, data):
        (self.folder / locked_rpms.file_name(nevra)).write_bytes(data)

    def write_lock(self, files):
        self.lock.write_text(json.dumps(dict(packages=[dict(nevra=n, sha256=digest(data)) for n, data in files.items()])))

    def check(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.multiple(locked_rpms, KEY=self.fedora.public, KEY_SHA256=digest(self.fedora.public.read_bytes()),
                                 KEY_FINGERPRINT=self.fedora.fingerprint), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = locked_rpms.main(['locked_rpms.py', str(self.lock), str(self.folder), *args])
        return code, out.getvalue(), err.getvalue()

    def refused(self, *words):
        code, out, err = self.check()
        self.assertEqual(code, 1, out + err)
        self.assertTrue(err.startswith('LOCKED_RPMS_REFUSED '), err)
        self.assertNotIn('LOCKED_RPMS_CHECKED', out)
        for word in words:
            self.assertIn(word, err)

    def replace(self, nevra, data):
        """Another file under this row's name, with the lock's SHA-256 moved to it: only the RPM checks can refuse it."""
        files = dict(self.files, **{nevra: data})
        self.put(nevra, data)
        self.write_lock(files)

    def test_the_locked_files_pass_and_each_is_named_with_its_epoch(self):
        code, out, err = self.check()
        self.assertEqual(code, 0, err)
        lines = out.splitlines()
        self.assertEqual(lines[0], f'LOCKED_RPM plain-0:1.0-1.fc44.x86_64 {digest(self.files[self.NEVRAS[0]])}')
        self.assertEqual(lines[-1], f'LOCKED_RPMS_CHECKED 5 files, all signed by {self.fedora.fingerprint}')
        self.assertEqual(len(lines), 6)

    def test_epoch_zero_is_the_same_written_or_left_out(self):
        # In the lock and in the file: some packages carry an explicit epoch 0.
        for locked, inside in (('plain-0:1.0-1.fc44.x86_64', 'plain-1.0-1.fc44.x86_64'),
                               ('plain-1.0-1.fc44.x86_64', 'plain-0:1.0-1.fc44.x86_64')):
            with self.subTest(locked=locked, inside=inside):
                data = made_up_rpm(inside, self.fedora)
                self.put(locked, data)
                self.write_lock({locked: data, **{n: d for n, d in self.files.items() if n != self.NEVRAS[0]}})
                code, _, err = self.check()
                self.assertEqual(code, 0, err)

    def test_a_changed_byte_is_refused_before_any_rpm_tool_opens_a_file(self):
        # The last row: every file's SHA-256 comes before the first file's RPM checks.
        last = self.NEVRAS[-1]
        data = bytearray(self.files[last])
        data[-1] ^= 1
        self.put(last, bytes(data))
        with mock.patch.object(locked_rpms, 'rpm_tool') as tool:
            self.refused(locked_rpms.file_name(last), digest(bytes(data)), digest(self.files[last]))
        tool.assert_not_called()

    def test_another_package_epoch_or_architecture_is_refused(self):
        locked = 'with-epoch-1:25.0.5.0.8-3.1.fc44.x86_64'
        for inside in ('with-epoch-1:25.0.5.1.2-1.1.fc44.x86_64', 'with-epoch-1:25.0.5.0.8-3.2.fc44.x86_64',
                       'other-name-1:25.0.5.0.8-3.1.fc44.x86_64', 'with-epoch-25.0.5.0.8-3.1.fc44.x86_64',
                       'with-epoch-2:25.0.5.0.8-3.1.fc44.x86_64', 'with-epoch-1:25.0.5.0.8-3.1.fc44.i686',
                       'with-epoch-1:25.0.5.0.8-3.1.fc44.noarch'):
            with self.subTest(inside=inside):
                self.replace(locked, made_up_rpm(inside, self.fedora))
                self.refused(locked_rpms.full_nevra(inside), f'the lock says {locked}')

    def test_an_unsigned_file_and_a_valid_signature_by_another_key_are_refused(self):
        nevra = self.NEVRAS[0]
        for sign in (None, self.other):
            with self.subTest(signer=sign and sign.fingerprint):
                self.replace(nevra, made_up_rpm(nevra, sign))
                # rpmkeys itself refuses both, not only the second look at what it printed.
                self.refused('plain-0:1.0-1.fc44.x86_64 has no valid signature', self.fedora.fingerprint, 'rpmkeys exit 1')

    def test_a_signature_over_another_header_is_refused(self):
        nevra = self.NEVRAS[0]
        self.replace(nevra, made_up_rpm(nevra, lambda header: self.fedora(header + b'x')))
        self.refused('has no valid signature')

    def test_a_signed_header_with_another_payload_is_refused(self):
        # The signature covers the header and its line says OK. The header's digest of the payload is what doesn't match,
        # and only the exit code of rpmkeys says so.
        nevra = self.NEVRAS[0]
        data = bytearray(self.files[nevra])
        data[-1] ^= 1
        self.replace(nevra, bytes(data))
        self.refused('has no valid signature', 'rpmkeys exit 1', 'ignature', ': OK')

    def test_an_unsigned_file_is_refused_even_if_rpmkeys_calls_it_fine(self):
        # rpmkeys exits 0 for a file without a signature unless it honours the level this check asks for.
        real = locked_rpms.rpm_tool
        nevra = self.NEVRAS[0]
        self.replace(nevra, made_up_rpm(nevra))

        def lenient(*command):
            return real(*(word for word in command if word not in ('--define', '_pkgverify_level all')))
        with mock.patch.object(locked_rpms, 'rpm_tool', lenient):
            self.refused('has no valid signature', 'rpmkeys exit 0')

    def test_extra_and_missing_files_are_refused_by_name(self):
        extra = {'extra-1.0-1.fc44.x86_64.rpm': b'', '.hidden': b'', 'packages.lock.json': b''}
        for name, data in extra.items():
            with self.subTest(extra=name):
                (self.folder / name).write_bytes(data)
                self.refused(f"not in the lock ['{name}'], missing []")
                (self.folder / name).unlink()
        (self.folder / 'folder').mkdir()
        self.refused("not in the lock ['folder']")
        (self.folder / 'folder').rmdir()
        (self.folder / 'plain-1.0-1.fc44.i686.rpm').unlink()
        self.refused("not in the lock [], missing ['plain-1.0-1.fc44.i686.rpm']")

    def test_a_link_or_a_folder_in_place_of_a_file_is_refused(self):
        name = locked_rpms.file_name(self.NEVRAS[0])
        target = self.tmp / name
        (self.folder / name).rename(target)
        # The link leads to exactly the locked file.
        (self.folder / name).symlink_to(target)
        self.refused('not a plain file', name)
        (self.folder / name).unlink()
        (self.folder / name).mkdir()
        self.refused('not a plain file', name)
        (self.folder / name).rmdir()
        (self.folder / name).hardlink_to(target)
        self.refused('not a plain file', name)
        linked_store = self.tmp / 'linked-store'
        linked_store.symlink_to(self.folder, target_is_directory=True)
        with self.assertRaisesRegex(locked_rpms.Refusal, 'is a link'):
            locked_rpms.require_exact_files(locked_rpms.load_lock(self.lock), linked_store)

    def test_another_key_file_is_refused(self):
        with mock.patch.object(type(self.fedora.public), 'read_bytes', lambda path: b'reviewed'):
            self.refused("is not Fedora 44's reviewed key file")

    def test_receipt_is_required_only_for_release_after_the_same_file_checks(self):
        release, checked, error = self.check('release')
        self.assertEqual(release, 1)
        self.assertIn(f'LOCKED_RPMS_CHECKED 5 files, all signed by {self.fedora.fingerprint} kind=release\n', checked)
        self.assertIn('Run check_build=resolve-deskflow-stable', error)
        throwaway, checked, error = self.check('throwaway')
        self.assertEqual((throwaway, error), (0, ''))
        self.assertIn(f'LOCKED_RPMS_CHECKED 5 files, all signed by {self.fedora.fingerprint} kind=throwaway\n', checked)
        self.assertIn('DESKFLOW_STABLE_UNCONFIRMED', checked)
        (self.folder / locked_rpms.file_name(self.NEVRAS[0])).unlink()
        for kind in ('release', 'throwaway'):
            code, checked, error = self.check(kind)
            self.assertEqual((code, checked), (1, ''))
            self.assertIn('missing [', error)
            self.assertIn('os/ci/pull-package-store.sh', error)

    def test_a_lock_that_does_not_name_exact_files_is_refused(self):
        good = dict(nevra='plain-1.0-1.fc44.x86_64', sha256='a' * 64)
        for packages, word in (([], 'locks no package'), ([good, dict(good, nevra='plain-1:1.0-1.fc44.x86_64')], 'two rows'),
                               ([dict(good, sha256='A' * 64)], 'is not a SHA-256'), ([dict(good, sha256='')], 'is not a SHA-256'),
                               ([dict(good, nevra='plain')], 'is not an exact NEVRA'),
                               ([dict(good, nevra='../plain-1.0-1.fc44.x86_64')], 'is not an exact NEVRA'),
                               ([dict(good, nevra='plain-1.0-1.fc44.src')], 'is not an exact NEVRA'),
                               ([dict(nevra=good['nevra'])], 'is not a package lock'), ('x', 'is not a package lock')):
            with self.subTest(packages=packages):
                self.lock.write_text(json.dumps(dict(packages=packages)))
                self.refused(word)
        self.lock.write_text('{')
        self.refused('is not a package lock')

    def test_the_command_stands_alone_in_the_build_context_and_accepts_only_fedoras_real_key(self):
        # As step 2 calls it: python3 -I on the copied build context, where os/ci is not there.
        context = self.tmp / 'aresos'
        (context / 'keys').mkdir(parents=True)
        shutil.copy(ROOT / 'os/locked_rpms.py', context)
        shutil.copy(ROOT / 'os/keys/fedora-44-primary.pub', context / 'keys')
        ignored = (ROOT / 'os/.containerignore').read_text().splitlines()
        self.assertFalse({'locked_rpms.py', '*.py', 'keys/', 'keys'} & set(ignored))
        command = [sys.executable, '-I', str(context / 'locked_rpms.py'), str(self.lock), str(self.folder)]
        result = subprocess.run(command, capture_output=True, text=True, cwd=self.tmp)
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn('LOCKED_RPMS_REFUSED plain-0:1.0-1.fc44.x86_64 has no valid signature by Fedora 44\'s primary key '
                      '36f612dcf27f7d1a48a835e4dbfcf71c6d9f90a6', result.stderr)
        self.assertEqual(subprocess.run(command[:3], capture_output=True).returncode, 2)

    def test_the_committed_key_is_exactly_fedoras_primary_key(self):
        self.assertEqual(digest(locked_rpms.KEY.read_bytes()), locked_rpms.KEY_SHA256)
        rows = self.fedora.run('--with-colons', '--import-options', 'show-only', '--import', str(locked_rpms.KEY)).decode()
        records = [row.split(':') for row in rows.splitlines()]
        self.assertEqual([row[0] for row in records if row[0] in ('pub', 'sub')], ['pub'])
        self.assertEqual([row[9].lower() for row in records if row[0] == 'fpr'], [locked_rpms.KEY_FINGERPRINT])

    def test_the_real_lock_names_the_pinned_deskflow(self):
        pins = locked_rpms.load_lock(ROOT / 'os/packages.lock.json')
        lock = json.loads((ROOT / 'os/packages.lock.json').read_text())['packages']
        self.assertEqual(len(pins), len(lock))
        self.assertIn(package_store.deskflow_pin(), [nevra for nevra, _ in pins.values()])
        # The archive is asked for Fedora 44's folder: every pin must be of that release.
        self.assertEqual({re.search(r'\.fc([0-9]+)', nevra)[1] for nevra, _ in pins.values()}, {package_store.FEDORA})


FAKE_SOURCE = r'''
import json, os, pathlib, sys
tool, args = pathlib.Path(sys.argv[0]).name, sys.argv[1:]
path = pathlib.Path(os.environ['FAKE_STATE'])
state = json.loads(path.read_text())
state['calls'].append([tool, *args])
path.write_text(json.dumps(state))

if tool == 'curl':
    answer = state['archive'].get(args[-1], dict(status='404', exit=22))
    if 'body' in answer:
        pathlib.Path(args[args.index('-o') + 1]).write_text(answer['body'])
    sys.stdout.write(answer['status'])
    sys.exit(answer['exit'])

# dnf5 as the pinned base has it: its dnf.conf skips a repository that cannot be read, and the query then exits 0 without
# a row, unless the repository's own option says otherwise. A NEVRA that isn't there is no error to repoquery.
assert args[0] == '--disable-repo=*' and sum(arg.startswith('--enable-repo=') for arg in args) == 1
repo = args[1].removeprefix('--enable-repo=')
verb = next(arg for arg in args if arg in ('repoquery', 'download'))
if state['down'].get(repo) == verb:
    if verb == 'repoquery' and f'--setopt={repo}.skip_if_unavailable=False' not in args:
        sys.exit(0)
    sys.exit('repository unavailable')
wanted = [arg for arg in args[args.index(verb) + 1:] if arg.endswith(('.x86_64', '.i686', '.noarch'))]
served = state['repositories'][repo]
if verb == 'repoquery':
    print('\n'.join(nevra for nevra in served if nevra in wanted or nevra in state['also_listed']))
else:
    folder = pathlib.Path(next(arg for arg in args if arg.startswith('--destdir=')).split('=', 1)[1])
    for nevra in wanted:
        if nevra not in served:
            sys.exit(f'No package "{nevra}" available')
        name, evr = nevra.split(':', 1)
        (folder / (name.rsplit('-', 1)[0] + '-' + evr + '.rpm')).write_text(f'{nevra} from {repo}')
'''


class FetchTest(unittest.TestCase):
    """Where each file comes from, and that a source that fails is never a source without the file."""

    LOCK = ('kept-1.0-1.fc44.x86_64', 'released-1.0-1.fc44.noarch', 'updated-1:2.0-1.fc44.i686', 'replaced-1:3.0-1.fc44.x86_64')
    KEPT, RELEASED, UPDATED, REPLACED = ('kept-0:1.0-1.fc44.x86_64', 'released-0:1.0-1.fc44.noarch',
                                         'updated-1:2.0-1.fc44.i686', 'replaced-1:3.0-1.fc44.x86_64')

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.tmp = pathlib.Path(folder.name)
        self.tools, self.os, self.out, self.old = (self.tmp / name for name in ('tools', 'os', 'out', 'old'))
        for path in (self.tools, self.os, self.out, self.old):
            path.mkdir()
        for name in ('dnf5', 'curl'):
            (self.tools / name).write_text(f'#!{sys.executable} -I\n{FAKE_SOURCE}')
            (self.tools / name).chmod(0o755)
        shutil.copy(ROOT / 'os/deskflow-rpm.sh', self.os)
        self.write_lock(*self.LOCK)
        self.state = dict(calls=[], down={}, also_listed=[], archive={self.archive(self.REPLACED): dict(
            status='200', exit=0, body=f'{self.REPLACED} from archive')},
            repositories={'fedora': [self.RELEASED], 'updates': [self.RELEASED, self.UPDATED], 'updates-testing': []})

    def write_lock(self, *nevras):
        (self.os / 'packages.lock.json').write_text(json.dumps(dict(packages=[dict(nevra=n, sha256='0' * 64) for n in nevras])))

    @staticmethod
    def archive(nevra):
        return 'https://fedoraproject-updates-archive.fedoraproject.org/fedora/44/x86_64/' + locked_rpms.file_name(nevra)

    def fetch(self, old=True):
        state = self.tmp / 'state.json'
        state.write_text(json.dumps(self.state))
        for path in self.out.iterdir():
            path.unlink()
        out, err = io.StringIO(), io.StringIO()
        arguments = ['package_store.py', 'fetch', str(self.out)] + ([str(self.old)] if old else [])
        with mock.patch.object(package_store, 'OS', self.os), contextlib.redirect_stdout(out), contextlib.redirect_stderr(err), \
                mock.patch.dict(os.environ, PATH=f'{self.tools}:{os.environ["PATH"]}', FAKE_STATE=str(state)):
            code = package_store.main(arguments)
        self.calls = json.loads(state.read_text())['calls']
        return code, out.getvalue(), err.getvalue()

    def refused(self, *words, old=True):
        code, out, err = self.fetch(old)
        self.assertEqual(code, 1, out + err)
        self.assertTrue(err.startswith('PACKAGE_STORE_REFUSED '), err)
        for word in words:
            self.assertIn(word, err)

    def asked(self):
        """The sources that were asked, in order, with their question."""
        return [('archive' if call[0] == 'curl' else call[2].removeprefix('--enable-repo='),
                 'download' if call[0] == 'curl' or 'download' in call else 'repoquery') for call in self.calls]

    def test_each_file_comes_from_the_first_source_that_has_it(self):
        (self.old / 'kept-1.0-1.fc44.x86_64.rpm').write_text(f'{self.KEPT} from store')
        (self.old / 'dropped-1.0-1.fc44.x86_64.rpm').write_text('no longer locked')
        code, out, err = self.fetch()
        self.assertEqual(code, 0, err)
        sources = {self.KEPT: 'store', self.RELEASED: 'fedora', self.UPDATED: 'updates', self.REPLACED: 'archive'}
        self.assertEqual(out.splitlines(), [f'PACKAGE_STORE_SOURCE {source} {nevra}' for nevra, source in sources.items()])
        self.assertEqual({path.name: path.read_text() for path in self.out.iterdir()},
                         {locked_rpms.file_name(nevra): f'{nevra} from {source}' for nevra, source in sources.items()})
        self.assertEqual(self.asked(), [('fedora', 'repoquery'), ('fedora', 'download'), ('updates', 'repoquery'),
                                        ('updates', 'download'), ('archive', 'download')])
        for call in self.calls:
            self.assertNotIn('--resolve', call)

    def test_without_an_old_store_everything_comes_from_fedora(self):
        self.state['repositories']['fedora'].append(self.KEPT)
        code, out, err = self.fetch(old=False)
        self.assertEqual(code, 0, err)
        self.assertNotIn(' store ', out)
        self.assertEqual(len(list(self.out.iterdir())), 4)

    def test_a_failed_query_or_download_stops_and_asks_no_later_source(self):
        # Every pin is in the archive and the old store is empty: reading a failure as "not there" would still succeed.
        for nevra in (self.KEPT, self.RELEASED, self.REPLACED):
            self.state['archive'][self.archive(nevra)] = dict(status='200', exit=0, body='x')
        self.write_lock('kept-1.0-1.fc44.x86_64', 'released-1.0-1.fc44.noarch', 'replaced-1:3.0-1.fc44.x86_64')
        for repo, verb in (('fedora', 'repoquery'), ('fedora', 'download'), ('updates', 'repoquery')):
            with self.subTest(repo=repo, verb=verb):
                self.state['down'] = {repo: verb}
                self.refused(f'dnf5 {verb} failed on {repo} (exit 1)')
                self.assertEqual(self.asked()[-1], (repo, verb))
        self.state['down'] = {}
        self.assertEqual(self.fetch()[0], 0)

    def test_only_a_404_means_that_the_archive_does_not_have_a_file(self):
        self.write_lock('replaced-1:3.0-1.fc44.x86_64')
        for answer in (dict(status='503', exit=22), dict(status='403', exit=22), dict(status='000', exit=28),
                       dict(status='302', exit=0, body=''), dict(status='200', exit=18, body='half')):
            with self.subTest(answer=answer):
                self.state['archive'] = {self.archive(self.REPLACED): answer}
                self.refused(f'could not download {self.archive(self.REPLACED)} (curl exit {answer["exit"]}, HTTP {answer["status"]})')
        self.state['archive'] = {}
        self.refused(f'no source has {self.REPLACED}')

    def test_a_store_that_cannot_be_read_stops(self):
        self.old.rmdir()
        with self.assertRaises(FileNotFoundError):
            self.fetch()

    def test_every_pin_that_no_source_has_is_named(self):
        self.state['archive'] = {}
        self.state['repositories']['updates'] = []
        self.refused(f'no source has {self.KEPT}, {self.UPDATED}, {self.REPLACED}')
        # The archive has no 32-bit packages, so it isn't asked for one.
        self.assertNotIn(self.archive(self.UPDATED), [call[-1] for call in self.calls])

    def test_another_build_that_a_repository_lists_is_not_the_pin(self):
        self.write_lock('replaced-1:3.0-1.fc44.x86_64')
        self.state['archive'] = {}
        others = ['replaced-0:3.0-1.fc44.x86_64', 'replaced-1:3.0-2.fc44.x86_64', 'replaced-1:3.0-1.fc44.i686']
        self.state['repositories']['updates'] = self.state['also_listed'] = others
        self.refused(f'no source has {self.REPLACED}')
        self.assertNotIn(('updates', 'download'), self.asked())

    def test_only_the_pinned_deskflow_may_come_from_testing(self):
        self.write_lock('deskflow-1.27.0-1.fc44.x86_64', 'kept-1.0-1.fc44.x86_64')
        self.state['repositories'].update({'fedora': [self.KEPT], 'updates-testing': [DESKFLOW, self.KEPT]})
        code, out, err = self.fetch()
        self.assertEqual(code, 0, err)
        self.assertIn(f'PACKAGE_STORE_SOURCE updates-testing {DESKFLOW}\n', out)
        self.assertEqual(self.asked()[-3:], [('archive', 'download'), ('updates-testing', 'repoquery'), ('updates-testing', 'download')])
        # Stable comes first: testing isn't even asked.
        self.state['repositories']['updates'] = [DESKFLOW]
        code, out, err = self.fetch()
        self.assertIn(f'PACKAGE_STORE_SOURCE updates {DESKFLOW}\n', out)
        self.assertNotIn('updates-testing', json.dumps(self.calls))
        # Another package that only testing has is not taken from there, and neither is another Deskflow.
        self.state['repositories'].update({'fedora': [], 'updates': []})
        self.refused(f'no source has {self.KEPT}')
        self.assertNotIn(self.KEPT, [arg for call in self.calls if '--enable-repo=updates-testing' in call for arg in call])
        self.write_lock('deskflow-1.28.0-1.fc44.x86_64')
        self.state['repositories']['updates-testing'] = ['deskflow-0:1.28.0-1.fc44.x86_64']
        self.refused('no source has deskflow-0:1.28.0-1.fc44.x86_64')
        self.assertNotIn('updates-testing', json.dumps(self.calls))
        # A failed query of testing stops too.
        self.write_lock('deskflow-1.27.0-1.fc44.x86_64')
        self.state['down'] = {'updates-testing': 'repoquery'}
        self.refused('dnf5 repoquery failed on updates-testing')

    def test_a_folder_with_files_is_refused(self):
        (self.out / 'left-over.rpm').write_text('x')
        with mock.patch.object(pathlib.Path, 'unlink'):
            self.refused('is not empty')


class PinnedStoreTest(unittest.TestCase):
    """A Containerfile without a store means a first fill. One that names a store wrongly must not look like that."""

    A, B = (f'{STORE}@sha256:{letter * 64}' for letter in 'ab')

    def pinned(self, text):
        with tempfile.TemporaryDirectory() as folder:
            path = pathlib.Path(folder) / 'Containerfile'
            path.write_text(text)
            return package_store.pinned_store(path)

    def test_one_digest_or_none(self):
        base = 'FROM ghcr.io/ublue-os/bazzite-nvidia-open@sha256:' + 'c' * 64 + ' AS source\n'
        self.assertIsNone(self.pinned(base))
        self.assertIsNone(self.pinned(f'{base}# The store {STORE}:lock-1 is built by os-image.yml\n  # {self.A}\n'))
        self.assertEqual(self.pinned(f'{base}FROM {self.A} AS package-store\n'), self.A)
        self.assertEqual(self.pinned(f'{base}RUN --mount=type=bind,from={self.A},source=/rpms,target=/x true\nCOPY --from={self.A} / /\n'), self.A)

    def test_a_store_without_exactly_one_digest_is_refused(self):
        for text in (f'FROM {STORE}\n', f'FROM {STORE}:lock-1 AS store\n', f'FROM {STORE}:lock-1@sha256:{"a" * 64}\n',
                     f'FROM {self.A}a\n', f'FROM {self.A[:-1]}\n', f'FROM {STORE}@sha256:{"A" * 64}\n', f'FROM {STORE.upper()}\n',
                     f'FROM {STORE}-old@sha256:{"a" * 64}\n', f'FROM {self.A} AS one\nFROM {self.B} AS two\n',
                     f'FROM {self.A} AS one\nFROM {STORE}:lock-1 AS two\n'):
            with self.subTest(text=text), self.assertRaisesRegex(package_store.Refusal, 'exactly one digest'):
                self.pinned(text)

    def test_the_real_containerfile_is_readable(self):
        containerfile = ROOT / 'os/Containerfile'
        pinned = package_store.pinned_store(containerfile)
        self.assertRegex(pinned, STORE + r'@sha256:[0-9a-f]{64}$')
        stages = re.findall(r'^FROM (\S+) AS (\S+)$', containerfile.read_text(), re.M)
        base = json.loads((ROOT / 'os/manifest/base.json').read_text())['reference']
        self.assertEqual(stages[0], (base, 'source'))
        self.assertIn((pinned, 'locked-packages'), stages)
        self.assertIn((base, 'packages'), stages)


class InstallTest(unittest.TestCase):
    def test_build_verifies_the_store_before_install_and_compares_rpms_before_labwc(self):
        build = (ROOT / 'os/build.sh').read_text().replace('\\\n', '')
        packages = build.split('if [[ $1 == packages ]]; then\n', 1)[1]
        verify = 'python3 -I -B /tmp/aresos/locked_rpms.py /tmp/aresos/packages.lock.json "$store" "${2:-release}"'
        before = "rpm -qa --qf '%{NEVRA}\\n' | sort > /tmp/base-packages.txt"
        install = "dnf5 --disable-repo='*' --setopt=install_weak_deps=False --setopt=localpkg_gpgcheck=True install -y"
        after = "rpm -qa --qf '%{NEVRA}\\n' | sort > /usr/share/aresos/manifest/packages.txt"
        compare = ('python3 -I -B /tmp/aresos/locked_rpms.py transaction /tmp/aresos/packages.lock.json '
                   '/tmp/aresos/google-chrome.lock.json /tmp/base-packages.txt /usr/share/aresos/manifest/packages.txt')
        normalized = [' '.join(line.split()) for line in packages.splitlines()]
        commands = [verify, before, install + ' "$store"/*.rpm /tmp/ares-chrome/google-chrome.rpm', after, compare, 'exit 0']
        positions = [normalized.index(command) if command in normalized else -1 for command in commands]
        for command, position in zip(commands, positions):
            self.assertGreaterEqual(position, 0, f'package step is missing {command}')
        self.assertEqual(positions, sorted(positions))
        container = ' '.join((ROOT / 'os/Containerfile').read_text().replace('\\\n', '').split())
        self.assertIn('bash /tmp/aresos/build.sh packages "$ARESOS_BUILD_KIND" && test ! -e /tmp/aresos/input-portal && '
                      'python3 -I /tmp/aresos/labwc/stage.py install', container)

    def test_release_accepts_the_real_receipt_and_refuses_a_mismatched_one(self):
        os_dir = ROOT / 'os'
        pins = locked_rpms.load_lock(os_dir / 'packages.lock.json')
        receipt = os_dir / 'deskflow-stable.json'
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            locked_rpms.require_stable_deskflow(pins, receipt, 'release')
        proof = json.loads(receipt.read_text())
        self.assertIn(f'DESKFLOW_STABLE_RECEIPT run={proof["run"]} nevra={proof["nevra"]}', out.getvalue())
        with tempfile.TemporaryDirectory() as folder:
            path = pathlib.Path(folder) / receipt.name
            for change in (dict(nevra=proof['nevra'].replace('-0:', '-1:')), dict(sha256='a' * 64),
                           dict(repo='updates-testing'), dict(run='')):
                with self.subTest(change=change):
                    path.write_text(json.dumps(proof | change))
                    with self.assertRaisesRegex(locked_rpms.Refusal, 'no stable updates receipt'):
                        locked_rpms.require_stable_deskflow(pins, path, 'release')
                    with contextlib.redirect_stdout(out := io.StringIO()):
                        locked_rpms.require_stable_deskflow(pins, path, 'throwaway')
                    self.assertIn('DESKFLOW_STABLE_UNCONFIRMED', out.getvalue())

    @unittest.skipUnless(shutil.which('rpm'), 'requires RPM version ordering')
    def test_transaction_reports_exact_additions_and_only_older_same_arch_replacements(self):
        with tempfile.TemporaryDirectory() as folder:
            lock, chrome_lock, before, after = (pathlib.Path(folder) / name for name in ('lock', 'chrome', 'before', 'after'))
            new = ['lib-example-1.10-1.x86_64', 'lib-example-2:1.0-1.i686', 'tool-1.1-1.noarch']
            chrome = json.loads((ROOT / 'os/google-chrome.lock.json').read_text())['nevra']
            lock.write_text(json.dumps({'packages': [{'nevra': nevra, 'sha256': 'a' * 64} for nevra in new]}))
            chrome_lock.write_text(json.dumps({'nevra': chrome}))

            def transaction(old, installed):
                before.write_text('\n'.join(old + ['base-1-1.x86_64']) + '\n')
                after.write_text('\n'.join(installed + ['base-1-1.x86_64']) + '\n')
                out, err = io.StringIO(), io.StringIO()
                with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                    code = locked_rpms.main(['locked_rpms.py', 'transaction', *map(str, (lock, chrome_lock, before, after))])
                return code, out.getvalue(), err.getvalue()

            old = ['lib-example-1.9-10.x86_64', 'lib-example-1:9.9-3.i686', 'tool-1.1~rc1-1.noarch']
            installed = [*new, chrome]
            self.assertEqual(transaction(old, installed),
                             (0, 'LOCKED_RPM_TRANSACTION 4 additions (including Chrome), 3 older replacements\n', ''))
            for previous, current, expected in (
                    (old, installed[1:], 'install did not add [\'lib-example-0:1.10-1.x86_64\']'),
                    (old, installed[:-1], 'install did not add [\'google-chrome-stable'),
                    (old, installed + ['extra-1-1.x86_64'], 'unexpected additions [\'extra'),
                    (old, installed + [installed[0]], 'unexpected additions [\'lib-example'),
                    (old + ['other-1-1.x86_64'], installed, 'unexpected removal other-1-1.x86_64'),
                    (['tool-1.0-1.x86_64'], installed, 'unexpected removal tool-1.0-1.x86_64'),
                    (['lib-example-1:1.0-1.x86_64'], installed, 'unexpected removal lib-example-1:1.0-1.x86_64'),
                    (['lib-example-0:1.10-1.x86_64'], installed, 'unexpected removal lib-example-0:1.10-1.x86_64')):
                with self.subTest(previous=previous, current=current):
                    code, out, error = transaction(previous, current)
                    self.assertEqual((code, out), (1, ''))
                    self.assertIn(expected, error)


HOST_UTILITIES = ('python3', 'jq', 'sha256sum', 'mkdir', 'rm', 'rmdir', 'grep', 'cat')
FAKE_HOST = r'''
import json, os, pathlib, shutil, sys
tool, args = pathlib.Path(sys.argv[0]).name, sys.argv[1:]
path = pathlib.Path(sys.argv[0]).resolve().parents[1] / 'state.json'
token = sorted(name for name in os.environ if name in ('GH_TOKEN', 'GITHUB_TOKEN', 'package_token'))
with path.with_name('programs.jsonl').open('a') as log:
    log.write(json.dumps([tool, token]) + '\n')
if tool == 'sudo':
    # sudo hands no environment on.
    os.execve(path.parent / 'tools' / args[0], args, {'PATH': os.environ['PATH']})
if tool in utilities:
    os.execv(shutil.which(tool, path=os.environ['PATH'].partition(':')[2]), [tool, *args])
state = json.loads(path.read_text())
auth = pathlib.Path(state['auth'])
signed_in = auth.exists() or any(auth.parents[1].glob('aresos-package-pull.*/auth.json'))
state['calls'].append(dict(command=[tool, *args], token=token, signed_in=signed_in))
path.write_text(json.dumps(state))

def finish(result):
    sys.stdout.write(result.get('out', ''))
    sys.stderr.write(result.get('err', ''))
    sys.exit(result.get('exit', 0))

what = ' '.join([tool, *args[:2]])
if what == 'podman login --authfile':
    given = sys.stdin.read()
    if not state['login'] or given != state['token']:
        finish(dict(exit=125, err='Error: logging into "ghcr.io": invalid username/password'))
    pathlib.Path(args[2]).write_text('signed in')
elif tool == 'podman' and args[0] in ('pull', 'build', 'run'):
    if '--authfile' in args:
        assert pathlib.Path(args[args.index('--authfile') + 1]).is_file()
    step = args[0] if args[0] != 'run' else next(a for a in ('package_store.py', 'locked_rpms.py') if any(a in x for x in args))
    if args[0] == 'build':
        state['containerfile'] = pathlib.Path(args[args.index('--file') + 1]).read_text()
        path.write_text(json.dumps(state))
    finish(state['podman'].get(step, {}))
elif what == 'podman image inspect':
    finish(state['podman'].get('inspect', dict(out=state['pulled'] + '\n')))
elif tool == 'gh':
    assert token == ['GH_TOKEN'], token
    assert os.environ['GH_TOKEN'] == state['token']
    # One answer for each question, and the last one for every further question.
    asked = sum(call['command'][0] == 'gh' for call in state['calls'])
    finish(state['package'][min(asked, len(state['package'])) - 1])
elif tool == 'skopeo' and args[0] == 'copy':
    finish(state['copy'])
elif tool == 'skopeo' and args[0] == 'inspect':
    if args[-1].startswith('oci:'):
        finish(dict(out=state['manifest']))
    copied = any(c['command'][:2] == ['skopeo', 'copy'] for c in state['calls'])
    finish(dict(out=state['registry_manifest']) if copied else state['tag'])
else:
    sys.exit(f'unexpected {tool} {args}')
'''
PRIVATE = dict(out='{"name": "aresos", "visibility": "private"}')
PUBLIC = dict(out='{"name": "aresos", "visibility": "public"}')
ABSENT = dict(exit=1, err='gh: Package not found. (HTTP 404)\n')


class ScriptTest(unittest.TestCase):
    """os/ci/package-store.sh with stand-ins for sudo, podman, skopeo and gh."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.tmp = pathlib.Path(folder.name)
        self.checkout, self.runner_temp, tools = (self.tmp / name for name in ('checkout', 'runner-temp', 'tools'))
        self.runner_temp.mkdir()
        tools.mkdir()
        for name in ('os/ci/package-store.sh', 'os/ci/pull-package-store.sh', 'os/ci/package_store.py', 'os/ci/store-registry.sh',
                     'os/ci/current_release.py', 'os/ci/current-release.json', 'os/locked_rpms.py', 'os/labwc/stage.py',
                     'os/packages.lock.json', 'os/manifest/base.json'):
            (self.checkout / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(ROOT / name, self.checkout / name)
        self.containerfile('')
        for name in ('sudo', 'podman', 'skopeo', 'gh', *HOST_UTILITIES):
            (tools / name).write_text(f'#!{sys.executable} -I\nutilities = {HOST_UTILITIES!r}\n{FAKE_HOST}')
            (tools / name).chmod(0o755)
        self.auth = self.runner_temp / 'aresos-package-store/auth.json'
        self.manifest = '{"schemaVersion": 2}'
        self.digest = 'sha256:' + digest(self.manifest.encode())
        self.base = json.loads((ROOT / 'os/manifest/base.json').read_text())['reference']
        self.tag = f'{STORE}:lock-{digest((ROOT / "os/packages.lock.json").read_bytes())[:12]}-4711-2'
        free = self.tag_error('manifest unknown')
        self.state = dict(calls=[], auth=str(self.auth), token='job-token', login=True, podman={}, pulled='', copy={},
                          tag=dict(exit=1, err=free), package=[PRIVATE],
                          manifest=self.manifest, registry_manifest=self.manifest)
        self.environment = dict(PATH=f'{tools}:{os.environ["PATH"]}', RUNNER_TEMP=str(self.runner_temp), GITHUB_ACTOR='someone',
                                GITHUB_EVENT_NAME='workflow_dispatch', GITHUB_REPOSITORY='Ares-Empire/AresOS',
                                GITHUB_REF='refs/heads/pkg/368b-package-store', GITHUB_JOB='package-store',
                                GITHUB_RUN_ID='4711', GITHUB_RUN_ATTEMPT='2')

    def tag_error(self, reason):
        message = f'Error parsing image name "docker://{self.tag}": reading manifest {self.tag.split(":")[1]} in {STORE}: {reason}'
        return f'time="2026-12-03T00:00:00Z" level=fatal msg={json.dumps(message)}\n'

    def containerfile(self, text):
        (self.checkout / 'os/Containerfile').write_text('FROM scratch\n' + text)

    def run_script(self, command, script='package-store.sh', **changes):
        (self.tmp / 'state.json').write_text(json.dumps(self.state))
        log = self.tmp / 'programs.jsonl'
        log.write_text('')
        # As in the workflow: only the pull and the push step have the token.
        token = {'GH_TOKEN': 'job-token'} if command in ('pull', 'push') else {}
        if command == 'push':
            (self.checkout / '.work/package-store').mkdir(parents=True, exist_ok=True)
        result = subprocess.run(['bash', f'os/ci/{script}', command], cwd=self.checkout, capture_output=True, text=True,
                                env=self.environment | token | changes)
        state = json.loads((self.tmp / 'state.json').read_text())
        self.built_from = state.get('containerfile')
        self.calls = state['calls']
        self.commands = [call['command'] for call in self.calls]
        self.entries = [json.loads(line) for line in log.read_text().splitlines()]
        # However it ended, no sign-in stays behind.
        self.assertEqual(list(self.runner_temp.iterdir()), [], result.stderr)
        self.assertNotIn('job-token', result.stdout + result.stderr + json.dumps(self.commands))
        return result

    def verbs(self):
        return [' '.join(command[:2]) for command in self.commands]

    def refused(self, command, *words, **changes):
        result = self.run_script(command, **changes)
        self.assertNotEqual(result.returncode, 0, result.stdout)
        for word in words:
            self.assertIn(word, result.stderr)
        self.assertNotIn('PACKAGE_STORE_PUSHED', result.stdout)
        return result

    def test_a_containerfile_without_a_store_pulls_nothing_and_signs_in_nowhere(self):
        result = self.run_script('pull')
        self.assertEqual((result.returncode, self.commands), (0, [PACKAGE_API]), result.stderr)
        self.assertIn('PACKAGE_STORE_NONE', result.stdout)

    def test_pull_requires_a_visible_private_package_with_or_without_a_pin(self):
        self.state['pulled'] = self.digest
        for pin in ('', f'FROM {STORE}@{self.digest} AS package-store\n'):
            self.containerfile(pin)
            for package, word in ((ABSENT, 'HTTP 404'), (PUBLIC, 'is not private')):
                with self.subTest(pinned=bool(pin), response=word):
                    self.state['package'] = [package]
                    self.refused('pull', word)
                    self.assertEqual(self.commands, [PACKAGE_API])

    def test_only_gh_gets_the_token_in_its_environment_at_program_entry(self):
        for command, pinned, calls in (('pull', False, 1), ('pull', True, 1), ('push', False, 2)):
            with self.subTest(command=command, pinned=pinned):
                self.containerfile(f'FROM {STORE}@{self.digest} AS package-store\n' if pinned else '')
                self.state['pulled'] = self.digest
                result = self.run_script(command)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual([(tool, token) for tool, token in self.entries if token], [('gh', ['GH_TOKEN'])] * calls)

    def test_the_pinned_store_is_pulled_by_digest_and_checked(self):
        reference = f'{STORE}@{self.digest}'
        self.containerfile(f'FROM {reference} AS package-store\n')
        self.state['pulled'] = self.digest
        result = self.run_script('pull')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(f'PACKAGE_STORE_PULLED {reference}\n', result.stdout)
        self.assertEqual(self.commands[2], ['podman', 'pull', '--authfile', str(self.auth), reference])
        self.state['pulled'] = 'sha256:' + 'f' * 64
        self.refused('pull', f'os/Containerfile pins {reference}')
        self.state['podman'] = {'pull': dict(exit=125, err='denied')}
        self.assertNotIn('PACKAGE_STORE_NONE', self.refused('pull', 'denied').stdout)
        self.state['login'] = False
        self.refused('pull', 'the job token cannot sign in')
        self.assertEqual(self.verbs(), ['gh api', 'podman login'])

    def test_a_store_that_is_named_wrongly_stops_before_a_sign_in_or_a_build(self):
        self.containerfile(f'FROM {STORE}:lock-1 AS package-store\n')
        for command in ('pull', 'build'):
            with self.subTest(command=command):
                self.refused(command, 'PACKAGE_STORE_REFUSED', 'exactly one digest')
                self.assertEqual(self.commands, [])

    def test_build_pull_uses_rootful_storage_and_cleans_up_before_the_tokenless_check(self):
        reference = f'{STORE}@{self.digest}'
        self.containerfile(f'FROM {reference} AS locked-packages\n')
        self.state['pulled'] = self.digest
        result = self.run_script('pull', 'pull-package-store.sh', GITHUB_TOKEN='job-token', package_token='unused')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(f'PACKAGE_STORE_PULLED {reference} (temporary registry sign-in removed)', result.stdout)
        login, pull, inspect = self.commands
        auth = pathlib.Path(login[3])
        self.assertEqual(auth.parents[1], self.runner_temp)
        self.assertEqual(login, ['podman', 'login', '--authfile', str(auth), '--username', 'someone',
                                 '--password-stdin', 'ghcr.io'])
        self.assertEqual(pull, ['podman', 'pull', '--authfile', str(auth), reference])
        self.assertEqual(inspect, ['podman', 'image', 'inspect', '--format', '{{.Digest}}', reference])
        self.assertEqual([tool for tool, _ in self.entries if tool in ('sudo', 'podman')], ['sudo', 'podman'] * 3)
        self.assertFalse([entry for entry in self.entries if entry[1]])
        result = self.run_script('check', 'pull-package-store.sh')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(f'PACKAGE_STORE_READY {reference}', result.stdout)
        self.assertEqual(self.calls, [dict(command=inspect, token=[], signed_in=False)])

    def test_build_pre_pull_refuses_bad_pins_denial_and_wrong_digest(self):
        reference = f'{STORE}@{self.digest}'
        for pin, error in (('', 'Pin a package store digest'), (f'FROM {STORE}:lock-1\n', 'Fix the store digest')):
            with self.subTest(pin=pin):
                self.containerfile(pin)
                self.refused('pull', error, script='pull-package-store.sh')
                self.assertEqual(self.commands, [])
        self.containerfile(f'FROM {reference} AS locked-packages\n')
        self.state['login'] = False
        self.refused('pull', 'cannot sign in', script='pull-package-store.sh')
        self.state['login'] = True
        self.state['podman'] = {'pull': dict(exit=125, err='denied')}
        self.refused('pull', f'Could not pull {reference}', script='pull-package-store.sh')
        self.state['podman'] = {}
        self.state['pulled'] = 'sha256:' + 'f' * 64
        for command in ('pull', 'check'):
            self.refused(command, f'expected {reference}', 'os/ci/pull-package-store.sh', script='pull-package-store.sh')
        self.state['podman'] = {'inspect': dict(exit=125)}
        self.refused('check', 'missing in rootful Podman', 'os/ci/pull-package-store.sh', script='pull-package-store.sh')
        self.assertEqual(self.verbs(), ['podman image'])

    def test_the_build_collects_builds_checks_and_fixes_the_digest_in_this_order_without_a_token(self):
        result = self.run_script('build')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(f'PACKAGE_STORE_BUILT {self.digest}\n', result.stdout)
        pull, fetch, build, check, copy, inspect = self.commands
        self.assertEqual(pull, ['podman', 'pull', self.base])
        self.assertEqual(fetch[fetch.index(self.base) + 1:], ['-I', '-B', '/tmp/aresos/ci/package_store.py', 'fetch', '/rpms'])
        self.assertNotIn('--mount', fetch)
        work = self.checkout / '.work/package-store'
        # The image is one COPY of the folder that the fetch filled.
        self.assertEqual(self.built_from, 'FROM scratch\nCOPY . /rpms/\n')
        self.assertIn(f'{work}/rpms:/rpms', fetch)
        self.assertEqual(build[-1], f'{work}/rpms')
        # The check runs on the built image, with no network, by the command that step 2 uses.
        image = build[build.index('--tag') + 1]
        self.assertEqual(check[check.index('--mount') + 1], f'type=image,source={image},destination=/store')
        self.assertIn('--network=none', check)
        self.assertEqual(check[check.index(self.base) + 1:],
                         ['-I', '-B', '/tmp/aresos/locked_rpms.py', '/tmp/aresos/packages.lock.json', '/store/rpms'])
        # What the push sends is the checked image.
        self.assertEqual(copy, ['skopeo', 'copy', f'containers-storage:{image}', f'oci:{work}/image:store'])
        self.assertEqual(inspect[-1], f'oci:{work}/image:store')
        self.assertFalse(any(call['token'] or call['signed_in'] for call in self.calls))

    def test_the_build_mounts_the_pinned_store_for_the_fetch(self):
        reference = f'{STORE}@{self.digest}'
        self.containerfile(f'FROM {reference} AS package-store\n')
        self.assertEqual(self.run_script('build').returncode, 0)
        fetch = self.commands[1]
        self.assertEqual(fetch[fetch.index('--mount') + 1], f'type=image,source={reference},destination=/old-store')
        self.assertEqual(fetch[-3:], ['fetch', '/rpms', '/old-store/rpms'])

    def test_nothing_is_built_after_a_failed_fetch_and_nothing_is_left_to_push_after_a_failed_check(self):
        self.state['podman'] = {'package_store.py': dict(exit=1, err='PACKAGE_STORE_REFUSED no source has x')}
        self.refused('build', 'no source has x')
        self.assertEqual(self.verbs(), ['podman pull', 'podman run'])
        self.state['podman'] = {'locked_rpms.py': dict(exit=1, err='LOCKED_RPMS_REFUSED x')}
        self.refused('build', 'LOCKED_RPMS_REFUSED x')
        self.assertNotIn('skopeo copy', self.verbs())

    def test_push_adds_a_free_tag_to_the_private_release_package_and_reads_its_digest_back(self):
        result = self.run_script('push')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(f'PACKAGE_STORE_PUSHED {STORE}@{self.digest}\nPACKAGE_STORE_TAG {self.tag.split(":")[1]}\n', result.stdout)
        self.assertEqual([command for command in self.commands if command[0] == 'gh'], [PACKAGE_API, PACKAGE_API])
        copy, = [command for command in self.commands if command[:2] == ['skopeo', 'copy']]
        self.assertEqual(copy, ['skopeo', 'copy', '--preserve-digests', '--dest-authfile', str(self.auth),
                                f'oci:{self.checkout}/.work/package-store/image:store', f'docker://{self.tag}'])
        inspect = ['skopeo', 'inspect', '--raw', '--authfile', str(self.auth), f'docker://{self.tag}']
        index = self.commands.index(copy)
        self.assertEqual(self.commands[index - 1:index + 2], [inspect, copy, inspect])

    def test_push_refuses_package_404_even_when_the_registry_has_the_tag(self):
        self.state.update(package=[ABSENT, PRIVATE], tag=dict(out='{}'))
        result = self.run_script('push')
        self.assertNotIn('skopeo copy', self.verbs())
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertIn('HTTP 404', result.stderr)
        self.assertEqual(self.commands, [PACKAGE_API])

    def test_every_answer_but_a_free_tag_in_a_private_package_stops_before_the_push(self):
        unknown = 'cannot tell whether'
        cases = (
            ('an existing tag', dict(tag=dict(out='{}')), 'exists already and is never overwritten'),
            ('a tag query that failed', dict(tag=dict(exit=1, err='unexpected status 503')), unknown),
            ('an unknown package name', dict(tag=dict(exit=1, err=self.tag_error('name unknown'))), unknown),
            ('a denied tag query', dict(tag=dict(exit=1, err=self.tag_error('denied: denied'))), unknown),
            ('an empty answer', dict(tag=dict(exit=1)), unknown),
            ('an ambiguous error', dict(tag=dict(exit=1, err=self.tag_error('denied: manifest unknown'))), unknown),
            ('a failed sign-in', dict(login=False), 'the job token cannot sign in to ghcr.io'),
            ('a public package', dict(package=[PUBLIC]), 'is not private'),
            ('a package query without rights', dict(package=[dict(exit=1, err='gh: Forbidden (HTTP 403)')]), unknown),
            ('a package query that failed', dict(package=[dict(exit=1, err='gh: Bad gateway (HTTP 502)')]), unknown),
            ('a package query without a network', dict(package=[dict(exit=1, err='error connecting to api.github.com')]), unknown),
        )
        good = dict(self.state)
        for name, changes, word in cases:
            with self.subTest(name):
                self.state = good | changes
                self.refused('push', '::error title=Package store::', word)
                self.assertNotIn('skopeo copy', self.verbs())

    def test_a_push_that_failed_or_came_out_otherwise_is_never_reported_as_the_store(self):
        good = dict(self.state)
        for name, changes, word in (('a failed push', dict(copy=dict(exit=1, err='denied')), 'denied'),
                                    ('another digest', dict(registry_manifest='{}'), 'the checked image is ' + self.digest),
                                    ('a package that became public', dict(package=[PRIVATE, PUBLIC]), 'is not private')):
            with self.subTest(name):
                self.state = good | changes
                self.refused('push', word)

    def test_only_the_stores_own_job_on_a_branch_of_this_repository_pushes(self):
        for change in (dict(GITHUB_REF='refs/tags/v1'), dict(GITHUB_REPOSITORY='someone/AresOS'), dict(GITHUB_EVENT_NAME='push'),
                       dict(GITHUB_JOB='check-build')):
            with self.subTest(change):
                self.refused('push', 'only the package-store job', **change)
                self.assertEqual(self.commands, [])
        self.refused('push', 'current release branch', GITHUB_REF='refs/heads/pkg/375-release-30')
        self.assertEqual(self.commands, [])

    def test_the_sign_out_step_removes_what_a_killed_step_left(self):
        self.auth.parent.mkdir()
        self.auth.write_text('left by a killed push')
        for _ in range(2):
            self.assertEqual(self.run_script('sign-out').returncode, 0)
        self.assertEqual(self.run_script('other').returncode, 2)


READ = {'contents': 'read', 'packages': 'read', 'actions': 'read'}
PUBLISH = {'contents': 'read', 'packages': 'write', 'id-token': 'write', 'actions': 'read'}


class WorkflowTest(unittest.TestCase):
    """The one new job that can write packages: what starts it, what it holds, and that nothing else changed."""

    CHOICE = {'inputs.check_build': 'package-store'}
    BRANCHES = ('main', 'pkg/368b-package-store', 'pkg/some-java-renewal')
    RELEASE_BRANCHES = ('pkg/13-keyboard-layout', 'pkg/16-staged-release', 'pkg/27-first-update-release', 'pkg/42-release-28',
                        'pkg/331-release-29', 'pkg/375-release-30')
    PERMISSIONS = {
        'checks-authorize': READ, 'regressions': READ, 'model': {'contents': 'read'}, 'check-build': READ,
        'toolchain-cache': {'contents': 'read', 'actions': 'read'},
        'package-store': {'contents': 'read', 'packages': 'write'},
        'mod-store': {'contents': 'read', 'packages': 'write'},
        'release-publish': PUBLISH, 'release-authorize': READ, 'release-dry-run': READ, 'release-rehearsal': READ,
        'rehearsal': READ,
    }

    def started(self, mode='', **world):
        world = {'needs.checks-authorize.result': 'skipped', 'needs.release-authorize.result': 'skipped'} | world
        return {name for name, job in WORKFLOW['jobs'].items() if condition(job['if'], mode=mode, **world)}

    def test_every_job_keeps_its_permissions_and_the_store_job_is_the_only_new_writer(self):
        self.assertEqual(WORKFLOW['permissions'], {'contents': 'read'})
        self.assertEqual({name: job['permissions'] for name, job in WORKFLOW['jobs'].items()}, self.PERMISSIONS)

    def test_the_choice_starts_exactly_the_store_job_and_only_alone(self):
        inputs = WORKFLOW['on']['workflow_dispatch']['inputs']
        self.assertIn('package-store', inputs['check_build']['options'])
        for branch in self.BRANCHES:
            with self.subTest(branch=branch):
                self.assertEqual(self.started(**self.CHOICE, **{'github.ref_name': branch}), {'package-store'})
            # Every other input of the workflow, read from its own list: a new input must be added to the condition.
            for name in set(inputs) - {'check_build'}:
                kind = inputs[name]['type']
                for value in {'boolean': [True], 'string': ['123'], 'choice': inputs[name].get('options', [])[1:]}[kind]:
                    with self.subTest(branch=branch, input=name, value=value):
                        world = {'github.ref_name': branch, **self.CHOICE}
                        mode = value if name == 'rehearsal' else ''
                        other = {} if name == 'rehearsal' else {f'inputs.{name}': value}
                        self.assertEqual(self.started(mode, **world, **other), set())

    def test_tags_forks_other_events_and_release_branches_start_nothing(self):
        for branch in self.BRANCHES:
            for context in ({'github.ref': 'refs/tags/' + branch}, {'github.ref': 'refs/pull/1/merge'},
                            {'github.repository': 'someone/AresOS'}, {'github.event_name': 'push'}):
                with self.subTest(branch=branch, context=context):
                    self.assertEqual(self.started(**self.CHOICE, **{'github.ref_name': branch}, **context), set())
        releases = {job['if'] for name, job in WORKFLOW['jobs'].items() if name.startswith('release-') or name == 'image'}
        named = set(re.findall(r"github\.ref(?:_name)? == '(?:refs/heads/)?([^']+)'", ' '.join(releases)))
        self.assertLessEqual(named, set(self.RELEASE_BRANCHES))
        for branch in self.RELEASE_BRANCHES:
            with self.subTest(branch=branch):
                self.assertEqual(self.started(**self.CHOICE, **{'github.ref_name': branch}), set())

    def test_no_other_choice_starts_the_store_job(self):
        options = WORKFLOW['on']['workflow_dispatch']['inputs']['check_build']['options']
        for option in set(options) - {'package-store'}:
            self.assertNotIn('package-store', self.started(**{'github.ref_name': 'main', 'inputs.check_build': option}))

    def test_only_the_pull_and_the_push_step_get_the_job_token(self):
        job = WORKFLOW['jobs']['package-store']
        steps = job['steps']
        self.assertEqual([step['uses'] for step in steps if 'uses' in step],
                         ['actions/checkout@11d5960a326750d5838078e36cf38b85af677262'])
        self.assertEqual(steps[0]['with'], {'persist-credentials': 'false'})
        scripts = {step['run'].split()[-1]: step for step in steps if 'package-store.sh' in step.get('run', '')}
        self.assertEqual(list(scripts), ['pull', 'build', 'push', 'sign-out'])
        self.assertEqual([step for step in steps if 'env' in step], [scripts['pull'], scripts['push']])
        for name in ('pull', 'push'):
            self.assertEqual(scripts[name]['env'], {'GH_TOKEN': '${{ secrets.GITHUB_TOKEN }}'})
        self.assertNotIn('env', job)
        text = json.dumps(job)
        self.assertEqual((text.count('secrets.'), text.count('github.token'), text.count('${{')), (2, 0, 2))
        self.assertEqual([step.get('if') for step in steps], [None] * (len(steps) - 1) + ['always()'])
        self.assertEqual(steps[-1], scripts['sign-out'])
        self.assertFalse([step for step in steps if 'continue-on-error' in step])
        for name, other in WORKFLOW['jobs'].items():
            if name != 'package-store':
                self.assertNotIn('package-store.sh push', json.dumps(other))

    def test_the_run_is_not_called_a_run_that_publishes_nothing(self):
        from test_release28 import inputs, run_name
        world = inputs() | {'github.ref_name': 'main', 'inputs.check_build': 'package-store'}
        self.assertEqual(run_name(world), 'Package store fill (pushes the locked Fedora RPMs, no AresOS image)')

    def test_the_build_modes_pull_in_their_own_read_only_step_before_the_build(self):
        job = WORKFLOW['jobs']['check-build']
        self.assertNotIn('env', job)
        steps = job['steps']
        pull, = [step for step in steps if 'pull-package-store.sh' in step.get('run', '')]
        self.assertEqual(pull['run'], 'bash os/ci/pull-package-store.sh')
        self.assertEqual(pull['env'], {'GH_TOKEN': '${{ secrets.GITHUB_TOKEN }}'})
        self.assertNotIn('continue-on-error', pull)
        build, = [step for step in steps if 'check-build.sh "$CHECK_BUILD_MODE"' in step.get('run', '')]
        self.assertEqual(build['env'], {'CHECK_BUILD_MODE': '${{ inputs.check_build }}'})
        self.assertEqual(steps.index(pull) + 1, steps.index(build))
        for mode in WORKFLOW['on']['workflow_dispatch']['inputs']['check_build']['options']:
            with self.subTest(mode=mode):
                self.assertEqual(condition(pull['if'], **{'inputs.check_build': mode}),
                                 mode in {'build', 'bench', 'control', 'deskflow'})
        for name, other in WORKFLOW['jobs'].items():
            if name not in ('check-build', 'release-publish', 'release-dry-run'):
                self.assertNotIn('pull-package-store.sh', json.dumps(other))


if __name__ == '__main__':
    unittest.main()
