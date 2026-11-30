"""Package 331 image diff. Mounts and RPM queries use fixtures, ELF checks use synthetic binaries."""
import ast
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
import struct
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import audit
import test_labwc_stage as r311
import test_release28 as r28
from test_release27 import lock_nevras, name_of, released

import build_tools
import image_diff
import release_diff as rd

ROOT = r28.ROOT
R28 = json.loads((ROOT / rd.PREVIOUS_29).read_text())
MAIN = 'ebc117e8aeb09de1dc6a79eaf5ceadc0a32a4c9e'
PROFILE_HEAD = MAIN  # The merged image inputs, before a cut-specific jar pin.
REAL_GIT = rd.git
SHELL_HELPER = 'usr/libexec/aresos-shell'
FONT_64 = rd.FONT_CACHES + '50471fd4bd417ff5c0731b6a17aa3708-le64.cache-9'
FONT_32 = FONT_64.replace('le64', 'le32d4')
GTK = 'usr/lib64/libgtk4-layer-shell.so.0.0.0'
TYPELIB = 'usr/lib64/girepository-1.0/Gtk4LayerShell-1.0.typelib'
GHOST = 'usr/lib64/gtk-layer-ghost'
BLANK = b''
LABWC = 'usr/bin/labwc'
LABNAG = 'usr/bin/labnag'
FEDORA = 'labwc-0.9.6-1.fc44.x86_64'
REBUILT = 'labwc-0.9.6-1.fc44.aresos1.x86_64'
REPORT_311 = rd.git_bytes('67e1e60c746aea6159daeab8a3256fbf582dd5ff', 'reviews/311-labwc-pointer-lock/PROGRESS.md').decode()
FIXED_311 = {path[1:] for path in REPORT_311.split('## Final NEVRA and file list')[1].splitlines()
             if path.startswith('/usr/') and not path.startswith('/usr/lib/.build-id/')}
FEDORA_IDS = {LABWC: '6e61cec6435d39a5126a1ec7b1bd109152327f8b',
              LABNAG: 'ecbdf3ff0423bb879b79912f84b3e5f06f8786fd'}
REBUILT_IDS = {LABWC: 'a1' * 20, LABNAG: 'b2' * 20}


def lock29():
    return rd.git_bytes(MAIN, 'os/packages.lock.json')


def profile_git(*args, **kwargs):
    # Pin Git's committed lookups for the fixture, while retaining real checkout
    # dirtiness checks and allowing individual tests to inject bad Git results.
    pinned = args[0] in ('ls-tree', 'rev-parse') or args[:4] == ('diff', '-z', '--name-only', '--no-renames')
    if pinned:
        args = tuple(PROFILE_HEAD if word == 'HEAD' else word for word in args)
    return REAL_GIT(*args, **kwargs)


def package_inputs():
    chrome = json.loads(released('28', 'os/google-chrome.lock.json'))['nevra']
    old_lock = lock_nevras(released('28', 'os/packages.lock.json')) + [chrome]
    new_lock = lock_nevras(lock29()) + [chrome]
    old = {nevra: name_of(nevra) for nevra in old_lock}
    new = {nevra: name_of(nevra) for nevra in new_lock if nevra != rd.LABWC_FEDORA_29}
    new[REBUILT] = 'labwc'
    return old, new, old_lock, new_lock


