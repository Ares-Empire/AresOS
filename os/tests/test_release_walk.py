"""Package 375 host walk. Commands reach only fixtures in the scratch directory."""

import ast
import contextlib
import errno
import functools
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


@functools.cache
def release29_stop_replies():
    source = ast.parse(r28.git('show', '6731aafe:os/config/usr/libexec/aresos-desktop'))
    nodes = [node for node in source.body if (
        isinstance(node, ast.FunctionDef) and node.name == 'stop_text'
        or isinstance(node, ast.Assign) and any(isinstance(target, ast.Name) and target.id == 'STOP_BUDGET'
                                                for target in node.targets))]
    namespace = {}
    exec(compile(ast.Module(body=nodes, type_ignores=[]), '<release 29 stop_text>', 'exec'), namespace)
    return {close: namespace['stop_text'](
        SimpleNamespace(kind='shutdown', logout=None, save='saved', close=close, recorded=True, why=''),
        confirmed=close == 'exited') for close in ('exited', 'failed', 'overrun')}


def session_start(session=0, status=1, stderr='Failed to start aresos-after-update.service: Access denied as the requested '
                  'operation requires interactive authentication. However, interactive authentication has not been enabled '
                  'by the calling program.'):
    # pkcheck's answer from a service of his user manager on release 29, 2026-12-03; systemd 259's text for a refused start.
    return dict(status=0, stdout=json.dumps(dict(session=dict(status=session, stderr=''),
                                                 start=dict(status=status, stderr=stderr))), stderr='')


# Condition and service-state settings from the installed ostree-boot-complete.service.
BOOT_COMPLETE_UNIT = '''[Unit]
ConditionKernelCommandLine=ostree
ConditionPathExists=|/boot/ostree/finalize-failure.stamp
ConditionPathExists=|/run/ostree/nextroot-booted

[Service]
Type=oneshot
RemainAfterExit=yes
'''
BOOT_FAILURE, SOFT_BOOT = [line.split('=|', 1)[1] for line in BOOT_COMPLETE_UNIT.splitlines()
                           if line.startswith('ConditionPathExists=|')]


def inject_on_fixture(source, root, *, fs='ro', serial='CRUCIAL-TARGET'):
    # R29's candidate-first-start console mounts the target ext4 partition read-only.
    # Only the child can change its mount flags, but the ext4 superblock is shared.
    boot = root / 'boot'
    (boot / 'ostree').mkdir(parents=True, exist_ok=True)
    unit = root / 'ostree-boot-complete.service'
    unit.write_text(BOOT_COMPLETE_UNIT)
    source = source.replace('/usr/lib/systemd/system/ostree-boot-complete.service', str(unit))
    source = source.replace("pathlib.Path('/boot')", f'pathlib.Path({str(boot)!r})')
    source = source.replace('marker=pathlib.Path(path)',
                            f'marker=pathlib.Path({str(boot)!r}) / pathlib.Path(path).relative_to("/boot")')
    vfs, private = 'ro', False
    reads = []
    open_path = pathlib.Path.open

    def open_marker(path, mode='r', *args, **kwargs):
        if mode == 'x' and path.is_relative_to(boot) and (not private or vfs != 'rw' or fs != 'rw'):
            raise OSError(errno.EROFS, 'Read-only file system')
        return open_path(path, mode, *args, **kwargs)

    def read(argv, **kwargs):
        if argv == ('/usr/bin/findmnt', '--json', '--mountpoint', '/boot',
                    '--output', 'SOURCE,FSTYPE,VFS-OPTIONS,FS-OPTIONS'):
            reads.append((private, (boot / pathlib.Path(BOOT_FAILURE).relative_to('/boot')).exists()))
            return json.dumps(dict(filesystems=[{
                'source': '/dev/vda2', 'fstype': 'ext4', 'vfs-options': f'{vfs},relatime', 'fs-options': fs,
            }]))
        if argv == ('/usr/bin/lsblk', '-dnro', 'PKNAME', '/dev/vda2'):
            return 'vda'
        assert argv == ('/usr/bin/lsblk', '-dnro', 'SERIAL', '/dev/vda'), argv
        return serial

    def command(argv, *, check, timeout):
        nonlocal vfs, fs, private
        if argv[:1] == ['/usr/bin/unshare']:
            assert argv[:6] == ['/usr/bin/unshare', '--mount', '--propagation', 'private', sys.executable, '-c']
            script, marker, *args = argv[6:]
            private = True
            try:
                marker = boot / pathlib.Path(marker).relative_to('/boot')
                with mock.patch.object(sys, 'argv', ['-c', str(marker), *args]):
                    exec(compile(script, '<private guest writer>', 'exec'), {})
            finally:
                private, vfs = False, 'ro'
        else:
            assert private and argv[:3] == ['/usr/bin/mount', '--internal-only', '-o'] and argv[4:] == ['/boot']
            options = argv[3].split(',')
            assert options[0] == 'remount' and options[-1] in ('ro', 'rw')
            vfs = options[-1]
            if 'bind' not in options:
                fs = vfs

    stdout = io.StringIO()
    with (mock.patch.object(subprocess, 'check_output', side_effect=read),
          mock.patch.object(subprocess, 'run', side_effect=command),
          mock.patch.object(pathlib.Path, 'open', open_marker), contextlib.redirect_stdout(stdout)):
        exec(compile(source, '<guest marker probe>', 'exec'), {})
    assert reads == [(False, False), (False, True)], 'read the guest mount before injection and after the writer exits'
    return json.loads(stdout.getvalue())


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
if [[ $CASE == sudo-term ]]; then exec "$PYTHON" "$FIXTURE/relay.py" "$@"; fi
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
  sudo-term) exec "$PYTHON" "$FIXTURE/owner.py" update ;;
  after-cut) echo 'STOP: Help decides a repeat; nothing was changed'; exit 1 ;;
  staged) echo 'STOP: update waits for the restart: restart first'; exit 1 ;;
  esac
  echo 'PASS update';;
