"""Package 367: the signed tool mirror. What a laptop can check without apt.

The hosted fill job shows apt's side (its proof and its negative proof). These tests hold the pure-Python
checks (the readers, the manifest, the pins, the artifact choice), the route rule of install-tools.sh with
stand-ins for apt, and the workflows' shape: who fetches, who uploads, who holds the token.
"""
import datetime
import hashlib
import io
import itertools
import json
import lzma
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import unittest
import warnings
import zipfile
from unittest.mock import patch

import yaml

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'os/ci'))
import toolchain_mirror as tm

WORKFLOW = yaml.load((ROOT / '.github/workflows/os-image.yml').read_text(), Loader=yaml.BaseLoader)
RENEWAL = yaml.load((ROOT / '.github/workflows/tool-mirror.yml').read_text(), Loader=yaml.BaseLoader)
FETCH_STEP = {'name': 'Fetch the signed tool mirror (never fails the job)', 'continue-on-error': 'true',
              'timeout-minutes': '5', 'env': {'GH_TOKEN': '${{ secrets.GITHUB_TOKEN }}'},
              'run': 'python3 -B os/ci/toolchain_mirror.py fetch .work/toolchain-fetch'}
INSTALL_JOBS = ('check-build', 'image', 'release-27', 'release-28', 'release-28-dry-run',
                'release-29', 'release-29-dry-run', 'release-29-rehearsal', 'switch', 'rehearsal')
SUITES = ['noble', 'noble-updates', 'noble-security']
COMPONENTS = ['main', 'universe', 'restricted', 'multiverse']
DEB = 'pool/universe/p/podman/podman_1+ds1_amd64.deb'
CLOSURE_DEB = 'pool/universe/t/tool-helper/tool-helper_1_amd64.deb'
CLOSURE_BYTES = b'the tool dependency'
RUNNER_DEB = 'pool/universe/r/runner-helper/runner-helper_1_amd64.deb'
RUNNER_BYTES = b'the runner dependency'
NOW = datetime.datetime(2026, 12, 1, tzinfo=datetime.timezone.utc)
sha = lambda data: hashlib.sha256(data).hexdigest()


def synthetic(root):
    """A made-up snapshot as one network install leaves it (apt's lists, its archives, the source files) and the
    compressed indexes the snapshot publishes beside the uncompressed ones, as the fill downloads them.

    Returns the toolchain.json bytes that pin it and the three InRelease texts.
    """
    lists, archives, source, indexes = root / 'lists', root / 'archives', root / 'source', root / 'indexes'
    for directory in (lists, archives / 'partial', source / 'edk2-1'):
        directory.mkdir(parents=True)
    deb, dsc, orig = b'the podman package', b'the source descriptor', b'the source tarball'
    pins, inrelease = {}, {}
    for suite in SUITES:
        entries = {}
        for component in COMPONENTS:
            text = ''
            if (suite, component) == ('noble-updates', 'universe'):
                text = (f'Package: podman\nVersion: 1\nDepends: tool-helper\nFilename: {DEB}\nSize: {len(deb)}\nSHA256: {sha(deb)}\n\n'
                        f'Package: tool-helper\nVersion: 1\nFilename: {CLOSURE_DEB}\n'
                        f'Size: {len(CLOSURE_BYTES)}\nSHA256: {sha(CLOSURE_BYTES)}\n\n'
                        f'Package: runner-helper\nVersion: 1\nFilename: {RUNNER_DEB}\n'
                        f'Size: {len(RUNNER_BYTES)}\nSHA256: {sha(RUNNER_BYTES)}\n\n')
            entries[f'{component}/binary-amd64/Packages'] = text.encode()
        text = ''
        if suite == 'noble-updates':
            text = (f'Package: edk2\nDirectory: pool/main/e/edk2\nChecksums-Sha256:\n {sha(dsc)} {len(dsc)} edk2_1.dsc\n'
                    f' {sha(orig)} {len(orig)} edk2_1.orig.tar.xz\nFiles:\n 0 1 edk2_1.dsc\n\n')
        entries['main/source/Sources'] = text.encode()
        # Like Ubuntu's, each InRelease names every index uncompressed and as .xz; apt's lists hold it uncompressed.
        compressed = {path + '.xz': lzma.compress(data, format=lzma.FORMAT_XZ) for path, data in entries.items()}
        inrelease[suite] = ('-----BEGIN PGP SIGNED MESSAGE-----\nHash: SHA512\n\nOrigin: Ubuntu\nSuite: ' + suite
                            + '\nMD5Sum:\n 0 0 main/binary-amd64/Packages\nSHA256:\n'
                            + ''.join(f' {sha(data)} {len(data)} {path}\n' for path, data in sorted({**entries, **compressed}.items()))
                            + 'Acquire-By-Hash: yes\n-----BEGIN PGP SIGNATURE-----\nmade up\n-----END PGP SIGNATURE-----\n')
        pins[suite] = sha(inrelease[suite].encode())
        (lists / f'example.invalid_ubuntu_dists_{suite}_InRelease').write_text(inrelease[suite])
        for path, data in entries.items():
            (lists / f"example.invalid_ubuntu_dists_{suite}_{path.replace('/', '_')}").write_bytes(data)
        for path, data in compressed.items():
            (indexes / 'dists' / suite / path).parent.mkdir(parents=True, exist_ok=True)
            (indexes / 'dists' / suite / path).write_bytes(data)
    (archives / 'podman_1+ds1_amd64.deb').write_bytes(deb)
    (archives / 'lock').write_bytes(b'')
    (source / 'edk2_1.dsc').write_bytes(dsc)
    (source / 'edk2_1.orig.tar.xz').write_bytes(orig)
    (source / 'edk2-1' / 'unpacked.c').write_bytes(b'not a source file of the mirror')
    config = dict(snapshot='test', repository='https://example.invalid/ubuntu/', suites=SUITES, components=COMPONENTS,
                  source_components=['main'], inrelease_sha256=pins, packages={'podman': '1', 'ovmf': '1'})
    return (json.dumps(config, indent=1) + '\n').encode(), inrelease


class World(unittest.TestCase):
    """A temporary directory with the made-up snapshot, its config and one mirror built from it."""

    def setUp(self):
        self.root = pathlib.Path(tempfile.mkdtemp(dir=ROOT / 'os/tests'))
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)
        self.config_bytes, self.inrelease = synthetic(self.root)
        (self.root / 'toolchain.json').write_bytes(self.config_bytes)
        self.config, self.config_sha = tm.load_config(self.root / 'toolchain.json')
        self.mirror = self.root / 'mirror'
        tm.build(self.root / 'lists', [self.root / 'archives'], self.root / 'source', self.root / 'indexes', self.mirror,
                 self.config, self.config_sha, dict(run_id='1'))

    def zipped(self, mirror, name, compression=zipfile.ZIP_DEFLATED):
        """The artifact zip of a mirror, as the upload action makes it: one tar at its root."""
        tar = self.root / f'{name}.tar'
        tm.pack(mirror, tar)
        with zipfile.ZipFile(self.root / name, 'w', compression) as archive:
            archive.write(tar, tm.TAR_MEMBER)
            archive.writestr('decoy.sh', 'never read')
        return self.root / name

    def fetched(self, *zips, outcome=None):
        directory = self.root / 'fetched'
        directory.mkdir()
        for index, path in enumerate(zips, 1):
            shutil.copyfile(path, directory / f'candidate-{index}.zip')
        outcome = outcome or dict(status='found', name='n', listed=len(zips), dropped=[], candidates=[
            dict(artifact=100 + index, run=7, created_at='2026-11-30T00:00:00Z', days_left=2.5) for index in range(len(zips))])
        (directory / 'outcome.json').write_text(json.dumps(outcome))
        return directory


class NameAndSourcesTest(unittest.TestCase):
    def test_the_name_is_the_format_and_the_hash_of_toolchain_json(self):
        raw = (ROOT / 'os/ci/toolchain.json').read_bytes()
        config, config_sha = tm.load_config()
        self.assertEqual(tm.FORMAT, 3)
        self.assertEqual(tm.artifact_name(config_sha), f'toolchain-mirror-v3-{sha(raw)}')
        self.assertNotEqual(tm.artifact_name(sha(raw + b' ')), tm.artifact_name(config_sha))
        # The real pins: one per suite, and the source index of main only (design 6 and 7).
        self.assertEqual(sorted(config['inrelease_sha256']), sorted(config['suites']))
        self.assertEqual(config['source_components'], ['main'])

    def test_both_routes_fetch_only_packages_and_sources_and_stay_signed(self):
        config, _ = tm.load_config()
        for mirror in (None, '/home/runner/work/a/a/.work/toolchain-mirror'):
            lines = tm.sources_list(config, mirror).splitlines()
            self.assertEqual(len(lines), 2 * len(config['suites']))
            for line, suite in zip(lines, [s for s in config['suites'] for _ in range(2)]):
                kind, options, uri, listed_suite, components = re.fullmatch(r'(deb|deb-src) \[([^\]]*)\] (\S+) (\S+) (.*)', line).groups()
                components = components.split()
                wanted = {'deb': ('Packages', config['components']), 'deb-src': ('Sources', ['main'])}[kind]
                # arch=amd64 on both routes and both kinds: a foreign architecture of a later runner image asks
                # for no index the mirror lacks (review 1, N8).
                expected = ([f'signed-by={tm.KEYRING}', 'check-valid-until=no', f'target={wanted[0]}', 'arch=amd64']
                            + (['by-hash=no'] if mirror else []))
                self.assertEqual((options.split(), listed_suite, components), (expected, suite, wanted[1]))
                self.assertEqual(uri, f'file:{mirror}/' if mirror else config['repository'])
        for unsafe in ('relative/mirror', '/with space/mirror', '/a/../b', '/a/[x]'):
            with self.subTest(unsafe=unsafe), self.assertRaises(tm.Refused):
                tm.sources_list(config, unsafe)

    def test_no_route_can_switch_apts_checks_off_and_every_update_must_be_complete(self):
        script = (ROOT / 'os/ci/install-tools.sh').read_text()
        for text in (script, (ROOT / 'os/ci/toolchain_mirror.py').read_text(), (ROOT / 'os/ci/toolchain-fill.sh').read_text()):
            code = '\n'.join(line for line in text.splitlines() if not line.lstrip().startswith('#'))
            for word in ('trusted=yes', 'allow-insecure', 'allow-unauthenticated', 'allow-weak', 'AllowUnauthenticated',
                         'AllowInsecureRepositories', 'actions/cache'):
                self.assertNotIn(word.lower(), code.lower())
        updates = [line for line in script.splitlines() if re.search(r'apt-get "\$\{options\[@\]\}" update', line)]
        self.assertEqual(len(updates), 2)
        for line in updates:
            self.assertIn(' update --error-on=any', line)
        # Each route and each proof starts from apt state that does not exist yet, with archives of its own.
        self.assertIn('if [[ -e $state ]]; then echo "apt state $state exists already" >&2; exit 2; fi', script)
        self.assertIn('-o "Dir::Cache::archives=$state/cache/archives/"', script)


class ManifestTest(World):
    def test_a_good_copy_passes_and_each_kind_of_damage_is_refused(self):
        manifest = tm.verify_manifest(self.mirror, self.config_sha)
        self.assertEqual(len(manifest['files']), 3 + 3 * 4 + 3 + 3)
        self.assertIn(DEB, [entry['path'] for entry in manifest['files']])
        packages = self.mirror / 'dists/noble-updates/universe/binary-amd64/Packages.xz'
        damage = {
            'missing': lambda: (self.mirror / DEB).unlink(),
            'another size': lambda: (self.mirror / DEB).write_bytes(b'longer than the package was before'),
            'another sha256': lambda: tm.flip(packages),
            'not in the manifest': lambda: (self.mirror / 'pool/extra.deb').write_bytes(b'x'),
            'neither a regular file': lambda: (self.mirror / 'pool/link').symlink_to('/etc/passwd'),
            'another toolchain.json': None,
        }
        for reason, change in damage.items():
            copy = self.root / reason.replace(' ', '-')
            shutil.copytree(self.mirror, copy)
            with self.subTest(reason=reason), patch.object(self, 'mirror', copy):
                if change:
                    packages = self.mirror / 'dists/noble-updates/universe/binary-amd64/Packages.xz'
                    change()
                with self.assertRaisesRegex(tm.Refused, reason):
                    tm.verify_manifest(copy, self.config_sha if change else 'f' * 64)

    def test_the_manifests_own_shape_is_checked(self):
        good = json.loads((self.mirror / 'manifest.json').read_text())
        for change in (dict(format=tm.FORMAT + 1), dict(format=1), dict(format=True), dict(files=[]), dict(files='x'),
                       dict(files=good['files'] + [good['files'][0]]),
                       dict(files=[dict(good['files'][0], path='../x')]),
                       dict(files=[dict(good['files'][0], size='1')]),
                       dict(files=[dict(good['files'][0], extra=1)])):
            (self.mirror / 'manifest.json').write_text(json.dumps(dict(good, **change)))
            with self.subTest(change=str(change)[:60]), self.assertRaises(tm.Refused):
                tm.verify_manifest(self.mirror, self.config_sha)
        (self.mirror / 'manifest.json').write_text('[')
        with self.assertRaisesRegex(tm.Refused, 'no readable manifest'):
            tm.verify_manifest(self.mirror, self.config_sha)