class CurrentMainTest(unittest.TestCase):
    def test_source_stops_keep_the_historical_source_lists(self):
        self.assertEqual(rd.RELEASES['29']['previous_source'], R28['source_commit'])
        self.assertEqual(rd.IMAGE_SOURCES_29, rd.IMAGE_SOURCES + ('os/labwc', 'os/gh.lock.json'))
        self.assertEqual(set(rd.BRANCH_SOURCE_CHANGES_29), {'os/minecraft/desktop.lock.json'})
        self.assertIn('os/build.sh', rd.BRANCH_SOURCE_CHANGES)
        self.assertEqual(rd.source_changes(MAIN, PROFILE_HEAD, sources=rd.IMAGE_SOURCES_29,
                                           exceptions=rd.BRANCH_SOURCE_CHANGES_29), ({}, []))
        with patch.dict(os.environ, GITHUB_SHA=PROFILE_HEAD), patch.object(rd, 'changed_build_context29', return_value=[]), \
                patch.object(rd, 'git', side_effect=profile_git):
            self.assertEqual(rd.verify_source29(R28, MAIN)[1], [])
            damaged = dict(R28, source_trees=R28['source_trees'][1:])
            self.assertIn('does not match', rd.verify_source29(damaged, MAIN)[1][0])

    def test_build_source_list_covers_actual_inputs(self):
        container = rd.git_bytes(MAIN, 'os/Containerfile').decode()
        build = rd.git_bytes(MAIN, 'os/build.sh').decode()
        # Explicit context COPYs, local script inputs and the staged Git tar paths.
        copies = set(re.findall(r'^COPY (?!-)([\w./-]+) ', container, re.M)) - {'.'}
        self.assertEqual(copies, {'build.sh', 'labwc/', 'packages.lock.json', 'Containerfile'})
        paths = {'os/' + path.rstrip('/') for path in copies}
        for content in (container, build):
            paths.update('os/' + path for path in re.findall(r'/tmp/aresos/([\w.-]+(?:/audit\.py)?)', content))
        paths -= {'os/ci', 'os/control'}  # explicitly refused, and copied from source respectively
        paths.update(('os/.containerignore', 'os/manifest/base.json'))
        self.assertIn("os_dir / 'gh.lock.json'", build)
        paths.add('os/gh.lock.json')
        paths.update(('control', 'mod'))
        self.assertIn('/tmp/aresos-mod/build.sh source', container)
        tar, = [shlex.split(line) for line in build.splitlines() if line.strip().startswith('tar -xzf')]
        self.assertEqual(tar[-2:], ['*/mod/*', 'AresOS-$revision/control'])
        self.assertEqual(paths, set(rd.IMAGE_SOURCES_29))

    def test_bench_sources_stay_out_of_the_release_image(self):
        for change in ('7e161ebc', '4d62823a'):
            with self.subTest(change=change):
                changed = rd.git('diff', '--name-only', change + '^', change, '--', 'os', 'control', 'mod',
                                 text=True).splitlines()
                self.assertTrue(changed)
                self.assertTrue(all(path == 'os/.containerignore' or path == 'os/ci/check-build.sh'
                                    or path == 'os/manifest/ci/16/pending-rebind.json'
                                    or path.startswith(('os/ci/bench/', 'os/tests/test_bench_'))
                                    for path in changed), changed)
        ignored = rd.git_bytes(MAIN, 'os/.containerignore').decode().splitlines()
        self.assertTrue({'ci/', 'manifest/ci/', 'tests/test_bench_*', 'tests/__pycache__/'} <= set(ignored))
        self.assertIn(b'test ! -e /tmp/aresos/ci', rd.git_bytes(MAIN, 'os/Containerfile'))
        self.assertIn(b'rm -rf /tmp/aresos ', rd.git_bytes(MAIN, 'os/build.sh'))

    def test_git_diff_uses_modes_and_labwc_and_disallows_the_old_build_exception(self):
        path = 'os/minecraft/desktop.lock.json'
        cases = {
            path: ('100755 blob newid', [path]),
            'os/build.sh': ('100644 blob newid', ['os/build.sh']),
            'os/labwc/stage.py': ('100644 blob newid', ['os/labwc/stage.py']),
            rd.LABWC_LOCK_29: ('120000 blob newid', [rd.LABWC_LOCK_29]),
            rd.LABWC_ELF_29: ('100644 blob newid', [rd.LABWC_ELF_29]),
        }
        for changed, (new_entry, unexpected) in cases.items():
            def git(*args, **kwargs):
                if args[0] == 'diff':
                    self.assertIn('os/labwc', args)
                    return changed + '\0'
                self.assertEqual(args[0], 'ls-tree')
                return '100644 blob oldid' if args[1] == 'main' else new_entry
            with self.subTest(path=changed), patch.object(rd, 'git', side_effect=git):
                self.assertEqual(rd.source_changes('main', 'merge', sources=rd.IMAGE_SOURCES_29,
                                                   exceptions=rd.BRANCH_SOURCE_CHANGES_29), ({}, unexpected))

    def test_all_current_main_config_changes_and_modes_have_reasons(self):
        before, after = rd.config_tree(R28['source_commit']), rd.config_tree(MAIN)
        changed = {rel for rel in before.keys() | after.keys() if before.get(rel) != after.get(rel)}
        self.assertEqual(changed, set(rd.CONFIG_REASONS_29))
        self.assertFalse(set(before) - set(after))
        for name in ('aresos-level', 'aresos-indicator', 'aresos-settings', 'aresos-laptop-home'):
            path = 'usr/libexec/' + name
            self.assertEqual(after[path][0], '100755')
            self.assertNotIn(path, rd.CHMOD_0755_29)
        configure = rd.git_bytes(MAIN, 'os/build.sh').decode().replace('\\\n', ' ')
        line, = [line for line in configure.splitlines() if line.startswith('chmod 0755 /usr/bin/aresos-session ')]
        self.assertEqual({part[1:] for part in line.split()[2:]}, rd.CHMOD_0755_29)

    def test_rc_xml_rows_and_guardian_audit_come_from_the_reviewed_sources(self):
        path = 'os/config/' + rd.RC_XML
        old = rd.git_bytes(R28['source_commit'], path)
        self.assertEqual(rd.config_tree(R28['source_commit'])[rd.RC_XML][2],
                         r28.git('rev-parse', f"{R28['source_commit']}:{path}").strip())
        rows = rd.rc_xml_changes(old, rd.git_bytes(MAIN, path))
        expected = {'XF86MonBrightnessUp': 'brightness-up', 'XF86MonBrightnessDown': 'brightness-down',
                    'XF86AudioRaiseVolume': 'volume-up', 'XF86AudioLowerVolume': 'volume-down',
                    'XF86AudioMute': 'mute', 'XF86AudioMicMute': 'mic-mute'}
        self.assertEqual(set(re.findall(r'key="(\w+)"', '\n'.join(rows['removed']))), set(expected))
        self.assertEqual(len(rows['removed']), 8)
        self.assertEqual(len(rows['added']), 13)
        for key, action in expected.items():
            row, = [row for row in rows['added'] if f'key="{key}"' in row]
            self.assertIn(f'command="/usr/libexec/aresos-level {action}"', row)
        black, = [row for row in rows['added'] if 'aresos.black' in row]
        self.assertIn('serverDecoration="no"', black)
        self.assertIn('ToggleAlwaysOnTop', black)
        fixture = 'os/tests/fixtures/329-window-frame/'
        reviewed = rd.rc_xml_changes(rd.git_bytes('b720da42', fixture + 'rc-pre-329.xml'),
                                     rd.git_bytes('b720da42', fixture + 'rc-expected-329.xml'))
        new_xml = rd.git_bytes(MAIN, path)
        self.assertEqual(rd.rc_xml_changes(rd.git_bytes('a9863055', path), new_xml), reviewed)
        self.assertEqual([row.split(':', 1)[0] for row in reviewed['added']],
                         ['keyboard', 'mouse', 'mouse', 'mouse', 'theme', 'windowSwitcher'])
        for rel, package in ((rd.RC_XML, 'b720da42'), (rd.MIME_DEFAULTS_29, 'a7fb7cfe'), (rd.PRISM_ENTRY_29, 'a7fb7cfe')):
            self.assertEqual(rd.CONFIG_PINS_29[rel], hashlib.sha256(rd.git_bytes(package, 'os/config/' + rel)).hexdigest())
        unit = rd.git_bytes(MAIN, 'os/config/' + rd.GUARDIAN_UNIT).decode()
        self.assertEqual(rd.GUARDIAN_AUDIT['commands'], [line for line in unit.splitlines() if line.startswith('Exec')])
        self.assertFalse(audit.PATTERN.search(unit))
        self.assertIn('WantedBy=graphical.target', unit)

    def test_control_build_python_and_nonprivileged_help_have_the_reviewed_flags(self):
        build = rd.git_bytes(MAIN, 'os/build.sh').decode()
        block = build.split('if [[ $1 == control ||', 1)[1].split('if [[ $1 == packages ]]', 1)[0]
        python = [line for line in block.splitlines() if 'python3' in line and not line.lstrip().startswith('#')]
        self.assertEqual(len(python), 6)
        self.assertTrue(all(' -B ' in line for line in python))
        children = [node for node in ast.walk(ast.parse(block.split("<<'PY'\n", 1)[1].split('\nPY\n', 1)[0]))
                    if isinstance(node, ast.Call) and ast.unparse(node.func) == 'subprocess.run']
        self.assertEqual(len(children), 2)
        for child in children:
            self.assertEqual(ast.literal_eval(ast.List(elts=child.args[0].elts[1:3], ctx=ast.Load())), ['-I', '-B'])
        self.assertIn('setpriv --reuid=nobody --regid=nobody --clear-groups -- /usr/bin/aresos --help', block)
        self.assertIn('--invalidation-mode checked-hash "$vendor"', block)

    def test_installed_rpm_delta_is_exact(self):
        old, new, old_lock, new_lock = package_inputs()
        labwc = json.loads(rd.git_bytes(MAIN, 'os/labwc/labwc.lock.json'))['result']
        rows, added, removed = rd.package_diff29(old, new, old_lock, new_lock, labwc)
        self.assertEqual({row['reason'] for row in rows}, set(rd.PACKAGE_REASONS_29.values()))
        self.assertEqual(added, [rd.GTK_LAYER_29, REBUILT])
        self.assertEqual(removed, [FEDORA])
        with self.assertRaisesRegex(AssertionError, 'exactly Fedora labwc'):
            rd.package_diff29(old, dict(new, **{rd.LABWC_FEDORA_29: 'labwc'}), old_lock, new_lock, labwc)
        for replacement, name in ((REBUILT.replace('x86_64', 'aarch64'), 'labwc'), (REBUILT, 'gtk4-layer-shell')):
            candidate = {nevra: rpm for nevra, rpm in new.items() if nevra != REBUILT} | {replacement: name}
            with self.subTest(replacement=replacement, name=name), self.assertRaisesRegex(
                    AssertionError, 'removed package without its locked replacement'):
                rd.package_diff29(old, candidate, old_lock, new_lock, dict(labwc, nevra=replacement))
        with self.assertRaisesRegex(AssertionError, 'added packages differ from the lock change'):
            rd.package_diff29(old, new, old_lock, new_lock, dict(labwc, nevra=REBUILT.replace('aresos1', 'aresos2')))
        with self.assertRaisesRegex(AssertionError, 'unexpected R29 download lock delta'):
            rd.package_diff29(old, new, old_lock, new_lock + ['unreviewed-1-1.x86_64'], labwc)
        with self.assertRaisesRegex(AssertionError, 'unexpected R29 download lock delta'):
            rd.package_diff29(old, new, old_lock, new_lock + [rd.GTK_LAYER_29], labwc)
        gh = {'gh-2.103.3-1.x86_64': 'gh'}
        with self.assertRaisesRegex(AssertionError, 'gh must stay outside'):
            rd.package_diff29(old | gh, new | gh, old_lock, new_lock, labwc)

    def test_reviewed_labwc_inputs(self):
        self.assertEqual(rd.LABWC_FIXED_PATHS_29, FIXED_311)
        self.assertEqual(len(FIXED_311), 60)
        lock = json.loads(rd.git_bytes(MAIN, rd.LABWC_LOCK_29))['result']
        self.assertEqual((lock['replaces'], lock['nevra']), (FEDORA, REBUILT))
        for kind in ('normalized_sha256', 'loaded_sha256'):
            self.assertEqual(set(lock[kind]), {'/' + LABWC, '/' + LABNAG})
            for value in lock[kind].values():
                self.assertIn(value, REPORT_311)


