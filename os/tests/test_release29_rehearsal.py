"""Fixture checks for the historical preflight and R29 route, with no live guest."""
import contextlib
import configparser
import copy
import errno
import hashlib
import json
import os
import pathlib
import shlex
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, call, patch

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'os/ci'))

import owner_media
import owner_capabilities
import owner_counter_kernel
import owner_devices
import owner_vm as vm
import registry_auth as auth
import release29_walk as walk
from release29_walk import probes
from test_owner_walk import Release28Local, Release28Session, laptop_rows


ENV = dict(GITHUB_ACTIONS='true', GITHUB_EVENT_NAME='workflow_dispatch', GITHUB_REPOSITORY='Ares-Empire/AresOS',
           GITHUB_REF_NAME=auth.BASELINE_BRANCH, GITHUB_REF='refs/heads/' + auth.BASELINE_BRANCH,
           REHEARSAL_PACKAGE='331', REHEARSAL_MODE='release-29-baseline', GITHUB_SHA='ab' * 20, GITHUB_RUN_ID='331',
           GITHUB_RUN_ATTEMPT='1', GITHUB_ACTOR='fixture-runner', GH_TOKEN='fixture-job-token')

TERMINAL_FAILURES = {
    'display': ('no Wayland display', 0),
    'cwd': ('Terminal shell did not start in the daily home', 1),
    'missing-shell': ('Terminal foot has no shell child', 1),
    'extra-shell': ('Terminal foot has 2 children; expected one shell', 1),
    'wrong-shell': ('Terminal foot child did not run the app shell', 1),
    'vt': ('requires tty1', 0),
    'replacement-pid': (r"expected one Terminal foot that stays; started \['50'\], after 3 s \['51'\]", 1),
    'no-monitor': ('Terminal foot exited at once in five hub launches', 5),
    'hub-refused': ('the hub did not open the Terminal', 1),
    # Rehearsal 2 (run 46692312313): foot started from the serial root shell kept ares-recovery's login uid.
    'serial-terminal': ("Terminal is not in his session at release-28 \\(foot: login uid 1000 is not ares's 1001", 1),
    # A transient unit in his user manager: login uid 1001, but the manager's audit session and a service cgroup.
    'user-manager-terminal': ("foot: audit session 2 is not his graphical session's 3", 1),
    'session-env': ('foot: DBUS_SESSION_BUS_ADDRESS differs from his session', 1),
}
# The desktop never gets ready for the walk's Terminal: no app helper, or a helper that never takes connections.
READY_FAILURES = {
    'no-helper': '"helpers": 0',
    'helper-never-listens': 'Connection refused',
}
CONTROL_FAILURES = {
    'rewrite-sites': ('sites hash or metadata changed', 'previous-28', 'previous-28-sites-hash'),
    'restored-placeholder': ('sites hash or metadata changed', 'final-29', 'final-29-control'),
    'missing-sites': ('sites hash failed', 'previous-28', 'previous-28-sites-hash'),
    'missing-check': ('Control checks missing or failed', 'release-29', 'release-29-control'),
    'gh-version': ('shipped gh version differs', 'release-29', 'release-29-control'),
    'gate-reached-page': ('first-use gate failed', 'release-29', 'release-29-chrome-first-use'),
    # Control answers tabs once the list is written, but without the tab Chrome started on (fix check 3).
    'chrome-no-tabs': ('did not list the tab Chrome started on', 'release-29', 'release-29-chrome-first-use'),
    'chrome-other-tab': ('did not list the tab Chrome started on', 'release-29', 'release-29-chrome-first-use'),
    'masked-requirement': ('requires masked', 'release-28', 'r29-starting-28-control-login'),
    'masked-control': ('Control service delays login', 'release-28', 'r29-starting-28-control-login'),
    'wanted-control': ('Control service delays login', 'release-28', 'r29-starting-28-control-login'),
}


def save(path, value):
    path.write_text(json.dumps(value))


def registry_fixture():
    rows = [dict(auth.historical_row(version, json.loads(raw)), signature_sha256='ab' * 32)
            for version, raw in auth.historical_records().items()]
    return dict(status='passed', **auth.baseline_run(), visibility='private',
                auth_kind='job-token', owner_token_used=False, targets=rows)


def prepare_fixture(root, stack):
    registry = root / 'historical-registry.json'
    stack.enter_context(patch.object(auth, 'BASELINE_REGISTRY', registry))
    stack.enter_context(patch.object(walk, 'BASELINE_RECEIPT', root / 'evidence' / 'baseline.json'))
    download = walk.installer_download
    stack.enter_context(patch.object(walk, 'installer_download', side_effect=lambda live: download(live, root)))
    save(registry, registry_fixture())
    live = vm.td.LIVE
    save(root / 'iso-download.json', dict(status='passed', filename=live['filename'], url=live['url'],
         downloaded_sha256=live['sha256'], official_sha256=live['sha256'], bytes=live['bytes']))
    prefix = 'http://127.0.0.1:18080/cockpit/@localhost/anaconda-webui/index.js'
    hashes = walk.ui_hashes()
    save(root / 'completion-selector-source.json', dict(sources=[
        dict(url=prefix, sha256=hashes['bundle_sha256']), dict(url=prefix + '.map', sha256=hashes['source_map_sha256'])]))
    return walk.prepare(vm)


class RegistryTest(unittest.TestCase):
    def test_installed_login_checks_hostname_before_the_walk_continues(self):
        guest = object.__new__(vm.Guest)
        guest.network_up = True
        guest.boot_purpose = 'stock'
        guest.boot_number = 1
        for mode, package, expected in (('installed', '331', ['root', 'hostname', 'keyboard']),
                                        ('live', '331', ['root', 'keyboard']),
                                        ('installed', '42', ['root', 'keyboard'])):
            events = []
            guest.mode = mode
            with self.subTest(mode=mode, package=package), patch.dict(os.environ, REHEARSAL_PACKAGE=package), \
                    patch.object(vm.td.Guest, 'login', side_effect=lambda: events.append('root')), \
                    patch.object(guest, 'keyboard_device', side_effect=lambda: events.append('keyboard')), \
                    patch.object(vm.owner_xhci, 'checkpoint'), \
                    patch.object(probes, 'installed_hostname', side_effect=lambda *_: events.append('hostname')) as check:
                guest.login()
                self.assertEqual(events, expected)
                if 'hostname' in expected:
                    check.assert_called_once_with(guest, 'stock', vm)

    def test_r29_native_runner_tools_require_the_exact_hosted_walk(self):
        for mode in auth.R29_WALK_MODES:
            with self.subTest(mode=mode), patch.dict(os.environ, ENV | {'REHEARSAL_MODE': mode}, clear=True), \
                    patch('builtins.print'), \
                    patch.object(owner_capabilities.shutil, 'which', return_value=None), \
                    patch.object(owner_devices.os, 'geteuid', return_value=0), \
                    patch.object(owner_devices, 'Observations'), patch.object(owner_devices, 'prove') as devices, \
                    patch.object(pathlib.Path, 'exists', return_value=False), patch.object(pathlib.Path, 'write_text'):
                owner_media.require_runner()
                with self.assertRaisesRegex(AssertionError, 'missing host capability tool'):
                    owner_capabilities.main()
                owner_devices.main()
                devices.assert_called_once()
                owner_counter_kernel.native()
        package14 = dict(REHEARSAL_PACKAGE='14', GITHUB_REF_NAME='pkg/14-owner-tools',
                         GITHUB_REF='refs/heads/pkg/14-owner-tools')
        for changed in ({'GITHUB_REF': 'refs/tags/' + auth.BASELINE_BRANCH}, {'REHEARSAL_MODE': 'publish-29'},
                        *(package14 | {'REHEARSAL_MODE': mode} for mode in auth.R29_WALK_MODES)):
            with self.subTest(changed=changed), patch.dict(os.environ, ENV | changed, clear=True), \
                    patch.object(owner_devices, 'Observations'), patch.object(owner_devices, 'prove') as devices, \
                    patch.object(owner_capabilities.shutil, 'which') as tool, patch.object(owner_counter_kernel, 'prove') as counter, \
                    patch.object(pathlib.Path, 'exists', return_value=False) as exists, patch.object(pathlib.Path, 'write_text'):
                for script in (owner_media.require_runner, owner_capabilities.main, owner_devices.main, owner_counter_kernel.native):
                    with self.subTest(script=script.__module__), self.assertRaisesRegex(AssertionError, 'R29 dispatch'):
                        script()
                tool.assert_not_called()
                devices.assert_not_called()
                counter.assert_not_called()
                exists.assert_not_called()

    def test_vm_refuses_a_receipt_from_another_run_or_walk_before_host_access(self):
        dispatch = dict(mode=ENV['REHEARSAL_MODE'], commit=ENV['GITHUB_SHA'],
                        run_id=ENV['GITHUB_RUN_ID'], attempt=ENV['GITHUB_RUN_ATTEMPT'])
        checks = dict(status='passed', sha=ENV['GITHUB_SHA'], run=13)
        for changed in ({'dispatch': dispatch | {'run_id': '442'}},
                        {'dispatch': dispatch | {'mode': 'release-29'}},
                        {'model': checks | {'run': 14}}):
            receipt = dict(allowance='331', native=checks, model=checks, dispatch=dispatch) | changed
            with self.subTest(changed=changed), patch.dict(os.environ, ENV, clear=True), \
                    patch.object(sys, 'argv', ['owner_vm.py', 'release-29']), \
                    patch.object(pathlib.Path, 'read_text', return_value=json.dumps(receipt)) as read, \
                    patch.object(vm, 'Media') as media, self.assertRaisesRegex(AssertionError, 'R29 .*receipt'):
                vm.main()
            read.assert_called_once()
            media.assert_not_called()

    def test_installed_guest_audits_a_login_stall_after_closing(self):
        guest = object.__new__(vm.Guest)
        guest.mode = 'installed'
        guest.webui_server = guest.webui_socket = None
        guest.audit = Mock()
        order = Mock()
        order.attach_mock(guest.audit.check, 'audit')
        with patch.dict(os.environ, REHEARSAL_PACKAGE='331'), patch.object(vm.td, 'save'), \
                patch.object(vm.td.Guest, 'close', order.close):
            try:
                raise TimeoutError('fixture live console stall')
            except TimeoutError:
                guest.close('release-29')
        self.assertEqual(order.mock_calls, [call.close('release-29'), call.audit('release-29', guest)])

    def test_owner_marker_guest_starts_after_preflight_removes_host_auth(self):
        firmware = ROOT / 'os/manifest/ci/11k/full-5/two-disk/protected-second/pre-firmware-vars.fd'
        with tempfile.TemporaryDirectory(dir=ROOT / 'os/tests') as tmp, contextlib.ExitStack() as stack:
            root = pathlib.Path(tmp)
            (root / 'vars.fd').write_bytes(firmware.read_bytes())
            for name in ('target.raw', 'protected.raw'):
                (root / name).touch()
            stack.enter_context(patch.dict(os.environ, ENV, clear=True))
            for module in (vm.td, vm.sw):
                stack.enter_context(patch.multiple(module, WORK=root, EVIDENCE=root))
            stack.enter_context(patch.multiple(vm.Guest, mode='marker-baseline', order='protected-second',
                                               boot_purpose='baseline-firmware', network_up=False))
            stack.enter_context(patch.object(vm.td.Guest, 'boot_count', 0))
            legacy = stack.enter_context(patch.object(vm.td, 'auth_file', wraps=auth.auth_file))
            monitor = stack.enter_context(patch.object(vm.sw, 'QMP')).return_value
            stack.enter_context(patch.object(vm.Guest, 'connect'))
            stack.enter_context(patch.object(vm.Guest, 'device_inventory', return_value={}))

            def launch(argv, *, stdout, stderr):
                stdout.close()
                return Mock()

            qemu = stack.enter_context(patch.object(vm.sw.subprocess, 'Popen', side_effect=launch))
            guest = vm.Guest(root / 'target.raw', '', [])
            legacy.assert_not_called()
            qemu.assert_called_once()
            argv = qemu.call_args.args[0]
            self.assertEqual(argv[0], 'qemu-system-x86_64')
            self.assertNotIn('-fsdev', argv)
            self.assertFalse(guest.bootnext_authorization['written'])
            self.assertEqual(monitor.command.call_args_list, [call('qmp_capabilities'),
                call('set_link', {'name': 'owner-net', 'up': False}), call('cont')])

    def test_branch_allowlist_rejects_other_ref_types_and_modes(self):
        for mode in auth.R29_WALK_MODES:
            with patch.dict(os.environ, ENV | {'REHEARSAL_MODE': mode}, clear=True):
                auth.require_baseline_dispatch()
                owner_media.require_runner()
        for key, value in [('GITHUB_ACTIONS', 'false'), ('GITHUB_EVENT_NAME', 'push'),
                           ('GITHUB_REF_NAME', 'main'), ('GITHUB_REF', 'refs/tags/' + auth.BASELINE_BRANCH),
                           ('GITHUB_REPOSITORY', 'fork/AresOS'), ('REHEARSAL_PACKAGE', '42'),
                           ('GITHUB_REF', 'refs/heads/pkg/331-Release-29'),
                           ('REHEARSAL_MODE', 'release-28'), ('REHEARSAL_MODE', 'publish-29'),
                           ('GHCR_READ_TOKEN', 'fixture')]:
            with self.subTest(key=key), patch.dict(os.environ, ENV | {key: value}, clear=True), \
                    patch.object(auth, 'write_auth') as create, self.assertRaises(AssertionError):
                auth.baseline_preflight('/unused')
            create.assert_not_called()

    def test_preflight_reads_and_checks_the_exact_three_signatures_with_job_credentials(self):
        records = {version: json.loads(raw) for version, raw in auth.historical_records().items()}
        references = {record['reference']: record for record in records.values()}
        for fail in (None, 'token', 'read', 'signature', 'empty-signature'):
            with self.subTest(fail=fail), tempfile.TemporaryDirectory(dir=ROOT / 'os/tests') as tmp, contextlib.ExitStack() as stack:
                root = pathlib.Path(tmp)
                temporary = root / 'runner'
                temporary.mkdir()
                env = ENV | dict(RUNNER_TEMP=str(temporary), GITHUB_WORKSPACE=str(root / 'checkout'))
                if fail == 'token':
                    env['GH_TOKEN'] = ''
                stack.enter_context(patch.dict(os.environ, env, clear=True))
                stack.enter_context(patch.object(auth, 'BASELINE_REGISTRY', root / 'result.json'))
                stack.enter_context(patch.object(auth, 'CANDIDATE_REGISTRY', root / 'candidate.json'))
                candidate = stack.enter_context(patch.object(auth, 'r29_candidate', side_effect=AssertionError('baseline must never read R29')))
                auth.BASELINE_REGISTRY.write_text('stale proof')
                tool = root / 'cosign'
                tool.touch(mode=0o700)
                reads, signatures = [], []

                def run(argv, **kwargs):
                    if argv[0] == 'gh':
                        return subprocess.CompletedProcess(argv, 0, stdout='{"visibility":"private"}')
                    if argv[0] == 'skopeo':
                        self.assertEqual(argv[1:6], ['inspect', '--authfile', str(auth.directory() / 'auth.json'), '--format', '{{.Digest}}'])
                        reference = argv[-1].removeprefix('docker://')
                        self.assertIn(reference, references)
                        reads.append(reference)
                        digest = reference.split('@')[1] if not (fail == 'read' and len(reads) == 2) else 'wrong'
                        return subprocess.CompletedProcess(argv, 0, stdout=digest)
                    self.assertEqual(argv[:2], [str(tool), 'verify'])
                    record = references[argv[-1]]
                    self.assertEqual(argv[2:-1], ['--certificate-identity', record['signature']['identity'],
                                                 '--certificate-oidc-issuer', record['signature']['issuer']])
                    self.assertEqual(kwargs['env']['DOCKER_CONFIG'], str(auth.directory()))
                    self.assertEqual((auth.directory() / 'config.json').readlink(), pathlib.Path('auth.json'))
                    signatures.append(argv[-1])
                    return subprocess.CompletedProcess(argv, int(fail == 'signature' and len(signatures) == 2),
                        stdout=b'' if fail == 'empty-signature' else b'fixture signature', stderr=b'fixture-job-token')

                stack.enter_context(patch.object(auth.subprocess, 'run', side_effect=run))
                stack.enter_context(patch.object(auth, 'job_auth_file', return_value=auth.directory() / 'auth.json'))
                if fail:
                    with self.assertRaises(AssertionError):
                        auth.baseline_preflight(str(tool))
                    self.assertFalse(auth.BASELINE_REGISTRY.exists())
                    self.assertLess(len(signatures), 3)
                else:
                    auth.baseline_preflight(str(tool))
                    proof = walk.read_json(auth.BASELINE_REGISTRY)
                    auth.check_baseline_registry(proof, auth.historical_records(), auth.baseline_run())
                    self.assertEqual(reads, list(references))
                    self.assertEqual(signatures, reads)
                    self.assertNotIn(ENV['GH_TOKEN'], auth.BASELINE_REGISTRY.read_text())
                self.assertFalse(auth.directory().exists())
                candidate.assert_not_called()
                self.assertFalse(auth.CANDIDATE_REGISTRY.exists())

    def test_candidate_registry_proof_binds_the_exact_reference_and_current_run(self):
        release = dict(reference='ghcr.io/ares-empire/aresos@sha256:' + '29' * 32, source_commit='bc' * 20,
                       signature=dict(identity=walk.IDENTITY, issuer='https://token.actions.githubusercontent.com'))
        with patch.dict(os.environ, ENV, clear=True):
            run = auth.baseline_run()
        proof = dict(status='passed', **run, visibility='private', auth_kind='job-token', owner_token_used=False,
                     **auth.candidate_row(release), signature_sha256='ab' * 32)
        auth.check_candidate_registry(proof, release, run)
        for field in ('reference', 'identity', 'issuer', 'source_commit', 'attempt', 'run_id', 'commit', 'signature_sha256'):
            with self.subTest(field=field), self.assertRaisesRegex(AssertionError, 'same-run R29'):
                auth.check_candidate_registry(proof | {field: 'wrong'}, release, run)

    def test_all_records_are_bound_and_live_installer_uses_historical_r13(self):
        with tempfile.TemporaryDirectory(dir=ROOT / 'os/tests') as tmp, contextlib.ExitStack() as stack:
            root = pathlib.Path(tmp)
            stack.enter_context(patch.dict(os.environ, ENV, clear=True))
            stack.enter_context(patch.object(vm.td, 'EVIDENCE', root))
            prepared = prepare_fixture(root, stack)
            guest = Mock()
            with patch.object(vm.td, 'substitute_stock', side_effect=RuntimeError('stock rewind reached')):
                with self.assertRaisesRegex(RuntimeError, 'stock rewind reached'):
                    vm.td.live_inventory(guest, 'baseline-install')
                proof = walk.read_json(root / 'baseline-install-release-signature-proof.json')
                self.assertEqual(proof['reference'], json.loads(prepared.records['13'])['reference'])
                guest.command.assert_not_called()
                stale = copy.deepcopy(prepared.registry)
                stale['targets'].pop()
                save(auth.BASELINE_REGISTRY, stale)
                with self.assertRaisesRegex(AssertionError, 'incomplete historical registry'):
                    vm.td.live_inventory(guest, 'baseline-install')
            for version in prepared.records:
                original = pathlib.Path.read_bytes

                def changed(path):
                    raw = original(path)
                    return raw + b' ' if path == pathlib.Path(f'os/manifest/releases/{version}.json') else raw

                with self.subTest(version=version), patch.object(pathlib.Path, 'read_bytes', changed), \
                        self.assertRaisesRegex(AssertionError, f'immutable R{version}'):
                    auth.historical_records()
            for field, value in [('attempt', '2'), ('auth_kind', 'owner-token'), ('commit', 'cd' * 20)]:
                wrong = prepared.registry | {field: value}
                with self.subTest(field=field), self.assertRaises(AssertionError):
                    auth.check_baseline_registry(wrong, prepared.records, auth.baseline_run())