class ReadersTest(World):
    def tar(self, members, mode='w'):
        path = self.root / 'made.tar'
        with tarfile.open(path, mode, format=tarfile.PAX_FORMAT) as archive:
            for name, kind, data in members:
                info = tarfile.TarInfo(name)
                info.type, info.linkname = kind, 'pool/a' if kind in (tarfile.SYMTYPE, tarfile.LNKTYPE) else ''
                info.size = len(data) if kind == tarfile.REGTYPE else 0
                archive.addfile(info, io.BytesIO(data) if kind == tarfile.REGTYPE else None)
        return path

    def test_a_packed_mirror_unpacks_to_the_same_files_with_our_modes(self):
        tar = self.root / 'mirror.tar'
        tm.pack(self.mirror, tar)
        tm.unpack_tar(tar, self.root / 'out')
        self.assertEqual(tm.tree_files(self.root / 'out'), tm.tree_files(self.mirror))
        tm.verify_manifest(self.root / 'out', self.config_sha)
        self.assertEqual({oct(os.stat(self.root / 'out' / path).st_mode & 0o777) for path in tm.tree_files(self.root / 'out')}, {'0o644'})
        again = self.root / 'again.tar'
        self.assertEqual(tm.pack(self.root / 'out', again), tm.sha256_file(tar))

    def test_the_tar_reader_refuses_everything_but_plain_files_in_its_three_places(self):
        regular, cases = tarfile.REGTYPE, {
            'parent': [('pool/../../x', tarfile.REGTYPE, b'x')], 'dot dot first': [('../x', tarfile.REGTYPE, b'x')],
            'absolute': [('/etc/x', tarfile.REGTYPE, b'x')], 'symlink': [('pool/link', tarfile.SYMTYPE, b'')],
            'hard link': [('pool/a', tarfile.REGTYPE, b'x'), ('pool/b', tarfile.LNKTYPE, b'')],
            'fifo': [('pool/f', tarfile.FIFOTYPE, b'')], 'device': [('pool/d', tarfile.CHRTYPE, b'')],
            'duplicate': [('pool/a', tarfile.REGTYPE, b'x'), ('pool/a', tarfile.REGTYPE, b'y')],
            'outside': [('etc/passwd', tarfile.REGTYPE, b'x')], 'a root as a file': [('dists', tarfile.REGTYPE, b'x')],
            'under the manifest': [('manifest.json/x', tarfile.REGTYPE, b'x')],
            'manifest as a directory': [('manifest.json', tarfile.DIRTYPE, b'')],
            'file under a file': [('pool/a', tarfile.REGTYPE, b'x'), ('pool/a/b', tarfile.REGTYPE, b'y')],
            'odd characters': [('pool/a b', tarfile.REGTYPE, b'x')], 'newline': [('pool/a\nb', tarfile.REGTYPE, b'x')],
        }
        for reason, members in cases.items():
            with self.subTest(reason=reason):
                shutil.rmtree(self.root / 'out', ignore_errors=True)
                with self.assertRaises(tm.Refused):
                    tm.unpack_tar(self.tar(members), self.root / 'out')
                self.assertFalse((self.root / 'x').exists())
                self.assertEqual([path for path in (self.root / 'out').rglob('*') if path.is_symlink()], [])
        plain = [('pool/a', regular, b'four'), ('pool/b', regular, b'four'), ('dists/s/InRelease', regular, b'x')]
        for limit, value in (('MAX_FILE', 3), ('MAX_TOTAL', 7), ('MAX_MEMBERS', 2)):
            with self.subTest(limit=limit), patch.object(tm, limit, value):
                shutil.rmtree(self.root / 'out', ignore_errors=True)
                with self.assertRaises(tm.Refused):
                    tm.unpack_tar(self.tar(plain), self.root / 'out')
        shutil.rmtree(self.root / 'out')
        with self.assertRaisesRegex(tm.Refused, 'unreadable tar'):
            tm.unpack_tar(self.tar(plain, 'w:gz'), self.root / 'out')
        shutil.rmtree(self.root / 'out')
        tm.unpack_tar(self.tar(plain), self.root / 'out')
        # Never into a directory that is already there.
        with self.assertRaises(FileExistsError):
            tm.unpack_tar(self.tar(plain), self.root / 'out')

    def test_the_zip_read_takes_the_one_expected_member_with_a_cap(self):
        good = self.zipped(self.mirror, 'good.zip')
        digest = tm.read_zip_member(good, self.root / 'read.tar')
        self.assertEqual(digest, tm.sha256_file(self.root / 'good.zip.tar')[0])
        self.assertEqual(sorted(path.name for path in self.root.glob('decoy*')), [])
        with patch.object(tm, 'MAX_TOTAL', 100), self.assertRaisesRegex(tm.Refused, 'larger than'):
            tm.read_zip_member(good, self.root / 'capped.tar')
        cases = {'other.zip': ['another.tar'], 'nested.zip': ['dir/' + tm.TAR_MEMBER], 'twice.zip': [tm.TAR_MEMBER] * 2}
        for name, members in cases.items():
            with zipfile.ZipFile(self.root / name, 'w') as archive, warnings.catch_warnings():
                warnings.simplefilter('ignore')
                for member in members:
                    archive.writestr(member, b'x')
            with self.subTest(name=name), self.assertRaisesRegex(tm.Refused, 'holds [02] members'):
                tm.read_zip_member(self.root / name, self.root / f'{name}.tar')
        (self.root / 'broken.zip').write_bytes(good.read_bytes()[:200])
        stored = self.zipped(self.mirror, 'stored.zip', zipfile.ZIP_STORED).read_bytes()
        self.assertIn(b'the podman package', stored)
        (self.root / 'crc.zip').write_bytes(stored.replace(b'the podman package', b'the padman package'))
        for name in ('broken.zip', 'crc.zip', 'absent.zip'):
            with self.subTest(name=name), self.assertRaisesRegex(tm.Refused, 'unreadable zip'):
                tm.read_zip_member(self.root / name, self.root / f'{name}.tar')


class PinsTest(World):
    def test_a_mirror_must_hold_the_three_pinned_files(self):
        lines = tm.check_pins(tm.mirror_inrelease(self.mirror, self.config), self.config, 'mirror')
        self.assertEqual(len(lines), 3)
        self.assertTrue(all(line.endswith(' ok') and 'pinned=' in line and 'found=' in line for line in lines))
        target = self.mirror / 'dists/noble-updates/InRelease'
        for change in (lambda: tm.flip(target), lambda: target.write_text(self.inrelease['noble']), target.unlink):
            change()
            with self.assertRaisesRegex(tm.Refused, 'InRelease of noble-updates is not the pinned file') as caught:
                tm.check_pins(tm.mirror_inrelease(self.mirror, self.config), self.config, 'mirror')
            self.assertEqual([line.rsplit(' ', 1)[1] for line in caught.exception.lines], ['ok', 'MISMATCH', 'ok'])

    def test_apts_lists_must_hold_exactly_the_three_pinned_inrelease_files(self):
        lists = self.root / 'lists'
        find = lambda: tm.check_pins(tm.lists_inrelease(lists, self.config), self.config, 'lists')
        self.assertEqual(len(find()), 3)
        name = 'example.invalid_ubuntu_dists_noble_InRelease'
        # Release and Release.gpg in place of InRelease: apt accepts that, the pins do not cover it.
        (lists / name).rename(lists / name.replace('InRelease', 'Release'))
        (lists / name.replace('InRelease', 'Release.gpg')).write_text('signature')
        with self.assertRaisesRegex(tm.Refused, 'only InRelease is pinned'):
            find()
        (lists / name.replace('InRelease', 'Release.gpg')).unlink()
        with self.assertRaisesRegex(tm.Refused, 'only InRelease is pinned'):
            find()
        (lists / name.replace('InRelease', 'Release')).rename(lists / name)
        (lists / 'other.invalid_dists_noble_InRelease').write_text(self.inrelease['noble'])
        with self.assertRaisesRegex(tm.Refused, '2 InRelease files for noble'):
            find()
        (lists / 'other.invalid_dists_noble_InRelease').rename(lists / 'other.invalid_dists_oracular_InRelease')
        with self.assertRaisesRegex(tm.Refused, 'no suite of toolchain.json names'):
            find()
        (lists / 'other.invalid_dists_oracular_InRelease').unlink()
        (lists / name).write_text(self.inrelease['noble'] + '\n')
        with self.assertRaisesRegex(tm.Refused, 'InRelease of noble is not the pinned file'):
            find()
        (lists / name).unlink()
        with self.assertRaisesRegex(tm.Refused, '0 InRelease files for noble'):
            find()


def artifact(number, created, run=7, **changes):
    item = dict(id=number, name='the-name', expired=False, created_at=created, expires_at='2026-12-03T00:00:00Z',
                size_in_bytes=10, workflow_run=dict(id=run, repository_id=1, head_repository_id=1))
    for key, value in changes.items():
        if key in ('repository_id', 'head_repository_id'):
            item['workflow_run'][key] = value
        else:
            item[key] = value
    return item


def run_record(**changes):
    return dict(dict(path='.github/workflows/os-image.yml', event='workflow_dispatch', repository=dict(id=1),
                     head_repository=dict(id=1), head_branch='main', head_sha='a' * 40), **changes)


class FakeApi:
    def __init__(self, artifacts, runs=None, fail=None):
        self.artifacts, self.runs, self.fail, self.calls = artifacts, runs or {7: run_record()}, fail, []

    def __call__(self, path, target=None):
        self.calls.append(path)
        if self.fail and self.fail in path:
            raise tm.Refused(f'GET {path} failed: HTTP 502')
        if match := re.fullmatch(r'repos/o/r/actions/artifacts\?name=the-name&per_page=100&page=(\d+)', path):
            start = 100 * (int(match[1]) - 1)
            return json.dumps(dict(artifacts=self.artifacts[start:start + 100])).encode()
        if match := re.fullmatch(r'repos/o/r/actions/runs/(\d+)', path):
            return json.dumps(self.runs[int(match[1])]).encode()
        match = re.fullmatch(r'repos/o/r/actions/artifacts/(\d+)/zip', path)
        pathlib.Path(target).write_bytes(b'zip of %d' % int(match[1]))


