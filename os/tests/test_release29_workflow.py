"""Package 331 dispatch boundaries and ledger accounting with fake Actions history."""

import contextlib
import hashlib
import importlib.util
import io
import itertools
import json
import os
import pathlib
import re
import runpy
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import yaml

from test_owner_staged_release import condition
from test_release27 import workflow_expression, workflow_text
from test_release28 import WORKFLOW, inputs, run_name
import build_tools
import rehearsal_guard as guard
import registry_auth
import release29_gates as gates
from release_diff import IMAGE_SOURCES_29


BRANCH = 'pkg/331-release-29'
REF = 'refs/heads/' + BRANCH
PATH = '.github/workflows/os-image.yml'
SHA = 'a' * 40
LEDGER = guard.PACKAGES['331']
CHECKS_AUTH = 'checks-29-authorize'
PUBLISH_AUTH = 'release-29-authorize'
SELECTORS = {
    'publish-29': (PUBLISH_AUTH, '', {'inputs.release_29': True}),
    'dry-run-29': ('release-29-dry-run', '', {'inputs.dry_run_29': True}),
    'release-29-baseline': ('release-29-rehearsal', 'release-29-baseline', {}),
    'release-29': ('release-29-rehearsal', 'release-29', {}),
}


def selected(mode='', **changes):
    world = {'github.ref_name': BRANCH, f'needs.{CHECKS_AUTH}.result': 'skipped',
             f'needs.{PUBLISH_AUTH}.result': 'skipped'} | changes
    return {name for name, job in WORKFLOW['jobs'].items() if condition(job['if'], mode=mode, **world)}


class WorkflowTest(unittest.TestCase):
    def test_r29_modes_and_titles_only_select_their_exact_branch_jobs(self):
        dispatch = WORKFLOW['on']['workflow_dispatch']['inputs']
        for flag in ('release_29', 'dry_run_29'):
            self.assertEqual((dispatch[flag]['type'], dispatch[flag]['default']), ('boolean', 'false'))
        self.assertTrue(set(guard.R29_WALKS) <= set(dispatch['rehearsal']['options']))
        for kind, (job, mode, flags) in SELECTORS.items():
            with self.subTest(kind=kind):
                self.assertEqual(selected(mode, **flags), {job})
                for branch in ('main', 'pkg/42-release-28', 'pkg/331-release-29-other'):
                    self.assertEqual(selected(mode, **(flags | {'github.ref_name': branch})), set())
                for context in ({'github.ref': 'refs/tags/' + BRANCH}, {'github.event_name': 'push'},
                                {'github.repository': 'example/AresOS'}):
                    self.assertEqual(selected(mode, **(flags | context)), set())
                world = inputs() | {'github.ref_name': BRANCH, 'inputs.rehearsal': mode} | flags
                self.assertEqual(run_name(world), LEDGER['titles'][kind])
        package = WORKFLOW['env']['REHEARSAL_PACKAGE'].removeprefix('${{').removesuffix('}}')
        world = inputs() | {'github.ref_name': BRANCH, 'github.ref': REF}
        self.assertEqual(workflow_expression(package, world), '331')
        self.assertNotEqual(workflow_expression(package, world | {'github.ref': 'refs/tags/' + BRANCH}), '331')

    def test_r29_collisions_select_no_jobs_and_publish_attempts_keep_their_title(self):
        collisions = {'inputs.release_29': True, 'inputs.dry_run_29': True, 'inputs.release_13': True,
                      'inputs.release_27': True, 'inputs.release_28': True, 'inputs.dry_run_28': True,
                      'inputs.checks_only': True, 'inputs.check_build': 'resolve', 'inputs.switch_from_run': '42',
                      'inputs.probe_run': '42', 'inputs.full_model': True}
        for kind, (_, mode, flags) in SELECTORS.items():
            for key, value in collisions.items():
                if key not in flags:
                    with self.subTest(kind=kind, collision=key):
                        self.assertEqual(selected(mode, **(flags | {key: value})), set())
            if not mode:
                for other in ('probe', 'release-28', *guard.R29_WALKS):
                    self.assertEqual(selected(other, **flags), set())
        checks = {'inputs.checks_only': True, 'inputs.full_model': True}
        resolve = {'inputs.check_build': 'resolve'}
        self.assertEqual(selected(**resolve), {'check-build'})
        self.assertEqual(selected(**(checks | resolve)), set())
        self.assertEqual(selected(**{'inputs.check_build': 'build'}), set())
        self.assertEqual(selected('probe'), set())
        self.assertEqual(selected(**{'inputs.switch_from_run': '1'}), set())
        self.assertEqual(run_name(inputs() | collisions | {'inputs.rehearsal': 'release-29'}), LEDGER['titles']['publish-29'])
        world = inputs() | {'github.ref_name': BRANCH}
        self.assertEqual(run_name(world | checks), LEDGER['titles']['checks'])
        self.assertEqual(run_name(world | resolve), LEDGER['titles']['resolve'])
        for flags in ({}, checks | resolve, {'inputs.rehearsal': 'probe'},
                      {'inputs.dry_run_29': True, 'inputs.full_model': True}, {'inputs.check_build': 'build'}):
            with self.subTest(rejected=flags):
                self.assertEqual(selected(**flags), set())
                self.assertEqual(run_name(world | flags), 'OS image')
                self.assertEqual(run_name(world | flags | {'inputs.release_29': True}), LEDGER['titles']['publish-29'])
        for mode in ('release_29', 'dry_run_29'):
            for legacy in ('release_28', 'dry_run_28'):
                world = {'github.ref_name': 'pkg/42-release-28', 'inputs.' + mode: True, 'inputs.' + legacy: True}
                self.assertEqual(selected(**world), set())

    def test_r29_publish_job_needs_its_authorization_and_alone_holds_write_permissions(self):
        job = WORKFLOW['jobs']['release-29']
        self.assertEqual(job['needs'], PUBLISH_AUTH)
        self.assertEqual(job['permissions'], {'contents': 'read', 'packages': 'write', 'id-token': 'write', 'actions': 'read'})
        self.assertEqual(set(re.findall(r'secrets\.(\w+)', json.dumps(job))), {'GITHUB_TOKEN'})
        writers = {name for name, other in WORKFLOW['jobs'].items()
                   if 'write' in (other.get('permissions') or {}).values()}
        # The historical release jobs keep their own write permissions; no other R29 job has any. The two store jobs
        # job is the one other writer. It never runs on this branch (test_package_store).
        self.assertEqual(writers, {'image', 'release-27', 'release-28', 'release-29', 'package-store', 'mod-store'})
        for status in ('success', 'failure', 'cancelled', 'skipped'):
            with self.subTest(status=status):
                flags = {'inputs.release_29': True, f'needs.{PUBLISH_AUTH}.result': status}
                expected = {PUBLISH_AUTH, 'release-29'} if status == 'success' else {PUBLISH_AUTH}
                self.assertEqual(selected(**flags), expected)

    def test_r29_guards_use_read_only_permissions_and_scoped_tokens(self):
        for kind, (job_name, _, _) in SELECTORS.items():
            with self.subTest(kind=kind):
                job = WORKFLOW['jobs'][job_name]
                permissions = {'contents': 'read', 'actions': 'read', 'packages': 'read'}
                self.assertEqual(job['permissions'], permissions)
                checkout, authorize, *remaining = job['steps']
                self.assertTrue(checkout['uses'].startswith('actions/checkout@'))
                walk = kind in guard.R29_WALKS
                # The dry run's image diff reads main's merge base and R28's source commit: full history.
                history = {'fetch-depth': '0'} if kind != 'publish-29' else {}
                self.assertEqual(checkout['with'], {'persist-credentials': 'false'} | history)
                self.assertEqual(authorize['env'], {'GH_TOKEN': '${{ secrets.GITHUB_TOKEN }}',
                                 'REHEARSAL_MODE': '${{ inputs.rehearsal }}' if walk else kind})
                self.assertEqual(authorize['run'], f"python3 os/ci/rehearsal_guard.py ci {LEDGER['reservations'][kind]}")
                if kind == 'publish-29':
                    self.assertEqual(remaining, [])
                elif kind == 'dry-run-29':
                    self.assertFalse([step for step in remaining if 'rehearsal_guard.py ci' in step.get('run', '')])
        job = WORKFLOW['jobs']['check-build']
        guard_step = job['steps'][1]
        self.assertTrue(condition(guard_step['if'], **{'github.ref_name': BRANCH}))
        self.assertEqual(guard_step['env']['REHEARSAL_MODE'], 'resolve')
        self.assertEqual(job['permissions'], {'contents': 'read', 'actions': 'read', 'packages': 'read'})

    def test_both_checks_jobs_need_the_combined_authorization_only_on_package_331(self):
        jobs = WORKFLOW['jobs']
        workers = {'regressions', 'model'}
        self.assertEqual(jobs[CHECKS_AUTH]['permissions'], {'contents': 'read', 'actions': 'read', 'packages': 'read'})
        checkout, reserve, receipt = jobs[CHECKS_AUTH]['steps']
        self.assertEqual(checkout['with'], {'persist-credentials': 'false'})
        self.assertEqual(reserve['env'], {'GH_TOKEN': '${{ secrets.GITHUB_TOKEN }}', 'REHEARSAL_MODE': 'checks'})
        minutes = sum(int(jobs[name]['timeout-minutes']) for name in workers | {CHECKS_AUTH})
        self.assertEqual(minutes, 130)
        self.assertEqual(reserve['run'], f'python3 os/ci/rehearsal_guard.py ci {minutes}')
        self.assertEqual(receipt['with']['path'], 'evidence/331-dispatch-authorization.json')
        for name in workers:
            self.assertEqual(jobs[name]['needs'], CHECKS_AUTH)
            for step in jobs[name]['steps']:
                if 'rehearsal_guard.py ci' in step.get('run', ''):
                    self.assertFalse(condition(step['if'], **{'github.ref_name': BRANCH}))
        for status in ('success', 'failure', 'cancelled', 'skipped'):
            with self.subTest(status=status):
                flags = {'inputs.checks_only': True, 'inputs.full_model': True, f'needs.{CHECKS_AUTH}.result': status}
                expected = workers | {CHECKS_AUTH} if status == 'success' else {CHECKS_AUTH}
                self.assertEqual(selected(**flags), expected)
        self.assertEqual(selected(**{'github.ref_name': 'pkg/42-release-28', 'inputs.checks_only': True}), workers)
        r28_guard = jobs['regressions']['steps'][1]
        self.assertTrue(condition(r28_guard['if'], **{'github.ref_name': 'pkg/42-release-28'}))
        reservation = r28_guard['run'].split('${{', 1)[1].removesuffix('}}')
        self.assertEqual(workflow_expression(reservation, inputs()), 90)

    def test_r29_vm_steps_and_artifacts_keep_baseline_and_qualification_distinct(self):
        job = WORKFLOW['jobs']['release-29-rehearsal']
        self.assertEqual(job['timeout-minutes'], '345')
        steps = job['steps']
        authorize, = [i for i, step in enumerate(steps) if 'rehearsal_guard.py ci' in step.get('run', '')]
        publish_id, = [i for i, step in enumerate(steps) if step.get('id') == 'r29-publish']
        download, = [i for i, step in enumerate(steps) if step.get('uses', '').startswith('actions/download-artifact@')]
        verify, = [i for i, step in enumerate(steps) if 'verify_release.py' in step.get('run', '')]
        native, = [i for i, step in enumerate(steps) if 'owner_capabilities.py' in step.get('run', '')]
        registry, = [i for i, step in enumerate(steps) if 'registry_auth.py baseline' in step.get('run', '')]
        iso, = [i for i, step in enumerate(steps) if 'installer_inspect.py' in step.get('run', '')]
        vm, = [i for i, step in enumerate(steps) if 'owner_vm.py release-29' in step.get('run', '')]
        order = [authorize, publish_id, download, verify, native, registry, iso, vm]
        self.assertEqual(order, sorted(order))
        run_id = '${{ steps.r29-publish.outputs.run-id }}'
        self.assertIn('jq -er .run os/manifest/releases/29.json', steps[publish_id]['run'])
        self.assertEqual(steps[download]['with'], {'name': 'os-image-evidence', 'path': '.work/r29-publish',
                         'run-id': run_id, 'github-token': '${{ secrets.GITHUB_TOKEN }}'})
        self.assertEqual(steps[verify]['env'], {'GH_TOKEN': '${{ secrets.GITHUB_TOKEN }}',
                         'REHEARSAL_MODE': 'release-29', 'RELEASE_RUN': run_id})
        self.assertEqual(steps[verify]['run'], 'python3 os/ci/verify_release.py "$RELEASE_RUN"')
        self.assertNotIn('timeout-minutes', steps[vm])
        self.assertNotIn('GHCR_READ_TOKEN', json.dumps(job))
        self.assertNotIn('publish.sh', json.dumps(job))
        for mode in guard.R29_WALKS:
            with self.subTest(mode=mode):
                name = workflow_expression(job['name'].removeprefix('${{').removesuffix('}}'),
                                           inputs() | {'inputs.rehearsal': mode})
                self.assertEqual(LEDGER['job_bounds'][name], 345)
                eligible = [s for s in steps if not s.get('if') or condition(s['if'], mode=mode,
                            **{'steps.evidence.outputs.safe': 'true'})]
                for step in (publish_id, download, verify):
                    self.assertEqual(steps[step] in eligible, mode == 'release-29')
                receipts = [s['with']['name'] for s in eligible if 'receipt' in s.get('with', {}).get('name', '')]
                self.assertEqual(receipts, ['release-29-baseline-receipt' if mode.endswith('baseline')
                                            else 'release-29-qualifying-receipt'])


