import json
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import yaml

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'os/ci'))
import build_tools
import current_release
import image_diff
import rehearsal_auth
import registry_auth


class BuildToolsTest(unittest.TestCase):
    def fixture(self, root):
        tools={}
        for name in build_tools.NAMES:
            file=root/name
            file.write_text('#!'+sys.executable+'\nprint("ABSOLUTE_TOOL_EXECUTED")\n')
            file.chmod(0o755)
            tools[name]=str(file.resolve())
        tools['python3']=str(pathlib.Path(sys.executable).resolve())
        tools['bash']=str(pathlib.Path(shutil.which('bash')).resolve())
        return tools

    def test_wrapper_validates_resolved_tools_and_diff_executes_without_path(self):
        with tempfile.TemporaryDirectory(dir=ROOT/'os/tests') as directory:
            root=pathlib.Path(directory).resolve()
            tools=self.fixture(root)
            with patch.object(build_tools.shutil,'which',side_effect=lambda name:tools[name]):
                resolved=build_tools.resolve()
            manifest=root/'tools.json';manifest.write_text(json.dumps(resolved))
            environment=dict(os.environ,PATH='/no-host-tool-search',RUNNER_TEMP=str(root/'credentials-must-not-exist'))
            result=subprocess.run([resolved['bash'],str(ROOT/'os/ci/build-keyboard-release.sh'),resolved['python3'],str(manifest),'--check-tools'],
                                  cwd=ROOT,env=environment,capture_output=True,text=True)
            self.assertEqual(result.returncode,0,result.stderr)
            self.assertIn('BUILD_TOOLS_VALIDATED_WITHOUT_CREDENTIALS',result.stdout)
            self.assertFalse((root/'credentials-must-not-exist').exists())
            with patch.dict(os.environ,environment,clear=True),patch.object(image_diff,'TOOLS',resolved):
                self.assertEqual(image_diff.command('podman','--version'),'ABSOLUTE_TOOL_EXECUTED')
                self.assertEqual(image_diff.command('skopeo','--version'),'ABSOLUTE_TOOL_EXECUTED')

    def test_bad_paths_missing_keys_and_nonexecutables_stop_before_auth(self):
        with tempfile.TemporaryDirectory(dir=ROOT/'os/tests') as directory:
            root=pathlib.Path(directory).resolve();tools=self.fixture(root)
            for name in build_tools.NAMES:
                for value in ('',name,str(root/'absent'),str(root)):
                    with self.subTest(name=name,value=value),patch.object(rehearsal_auth,'auth_file') as auth:
                        with self.assertRaisesRegex(RuntimeError,'STOP:'):
                            build_tools.build(dict(tools,**{name:value}))
                        auth.assert_not_called()
            with patch.object(build_tools.os,'access',return_value=False),patch.object(rehearsal_auth,'auth_file') as auth:
                with self.assertRaisesRegex(RuntimeError,'non-executable'):
                    build_tools.build(tools)
                auth.assert_not_called()
            with self.assertRaisesRegex(RuntimeError,'exactly'):
                build_tools.validate({})
            with patch.object(build_tools.shutil,'which',return_value=None),self.assertRaisesRegex(RuntimeError,'before credentials'):
                build_tools.resolve()
            for python in ('python3',str(root/'missing-python')):
                result=subprocess.run([tools['bash'],str(ROOT/'os/ci/build-keyboard-release.sh'),python,str(root/'absent.json')],
                                      cwd=ROOT,env=dict(os.environ,PATH='/no-host-tool-search'),capture_output=True,text=True)
                self.assertNotEqual(result.returncode,0)
                self.assertIn('before credentials',result.stderr)

    def test_paths_are_explicit_at_sudo_and_resolution_precedes_secret_creation(self):
        with tempfile.TemporaryDirectory(dir=ROOT/'os/tests') as directory:
            root=pathlib.Path(directory).resolve();tools=self.fixture(root)
            manifest=root/'tools.json';manifest.write_text(json.dumps(tools))
            with patch.object(sys,'argv',['build_tools','launch',str(manifest)]),patch.object(build_tools.subprocess,'run') as run:
                build_tools.main()
            argv=run.call_args.args[0]
            self.assertEqual(argv[:3],[tools['sudo'],'-E',tools['bash']])
            self.assertEqual(argv[-2:],[tools['python3'],str(manifest)])
        workflow=yaml.load((ROOT/'.github/workflows/os-image.yml').read_text(),Loader=yaml.BaseLoader)
        steps=workflow['jobs']['release-publish']['steps']
        resolve,= [i for i,s in enumerate(steps) if s.get('run')=='python3 os/ci/build_tools.py resolve evidence/build-tools.json']
        auth,=[i for i,s in enumerate(steps) if s.get('run')=='sudo -E python3 os/ci/registry_auth.py create']
        self.assertLess(resolve,auth)

    def test_r29_build_modes_require_the_exact_dispatch_branch_before_registry_access(self):
        branch = 'pkg/331-release-29'
        env = dict(GITHUB_ACTIONS='true', REHEARSAL_PACKAGE='331', GITHUB_REPOSITORY='Ares-Empire/AresOS', GITHUB_REF_NAME=branch,
                   GITHUB_REF='refs/heads/' + branch, GITHUB_EVENT_NAME='workflow_dispatch')
        with tempfile.TemporaryDirectory(dir=ROOT/'os/tests') as directory:
            tools = self.fixture(pathlib.Path(directory))
            for mode in ('dry-run-29', 'publish-29'):
                self.assertEqual(build_tools.RELEASE_MODES[mode], '29')
                with patch.dict(os.environ, env | {'REHEARSAL_MODE': mode}, clear=True), \
                        patch.object(registry_auth, 'auth_file', side_effect=RuntimeError('fixture registry boundary')) as auth:
                    with self.assertRaisesRegex(RuntimeError, 'fixture registry boundary'):
                        build_tools.build_release(tools, '29')
                    auth.assert_called_once_with()
                for wrong in ({'GITHUB_REF': 'refs/tags/' + branch}, {'GITHUB_REF': 'refs/heads/main'},
                              {'GITHUB_EVENT_NAME': 'push'}, {'REHEARSAL_MODE': 'release-29'},
                              {'REHEARSAL_PACKAGE': '42'}, {'GHCR_READ_TOKEN': 'fixture'}):
                    with self.subTest(mode=mode, wrong=wrong), patch.object(registry_auth, 'auth_file') as auth, \
                            patch.dict(os.environ, env | {'REHEARSAL_MODE': mode} | wrong, clear=True):
                        with self.assertRaises(AssertionError):
                            build_tools.build_release(tools, '29')
                        auth.assert_not_called()

    def test_r29_build_registry_auth_uses_the_immutable_r28_record_even_if_active_pin_changes(self):
        branch = registry_auth.BASELINE_BRANCH
        expected = json.loads(registry_auth.historical_records()['28'])
        env = dict(GITHUB_ACTIONS='true', REHEARSAL_PACKAGE='331', GITHUB_REPOSITORY='Ares-Empire/AresOS',
                   GITHUB_REF_NAME=branch, GITHUB_REF='refs/heads/' + branch, GITHUB_EVENT_NAME='workflow_dispatch')
        for mode in build_tools.RELEASE_BUILDS['29']['modes']:
            with self.subTest(mode=mode), patch.dict(os.environ, env | {'REHEARSAL_MODE': mode}, clear=True), \
                    patch.object(registry_auth, 'RELEASE', {'reference': 'fixture wrong active pointer'}), \
                    patch.object(registry_auth, 'org_release', return_value=False), \
                    patch.object(registry_auth, 'write_auth') as write, \
                    patch.object(registry_auth, 'require_private_package') as private, \
                    patch.object(registry_auth, 'inspect_digest') as read, \
                    patch.object(registry_auth, 'job_auth_file', return_value='fixture job auth file'):
                registry_auth.create()
                registry_auth.preflight()
                write.assert_called_once_with('ghcr.io/ares-empire/aresos')
                private.assert_called_once_with()
                read.assert_called_once_with(expected['reference'])
                self.assertEqual(registry_auth.auth_file(), 'fixture job auth file')
        for context in ({'REHEARSAL_MODE': 'release-29-baseline'}, {'REHEARSAL_MODE': 'release-29'},
                        {'REHEARSAL_MODE': 'dry-run-29', 'GITHUB_REF': 'refs/tags/' + branch}):
            with self.subTest(context=context), patch.dict(os.environ, env | context, clear=True), \
                    patch.object(registry_auth, 'write_auth') as write, self.assertRaisesRegex(AssertionError, 'R29 dispatch'):
                registry_auth.create()
            write.assert_not_called()

    def test_current_publish_script_checks_the_exact_job_and_its_gates_before_credentials(self):
        definition = current_release.load()
        branch = definition['branch']
        with tempfile.TemporaryDirectory() as directory:
            root = pathlib.Path(directory)
            calls = root / 'calls'
            env = dict(GITHUB_ACTIONS='true', REHEARSAL_PACKAGE=str(definition['package']), REHEARSAL_MODE='publish', GITHUB_JOB='release-publish',
                       GITHUB_REPOSITORY='Ares-Empire/AresOS', GITHUB_REF_NAME=branch, GITHUB_REF='refs/heads/' + branch,
                       GITHUB_EVENT_NAME='workflow_dispatch', GITHUB_SHA='a' * 40, GITHUB_ACTOR='fixture',
                       GH_TOKEN='fixture-token', RUNNER_TEMP=str(root),
                       ACTIONS_ID_TOKEN_REQUEST_URL='fixture-url', ACTIONS_ID_TOKEN_REQUEST_TOKEN='fixture-oidc',
                       PATH=f"{root}:{os.defpath}", FIXTURE_CALLS=str(calls))
            (root / 'evidence').mkdir()
            stand_ins = {
                'python3': 'case "$*" in\n'
                           f'  "-B os/ci/current_release.py publish-number") exec "{sys.executable}" -B "{ROOT}/os/ci/current_release.py" publish-number ;;\n'
                           '  "os/ci/rehearsal_guard.py publish-ci 0") echo FIXTURE_GUARD; exit "${FIXTURE_GUARD_EXIT:-0}" ;;\n'
                           '  "-B os/ci/release_gates.py prospective evidence")\n'
                           '    [[ -z "${GH_TOKEN+set}${ACTIONS_ID_TOKEN_REQUEST_URL+set}${ACTIONS_ID_TOKEN_REQUEST_TOKEN+set}" ]] || exit 5\n'
                           f'    [[ ! -e "$RUNNER_TEMP/aresos-{definition["number"]}-publish" ]] || exit 5\n'
                           '    exit "${FIXTURE_GATE_EXIT:-0}" ;;\n'
                           'esac\nexit 2\n',
                'jq': 'if [[ "$2" == .visibility ]]; then echo private; else echo "${FIXTURE_DIFF:-passed}"; fi\n',
                'mkdir': f'[[ -v FIXTURE_HEAD ]] || exit 3\nexec "{shutil.which("mkdir")}" "$@"\n',
                'sudo': 'case "$1 $2" in\n'
                        '  "podman login") : > "$DOCKER_CONFIG/config.json" ;;\n'
                        '  chown*) exit 0 ;;\n'
                        '  "skopeo copy") exit 4 ;;\n'
                        '  *) exit 99 ;;\n'
                        'esac\n',
                'gh': 'case "$2" in\n'
                      '  orgs/Ares-Empire/packages/container/aresos) echo \'{"visibility":"private"}\' ;;\n'
                      '  "repos/$GITHUB_REPOSITORY/git/ref/${GITHUB_REF#refs/}")\n'
                      '    if [[ -z "$FIXTURE_HEAD" ]]; then exit 6; fi; echo "$FIXTURE_HEAD" ;;\n'
                      '  *) exit 99 ;;\n'
                      'esac\n',
                'skopeo': 'echo "manifest unknown" >&2\nexit 1\n',
            }
            for name in ('python3', 'jq', 'mkdir', 'sudo', 'skopeo', 'gh', 'cosign', 'podman'):
                stub = root / name
                stub.write_text('#!/bin/bash\necho "' + name + ' $*" >> "$FIXTURE_CALLS"\n' + stand_ins.get(name, 'exit 3\n'))
                stub.chmod(0o755)

            def publish(**changes):
                calls.write_text('')
                result = subprocess.run(['/bin/bash', str(ROOT / 'os/ci/publish.sh')], cwd=root,
                                        capture_output=True, text=True, env=env | changes, timeout=5)
                return result, calls.read_text().splitlines()

            for wrong in ({'GITHUB_REF': 'refs/tags/' + branch}, {'GITHUB_REF': 'refs/heads/' + branch.upper()},
                          {'REHEARSAL_PACKAGE': '42'}, {'REHEARSAL_MODE': 'dry-run'},
                          {'GITHUB_JOB': 'release-authorize'}, {'GITHUB_ACTIONS': 'false'}):
                with self.subTest(wrong=wrong):
                    result, ran = publish(**wrong)
                    self.assertEqual((result.returncode, result.stdout, ran), (1, '', ['python3 -B os/ci/current_release.py publish-number']), result)
            context = 'python3 -B os/ci/current_release.py publish-number'
            guard = 'python3 os/ci/rehearsal_guard.py publish-ci 0'
            gate = 'python3 -B os/ci/release_gates.py prospective evidence'
            diff = 'jq -r .status evidence/image-diff/result.json'
            for changes, expected in (({'FIXTURE_GUARD_EXIT': '1'}, [guard]),
                                      ({'FIXTURE_DIFF': 'stopped'}, [guard, diff]),
                                      ({'FIXTURE_GATE_EXIT': '1'}, [guard, diff, gate])):
                with self.subTest(refused=changes):
                    result, ran = publish(**changes)
                    self.assertNotEqual(result.returncode, 0)
                    self.assertEqual(ran, [context, *expected])
            # With every gate passing, the first command after them prepares the registry credentials.
            result, ran = publish()
            self.assertEqual(result.returncode, 3)
            config = root / f"aresos-{definition['number']}-publish"
            self.assertEqual(ran, [context, guard, diff, gate, f'mkdir -m 0700 {config}'])
            ref, sha = env['GITHUB_REF'], env['GITHUB_SHA']
            head_call = f"gh api repos/{env['GITHUB_REPOSITORY']}/git/ref/{ref.removeprefix('refs/')} --jq "
            for head, code in ((f'{ref} {sha}', 4), (f'{ref} {"b" * 40}', 1),
                               (f'refs/tags/{branch} {sha}', 1), ('', 6)):
                with self.subTest(head=head):
                    result, ran = publish(FIXTURE_HEAD=head)
                    self.assertEqual(result.returncode, code, result.stderr)
                    self.assertFalse(config.exists())
                    last = -2 if code == 4 else -1
                    self.assertTrue(ran[last].startswith(head_call), ran)
                    if code == 4:
                        self.assertTrue(ran[-1].startswith('sudo skopeo copy '), ran)
                    if code == 1:
                        self.assertIn('live release branch head differs from the dispatch SHA', result.stderr)

    def test_current_build_reads_only_the_pinned_predecessor_after_exact_dispatch_validation(self):
        release = current_release.load()
        env = dict(GITHUB_ACTIONS='true', GITHUB_EVENT_NAME='workflow_dispatch', GITHUB_REPOSITORY='Ares-Empire/AresOS',
                   GITHUB_REF='refs/heads/' + release['branch'], GITHUB_REF_NAME=release['branch'],
                   REHEARSAL_PACKAGE=str(release['package']))
        previous = current_release.previous()
        for mode in current_release.BUILD_MODES:
            with self.subTest(mode=mode), patch.dict(os.environ, env | {'REHEARSAL_MODE': mode}, clear=True), \
                    patch.object(registry_auth, 'RELEASE', {'reference': 'unrelated active pin'}), \
                    patch.object(registry_auth, 'write_auth') as write, \
                    patch.object(registry_auth, 'require_private_package') as private, \
                    patch.object(registry_auth, 'inspect_digest') as inspect:
                registry_auth.create()
                registry_auth.preflight()
                write.assert_called_once_with(previous['reference'].split('@')[0])
                private.assert_called_once()
                inspect.assert_called_once_with(previous['reference'])
                for wrong in ({'GITHUB_REF': 'refs/tags/' + release['branch']}, {'GHCR_READ_TOKEN': 'fixture'},
                              {'GITHUB_REPOSITORY': 'fixture/AresOS'}, {'REHEARSAL_MODE': 'release-trial'}):
                    write.reset_mock()
                    with patch.dict(os.environ, wrong), self.assertRaises(AssertionError):
                        registry_auth.create()
                    write.assert_not_called()


if __name__=='__main__':
    unittest.main()