class InputTest(unittest.TestCase):
    def test_historical_tools_records_and_images_are_read_at_pinned_sources(self):
        records = auth.historical_records()
        tools, commands = walk.historical_tools(vm, records)
        self.assertEqual(list(tools), [1, 2, 4, 5])
        self.assertIn(vm.LAPTOP_TOOLS, commands[1]['install'])
        self.assertIn(vm.TOOLS_V2, commands[2]['install'])
        self.assertIn(walk.TOOLS_V5, commands[5]['tools-routine'])
        original = vm.git_blob

        def other_bytes(commit, path):
            if commit == vm.TOOLS_V2_COMMIT and path == walk.PAYLOAD + '/release.json':
                return records['13']
            return original(commit, path)

        with patch.object(vm, 'git_blob', other_bytes), self.assertRaisesRegex(AssertionError, 'tools v2 release record differs'):
            walk.historical_tools(vm, records)
        wrong = json.loads(records['28'])
        wrong['source_commit'] = vm.TOOLS_V2_COMMIT
        with self.assertRaisesRegex(AssertionError, 'R28 image source differs'):
            walk.historical_tools(vm, dict(records, **{'28': json.dumps(wrong).encode()}))

    def test_bad_installer_hashes_and_incomplete_transfers_do_not_qualify(self):
        with tempfile.TemporaryDirectory(dir=ROOT / 'os/tests') as tmp, contextlib.ExitStack() as stack:
            root = pathlib.Path(tmp)
            stack.enter_context(patch.dict(os.environ, ENV, clear=True))
            prepared = prepare_fixture(root, stack)
            self.assertEqual(walk.served_webui(root), walk.ui_hashes())
            self.assertEqual(prepared.iso['sha256'], vm.td.LIVE['sha256'])
            download = root / 'iso-download.json'
            value = walk.read_json(download)
            for key, bad in [('official_sha256', '00' * 32), ('downloaded_sha256', '00' * 32), ('bytes', 1)]:
                save(download, value | {key: bad})
                with self.subTest(key=key), self.assertRaises((AssertionError, IOError)):
                    walk.prepare(vm)
            source = root / 'completion-selector-source.json'
            value = walk.read_json(source)
            for index in range(2):
                broken = copy.deepcopy(value)
                broken['sources'][index]['sha256'] = '00' * 32
                save(source, broken)
                with self.assertRaisesRegex(AssertionError, 'served Web UI hashes differ'):
                    walk.served_webui(root)
            save(source, dict(sources=[*value['sources'], value['sources'][1]]))
            with self.assertRaisesRegex(AssertionError, 'ambiguous served Web UI'):
                walk.served_webui(root)

    def test_browser_checks_served_bytes_before_reporting_qualified_assets(self):
        fixtures = ROOT / 'os/manifest/ci/11b/inspect-8/installer/webui-source'
        names = ['components/installation/InstallationProgress.jsx', 'components/Error.jsx',
                 'components/AnacondaWizardFooter.jsx']
        mapping = json.dumps(dict(sources=[f'webpack:///src/{name}' for name in names],
                                  sourcesContent=[(fixtures / name).read_text() for name in names])).encode()
        bundle = b'fixture installer bundle'
        url = 'http://127.0.0.1:18080/cockpit/@localhost/anaconda-webui/index.js'
        webui = walk.installer_webui
        with tempfile.TemporaryDirectory(dir=ROOT / 'os/tests') as tmp, \
                patch.multiple(webui, UI_BUNDLE_SHA256=walk.sha256(bundle), UI_SOURCE_MAP_SHA256=walk.sha256(mapping)):
            pages = object.__new__(webui.Pages)
            pages.evidence = pathlib.Path(tmp)
            pages.frame = Mock()
            pages.frame.locator.return_value.evaluate_all.return_value = [url]
            pages.page = Mock()
            response = {url: bundle, url + '.map': mapping}

            def get(key):
                return Mock(ok=True, **{'body.return_value': response[key]})

            pages.page.request.get.side_effect = get
            pages.completion_source()
            self.assertEqual(walk.served_webui(pages.evidence), walk.ui_hashes())
            for asset, error in [(url, 'Served installer bundle changed'), (url + '.map', 'Served UI source map changed')]:
                with self.subTest(asset=asset), patch.dict(response, {asset: response[asset] + b' '}), \
                        self.assertRaisesRegex(AssertionError, error):
                    pages.completion_source()

    def test_input_binding_requires_a_rerun_when_baseline_inputs_change(self):
        inputs = walk.baseline_inputs()
        original = pathlib.Path.read_bytes

        def changed(path):
            raw = original(path)
            return raw + b' ' if path == pathlib.Path(changed_path) else raw

        with patch.object(pathlib.Path, 'read_bytes', changed):
            for changed_path in ('os/manifest/installer-isos.json', 'os/ci/installer_webui.py',
                                 'os/manifest/releases/28.json', 'os/ci/release28_walk.py',
                                 'os/ci/install-tools.sh', 'os/ci/toolchain.json', 'os/ci/toolchain_mirror.py',
                                 'os/ci/toolchain-fill.sh', 'os/ci/firmware_contract.py'):
                with self.subTest(path=changed_path), self.assertRaisesRegex(AssertionError, 'rerun the historical'):
                    walk.check_receipt(vm, dict(status='passed', inputs=inputs))
            for changed_path in ('os/manifest/release.json', 'os/owner-tools/payload/SHA256SUMS'):
                self.assertEqual(walk.baseline_inputs(), inputs)

    def test_baseline_receipt_binds_the_host_walk_when_it_lands(self):
        with tempfile.TemporaryDirectory(dir=ROOT / 'os/tests') as tmp:
            path = pathlib.Path(tmp).relative_to(ROOT) / 'host-walk.json'
            with patch.object(walk, 'HOST_WALK_RECEIPT', str(path)):
                without_host = walk.baseline_inputs()
                path.write_bytes(b'{"status":"passed"}\n')
                with_host = walk.baseline_inputs()
                self.assertIn(dict(sha256=walk.sha256(path.read_bytes()), path=str(path)), with_host)
                with self.assertRaisesRegex(AssertionError, 'rerun the historical'):
                    walk.check_receipt(vm, dict(status='passed', inputs=without_host))
                path.write_bytes(b'{"status":"passed","sources":[]}\n')
                with self.assertRaisesRegex(AssertionError, 'rerun the historical'):
                    walk.check_receipt(vm, dict(status='passed', inputs=with_host))


def candidate_fixture(root):
    records = auth.historical_records()
    row = json.loads(records['28'])
    row.update(reference=auth.BASELINE_IMAGE + '@sha256:' + '29' * 32,
               signature=dict(row['signature'], identity=walk.IDENTITY))
    raw = (json.dumps(row, indent=2) + '\n').encode()
    historical = walk.r28.standin_origin(root / 'stand-in-28', records['28'])
    candidate = walk.candidate_origin(root / 'stand-in-29', historical, raw, 6)
    repo = candidate['repository']
    git = lambda *args, **kw: walk.r28.git(*args, source=repo, **kw).decode().strip()
    tree = git('rev-parse', candidate['commits']['announced'] + '^{tree}')
    head = git('commit-tree', tree, '-m', 'Real candidate fixture', env=walk.tools_local.STANDIN_ENV)
    equality = walk.candidate_equality(head, candidate, repo)
    return SimpleNamespace(candidate=candidate, historical=historical, equality=equality), records, git