ROOT = pathlib.Path(__file__).resolve().parents[2]
RELEASE_JOBS = {'release-29-dry-run': 'dry-run-29', 'release-29': 'publish-29'}
PLACEHOLDER = 'Require completed R29 workflow wiring'
# Brief 331, item 6: the gates both jobs run, in this order. The dry run authorizes inside its own job; the
# publishing job's authorization is its read-only dependency, and only it publishes.
GATES = {
    'checkout': lambda step: step.get('uses', '').startswith('actions/checkout@'),
    'authorize': lambda step: step.get('run') == 'python3 os/ci/rehearsal_guard.py ci 180',
    'space': lambda step: step.get('uses', '').startswith('ublue-os/remove-unwanted-software@'),
    'fetch': lambda step: step.get('run') == 'python3 -B os/ci/toolchain_mirror.py fetch .work/toolchain-fetch',
    'tools': lambda step: 'bash os/ci/install-tools.sh' in step.get('run', ''),
    'cosign': lambda step: step.get('uses', '').startswith('sigstore/cosign-installer@'),
    'base': lambda step: 'cosign verify --key os/keys/bazzite.pub' in step.get('run', ''),
    'resolve': lambda step: step.get('run') == 'python3 os/ci/build_tools.py resolve evidence/build-tools.json',
    'build': lambda step: step.get('run', '').strip() == 'bash os/ci/check-build.sh build',
    'guardian': lambda step: step.get('run') == 'python3 -B os/ci/release29_gates.py guardian evidence',
    'isolation': lambda step: 'localhost/aresos:ci' in step.get('run', '') and 'Unlocked image account' in step.get('run', ''),
    'credentials': lambda step: step.get('run') == 'sudo -E python3 os/ci/registry_auth.py create',
    'diff': lambda step: step.get('run') == 'python3 os/ci/build_tools.py launch "$PWD/evidence/build-tools.json"',
    'cleanup': lambda step: step.get('run') == 'sudo -E python3 os/ci/registry_auth.py cleanup',
    'prospective': lambda step: step.get('run') == 'python3 -B os/ci/release29_gates.py prospective evidence',
    'publish': lambda step: step.get('name') == guard.PUBLISH_STEP or 'publish.sh' in step.get('run', ''),
    'bound': lambda step: step.get('id') == 'evidence',
    'upload': lambda step: step.get('uses', '').startswith('actions/upload-artifact@'),
}


def publish_step(step):
    return GATES['publish'](step)