'update again') echo 'PASS update again';;
*) exit 92 ;;
esac
'''


def staged_lines(before, after, retired, stock):
    # Tools.update() and Tools.standing() in os/owner-tools/owner.py.
    return [
        'Signed exact release staged ' + after,
        'Running release stays as rollback ' + before,
        'Older AresOS ' + retired + ' is removed when the update finishes at shutdown',
        'Boot menu after the update finishes at shutdown (expected): '
        f'(ostree:0) new AresOS {after.split("@")[1][7:19]}, starts next; '
        f'(ostree:1) newer AresOS {before.split("@")[1][7:19]}; (ostree:2) plain Bazzite {stock[7:19]}',
    ]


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
    def run_sudo_term(self, script, root, env, log, fingerprint):
        release = json.loads(pathlib.Path('os/owner-tools/history.json').read_text())['releases']
        before, after = [row['reference'] for row in release[-2:]]
        details = staged_lines(before, after, release[-3]['reference'], 'sha256:' + 'e' * 64)
        owner_source = pathlib.Path('os/owner-tools/owner.py').read_text()
        main = next(node for node in ast.parse(owner_source).body if isinstance(node, ast.FunctionDef) and node.name == 'main')
        # Execute only main()'s output statements with the result of the staged operation.
        prints = main.body[-3:]
        self.assertTrue(all(isinstance(node, ast.Expr) and node.value.func.id == 'print' for node in prints))
        (root / 'owner.py').write_text('''import os, pathlib, sys, time
root = pathlib.Path(os.environ['FIXTURE'])
(root / 'child.new').write_text(str(os.getpid()))
(root / 'child.new').replace(root / 'child')
while not (root / 'continue').is_file():
    time.sleep(.02)
''' + f'lines = {details!r}\n' + '\n'.join(ast.get_source_segment(owner_source, node) for node in prints)
            + "\nsys.stdout.flush()\n(root / 'finished').touch()\n")
        (root / 'relay.py').write_text('''import os, pathlib, signal, subprocess, sys