class FetchTest(unittest.TestCase):
    def setUp(self):
        self.root = pathlib.Path(tempfile.mkdtemp(dir=ROOT / 'os/tests'))
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)

    def fetch(self, api):
        return tm.fetch(self.root / 'fetched', 'the-name', 'o/r', 1, get=api, now=NOW)

    def test_the_newest_three_of_our_own_runs_are_downloaded_whatever_the_api_order(self):
        runs = {7: run_record(), 8: run_record(path='.github/workflows/tool-mirror.yml', event='schedule'),
                9: run_record(path='.github/workflows/mod.yml'), 10: run_record(event='pull_request'),
                11: run_record(head_repository=dict(id=2)), 12: run_record(path='.github/workflows/os-image.yml@refs/heads/x')}
        api = FakeApi([
            artifact(1, '2026-11-28T00:00:00Z'), artifact(2, '2026-11-30T09:00:00Z', run=8),
            artifact(3, '2026-11-30T10:00:00Z', run=9), artifact(4, '2026-11-30T11:00:00Z', expired=True),
            artifact(5, '2026-11-30T12:00:00Z', head_repository_id=2), artifact(6, '2026-11-30T13:00:00Z', run=10),
            artifact(7, '2026-11-29T00:00:00Z'), artifact(8, '2026-11-30T14:00:00Z', run=11),
            artifact(9, '2026-11-27T00:00:00Z'), artifact(10, '2026-11-30T15:00:00Z', expires_at='2026-11-30T23:00:00Z'),
            artifact(11, '2026-11-30T16:00:00Z', name='the-name-2'), artifact(12, '2026-11-30T17:00:00Z', run=12),
            artifact(13, '2026-11-30T18:00:00Z', size_in_bytes=tm.MAX_TOTAL + 1),
            artifact(14, '2026-11-30T08:00:00Z', digest='sha256:' + 'f' * 64),
            artifact(15, '2026-11-30T07:00:00Z', digest='sha256:' + sha(b'zip of 15')),
        ], runs)
        outcome = self.fetch(api)
        self.assertEqual(outcome['status'], 'found')
        self.assertEqual([(row['file'], row['artifact'], row['workflow'], row['event']) for row in outcome['candidates']], [
            ('candidate-1.zip', 2, '.github/workflows/tool-mirror.yml', 'schedule'),
            ('candidate-2.zip', 15, '.github/workflows/os-image.yml', 'workflow_dispatch'),
            ('candidate-3.zip', 7, '.github/workflows/os-image.yml', 'workflow_dispatch')])
        self.assertEqual(outcome['candidates'][0]['days_left'], 2.0)
        self.assertEqual(sorted(path.name for path in (self.root / 'fetched').iterdir()),
                         ['candidate-1.zip', 'candidate-2.zip', 'candidate-3.zip'])
        self.assertEqual((self.root / 'fetched/candidate-2.zip').read_bytes(), b'zip of 15')
        reasons = {row['artifact']: row['reason'] for row in outcome['dropped']}
        self.assertEqual(sorted(reasons), [3, 4, 5, 6, 8, 10, 11, 12, 13, 14])
        self.assertIn('digest', reasons[14])
        self.assertIn("workflow is '.github/workflows/mod.yml'", reasons[3])
        self.assertIn("event is 'pull_request'", reasons[6])
        for fork in (5, 8):
            self.assertIn("another repository's", reasons[fork])
        # GET calls only, to the three reviewed endpoints; nothing older than the third candidate is touched.
        self.assertEqual([call for call in api.calls if '/zip' in call],
                         [f'repos/o/r/actions/artifacts/{number}/zip' for number in (2, 14, 15, 7)])
        self.assertEqual(sorted(call.rsplit('/', 1)[1] for call in api.calls if '/runs/' in call), ['10', '11', '12', '7', '8', '9'])

    def test_every_page_is_read_and_none_means_none(self):
        old = [artifact(number, '2026-11-01T00:00:00Z', expired=True) for number in range(1, 151)]
        api = FakeApi(old + [artifact(999, '2026-11-30T00:00:00Z')])
        outcome = self.fetch(api)
        self.assertEqual((outcome['listed'], [row['artifact'] for row in outcome['candidates']]), (151, [999]))
        self.assertEqual(len([call for call in api.calls if 'page=' in call]), 2)
        shutil.rmtree(self.root / 'fetched')
        outcome = self.fetch(FakeApi(old))
        self.assertEqual((outcome['status'], outcome['candidates'], len(outcome['dropped'])), ('none', [], 20))

    def test_a_failed_lookup_is_an_error_outcome_and_never_a_failed_step(self):
        environment = dict(GITHUB_REPOSITORY='o/r', GITHUB_REPOSITORY_ID='1')
        for fail in ('artifacts?', '/runs/', '/zip'):
            api = FakeApi([artifact(1, '2026-11-30T00:00:00Z')], fail=fail)
            shutil.rmtree(self.root / 'fetched', ignore_errors=True)
            # command_fetch calls fetch() with its default GET wrapper: stand in for that default.
            with self.subTest(fail=fail), patch.object(tm.fetch, '__defaults__', (api, NOW)), patch.dict(os.environ, environment), \
                    patch.object(tm, 'load_config', lambda: ({}, 'x')), patch.object(tm, 'artifact_name', lambda _: 'the-name'), \
                    patch('builtins.print') as printed:
                self.assertEqual(tm.command_fetch(self.root / 'fetched'), 0)
                outcome = json.loads((self.root / 'fetched/outcome.json').read_text())
                self.assertEqual((outcome['status'], outcome['candidates']), ('error', []))
                self.assertIn('HTTP 502', outcome['message'])
                self.assertIn('::warning title=Tool mirror lookup failed::', printed.call_args_list[0].args[0])
        with patch.dict(os.environ, dict(GITHUB_REPOSITORY='', GITHUB_REPOSITORY_ID='')):
            shutil.rmtree(self.root / 'fetched', ignore_errors=True)
            with patch('builtins.print'):
                self.assertEqual(tm.command_fetch(self.root / 'fetched'), 0)
            self.assertEqual(json.loads((self.root / 'fetched/outcome.json').read_text())['status'], 'error')

    def test_a_failed_later_download_keeps_the_candidates_already_downloaded(self):
        # Review 1, N3: only a failed first download makes the outcome an error (the test above).
        api = FakeApi([artifact(number, f'2026-11-30T0{number}:00:00Z') for number in (1, 2, 3, 4)])

        def get(path, target=None):
            if path.endswith('/artifacts/3/zip'):
                pathlib.Path(target).write_bytes(b'half a zip')
                raise tm.Refused(f'GET {path} failed: HTTP 502')
            return api(path, target)

        outcome = self.fetch(get)
        self.assertEqual((outcome['status'], [row['artifact'] for row in outcome['candidates']]), ('found', [4]))
        self.assertEqual(outcome['incomplete'], 'the download of artifact 3 failed: GET repos/o/r/actions/artifacts/3/zip failed: HTTP 502')
        self.assertEqual(outcome['dropped'], [dict(artifact=3, created_at='2026-11-30T03:00:00Z', reason=outcome['incomplete'])])
        # Nothing older is downloaded after the failure, and its partial zip is gone.
        self.assertEqual([call for call in api.calls if '/zip' in call], ['repos/o/r/actions/artifacts/4/zip'])
        self.assertEqual(sorted(path.name for path in (self.root / 'fetched').iterdir()), ['candidate-1.zip'])
        environment = dict(GITHUB_REPOSITORY='o/r', GITHUB_REPOSITORY_ID='1')
        shutil.rmtree(self.root / 'fetched')
        with patch.object(tm.fetch, '__defaults__', (get, NOW)), patch.dict(os.environ, environment), \
                patch.object(tm, 'load_config', lambda: ({}, 'x')), patch.object(tm, 'artifact_name', lambda _: 'the-name'), \
                patch('builtins.print') as printed:
            self.assertEqual(tm.command_fetch(self.root / 'fetched'), 0)
        self.assertIn('::warning title=Tool mirror download failed::the download of artifact 3 failed',
                      printed.call_args_list[-1].args[0])

    def test_a_failed_later_run_lookup_keeps_the_candidates_already_downloaded(self):
        # CodeRabbit on PR190: like a failed later download, a failed lookup of a later candidate's run keeps what
        # is already downloaded. Only a failed first lookup or download makes the outcome an error.
        api = FakeApi([artifact(4, '2026-11-30T04:00:00Z', run=7), artifact(3, '2026-11-30T03:00:00Z', run=8),
                       artifact(2, '2026-11-30T02:00:00Z', run=9)], fail='actions/runs/8')
        outcome = self.fetch(api)
        self.assertEqual((outcome['status'], [row['artifact'] for row in outcome['candidates']]), ('found', [4]))
        self.assertEqual(outcome['incomplete'], 'the lookup of run 8 failed: GET repos/o/r/actions/runs/8 failed: HTTP 502')
        self.assertEqual(outcome['dropped'], [dict(artifact=3, created_at='2026-11-30T03:00:00Z', reason=outcome['incomplete'])])
        # Nothing older is looked up or downloaded after the failure.
        self.assertNotIn('repos/o/r/actions/runs/9', api.calls)
        self.assertEqual([call for call in api.calls if '/zip' in call], ['repos/o/r/actions/artifacts/4/zip'])

    def test_a_failed_first_run_lookup_is_an_error(self):
        api = FakeApi([artifact(4, '2026-11-30T04:00:00Z', run=7)], fail='actions/runs/7')
        with self.assertRaises(tm.Refused):
            self.fetch(api)

    def test_renewal_is_due_below_half_of_the_one_retention_constant(self):
        self.assertTrue(tm.renewal_due(tm.RETENTION_DAYS / 2 - 0.01))
        self.assertFalse(tm.renewal_due(tm.RETENTION_DAYS / 2))
        self.assertFalse(tm.renewal_due(None))
        self.assertIn(tm.RETENTION_DAYS, range(1, 91))


class OpenTest(World):
    def open(self, fetched):
        return tm.open_mirror(fetched, self.root / 'opened', self.config, self.config_sha)

    def test_the_first_candidate_that_passes_every_check_wins(self):
        decoy = self.root / 'decoy'
        shutil.copytree(self.mirror, decoy)
        (decoy / DEB).write_bytes(b'the podman backdoor')
        other = self.root / 'other'
        shutil.copytree(self.mirror, other)
        (other / 'dists/noble/InRelease').write_text(self.inrelease['noble-updates'])
        (other / 'manifest.json').unlink()
        tm.write_manifest(other, self.config, self.config_sha, {})
        result = self.open(self.fetched(self.zipped(decoy, 'decoy.zip'), self.zipped(other, 'other.zip'),
                                        self.zipped(self.mirror, 'good.zip')))
        self.assertEqual(result['mirror'], str(self.root / 'opened'))
        self.assertEqual(result['artifact']['artifact'], 102)
        self.assertEqual(result['tar_sha256'], tm.sha256_file(self.root / 'good.zip.tar')[0])
        self.assertEqual([row['artifact'] for row in result['refused']], [100, 101])
        self.assertIn('another size than the manifest says', result['refused'][0]['reason'])
        self.assertIn('InRelease of noble is not the pinned file', result['refused'][1]['reason'])
        tm.verify_manifest(self.root / 'opened', self.config_sha)
        self.assertEqual(sorted(path.name for path in self.root.glob('opened*')), ['opened'])
        self.assertEqual(sorted(path.name for path in (self.root / 'fetched').glob('*.tar')), [])

    @unittest.skipIf(zipfile.lzma is None, 'needs the lzma module')
    def test_a_candidate_that_crashes_a_reader_is_refused_and_the_next_one_is_still_tried(self):
        # Review 1, S1: errors other than Refused, raised by crafted candidates, refuse only that candidate.
        lzma_zip = self.zipped(self.mirror, 'lzma.zip', zipfile.ZIP_LZMA)
        raw = bytearray(lzma_zip.read_bytes())
        with zipfile.ZipFile(lzma_zip) as archive:
            offset = archive.getinfo(tm.TAR_MEMBER).header_offset
        name_length, extra_length = int.from_bytes(raw[offset + 26:offset + 28], 'little'), int.from_bytes(raw[offset + 28:offset + 30], 'little')
        # The member's data: zip's 4-byte LZMA header and 5 property bytes, then the stream, which is garbled here.
        stream = offset + 30 + name_length + extra_length + 9
        raw[stream:stream + 64] = b'\xff' * 64
        lzma_zip.write_bytes(bytes(raw))
        # A manifest nested a million deep is 2 MB, under the manifest cap, and too deep for the JSON reader.
        deep = self.root / 'deep'
        shutil.copytree(self.mirror, deep)
        (deep / 'manifest.json').write_text('[' * 1_000_000 + ']' * 1_000_000)
        self.assertLess((deep / 'manifest.json').stat().st_size, tm.MAX_MANIFEST)
        result = self.open(self.fetched(lzma_zip, self.zipped(deep, 'deep.zip'), self.zipped(self.mirror, 'good.zip')))
        self.assertEqual((result['mirror'], result['artifact']['artifact']), (str(self.root / 'opened'), 102))
        self.assertEqual([row['artifact'] for row in result['refused']], [100, 101])
        self.assertRegex(result['refused'][0]['reason'], r'^LZMAError: ')
        self.assertRegex(result['refused'][1]['reason'], r'^RecursionError: ')
        tm.verify_manifest(self.root / 'opened', self.config_sha)
        # Neither crashed attempt is left on disk.
        self.assertEqual(sorted(path.name for path in self.root.glob('opened*')), ['opened'])
        self.assertEqual(sorted(path.name for path in (self.root / 'fetched').glob('*.tar')), [])

    def test_every_other_outcome_names_its_own_reason(self):
        self.assertEqual(self.open(self.root / 'nowhere')['reason'], 'the fetch step left no outcome')
        cases = {
            'the artifact lookup failed: Refused: GET x failed: HTTP 502': dict(status='error', message='Refused: GET x failed: HTTP 502', candidates=[]),
            "no mirror artifact named n can be used (4 listed; 1 dropped, the newest because it has expired)":
                dict(status='none', name='n', listed=4, candidates=[], dropped=[dict(artifact=1, reason='it has expired')]),
            'no mirror artifact named n can be used (0 listed)': dict(status='none', name='n', listed=0, candidates=[], dropped=[]),
            'the fetch step left no outcome': dict(candidates=[]),
        }
        for reason, outcome in cases.items():
            shutil.rmtree(self.root / 'fetched', ignore_errors=True)
            result = self.open(self.fetched(outcome=outcome))
            with self.subTest(reason=reason):
                self.assertEqual((result['mirror'], result['reason']), (None, reason))
        shutil.rmtree(self.root / 'fetched')
        (self.root / 'not-a.zip').write_bytes(b'not a zip')
        result = self.open(self.fetched(self.root / 'not-a.zip'))
        self.assertEqual(result['mirror'], None)
        self.assertRegex(result['reason'], r'^every candidate was refused: artifact 100: unreadable zip')
        self.assertFalse((self.root / 'opened').exists())
        # A later download failed (review 1, N3): the route line says the refused ones were not all there were.
        shutil.rmtree(self.root / 'fetched')
        failed = 'the download of artifact 101 failed: GET x failed: HTTP 502'
        result = self.open(self.fetched(self.root / 'not-a.zip', outcome=dict(
            status='found', name='n', listed=2, dropped=[dict(artifact=101, reason=failed)], incomplete=failed,
            candidates=[dict(artifact=100, run=7, created_at='2026-11-30T00:00:00Z', days_left=2.5)])))
        self.assertEqual(result['mirror'], None)
        self.assertRegex(result['reason'], r'^every downloaded candidate was refused \(the download of artifact 101 failed: '
                                           r'GET x failed: HTTP 502\): artifact 100: unreadable zip')


