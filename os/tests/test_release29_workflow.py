"""Current release gates and historical package 331 accounting and verification."""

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
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import yaml

from test_release27 import workflow_expression, workflow_text
from test_release28 import WORKFLOW, inputs, run_name
import build_tools
import rehearsal_guard as guard
import registry_auth
import release_gates as gates
import current_release
from release_diff import IMAGE_SOURCES_29



ROOT = pathlib.Path(__file__).resolve().parents[2]
BRANCH = 'pkg/331-release-29'
REF = 'refs/heads/' + BRANCH
PATH = '.github/workflows/os-image.yml'
SHA = 'a' * 40
LEDGER = guard.PACKAGES['331']
CURRENT = current_release.load()
CURRENT_BRANCH = CURRENT['branch']
CURRENT_REF = 'refs/heads/' + CURRENT_BRANCH
PACKAGE = str(CURRENT['package'])
CAPS = guard.PACKAGES[PACKAGE]
JOBS = WORKFLOW['jobs']
READ = {'contents': 'read', 'packages': 'read', 'actions': 'read'}
WRITE = READ | {'packages': 'write', 'id-token': 'write'}
AUTH = 'release-authorize'
PUBLISH_JOB = 'release-publish'
DRY_JOB = 'release-dry-run'
WALK_JOB = 'release-rehearsal'
STEP_ENV = 'REHEARSAL_MODE'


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
        rejected_title = 'OS image'
        self.runs.extend([
            dict(self.run_row('checks', 1, 'cancelled'), display_title=rejected_title),
            dict(self.run_row('checks', 2, 'failure'), display_title='Unrecognized dispatch title'),
            dict(self.run_row('publish-29', 3, 'failure'), display_title=LEDGER['titles']['publish-29']),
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
    """release_gates.py with the real HEAD, its real Chrome build hash and the real record_build.py."""

    @classmethod
    def setUpClass(cls):
        cls.head = subprocess.check_output(['git', '-C', str(ROOT), 'rev-parse', 'HEAD'], text=True).strip()
        cls.build = record_build_module().commit_hash(ROOT, cls.head)
        previous = current_release.previous()
        cls.base = json.loads((ROOT / 'os/manifest/base.json').read_text())['reference']
        cls.diff = dict(status='passed', previous=previous['reference'], pinned_base=cls.base,
                        previous_source=previous['source_commit'], method='fixture', unexplained=[],
                        unexplained_count=0, problems=[], base_ancestry_verified=True)

    def setUp(self):
        self.enterContext(patch.object(build_tools, 'image_sources', return_value=IMAGE_SOURCES_29))
        checkout_ledger = gates.LEDGER
        checkout_bytes = checkout_ledger.read_bytes()
        self.addCleanup(lambda: self.assertEqual(checkout_ledger.read_bytes(), checkout_bytes, 'the checkout ledger changed'))
        # These fixtures publish a new shipment. A checkout can already hold the same build from an earlier commit.
        folder = pathlib.Path(self.enterContext(tempfile.TemporaryDirectory(prefix='release-gate-ledger-')))
        ledger = folder / 'builds.json'
        initial = b'{"format":1,"builds":[]}\n'
        ledger.write_bytes(initial)
        self.addCleanup(lambda: self.assertEqual(ledger.read_bytes(), initial, 'the fixture ledger changed'))
        self.enterContext(patch.object(gates, 'LEDGER', ledger))
        # A local worktree with unrelated edits still exercises the real trees; the checkout check has its own case.
        self.enterContext(patch.object(gates, 'checkout_changes', return_value=[]))

    def environment(self, mode='dry-run', **changes):
        kept = {key: os.environ[key] for key in ('PATH', 'HOME', 'TMPDIR', 'LANG') if key in os.environ}
        return kept | dict(GITHUB_ACTIONS='true', REHEARSAL_PACKAGE=PACKAGE, REHEARSAL_MODE=mode, GITHUB_JOB=gates.JOBS[mode],
                           GITHUB_EVENT_NAME='workflow_dispatch', GITHUB_REPOSITORY=guard.REPOSITORY,
                           GITHUB_REF_NAME=CURRENT_BRANCH, GITHUB_REF=CURRENT_REF, GITHUB_SERVER_URL='https://github.com',
                           GITHUB_RUN_ID='29', GITHUB_SHA=self.head) | changes

    def evidence(self, control=None, diff=None):
        root = pathlib.Path(self.enterContext(tempfile.TemporaryDirectory(prefix='release-gates-')))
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
        record = dict(reference=reference, tag='30-' + self.head, source_commit=self.head, base=self.base,
                      visibility='private', signature=dict(method='cosign keyless', identity=current_release.identity(),
                                                           issuer=gates.ISSUER),
                      run='https://github.com/Ares-Empire/AresOS/actions/runs/29',
                      image_diff=json.loads((root / 'image-diff/result.json').read_text()),
                      job_token_read=dict(status='passed', reference=reference, secret='GITHUB_TOKEN',
                                          owner_token_used=False, visibility='private', manifest_read=True)) | changes
        (root / 'release.json').write_text(json.dumps(record))
        return record

    def run_gate(self, command, root, mode='dry-run', **changes):
        with patch.dict(os.environ, self.environment(mode, **changes), clear=True), \
                patch.object(sys, 'argv', ['release_gates.py', command, str(root)]), \
                contextlib.redirect_stdout(io.StringIO()) as printed:
            gates.main()
        return printed.getvalue()

    def test_guardian_requires_both_passing_boot_receipts(self):
        root = self.evidence()
        printed = self.run_gate('guardian', root)
        self.assertRegex(printed, r'RELEASE_GUARDIAN_RECEIPTS_PASS save=[0-9a-f]{64} hang=[0-9a-f]{64}')
        receipt = json.loads((root / 'release-guardian-receipts.json').read_text())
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
            self.run_gate('guardian', self.evidence(), GITHUB_JOB='release-publish')

    @staticmethod
    def rewrite(path, **changes):
        path.write_text(json.dumps(json.loads(path.read_text()) | changes))

    def test_prospective_checks_the_record_and_tries_the_shipment_on_a_ledger_copy_in_both_jobs(self):
        for mode in gates.JOBS:
            with self.subTest(mode=mode):
                root = self.evidence()
                printed = self.run_gate('prospective', root, mode)
                self.assertIn(f'RELEASE_PROSPECTIVE_RECORD_PASS {self.head} chrome_build={self.build}', printed)
                self.assertIn('RELEASE_CHROME_SHIPMENT_TRIAL_PASS {"commit":"' + self.head, printed)
                receipt = json.loads((root / 'release-prospective.json').read_text())
                self.assertEqual((receipt['status'], receipt['mode'], receipt['ledger_outcome']), ('passed', mode, 'record_build: recorded'))
                self.assertEqual({key: receipt['shipment'][key] for key in ('commit', 'build')},
                                 dict(commit=self.head, build=self.build))
                record = receipt['record']
                self.assertEqual(record['control'], dict(source_revision=self.head, chrome_build=self.build))
                self.assertEqual([row['path'] for row in record['source_trees']], list(IMAGE_SOURCES_29))
                self.assertEqual((record['tag'], record['daily_wheel']), ('30-' + self.head, True))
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
            'release job of their mode': (dict(), dict(), dict(GITHUB_JOB='release-publish')),
            'unauthorized current release dispatch': (dict(), dict(), dict(GITHUB_REF='refs/tags/' + CURRENT_BRANCH)),
            'records name github.com': (dict(), dict(), dict(GITHUB_SERVER_URL='https://example.invalid')),
            'not the run source revision': (dict(), dict(), dict(GITHUB_SHA=other)),
            'not from the run source revision': (dict(source_revision=other), dict(), dict()),
            'no checked Chrome build': (dict(chrome_build='unreviewed'), dict(), dict()),
            'incomplete Control manifest': (dict(wheels=[]), dict(), dict()),
            'refused the release Chrome shipment': (dict(chrome_build='c' * 64), dict(), dict()),
            'image diff did not pass': (dict(), dict(status='stopped'), dict()),
            'left differences': (dict(), dict(unexplained_count=1), dict()),
            'another release than the pinned predecessor': (dict(), dict(previous_source=other), dict()),
            'names another base': (dict(), dict(pinned_base='ghcr.io/example/base@sha256:' + '0' * 64), dict()),
        }
        for message, (control, diff, environment) in cases.items():
            with self.subTest(near_miss=message):
                root = self.evidence(control, diff)
                with self.assertRaisesRegex(AssertionError, message):
                    self.run_gate('prospective', root, **environment)
                self.assertFalse((root / 'release-prospective.json').exists())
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
        self.run_gate('prospective', root, 'publish')
        self.published(root)
        printed = self.run_gate('record', root, 'publish')
        release = json.loads((root / 'release.json').read_text())
        self.assertEqual(list(release), list(gates.ORDER))
        self.assertEqual(release['control'], dict(source_revision=self.head, chrome_build=self.build))
        self.assertEqual(release['source_trees'], [dict(tree=subprocess.check_output(
            ['git', 'rev-parse', f'{self.head}:{path}'], text=True).strip(), path=path) for path in IMAGE_SOURCES_29])
        self.assertIs(release['daily_wheel'], True)
        self.assertIn('RELEASE_RECORD ' + release['reference'], printed)
        shipment = json.loads((root / 'chrome-shipment.json').read_text())
        self.assertEqual({key: shipment['row'][key] for key in ('commit', 'build')}, dict(commit=self.head, build=self.build))
        self.assertEqual(shipment['outcome'], 'record_build: recorded')
        ledger = json.loads((root / 'chrome-builds.json').read_text())
        self.assertIn(shipment['row'], ledger['builds'])
        record_build_module().validate(ledger)

    def test_record_near_misses_stop_after_the_upload_without_a_shipment_row(self):
        other = 'ghcr.io/ares-empire/aresos@sha256:' + '39' * 32
        cases = {
            'unauthorized current release dispatch': (dict(), dict(mode='dry-run')),
            'signature identity differs': (dict(signature=dict(method='cosign keyless', issuer=gates.ISSUER,
                                                               identity=current_release.identity().replace('375', '376'))), dict()),
            'another digest than the upload': (dict(reference=other), dict()),
            'record tag differs': (dict(tag='30-unrelated'), dict()),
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
                    self.run_gate('record', root, options.get('mode', 'publish'))
                self.assertFalse((root / 'chrome-builds.json').exists())
        root = self.evidence()
        self.published(root)
        (root / 'chrome-builds.json').write_text('{"format":1,"builds":[]}\n')
        with self.assertRaisesRegex(AssertionError, 'shipment ledger exists already'):
            self.run_gate('record', root, 'publish')
    def test_the_candidate_keeps_the_published_record_and_image_sources(self):
        root = self.evidence()
        self.published(root)
        self.run_gate('record', root, 'publish')
        artifact = root / 'release.json'
        record = json.loads(artifact.read_bytes())
        head = 'f' * 40
        run = dict(id=29, head_branch=CURRENT_BRANCH, head_sha=self.head, path=PATH, event='workflow_dispatch',
                   display_title=CAPS['titles']['publish'], status='completed', conclusion='success', run_attempt=1)
        job = CurrentLedgerTest.job(PUBLISH_JOB, guard.PUBLISH_STEP, self.head)
        trees = {row['path']: row['tree'] for row in record['source_trees']}
        env = self.environment('publish', GITHUB_SHA=head, REHEARSAL_MODE='release-qualify')
        ledger = (root / 'chrome-builds.json').read_bytes()
        original_bytes = pathlib.Path.read_bytes

        for case in ('exact', 'other artifact', 'rerun', 'skipped publish', 'different source',
                     'different tree', 'different ledger', 'different ledger mode', 'image change'):
            def read_bytes(path):
                if path == pathlib.Path('.work/release-publish/release.json'):
                    return original_bytes(artifact) + (b' ' if case == 'other artifact' else b'')
                if path == pathlib.Path('.work/release-publish/chrome-builds.json'):
                    return ledger
                return original_bytes(path)

            def output(argv, **kwargs):
                if argv == ['git', 'rev-parse', '--is-shallow-repository']:
                    return b'false\n'
                if argv == ['git', 'show', head + ':control/chrome/builds.json']:
                    return ledger + (b' ' if case == 'different ledger' else b'')
                if argv == ['git', 'ls-tree', head, '--', 'control/chrome/builds.json']:
                    mode = '100755' if case == 'different ledger mode' else '100644'
                    return f'{mode} blob {"a" * 40}\tcontrol/chrome/builds.json\n'
                if argv[:2] == ['git', 'diff']:
                    return ('os/build.sh' if case == 'image change' else 'control/chrome/builds.json') + '\n'
                if argv == ['git', 'rev-parse', 'HEAD']:
                    return head + '\n'
                self.assertEqual(argv[:2], ['git', 'rev-parse'])
                tree = trees[argv[2].removeprefix(self.head + ':')]
                return ('0' * 40 if case == 'different tree' else tree) + '\n'

            run_row = run | ({'run_attempt': 2} if case == 'rerun' else
                             {'head_sha': head} if case == 'different source' else {})
            job_row = job | ({'steps': [job['steps'][0] | {'conclusion': 'skipped'}]} if case == 'skipped publish' else {})
            api = {'actions/runs/29': run_row, 'actions/runs/29/attempts/1/jobs?per_page=100': dict(total_count=1, jobs=[job_row])}
            stopped = SystemExit if case == 'exact' else AssertionError
            with self.subTest(case=case), patch.dict(os.environ, env, clear=True), \
                    patch.object(current_release, 'candidate_path', return_value=artifact), \
                    patch.object(pathlib.Path, 'read_bytes', read_bytes), patch.object(guard, 'api', side_effect=api.__getitem__), \
                    patch.object(subprocess, 'check_output', side_effect=output), patch.object(subprocess, 'run'), \
                    patch.object(sys, 'argv', ['verify_release.py', '29']), contextlib.redirect_stdout(io.StringIO()), \
                    self.assertRaises(stopped) as result:
                runpy.run_path('os/ci/verify_release.py', run_name='__main__')
            if case == 'exact':
                self.assertEqual(result.exception.code, 0)


def world(branch=CURRENT_BRANCH, **changes):
    return inputs() | {'github.ref_name': branch, 'github.sha': SHA} | changes


def selected(context):
    return {name: job['permissions'] for name, job in JOBS.items() if workflow_expression(job['if'], context)}


class CurrentSelectorsTest(unittest.TestCase):
    def test_dispatch_table_and_permissions(self):
        checks = {'regressions': READ, 'model': {'contents': 'read'}}
        builds = {'check-build': READ}
        rehearsal = {'rehearsal': READ}
        lanes = [
            ({}, {}, {}),
            ({'inputs.release': True}, {AUTH: READ}, {}),
            ({'inputs.dry_run': True}, {DRY_JOB: READ}, {}),
            ({'inputs.checks_only': True}, {'checks-authorize': READ}, checks),
            ({'inputs.checks_only': True, 'inputs.full_model': True}, {'checks-authorize': READ}, checks),
            ({'inputs.full_model': True}, {}, {}),
            ({'inputs.probe_run': '1'}, {}, {}),
            ({'inputs.bench_script': 'reviews/example/bench/test.json'}, {}, {}),
        ]
        for mode in ('resolve', 'build', 'deskflow'):
            lanes.append(({'inputs.check_build': mode}, builds, builds))
        for mode in ('resolve-deskflow-stable', 'control', 'bench'):
            lanes.append(({'inputs.check_build': mode}, {}, builds))
        for mode in ('package-store', 'mod-store'):
            lanes.append(({'inputs.check_build': mode}, {}, {mode: {'contents': 'read', 'packages': 'write'}}))
        lanes.append(({'inputs.check_build': 'toolchain-cache'}, {}, {'toolchain-cache': {'contents': 'read', 'actions': 'read'}}))
        for mode in current_release.WALK_MODES:
            lanes.append(({'inputs.rehearsal': mode}, {WALK_JOB: READ}, {}))
        for mode in ('inspect', 'fixture', 'probe', 'part-b'):
            lanes.append(({'inputs.rehearsal': mode}, {}, rehearsal))
        dispatch = WORKFLOW['on']['workflow_dispatch']['inputs']
        for field in ('check_build', 'rehearsal'):
            self.assertEqual(set(dispatch[field]['options']) - {''},
                             {flags['inputs.' + field] for flags, _, _ in lanes if 'inputs.' + field in flags})
        self.assertEqual(set(dispatch), {key[7:] for flags, _, _ in lanes for key in flags})
        for flags, current, other in lanes:
            for branch, expected in ((CURRENT_BRANCH, current), ('main', other), (CURRENT_BRANCH + '-other', other)):
                with self.subTest(branch=branch, flags=flags):
                    self.assertEqual(selected(world(branch, **flags)), expected)
            self.assertEqual(selected(world(**(flags | {'github.ref': 'refs/tags/' + CURRENT_BRANCH}))), {})
            self.assertEqual(selected(world(**(flags | {'github.event_name': 'push'}))), {})
            self.assertEqual(selected(world(**(flags | {'github.repository': 'fixture/AresOS'}))), {})
        for job, permission in ((PUBLISH_JOB, WRITE), ('package-store', {'contents': 'read', 'packages': 'write'}),
                                ('mod-store', {'contents': 'read', 'packages': 'write'})):
            self.assertEqual(JOBS[job]['permissions'], permission)
        self.assertEqual({name for name, job in JOBS.items() if 'write' in job['permissions'].values()},
                         {PUBLISH_JOB, 'package-store', 'mod-store'})

    def test_retired_inputs_jobs_and_modes_are_absent(self):
        dispatch = WORKFLOW['on']['workflow_dispatch']['inputs']
        self.assertFalse(set(dispatch) & {'release_13', 'release_27', 'release_28', 'dry_run_28', 'release_29',
                                         'dry_run_29', 'switch_from_run'})
        retired = {'keyboard', 'owner-tools', 'update', 'reorder-probe', 'ways-back', 'tools-local',
                   'release-28', 'release-29', 'release-29-baseline'}
        self.assertFalse(retired.intersection(dispatch['rehearsal']['options']))
        self.assertFalse(set(JOBS) & {'image', 'release-27', 'release-28', 'release-28-dry-run', 'switch'})
        for branch in ('pkg/13-keyboard-layout', 'pkg/27-first-update-release', 'pkg/42-release-28', BRANCH):
            with self.subTest(branch=branch):
                self.assertEqual(selected(world(branch, **{'inputs.release': True})), {})
                self.assertEqual(selected(world(branch, **{'inputs.dry_run': True})), {})
                for mode in retired:
                    self.assertEqual(selected(world(branch, **{'inputs.rehearsal': mode})), {})

    def test_publish_requires_exact_selector_and_successful_read_only_authorization(self):
        self.assertEqual(JOBS[PUBLISH_JOB]['needs'], AUTH)
        self.assertEqual(JOBS[PUBLISH_JOB]['if'], JOBS[AUTH]['if'] + f" && needs.{AUTH}.result == 'success'")
        legit = {'inputs.release': True}
        for status in ('success', 'failure', 'cancelled', 'skipped'):
            context = world(**legit, **{f'needs.{AUTH}.result': status})
            self.assertEqual(selected(context), {AUTH: READ} | ({PUBLISH_JOB: WRITE} if status == 'success' else {}))
            self.assertEqual(selected(context | {'github.run_attempt': '2'}), {})
        dispatch = WORKFLOW['on']['workflow_dispatch']['inputs']
        for field, definition in dispatch.items():
            if field == 'release':
                continue
            values = {'boolean': [True], 'string': ['1'], 'choice': definition.get('options', [])[1:]}[definition['type']]
            for value in values:
                with self.subTest(field=field, value=value):
                    context = world(**(legit | {'inputs.' + field: value, f'needs.{AUTH}.result': 'success'}))
                    self.assertEqual(selected(context), {})
                    self.assertEqual(run_name(context), CAPS['titles']['publish'])
        self.assertEqual(JOBS[AUTH]['steps'][0]['with'], {'fetch-depth': '0', 'persist-credentials': 'false'})
        self.assertEqual(JOBS[AUTH]['steps'][1]['run'], 'python3 os/ci/rehearsal_guard.py ci 185')

    def test_every_current_branch_literal_agrees_with_the_definition_and_has_one_queue(self):
        paths = (PATH, '.github/workflows/tool-mirror.yml')
        historical = {ledger['branch'] for package, ledger in guard.PACKAGES.items() if package != PACKAGE}
        literals = [name for path in paths for name in re.findall(
            r"'(?:refs/heads/)?(pkg/\d+-release-\d+)'", (ROOT / path).read_text()) if name not in historical]
        self.assertEqual(len(literals), 20)
        self.assertEqual(set(literals), {CURRENT_BRANCH})
        self.assertEqual(workflow_text(WORKFLOW['env']['REHEARSAL_PACKAGE'], world()), PACKAGE)
        self.assertNotEqual(workflow_text(WORKFLOW['env']['REHEARSAL_PACKAGE'],
                                         world(**{'github.ref': 'refs/tags/' + CURRENT_BRANCH})), PACKAGE)
        for option in WORKFLOW['on']['workflow_dispatch']['inputs']['check_build']['options']:
            context = world(**{'inputs.check_build': option})
            self.assertEqual(workflow_text(WORKFLOW['concurrency']['group'], context), 'os-image-' + CURRENT_REF)
        self.assertEqual(WORKFLOW['concurrency']['cancel-in-progress'], 'false')
        renewal = yaml.load((ROOT / paths[1]).read_text(), Loader=yaml.BaseLoader)['jobs']['renew']
        self.assertFalse(workflow_expression(renewal['if'], world()))

    def test_read_only_builds_and_checks_have_their_own_title_reservation_and_job_bound(self):
        build = JOBS['check-build']
        for mode, bound in (('resolve', 120), ('build', 120), ('deskflow', 150)):
            context = world(**{'inputs.check_build': mode})
            self.assertEqual(run_name(context), CAPS['titles'][mode])
            self.assertEqual(workflow_text(build['timeout-minutes'], context), str(bound))
            self.assertEqual(workflow_text(build['steps'][1]['run'], context), 'python3 os/ci/rehearsal_guard.py ci ' + str(bound))
            self.assertEqual(workflow_text(build['steps'][1]['env'][STEP_ENV], context), mode)
            self.assertEqual(CAPS['job_bounds'][build['name']][mode], bound)
            self.assertEqual(CAPS['reservations'][mode], bound)
        bounds = [int(JOBS[name]['timeout-minutes']) for name in ('checks-authorize', 'regressions', 'model')]
        self.assertEqual(bounds, [5, 90, 60])
        self.assertEqual(CAPS['job_bounds'][JOBS['model']['name']], 60)
        self.assertEqual(CAPS['reservations']['checks'], sum(bounds))
        self.assertIn('python3 os/ci/rehearsal_guard.py ci 155', [step.get('run') for step in JOBS['checks-authorize']['steps']])
        for name in ('regressions', 'model'):
            self.assertEqual(JOBS[name]['needs'], 'checks-authorize')
        allowed = world(**{'inputs.checks_only': True, 'needs.checks-authorize.result': 'success'})
        self.assertEqual(set(selected(allowed)), {'regressions', 'model', 'checks-authorize'})
        self.assertEqual(run_name(allowed), CAPS['titles']['checks'])
        self.assertEqual(int(JOBS[DRY_JOB]['timeout-minutes']), CAPS['reservations']['dry-run'])
        self.assertEqual(sum(int(JOBS[j]['timeout-minutes']) for j in (AUTH, PUBLISH_JOB)), CAPS['reservations']['publish'])

    def test_walk_driver_failure_is_early_and_qualification_fetches_the_exact_artifact(self):
        for mode in current_release.WALK_MODES:
            context = world(**{'inputs.rehearsal': mode})
            self.assertEqual(run_name(context), CAPS['titles'][mode])
            self.assertEqual(workflow_text(JOBS[WALK_JOB]['name'], context), current_release.WALK_JOBS[mode])
            subprocess.run([sys.executable, '-B', 'os/ci/current_release.py', 'walk-ready', mode], cwd=ROOT,
                           check=True, timeout=5)
            driver = 'BASELINE_DRIVER' if mode == 'release-baseline' else 'WALK_DRIVER'
            with patch.object(current_release, driver, 'release_walk_that_is_missing'):
                with self.assertRaisesRegex(SystemExit, mode + ' has no driver yet'):
                    current_release.require_walk(mode)
        job = JOBS[WALK_JOB]
        steps = job['steps']
        self.assertIn('walk-ready', steps[1]['run'])
        self.assertIn('rehearsal_guard.py ci 345', steps[2]['run'])
        download, = [step for step in steps if step.get('uses', '').startswith('actions/download-artifact@')]
        verify, = [step for step in steps if 'verify_release.py' in step.get('run', '')]
        walk, = [step for step in steps if step.get('name') == guard.WALK_STEP]
        self.assertEqual(download['if'], verify['if'])
        self.assertEqual(download['if'], "inputs.rehearsal == 'release-qualify'")
        self.assertEqual(download['with']['name'], 'os-image-evidence')
        self.assertEqual(download['with']['run-id'], verify['env']['RELEASE_RUN'])
        self.assertLess(steps.index(download), steps.index(verify))
        self.assertLess(steps.index(verify), steps.index(walk))
        self.assertIn('python3 os/ci/owner_vm.py "$REHEARSAL_MODE"', walk['run'])


class CurrentJobsTest(unittest.TestCase):
    def test_checks_checkout_does_not_persist_credentials(self):
        for name in ('regressions', 'model'):
            with self.subTest(job=name):
                checkout, = [step for step in JOBS[name]['steps']
                             if step.get('uses', '').startswith('actions/checkout@')]
                self.assertEqual(checkout['with'], {'fetch-depth': '0', 'persist-credentials': 'false'})

    def test_shared_steps_keep_gates_in_order_and_tokens_scoped(self):
        publish, dry = JOBS[PUBLISH_JOB]['steps'], JOBS[DRY_JOB]['steps']
        def common(steps):
            return [json.dumps(step, sort_keys=True).replace('"publish"', '"mode"').replace('"dry-run"', '"mode"')
                    for step in steps if 'rehearsal_guard.py ci' not in step.get('run', '')
                    and 'publish.sh' not in step.get('run', '') and 'release_gates.py record' not in step.get('run', '')
                    and 'upload-artifact@' not in step.get('uses', '')]
        self.assertEqual(common(publish), common(dry))
        order = ('build_tools.py ready', 'cosign verify --key', 'build_tools.py resolve',
                 'pull-package-store.sh', 'pull-mod-store.sh', 'check-build.sh build', 'release_gates.py guardian',
                 'Unlocked image account', 'registry_auth.py create', 'build_tools.py launch', 'registry_auth.py cleanup',
                 'release_gates.py prospective')
        for name, steps in ((PUBLISH_JOB, publish), (DRY_JOB, dry)):
            with self.subTest(job=name):
                indices = []
                for needle in order:
                    index, = [i for i, step in enumerate(steps) if needle in step.get('run', '')]
                    indices.append(index)
                    self.assertNotIn('continue-on-error', steps[index])
                    if 'cleanup' in needle:
                        self.assertEqual(steps[index]['if'], 'always()')
                    else:
                        self.assertNotIn('if', steps[index])
                self.assertEqual(indices, sorted(indices))
                for step in steps:
                    run, env = step.get('run', ''), step.get('env', {})
                    if 'GH_TOKEN' in env:
                        self.assertEqual(env['GH_TOKEN'], '${{ secrets.GITHUB_TOKEN }}')
                        self.assertTrue(any(token_step in run for token_step in ('rehearsal_guard.py', 'toolchain_mirror.py',
                            'pull-package-store.sh', 'pull-mod-store.sh', 'registry_auth.py create', 'publish.sh')), run)
                    if 'check-build.sh build' in run or 'build_tools.py launch' in run:
                        self.assertNotIn('GH_TOKEN', env)
                        self.assertIn('env -u ACTIONS_ID_TOKEN_REQUEST_URL -u ACTIONS_ID_TOKEN_REQUEST_TOKEN', run)
                    if 'release_gates.py prospective' in run or 'release_gates.py record' in run:
                        self.assertEqual(set(env), {STEP_ENV})
                        self.assertTrue(run.startswith('env -u GH_TOKEN -u ACTIONS_ID_TOKEN_REQUEST_URL -u ACTIONS_ID_TOKEN_REQUEST_TOKEN '))
                self.assertNotIn('GHCR_READ_TOKEN', json.dumps(steps))
                self.assertEqual(steps[0]['with'], {'fetch-depth': '0', 'persist-credentials': 'false'})
        self.assertEqual({name for name, job in JOBS.items()
                          if any('publish.sh' in step.get('run', '') for step in job['steps'])}, {PUBLISH_JOB})
        text = (ROOT / 'os/ci/publish.sh').read_text()
        positions = [text.index(part) for part in ('publish-number', 'rehearsal_guard.py publish-ci 0',
            'jq -r .status evidence/image-diff/result.json', 'env -u GH_TOKEN -u ACTIONS_ID_TOKEN_REQUEST_URL -u ACTIONS_ID_TOKEN_REQUEST_TOKEN',
            'release_gates.py prospective evidence', 'podman login', 'skopeo inspect', '/git/ref/', 'skopeo copy', 'cosign sign --yes')]
        self.assertEqual(positions, sorted(positions))
        self.assertNotIn('release_gates.py record', text)
        self.assertIn('Refusing to overwrite an immutable release tag', text)
        self.assertIn('manifest unknown|name unknown', text)

    def test_publish_evidence_is_retained_for_qualification(self):
        steps = JOBS[PUBLISH_JOB]['steps']
        prospective, upload, record, bounds, artifact = (
            next(step for step in steps if needle in step.get(field, ''))
            for field, needle in (('run', 'release_gates.py prospective'), ('run', 'publish.sh'),
                                  ('run', 'release_gates.py record'), ('id', 'evidence'), ('uses', 'upload-artifact@')))
        order = [steps.index(step) for step in (prospective, upload, record, bounds, artifact)]
        self.assertEqual(order, sorted(order))
        self.assertEqual(upload['name'], guard.PUBLISH_STEP)
        for step in (upload, record):
            self.assertNotIn('if', step)
            self.assertNotIn('continue-on-error', step)
        self.assertEqual(artifact['if'], "always() && steps.evidence.outputs.safe == 'true'")
        self.assertEqual(artifact['with'], {'name': 'os-image-evidence', 'path': 'evidence/',
                                          'retention-days': '30', 'if-no-files-found': 'error'})

    def test_walk_retains_only_after_its_own_passing_receipt(self):
        steps = JOBS[WALK_JOB]['steps']
        walk, = [s for s in steps if s.get('name') == guard.WALK_STEP]
        check, = [s for s in steps if '/release-receipt/' in s.get('run', '')]
        upload, = [s for s in steps if s.get('with', {}).get('path') == 'evidence/release-receipt/']
        self.assertLess(steps.index(walk), steps.index(check))
        self.assertLess(steps.index(check), steps.index(upload))
        for step in (check, upload):
            self.assertNotIn('if', step)
            self.assertNotIn('continue-on-error', step)
        self.assertEqual(check['env'], {STEP_ENV: '${{ inputs.rehearsal }}'})
        self.assertEqual(upload['with'], {'name': '${{ inputs.rehearsal }}-receipt', 'path': 'evidence/release-receipt/',
                                         'retention-days': '30', 'if-no-files-found': 'error'})
        diagnostics, = [s for s in steps if s.get('with', {}).get('name') == '${{ inputs.rehearsal }}-evidence']
        self.assertEqual(diagnostics['with']['path'].splitlines(), ['evidence/', '!evidence/release-receipt/**'])
        with tempfile.TemporaryDirectory() as work:
            receipt = pathlib.Path(work) / 'evidence/release-receipt'
            receipt.mkdir(parents=True)
            identity = dict(status='passed', commit=SHA, run_id='17', attempt='1')
            (receipt / 'unrelated.json').write_text(json.dumps(identity))
            for mode in current_release.WALK_MODES:
                with self.subTest(mode=mode):
                    env = dict(PATH=os.environ['PATH'], REHEARSAL_PACKAGE=PACKAGE, REHEARSAL_MODE=mode,
                               GITHUB_SHA=SHA, GITHUB_RUN_ID='17', GITHUB_RUN_ATTEMPT='1')

                    def passes():
                        result = subprocess.run(['bash', '-c', check['run']], cwd=work, capture_output=True,
                                                timeout=5, env=env)
                        return result.returncode == 0

                    self.assertFalse(passes())
                    named = receipt / (mode + '.json')
                    valid = identity if mode == 'release-baseline' else dict(identity, mode=mode)
                    for bad in (dict(status='failed'), dict(mode='other'), dict(commit='b' * 40),
                                dict(run_id='18'), dict(attempt='2')):
                        named.write_text(json.dumps(valid | bad))
                        self.assertFalse(passes(), bad)
                    named.write_text(json.dumps(valid))
                    if mode == 'release-qualify':
                        self.assertFalse(passes())
                        (receipt / (PACKAGE + '-bound-sources.json')).write_text('{}')
                    self.assertTrue(passes())

    def test_store_pulls_and_walk_preflight_are_the_only_steps_given_registry_tokens_for_their_work(self):
        for job in (PUBLISH_JOB, DRY_JOB):
            steps = JOBS[job]['steps']
            for name in ('pull-package-store.sh', 'pull-mod-store.sh'):
                step, = [step for step in steps if name in step.get('run', '')]
                self.assertEqual(step['env'], {'GH_TOKEN': '${{ secrets.GITHUB_TOKEN }}'})
                self.assertEqual(step['run'], 'bash os/ci/' + name)
        steps = JOBS[WALK_JOB]['steps']
        tokens = [step['name'] for step in steps if 'GH_TOKEN' in step.get('env', {})]
        self.assertEqual(tokens, ['Authorize the walk (qualification also requires same-head checks and full model)',
                                  'Verify the recorded publish before the qualifying walk',
                                  'Fetch the signed tool mirror (never fails the job)',
                                  'Verify job-token reads and exact private signatures', guard.WALK_STEP])
        self.assertEqual(JOBS[WALK_JOB]['permissions'], READ)

    def test_mode_environment_matches_the_current_gate(self):
        for name, mode in ((PUBLISH_JOB, 'publish'), (DRY_JOB, 'dry-run')):
            for step in JOBS[name]['steps']:
                env = step.get('env', {})
                if STEP_ENV not in env:
                    continue
                actual = dict(GITHUB_ACTIONS='true', GITHUB_EVENT_NAME='workflow_dispatch',
                              GITHUB_REPOSITORY=guard.REPOSITORY, GITHUB_REF_NAME=CURRENT_BRANCH,
                              GITHUB_REF=CURRENT_REF, GITHUB_SHA=SHA, GITHUB_RUN_ID='29',
                              GITHUB_SERVER_URL='https://github.com', GITHUB_JOB=name, REHEARSAL_PACKAGE=PACKAGE)
                with self.subTest(step=step['name']), patch.dict(os.environ, actual | env, clear=True):
                    self.assertEqual(gates.require_job(), (mode, SHA))




def fixture_caps():
    return dict(minute_cap=12000, full_cap=0, part_b_cap=0,
                dispatch_caps=dict.fromkeys(CAPS['reservations'], 3) | {'publish': 0},
                publish_cap=0, reviewed_cut=None)


class CurrentLedgerTest(unittest.TestCase):
    def setUp(self):
        self.runs = []
        self.jobs = {}
        self.addCleanup(guard.configure, '11c')
        self.enterContext(patch.dict(CAPS, fixture_caps()))

    def row(self, run_id, kind, sha=SHA, **changes):
        return dict(id=run_id, head_branch=CURRENT_BRANCH, head_sha=sha, path=PATH, event='workflow_dispatch',
                    display_title=CAPS['titles'][kind], created_at='2026-12-03T00:00:00Z',
                    status='completed', conclusion='success', run_attempt=1) | changes

    @staticmethod
    def job(name, step, sha=SHA):
        return dict(name=name, head_sha=sha, status='completed', conclusion='success', run_attempt=1,
                    started_at='2026-12-03T00:01:00Z', completed_at='2026-12-03T00:02:00Z',
                    steps=[dict(name=step, status='completed', conclusion='success')])

    def checks(self, sha=SHA):
        self.runs.append(self.row(1, 'checks', sha))
        self.jobs[1] = [self.job(guard.REGRESSIONS_JOB, guard.REGRESSIONS_STEP, sha),
                        self.job(guard.MODEL_JOB, guard.MODEL_STEP, sha)]

    def api(self, path):
        if path == guard.RUN_HISTORY_PATH:
            return dict(workflow_runs=self.runs, history=dict(complete=True, total_count=len(self.runs),
                        ids_count=len(self.runs), run_ids=[run['id'] for run in self.runs]))
        _, _, run_id, *jobs = path.split('/')
        if jobs:
            self.assertIn('/'.join(jobs), ('jobs?per_page=100', 'attempts/1/jobs?per_page=100'))
            rows = self.jobs.get(int(run_id), [])
            return dict(total_count=len(rows), jobs=rows)
        return next(run for run in self.runs if run['id'] == int(run_id))

    def authorize(self, kind, command='ci', event=None, reserve=None, **changes):
        with tempfile.TemporaryDirectory() as work, contextlib.chdir(work):
            event_path = pathlib.Path('event.json')
            event_path.write_text(json.dumps({'inputs': {'release': 'true'} if event is None else event}))
            env = dict(REHEARSAL_PACKAGE=PACKAGE, GITHUB_ACTIONS='true', GITHUB_EVENT_NAME='workflow_dispatch',
                GITHUB_REPOSITORY=guard.REPOSITORY, GITHUB_REF=CURRENT_REF, GITHUB_REF_NAME=CURRENT_BRANCH,
                GITHUB_JOB=AUTH if command == 'ci' else PUBLISH_JOB, GITHUB_EVENT_PATH=str(event_path),
                GITHUB_SHA=SHA, GITHUB_RUN_ID='50', GITHUB_RUN_ATTEMPT='1', REHEARSAL_MODE=kind) | changes
            reservation = CAPS['reservations'][kind] if command == 'ci' else 0
            self.runs.append(self.row(50, kind, status='in_progress', conclusion=None))
            try:
                with patch.dict(os.environ, env, clear=True), patch.object(guard, 'api', side_effect=self.api), \
                        patch.object(sys, 'argv', ['rehearsal_guard.py', command, str(reservation if reserve is None else reserve)]), \
                        contextlib.redirect_stdout(io.StringIO()):
                    guard.main()
                return json.loads(pathlib.Path('evidence/release-dispatch-authorization.json').read_text())
            finally:
                self.runs.pop()

    def test_decision_two_caps_and_no_second_dispatch_ceiling(self):
        self.checks()
        for kind, cap in CAPS['dispatch_caps'].items():
            if kind == 'publish':
                continue
            with self.subTest(kind=kind):
                count = cap - (1 if kind == 'checks' else 0)
                additional = [self.row(i + 100, kind, conclusion='failure') for i in range(count)]
                self.runs.extend(additional[:-1])
                self.assertEqual(self.authorize(kind)['dispatch_counts'][kind], cap)
                self.runs.extend(additional[-1:])
                with self.assertRaisesRegex(AssertionError, kind + ' dispatch allowance exhausted'):
                    self.authorize(kind)
                del self.runs[1:]

    def test_publish_checks_both_caps_at_authorization_and_again_before_upload(self):
        for command, (dispatch_cap, publish_cap) in itertools.product(('ci', 'publish-ci'),
                ((0, 0), (0, 1), (1, 0), (1, 1))):
            with self.subTest(command=command, caps=(dispatch_cap, publish_cap)), \
                    patch.dict(CAPS, publish_cap=publish_cap), patch.dict(CAPS['dispatch_caps'], publish=dispatch_cap), \
                    patch.object(guard, 'verify_cut', return_value={'status': 'passed'}) as cut:
                if dispatch_cap and publish_cap:
                    self.assertEqual(self.authorize('publish', command)['cut_checks'], {'status': 'passed'})
                    cut.assert_called_once()
                else:
                    with self.assertRaisesRegex(AssertionError, 'dispatch allowance exhausted|allows no publish'):
                        self.authorize('publish', command)
                    cut.assert_not_called()

    def test_publish_refuses_wrong_context_collision_second_dispatch_active_run_and_rerun(self):
        with patch.dict(CAPS, publish_cap=1), patch.dict(CAPS['dispatch_caps'], publish=1), \
                patch.object(guard, 'verify_cut') as cut:
            cases = (
                dict(GITHUB_REF='refs/heads/main'), dict(GITHUB_REF='refs/tags/' + CURRENT_BRANCH),
                dict(GITHUB_REF=CURRENT_REF.upper()), dict(GITHUB_REPOSITORY='fixture/AresOS'),
                dict(GITHUB_EVENT_NAME='push'), dict(GITHUB_JOB=DRY_JOB), dict(GITHUB_RUN_ATTEMPT='2'),
                dict(event={'release': 'true', 'bench_script': 'some-script'}),
                dict(event={'release': 'true', 'dry_run': 'true'}),
                dict(event={'release': 'true', 'new_input': '1'}),
            )
            for changed in cases:
                with self.subTest(changed=changed), self.assertRaises(AssertionError):
                    self.authorize('publish', **changed)
            for prior, reason in ((self.row(1, 'checks', status='queued'), 'Another branch workflow'),
                                  (self.row(1, 'checks', run_attempt=2), 'rerun'),
                                  (self.row(1, 'publish', conclusion='failure'), 'dispatch allowance exhausted')):
                self.runs[:] = [prior]
                with self.assertRaisesRegex(AssertionError, reason):
                    self.authorize('publish')
            self.jobs[1] = [self.job(PUBLISH_JOB, guard.PUBLISH_STEP)]
            with patch.dict(CAPS['dispatch_caps'], publish=2), self.assertRaisesRegex(AssertionError, 'prior attempt reached'):
                self.authorize('publish')
            cut.assert_not_called()

    def test_only_qualify_requires_green_same_head_regressions_and_model(self):
        for mode in ('release-baseline', 'release-trial'):
            self.assertNotIn('model', self.authorize(mode))
        with self.assertRaisesRegex(AssertionError, 'same-head'):
            self.authorize('release-qualify')
        self.checks()
        self.assertEqual(self.authorize('release-qualify')['model']['run'], 1)
        for job in self.jobs[1]:
            with patch.dict(job['steps'][0], conclusion='skipped'), self.assertRaisesRegex(AssertionError, 'same-head'):
                self.authorize('release-qualify')
            with patch.dict(job, head_sha='b' * 40), self.assertRaisesRegex(AssertionError, 'same-head'):
                self.authorize('release-qualify')

    def test_acceptance_rechecks_both_runs_and_writes_only_complete_proof(self):
        self.checks()
        kind = 'release-qualify'
        self.runs.append(self.row(2, kind))
        self.jobs[2] = [self.job(current_release.WALK_JOBS[kind], guard.WALK_STEP)]
        with tempfile.TemporaryDirectory() as work, patch.object(guard, 'api', side_effect=self.api) as api:
            output = pathlib.Path(work) / 'acceptance.json'
            for row in (self.runs[0], self.runs[1], *self.jobs[1], *self.jobs[2],
                        *(job['steps'][0] for job in self.jobs[1] + self.jobs[2])):
                for field, value in (('head_sha', 'b' * 40), ('status', 'in_progress'), ('conclusion', 'skipped'),
                                     ('conclusion', 'failure'), ('run_attempt', 2)):
                    if field not in row:
                        continue
                    with self.subTest(row=row.get('name', row.get('id')), field=field, value=value), \
                            patch.dict(row, {field: value}), self.assertRaises(AssertionError):
                        guard.record_acceptance(SHA, 2, 1, output)
                    self.assertFalse(output.exists())
            with patch.dict(self.jobs, {1: self.jobs[1][:1]}), self.assertRaisesRegex(AssertionError, 'missing'):
                guard.record_acceptance(SHA, 2, 1, output)
            self.assertFalse(output.exists())
            for run in self.runs:
                endpoint = f"actions/runs/{run['id']}"
                with self.subTest(rerun=run['id']):
                    def rerun(path):
                        response = self.api(path)
                        if path == endpoint and api.call_args_list.count(api.call_args) == 2:
                            return dict(response, run_attempt=2)
                        return response

                    api.reset_mock()
                    api.side_effect = rerun
                    with self.assertRaisesRegex(AssertionError, 'successful first attempt'):
                        guard.record_acceptance(SHA, 2, 1, output)
                    self.assertFalse(output.exists())
            api.reset_mock()
            api.side_effect = self.api
            proof = guard.record_acceptance(SHA, 2, 1, output)
            self.assertEqual([call.args[0] for call in api.call_args_list], [
                'actions/runs/2', 'actions/runs/2/attempts/1/jobs?per_page=100',
                'actions/runs/1', 'actions/runs/1/attempts/1/jobs?per_page=100',
                'actions/runs/2', 'actions/runs/1'])
            self.assertEqual(proof, json.loads(output.read_text()))
            self.assertEqual((proof['commit'], proof['qualification']['run'], proof['checks']['run']), (SHA, 2, 1))
            self.assertEqual(proof['checks']['model']['step'], guard.MODEL_STEP)
            with self.assertRaises(FileExistsError):
                guard.record_acceptance(SHA, 2, 1, output)

    def test_cut_compares_real_git_trees_and_only_accepts_its_checks(self):
        caps_path = pathlib.Path(CURRENT['caps_file'])
        closed = json.dumps(fixture_caps(), indent=2) + '\n'
        with tempfile.TemporaryDirectory() as work, contextlib.chdir(work), \
                patch.object(guard, 'api', side_effect=self.api):
            def git(*args):
                return subprocess.check_output(['git', *args], text=True, stderr=subprocess.PIPE).strip()

            git('init', '-q')
            git('config', 'user.name', 'Fixture')
            git('config', 'user.email', 'fixture@example.invalid')
            git('config', 'commit.gpgsign', 'false')
            git('config', 'core.filemode', 'true')
            caps_path.parent.mkdir(parents=True)
            caps_path.write_text(closed)

            def commit():
                git('add', '.')
                git('commit', '--no-verify', '--allow-empty', '-qm', 'Fixture')
                return git('rev-parse', 'HEAD')

            cut = commit()
            self.checks(cut)
            result = {'runs': [dict(kind='checks', run=1, sha=cut, conclusion='success')]}
            data = json.loads(closed)
            data['publish_cap'] = data['dispatch_caps']['publish'] = 1
            data['reviewed_cut'] = cut
            caps_path.write_text(json.dumps(data, indent=2) + '\n')
            published = commit()
            guard.configure(PACKAGE)
            with patch.dict(CAPS, reviewed_cut=cut):
                self.assertEqual(guard.verify_cut(result, published)['run'], 1)
                unrelated = git('commit-tree', 'HEAD^{tree}', '-m', 'Unrelated fixture')
                git('checkout', '--detach', unrelated)
                with self.assertRaisesRegex(AssertionError, 'not an ancestor'):
                    guard.verify_cut(result, unrelated)
                git('checkout', '--detach', published)
                caps_path.chmod(0o755)
                with self.assertRaisesRegex(AssertionError, 'caps file mode differs'):
                    guard.verify_cut(result, commit())
                git('checkout', '--detach', published)
                with patch.dict(self.jobs[1][1]['steps'][0], conclusion='skipped'), self.assertRaisesRegex(AssertionError, 'same-head'):
                    guard.verify_cut(result, published)
                caps_path.write_text(json.dumps(data, indent=4) + '\n')
                with self.assertRaisesRegex(AssertionError, 'checkout caps differ'):
                    guard.verify_cut(result, published)
                with self.assertRaisesRegex(AssertionError, 'only the two publish caps'):
                    guard.verify_cut(result, commit())
                data['dispatch_caps']['checks'] += 1
                caps_path.write_text(json.dumps(data, indent=2) + '\n')
                with self.assertRaisesRegex(AssertionError, 'only the two publish caps'):
                    guard.verify_cut(result, commit())
                pathlib.Path('another-file').write_text('drift')
                with self.assertRaisesRegex(AssertionError, 'outside its caps file'):
                    guard.verify_cut(result, commit())
            with patch.dict(CAPS, reviewed_cut=None), self.assertRaisesRegex(AssertionError, 'reviewed cut SHA'):
                guard.verify_cut(result, published)
            for field in ('publish_cap', 'dispatch_caps'):
                with self.subTest(cut_cap=field):
                    git('checkout', '--detach', cut)
                    caps = json.loads(closed)
                    if field == 'publish_cap':
                        caps[field] = 1
                    else:
                        caps[field]['publish'] = 1
                    caps_path.write_text(json.dumps(caps, indent=2) + '\n')
                    open_cut = commit()
                    self.runs.clear()
                    self.checks(open_cut)
                    result['runs'][0]['sha'] = open_cut
                    caps.update(publish_cap=1, reviewed_cut=open_cut)
                    caps['dispatch_caps']['publish'] = 1
                    caps_path.write_text(json.dumps(caps, indent=2) + '\n')
                    with patch.dict(CAPS, reviewed_cut=open_cut), self.assertRaisesRegex(AssertionError, 'caps closed'):
                        guard.verify_cut(result, commit())


class DefinitionTest(unittest.TestCase):
    def test_checked_in_caps_have_the_current_ledger_shape(self):
        caps = guard.current_caps((ROOT / CURRENT['caps_file']).read_bytes())
        self.assertEqual(caps.keys(), fixture_caps().keys())
        self.assertEqual(caps['dispatch_caps'].keys(), CAPS['reservations'].keys())

    def test_definition_fails_closed_on_missing_duplicate_extra_and_malformed_fields(self):
        with tempfile.TemporaryDirectory() as work:
            path = pathlib.Path(work) / 'release.json'
            for change in (None, {'package': True}, {'number': '30'}, {'branch': 'main'}, {'extra': 1},
                           {'previous_record': '../29.json'}, {'caps_file': 'wrong'}, {'previous_sha256': 'x' * 64}):
                with self.subTest(change=change):
                    path.write_text(json.dumps(CURRENT | change) if change else '{"number":30,"number":30}')
                    with self.assertRaises(ValueError):
                        current_release.load(path)
            path.write_text(json.dumps(CURRENT))
            self.assertEqual(current_release.load(path), CURRENT)
        self.assertEqual(current_release.previous()['tag'].split('-')[0], '29')
        with patch.object(current_release, 'load', return_value=CURRENT | {'previous_sha256': '0' * 64}), \
                self.assertRaisesRegex(ValueError, 'previous release record hash'):
            current_release.previous()


if __name__ == '__main__':
    unittest.main()