class CandidateEqualityTest(unittest.TestCase):
    def test_exact_candidate_and_only_unchanged_v5_can_defer(self):
        with tempfile.TemporaryDirectory() as tmp:
            qualified, records, git = candidate_fixture(pathlib.Path(tmp))
            candidate = qualified.candidate
            repo, head = candidate['repository'], qualified.equality['head']
            self.assertTrue(qualified.equality['equal'])
            self.assertNotEqual(head, candidate['commits']['announced'])
            self.assertEqual(git('bundle', 'list-heads', str(candidate['bundle'])), candidate['commits']['announced'] + ' refs/heads/main')
            self.assertTrue(walk.candidate_equality(walk.TOOLS_V5_COMMIT, candidate, allow_deferred=True)['deferred'])
            with self.assertRaisesRegex(AssertionError, 'candidate equality before the walk'):
                walk.candidate_equality(walk.TOOLS_V5_COMMIT, candidate)
            for path in (*walk.r28.BOUND[1:], walk.r28.GUIDE, walk.PAYLOAD + '/SHA256SUMS', 'os/owner-tools/commands.json'):
                with self.subTest(path=path):
                    blob = git('show', head + ':' + path).encode() + b'\nchange\n'
                    tree, _ = walk.r28.tree_with(repo, head, {path: blob})
                    changed = git('commit-tree', tree, '-m', 'Candidate drift', env=walk.tools_local.STANDIN_ENV)
                    with self.assertRaisesRegex(AssertionError, 'differs from the rehearsed bundle or guide'):
                        walk.candidate_equality(changed, candidate, repo, allow_deferred=True)
            raw = candidate['files']['os/manifest/release.json']
            with self.assertRaisesRegex(AssertionError, 'guide fingerprint'):
                walk.announced(raw, 6, guide=b'wrong\n\nwrong\n')
            with self.assertRaisesRegex(AssertionError, 'historical digest'):
                reused = dict(json.loads(records['28']), signature=json.loads(raw)['signature'])
                walk.announced((json.dumps(reused) + '\n').encode(), 6)


class Release29Session(Release28Session):
    """Run submitted probe Python against disposable paths and explicit guest stand-ins."""

    def __init__(self, bundle, fault):
        super().__init__(True, faults={
            'display': ('supervisor_without_display',),
            'late-monitor': ('late_monitor',),
            'masked-ordering': ('masked_login_unit',),
            'masked-requirement': ('masked_login_requirement',),
            'masked-control': ('masked_unit_after_control',),
        }.get(fault, ()))
        self.bundle, self.fault, self.release = bundle, fault, '28'
        self.wants_target = 'aresos-toold.service' if fault == 'wanted-control' else None
        self.chrome_wait_codes = ['chrome_unavailable']
        self.chrome_after_write_codes = []
        self.chrome_tab_calls = dict(closed=0, opened=0)
        self.chrome_start = None
        # When the desktop is ready for the walk (set at each start) and when a launched foot shows up.
        self.hub_ready_at = self.foot_visible_at = 0
        self.pings = 0
        self.control_fixture()
        self.Path('/run/user/1001').mkdir(exist_ok=True)
        labwc = self.Path('/proc/42/environ')
        labwc.write_text(labwc.read_text() + 'PATH=' + vm.SYSTEM_PATH + '\0')
        supervisor = self.Path('/proc/43/environ')
        supervisor.write_text(supervisor.read_text() + 'XDG_CURRENT_DESKTOP=AresOS\0DBUS_SESSION_BUS_ADDRESS=' + self.BUS + '\0')
        # As on the laptop's R28 (2026-12-01): labwc, the supervisor and the app helper share his greetd login (1001)
        # and its audit session; the walk's own probes run in the serial console's recovery login (1000).
        self.session_env = self.environ('43')
        for pid in ('42', '43'):
            self.identity_files(pid, **self.SESSION)
        self.write('/proc/45/cmdline', '/usr/bin/python3\0/usr/libexec/aresos-shell\0')
        self.identity_files('45', **self.SESSION, environ=dict(self.session_env, PATH=vm.SYSTEM_PATH,
                            ARESOS_DESKTOP_INSTANCE=self.INSTANCE, ARESOS_LAUNCH_NONCE=self.NONCE))
        self.identity_files('self', **self.WALK_SHELL, environ=dict(HOME='/root'))
        self.hub_requests = []
        self.write(probes.SHELL_HELPER, 'fixture')
        for app in ('terminal', 'browser'):
            rel = f'usr/share/aresos/apps/{app}.json'
            self.write('/' + rel, (ROOT / 'os/config' / rel).read_text())
        self.shell_reads = 0
        for path, target in (('/proc/50/cwd', '/'),
                             ('/proc/52/cwd', '/' if fault == 'cwd' else '/var/home/ares'),
                             ('/proc/52/exe', '/usr/bin/sleep' if fault == 'wrong-shell' else '/usr/bin/bash')):
            link = self.Path(path)
            link.parent.mkdir(parents=True, exist_ok=True)
            link.symlink_to(target)
        self.tee_calls = 0
        self.hostname_sets = []
        self.transient = 'initial-network-name'
        self.recovery_commands = []
        self.now = 0
        self.owners[str(self.Path(probes.STAGED_SITES))] = (0, 0)
        self.passwordless = {'org.aresos.rehearsal.unreviewed'} if fault == 'polkit' else set()
        self.actions = sorted(self.passwordless | {'org.aresos.rehearsal.authentication'})

    SESSION = dict(loginuid='1001', sessionid='3', cgroup='/user.slice/user-1001.slice/session-3.scope')
    WALK_SHELL = dict(loginuid='1000', sessionid='7', cgroup='/user.slice/user-1000.slice/session-7.scope')
    # As on the laptop's R28 (2026-12-01): his desktop's own session bus, not the user manager's bus.
    BUS = 'unix:path=/tmp/dbus-Fixture0123,guid=00112233445566778899aabbccddeeff'
    USER_MANAGER_BUS = 'unix:path=/run/user/1001/bus'
    INSTANCE, NONCE = 'aresdesktop-fixture', 'fixture-launch-nonce-0123456789'

    def environ(self, pid):
        return dict(item.split('=', 1) for item in self.Path(f'/proc/{pid}/environ').read_text().split('\0') if '=' in item)

    def identity_files(self, pid, loginuid, sessionid, cgroup, environ=None):
        self.write(f'/proc/{pid}/loginuid', loginuid)
        self.write(f'/proc/{pid}/sessionid', sessionid)
        self.write(f'/proc/{pid}/cgroup', '0::' + cgroup + '\n')
        if environ is not None:
            self.write(f'/proc/{pid}/environ', ''.join(key + '=' + value + '\0' for key, value in environ.items()))

    def launched(self, unit):
        """What foot and its shell inherit from whoever started them (the fault names the starter)."""
        env = dict(self.session_env, PATH=vm.SYSTEM_PATH)
        if self.fault == 'serial-terminal':
            return dict(self.WALK_SHELL, environ=env)
        if self.fault == 'user-manager-terminal':
            # A unit of his user manager gets the manager's environment, its bus among it.
            return dict(loginuid='1001', sessionid='2', cgroup=probes.APP_SLICE + 'run-p4300-i4301.service',
                        environ=dict(env, DBUS_SESSION_BUS_ADDRESS=self.USER_MANAGER_BUS))
        if self.fault == 'session-env':
            del env['DBUS_SESSION_BUS_ADDRESS']
        return dict(self.SESSION, cgroup=probes.APP_SLICE + unit, environ=env)

    def caller_identity(self):
        """The caller typed in the Terminal inherits its shell's identity; 'serial-caller' models rehearsal 2's."""
        if self.fault == 'serial-caller':
            seen = dict(self.WALK_SHELL, env={key: self.session_env.get(key) for key in probes.SESSION_KEYS})
            seen['env']['DBUS_SESSION_BUS_ADDRESS'] = None
            return seen
        env = self.environ('52')
        return dict(loginuid=self.Path('/proc/52/loginuid').read_text(), sessionid=self.Path('/proc/52/sessionid').read_text(),
                    cgroup=self.Path('/proc/52/cgroup').read_text().strip()[3:], env={key: env.get(key) for key in probes.SESSION_KEYS})

    def hub_launch(self, command, kw):
        """The app helper's open_app: foot in its own scope of his user manager, started by the helper."""
        self.expect(command[:4] == ['runuser', '-u', 'ares', '--'] and kw['cwd'] == '/' and kw['timeout'] == 30)
        request = json.loads(kw['input'])
        self.expect(request['socket'] == '/run/user/1001/aresos/shell.sock' and request['app'] == 'terminal'
                    and (request['instance'], request['nonce']) == (self.INSTANCE, self.NONCE)
                    and request['id'] not in self.hub_requests)
        self.hub_requests.append(request['id'])
        self.launches += 1
        hello = dict(ok=True, minor=0, error=None, message=None)
        if self.fault == 'hub-refused':
            opened = dict(ok=False, request_id=request['id'], launch_id=None, app_id='terminal', state='failed',
                          error='unavailable', message='not_installed')
            return json.dumps(dict(hello=hello, opened=opened))
        launch = f'{self.launches:016x}'
        if self.fault == 'late-foot' and self.launches == 1:
            # systemd-run makes the scope and starts foot after the helper's reply: here 12 s later, beyond the
            # earlier probe's 10 s look, so its 3 s survival sample saw a foot its first look had missed.
            self.foot_visible_at = self.now + 12
        # labwc has a monitor only while its tty1 is in front, and after the switch a moment late (rehearsal 7).
        monitor = self.vt == 'tty1' and self.fault != 'no-monitor' and not (self.fault == 'late-monitor' and self.launches == 1)
        self.foot += 1
        self.doomed_foot = not monitor
        identity = self.launched('app-aresos-terminal-' + launch + '.scope')
        for pid in ('50', '52'):
            self.identity_files(pid, **identity)
        opened = dict(ok=True, request_id=request['id'], launch_id=launch, app_id='terminal', state='starting')
        return json.dumps(dict(hello=hello, opened=opened))

    def tab_list(self):
        """Control's tabs answer once the list is written: the tab Chrome started on, unless a fault says else."""
        urls = [self.chrome_start]
        if self.fault == 'chrome-no-tabs' or (self.fault == 'chrome-late-tab' and self.chrome_tab_calls['opened'] == 1):
            urls = []
        elif self.fault == 'chrome-other-tab':
            urls = ['about:blank', self.chrome_start.rsplit('/', 1)[0] + '/other']
        rows = [dict(tab=tab, window=1, front=True, active=tab == 1, title='R29 rehearsal', url=url,
                     marks=['*'] if tab == 1 else [], whose='his') for tab, url in enumerate(urls, 1)]
        return dict(seen='fixture', total=len(rows), cursor=None, untrusted_content=dict(list=tablist().render(rows)))

    def start(self, release, stage):
        self.release = release
        self.transient = 'changed-by-network' if (stage, self.fault) == ('final-29', 'transient-hostname-drift') \
            else self.Path('/etc/hostname').read_text().strip()
        if (stage, self.fault) == ('previous-28', 'static-hostname-drift'):
            self.write('/etc/hostname', 'wrong-static\n')
        self.foot, self.vt = 1, 'tty3'
        # 'late-helper': the supervisor answers after 5 s, starts the helper after 10 s, which listens after 20 s.
        self.hub_ready_at = self.now + (20 if self.fault == 'late-helper' else 0)
        self.write('/usr/share/aresos/labwc/rc.xml', f'<labwc_config><theme><name>{probes.THEMES[release]}</name></theme></labwc_config>')
        if release == '29':
            helper = self.Path(probes.SHELL_HELPER)
            helper.write_bytes((ROOT / probes.SHELL_HELPER_SOURCE).read_bytes())
            self.owners[str(helper)] = (0, 0)
            helper.chmod(0o755)
            if self.fault == 'shell-helper-bytes':
                helper.write_bytes(helper.read_bytes() + b'\n')
            for rel in ('usr/share/aresos/labwc/rc.xml', 'usr/share/themes/AresOS/labwc/themerc',
                        'usr/share/applications/aresos-mimeapps.list', 'usr/share/applications/' + probes.PRISM_DESKTOP):
                self.write('/' + rel, (ROOT / 'os/config' / rel).read_text())
            live = self.Path(probes.SITES)
            if not live.exists():
                self.write(probes.SITES, probes.PLACEHOLDER.decode())
                self.owners[str(live)] = (0, 250)
                live.chmod(0o640)
            self.chrome_files()
        if stage == 'previous-28' and self.fault in ('rewrite-sites', 'missing-sites'):
            if self.fault == 'rewrite-sites':
                self.write(probes.SITES, '{"format":1,"hosts":["changed.invalid"]}\n')
            else:
                self.Path(probes.SITES).unlink()
        if stage == 'final-29' and self.fault == 'restored-placeholder':
            self.write(probes.SITES, probes.PLACEHOLDER.decode())

    def chrome_files(self):
        files, extension = self.bundle
        record_path = self.Path('/usr/share/aresos/manifest/control.json')
        record = json.loads(record_path.read_bytes())
        record['chrome_extension'] = extension
        folder = '/usr/share/aresos/chrome/'
        for name, data in files.items():
            path = self.Path(folder + name)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
        for rel, file in (('policies/managed/aresos.json', 'policy.json'),
                          ('native-messaging-hosts/org.aresos.chrome.json', 'native-host.json')):
            for top in ('/etc/opt/chrome/', '/usr/etc/opt/chrome/'):
                link = self.Path(top + rel)
                link.parent.mkdir(parents=True, exist_ok=True)
                if not link.is_symlink():
                    link.symlink_to(self.Path(folder + file))
        action = '/usr/share/polkit-1/actions/org.aresos.control.chrome-loosen.policy'
        self.write(action, '<policyconfig/>\n')
        record['files'][action] = dict(mode='0644', sha256=walk.sha256(self.Path(action).read_bytes()))
        self.write('/usr/bin/gh', 'fixture gh')
        binary = walk.sha256(b'fixture gh')
        version = '2.0.0' if self.fault == 'gh-version' else probes.gh_version()
        record['gh'] = dict(version=version, binary_sha256=binary)
        self.write('/usr/share/aresos/manifest/gh.lock.json',
                   json.dumps(dict(nevra=f'gh-{version}-1.x86_64', binary_sha256=binary)))
        record_path.write_text(json.dumps(record))

    def probe_modules(self, modules, allowed):
        modules['subprocess'].SubprocessError = subprocess.SubprocessError
        def get_group(name):
            if name == 'wheel':
                return SimpleNamespace(gr_mem=[] if self.fault == 'wheel' else ['ares'])
            assert name == 'aresos-tools'
            return SimpleNamespace(gr_gid=250)

        def chown(path, uid, gid, *, follow_symlinks=True):
            path = self.Path(path)
            assert path.is_relative_to(self.root)
            self.owners[str(path)] = uid, gid

        def mkdtemp(*, prefix, dir):
            return tempfile.mkdtemp(prefix=prefix, dir=self.Path(dir))

        modules['os'].readlink = lambda path: self.readlink(self.Path(path))
        modules['os'].path = SimpleNamespace(realpath=lambda path: '/' + str(self.Path(path).resolve().relative_to(self.root)))
        modules['os'].fchmod = os.fchmod
        modules['os'].chown = chown
        modules['os'].chdir = lambda path: self.expect(path == '/')
        modules['grp'].getgrnam = get_group
        modules['time'].monotonic = lambda: self.now
        modules['time'].sleep = lambda seconds: setattr(self, 'now', self.now + seconds)
        modules['tempfile'] = SimpleNamespace(mkdtemp=mkdtemp, TemporaryDirectory=lambda **kw:
                                              tempfile.TemporaryDirectory(dir=self.root, **kw))
        allowed.update(('contextlib', 'http.server', 'sqlite3', 'urllib.request', 'shutil', 'struct', 'threading'))

    @staticmethod
    def expect(condition):
        assert condition, 'Unexpected probe command or data'

    def run(self, argv, **kw):
        command = list(argv)
        words = command[4:] if command[:4] == ['runuser', '-u', 'ares', '--'] else command
        if words[:1] in (['env'], ['/usr/bin/env']):
            words = words[2:] if words[1] == '-i' else words[1:]
        while '=' in words[0]:
            words = words[1:]
        status, stdout, stderr = 0, '', ''
        if words[0] == '/usr/bin/hostnamectl':
            if words[1:4] == ['--static', '--transient', 'set-hostname']:
                self.expect(words[4:] == ['aresos-rehearsal'])
                self.hostname_sets.append(words[4])
                self.write('/etc/hostname', words[4] + '\n')
                self.transient = words[4]
            elif words[1:] == ['--static', 'hostname']:
                stdout = self.Path('/etc/hostname').read_text()
            else:
                self.expect(words[1:] == ['--transient', 'hostname'])
                stdout = self.transient + '\n'
        elif words == ['/usr/libexec/aresos-desktop', 'explain']:
            self.expect(command[:4] == ['runuser', '-u', 'ares', '--'] and kw['timeout'] == 10)
            self.recovery_commands.append('explain')
            stdout, stderr = b'x' * 5200 + b'Prism could not start', b''
        elif words[:4] == ['/usr/bin/tail', '-c', '4096', '--']:
            self.expect(command[:4] == ['runuser', '-u', 'ares', '--'] and kw['timeout'] == 10)
            name = pathlib.Path(words[-1]).name
            self.expect(name in ('desktop.log', 'PrismLauncher-0.log'))
            self.recovery_commands.append(name)
            if self.fault == 'recovery-save-gate' and name == 'PrismLauncher-0.log':
                status, stdout, stderr = 1, b'', b'No such file'
            else:
                stdout, stderr = (name + ' tail').encode(), b''
        elif words[0] == '/usr/bin/journalctl':
            self.expect(words[1:] == ['--boot=0', '--no-pager', '--lines=120', '--output=short-monotonic', '_UID=1001']
                        and kw['timeout'] == 10)
            self.recovery_commands.append('journal')
            stdout, stderr = b'j' * 5100 + b'Current boot of the daily user', b''
        elif words[:3] == ['/usr/bin/python3', '-I', '-']:
            self.expect(kw['input'] == (ROOT / probes.CONTROL_CHECKER).read_text())
            self.expect(tuple(words[3:]) == (probes.SERVICE_CHECKS if self.release == '28'
                                           else probes.SERVICE_CHECKS + probes.CHROME_CHECKS))
            status, stdout = self.execute(kw['input'], argv=words[3:], allow_exit=True)
            if self.fault == 'missing-check' and self.release == '29':
                first, *lines = stdout.splitlines()
                checks = json.loads(first)
                del checks['chrome_polkit']
                stdout = '\n'.join([json.dumps(checks), *lines]) + '\n'
        elif words[0] == '/usr/bin/fc-match':
            stdout = '/wrong/font' if self.fault == 'fontconfig' else probes.FONTS_29[words[-1]]
        elif words == ['/usr/bin/xdg-mime', 'query', 'default', probes.PRISM_MIME]:
            self.expect(self.release == '29' and command[:4] == ['runuser', '-u', 'ares', '--']
                        and 'XDG_CURRENT_DESKTOP=AresOS' in command)
            apps = self.Path('/usr/share/applications')
            mime = configparser.ConfigParser(interpolation=None)
            mime.read(apps / 'aresos-mimeapps.list')
            handler = mime['Default Applications'][probes.PRISM_MIME].rstrip(';')
            desktop = configparser.ConfigParser(interpolation=None)
            desktop.read(apps / handler)
            self.expect('prism' in desktop['Desktop Entry']['MimeType'])
            stdout = ('old-handler.desktop' if self.fault == 'prism-default' else handler) + '\n'
        elif words == ['/usr/bin/sha256sum']:
            stdout = walk.sha256(kw['stdin'].read()) + '  -\n'
        elif words[0] == '/usr/bin/tee':
            self.expect(words[1:] == [str(self.Path(probes.SITES))] and kw['input'] == probes.SYNTHETIC_SITES)
            self.Path(words[1]).write_bytes(kw['input'])
            self.tee_calls += 1
        elif words[:2] == ['/usr/bin/aresos', 'chrome']:
            self.expect(command[:4] == ['runuser', '-u', 'ares', '--'] and kw['cwd'] == '/var/home/ares')
            if self.Path(probes.SITES).read_bytes() == probes.PLACEHOLDER:
                self.expect(words[2] in ('tabs', 'read', 'open', 'take'))
                code = 'chrome_settings_unavailable'
                if self.fault == 'gate-reached-page' and words[2] == 'open':
                    import urllib.request
                    direct = urllib.request.build_opener(urllib.request.ProxyHandler({}))
                    with direct.open(json.loads(words[-1])['url'], timeout=5):
                        pass
                if words[2] == 'tabs':
                    self.chrome_tab_calls['closed'] += 1
                    if self.chrome_wait_codes:
                        code = self.chrome_wait_codes.pop(0)
                status, stdout = 1, json.dumps(dict(ok=False, error=dict(code=code)))
            else:
                self.expect(words[2] == 'tabs')
                self.chrome_tab_calls['opened'] += 1
                if self.chrome_after_write_codes:
                    status, stdout = 1, json.dumps(dict(ok=False, error=dict(code=self.chrome_after_write_codes.pop(0))))
                else:
                    stdout = json.dumps(dict(ok=True, data=self.tab_list()))
        elif words[:3] == ['/usr/bin/systemctl', '--user', 'stop']:
            self.expect(words[3:] == ['app-aresos-browser-r29-probe.scope'])
        elif pathlib.Path(words[0]) == self.Path('/usr/bin/openssl'):
            self.expect(words[1:6] == ['dgst', '-sha256', '-keyform', 'DER', '-verify'])
            self.expect(all(pathlib.Path(words[i]).is_relative_to(self.root) for i in (6, 8)))
            return subprocess.run(['/usr/bin/openssl', *words[1:]], **kw)
        elif pathlib.Path(words[0]) == self.Path('/usr/bin/gh'):
            self.expect(words[1:] == ['--version'])
            version = '2.0.0' if self.fault == 'gh-version' else probes.gh_version()
            stdout = f'gh version {version}\n'
        elif words[:2] == ['sudo', '-l']:
            stdout = 'Defaults timestamp_timeout=0\n    (ALL) ALL\n'
        elif words[-3:] == ['sudo', '-n', 'true']:
            status, stderr = 1, 'sudo: a password is required'
        elif words[:2] == ['getent', 'shadow']:
            stdout = 'fixture:$fixture:1::::::\n'
        elif words[0] == 'timeout':
            stdout = 'ARESOS_CHROME_STARTED'
        elif words == ['/usr/bin/google-chrome', '--version']:
            stdout = 'Chrome fixture'
        elif words == ['/usr/libexec/aresos-shell', '--list']:
            stdout = json.dumps(dict(apps=[dict(id=id, available=True) for id in ('browser', 'notepad', 'terminal')]))
        elif words[:2] == ['pgrep', '-P']:
            self.expect(words[2:] == ['50'] and self.foot == 1)
            self.shell_reads += 1
            if self.fault == 'missing-shell' or (self.fault == 'late-shell' and self.shell_reads == 1):
                status = 1
            else:
                extra = self.fault == 'extra-shell' or (self.fault == 'temporary-extra-shell' and self.shell_reads == 1)
                stdout = '52\n53\n' if extra else '52\n'
        elif words[0] == 'pgrep' and words[-1] in ('aresos-shell', 'java'):
            helper = words[-1] == 'aresos-shell' and self.fault != 'no-helper' and self.now >= self.hub_ready_at - 10
            stdout = '45\n' if helper else ''
            status = 0 if stdout else 1
        elif words[0] == 'pgrep' and words[-1] == 'foot' and self.now < self.foot_visible_at:
            status = 1
        elif words[:3] == ['/usr/bin/python3', '-I', '-c'] and words[3] == probes.HUB_CLIENT:
            stdout = self.hub_launch(command, kw)
        elif words[:3] == ['/usr/bin/python3', '-I', '-c'] and words[3] == probes.HUB_PING:
            self.expect(command[:4] == ['runuser', '-u', 'ares', '--'] and kw['cwd'] == '/'
                        and words[4:] == ['/run/user/1001/aresos/shell.sock'])
            self.pings += 1
            if self.fault == 'helper-never-listens' or self.now < self.hub_ready_at:
                status, stderr = 1, 'ConnectionRefusedError: [Errno 111] Connection refused\n'
        else:
            done = super().run(argv, **kw)
            if self.wants_target and words[:2] == ['systemctl', 'show'] \
                    and words[-1] == 'greetd.service' and 'Wants' in words[2:-1]:
                done.stdout += 'Wants=' + self.wants_target + '\n'
            if self.fault == 'escaped-login-unit' and words[:2] == ['systemctl', 'show']:
                shown = r'"system-systemd\\x2dzram\\x2dsetup.slice"'
                if words[-1] == 'greetd.service':
                    done.stdout = done.stdout.replace('Requires=\n', 'Requires=' + shown + '\n')
                if words[-1] == shown:
                    done.stdout = done.stdout.replace('LoadState=loaded', 'LoadState=not-found')
            if words[0] == 'pgrep' and words[-1] == 'foot' and done.stdout and self.launches and self.fault == 'replacement-pid':
                self.foot_reads = getattr(self, 'foot_reads', 0) + 1
                if self.foot_reads >= 2:
                    done.stdout = '51\n'
            return done
        done = subprocess.CompletedProcess(argv, status, stdout, stderr)
        if kw.get('check'):
            done.check_returncode()
        return done

    def popen(self, argv, **kw):
        if '/usr/bin/systemd-run' in argv:
            self.expect(argv[:4] == ['runuser', '-u', 'ares', '--'] and kw['cwd'] == '/var/home/ares')
            self.expect('/usr/bin/google-chrome' in argv and '--slice=app.slice' in argv)
            kw['stdout'].write(b'fixture Chrome started\n')
            # Chrome opens the page it was started on.
            self.chrome_start = argv[-1]
            import urllib.request
            with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(self.chrome_start, timeout=5):
                pass
            def wait(**_kw):
                browser.returncode = 0

            browser = SimpleNamespace(returncode=None, poll=lambda: browser.returncode, wait=wait)
            return browser
        return super().popen(argv, **kw)


