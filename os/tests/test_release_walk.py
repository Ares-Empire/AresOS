"""Package 375 host walk. Commands reach only fixtures in the scratch directory."""

import contextlib
import io
import json
import os
import pathlib
import shlex
import signal
import subprocess
import sys
import tempfile
import time
from types import SimpleNamespace
import unittest
from unittest import mock

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / 'ci'))
import owner_vm
import registry_auth
import release28_walk as r28
import release_baseline as baseline
import release_walk as walk
import release_walk_read
import tools_local


class CheckoutTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temporary = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temporary.cleanup)
        cls.directory = pathlib.Path(temporary.name)
        cls.records = dict(registry_auth.historical_records(), **{'29': baseline.record_29()})
        historical = r28.standin_origin(cls.directory / 'r28', cls.records['28'])
        cls.v7 = baseline.released_v7(cls.directory / 'v7', historical, cls.records['29'])
        cls.route = walk.route_for('release-trial', cls.records)
        pin = r28.git('show', 'HEAD:os/manifest/release.json')
        mode = 'release-trial' if json.loads(pin)['tag'].startswith('29-') else 'release-qualify'
        pinned_route = walk.route_for(mode, dict(cls.records, **{'30': pin}))
        cls.candidate = walk.prepare_candidate(cls.directory / 'candidate', cls.v7, 'HEAD', pinned_route)

    def test_trial_and_qualify_differ_only_in_route_data(self):
        self.assertEqual(self.route.stages, (1, 2, 3, 4, 7))
        self.assertFalse(self.route.checks_after_start)
        target = dict(json.loads(self.records['29']), tag='30-' + 'a' * 40, reference='image@sha256:' + 'b' * 64)
        qualify = walk.route_for('release-qualify', dict(self.records, **{'30': json.dumps(target).encode()}))
        self.assertTrue(qualify.checks_after_start)
        self.assertEqual(qualify.stages, tuple(range(1, 9)))
        self.assertEqual((self.route.before.number, self.route.after.number), ('28', '29'))
        self.assertEqual((qualify.before.number, qualify.after.number), ('29', '30'))

    def test_the_uploaded_bundle_contains_the_exact_published_checkout(self):
        with tempfile.TemporaryDirectory() as folder:
            repo = pathlib.Path(folder) / 'received'
            subprocess.run(['git', 'clone', '--quiet', '--branch', 'main', str(self.candidate['bundle']), str(repo)], check=True)
            head = self.candidate['commits']['announced']
            equality = walk.verify_guest_checkout(repo, head, 'HEAD')
            self.assertEqual(equality[walk.AFTER_UPDATE]['mode'], '100755')
            self.assertEqual(r28.git('rev-parse', 'HEAD^', source=repo).decode().strip(), self.v7['commits']['announced'])
            for path in walk.GUEST_CHECKOUT:
                with self.subTest(path=path):
                    if path == walk.AFTER_UPDATE:
                        r28.git('update-index', '--chmod=-x', path, source=repo)
                    elif path.endswith('owner-tools'):
                        r28.git('rm', '--quiet', 'os/owner-tools/result.py', source=repo)
                    else:
                        (repo / path).write_text('mutated input\n')
                        r28.git('add', path, source=repo)
                    changed = r28.git('write-tree', source=repo).decode().strip()
                    with self.assertRaisesRegex(AssertionError, 'differs from the branch'):
                        walk.verify_guest_checkout(repo, changed, 'HEAD')
                    r28.git('reset', '--quiet', '--hard', head, source=repo)

    def test_baseline_inputs_are_independent_of_candidate_wiring_and_payload(self):
        paths = {row['path'] for row in baseline.inputs()}
        self.assertFalse(paths & {'os/ci/release_walk.py', 'os/manifest/release.json', '.github/workflows/os-image.yml',
                                  str(walk.HOST_RECEIPT), r28.GUIDE, walk.AFTER_UPDATE})
        self.assertTrue({'os/ci/release_baseline.py', 'os/ci/owner_vm.py', 'os/manifest/releases/29.json',
                         'os/ci/current_release.py', 'os/ci/current-release.json', 'os/ci/installer_webui.py',
                         'os/manifest/installer-isos.json'} <= paths)

    def test_baseline_checks_its_receipt_before_publishing_it(self):
        state = SimpleNamespace(order=[], identities={}, installed={'phase': 'complete'})
        prepared = SimpleNamespace(inputs=[], registry={}, iso={}, tools={}, records=self.records, times=SimpleNamespace(stages=[]))
        vm = SimpleNamespace(td=mock.Mock())
        with (
            mock.patch.object(baseline, 'inputs', return_value=[]),
            mock.patch.object(registry_auth, 'baseline_run', return_value={}),
            mock.patch.object(baseline.r29, 'served_webui', return_value={}),
            mock.patch.object(baseline, 'check_receipt', side_effect=AssertionError('stale proof')) as check,
        ):
            with self.assertRaisesRegex(AssertionError, 'stale proof'):
                baseline.write_receipt(vm, prepared, state)
            vm.td.save.assert_not_called()
            check.side_effect = None
            baseline.write_receipt(vm, prepared, state)
        self.assertEqual(vm.td.save.call_args.args, ('release-baseline', check.call_args.args[1]))


# The real caller reads commands from a small Git checkout. Only paths to the fixture and the three owner
# operations are mapped. Neither system sudo, the installed tools nor any OS update command is reachable.
STANDIN_SUDO = '''#!/usr/bin/bash
if [[ $1 == -n ]]; then exit 1; fi
case "$CASE" in
cancel|unanswered) echo 'sudo: no password was provided' >&2; exit 1 ;;
wrong) printf 'Sorry, try again.\nSorry, try again.\nsudo: 3 incorrect password attempts\n' >&2; exit 1 ;;
esac
shift 4
exec "$@"
'''

STANDIN_AT = '''#!/usr/bin/bash
case "$*" in
install) echo 'PASS install'; echo "manifest SHA256 $FINGERPRINT" ;;
check)
  case "$CASE" in
  busy) echo 'STOP: Another owner command is running'; exit 75 ;;
  superseded) echo 'STOP: These tools are not the installed entry'; exit 1 ;;
  check-stop) echo 'STOP: check was refused'; exit 1 ;;
  esac
  echo 'PASS check';;
update)
  case "$CASE" in
  after-cut) echo 'STOP: Help decides a repeat; nothing was changed'; exit 1 ;;
  staged) echo 'STOP: update waits for the restart: restart first'; exit 1 ;;
  esac
  echo 'PASS update';;
'update again') echo 'PASS update again';;
*) exit 92 ;;
esac
'''


