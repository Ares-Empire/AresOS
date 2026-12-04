"""Package 375 image comparison with Git inputs and stand-ins for the mounted images and RPMs."""
from contextlib import ExitStack
import gzip
import hashlib
import importlib.util
import json
import os
import pathlib
import re
import shlex
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import test_release29 as r29
from test_release28 import install_control_fixture

import build_tools
import image_diff
import release_diff as rd

R29 = rd.previous_release30()
MAIN = rd.git('rev-parse', '063c39f2', text=True).strip()
DRAG = rd.git('rev-parse', '6683c41d', text=True).strip()
OLD = R29['source_commit']
REVISIONS = dict(old=OLD, new=MAIN)
GIT_BYTES = rd.git_bytes
GIT = rd.git
PACKAGE_ENTRIES = {side: json.loads(GIT_BYTES(revision, rd.PACKAGES_LOCK))['packages']
                   for side, revision in REVISIONS.items()}
JAVA_FILE = 'usr/lib/jvm/java-25-openjdk/bin/java'
LIBPORTAL = 'usr/lib64/libportal.so.1'
DESKFLOW_ICON = 'usr/share/icons/hicolor/512x512/apps/org.deskflow.deskflow.png'
DESKFLOW_TRANSLATION = 'usr/share/deskflow/translations/deskflow_en.qm'
LINKER_CACHE = 'etc/ld.so.cache'
LINKER_ROWS = ('libportal.so.1 (libc6,x86-64) => /usr/lib64/libportal.so.1',
               'libportal.so.1 (libc6,x86-64) => /usr/lib64/other/libportal.so.1')
CHROME_LOCKS = dict(old=GIT_BYTES(OLD, rd.CHROME_LOCK), new=(r29.ROOT / rd.CHROME_LOCK).read_bytes())
CHROME_BINARY = 'usr/lib/opt/google/chrome/chrome'
CHROME_DESKTOP = 'usr/share/applications/google-chrome.desktop'
CHROME_FIXTURE = r29.ROOT / 'os/tests/fixtures/chrome-158-rpm-files.tsv'


def fixture_chrome_verify(paths):
    return '\n'.join(['missing     /' + rel for rel in paths
                      if rel.startswith('opt/google/') or rel == 'etc/cron.daily/google-chrome']
                     + ['....L....    /usr/bin/google-chrome-stable'])


class ChromePayload30Test(unittest.TestCase):
    def test_real_chrome_rpm_paths_are_bound_and_mapped(self):
        raw = CHROME_FIXTURE.read_text()
        records = rd.rpm_files(raw)
        self.assertEqual(len(records), 268)
        self.assertEqual(sum(rel.startswith('opt/google/') for rel in records), 259)
        inventory = {}
        for rel, (row,) in records.items():
            if rel in rd.CHROME_LINKS or rel == rd.CHROME_CRON:
                continue
            dest = 'usr/lib/' + rel if rel.startswith('opt/google/') else rel
            kind = stat.S_IFMT(row['mode'])
            value = dict(kind=kind, mode=stat.S_IMODE(row['mode']), uid=0, gid=0, xattrs={})
            if kind == stat.S_IFREG:
                value.update(sha256=row['digest'], bytes=row['size'])
            if kind == stat.S_IFLNK:
                value['target'] = row['target']
            inventory[dest] = value
        inventory['usr/lib/opt/google'] = dict(kind=stat.S_IFDIR, mode=0o755, uid=0, gid=0, xattrs={})
        inventory['etc/default/google-chrome'] = dict(kind=stat.S_IFREG, mode=0o644, uid=0, gid=0,
                                                     xattrs={}, sha256=hashlib.sha256(rd.CHROME_DEFAULTS).hexdigest())
        for rel, target in (rd.CHROME_LINKS | rd.CHROME_NSS_LINKS).items():
            inventory[rel] = dict(kind=stat.S_IFLNK, mode=0o777, uid=0, gid=0, xattrs={}, target=target)

        query = {
            ('-ql', rd.CHROME_NEVRA_30): '\n'.join('/' + rel for rel in records),
            ('-q', '--qf', rd.CHROME_RPM_FILE_FORMAT, rd.CHROME_NEVRA_30): raw,
            ('-q', '--qf', r'[%{FILESTATES:fstate}|%{FILENAMES}\n]', rd.CHROME_NEVRA_30):
                '\n'.join('normal|/' + rel for rel in records),
        }

        def command(*args):
            operation = args[args.index('image') + 1:]
            if operation == ('-V', '--nomtime', rd.CHROME_NEVRA_30):
                raise subprocess.CalledProcessError(1, args, output=fixture_chrome_verify(records))
            return query[operation]

        with patch.object(image_diff, 'command', side_effect=command):
            paths, evidence = rd.package_payload30('image', [rd.CHROME_NEVRA_30], inventory)
        self.assertEqual(len(paths), 265)
        self.assertIn(CHROME_DESKTOP, paths)
        self.assertIn(rd.CHROME_SANDBOX, paths)
        self.assertEqual(inventory[rd.CHROME_SANDBOX]['mode'], 0o4755)
        self.assertEqual(evidence['payload'][rd.CHROME_NEVRA_30]['verification']['line_count'], 261)


def desktop_lock(revision):
    return json.loads(GIT_BYTES(revision, 'os/minecraft/desktop.lock.json'))


def jar_row(lock):
    return next(row for row in lock['mods'] if row['file'] == 'aresos.jar')