class ImageDiffTest(unittest.TestCase):
    maxDiff = None
    ACCOUNT_FILES = {
        'passwd': ('root:x:0:0:root:/root:/bin/bash\n', 0o644),
        'group': ('root:x:0:\n', 0o644),
        'shadow': ('root:!*:20111::::::\n', 0o600),
        'gshadow': ('root:!::\n', 0o600),
    }

    @classmethod
    def setUpClass(cls):
        temp = pathlib.Path(cls.enterClassContext(tempfile.TemporaryDirectory(dir=ROOT)))
        cls.control_fixtures = {}
        for side, revision in (('old', R28['source_commit']), ('new', PROFILE_HEAD)):
            source, installed = temp / side, temp / (side + '-installed')
            source.mkdir()
            rd.control_source29(revision, source, chrome=side == 'new')
            record = r28.install_control_fixture(installed, source, revision)
            if side == 'new':
                spec = importlib.util.spec_from_file_location('pack', source / 'control/chrome/packaging/pack.py')
                pack = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(pack)
                record['chrome_extension'] = pack.write(source / 'control/chrome/extension', installed / rd.CHROME_BUNDLE_29)
                record['chrome_extension']['files'] = {
                    '/' + path.relative_to(installed).as_posix(): dict(mode='0644', sha256=rd.file_sha256(path))
                    for path in (installed / rd.CHROME_BUNDLE_29).iterdir()}
                (installed / rd.CONTROL_RECORD).write_text(json.dumps(record))
            cls.control_fixtures[side] = installed

    def setUp(self):
        self.work = pathlib.Path(self.enterContext(tempfile.TemporaryDirectory(dir=ROOT)))
        self.roots = {name: self.work / name for name in ('old', 'new', 'base')}
        self.rpms = dict(zip(('old', 'new'), package_inputs()[:2]))
        self.mounts = {R28['reference']: 'old', rd.NEW: 'new', R28['base']: 'base'}
        self.versions = dict(old=R28['source_commit'], new=PROFILE_HEAD)
        mask = {'usr/share/aresos/policy/' + name: rd.git_bytes(R28['source_commit'], 'os/policy/' + name)
                for name in ('masked-system-units.txt', 'masked-user-units.txt')}
        self.jar = {}
        java = json.loads(rd.git_bytes(R28['source_commit'], rd.ALTERNATIVES_MANIFEST_28))['groups']
        for side, version in self.versions.items():
            self.roots[side].mkdir()
            for path, raw in mask.items():
                self.write(side, path, raw)
            # Both images inherit polkit's action directory and the base policy.
            self.write(side, 'usr/share/polkit-1/actions/org.fedoraproject.FirewallD1.policy', b'base policy')
            self.write(side, rd.MANIFEST + 'packages.txt', '\n'.join(sorted(self.rpms[side])) + '\n')
            raw = released('28', 'os/packages.lock.json') if side == 'old' else lock29()
            self.write(side, rd.MANIFEST + 'packages.lock.json', json.dumps(json.loads(raw), indent=2) + '\n')
            raw = rd.git_bytes(version, 'os/minecraft/desktop.lock.json')
            self.write(side, rd.DESKTOP_LOCK, raw)
            self.jar[side] = next(mod['sha256'] for mod in json.loads(raw)['mods'] if mod['file'] == 'aresos.jar')
            self.write(side, rd.MOD_JAR, b'jar fixture')
            self.write(side, rd.MOD_RECORD, json.dumps(dict(sha256=self.jar[side], source_revision=version,
                                                           pinned_sha256=self.jar[side]), indent=2) + '\n')
            tree = rd.config_tree(version)
            paths = rd.CONFIG_REASONS_29.keys() | {rel for rel in tree if rel.startswith(rd.CROWN + '/')}
            for rel in paths & tree.keys():
                mode = 0o755 if tree[rel][0] == '100755' or rel in rd.CHMOD_0755_29 else 0o644
                self.write(side, rel, rd.git_bytes(version, 'os/config/' + rel), mode)
            self.write(side, 'usr/share/fonts/aresos/SpaceGrotesk-Variable.ttf',
                       rd.git_bytes(R28['source_commit'], 'os/config/usr/share/fonts/aresos/SpaceGrotesk-Variable.ttf'))
            for rel in FONT_32, FONT_64:
                raw = rd.git_bytes(R28['source_commit'], str((r28.FontCacheTest.FIXTURES / pathlib.Path(rel).name).relative_to(ROOT)))
                self.write(side, rel, raw if side == 'old' else raw[:-1] + bytes([raw[-1] ^ 1]))
            self.write(side, rd.SCHEMAS, rd.git_bytes(R28['source_commit'], 'os/tests/fixtures/release28-schemas/after.compiled'))
            self.write(side, rd.PRISM + '/bin/prismlauncher', b'prism', 0o755)
            self.link(side, (rd.PRISM + '/launcher', 'bin/prismlauncher'))
            self.write(side, rd.PRISM_FILES, f"{hashlib.sha256(b'prism').hexdigest()}  /{rd.PRISM}/bin/prismlauncher\n")
            for link in (rd.CONSOLE_KEYMAP_LINK, rd.DESKTOP_COMMAND, rd.PRISM_COMMAND):
                self.link(side, link)
            self.install_alternatives(side, java)
            shutil.copytree(self.control_fixtures[side], self.roots[side], dirs_exist_ok=True, symlinks=True)
            for name, (raw, mode) in self.ACCOUNT_FILES.items():
                for suffix in ('', '-'):
                    self.write(side, 'etc/' + name + suffix, raw, mode)
            self.write(side, 'usr/lib/sysusers.d/README', 'Documentation, outside the declaration set.')
            self.write(side, 'usr/lib/sysusers.d/example.conf',
                       '# u ignored 250\ng seat 251 - - -\nu! greeter -:251 "Greeter" /var/empty\nm greeter seat\n')
            recovery = rd.SESSION_DROPIN_DIRECTORY + '/50-aresos-recovery.conf'
            recovery_file = self.write(side, recovery, rd.git_bytes(version, 'os/config/' + recovery))
            recovery_file.parent.chmod(0o755)
            self.write(side, rd.CONSOLE_KEYMAP_UNIT, rd.git_bytes(version, 'os/config/' + rd.CONSOLE_KEYMAP_UNIT))
            self.write(side, rd.RPM_DATABASE, side)
            (self.roots[side] / pathlib.PurePosixPath(TYPELIB).parent).mkdir(parents=True)
        self.link('new', rd.GUARDIAN_LINK)
        self.write('new', rd.GH_RECORD_29, rd.git_bytes(PROFILE_HEAD, rd.GH_LOCK_29))
        self.write('new', rd.GH_BINARY_29, b'fixture gh binary', 0o755)
        for side in self.versions:
            self.write_audit(side)
        self.labwc_lock = json.loads(rd.git_bytes(MAIN, rd.LABWC_LOCK_29))
        self.labwc_records, self.labwc_lists = {}, {}
        for side, ids in (('old', FEDORA_IDS), ('new', REBUILT_IDS)):
            self.install_labwc(side, ids)
        self.write('new', rd.LABWC_RECORD, self.labwc_lock_bytes())
        self.write('new', GTK, b'library')
        self.write('new', TYPELIB, b'typelib')
        self.verify = ''
        self.verify_labwc = {'old': '', 'new': ''}
        self.rebuilt = True
        self.xattrs = {}
        self.owners = {}
        old_inventory, old_entry = image_diff.inventory, rd.entry
        def typed(side, rel, value):
            if value is None:
                return None
            uid, gid = self.owners.get((side, rel), (0, 0))
            row = dict(value, uid=uid, gid=gid, xattrs=self.xattrs.get((side, rel), {}))
            if rel == rd.MOD_JAR:
                row['sha256'] = self.jar[side]
            if rel == rd.GH_BINARY_29 and side == 'new' and row.get('sha256') == hashlib.sha256(b'fixture gh binary').hexdigest():
                row['sha256'] = json.loads(rd.git_bytes(PROFILE_HEAD, rd.GH_LOCK_29))['binary_sha256']
            return row
        self.enterContext(patch.object(image_diff, 'inventory', side_effect=lambda root: {
            rel: typed(root.name, rel, val) for rel, val in old_inventory(root).items()}))
        self.enterContext(patch.object(rd, 'entry', side_effect=lambda root, rel: typed(root.name, rel, old_entry(root, rel))))
        inventory = image_diff.inventory(self.roots['new'])
        self.enterContext(patch.object(rd, 'prism_inventory', return_value={
            rel: row for rel, row in inventory.items() if rel == rd.PRISM or rel.startswith(rd.PRISM + '/')}))
        prism_pin = json.loads(rd.git_bytes(R28['source_commit'], 'os/minecraft/desktop.lock.json'))['prism']['sha256']
        self.enterContext(patch.dict(rd.PRISM_FILE_LISTS, {prism_pin: inventory[rd.PRISM_FILES]['sha256']}))
        self.enterContext(patch.dict(os.environ, GITHUB_SHA=PROFILE_HEAD))
        self.enterContext(patch.object(rd, 'main_merge_base', return_value=MAIN))
        self.enterContext(patch.object(rd, 'git', side_effect=profile_git))
        real_git_bytes = rd.git_bytes
        self.enterContext(patch.object(rd, 'git_bytes', side_effect=lambda version, rel:
                                       self.labwc_lock_bytes() if (version, rel) == (PROFILE_HEAD, rd.LABWC_LOCK_29)
                                       else real_git_bytes(version, rel)))
        self.scan_context = rd.changed_build_context29
        self.enterContext(patch.object(rd, 'changed_build_context29', return_value=[]))
        self.commands = self.enterContext(patch.object(image_diff, 'command', side_effect=self.command))

    def labwc_lock_bytes(self):
        return (json.dumps(self.labwc_lock, indent=2) + '\n').encode()

    def install_labwc(self, side, ids):
        folders = {'usr/share/doc/labwc', 'usr/share/licenses/labwc', 'usr/lib/.build-id'}
        for rel in FIXED_311 - folders - ids.keys():
            self.write(side, rel, f'unchanged: {rel}\n', 0o755 if rel.startswith('usr/bin/') else 0o644)
        for rel in folders:
            path = self.roots[side] / rel
            path.mkdir(parents=True, exist_ok=True)
            path.chmod(0o755)
        paths = set(FIXED_311)
        for rel, build_id in ids.items():
            text = b'\x90' if side == 'old' else b'\xcc'
            raw = r311.elf_file(_note_gnu_build_id=struct.pack('<III', 4, 20, 3) + b'GNU\0' + bytes.fromhex(build_id),
                                _text=text * 31 + (b'\x91' if rel == LABWC else b'\x92') + b'\xc3')
            self.write(side, rel, raw, 0o755)
            folder = 'usr/lib/.build-id/' + build_id[:2]
            link = folder + '/' + build_id[2:]
            self.link(side, (link, '../../../../' + rel))
            (self.roots[side] / folder).chmod(0o755)
            paths.update((folder, link))
            if side == 'new':
                with patch.object(tempfile, 'tempdir', str(self.work)):
                    self.labwc_lock['result']['normalized_sha256']['/' + rel] = r311.normalized(raw)
                    self.labwc_lock['result']['loaded_sha256']['/' + rel] = r311.loaded(raw)
        self.labwc_lists[side] = sorted(paths)
        self.labwc_records[side] = {path: self.rpm_record(side, path) for path in paths}

    def rpm_record(self, side, rel):
        path = self.roots[side] / rel
        mode = path.lstat().st_mode
        raw = path.read_bytes() if stat.S_ISREG(mode) else BLANK
        return ['/' + rel, 'root', 'root', '0', str(len(raw)), '8', hashlib.sha256(raw).hexdigest(),
                os.readlink(path) if stat.S_ISLNK(mode) else '', '', str(mode)]

    def write_audit(self, side):
        root = self.roots[side]
        output = root / rd.UPDATERS
        inventory, read_text = audit.inventory, pathlib.Path.read_text

        def read_fixture(path, *args, **kwargs):
            if path == pathlib.Path('/usr/share/aresos/policy/updater-allowlist.json'):
                return '{}'
            return read_text(path, *args, **kwargs)

        def unit_files(args, *, text):
            self.assertIn(f'--root={root}', args)
            self.assertEqual(args[-1], 'list-unit-files')
            if '--global' in args:
                return ''
            return ''.join(f'{path.name} enabled\n' for path in (root / 'usr/lib/systemd/system').glob('*.service'))

        with patch.object(sys, 'argv', ['audit.py', '--output', str(output)]), \
                patch.object(audit, 'inventory', side_effect=lambda *, live: inventory(root, live=live)), \
                patch.object(audit.subprocess, 'check_output', side_effect=unit_files), \
                patch.object(pathlib.Path, 'read_text', read_fixture), patch.object(audit, 'print', create=True):
            audit.main()
        # The offline image audit runs at /, so its source paths have no fixture root prefix.
        self.write(side, rd.UPDATERS, output.read_bytes().replace(os.fsencode(root) + b'/', b'/'))

    def install_alternatives(self, side, groups):
        for group, data in groups.items():
            links = {name: public for public, name in data['links'].items()}
            choice, = data['choices']
            slaves = sorted(links.keys() - {group})
            public = [item for name in slaves for item in (name, links[name])]
            targets = choice['targets']
            raw = ['auto', links[group], *public, '', targets[group], str(choice['priority']),
                   *(targets[name] for name in slaves), '']
            self.write(side, rd.ALTERNATIVES_ADMIN + group, '\n'.join(raw))
            for name, path in links.items():
                if targets[name]:
                    self.link(side, (rd.ALTERNATIVES + name, targets[name]))
                    self.link(side, (path[1:], '/' + rd.ALTERNATIVES + name))
            for target in targets.values():
                if target.endswith('/java-25-openjdk'):
                    (self.roots[side] / target[1:]).mkdir(parents=True, exist_ok=True)
                elif target:
                    self.write(side, target[1:], b'pinned Java fixture')

    def write(self, side, rel, raw, mode=0o644):
        path = self.roots[side] / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(raw.encode() if isinstance(raw, str) else raw)
        path.chmod(mode)
        return path

    def link(self, side, pair):
        path = self.roots[side] / pair[0]
        path.parent.mkdir(parents=True, exist_ok=True)
        path.symlink_to(pair[1])

    def command(self, tool, action, *args):
        if tool == 'skopeo':
            side = self.mounts[args[-1].removeprefix('containers-storage:')]
            base = dict(rootfs=dict(diff_ids=['base']))
            if side == 'base':
                return json.dumps(base)
            labels = {'org.opencontainers.image.source': 'https://github.com/Ares-Empire/AresOS',
                      'org.opencontainers.image.revision': self.versions[side]}
            return json.dumps(dict(rootfs=dict(diff_ids=['base', side]), config=dict(Labels=labels)))
        self.assertEqual(tool, 'podman')
        if action == 'create':
            return args[-1]
        if action == 'mount':
            return str(self.roots[self.mounts[args[-1]]])
        if action in ('unmount', 'rm'):
            return ''
        self.assertEqual(action, 'run')
        if 'SCHEMA_REBUILD_MATCHED' in args[-1]:
            return 'SCHEMA_REBUILD_MATCHED' if self.rebuilt else 'schema byte mismatch'
        if '--entrypoint=/usr/bin/python3' in args:
            self.assertEqual(args[:args.index(rd.NEW)], ('--pull=never', '--network=none', '--read-only', '--tmpfs',
                '/tmp', '--rm', '--env=PATH=/usr/bin:/bin', '--entrypoint=/usr/bin/python3'))
            _, isolated, flag, code, source, *paths = args[args.index(rd.NEW):]
            self.assertEqual((isolated, flag, source), ('-I', '-c', rd.git_bytes(MAIN, rd.LABWC_STAGE_29).decode()))
            self.assertEqual(paths, ['/' + LABNAG, '/' + LABWC])
            # Run the submitted checker, with the input paths redirected into the fixture.
            rooted = [str(self.roots['new'] / path[1:]) for path in paths]
            output = subprocess.check_output([sys.executable, isolated, flag, code, source, *rooted], text=True,
                                             env=dict(os.environ, TMPDIR=str(self.work)))
            hashes = json.loads(output)
            return json.dumps({path: hashes[fixture] for path, fixture in zip(paths, rooted)})
        image, op, *params = args[args.index('--entrypoint=/usr/bin/rpm') + 1:]
        side = self.mounts[image]
        labwc = FEDORA if side == 'old' else REBUILT
        if op == '-qa':
            return '\n'.join(f'{nevra}\t{name}' for nevra, name in self.rpms[side].items())
        if op == '-V':
            if (side, params) == ('new', [rd.GTK_LAYER_29]):
                return self.verify
            self.assertEqual(params, [labwc])
            mocked = self.verify_labwc[side]
            if isinstance(mocked, subprocess.CalledProcessError):
                raise mocked
            return mocked
        if op == '-ql':
            if (side, params) == ('new', [rd.GTK_LAYER_29]):
                return '\n'.join('/' + path for path in (GTK, TYPELIB, GHOST))
            self.assertEqual(params, [labwc])
            return '\n'.join('/' + path for path in self.labwc_lists[side])
        if op == '-q' and params[-1] == labwc:
            self.assertEqual(params, ['--qf', rd.RPM_FILE_FORMAT, labwc])
            return '\n'.join('\t'.join(row) for row in self.labwc_records[side].values())
        self.assertEqual((side, op, params), ('new', '-q', ['--qf', rd.RPM_FILE_FORMAT, rd.GTK_LAYER_29]))
        return '\n'.join('\t'.join(('/' + path, 'root', 'root', str(flags), str(len(raw)), '8',
                                    hashlib.sha256(raw).hexdigest(), '', '', str(stat.S_IFREG | 0o644)))
                         for path, raw, flags in ((GTK, b'library', 0), (TYPELIB, b'typelib', 0),
                                                  (GHOST, BLANK, rd.RPMFILE_GHOST)))

    def diff(self, name='evidence', status='stopped'):
        evidence = self.work / name
        if status == 'passed':
            rd.main({name: sys.executable for name in build_tools.NAMES}, release='29', evidence=evidence)
        else:
            with self.assertRaisesRegex(AssertionError, '^STOP:'):
                rd.main({name: sys.executable for name in build_tools.NAMES}, release='29', evidence=evidence)
        result = json.loads((evidence / 'result.json').read_text())
        self.assertEqual(result['status'], status)
        return evidence, result

    def test_full_diff_explains_the_current_main_paths_including_labwc(self):
        evidence, result = self.diff(status='passed')
        self.assertEqual(result['problems'], [])
        self.assertEqual(result['unexplained'], [])
        labwc = result['labwc']
        self.assertEqual((labwc['replaces'], labwc['nevra']), (FEDORA, REBUILT))
        for side, nevra in (('old', FEDORA), ('new', REBUILT)):
            self.assertEqual(labwc[side + '_rpm_verify'], dict(packages=[nevra], exit_code=0, line_count=0, lines=[]))
            self.assertEqual(len(labwc[side]['paths']), 64)
        self.assertEqual(labwc['varying_sections'], list(r311.VARYING))
        for kind in ('normalized_sha256', 'loaded_sha256'):
            self.assertEqual(labwc[kind], self.labwc_lock['result'][kind])
        inputs = result['main']['labwc_inputs']
        for path, mode in rd.LABWC_INPUT_MODES_29.items():
            self.assertEqual(inputs[path], dict(mode=mode, blob=r28.git('rev-parse', f'{MAIN}:{path}').strip()))
        self.assertEqual(result['packages'][0]['nevra'], rd.GTK_LAYER_29)
        self.assertEqual(set(result['units']), {rd.GUARDIAN_UNIT, rd.GUARDIAN_LINK[0], rd.GUARDIAN_DROPIN})
        self.assertEqual(result['units'][rd.GUARDIAN_DROPIN]['rule'], 'config')
        self.assertEqual(result['updaters'][0]['unit'], 'aresos-guardian.service')
        self.assertEqual(len(result['rc_xml']['added']), 13)
        self.assertTrue(result['theme']['frame']['equal'])
        self.assertTrue(result['theme']['look']['equal'])
        self.assertEqual({row['format'] for row in result['font_caches']}, {'le64', 'le32d4'})
        with gzip.open(evidence / 'classified-files.json.gz', 'rt') as stream:
            files = json.load(stream)
        self.assertEqual(files[SHELL_HELPER]['rule'], 'config')
        self.assertIn('B333 (#150, 4038b149)', files[SHELL_HELPER]['reason'])
        self.assertIn('B343 (#177, 70364fa9)', files[SHELL_HELPER]['reason'])
        self.assertEqual(files[rd.CONTROL_RECORD]['rule'], 'control')
        self.assertEqual(set(result['control']['install_changes']), set(rd.CONTROL_CHANGES_29))
        self.assertTrue(result['control']['ask_rules_unchanged'])
        self.assertEqual(result['control']['chrome_build'], rd.CHROME_BUILD_29)
        for rel, reason in rd.CONTROL_CHANGES_29.items():
            self.assertEqual(files[rel]['reason'], reason)
        self.assertTrue(result['control']['vendor_unchanged'])
        self.assertEqual(files[rd.GH_BINARY_29]['rule'], 'build')
        self.assertEqual(files[rd.GH_RECORD_29]['rule'], 'manifest')
        self.assertEqual(files[rd.GH_LICENCE_29]['rule'], 'config')
        self.assertEqual(files[GTK]['rule'], 'package')
        self.assertEqual(files[rd.LABWC_RECORD]['rule'], 'manifest')
        for side in ('old', 'new'):
            for binary in labwc[side]['binaries'].values():
                link = binary['link'][1:]
                for rel in (link, str(pathlib.PurePosixPath(link).parent)):
                    self.assertEqual(files[rel]['rule'], 'package')
        self.assertEqual(files[LABWC]['rule'], files[LABNAG]['rule'])

    def test_control_accepts_exact_baked_accounts_and_shadow_date_changes(self):
        for side, day in (('old', 20111), ('new', 20112)):
            for name, row in {
                'passwd': 'aresos-tools:x:250:250:AresOS tool service:/var/lib/aresos-tools:/usr/sbin/nologin\n',
                'group': 'aresos-tools:x:250:\n',
                'shadow': f'aresos-tools:!*:{day}::::::\n',
                'gshadow': 'aresos-tools:!::\n',
            }.items():
                raw, mode = self.ACCOUNT_FILES[name]
                for suffix in ('', '-'):
                    self.write(side, 'etc/' + name + suffix, raw + row, mode)
        _, result = self.diff(status='passed')
        self.assertEqual(result['problems'], [])

    def test_control_requires_the_reviewed_sysusers_declaration_on_both_sides(self):
        for side, before, after in (('old', b'250', b'249'), ('new', b'aresos-tools', b'other-tools')):
            with self.subTest(side=side):
                path = self.roots[side] / rd.CONTROL_SYSUSERS
                raw = path.read_bytes()
                path.write_bytes(raw.replace(before, after))
                _, result = self.diff('declaration-' + side)
                self.assertTrue(any(problem.startswith(f'Control sysusers rule in {side}: {rd.CONTROL_SYSUSERS} ')
                                    for problem in result['problems']), result['problems'])
                path.write_bytes(raw)

    def test_control_rejects_other_sysusers_claims_and_unparseable_lines(self):
        cases = (
            ('old', 'usr/lib/sysusers.d/other.conf', 'g other 250\n', 'also claims'),
            ('new', 'etc/sysusers.d/other.conf', 'u! other -:250 "Other user"\n', 'also claims'),
            ('new', 'etc/sysusers.d/other.conf', 'm other aresos-tools\n', 'also claims'),
            ('old', 'usr/lib/sysusers.d/other.conf', 'u other 251 "unclosed\n', 'No closing quotation'),
            ('new', 'usr/lib/sysusers.d/other.conf', 'r - 1-999\n', 'invalid sysusers action'),
            ('new', 'usr/lib/sysusers.d/other.conf', 'u other /var/lib/other "Other"\n', 'unsupported sysusers UID/GID'),
            ('new', 'usr/local/lib/sysusers.d/other.conf', 'g other 250\n', 'also claims'),
            ('new', 'etc/sysusers.d/aresos-tools.conf', '# override\n', 'overrides'),
            ('new', 'run/sysusers.d/aresos-tools.conf', '# override\n', 'overrides'),
            ('old', 'var/usrlocal/lib/sysusers.d/aresos-tools.conf', '', 'overrides'),
        )
        for number, (side, rel, raw, reason) in enumerate(cases):
            with self.subTest(side=side, raw=raw):
                path = self.write(side, rel, raw)
                _, result = self.diff(f'sysusers-{number}')
                self.assertTrue(any(problem.startswith(f'Control sysusers rule in {side}: {rel}') and reason in problem
                                    for problem in result['problems']), result['problems'])
                path.unlink()
                for parent in path.parents:  # Remove the folders this case made, up to one the fixture has.
                    if parent == self.roots[side]:
                        break
                    try:
                        parent.rmdir()
                    except OSError:
                        break

    def test_control_rejects_colliding_or_wrong_rows_in_accounts_and_backups(self):
        cases = (
            ('old', 'passwd', '', 'other:x:250:251:Other user:/var/empty:/usr/sbin/nologin\n', 'another account'),
            ('new', 'group', '-', 'other:x:250:\n', 'another account'),
            ('new', 'passwd', '-', 'other:x:251:0250:Other user:/var/empty:/usr/sbin/nologin\n', 'another account'),
            ('new', 'passwd', '', 'aresos-tools:x:249:250:AresOS tool service:/var/lib/aresos-tools:/usr/sbin/nologin\n',
             'different or duplicate'),
            ('old', 'gshadow', '-', 'aresos-tools:!::\naresos-tools:!::\n', 'different or duplicate'),
        )
        for number, (side, name, suffix, row, reason) in enumerate(cases):
            with self.subTest(side=side, name=name + suffix, row=row):
                rel = 'etc/' + name + suffix
                raw, mode = self.ACCOUNT_FILES[name]
                self.write(side, rel, raw + row, mode)
                _, result = self.diff(f'account-{number}')
                self.assertTrue(any(problem.startswith(f'Control account rule in {side}: {rel} ') and reason in problem
                                    for problem in result['problems']), result['problems'])
                self.write(side, rel, raw, mode)

    def test_session_dropin_directory_requires_0755_and_root_ownership(self):
        rel = rd.SESSION_DROPIN_DIRECTORY
        path = self.roots['old'] / rel
        path.chmod(0o700)
        self.owners['new', rel] = (1000, 0)
        _, result = self.diff()
        for side in ('old', 'new'):
            self.assertIn(f'existing session drop-in directory in {side}: {rel} must be a plain root:root 0755 directory',
                          result['problems'])

    def test_shell_helper_rejects_build_near_misses(self):
        # B343 changes the helper again after B333. Only the cut's exact file qualifies.
        path = self.roots['new'] / SHELL_HELPER
        raw = path.read_bytes()
        cases = (
            ('b333-only', rd.git_bytes('4038b149', 'os/config/' + SHELL_HELPER), 0o755),
            ('different-byte', raw[:-1] + bytes([raw[-1] ^ 1]), 0o755),
            ('different-mode', raw, 0o744),
        )
        for name, contents, mode in cases:
            with self.subTest(name=name):
                self.write('new', SHELL_HELPER, contents, mode)
                _, result = self.diff(name)
                self.assertEqual(result['unexplained'], [SHELL_HELPER])
                self.assertIn('missing, retained or different os/config input: ' + SHELL_HELPER, result['problems'])

        self.write('new', SHELL_HELPER, raw, 0o755)
        extra = SHELL_HELPER + '.extra'
        self.write('new', extra, raw, 0o755)
        _, result = self.diff('extra-helper-file')
        self.assertEqual(result['unexplained'], [extra])

    def test_only_the_empty_dnf5_command_line_cache_folders_are_generated(self):
        # R29 dry run 46518609072 left these two empty folders; R28 had neither.
        folder = 'var/cache/libdnf5/@commandline-f1fcf1ce45c07955'
        for side in ('old', 'new'):  # Both images already have /var/cache/libdnf5.
            for parent in ('var', 'var/cache', 'var/cache/libdnf5'):
                (self.roots[side] / parent).mkdir(exist_ok=True)
                (self.roots[side] / parent).chmod(0o755)
        (self.roots['new'] / folder / 'packages').mkdir(parents=True)
        for path in (self.roots['new'] / folder, self.roots['new'] / folder / 'packages'):
            path.chmod(0o755)
        _, result = self.diff('dnf-cache-empty', status='passed')
        self.assertEqual(result['unexplained'], [])
        self.assertEqual(result['problems'], [])
        cached = self.write('new', folder + '/packages/left.rpm', 'rpm')
        _, result = self.diff('dnf-cache-file')
        self.assertIn(folder + '/packages/left.rpm', result['unexplained'])
        cached.unlink()
        (self.roots['new'] / folder / 'packages').chmod(0o700)
        _, result = self.diff('dnf-cache-mode')
        self.assertIn(folder + '/packages', result['unexplained'])
        (self.roots['new'] / folder / 'packages').chmod(0o755)
        other = 'var/cache/libdnf5/fedora-0123456789abcdef'
        (self.roots['new'] / other).mkdir()
        (self.roots['new'] / other).chmod(0o755)
        _, result = self.diff('dnf-cache-other-repo')
        self.assertIn(other, result['unexplained'])
        (self.roots['new'] / other).rmdir()
        second = 'var/cache/libdnf5/@commandline-0123456789abcdef'
        (self.roots['new'] / second / 'packages').mkdir(parents=True)
        for path in (self.roots['new'] / second, self.roots['new'] / second / 'packages'):
            path.chmod(0o755)
        _, result = self.diff('dnf-cache-second-pair')
        self.assertTrue({folder, second} <= set(result['unexplained']), result['unexplained'])
        for path in (self.roots['new'] / second / 'packages', self.roots['new'] / second):
            path.rmdir()
        (self.roots['old'] / folder).mkdir()
        (self.roots['old'] / folder).chmod(0o755)
        _, result = self.diff('dnf-cache-lone-packages')
        self.assertIn(folder + '/packages', result['unexplained'])

    def test_frame_rejects_missing_sprite_wrong_mode_and_reordered_mouse_bindings(self):
        frame = rd.FRAME_THEME_29 + '/menu-active.png'
        sprite = self.roots['new'] / frame
        sprite.unlink()
        cells = rd.FRAME_SPRITES_29 + '/shade_hover-inactive.png'
        (self.roots['new'] / cells).chmod(0o755)
        rc = (self.roots['new'] / rd.RC_XML).read_text()
        rc = rc.replace('    <default />\n', '').replace('  </mouse>', '    <default />\n  </mouse>')
        self.write('new', rd.RC_XML, rc)
        # A matching change in the candidate source cannot expand B329's reviewed XML exception.
        git_bytes = rd.git_bytes
        with patch.object(rd, 'git_bytes', side_effect=lambda commit, path:
                          rc.encode() if (commit, path) == (PROFILE_HEAD, 'os/config/' + rd.RC_XML)
                          else git_bytes(commit, path)):
            _, result = self.diff()
        self.assertIn('missing, retained or different os/config input: ' + frame, result['problems'])
        self.assertIn(cells, result['unexplained'])
        self.assertIn(rd.RC_XML, result['unexplained'])
        self.assertFalse(result['theme']['frame']['equal'])
        self.assertFalse(result['theme']['look']['equal'])

    def test_prism_rejects_visible_entry_wrong_default_and_cache_change(self):
        desktop, defaults = rd.PRISM_ENTRY_29, rd.MIME_DEFAULTS_29
        for rel, before, after in (
            (desktop, 'NoDisplay=true', 'NoDisplay=false'),
            (defaults, 'x-scheme-handler/prismlauncher=', 'x-scheme-handler/prismlauncher-test='),
        ):
            raw = (self.roots['new'] / rel).read_text()
            self.assertIn(before, raw)
            self.write('new', rel, raw.replace(before, after))
        cache = 'usr/share/applications/mimeinfo.cache'
        self.write('new', cache, '[MIME Cache]\n')
        _, result = self.diff()
        self.assertTrue({desktop, defaults, cache} <= set(result['unexplained']))

    def test_control_rejects_consistent_record_with_tampered_crx_signature(self):
        rel = rd.CHROME_BUNDLE_29 + '/extension.crx'
        raw = (self.roots['new'] / rel).read_bytes()
        raw = raw[:-1] + bytes([raw[-1] ^ 1])
        self.write('new', rel, raw)
        record = json.loads((self.roots['new'] / rd.CONTROL_RECORD).read_bytes())
        extension = record['chrome_extension']
        extension['crx_sha256'] = extension['files']['/' + rel]['sha256'] = hashlib.sha256(raw).hexdigest()
        self.write('new', rd.CONTROL_RECORD, json.dumps(record))
        _, result = self.diff()
        self.assertEqual(result['control']['error'], 'invalid Chrome CRX signature')
        self.assertIn(rel, result['unexplained'])

    def test_control_rejects_a_stale_build_hash_or_edited_ask_rules(self):
        record = json.loads((self.roots['new'] / rd.CONTROL_RECORD).read_bytes())
        record['chrome_build'] = '0' * 64
        self.write('new', rd.CONTROL_RECORD, json.dumps(record))
        self.write('new', rd.CHROME_CODE_29 + '/build-id.json', json.dumps({'build': record['chrome_build']}))
        _, result = self.diff()
        self.assertEqual(result['control']['error'], 'Chrome build differs from the reviewed 28/28a inputs')
        git_bytes = rd.git_bytes
        with patch.object(rd, 'git_bytes', side_effect=lambda commit, path:
                          git_bytes(commit, path) + b'\n' if (commit, path) == (PROFILE_HEAD, rd.ASK_RULES_29)
                          else git_bytes(commit, path)):
            _, result = self.diff('changed-ask-rules')
        self.assertEqual(result['control']['error'], 'Chrome 28/28a ask-rules.json differs from pre-28 bytes')

    def test_control_rejects_missing_view_wrong_catalogue_mode_and_neighbour_code(self):
        prefix = 'usr/libexec/aresos-control/'
        for rel, change, problem in (
            ('aresos_control/chrome/view.py', lambda path: path.unlink(), 'Control metadata'),
            ('generated/chrome-tools.json', lambda path: path.chmod(0o755), 'Control metadata'),
            ('aresos_control/chrome/extra.py', lambda path: path.write_bytes(b'# extra module\n'), 'Control extra'),
        ):
            path = self.roots['new'] / prefix / rel
            original = path.read_bytes() if path.exists() else None
            with self.subTest(rel=rel):
                change(path)
                _, result = self.diff(path.name)
                self.assertIn(problem, result['control']['error'])
            if original is None:
                path.unlink()
            else:
                self.write('new', prefix + rel, original)

    def test_control_rejects_another_extension_id_even_with_matching_policy_files(self):
        from control import chrome_image

        record = json.loads((self.roots['new'] / rd.CONTROL_RECORD).read_bytes())
        extension = record['chrome_extension']
        before = extension['id']
        after = ('b' if before[0] == 'a' else 'a') + before[1:]
        extension['id'] = after
        for name in set(chrome_image.NAMES) - {'extension.crx'}:
            rel = rd.CHROME_BUNDLE_29 + '/' + name
            raw = (self.roots['new'] / rel).read_bytes().replace(before.encode(), after.encode())
            self.write('new', rel, raw)
            extension['files']['/' + rel]['sha256'] = rd.file_sha256(self.roots['new'] / rel)
        self.write('new', rd.CONTROL_RECORD, json.dumps(record))
        _, result = self.diff()
        self.assertEqual(result['control']['error'], 'recorded extension ID differs')

    def test_control_rejects_vendor_drift_even_with_matching_file_record(self):
        rel = 'usr/lib/aresos-control/vendor/fixture.py'
        self.write('new', rel, b'# changed vendor\n')
        record = json.loads((self.roots['new'] / rd.CONTROL_RECORD).read_bytes())
        record['vendor']['/' + rel]['sha256'] = rd.file_sha256(self.roots['new'] / rel)
        self.write('new', rd.CONTROL_RECORD, json.dumps(record))
        _, result = self.diff()
        self.assertEqual(result['control']['error'], 'Control vendor differs from R28')
        self.assertIn(rel, result['unexplained'])

    def test_control_rejects_wrong_policy_link_and_preplanted_sites_state(self):
        rel = 'etc/opt/chrome/policies/managed/aresos.json'
        (self.roots['new'] / rel).unlink()
        self.link('new', (rel, '/' + rd.CHROME_BUNDLE_29 + '/native-host.json'))
        _, result = self.diff()
        self.assertIn('Control enable link: /' + rel, result['control']['error'])
        self.write('new', rd.CHROME_SITES_29, b'{"format":0,"hosts":[]}', 0o640)
        _, result = self.diff('preplanted')
        self.assertEqual(result['control']['error'], 'Chrome sites state in image')

    def test_gh_rejects_a_different_binary_lock_and_another_rpm_payload_file(self):
        pin = json.loads((self.roots['new'] / rd.GH_RECORD_29).read_bytes())
        self.write('new', rd.GH_RECORD_29, json.dumps(pin))  # Same JSON, different bytes.
        self.write('new', rd.GH_BINARY_29, b'different gh binary', 0o755)
        payload = next(path for path in pin['payload_paths'] if path.endswith('/gh.1'))
        self.write('old', payload[1:], b'unexpected on both sides')
        self.write('new', payload[1:], b'unexpected on both sides')
        _, result = self.diff()
        self.assertTrue({rd.GH_RECORD_29, rd.GH_BINARY_29} <= set(result['unexplained']))
        self.assertIn('18c-b gh RPM payload outside the one extracted binary: ' + payload, result['problems'])

    def test_guardian_audit_requires_exact_fields_types_and_row_order(self):
        raw = (self.roots['new'] / rd.UPDATERS).read_text()
        console, guardian, control = json.loads(raw)
        cases = {
            'extra-field': [console, dict(guardian, extra=None), control],
            'missing-field': [console, {key: value for key, value in guardian.items() if key != 'sub_state'}, control],
            'guardian-type': [console, dict(guardian, suspicious=0), control],
            'existing-type': [dict(console, suspicious=0), guardian, control],
            'command-order': [console, dict(guardian, commands=guardian['commands'][::-1]), control],
            'row-order': [guardian, console, control],
        }
        payloads = {name: json.dumps(rows, sort_keys=True) for name, rows in cases.items()}
        payloads['duplicate-field'] = raw.replace('"sub_state": null', '"sub_state": "running", "sub_state": null', 1)
        for name, payload in payloads.items():
            with self.subTest(name=name):
                self.write('new', rd.UPDATERS, payload)
                _, result = self.diff(name)
                self.assertIn(rd.UPDATERS, result['unexplained'])
                self.assertIn('guardian updater audit row missing or different, or existing rows changed', result['problems'])

    def test_missing_paths_and_near_misses_stop_even_without_a_diff(self):
        for side in ('old', 'new'):
            for rel in (rd.GUARDIAN_LINK[0], rd.GUARDIAN_DROPIN, rd.PRISM + '/launcher', rd.UPDATERS,
                        '/usr/bin/java', rd.ALTERNATIVES_ADMIN + 'jre_25_openjdk', rd.CONTROL_UNIT, FONT_32):
                path = self.roots[side] / rel.lstrip('/')
                path.unlink(missing_ok=True)
        (self.roots['new'] / TYPELIB).unlink()
        (self.roots['new'] / rd.RC_XML).chmod(0o755)
        (self.roots['old'] / 'usr/libexec/aresos-shell').chmod(0o644)
        self.rebuilt = False
        self.verify = 'missing     /' + TYPELIB
        _, result = self.diff()
        for reason in (rd.GUARDIAN_DROPIN, 'guardian enable link', 'updater audit', TYPELIB, 'complete typed inventory',
                       'deterministic rebuild', 'alternatives groups', 'font caches missing', 'Control install',
                       rd.RC_XML, 'usr/libexec/aresos-shell', 'rpm verification'):
            self.assertTrue(any(reason in problem for problem in result['problems']), reason)

    def test_labwc_detects_a_file_missing_from_both_images_and_both_rpm_lists(self):
        rel = 'usr/share/doc/labwc/NEWS.md'
        for root in self.roots['old'], self.roots['new']:
            (root / rel).unlink()
        _, result = self.diff('missing-from-both-images')
        self.assertIn('missing or different non-ghost RPM file: /' + rel, result['labwc']['error'])
        self.assertNotIn(rel, result['unexplained'])
        for side in 'old', 'new':
            self.labwc_lists[side].remove(rel)
            del self.labwc_records[side][rel]
        _, result = self.diff('also-missing-from-rpms')
        self.assertIn('RPM file list differs from the reviewed', result['labwc']['error'])

    def test_labwc_requires_both_rpm_records_and_unchanged_payload_bytes(self):
        rel = 'usr/share/doc/labwc/NEWS.md'
        for side in 'old', 'new':
            row = self.labwc_records[side][rel]
            for index, value in ((3, str(rd.RPMFILE_GHOST)), (6, '0' * 64)):
                with self.subTest(side=side, index=index):
                    original, row[index] = row[index], value
                    _, result = self.diff(f'record-{side}-{index}')
                    self.assertIn(f'labwc {side}: missing or different non-ghost RPM file: /{rel}',
                                  result['labwc']['error'])
                    row[index] = original
        self.write('new', rel, 'changed doc and matching RPM digest\n')
        self.labwc_records['new'][rel] = self.rpm_record('new', rel)
        _, result = self.diff('changed-doc')
        self.assertIn('changed bytes or metadata outside the two binaries: ' + rel, result['labwc']['error'])
        self.assertIn(rel, result['unexplained'])

    def test_labwc_requires_exact_build_id_links_and_metadata(self):
        rel = 'usr/lib/.build-id/a1/' + REBUILT_IDS[LABWC][2:]
        link = self.roots['new'] / rel
        link.unlink()
        link.symlink_to('../../../../' + LABNAG)
        self.labwc_records['new'][rel] = self.rpm_record('new', rel)
        _, result = self.diff('wrong-link-target')
        self.assertIn('missing or different build-ID link: /' + rel, result['labwc']['error'])
        link.unlink()
        link.symlink_to('../../../../' + LABWC)
        self.labwc_records['new'][rel] = self.rpm_record('new', rel)
        stale = 'usr/lib/.build-id/6e/' + FEDORA_IDS[LABWC][2:]
        self.link('new', (stale, '../../../../' + LABWC))
        _, result = self.diff('stale-link')
        self.assertIn('build-ID link occurs in both images', result['labwc']['error'])
        (self.roots['new'] / stale).unlink()
        self.xattrs['old', LABWC] = {'user.unexpected': '31'}
        _, result = self.diff('unexpected-xattr')
        self.assertIn('labwc old: missing or different executable metadata: /' + LABWC, result['labwc']['error'])

    def test_labwc_requires_fedoras_build_ids_and_exact_candidate_link_names(self):
        for side, build_id in (('old', FEDORA_IDS[LABWC]), ('new', REBUILT_IDS[LABWC])):
            path = self.roots[side] / LABWC
            raw = path.read_bytes().replace(bytes.fromhex(build_id), bytes.fromhex('37' * 20))
            self.write(side, LABWC, raw, 0o755)
            self.labwc_records[side][LABWC] = self.rpm_record(side, LABWC)
            _, result = self.diff(f'wrong-build-id-{side}')
            self.assertIn('build ID differs from Fedora labwc' if side == 'old' else
                          'missing or different build-ID link', result['labwc']['error'])
            self.write(side, LABWC, raw.replace(bytes.fromhex('37' * 20), bytes.fromhex(build_id)), 0o755)
            self.labwc_records[side][LABWC] = self.rpm_record(side, LABWC)

    def test_labwc_can_share_one_build_id_directory(self):
        for build_id in REBUILT_IDS.values():
            folder = self.roots['new'] / 'usr/lib/.build-id' / build_id[:2]
            (folder / build_id[2:]).unlink()
            folder.rmdir()
        self.install_labwc('new', {LABWC: '6e' + 'a1' * 19, LABNAG: '6e' + 'b2' * 19})
        self.write('new', rd.LABWC_RECORD, self.labwc_lock_bytes())
        _, result = self.diff(status='passed')
        self.assertEqual(len(result['labwc']['old']['paths']), 64)
        self.assertEqual(len(result['labwc']['new']['paths']), 63)
        self.write('new', 'usr/lib/.build-id/6e/unreviewed', 'extra')
        _, result = self.diff('unreviewed-build-id-neighbor')
        self.assertEqual(result['unexplained'], ['usr/lib/.build-id/6e/unreviewed'])

    def test_labwc_needs_both_clean_rpm_verifications(self):
        self.verify_labwc['old'] = 'missing     /' + LABWC
        _, result = self.diff('old-rpm-verification')
        self.assertIn('labwc old: rpm verification failed', result['labwc']['error'])
        self.assertEqual(result['labwc']['old_rpm_verify']['line_count'], 1)
        self.verify_labwc['old'] = ''
        self.verify_labwc['new'] = subprocess.CalledProcessError(1, ['rpm'], output='')
        _, result = self.diff('new-rpm-verification')
        self.assertIn('labwc new: rpm verification failed', result['labwc']['error'])
        self.assertEqual(result['labwc']['new_rpm_verify']['exit_code'], 1)
        self.assertIn(LABWC, result['unexplained'])

    def test_labwc_requires_each_of_the_four_cut_pins(self):
        for kind in ('normalized_sha256', 'loaded_sha256'):
            for path in ('/' + LABWC, '/' + LABNAG):
                with self.subTest(kind=kind, path=path):
                    original = self.labwc_lock['result'][kind][path]
                    self.labwc_lock['result'][kind][path] = '0' * 64
                    self.write('new', rd.LABWC_RECORD, self.labwc_lock_bytes())
                    _, result = self.diff(f'{kind}-{path.rsplit("/", 1)[1]}')
                    self.assertIn(kind + ' differs from the lock', result['labwc']['error'])
                    self.labwc_lock['result'][kind][path] = original

    def test_labwc_refuses_swapped_executables_even_with_the_expected_build_ids(self):
        raw = {rel: (self.roots['new'] / rel).read_bytes() for rel in REBUILT_IDS}
        for target, source in ((LABWC, LABNAG), (LABNAG, LABWC)):
            swapped = raw[source].replace(bytes.fromhex(REBUILT_IDS[source]), bytes.fromhex(REBUILT_IDS[target]))
            self.write('new', target, swapped, 0o755)
            self.labwc_records['new'][target] = self.rpm_record('new', target)
        _, result = self.diff()
        self.assertIn('normalized_sha256 differs from the lock', result['labwc']['error'])
        for kind in ('normalized_sha256', 'loaded_sha256'):
            pins = self.labwc_lock['result'][kind]
            self.assertNotEqual(pins['/' + LABWC], pins['/' + LABNAG])
            self.assertEqual(result['labwc'][kind], {'/' + LABWC: pins['/' + LABNAG], '/' + LABNAG: pins['/' + LABWC]})

    def test_labwc_rejects_an_extra_rpm_path(self):
        rel = 'usr/share/doc/labwc/extra'
        self.write('new', rel, b'extra RPM payload')
        self.labwc_lists['new'].append(rel)
        self.labwc_records['new'][rel] = self.rpm_record('new', rel)
        _, result = self.diff()
        self.assertIn('labwc new: RPM file list differs from the reviewed', result['labwc']['error'])

    def test_labwc_rejects_a_duplicate_rpm_record(self):
        self.labwc_records['new']['duplicate'] = self.labwc_records['new'][LABWC]
        _, result = self.diff()
        self.assertIn('labwc new: missing or different non-ghost RPM file: /' + LABWC, result['labwc']['error'])

    def test_labwc_rejects_a_valid_but_stale_installed_lock(self):
        stale = REAL_GIT('show', f'{MAIN}:{rd.LABWC_LOCK_29}')
        self.assertNotEqual(stale, self.labwc_lock_bytes())
        self.write('new', rd.LABWC_RECORD, stale)
        _, result = self.diff()
        self.assertNotIn('error', result['labwc'])
        self.assertIn(rd.LABWC_RECORD, result['unexplained'])

    def test_labwc_accepts_reviewed_debug_variation_and_rejects_loaded_padding_changes(self):
        path = self.roots['new'] / LABWC
        raw = path.read_bytes()
        debug = raw.replace(b'labwc.debug\0\x01', b'labwc.debug\0\x02')
        self.assertNotEqual(debug, raw)
        path.write_bytes(debug)
        self.labwc_records['new'][LABWC] = self.rpm_record('new', LABWC)
        self.diff('debuglink', status='passed')
        headers, _ = r311.loaded_image.program_headers(raw)
        offset = next(start + size for kind, start, size, _ in headers if kind == r311.PT_NOTE)
        path.write_bytes(raw[:offset] + bytes([raw[offset] ^ 1]) + raw[offset + 1:])
        self.labwc_records['new'][LABWC] = self.rpm_record('new', LABWC)
        _, result = self.diff('loaded-padding')
        self.assertEqual(result['labwc']['normalized_sha256'], self.labwc_lock['result']['normalized_sha256'])
        self.assertIn('loaded_sha256 differs from the lock', result['labwc']['error'])

    def test_labwc_refuses_an_unreviewed_version_even_with_matching_rpm_nevra(self):
        unreviewed = REBUILT.replace('aresos1', 'aresos2')
        self.labwc_lock['result']['nevra'] = unreviewed
        self.rpms['new'][unreviewed] = self.rpms['new'].pop(REBUILT)
        self.write('new', rd.LABWC_RECORD, self.labwc_lock_bytes())
        _, result = self.diff()
        self.assertIn('result.nevra is not the reviewed build', result['problems'][0])

    def test_labwc_refuses_download_pin_drift_without_a_nevra_change(self):
        raw = json.loads(lock29())
        next(row for row in raw['packages'] if row['nevra'] == FEDORA)['sha256'] = '0' * 64
        git_bytes = rd.git_bytes
        with patch.object(rd, 'git_bytes', side_effect=lambda rev, path:
                          json.dumps(raw).encode() if (rev, path) == (PROFILE_HEAD, 'os/packages.lock.json') else git_bytes(rev, path)):
            _, result = self.diff()
        self.assertEqual(result['problems'], ['R29 download lock changes existing RPM pins'])

    def test_renewed_mod_pin_binds_jar_lock_and_record_in_both_images(self):
        lock_path = 'os/minecraft/desktop.lock.json'
        real_git_bytes = rd.git_bytes
        before = real_git_bytes(PROFILE_HEAD, lock_path)
        old_pin = self.jar['new']
        # Use the R29 cut's reproduced artifact even after later releases renew the checkout lock.
        pin = self.jar['new'] = '4846c24fbdd5fd69000bd68a4bac26a011aba6e3c6c8f8324852978aba00ab5f'
        raw = before.replace(old_pin.encode(), pin.encode())
        self.assertNotEqual(raw, before)
        self.assertTrue(rd.jar_pin_only(before, raw))
        self.write('new', rd.DESKTOP_LOCK, raw)
        self.write('new', rd.MOD_RECORD, json.dumps(dict(sha256=pin, source_revision=PROFILE_HEAD,
                                                        pinned_sha256=pin), indent=2) + '\n')
        def git_bytes(revision, path):
            return raw if (revision, path) == (PROFILE_HEAD, lock_path) else real_git_bytes(revision, path)
        with patch.object(rd, 'git_bytes', side_effect=git_bytes):
            evidence, result = self.diff(status='passed')
            self.assertEqual(result['unexplained'], [])
            with gzip.open(evidence / 'classified-files.json.gz', 'rt') as stream:
                self.assertEqual(json.load(stream)[rd.MOD_JAR]['reason'], rd.JAR_REASON_29)
            self.jar['old'] = 'd' * 64
            _, result = self.diff('bad-old-jar')
            self.assertIn(rd.MOD_JAR, result['unexplained'])

    def test_mode_attribute_and_unreviewed_generated_changes_stay_unexplained(self):
        self.write('new', 'usr/lib/sysimage/libdnf5/unreviewed.toml', 'update')
        self.write('new', rd.RPM_DATABASE, 'changed', 0o600)
        self.write('new', rd.LABWC_RECORD, '{}')
        self.xattrs['old', 'usr/libexec/aresos-cover'] = {'user.unexpected': '31'}
        self.write('new', 'usr/share/aresos/policy/masked-system-units.txt', '')
        _, result = self.diff()
        self.assertIn(rd.RPM_DATABASE, result['unexplained'])
        self.assertIn(rd.LABWC_RECORD, result['unexplained'])
        self.assertIn('usr/libexec/aresos-cover', result['unexplained'])
        self.assertIn('usr/lib/sysimage/libdnf5/unreviewed.toml', result['unexplained'])
        self.assertTrue(any('unreviewed unit unmasked' in problem for problem in result['problems']))

    def test_missing_input_and_wrong_cut_merge_write_stopped_result_before_mounting(self):
        real_git = rd.git
        cases = [
            (('ls-tree', '--name-only', 'HEAD', *rd.IMAGE_SOURCES_29), 'os/labwc', 'missing from HEAD'),
            (('diff', '-z', '--name-only', '--no-renames', MAIN, 'HEAD', '--', *rd.IMAGE_SOURCES_29),
             'os/labwc/stage.py\0', 'differ from main'),
            (('ls-tree', 'HEAD', '--', *rd.LABWC_INPUT_MODES_29), rd.LABWC_ELF_29, 'wrong Git type or mode'),
            (('ls-tree', 'HEAD', '--', *rd.GH_INPUTS_29), rd.GH_KEY_29, 'gh lock or signing key missing'),
        ]
        for index, (intercept, path, expected) in enumerate(cases):
            def git(*args, **kwargs):
                if args == intercept:
                    if args[0] == 'ls-tree':
                        return '\n'.join(line for line in real_git(*args, **kwargs).splitlines()
                                         if line.split('\t')[-1] != path)
                    return path
                return real_git(*args, **kwargs)
            with self.subTest(expected=expected), patch.object(rd, 'git', side_effect=git):
                _, result = self.diff(f'evidence-{index}')
                self.assertIn(expected, result['problems'][0])
                self.commands.assert_not_called()

    def test_local_files_copied_from_os_stop_before_mounting(self):
        real_git = rd.git
        checkout = self.work / 'checkout'
        checkout.mkdir()
        real_git('-C', checkout, 'init', '--quiet')
        (checkout / '.gitignore').write_bytes(rd.git_bytes(PROFILE_HEAD, '.gitignore') + b'\n.env\n')
        ignored = ('os/.env', 'os/config/var/log/dnf5.log', 'os/tests/ci/.env')
        untracked = ('os/private-notes.txt', 'os/tests/audit notes.txt', 'os/tests/sub/test_bench_local.py',
                     'os/tests/test_benchmark.py', 'os/tests/__pycache__-extra/local.py')
        edited = ('os/tests/fixture.txt', 'os/look/example.txt')
        excluded = ('os/ci/local-fixture.txt', 'os/manifest/ci/.env', 'os/release/local.txt', 'os/README.md',
                    'os/tests/test_bench_local.py', 'os/tests/__pycache__/bench.pyc')
        for rel in (*edited, *excluded):
            path = checkout / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text('tracked fixture\n')
            real_git('-C', checkout, 'add', '-f', '--', rel)
        real_git('-C', checkout, '-c', 'user.name=Fixture', '-c', 'user.email=fixture@example.invalid',
                 'commit', '--quiet', '-m', 'context fixture')
        for rel in (*ignored, *untracked, *edited, *excluded, 'mod/.env'):
            path = checkout / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text('local fixture bytes\n')
        for rel in ignored:
            real_git('-C', checkout, 'check-ignore', '--quiet', '--', rel)
        real_git('-C', checkout, 'add', '--', edited[0])

        def git(*args, **kwargs):
            if args[:4] == ('ls-files', '-z', '--others', '--') or args == (
                    'diff', '-z', '--name-only', '--no-renames', 'HEAD', '--', 'os'):
                return REAL_GIT('-C', checkout, *args, **kwargs)
            return real_git(*args, **kwargs)

        with patch.object(rd, 'git', side_effect=git), patch.object(rd, 'changed_build_context29', self.scan_context):
            _, result = self.diff()
            self.assertEqual(result['problems'], [
                'local changes in the os/ build context. Restore or move these paths before rebuilding: '
                + ', '.join(sorted((*ignored, *untracked, *edited)))])
            self.commands.assert_not_called()
            for rel in (*ignored, *untracked):
                (checkout / rel).unlink()
            real_git('-C', checkout, 'restore', '--source=HEAD', '--staged', '--worktree', '--', *edited)
            self.assertEqual(rd.verify_source29(R28, MAIN)[1], [])