class LiveInstallerTest(unittest.TestCase):
    def test_the_offline_installer_takes_the_hosts_signature_proof(self):
        import two_disk_vm as td
        env = dict(GITHUB_SHA='ab' * 20, GITHUB_RUN_ID='1234', GITHUB_RUN_ATTEMPT='1', REHEARSAL_PACKAGE='375')
        records = {**registry_auth.historical_records(), '29': baseline.record_29()}
        with mock.patch.dict(os.environ, env), tempfile.TemporaryDirectory() as tmp:
            proof = dict(status='passed', **registry_auth.baseline_run(), visibility='private', auth_kind='job-token',
                         owner_token_used=False, targets=[
                dict(registry_auth.historical_row(version, json.loads(raw), baseline.r29.sha256(raw)),
                     signature_sha256='cd' * 32) for version, raw in records.items()])
            guest = mock.Mock()
            with mock.patch.object(baseline.r29, 'read_json', return_value=proof), \
                    mock.patch.object(td, 'EVIDENCE', pathlib.Path(tmp)), \
                    mock.patch.object(td, 'substitute_stock', side_effect=RuntimeError('stock rewind reached')):
                with self.assertRaisesRegex(RuntimeError, 'stock rewind reached'):
                    td.live_inventory(guest, 'install')
                guest.command.assert_not_called()
                saved = json.loads((pathlib.Path(tmp) / 'install-release-signature-proof.json').read_text())
                self.assertEqual(saved['reference'], json.loads(records['13'])['reference'])
                for version in records:
                    stale = dict(proof, targets=[row for row in proof['targets'] if row['version'] != version])
                    with self.subTest(missing=version), mock.patch.object(baseline.r29, 'read_json', return_value=stale):
                        with self.assertRaises((AssertionError, ValueError)):
                            td.live_inventory(guest, 'install')


class CallerTest(unittest.TestCase):
    def run_script(self, stage, entry):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            checkout = root / 'checkout'
            (checkout / 'os/owner-tools').mkdir(parents=True)
            (root / 'out').mkdir()
            subprocess.run(['git', 'init', '--quiet', '--initial-branch=main', str(checkout)], check=True)
            published = json.loads(pathlib.Path('os/owner-tools/commands.json').read_text())
            fingerprint = walk.r29.sha256(pathlib.Path('os/owner-tools/payload/SHA256SUMS').read_bytes())
            folder = root / 'ares-tools'
            sudo = root / 'fake-sudo'
            sudo.write_text(STANDIN_SUDO)
            sudo.chmod(0o700)
            entry_path = root / 'installed' / ('tools-' + fingerprint) / 'at'
            entry_path.parent.mkdir(parents=True)
            entry_path.write_text(STANDIN_AT)
            entry_path.chmod(0o700)
            payload = checkout / 'os/owner-tools/payload'
            payload.mkdir()
            for path in pathlib.Path('os/owner-tools/payload').rglob('*'):
                rel = path.relative_to('os/owner-tools/payload')
                if path.is_dir():
                    (payload / rel).mkdir(exist_ok=True, parents=True)
                else:
                    (payload / rel).write_bytes(path.read_bytes())
            # Keep the real payload verification. Just after it, map the relative install call to the stand-in.
            entries = {}
            for name in ('tools-folder', entry):
                entries[name] = (published[name].replace('/var/home/ares/AresOS', str(checkout))
                    .replace('/var/home/ares/ares-tools', str(folder)).replace('/var/lib/ares/tools-', str(root / 'installed/tools-'))
                    .replace('/usr/bin/sudo', str(sudo)).replace('/run/ares-bootstrap.', str(root / 'ares-bootstrap.'))
                    .replace('bash ./at install', f'{shlex.quote(str(entry_path))} install'))
            (checkout / 'os/owner-tools/commands.json').write_text(json.dumps(entries))
            tools_local.git(checkout, 'add', '.')
            tools_local.git(checkout, 'commit', '-qm', 'published lines fixture', env=tools_local.STANDIN_ENV)
            commit = tools_local.git(checkout, 'rev-parse', 'HEAD').decode().strip()
            tools_local.git(checkout, 'remote', 'add', 'origin', str(checkout))
            log = root / 'state/update.log'
            steps = ['routine', 'no-ticket']
            selected = dict(routine=entry)
            if entry == 'update-routine':
                steps.insert(0, 'folder')
                selected['folder'] = 'tools-folder'
            caller = tools_local.CALLER.replace("['/usr/bin/sudo','-n','true']", repr([str(sudo), '-n', 'true']))
            params = dict(out=str(root / 'out'), checkout=str(checkout), steps=steps, private_log=str(log),
                          entries=selected, lines={}, commit=commit, unanswered=0)
            script = tools_local.program(caller, params=json.dumps(params))
            process = subprocess.run([sys.executable, '-c', script], start_new_session=True, capture_output=True,
                text=True, timeout=20, env=dict(os.environ, TMPDIR=str(root), CASE=stage, FINGERPRINT=fingerprint))
            self.assertEqual(process.returncode, 0, process.stderr)
            done = json.loads((root / 'out/done.json').read_text())
            self.assertFalse(done['terminal'])
            self.assertEqual(done['line_sha256'], {step: walk.r29.sha256(entries[name].encode()) for step, name in selected.items()})
            if 'folder' in selected:
                self.assertEqual(done['folder']['status'], 0, done)
                self.assertIn('SHA256SUMS: OK', done['folder']['stdout'])
            whole = done.get('folder', {}).get('stdout', '') + done['routine']['stdout']
            self.assertEqual(log.read_text(), whole)
            self.assertEqual(log.stat().st_mode & 0o777, 0o600)
            return done

    def test_three_password_refusals_run_no_owner_word_and_keep_the_log(self):
        for stage in ('cancel', 'unanswered', 'wrong'):
            with self.subTest(stage=stage):
                result = self.run_script(stage, 'update-routine')['routine']
                walk.verify_refusal(result, '3 incorrect password attempts' if stage == 'wrong' else 'no password was provided')

    def test_real_script_order_normal_repeat_and_check(self):
        for entry, passes in [('update-routine', ['PASS install', 'PASS check', 'PASS update']),
                              ('update-again-routine', ['PASS check', 'PASS update again']),
                              ('check-routine', ['PASS check'])]:
            with self.subTest(entry=entry):
                done = self.run_script('normal', entry)
                walk.verify_pass(done['routine'], passes)
                self.assertEqual(done['no_ticket']['status'], 1)

    def test_script_stops_after_each_refusal(self):
        for case, entry, passes, reason in (
                ('after-cut', 'update-routine', ['PASS install', 'PASS check'], 'Help decides a repeat'),
                ('staged', 'update-routine', ['PASS install', 'PASS check'], 'waits for the restart'),
                ('busy', 'check-routine', [], 'Another owner command'),
                ('superseded', 'check-routine', [], 'not the installed entry'),
                ('check-stop', 'update-routine', ['PASS install'], 'check was refused')):
            with self.subTest(case=case):
                result = self.run_script(case, entry)['routine']
                walk.verify_stop(result, passes, reason)
                self.assertEqual(result['status'], 75 if case == 'busy' else 1)