class Source30Test(unittest.TestCase):
    def source_checkout(self, revision, stack):
        def fixture_git(*args, **kwargs):
            args = tuple(revision + arg[4:] if arg == 'HEAD' or arg.startswith('HEAD:') else arg for arg in args)
            if args[:2] in (('diff', '--name-only'), ('ls-files', '--others')):
                return ''
            return GIT(*args, **kwargs)

        stack.enter_context(patch.object(rd, 'git', side_effect=fixture_git))
        stack.enter_context(patch.dict(os.environ, GITHUB_SHA=revision))
        stack.enter_context(patch.object(rd, 'changed_build_context29', return_value=[]))

    def test_record_and_cut_keep_the_historical_sources(self):
        with ExitStack() as stack:
            self.source_checkout(MAIN, stack)
            evidence, problems = rd.verify_source30(R29, MAIN)
            self.assertEqual(problems, [])
            self.assertEqual({row['path'] for row in R29['source_trees']}, set(rd.IMAGE_SOURCES_29))
            self.assertEqual(evidence['differing'], [])
            damaged = dict(R29, source_trees=R29['source_trees'][1:])
            self.assertIn('release 29 source', rd.verify_source30(damaged, MAIN)[1][0])
        self.assertIn('@sha256:c00eda36a96459f8', R29['reference'])
        self.assertTrue(R29['signature']['identity'].endswith('@refs/heads/pkg/331-release-29'))
        with patch.object(pathlib.Path, 'read_bytes', return_value=b'{}'):
            with self.assertRaisesRegex(AssertionError, 'record hash differs'):
                rd.previous_release30()

    def test_build_source_list_covers_actual_inputs(self):
        for revision, recipe in ((MAIN, 'mod-build.sh'),):
            with self.subTest(recipe=recipe), ExitStack() as stack:
                self.source_checkout(revision, stack)
                container = GIT_BYTES(revision, 'os/Containerfile').decode()
                build = GIT_BYTES(revision, 'os/build.sh').decode()
                source = GIT_BYTES(revision, 'os/' + recipe).decode()
                paths = {'os/' + path.rstrip('/') for line in container.splitlines()
                         if line.startswith('COPY ') and not line.startswith('COPY --')
                         for path in shlex.split(line)[1:-1] if path != '.'}
                paths.update(pathlib.PurePosixPath('os', path).as_posix() for path in re.findall(
                    r'/tmp/aresos/([\w.-]+(?:/[\w.-]+)?)', container + build))
                # ci and input-portal must be absent in COPY ., and Control comes from the source stage.
                paths -= {'os/ci', 'os/control', 'os/input-portal'}
                self.assertIn("os_dir / 'gh.lock.json'", build)
                paths.update(('os/.containerignore', 'os/manifest/base.json', 'os/gh.lock.json', 'os/keys', 'os/minecraft',
                              '.gitattributes', 'os/ci/build-mod.sh', 'os/ci/release28-alternatives.json',
                              'os/deskflow-stable.json', 'os/deskflow-rpm.sh'))
                tar, = [line for line in source.replace('\\\n', '').splitlines() if line.strip().startswith('tar -xzf ')]
                for arg in shlex.split(tar):
                    if not arg.startswith('$root/'):
                        continue
                    prefix, braces, names = arg.removeprefix('$root/').partition('{')
                    if braces:
                        paths.update(prefix + name for name in names.removesuffix('}').split(','))
                    else:
                        paths.add(prefix)
                # The context list names the tree when build.sh uses individual files within it.
                paths = {path for path in paths if not any(parent.as_posix() in paths
                         for parent in pathlib.PurePosixPath(path).parents)}
                evidence, problems = rd.verify_source30(R29, revision)
                self.assertEqual(problems, [])
                self.assertEqual({row['path'] for row in evidence['source_trees']}, paths)

    def test_wrong_prebuilt_identity_stops_source_verification(self):
        with ExitStack() as stack:
            self.source_checkout(MAIN, stack)
            lock = desktop_lock(MAIN)
            jar_row(lock)['prebuilt']['identity']['mod_tree'] = 'a' * 40
            stack.enter_context(patch.object(rd, 'git_bytes', side_effect=lambda revision, path:
                json.dumps(lock).encode() if (revision, path) == (MAIN, 'os/minecraft/desktop.lock.json')
                else GIT_BYTES(revision, path)))
            _, problems = rd.verify_source30(R29, MAIN)
            self.assertEqual(len(problems), 1)
            self.assertIn('361 and 368d mod pin: identity mod_tree differs', problems[0])

    def test_mod_renewal_can_only_change_its_own_pin(self):
        old = GIT_BYTES(OLD, 'os/minecraft/desktop.lock.json')
        lock = desktop_lock(OLD)
        jar = jar_row(lock)
        jar['sha256'] = 'b' * 64
        self.assertTrue(rd.mod_pin_only30(old, json.dumps(lock)))
        jar['prebuilt'] = {'image': 'store fixture'}
        self.assertTrue(rd.mod_pin_only30(old, json.dumps(lock)))
        # A release takes the checked jar from the store, so a pin without it, or with a made-up one, stops.
        for pinned in (True, False):
            if not pinned:
                del jar['prebuilt']
            with self.subTest(pinned=pinned), self.assertRaisesRegex(ValueError, 'prebuilt pin'):
                rd.mod_pin30(MAIN, json.dumps(lock))
        lock['prism']['sha256'] = 'c' * 64
        self.assertFalse(rd.mod_pin_only30(old, json.dumps(lock)))

    def test_real_labwc_locks_are_the_releases_own_rebuilds(self):
        old, _ = rd.labwc_pin30(OLD)
        new, _ = rd.labwc_pin30(MAIN)
        self.assertIn('.aresos1.', old['nevra'])
        self.assertNotEqual(new['nevra'], old['nevra'])
        self.assertEqual(old['replaces'], new['replaces'])


