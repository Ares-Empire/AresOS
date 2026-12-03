"""The release mod stage and the isolated mod-store job (package 368d)."""
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile

import test_package_store as rpm_store_tests
from test_release28 import run_name, inputs

ROOT = Path(__file__).resolve().parents[2]
WORKFLOW = rpm_store_tests.WORKFLOW
PRODUCER = 'a' * 40
JAR = b'the qualified jar fixture'
HASH = hashlib.sha256(JAR).hexdigest()
UNPINNED = 'MOD_JAR_UNPINNED pin {pin}, built {built} from {revision}: throwaway mod jar differs from the desktop lock'


class ModStoreTest(unittest.TestCase):
    def setUp(self):
        work = ROOT / '.work'
        work.mkdir(exist_ok=True)
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory(dir=work)))
        self.os = self.root / 'os'
        (self.os / 'ci').mkdir(parents=True)
        (self.os / 'minecraft').mkdir()
        (self.os / 'manifest').mkdir()
        for name in ('Containerfile', 'mod-build.sh', 'mod_store.py', 'ci/build-mod.sh', 'ci/mod-store.sh',
                     'minecraft/desktop.lock.json', 'ci/pull-mod-store.sh', 'ci/store-registry.sh',
                     'ci/check-build.sh', 'manifest/base.json', 'ci/current_release.py', 'ci/current-release.json'):
            shutil.copyfile(ROOT / 'os' / name, self.os / name)
        shutil.copyfile(ROOT / '.gitattributes', self.root / '.gitattributes')
        (self.root / 'mod').mkdir()
        (self.root / 'mod/example').write_text('mod source fixture\n')
        self.lock_path = self.os / 'minecraft/desktop.lock.json'
        self.lock = json.loads(self.lock_path.read_text())
        self.row = next(row for row in self.lock['mods'] if row['file'] == 'aresos.jar')
        (self.root / 'mod/gradle.properties').write_text(f'version={self.row["version"]}\n')
        self.git('init', '-q')
        self.revision = self.commit('Build inputs', '.')
        self.identity = self.checkout(self.revision)
        self.folder = self.root / 'pulled'
        self.folder.mkdir()
        (self.folder / 'aresos.jar').write_bytes(JAR)
        self.out = self.root / 'out'
        self.row['sha256'] = HASH
        self.row['prebuilt'] = {'image': 'ghcr.io/ares-empire/aresos@sha256:' + 'd' * 64, 'revision': PRODUCER,
                                'run': '42', 'identity': dict(self.identity['identity'])}
        self.write_lock()

    def git(self, *args):
        return subprocess.check_output(['git', *args], cwd=self.root, text=True)

    def commit(self, message, *paths):
        self.git('add', *paths)
        self.git('-c', 'user.name=Test', '-c', 'user.email=fixture', '-c', 'commit.gpgsign=false',
                 'commit', '-qm', message)
        return self.git('rev-parse', 'HEAD').strip()

    def checkout(self, revision):
        result = self.command('identity', revision)
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def write_lock(self):
        self.lock_path.write_text(json.dumps(self.lock))

    def command(self, *args):
        return subprocess.run([sys.executable, '-I', '-B', self.os / 'mod_store.py', *args],
                              cwd=self.root, text=True, capture_output=True, timeout=10)

    def shell(self, *args, env):
        return subprocess.run(['bash', *args], cwd=self.root, env=env, text=True, capture_output=True, timeout=10)

    def fake_tools(self, **scripts):
        bin_dir = self.root / 'bin'
        bin_dir.mkdir(exist_ok=True)
        for name, script in scripts.items():
            path = bin_dir / name
            path.write_text(script)
            path.chmod(0o755)
        return os.environ | {'PATH': f'{bin_dir}:{os.environ["PATH"]}'}

    def release(self, identity=None):
        env = os.environ | {'ARESOS_MOD_IDENTITY': json.dumps(identity or self.identity)}
        return subprocess.run(['bash', self.os / 'mod-build.sh', 'mod', self.folder, self.out, self.revision],
                              cwd=self.root, env=env, text=True, capture_output=True, timeout=10)

    def refused(self, message):
        result = self.release()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn(message, result.stderr)
        self.assertFalse((self.out / 'aresos.jar').exists())

    def test_release_runs_without_gradlew_and_uses_the_producer_revision(self):
        result = self.release()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(),
                         f'MOD_JAR_PREBUILT {HASH} tree {self.identity["identity"]["mod_tree"]} from {PRODUCER} run 42')
        self.assertEqual((self.out / 'aresos.jar').read_bytes(), JAR)

    def test_missing_prebuilt_pin_refuses_even_with_a_jar(self):
        del self.row['prebuilt']
        self.write_lock()
        self.refused('has no prebuilt pin for aresos.jar')
        result = self.command('reference', self.revision)
        self.assertEqual(result.returncode, 1)
        self.assertIn('Run check_build=mod-store', result.stderr)

    def test_each_identity_field_independently_refuses(self):
        for name, old in self.identity['identity'].items():
            with self.subTest(field=name):
                self.row['prebuilt']['identity'][name] = old[:-1] + ('1' if old[-1] != '1' else '2')
                self.write_lock()
                self.refused(f'identity {name} differs')
                result = self.command('reference', self.revision)
                self.assertEqual(result.returncode, 1)
                self.assertIn(f'identity {name} differs', result.stderr)
                self.row['prebuilt']['identity'][name] = old

    def test_wrong_jar_hash_refuses(self):
        (self.folder / 'aresos.jar').write_bytes(b'other bytes')
        self.refused('aresos.jar SHA-256 differs')

    def test_missing_jar_refuses(self):
        (self.folder / 'aresos.jar').unlink()
        self.refused('missing a regular aresos.jar')

    def test_extra_store_file_refuses(self):
        (self.folder / '.extra').touch()
        self.refused('must hold only aresos.jar')
        result = self.command('verify', self.folder, HASH)
        self.assertEqual(result.returncode, 1)
        self.assertIn('must hold only aresos.jar', result.stderr)

    def test_recipe_bytes_in_the_image_are_checked_again(self):
        with (self.os / 'mod-build.sh').open('a') as f:
            f.write('# changed recipe\n')
        self.refused('identity recipe_sha256 differs')
        result = self.command('identity', self.revision)
        self.assertEqual(result.returncode, 1)
        self.assertIn('differs from', result.stderr)

    def test_unrelated_image_changes_do_not_change_the_identity(self):
        (self.os / 'build.sh').write_text('unrelated image build change\n')
        # A new Fedora store: its stage comes after the mod stages and must not cost a new fill.
        path = self.os / 'Containerfile'
        renewed, count = re.subn(r'(@sha256:)[0-9a-f]{64}( AS locked-packages\n)', r'\g<1>' + 'e' * 64 + r'\2', path.read_text())
        self.assertEqual(count, 1)
        path.write_text(renewed)
        head = self.commit('Unrelated build and pin change', 'os/build.sh', 'os/Containerfile', 'os/minecraft/desktop.lock.json')
        self.assertNotEqual(head, self.revision)
        self.assertEqual(self.checkout(head)['identity'], self.identity['identity'])
        self.assertEqual(self.command('reference', head).stdout.strip(), self.row['prebuilt']['image'])

    def test_throwaway_stage_comments_do_not_change_the_identity(self):
        path = self.os / 'Containerfile'
        path.write_text(path.read_text().replace(' AS mod-throwaway\n', ' AS mod-throwaway\n  # explanation\n'))
        head = self.commit('Stage comment', 'os/Containerfile')
        self.assertEqual(self.checkout(head)['identity'], self.identity['identity'])

    def test_throwaway_stage_instruction_changes_the_identity(self):
        path = self.os / 'Containerfile'
        path.write_text(path.read_text().replace(' AS mod-throwaway\n',
                                               ' AS mod-throwaway\nENV JAVA_TOOL_OPTIONS=-Duser.language=de\n'))
        head = self.commit('Stage environment', 'os/Containerfile')
        self.refused('identity stage_sha256 differs')
        result = self.command('reference', head)
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn('identity stage_sha256 differs', result.stderr)

    def test_root_attributes_change_the_identity(self):
        with (self.root / '.gitattributes').open('a') as f:
            f.write('mod/example export-ignore\n')
        head = self.commit('Archive attributes', '.gitattributes')
        result = self.command('reference', head)
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn('identity attributes_sha256 differs', result.stderr)

    def pull_fixture(self):
        manifest = b'{"schemaVersion":2}'
        digest = hashlib.sha256(manifest).hexdigest()
        self.row['prebuilt']['image'] = image = f'ghcr.io/ares-empire/aresos@sha256:{digest}'
        self.write_lock()
        runner = self.root / 'runner'
        runner.mkdir()
        calls = self.root / 'calls'
        auth = runner / 'aresos-mod-pull/auth.json'
        fake = f"""#!/bin/bash
set -eu
test -z "${{GH_TOKEN-}}${{GITHUB_TOKEN-}}${{package_token-}}"
echo "$*" >> {calls}
case "$1/$2" in
    podman/login) test "$(cat)" = fixture-token; touch {auth} ;;
    skopeo/inspect) test -f {auth}; printf %s "$MANIFEST" ;;
    podman/pull) test -f {auth}; test "${{!#}}" = {image} ;;
    podman/image)
        case "$3" in
            inspect)
                case "$5" in
                    '{{{{.Digest}}}}') printf '%s\\n' "$DIGEST" ;;
                    '{{{{ index .Config.Labels "io.aresos.mod" }}}}') printf '%s\\n' "$METADATA" ;;
                    *) exit 99 ;;
                esac ;;
            mount) test ! -e {auth}; printf '%s\\n' {self.folder} ;;
            unmount) ;;
            *) exit 99 ;;
        esac ;;
    install/-m) shift 2; shift 5; cp -- "$1" "$2" ;;
    *) exec "$@" ;;
esac
"""
        env = self.fake_tools(sudo=fake) | {
            'RUNNER_TEMP': str(runner), 'GITHUB_ACTOR': 'fixture', 'GH_TOKEN': 'fixture-token',
            'GITHUB_TOKEN': 'fixture-token', 'package_token': 'fixture-token',
            'MANIFEST': manifest.decode(), 'DIGEST': 'sha256:' + digest,
            'METADATA': json.dumps({'revision': PRODUCER, 'identity': self.identity['identity'], 'sha256': HASH}),
        }

        def pull(**changed):
            calls.write_text('')
            result = self.shell('os/ci/pull-mod-store.sh', env=env | changed)
            self.assertFalse(auth.exists(), result.stderr)
            return result

        return pull, calls, image

    def test_pull_checks_both_digests_and_inventory_before_staging_jar(self):
        pull, calls, image = self.pull_fixture()
        staged = self.root / '.work/mod-pull/files/aresos.jar'
        accepted = pull()
        self.assertEqual(accepted.returncode, 0, accepted.stderr)
        self.assertEqual(accepted.stdout.strip(), f'MOD_STORE_PULLED {image}')
        self.assertEqual(staged.read_bytes(), JAR)
        for changes, failure in (({'MANIFEST': 'other'}, 'registry manifest is'),
                                 ({'DIGEST': 'sha256:' + '0' * 64}, 'Podman has digest')):
            result = pull(**changes)
            self.assertEqual(result.returncode, 1)
            self.assertIn(failure, result.stderr)
            self.assertFalse(staged.exists())
            self.assertNotIn('podman image mount', calls.read_text())
        (self.folder / 'extra').touch()
        result = pull()
        self.assertEqual(result.returncode, 1)
        self.assertIn('must hold only aresos.jar', result.stderr)
        self.assertIn('podman image unmount', calls.read_text())
        self.assertFalse(staged.exists())

    def test_pull_refuses_an_edited_pin_that_fits_the_checkout_but_differs_from_the_store(self):
        pull, calls, image = self.pull_fixture()
        pin = self.row['prebuilt']
        staged = self.root / '.work/mod-pull/files/aresos.jar'
        for field in ('revision', 'sha256', 'mod_tree'):
            with self.subTest(field=field):
                if field == 'revision':
                    pin['revision'] = 'b' * 40
                    detail = 'revision differs'
                elif field == 'sha256':
                    self.row['sha256'] = 'b' * 64
                    detail = 'sha256 differs'
                else:
                    (self.root / 'mod/example').write_text('new mod source\n')
                    head = self.commit('New mod tree', 'mod/example')
                    pin['identity'] = self.checkout(head)['identity']
                    detail = 'identity mod_tree differs'
                self.write_lock()
                reference = self.command('reference', self.git('rev-parse', 'HEAD').strip())
                self.assertEqual(reference.stdout.strip(), image, reference.stderr)
                result = pull()
                self.assertEqual(result.returncode, 1, result.stdout)
                self.assertIn(detail, result.stderr)
                self.assertIn('store label has', result.stderr)
                self.assertNotIn('podman image mount', calls.read_text())
                self.assertFalse(staged.exists())
                pin['revision'] = PRODUCER
                self.row['sha256'] = HASH

    def test_pull_requires_the_producer_label(self):
        pull, calls, _ = self.pull_fixture()
        result = pull(METADATA='')
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn('missing or invalid io.aresos.mod label', result.stderr)
        self.assertNotIn('podman image mount', calls.read_text())

    def check_build(self, job, *mod_lines):
        (self.os / 'packages.lock.json').write_text('{"packages": [{}]}')
        (self.os / 'ci/pull-package-store.sh').write_text('test "$1" = check\n')
        # Stop just past the build log checks, before the VM steps.
        (self.os / 'ci/check-image.sh').write_text('exit 3\n')
        kind = 'throwaway' if job == 'check-build' else 'release'
        revision = self.git('rev-parse', 'HEAD').strip()
        env = self.fake_tools(sudo='''#!/bin/bash
set -eu
case "$1/$2" in
    podman/build) printf '%s\\n' "$@" > build-args; printf '%s\\n' "$BUILD_LINES" ;;
    podman/image) test "$3" = inspect ;;
    *) exit 99 ;;
esac
''')
        lines = (f'MOD_SOURCE {revision} {"b" * 64}', *mod_lines,
                 f'LOCKED_RPMS_CHECKED 1 files, all signed by {"b" * 40} kind={kind}',
                 'LOCKED_RPM_TRANSACTION fixture', 'DESKFLOW_STABLE_RECEIPT fixture')
        return self.shell('os/ci/check-build.sh', 'build', env=env | {'GITHUB_JOB': job, 'BUILD_LINES': '\n'.join(lines)})

    def test_release_build_passes_the_context_and_checkout_identity_to_podman(self):
        context = self.root / '.work/mod-pull/files'
        context.parent.mkdir(parents=True)
        shutil.copytree(self.folder, context)
        receipt = self.command('log', self.revision).stdout.strip()
        result = self.check_build('release-30-dry-run', receipt, f'MOD_JAR_PINNED {HASH}')
        self.assertEqual(result.returncode, 3, result.stdout + result.stderr)
        args = (self.root / 'build-args').read_text().splitlines()
        checkout = self.command('identity', self.revision).stdout.strip()
        self.assertEqual(args, ['podman', 'build', '--pull=missing', '--format=oci',
                                '--build-arg', f'ARESOS_SOURCE_REVISION={self.revision}',
                                '--build-arg', 'ARESOS_BUILD_KIND=release',
                                '--build-context', f'mod-store-input={context}',
                                '--build-arg', f'ARESOS_MOD_IDENTITY={checkout}',
                                '--tag', 'localhost/aresos:check', '--file', 'os/Containerfile', 'os'])

    def test_same_identity_source_build_fails_on_unpinned_bytes(self):
        built = hashlib.sha256(b'other bytes').hexdigest()
        for state in ('same identity', 'other identity', 'no prebuilt'):
            with self.subTest(state=state):
                if state == 'other identity':
                    self.row['prebuilt']['identity']['mod_tree'] = 'b' * 40
                if state == 'no prebuilt':
                    del self.row['prebuilt']
                self.write_lock()
                unpinned = UNPINNED.format(pin=HASH, built=built, revision=self.revision)
                result = self.check_build('check-build', f'MOD_JAR_BUILT {built} from {self.revision}', unpinned)
                if state == 'same identity':
                    self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
                    self.assertIn('MOD_JAR_UNPINNED for the pinned build identity', result.stderr)
                    self.assertNotIn('::warning', result.stdout)
                else:
                    self.assertEqual(result.returncode, 3, result.stdout + result.stderr)
                    self.assertIn(f'::warning title=Mod jar is not its pin::{unpinned}', result.stdout)

    def fill_fixture(self):
        (self.os / 'ci/builder-tools.py').write_text('import sys\nassert sys.argv[1:] == ["--check"]\n')
        (self.root / 'runner').mkdir()
        (self.root / 'tools').mkdir()
        with zipfile.ZipFile(self.root / 'tools/jar', 'w') as archive:
            archive.writestr('entry', JAR)
        self.fill_hash = hashlib.sha256((self.root / 'tools/jar').read_bytes()).hexdigest()
        self.fill_manifest = '{"schemaVersion":2}'
        self.fill_digest = 'sha256:' + hashlib.sha256(self.fill_manifest.encode()).hexdigest()
        self.fill_work = self.root / '.work/mod-store'
        self.fill_calls = self.root / 'calls'

        sudo = f"""#!{sys.executable}
import json
import os
from pathlib import Path
import shutil
import sys

tool, action, *args = sys.argv[1:]
assert not any(os.getenv(name) for name in ('GH_TOKEN', 'GITHUB_TOKEN', 'package_token')), 'exported fixture token'
with Path('calls').open('a') as log:
    print(tool, action, *args, file=log)
work = Path('.work/mod-store')
auth = Path('runner/aresos-mod-store/auth.json')
if (tool, action) == ('podman', 'build'):
    tag = args[args.index('--tag') + 1]
    if tag != 'localhost/aresos-mod:store':
        assert '--no-cache' in args and args[args.index('--target') + 1] == 'mod'
        assert 'ARESOS_BUILD_KIND=throwaway' in args
        assert 'ARESOS_SOURCE_REVISION=' + os.environ['REVISION'] in args
        print('MOD_SOURCE', os.environ['REVISION'], 'c' * 64)
    else:
        label = args[args.index('--label') + 1] if '--label' in args else ''
        Path('label').write_text(label)
        if os.getenv('EXTRA_FILE'):
            (work / 'files/extra').touch()
elif (tool, action) == ('podman', 'create'):
    print(args[0].rsplit(':', 1)[1])
elif (tool, action) == ('podman', 'cp'):
    if args[0].startswith('2:') and os.getenv('DIFFERENT_JAR'):
        Path(args[1]).write_bytes(b'different second jar')
    else:
        shutil.copyfile('tools/jar', args[1])
elif (tool, action) == ('podman', 'image'):
    if args[0] == 'mount':
        print(work / 'files')
    else:
        assert args[0] == 'unmount'
elif (tool, action) == ('podman', 'login'):
    assert sys.stdin.read() == 'fixture-token'
    auth.touch()
elif (tool, action) == ('skopeo', 'copy'):
    if '--preserve-digests' in args:
        assert auth.is_file()
        Path('pushed').touch()
    else:
        assert args == ['containers-storage:localhost/aresos-mod:store', 'oci:' + str(work.resolve()) + '/image:store']
elif (tool, action) == ('skopeo', 'inspect'):
    assert args[0] == '--raw'
    if args[-1].startswith('oci:'):
        print(os.environ['MANIFEST'], end='')
    else:
        assert auth.is_file()
        if not Path('pushed').exists():
            ref, tag = args[-1].rsplit(':', 1)
            store = ref.removeprefix('docker://')
            message = f'Error parsing image name "{{args[-1]}}": reading manifest {{tag}} in {{store}}: manifest unknown'
            sys.exit('time=fixture level=fatal msg=' + json.dumps(message))
        print(os.getenv('READBACK', os.environ['MANIFEST']), end='')
elif tool == 'python3':
    os.execvp(tool, [tool, action, *args])
elif (tool, action) == ('rm', '-f'):
    auth.unlink(missing_ok=True)
else:
    assert (tool, action) in (('podman', 'rm'), ('chown', f'{{os.getuid()}}:{{os.getgid()}}'))
"""
        gh = '''#!/bin/bash
set -eu
test "${GH_TOKEN-}" = fixture-token
test -z "${GITHUB_TOKEN-}${package_token-}"
test "$*" = 'api orgs/Ares-Empire/packages/container/aresos'
echo 'gh api' >> calls
printf '{"visibility":"%s"}\\n' "$VISIBILITY"
'''
        self.fill_env = self.fake_tools(sudo=sudo, gh=gh) | {
            'RUNNER_TEMP': str(self.root / 'runner'), 'REVISION': self.revision,
            'GITHUB_EVENT_NAME': 'workflow_dispatch', 'GITHUB_REPOSITORY': 'Ares-Empire/AresOS',
            'GITHUB_JOB': 'mod-store', 'GITHUB_REF': 'refs/heads/fixture', 'GITHUB_ACTOR': 'fixture',
            'GITHUB_RUN_ID': '42', 'GITHUB_RUN_ATTEMPT': '3', 'VISIBILITY': 'private',
            'MANIFEST': self.fill_manifest, 'GH_TOKEN': 'fixture-token',
            'GITHUB_TOKEN': 'fixture-token', 'package_token': 'fixture-token',
        }

    def fill(self, operation, **changed):
        self.fill_calls.write_text('')
        (self.root / 'pushed').unlink(missing_ok=True)
        result = self.shell('os/ci/mod-store.sh', operation, env=self.fill_env | changed)
        self.assertFalse((self.root / 'runner/aresos-mod-store/auth.json').exists())
        return result

    def qualify(self):
        self.fill_fixture()
        result = self.fill('build')
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        return result

    def test_fill_builds_twice_without_exporting_tokens_and_labels_the_store(self):
        result = self.qualify()
        builds = [line.split() for line in self.fill_calls.read_text().splitlines()
                  if line.startswith('podman build --no-cache')]
        self.assertEqual([args[args.index('--tag') + 1] for args in builds],
                         ['localhost/aresos-mod:1', 'localhost/aresos-mod:2'])
        self.assertIn(f'MOD_JAR_REPRODUCIBLE {self.fill_hash}', result.stdout)
        self.assertIn(f'MOD_STORE_BUILT {self.fill_digest}', result.stdout)
        name, _, label = (self.root / 'label').read_text().partition('=')
        self.assertEqual(name, 'io.aresos.mod')
        self.assertEqual(json.loads(label), self.identity | {'sha256': self.fill_hash})

    def test_fill_rejects_different_jar_bytes_and_extra_image_files(self):
        self.fill_fixture()
        for options, message in (({'DIFFERENT_JAR': '1'}, 'two clean builds differ'),
                                 ({'EXTRA_FILE': '1'}, 'must hold only aresos.jar')):
            with self.subTest(options=options):
                result = self.fill('build', **options)
                self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
                self.assertIn(message, result.stderr)
                self.assertNotIn('MOD_STORE_BUILT', result.stdout)
                self.assertNotIn('skopeo copy', self.fill_calls.read_text())

    def test_fill_push_guards_the_job_branch_and_package_privacy(self):
        self.qualify()
        blocked = [('GITHUB_REF', 'refs/heads/' + branch, 'release branch')
                   for branch in rpm_store_tests.WorkflowTest.RELEASE_BRANCHES]
        for name, value, message in (
            ('GITHUB_EVENT_NAME', 'push', 'only the mod-store job'),
            ('GITHUB_REPOSITORY', 'fixture/other', 'only the mod-store job'),
            ('GITHUB_JOB', 'other', 'only the mod-store job'),
            ('GITHUB_REF', 'refs/tags/fixture', 'only the mod-store job'),
            *blocked,
            ('VISIBILITY', 'public', 'is not private'),
        ):
            with self.subTest(name=name, value=value):
                result = self.fill('push', **{name: value})
                self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
                self.assertIn(message, result.stderr)
                calls = self.fill_calls.read_text()
                self.assertNotIn('podman login', calls)
                self.assertNotIn('skopeo copy', calls)

    def test_fill_push_rechecks_qualified_digest_and_hash(self):
        self.qualify()
        for field in ('digest', 'hash'):
            with self.subTest(field=field):
                options = {'MANIFEST': 'changed OCI manifest'}
                if field == 'hash':
                    options = {}
                    for run in (1, 2):
                        (self.root / f'evidence/mod/aresos-{run}.jar').write_bytes(b'changed qualified jar')
                result = self.fill('push', **options)
                self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
                self.assertIn('verified OCI digest or jar hash has changed', result.stderr)
                self.assertNotIn('podman login', self.fill_calls.read_text())

    def test_fill_push_rechecks_qualified_checkout(self):
        self.qualify()
        (self.root / 'mod/example').write_text('change after qualifying\n')
        self.commit('Other checkout', 'mod/example')
        result = self.fill('push')
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn('qualified checkout has changed', result.stderr)
        self.assertEqual(self.fill_calls.read_text(), '')

    def test_fill_push_reads_back_the_digest_and_prints_the_pin_and_unique_tag(self):
        self.qualify()
        result = self.fill('push', READBACK='wrong registry manifest')
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn('the checked image is ' + self.fill_digest, result.stderr)
        self.assertNotIn('MOD_STORE_PUSHED', result.stdout)
        result = self.fill('push')
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        tag = f'mod-{self.fill_hash[:12]}-42-3'
        store = 'ghcr.io/ares-empire/aresos'
        lines = result.stdout.splitlines()
        self.assertEqual(lines[:2], [f'MOD_STORE_PUSHED {store}@{self.fill_digest}', f'MOD_STORE_TAG {tag}'])
        self.assertEqual(len(lines), 3)
        self.assertEqual(json.loads(lines[2]), {
            'sha256': self.fill_hash, 'prebuilt': {
                'image': f'{store}@{self.fill_digest}', 'revision': self.revision, 'run': '42',
                'identity': self.identity['identity'],
            },
        })
        calls = self.fill_calls.read_text().splitlines()
        copy, = [line for line in calls if line.startswith('skopeo copy')]
        self.assertTrue(copy.endswith(f' docker://{store}:{tag}'), copy)
        self.assertEqual(calls[0], 'gh api')

    def test_gradle_retries_twice_with_one_home_and_stops_after_that(self):
        src = self.root / 'source'
        src.mkdir()
        (src / 'gradle.properties').write_text('version=0.1.0\n')
        (src / 'gradlew').write_text('''#!/bin/bash
echo "$GRADLE_USER_HOME $*" >> attempts
if [[ $(wc -l < attempts) -lt ${SUCCESS_ON:-4} ]]; then exit 1; fi
mkdir -p build/libs
printf jar > build/libs/aresos-0.1.0.jar
''')
        (src / 'gradlew').chmod(0o755)
        tools = self.root / 'tools'
        tools.mkdir()
        (tools / 'sleep').write_text('#!/bin/sh\necho "$1" >> pauses\n')
        (tools / 'sleep').chmod(0o755)
        for success_on in ('3', '4'):
            with self.subTest(success_on=success_on):
                for name in ('attempts', 'pauses'):
                    (src / name).unlink(missing_ok=True)
                jar = self.out / 'aresos.jar'
                jar.unlink(missing_ok=True)
                result = subprocess.run(['bash', self.os / 'mod-build.sh', 'mod', src, self.out, self.revision,
                                         'throwaway'], env=os.environ | {
                                             'PATH': f'{tools}:{os.environ["PATH"]}', 'SUCCESS_ON': success_on},
                                        capture_output=True, text=True, timeout=10)
                attempts = (src / 'attempts').read_text().splitlines()
                self.assertEqual(len(attempts), 3)
                self.assertEqual(len(set(attempts)), 1)
                self.assertEqual((src / 'pauses').read_text().split(), ['15', '30'])
                if success_on == '3':
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertEqual(jar.read_bytes(), b'jar')
                else:
                    self.assertEqual(result.returncode, 1)
                    self.assertFalse(jar.exists())