class InterruptionTest(unittest.TestCase):
    def watch(self, kind, *, already_staged=False):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            (root / 'started.json').write_text('{"pid": 2}')
            (root / 'caller.json').write_text('{"pid": 1}')
            digest = 'sha256:' + 'a' * 64
            journal = root / 'journal'
            journal.write_text(json.dumps(dict(word='update', digest=digest, change='change', status='intent')))
            marker = root / 'staged'
            if already_staged:
                marker.touch()
            rows = {pid: dict(parent=pid - 1, argv=argv, state='R') for pid, argv in enumerate([
                [b'python3'], [b'bash'], [b'/usr/bin/sudo'], [b'/usr/bin/bash'],
                [b'/usr/bin/python3', b'/tools/owner.py', b'update'],
                [b'/usr/bin/bootc', b'switch', b'--retain']], 1)}
            script = r28.program(walk.UPDATE_WATCH, out=str(root), kind=kind, digest=digest, seconds=2)
            script = script.replace(tools_local.PROC, tools_local.PROC[tools_local.PROC.index('def sudo_of'):])
            script = script.replace('/var/lib/ares/records/outcome-pending.json', str(journal))
            script = script.replace('/run/ostree/staged-deployment', str(marker))
            signals = []

            def kill(pid, number):
                signals.append((pid, number.name))
                if number.name == 'SIGSTOP':
                    rows[pid]['state'] = 'T'
                    if pid == 5:
                        rows.pop(6)
                        marker.touch()

            output = io.StringIO()
            with mock.patch.object(os, 'kill', side_effect=kill), contextlib.redirect_stdout(output):
                exec(compile(script, '<guest update watcher>', 'exec'), {'rows': lambda: rows})
            return json.loads(output.getvalue()), signals

    def test_the_two_cuts_and_three_process_boundaries(self):
        for kind, expected in [('before-staging', (6, 'SIGSTOP')), ('after-staging', (5, 'SIGSTOP')),
                               ('sudo-term', (3, 'SIGTERM')), ('owner-term', (5, 'SIGTERM')),
                               ('caller-kill', (1, 'SIGKILL'))]:
            with self.subTest(kind=kind):
                proof, signals = self.watch(kind)
                self.assertEqual(signals, [expected])
                self.assertEqual(proof['change'], 'change')

    def test_a_cut_that_misses_the_stage_boundary_is_rejected(self):
        with self.assertRaisesRegex(AssertionError, 'staged before the watcher'):
            self.watch('before-staging', already_staged=True)

    def test_term_to_the_shell_leaves_its_child_running_but_term_to_the_child_reaches_it(self):
        sudo = '''import signal, subprocess, sys
shell = subprocess.Popen(sys.argv[1:])
signal.signal(signal.SIGTERM, lambda *_: shell.terminate())
sys.exit(bool(shell.wait()))
'''
        owner = '''import os, pathlib, signal, sys, time
root = pathlib.Path(sys.argv[1])
def stopped(*_):
    publish('verdict', 'child stopped')
    sys.exit(1)
def publish(name, text):
    scratch = root / (name + '.new')
    scratch.write_text(text)
    scratch.replace(root / name)
signal.signal(signal.SIGTERM, stopped)
publish('child', str(os.getpid()))
while not (root / 'continue').exists():
    time.sleep(.02)
publish('verdict', 'child continued')
'''
        for target in ('shell', 'child'):
            with self.subTest(target=target), tempfile.TemporaryDirectory() as tmp:
                root = pathlib.Path(tmp)
                command = shlex.join([sys.executable, '-c', owner, tmp]) + '; exit $?'
                with subprocess.Popen([sys.executable, '-c', sudo, '/usr/bin/bash', '-c', command],
                                      stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) as process:
                    child = None
                    try:
                        deadline = time.monotonic() + 5
                        while not (root / 'child').exists() and time.monotonic() < deadline:
                            time.sleep(.02)
                        child = int((root / 'child').read_text())
                        if target == 'shell':
                            process.send_signal(signal.SIGTERM)
                        else:
                            os.kill(child, signal.SIGTERM)
                        self.assertEqual(process.wait(timeout=5), 1)
                        if target == 'shell':
                            self.assertFalse((root / 'verdict').exists())
                            (root / 'continue').touch()
                            deadline = time.monotonic() + 5
                            while not (root / 'verdict').exists() and time.monotonic() < deadline:
                                time.sleep(.02)
                        self.assertEqual((root / 'verdict').read_text(),
                                         'child continued' if target == 'shell' else 'child stopped')
                    finally:
                        if process.poll() is None:
                            process.terminate()
                        if child is not None and not (root / 'verdict').exists():
                            with contextlib.suppress(ProcessLookupError):
                                os.kill(child, signal.SIGTERM)