class ReleaseJobsTest(unittest.TestCase):
    """Both R29 release jobs: the same build and gates; only release-29 can publish, once."""

    def test_no_wiring_placeholder_remains_in_either_job_or_the_publish_script(self):
        for job in RELEASE_JOBS:
            with self.subTest(job=job):
                text = yaml.dump(WORKFLOW['jobs'][job])
                self.assertNotIn(PLACEHOLDER, text)
                self.assertNotIn('wiring is incomplete', text)
                self.assertFalse([step for step in WORKFLOW['jobs'][job]['steps']
                                  if re.fullmatch(r"(?s)\s*(echo '[^']*'\s*)?exit 1\s*", step.get('run', ''))])
        publish = (ROOT / 'os/ci/publish.sh').read_text()
        self.assertNotIn('prospective shipment checks before publishing', publish)

    def test_both_jobs_run_the_gates_in_order_and_a_failed_gate_stops_the_rest(self):
        for job, mode in RELEASE_JOBS.items():
            with self.subTest(job=job):
                steps = WORKFLOW['jobs'][job]['steps']
                found = {gate: [i for i, step in enumerate(steps) if match(step)] for gate, match in GATES.items()}
                absent = 'publish' if mode == 'dry-run-29' else 'authorize'
                self.assertEqual(found.pop(absent), [])
                self.assertTrue(all(len(indexes) == 1 for indexes in found.values()), found)
                order = [indexes[0] for indexes in found.values()]
                self.assertEqual(order, sorted(order))
                self.assertEqual(len(steps), len(order))
                for gate, (index,) in found.items():
                    step = steps[index]
                    if gate == 'fetch':
                        self.assertEqual(step['continue-on-error'], 'true')
                    else:
                        self.assertNotIn('continue-on-error', step)
                    if gate == 'cleanup':
                        self.assertEqual(step['if'], 'always()')
                    elif gate not in ('bound', 'upload'):
                        # Every gate runs only while every earlier one has passed.
                        self.assertNotIn('if', step)
                    if gate in ('resolve', 'guardian', 'credentials', 'diff', 'cleanup', 'prospective', 'publish', 'authorize'):
                        self.assertEqual(step['env']['REHEARSAL_MODE'], mode)
                    if 'GH_TOKEN' in step.get('env', {}):
                        self.assertIn(gate, ('authorize', 'fetch', 'credentials', 'publish'))

    def test_the_dry_run_is_the_release_job_without_its_publish_step(self):
        def normal(job, mode):
            steps = []
            for step in WORKFLOW['jobs'][job]['steps']:
                if publish_step(step) or GATES['authorize'](step):
                    continue
                step = json.loads(json.dumps(step))
                if GATES['upload'](step):
                    step['with'].pop('name')
                    step['with'].pop('retention-days')
                steps.append(yaml.dump(step).replace('REHEARSAL_MODE: ' + mode, 'REHEARSAL_MODE: <mode>'))
            return steps
        self.assertEqual(normal('release-29-dry-run', 'dry-run-29'), normal('release-29', 'publish-29'))
        for key in ('runs-on', 'timeout-minutes'):
            self.assertEqual(WORKFLOW['jobs']['release-29-dry-run'][key], WORKFLOW['jobs']['release-29'][key])
        uploads = {job: [step['with'] for step in WORKFLOW['jobs'][job]['steps'] if GATES['upload'](step)]
                   for job in RELEASE_JOBS}
        self.assertEqual(uploads['release-29-dry-run'][0]['name'], 'release-29-dry-run-evidence')
        # The qualifying rehearsal downloads this exact artifact from the publish run, after the record steps.
        self.assertEqual(uploads['release-29'][0]['name'], 'os-image-evidence')
        self.assertGreaterEqual(int(uploads['release-29'][0]['retention-days']), 30)

    def test_the_dry_run_cannot_publish_or_write(self):
        from test_ci_api_permissions import reachable
        job = WORKFLOW['jobs']['release-29-dry-run']
        self.assertEqual(job['permissions'], {'contents': 'read', 'packages': 'read', 'actions': 'read'})
        runs = '\n'.join(step.get('run', '') for step in job['steps'])
        sources = {p.name: p.read_text() for p in (ROOT / 'os/ci').rglob('*') if p.suffix in ('.py', '.sh')}
        self.assertNotIn('publish.sh', reachable(runs, sources))
        self.assertIn('release29_gates.py', reachable(runs, sources))
        for word in ('publish.sh', 'cosign sign', 'skopeo copy', 'podman push', 'docker push', 'id-token',
                     'release29_gates.py record', 'packages: write'):
            self.assertNotIn(word, yaml.dump(job))
        self.assertEqual(set(re.findall(r'secrets\.(\w+)', yaml.dump(job))), {'GITHUB_TOKEN'})
        self.assertFalse([step for step in job['steps'] if publish_step(step)])

    def test_only_release_29_publishes_and_both_caps_and_the_gates_come_first(self):
        publishers = {name for name, job in WORKFLOW['jobs'].items() if any(publish_step(s) for s in job['steps'])}
        self.assertEqual(publishers, {'image', 'release-27', 'release-28', 'release-29'})
        step, = [step for step in WORKFLOW['jobs']['release-29']['steps'] if publish_step(step)]
        self.assertEqual((step['name'], step['run']), (guard.PUBLISH_STEP, 'bash os/ci/publish.sh'))
        self.assertEqual(step['env'], {'GH_TOKEN': '${{ secrets.GITHUB_TOKEN }}', 'REHEARSAL_MODE': 'publish-29'})
        # Its authorization reads both caps before the job; publish.sh reads them again before the upload.
        authorize = WORKFLOW['jobs'][PUBLISH_AUTH]['steps'][1]
        self.assertEqual(authorize['env']['REHEARSAL_MODE'], 'publish-29')
        publish = (ROOT / 'os/ci/publish.sh').read_text()
        block = publish.split('    pkg/331-release-29)\n', 1)[1].split(';;', 1)[0]
        for line in ('test "${GITHUB_JOB-}" = release-29', 'test "${REHEARSAL_MODE-}" = publish-29',
                     'test "$GITHUB_REF" = refs/heads/pkg/331-release-29', 'release=29'):
            self.assertIn(line, block)
        order = [publish.index(text) for text in (
            'esac', 'python3 os/ci/rehearsal_guard.py publish-ci 0', 'jq -r .status evidence/image-diff/result.json',
            'python3 -B os/ci/release29_gates.py prospective evidence', 'podman login', 'skopeo copy',
            'cosign sign --yes', 'python3 -B os/ci/release29_gates.py record evidence')]
        self.assertEqual(order, sorted(order))
        self.assertEqual(publish.count('release29_gates.py'), 2)

    def test_job_bounds_fit_the_reservations(self):
        jobs, bounds, reservations = WORKFLOW['jobs'], LEDGER['job_bounds'], LEDGER['reservations']
        dry, publish, authorize = (int(jobs[name]['timeout-minutes']) for name in ('release-29-dry-run', 'release-29', PUBLISH_AUTH))
        self.assertEqual(dry, reservations['dry-run-29'])
        self.assertEqual(publish + authorize, reservations['publish-29'])
        self.assertEqual((bounds['release-29-dry-run'], bounds['release-29'], bounds[PUBLISH_AUTH]), (dry, publish, authorize))
        for job in RELEASE_JOBS:
            for step in jobs[job]['steps']:
                self.assertLessEqual(int(step.get('timeout-minutes', 0)), int(jobs[job]['timeout-minutes']))

    def test_the_selectors_never_run_both_release_jobs_and_reject_tags(self):
        for release, dry, status, ref in itertools.product((True, False), (True, False),
                                                             ('success', 'failure', 'cancelled', 'skipped'),
                                                             (REF, 'refs/tags/' + BRANCH)):
            flags = {'inputs.release_29': release, 'inputs.dry_run_29': dry, 'github.ref': ref,
                     f'needs.{PUBLISH_AUTH}.result': status}
            with self.subTest(flags=flags):
                jobs = selected(**flags) & {*RELEASE_JOBS, PUBLISH_AUTH}
                self.assertFalse({'release-29', 'release-29-dry-run'} <= jobs)
                if ref != REF:
                    self.assertEqual(jobs, set())
                self.assertEqual('release-29' in jobs, release and not dry and status == 'success' and ref == REF)
                self.assertEqual('release-29-dry-run' in jobs, dry and not release and ref == REF)
        publisher, authorization = WORKFLOW['jobs']['release-29']['if'], WORKFLOW['jobs'][PUBLISH_AUTH]['if']
        self.assertEqual(publisher, authorization + f" && needs.{PUBLISH_AUTH}.result == 'success'")

    def test_every_step_script_accepts_the_environment_its_job_gives_it(self):
        for job, mode in RELEASE_JOBS.items():
            flag = 'inputs.release_29' if mode == 'publish-29' else 'inputs.dry_run_29'
            world = inputs() | {'github.ref_name': BRANCH, 'github.ref': REF, flag: True}
            github = dict(GITHUB_ACTIONS='true', GITHUB_EVENT_NAME='workflow_dispatch', GITHUB_REPOSITORY=guard.REPOSITORY,
                          GITHUB_REPOSITORY_ID='1',
                          GITHUB_REF_NAME=BRANCH, GITHUB_REF=REF, GITHUB_SHA=SHA, GITHUB_RUN_ID='29',
                          GITHUB_RUN_ATTEMPT='1', GITHUB_SERVER_URL='https://github.com', GITHUB_JOB=job)
            merged = WORKFLOW['env'] | WORKFLOW['jobs'][job].get('env', {})
            environment = github | {key: workflow_text(value, world) for key, value in merged.items()}
            seen = set()
            for step in WORKFLOW['jobs'][job]['steps']:
                if 'run' not in step:
                    continue
                env = environment | {key: workflow_text(value, world) for key, value in step.get('env', {}).items()}
                for script in re.findall(r'\bos/ci/[\w/-]+\.(?:py|sh)\b', step['run']):
                    seen.add(script)
                    with self.subTest(job=job, step=step['name'], script=script), patch.dict(os.environ, env, clear=True):
                        self.assertEqual(env['REHEARSAL_PACKAGE'], '331')
                        if script == 'os/ci/rehearsal_guard.py':
                            self.assertEqual(LEDGER['titles'][env['REHEARSAL_MODE']], run_name(world))
                        elif script == 'os/ci/registry_auth.py':
                            registry_auth.require_r29_dispatch(registry_auth.R29_BUILD_MODES)
                        elif script == 'os/ci/build_tools.py':
                            release = build_tools.RELEASE_MODES[env['REHEARSAL_MODE']]
                            self.assertEqual((release, build_tools.RELEASE_BUILDS[release]['branch']), ('29', BRANCH))
                        elif script == 'os/ci/release29_gates.py':
                            self.assertEqual(gates.require_job(), (mode, SHA))
                        elif script == 'os/ci/publish.sh':
                            self.assertEqual((env['GITHUB_JOB'], env['REHEARSAL_MODE']), ('release-29', 'publish-29'))
                        elif script == 'os/ci/toolchain_mirror.py':
                            self.assertEqual((env['GH_TOKEN'], env['GITHUB_REPOSITORY']), ('secret', guard.REPOSITORY))
                            self.assertTrue(env['GITHUB_REPOSITORY_ID'].isdigit())
                            self.assertNotIn('REHEARSAL_MODE', env)
            expected = {'os/ci/install-tools.sh', 'os/ci/toolchain_mirror.py', 'os/ci/build_tools.py', 'os/ci/check-build.sh',
                        'os/ci/release29_gates.py', 'os/ci/registry_auth.py'}
            expected.add('os/ci/rehearsal_guard.py' if mode == 'dry-run-29' else 'os/ci/publish.sh')
            self.assertEqual(seen, expected)
            # The gates refuse the other job's mode.
            other = 'dry-run-29' if mode == 'publish-29' else 'publish-29'
            with patch.dict(os.environ, environment | {'REHEARSAL_MODE': other}, clear=True), \
                    self.assertRaisesRegex(AssertionError, 'release job of their mode'):
                gates.require_job()

    @unittest.skipIf(shutil.which('bash') is None, 'runs check-build.sh with stand-ins for podman')
    def test_both_jobs_check_and_tag_the_image_they_would_publish_as_a_release(self):
        import test_release28
        fixture = test_release28.ReleaseChecksTest('test_only_the_check_build_job_checks_a_throwaway')
        self.addCleanup(fixture.doCleanups)
        for job in RELEASE_JOBS:
            with self.subTest(job=job):
                calls = fixture.run_check_build(job)
                build, = [call for call in calls if call.startswith('sudo podman build') and 'os/Containerfile' in call]
                self.assertIn('--build-arg ARESOS_BUILD_KIND=release', build)
                self.assertIn('check-image localhost/aresos:check release', calls)
                self.assertLess(calls.index('check-image localhost/aresos:check release'),
                                calls.index('sudo podman tag localhost/aresos:check localhost/aresos:ci'))
                self.assertEqual([call for call in calls if call.startswith('python3 os/ci/vm.py')], [])
                passes = [call for call in calls if 'os/ci/vm.py' in call]
                self.assertEqual(len(passes), 2)
                steps = WORKFLOW['jobs'][job]['steps']
                built = [i for i, step in enumerate(steps) if GATES['build'](step)][0]
                for step in steps[built + 1:]:
                    self.assertNotRegex(step.get('run', ''), r'podman (build|tag|pull|load|import|commit)\b[^\n]*localhost/aresos:ci')