class MinimalStatusTest(unittest.TestCase):
    def test_only_the_base_stanzas_are_kept_byte_for_byte(self):
        essential = b'Package: base\r\nStatus: install ok installed\r\nPriority: optional\r\nEssential:\tyes  \r\nDescription: \xff\r\n continued\r\n'
        required = b'Package: required\nStatus: install ok installed\nEssential: no\nPriority: required\n'
        important = b'Package: important\nStatus: install ok triggers-pending\npRiOrItY: important'
        optional = b'Package: optional\nStatus: install ok installed\nPriority: optional\nDescription: detail\n Essential: yes\n'
        extra = b'Package: extra\nStatus: install ok installed\nPriority: extra\n'
        status = essential + b'\r\n' + optional + b'\n' + required + b'\n' + extra + b'\n' + important
        self.assertEqual(tm.minimal_status(status), (essential + b'\r\n' + required + b'\n' + important, 3, 2))
        self.assertEqual(tm.minimal_status(b''), (b'', 0, 0))

    def test_base_depends_on_optional_libraries_and_a_virtual_package(self):
        e2fsprogs = b'Package: e2fsprogs\r\nStatus: install ok installed\r\nPriority: required\r\nDepends: libext2fs2t64 (>= 1.47)\r\n\r\n'
        libext2fs = (b'Package: libext2fs2t64\nStatus: install ok installed\nPriority: optional\n'
                    b'Version: 1.47.0-2ubuntu0.1\nPre-Depends: libcom-err2:amd64\n\n')
        base = (b'Package: base\nStatus: install ok installed\nEssential: yes\nDepends: missing | virtual-tool:any (>= 1:2.0) | fallback,\n'
                b' explicit:native\n\n')
        provider = (b'Package: tool\nStatus: hold ok installed\nPriority: optional\nArchitecture: i386\n'
                    b'Multi-Arch: allowed\nProvides: virtual-tool (= 1:2.0-10)\n\n')
        old_provider = (b'Package: old-tool\nStatus: install ok installed\nMulti-Arch: allowed\n'
                        b'Provides: virtual-tool (= 1:2.0~rc1)\n\n')
        wrong_arch = b'Package: explicit\nStatus: install ok installed\nArchitecture: i386\nMulti-Arch: foreign\n\n'
        explicit = b'Package: explicit\nStatus: install ok installed\nArchitecture: amd64\n\n'
        libcom_err = b'Package: libcom-err2\nStatus: install ok installed\nArchitecture: amd64\n\n'
        missing = b'Package: missing\nStatus: deinstall ok config-files\n\n'
        fallback = b'Package: fallback\nStatus: install ok installed\n\n'
        unrelated = b'Package: unrelated\nStatus: install ok installed\nPriority: optional\n'
        status = (libcom_err + e2fsprogs + missing + libext2fs + base + old_provider + wrong_arch
                  + fallback + explicit + provider + unrelated)
        self.assertEqual(tm.minimal_status(status), (libcom_err + e2fsprogs + libext2fs + base + explicit + provider, 6, 5))

    def test_only_installed_packages_seed_the_base(self):
        # K1 (fix check) and linux-desktop's read: a removed `important` package that keeps its configuration files
        # still has its Priority and Depends in dpkg's status, and its dependency may be gone. apt ignores it, so must
        # the base. A package with triggers still to run counts as installed.
        removed = b'Package: old-important\nStatus: deinstall ok config-files\nPriority: important\nDepends: gone\n\n'
        half = b'Package: half\nStatus: install reinstreq half-installed\nEssential: yes\nDepends: gone\n\n'
        pending = b'Package: base\nStatus: install ok triggers-awaited\nEssential: yes\nDepends: lib\n\n'
        lib = b'Package: lib\nStatus: install ok triggers-pending\nPriority: optional\n'
        self.assertEqual(tm.minimal_status(removed + half + pending + lib), (pending + lib, 2, 2))

    def test_unsatisfied_dependency_group_names_the_package_and_group(self):
        status = (b'Package: base\nStatus: install ok installed\nEssential: yes\nPre-Depends: virtual-tool:any (>= 2) | missing\n\n'
                  b'Package: tool\nStatus: install ok installed\nMulti-Arch: foreign\nProvides: virtual-tool (= 3)\n\n'
                  b'Package: unversioned\nStatus: install ok installed\nMulti-Arch: allowed\nProvides: virtual-tool\n')
        with self.assertRaisesRegex(tm.Refused, r'base has unsatisfied Pre-Depends group: virtual-tool:any \(>= 2\) \| missing'):
            tm.minimal_status(status)

    def test_debian_versions_compare_epochs_tildes_and_numeric_revisions(self):
        for first, second in [('1.0-0~rc1', '1.0'), ('1.0~rc1', '1.0'), ('1.0a', '1.0+'),
                              ('1.0-2', '1.0-10'), ('9.0', '1:1.0')]:
            self.assertLess(tm.compare_versions(first, second), 0)
        self.assertEqual(tm.compare_versions('0:1.0-0', '1.0'), 0)


class FillTest(World):
    def test_the_mirror_is_laid_out_from_checked_indexes_by_hash(self):
        self.assertEqual(tm.tree_files(self.mirror), sorted(
            ['manifest.json', DEB, 'pool/main/e/edk2/edk2_1.dsc', 'pool/main/e/edk2/edk2_1.orig.tar.xz']
            + [f'dists/{suite}/InRelease' for suite in SUITES] + [f'dists/{suite}/main/source/Sources.xz' for suite in SUITES]
            + [f'dists/{suite}/{component}/binary-amd64/Packages.xz' for suite in SUITES for component in COMPONENTS]))
        # Each index byte for byte as the snapshot publishes it, and no uncompressed copy.
        for suite in SUITES:
            self.assertEqual((self.mirror / f'dists/{suite}/main/source/Sources.xz').read_bytes(),
                             (self.root / f'indexes/dists/{suite}/main/source/Sources.xz').read_bytes())
        manifest = json.loads((self.mirror / 'manifest.json').read_text())
        self.assertEqual((manifest['format'], manifest['toolchain_sha256'], manifest['repository'], manifest['built']),
                         (tm.FORMAT, self.config_sha, 'https://example.invalid/ubuntu/', dict(run_id='1')))

    def test_an_index_its_inrelease_does_not_name_or_a_file_no_index_knows_stops_the_fill(self):
        index = self.root / 'lists/example.invalid_ubuntu_dists_noble_main_binary-amd64_Packages'
        served = self.root / 'indexes/dists/noble-security/main/source/Sources.xz'
        changes = {
            "noble main/binary-amd64/Packages in apt's lists is not the file its pinned InRelease names":
                lambda: index.write_text('Package: x\n\n'),
            'noble-security main/source/Sources.xz is not the file its pinned InRelease names': lambda: tm.flip(served),
            'the fill downloaded no noble-security main/source/Sources.xz': lambda: served.unlink(),
            'is in no checked index': lambda: (self.root / 'archives/extra_1_amd64.deb').write_bytes(b'unknown'),
            'edk2_1.dsc is in no checked index': lambda: (self.root / 'source/edk2_1.dsc').write_bytes(b'another'),
            "0 files ending in _dists_noble_main_binary-amd64_Packages": lambda: index.unlink(),
            'InRelease of noble-security is not the pinned file':
                lambda: (self.root / 'lists/example.invalid_ubuntu_dists_noble-security_InRelease').write_text('other'),
        }
        for reason, change in changes.items():
            copy = self.root / 'copy'
            shutil.rmtree(copy, ignore_errors=True)
            for name in ('lists', 'archives', 'source', 'indexes'):
                shutil.copytree(self.root / name, copy / name)
            with self.subTest(reason=reason), patch.object(self, 'root', copy):
                index = self.root / 'lists/example.invalid_ubuntu_dists_noble_main_binary-amd64_Packages'
                served = self.root / 'indexes/dists/noble-security/main/source/Sources.xz'
                change()
                with self.assertRaisesRegex(tm.Refused, reason):
                    tm.build(copy / 'lists', [copy / 'archives'], copy / 'source', copy / 'indexes', copy / 'mirror',
                             self.config, self.config_sha, {})

    def test_the_archives_are_unioned_and_same_name_with_different_bytes_is_refused(self):
        archives, closure = self.root / 'archives', self.root / 'closure'
        closure.mkdir()
        (closure / pathlib.Path(CLOSURE_DEB).name).write_bytes(CLOSURE_BYTES)
        dest = self.root / 'union'
        tm.build(self.root / 'lists', [archives, closure], self.root / 'source', self.root / 'indexes', dest,
                 self.config, self.config_sha, {})
        self.assertEqual((dest / DEB).read_bytes(), (archives / pathlib.Path(DEB).name).read_bytes())
        self.assertEqual((dest / CLOSURE_DEB).read_bytes(), CLOSURE_BYTES)
        conflict = closure / pathlib.Path(DEB).name
        conflict.write_bytes(b'other bytes')
        with self.assertRaisesRegex(tm.Refused, rf'{re.escape(conflict.name)} has two hashes.*'
                                    rf'{tm.sha256_file(archives / conflict.name)[0]} and {tm.sha256_file(conflict)[0]}'):
            tm.build(self.root / 'lists', [archives, closure], self.root / 'source', self.root / 'indexes',
                     self.root / 'conflict', self.config, self.config_sha, {})

    def test_the_fill_downloads_each_compressed_index_its_pinned_inrelease_names(self):
        rows = tm.compressed_indexes(self.root / 'lists', self.config)
        self.assertEqual([path for path, _, _ in rows], [
            f'dists/{suite}/{name}' for suite in SUITES
            for name in [f'{component}/binary-amd64/Packages.xz' for component in COMPONENTS] + ['main/source/Sources.xz']])
        for path, digest, size in rows:
            self.assertEqual(tm.sha256_file(self.root / 'indexes' / path), (digest, size))
        # Only from the pinned InRelease files, and each must name the compressed form.
        lists = self.root / 'lists'
        inrelease = lists / 'example.invalid_ubuntu_dists_noble_InRelease'
        inrelease.write_text(self.inrelease['noble'].replace(' main/source/Sources.xz\n', ' main/source/Sources.gz\n'))
        with self.assertRaisesRegex(tm.Refused, 'InRelease of noble is not the pinned file'):
            tm.compressed_indexes(lists, self.config)
        pins = dict(self.config['inrelease_sha256'], noble=tm.sha256_file(inrelease)[0])
        with self.assertRaisesRegex(tm.Refused, 'the pinned InRelease of noble names no main/source/Sources.xz'):
            tm.compressed_indexes(lists, dict(self.config, inrelease_sha256=pins))

    def test_the_proofs_file_list_must_be_the_mirrors_pool(self):
        prefix = f'file:{self.mirror}/'
        text = (f"'{prefix}{DEB.replace('+', '%2b')}' podman_1+ds1_amd64.deb 18 MD5Sum:0\nReading package lists...\n"
                f"'{prefix}pool/main/e/edk2/edk2_1.dsc' edk2_1.dsc 21 SHA256:0\n")
        used = tm.used_paths(self.mirror, text)
        self.assertEqual(used, ['pool/main/e/edk2/edk2_1.dsc', DEB])
        self.assertEqual(tm.pool_difference(self.mirror, used), (['pool/main/e/edk2/edk2_1.orig.tar.xz'], []))
        self.assertEqual(tm.pool_difference(self.mirror, used + ['pool/main/e/edk2/edk2_1.orig.tar.xz', 'pool/x.deb']),
                         ([], ['pool/x.deb']))
        for uri in ('https://example.invalid/ubuntu/pool/a.deb', 'file:/elsewhere/pool/a.deb', f'{prefix}../x', f'{prefix}etc/x'):
            with self.subTest(uri=uri), self.assertRaises(tm.Refused):
                tm.used_paths(self.mirror, f"'{uri}' a.deb 1 MD5Sum:0\n")

    def test_the_policy_comparison_ignores_only_where_the_files_lie(self):
        network = ('podman:\n  Installed: 0\n  Candidate: 1\n  Version table:\n     1 1001\n       1001 https://example.invalid/ubuntu '
                   'noble-updates/universe amd64 Packages\n *** 0 100\n        100 /var/lib/dpkg/status\n')
        mirror = network.replace('https://example.invalid/ubuntu', 'file:/work/mirror').replace('/var/lib/dpkg/status', '/work/status')
        self.assertEqual(tm.normal_policy(network), tm.normal_policy(mirror))
        for change in (('Candidate: 1', 'Candidate: 2'), ('1 1001', '1 500'), ('noble-updates/universe', 'noble/universe')):
            self.assertNotEqual(tm.normal_policy(network), tm.normal_policy(mirror.replace(*change)))

    def test_each_damaged_copy_passes_its_rewritten_manifest_and_must_be_refused_where_its_check_lives(self):
        other = self.root / 'other-InRelease'
        other.write_text(self.inrelease['noble-updates'])
        original = tm.sha256_file(self.mirror / 'manifest.json')

        def prover(verdicts):
            def prove(copy, state):
                # The manifest never refuses these copies: an attacker rewrites it too.
                tm.verify_manifest(copy, self.config_sha)
                case = pathlib.Path(copy).name
                return verdicts.get(case, (100, tm.NEGATIVE_CASES.get(case))) + ('E: refused', 'log')
            return prove

        rows, passed = tm.negative(self.mirror, self.root / 'negative', self.config, self.config_sha,
                                   prove=prover({'control': (0, 'passed')}), other_inrelease=other)
        self.assertTrue(passed)
        self.assertEqual([(row['case'], row['changed'], row['verdict']) for row in rows], [
            ('control', 'nothing', 'as expected'), ('packages-byte', 'dists/noble-updates/universe/binary-amd64/Packages.xz', 'as expected'),
            ('deb-missing', DEB, 'as expected'), ('deb-byte', DEB, 'as expected'),
            ('inrelease-byte', 'dists/noble/InRelease', 'as expected'), ('inrelease-other', 'dists/noble/InRelease', 'as expected')])
        # The copies share files with the proven mirror by hard links; the damage never reaches it.
        tm.verify_manifest(self.mirror, self.config_sha)
        self.assertEqual(tm.sha256_file(self.mirror / 'manifest.json'), original)
        wrong = {'an accepted copy': {'control': (0, 'passed'), 'deb-byte': (0, 'passed')},
                 'refused at another stage': {'control': (0, 'passed'), 'deb-missing': (100, 'update')},
                 'a failing control': {'control': (100, 'update')}}
        for reason, verdicts in wrong.items():
            shutil.rmtree(self.root / 'negative')
            rows, passed = tm.negative(self.mirror, self.root / 'negative', self.config, self.config_sha,
                                       prove=prover(verdicts), other_inrelease=other)
            with self.subTest(reason=reason):
                self.assertFalse(passed)
                self.assertEqual(len([row for row in rows if row['verdict'] == 'WRONG']), 1)
        shutil.rmtree(self.root / 'negative')
        rows, passed = tm.negative(self.mirror, self.root / 'negative', self.config, self.config_sha, prove=prover({'control': (0, 'passed')}))
        self.assertTrue(passed)
        self.assertIn('not run', rows[-1]['verdict'])


