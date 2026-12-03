"""Package 375 image comparison with Git inputs and stand-ins for the mounted images and RPMs."""
import gzip
import hashlib
import importlib.util
import json
import os
import pathlib
import shutil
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
MAIN = rd.git('rev-parse', 'cbc0279d', text=True).strip()
OLD = R29['source_commit']
REVISIONS = dict(old=OLD, new=MAIN)
GIT_BYTES = rd.git_bytes
GIT = rd.git
PACKAGE_ENTRIES = {side: json.loads(GIT_BYTES(revision, rd.PACKAGES_LOCK))['packages']
                   for side, revision in REVISIONS.items()}
JAVA_FILE = 'usr/lib/jvm/java-25-openjdk/bin/java'


def desktop_lock(revision):
    return json.loads(GIT_BYTES(revision, 'os/minecraft/desktop.lock.json'))


def jar_row(lock):
    return next(row for row in lock['mods'] if row['file'] == 'aresos.jar')


class Source30Test(unittest.TestCase):
    def test_record_and_cut_keep_the_historical_sources_and_add_the_r30_inputs(self):
        def fixture_git(*args, **kwargs):
            args = tuple(MAIN if arg == 'HEAD' else arg for arg in args)
            if args[:2] in (('diff', '--name-only'), ('ls-files', '--others')):
                return ''
            return GIT(*args, **kwargs)

        with patch.object(rd, 'git', side_effect=fixture_git), patch.dict(os.environ, GITHUB_SHA=MAIN), \
                patch.object(rd, 'changed_build_context29', return_value=[]):
            evidence, problems = rd.verify_source30(R29, MAIN)
            self.assertEqual(problems, [])
            self.assertEqual({row['path'] for row in R29['source_trees']}, set(rd.IMAGE_SOURCES_29))
            self.assertEqual({row['path'] for row in evidence['source_trees']}, set(rd.IMAGE_SOURCES_30))
            self.assertEqual(evidence['differing'], [])
            damaged = dict(R29, source_trees=R29['source_trees'][1:])
            self.assertIn('release 29 source', rd.verify_source30(damaged, MAIN)[1][0])
        self.assertIn('@sha256:c00eda36a96459f8', R29['reference'])
        self.assertTrue(R29['signature']['identity'].endswith('@refs/heads/pkg/331-release-29'))
        with patch.object(pathlib.Path, 'read_bytes', return_value=b'{}'):
            with self.assertRaisesRegex(AssertionError, 'record hash differs'):
                rd.previous_release30()

    def test_mod_renewal_can_only_change_its_own_pin(self):
        old = GIT_BYTES(OLD, 'os/minecraft/desktop.lock.json')
        lock = desktop_lock(OLD)
        jar = jar_row(lock)
        jar['sha256'] = 'b' * 64
        self.assertTrue(rd.mod_pin_only30(old, json.dumps(lock)))
        jar['prebuilt'] = {'image': 'store fixture'}
        self.assertTrue(rd.mod_pin_only30(old, json.dumps(lock)))
        with self.assertRaisesRegex(AssertionError, 'prebuilt jar pin without'):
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
        for side, revision in REVISIONS.items():
            source, root = work / side, work / (side + '-image')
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
            cls.control[side] = root

    def setUp(self):
        self.work = pathlib.Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.versions = REVISIONS
        self.roots = {side: self.work / side for side in ('old', 'new', 'base')}
        self.roots['base'].mkdir()
        self.mounts = {R29['reference']: 'old', rd.NEW: 'new', R29['base']: 'base'}
        self.rpms, self.labwc_locks, self.labwc_lists, self.labwc_records = {}, {}, {}, {}
        self.payloads, self.jar_pins, self.owners = {}, {}, {}
        self.rpm_state_override = None
        self.rpm_verification_error = None
        self.portal_bytes = b'stand-in portal executable'
        self.portal_pin = (hashlib.sha256(self.portal_bytes).hexdigest() + f'  /{rd.PORTAL_BINARY}\n').encode()
        self.gh_bytes = b'stand-in gh executable'
        self.gh_pin = json.loads(GIT_BYTES(MAIN, rd.GH_LOCK_29))['binary_sha256']
        for side, revision in REVISIONS.items():
            shutil.copytree(self.control[side], self.roots[side], symlinks=True)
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
            chrome = json.loads(GIT_BYTES(revision, 'os/google-chrome.lock.json'))['nevra']
            installed[chrome] = 'google-chrome-stable'
            self.rpms[side] = installed
            self.write(side, rd.LABWC_RECORD, self.lock_bytes(side))
            self.write(side, rd.MANIFEST + 'packages.lock.json', json.dumps(dict(packages=PACKAGE_ENTRIES[side]), indent=2) + '\n')
            self.write(side, rd.MANIFEST + 'packages.txt', '\n'.join(sorted(installed)) + '\n')
            self.write(side, rd.GH_BINARY_29, self.gh_bytes, 0o755)
            self.write(side, rd.GH_RECORD_29, GIT_BYTES(revision, rd.GH_LOCK_29))
            self.write(side, rd.GH_LICENCE_29, GIT_BYTES(revision, 'os/config/' + rd.GH_LICENCE_29))
            lock = desktop_lock(revision)
            jar = jar_row(lock)
            raw = b'fixture R30 jar' if side == 'new' else b'fixture R29 jar'
            self.jar_pins[side] = jar['sha256'] = hashlib.sha256(raw).hexdigest()
            self.write(side, rd.MOD_JAR, raw)
            self.write(side, rd.DESKTOP_LOCK, json.dumps(lock, indent=2) + '\n')
            self.write(side, rd.MOD_RECORD, json.dumps(dict(sha256=jar['sha256'], source_revision=revision,
                                                           pinned_sha256=jar['sha256']), indent=2) + '\n')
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
            self.payloads[side] = {
                'java-25-openjdk-headless': {JAVA_FILE: self.rpm_record(side, JAVA_FILE)},
                'java-25-openjdk-crypto-adapter': {'usr/lib64/java-nss.cfg': self.rpm_record(side, 'usr/lib64/java-nss.cfg')},
            }
        for rel in rd.COUNTME_30:
            self.write('old', rel, 'countme marker\n')
            (self.roots['new'] / rel).parent.mkdir(parents=True, exist_ok=True)
        for rel, (source, mode) in rd.PORTAL_FILES.items():
            self.write('new', rel, GIT_BYTES(MAIN, 'os/input-portal/' + source), mode)
        for directory in ('usr/share/dbus-1/services', 'usr/share/xdg-desktop-portal/portals', 'usr/share/applications'):
            (self.roots['old'] / directory).mkdir(parents=True, exist_ok=True)
        self.write('new', rd.PORTAL_BINARY, self.portal_bytes, 0o755)
        self.write('new', rd.PORTAL_RECORD, self.portal_pin)
        for package, rel in (('libportal', 'usr/lib64/libportal.so.1'), ('deskflow', 'usr/bin/deskflow')):
            self.write('new', rel, f'fixture {package}', 0o755)
            self.payloads['new'][package] = {rel: self.rpm_record('new', rel)}
        # The RPM header has Fedora's original desktop entry, while config supplies the guarded one.
        original = self.rpm_record('new', rd.DESKFLOW_ENTRY)
        original[6] = '1' * 64
        self.payloads['new']['deskflow'][rd.DESKFLOW_ENTRY] = original
        self.link('new', rd.AFTER_UPDATE_LINK)
        offenders = r29.audit.offenders
        for side, revision in REVISIONS.items():
            allowlist = json.loads(GIT_BYTES(revision, 'os/policy/updater-allowlist.json'))
            with patch.object(r29.audit, 'offenders', side_effect=lambda units, _: offenders(units, allowlist)):
                r29.ImageDiffTest.write_audit(self, side)

        def git_bytes(revision, rel):
            side = next((name for name, sha in REVISIONS.items() if sha == revision), None)
            if side and rel == rd.LABWC_LOCK_29:
                return self.lock_bytes(side)
            if side and rel == 'os/minecraft/desktop.lock.json':
                lock = desktop_lock(revision)
                jar_row(lock)['sha256'] = self.jar_pins[side]
                return (json.dumps(lock, indent=2) + '\n').encode()
            if side == 'new' and rel == rd.PORTAL_PIN:
                return self.portal_pin
            return GIT_BYTES(revision, rel)

        self.enterContext(patch.object(rd, 'git_bytes', side_effect=git_bytes))
        self.enterContext(patch.object(image_diff, 'inventory', side_effect=self.inventory))
        self.enterContext(patch.object(rd, 'entry', side_effect=self.entry))
        self.enterContext(patch.dict(os.environ, GITHUB_SHA=MAIN))
        self.enterContext(patch.object(rd, 'main_merge_base', return_value=MAIN))
        self.enterContext(patch.object(rd, 'verify_source30', return_value=({'merge_base': MAIN}, [])))
        self.commands = self.enterContext(patch.object(image_diff, 'command', side_effect=self.command))

    @staticmethod
    def old_id(rel):
        return {'usr/bin/labwc': '52' + '1a' * 19, 'usr/bin/labnag': 'fe' + '2b' * 19}[rel]

    def lock_bytes(self, side):
        return (json.dumps(self.labwc_locks[side], indent=2) + '\n').encode()

    def typed(self, root, rel, value):
        if value is not None:
            value = dict(value, uid=self.owners.get((root.name, rel), 0), gid=0, xattrs={})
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
        if '--entrypoint=/usr/bin/python3' in args:
            at = args.index('--entrypoint=/usr/bin/python3')
            image, isolated, flag, code, source, *paths = args[at + 1:]
            side = self.mounts[image]
            self.assertEqual((isolated, flag, source), ('-I', '-c', GIT_BYTES(REVISIONS[side], rd.LABWC_STAGE_29).decode()))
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
            return ''
        name = rd.rpm_name(params[-1])
        records = self.labwc_records[side] if name == 'labwc' else self.payloads[side][name]
        if op == '-ql':
            return '\n'.join('/' + rel for rel in sorted(records))
        self.assertEqual(op, '-q')
        if params[1] == rd.RPM_FILE_FORMAT:
            return '\n'.join('\t'.join(row) for row in records.values())
        self.assertEqual(params[1], r'[%{FILESTATES:fstate}|%{FILENAMES}\n]')
        override = self.rpm_state_override or rd.DESKFLOW_ENTRY
        return '\n'.join(('net shared|' if rel == override else 'normal|') + '/' + rel for rel in records)

    def diff(self, status='stopped', name='evidence'):
        evidence = self.work / name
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
        evidence, result = self.diff('passed')
        self.assertEqual(result['problems'], [])
        self.assertEqual(result['unexplained'], [])
        self.assertEqual({row['change'] for row in result['packages']}, {'added', 'removed'})
        self.assertEqual(len(result['packages']), 8)
        self.assertEqual(set(result['alternatives']['old']), {'java', 'jre_openjdk', 'jre_25', 'jre_25_openjdk'})
        self.assertEqual(result['alternatives']['old'], result['alternatives']['new'])
        self.assertEqual(result['control']['source_revision'], MAIN)
        self.assertEqual(result['control']['previous_revision'], OLD)
        self.assertEqual(len(result['rc_xml']['added']), 5)
        self.assertEqual(len(result['rc_xml']['removed']), 1)
        self.assertEqual(len(result['rc_xml_reasons']), 6)
        self.assertTrue(rd.COUNTME_30 <= set(result['generated']))
        with gzip.open(evidence / 'classified-files.json.gz', 'rt') as stream:
            classified = json.load(stream)
        self.assertIn('366', classified[rd.HOME_MODULES + '/search.py']['reason'])
        self.assertIn('net-shared', classified[rd.DESKFLOW_ENTRY]['reason'])
        self.assertIn('370', classified[rd.AFTER_UPDATE_LINK[0]]['reason'])

    def test_wrong_hash_extra_neighbour_and_unexplained_removal_stop(self):
        path = 'usr/share/aresos/input-portal/allowed-apps'
        self.write('new', path, 'wrong allowlist\n')
        neighbour = rd.HOME_MODULES + '/neighbour.py'
        self.write('new', neighbour, 'unexpected neighbour\n')
        vanished = 'usr/libexec/unreviewed'
        self.write('old', vanished, 'unexplained removal\n')
        _, result = self.diff()
        self.assertCountEqual(result['unexplained'], [path, neighbour, vanished])

    def test_wrong_git_mode_and_image_owner_stop(self):
        module = rd.HOME_MODULES + '/search.py'
        (self.roots['new'] / module).chmod(0o755)
        self.owners['new', 'usr/libexec/aresos-home'] = 1
        _, result = self.diff()
        self.assertCountEqual(result['unexplained'], [module, 'usr/libexec/aresos-home'])

    def test_other_java_and_unexplained_package_stop(self):
        installed = self.rpms['new']
        java = next(nevra for nevra, name in installed.items() if name == 'java-25-openjdk-headless')
        del installed[java]
        installed[java.replace('25.0.5.1.2', '25.0.5.1.3')] = 'java-25-openjdk-headless'
        _, result = self.diff(name='java')
        self.assertIn('missing locked RPM', ' '.join(result['problems']))
        installed.clear()
        installed.update(self.rpms['old'])
        del installed[self.labwc_locks['old']['result']['nevra']]
        installed[self.labwc_locks['new']['result']['nevra']] = 'labwc'
        for row in PACKAGE_ENTRIES['new']:
            installed[row['nevra']] = rd.rpm_name(row['nevra'])
        del installed[rd.LABWC_FEDORA_29]
        for row in PACKAGE_ENTRIES['old']:
            if rd.rpm_name(row['nevra']) in rd.JAVA_NAMES_30:
                del installed[row['nevra']]
        installed['unexpected-1-1.fc44.noarch'] = 'unexpected'
        _, result = self.diff(name='rpm')
        self.assertIn('added packages differ from the lock change', ' '.join(result['problems']))

    def test_alternatives_record_with_a_changed_public_link_stops(self):
        rel = rd.ALTERNATIVES_ADMIN + 'java'
        path = self.roots['new'] / rel
        path.write_text(path.read_text().replace('/usr/bin/java\n', '/usr/bin/other-java\n'))
        _, result = self.diff()
        self.assertIn(rel, result['unexplained'])
        self.assertIn('new Java alternatives missing or different: java', result['problems'])

    def test_missing_after_update_link_and_audit_row_stop_even_without_a_delta(self):
        (self.roots['new'] / rd.AFTER_UPDATE_LINK[0]).unlink()
        shutil.copyfile(self.roots['old'] / rd.UPDATERS, self.roots['new'] / rd.UPDATERS)
        _, result = self.diff()
        self.assertFalse(result['unexplained'])
        self.assertIn('after-update enable link missing or different', result['problems'])
        self.assertIn('after-update audit row missing or different, or existing rows changed', result['problems'])

    def test_labwc_installed_lock_must_fit_bytes_on_both_sides(self):
        for side in REVISIONS:
            with self.subTest(side=side):
                pin = self.labwc_locks[side]['result']['loaded_sha256']
                name = '/usr/bin/labwc'
                saved = pin[name]
                pin[name] = 'd' * 64
                self.write(side, rd.LABWC_RECORD, self.lock_bytes(side))
                _, result = self.diff(name=side + '-bad-labwc')
                self.assertIn(f'labwc {side}: loaded_sha256 differs from the lock', ' '.join(result['problems']))
                pin[name] = saved
                self.write(side, rd.LABWC_RECORD, self.lock_bytes(side))

    def test_reason_for_an_unchanged_path_stops(self):
        rel = rd.GUARDIAN_UNIT
        with patch.dict(rd.Classifier30.config_reasons, {rel: '370: fixture reason for an unchanged path'}):
            _, result = self.diff()
        self.assertIn('unreviewed config change or reason for unchanged path: ' + rel, result['problems'])

    def test_full_rpm_payload_and_the_one_net_shared_override_are_required(self):
        rel = 'usr/lib64/libportal.so.1'
        self.write('new', rel, 'wrong libportal bytes', 0o755)
        _, result = self.diff(name='payload')
        self.assertEqual(result['problems'], ['missing or different non-ghost RPM file: /' + rel])
        self.write('new', rel, 'fixture libportal', 0o755)
        self.rpm_state_override = 'usr/bin/deskflow'
        _, result = self.diff(name='net-shared')
        self.assertIn('unexpected net-shared RPM entry', ' '.join(result['problems']))
        self.rpm_state_override = None
        self.rpm_verification_error = next(nevra for nevra, name in self.rpms['new'].items() if name == 'deskflow')
        _, result = self.diff(name='verify')
        self.assertIn('rpm verification failed', ' '.join(result['problems']))

    def test_control_revision_and_installed_portal_hash_are_checked(self):
        rel = rd.CONTROL_RECORD
        record = json.loads((self.roots['new'] / rel).read_text())
        record['source_revision'] = OLD
        self.write('new', rel, json.dumps(record))
        self.write('new', rd.PORTAL_RECORD, '0' * 64 + f'  /{rd.PORTAL_BINARY}\n')
        _, result = self.diff()
        self.assertIn('Control source revision', ' '.join(result['problems']))
        self.assertIn(rd.PORTAL_RECORD, result['unexplained'])