class LedgerTest(unittest.TestCase):
    def setUp(self):
        # Lead-approved allowances must not change the guard fixtures.
        self.enterContext(patch.dict(LEDGER, minute_cap=0, full_cap=0, part_b_cap=0, publish_cap=0,
                                    dispatch_caps=dict.fromkeys(LEDGER['reservations'], 0)))
        guard.configure('331')
        self.addCleanup(guard.configure, '11c')
        self.runs = []
        self.jobs = {}
        self.current = 50
        self.environment = dict(REHEARSAL_PACKAGE='331', GITHUB_REPOSITORY=guard.REPOSITORY,
                                GITHUB_EVENT_NAME='workflow_dispatch', GITHUB_REF=REF, GITHUB_REF_NAME=BRANCH,
                                GITHUB_RUN_ID=str(self.current), GITHUB_SHA=SHA)

    def run_row(self, kind, run_id, conclusion):
        return dict(id=run_id, event='workflow_dispatch', path=PATH, head_sha=SHA, head_branch=BRANCH,
                    run_attempt=1, display_title=LEDGER['titles'][kind], created_at='2026-11-22T00:00:00Z',
                    status='completed' if conclusion else 'in_progress', conclusion=conclusion)

    def api(self, path):
        if path == guard.RUN_HISTORY_PATH:
            length = len(self.runs)
            return dict(workflow_runs=self.runs, history=dict(complete=True, ids_count=length, total_count=length,
                                                            run_ids=[row['id'] for row in self.runs]))
        if path == 'actions/runs/' + str(self.current):
            return next(row for row in self.runs if row['id'] == self.current)
        run_id, = [row['id'] for row in self.runs if path == f"actions/runs/{row['id']}/jobs?per_page=100"]
        jobs = self.jobs.get(run_id, [])
        return dict(total_count=len(jobs), jobs=jobs)

    def authorize(self, kind, mode='ci', reserve=None, **context):
        if reserve is None:
            reserve = 0 if mode == 'publish-ci' else LEDGER['reservations'][kind]
        self.runs.append(self.run_row(kind, self.current, None))
        try:
            with tempfile.TemporaryDirectory() as tmp, contextlib.chdir(tmp), contextlib.redirect_stdout(io.StringIO()), \
                    patch.object(guard, 'api', side_effect=self.api), \
                    patch.dict(os.environ, self.environment | {'REHEARSAL_MODE': kind} | context, clear=True), \
                    patch.object(sys, 'argv', ['rehearsal_guard.py', mode, str(reserve)]):
                guard.main()
                return json.loads(pathlib.Path('evidence/331-dispatch-authorization.json').read_text())
        finally:
            self.runs.pop()

    def completed_checks(self, run_id=2):
        self.runs.append(self.run_row('checks', run_id, 'success'))
        start, end = '2026-11-22T00:00:05Z', '2026-11-22T00:01:05Z'
        self.jobs[run_id] = [
            dict(name=name, head_sha=SHA, conclusion='success', started_at=start, completed_at=end, steps=[
                dict(name=step, status='completed', conclusion='success', started_at=start, completed_at=end)])
            for name, step in ((guard.REGRESSIONS_JOB, 'Run regression and syntax checks'), (guard.MODEL_JOB, guard.MODEL_STEP))
        ]

    def test_zero_caps_and_a_same_named_tag_stop_the_current_job(self):
        self.assertEqual(LEDGER['dispatch_caps']['publish-29'], 0)
        self.assertEqual(LEDGER['publish_cap'], 0)
        self.assertEqual(LEDGER['dispatch_caps']['release-29'], 0)
        with patch.dict(LEDGER, minute_cap=345):
            with self.assertRaisesRegex(AssertionError, 'publish-29 dispatch allowance exhausted'):
                self.authorize('publish-29')
            with self.assertRaisesRegex(AssertionError, 'release-29 dispatch allowance exhausted'):
                self.authorize('release-29')
        with self.assertRaisesRegex(AssertionError, 'wrong package 331 branch ref'):
            self.authorize('publish-29', GITHUB_REF='refs/tags/' + BRANCH)
        with self.assertRaisesRegex(AssertionError, 'wrong package 331 branch ref'):
            self.authorize('publish-29', GITHUB_REF=REF.upper())

    def test_the_publish_job_requires_both_caps_open(self):
        with patch.dict(LEDGER, publish_cap=1, minute_cap=185):
            with self.assertRaisesRegex(AssertionError, 'publish-29 dispatch allowance exhausted'):
                self.authorize('publish-29')
            with patch.dict(LEDGER['dispatch_caps'], {'publish-29': 1}):
                self.assertEqual(self.authorize('publish-29')['dispatch_counts']['publish-29'], 1)
                self.assertEqual(self.authorize('publish-29', mode='publish-ci')['publish_attempts'], [])
                # GitHub's selector accepts this case variant. A successful guard is still required.
                with self.assertRaisesRegex(AssertionError, 'wrong package 331 branch ref'):
                    self.authorize('publish-29', GITHUB_REF='refs/heads/pkg/331-Release-29')
        with patch.dict(LEDGER['dispatch_caps'], {'publish-29': 1}), patch.dict(LEDGER, minute_cap=185):
            with self.assertRaisesRegex(AssertionError, 'ledger allows no publish'):
                self.authorize('publish-29')

    def test_closing_publish_preserves_spent_dispatch_and_upload_without_blocking_other_modes(self):
        self.runs.append(self.run_row('publish-29', 1, 'success'))
        self.jobs[1] = [dict(name='release-29', conclusion='success',
                             started_at='2026-11-22T00:00:00Z', completed_at='2026-11-22T00:01:00Z',
                             steps=[dict(name=guard.PUBLISH_STEP, conclusion='success', status='completed',
                                         started_at='2026-11-22T00:00:05Z', completed_at='2026-11-22T00:00:55Z')])]
        # Simulate the later lead-approved read-only allowances, with both publish caps closed.
        with patch.dict(LEDGER['dispatch_caps'], {'checks': 1, 'release-29': 1, 'dry-run-29': 1}), \
                patch.dict(LEDGER, minute_cap=348):
            guard.configure('331')
            checks = self.authorize('checks')
            self.completed_checks()
            rehearsal = self.authorize('release-29')
            dry_run = self.authorize('dry-run-29')
            self.assertEqual(dry_run['dispatch_counts']['dry-run-29'], 1)
            for ledger in (checks, rehearsal, dry_run):
                self.assertEqual(ledger['dispatch_caps']['publish-29'], 0)
                self.assertEqual(ledger['publish_cap'], 0)
                self.assertEqual(ledger['dispatch_counts']['publish-29'], 1)
                self.assertEqual(ledger['dispatch_counts']['checks'], 1)
                self.assertEqual(ledger['publish_attempts'], [dict(run=1, conclusion='success')])
            self.assertEqual(checks['consumed_minutes'], 1)
            self.assertEqual(rehearsal['consumed_minutes'], 3)
            self.assertEqual(rehearsal['dispatch_counts']['release-29'], 1)
            with self.assertRaisesRegex(AssertionError, 'publish-29 dispatch allowance exhausted'):
                self.authorize('publish-29')
            # publish.sh's own guard right before the upload refuses too.
            with self.assertRaisesRegex(AssertionError, 'publish-29 dispatch allowance exhausted'):
                self.authorize('publish-29', mode='publish-ci')
            with patch.dict(LEDGER['dispatch_caps'], {'publish-29': 2}), patch.dict(LEDGER, publish_cap=1):
                with self.assertRaisesRegex(AssertionError, 'prior attempt reached publishing'):
                    self.authorize('publish-29')
                with self.assertRaisesRegex(AssertionError, 'prior attempt reached publishing'):
                    self.authorize('publish-29', mode='publish-ci')

    def test_each_closed_publish_cap_refuses_the_authorization_and_the_publish_step(self):
        for publish_cap, dispatch_cap in ((0, 0), (1, 0), (0, 1), (1, 1)):
            with self.subTest(publish_cap=publish_cap, dispatch_cap=dispatch_cap), \
                    patch.dict(LEDGER, publish_cap=publish_cap, minute_cap=185), \
                    patch.dict(LEDGER['dispatch_caps'], {'publish-29': dispatch_cap}):
                for mode in ('ci', 'publish-ci'):
                    if publish_cap and dispatch_cap:
                        ledger = self.authorize('publish-29', mode=mode)
                        self.assertEqual((ledger['dispatch_counts']['publish-29'], ledger['publish_attempts']), (1, []))
                    else:
                        message = 'ledger allows no publish' if dispatch_cap else 'publish-29 dispatch allowance exhausted'
                        with self.assertRaisesRegex(AssertionError, message):
                            self.authorize('publish-29', mode=mode)

    def test_early_failures_and_cancellations_spend_the_dispatch_without_an_upload(self):
        for kind in LEDGER['dispatch_caps']:
            for conclusion in ('failure', 'cancelled'):
                with self.subTest(kind=kind, conclusion=conclusion):
                    self.runs[:] = [self.run_row(kind, 1, conclusion)]
                    with patch.dict(LEDGER['dispatch_caps'], {kind: 1}), patch.dict(LEDGER, minute_cap=345):
                        guard.configure('331')
                        with patch.object(guard, 'api', side_effect=self.api):
                            ledger = guard.budget(0)
                        self.assertEqual(ledger['dispatch_counts'][kind], 1)
                        self.assertEqual(ledger['runs'][0]['conclusion'], conclusion)
                        self.assertEqual(ledger['publish_attempts'], [])
                        with self.assertRaisesRegex(AssertionError, kind + ' dispatch allowance exhausted'):
                            self.authorize(kind)

    def test_checks_reserve_both_workers_and_the_authorization_job(self):
        with patch.dict(LEDGER['dispatch_caps'], checks=1):
            with patch.dict(LEDGER, minute_cap=125):
                with self.assertRaisesRegex(AssertionError, r'0 \+ 130 reserved exceeds 125 minutes'):
                    self.authorize('checks')
                for reserve in (90, 35, 125):
                    with self.assertRaisesRegex(AssertionError, '130-minute reservation'):
                        self.authorize('checks', reserve=reserve)
            with patch.dict(LEDGER, minute_cap=130):
                ledger = self.authorize('checks')
                self.assertEqual(ledger['reserved_minutes'], 130)
                self.assertEqual(ledger['dispatch_counts']['checks'], 1)

    def test_rejected_titles_count_and_keep_any_timed_cost(self):
        world = inputs() | {'github.ref_name': BRANCH}
        rejected_title = run_name(world)
        collision = {'inputs.release_29': True, 'inputs.checks_only': True}
        self.runs.extend([
            dict(self.run_row('checks', 1, 'cancelled'), display_title=rejected_title),
            dict(self.run_row('checks', 2, 'failure'), display_title='Unrecognized dispatch title'),
            dict(self.run_row('publish-29', 3, 'failure'), display_title=run_name(world | collision)),
            dict(self.run_row('checks', 4, 'failure'), display_title='Two-disk rehearsal (part-b)'),
        ])
        start, end = '2026-11-22T00:00:05Z', '2026-11-22T00:01:05Z'
        self.jobs[2] = [dict(name='early failure', conclusion='failure', started_at=start, completed_at=end,
                             steps=[dict(name='Set up job', conclusion='failure', started_at=start, completed_at=end)])]
        with patch.dict(LEDGER['dispatch_caps'], checks=1), patch.dict(LEDGER, minute_cap=131):
            ledger = self.authorize('checks')
            self.assertEqual(ledger['dispatch_counts']['rejected'], 3)
            self.assertEqual(ledger['dispatch_counts']['publish-29'], 1)
            self.assertEqual(ledger['consumed_minutes'], 1)
            self.assertEqual(ledger['publish_attempts'], [])

    def test_untimed_failed_and_cancelled_jobs_charge_committed_bounds(self):
        kind = 'publish-29'
        self.runs.append(self.run_row(kind, 1, 'cancelled'))
        self.jobs[1] = [dict(name='release-29-authorize', conclusion='failure', steps=None),
                        dict(name='release-29', conclusion='cancelled', steps=[
                            dict(name='Set up job', started_at='2026-11-22T00:00:00Z',
                                 completed_at='2026-11-22T00:00:35Z')]),
                        dict(name='image', conclusion='failure', steps=[])]
        with patch.dict(LEDGER['dispatch_caps'], checks=1), patch.dict(LEDGER, minute_cap=675):
            ledger = self.authorize('checks')
        self.assertEqual(ledger['dispatch_counts'][kind], 1)
        self.assertEqual(ledger['consumed_minutes'], 545)
        self.assertEqual([job['rule'] for job in ledger['runs'][0]['jobs']], ['full-bound'] * 3)
        self.assertEqual(ledger['publish_attempts'], [])

    def test_separate_baseline_budget_and_same_head_checks(self):
        baseline, qualify = guard.R29_WALKS
        # Qualifying walks: the brief's three, plus up to two more real rehearsals by the owner's T703 (2026-12-02);
        # one dispatch refused at authorize before it ran also counts, hence six.
        self.assertEqual(LEDGER['initial_dispatch_limits'], {'dry-run-29': 3, 'publish-29': 2, qualify: 6})
        with patch.dict(LEDGER['dispatch_caps'], {'checks': 1, baseline: 1}), patch.dict(LEDGER, minute_cap=447):
            with self.assertRaisesRegex(AssertionError, 'same-head regressions'):
                self.authorize(baseline)
            self.completed_checks()
            self.jobs[2][1]['steps'][0]['conclusion'] = 'skipped'
            with self.assertRaisesRegex(AssertionError, 'same-head regressions'):
                self.authorize(baseline)
            self.jobs[2][1]['steps'][0]['conclusion'] = 'success'
            self.runs[-1]['head_sha'] = 'b' * 40
            with self.assertRaisesRegex(AssertionError, 'same-head regressions'):
                self.authorize(baseline)
            self.runs[-1]['head_sha'] = SHA
            ledger = self.authorize(baseline)
            self.assertEqual(ledger['dispatch_counts'][baseline], 1)
            self.assertEqual(ledger['dispatch_counts'][qualify], 0)
            self.assertEqual(ledger['dispatch'], dict(mode=baseline, commit=SHA, run_id='50', attempt='1'))
            self.assertEqual(ledger['native']['run'], ledger['model']['run'])
            self.assertEqual(ledger['reserved_minutes'], 345)
            with self.assertRaisesRegex(AssertionError, 'release-29 dispatch allowance exhausted'):
                self.authorize(qualify)