FAKE_APT = r'''#!/usr/bin/python3
"""A stand-in for apt-get and apt-cache: it records each call with its route and can be told to fail one.

On the network route it "downloads" the made-up snapshot. On the mirror route it checks, like apt, each
index against InRelease and the package against its index. Like apt (hosted run 46426930440), it asks a mirror
for the .xz form of an index that InRelease names one for, and never falls back to the uncompressed file.
"""
import hashlib, json, lzma, os, pathlib, re, shutil, sys
options, rest, arguments = {}, [], sys.argv[1:]
while arguments:
    word = arguments.pop(0)
    if word == '-o':
        key, _, value = arguments.pop(0).partition('=')
        options[key] = value
    else:
        rest.append(word)
sources = pathlib.Path(options['Dir::Etc::sourcelist']).read_text()
local = re.search(r' file:(\S+)/ ', sources)
route = 'mirror' if local else 'network'
config = json.loads(pathlib.Path(os.environ['FAKE_CONFIG']).read_text())
status = options.get('Dir::State::status')
minimal = status and 'Package: tool-helper\n' not in pathlib.Path(status).read_text()
log_route = 'closure' if not local and minimal else route
call = f"{log_route}:{' '.join(rest)}"
if pathlib.Path(sys.argv[0]).name == 'apt-cache':
    if rest[0] == 'policy' and len(rest) > 1:
        for name in rest[1:]:
            print(f"{name}:\n  Installed: (none)\n  Candidate: {config['packages'][name]}")
    elif rest[0] == 'depends':
        if status != os.environ.get('FAKE_WORK') + '/.work/toolchain-fill/runner-status' or rest[1:] != [
                '--important', '--recurse', *(f'{name}={version}' for name, version in config['packages'].items())]:
            sys.exit('the dependency listing needs the saved runner status and the exact pins')
        print('podman\n |Depends: tool-helper\n  Depends: <virtual-helper:any>\n    virtual-provider:i386\n  PreDepends: extra-dep')
    sys.exit(0)
with open(os.environ['FAKE_LOG'], 'a') as log:
    log.write(json.dumps([log_route] + rest) + '\n')
if os.environ.get('FAKE_FAIL') and re.search(os.environ['FAKE_FAIL'], call):
    print('E: Failed to fetch something  made-up failure', file=sys.stderr)
    sys.exit(100)
digest = lambda path: hashlib.sha256(path.read_bytes()).hexdigest()
def refuse(text):
    print('E: ' + text, file=sys.stderr)
    sys.exit(100)
fetching = '--print-uris' not in rest
# Like apt (hosted run 46449878020): a proof's install, --print-uris or --download-only, records auto/manual marks.
# On the mirror route that must go to the proof's own copy, never the runner's /var/lib/apt/extended_states.
# Like apt against the minimal status (hosted fill 46495645329): dpkg-dev pulls in packages whose exact base
# dependency the runner has newer, so apt plans a downgrade, which -y refuses without --allow-downgrades.
if (options.get('Dir::State::status', '').endswith('minimal-status') and rest[0] == 'install' and 'dpkg-dev' in rest
        and ('--download-only' in rest or '--print-uris' in rest) and '--allow-downgrades' not in rest):
    refuse('Packages were downgraded and -y was used without --allow-downgrades.')
# Like apt on a runner whose image carries a newer version of a pinned package (CodeRabbit on PR190): a download-only
# --reinstall of the pinned version plans a downgrade, which -y refuses without --allow-downgrades.
if (os.environ.get('FAKE_NEWER_INSTALLED') and rest[0] == 'install' and '--reinstall' in rest
        and '--download-only' in rest and '--allow-downgrades' not in rest):
    refuse('Packages were downgraded and -y was used without --allow-downgrades.')
if ((local or minimal) and rest[0] == 'install' and ('--print-uris' in rest or '--download-only' in rest)
        and not options.get('Dir::State::extended_states', '').startswith(os.environ['FAKE_WORK'])):
    refuse('Failed to write temporary StateFile /var/lib/apt/extended_states')
if rest[0] == 'update' and local:
    for suite in config['suites']:
        base = pathlib.Path(local[1]) / 'dists' / suite
        raw = (base / 'InRelease').read_bytes()
        (pathlib.Path(options['Dir::State::lists']) / f'made-up_dists_{suite}_InRelease').write_bytes(raw)
        named = {}
        for line in raw.decode(errors='replace').split('SHA256:\n', 1)[-1].splitlines():
            if not line.startswith(' '):
                break
            wanted, _, name = line.split()
            named[name] = wanted
        for name in sorted(name for name in named if not name.endswith('.xz')):
            fetch = name + '.xz' if name + '.xz' in named else name
            if not (base / fetch).is_file():
                refuse(f'Failed to fetch file:{base / fetch}  File not found')
            if digest(base / fetch) != named[fetch]:
                refuse(f'Failed to fetch file:{base / fetch}  Hash Sum mismatch')
elif rest[0] == 'update':
    for path in pathlib.Path(os.environ['FAKE_SNAPSHOT']).iterdir():
        shutil.copyfile(path, pathlib.Path(options['Dir::State::lists']) / path.name)
elif rest[0] == 'install' and local:
    index = lzma.decompress((pathlib.Path(local[1]) / 'dists/noble-updates/universe/binary-amd64/Packages.xz').read_bytes()).decode()
    for stanza in index.strip().split('\n\n'):
        name = re.search(r'Filename: (\S+)', stanza)[1]
        if 'Package: tool-helper\n' in stanza and (not minimal or not any(arg.startswith('podman=') for arg in rest)):
            continue
        if 'Package: runner-helper\n' in stanza and (minimal or not os.environ.get('FAKE_RUNNER_EXTRA')):
            continue
        package = pathlib.Path(local[1]) / name
        if not fetching:
            print(f"'file:{local[1]}/{name.replace('+', '%2b')}' {package.name} 1 MD5Sum:0")
        elif not package.exists():
            refuse(f'Failed to fetch file:{package}  File not found')
        elif digest(package) != re.search(r'SHA256: (\S+)', stanza)[1]:
            refuse(f'Failed to fetch file:{package}  Hash Sum mismatch')
elif rest[0] == 'install' and fetching:
    if minimal and '--download-only' not in rest:
        refuse('closure install must be download-only against the minimal status')
    directory = 'FAKE_CLOSURE_ARCHIVES' if minimal else 'FAKE_ARCHIVES'
    archives = pathlib.Path(options['Dir::Cache::archives'])
    if minimal and archives == pathlib.Path(os.environ['FAKE_WORK']) / '.work/apt/network/cache/archives':
        refuse('closure install must use separate archives')
    for path in pathlib.Path(os.environ[directory]).glob('*.deb'):
        target = archives / path.name
        if target.exists() and digest(target) == digest(path):
            continue
        partial = archives / 'partial' / path.name
        shutil.copyfile(path, partial)
        partial.replace(target)
elif rest[0] == 'source' and fetching and not local:
    if minimal:
        refuse('the closure uses the real install source')
    for path in pathlib.Path(os.environ['FAKE_SOURCE']).iterdir():
        if path.is_file():
            shutil.copyfile(path, path.name)
elif rest[0] == 'indextargets':
    print('MetaKey: main/binary-amd64/Packages\nCreated-By: Packages\n\nMetaKey: main/source/Sources\nCreated-By: Sources\n')
elif '--print-uris' in rest and local:
    names = ['pool/main/e/edk2/edk2_1.dsc', 'pool/main/e/edk2/edk2_1.orig.tar.xz']
    for name in names:
        print(f"'file:{local[1]}/{name}' {name.rsplit('/', 1)[1]} 1 MD5Sum:0")
'''

FAKE_APT_HELPER = r'''#!/usr/bin/python3
"""A stand-in for apt-helper download-file URI DEST SHA256:<hash>: it serves the made-up snapshot's compressed
indexes and, like apt, keeps a file only when its sha256 is the one asked for."""
import hashlib, json, os, pathlib, re, sys
words, arguments = [], iter(sys.argv[1:])
for word in arguments:
    if word == '-o':
        next(arguments)
    else:
        words.append(word)
command, uri, target, wanted = words
with open(os.environ['FAKE_LOG'], 'a') as log:
    log.write(json.dumps(['network', command, uri, wanted]) + '\n')
if os.environ.get('FAKE_FAIL') and re.search(os.environ['FAKE_FAIL'], f'network:{command} {uri}'):
    print(f'E: Failed to fetch {uri}  made-up failure', file=sys.stderr)
    sys.exit(100)
repository = json.loads(pathlib.Path(os.environ['FAKE_CONFIG']).read_text())['repository']
data = (pathlib.Path(os.environ['FAKE_INDEXES']) / uri[len(repository):]).read_bytes()
if wanted != 'SHA256:' + hashlib.sha256(data).hexdigest():
    print(f'E: Failed to fetch {uri}  Hash Sum mismatch', file=sys.stderr)
    sys.exit(100)
pathlib.Path(target).write_bytes(data)
'''


@unittest.skipIf(os.name == 'nt' or shutil.which('bash') is None or shutil.which('jq') is None, 'runs install-tools.sh with stand-ins for apt')
class StandIns(World):
    """A checkout with the real scripts, the made-up toolchain.json and stand-ins for apt, dpkg and sudo."""

    def setUp(self):
        super().setUp()
        self.work, self.bin = self.root / 'checkout', self.root / 'bin'
        (self.work / 'os/ci').mkdir(parents=True)
        self.bin.mkdir()
        for name in ('install-tools.sh', 'toolchain_mirror.py'):
            shutil.copy(ROOT / 'os/ci' / name, self.work / 'os/ci' / name)
        (self.work / 'os/ci/toolchain.json').write_bytes(self.config_bytes)
        (self.work / 'os/ci/firmware_contract.py').write_text('print("stand-in firmware contract")\n')
        stand_ins = {'apt-get': FAKE_APT, 'apt-cache': FAKE_APT, 'apt-helper': FAKE_APT_HELPER, 'sudo': '#!/usr/bin/bash\nexec "$@"\n',
                     'dpkg-query': '#!/usr/bin/bash\necho 1\n', 'sha256sum': '#!/usr/bin/bash\nfor file; do echo "0  $file"; done\n',
                     'modinfo': '#!/usr/bin/bash\necho stand-in\n'}
        for name, text in stand_ins.items():
            (self.bin / name).write_text(text)
            (self.bin / name).chmod(0o755)
        # What the stand-ins serve on the network route: apt's lists, archives and source files of setUp's world, and
        # the compressed indexes.
        self.served = {name: self.root / f'served-{name}' for name in ('lists', 'archives', 'source', 'indexes')}
        for name, directory in self.served.items():
            shutil.copytree(self.root / name, directory)

    def install(self, *zips, script=('os/ci/install-tools.sh',), **environment):
        if zips:
            (self.work / '.work').mkdir(exist_ok=True)
            shutil.move(self.fetched(*zips), self.work / '.work/toolchain-fetch')
        env = {key: value for key, value in os.environ.items() if not key.startswith(('ARESOS_', 'GITHUB_'))}
        env.update({**dict(PATH=f"{self.bin}{os.pathsep}{env['PATH']}", FAKE_LOG=str(self.root / 'apt.log'),
                           FAKE_SNAPSHOT=str(self.served['lists']), FAKE_ARCHIVES=str(self.served['archives']),
                           FAKE_SOURCE=str(self.served['source']), FAKE_INDEXES=str(self.served['indexes']),
                           FAKE_CONFIG=str(self.work / 'os/ci/toolchain.json'), FAKE_WORK=str(self.work)),
                    **environment})
        result = subprocess.run(['bash', *script], cwd=self.work, env=env, capture_output=True, text=True)
        log = self.root / 'apt.log'
        calls = [json.loads(line) for line in log.read_text().splitlines()] if log.exists() else []
        route = self.work / 'evidence/toolchain-route.txt'
        return result, calls, route.read_text().splitlines() if route.exists() else []

    @staticmethod
    def changes_packages(call):
        return call[1] == 'install' and '--download-only' not in call and '--print-uris' not in call