class Comparison30Test(unittest.TestCase):
    write = r29.ImageDiffTest.write
    link = r29.ImageDiffTest.link
    install_alternatives = r29.ImageDiffTest.install_alternatives
    install_labwc = r29.ImageDiffTest.install_labwc
    rpm_record = r29.ImageDiffTest.rpm_record

    @classmethod
    def setUpClass(cls):
        work = pathlib.Path(cls.enterClassContext(tempfile.TemporaryDirectory()))
        cls.control = {}
        for revision in (OLD, MAIN, DRAG):
            source, root = work / revision, work / (revision + '-image')
            source.mkdir()
            rd.control_source29(revision, source, chrome=True)
            record = install_control_fixture(root, source, revision)
            spec = importlib.util.spec_from_file_location('pack', source / 'control/chrome/packaging/pack.py')
            pack = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(pack)
            bundle = root / rd.CHROME_BUNDLE_29
            record['chrome_extension'] = pack.write(source / 'control/chrome/extension', bundle)
            record['chrome_extension']['files'] = {f'/{rd.CHROME_BUNDLE_29}/{p.name}': dict(mode='0644', sha256=rd.file_sha256(p))
                                                   for p in bundle.iterdir()}
            (root / rd.CONTROL_RECORD).write_text(json.dumps(record))
            cls.control[revision] = root

    def fixture(self, stack, candidate=MAIN):
        self.work = pathlib.Path(stack.enter_context(tempfile.TemporaryDirectory()))
        self.versions = dict(old=OLD, new=candidate)
        self.roots = {side: self.work / side for side in ('old', 'new', 'base')}
        self.roots['base'].mkdir()
        self.mounts = {R29['reference']: 'old', rd.NEW: 'new', R29['base']: 'base'}
        self.rpms, self.labwc_locks, self.labwc_lists, self.labwc_records = {}, {}, {}, {}
        self.payloads, self.jar_pins, self.owners = {}, {}, {}
        self.rpm_states, self.source_overrides = {}, {}
        self.rpm_verification_error = None
        self.chrome_verify_extra = ''
        self.linker_rows = dict(installed=LINKER_ROWS, rebuilt=LINKER_ROWS)
        self.linker_command_failure = None
        self.portal_bytes = b'stand-in portal executable'
        self.portal_pin = (hashlib.sha256(self.portal_bytes).hexdigest() + f'  /{rd.PORTAL_BINARY}\n').encode()
        self.gh_bytes = b'stand-in gh executable'
        self.gh_pin = json.loads(GIT_BYTES(MAIN, rd.GH_LOCK_29))['binary_sha256']
        for side, revision in self.versions.items():
            shutil.copytree(self.control[revision], self.roots[side], symlinks=True)
            self.labwc_lock = self.labwc_locks[side] = json.loads(GIT_BYTES(revision, rd.LABWC_LOCK_29))
            ids = r29.REBUILT_IDS if side == 'new' else {rel: self.old_id(rel) for rel in r29.REBUILT_IDS}
            self.install_labwc(side, ids)
            if side == 'old':
                for name in rd.LABWC_BINS_29:
                    raw = (self.roots[side] / name[1:]).read_bytes()
                    self.labwc_lock['result']['normalized_sha256'][name] = r29.r311.normalized(raw)
                    self.labwc_lock['result']['loaded_sha256'][name] = r29.r311.loaded(raw)
            installed = {row['nevra']: rd.rpm_name(row['nevra']) for row in PACKAGE_ENTRIES[side]}
            del installed[rd.LABWC_FEDORA_29]
            installed[self.labwc_lock['result']['nevra']] = 'labwc'
            chrome = json.loads(CHROME_LOCKS[side])['nevra']
            installed[chrome] = rd.CHROME_PACKAGE
            self.rpms[side] = installed
            self.write(side, rd.LABWC_RECORD, self.lock_bytes(side))
            self.write(side, rd.MANIFEST + 'packages.lock.json', json.dumps(dict(packages=PACKAGE_ENTRIES[side]), indent=2) + '\n')
            self.write(side, rd.MANIFEST + 'packages.txt', '\n'.join(sorted(installed)) + '\n')
            self.write(side, rd.GH_BINARY_29, self.gh_bytes, 0o755)
            self.write(side, rd.GH_RECORD_29, GIT_BYTES(revision, rd.GH_LOCK_29))
            self.write(side, rd.GH_LICENCE_29, GIT_BYTES(revision, 'os/config/' + rd.GH_LICENCE_29))
            raw = b'fixture R30 jar' if side == 'new' else b'fixture R29 jar'
            self.install_mod(side, raw)
            terminal = 'usr/share/aresos/apps/terminal.json'
            self.write(side, terminal, GIT_BYTES(revision, 'os/config/' + terminal))
            tree = rd.config_tree(revision)
            for rel in (rd.CONFIG_REASONS_30.keys() | {rd.GUARDIAN_UNIT, rd.CONSOLE_KEYMAP_UNIT, rd.GUARDIAN_DROPIN}) & tree.keys():
                self.write(side, rel, GIT_BYTES(revision, 'os/config/' + rel), int(tree[rel][0][-3:], 8))
            for pair in (rd.GUARDIAN_LINK, rd.CONSOLE_KEYMAP_LINK, rd.DESKTOP_COMMAND, rd.PRISM_COMMAND):
                self.link(side, pair)
            for name in ('masked-system-units.txt', 'masked-user-units.txt', 'updater-allowlist.json'):
                self.write(side, 'usr/share/aresos/policy/' + name, GIT_BYTES(revision, 'os/policy/' + name))
            for name, (raw, mode) in r29.ImageDiffTest.ACCOUNT_FILES.items():
                for suffix in ('', '-'):
                    self.write(side, 'etc/' + name + suffix, raw, mode)
            groups = json.loads(GIT_BYTES(revision, rd.ALTERNATIVES_MANIFEST_28))['groups']
            self.install_alternatives(side, groups)
            self.write(side, JAVA_FILE, f'fixture {side} Java', 0o755)
            self.write(side, 'usr/lib64/java-nss.cfg', f'fixture {side} Java adapter')
            self.write(side, rd.RPM_DATABASE, side)
            self.write(side, LINKER_CACHE, f'fixture {side} linker cache')
            self.payloads[side] = {
                'java-25-openjdk-headless': {JAVA_FILE: self.rpm_record(side, JAVA_FILE)},
                'java-25-openjdk-crypto-adapter': {'usr/lib64/java-nss.cfg': self.rpm_record(side, 'usr/lib64/java-nss.cfg')},
            }
            self.install_chrome(side)
            rpm_rows = self.payloads[side][rd.CHROME_PACKAGE].values()
            raw = '\n'.join(sorted('\t'.join(row) for row in rpm_rows)) + '\n'
            stack.enter_context(patch.dict(rd.CHROME_HEADER_SHA256_30, {chrome: hashlib.sha256(raw.encode()).hexdigest()}))
        for rel in rd.COUNTME_30:
            self.write('old', rel, 'countme marker\n')
        (self.roots['new'] / 'var/lib/dnf').mkdir(parents=True, exist_ok=True)
        for rel, (source, mode) in rd.PORTAL_FILES.items():
            self.write('new', rel, GIT_BYTES(MAIN, 'os/input-portal/' + source), mode)
        for directory in ('usr/share/dbus-1/services', 'usr/share/xdg-desktop-portal/portals', 'usr/share/applications'):
            (self.roots['old'] / directory).mkdir(parents=True, exist_ok=True)
        self.write('new', rd.PORTAL_BINARY, self.portal_bytes, 0o755)
        self.write('new', rd.PORTAL_RECORD, self.portal_pin)
        for package, rel in (('libportal', LIBPORTAL), ('deskflow', 'usr/bin/deskflow')):
            self.write('new', rel, f'fixture {package}', 0o755)
            self.payloads['new'][package] = {rel: self.rpm_record('new', rel)}
        # The RPM header has Fedora's original desktop entry, while config supplies the guarded one.
        original = self.rpm_record('new', rd.DESKFLOW_ENTRY)
        original[6] = '1' * 64
        self.payloads['new']['deskflow'][rd.DESKFLOW_ENTRY] = original
        self.write('new', DESKFLOW_TRANSLATION, 'fixture Deskflow translation')
        self.write('new', DESKFLOW_ICON, 'fixture Deskflow icon')
        for rel in (DESKFLOW_TRANSLATION, DESKFLOW_ICON):
            self.payloads['new']['deskflow'][rel] = self.rpm_record('new', rel)
        (self.roots['old'] / DESKFLOW_ICON).parent.mkdir(parents=True)
        for side in self.versions:
            self.write(side, rd.ICON_CACHE_30, f'fixture {side} icon cache')
        self.link('new', rd.AFTER_UPDATE_LINK)
        offenders = r29.audit.offenders
        for side, revision in self.versions.items():
            allowlist = json.loads(GIT_BYTES(revision, 'os/policy/updater-allowlist.json'))
            with patch.object(r29.audit, 'offenders', side_effect=lambda units, _: offenders(units, allowlist)):
                r29.ImageDiffTest.write_audit(self, side)

        def git_bytes(revision, rel):
            if (revision, rel) in self.source_overrides:
                return self.source_overrides[revision, rel]
            side = next((name for name, sha in self.versions.items() if sha == revision), None)
            if side and rel == rd.LABWC_LOCK_29:
                return self.lock_bytes(side)
            if side and rel == rd.CHROME_LOCK:
                return CHROME_LOCKS[side]
            if side and rel == 'os/minecraft/desktop.lock.json':
                lock = desktop_lock(revision)
                jar_row(lock)['sha256'] = self.jar_pins[side]
                return (json.dumps(lock, indent=2) + '\n').encode()
            if side == 'new' and rel == rd.PORTAL_PIN:
                return self.portal_pin
            return GIT_BYTES(revision, rel)

        stack.enter_context(patch.object(rd, 'git_bytes', side_effect=git_bytes))
        stack.enter_context(patch.object(image_diff, 'inventory', side_effect=self.inventory))
        stack.enter_context(patch.object(rd, 'entry', side_effect=self.entry))
        stack.enter_context(patch.dict(os.environ, GITHUB_SHA=candidate))
        stack.enter_context(patch.object(rd, 'main_merge_base', return_value=candidate))
        self.verify_source = stack.enter_context(patch.object(rd, 'verify_source30', return_value=({'merge_base': candidate}, [])))
        self.commands = stack.enter_context(patch.object(image_diff, 'command', side_effect=self.command))

    @staticmethod
    def old_id(rel):
        return {'usr/bin/labwc': '52' + '1a' * 19, 'usr/bin/labnag': 'fe' + '2b' * 19}[rel]

    def lock_bytes(self, side):
        return (json.dumps(self.labwc_locks[side], indent=2) + '\n').encode()

    def install_chrome(self, side):
        self.write(side, rd.CHROME_RECORD, CHROME_LOCKS[side])
        self.write(side, 'etc/default/google-chrome', rd.CHROME_DEFAULTS)
        for rel, target in (rd.CHROME_LINKS | rd.CHROME_NSS_LINKS).items():
            self.link(side, (rel, target))
        self.write(side, CHROME_BINARY, f'fixture {side} Chrome', 0o755)
        self.write(side, rd.CHROME_SANDBOX, 'fixture Chrome sandbox', 0o4755)
        self.write(side, CHROME_DESKTOP, 'fixture Chrome desktop entry')
        records = {}
        for rel in (CHROME_BINARY, rd.CHROME_SANDBOX, CHROME_DESKTOP, 'usr/lib/opt/google/chrome'):
            original = rel.removeprefix('usr/lib/') if rel.startswith(rd.CHROME_IMAGE_OPT) else rel
            row = self.rpm_record(side, rel)
            row[0] = '/' + original
            records[original] = row
        # Preserve the packaged definitions of the three entries the build rewrites or removes.
        for line in CHROME_FIXTURE.read_text().splitlines():
            rel = line.split('\t', 1)[0][1:]
            if rel == rd.CHROME_CRON or rel in rd.CHROME_LINKS:
                records[rel] = line.split('\t')
        self.payloads[side][rd.CHROME_PACKAGE] = records

    def install_mod(self, side, raw):
        revision = self.versions[side]
        lock = desktop_lock(revision)
        pin = self.jar_pins[side] = jar_row(lock)['sha256'] = hashlib.sha256(raw).hexdigest()
        self.write(side, rd.MOD_JAR, raw)
        self.write(side, rd.DESKTOP_LOCK, json.dumps(lock, indent=2) + '\n')
        self.write(side, rd.MOD_RECORD, json.dumps(dict(sha256=pin, source_revision=revision, pinned_sha256=pin),
                                                   indent=2) + '\n')

    def typed(self, root, rel, value):
        if value is not None:
            value = dict(value, uid=self.owners.get((root.name, rel), 0), gid=0,
                         xattrs={key: data for key, data in value['xattrs'].items() if key != 'security.selinux'})
            if rel == rd.GH_BINARY_29 and value['sha256'] == hashlib.sha256(self.gh_bytes).hexdigest():
                value['sha256'] = self.gh_pin
        return value

    def inventory(self, root, inventory=image_diff.inventory):
        return {rel: self.typed(root, rel, row) for rel, row in inventory(root).items()}

    def entry(self, root, rel, entry=rd.entry):
        return self.typed(root, rel, entry(root, rel))

    def command(self, tool, action, *args):
        if tool == 'skopeo' or action != 'run':
            return r29.ImageDiffTest.command(self, tool, action, *args)
        if '--entrypoint=/usr/bin/ldconfig' in args or '--entrypoint=/usr/bin/sh' in args:
            for flag in ('--pull=never', '--network=none', '--read-only', '--rm'):
                self.assertIn(flag, args)
            if '--entrypoint=/usr/bin/ldconfig' in args:
                self.assertEqual(args[-4:], (rd.NEW, '-p', '-C', '/etc/ld.so.cache'))
                cache, path = 'installed', '/etc/ld.so.cache'
            else:
                self.assertIn('/tmp', args)
                self.assertEqual(args[-3:-1], (rd.NEW, '-ec'))
                self.assertIn('ldconfig -i -X -C /tmp/ld.so.cache', args[-1])
                self.assertIn('ldconfig -p -C /tmp/ld.so.cache', args[-1])
                cache, path = 'rebuilt', '/tmp/ld.so.cache'
            if cache == self.linker_command_failure:
                raise subprocess.CalledProcessError(23, args)
            rows = self.linker_rows[cache]
            return '\n'.join([f"{len(rows)} libs found in cache `{path}'",
                              *('\t' + row for row in rows), 'Cache generated by: ldconfig fixture'])
        if '--entrypoint=/usr/bin/python3' in args:
            at = args.index('--entrypoint=/usr/bin/python3')
            image, isolated, flag, code, source, *paths = args[at + 1:]
            side = self.mounts[image]
            self.assertEqual((isolated, flag, source), ('-I', '-c', GIT_BYTES(self.versions[side], rd.LABWC_STAGE_29).decode()))
            rooted = [str(self.roots[side] / path[1:]) for path in paths]
            output = json.loads(subprocess.check_output([sys.executable, isolated, flag, code, source, *rooted],
                                                        text=True, env=dict(os.environ, TMPDIR=str(self.work))))
            return json.dumps({path: output[fixture] for path, fixture in zip(paths, rooted)})
        image, op, *params = args[args.index('--entrypoint=/usr/bin/rpm') + 1:]
        side = self.mounts[image]
        if op == '-qa':
            return '\n'.join(f'{nevra}\t{name}' for nevra, name in self.rpms[side].items())
        if op == '-V':
            if self.rpm_verification_error in params:
                raise subprocess.CalledProcessError(1, args, output='fixture rpm verification failure')
            if rd.rpm_name(params[-1]) == rd.CHROME_PACKAGE:
                self.assertEqual(params, ['--nomtime', json.loads(CHROME_LOCKS[side])['nevra']])
                output = fixture_chrome_verify(self.payloads[side][rd.CHROME_PACKAGE])
                raise subprocess.CalledProcessError(1, args, output=output + self.chrome_verify_extra)
            return ''
        name = rd.rpm_name(params[-1])
        records = self.labwc_records[side] if name == 'labwc' else self.payloads[side][name]
        if op == '-ql':
            return '\n'.join('/' + rel for rel in sorted(records))
        self.assertEqual(op, '-q')
        if params[1] == (rd.CHROME_RPM_FILE_FORMAT if name == rd.CHROME_PACKAGE else rd.RPM_FILE_FORMAT):
            return '\n'.join('\t'.join(row) for row in records.values())
        self.assertEqual(params[1], r'[%{FILESTATES:fstate}|%{FILENAMES}\n]')
        return '\n'.join(f"{self.rpm_states.get((side, rel), 'net shared' if rel == rd.DESKFLOW_ENTRY else 'normal')}|/{rel}"
                         for rel in records)

    def diff(self, status='stopped'):
        evidence = self.work / 'evidence'
        tools = dict.fromkeys(build_tools.NAMES, sys.executable)
        if status == 'passed':
            rd.main(tools, release='30', evidence=evidence)
        else:
            with self.assertRaisesRegex(AssertionError, '^STOP:'):
                rd.main(tools, release='30', evidence=evidence)
        result = json.loads((evidence / 'result.json').read_text())
        self.assertEqual(result['status'], status)
        return evidence, result

    def test_full_comparison_explains_the_git_inputs_and_verified_payloads(self):
        for candidate in (MAIN, DRAG):
            with self.subTest(candidate=candidate), ExitStack() as stack:
                self.fixture(stack, candidate)
                evidence, result = self.diff('passed')
                self.assertEqual(result['problems'], [])
                self.assertEqual(result['unexplained'], [])
                self.assertEqual({row['change'] for row in result['packages']}, {'added', 'removed'})
                self.assertEqual(len(result['packages']), 10)
                chrome_rows = [row for row in result['packages'] if rd.rpm_name(row['nevra']) == rd.CHROME_PACKAGE]
                self.assertEqual({row['change']: row['nevra'] for row in chrome_rows},
                                 {change: json.loads(CHROME_LOCKS[side])['nevra']
                                  for change, side in (('removed', 'old'), ('added', 'new'))})
                self.assertEqual(set(result['alternatives']['old']), {'java', 'jre_openjdk', 'jre_25', 'jre_25_openjdk'})
                self.assertEqual(result['alternatives']['old'], result['alternatives']['new'])
                self.assertEqual(result['control']['source_revision'], candidate)
                self.assertEqual(result['control']['previous_revision'], OLD)
                self.assertEqual(len(result['rc_xml']['added']), 5)
                self.assertEqual(len(result['rc_xml']['removed']), 1)
                self.assertEqual(len(result['rc_xml_reasons']), 6)
                self.assertEqual(result['expected_previous_signer'], R29['signature'])
                self.assertEqual(result['linker_cache'], dict(mappings=2, matches_rebuild=True))
                self.assertEqual(set(result['generated']), rd.COUNTME_30 | rd.DNF_REPO_DIRECTORIES_30 |
                                 {LINKER_CACHE, rd.ICON_CACHE_30, rd.RPM_DATABASE})
                with gzip.open(evidence / 'classified-files.json.gz', 'rt') as stream:
                    classified = json.load(stream)
                self.assertIn('366', classified[rd.HOME_MODULES + '/search.py']['reason'])
                self.assertIn('net-shared', classified[rd.DESKFLOW_ENTRY]['reason'])
                self.assertIn('370', classified[rd.AFTER_UPDATE_LINK[0]]['reason'])
                self.assertIn('375d', classified[rd.CHROME_RECORD]['reason'])
                self.assertIn('moved from /opt/google', classified[CHROME_BINARY]['reason'])
                self.assertIn('373b', classified[rd.LABWC_RECORD]['reason'])
                for rel in ('usr/share/deskflow', 'usr/share/deskflow/translations'):
                    self.assertIn('Deskflow payload', classified[rel]['reason'])
                self.assertIn('Fedora icon trigger', classified[rd.ICON_CACHE_30]['reason'])

    def replace_in(self, side, rel, before, after):
        path = self.roots[side] / rel
        raw = path.read_text()
        self.assertIn(before, raw)
        path.write_text(raw.replace(before, after, 1))

    def change_source_pin(self, rel, edit):
        revision = self.versions['new']
        pin = json.loads(rd.git_bytes(revision, rel))
        edit(pin)
        self.source_overrides[revision, rel] = json.dumps(pin).encode()

    def retarget_java(self, *sides):
        for side in sides:
            (self.roots[side] / 'usr/bin/java').unlink()
            self.link(side, ('usr/bin/java', '/etc/alternatives/other-java'))

    def other_java(self):
        installed = self.rpms['new']
        nevra = next(nevra for nevra, name in installed.items() if name == 'java-25-openjdk-headless')
        installed[nevra.replace('25.0.5.1.2', '25.0.5.1.3')] = installed.pop(nevra)

    def wrong_labwc_lock(self, side):
        self.labwc_locks[side]['result']['loaded_sha256']['/usr/bin/labwc'] = 'd' * 64
        self.write(side, rd.LABWC_RECORD, self.lock_bytes(side))

    def retained_rpm_file(self, rel):
        self.write('old', rel, 'left behind by the old Java RPM')
        self.payloads['old']['java-25-openjdk-headless'][rel] = self.rpm_record('old', rel)
        self.write('new', rel, 'left behind by the old Java RPM')

    def replace_rc(self, raw):
        self.source_overrides[self.versions['new'], 'os/config/' + rd.RC_XML] = raw
        self.write('new', rd.RC_XML, raw)

    def unreviewed_rc_row(self, stack):
        reviewed = GIT_BYTES(MAIN, 'os/config/' + rd.RC_XML)
        raw = reviewed.replace(b'</labwc_config>', b'<resistance><screenEdgeStrength>13</screenEdgeStrength></resistance>'
                               b'</labwc_config>')
        self.replace_rc(raw)
        # Drive the row check after a matching source, image and file pin.
        stack.enter_context(patch.dict(rd.RC_XML_PINS_30, {False: hashlib.sha256(raw).hexdigest()}))

    def change_control_delta(self, stack):
        rel = 'usr/libexec/aresos-control/chrome/qualification.json'
        source = rd.control_source29
        raw = (self.roots['new'] / rel).read_bytes() + b'\n'

        def changed_source(revision, tree, **options):
            source(revision, tree, **options)
            if revision == MAIN:
                (tree / 'control/chrome/qualification.json').write_bytes(raw)

        stack.enter_context(patch.object(rd, 'control_source29', side_effect=changed_source))
        self.write('new', rel, raw)
        record = json.loads((self.roots['new'] / rd.CONTROL_RECORD).read_bytes())
        record['files']['/' + rel]['sha256'] = hashlib.sha256(raw).hexdigest()
        self.write('new', rd.CONTROL_RECORD, json.dumps(record))

    def change_control_vendor(self):
        rel = 'usr/lib/aresos-control/vendor/fixture.py'
        raw = b'# different vendor payload\n'
        self.write('new', rel, raw)
        record = json.loads((self.roots['new'] / rd.CONTROL_RECORD).read_bytes())
        record['vendor']['/' + rel]['sha256'] = hashlib.sha256(raw).hexdigest()
        self.write('new', rd.CONTROL_RECORD, json.dumps(record))

    def damage_crx_signature(self):
        from control import chrome_image

        rel = f'{rd.CHROME_BUNDLE_29}/extension.crx'
        raw = bytearray((self.roots['new'] / rel).read_bytes())
        size = int.from_bytes(raw[8:12], 'little')
        proof = chrome_image.fields(raw[12:12 + size])[0][1]
        signature = chrome_image.fields(proof)[1][1]
        raw[raw.index(signature, 12)] ^= 1
        self.write('new', rel, bytes(raw))
        record = json.loads((self.roots['new'] / rd.CONTROL_RECORD).read_bytes())
        bundle = record['chrome_extension']
        bundle['crx_sha256'] = bundle['files']['/' + rel]['sha256'] = hashlib.sha256(raw).hexdigest()
        self.write('new', rd.CONTROL_RECORD, json.dumps(record))

    def bad_image_cases(self):
        alternatives = rd.ALTERNATIVES_ADMIN + 'java'
        countme = 'var/lib/dnf/repos/fedora-cff72538bc9825a4/countme'
        control_file = 'usr/libexec/aresos-control/launch.py'
        home_module = rd.HOME_MODULES + '/search.py'
        kept = 'usr/lib/jvm/retired-java'
        mask = 'usr/share/aresos/policy/masked-system-units.txt'
        portal_file = 'usr/share/aresos/input-portal/allowed-apps'
        rc_source = 'os/config/' + rd.RC_XML
        gh_payload = 'usr/share/bash-completion/completions/gh'

        def remove_deskflow_icon():
            self.payloads['new']['deskflow'].pop(DESKFLOW_ICON)
            (self.roots['new'] / DESKFLOW_ICON).unlink()

        def substitute_chrome():
            pinned = json.loads(CHROME_LOCKS['new'])['nevra']
            self.rpms['new'][pinned.replace('8127.107', '8127.108')] = self.rpms['new'].pop(pinned)

        def remove_chrome_file_and_record():
            (self.roots['new'] / CHROME_BINARY).unlink()
            self.payloads['new'][rd.CHROME_PACKAGE].pop(CHROME_BINARY.removeprefix('usr/lib/'))

        def retarget_desktop_command():
            rel, _ = rd.DESKTOP_COMMAND
            for side in self.versions:
                (self.roots[side] / rel).unlink()
                self.link(side, (rel, '/usr/libexec/fixture-other-desktop'))

        # Each row changes one input and expects the specific check to report it.
        return (
            ('source problems', lambda _: setattr(self.verify_source, 'return_value', ({}, ['fixture source problem'])),
             'fixture source problem', ()),
            ('other Java', lambda _: self.other_java(), 'missing locked RPM', ()),
            ('unexpected RPM', lambda _: self.rpms['new'].update({'unexpected-1-1.fc44.noarch': 'unexpected'}),
             'added packages differ from the lock change', ()),
            ('changed Java pin', lambda _: self.change_source_pin(rd.PACKAGES_LOCK,
                lambda pin: next(row for row in pin['packages'] if rd.rpm_name(row['nevra']) in rd.JAVA_NAMES_30)
                .update(sha256='0' * 64)), 'Java differs from the 368c pins', ()),
            ('changed Chrome pin', lambda _: self.change_source_pin(rd.CHROME_LOCK,
                lambda pin: pin.update(sha256='0' * 64)), 'Chrome RPM pins differ from the reviewed', ()),
            ('other Chrome version', lambda _: substitute_chrome(), 'missing locked RPM ' + rd.CHROME_NEVRA_30, ()),
            ('wrong old installed Chrome lock', lambda _: self.write('old', rd.CHROME_RECORD, CHROME_LOCKS['new']),
             'pinned input or image record missing or different: ' + rd.CHROME_RECORD, ()),
            ('wrong new installed Chrome lock', lambda _: self.write('new', rd.CHROME_RECORD, CHROME_LOCKS['old']),
             'pinned input or image record missing or different: ' + rd.CHROME_RECORD, ()),
            ('wrong relocated Chrome bytes', lambda _: self.write('new', CHROME_BINARY, 'fixture bad Chrome', 0o755),
             'missing or different non-ghost RPM file: /' + CHROME_BINARY, ()),
            ('missing Chrome desktop entry', lambda _: (self.roots['new'] / CHROME_DESKTOP).unlink(),
             'missing or different non-ghost RPM file: /' + CHROME_DESKTOP, ()),
            ('removed Chrome file and header record', lambda _: remove_chrome_file_and_record(),
             'Chrome RPM file records differ from the reviewed header', ()),
            ('extra Chrome neighbour', lambda _: self.write('new', rd.CHROME_IMAGE_OPT + 'chrome/extra.so', 'extra'),
             'extra paths in the Chrome tree', ()),
            ('Chrome cron job returned', lambda _: self.write('new', rd.CHROME_CRON, 'restored cron job', 0o755),
             'Chrome cron job returned', ()),
            ('Chrome repository returned', lambda _: self.write('new', 'etc/yum.repos.d/google-chrome.repo', 'restored repo'),
             'Chrome repository file returned', ()),
            ('wrong Chrome sandbox mode', lambda _: (self.roots['new'] / rd.CHROME_SANDBOX).chmod(0o755),
             'missing or different non-ghost RPM file: /' + rd.CHROME_SANDBOX, ()),
            ('missing rewritten Chrome command', lambda _: (self.roots['new'] / rd.CHROME_STABLE_COMMAND).unlink(),
             'missing or different Chrome link: /' + rd.CHROME_STABLE_COMMAND, ()),
            ('unexpected Chrome file state', lambda _: self.rpm_states.update({('new', rd.CHROME_CRON): 'not installed'}),
             'unexpected RPM file state not installed: /' + rd.CHROME_CRON, ()),
            ('unexpected Chrome rpm verification', lambda _: setattr(self, 'chrome_verify_extra',
                '\nS.5......    /' + CHROME_DESKTOP), 'unexpected Chrome rpm verification', ()),
            ('Chrome left in var after relocation', lambda _: self.write('new', 'var/opt/google/chrome/extra', 'extra'),
             'unexpected Chrome files outside the image tree', ()),
            ('unrelated file beside Chrome desktop entry', lambda _: self.write('new',
                'usr/share/applications/other-google-chrome.desktop', 'extra'), '',
             ('usr/share/applications/other-google-chrome.desktop',)),
            ('changed Deskflow pin', lambda _: self.change_source_pin('os/deskflow-stable.json',
                lambda pin: pin.update(sha256='0' * 64)), 'Deskflow RPM differs from the stable receipt', ()),
            ('old RPM file retained', lambda _: self.retained_rpm_file(kept), 'removed RPM payload retained: ' + kept, ()),
            ('RPM replaces unowned file', lambda _: self.write('old', LIBPORTAL, 'unowned old file', 0o755), '', (LIBPORTAL,)),
            ('wrong old Java bytes', lambda _: self.write('old', JAVA_FILE, 'wrong old Java!!', 0o755),
             'missing or different non-ghost RPM file: /' + JAVA_FILE, ()),
            ('wrong new libportal bytes', lambda _: self.write('new', LIBPORTAL, 'wrong new libportal', 0o755),
             'missing or different non-ghost RPM file: /' + LIBPORTAL, ()),
            ('unexpected RPM file state', lambda _: self.rpm_states.update({('new', LIBPORTAL): 'replaced'}),
             'unexpected RPM file state replaced: /' + LIBPORTAL, ()),
            ('unexpected labwc file state', lambda _: self.rpm_states.update({('old', 'usr/bin/labwc'): 'replaced'}),
             'labwc old: unexpected RPM file state replaced: /usr/bin/labwc', ()),
            ('unexpected non-Deskflow net shared', lambda _: self.rpm_states.update({('new', LIBPORTAL): 'net shared'}),
             'unexpected net-shared RPM entry: libportal', ()),
            ('missing Deskflow override state', lambda _: self.rpm_states.update({('new', rd.DESKFLOW_ENTRY): 'normal'}),
             'unexpected net-shared RPM entry: deskflow', ()),
            ('rpm verification failure', lambda _: setattr(self, 'rpm_verification_error',
                next(nevra for nevra, name in self.rpms['new'].items() if name == 'deskflow')),
             'rpm verification failed', ()),
            ('stale linker mapping', lambda _: self.linker_rows.update(installed=(LINKER_ROWS[0].replace('/usr/lib64', '/usr/lib'), LINKER_ROWS[1])),
             'linker cache mappings differ from the candidate rebuild', ()),
            ('linker selection order', lambda _: self.linker_rows.update(installed=LINKER_ROWS[::-1]),
             'linker cache mappings differ from the candidate rebuild', ()),
            ('linker listing missing its last mapping', lambda _: self.linker_rows.update(installed=LINKER_ROWS[:-1]),
             'linker cache mappings differ from the candidate rebuild', ()),
            ('malformed linker listing', lambda _: self.linker_rows.update(installed=('not a mapping',)),
             'invalid linker cache listing', ()),
            ('generated file mode', lambda _: (self.roots['new'] / LINKER_CACHE).chmod(0o666), '', (LINKER_CACHE,)),
            ('image root mode', lambda _: self.roots['new'].chmod(0o700), '', ('.',)),
            ('image root owner', lambda _: self.owners.update({('new', '.'): 1}), '', ('.',)),
            ('image root xattr', lambda _: os.setxattr(self.roots['new'], 'user.comparison-fixture', b'changed'), '', ('.',)),
            ('new home folder mode', lambda _: (self.roots['new'] / rd.HOME_MODULES).chmod(0o777),
             'new directory missing or different: ' + rd.HOME_MODULES, (rd.HOME_MODULES,)),
            ('new Deskflow folder mode', lambda _: (self.roots['new'] / 'usr/share/deskflow/translations').chmod(0o777),
             '', ('usr/share/deskflow/translations',)),
            ('old DNF folder mode', lambda _: (self.roots['old'] / 'var/lib/dnf/repos').chmod(0o700),
             '', ('var/lib/dnf/repos',)),
            ('extra DNF folder', lambda _: (self.roots['old'] / 'var/lib/dnf/repos/extra').mkdir(),
             '', ('var/lib/dnf/repos/extra',)),
            ('countme retained', lambda _: self.write('new', countme, 'countme marker\n'),
             'expected countme removal missing or different: ' + countme, ()),
            ('icon cache owner', lambda _: self.owners.update({('new', rd.ICON_CACHE_30): 1}), '', (rd.ICON_CACHE_30,)),
            ('old icon cache mode', lambda _: (self.roots['old'] / rd.ICON_CACHE_30).chmod(0o600), '', (rd.ICON_CACHE_30,)),
            ('icon cache without Deskflow icon', lambda _: remove_deskflow_icon(), '', (rd.ICON_CACHE_30,)),
            ('alternatives admin public link', lambda _: self.replace_in('new', alternatives, '/usr/bin/java\n', '/usr/bin/other-java\n'),
             'new Java alternatives missing or different: java', (alternatives,)),
            ('alternatives manual', lambda _: self.replace_in('new', alternatives, 'auto\n', 'manual\n'),
             'new Java alternatives missing or different: java', (alternatives,)),
            ('alternatives family', lambda _: self.replace_in('new', alternatives, '\n25000522\n', '\n@openjdk@25000522\n'),
             'new Java alternatives missing or different: java', (alternatives,)),
            ('physical public Java link', lambda _: self.retarget_java('new'),
             'new Java alternatives missing or different: java', (alternatives, 'usr/bin/java')),
            ('equal bad public Java links', lambda _: self.retarget_java('old', 'new'),
             'old Java alternatives missing or different: java', (alternatives,)),
            ('unit unmasked', lambda _: self.write('old', mask, (self.roots['old'] / mask).read_bytes() + b'fixture.service\n'),
             "unreviewed unit unmasked: ['fixture.service']", (mask,)),
            ('missing after-update link', lambda _: (self.roots['new'] / rd.AFTER_UPDATE_LINK[0]).unlink(),
             'after-update enable link missing or different', ()),
            ('equal bad desktop command links', lambda _: retarget_desktop_command(),
             'existing image link missing or different in new: ' + rd.DESKTOP_COMMAND[0], ()),
            ('equal mod pins', lambda _: self.install_mod('new', (self.roots['old'] / rd.MOD_JAR).read_bytes()),
             '361 mod changes require a renewed AresOS jar pin', ()),
            ('missing after-update audit row', lambda _: shutil.copyfile(self.roots['old'] / rd.UPDATERS, self.roots['new'] / rd.UPDATERS),
             'after-update audit row missing or different', ()),
            ('unreviewed gh payload', lambda _: self.write('new', gh_payload, 'fixture gh completion'),
             'gh RPM payload outside the one extracted binary: /' + gh_payload, (gh_payload,)),
            ('wrong rc.xml for labwc lock', lambda _: self.replace_rc(GIT_BYTES(DRAG, rc_source)),
             'changed os/config path missing or different: ' + rd.RC_XML, (rd.RC_XML,)),
            ('old rc.xml with 373b lock', lambda _: self.replace_rc(GIT_BYTES(MAIN, rc_source)),
             'changed os/config path missing or different: ' + rd.RC_XML, (rd.RC_XML,), DRAG),
            ('unreviewed rc.xml row', self.unreviewed_rc_row, 'unreviewed labwc rc.xml row', ()),
            ('wrong old labwc lock', lambda _: self.wrong_labwc_lock('old'), 'labwc old: loaded_sha256 differs', ()),
            ('wrong new labwc lock', lambda _: self.wrong_labwc_lock('new'), 'labwc new: loaded_sha256 differs', ()),
            ('reason for unchanged config', lambda stack: stack.enter_context(patch.dict(rd.Classifier30.config_reasons,
                {rd.GUARDIAN_UNIT: 'fixture reason for an unchanged path'})),
             'unreviewed config change or reason for unchanged path: ' + rd.GUARDIAN_UNIT, ()),
            ('wrong config mode', lambda _: (self.roots['new'] / home_module).chmod(0o755),
             'changed os/config path missing or different: ' + home_module, (home_module,)),
            ('wrong config owner', lambda _: self.owners.update({('new', 'usr/libexec/aresos-home'): 1}),
             'changed os/config path missing or different: usr/libexec/aresos-home', ('usr/libexec/aresos-home',)),
            ('wrong portal bytes', lambda _: self.write('new', portal_file, 'wrong allowlist\n'),
             'input portal output missing or different: ' + portal_file, (portal_file,)),
            ('wrong installed portal pin', lambda _: self.write('new', rd.PORTAL_RECORD, '0' * 64 + f'  /{rd.PORTAL_BINARY}\n'),
             'input portal output missing or different: ' + rd.PORTAL_RECORD, (rd.PORTAL_RECORD,)),
            ('extra home neighbour', lambda _: self.write('new', rd.HOME_MODULES + '/neighbour.py', 'unexpected neighbour\n'),
             '', (rd.HOME_MODULES + '/neighbour.py',)),
            ('unexplained removal', lambda _: self.write('old', 'usr/libexec/unreviewed', 'unexplained removal\n'),
             '', ('usr/libexec/unreviewed',)),
            ('changed Control file', lambda _: self.write('new', control_file, 'changed Control launcher\n'),
             'Control bytes: /' + control_file, (control_file,)),
            ('Control vendor differs from R29', lambda _: self.change_control_vendor(),
             'Control build, gh or vendor differs from R29', ()),
            ('unreviewed Control delta', self.change_control_delta, 'unreviewed Control install delta: ', ()),
            ('wrong Control revision', lambda _: self.replace_in('new', rd.CONTROL_RECORD, MAIN, OLD),
             'Control source revision', ()),
            ('damaged CRX signature', lambda _: self.damage_crx_signature(), 'invalid Chrome CRX signature in new', ()),
        )

    def test_bad_images(self):
        for name, change, problem, unexplained, *candidate in self.bad_image_cases():
            with self.subTest(case=name), ExitStack() as stack:
                self.fixture(stack, *candidate)
                change(stack)
                _, result = self.diff()
                if problem:
                    self.assertIn(problem, ' '.join(result['problems']))
                else:
                    self.assertEqual(result['problems'], [])
                if unexplained:
                    self.assertTrue(set(unexplained) <= set(result['unexplained']), result['unexplained'])
                if name == 'source problems':
                    self.commands.assert_not_called()

    def test_linker_failures_keep_checking_the_image(self):
        for failed_command in (None, 'installed', 'rebuilt'):
            with self.subTest(failed_command=failed_command), ExitStack() as stack:
                self.fixture(stack)
                self.linker_command_failure = failed_command
                self.linker_rows['installed'] = LINKER_ROWS[:-1]
                (self.roots['new'] / rd.AFTER_UPDATE_LINK[0]).unlink()
                self.roots['new'].chmod(0o700)
                _, result = self.diff()
                self.assertIn('after-update enable link missing or different', result['problems'])
                linker_problem = next(problem for problem in result['problems'] if problem.startswith('linker cache: '))
                self.assertIn('returned non-zero exit status 23' if failed_command else 'mappings differ', linker_problem)
                self.assertEqual(result['unexplained'], ['.'])
                self.assertTrue(result['base_ancestry_verified'])

    def test_later_inspection_failure_keeps_findings(self):
        with ExitStack() as stack:
            self.fixture(stack)
            rel = 'usr/share/aresos/policy/masked-user-units.txt'
            (self.roots['new'] / rel).unlink()
            self.linker_rows['installed'] = LINKER_ROWS[::-1]

            def command(tool, *args):
                if tool == 'skopeo':
                    raise subprocess.CalledProcessError(24, (tool, *args))
                return self.command(tool, *args)

            self.commands.side_effect = command
            _, result = self.diff()
            self.assertEqual(len(result['problems']), 3)
            self.assertIn('cannot compare masked units', result['problems'][0])
            self.assertIn('linker cache mappings differ', result['problems'][1])
            self.assertIn('returned non-zero exit status 24', result['problems'][2])
            self.assertEqual(result['unexplained'], [rel])
