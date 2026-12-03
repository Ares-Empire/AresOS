"""The release mod stage and the isolated mod-store job (package 368d)."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

import test_package_store as rpm_store_tests
from test_release28 import run_name, inputs

ROOT = Path(__file__).resolve().parents[2]
WORKFLOW = rpm_store_tests.WORKFLOW
PRODUCER = 'a' * 40
JAR = b'the qualified jar fixture'
HASH = hashlib.sha256(JAR).hexdigest()


class ModStoreTest(unittest.TestCase):
    def setUp(self):
        work = ROOT / '.work'
        work.mkdir(exist_ok=True)
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory(dir=work)))
        self.os = self.root / 'os'
        (self.os / 'ci').mkdir(parents=True)
        (self.os / 'minecraft').mkdir()
        for name in ('Containerfile', 'mod-build.sh', 'mod_store.py', 'ci/build-mod.sh',
                     'minecraft/desktop.lock.json', 'ci/pull-mod-store.sh', 'ci/store-registry.sh'):
            shutil.copyfile(ROOT / 'os' / name, self.os / name)
        (self.root / 'mod').mkdir()
        (self.root / 'mod/example').write_text('mod source fixture\n')
        self.git('init', '-q')
        self.git('add', '.')
        self.git('-c', 'user.name=Test', '-c', 'user.email=fixture', '-c', 'commit.gpgsign=false',
                 'commit', '-qm', 'Build inputs')
        self.revision = self.git('rev-parse', 'HEAD').strip()
        self.identity = json.loads(self.command('identity', self.revision).stdout)
        self.folder = self.root / 'pulled'
        self.folder.mkdir()
        (self.folder / 'aresos.jar').write_bytes(JAR)
        self.out = self.root / 'out'
        self.lock_path = self.os / 'minecraft/desktop.lock.json'
        self.lock = json.loads(self.lock_path.read_text())
        self.row = next(row for row in self.lock['mods'] if row['file'] == 'aresos.jar')
        self.row['sha256'] = HASH
        self.row['prebuilt'] = {'image': 'ghcr.io/ares-empire/aresos@sha256:' + 'd' * 64, 'revision': PRODUCER,
                                'run': '42', 'identity': dict(self.identity['identity'])}
        self.write_lock()

    def git(self, *args):
        return subprocess.check_output(['git', *args], cwd=self.root, text=True)

    def write_lock(self):
        self.lock_path.write_text(json.dumps(self.lock))

    def command(self, *args):
        return subprocess.run([sys.executable, '-I', '-B', self.os / 'mod_store.py', *args],
                              cwd=self.root, text=True, capture_output=True, timeout=10)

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

    def test_identity_read_from_checkout_uses_only_mod_tree_and_recipe(self):
        (self.os / 'build.sh').write_text('unrelated image build change\n')
        self.git('add', 'os/build.sh', 'os/minecraft/desktop.lock.json')
        self.git('-c', 'user.name=Test', '-c', 'user.email=fixture', '-c', 'commit.gpgsign=false',
                 'commit', '-qm', 'Unrelated build and pin change')
        head = self.git('rev-parse', 'HEAD').strip()
        self.assertNotEqual(head, self.revision)
        result = self.command('identity', head)
        self.assertEqual(json.loads(result.stdout)['identity'], self.identity['identity'])
        self.assertEqual(self.command('reference', head).stdout.strip(), self.row['prebuilt']['image'])

    def test_pull_checks_both_digests_and_inventory_before_staging_jar(self):
        manifest = b'{"schemaVersion":2}'
        digest = hashlib.sha256(manifest).hexdigest()
        self.row['prebuilt']['image'] = image = f'ghcr.io/ares-empire/aresos@sha256:{digest}'
        self.write_lock()
        runner = self.root / 'runner'
        runner.mkdir()
        bin_dir = self.root / 'bin'
        bin_dir.mkdir()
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
            inspect) printf '%s\\n' "$DIGEST" ;;
            mount) test ! -e {auth}; printf '%s\\n' {self.folder} ;;
            unmount) ;;
            *) exit 99 ;;
        esac ;;
    install/-m) shift 2; shift 5; cp -- "$1" "$2" ;;
    *) exec "$@" ;;
esac
"""
        (bin_dir / 'sudo').write_text(fake)
        (bin_dir / 'sudo').chmod(0o755)
        env = os.environ | {'PATH': f'{bin_dir}:{os.environ["PATH"]}', 'RUNNER_TEMP': str(runner),
                            'GITHUB_ACTOR': 'fixture', 'GH_TOKEN': 'fixture-token', 'GITHUB_TOKEN': 'fixture-token',
                            'package_token': 'fixture-token', 'MANIFEST': manifest.decode(), 'DIGEST': 'sha256:' + digest}
        staged = self.root / '.work/mod-pull/files/aresos.jar'

        def pull(**changed):
            calls.write_text('')
            result = subprocess.run(['bash', 'os/ci/pull-mod-store.sh'], cwd=self.root, timeout=10,
                                    env=env | changed, capture_output=True, text=True)
            self.assertFalse(auth.exists(), result.stderr)
            return result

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