class RouteTest(StandIns):
    """install-tools.sh itself: which route serves the install, and why."""

    def test_without_a_fetched_mirror_the_network_serves_and_says_why(self):
        result, calls, route = self.install()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(route, ['snapshot=https://example.invalid/ubuntu/',
                                 f'mirror_artifact_name=toolchain-mirror-v{tm.FORMAT}-{self.config_sha}',
                                 'route=network reason=the fetch step left no outcome'])
        self.assertIn('::notice title=Tool route::route=network reason=the fetch step left no outcome', result.stdout)
        self.assertEqual({call[0] for call in calls}, {'network'})
        self.assertEqual([call[1:] for call in calls], [
            ['update', '--error-on=any'], ['indextargets'],
            ['install', '-y', '--allow-downgrades', 'podman=1', 'ovmf=1'], ['install', '-y', '--reinstall', 'podman=1', 'ovmf=1'],
            ['install', '-y', '--no-install-recommends', 'dpkg-dev', 'python3-yaml'], ['source', 'edk2=1']])
        evidence = sorted(path.name for path in (self.work / 'evidence').iterdir())
        self.assertEqual(evidence, ['host-packages.txt', 'host-platform.txt', 'toolchain-inrelease.txt', 'toolchain-installed.txt',
                                    'toolchain-package-metadata.txt', 'toolchain-packages.txt', 'toolchain-pinned-policy.txt',
                                    'toolchain-policy.txt', 'toolchain-route.txt', 'toolchain-sha256.txt', 'toolchain-sources.list',
                                    'toolchain.json'])
        checked = (self.work / 'evidence/toolchain-inrelease.txt').read_text().splitlines()
        self.assertEqual([line.split()[:2] + line.split()[-1:] for line in checked], [['lists', suite, 'ok'] for suite in SUITES])
        self.assertNotIn('file:', (self.work / 'evidence/toolchain-sources.list').read_text())

    def test_an_earlier_jobs_mirror_evidence_never_stands_beside_this_installs_route(self):
        # Review 1, N6: the switch job restores the image job's evidence before its own install.
        inherited = ('toolchain-mirror-manifest.json', 'toolchain-mirror-used.txt', 'toolchain-mirror-proof.txt',
                     'toolchain-route.txt')
        (self.work / 'evidence').mkdir()
        for name in inherited:
            (self.work / 'evidence' / name).write_text('route=mirror artifact=1 from an earlier job\n')
        (self.work / 'evidence/other-job.txt').write_text('kept\n')
        result, calls, route = self.install()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(route[-1], 'route=network reason=the fetch step left no outcome')
        left = {path.name for path in (self.work / 'evidence').iterdir()}
        self.assertEqual(left & set(inherited), {'toolchain-route.txt'})
        self.assertNotIn('toolchain-mirror-', ' '.join(left))
        self.assertIn('other-job.txt', left)

    def test_a_runner_with_a_newer_pinned_package_still_takes_the_mirror(self):
        # CodeRabbit on PR190: the proof's download-only --reinstall must allow the downgrade the real install makes.
        result, calls, route = self.install(self.zipped(self.mirror, 'good.zip'), FAKE_NEWER_INSTALLED='1')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(route[-1].startswith('route=mirror '), route)
        proof_reinstall = [call for call in calls if '--reinstall' in call and '--download-only' in call]
        self.assertTrue(proof_reinstall and all('--allow-downgrades' in call for call in proof_reinstall), proof_reinstall)

    def test_a_proven_mirror_serves_the_whole_install_and_is_removed_afterwards(self):
        result, calls, route = self.install(self.zipped(self.mirror, 'good.zip'))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertRegex(route[-1], r'^route=mirror artifact=100 run=7 created=2026-11-30T00:00:00Z days_left=2.5 tar_sha256=[0-9a-f]{64}$')
        self.assertEqual({call[0] for call in calls}, {'mirror'})
        # First the proof, which changes no package, then the same calls for real.
        first_real = next(index for index, call in enumerate(calls) if self.changes_packages(call))
        proof = [call[1:3] for call in calls[:first_real]]
        self.assertEqual(proof.count(['install', '--download-only']), 3)
        self.assertEqual(proof.count(['source', '--download-only']), 1)
        self.assertEqual([call[1:] for call in calls if call[1] == 'update'], [['update', '--error-on=any']] * 2)
        self.assertEqual(len([call for call in calls if self.changes_packages(call)]), 3)
        self.assertEqual((self.work / 'evidence/toolchain-mirror-used.txt').read_text().split(),
                         ['pool/main/e/edk2/edk2_1.dsc', 'pool/main/e/edk2/edk2_1.orig.tar.xz', DEB])
        self.assertEqual(json.loads((self.work / 'evidence/toolchain-mirror-manifest.json').read_text())['toolchain_sha256'], self.config_sha)
        checked = (self.work / 'evidence/toolchain-inrelease.txt').read_text().splitlines()
        self.assertEqual([line.split()[0] for line in checked], ['mirror'] * 3 + ['lists'] * 3)
        sources = (self.work / 'evidence/toolchain-sources.list').read_text()
        self.assertIn(f"file:{self.work}/.work/toolchain-mirror/ noble ", sources)
        self.assertNotIn('https:', sources)
        for leftover in ('.work/toolchain-mirror', '.work/toolchain-fetch/candidate-1.zip', '.work/apt/proof'):
            self.assertFalse((self.work / leftover).exists(), leftover)

    def test_a_decoy_costs_nothing_when_a_later_candidate_is_good(self):
        decoy = self.root / 'decoy'
        shutil.copytree(self.mirror, decoy)
        tm.flip(decoy / DEB)
        result, calls, route = self.install(self.zipped(decoy, 'decoy.zip'), self.zipped(self.mirror, 'good.zip'))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertRegex(route[-1], r'^route=mirror artifact=101 ')
        self.assertIn('::warning title=Tool mirror candidate refused::artifact 100: ', result.stderr)
        self.assertEqual({call[0] for call in calls}, {'mirror'})

    def test_a_mirror_that_fails_its_proof_installs_nothing_and_the_network_serves(self):
        result, calls, route = self.install(self.zipped(self.mirror, 'good.zip'),
                                            FAKE_FAIL=r'^mirror:install --download-only -y --reinstall')
        self.assertEqual(result.returncode, 0, result.stderr)
        reason = "route=network reason=the mirror's proof failed at download: E: Failed to fetch something  made-up failure"
        self.assertEqual(route[-1], reason)
        self.assertIn('::warning title=Tool mirror refused::' + reason.split('reason=')[1], result.stdout)
        self.assertEqual([call for call in calls if call[0] == 'mirror' and self.changes_packages(call)], [])
        last_mirror = max(index for index, call in enumerate(calls) if call[0] == 'mirror')
        self.assertEqual({call[0] for call in calls[last_mirror + 1:]}, {'network'})
        self.assertEqual(len([call for call in calls[last_mirror + 1:] if self.changes_packages(call)]), 3)
        self.assertFalse((self.work / '.work/toolchain-mirror').exists())
        self.assertFalse((self.work / 'evidence/toolchain-mirror-manifest.json').exists())
        self.assertIn('PROOF STAGE download', (self.work / 'evidence/toolchain-mirror-proof.txt').read_text())

    def test_a_mirror_with_only_uncompressed_indexes_fails_its_proof_at_update(self):
        # The first fill's layout (run 46426930440): apt asks a file: mirror for the .xz and does not fall back.
        old = self.root / 'uncompressed'
        shutil.copytree(self.mirror, old)
        for path in old.glob('dists/*/**/*.xz'):
            path.with_suffix('').write_bytes(lzma.decompress(path.read_bytes()))
            path.unlink()
        (old / 'manifest.json').unlink()
        tm.write_manifest(old, self.config, self.config_sha, {})
        result, calls, route = self.install(self.zipped(old, 'old.zip'))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertRegex(route[-1], r"^route=network reason=the mirror's proof failed at update: "
                                    r"E: Failed to fetch file:\S+/dists/noble/main/binary-amd64/Packages\.xz  File not found$")
        self.assertEqual([call for call in calls if call[0] == 'mirror' and self.changes_packages(call)], [])

    def test_after_the_first_real_install_from_the_mirror_a_failure_fails_the_job(self):
        # Brief review 1, M1: packages the mirror installed must never end up under a network route line.
        for fail in (r'^mirror:install -y --reinstall', r'^mirror:install -y --no-install-recommends', r'^mirror:source edk2'):
            shutil.rmtree(self.work / '.work', ignore_errors=True)
            shutil.rmtree(self.work / 'evidence', ignore_errors=True)
            shutil.rmtree(self.root / 'fetched', ignore_errors=True)
            (self.root / 'apt.log').unlink(missing_ok=True)
            result, calls, route = self.install(self.zipped(self.mirror, 'good.zip'), FAKE_FAIL=fail)
            with self.subTest(fail=fail):
                self.assertNotEqual(result.returncode, 0)
                self.assertRegex(route[-1], r'^route=mirror artifact=100 ')
                self.assertNotIn('network', ' '.join(route))
                self.assertEqual({call[0] for call in calls}, {'mirror'})
                self.assertGreaterEqual(len([call for call in calls if self.changes_packages(call)]), 2)

    def test_the_network_route_checks_the_pins_before_it_installs(self):
        (self.served['lists'] / 'example.invalid_ubuntu_dists_noble-security_InRelease').write_text(self.inrelease['noble-updates'])
        result, calls, route = self.install()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('InRelease of noble-security is not the pinned file', result.stderr)
        self.assertEqual([call[1] for call in calls], ['update'])
        self.assertIn('lists noble-security pinned=', (self.work / 'evidence/toolchain-inrelease.txt').read_text())

    def test_the_fill_job_learns_from_the_network_with_patience_and_downloads_first(self):
        (self.work / '.work').mkdir()
        shutil.move(self.fetched(self.zipped(self.mirror, 'good.zip')), self.work / '.work/toolchain-fetch')
        result, calls, route = self.install(ARESOS_TOOLCHAIN_ROUTE='network', ARESOS_APT_PATIENCE='1')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(route[-1], 'route=network reason=this job installs from the snapshot server on purpose')
        self.assertEqual({call[0] for call in calls}, {'network'})
        installs = [call[2] == '--download-only' for call in calls if call[1] in ('install', 'source')]
        self.assertEqual(installs, [True, False] * 4)
        self.assertNotEqual(self.install(ARESOS_TOOLCHAIN_ROUTE='mirror')[0].returncode, 0)

    def test_sourced_installer_runs_its_own_mirror_proof(self):
        caller = self.work / 'caller.sh'
        caller.write_text('[[ $# == 0 ]] || exit 77\nsource os/ci/install-tools.sh\ninstall_tools\n')
        result, calls, route = self.install(self.zipped(self.mirror, 'good.zip'), script=(caller.name,))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertRegex(route[-1], '^route=mirror ')
        self.assertEqual({call[0] for call in calls}, {'mirror'})
        self.assertIn('PROOF STAGE passed', (self.work / 'evidence/toolchain-mirror-proof.txt').read_text())

    def test_patience_repeats_a_failed_fetch_but_not_for_ever_and_only_for_the_fill_job(self):
        run = self.patience_run
        self.assertEqual(run(3, ARESOS_APT_PATIENCE='5'), 'fetched after 3')
        self.assertEqual(run(99, ARESOS_APT_PATIENCE='5'), 'gave up after 20')
        self.assertEqual(run(3, ARESOS_APT_PATIENCE='0'), 'gave up after 1')
        self.assertEqual(run(3), 'gave up after 1')
        self.assertEqual(run(1), 'fetched after 1')

    def test_patience_stops_on_non_fetch_errors_and_retries_timeouts(self):
        fetch = 'E: Failed to fetch https://example.invalid/a.deb  503 Service Unavailable'
        for error in ('E: Unmet dependencies. Try apt --fix-broken install.',
                      f'{fetch}\nE: Could not write to the archives directory.',
                      'Unknown command error'):
            with self.subTest(error=error):
                self.assertEqual(self.patience_run(3, error, ARESOS_APT_PATIENCE='5'), 'gave up after 1')
        for error, code in [('Err:1 URL\n  Connection timed out', 100),
                            (fetch + '\nE: Download Failed', 100), ('', 124)]:
            with self.subTest(error=error):
                self.assertEqual(self.patience_run(3, error, code, ARESOS_APT_PATIENCE='5'), 'fetched after 3')

    def patience_run(self, succeeds_at, message='E: Failed to fetch https://example.invalid/a.deb', code=100, **environment):
        script = """
            source os/ci/install-tools.sh
            state=$PWD
            sleep() { :; }
            echo 0 > tries
            fetch() {
                local tries
                tries=$(( $(cat tries) + 1 ))
                echo "$tries" > tries
                if [[ $tries -ge $1 ]]; then return 0; fi
                printf '%s\\n' "$2" >&2
                return "$3"
            }
            if patient fetch "$@"; then echo "fetched after $(cat tries)"; else echo "gave up after $(cat tries)"; fi
        """
        env = {key: value for key, value in os.environ.items() if not key.startswith('ARESOS_')}
        result = subprocess.run(['bash', '-c', script, 'bash', str(succeeds_at), message, str(code)],
                                cwd=self.work, capture_output=True, text=True, env={**env, **environment})
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout.splitlines()[-1]