class VerifyReleaseTest(unittest.TestCase):
    def test_r29_verification_binds_the_publish_job_and_recorded_source(self):
        source = 'b' * 40
        reference = 'ghcr.io/ares-empire/aresos@sha256:' + '29' * 32
        base = json.loads(pathlib.Path('os/manifest/base.json').read_text())['reference']
        previous = json.loads(registry_auth.historical_records()['28'])
        record = dict(reference=reference, base=base, source_commit=source, visibility='private',
                      run='https://github.com/Ares-Empire/AresOS/actions/runs/29', tag='29-' + source,
                      daily_wheel=True, image_diff=dict(status='passed', unexplained=[], problems=[],
                          unexplained_count=0, base_ancestry_verified=True, pinned_base=base,
                          previous=previous['reference'], previous_source=previous['source_commit']),
                      signature=dict(method='cosign keyless', identity=registry_auth.R29_IDENTITY,
                                     issuer='https://token.actions.githubusercontent.com'),
                      job_token_read=dict(status='passed', reference=reference, secret='GITHUB_TOKEN',
                                          owner_token_used=False, visibility='private', manifest_read=True),
                      control=dict(source_revision=source, chrome_build='c' * 64),
                      source_trees=[dict(tree='d' * 40, path=path) for path in IMAGE_SOURCES_29])
        run = dict(head_branch=BRANCH, head_sha=source, path=PATH, event='workflow_dispatch',
                   display_title=LEDGER['titles']['publish-29'], run_attempt=1, status='completed', conclusion='success')
        step = dict(name=guard.PUBLISH_STEP, status='completed', conclusion='success')
        job = dict(name='release-29', head_sha=source, conclusion='success', steps=[step])
        env = dict(GITHUB_ACTIONS='true', GITHUB_EVENT_NAME='workflow_dispatch', GITHUB_REPOSITORY=guard.REPOSITORY,
                   GITHUB_REF=REF, GITHUB_REF_NAME=BRANCH, REHEARSAL_PACKAGE='331', REHEARSAL_MODE='release-29')
        original_text, original_bytes = pathlib.Path.read_text, pathlib.Path.read_bytes
        for near_miss in (None, 'baseline', 'tag', 'artifact', 'missing-artifact', 'other-signed-digest',
                          'publish-step', 'attempt', 'source', 'old-run', 'wrong-run-id'):
            def output(argv):
                if argv[:2] == ['gh', 'api']:
                    endpoint = 'repos/Ares-Empire/AresOS/actions/runs/29'
                    self.assertIn(argv[-1], (endpoint, endpoint + '/jobs?per_page=100'))
                    if argv[-1].endswith('/jobs?per_page=100'):
                        changed = job | {'steps': [step | {'conclusion': 'skipped'}]} if near_miss == 'publish-step' else job
                        return json.dumps(dict(total_count=1, jobs=[changed])).encode()
                    changed = {'run_attempt': 2} if near_miss == 'attempt' else {}
                    if near_miss == 'old-run':
                        changed = {'head_branch': 'pkg/42-release-28'}
                    return json.dumps(run | changed).encode()
                if argv == ['git', 'rev-parse', '--is-shallow-repository']:
                    return b'false\n'
                self.assertIn(argv, [['git', 'rev-parse', source + ':' + path] for path in IMAGE_SOURCES_29])
                return (('e' if near_miss == 'source' else 'd') * 40 + '\n').encode()

            def read_text(path, *args, **kwargs):
                if path == pathlib.Path('.work/r29-publish/release.json'):
                    if near_miss == 'missing-artifact':
                        raise FileNotFoundError(path)
                    change = {'tag': 'unrelated'} if near_miss == 'artifact' else {}
                    if near_miss == 'wrong-run-id':
                        change = {'run': record['run'].removesuffix('/29') + '/39'}
                    return json.dumps(record | change)
                self.assertNotEqual(path, pathlib.Path('evidence/release.json'))
                return original_text(path, *args, **kwargs)

            def read_bytes(path):
                if path == pathlib.Path('os/manifest/releases/29.json'):
                    if near_miss == 'other-signed-digest':
                        # The candidate uses the same signing identity and has its own successful digest read.
                        other = 'ghcr.io/ares-empire/aresos@sha256:' + '39' * 32
                        return json.dumps(record | dict(reference=other,
                            job_token_read=record['job_token_read'] | {'reference': other})).encode()
                    return json.dumps(record).encode()
                return original_bytes(path)

            context = {'REHEARSAL_MODE': 'release-29-baseline'} if near_miss == 'baseline' else (
                       {'GITHUB_REF': 'refs/tags/' + BRANCH} if near_miss == 'tag' else {})
            expected = AssertionError if near_miss else SystemExit
            if near_miss == 'missing-artifact':
                expected = FileNotFoundError
            with self.subTest(near_miss=near_miss), patch.dict(os.environ, env | context, clear=True), \
                    patch.object(sys, 'argv', ['verify_release.py', '29']), \
                    patch.object(pathlib.Path, 'read_text', read_text), patch.object(pathlib.Path, 'read_bytes', read_bytes), \
                    patch.object(subprocess, 'check_output', side_effect=output), \
                    patch.object(subprocess, 'run', return_value=subprocess.CompletedProcess([], 0)), \
                    contextlib.redirect_stdout(io.StringIO()) as printed, self.assertRaises(expected) as stopped:
                runpy.run_path('os/ci/verify_release.py', run_name='__main__')
            if near_miss is None:
                self.assertEqual(stopped.exception.code, 0)
                self.assertIn('Qualified R29 private publish', printed.getvalue())
            elif near_miss == 'other-signed-digest':
                self.assertIn('candidate digest differs from the named publish artifact', str(stopped.exception))


