"""Package 375 host walk. Commands reach only fixtures in the scratch directory."""

import contextlib
import io
import json
import os
import pathlib
import shlex
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / 'ci'))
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
                         'os/ci/installer_webui.py', 'os/manifest/installer-isos.json'} <= paths)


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
'update again')
  if [[ $CASE == term ]]; then echo 'STOP: The update was interrupted and was stopped safely'; exit 1; fi
  echo 'PASS update again';;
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
                ('term', 'update-again-routine', ['PASS check'], 'was stopped safely'),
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
                [b'python3'], [b'bash'], [b'/usr/bin/sudo'], [b'/usr/bin/python3', b'/tools/owner.py', b'update'],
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
                    if pid == 4:
                        rows.pop(5)
                        marker.touch()

            output = io.StringIO()
            with mock.patch.object(os, 'kill', side_effect=kill), contextlib.redirect_stdout(output):
                exec(compile(script, '<guest update watcher>', 'exec'), {'rows': lambda: rows})
            return json.loads(output.getvalue()), signals

    def test_the_two_cuts_and_two_process_boundaries(self):
        for kind, expected in [('before-staging', (5, 'SIGSTOP')), ('after-staging', (4, 'SIGSTOP')),
                               ('sudo-term', (3, 'SIGTERM')), ('caller-kill', (1, 'SIGKILL'))]:
            with self.subTest(kind=kind):
                proof, signals = self.watch(kind)
                self.assertEqual(signals, [expected])
                self.assertEqual(proof['change'], 'change')

    def test_a_cut_that_misses_the_stage_boundary_is_rejected(self):
        with self.assertRaisesRegex(AssertionError, 'staged before the watcher'):
            self.watch('before-staging', already_staged=True)


class VerdictTest(unittest.TestCase):
    def test_inhibitor_must_give_a_refusal_in_words(self):
        walk.verify_inhibited(dict(status=1, stdout='', stderr='Operation inhibited'))
        for status, message in [(0, 'Operation inhibited'), (1, 'a password is required'), (1, '')]:
            with self.subTest(status=status, message=message), self.assertRaises(AssertionError):
                walk.verify_inhibited(dict(status=status, stdout='', stderr=message))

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