class FillScriptTest(StandIns):
    """toolchain-fill.sh end to end with the stand-ins: learn, build, prove, refuse damaged copies, pack, renew."""

    def setUp(self):
        super().setUp()
        shutil.copy(ROOT / 'os/ci/toolchain-fill.sh', self.work / 'os/ci/toolchain-fill.sh')
        (self.root / 'live-InRelease').write_text(self.inrelease['noble-updates'])
        self.status = self.root / 'runner-status'
        self.status.write_text('Package: base\nStatus: install ok installed\nEssential: yes\nDepends: base-lib\n\n'
                               'Package: base-lib\nStatus: install ok installed\nPriority: optional\n\n'
                               'Package: tool-helper\nStatus: install ok installed\nPriority: optional\n\n'
                               'Package: virtual-provider\nStatus: install ok installed\nArchitecture: i386\n'
                               'Multi-Arch: allowed\nProvides: virtual-helper\n\n'
                               'Package: extra-dep\nStatus: install ok installed\nPriority: optional\n\n'
                               'Package: unrelated\nStatus: install ok installed\nPriority: optional\n')
        self.closure = self.root / 'closure'
        shutil.copytree(self.served['archives'], self.closure)
        (self.closure / pathlib.Path(CLOSURE_DEB).name).write_bytes(CLOSURE_BYTES)
        stand_ins = {
            'cp': '#!/usr/bin/bash\nif [[ $1 == /var/lib/dpkg/status ]]; then set -- "$FAKE_STATUS" "$2"; fi\nexec /usr/bin/cp "$@"\n',
            'apt-config': '#!/usr/bin/bash\nif [[ ${FAKE_LOG_CONFIG:-} ]]; then echo \'["config", "dump"]\' >> "$FAKE_LOG"; fi\n'
                          'echo \'Acquire::Retries "1";\'\n',
            'gpgv': '#!/usr/bin/bash\nexit 0\n',
            'curl': '#!/usr/bin/bash\nwhile [[ $1 != -o ]]; do shift; done\n[[ -n ${FAKE_LIVE-} ]] && exec /usr/bin/cp "$FAKE_LIVE" "$2"\nexit 6\n'}
        for name, text in stand_ins.items():
            (self.bin / name).write_text(text)
            (self.bin / name).chmod(0o755)
        self.output = self.root / 'github-output'

    def fill(self, mode, *zips, **environment):
        self.output.write_text('')
        result, calls, _ = self.install(*zips, script=('os/ci/toolchain-fill.sh', mode), GITHUB_OUTPUT=str(self.output),
                                        FAKE_STATUS=str(self.status), FAKE_CLOSURE_ARCHIVES=str(self.closure), **environment)
        return result, calls, dict(line.split('=', 1) for line in self.output.read_text().splitlines())

    def test_only_the_minimal_status_passes_allow_a_base_downgrade(self):
        # Fill 46495645329: the closure pass and the minimal-status proofs allow the dpkg-dev call's downgrade. The
        # runner-status proof and a consumer's install keep the guard, so they predict the real install.
        result, calls, _ = self.fill('fill')
        self.assertEqual(result.returncode, 0, result.stderr)
        dpkg_dev = [call for call in calls if call[1] == 'install' and 'dpkg-dev' in call]
        self.assertTrue(any('--allow-downgrades' in call for call in dpkg_dev), dpkg_dev)
        self.assertTrue(any('--allow-downgrades' not in call for call in dpkg_dev), dpkg_dev)
        script = (ROOT / 'os/ci/install-tools.sh').read_text()
        self.assertIn("install_tools() {\n    # The fill's minimal-status learning only; a consumer's install never allows a base downgrade.\n"
                      "    unset ARESOS_TOOLCHAIN_MINIMAL\n", script)

    def test_a_broken_minimal_status_stops_the_fill_before_any_apt_call(self):
        self.status.write_text('Package: e2fsprogs\nStatus: install ok installed\nPriority: required\n'
                               'Depends: libext2fs2t64 (>= 1.47) | missing\n')
        result, calls, output = self.fill('fill', FAKE_LOG_CONFIG='1')
        self.assertEqual(result.returncode, 1)
        self.assertIn('e2fsprogs has unsatisfied Depends group: libext2fs2t64 (>= 1.47) | missing', result.stderr)
        self.assertFalse((self.work / '.work/toolchain-fill/minimal-status').exists())
        self.assertEqual(calls, [])
        self.assertNotIn('upload', output)

    def test_a_fill_learns_builds_proves_and_only_then_asks_for_the_upload(self):
        result, calls, output = self.fill('fill', FAKE_LIVE=str(self.root / 'live-InRelease'), ARESOS_APT_PATIENCE='1')
        self.assertEqual(result.returncode, 0, result.stdout[-2000:] + result.stderr[-2000:])
        self.assertEqual(output, {'name': f'toolchain-mirror-v{tm.FORMAT}-{self.config_sha}', 'retention_days': str(tm.RETENTION_DAYS),
                                  'upload': 'true'})
        # Only the learning install changed packages, and only from the network.
        self.assertEqual({call[0] for call in calls if self.changes_packages(call)}, {'network'})
        packages = ['podman=1', 'ovmf=1']
        self.assertEqual([call for call in calls if call[0] == 'closure' and call[1] != 'indextargets'], [
            ['closure', 'install', '--download-only', '-y', '--allow-downgrades', *packages],
            ['closure', 'install', '--download-only', '-y', '--reinstall', '--allow-downgrades', *packages],
            # Against the minimal status this call may downgrade a base package; it only downloads (fill 46495645329).
            ['closure', 'install', '--download-only', '-y', '--no-install-recommends', '--allow-downgrades', 'dpkg-dev',
             'python3-yaml'],
        ])
        seeded = self.work / '.work/toolchain-fill/closure/cache/archives' / pathlib.Path(DEB).name
        original = self.work / '.work/apt/network/cache/archives' / seeded.name
        self.assertTrue(seeded.samefile(original))
        # Then each compressed index the pinned InRelease names, by apt's downloader with its pinned sha256.
        downloads = [call for call in calls if call[1] == 'download-file']
        self.assertEqual([(uri, wanted) for _, _, uri, wanted in downloads],
                         [(self.config['repository'] + path, 'SHA256:' + digest)
                          for path, digest, _ in tm.compressed_indexes(self.root / 'lists', self.config)])
        first, last = calls.index(downloads[0]), calls.index(downloads[-1])
        self.assertEqual({call[0] for call in calls[:first]}, {'network', 'closure'})
        self.assertGreater(first, max(index for index, call in enumerate(calls) if self.changes_packages(call)))
        self.assertEqual(calls[last + 1][0], 'mirror')
        rows = json.loads((self.work / 'evidence/toolchain-negative-proof.json').read_text())
        self.assertEqual([(row['case'], row['exit_status'] != 0, row['stopped_at'], row['verdict']) for row in rows], [
            ('control', False, 'passed', 'as expected'), ('packages-byte', True, 'update', 'as expected'),
            ('deb-missing', True, 'download', 'as expected'), ('deb-byte', True, 'download', 'as expected'),
            ('inrelease-byte', True, 'pins', 'as expected'), ('inrelease-other', True, 'pins', 'as expected')])
        self.assertIn('Hash Sum mismatch', rows[1]['line'])
        self.assertRegex(rows[4]['line'], 'MISMATCH|not the pinned file')
        report = (self.work / 'evidence/toolchain-fill.txt').read_text()
        for line in ('the proofs together read exactly the pool files of the manifest', 'both routes give the pinned packages the same candidates',
                     'only the pins refuse it', 'mirror built: 22 files', 'minimal dpkg status: kept 2 stanzas, dropped 4',
                     'the proof read only manifest pool files (1 unused)',
                     'dropped dpkg stanzas in the pinned dependency tree: extra-dep, tool-helper, virtual-provider:i386',
                     f'the minimal-status pass added 1 archives ({len(CLOSURE_BYTES)} bytes) beyond the real install'):
            self.assertIn(line, report)
        self.assertNotIn('unrelated', report)
        evidence = self.work / 'evidence'
        self.assertEqual((evidence / 'toolchain-closure-added.txt').read_text(),
                         f'{pathlib.Path(CLOSURE_DEB).name}\t{len(CLOSURE_BYTES)}\n')
        minimal_used = set((evidence / 'toolchain-mirror-used.txt').read_text().splitlines())
        runner_used = set((evidence / 'toolchain-mirror-runner-used.txt').read_text().splitlines())
        self.assertEqual(minimal_used - runner_used, {CLOSURE_DEB})
        self.assertTrue(runner_used < minimal_used)
        control_used = self.work / '.work/toolchain-fill/negative/control.state/used.txt'
        self.assertEqual(set(control_used.read_text().splitlines()), minimal_used)
        self.assertEqual(len(list((self.work / 'evidence/toolchain-negative-logs').iterdir())), 6)
        # What the upload step carries is a mirror that a fresh job opens, proves and installs from. It serves each
        # index compressed and holds no uncompressed copy.
        tar = self.work / 'toolchain-upload/toolchain-mirror.tar'
        with tarfile.open(tar) as archive:
            served = [name for name in archive.getnames() if re.fullmatch(r'dists/[^/]+/.+/(Packages|Sources)(\.xz)?', name)]
            self.assertEqual(archive.extractfile(CLOSURE_DEB).read(), CLOSURE_BYTES)
        self.assertEqual(len(served), 15)
        self.assertTrue(all(name.endswith('.xz') for name in served), served)
        with zipfile.ZipFile(self.root / 'artifact.zip', 'w', zipfile.ZIP_DEFLATED) as archive:
            archive.write(tar, tm.TAR_MEMBER)
        for leftover in ('.work', 'evidence', 'toolchain-upload'):
            shutil.rmtree(self.work / leftover)
        (self.root / 'apt.log').unlink()
        result, calls, route = self.install(self.root / 'artifact.zip')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertRegex(route[-1], '^route=mirror ')
        self.assertEqual({call[0] for call in calls}, {'mirror'})

    def test_a_failed_proof_or_an_accepted_damaged_copy_stops_the_fill_before_the_upload(self):
        for fail in (r'^mirror:install --download-only -y --reinstall', r'^network:install -y --reinstall',
                     r'^network:download-file \S+/noble-security/main/source/Sources\.xz$'):
            shutil.rmtree(self.work / '.work', ignore_errors=True)
            shutil.rmtree(self.work / 'evidence', ignore_errors=True)
            result, _, output = self.fill('fill', FAKE_FAIL=fail)
            with self.subTest(fail=fail):
                self.assertNotEqual(result.returncode, 0)
                self.assertNotIn('upload', output)
                self.assertFalse((self.work / 'toolchain-upload').exists())

    def test_an_index_served_with_another_sha256_is_never_kept_and_stops_the_fill(self):
        served = self.served['indexes'] / 'dists/noble-updates/universe/binary-amd64/Packages.xz'
        tm.flip(served)
        result, calls, output = self.fill('fill')
        self.assertNotEqual(result.returncode, 0)
        self.assertNotIn('upload', output)
        self.assertIn('Hash Sum mismatch', (self.work / 'evidence/toolchain-indexes.txt').read_text())
        self.assertFalse((self.work / '.work/toolchain-fill/indexes/dists/noble-updates/universe/binary-amd64/Packages.xz').exists())
        self.assertFalse((self.work / 'toolchain-upload').exists())
        self.assertEqual([call[0] for call in calls if call[1] != 'download-file'][-1], 'closure')

    def test_fill_records_the_archive_hash_conflict_and_refuses_to_upload(self):
        conflict = self.closure / pathlib.Path(DEB).name
        conflict.write_bytes(b'other bytes')
        initial = self.served['archives'] / conflict.name
        result, _, output = self.fill('fill')
        self.assertEqual(result.returncode, 1)
        self.assertNotIn('upload', output)
        self.assertIn(f'{conflict.name} has two hashes across the archives: {sha(initial.read_bytes())} and {sha(conflict.read_bytes())}',
                      (self.work / 'evidence/toolchain-fill.txt').read_text())

    def test_a_runner_only_mirror_is_refilled_after_failing_the_minimal_status_proof(self):
        incomplete = self.zipped(self.mirror, 'incomplete.zip')
        result, calls, output = self.fill('fill', incomplete)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(output.get('upload'), 'true')
        evidence = self.work / 'evidence'
        self.assertIn('PROOF STAGE passed', (evidence / 'toolchain-existing-proof.txt').read_text())
        failure = (evidence / 'toolchain-existing-minimal-proof.txt').read_text()
        self.assertIn(f'{CLOSURE_DEB}  File not found', failure)
        self.assertIn('the minimal-status proof failed at download', (evidence / 'toolchain-fill.txt').read_text())
        self.assertTrue(any(call[0] == 'closure' for call in calls))
        with tarfile.open(self.work / 'toolchain-upload/toolchain-mirror.tar') as archive:
            self.assertIn(CLOSURE_DEB, archive.getnames())

    def test_an_existing_mirror_can_pass_both_proofs_with_unused_pool_files(self):
        closed = self.root / 'closed-with-extra'
        tm.build(self.root / 'lists', [self.root / 'archives', self.closure], self.root / 'source', self.root / 'indexes',
                 closed, self.config, self.config_sha, {})
        (closed / 'pool/extra.deb').write_bytes(b'unused')
        tm.write_manifest(closed, self.config, self.config_sha, {})
        zipped = self.zipped(closed, 'extra.zip')
        for mode in ('renew', 'fill'):
            with self.subTest(mode=mode):
                result, calls, _ = self.fill(mode, zipped)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual({call[0] for call in calls}, {'mirror'})
                report = (self.work / 'evidence/toolchain-fill.txt').read_text()
                self.assertIn('the proof read only manifest pool files (1 unused)', report)
                self.assertIn('the newest mirror passed both proofs', report)
            for path in (self.work / '.work', self.work / 'evidence', self.work / 'toolchain-upload', self.root / 'fetched'):
                shutil.rmtree(path, ignore_errors=True)
            (self.root / 'apt.log').unlink()

    def test_a_new_mirror_accounts_for_archives_read_by_only_one_of_its_proofs(self):
        (self.served['archives'] / pathlib.Path(RUNNER_DEB).name).write_bytes(RUNNER_BYTES)
        result, _, output = self.fill('fill', FAKE_RUNNER_EXTRA='1')
        self.assertEqual(result.returncode, 0, result.stdout[-2000:] + result.stderr[-2000:])
        self.assertEqual(output.get('upload'), 'true')
        evidence = self.work / 'evidence'
        minimal_used = set((evidence / 'toolchain-mirror-used.txt').read_text().splitlines())
        runner_used = set((evidence / 'toolchain-mirror-runner-used.txt').read_text().splitlines())
        self.assertEqual(minimal_used - runner_used, {CLOSURE_DEB})
        self.assertEqual(runner_used - minimal_used, {RUNNER_DEB})

    def test_closure_seeding_copies_an_archive_when_the_link_fails(self):
        fail_link = self.bin / 'ln'
        fail_link.write_text('#!/usr/bin/bash\nexit 1\n')
        fail_link.chmod(0o755)
        result, _, output = self.fill('fill')
        self.assertEqual(result.returncode, 0, result.stdout[-2000:] + result.stderr[-2000:])
        self.assertEqual(output.get('upload'), 'true')
        copied = self.work / '.work/toolchain-fill/closure/cache/archives' / pathlib.Path(DEB).name
        original = self.work / '.work/apt/network/cache/archives' / copied.name
        self.assertEqual(copied.read_bytes(), original.read_bytes())
        self.assertFalse(copied.samefile(original))

    def test_a_proven_mirror_is_uploaded_again_only_when_due_and_no_mirror_fails_the_renewal(self):
        closed = self.root / 'closed'
        tm.build(self.root / 'lists', [self.root / 'archives', self.closure], self.root / 'source', self.root / 'indexes',
                 closed, self.config, self.config_sha, {})
        good = self.zipped(closed, 'good.zip')
        outcome = lambda left: dict(status='found', name='n', listed=1, dropped=[], candidates=[
            dict(artifact=100, run=7, created_at='2026-11-30T00:00:00Z', days_left=left)])
        for mode, left, uploaded in (('renew', tm.RETENTION_DAYS / 2 + 0.1, False), ('renew', tm.RETENTION_DAYS / 2 - 0.1, True),
                                     ('fill', tm.RETENTION_DAYS / 2 + 0.1, False), ('fill', tm.RETENTION_DAYS / 2 - 0.1, True)):
            for leftover in ('.work', 'evidence', 'toolchain-upload'):
                shutil.rmtree(self.work / leftover, ignore_errors=True)
            shutil.rmtree(self.root / 'fetched', ignore_errors=True)
            (self.root / 'apt.log').unlink(missing_ok=True)
            (self.work / '.work').mkdir()
            shutil.move(self.fetched(good, outcome=outcome(left)), self.work / '.work/toolchain-fetch')
            result, calls, output = self.fill(mode)
            with self.subTest(mode=mode, left=left):
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(output.get('upload'), 'true' if uploaded else None)
                self.assertEqual((self.work / 'toolchain-upload/toolchain-mirror.tar').exists(), uploaded)
                # A mirror that is there is proven and never installed from; the snapshot server is not asked.
                self.assertEqual({call[0] for call in calls}, {'mirror'})
                self.assertEqual([call for call in calls if self.changes_packages(call)], [])
        shutil.rmtree(self.work / '.work')
        shutil.rmtree(self.work / 'evidence')
        (self.root / 'apt.log').unlink()
        result, calls, output = self.fill('renew')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('::error title=Tool mirror::No mirror named', result.stdout)
        self.assertIn('check_build=toolchain-cache', result.stdout)
        self.assertEqual((calls, output.get('upload')), ([], None))