def tablist():
    """Control's own tab list code, so the fixture lists tabs exactly as the service writes them."""
    with patch.object(sys, 'path', [str(ROOT / 'control'), *sys.path]):
        from aresos_control.chrome import tablist as module
    return module


class RouteModel:
    def __init__(self, prepared, qualified, session, fault=None):
        self.session, self.fault, self.events, self.saved = session, fault, [], {}
        self.q = qualified
        self.r27, self.r28 = (json.loads(prepared.records[v])['reference'] for v in ('27', '28'))
        self.r29 = qualified.candidate['reference']
        base = walk.stock_image.base()
        def row(reference, checksum, **flags):
            return dict(checksum=checksum * 32, serial=0, osname='default', booted=False, pinned=False, staged=False,
                        **{'container-image-reference': 'ostree-unverified-registry:' + reference,
                           'container-image-reference-digest': reference.split('@')[1]}) | flags

        stock = row(base['reference'], 'ba', pinned=True)
        old = row(json.loads(prepared.records['13'])['reference'], '13', booted=True)
        self.rows = {27: row(self.r27, '27'), 28: row(self.r28, '28'), 29: row(self.r29, '29'), 'stock': stock}
        *_, self.machine = laptop_rows(dict(rpm=dict(transaction=None, deployments=[old, stock]), bootc={'status': {}}), self.r27)
        self.order, self.running, self.staged, self.pending = [28, 27, 'stock'], 28, False, 'Update'
        self.route = dict(old=old['container-image-reference'].split(':', 1)[1], new=self.r27,
                          new_digest=self.r27.split('@')[1], stock=stock, stock_digest=base['digest'])
        self.audit = SimpleNamespace(windows_default=True, check=self.audit_boot)
        self.td = SimpleNamespace(start_installed=self.boot, marker=self.marker, save=self.save, EVIDENCE=session.root)
        self.vm = SimpleNamespace(td=self.td, kb=SimpleNamespace(deployment_snapshot=self.snapshot), sw=vm.sw,
                                  deployment_shape=vm.deployment_shape, keyboard=Mock(), Console=self.console, finish=vm.finish,
                                  result_lines=vm.result_lines, ACTIVE_DESKTOP=vm.ACTIVE_DESKTOP, HUB_TERMINAL=vm.HUB_TERMINAL,
                                  diagnostic_reader=Mock(side_effect=vm.diagnostic_reader), git_blob=vm.git_blob,
                                  release_rules=vm.release_rules, terminal_path=vm.terminal_path, polkit_sweep=vm.polkit_sweep)
        self.captured = {}
        self.earlier_records()
        self.local = Release28Local([], None, 'fixture-password', session.root)
        candidate = qualified.candidate
        for fingerprint, version in candidate['variants'].values():
            self.local.known(fingerprint, version)
        self.local.machine = dict(tools=walk.TOOLS_V5, entry='tools-' + walk.TOOLS_V5 + '/at', journal=None,
                                  records=[], folder=None, toolsets=[])
        self.local.lines = self.folder_lines
        self.guests = []
        self.place_tools(walk.TOOLS_V5, walk.TOOLS_V5_COMMIT, ROOT)

    # The guest's private record folders as rehearsal 3 (run 46757068402) left them before the R29 tools routine:
    # the receipts of the three earlier tools updates (v1 to v2 on the laptop route, then R27's v2 to v4 and v4 to
    # v5), other commands' records and a stopped login's diagnostics, plus a temporary file of an atomic write.
    EARLIER = {
        'records/20261201T232111.773383Z-check.json': dict(status='passed', command=['check']),
        'records/20261201T232508.996251Z-tools-update.json': dict(status='passed', command=['install'],
                                                                  previous_version=1, tools_version=2),
        'records/20261201T233645.388027Z-tools-update.json': dict(status='passed', command=['install'],
                                                                  previous_version=2, tools_version=4),
        'records/20261201T233704.942784Z-tools-update.json': dict(status='passed', command=['install'],
                                                                  previous_version=4, tools_version=5),
        'records/20261201T234518.767604Z-title.json': dict(status='passed', command=['title']),
        'records/title.json': dict(state='fixture'),
        'diagnostics/20261201T230713.939882Z-login.json': dict(status='stopped', command=['login']),
    }

    def earlier_records(self):
        for folder in ('records', 'diagnostics'):
            path = self.session.Path('/var/lib/ares/' + folder)
            path.mkdir(parents=True)
            path.chmod(0o700)
            self.session.owners[str(path)] = (0, 0)
        for name, value in self.EARLIER.items():
            self.record(name, value)
        # Listed by state() (every name), skipped by the reader (*.json only).
        self.record('records/.20261201T231807.808471Z-reboot.xw5so3cu.new', {})

    def record(self, name, value):
        """A record the owner tools write: root's, 0600, in a root 0700 folder (diagnostic_reader refuses others)."""
        path = self.session.Path('/var/lib/ares/' + name)
        path.write_text(json.dumps(value))
        path.chmod(0o600)
        self.session.owners[str(path)] = (0, 0)

    def state_records(self):
        """The records field of tools_local.STATE: names relative to /var/lib/ares, every file of both folders."""
        home = self.session.Path('/var/lib/ares')
        return sorted(p.parent.name + '/' + p.name for d in ('records', 'diagnostics') if (home / d).is_dir()
                      for p in (home / d).iterdir())

    def place_tools(self, fingerprint, commit, repo):
        directory = '/var/lib/ares/tools-' + fingerprint
        entry = self.session.Path('/var/lib/ares/at')
        entry.unlink(missing_ok=True)
        item = walk.r28.git('ls-tree', '-r', '--name-only', commit, walk.PAYLOAD, source=repo)
        for path in item.decode().splitlines():
            target = self.session.Path(directory) / path.removeprefix(walk.PAYLOAD + '/')
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(walk.r28.git('show', commit + ':' + path, source=repo))
        entry.symlink_to('tools-' + fingerprint + '/at')

    def folder_lines(self, stage):
        commit = self.local.callers[stage]['commit']
        raw = walk.r28.git('show', commit + ':os/owner-tools/commands.json', source=self.q.candidate['repository'])
        commands = json.loads(raw)
        return dict(folder=commands['tools-folder'], routine=commands['tools-routine'])

    def caller(self, driver, stage, steps, commit, *, entries):
        self.events.append((stage, 'caller'))
        self.local.callers[stage] = dict(steps=steps, commit=commit, entries=entries)
        self.local.windows[stage] = dict(typed=len(self.local.typed), helper='fixture')
        return stage

    def window(self, driver, stage, out, fingerprint, action, answer):
        self.assert_route(out == stage and answer == 'password' and driver.bootstrap.label(fingerprint, action).startswith(
            'AresOS owner tools ' + fingerprint[:8]))
        self.local.typed.append((self.local.ares_password + '\n', 'de'))

    def result(self, driver, stage, out):
        before = self.local.machine['tools']
        done = self.local.run(stage)
        done['identity'] = self.session.caller_identity()
        fingerprint = self.local.machine['tools']
        if done['routine']['status'] == 0:
            # The routine's install, check and title each write their own record (owner.py records.save).
            stamp = '20261202T0000%02d.000000Z-' % len(self.local.ran)
            if fingerprint != before:
                self.record('records/' + stamp + 'tools-update.json', dict(
                    self.local.installs[-1], status='passed', command=['install'], source='folder',
                    finished_from='folder', caller=dict(login_uid=1001, terminal=False)))
            for command in ('check', 'title'):
                self.record('records/' + stamp + command + '.json', dict(status='passed', command=[command]))
        if done['routine']['status'] == 0 and fingerprint != before:
            done['routine']['stdout'] += 'manifest SHA256 ' + fingerprint + '\n'
            self.place_tools(fingerprint, driver.standin['commits']['announced'], driver.standin['repository'])
        if self.fault == 'cached-ticket' and stage == 'r29-tools':
            done['no_ticket']['status'] = 0
        return done

    def capture(self, driver, name, source):
        if source.startswith(vm.diagnostic_reader()[:200]):
            # owner_vm.diagnostic_reader's own text, run against the record folders above: its listing is the
            # absolute paths its glob yields, and its receipt read compares those (rehearsal 3).
            value = json.loads(self.session.execute(source))
        elif name.endswith('-keyrings'):
            value = []
        else:
            value = copy.deepcopy(self.local.machine)
            value['records'] = self.state_records()
            if name == 'r29-tools-mismatch-rechecked-state' and self.fault == 'tools-drift':
                value['journal']['phase'] = 'publish'
        self.captured[name] = copy.deepcopy(value)
        return value

    @staticmethod
    def assert_route(condition):
        assert condition, 'Model route was out of order'

    def historical_stage(self, *_args, **_kwargs):
        guest = SimpleNamespace(stage='stock')
        guest.capture_json = lambda name, script: self.probe(guest, name, script)
        probes.installed_hostname(guest, guest.stage, self.vm)
        ids = {row['container-image-reference-digest']: vm.ke.key(row) for row in self.rows.values()}
        return self.route, ids, None, None

    def snapshot(self, guest, stage):
        rows = [self.rows[key] | dict(booted=key == self.running, staged=self.staged and i == 0)
                for i, key in enumerate(self.order)]
        value = self.machine(*rows)
        if self.fault == 'wrong-staged-slot' and stage == 'r29-update-staged':
            value['bootc']['status']['staged']['ostree']['deploySerial'] = 1
        if self.fault == 'unpinned-stock' and stage == 'previous-28':
            value['rpm']['deployments'][-1]['pinned'] = False
        if self.fault == 'update-stop-unpinned' and stage == 'r29-update-refused':
            value['rpm']['deployments'][-1]['pinned'] = False
        return value

    def boot(self, password, hashed, stage):
        self.events.append((stage, 'F12 Bazzite'))
        if stage != 'release-28':
            self.assert_route(self.guests[-1].process.poll() == 0)
        self.running = self.order[0]
        if stage == 'release-29' and self.fault in ('recovery', 'open-on-recovery', 'not-applied', 'retry-still-r28'):
            self.running = 28
        if stage == 'release-29-retry' and self.fault == 'retry-still-r28':
            self.running = 28
        self.session.start(str(self.running), stage)
        guest = Mock(stage=stage, stopped_events_verified=False, failed_command=False)
        guest.process.poll.return_value = None
        guest.capture_json.side_effect = lambda name, script: self.probe(guest, name, script)
        guest.command.side_effect = lambda name, script: self.command(name, script)
        guest.keys.side_effect = lambda keys: self.keys(keys)
        guest.poweroff.side_effect = lambda name: guest.process.poll.configure_mock(return_value=0)
        self.guests.append(guest)
        try:
            probes.installed_hostname(guest, stage, self.vm)
        except AssertionError:
            guest.close(stage)
            self.audit.check(stage, guest)
            raise
        return guest

    def keys(self, keys):
        if keys == ['ctrl', 'alt', 'f1'] and self.fault != 'vt':
            self.session.vt = 'tty1'
        if keys == ['ctrl', 'alt', 'f3']:
            self.session.vt = 'tty3'

    def command(self, name, script):
        if name.endswith('-path-prepare'):
            import base64
            words = shlex.split(script)
            self.session.write('/run/aresos-path.py', base64.b64decode(words[words.index('printf')+2]).decode())
        if name.endswith('-path-session') or name.endswith('-path-foot'):
            self.assert_route(self.session.vt == 'tty1' and self.session.foot == 1)

    def type_text(self, guest, text, layout):
        self.assert_route(text == 'python3 /run/aresos-path.py\n' and layout == 'de')
        self.session.execute(self.session.Path('/run/aresos-path.py').read_text(), uid=1001)

    def probe(self, guest, name, framed):
        self.events.append((name, 'probe'))
        self.session.write('/sys/class/tty/tty0/active', self.session.vt + '\n')
        if name.endswith('-home') and guest.stage == 'final-29':
            if self.fault == 'corrupt-world':
                self.session.Path(walk.r28.INSTANCE + '/minecraft/saves/' + walk.r28.WORLD + '/level.dat').write_bytes(b'corrupt')
            if self.fault == 'missing-image-targets':
                self.session.share.rename(self.session.absent_share)
        if '-path-' in name:
            script = framed.split("python3 - <<'PY'\n", 1)[1].split('\nPY', 1)[0]
        else:
            words = shlex.split(framed)
            script = words[words.index('python3') + 2]
        state = dict(state='SETUP', reason='setup', ready=False, jvm_pid=None)
        if name.endswith('-save-gate') and self.fault in ('open-on-update', 'open-on-recovery', 'open-on-forward',
                                                           'missing-close-message', 'normal-close'):
            wanted = {'open-on-update': 'r29-update', 'open-on-recovery': 'release-29-recovery',
                      'open-on-forward': 'r29-forward', 'missing-close-message': 'r29-update', 'normal-close': 'r29-update'}[self.fault]
            if name.startswith(wanted + '-reboot'):
                if self.fault in ('missing-close-message', 'normal-close'):
                    state.update(state='RECOVERY', reason='quit')
                else:
                    state.update(state='IN_WORLD', ready=True)

        def run(argv, **kw):
            if argv == [*walk.r28.AS_ARES, '/usr/libexec/aresos-desktop', 'status'] and name.endswith('-hub-ready') \
                    and self.session.now < self.session.hub_ready_at - 15:
                return subprocess.CompletedProcess(argv, 1, '', 'The AresOS desktop supervisor is not running (fixture).\n')
            if argv == [*walk.r28.AS_ARES, '/usr/libexec/aresos-desktop', 'status']:
                if (name, self.fault) == ('r29-update-reboot-save-gate', 'recovery-save-gate'):
                    state.update(state='RECOVERY', reason='jvm_failed')
                if (name, self.fault) == ('release-29-desktop-status', 'prism-failed'):
                    state.update(state='RECOVERY', reason='prism_failed')
                if (name, self.fault) == ('r29-previous-reboot-desktop-status', 'recovery-before-previous-reboot'):
                    state.update(state='RECOVERY', reason='prism_failed')
                if (name, self.fault) == ('final-29-before-game-scope-desktop-status', 'recovery-before-game-scope'):
                    state.update(state='RECOVERY', reason='jvm_failed')
                if name.endswith('-game-scope'):
                    if self.session.jvm and self.fault == 'recovery-game-scope':
                        state.update(state='RECOVERY', reason='prism_failed')
                    elif not self.session.jvm:
                        state.update(state='RECOVERY', reason='killed', latched=True, jvm_pid=None)
                    else:
                        state.update(jvm_pid=4242)
                return subprocess.CompletedProcess(argv, 0, json.dumps(state), '')
            if name.endswith('-save-gate') and state['reason'] == 'quit' \
                    and argv == [*walk.r28.AS_ARES, '/usr/libexec/aresos-desktop', 'explain']:
                message = 'Minecraft was closed. Nothing is wrong.\n' if self.fault == 'normal-close' else 'Other message\n'
                return subprocess.CompletedProcess(argv, 0, message, '')
            return process(argv, **kw)

        process = self.session.run
        with patch.object(self.session, 'run', side_effect=run):
            return json.loads(self.session.execute(script))

    def console(self, guest, *, commands):
        console = Mock(commands=commands)
        console.run.side_effect = lambda word, stage, **kw: self.run(guest, console, word, stage, **kw)
        console.select.side_effect = lambda: self.keys(['ctrl', 'alt', 'f3'])
        return console

    def run(self, guest, console, word, stage, *, expect_stop=False, allow_stop=False):
        self.events.append((stage, word))
        console.select()
        self.assert_route(console.commands[word].endswith('/at ' + word))
        result = []
        if word == 'check':
            if expect_stop:
                self.assert_route(self.session.foot == 0)
                return dict(status='stopped', error=walk.r28.FOOT_STOP, trace=[])
            self.assert_route(self.session.foot > 0)
            if self.running == 28 and self.pending == 'Update' and guest.stage != 'release-28':
                outcome = ' is in place and has not started yet' if self.order[0] == 29 else \
                    ' was not applied: the deployments are as before it, and nothing is waiting'
                result = ['Update to ' + self.r29 + outcome, 'this start was not the default']
            elif self.pending:
                reference = self.r28 if self.running == 28 else self.r29
                if self.fault != 'wrong-confirmation' or self.running != 29:
                    result = [self.pending + ' to ' + reference + ' confirmed after the restart']
                self.pending = None
        if word == 'update':
            if self.fault in ('update-stop', 'update-stop-unpinned'):
                self.assert_route(allow_stop)
                return dict(status='stopped', error='model update failed safely')
            self.order.insert(0, 29)
            self.staged, self.pending = True, 'Update'
            result = ['Signed exact release staged ' + self.r29, 'Running release stays as rollback ' + self.r28,
                      'Older AresOS ' + self.r27 + ' is removed when the update finishes at shutdown', 'pin yes; transaction idle']
        if word == 'title':
            order = [29, 28, 'stock'] if self.staged else self.order
            label = 'Boot menu after the update finishes at shutdown (expected):' if self.staged else 'Boot menu at the next start:'
            if self.fault == 'stale-title' and self.staged:
                order = [28, 27, 'stock']
            result = ['pin yes; transaction idle', 'Previous title INVALID; use this record until the next reorder',
                      label + ' ' + '; '.join(self.rows[k]['container-image-reference-digest'].split(':')[1][:12] for k in order)]
        if word == 'export' and self.fault != 'wrong-export':
            result = ['Tools stick absent: records copied to /run/ares-records with SHA256 readback']
        if word in ('previous', 'forward'):
            self.order = [28, 29, 'stock'] if word == 'previous' else [29, 28, 'stock']
            self.pending = 'Return' if word == 'previous' else 'Forward'
            result = ['Previous AresOS queued for the next start ' + self.r28 if word == 'previous' else
                      'Newest installed AresOS starts next ' + self.r29]
        if word == 'reboot':
            if self.running == 28:
                self.assert_route(self.events[-2] == (stage + '-save-gate', 'probe'))
            if self.staged:
                self.staged = False
                self.order = [28, 27, 'stock'] if self.fault == 'not-applied' else [29, 28, 'stock']
            guest.stopped_events_verified = True
            guest.process.poll.return_value = 0
        return dict(status='passed', result=result)

    def save(self, name, value):
        self.saved[name] = value

    def audit_boot(self, stage, guest):
        guest.close.assert_called_once_with(stage)
        self.events.append((guest.stage, 'audit'))

    def marker(self, audit, stage, **_kw):
        self.assert_route(audit.windows_default is True)
        self.events.append((stage, 'Windows marker'))