class CheckpointTest(unittest.TestCase):
    def test_copy_records_space_before_writing_and_keeps_sparse_holes(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            source, target = root / 'source.raw', root / 'target.raw'
            with source.open('wb') as stream:
                stream.write(b'checkpoint')
                stream.truncate(4 * 1024 ** 2)
            target.write_bytes(b'old')
            td = mock.Mock()
            allocated = source.stat().st_blocks * 512
            with mock.patch.object(walk.shutil, 'disk_usage', return_value=SimpleNamespace(free=allocated - 1)):
                with self.assertRaisesRegex(AssertionError, 'STOP: copying source.raw needs'):
                    walk.copy_disk(td, 'case', source, target)
            td.save.assert_called_once_with('case-source.raw-space', dict(allocated_bytes=allocated, free_bytes=allocated - 1))
            self.assertEqual(target.read_bytes(), b'old')
            walk.copy_disk(td, 'case', source, target)
            self.assertEqual(source.read_bytes(), target.read_bytes())
            self.assertLess(target.stat().st_blocks * 512, target.stat().st_size)

    def test_the_overlay_audit_reads_both_gpt_edges_and_efi_from_the_active_disk(self):
        edge = 17 * 1024 ** 2
        size = 40 * 1024 ** 2
        esp = dict(type_guid='c12a7328-f81f-11d2-ba4b-00a0c93ec93b', start_lba=2048, bytes=512)
        offsets = {0: b'primary', size - edge: b'backup', 2048 * 512: b'active ESP'}

        def qemu_img(argv, *, check, timeout):
            self.assertEqual(argv[:5], ['qemu-img', 'convert', '-q', '--image-opts', '-O'])
            self.assertEqual(timeout, 1800)
            options = dict(field.split('=', 1) for field in argv[-2].split(','))
            self.assertEqual(options['file.file.filename'], str(overlay))
            with pathlib.Path(argv[-1]).open('xb') as segment:
                segment.write(offsets[int(options['offset'])])
                segment.truncate(int(options['size']))

        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            overlay = root / 'case.qcow2'
            with (root / 'target.raw').open('wb') as stream:
                stream.truncate(size)
            with (
                mock.patch.object(walk, 'gpt', return_value={'partitions': [esp]}),
                mock.patch.object(subprocess, 'run', side_effect=qemu_img) as command,
            ):
                with walk.TargetOverlay(overlay, root / 'target.raw').view(include_esp=True) as view, view.open('rb') as stream:
                    self.assertEqual(view.stat().st_size, size)
                    for offset, expected in offsets.items():
                        stream.seek(offset)
                        self.assertEqual(stream.read(len(expected)), expected)
                self.assertEqual(command.call_count, 3)
                self.assertFalse(view.exists())


class VerdictTest(unittest.TestCase):
    def test_inhibitor_must_give_a_refusal_in_words(self):
        walk.verify_inhibited(dict(status=1, stdout='', stderr='Operation inhibited'))
        for status, message in [(0, 'Operation inhibited'), (1, 'a password is required'), (1, '')]:
            with self.subTest(status=status, message=message), self.assertRaises(AssertionError):
                walk.verify_inhibited(dict(status=status, stdout='', stderr=message))

    def test_sudo_term_requires_a_cut_log_without_a_ready_or_stopped_marker(self):
        done = dict(folder=dict(stdout='SHA256SUMS: OK\n'), routine=dict(status=1, stdout='PASS install\nPASS check\n'))
        proof = dict(uid=1001, mode=0o600, text='SHA256SUMS: OK\nPASS install\nPASS check\nongoing\n')
        walk.verify_sudo_term(done, proof)
        for marker in ('PASS update\n', 'STOP: was stopped safely\n'):
            with self.subTest(marker=marker), self.assertRaisesRegex(AssertionError, 'did not leave an unfinished log'):
                walk.verify_sudo_term(done, dict(proof, text=proof['text'] + marker))

    def test_guardian_save_and_both_finalizer_lines_are_required(self):
        facts = dict(finalizer='Finalized deployment\nCleanup complete',
                     game='GUARDIAN_GAME save_asked id=9\nGUARDIAN_GAME save_answered id=9',
                     guard='the home was saved first')
        walk.verify_finalizer(facts, True)
        for field in facts:
            with self.subTest(field=field), self.assertRaises(AssertionError):
                walk.verify_finalizer(dict(facts, **{field: ''}), True)

    def test_read_only_probe_rejects_a_public_symlink(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = pathlib.Path(tmp)
            self.assertEqual(release_walk_read.public(folder), {})
            file = folder / 'health.json'
            file.write_text('{"status":"pass"}\n')
            file.chmod(0o644)
            row = release_walk_read.public(folder)[file.name]
            self.assertEqual((row['mode'], row['record']), (0o644, dict(status='pass')))
            (folder / 'outcome.json').symlink_to(file)
            with self.assertRaisesRegex(AssertionError, 'not a regular file'):
                release_walk_read.public(folder)

    def test_pending_or_confirmed_reader_must_name_the_running_deployment(self):
        digest = 'sha256:' + 'a' * 64
        answer = dict(status=14, stderr='', stdout=f"not confirmed yet\nthe check after the start hasn't finished yet. The running release digest is {digest}.\n")
        walk.verify_reader(answer, digest, 14, "check after the start hasn't finished yet")
        with self.assertRaisesRegex(AssertionError, 'running digest differs'):
            walk.verify_reader(answer, 'sha256:' + 'b' * 64, 14, "check after the start hasn't finished yet")
        with self.assertRaisesRegex(AssertionError, 'reader exit differs'):
            walk.verify_reader(dict(answer, status=0), digest, 14, "check after the start hasn't finished yet")

    def test_wrong_change_id_open_journal_bad_verdict_and_stale_boot_refuse(self):
        digest = 'sha256:' + 'a' * 64
        record = dict(change='sample', digest=digest, boot='new', result='pass', check='pass',
                      lines=['PASS check after-start'], guardian='active', desktop='healthy')
        outcome = dict(change='sample', digest=digest, word='update', status='confirmed', boot='new', made_in='old')
        public = {'outcome.json': dict(record=outcome, uid=0, mode=0o644), 'health.json': dict(record=record, uid=0, mode=0o644)}
        evidence = dict(boot='new', pending=False)
        walk.verify_health(public, evidence, 'update', 'confirmed', digest, 'pass')
        for field, value in [('change', 'different'), ('boot', 'old'), ('result', 'stop'), ('check', 'stop')]:
            with self.subTest(field=field), mock.patch.dict(record, {field: value}), self.assertRaises(AssertionError):
                walk.verify_health(public, evidence, 'update', 'confirmed', digest, 'pass')
        with self.assertRaisesRegex(AssertionError, 'private journal'):
            walk.verify_health(public, dict(evidence, pending=True), 'update', 'confirmed', digest, 'pass')

    def test_finish_marker_must_have_reached_the_real_unit(self):
        proof = dict(boot_complete=dict(ActiveState='failed', Result='exit-code'),
                     boot_complete_log='failed on previous boot: B375 rehearsal finish marker')
        walk.verify_finish_error(proof)
        with self.assertRaises(AssertionError):
            walk.verify_finish_error(dict(proof, boot_complete=dict(ActiveState='inactive', Result='success')))
        with self.assertRaisesRegex(AssertionError, 'did not consume the marker'):
            walk.verify_finish_error(dict(proof, boot_complete_log='another fault'))

    def test_daily_mutation_or_successful_start_is_rejected(self):
        files = {f'{name} {action}': True for name in ('health.json', 'outcome.json') for action in ('write', 'replace', 'rename')}
        proof = dict(files=files, start=1, message='Interactive authentication required.')
        walk.verify_denials(proof)
        with self.assertRaises(AssertionError):
            walk.verify_denials(dict(proof, start=0))
        for key in files:
            with self.subTest(operation=key), mock.patch.dict(files, {key: False}), self.assertRaises(AssertionError):
                walk.verify_denials(proof)

    def test_busy_or_superseded_commands_create_no_record(self):
        previous = dict(records=['a'], entry='tools/at', tools='hash')
        walk.verify_no_private_record(previous, dict(previous))
        with self.assertRaisesRegex(AssertionError, 'wrote a private record'):
            walk.verify_no_private_record(previous, dict(previous, records=['a', 'b']))

    def test_no_sudo_and_enforcing_selinux(self):
        receipt = dict(unit=dict(Result='success', ExecMainStatus='0', ExecMainStartTimestampMonotonic='1',
                                 ExecMainExitTimestampMonotonic='2'), selinux='Enforcing', avcs='', sudo='')
        walk.verify_service(receipt)
        for breakage in dict(selinux='Permissive', avcs='avc: denied comm="python3"', sudo='sudo: used by probe').items():
            with self.subTest(breakage=breakage), self.assertRaises(AssertionError):
                walk.verify_service(receipt | dict([breakage]))


class WindowFocusTest(unittest.TestCase):
    def test_password_window_requires_the_only_active_toplevel_and_same_helper(self):
        driver = object.__new__(walk.WindowWalk)
        seen = dict(sudo=12, helper=13)
        with mock.patch.object(driver, 'focused', return_value=['org.kde.ksshaskpass']), \
                mock.patch.object(driver, 'capture', return_value=[13]):
            driver.focus_window('window', seen)
        for active in (['aresos.terminal'], ['aresos.terminal', 'org.kde.ksshaskpass'], []):
            with self.subTest(active=active), mock.patch.object(driver, 'focused', return_value=active):
                with self.assertRaisesRegex(AssertionError, 'password window lacks focus'):
                    driver.focus_window('window', seen)
        with mock.patch.object(driver, 'focused', return_value=['org.kde.ksshaskpass']), \
                mock.patch.object(driver, 'capture', return_value=[14]):
            with self.assertRaisesRegex(AssertionError, 'helper changed'):
                driver.focus_window('window', seen)


class BootObserverTest(unittest.TestCase):
    def test_guardian_home_moves_as_the_daily_user_before_greetd_and_is_checked_after_boot(self):
        guest = mock.Mock()
        window = SimpleNamespace(guest=guest, vm=None)
        walk.arm_home_parking(window)
        command = guest.command.call_args.args[1].splitlines()
        unit = shlex.split('\n'.join(command[1:-2]))[2]
        self.assertIn('Before=greetd.service\n', unit)
        self.assertIn('RequiresMountsFor=' + walk.HOME_ROOT + '\n', unit)
        self.assertIn('User=ares\n', unit)
        self.assertIn('ExecStart=/usr/bin/mv -T -- ' + walk.LIVE_HOME + ' ' + walk.PARKED_HOME + '\n', unit)
        self.assertIn('/greetd.service.requires/', command[-1])

        def read(guest, stage, vm, args):
            self.assertIn(str(home), args[-1])
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                exec(compile(args[-1], '<parked fixture>', 'exec'), {})
            return dict(status=0, stdout=output.getvalue(), stderr='')

        with tempfile.TemporaryDirectory() as tmp:
            home = pathlib.Path(tmp)
            (home / 'level.dat').write_bytes(b'saved fixture')
            with mock.patch.object(walk, 'PARKED_HOME', str(home)), mock.patch.object(walk, 'daily_read', side_effect=read):
                rows = walk.parked_home(window)
            self.assertEqual(rows['AresHub/level.dat']['sha256'], walk.r29.sha256(b'saved fixture'))
            self.assertEqual(guest.command.call_args.args[1], f'rm -- {walk.PARK_LINK} {walk.PARK_FILE}')

    def test_the_guest_observer_runs_only_the_reader_while_the_unit_is_activating(self):
        with tempfile.TemporaryDirectory() as tmp:
            sample = pathlib.Path(tmp) / 'sample.json'
            code = r28.program(walk.READER_OBSERVER, sample=str(sample), unit=walk.UNIT, command=['fixture-reader'])
            replies = iter([(0, 'inactive'), (0, 'activating'), (14, "not confirmed yet\ncheck after the start hasn't finished yet")])
            seen = []

            def answer(argv, **kwargs):
                seen.append(argv)
                status, text = next(replies)
                self.assertGreater(kwargs['timeout'], 0)
                return subprocess.CompletedProcess(argv, status, text, '')

            with mock.patch.object(subprocess, 'run', side_effect=answer), mock.patch('time.sleep'):
                exec(compile(code, '<guest boot observer>', 'exec'), {})
            self.assertEqual(seen, [['/usr/bin/systemctl', 'show', '--value', '-p', 'ActiveState', walk.UNIT]] * 2 +
                             [['fixture-reader']])
            value = json.loads(sample.read_text())
            self.assertEqual((value['active'], value['reader']['status']), ('activating', 14))

    def test_finish_marker_is_created_at_the_unit_condition_in_the_fixture(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            unit = root / 'unit'
            unit.write_text('[Unit]\nConditionPathExists=|/boot/failure\nConditionPathExists=|/run/nextroot\n')
            boot = root / 'boot'
            boot.mkdir()
            code = walk.FINISH_MARKER.replace('/usr/lib/systemd/system/ostree-boot-complete.service', str(unit))
            # Keep the unit's real /boot condition parser and map only the filesystem operation.
            code = code.replace('marker=pathlib.Path(path)', f'marker=pathlib.Path({str(root)!r}) / path.lstrip("/")')
            code = code.replace("is_relative_to('/boot')", f'is_relative_to({str(boot)!r})')
            with contextlib.redirect_stdout(io.StringIO()):
                exec(compile(code, '<guest marker>', 'exec'), {})
            marker = boot / 'failure'
            self.assertEqual(marker.read_text(), 'B375 rehearsal finish marker\n')
            marker.write_text('existing failure\n')
            with self.assertRaises(FileExistsError), contextlib.redirect_stdout(io.StringIO()):
                exec(compile(code, '<guest marker>', 'exec'), {})
            self.assertEqual(marker.read_text(), 'existing failure\n')


class RecordingGuest:
    """Answers at the VM boundary. The walk still makes the calls and checks the answers."""

    def __init__(self, mode, root, fail=None):
        digest = lambda letter: 'sha256:' + letter * 64
        records = {str(n): json.dumps(dict(tag=f'{n}-fixture', reference=f'image@{digest(letter)}')).encode()
                   for n, letter in ((28, 'a'), (29, 'b'), (30, 'c'))}
        self.route = walk.route_for(mode, records)
        self.before, self.after = self.route.before.digest, self.route.after.digest
        self.order = [self.before, digest('d'), digest('e')]
        self.new = [self.after, self.before, self.order[-1]]
        self.back = [self.before, self.after, self.order[-1]]
        self.staged = [self.after, *self.order]
        self.identities = {d: (d[7:], 0, 'default') for d in self.staged}
        self.stock = dict(zip(('checksum', 'serial', 'osname'), self.identities[self.order[-1]]))
        self.stock['container-image-reference'] = 'image@' + self.order[-1]
        self.fail, self.events = fail, []
        self.pending = False
        self.caller_stage = None
        self.guest = mock.Mock()
        self.guest.command.side_effect = lambda stage, _: self.note(stage)
        self.guest.hard_reset.side_effect = lambda stage: self.note(stage + ':reset')
        self.guest.finish_shutdown.side_effect = self.session_shutdown
        self.td = SimpleNamespace(WORK=root, Guest=SimpleNamespace(target_override=None),
                                  save=lambda *args: None, start_installed=self.boot,
                                  marker=lambda audit, stage, **kw: self.note(stage))
        for name in ('protected.raw', 'target.raw', 'vars.fd'):
            (root / name).write_text(name)
        self.vm = SimpleNamespace(td=self.td, kb=SimpleNamespace(deployment_snapshot=self.snapshot),
                                  deployment_shape=owner_vm.deployment_shape, result_lines=lambda result: result,
                                  finish=self.finish, bundle_module=lambda _: SimpleNamespace(ACTIONS={'check-routine': 'check'}))
        self.audit = SimpleNamespace(nvram=None, all_nvram=None, devices=None, stage=None, windows_default=True)
        self.times = baseline.Times(self.td, mode)
        self.candidate = dict(fingerprint='fixture-v8', commits={'announced': 'fixture'}, commands={}, equality={})

    def note(self, event):
        self.events.append(event)
        if self.fail == event:
            raise RuntimeError(event)

    def boot(self, password, hashed, stage):
        assert not self.pending, 'a guest is still running'
        self.note('boot:' + stage)
        self.pending = True
        return self.guest

    def finish(self, guest, audit, stage):
        assert self.pending and guest is self.guest
        self.pending = False
        self.note('finish:' + stage)

    def branch(self, td, stage, source, overlay):
        self.note('branch:' + stage)
        assert source.read_text() == 'target.raw' and not overlay.exists()
        overlay.touch()
        td.Guest.target_override = walk.TargetOverlay(overlay, source)

    def snapshot(self, guest, stage):
        self.note('shape:' + stage)
        staged = stage in ('stage-2-after-staging-frozen', 'stage-2-sudo-term', 'stage-3-caller-lost',
                           'stage-3-already-staged', 'stage-4-still-staged')
        queued = stage in ('stage-7-previous', 'stage-8-forward')
        order, booted = self.order, self.before
        if staged:
            order = self.staged
        elif stage in ('candidate-first-start', 'stage-6', 'stage-8-failed', 'stage-8-closed', 'stage-8-forward'):
            order, booted = self.new, self.before if queued else self.after
        elif stage in ('stage-7-previous', 'stage-7-returned'):
            order, booted = self.back, self.after if queued else self.before
        rows = [dict(zip(('checksum', 'serial', 'osname'), self.identities[d]), pinned=d == order[-1],
                     booted=d == booted, staged=staged and i == 0,
                     **{'container-image-reference': 'image@' + d, 'container-image-reference-digest': d})
                for i, d in enumerate(order)]
        if self.fail == 'unpin-stock' and stage == 'stage-3-caller-lost':
            rows[-1]['pinned'] = False

        def slot(d):
            return dict(image=dict(imageDigest=d, image=dict(image='image@' + d)), pinned=d == order[-1],
                        ostree=dict(zip(('checksum', 'deploySerial', 'stateroot'), self.identities[d])))

        rollback = next(d for d in order[int(staged):] if d != booted)
        return dict(rpm=dict(deployments=rows, transaction=None),
                    bootc=dict(status=dict(booted=slot(booted), rollback=slot(rollback),
                                           staged=slot(order[0]) if staged else None, rollbackQueued=queued)))

    @staticmethod
    def result(status, *lines, stderr='', **fields):
        return dict(status=status, stdout='\n'.join(lines) + '\n', stderr=stderr, **fields)

    def watch(self, window, stage, out, kind, digest):
        self.note('signal:' + kind)
        assert digest == self.after and stage == out
        return dict(change=self.change(stage))

    def change(self, stage):
        if 'after-staging' in stage or 'before-staging' in stage:
            return stage.split('-staging')[0] + '-staging'
        return stage if stage in ('stage-2-sudo-term', 'stage-3-owner-term') else 'fixture-change'

    def open(self, stage, out, fingerprint, action, answer, **kwargs):
        self.note('window:' + stage)
        return dict(helper=24)

    def start_line(self, stage, entry, **kwargs):
        self.window_before[stage] = stage
        return stage, {'routine': entry}

    def caller(self, stage, steps, commit, *, lines, private_log):
        self.note('caller:' + stage)
        self.caller_stage = stage
        assert '/usr/bin/systemctl --no-ask-password reboot' in lines['routine']
        return stage

    def session_shutdown(self, stage, reason, **kwargs):
        self.note('session-shutdown:' + stage)
        assert stage == self.caller_stage and stage + '-approved' in self.events and reason == 'guest-reset'

    def checked_result(self, stage, out, lines, **kwargs):
        result = self.result
        if stage in ('stage-1-cancel', 'stage-1-unanswered', 'stage-1-wrong'):
            message = '3 incorrect password attempts' if stage.endswith('wrong') else 'no password was provided'
            return result(1, stderr=message, signalled=[24] if stage.endswith('unanswered') else [], helper_gone=True)
        if stage.endswith('-retry'):
            self.note('refused-repeat:' + stage)
            return result(1, 'PASS install', 'PASS check', 'STOP: Help decides a repeat; nothing was changed')
        if stage == 'stage-3-owner-term':
            return result(1, 'PASS check', 'STOP: was stopped safely')
        if stage == 'stage-3-busy':
            return result(75, 'STOP: Another owner command is running')
        if stage == 'stage-3-superseded':
            return result(1, 'STOP: not the installed entry')
        if stage == 'stage-3-already-staged':
            return result(1, 'PASS install', 'PASS check', 'STOP: waits for the restart: restart first')
        assert stage == 'stage-7-returned', stage
        return result(0, 'PASS check', f'Return to {self.route.before.reference} confirmed after the restart')

    def progress_reply(self, stage, out, lines, seconds):
        return dict(folder=self.result(0, 'SHA256SUMS: OK'),
                    routine=self.result(1, 'PASS install', 'PASS check'))

    def capture(self, stage, source):
        self.note(stage)
        if stage.endswith('-keyrings'):
            return []
        if stage.endswith('-inhibitor') or stage.endswith('-busy-lock'):
            return dict(pid=42)
        if stage.endswith('-identity'):
            return dict(uid=1001, terminal=False)
        if stage.endswith('-owner-idle'):
            return dict(owner_command=False, tools_stick=False)
        if stage == 'stage-4-inhibitor-gone':
            return dict(released=True)
        if stage == 'stage-4-prior-boot':
            return dict(finalizer='Finalized deployment\nCleanup complete',
                        game='GUARDIAN_GAME save_asked id=9\nGUARDIAN_GAME save_answered id=9',
                        guard='the home was saved first')
        if stage == 'stage-5-pending':
            return dict(active='activating', reader=self.reader(stage, self.after))
        if stage == 'stage-5-daily-denials':
            return dict(files={f'{name} {action}': True for name in ('outcome.json', 'health.json')
                               for action in ('write', 'replace', 'rename')}, start=1, message='Access denied')
        if stage.endswith('-one-shot'):
            failed = stage == 'stage-8-failed-one-shot'
            return dict(unit=dict(Result='success', ExecMainStatus='0', ExecMainStartTimestampMonotonic='1',
                                  ExecMainExitTimestampMonotonic='2'), boot='new', pending=failed,
                        boot_complete=dict(ActiveState='failed', Result='exit-code'),
                        boot_complete_log='B375 rehearsal finish marker', sudo='', selinux='Enforcing', avcs='',
                        journal='nothing due:' if stage.startswith('stage-6') else 'check due:')
        return {}

    def extended_capture(self, stage, source, seconds):
        self.note(stage)
        if stage.endswith('-owner-ended'):
            return dict(uid=1001, mode=0o600, text='SHA256SUMS: OK\nPASS install\nPASS check\n')
        assert stage == 'stage-3-caller-lost-log-complete'
        return self.result(0, 'PASS check', 'PASS update again', 'Signed exact release staged ' + self.route.after.reference,
                           'Running release stays as rollback ' + self.route.before.reference,
                           self.order[1] + ' is removed when the update finishes at shutdown',
                           'Boot menu after the update finishes at shutdown (expected): ' + '; '.join(self.new))

    def reader(self, stage, digest):
        self.note('read:' + stage)
        assert digest == self.after
        status, running, reason = 11, self.before, 'the update is still open in this boot'
        if stage.startswith('stage-1') or (stage.startswith('stage-2') and stage.endswith('-before')):
            status, reason = 14, 'outcome.json is missing'
        elif stage.endswith('-recovered'):
            status, reason = 12, 'announced release is missing'
        elif stage.endswith('-retry') or stage == 'stage-3-early-refusals':
            status, reason = 12, 'update was not applied'
        elif stage == 'stage-3-owner-term':
            status, reason = 13, 'stopped and left the deployment unchanged'
        elif stage in ('trial-before-manual', 'trial-manual', 'stage-5-pending'):
            status, running = 14, self.after
            reason = 'health.json is missing' if stage == 'trial-manual' else "check after the start hasn't finished yet"
        elif stage in ('stage-5', 'stage-6'):
            status, running, reason = 0, self.after, 'update outcome and health pass agree'
        elif stage in ('stage-7-returned', 'stage-8-forward', 'stage-8-failed', 'stage-8-closed'):
            status = 14
            running = self.after if stage in ('stage-8-failed', 'stage-8-closed') else self.before
            reason = 'the latest change is forward, with no current update outcome'
            if stage == 'stage-7-returned':
                reason = reason.replace('forward', 'previous')
            if stage == 'stage-8-failed':
                reason += '. outcome.json records a shutdown finish error'
        return self.result(status, {0: 'confirmed', 11: 'under way, or waiting for the restart', 12: 'did not finish',
                                    13: 'stopped before any change', 14: 'not confirmed yet'}[status],
                           f'{reason}. The running release digest is {running}.')

    def public(self, stage):
        self.note('public:' + stage)
        if stage.startswith('stage-1'):
            return {}
        word, status, digest = 'update', 'open', self.after
        if stage.endswith('-retry'):
            status = 'not-applied'
        elif stage == 'stage-3-owner-term':
            status = 'stopped-not-applied'
        elif stage == 'stage-7-returned':
            word, status, digest = 'previous', 'confirmed', self.before
        elif stage.startswith(('stage-5', 'stage-6')):
            status = 'confirmed'
        elif stage.startswith('stage-8'):
            word, status = 'forward', 'open' if stage.endswith('-failed') else 'confirmed-with-finish-error'
        outcome = dict(word=word, status=status, digest=digest, change=self.change(stage), boot='new', made_in='old')
        if word == 'forward':
            outcome['finish'] = dict(boot_complete='failed', text='fixture marker', boot='new')
        public = {'outcome.json': dict(record=outcome, uid=0, mode=0o644, mtime_ns=1)}
        if stage.startswith(('stage-5', 'stage-6', 'stage-8')):
            verdict = 'stop' if status == 'open' else 'pass'
            health = dict(change=outcome['change'], digest=digest, boot='new', result=verdict, check=verdict,
                          lines=['STOP: finish failed'] if verdict == 'stop' else ['PASS check after-start'],
                          guardian='active', desktop='healthy')
            public['health.json'] = dict(record=health, uid=0, mode=0o644, mtime_ns=1)
        if self.fail == 'rewrite-public' and stage == 'stage-6':
            public['health.json']['mtime_ns'] += 1
        return public

    def console(self, word, stage):
        self.note('console:' + stage)
        return {'previous': ['Previous AresOS queued for the next start ' + self.route.before.reference],
                'forward': ['Newest installed AresOS starts next ' + self.route.after.reference]}.get(word, [])

    def run(self, mode):
        self.window_before = {}
        window = SimpleNamespace(vm=self.vm, guest=self.guest, probe_path=None, keyrings=None, before=self.window_before,
            R1_SECONDS=30,
            setup=self.note, capture=self.capture, extended_capture=self.extended_capture,
            start_line=self.start_line, window=self.open,
            checked_result=self.checked_result, finished_caller=self.progress_reply, read=self.reader,
            public=self.public, state=lambda _: dict(entry='tools-' + baseline.V7_FINGERPRINT + '/at'),
            log=lambda stage: stage + '.log', caller=self.caller, lines_are=lambda *args: None,
            windows=lambda stage, probe: self.capture(stage + '-' + probe, '') or [],
            result=lambda *args, **kw: {'routine': self.result(1, 'Operation inhibited')})
        prepared = SimpleNamespace(times=self.times, registry={})
        state = SimpleNamespace(stock=self.stock, order=self.order,
                                identities={d: self.identities[d] for d in self.order})
        with contextlib.ExitStack() as stack:
            for module, name, implementation in (
                (walk, 'WindowWalk', lambda *args, **kw: window),
                (walk, 'guest_program', lambda *args: 'probe'),
                (walk, 'watch_update', self.watch),
                (walk, 'target_branch', self.branch),
                (walk, 'arm_guardian', lambda _: self.note('arm-guardian')),
                (walk, 'arm_reader', lambda *_: self.note('arm-reader')),
                (walk, 'arm_home_parking', lambda _: self.note('arm-parking')),
                (walk, 'parked_home', lambda _: {'AresHub': {}}),
                (baseline, 'console_login', lambda *args: SimpleNamespace(run=self.console)),
                (baseline, 'reach', lambda *args, **kw: state),
                (registry_auth, 'baseline_run', lambda: {}),
                (r28, 'home', lambda guest, stage, vm, **kw: dict(stable={}, mutable={},
                      worlds={'AresHub': {}} if stage.endswith('guardian-world') else {})),
                (walk.r29, 'terminal', lambda *args: None),
                (walk.r29, 'save_gate', lambda *args: None),
                (walk.r29, 'confirm', lambda *args: self.note('manual-confirm')),
                (walk.probes, 'caller_in_session', lambda *args: None),
            ):
                stack.enter_context(mock.patch.object(module, name, side_effect=implementation))
            stack.enter_context(mock.patch.object(self.td, 'save', side_effect=self.td.save))
            walk.rehearsal(self.vm, mode, self.audit, None, '', '', '', None, prepared, self.route, self.candidate)
            return self.td.save.call_args_list[-1].args[1]


class WalkRouteTest(unittest.TestCase):
    def model(self, mode, fail=None):
        folder = self.enterContext(tempfile.TemporaryDirectory())
        return RecordingGuest(mode, pathlib.Path(folder), fail)

    def test_both_routes_run_the_guest_checks_in_order_and_record_completed_stages(self):
        for mode, stages in (('release-trial', [1, 2, 3, 4, 7]), ('release-qualify', list(range(1, 9)))):
            with self.subTest(mode=mode):
                model = self.model(mode)
                receipt = model.run(mode)
                self.assertEqual(receipt['stages'], stages)
                expected = [
                    'window:stage-1-cancel', 'signal:before-staging', 'stage-2-before-staging:reset',
                    'refused-repeat:stage-2-before-staging-retry', 'signal:after-staging', 'stage-2-after-staging:reset',
                    'refused-repeat:stage-2-after-staging-retry', 'signal:sudo-term', 'stage-2-sudo-term:reset',
                    'signal:owner-term', 'signal:caller-kill', 'shape:stage-3-caller-lost', 'shape:stage-3-already-staged',
                    'caller:stage-4-blocked', 'shape:stage-4-still-staged', 'stage-4-inhibitor-gone',
                    'caller:stage-4-reboot', *(['arm-guardian'] if 5 in stages else []),
                    'stage-4-reboot-windows', 'session-shutdown:stage-4-reboot', 'stage-4-prior-boot', 'shape:candidate-first-start',
                    *(['stage-5-pending', 'stage-5-one-shot', 'public:stage-6'] if 5 in stages else ['manual-confirm']),
                    'console:stage-7-previous', 'shape:stage-7-returned',
                    *(['stage-8-forward-inject', 'stage-8-failed-one-shot', 'stage-8-closed-one-shot'] if 8 in stages else []),
                    'release-final-windows', 'release-final-detached-windows',
                ]
                self.assertEqual([event for event in model.events if event in expected], expected)
                for stage in stages:
                    with self.assertRaisesRegex(AssertionError, 'missing or unexpected stages'):
                        walk.check_receipt(mode, dict(receipt, stages=[n for n in stages if n != stage]))

    def test_each_stage_stops_on_a_failed_guest_operation(self):
        failures = ['window:stage-1-cancel', 'signal:after-staging', 'signal:caller-kill',
                    'stage-4-prior-boot', 'stage-5-pending', 'public:stage-6', 'shape:stage-7-returned',
                    'stage-8-failed-one-shot']
        for number, failure in enumerate(failures, 1):
            with self.subTest(stage=number):
                mode = 'release-qualify'
                model = self.model(mode, failure)
                with self.assertRaisesRegex(RuntimeError, failure):
                    model.run(mode)
                self.assertFalse(model.pending)
                self.assertNotIn('release-final-windows', model.events)
                self.assertFalse(any(path.name.startswith('one-password-checkpoint-') for path in model.td.WORK.iterdir()))

    def test_second_start_rejects_a_public_file_rewrite(self):
        mode = 'release-qualify'
        with self.assertRaisesRegex(AssertionError, 'rewrote a public file'):
            self.model(mode, 'rewrite-public').run(mode)

    def test_stage_three_rejects_a_lost_stock_pin(self):
        mode = 'release-trial'
        with self.assertRaisesRegex(AssertionError, 'stock identity or pin lost'):
            self.model(mode, 'unpin-stock').run(mode)