class ModStoreWorkflowTest(unittest.TestCase):
    def test_release_stage_and_selector_use_only_the_prebuilt_jar_path(self):
        lines = (ROOT / 'os/Containerfile').read_text().splitlines()
        start = lines.index('FROM source AS mod-release')
        selector = lines.index('FROM mod-${ARESOS_BUILD_KIND} AS mod')
        first_stage = next(i for i, line in enumerate(lines) if line.startswith('FROM '))
        self.assertEqual([line for line in lines[:first_stage] if line.partition('=')[0] == 'ARG ARESOS_BUILD_KIND'],
                         ['ARG ARESOS_BUILD_KIND=release'])
        self.assertEqual(lines[start - 2], 'FROM scratch AS mod-store-input')
        self.assertEqual(lines[start:selector + 1], [
            'FROM source AS mod-release',
            'ARG ARESOS_SOURCE_REVISION=unrecorded',
            'ARG ARESOS_MOD_IDENTITY',
            'COPY mod-build.sh mod_store.py Containerfile /tmp/aresos-mod/',
            'COPY minecraft/desktop.lock.json /tmp/aresos-mod/minecraft/desktop.lock.json',
            'COPY --from=mod-store-input / /mod-store-input/',
            'RUN bash /tmp/aresos-mod/mod-build.sh mod /mod-store-input /out "$ARESOS_SOURCE_REVISION" release',
            '',
            'FROM mod-${ARESOS_BUILD_KIND} AS mod',
        ])

    def test_only_the_lone_mode_on_a_non_release_branch_can_start_the_fill(self):
        selectors = rpm_store_tests.WorkflowTest()
        branches = ('main', 'pkg/368d-mod-store')
        dispatch = WORKFLOW['on']['workflow_dispatch']['inputs']
        choice = {'inputs.check_build': 'mod-store'}
        self.assertIn('mod-store', dispatch['check_build']['options'])
        for branch in branches:
            world = {'github.ref_name': branch} | choice
            self.assertEqual(selectors.started(**world), {'mod-store'})
            for name in set(dispatch) - {'check_build'}:
                field = dispatch[name]
                for value in {'boolean': [True], 'string': ['42'], 'choice': field.get('options', [])[1:]}[field['type']]:
                    mode = value if name == 'rehearsal' else ''
                    args = {} if mode else {f'inputs.{name}': value}
                    with self.subTest(branch=branch, input=name, value=value):
                        self.assertEqual(selectors.started(mode, **world, **args), set())
            for context in ({'github.ref': 'refs/tags/' + branch}, {'github.ref': 'refs/pull/1/merge'},
                            {'github.repository': 'example/AresOS'}, {'github.event_name': 'push'}):
                self.assertEqual(selectors.started(**world, **context), set())
        for branch in selectors.RELEASE_BRANCHES:
            self.assertEqual(selectors.started(**choice, **{'github.ref_name': branch}), set())
        for option in set(dispatch['check_build']['options']) - {'mod-store'}:
            self.assertNotIn('mod-store', selectors.started(**{'github.ref_name': 'main', 'inputs.check_build': option}))
        world = inputs() | {'github.ref_name': 'main'} | choice
        self.assertEqual(run_name(world), 'Mod store fill (pushes one qualified jar, no AresOS image)')

    def test_only_push_receives_the_token(self):
        job = WORKFLOW['jobs']['mod-store']
        self.assertEqual(job['permissions'], {'contents': 'read', 'packages': 'write'})
        self.assertNotIn('env', job)
        steps = job['steps']
        checkout, = [step for step in steps if 'uses' in step]
        self.assertTrue(checkout['uses'].startswith('actions/checkout@'))
        self.assertEqual(checkout['with'], {'persist-credentials': 'false'})
        scripts = {step['run'].split()[-1]: step for step in steps if 'mod-store.sh' in step.get('run', '')}
        self.assertEqual(list(scripts), ['build', 'push', 'sign-out'])
        self.assertEqual([step for step in steps if 'env' in step], [scripts['push']])
        self.assertEqual(scripts['push']['env'], {'GH_TOKEN': '${{ secrets.GITHUB_TOKEN }}'})
        self.assertEqual(json.dumps(job).count('${{'), 1)
        self.assertEqual([step.get('if') for step in steps], [None] * (len(steps) - 1) + ['always()'])
        self.assertEqual(steps[-1], scripts['sign-out'])
        self.assertFalse(any('continue-on-error' in step for step in steps))
        self.assertEqual([name for name, spec in WORKFLOW['jobs'].items() if 'mod-store.sh push' in json.dumps(spec)],
                         ['mod-store'])