class HubClientTest(unittest.TestCase):
    """The walk's stand-in for the mod against the real app helper of R28 (its release source) and of R29."""

    def helper_module(self, source):
        import importlib.machinery
        import types
        folder = pathlib.Path(self.folder.name)
        path = folder / 'aresos-shell'
        path.write_bytes(source)
        loader = importlib.machinery.SourceFileLoader('aresos_shell_hub_fixture', str(path))
        module = types.ModuleType(loader.name)
        with patch.dict(sys.modules, {loader.name: module}):
            loader.exec_module(module)
        module.LOG.disabled = True
        return module

    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)

    def open(self, shell, nonce):
        import threading
        # Each helper gets its own runtime folder: a journal left by another helper would answer this request ID.
        folder = pathlib.Path(tempfile.mkdtemp(dir=self.folder.name))
        started = []
        environ = dict(HOME=str(folder), PATH=vm.SYSTEM_PATH, WAYLAND_DISPLAY='wayland-1', XDG_RUNTIME_DIR=str(folder),
                       DBUS_SESSION_BUS_ADDRESS='unix:path=' + str(folder / 'bus'), ARESOS_LAUNCH_NONCE='x' * 20)

        def popen(argv, **kw):
            started.append((argv, kw))
            return SimpleNamespace(poll=lambda: None, pid=4300, returncode=None)

        launcher = shell.ScopeLauncher(popen=popen, run=lambda *a, **k: subprocess.CompletedProcess(a, 0, '', ''),
                                       environ=environ)
        helper = shell.Helper(str(ROOT / 'os/config/usr/share/aresos/apps'), 'aresdesktop-hub', 'right-nonce-0123456789',
                              str(folder / 'journal.json'), launcher=launcher, executable=lambda path: True)
        self.addCleanup(helper.watcher.stop)
        path = str(folder / 'aresos' / 'shell.sock')
        server = shell.Server(path, helper)
        stop = threading.Event()

        def serve():
            while not stop.is_set():
                server.step(0.05)

        thread = threading.Thread(target=serve, daemon=True)
        thread.start()
        try:
            pinged = subprocess.run([sys.executable, '-I', '-c', probes.HUB_PING, path], capture_output=True, text=True,
                                    timeout=30)
            self.assertEqual(pinged.returncode, 0, pinged.stderr)
            done = subprocess.run([sys.executable, '-I', '-c', probes.HUB_CLIENT], input=json.dumps(dict(
                socket=path, instance='aresdesktop-hub', nonce=nonce, id='aresos-walk-release-28-0a1b2c3d-1', app='terminal')),
                capture_output=True, text=True, timeout=30)
        finally:
            stop.set()
            thread.join(timeout=5)
            server.close()
        self.assertEqual(done.returncode, 0, done.stderr)
        return json.loads(done.stdout), started, environ

    def test_both_helpers_open_the_terminal_in_its_own_app_scope_from_home(self):
        record = json.loads((ROOT / 'os/manifest/releases/28.json').read_text())
        sources = {'28': vm.git_blob(record['source_commit'], 'os/config/usr/libexec/aresos-shell'),
                   '29': (ROOT / 'os/config/usr/libexec/aresos-shell').read_bytes()}
        for release, source in sources.items():
            with self.subTest(release=release):
                shell = self.helper_module(source)
                reply, started, environ = self.open(shell, 'right-nonce-0123456789')
                self.assertEqual(reply['hello'], dict(ok=True, minor=0, error=None, message=None))
                opened = reply['opened']
                self.assertEqual((opened['ok'], opened['app_id'], opened['state'], opened['request_id']),
                                 (True, 'terminal', 'starting', 'aresos-walk-release-28-0a1b2c3d-1'))
                self.assertRegex(opened['launch_id'], '^[0-9a-f]{16}$')
                (argv, kw), = started
                unit = 'app-aresos-terminal-' + opened['launch_id'] + '.scope'
                self.assertRegex(probes.APP_SLICE + unit, probes.TERMINAL_SCOPE)
                self.assertEqual(argv[:8], ['/usr/bin/systemd-run', '--user', '--scope', '--quiet', '--collect',
                                            '--slice=app.slice', '--unit=' + unit, '--description=AresOS app: Terminal'])
                self.assertEqual(argv[-len(vm.HUB_TERMINAL):], vm.HUB_TERMINAL)
                self.assertEqual(kw['cwd'], environ['HOME'])
                for key in probes.SESSION_KEYS:
                    self.assertEqual(kw['env'][key], environ[key])
                self.assertNotIn('ARESOS_LAUNCH_NONCE', kw['env'])

    def test_the_readiness_ping_fails_while_nothing_listens(self):
        import socket
        folder = pathlib.Path(self.folder.name)
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as bound:
            bound.bind(str(folder / 'bound.sock'))  # bound, not listening: the helper before Server() is done
            for path in (folder / 'missing.sock', folder / 'bound.sock'):
                with self.subTest(path=path.name):
                    pinged = subprocess.run([sys.executable, '-I', '-c', probes.HUB_PING, str(path)],
                                            capture_output=True, text=True, timeout=30)
                    self.assertNotEqual(pinged.returncode, 0)
                    self.assertRegex(pinged.stderr, 'FileNotFoundError|ConnectionRefusedError')

    def test_a_wrong_nonce_opens_nothing(self):
        shell = self.helper_module((ROOT / 'os/config/usr/libexec/aresos-shell').read_bytes())
        reply, started, _ = self.open(shell, 'wrong-nonce-0123456789')
        self.assertEqual((reply['hello']['ok'], reply['hello']['error']), (False, 'not_authorized'))
        self.assertNotIn('opened', reply)
        self.assertEqual(started, [])


class CandidateRouteTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.folder.cleanup)
        cls.qualified, cls.records, _ = candidate_fixture(pathlib.Path(cls.folder.name))
        import importlib.util
        path = ROOT / 'control/chrome/packaging/pack.py'
        spec = importlib.util.spec_from_file_location('release29_pack_fixture', path)
        pack = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(pack)
        cls.bundle = pack.pack(ROOT / 'control/chrome/extension')

    @contextlib.contextmanager
    def model(self, fault=None):
        with contextlib.ExitStack() as stack:
            session = Release29Session(self.bundle, fault)
            stack.callback(session.close)
            prepared = SimpleNamespace(records=self.records, commands={5: json.loads(vm.git_blob(walk.TOOLS_V5_COMMIT, 'os/owner-tools/commands.json'))},
                                       inputs=walk.baseline_inputs())
            model = RouteModel(prepared, self.qualified, session, fault)
            # The model's guest has this checkout's helper.
            helper = hashlib.sha256((ROOT / probes.SHELL_HELPER_SOURCE).read_bytes()).hexdigest()
            stack.enter_context(patch.object(probes, 'SHELL_HELPER_RECEIPT_SHA256', helper))
            stack.enter_context(patch.object(vm.time, 'sleep'))
            stack.enter_context(patch.object(vm.td, 'save', side_effect=model.save))
            stack.enter_context(patch.object(vm, 'type_text', side_effect=model.type_text))
            stack.enter_context(patch.object(walk.r28, 'stage_update', side_effect=model.historical_stage))
            stack.enter_context(patch.object(walk, 'served_webui', return_value=walk.ui_hashes()))
            stack.enter_context(patch.object(vm.owner_xhci, 'checkpoint'))
            for name in ('caller', 'window', 'result', 'capture'):
                stack.enter_context(patch.object(walk.CandidateWalk, name, autospec=True, side_effect=getattr(model, name)))
            model.run_route = lambda: walk.rehearsal(model.vm, model.audit, None, 'recovery', 'hash', 'daily', None,
                                                     prepared, qualifying=self.qualified)
            yield model

    def test_full_route_preserves_home_and_audits_every_start(self):
        with self.model('normal-close') as model:
            model.run_route()
            result = model.saved['release-29-deployment-walk']
            self.assertEqual(result['status'], 'passed')
            self.assertEqual(result['retired'], model.route['new_digest'])
            self.assertEqual(result['first_booted'], result['staged'])
            self.assertEqual(result['first_booted'], result['booted'])
            self.assertEqual(result['confirmations'], ['Update to ' + model.r29 + ' confirmed after the restart',
                'Return to ' + model.r28 + ' confirmed after the restart', 'Forward to ' + model.r29 + ' confirmed after the restart'])
            self.assertEqual([stage for stage, event in model.events if event == 'audit'],
                             ['release-28', 'release-29', 'previous-28', 'final-29'])
            self.assertEqual(model.session.launches, 4)
            homes = [model.saved[stage + '-home'] for stage in ('r29-starting-28', 'release-29', 'previous-28', 'final-29')]
            self.assertTrue(all(home['accessible']['saves_writable'] is True for home in homes))
            saves = model.session.Path(walk.r28.INSTANCE_LINKS['minecraft/saves'])
            self.assertFalse((saves / walk.r28.WORLD / '.aresos-rehearsal-write-probe').exists())
            self.assertEqual(len(model.local.installs), 1)
            self.assertEqual(set(model.local.ran), {'r29-tools', 'r29-tools-identical', 'r29-tools-mismatch', 'r29-tools-v5'})
            ordered = [('r29-update', 'update'), ('r29-update-title', 'title'), ('r29-update-export', 'export'),
                       ('r29-update-reboot-save-gate', 'probe'), ('r29-update-reboot', 'reboot'), ('release-29', 'F12 Bazzite'),
                       ('release-29-no-foot-check', 'check'), ('release-29-terminal', 'probe'), ('release-29-check', 'check')]
            self.assertEqual([event for event in model.events if event in ordered], ordered)

    def test_the_tools_receipt_is_the_one_new_record_after_three_earlier_updates(self):
        # Rehearsal 3 (run 46757068402): the R29 routine ran after three tools-update receipts of the route.
        with self.model() as model:
            model.run_route()
            session, candidate = model.session, self.qualified.candidate
            state = model.captured['r29-before-tools-state']['records']
            listing = model.captured['r29-before-tools-records']
            # state(): names relative to /var/lib/ares, every file. diagnostic_reader(): its glob's absolute paths.
            self.assertIn('records/20261201T233704.942784Z-tools-update.json', state)
            self.assertIn('records/.20261201T231807.808471Z-reboot.xw5so3cu.new', state)
            self.assertEqual(sorted(listing), sorted(str(session.Path('/var/lib/ares/' + name))
                                                     for name in state if name.endswith('.json')))
            self.assertTrue(all(pathlib.PurePosixPath(path).is_absolute() for path in listing))
            self.assertEqual(len([path for path in listing if path.endswith('-tools-update.json')]), 3)
            updates = sorted(session.Path('/var/lib/ares/records').glob('*-tools-update.json'))
            new, = [path for path in updates if str(path) not in listing]
            self.assertEqual(len(updates), 4)
            receipt = model.saved['r29-tools-receipt']
            self.assertEqual(receipt, json.loads(new.read_text()))
            self.assertEqual((receipt['previous_version'], receipt['tools_version'], receipt['previous_manifest'],
                              receipt['manifest']), (5, candidate['version'], walk.TOOLS_V5, candidate['fingerprint']))

    def test_the_receipt_read_gets_the_readers_own_listing_never_state_names(self):
        with self.model() as model:
            model.run_route()
            reads = [row.args for row in model.vm.diagnostic_reader.call_args_list]
            self.assertEqual(reads, [(), (model.captured['r29-before-tools-records'], 'tools-update')])
            # What rehearsal 3 handed the reader: the same folders, read by the same reader, stop as the guest did.
            relative = model.captured['r29-before-tools-state']['records']
            with self.assertRaisesRegex(AssertionError, 'Ambiguous owner command records'):
                model.session.execute(vm.diagnostic_reader(relative, 'tools-update'))

    def test_hostname_is_set_once_and_verified_on_every_candidate_route_boot(self):
        with self.model() as model:
            model.run_route()
            self.assertEqual(model.session.hostname_sets, ['aresos-rehearsal'])
            self.assertTrue(model.saved['stock-hostname']['initialized'])
            for stage in ('release-28', 'release-29', 'previous-28', 'final-29'):
                self.assertEqual(model.saved[stage + '-hostname'], dict(initialized=False, static='aresos-rehearsal',
                                 transient='aresos-rehearsal', file='aresos-rehearsal\n'))
                start = model.events.index((stage, 'F12 Bazzite'))
                self.assertEqual(model.events[start + 1], (stage + '-hostname', 'probe'))
            self.assertLess(model.events.index(('release-29-hostname', 'probe')),
                            model.events.index(('release-29-chrome-first-use', 'probe')))
        for fault, stage, kind, value in (
            ('static-hostname-drift', 'previous-28', 'static', 'wrong-static'),
            ('transient-hostname-drift', 'final-29', 'transient', 'changed-by-network'),
        ):
            with self.subTest(fault=fault), self.model(fault) as model:
                with self.assertRaisesRegex(AssertionError, 'installed guest hostname differs at ' + stage):
                    model.run_route()
                self.assertEqual(model.saved[stage + '-hostname'][kind], value)
                self.assertEqual(model.session.hostname_sets, ['aresos-rehearsal'])
                self.assertNotIn('release-29-deployment-walk', model.saved)

    def test_submitted_probes_follow_the_chrome_gate_and_game_order(self):
        with self.model('masked-ordering') as model:
            model.session.wants_target = 'wanted.service'
            model.run_route()
            saved = model.saved
            staged = saved['r29-starting-28-sites-stage']
            self.assertEqual(staged['sha256'], walk.sha256(probes.SYNTHETIC_SITES))
            self.assertEqual(saved['previous-28-sites-hash']['sha256'], staged['sha256'])
            self.assertEqual(saved['release-29-sites-placeholder']['sha256'], walk.sha256(probes.PLACEHOLDER))
            refusals = dict.fromkeys(('tabs', 'read', 'open', 'take'), 'chrome_settings_unavailable')
            self.assertEqual(saved['release-29-chrome-first-use']['refusals'], refusals)
            self.assertEqual(set(saved['release-29-chrome-first-use']['calls']), set(refusals))
            self.assertEqual(saved['release-29-deployment-walk']['chrome_first_use'],
                             dict(refusals=refusals, page_server_hits=0))
            self.assertTrue(saved['release-29-chrome-first-use']['opened'])
            self.assertEqual(saved['release-29-chrome-first-use']['page_server_hits'], 0)
            self.assertEqual(saved['final-29-game-scope']['recoveries']['after']['reason'], 'killed')
            self.assertEqual(model.session.tee_calls, 1)
            self.assertFalse(model.session.Path(probes.STAGED_SITES).exists())
            self.assertEqual(model.session.Path(probes.SITES).read_bytes(), probes.SYNTHETIC_SITES)
            for stage, release in (('r29-starting-28', '28'), ('release-29', '29'),
                                   ('previous-28', '28'), ('final-29', '29')):
                with self.subTest(stage=stage):
                    lines = saved[stage + '-control']['stdout'].splitlines()
                    checks = json.loads(lines[0])
                    self.assertEqual(set(checks), set(probes.receipt_settings()['control_checks'][release]))
                    self.assertEqual(lines[1:-1], ['CONTROL_CHROME_SITES_SHA256 ' + staged['sha256']] if release == '29' else [])
                    graph = saved[stage + '-control-login']['graph']
                    self.assertIn('masked.service', graph)
                    self.assertIn('wanted.service', graph)
                    self.assertEqual(saved[stage + '-session']['theme'], probes.THEMES[release])
                    if release == '29':
                        self.assertEqual(saved[stage + '-shell-helper'], probes.shell_helper_expected())
                        self.assertEqual(saved[stage + '-prism-handler']['handler'], probes.PRISM_DESKTOP)
                        self.assertEqual(checks['gh']['value']['version'], probes.gh_version())
                    else:
                        self.assertNotIn(stage + '-shell-helper', saved)
                        self.assertNotIn(stage + '-prism-handler', saved)
                    self.assertEqual(saved[stage + '-terminal-path']['path'], vm.DAILY_PATH)
                    self.assertEqual(saved[stage + '-polkit-sweep']['session_active'], 'yes')
                    self.assertTrue(saved[stage + '-package21-rules']['sudo_n_refused'])
            game = saved['final-29-game-scope']
            self.assertEqual(game['memory_high'], '2684354560')
            self.assertTrue(game['in_scope'])
            order = list(saved)
            self.assertLess(order.index('release-29-sites-placeholder'), order.index('release-29-chrome-first-use'))
            self.assertLess(order.index('release-29-chrome-first-use'), order.index('release-29-control'))
            self.assertLess(order.index('final-29-control'), order.index('final-29-control-login'))
            self.assertLess(order.index('final-29-control-login'), order.index('final-29-game-scope'))
            self.assertNotIn('release-29-game-scope', saved)
            for checkpoint, before, after in (
                ('r29-previous-reboot', ('r29-previous-title', 'title'), ('r29-previous-reboot', 'reboot')),
                ('final-29-before-game-scope', ('final-29-control-login', 'probe'), ('final-29-game-scope', 'probe')),
            ):
                status = checkpoint + '-desktop-status'
                start = model.events.index(before)
                self.assertEqual(model.events[start + 1:start + 3], [(status, 'probe'), after])
                self.assertEqual(saved[status], dict(state='SETUP', reason='setup'))

    def test_historical_r28_control_guard_does_not_follow_wants(self):
        with self.model('wanted-control') as model:
            guest = SimpleNamespace(capture_json=model.session.capture)
            result = walk.r28.control(guest, 'release-28', model.vm)
            graph = result['login']['graph']
            self.assertNotIn('Wants', graph['greetd.service']['properties'])
            self.assertNotIn('aresos-toold.service', graph)

    def test_login_accepts_a_wanted_mask_and_decodes_escaped_unit_names(self):
        for fault in ('masked-ordering', 'escaped-login-unit'):
            with self.subTest(fault=fault), self.model(fault) as model:
                session = model.session
                if fault == 'masked-ordering':
                    session.wants_target = 'masked.service'

                def capture(_stage, command):
                    words = shlex.split(command)
                    return json.loads(session.execute(words[words.index('python3') + 2]))

                probes.control(SimpleNamespace(capture_json=capture), 'r29-starting-28', model.vm)
                graph = model.saved['r29-starting-28-control-login']['graph']
                if fault == 'masked-ordering':
                    self.assertEqual(graph['greetd.service']['properties']['Wants'], 'masked.service')
                    self.assertEqual(graph['masked.service']['properties']['LoadState'], 'masked')
                else:
                    self.assertIn(r'system-systemd\x2dzram\x2dsetup.slice', graph)

    def test_terminal_uses_same_pid_and_retries_only_an_early_exit(self):
        with self.model('late-monitor') as model:
            model.run_route()
            terminal = model.saved['release-28-terminal']
            first, second = terminal['attempts']
            self.assertEqual((first['started'], first['survived']), (['50'], []))
            self.assertNotIn('foot', first)
            self.assertEqual(second['started'], second['survived'])
            self.assertEqual(terminal['pid'], int(second['survived'][0]))
            self.assertEqual(len(set(model.session.hub_requests)), model.session.launches)
        for fault, (message, launches) in TERMINAL_FAILURES.items():
            with self.subTest(fault=fault), self.model(fault) as model:
                with self.assertRaisesRegex(AssertionError, message):
                    model.run_route()
                self.assertEqual(model.session.launches, launches)
                self.assertEqual(len(model.saved['release-28-terminal']['attempts']), launches)
                self.assertEqual(model.events[-1], ('release-28', 'audit'))
                if fault == 'cwd':
                    row, = model.saved['release-28-terminal']['attempts']
                    self.assertEqual((row['foot_cwd'], row['shell_cwd']), ('/', '/'))
                if fault == 'extra-shell':
                    self.assertEqual(model.session.shell_reads, 20)

    def test_the_walk_waits_for_setup_and_a_listening_helper_before_ending_the_setup_foot(self):
        with self.model('late-helper') as model:
            model.run_route()
            probed = [name for name, event in model.events if event == 'probe']
            for stage in ('release-28', 'release-29', 'previous-28', 'final-29'):
                with self.subTest(stage=stage):
                    ready = model.saved[stage + '-hub-ready']
                    # 5 s no supervisor, 5 s no helper, 10 s refused, then ready.
                    self.assertEqual((ready['ready'], ready['polls']), (True, 21))
                    self.assertEqual(ready['last']['status']['state'], 'SETUP')
                    self.assertEqual(ready['last']['connect'], dict(socket='/run/user/1001/aresos/shell.sock', status=0, stderr=''))
                    self.assertEqual((ready['helper']['pid'], ready['helper']['loginuid']), ('45', '1001'))
                    self.assertLess(probed.index(stage + '-hub-ready'), probed.index(stage + '-end-foot'))
                    self.assertLess(probed.index(stage + '-end-foot'), probed.index(stage + '-terminal'))
                    row, = model.saved[stage + '-terminal']['attempts']
                    self.assertEqual(row['started'], row['survived'])
            self.assertEqual(model.session.launches, 4)

    def test_a_desktop_that_never_gets_ready_stops_within_the_bound(self):
        for fault, seen in READY_FAILURES.items():
            with self.subTest(fault=fault), self.model(fault) as model:
                with self.assertRaisesRegex(AssertionError, 'STOP: the desktop did not reach SETUP with a connectable app '
                                            'helper within 300 s at release-28: .*' + seen):
                    model.run_route()
                ready = model.saved['release-28-hub-ready']
                self.assertEqual((ready['ready'], ready['polls']), (False, probes.HUB_READY_SECONDS))
                self.assertNotIn('error', ready)
                # Nothing ended the SETUP foot or asked the helper to open anything.
                self.assertNotIn(('release-28-end-foot', 'probe'), model.events)
                self.assertEqual(model.session.launches, 0)
                self.assertEqual(model.events[-1], ('release-28', 'audit'))

    def test_a_late_foot_is_watched_from_when_it_appears(self):
        with self.model('late-foot') as model:
            model.run_route()
            row, = model.saved['release-28-terminal']['attempts']
            self.assertEqual((row['started'], row['survived']), (['50'], ['50']))
            self.assertEqual(model.saved['release-28-terminal']['pid'], 50)
            self.assertEqual(model.session.launches, 4)

    def test_terminal_checks_the_shell_cwd_even_when_foot_moves_to_root(self):
        for fault, reads in ((None, 4), ('late-shell', 5), ('temporary-extra-shell', 5)):
            with self.subTest(fault=fault), self.model(fault) as model:
                model.run_route()
                self.assertEqual(model.session.shell_reads, reads)
                for stage in ('release-28', 'release-29', 'previous-28', 'final-29'):
                    row, = model.saved[stage + '-terminal']['attempts']
                    self.assertEqual(row['children'], ['52'])
                    self.assertEqual(row['shell_exe'], '/usr/bin/bash')
                    self.assertEqual((row['foot_cwd'], row['shell_cwd']), ('/', '/var/home/ares'))

    def test_terminal_opens_through_the_hub_in_his_session(self):
        with self.model() as model:
            model.run_route()
            saved = model.saved
            for stage in ('release-28', 'release-29', 'previous-28', 'final-29'):
                with self.subTest(stage=stage):
                    terminal = saved[stage + '-terminal']
                    row, = terminal['attempts']
                    self.assertEqual(terminal['route'], "the hub's launch path: aresos-shell open_app terminal")
                    self.assertEqual(row['reply']['hello'], dict(ok=True, minor=0, error=None, message=None))
                    self.assertEqual(row['socket'], '/run/user/1001/aresos/shell.sock')
                    self.assertRegex(probes.APP_SLICE + row['unit'], probes.TERMINAL_SCOPE)
                    self.assertEqual(terminal['walk_shell']['loginuid'], '1000')
                    for name in ('foot', 'shell'):
                        self.assertEqual((row[name]['loginuid'], row[name]['sessionid'], row[name]['cgroup']),
                                         ('1001', '3', probes.APP_SLICE + row['unit']))
                        self.assertEqual(row[name]['env']['DBUS_SESSION_BUS_ADDRESS'], model.session.BUS)
                    self.assertNotIn(model.session.NONCE, json.dumps(terminal))
            for stage in ('r29-tools', 'r29-tools-identical', 'r29-tools-mismatch', 'r29-tools-v5'):
                with self.subTest(stage=stage):
                    seen = saved[stage + '-caller-session']
                    self.assertEqual(seen['terminal']['cgroup'], probes.APP_SLICE + saved['release-28-terminal']['attempts'][0]['unit'])
            self.assertEqual(len(set(model.session.hub_requests)), 4)

    def test_a_caller_outside_his_session_stops_before_its_result_is_used(self):
        with self.model('serial-caller') as model:
            with self.assertRaisesRegex(AssertionError, "the caller did not run in his session at r29-tools "
                                        "\\(caller: login uid 1000 is not ares's 1001; caller: audit session 7 is not "
                                        "his graphical session's 3; caller: cgroup /user.slice/user-1000.slice/session-7.scope "
                                        "is not /user.slice/user-1001.slice/user@1001.service/app.slice/app-aresos-terminal-"):
                model.run_route()
            self.assertIn('r29-tools-caller-session', model.saved)
            self.assertNotIn('r29-tools-receipt', model.saved)
            self.assertEqual(model.events[-1], ('release-28', 'audit'))

    def chrome_first_use(self, session):
        session.write('/etc/hostname', 'aresos-rehearsal\n')
        session.start('29', 'release-29')
        session.write('/sys/class/tty/tty0/active', 'tty1\n')
        session.write(probes.STAGED_SITES, probes.SYNTHETIC_SITES.decode())
        source = probes.DESKTOP_ENV + (ROOT / probes.CHROME_FIRST_USE).read_text()
        args = (probes.SITES, probes.STAGED_SITES, walk.sha256(probes.SYNTHETIC_SITES),
                probes.REFUSALS, probes.PLACEHOLDER, probes.SYNTHETIC_SITES)
        return json.loads(session.execute(source + '\nmain' + repr(args)))

    def test_chrome_first_use_retries_only_the_transient_tab_replies(self):
        for code in ('transport_error', 'service_busy'):
            with self.subTest(code=code), self.model() as model:
                session = model.session
                session.chrome_wait_codes.append(code)
                session.chrome_after_write_codes.append(code)
                state = session.Path('/var/lib/aresos-tools/control.sqlite')
                with contextlib.closing(sqlite3.connect(state)) as db, db:
                    db.execute('CREATE TABLE kv (k TEXT PRIMARY KEY, v TEXT NOT NULL)')
                    db.execute('INSERT INTO kv VALUES (?, ?)', ('chrome:qualification_fetch', json.dumps(
                        dict(time=1, result='Verified record accepted.'))))
                result = self.chrome_first_use(session)
                self.assertTrue(result['opened'], result)
                self.assertEqual(result['qualification_fetch'], 'Verified record accepted.')
                self.assertEqual(result['refusals'], probes.REFUSALS)
                self.assertEqual(session.chrome_tab_calls, dict(closed=4, opened=2))
                self.assertEqual([row['reply'].get('error', {}).get('code')
                                  for row in result['connection_replies'] if row['reply']],
                                 ['chrome_unavailable', code, probes.REFUSALS['tabs']])
                self.assertEqual(len(result['after_write_replies']), 2)

    def test_chrome_first_use_requires_the_tab_chrome_started_on(self):
        for fault, error, calls in ((None, None, 1), ('chrome-late-tab', None, 2),
                                    ('chrome-no-tabs', 'did not list the tab Chrome started on', 60),
                                    ('chrome-other-tab', 'did not list the tab Chrome started on', 60)):
            with self.subTest(fault=fault), self.model(fault) as model:
                session = model.session
                result = self.chrome_first_use(session)
                start = result['start_page']
                self.assertRegex(start, r'^http://127\.0\.0\.1:[0-9]+/r29-start$')
                self.assertEqual(session.chrome_start, start)
                self.assertEqual(result['start_page_hits'], 1)
                self.assertEqual(result['refusals'], probes.REFUSALS)
                self.assertEqual(result['page_server_hits'], 0)
                self.assertEqual(session.chrome_tab_calls['opened'], calls)
                if error:
                    self.assertIn(error, result['error'])
                    self.assertIsNone(result['start_tab'])
                    self.assertTrue(session.Path(probes.STAGED_SITES).exists())
                else:
                    self.assertNotIn('error', result)
                    self.assertEqual(result['start_tab'], dict(tab=1, address=start))
                    self.assertIn('  1 his * "R29 rehearsal" ' + start, result['after_write']['reply']['data']['untrusted_content']['list'])

    def test_chrome_first_use_stops_on_other_codes_or_exhausted_retries(self):
        for phase, codes, calls, message in (
            ('wait', ['qualification_failed'], dict(closed=1, opened=0), 'did not reach the closed settings gate'),
            ('wait', ['service_busy'] * 151, dict(closed=150, opened=0), 'did not reach the closed settings gate'),
            ('after_write', ['qualification_failed'], dict(closed=3, opened=1), 'tabs did not open'),
            ('after_write', ['transport_error'] * 4, dict(closed=3, opened=3), 'tabs did not open'),
        ):
            with self.subTest(phase=phase, codes=codes[:1]), self.model() as model:
                session = model.session
                if phase == 'wait':
                    session.chrome_wait_codes = codes
                else:
                    session.chrome_after_write_codes = codes
                result = self.chrome_first_use(session)
                self.assertIn(message, result['error'])
                self.assertNotIn('qualification_fetch', result)
                self.assertEqual(session.chrome_tab_calls, calls)

    def test_control_stops_on_bad_state_and_saves_its_actual_results(self):
        for fault, (error, stage, diagnostic) in CONTROL_FAILURES.items():
            with self.subTest(fault=fault), self.model(fault) as model:
                with self.assertRaisesRegex(AssertionError, error):
                    model.run_route()
                self.assertIn(diagnostic, model.saved)
                self.assertEqual(model.events[-1], (stage, 'audit'))
                if fault == 'missing-check':
                    self.assertNotIn(stage + '-control-login', model.saved)
                if fault == 'gate-reached-page':
                    self.assertEqual(model.saved[diagnostic]['page_server_hits'], 1)
                    self.assertEqual(model.session.tee_calls, 0)

    def test_theme_font_privilege_and_game_failures_are_retained(self):
        cases = [('theme', 'labwc theme differs', 'r29-starting-28-session'),
                 ('fontconfig', 'fontconfig differs', 'r29-starting-28-session'),
                 ('shell-helper-bytes', 'R29 shell helper differs', 'release-29-shell-helper'),
                 ('prism-default', 'Prism callback handler differs', 'release-29-prism-handler'),
                 ('wheel', 'ares_in_wheel', 'r29-starting-28-package21-rules'),
                 ('polkit', 'beyond the reviewed list', 'r29-starting-28-polkit-sweep')]
        for fault, error, diagnostic in cases:
            with self.subTest(fault=fault), self.model(fault) as model, self.assertRaisesRegex(AssertionError, error):
                try:
                    if fault == 'theme':
                        start = model.session.start

                        def bad_theme(release, stage):
                            start(release, stage)
                            model.session.write('/usr/share/aresos/labwc/rc.xml',
                                                '<labwc_config><theme><name>AresOS</name></theme></labwc_config>')

                        model.session.start = bad_theme
                    model.run_route()
                finally:
                    self.assertIn(diagnostic, model.saved)
        for bad_value in ('max', '2684354559'):
            with self.subTest(memory_high=bad_value), self.model() as model:
                group = '/user.slice/user-1001.slice/user@1001.service/aresos.slice/aresos-game-fixture.scope'
                model.session.write('/sys/fs/cgroup' + group + '/memory.high', bad_value)
                with self.assertRaisesRegex(AssertionError, 'memory.high'):
                    model.run_route()
                self.assertEqual(model.saved['final-29-game-scope']['memory_high'], bad_value)
        with self.model() as model:
            model.session.write('/proc/4242/cgroup', '0::/user.slice/app.slice/fixture.scope\n')
            model.session.write('/sys/fs/cgroup/user.slice/app.slice/fixture.scope/memory.high', '2684354560')
            with self.assertRaisesRegex(AssertionError, 'JVM is not in its game scope'):
                model.run_route()
            self.assertFalse(model.saved['final-29-game-scope']['in_scope'])

    def test_host_receipt_rejects_changed_settings_or_each_omitted_source(self):
        receipt = walk.read_json(ROOT / walk.HOST_WALK_RECEIPT)
        walk.check_host_receipt(receipt)
        paths = {row['path'] for row in receipt['sources']}
        self.assertTrue({'os/ci/release29_walk.py', 'docs/INSTALL.md', 'docs/EMERGENCY.md',
                         'docs/INSTALL-REFERENCE.md', 'docs/INSTALL-PROCEDURES.md'} <= paths)
        for index, row in enumerate(receipt['sources']):
            with self.subTest(path=row['path']), self.assertRaisesRegex(AssertionError, 'missing sources: ' + row['path']):
                walk.check_host_receipt(dict(receipt, sources=receipt['sources'][:index] + receipt['sources'][index + 1:]))
        wrong = dict(receipt['probe_settings'], control_checks={'28': list(probes.SERVICE_CHECKS)})
        with self.assertRaisesRegex(AssertionError, 'probe settings differ'):
            walk.check_host_receipt(dict(receipt, probe_settings=wrong))

    def test_unexpected_desktop_recovery_retains_bounded_evidence_and_stops_without_retry(self):
        names = ['explain', 'desktop.log', 'journal', 'PrismLauncher-0.log']
        for fault, probe, boot, message, next_step in (
            ('prism-failed', 'release-29-desktop-status', 'release-29', 'prism_failed',
             ('release-29-chrome-first-use', 'probe')),
            ('recovery-before-previous-reboot', 'r29-previous-reboot-desktop-status', 'release-29',
             'desktop recovery at r29-previous-reboot \\(prism_failed\\)', ('r29-previous-reboot', 'reboot')),
            ('recovery-before-game-scope', 'final-29-before-game-scope-desktop-status', 'final-29',
             'desktop recovery at final-29-before-game-scope \\(jvm_failed\\)', ('final-29-game-scope', 'probe')),
            ('recovery-save-gate', 'r29-update-reboot-save-gate', 'release-28', 'Minecraft close',
             ('r29-update-reboot', 'reboot')),
            ('recovery-game-scope', 'final-29-game-scope', 'final-29', 'prism_failed',
             ('final-unattended-windows', 'Windows marker')),
        ):
            with self.subTest(fault=fault), self.model(fault) as model:
                with self.assertRaisesRegex(AssertionError, 'STOP: .*' + message):
                    model.run_route()
                row = model.saved[probe]
                if probe == 'final-29-game-scope':
                    row = row['recoveries']['before']
                evidence = row.get('recovery', row.get('evidence'))
                self.assertEqual(list(evidence), names)
                self.assertEqual(model.session.recovery_commands[:4], names)
                self.assertEqual(len(evidence['explain']['output']), 4096)
                self.assertTrue(evidence['explain']['output'].endswith('Prism could not start'))
                self.assertEqual(len(evidence['journal']['output']), 4096)
                self.assertEqual(evidence['desktop.log']['output'], 'desktop.log tail')
                if fault == 'recovery-save-gate':
                    self.assertEqual(evidence['PrismLauncher-0.log'], dict(status=1, output='', stderr='No such file'))
                else:
                    self.assertEqual(evidence['PrismLauncher-0.log']['output'], 'PrismLauncher-0.log tail')
                self.assertNotIn(next_step, model.events)
                self.assertNotIn(('release-29-retry', 'F12 Bazzite'), model.events)
                self.assertNotIn('release-29-deployment-walk', model.saved)
                self.assertEqual(model.events[-1], (boot, 'audit'))

    def test_failed_start_may_retry_once_after_the_r28_save_gate(self):
        with self.model('recovery') as model:
            with self.assertRaisesRegex(AssertionError, 'did not boot on the first unattended start'):
                model.run_route()
            result = model.saved['release-29-deployment-walk']
            self.assertEqual(result['status'], 'not-qualifying')
            self.assertEqual(result['first_booted'], model.r28.split('@')[1])
            self.assertEqual(result['booted'], model.r29.split('@')[1])
            stages = [stage for stage, event in model.events if event in ('reboot', 'audit', 'F12 Bazzite')]
            self.assertIn('release-29-recovery-reboot', stages)
            self.assertEqual(stages[stages.index('release-29-recovery-reboot') + 1:][:2], ['release-29', 'release-29-retry'])
        with self.model('not-applied') as model, self.assertRaisesRegex(AssertionError, 'was not applied'):
            try:
                model.run_route()
            finally:
                self.assertNotIn(('r29-previous', 'previous'), model.events)
                self.assertNotIn(('release-29-recovery-reboot', 'reboot'), model.events)
                self.assertIn(('release-29', 'audit'), model.events)
                self.assertEqual(model.saved['release-29-deployment-walk']['status'], 'not-qualifying')

    def test_second_r28_start_audits_and_stops_without_retrying_again(self):
        with self.model('retry-still-r28') as model:
            with self.assertRaisesRegex(AssertionError, 'did not start after the recovery restart'):
                model.run_route()
            self.assertEqual(model.saved['release-29-deployment-walk']['status'], 'not-qualifying')
            self.assertEqual([stage for stage, event in model.events if event == 'reboot'],
                             ['r29-update-reboot', 'release-29-recovery-reboot'])
            self.assertEqual(model.events[-1], ('release-29-retry', 'audit'))

    def test_read_only_saves_fail_on_either_release(self):
        for stage in ('release-28', 'release-29'):
            with self.subTest(stage=stage), self.model() as model:
                saves = model.session.Path(walk.r28.INSTANCE_LINKS['minecraft/saves'])
                world = saves / walk.r28.WORLD
                path_open = model.session.Path.open
                writes = []

                def open_file(path, mode='r', *args, **kwargs):
                    if path.is_relative_to(saves) and mode == 'xb' and model.guests[-1].stage == stage:
                        writes.append(path)
                        raise OSError(errno.EROFS, os.strerror(errno.EROFS))
                    return path_open(path, mode, *args, **kwargs)

                with patch.object(model.session.Path, 'open', open_file), \
                        self.assertRaisesRegex(AssertionError, 'Read-only file system'):
                    model.run_route()
                self.assertEqual(writes, [world / '.aresos-rehearsal-write-probe'])
                self.assertEqual((world / 'level.dat').read_bytes(), bytes.fromhex(walk.r28.WORLD_FILES['level.dat']))
                self.assertEqual(model.events[-1], (stage, 'audit'))
                self.assertNotIn('release-29-deployment-walk', model.saved)

    def test_route_stops_and_audits_on_each_failure(self):
        cases = [('cached-ticket', 'kept a ticket', 'release-28'), ('tools-drift', 'changed installed tools', 'release-28'),
                 ('update-stop', 'update was refused', 'release-28'), ('update-stop-unpinned', 'pin lost', 'release-28'),
                 ('wrong-staged-slot', 'staged deployment', 'release-28'),
                 ('stale-title', 'wrong boot order', 'release-28'), ('wrong-export', 'no-stick export', 'release-28'),
                 ('open-on-update', 'Minecraft close', 'release-28'), ('missing-close-message', 'Minecraft close', 'release-28'),
                 ('open-on-recovery', 'Minecraft close', 'release-29'), ('wrong-confirmation', 'was not confirmed', 'release-29'),
                 ('unpinned-stock', 'pin lost', 'previous-28'), ('open-on-forward', 'Minecraft close', 'previous-28'),
                 ('corrupt-world', 'world contents', 'final-29'), ('missing-image-targets', 'inaccessible', 'final-29')]
        for fault, error, stage in cases:
            with self.subTest(fault=fault), self.model(fault) as model, self.assertRaisesRegex(AssertionError, error):
                try:
                    model.run_route()
                finally:
                    self.assertEqual(model.events[-1], (stage, 'audit'))
                    if fault == 'open-on-recovery':
                        self.assertEqual(model.saved['release-29-deployment-walk']['status'], 'not-qualifying')
                    else:
                        self.assertNotIn('release-29-deployment-walk', model.saved)
                    model.guests[-1].poweroff.assert_not_called()

    def test_console_returns_a_recorded_stop_only_when_the_route_accepts_it(self):
        console = object.__new__(vm.Console)
        console.guest = Mock(owner_layout='de')
        stopped = dict(status='stopped', error='fixture refusal')
        console.guest.capture_json.return_value = stopped
        console.commands = {'update': 'sudo /var/lib/ares/at update'}
        console.select = console.prompt = console.visible = Mock()
        console.records = Mock(return_value=[])
        with patch.object(vm.owner_xhci, 'checkpoint'), patch.object(vm.owner_xhci, 'context'), \
                patch.object(vm.owner_xhci, 'guard', return_value='pass'), patch.object(vm.td, 'save') as evidence:
            with self.assertRaisesRegex(AssertionError, 'Owner command failed'):
                console.run('update', 'fixture')
            self.assertEqual(console.run('update', 'fixture', allow_stop=True), stopped)
        self.assertIn(call('fixture-owner-diagnostics', stopped), evidence.call_args_list)
        console.guest.screenshot.assert_not_called()


if __name__ == '__main__':
    unittest.main()