class WorkflowShapeTest(unittest.TestCase):
    def test_every_install_site_fetches_first_and_only_the_fetch_step_holds_a_token_for_it(self):
        sites = 0
        for name, job in WORKFLOW['jobs'].items():
            steps = job['steps']
            installs = [index for index, step in enumerate(steps) if 'install-tools.sh' in step.get('run', '')]
            fetches = [index for index, step in enumerate(steps) if 'toolchain_mirror.py' in step.get('run', '')]
            with self.subTest(job=name):
                self.assertEqual(len(installs), 1 if name in INSTALL_JOBS else 0)
                self.assertEqual(len(fetches), 1 if name in INSTALL_JOBS + ('toolchain-cache',) else 0)
                for index in fetches:
                    self.assertEqual(steps[index], FETCH_STEP)
                    self.assertEqual(job['permissions'].get('actions'), 'read')
                for index in installs:
                    sites += 1
                    self.assertEqual(fetches, [index - 1])
                    # The step that unpacks and checks the candidates holds no token.
                    self.assertNotIn('GH_TOKEN', json.dumps(steps[index].get('env', {})))
                    self.assertNotIn('secrets.', steps[index]['run'])
                    self.assertIn('bash os/ci/install-tools.sh\n', steps[index]['run'])
        self.assertEqual(sites, 10)

    def test_no_job_restores_a_cache_and_only_the_fill_and_the_renewal_upload_a_mirror(self):
        for path in (ROOT / '.github/workflows').glob('*.yml'):
            if path.name != 'mod.yml':
                self.assertNotIn('actions/cache', path.read_text(), path.name)
        uploaders = {}
        for workflow, document in (('os-image.yml', WORKFLOW), ('tool-mirror.yml', RENEWAL)):
            for name, job in document['jobs'].items():
                text = yaml.dump(job)
                if 'toolchain-fill.sh' in text or 'toolchain-upload' in text or 'steps.mirror' in text:
                    uploaders[workflow, name] = job
        self.assertEqual(sorted(uploaders), [('os-image.yml', 'toolchain-cache'), ('tool-mirror.yml', 'renew')])
        for (workflow, name), job in uploaders.items():
            with self.subTest(job=name):
                self.assertEqual(job['permissions'], {'contents': 'read', 'actions': 'read'})
                self.assertEqual(job['steps'][0]['with'], {'persist-credentials': 'false'})
                self.assertEqual([step for step in job['steps'] if step.get('env', {}).get('GH_TOKEN')], [FETCH_STEP])
                fill, = [step for step in job['steps'] if 'toolchain-fill.sh' in step.get('run', '')]
                self.assertEqual((fill['id'], fill['run']), ('mirror', 'bash os/ci/toolchain-fill.sh ' + ('fill' if name == 'toolchain-cache' else 'renew')))
                upload, = [step for step in job['steps'] if step.get('with', {}).get('path') == 'toolchain-upload/toolchain-mirror.tar']
                self.assertTrue(upload['uses'].startswith('actions/upload-artifact@ea165f8d65b6e75b540449e92b4886f43607fa02'))
                self.assertEqual(upload['if'], "steps.mirror.outputs.upload == 'true'")
                # The name and the retention are the module's, never a number written into a workflow.
                self.assertEqual(upload['with'], {'name': '${{ steps.mirror.outputs.name }}', 'path': 'toolchain-upload/toolchain-mirror.tar',
                                                  'retention-days': '${{ steps.mirror.outputs.retention_days }}', 'if-no-files-found': 'error'})
                self.assertLess(job['steps'].index(fill), job['steps'].index(upload))
                for word in ('podman', 'cosign', 'skopeo', 'publish.sh', 'check-build.sh', 'packages: write', 'id-token'):
                    self.assertNotIn(word, yaml.dump(job))
        self.assertEqual(RENEWAL[True if True in RENEWAL else 'on'], {'schedule': [{'cron': '23 4 * * *'}], 'workflow_dispatch': ''})
        self.assertIn('.github/workflows/tool-mirror.yml', tm.WORKFLOWS)

    def test_the_fill_script_asks_for_the_upload_only_after_every_proof(self):
        script = (ROOT / 'os/ci/toolchain-fill.sh').read_text()
        self.assertEqual(script.count("echo 'upload=true'"), 1)
        order = [script.index(part) for part in (
            'ARESOS_TOOLCHAIN_ROUTE=network install_tools', 'learn_closure "$PWD/', 'indexes .work/apt/network/lists',
            '"${tool[@]}" build ', 'prove_pool minimal-status "$work/proof" evidence/toolchain-mirror-proof.txt',
            'prove_pool runner-status "$work/runner-proof" evidence/toolchain-mirror-runner-proof.txt',
            '"${tool[@]}" complete "$mirror" "$work/proof/used.txt" "$work/runner-proof/used.txt"',
            '"${tool[@]}" same-policy ', 'ARESOS_TOOLCHAIN_STATUS="$work/minimal-status" "${tool[@]}" negative ',
            "ask_for_upload 'a new mirror was filled and proven")]
        self.assertEqual(order, sorted(order))
        self.assertTrue(script.rstrip().endswith("ask_for_upload 'a new mirror was filled and proven, and its damaged copies were refused'"))
        renewal = script[script.index('if opened='):script.index('if [[ $mode == renew ]]')]
        self.assertLess(renewal.index('prove_pool minimal-status "$work/existing-minimal"'), renewal.index('ask_for_upload'))
        self.assertIn('echo "retention_days=$("${tool[@]}" retention)"', script)

    def test_the_new_mode_runs_its_own_job_in_its_own_queue(self):
        sys.path.insert(0, str(ROOT / 'os/tests'))
        from test_owner_staged_release import condition
        for name, job in WORKFLOW['jobs'].items():
            for branch in ('main', 'pkg/367-tool-cache', 'pkg/42-release-28'):
                ran = condition(job['if'], mode='', **{'github.ref_name': branch, 'inputs.check_build': 'toolchain-cache'})
                self.assertEqual(ran, name == 'toolchain-cache', (name, branch))
        fill = WORKFLOW['jobs']['toolchain-cache']
        self.assertEqual(fill['timeout-minutes'], '300')
        # Review 1, N4: the patience (240) ends inside the fill step's limit (270), and the step limits leave the
        # cleanup and the always() evidence steps time before the job's limit cuts them.
        step, = [step for step in fill['steps'] if step.get('id') == 'mirror']
        self.assertEqual((step['timeout-minutes'], step['env']['ARESOS_APT_PATIENCE']), ('270', '240'))
        limits = [int(step['timeout-minutes']) for step in fill['steps'] if 'timeout-minutes' in step]
        self.assertEqual(limits, [5, 270])
        self.assertGreaterEqual(int(fill['timeout-minutes']) - sum(limits), 25)
        for other in ('inputs.release_28', 'inputs.release_27', 'inputs.dry_run_28', 'inputs.checks_only', 'inputs.release_13'):
            self.assertFalse(condition(fill['if'], mode='', **{'github.ref_name': 'main', 'inputs.check_build': 'toolchain-cache', other: True}))
        self.assertFalse(condition(fill['if'], mode='probe', **{'github.ref_name': 'main', 'inputs.check_build': 'toolchain-cache'}))
        self.assertIn('toolchain-cache', WORKFLOW[True if True in WORKFLOW else 'on']['workflow_dispatch']['inputs']['check_build']['options'])
        group = re.fullmatch(r'\$\{\{ (.*) \}\}', WORKFLOW['concurrency']['group']).group(1)
        def queue(mode):
            text = group.replace('inputs.check_build', repr(mode)).replace('github.ref', "'R'").replace('github.sha', "'S'")
            text = re.sub(r"format\('([^']*)', ([^)]*)\)", r"'\1'.format(\2)", text).replace('&&', ' and ').replace('||', ' or ')
            return eval(text, {'__builtins__': {}}, {})
        self.assertEqual([queue(mode) for mode in ('', 'resolve', 'resolve-deskflow-stable', 'build', 'control', 'deskflow',
                                                  'bench', 'toolchain-cache', 'package-store')],
                         ['os-image-R'] * 6 + ['os-bench-R-S', 'os-toolchain-R', 'os-package-store-R'])
        self.assertEqual(WORKFLOW['concurrency']['cancel-in-progress'], 'false')

    def test_whatever_else_is_set_a_toolchain_cache_dispatch_starts_no_job_but_the_fill(self):
        # Review 1, S2: such a run sits in the fill's queue (os-toolchain-<ref>), not the ref's own. These four jobs
        # excluded bench but not the new mode; each setting below starts its job without the new mode.
        sys.path.insert(0, str(ROOT / 'os/tests'))
        from test_owner_staged_release import condition
        starts = {'regressions': dict(mode='', **{'inputs.checks_only': True}),
                  'model': dict(mode='', **{'inputs.checks_only': True}),
                  'switch': dict(mode='', **{'inputs.switch_from_run': '123'}),
                  'rehearsal': dict(mode='probe')}
        for name, settings in starts.items():
            settings = {**settings, 'github.ref_name': 'pkg/367-tool-cache'}
            with self.subTest(job=name):
                self.assertTrue(condition(WORKFLOW['jobs'][name]['if'], **settings))
                self.assertFalse(condition(WORKFLOW['jobs'][name]['if'], **settings, **{'inputs.check_build': 'toolchain-cache'}))
        # Every branch a gate names, every rehearsal mode, and each other input on its own.
        gates = ' '.join(job['if'] for job in WORKFLOW['jobs'].values())
        branches = {'main', 'pkg/367-tool-cache'} | set(re.findall(r"github\.ref_name [!=]= '([^']+)'", gates))
        self.assertGreaterEqual(len(branches), 8)
        modes = ('', 'probe', 'update', 'release-28', 'reorder-probe', 'ways-back', 'tools-local', 'owner-tools', 'part-b', 'keyboard')
        others = [{}, {'inputs.switch_from_run': '123'}] + [{flag: True} for flag in (
            'inputs.checks_only', 'inputs.release_13', 'inputs.release_27', 'inputs.release_28', 'inputs.dry_run_28')]
        for branch, mode, other in itertools.product(sorted(branches), modes, others):
            values = {'github.ref_name': branch, 'inputs.check_build': 'toolchain-cache', **other}
            started = [name for name, job in WORKFLOW['jobs'].items() if name != 'toolchain-cache' and condition(job['if'], mode=mode, **values)]
            self.assertEqual(started, [], (branch, mode, other))


if __name__ == '__main__':
    unittest.main()