shell = subprocess.Popen(sys.argv[1:])
signal.signal(signal.SIGTERM, lambda *_: shell.terminate())
root = pathlib.Path(os.environ['FIXTURE'])
(root / 'relay.new').write_text(str(os.getpid()))
(root / 'relay.new').replace(root / 'relay')
sys.exit(bool(shell.wait()))
''')

        def wait_for(name):
            path = root / name
            deadline = time.monotonic() + 5
            while not path.exists() and time.monotonic() < deadline:
                time.sleep(.02)
            self.assertTrue(path.exists(), f'fixture did not publish {name}')
            return path

        with subprocess.Popen([sys.executable, '-c', script], start_new_session=True, stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE, text=True, env=env) as process:
            try:
                wait_for('child')
                os.kill(int(wait_for('relay').read_text()), signal.SIGTERM)
                _, stderr = process.communicate(timeout=5)
                self.assertEqual(process.returncode, 0, stderr)
                done = json.loads((root / 'out/done.json').read_text())
                caller_log = done['folder']['stdout'] + done['routine']['stdout']
                self.assertEqual(log.read_text(), caller_log)
                self.assertFalse((root / 'finished').exists())
                (root / 'continue').touch()
                wait_for('finished')
                proof = dict(uid=1001, mode=log.stat().st_mode & 0o777, text=log.read_text())
                result = walk.verify_sudo_term(done, proof)
                lines = walk.verify_pass(result, ['PASS install', 'PASS check', 'PASS update'])
                self.assertEqual(lines[-len(details)-1:-1], details)
                self.assertEqual(lines[-len(details)-2], 'PASS update')
                self.assertIn('manifest SHA256 ' + fingerprint, lines)
                self.assertNotIn('STOP', result['stdout'])
            finally:
                if process.poll() is None:
                    process.kill()
                if (root / 'relay').exists() and process.returncode is None:
                    with contextlib.suppress(ProcessLookupError):
                        os.kill(int((root / 'relay').read_text()), signal.SIGTERM)
                if (root / 'child').exists() and not (root / 'finished').exists():
                    with contextlib.suppress(ProcessLookupError):
                        os.kill(int((root / 'child').read_text()), signal.SIGTERM)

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
            env = dict(os.environ, TMPDIR=str(root), CASE=stage, FINGERPRINT=fingerprint, PYTHON=sys.executable, FIXTURE=tmp)
            if stage == 'sudo-term':
                self.run_sudo_term(script, root, env, log, fingerprint)
                return
            process = subprocess.run([sys.executable, '-c', script], start_new_session=True, capture_output=True,
                text=True, timeout=20, env=env)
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

    def test_sudo_term_cuts_the_published_caller_and_the_owner_completes_its_log(self):
        self.run_script('sudo-term', 'update-routine')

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

    def test_sudo_term_requires_an_interrupted_caller_and_a_private_log_with_its_output(self):
        done = dict(folder=dict(stdout='SHA256SUMS: OK\n'), routine=dict(status=1, stdout='PASS install\nPASS check\n'))
        proof = dict(uid=1001, mode=0o600, text='SHA256SUMS: OK\nPASS install\nPASS check\nPASS update\n')
        self.assertEqual(walk.verify_sudo_term(done, proof)['stdout'], proof['text'])
        for marker in ('PASS update\n', 'STOP: was stopped safely\n'):
            with self.subTest(marker=marker), self.assertRaisesRegex(AssertionError, 'unexpected output when the sudo caller ended'):
                walk.verify_sudo_term(dict(done, routine=dict(done['routine'], stdout=done['routine']['stdout'] + marker)), proof)

    def test_guardian_save_and_both_finalizer_lines_are_required(self):
        stops = release29_stop_replies()
        facts = dict(finalizer='Finalized deployment\nCleanup complete',
                     game='GUARDIAN_GAME save_asked id=9\nGUARDIAN_GAME save_answered id=9',
                     guard=stops['exited'])
        walk.verify_finalizer(facts, True)
        for field in facts:
            with self.subTest(field=field), self.assertRaises(AssertionError):
                walk.verify_finalizer(dict(facts, **{field: ''}), True)
        for close in ('failed', 'overrun'):
            with self.subTest(close=close), self.assertRaisesRegex(AssertionError, 'guardian did not save and close'):
                walk.verify_finalizer(dict(facts, guard=stops[close]), True)

    def test_finalizer_probe_reads_each_line_where_the_journal_keeps_it(self):
        # Attribution as in the dry run's journal (run 47223861962): the JVM's scope belongs to the user manager.
        rows = [('ostree-finalize-staged.service', 'ostree', 'Finalized deployment'),
                ('ostree-finalize-staged.service', 'ostree', 'Cleanup complete'),
                ('user@1001.service', 'aresos-walk-game', 'GUARDIAN_GAME save_asked id=1'),
                ('user@1001.service', 'aresos-walk-game', 'GUARDIAN_GAME save_answered id=1'),
                ('aresos-guardian.service', 'aresos-desktop', release29_stop_replies()['exited'])]

        def journalctl(argv, **kwargs):
            self.assertEqual(argv[:6], ['/usr/bin/journalctl', '-b', '-1', '--no-pager', '-o', 'cat'])
            wanted = set(zip(argv[6::2], argv[7::2]))
            return ''.join(text + '\n' for unit, name, text in rows if {('-u', unit), ('-t', name)} & wanted)

        output = io.StringIO()
        with mock.patch.object(subprocess, 'check_output', journalctl), contextlib.redirect_stdout(output):
            exec(compile(walk.FINALIZER, '<finalizer probe>', 'exec'), {})
        walk.verify_finalizer(json.loads(output.getvalue()), True)

    def test_guardian_fixture_stops_only_after_the_guardian_has_saved(self):
        # systemd stops Before= units later. Without it the home's mount took the fixture down during the save (run 47270392161).
        captured, started = [], []
        guest = SimpleNamespace(command=lambda *args: None)
        walk.arm_guardian(SimpleNamespace(guest=guest, capture=lambda stage, source: captured.append(source)))
        source, = captured
        guard = 'aresos-guardian.service'
        with tempfile.TemporaryDirectory() as tmp:
            fixture = dict(run=lambda *args: dict(returncode=0), WORLDS=tmp, AS_ARES=[], INSTANCE='/instance', GUARD=guard,
                           detached=lambda *args, **kw: started.append(kw['properties']),
                           wait_status=lambda *args: dict(lifecycle=True, state='STARTING'),
                           show=lambda unit, *args: dict(ActiveState='active' if unit == guard else 'missing'))
            with mock.patch('runpy.run_path', return_value=fixture), contextlib.redirect_stdout(io.StringIO()), \
                    mock.patch.object(pathlib.Path, 'read_text', return_value='{"java": {"path": "/java"}}'):
                exec(compile(source, '<guardian fixture>', 'exec'), {})
        properties, = started
        self.assertIn('--property=Before=' + guard, properties)
        unit = (pathlib.Path('os/config/usr/lib/systemd/system') / guard).read_text()
        self.assertIn('After=greetd.service user@1001.service', unit)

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
        proof = dict(boot_complete=dict(LoadState='loaded', ActiveState='failed', SubState='failed', Result='exit-code'),
                     boot_complete_log='failed on previous boot: B375 rehearsal finish marker')
        walk.verify_finish_error(proof)
        with self.assertRaises(AssertionError):
            walk.verify_finish_error(dict(proof, boot_complete=dict(ActiveState='inactive', Result='success')))
        with self.assertRaisesRegex(AssertionError, 'did not consume the marker'):
            walk.verify_finish_error(dict(proof, boot_complete_log='another fault'))

    def test_daily_mutation_or_successful_start_is_rejected(self):
        files = {f'{name} {action}': True for name in ('health.json', 'outcome.json') for action in ('write', 'replace', 'rename')}
        proof = session_start()
        walk.verify_denials(files, proof)
        for wrong, reason in ((session_start(status=0), 'could start the check unit'),
                              (session_start(stderr='A required dependency failed.'), 'could start the check unit'),
                              (session_start(session=2), 'active desktop session'),
                              (dict(status=1, stdout='', stderr='Failed to connect to bus'), 'did not run')):
            with self.subTest(reason=reason), self.assertRaisesRegex(AssertionError, reason):
                walk.verify_denials(files, wrong)
        for key in files:
            with self.subTest(operation=key), mock.patch.dict(files, {key: False}), self.assertRaises(AssertionError):
                walk.verify_denials(files, proof)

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
        self.assertIn('ConditionPathExists=!' + walk.PARKED_HOME + '\n', unit.split('[Service]')[0])
        self.assertNotIn('ExecStartPre=', unit)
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
                rows = walk.parked_home(window, 'parked')
            self.assertEqual(rows['AresHub/level.dat']['sha256'], walk.r29.sha256(b'saved fixture'))

    def test_the_guest_observer_runs_only_the_reader_while_the_unit_is_activating(self):
        guest = mock.Mock()
        window = SimpleNamespace(guest=guest, bootstrap=SimpleNamespace(CHECKOUT='/fixture'))
        walk.arm_reader(window, 'digest')
        command = guest.command.call_args.args[1]
        self.assertIn('ConditionPathExists=/usr/lib/systemd/system/' + walk.UNIT + '\n', command)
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

    def test_finish_marker_is_written_privately_on_the_verified_boot_partition(self):
        code = r28.program(walk.FINISH_MARKER, content=walk.FINISH_STAMP)
        for fs in ('rw', 'ro'):
            with self.subTest(superblock=fs), tempfile.TemporaryDirectory() as tmp:
                root = pathlib.Path(tmp)
                marker = root / BOOT_FAILURE.lstrip('/')
                with self.assertRaisesRegex(AssertionError, 'not the disposable guest boot partition'):
                    inject_on_fixture(code, root, fs=fs, serial='MICRON-KEEP')
                self.assertFalse(marker.exists())
                observed = inject_on_fixture(code, root, fs=fs)
                self.assertEqual(observed['marker'], BOOT_FAILURE)
                self.assertEqual(observed['content'], 'B375 rehearsal finish marker\n')
                self.assertEqual(marker.read_text(), observed['content'])
                self.assertEqual(observed['after'], observed['before'])
                marker.write_text('existing failure\n')
                with self.assertRaises(FileExistsError):
                    inject_on_fixture(code, root, fs=fs)
                self.assertEqual(marker.read_text(), 'existing failure\n')


class RecordingGuest:
    """Answers at the VM boundary. The walk still makes the calls and checks the answers."""

    def __init__(self, mode, root, fail=None, wrong=None):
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
        self.wrong = wrong
        self.pending = False
        self.caller_stage = None
        self.parking_armed = self.observer_armed = self.parked = False
        self.signed_in = False
        self.guest = mock.Mock()
        self.guest.command.side_effect = self.command
        self.guest.hard_reset.side_effect = lambda stage: self.note(stage + ':reset')
        self.guest.finish_shutdown.side_effect = self.session_shutdown
        self.td = SimpleNamespace(WORK=root, Guest=SimpleNamespace(target_override=None),
                                  save=lambda *args: None, start_installed=self.boot,
                                  marker=self.marker)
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

    def answer(self, probe, stage, good):
        if self.wrong is None or self.wrong[:2] != (probe, stage):
            return good
        self.note(f'wrong:{probe}:{stage}')
        _, _, path, value = self.wrong
        if not path:
            return value
        field = good
        for key in path[:-1]:
            field = field[key]
        field[path[-1]] = value
        return good

    def command(self, stage, script):
        self.note(stage)
        if stage == 'stage-4-arm-home-parking':
            self.parking_armed = f'ConditionPathExists=!{walk.PARKED_HOME}' in script
        if stage == 'stage-5-arm-reader':
            self.observer_armed = f'ConditionPathExists=/usr/lib/systemd/system/{walk.UNIT}' in script
        if stage == 'stage-5-parked-home-unit':
            assert self.parked, 'STOP: the guardian home was not parked before login'

    def checkpoint_state(self):
        return ((self.td.WORK / 'protected.raw').read_text(), (self.td.WORK / 'vars.fd').read_text(),
                self.audit.nvram, self.audit.all_nvram, self.audit.devices, self.audit.stage)

    def check_target(self, stage, expected):
        target = self.td.Guest.target_override
        assert (target.path.name if target else None) == expected, 'STOP: wrong target overlay at ' + stage
        if target:
            assert target.path.is_file() and target.backing == self.td.WORK / 'target.raw', \
                'STOP: wrong target backing file at ' + stage

    def boot(self, password, hashed, stage):
        assert not self.pending, 'a guest is still running'
        overlay = None if stage == 'one-password-start' else 'continuing.qcow2'
        if stage.startswith(('stage-2-before-staging', 'stage-2-sudo-term')):
            overlay = 'case.qcow2'
        self.check_target(stage, overlay)
        if stage == 'stage-3-start':
            assert self.checkpoint_state() == self.recovered, 'STOP: the second cut state was not carried forward'
        self.note('boot:' + stage)
        self.signed_in = False
        if stage == 'candidate-first-start':
            self.parked = self.parking_armed
        if stage == 'stage-7' and self.route.checks_after_start:
            assert self.parking_armed and self.parked, 'STOP: the old boot cannot skip its merged parking unit'
        self.pending = True
        return self.guest

    def finish(self, guest, audit, stage):
        assert self.pending and guest is self.guest
        self.pending = False
        for name in ('protected.raw', 'vars.fd'):
            (self.td.WORK / name).write_text(stage + ':' + name)
        self.audit.nvram, self.audit.all_nvram, self.audit.devices, self.audit.stage = range(4)
        self.audit.stage = stage
        if stage == 'one-password-start':
            self.checkpoint = self.checkpoint_state()
        if stage == 'stage-2-after-staging-recovered':
            self.recovered = self.checkpoint_state()
        self.note('finish:' + stage)

    def marker(self, audit, stage, **kwargs):
        self.check_target(stage, 'continuing.qcow2')
        self.note(stage)

    def branch(self, td, stage, source, overlay):
        self.note('branch:' + stage)
        assert self.checkpoint_state() == self.checkpoint, 'STOP: original firmware, protected disk or audit was not restored at ' + stage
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
        booted = self.answer('booted', stage, booted)
        rows = [dict(zip(('checksum', 'serial', 'osname'), self.identities[d]), pinned=d == order[-1],
                     booted=d == booted, staged=staged and i == 0,
                     **{'container-image-reference': 'image@' + d, 'container-image-reference-digest': d})
                for i, d in enumerate(order)]
        def slot(d):
            return dict(image=dict(imageDigest=d, image=dict(image='image@' + d)), pinned=d == order[-1],
                        ostree=dict(zip(('checksum', 'deploySerial', 'stateroot'), self.identities[d])))

        rollback = next(d for d in order[int(staged):] if d != booted)
        return self.answer('shape', stage, dict(rpm=dict(deployments=rows, transaction=None),
                    bootc=dict(status=dict(booted=slot(booted), rollback=slot(rollback),
                                           staged=slot(order[0]) if staged else None, rollbackQueued=queued))))

    @staticmethod
    def result(status, *lines, stderr='', **fields):
        return dict(status=status, stdout='\n'.join(lines) + '\n', stderr=stderr, **fields)

    def watch(self, window, stage, out, kind, digest):
        self.note('signal:' + kind)
        assert digest == self.after and stage == out
        return self.answer('watch', stage, dict(change=self.change(stage)))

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
        self.audit.windows_default = self.answer('firmware', stage, True)

    def routine_reply(self, stage):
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

    def finished_caller(self, stage, out, lines, seconds):
        if stage == 'stage-2-sudo-term':
            done = dict(folder=self.result(0, 'SHA256SUMS: OK'),
                        routine=self.result(1, 'PASS install', 'manifest SHA256 fixture-v8', 'PASS check'))
        else:
            done = dict(routine=self.routine_reply(stage), no_ticket=dict(status=1))
            if 'folder' in lines:
                done['folder'] = self.result(0, 'SHA256SUMS: OK')
        done = self.answer('caller', stage, done)
        if stage != 'stage-2-sudo-term':
            # The caller and its file report the same output even when a command did the wrong thing.
            self.caller_reply = done.get('folder', {}).get('stdout', '') + done['routine']['stdout']
        return done

    def capture(self, stage, source):
        self.note(stage)
        if stage == 'stage-8-forward-inject':
            return self.answer('probe', stage, inject_on_fixture(source, self.td.WORK))
        if stage == 'stage-5-daily-denials':
            assert 'systemctl' not in source, 'the file probe tried to start the unit from serial'
        if stage == 'stage-8-closed-one-shot':
            assert f'os.path.lexists({BOOT_FAILURE!r})' in source, 'the probe did not check the injected path'
        return self.answer('probe', stage, self.probe(stage))

    def boot_complete(self):
        # A normal OSTree boot meets the kernel condition. Neither OR trigger is present
        # after boot-complete has read and removed the injected failure stamp.
        assert 'ConditionKernelCommandLine=ostree' in BOOT_COMPLETE_UNIT
        assert 'Type=oneshot\nRemainAfterExit=yes' in BOOT_COMPLETE_UNIT
        marker, nextroot = (self.td.WORK / path.lstrip('/') for path in (BOOT_FAILURE, SOFT_BOOT))
        if marker.is_file():
            contents = marker.read_text()
            marker.unlink()
            # _ostree_sysroot_boot_complete() reports the contents as a failure after unlinking.
            log = 'ostree-finalize-staged.service failed on previous boot: ' + contents
            return dict(LoadState='loaded', ActiveState='failed', SubState='failed', Result='exit-code'), log
        if nextroot.is_file():
            return dict(LoadState='loaded', ActiveState='active', SubState='exited', Result='success'), ''
        return dict(LoadState='loaded', ActiveState='inactive', SubState='dead', Result='success'), ''

    def probe(self, stage):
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
                        guard=release29_stop_replies()['exited'] if self.route.checks_after_start else '')
        if stage == 'stage-5-daily-denials':
            return {f'{name} {action}': True for name in ('outcome.json', 'health.json')
                    for action in ('write', 'replace', 'rename')}
        if stage.endswith('-one-shot'):
            failed = stage == 'stage-8-failed-one-shot'
            closed = stage == 'stage-8-closed-one-shot'
            unit, journal = self.boot_complete()
            return dict(unit=dict(Result='success', ExecMainStatus='0', ExecMainStartTimestampMonotonic='1',
                                  ExecMainExitTimestampMonotonic='2'), boot='second' if closed else 'new', pending=failed,
                        boot_complete=unit, boot_complete_log=journal, sudo='', selinux='Enforcing', avcs='',
                        marker_present=(self.td.WORK / BOOT_FAILURE.lstrip('/')).exists(),
                        journal='nothing due:' if stage.startswith('stage-6') else 'check due:')
        if stage.endswith('-private-log'):
            return dict(uid=1001, mode=0o600, sha256=walk.r29.sha256(self.caller_reply.encode()))
        if stage == 'stage-4-reboot-windows':
            return ['aresos.terminal']
        return {}

    def extended_capture(self, stage, source, seconds):
        self.note(stage)
        if stage == 'stage-5-pending':
            return self.answer('extended', stage, dict(active='activating' if self.observer_armed else 'inactive',
                                                       reader=self.reader(stage, self.after)))
        details = staged_lines(self.route.before.reference, self.route.after.reference, 'image@' + self.order[1], self.order[-1])
        if stage.endswith('-owner-ended'):
            result = self.result(0, 'SHA256SUMS: OK', 'PASS install', 'manifest SHA256 fixture-v8',
                                 'PASS check', 'PASS update', *details, 'Full diagnostics: /var/lib/ares/records (private)')
            value = dict(uid=1001, mode=0o600, text=result['stdout'])
        else:
            assert stage == 'stage-3-caller-lost-log-complete'
            value = self.result(0, 'PASS check', 'PASS update again', *details,
                                'Full diagnostics: /var/lib/ares/records (private)')
        return self.answer('extended', stage, value)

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
            if stage in ('stage-8-failed', 'stage-8-closed'):
                reason += '. outcome.json records a shutdown finish error'
        return self.answer('reader', stage, self.result(status, {0: 'confirmed', 11: 'under way, or waiting for the restart', 12: 'did not finish',
                                    13: 'stopped before any change', 14: 'not confirmed yet'}[status],
                           f'{reason}. The running release digest is {running}.'))

    def public(self, stage):
        self.note('public:' + stage)
        if stage.startswith('stage-1'):
            return self.answer('public', stage, {})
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
        outcome = dict(word=word, status=status, digest=digest, change=self.change(stage),
                       boot='second' if stage == 'stage-8-closed' else 'new', made_in='old')
        if word == 'forward':
            outcome['finish'] = dict(boot_complete='failed', text='fixture marker', boot='new')
        public = {'outcome.json': dict(record=outcome, uid=0, mode=0o644, mtime_ns=1)}
        if stage.startswith(('stage-5', 'stage-6', 'stage-8')):
            verdict = 'stop' if status == 'open' else 'pass'
            health = dict(change=outcome['change'], digest=digest, boot=outcome['boot'], result=verdict, check=verdict,
                          lines=['STOP: The forward runs, but finishing it at the last shutdown reported an error: '
                                 'ostree-boot-complete.service (exit-code); get help'] if verdict == 'stop' else ['PASS check after-start'],
                          guardian='active', desktop='healthy')
            public['health.json'] = dict(record=health, uid=0, mode=0o644, mtime_ns=1)
        return self.answer('public', stage, public)

    def console_login(self, vm, guest, password, stage, commands):
        self.note('login:' + stage)
        assert not self.signed_in, 'STOP: tty3 is signed in and shows no login prompt at ' + stage
        self.signed_in = True
        return SimpleNamespace(run=self.console)

    def console(self, word, stage):
        self.note('console:' + stage)
        return self.answer('console', stage, {
            'previous': ['Previous AresOS queued for the next start ' + self.route.before.reference],
            'forward': ['Newest installed AresOS starts next ' + self.route.after.reference]}.get(word, []))

    def home(self, guest, stage, vm, **kwargs):
        worlds = {'Release28Rehearsal/level.dat': {'sha256': 'seed'}}
        if stage == 'stage-4-guardian-world':
            worlds['AresHub'] = {'sha256': 'saved'}
        return self.answer('home', stage, dict(stable={}, mutable={}, worlds=worlds))

    def daily_read(self, guest, stage, vm, argv):
        if stage == 'stage-5-check-unit-start':
            self.note(stage)
            assert tuple(argv[:-1]) == walk.SESSION_RUN and repr(walk.UNIT) in argv[-1]
            return self.answer('session', stage, session_start())
        return self.answer('parked', stage, self.result(0, json.dumps({'.': {'sha256': 'saved'}})))

    def state(self, stage):
        version = 'fixture-v8' if stage.startswith('stage-3-busy') else baseline.V7_FINGERPRINT
        return self.answer('state', stage, dict(entry='tools-' + version + '/at', records=[]))

    def run(self, mode):
        self.window_before = {}
        window = SimpleNamespace(vm=self.vm, guest=self.guest, probe_path=None, keyrings=None, before=self.window_before,
            bootstrap=SimpleNamespace(CHECKOUT='/fixture'),
            R1_SECONDS=30,
            setup=self.note, capture=self.capture, extended_capture=self.extended_capture,
            start_line=self.start_line, window=self.open,
            finished_caller=self.finished_caller, read=self.reader, public=self.public, state=self.state,
            log=lambda stage: stage + '.log', caller=self.caller, lines_are=lambda *args: None,
            windows=lambda stage, probe: self.capture(stage + '-' + probe, '') or [],
            result=lambda stage, *args, **kw: {'routine': self.answer('reboot', stage, self.result(1, 'Operation inhibited'))})
        window.checked_result = walk.WindowWalk.checked_result.__get__(window)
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
                (walk, 'daily_read', self.daily_read),
                (baseline, 'console_login', self.console_login),
                (baseline, 'reach', lambda *args, **kw: state),
                (registry_auth, 'baseline_run', lambda: {}),
                (r28, 'home', self.home),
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
    def run_model(self, mode, *, fail=None, wrong=None):
        with tempfile.TemporaryDirectory() as folder:
            model = RecordingGuest(mode, pathlib.Path(folder), fail, wrong)
            try:
                return model, model.run(mode)
            finally:
                self.assertFalse(model.pending)
                self.assertIsNone(model.td.Guest.target_override)
                self.assertFalse(any(path.name.startswith('one-password-checkpoint-') for path in model.td.WORK.iterdir()))
                if wrong:
                    self.assertIn(f'wrong:{wrong[0]}:{wrong[1]}', model.events)
                    self.assertNotIn('release-final-windows', model.events)

    def test_both_routes_run_the_guest_checks_in_order_and_record_completed_stages(self):
        for mode, stages in (('release-trial', [1, 2, 3, 4, 7]), ('release-qualify', list(range(1, 9)))):
            with self.subTest(mode=mode):
                model, receipt = self.run_model(mode)
                self.assertEqual(receipt['stages'], stages)
                expected = [
                    'window:stage-1-cancel', 'signal:before-staging', 'stage-2-before-staging:reset',
                    'refused-repeat:stage-2-before-staging-retry', 'signal:after-staging', 'stage-2-after-staging:reset',
                    'refused-repeat:stage-2-after-staging-retry', 'signal:sudo-term', 'stage-2-sudo-term:reset',
                    'signal:owner-term', 'signal:caller-kill', 'shape:stage-3-caller-lost', 'shape:stage-3-already-staged',
                    *(['stage-4-arm-home-parking', 'stage-5-arm-reader'] if 5 in stages else []),
                    'caller:stage-4-blocked', 'shape:stage-4-still-staged', 'stage-4-inhibitor-gone',
                    'caller:stage-4-reboot', *(['arm-guardian'] if 5 in stages else []),
                    'stage-4-reboot-windows', 'session-shutdown:stage-4-reboot', 'stage-4-prior-boot',
                    *(['stage-5-pending', 'stage-5-one-shot', 'stage-5-daily-denials', 'stage-5-check-unit-start',
                       'stage-5-reader-observer-cleanup', 'shape:candidate-first-start',
                       'stage-5-parked-home-cleanup', 'public:stage-6'] if 5 in stages else
                      ['shape:candidate-first-start', 'manual-confirm']),
                    'console:stage-7-previous', 'shape:stage-7-returned',
                    *(['stage-7-clean-test-units'] if 5 in stages else []),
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
                with self.assertRaisesRegex(RuntimeError, failure):
                    self.run_model(mode, fail=failure)

    def test_each_bad_guest_answer_stops_at_its_verdict(self):
        outcome = ('outcome.json', 'record')
        health = ('health.json', 'record')
        # Each row changes one answer, leaving later responses as they were.
        cases = [
            ('cancel', 'caller', 'stage-1-cancel', ('routine', 'stdout'), 'PASS install', 'password refusal ran the line'),
            ('unanswered', 'caller', 'stage-1-unanswered', ('routine', 'signalled'), [], 'stop only its own password helper'),
            ('wrong password', 'caller', 'stage-1-wrong', ('routine', 'stderr'), '', 'password refusal ran the line'),
            ('private log', 'probe', 'stage-1-cancel-private-log', ('mode',), 0o644, 'private log differs'),
            ('refusal changed tools', 'state', 'stage-1-cancel', ('entry',), 'wrong', 'refusal changed installed tools'),
            ('refusal changed public data', 'public', 'stage-1-cancel', (), {'unexpected': {}}, 'refusal left public update records'),
            ('first cut intent', 'public', 'stage-2-before-staging-frozen', (*outcome, 'status'), 'confirmed', 'unexpected public outcome'),
            ('second cut intent', 'watch', 'stage-2-after-staging', ('change',), 'wrong', 'cut interrupted a different change'),
            ('cut closes too soon', 'public', 'stage-2-before-staging-recovered', (*outcome, 'time'), 'different', 'closed the interrupted change'),
            ('Help guard after early cut', 'caller', 'stage-2-before-staging-retry', ('routine', 'stdout'), '', 'unexpected stopped line'),
            ('Help guard after late cut', 'caller', 'stage-2-after-staging-retry', ('routine', 'stdout'), '', 'unexpected stopped line'),
            ('retry closes the cut', 'public', 'stage-2-after-staging-retry', (*outcome, 'change'), 'wrong', 'retry closed a different change'),
            ('sudo really ended', 'caller', 'stage-2-sudo-term', ('routine', 'status'), 0, 'caller did not end after sudo'),
            ('sudo caller lost STOP trap', 'caller', 'stage-2-sudo-term', ('routine', 'stdout'),
             'PASS install\nPASS check\nSTOP in update\n', 'unexpected output when the sudo caller ended'),
            ('sudo orphan log mode', 'extended', 'stage-2-sudo-term-owner-ended', ('mode',), 0o644, 'interrupted log is not private'),
            ('sudo orphan log prefix', 'extended', 'stage-2-sudo-term-owner-ended', ('text',), 'lost the start', 'lost the caller output'),
            ('sudo orphan final PASS', 'extended', 'stage-2-sudo-term-owner-ended', ('text',),
             'SHA256SUMS: OK\nPASS install\nmanifest SHA256 fixture-v8\nPASS check\n', 'published line did not finish'),
            ('sudo staged shape', 'shape', 'stage-2-sudo-term', ('rpm', 'deployments', 0, 'staged'), False, 'unexpected staged row'),
            ('sudo sees the same change', 'watch', 'stage-2-sudo-term', ('change',), 'wrong', 'different update was staged after sudo ended'),
            ('busy STOP', 'caller', 'stage-3-busy', ('routine', 'stdout'), '', 'unexpected stopped line'),
            ('busy exit', 'caller', 'stage-3-busy', ('routine', 'status'), 1, 'busy lock did not return status 75'),
            ('busy records', 'state', 'stage-3-busy-after', ('records',), ['new'], 'wrote a private record'),
            ('superseded STOP', 'caller', 'stage-3-superseded', ('routine', 'stdout'), '', 'unexpected stopped line'),
            ('superseded records', 'state', 'stage-3-superseded-after', ('records',), ['new'], 'wrote a private record'),
            ('owner stopped safely', 'caller', 'stage-3-owner-term', ('routine', 'stdout'), 'PASS check\n', 'unexpected stopped line'),
            ('owner stop outcome', 'public', 'stage-3-owner-term', (*outcome, 'status'), 'open', 'unexpected public outcome'),
            ('owner stops same change', 'watch', 'stage-3-owner-term', ('change',), 'wrong', 'signal stopped a different change'),
            ('caller lost before readiness', 'extended', 'stage-3-caller-lost-log-complete', ('status',), 1, 'losing Claude ended the update'),
            ('caller lost staging evidence', 'extended', 'stage-3-caller-lost-log-complete', ('stdout',),
             'PASS check\nPASS update again\n', 'did not report the signed staging'),
            ('staged stock pin', 'shape', 'stage-3-caller-lost', ('rpm', 'deployments', -1, 'pinned'), False, 'stock identity or pin lost'),
            ('staged refusal', 'caller', 'stage-3-already-staged', ('routine', 'stdout'), '', 'unexpected stopped line'),
            ('staged rerun changed outcome', 'public', 'stage-3-already-staged', ('outcome.json', 'mtime_ns'), 2,
             'staged rerun changed the public outcome'),
            ('inhibitor refusal', 'reboot', 'stage-4-blocked', ('stdout',), '', 'not refused with the inhibitor'),
            ('inhibitor preserved staging', 'shape', 'stage-4-still-staged', ('bootc', 'status', 'staged'), None, 'unexpected pending state'),
            ('owner command still runs', 'probe', 'stage-4-reboot-owner-idle', ('owner_command',), True, 'command or tools stick is still present'),
            ('password window at restart', 'probe', 'stage-4-reboot-windows', (), ['ksshaskpass'], 'password window is open at restart'),
            ('Windows boot priority', 'firmware', 'stage-4-reboot', (), False, 'Windows did not remain first'),
            ('finalizer', 'probe', 'stage-4-prior-boot', ('finalizer',), 'Finalized deployment', 'finalizer has no clean end'),
            ('guardian failed close', 'probe', 'stage-4-prior-boot', ('guard',), release29_stop_replies()['failed'],
             'guardian did not save and close'),
            ('guardian close timeout', 'probe', 'stage-4-prior-boot', ('guard',), release29_stop_replies()['overrun'],
             'guardian did not save and close'),
            ('guardian reply', 'probe', 'stage-4-prior-boot', ('game',),
             'GUARDIAN_GAME save_asked id=9\nGUARDIAN_GAME save_answered id=8', 'guardian did not save and close'),
            ('booted shape', 'shape', 'candidate-first-start', ('bootc', 'status', 'rollback', 'pinned'), True,
             'bootc reference or pin disagrees with rollback'),
            ('wrong booted release', 'booted', 'candidate-first-start', (), 'sha256:' + 'b' * 64, 'wrong booted release'),
            ('reader observer', 'extended', 'stage-5-pending', ('active',), 'inactive', 'no reader sample while the one-shot was running'),
            ('one-shot', 'probe', 'stage-5-one-shot', ('unit', 'Result'), 'exit-code', 'after-start unit failed'),
            ('one-shot no sudo', 'probe', 'stage-5-one-shot', ('sudo',), 'sudo used', 'one-shot used sudo'),
            ('one-shot SELinux', 'probe', 'stage-5-one-shot', ('avcs',), 'avc: denied comm="python3"', 'SELinux refused a check'),
            ('health record', 'public', 'stage-5', (*health, 'change'), 'wrong', 'health and change do not agree'),
            ('another change confirmed', 'public', 'stage-5', (*outcome, 'made_in'), 'earlier', 'confirmed a different change'),
            ('health check', 'public', 'stage-5', (*health, 'lines'), [], 'health pass lacks the check'),
            ('health journal', 'probe', 'stage-5-one-shot', ('pending',), True, 'private journal and public outcome disagree'),
            ('daily write denial', 'probe', 'stage-5-daily-denials', ('health.json write',), False, 'daily user could change'),
            ('daily start denial', 'session', 'stage-5-check-unit-start', (), session_start(status=0), 'daily user could start'),
            ('serial instead of desktop', 'session', 'stage-5-check-unit-start', (), session_start(session=2),
             'active desktop session'),
            ('denials preserved files', 'public', 'stage-5-after-denials', ('health.json', 'mtime_ns'), 2, 'denials changed a public file'),
            ('parked home bytes', 'parked', 'stage-5-parked-home', ('stdout',), '{".":{"sha256":"changed"}}', 'saved-world contents'),
            ('nothing due', 'probe', 'stage-6-one-shot', ('journal',), 'check due:', 'second start tried another check'),
            ('second start pending', 'probe', 'stage-6-one-shot', ('pending',), True, 'second start has an open journal'),
            ('second start rewrote records', 'public', 'stage-6', ('health.json', 'mtime_ns'), 2, 'rewrote a public file'),
            ('previous queues', 'console', 'stage-7-previous', (), [], 'previous reported the wrong release'),
            ('return PASS', 'caller', 'stage-7-returned', ('routine', 'stdout'), '', 'published line did not finish'),
            ('return confirmation', 'caller', 'stage-7-returned', ('routine', 'stdout'), 'PASS check\n', 'check did not confirm the return'),
            ('return outcome', 'public', 'stage-7-returned', (*outcome, 'digest'), 'wrong', 'unexpected public outcome'),
            ('return home', 'home', 'stage-7-home', ('worlds', 'Release28Rehearsal/level.dat', 'sha256'), 'changed', 'saved-world contents'),
            ('return parked home', 'parked', 'stage-7-parked-home', ('stdout',), '{".":{"sha256":"changed"}}', 'saved-world contents'),
            ('forward queues', 'console', 'stage-8-forward', (), [], 'forward reported the wrong release'),
            ('outer boot remounted', 'probe', 'stage-8-forward-inject', ('after', 'vfs-options'), 'rw,relatime',
             '/boot mount options changed'),
            ('bad injected marker', 'probe', 'stage-8-forward-inject', ('content',), '', 'finish marker is missing or has the wrong content'),
            ('finish unit', 'probe', 'stage-8-failed-one-shot', ('boot_complete', 'Result'), 'success', 'boot-complete did not fail'),
            ('finish marker', 'probe', 'stage-8-failed-one-shot', ('boot_complete_log',), '', 'did not consume the marker'),
            ('finish error STOP', 'public', 'stage-8-failed', (*health, 'lines'), [], 'health lacks the shutdown finish STOP'),
            ('finish error record', 'public', 'stage-8-failed', (*outcome, 'finish', 'text'), '', 'did not record the shutdown finish error'),
            ('second boot-complete failure', 'probe', 'stage-8-closed-one-shot', ('boot_complete',),
             dict(LoadState='loaded', ActiveState='failed', SubState='failed', Result='exit-code'),
             'boot-complete was not skipped on the second start'),
            ('second boot-complete ran', 'probe', 'stage-8-closed-one-shot', ('boot_complete',),
             dict(LoadState='loaded', ActiveState='active', SubState='exited', Result='success'),
             'boot-complete was not skipped on the second start'),
            ('second boot retained the marker', 'probe', 'stage-8-closed-one-shot', ('marker_present',), True,
             'finish marker remains on the second start'),
            *((f'{boot} reader lost a message', 'reader', boot, ('stdout',),
               f'not confirmed yet\n{only}. The running release digest is sha256:{"c" * 64}.\n', 'reader reason or running digest')
              for boot in ('stage-8-failed', 'stage-8-closed')
              for only in ('the latest change is forward, with no current update outcome',
                           'outcome.json records a shutdown finish error')),
            ('finish error survived', 'public', 'stage-8-closed', (*outcome, 'finish', 'text'), 'changed', 'lost the original finish error'),
        ]
        for name, probe, stage, path, value, message in cases:
            with self.subTest(wrong=name), self.assertRaisesRegex(AssertionError, message):
                self.run_model('release-qualify', wrong=(probe, stage, path, value))
        with self.subTest(wrong='trial candidate home'), self.assertRaisesRegex(AssertionError, 'saved-world contents'):
            self.run_model('release-trial', wrong=('home', 'one-password-booted', ('worlds',), {}))

    def test_each_bad_reader_answer_stops_at_its_boot(self):
        shared = ['stage-1-cancel', 'stage-1-unanswered', 'stage-1-wrong',
                  *(f'stage-2-{cut}-{point}' for cut in ('before-staging', 'after-staging')
                    for point in ('before', 'frozen', 'recovered', 'retry')),
                  'stage-2-sudo-term', 'stage-3-early-refusals', 'stage-3-owner-term',
                  'stage-3-caller-lost', 'stage-3-already-staged', 'stage-4-blocked', 'stage-7-returned']
        for mode, stages in (
                ('release-qualify', [*shared, 'stage-5-pending', 'stage-5', 'stage-6', 'stage-8-forward',
                                     'stage-8-failed', 'stage-8-closed']),
                ('release-trial', ['trial-before-manual', 'trial-manual'])):
            for stage in stages:
                with self.subTest(reader=stage), self.assertRaisesRegex(AssertionError, 'reader exit differs at ' + stage):
                    self.run_model(mode, wrong=('reader', stage, ('status',), 99))