# Guardian receipts as guardian_host.check writes them once every assertion of its scenario has passed.
GUARDIAN = {
    '1': dict(scenario='save', power_off_seconds=41.3, guard_stop_seconds=6.2, save_answered=6.1, peer_dropped=True,
              lid=dict(closed=True, logind_lid_closed='b true'),
              record=dict(stop=dict(save='saved', close='exited', status=143, open=False, kind='shutdown'))),
    '2': dict(scenario='hang', power_off_seconds=101.0, guard_stop_seconds=70.4, sigterm_ignored=30.2,
              console_switched=True, tty3_seen=31.0,
              record=dict(stop=dict(save='asked', close='overrun', sigterm=True, kind='shutdown'))),
}


def record_build_module():
    spec = importlib.util.spec_from_file_location('record_build_fixture', ROOT / 'control/chrome/record_build.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class GatesTest(unittest.TestCase):
    """release29_gates.py with the real HEAD, its real Chrome build hash and the real record_build.py."""

    @classmethod
    def setUpClass(cls):
        cls.head = subprocess.check_output(['git', '-C', str(ROOT), 'rev-parse', 'HEAD'], text=True).strip()
        cls.build = record_build_module().commit_hash(ROOT, cls.head)
        previous = json.loads(registry_auth.historical_records()['28'])
        cls.base = json.loads((ROOT / 'os/manifest/base.json').read_text())['reference']
        cls.diff = dict(status='passed', previous=previous['reference'], pinned_base=cls.base,
                        previous_source=previous['source_commit'], method='fixture', unexplained=[],
                        unexplained_count=0, problems=[], base_ancestry_verified=True)

    def setUp(self):
        checkout_ledger = gates.LEDGER
        checkout_bytes = checkout_ledger.read_bytes()
        self.addCleanup(lambda: self.assertEqual(checkout_ledger.read_bytes(), checkout_bytes, 'the checkout ledger changed'))
        # These fixtures publish a new shipment. A checkout can already hold the same build from an earlier commit.
        folder = pathlib.Path(self.enterContext(tempfile.TemporaryDirectory(prefix='r29-gate-ledger-')))
        ledger = folder / 'builds.json'
        initial = b'{"format":1,"builds":[]}\n'
        ledger.write_bytes(initial)
        self.addCleanup(lambda: self.assertEqual(ledger.read_bytes(), initial, 'the fixture ledger changed'))
        self.enterContext(patch.object(gates, 'LEDGER', ledger))
        # A local worktree with unrelated edits still exercises the real trees; the checkout check has its own case.
        self.enterContext(patch.object(gates, 'checkout_changes', return_value=[]))

    def environment(self, mode='dry-run-29', **changes):
        kept = {key: os.environ[key] for key in ('PATH', 'HOME', 'TMPDIR', 'LANG') if key in os.environ}
        return kept | dict(GITHUB_ACTIONS='true', REHEARSAL_PACKAGE='331', REHEARSAL_MODE=mode, GITHUB_JOB=gates.JOBS[mode],
                           GITHUB_EVENT_NAME='workflow_dispatch', GITHUB_REPOSITORY=guard.REPOSITORY,
                           GITHUB_REF_NAME=BRANCH, GITHUB_REF=REF, GITHUB_SERVER_URL='https://github.com',
                           GITHUB_RUN_ID='29', GITHUB_SHA=self.head) | changes

    def evidence(self, control=None, diff=None):
        root = pathlib.Path(self.enterContext(tempfile.TemporaryDirectory(prefix='r29-gates-')))
        manifest = dict(format=1, source_revision=self.head, chrome_build=self.build,
                        files={'/usr/libexec/aresos-control/cli': {}}, vendor={'/usr/lib/aresos-control': {}},
                        wheels=[dict(name='fixture')]) | (control or {})
        raw = json.dumps(manifest, indent=2).encode()
        (root / 'image/manifest').mkdir(parents=True)
        (root / 'image/manifest/control.json').write_bytes(raw)
        (root / 'control.json').write_bytes(raw)
        (root / 'image-diff').mkdir()
        (root / 'image-diff/result.json').write_text(json.dumps(self.diff | (diff or {}), indent=2) + '\n')
        for vm_pass, receipt in GUARDIAN.items():
            folder = root / f'vm-pass-{vm_pass}'
            folder.mkdir()
            (folder / 'guardian.json').write_text(json.dumps(receipt, indent=2) + '\n')
            (folder / 'poweroff.json').write_text(json.dumps(dict(qemu_exit=0, journal_ready=True)) + '\n')
        return root

    def published(self, root, **changes):
        """evidence/release.json and the digest file as publish.sh writes them before `record`."""
        digest = 'sha256:' + '29' * 32
        reference = registry_auth.BASELINE_IMAGE + '@' + digest
        (root / 'published-digest.txt').write_text(digest)
        record = dict(reference=reference, tag='29-' + self.head, source_commit=self.head, base=self.base,
                      visibility='private', signature=dict(method='cosign keyless', identity=registry_auth.R29_IDENTITY,
                                                           issuer=gates.ISSUER),
                      run='https://github.com/Ares-Empire/AresOS/actions/runs/29',
                      image_diff=json.loads((root / 'image-diff/result.json').read_text()),
                      job_token_read=dict(status='passed', reference=reference, secret='GITHUB_TOKEN',
                                          owner_token_used=False, visibility='private', manifest_read=True)) | changes
        (root / 'release.json').write_text(json.dumps(record))
        return record

    def run_gate(self, command, root, mode='dry-run-29', **changes):
        with patch.dict(os.environ, self.environment(mode, **changes), clear=True), \
                patch.object(sys, 'argv', ['release29_gates.py', command, str(root)]), \
                contextlib.redirect_stdout(io.StringIO()) as printed:
            gates.main()
        return printed.getvalue()

    def test_guardian_requires_both_passing_boot_receipts(self):
        root = self.evidence()
        printed = self.run_gate('guardian', root)
        self.assertRegex(printed, r'R29_GUARDIAN_RECEIPTS_PASS save=[0-9a-f]{64} hang=[0-9a-f]{64}')
        receipt = json.loads((root / 'release-29-guardian-receipts.json').read_text())
        self.assertEqual([boot['scenario'] for boot in receipt['boots']], ['save', 'hang'])
        near_misses = {
            'left no receipt': lambda r: (r / 'vm-pass-2/guardian.json').unlink(),
            'has no passing receipt: peer_dropped': lambda r: self.rewrite(r / 'vm-pass-1/guardian.json', peer_dropped=None),
            'has no passing receipt: console_switched': lambda r: self.rewrite(r / 'vm-pass-2/guardian.json', console_switched=False),
            'not the save scenario': lambda r: self.rewrite(r / 'vm-pass-1/guardian.json', scenario='hang'),
            'did not power off cleanly': lambda r: self.rewrite(r / 'vm-pass-2/poweroff.json', qemu_exit=1),
            'outside its bound': lambda r: self.rewrite(r / 'vm-pass-2/guardian.json', power_off_seconds=121),
            'recorded another stop': lambda r: self.rewrite(r / 'vm-pass-2/guardian.json',
                                                            record=dict(stop=dict(close='exited'))),
        }
        for message, change in near_misses.items():
            with self.subTest(near_miss=message):
                root = self.evidence()
                change(root)
                with self.assertRaisesRegex(AssertionError, message):
                    self.run_gate('guardian', root)
        with self.assertRaisesRegex(AssertionError, 'release job of their mode'):
            self.run_gate('guardian', self.evidence(), GITHUB_JOB='release-29')

    @staticmethod
    def rewrite(path, **changes):
        path.write_text(json.dumps(json.loads(path.read_text()) | changes))

    def test_prospective_checks_the_record_and_tries_the_shipment_on_a_ledger_copy_in_both_jobs(self):
        for mode in gates.JOBS:
            with self.subTest(mode=mode):
                root = self.evidence()
                printed = self.run_gate('prospective', root, mode)
                self.assertIn(f'R29_PROSPECTIVE_RECORD_PASS {self.head} chrome_build={self.build}', printed)
                self.assertIn('R29_CHROME_SHIPMENT_TRIAL_PASS {"commit":"' + self.head, printed)
                receipt = json.loads((root / 'release-29-prospective.json').read_text())
                self.assertEqual((receipt['status'], receipt['mode'], receipt['ledger_outcome']), ('passed', mode, 'record_build: recorded'))
                self.assertEqual({key: receipt['shipment'][key] for key in ('commit', 'build')},
                                 dict(commit=self.head, build=self.build))
                record = receipt['record']
                self.assertEqual(record['control'], dict(source_revision=self.head, chrome_build=self.build))
                self.assertEqual([row['path'] for row in record['source_trees']], list(IMAGE_SOURCES_29))
                self.assertEqual((record['tag'], record['daily_wheel']), ('29-' + self.head, True))
                self.assertEqual(record['image_diff_sha256'],
                                 hashlib.sha256((root / 'image-diff/result.json').read_bytes()).hexdigest())
                self.assertIn(f'info: os/manifest/release.json: {self.head} {self.build} matches builds.json',
                              receipt['record_check'])
                self.assertIn('record_build check passed', receipt['record_check'])
                self.assertFalse(set(gates.REGISTRY) & set(record))

    def test_prospective_near_misses_stop_the_job_before_any_upload(self):
        other = 'b' * 40
        future = json.dumps(dict(format=1, builds=[dict(commit=other, build=self.build, shipped_at='2099-01-01T00:00:00Z')]))
        cases = {
            'release job of their mode': (dict(), dict(), dict(GITHUB_JOB='release-29')),
            'unauthorized R29 dispatch': (dict(), dict(), dict(GITHUB_REF='refs/tags/' + BRANCH)),
            'records name github.com': (dict(), dict(), dict(GITHUB_SERVER_URL='https://example.invalid')),
            'not the run source revision': (dict(), dict(), dict(GITHUB_SHA=other)),
            'not from the run source revision': (dict(source_revision=other), dict(), dict()),
            'no checked Chrome build': (dict(chrome_build='unreviewed'), dict(), dict()),
            'incomplete Control manifest': (dict(wheels=[]), dict(), dict()),
            'refused the R29 Chrome shipment': (dict(chrome_build='c' * 64), dict(), dict()),
            'image diff did not pass': (dict(), dict(status='stopped'), dict()),
            'left differences': (dict(), dict(unexplained_count=1), dict()),
            'another release than R28': (dict(), dict(previous_source=other), dict()),
            'names another base': (dict(), dict(pinned_base='ghcr.io/example/base@sha256:' + '0' * 64), dict()),
        }
        for message, (control, diff, environment) in cases.items():
            with self.subTest(near_miss=message):
                root = self.evidence(control, diff)
                with self.assertRaisesRegex(AssertionError, message):
                    self.run_gate('prospective', root, **environment)
                self.assertFalse((root / 'release-29-prospective.json').exists())
        root = self.evidence()
        (root / 'control.json').write_text('{}')
        with self.assertRaisesRegex(AssertionError, 'another Control manifest'):
            self.run_gate('prospective', root)
        # A newer shipment of the same build under another commit: record_build.py returns that row, which is a refusal.
        with tempfile.TemporaryDirectory() as folder:
            ledger = pathlib.Path(folder) / 'builds.json'
            ledger.write_text(future)
            with patch.object(gates, 'LEDGER', ledger), self.assertRaisesRegex(AssertionError, 'row for another commit'):
                self.run_gate('prospective', self.evidence())
            self.assertEqual(ledger.read_text(), future)

    def test_the_checkout_must_be_clean_at_the_run_revision(self):
        with patch.object(gates, 'checkout_changes', return_value=['control/chrome/build.py']), \
                self.assertRaisesRegex(AssertionError, 'image sources differ from the run source revision: control/chrome/build.py'):
            self.run_gate('prospective', self.evidence())
        answers = {('diff', '--name-only', 'HEAD', '--', *IMAGE_SOURCES_29): 'os/config/b\nmod/a',
                   ('ls-files', '--others', '--exclude-standard', '--', *IMAGE_SOURCES_29): 'mod/a\ncontrol/new'}
        with patch.object(gates, 'git', side_effect=lambda *a: answers[a]):
            self.assertEqual(GatesTest.real_checkout_changes(), ['control/new', 'mod/a', 'os/config/b'])

    real_checkout_changes = staticmethod(gates.checkout_changes)

    def test_record_completes_the_published_record_and_records_the_shipment(self):
        root = self.evidence()
        self.run_gate('prospective', root, 'publish-29')
        self.published(root)
        printed = self.run_gate('record', root, 'publish-29')
        release = json.loads((root / 'release.json').read_text())
        self.assertEqual(list(release), list(gates.ORDER))
        self.assertEqual(release['control'], dict(source_revision=self.head, chrome_build=self.build))
        self.assertEqual(release['source_trees'], [dict(tree=subprocess.check_output(
            ['git', 'rev-parse', f'{self.head}:{path}'], text=True).strip(), path=path) for path in IMAGE_SOURCES_29])
        self.assertIs(release['daily_wheel'], True)
        self.assertIn('R29_RELEASE_RECORD ' + release['reference'], printed)
        shipment = json.loads((root / 'chrome-shipment.json').read_text())
        self.assertEqual({key: shipment['row'][key] for key in ('commit', 'build')}, dict(commit=self.head, build=self.build))
        self.assertEqual(shipment['outcome'], 'record_build: recorded')
        ledger = json.loads((root / 'chrome-builds.json').read_text())
        self.assertIn(shipment['row'], ledger['builds'])
        record_build_module().validate(ledger)
        # The qualifying rehearsal accepts exactly this record once it is pinned as os/manifest/releases/29.json.
        self.assertIn(f'Qualified R29 private publish {self.head}', self.verify_release(release))

    def test_record_near_misses_stop_after_the_upload_without_a_shipment_row(self):
        other = 'ghcr.io/ares-empire/aresos@sha256:' + '39' * 32
        cases = {
            'unauthorized R29 dispatch': (dict(), dict(mode='dry-run-29')),
            'signature identity differs': (dict(signature=dict(method='cosign keyless', issuer=gates.ISSUER,
                                                               identity=registry_auth.R29_IDENTITY.replace('331', '332'))), dict()),
            'another digest than the upload': (dict(reference=other), dict()),
            'record tag differs': (dict(tag='29-unrelated'), dict()),
            'record image_diff differs': (dict(image_diff=self.diff | dict(method='another diff')), dict()),
            'other record fields': (dict(daily_wheel=True), dict()),
            'job-token read differs': (dict(job_token_read=dict(status='passed', reference=other, secret='GITHUB_TOKEN',
                                                                owner_token_used=False, visibility='private',
                                                                manifest_read=True)), dict()),
        }
        for message, (changes, options) in cases.items():
            with self.subTest(near_miss=message):
                root = self.evidence()
                self.published(root, **changes)
                with self.assertRaisesRegex(AssertionError, message):
                    self.run_gate('record', root, options.get('mode', 'publish-29'))
                self.assertFalse((root / 'chrome-builds.json').exists())
        root = self.evidence()
        self.published(root)
        (root / 'chrome-builds.json').write_text('{"format":1,"builds":[]}\n')
        with self.assertRaisesRegex(AssertionError, 'shipment ledger exists already'):
            self.run_gate('record', root, 'publish-29')

    def verify_release(self, record):
        """os/ci/verify_release.py's R29 route on this record as artifact and pinned file; GitHub's answers faked."""
        source, text = record['source_commit'], json.dumps(record)
        trees = {row['path']: row['tree'] for row in record['source_trees']}
        run = dict(head_branch=BRANCH, head_sha=source, path=PATH, event='workflow_dispatch', run_attempt=1,
                   display_title=LEDGER['titles']['publish-29'], status='completed', conclusion='success')
        job = dict(name='release-29', head_sha=source, conclusion='success',
                   steps=[dict(name=guard.PUBLISH_STEP, status='completed', conclusion='success')])

        def output(argv):
            if argv[:2] == ['gh', 'api']:
                return json.dumps(dict(total_count=1, jobs=[job]) if argv[-1].endswith('/jobs?per_page=100') else run).encode()
            if argv == ['git', 'rev-parse', '--is-shallow-repository']:
                return b'false\n'
            self.assertEqual(argv[:2], ['git', 'rev-parse'])
            return (trees[argv[2].removeprefix(source + ':')] + '\n').encode()

        original_text, original_bytes = pathlib.Path.read_text, pathlib.Path.read_bytes

        def read_text(path, *args, **kwargs):
            return text if path == pathlib.Path('.work/r29-publish/release.json') else original_text(path, *args, **kwargs)

        def read_bytes(path):
            return text.encode() if path == pathlib.Path('os/manifest/releases/29.json') else original_bytes(path)

        env = dict(GITHUB_ACTIONS='true', GITHUB_EVENT_NAME='workflow_dispatch', GITHUB_REPOSITORY=guard.REPOSITORY,
                   GITHUB_REF=REF, GITHUB_REF_NAME=BRANCH, REHEARSAL_PACKAGE='331', REHEARSAL_MODE='release-29')
        with patch.dict(os.environ, env, clear=True), patch.object(sys, 'argv', ['verify_release.py', '29']), \
                patch.object(pathlib.Path, 'read_text', read_text), patch.object(pathlib.Path, 'read_bytes', read_bytes), \
                patch.object(subprocess, 'check_output', side_effect=output), \
                patch.object(subprocess, 'run', return_value=subprocess.CompletedProcess([], 0)), \
                contextlib.redirect_stdout(io.StringIO()) as printed, self.assertRaises(SystemExit) as stopped:
            runpy.run_path('os/ci/verify_release.py', run_name='__main__')
        self.assertEqual(stopped.exception.code, 0)
        return printed.getvalue()


if __name__ == '__main__':
    unittest.main()
