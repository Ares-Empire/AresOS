"""The one-password trial and qualification on the disposable two-disk guest."""

import base64
import contextlib
from dataclasses import dataclass
import json
import pathlib
import re
import shlex
import subprocess

import registry_auth
import release28_walk as r28
import release29_walk as r29
import release29_probes as probes
import release_baseline as baseline
import tools_local

HOST_RECEIPT = pathlib.Path('os/manifest/ci/375/host-walk.json')
READ_PROBE = pathlib.Path('os/ci/release_walk_read.py')
AFTER_UPDATE = 'os/config/usr/libexec/aresos-after-update'
GUEST_CHECKOUT = (*baseline.V7_PATHS, AFTER_UPDATE)
UNIT = 'aresos-after-update.service'


@dataclass(frozen=True)
class Release:
    record: bytes

    @property
    def number(self):
        return json.loads(self.record)['tag'].split('-')[0]

    @property
    def reference(self):
        return json.loads(self.record)['reference']

    @property
    def digest(self):
        return self.reference.split('@')[1]


@dataclass(frozen=True)
class Route:
    before: Release
    after: Release
    checks_after_start: bool
    stages: tuple


def route_for(mode, records):
    source, target, automatic, stages = {
        'release-trial': ('28', '29', False, (1, 2, 3, 4, 7)),
        'release-qualify': ('29', '30', True, (1, 2, 3, 4, 5, 6, 7, 8)),
    }[mode]
    route = Route(Release(records[source]), Release(records[target]), automatic, stages)
    assert (route.before.number, route.after.number) == (source, target)
    return route


def verify_guest_checkout(repo, commit, head, source='.'):
    expected = baseline.git_rows(head, GUEST_CHECKOUT, source)
    observed = baseline.git_rows(commit, GUEST_CHECKOUT, repo)
    assert observed == expected, 'STOP: guest tools, pin, guide or reader dependency differs from the branch'
    assert expected[AFTER_UPDATE]['mode'] == '100755', 'STOP: the check after start lost its executable mode'
    return observed


def prepare_candidate(directory, v7, head, route, source='.'):
    assert r28.git('show', head + ':os/manifest/release.json', source=source) == route.after.record
    assert r28.git('show', head + ':' + r29.PAYLOAD + '/release.json', source=source) == route.after.record
    show = lambda path: r28.git('show', head + ':' + path, source=source)
    history = json.loads(show('os/owner-tools/history.json'))
    commands = json.loads(show('os/owner-tools/commands.json'))
    assert history['tools_version'] == 8
    assert [row['reference'] for row in history['releases'][-2:]] == [route.before.reference, route.after.reference]
    fingerprint = r29.sha256(show(r29.PAYLOAD + '/SHA256SUMS'))
    bootstrap = {'__name__': 'announced_bootstrap'}
    exec(compile(show('os/owner-tools/bootstrap.py'), 'announced bootstrap.py', 'exec'), bootstrap)
    tag = json.loads(route.after.record)['tag']
    expected = bootstrap['lines'](fingerprint, tag)
    assert all(commands.get(key) == value for key, value in expected.items()), 'STOP: branch commands differ from the published line generator'
    guide = show(r28.GUIDE).decode().splitlines()
    assert (guide[0], guide[2]) == (r28.guide_line(fingerprint, 8), fingerprint)
    directory.mkdir()
    repo = directory / 'stand-in.git'
    subprocess.run(['git', 'clone', '--quiet', '--bare', str(v7['repository']), str(repo)], check=True)
    commit, _ = baseline.append_checkout(repo, 'main', v7['commits']['announced'], head, GUEST_CHECKOUT, source)
    equal = verify_guest_checkout(repo, commit, head, source)
    return dict(repository=repo, bundle=baseline.archive(repo, directory / 'stand-in.bundle', 'main'),
                commits=dict(announced=commit), trees=dict(announced=equal['os/owner-tools']['object']),
                fingerprint=fingerprint, version=8, commands=commands,
                equality=dict(head=head, paths=equal, commit=commit))


def prepare(vm, mode, head):
    prepared = baseline.prepare(vm, mode)
    if mode == 'release-baseline':
        return prepared, None, None
    if mode == 'release-qualify':
        record = pathlib.Path('os/manifest/releases/30.json').read_bytes()
        candidate = json.loads(record)
        assert candidate['base'] == json.loads(prepared.records['29'])['base']
        prepared.candidate_registry = r29.read_json(pathlib.Path('evidence/release-candidate-registry.json'))
        registry_auth.check_candidate_registry(prepared.candidate_registry, candidate, registry_auth.baseline_run())
        prepared.records['30'] = record
    route = route_for(mode, prepared.records)
    candidate = prepare_candidate(vm.td.WORK / 'stand-in-375-v8', prepared.v7, head, route)
    return prepared, route, candidate


def guest_program(guest, stage, source):
    path = '/run/aresos-' + stage + '.py'
    encoded = base64.b64encode(source.encode()).decode()
    guest.command(stage + '-program', f'printf %s {encoded} | base64 -d > {path}; chmod 0644 {path}')
    return path


def daily_read(guest, stage, vm, argv):
    command = r28.program('''import json, os, subprocess
command = @AS_ARES@ + @ARGV@
done = subprocess.run(command, cwd='/', stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=25)
print(json.dumps(dict(status=done.returncode, stdout=done.stdout, stderr=done.stderr)))
''', as_ares=r28.AS_ARES, argv=argv)
    return probes.capture(guest, stage, vm, command)


def verify_reader(answer, running, status, reason):
    assert answer['stderr'] == '' and answer['status'] == status, 'STOP: reader exit differs: ' + json.dumps(answer)
    lines = answer['stdout'].splitlines()
    assert len(lines) == 2 and lines[0] == {0: 'confirmed', 11: 'under way, or waiting for the restart',
        12: 'did not finish', 13: 'stopped before any change', 14: 'not confirmed yet'}[status]
    assert reason in lines[1] and lines[1].endswith(f'The running release digest is {running}.'), \
        'STOP: reader reason or running digest differs: ' + json.dumps(answer)


class WindowWalk(r28.Walk):
    def setup(self, stage):
        self.upload_bundle(stage)
        origin, checkout = tools_local.GUEST_ORIGIN, self.bootstrap.CHECKOUT
        ares = tools_local.AS_ARES
        head = self.standin['commits']['announced']
        self.guest.command(stage + '-origin', '\n'.join([
            'set -e', ares + f'git -C {origin} fetch --quiet /run/aresos-standin.bundle refs/heads/main:refs/heads/one-password',
            ares + f'git -C {origin} update-ref refs/heads/main {head}',
            ares + f'git -C {checkout} pull --quiet --ff-only origin main',
            f'test "$({ares}git -C {checkout} rev-parse HEAD)" = {head}',
            ares + f'git -C {checkout} diff --exit-code HEAD -- ' + shlex.join(GUEST_CHECKOUT)]))

    def extended_capture(self, stage, source, seconds):
        command = self.vm.sw.framed('python3 -c ' + shlex.quote(source))
        output = self.guest.command(stage, command, timeout=seconds + 30)
        value = json.loads(self.vm.sw.decode_export(output))
        self.vm.td.save(stage, value)
        return value

    def focused(self, stage):
        source = probes.DESKTOP_ENV + r28.program('''import json
command=daily(supervisor())+['/usr/bin/python3', @PATH@, 'focus']
print(subprocess.check_output(command, cwd='/', text=True, timeout=6))
''', path=self.probe_path)
        return probes.capture(self.guest, stage + '-focused', self.vm, source)

    def launch(self, stage, out, shot):
        assert self.focused(shot) == ['aresos.terminal'], 'STOP: Terminal lacks focus at ' + stage
        super().launch(stage, out, shot)

    def focus_window(self, stage, seen):
        active = self.focused(stage)
        assert active in (['org.kde.ksshaskpass'], ['ksshaskpass']), 'STOP: password window lacks focus at ' + stage
        # The helper could have timed out while Wayland replied.
        current = self.capture(stage + '-focused-helper', tools_local.program('import pathlib,json\n' + tools_local.PROC +
            'found=rows()\nprint(json.dumps(helpers_of(@SUDO@,found)))\n', sudo=seen['sudo']))
        assert current == [seen['helper']], 'STOP: the focused helper changed before input'

    def read(self, stage, digest):
        return daily_read(self.guest, stage + '-reader', self.vm,
                          ['/usr/bin/python3', self.bootstrap.CHECKOUT + '/os/owner-tools/result.py', digest])

    def public(self, stage):
        answer = daily_read(self.guest, stage + '-public', self.vm, ['/usr/bin/python3', self.probe_path, 'public'])
        assert answer['status'] == 0 and not answer['stderr'], 'STOP: public files cannot be read as daily user'
        return json.loads(answer['stdout'])

    def start_line(self, stage, entry, *, unanswered=0):
        entries = dict(routine=entry)
        if entry == 'update-routine':
            entries['folder'] = 'tools-folder'
        steps = ('folder', 'routine', 'no-ticket') if 'folder' in entries else ('routine', 'no-ticket')
        out = self.caller(stage, steps, self.standin['commits']['announced'], entries=entries,
                          unanswered=unanswered, private_log=self.log(stage))
        return out, {step: self.standin['commands'][key] for step, key in entries.items()}

    def log(self, stage):
        return str(pathlib.PurePosixPath(self.bootstrap.CHECKOUT).parent / '.local/state/aresos' / (stage + '.log'))

    def checked_result(self, stage, out, lines, *, seconds=2100):
        ready = tools_local.program(tools_local.LAUNCHED, path=out + '/done.json', seconds=seconds)
        done = self.extended_capture(stage + '-caller-ended', ready, seconds)
        assert done['found'], 'STOP: published caller exceeded its deadline at ' + stage
        done = self.result(stage, out, seconds=5)
        probes.caller_in_session(self.guest, stage, self.vm, done)
        self.lines_are(done, lines)
        if 'folder' in lines:
            assert done['folder']['status'] == 0 and 'SHA256SUMS: OK' in done['folder']['stdout']
        proof = self.capture(stage + '-private-log', r28.program(PRIVATE_LOG, path=self.log(stage)))
        expected = done.get('folder', {}).get('stdout', '') + done['routine']['stdout']
        verify_log(proof, expected)
        if done['routine']['status'] == 0:
            assert done['no_ticket']['status'] != 0, 'STOP: sudo kept a ticket after the window'
        return done['routine']


PRIVATE_LOG = '''import hashlib,json,pathlib,stat
path=pathlib.Path(@PATH@)
info=path.lstat()
assert stat.S_ISREG(info.st_mode)
print(json.dumps(dict(uid=info.st_uid, mode=stat.S_IMODE(info.st_mode), sha256=hashlib.sha256(path.read_bytes()).hexdigest())))
'''


def verify_log(proof, expected):
    assert proof == dict(uid=1001, mode=0o600, sha256=r29.sha256(expected.encode())), \
        'STOP: the private log differs from the complete caller output'


def verify_pass(result, passes):
    lines = result['stdout'].splitlines()
    assert result['status'] == 0 and [line for line in lines if line.startswith('PASS ')] == passes, \
        'STOP: the published line did not finish: ' + json.dumps(result)
    return lines


def verify_refusal(result, refusal):
    text = result['stdout'] + result['stderr']
    assert result['status'] != 0 and 'PASS ' not in text and refusal in text, \
        'STOP: the password refusal ran the line or changed its reason: ' + json.dumps(result)


class UpdateWalk:
    def __init__(self, vm, audit, password, hashed, daily_password, prepared, route, candidate, start):
        self.vm, self.audit, self.password, self.hashed = vm, audit, password, hashed
        self.daily_password, self.times, self.route, self.candidate = daily_password, prepared.times, route, candidate
        self.stock, self.order, self.identities = start.stock, start.order, start.identities
        self.before, self.after = route.before, route.after
        assert self.order[0] == self.before.digest
        self.new_order = [self.after.digest, self.before.digest, self.order[-1]]
        self.back_order = [self.before.digest, self.after.digest, self.order[-1]]
        self.bootstrap = vm.bundle_module('bootstrap')

    @contextlib.contextmanager
    def boot(self, stage, *, terminal=True):
        guest = self.vm.td.start_installed(self.password, self.hashed, stage)
        try:
            walk = WindowWalk(self.vm, guest, self.daily_password, self.candidate, bootstrap=self.bootstrap)
            if terminal:
                r29.terminal(guest, stage, self.vm)
            walk.probe_path = guest_program(guest, stage + '-read', READ_PROBE.read_text())
            walk.keyrings = walk.capture(stage + '-keyrings', tools_local.KEYRINGS)
            yield walk
        finally:
            self.vm.finish(guest, self.audit, stage)

    def shape(self, walk, stage, order=None, running=None, retained=None, **options):
        return r29.shape(self.vm, walk.guest, stage, self.stock, order or self.order,
                         running or self.before.digest, self.identities if retained is None else retained, **options)

    def reader(self, walk, stage, running, status, reason):
        verify_reader(walk.read(stage, self.after.digest), running, status, reason)

    def action(self, entry):
        actions = {'update-routine': 'update to AresOS ' + self.after.number,
                   'update-again-routine': 'repeat the update to AresOS ' + self.after.number}
        return (actions | self.bootstrap.ACTIONS)[entry]

    def open(self, walk, stage, entry, answer='password', *, unanswered=0, previous=None, out=None):
        out, lines = out or walk.start_line(stage, entry, unanswered=unanswered)
        dialog = walk.window(stage, out, self.candidate['fingerprint'], self.action(entry), answer, previous=previous)
        return out, lines, dialog

    def line(self, walk, stage, entry, **kwargs):
        out, lines, _ = self.open(walk, stage, entry, **kwargs)
        return walk.checked_result(stage, out, lines)

    def refused(self, walk):
        self.shape(walk, 'stage-1-initial')
        initial = walk.state('stage-1-initial')
        assert initial['entry'] == 'tools-' + baseline.V7_FINGERPRINT + '/at'
        assert walk.public('stage-1-initial') == {}
        for case, answer in [('cancel', 'escape'), ('unanswered', None), ('wrong', 'wrong')]:
            stage = 'stage-1-' + case
            with self.times.stage(stage):
                out, lines, prompt = self.open(walk, stage, 'update-routine', answer,
                    unanswered=walk.R1_SECONDS if case == 'unanswered' else 0)
                if case == 'wrong':
                    for i in (2, 3):
                        retry = f'{stage}-{i}'
                        walk.before[retry] = walk.before[stage]
                        _, _, prompt = self.open(walk, retry, 'update-routine', 'wrong',
                                                 previous=prompt['helper'], out=(out, lines))
                result = walk.checked_result(stage, out, lines, seconds=60)
                verify_refusal(result, '3 incorrect password attempts' if case == 'wrong' else 'no password was provided')
                if case == 'unanswered':
                    assert result['signalled'] == [prompt['helper']] and result['helper_gone']
                else:
                    assert result['signalled'] == []
                final = walk.state(stage)
                assert {k: v for k, v in final.items() if k != 'folder'} == {k: v for k, v in initial.items() if k != 'folder'}
                assert walk.public(stage) == {}
                self.shape(walk, stage)
                self.reader(walk, stage, self.before.digest, 14, 'outcome.json is missing')

    def verify_staged(self, walk, stage, result, *, repeat=False):
        expected = ['PASS check', 'PASS update again'] if repeat else ['PASS install', 'PASS check', 'PASS update']
        lines = verify_pass(result, expected)
        assert 'Signed exact release staged ' + self.after.reference in lines
        assert 'Running release stays as rollback ' + self.before.reference in lines
        if not repeat:
            assert 'manifest SHA256 ' + self.candidate['fingerprint'] in lines
        retired = [line for line in lines if line.endswith(' is removed when the update finishes at shutdown')]
        assert len(retired) == 1 and self.order[1] in retired[0], 'STOP: update has the wrong retirement'
        orders = [line for line in lines if line.startswith('Boot menu after the update finishes at shutdown (expected):')]
        assert len(orders) == 1 and all(digest[7:19] in row for digest, row in zip(self.new_order, orders[0].split('; '), strict=True))
        self.staged = self.shape(walk, stage, [self.after.digest, *self.order], staged=True)
        self.reader(walk, stage, self.before.digest, 11, 'the update is still open in this boot')

    def start_candidate(self, walk):
        self.retained = {digest: self.staged[digest] for digest in self.new_order}
        self.shape(walk, 'candidate-first-start', self.new_order, self.after.digest, self.retained)
        if self.route.checks_after_start:
            return
        self.reader(walk, 'trial-before-manual', self.after.digest, 14, "check after the start hasn't finished yet")
        r29.terminal(walk.guest, 'trial-manual', self.vm)
        console = baseline.console_login(self.vm, walk.guest, self.password, 'trial-manual', self.candidate['commands'])
        lines = self.vm.result_lines(console.run('check', 'trial-manual-check'))
        r29.confirm(self.vm, walk.guest, console, 'trial-manual', lines, 'Update', self.after.reference, self.new_order,
                    self.candidate)
        self.reader(walk, 'trial-manual', self.after.digest, 14, 'health.json is missing')

    def session_reboot(self, walk, stage, *, blocked=False):
        guest = walk.guest
        guest.media_absent(stage)
        reboot = '/usr/bin/systemctl --no-ask-password reboot'
        # The gate lets us inspect the caller before it can shut the VM down.
        ready = '/run/aresos-' + stage + '-reboot'
        line = f'while ! test -f {ready}; do sleep .2; done; exec {reboot}'
        out = walk.caller(stage, ('routine',), self.candidate['commits']['announced'],
                          lines={'routine': line}, private_log=walk.log(stage))
        caller = walk.capture(stage + '-identity', tools_local.program(tools_local.WAIT, path=out + '/caller.json', seconds=20))
        probes.caller_in_session(guest, stage, self.vm, caller)
        walk.lines_are(caller, {'routine': line})
        assert caller['uid'] == 1001 and caller['terminal'] is False
        idle = walk.capture(stage + '-owner-idle', OWNER_IDLE)
        assert idle == dict(owner_command=False, tools_stick=False), 'STOP: a command or tools stick is still present'
        guest.command(stage + '-approved', 'touch ' + ready)
        if blocked:
            done = walk.result(stage, out, seconds=30)['routine']
            verify_inhibited(done)
        else:
            guest.finish_shutdown(stage, 'guest-reset', timeout=300)

    def restart(self, walk):
        guest = walk.guest
        if self.route.checks_after_start:
            arm_guardian(walk)
            self.guard_home = r28.home(guest, 'stage-4-guardian-world', self.vm, write_saves=True)
            arm_reader(walk, self.after.digest)
        else:
            r29.save_gate(self.vm, guest, 'stage-4-r28-closed')
        holder = walk.capture('stage-4-inhibitor', INHIBITOR)
        try:
            self.session_reboot(walk, 'stage-4-blocked', blocked=True)
            self.shape(walk, 'stage-4-still-staged', [self.after.digest, *self.order], staged=True)
            self.reader(walk, 'stage-4-blocked', self.before.digest, 11, 'the update is still open in this boot')
        finally:
            guest.command('stage-4-release-inhibitor', 'kill -TERM ' + str(int(holder['pid'])))
        walk.capture('stage-4-inhibitor-gone', INHIBITOR_GONE)
        self.session_reboot(walk, 'stage-4-reboot')
        assert self.audit.windows_default is True

    def finish_evidence(self, walk):
        facts = walk.capture('stage-4-prior-boot', FINALIZER)
        verify_finalizer(facts, self.route.checks_after_start)

    def first_start(self, walk):
        pending = walk.capture('stage-5-pending', tools_local.program(tools_local.WAIT, path=READER_SAMPLE, seconds=30))
        assert pending['active'] == 'activating', 'STOP: no reader sample while the one-shot was running'
        self.vm.td.save('stage-5-reader-while-running', pending)
        reason = pending['reader']['stdout']
        waiting = 'health.json is missing' if 'health.json is missing' in reason else "check after the start hasn't finished yet"
        verify_reader(pending['reader'], self.after.digest, 14, waiting)
        evidence = after_start(walk, 'stage-5')
        self.confirmed_public = walk.public('stage-5')
        verify_health(self.confirmed_public, evidence, 'update', 'confirmed', self.after.digest, 'pass')
        self.reader(walk, 'stage-5', self.after.digest, 0, 'update outcome and health pass agree')
        refused = walk.capture('stage-5-daily-denials', DAILY_DENIALS)
        verify_denials(refused)
        assert walk.public('stage-5-after-denials') == self.confirmed_public
        walk.guest.command('stage-5-reader-observer-cleanup', 'rm -- ' + READER_UNIT_FILES)

    def second_start(self, walk):
        evidence = after_start(walk, 'stage-6')
        assert 'nothing due:' in evidence['journal'] and 'check due:' not in evidence['journal']
        assert not evidence['pending']
        assert walk.public('stage-6') == self.confirmed_public, 'STOP: the second start rewrote a public file'
        self.shape(walk, 'stage-6', self.new_order, self.after.digest, self.retained)
        self.reader(walk, 'stage-6', self.after.digest, 0, 'update outcome and health pass agree')

    def forward_with_error(self, walk):
        stage = 'stage-8-forward'
        console = baseline.console_login(self.vm, walk.guest, self.password, stage, self.candidate['commands'])
        lines = self.vm.result_lines(console.run('forward', stage))
        assert 'Newest installed AresOS starts next ' + self.after.reference in lines
        self.shape(walk, stage, self.new_order, self.before.digest, self.retained, queued=True)
        self.reader(walk, stage, self.before.digest, 14, 'the latest change is forward, with no current update outcome')
        walk.capture(stage + '-inject', FINISH_MARKER)
        r29.save_gate(self.vm, walk.guest, stage)
        console.run('reboot', stage + '-reboot')

    def finish_error(self):
        with self.times.stage('stage-8-first-start'), self.boot('stage-8-first-start', terminal=False) as walk:
            evidence = after_start(walk, 'stage-8-failed')
            verify_finish_error(evidence)
            self.shape(walk, 'stage-8-failed', self.new_order, self.after.digest, self.retained)
            outcome = verify_health(walk.public('stage-8-failed'), evidence, 'forward', 'open', self.after.digest, 'stop')
            assert outcome['finish']['boot_complete'] == 'failed' and outcome['finish']['text']
            self.reader(walk, 'stage-8-failed', self.after.digest, 14, 'outcome.json records a shutdown finish error')
        with self.times.stage('stage-8-second-start'), self.boot('stage-8-second-start', terminal=False) as walk:
            evidence = after_start(walk, 'stage-8-closed')
            self.shape(walk, 'stage-8-closed', self.new_order, self.after.digest, self.retained)
            closed = verify_health(walk.public('stage-8-closed'), evidence, 'forward', 'confirmed-with-finish-error',
                                   self.after.digest, 'pass')
            assert closed['change'] == outcome['change'] and closed['finish'] == outcome['finish']
            self.reader(walk, 'stage-8-closed', self.after.digest, 14, 'the latest change is forward, with no current update outcome')

    def return_to_old(self, walk):
        stage = 'stage-7-previous'
        console = baseline.console_login(self.vm, walk.guest, self.password, stage, self.candidate['commands'])
        lines = self.vm.result_lines(console.run('previous', stage))
        assert 'Previous AresOS queued for the next start ' + self.before.reference in lines
        self.shape(walk, stage, self.back_order, self.after.digest, self.retained, queued=True)
        r29.save_gate(self.vm, walk.guest, stage)
        console.run('reboot', stage + '-reboot')

    def confirm_return(self, walk):
        stage = 'stage-7-returned'
        self.shape(walk, stage, self.back_order, self.before.digest, self.retained)
        result = self.line(walk, stage, 'check-routine')
        lines = verify_pass(result, ['PASS check'])
        assert 'Return to ' + self.before.reference + ' confirmed after the restart' in lines
        verify_outcome(walk.public(stage), 'previous', 'confirmed', self.before.digest)
        self.reader(walk, stage, self.before.digest, 14, 'the latest change is previous, with no current update outcome')

    def interruptions(self):
        names = ('target.raw', 'protected.raw', 'vars.fd')
        work = self.vm.td.WORK
        checkpoint = work / 'one-password-checkpoint'
        checkpoint.mkdir()
        audit_fields = {key: getattr(self.audit, key) for key in ('nvram', 'all_nvram', 'devices', 'stage')}
        try:
            for name in names:
                copy_disk(work / name, checkpoint / name)
            for cut in ('before-staging', 'after-staging'):
                for name in names:
                    copy_disk(checkpoint / name, work / name)
                for key, value in audit_fields.items():
                    setattr(self.audit, key, value)
                with self.times.stage('stage-2-' + cut):
                    self.cut(cut)
        finally:
            for name in names:
                (checkpoint / name).unlink(missing_ok=True)
            checkpoint.rmdir()

    def cut(self, cut):
        stage = 'stage-2-' + cut
        with self.boot(stage) as walk:
            self.shape(walk, stage + '-clean')
            verify_reader(walk.read(stage + '-before', self.after.digest), self.before.digest, 14, 'outcome.json is missing')
            out, _, _ = self.open(walk, stage, 'update-routine')
            seen = watch_update(walk, stage, out, cut, self.after.digest)
            if cut == 'after-staging':
                self.shape(walk, stage + '-frozen', [self.after.digest, *self.order], staged=True)
            opened = verify_outcome(walk.public(stage + '-frozen'), 'update', 'open', self.after.digest)
            self.reader(walk, stage + '-frozen', self.before.digest, 11, 'the update is still open in this boot')
            assert seen['change'] == opened['change']
            walk.guest.hard_reset(stage)
        with self.boot(stage + '-recovered') as walk:
            self.shape(walk, stage + '-recovered')
            current = verify_outcome(walk.public(stage + '-recovered'), 'update', 'open', self.after.digest)
            assert current == opened, 'STOP: a command closed the interrupted change before it was read'
            self.reader(walk, stage + '-recovered', self.before.digest, 12, 'announced release is missing')
            result = self.line(walk, stage + '-retry', 'update-routine')
            verify_stop(result, ['PASS install', 'PASS check'], 'Help decides a repeat; nothing was changed')
            self.shape(walk, stage + '-retry')
            closed = verify_outcome(walk.public(stage + '-retry'), 'update', 'not-applied', self.after.digest)
            assert closed['change'] == opened['change']
            self.reader(walk, stage + '-retry', self.before.digest, 12, 'update was not applied')

    def early_refusals(self, walk):
        stage = 'stage-3-busy'
        holder = walk.capture(stage + '-lock', HOLD_LOCK)
        state = walk.state(stage + '-before')
        try:
            reply = self.line(walk, stage, 'check-routine')
            verify_stop(reply, [], 'Another owner command is running')
            assert reply['status'] == 75
            verify_no_private_record(state, walk.state(stage + '-after'))
        finally:
            walk.guest.command(stage + '-unlock', 'kill -TERM ' + str(int(holder['pid'])))
        stage = 'stage-3-superseded'
        version7 = 'tools-' + baseline.V7_FINGERPRINT
        version8 = 'tools-' + self.candidate['fingerprint']
        walk.guest.command(stage + '-fixture', swap_entry(version8, version7, make_old=True))
        state = walk.state(stage + '-before')
        try:
            reply = self.line(walk, stage, 'check-routine')
            verify_stop(reply, [], 'not the installed entry')
            verify_no_private_record(state, walk.state(stage + '-after'))
        finally:
            walk.guest.command(stage + '-restore', swap_entry(version7, version8))
        self.shape(walk, 'stage-3-early-refusals')
        self.reader(walk, 'stage-3-early-refusals', self.before.digest, 12, 'update was not applied')

    def repeat(self, walk):
        self.early_refusals(walk)
        stage = 'stage-3-root-term'
        out, lines, _ = self.open(walk, stage, 'update-again-routine')
        watch_update(walk, stage, out, 'sudo-term', self.after.digest)
        result = walk.checked_result(stage, out, lines)
        verify_stop(result, ['PASS check'], 'was stopped safely')
        self.shape(walk, stage)
        verify_outcome(walk.public(stage), 'update', 'stopped-not-applied', self.after.digest)
        self.reader(walk, stage, self.before.digest, 13, 'stopped and left the deployment unchanged')

        stage = 'stage-3-caller-lost'
        out, lines, _ = self.open(walk, stage, 'update-again-routine')
        watch_update(walk, stage, out, 'caller-kill', self.after.digest)
        caller = walk.capture(stage + '-identity', tools_local.program(tools_local.WAIT, path=out + '/caller.json', seconds=20))
        walk.lines_are(caller, lines)
        probes.caller_in_session(walk.guest, stage, self.vm, caller)
        source = r28.program(LOST_CALLER_LOG, out=out, log=walk.log(stage), seconds=2100)
        result = walk.extended_capture(stage + '-log-complete', source, 2100)
        assert result['status'] == 0, 'STOP: losing Claude ended the update. Review the guide before the pin'
        self.verify_staged(walk, stage, result, repeat=True)

        stage = 'stage-3-already-staged'
        before = walk.public(stage + '-before')
        result = self.line(walk, stage, 'update-routine')
        verify_stop(result, ['PASS install', 'PASS check'], 'waits for the restart: restart first')
        self.shape(walk, stage, [self.after.digest, *self.order], staged=True)
        assert walk.public(stage) == before
        self.reader(walk, stage, self.before.digest, 11, 'the update is still open in this boot')

    def run(self):
        stages = self.route.stages
        assert (1, 3, 4, 7) == tuple(n for n in stages if n in (1, 3, 4, 7))
        with self.times.stage('stage-1-refusals'), self.boot('one-password-start') as walk:
            walk.setup('one-password-origin')
            self.home = r28.home(walk.guest, 'one-password-start', self.vm, plant=True, write_saves=True)
            self.refused(walk)
        if 2 in stages:
            with self.times.stage('stage-2-cuts'):
                self.interruptions()
        with self.boot('stage-3-start') as walk:
            with self.times.stage('stage-3-stage-update'):
                if 2 in stages:
                    self.repeat(walk)
                else:
                    result = self.line(walk, 'stage-3-update', 'update-routine')
                    self.verify_staged(walk, 'stage-3-update', result)
            with self.times.stage('stage-4-session-restart'):
                self.restart(walk)
        with self.times.stage('stage-5-after-start' if 5 in stages else 'trial-manual-confirmation'):
            with self.boot('candidate-first-start', terminal=False) as walk:
                if 5 in stages:
                    self.first_start(walk)
                self.start_candidate(walk)
                with self.times.stage('stage-4-finalizer-evidence'):
                    self.finish_evidence(walk)
                expected_home = self.guard_home if self.route.checks_after_start else self.home
                r28.home_unchanged(expected_home, r28.home(walk.guest, 'one-password-booted', self.vm, write_saves=True),
                                   prism_started=True)
                if self.route.checks_after_start:
                    # Keep the guardian fixture for evidence without asking Prism to open it again.
                    walk.guest.command('stage-5-park-fixture-world', tools_local.AS_ARES + 'mv -T -- '
                        '/var/home/ares/.local/share/aresos/worlds/AresHub /var/home/ares/aresos-walk-saved-home')
                if 6 not in stages:
                    with self.times.stage('stage-7-queue-previous'):
                        self.return_to_old(walk)
        if 6 in stages:
            with self.times.stage('stage-6-next-start'), self.boot('stage-6', terminal=False) as walk:
                self.second_start(walk)
                with self.times.stage('stage-7-queue-previous'):
                    self.return_to_old(walk)
        with self.times.stage('stage-7-return'), self.boot('stage-7', terminal=True) as walk:
            self.confirm_return(walk)
            r28.home_unchanged(self.home, r28.home(walk.guest, 'stage-7-home', self.vm, write_saves=True), prism_started=True)
            if 8 in stages:
                with self.times.stage('stage-8-queue-forward'):
                    self.forward_with_error(walk)
        if 8 in stages:
            with self.times.stage('stage-8-finish-error'):
                self.finish_error()


OWNER_IDLE = '''import json, pathlib, subprocess
owner=False
for file in pathlib.Path('/proc').glob('[0-9]*/cmdline'):
    try:
        argv=file.read_bytes().split(b'\\0')
    except (FileNotFoundError, ProcessLookupError, PermissionError):
        continue
    if any(arg.startswith(b'/var/lib/ares/tools-') and arg.endswith(b'/owner.py') for arg in argv):
        owner=True
labels=subprocess.check_output(['/usr/bin/lsblk', '-no', 'LABEL'],text=True,timeout=10).split()
print(json.dumps(dict(owner_command=owner,tools_stick='ARESTOOLS' in labels)))
'''

INHIBITOR = '''import json, pathlib, subprocess, time
ready=pathlib.Path('/run/aresos-stage-4-inhibitor-ready')
assert not ready.exists()
command=['/usr/bin/systemd-inhibit','--what=shutdown','--mode=block','--who=AresOS rehearsal',
         '--why=Stage 4 rehearsal inhibitor','/usr/bin/bash','-c',f'echo $$ > {ready}; exec sleep 120']
with open('/run/aresos-stage-4-inhibitor.log','wb') as log:
    child=subprocess.Popen(command,stdin=subprocess.DEVNULL,stdout=log,stderr=log,start_new_session=True)
deadline=time.monotonic()+15
while not ready.exists() and child.poll() is None and time.monotonic()<deadline:
    time.sleep(.2)
assert ready.is_file() and child.poll() is None, 'inhibitor did not acquire the block'
pid=int(ready.read_text())
assert pathlib.Path(f'/proc/{pid}/stat').read_text().rsplit(')',1)[1].split()[1]==str(child.pid)
print(json.dumps(dict(pid=pid)))
'''

INHIBITOR_GONE = '''import json, subprocess, time
deadline=time.monotonic()+10
while time.monotonic()<deadline:
    text=subprocess.check_output(['/usr/bin/systemd-inhibit','--list','--no-pager'],text=True,timeout=2)
    if 'Stage 4 rehearsal inhibitor' not in text: break
    time.sleep(.2)
else: raise SystemExit('the shutdown inhibitor did not go away')
print(json.dumps(dict(released=True)))
'''

FINALIZER = '''import json, subprocess
def prior(*args):
    return subprocess.check_output(['/usr/bin/journalctl','-b','-1','--no-pager','-o','cat',*args],text=True,timeout=25)
print(json.dumps(dict(finalizer=prior('-u','ostree-finalize-staged.service','-u','bootc-finalize-staged.service'),
    game=prior('-u','aresos-walk-game.service'),guard=prior('-u','aresos-guardian.service'))))
'''


def verify_inhibited(done):
    assert done['status'] != 0 and re.search(r'inhibit|blocked|interactive authentication required',
                                            done['stdout'] + done['stderr'], re.I), \
        'STOP: restart was not refused with the inhibitor in words'
    assert 'password' not in (done['stdout'] + done['stderr']).lower()


def verify_finalizer(facts, guardian):
    assert all(text in facts['finalizer'] for text in ('Finalized deployment', 'Cleanup complete')), \
        'STOP: shutdown finalizer has no clean end'
    if guardian:
        asked = re.findall(r'^GUARDIAN_GAME save_asked id=(\d+)$', facts['game'], re.M)
        answered = re.findall(r'^GUARDIAN_GAME save_answered id=(\d+)$', facts['game'], re.M)
        assert len(asked) == 1 and answered == asked and 'the home was saved first' in facts['guard'], \
            'STOP: the guardian did not save and close the fixture world'


def verify_outcome(public, word, status, digest):
    outcome = public.get('outcome.json', {})
    assert (outcome.get('uid'), outcome.get('mode')) == (0, 0o644), 'STOP: outcome metadata differs'
    record = outcome['record']
    assert (record['word'], record['status'], record['digest']) == (word, status, digest), \
        'STOP: unexpected public outcome: ' + json.dumps(record)
    return record


def arm_guardian(walk):
    """Use the guardian test's lifecycle peer and its disposable home on R29."""
    guest = walk.guest
    fixture = pathlib.Path('os/ci/overlay')
    seed = guest_program(guest, 'stage-4-guardian', (fixture / 'guardian.py').read_text())
    java = '/run/GuardianGame.java'
    encoded = base64.b64encode((fixture / 'GuardianGame.java').read_bytes()).decode()
    guest.command('stage-4-guardian-game', f'printf %s {encoded} | base64 -d > {java}; chmod 0644 {java}')
    source = r28.program('''import json, subprocess, pathlib, runpy
fixture=runpy.run_path(@SEED@)
run=fixture['run']
world=pathlib.Path(fixture['WORLDS'], 'AresHub')
assert not world.exists(), 'the synthetic VM already has a guardian home'
seeded=run(*fixture['AS_ARES'], '/usr/bin/python3', @SEED@, 'seed')
assert seeded['returncode']==0, seeded
java=json.loads(pathlib.Path('/usr/share/aresos/minecraft/desktop.lock.json').read_text())['java']['path']
fixture['detached']('aresos-walk-game','aresos-walk-game','/usr/libexec/aresos-desktop-java',java,@JAVA@,'save','5000',
    user='ares',properties=['--setenv=INST_ID=AresDesktop','--setenv=INST_DIR='+fixture['INSTANCE'],
                           '--working-directory='+fixture['INSTANCE']+'/minecraft'])
state=fixture['wait_status'](lambda s: s.get('jvm_pid') and s.get('lifecycle') is True,120,'fixture lifecycle hello')
assert fixture['show'](fixture['GUARD'],'ActiveState')['ActiveState']=='active'
print(json.dumps(dict(lifecycle=state['lifecycle'],state=state['state'])))
''', seed=seed, java=java)
    walk.capture('stage-4-guardian-armed', source)


def copy_disk(source, target):
    # Keep one powered-off checkpoint. Reflink when the hosted filesystem supports it.
    if target.exists():
        target.unlink()
    subprocess.run(['cp', '--reflink=auto', '--sparse=always', '--', str(source), str(target)], check=True, timeout=600)


def verify_stop(result, passes, reason):
    lines = result['stdout'].splitlines()
    assert result['status'] != 0 and [line for line in lines if line.startswith('PASS ')] == passes \
        and any(line.startswith('STOP') and reason in line for line in lines), \
        'STOP: unexpected stopped line: ' + json.dumps(result)


# Descendants of this caller only. The real sudo forwards SIGTERM to its root command.
UPDATE_WATCH = r'''import json, os, pathlib, signal, time
''' + tools_local.PROC + r'''
caller=pathlib.Path(@OUT@)
started=json.loads((caller/'started.json').read_text())['pid'] if (caller/'started.json').exists() else None
journal=pathlib.Path('/var/lib/ares/records/outcome-pending.json')
staged=pathlib.Path('/run/ostree/staged-deployment')
kind=@KIND@
digest=@DIGEST@

def descendants(pid, found):
    todo=[pid]
    for parent in todo:
        todo.extend(child for child,row in found.items() if row['parent']==parent)
    return [child for child in todo[1:] if found[child]['state']!='Z']

def intent():
    try:
        raw=json.loads(journal.read_text())
    except FileNotFoundError:
        return None
    if raw.get('word')=='update' and raw.get('digest')==digest and raw.get('closed') is None:
        return raw
    return None

deadline=time.monotonic()+@SECONDS@
while time.monotonic()<deadline:
    if (caller/'done.json').exists():
        raise SystemExit('update ended before the interruption')
    if started is None and (caller/'started.json').exists():
        started=json.loads((caller/'started.json').read_text())['pid']
    raw=intent()
    if started is not None and raw is not None:
        found=rows()
        sudo=sudo_of(started,found)
        if sudo:
            running=[]
            for pid in descendants(sudo,found):
                argv=found[pid]['argv']
                if any(arg.endswith(b'/owner.py') for arg in argv) and b'update' in argv:
                    running.append(pid)
            if len(running)==1:
                owner,=running
                for pid in descendants(owner,found):
                    argv=found[pid]['argv']
                    if argv and argv[0].rsplit(b'/',1)[-1]==b'bootc' and argv[1:3]==[b'switch',b'--retain']:
                        break
                else:
                    time.sleep(.05)
                    continue
                if kind in ('before-staging','after-staging'):
                    assert not staged.exists(), 'the update staged before the watcher reached it'
                    if kind=='after-staging':
                        os.kill(owner,signal.SIGSTOP)
                        while time.monotonic()<deadline:
                            found=rows()
                            if owner in found and found[owner]['state'] in 'Tt' and not descendants(owner,found): break
                            time.sleep(.2)
                        else: raise SystemExit('the real staging step did not finish')
                        assert staged.is_file(), 'the real staging step left no staged deployment'
                    else:
                        # Keep bootc from publishing a staged slot between this sample and the QMP reset.
                        os.kill(pid,signal.SIGSTOP)
                        while time.monotonic()<deadline:
                            found=rows()
                            if pid in found and found[pid]['state'] in 'Tt': break
                            time.sleep(.05)
                        else: raise SystemExit('bootc did not stop before staging')
                        assert not staged.exists(), 'bootc staged before the cut'
                    assert intent()['change']==raw['change'], 'the update journal closed before the cut'
                elif kind=='sudo-term':
                    os.kill(sudo,signal.SIGTERM)
                elif kind=='caller-kill':
                    pid=json.loads((caller/'caller.json').read_text())['pid']
                    assert found[started]['parent']==pid, 'not this caller’s process'
                    os.kill(pid,signal.SIGKILL)
                else:
                    raise SystemExit('unknown interruption')
                print(json.dumps(dict(kind=kind,change=raw['change'],owner=owner, sudo=sudo)))
                break
    time.sleep(.05)
else: raise SystemExit('the update never reached real staging')
'''


def watch_update(walk, stage, out, kind, digest):
    seconds = 2100 if kind == 'after-staging' else 660
    source = r28.program(UPDATE_WATCH, out=out, kind=kind, digest=digest, seconds=seconds)
    return walk.extended_capture(stage + '-interruption', source, seconds)


LOST_CALLER_LOG = r'''import json, pathlib, time
''' + tools_local.PROC + r'''
folder=pathlib.Path(@OUT@)
caller=json.loads((folder/'caller.json').read_text())['pid']
started=json.loads((folder/'started.json').read_text())['pid']
log=pathlib.Path(@LOG@)
deadline=time.monotonic()+@SECONDS@
while time.monotonic()<deadline:
    found=rows()
    if started not in found or found[started]['state']=='Z': break
    time.sleep(.5)
else: raise SystemExit('the orphaned update did not end')
assert caller not in found or found[caller]['state']=='Z', 'the caller was never killed'
assert not (folder/'done.json').exists(), 'the caller wrote a reply before it was killed'
assert log.stat().st_mode & 0o777==0o600 and log.stat().st_uid==1001
text=log.read_text()
passed='PASS update again' in text.splitlines() and text.rstrip().endswith('Full diagnostics: /var/lib/ares/records (private)')
print(json.dumps(dict(status=int(not passed),stdout=text,stderr='')))
'''


READER_SAMPLE = '/run/aresos-walk-reader.json'
READER_UNIT = '/etc/systemd/system/aresos-walk-observer.service'
READER_LINK = '/etc/systemd/system/graphical.target.wants/aresos-walk-observer.service'
READER_PROGRAM = '/var/lib/aresos-walk-observer.py'
READER_UNIT_FILES = ' '.join((READER_LINK, READER_UNIT, READER_PROGRAM))


READER_OBSERVER = '''import json, pathlib, subprocess, time
command=@COMMAND@
path=pathlib.Path(@SAMPLE@)
deadline=time.monotonic()+120
while (left:=deadline-time.monotonic())>0:
    unit=subprocess.run(['/usr/bin/systemctl','show','--value','-p','ActiveState',@UNIT@],
                        capture_output=True,text=True,timeout=min(5,left),check=True).stdout.strip()
    if unit=='activating' and (left:=deadline-time.monotonic())>0:
        read=subprocess.run(command,capture_output=True,text=True,timeout=min(10,left))
        value=dict(active=unit,reader=dict(status=read.returncode,stdout=read.stdout,stderr=read.stderr))
        fresh=path.with_suffix('.new')
        fresh.write_text(json.dumps(value)); fresh.replace(path)
        break
    time.sleep(.2)
'''


def arm_reader(walk, digest):
    # An observer starts before the shipped check and makes only read requests. This avoids a race with login.
    source = r28.program(READER_OBSERVER, sample=READER_SAMPLE, unit=UNIT, command=r28.AS_ARES +
                        ['/usr/bin/python3', walk.bootstrap.CHECKOUT + '/os/owner-tools/result.py', digest])
    service = '[Unit]\nDescription=AresOS rehearsal reader observation\nBefore=' + UNIT + '\n' \
        '[Service]\nType=exec\nExecStart=/usr/bin/python3 ' + READER_PROGRAM + '\n'
    walk.guest.command('stage-5-arm-reader', '\n'.join([
        'set -e', f'printf %s {shlex.quote(source)} > {READER_PROGRAM}',
        f'printf %s {shlex.quote(service)} > {READER_UNIT}',
        'install -d /etc/systemd/system/graphical.target.wants', f'ln -s {READER_UNIT} {READER_LINK}']))


AFTER_START = '''import json, pathlib, subprocess, time
unit=@UNIT@
def read(*args,timeout=15,allowed=(0,)):
    done=subprocess.run(args,capture_output=True,text=True,timeout=timeout)
    assert done.returncode in allowed, (args,done.returncode,done.stderr)
    return done.stdout.strip()
def show(name,*keys,timeout=15):
    data=read('/usr/bin/systemctl','show',name,'-p',','.join(keys),timeout=timeout)
    return dict(line.split('=',1) for line in data.splitlines())
def journal(*args,allowed=(0,)):
    return read('/usr/bin/journalctl','-b','--no-pager','-o','cat',*args,allowed=allowed)
deadline=time.monotonic()+860
while (left:=deadline-time.monotonic())>0:
    values=show(unit,'Result','ExecMainStatus','ExecMainStartTimestampMonotonic','ExecMainExitTimestampMonotonic',timeout=min(left,10))
    if int(values['ExecMainExitTimestampMonotonic'])>0: break
    time.sleep(.5)
else: raise SystemExit('the shipped one-shot did not finish in time')
print(json.dumps(dict(unit=values, journal=journal('-u',unit), sudo=journal('_SYSTEMD_UNIT='+unit,'_COMM=sudo'),
    selinux=read('/usr/sbin/getenforce'), avcs=journal('-g','avc:.*denied',allowed=(0,1)),
    boot=pathlib.Path('/proc/sys/kernel/random/boot_id').read_text().strip(),
    pending=pathlib.Path('/var/lib/ares/records/outcome-pending.json').exists(),
    boot_complete=show('ostree-boot-complete.service','ActiveState','Result'),
    boot_complete_log=journal('-u','ostree-boot-complete.service'))))
'''


def after_start(walk, stage):
    evidence = walk.capture(stage + '-one-shot', r28.program(AFTER_START, unit=UNIT))
    verify_service(evidence)
    return evidence


def verify_service(evidence):
    unit = evidence['unit']
    assert (unit['Result'], unit['ExecMainStatus']) == ('success', '0')
    assert 0 < int(unit['ExecMainStartTimestampMonotonic']) < int(unit['ExecMainExitTimestampMonotonic'])
    assert not evidence['sudo'] and evidence['selinux'] == 'Enforcing', 'STOP: one-shot used sudo or SELinux is permissive'
    assert not re.search(r'aresos|owner\.py|dumpkeys|efibootmgr|sfdisk|ostree|bootc|comm="python3"', evidence['avcs'], re.I), \
        'STOP: SELinux refused a check operation'


def verify_health(public, evidence, word, outcome_status, digest, verdict):
    outcome = verify_outcome(public, word, outcome_status, digest)
    health = public.get('health.json', {})
    assert (health.get('uid'), health.get('mode')) == (0, 0o644), 'STOP: health metadata differs'
    record = health['record']
    assert (record['change'], record['digest'], record['boot'], record['result'], record['check']) == (
        outcome['change'], digest, evidence['boot'], verdict, verdict), 'STOP: health and change do not agree'
    assert outcome['made_in'] != evidence['boot']
    closing_boot = outcome['finish']['boot'] if outcome_status == 'open' else outcome['boot']
    assert closing_boot == evidence['boot']
    assert evidence['pending'] == (outcome_status == 'open'), 'STOP: the private journal and public outcome disagree'
    if verdict == 'pass':
        assert 'PASS check after-start' in record['lines'] and record['guardian'] == 'active' and record['desktop'] == 'healthy'
    else:
        assert any(line.startswith('STOP') and 'finish' in line for line in record['lines'])
    return outcome


def verify_finish_error(evidence):
    assert evidence['boot_complete'] == dict(ActiveState='failed', Result='exit-code')
    assert 'B375 rehearsal finish marker' in evidence['boot_complete_log'], 'STOP: boot-complete did not consume the marker'


FINISH_MARKER = r'''import json,pathlib,re,os
unit=pathlib.Path('/usr/lib/systemd/system/ostree-boot-complete.service').read_text()
path,=re.findall(r'^ConditionPathExists=\|?(/boot/[a-zA-Z0-9_./-]+)$',unit,re.M)
marker=pathlib.Path(path)
assert marker.resolve().is_relative_to('/boot') and marker.parent.is_dir()
with marker.open('x') as stream:
    stream.write('B375 rehearsal finish marker\n'); stream.flush(); os.fsync(stream.fileno())
print(json.dumps(dict(marker=path, injected=True)))
'''

DAILY_DENIALS = '''import json,os,pathlib,subprocess
root=pathlib.Path('/var/lib/aresos-change')
fixture=root/'.walk-replacement'
try:
    with fixture.open('x') as stream: stream.write('disposable replacement\\n')
    probe=r"""import errno,json,os,pathlib,subprocess
root=pathlib.Path('/var/lib/aresos-change')
folder=root/'.walk-replacement'
assert os.geteuid()==1001
out={}
for name in ('outcome.json','health.json'):
    file=root/name
    def write(): os.close(os.open(file,os.O_WRONLY))
    calls={'write':write,'replace':lambda:os.replace(folder,file),'rename':lambda:file.rename(root/'.walk-renamed')}
    for key,call in calls.items():
        try: call()
        except OSError as e: out[name+' '+key]=e.errno in (errno.EACCES,errno.EPERM)
        else: raise SystemExit(name+' could '+key)
start=subprocess.run(['/usr/bin/systemctl','--no-ask-password','start','aresos-after-update.service'],
                     capture_output=True,text=True,timeout=15)
print(json.dumps(dict(files=out,start=start.returncode,message=start.stderr.strip())))
"""
    done=subprocess.run(['runuser','-u','ares','--','/usr/bin/python3','-c',probe],capture_output=True,text=True,timeout=25)
    assert done.returncode==0, done.stderr
    print(done.stdout)
finally:
    fixture.unlink(missing_ok=True)
'''


def verify_denials(result):
    assert result['files'] == {name + ' ' + operation: True for name in ('outcome.json', 'health.json')
                               for operation in ('write', 'replace', 'rename')}, 'STOP: daily user could change the public records'
    assert result['start'] != 0 and re.search(r'access denied|authentication|required|permission denied', result['message'], re.I), \
        'STOP: daily user could start the check unit'


HOLD_LOCK = '''import json, pathlib, subprocess, time
code="import fcntl,pathlib,time; lock=open('/run/ares-owner.lock','a'); fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB); " \\
     "pathlib.Path('/run/aresos-walk-lock-ready').touch(); time.sleep(120)"
with open('/run/aresos-walk-lock.log','wb') as log:
    hold=subprocess.Popen(['/usr/bin/python3','-c',code],stdin=subprocess.DEVNULL,stdout=log,stderr=log,start_new_session=True)
deadline=time.monotonic()+10
while time.monotonic()<deadline and hold.poll() is None:
    if pathlib.Path('/run/aresos-walk-lock-ready').exists():
        print(json.dumps(dict(pid=hold.pid))); break
    time.sleep(.2)
else: raise SystemExit('the busy-lock fixture never held the lock')
'''


def swap_entry(current, other, *, make_old=False):
    # Model an already-published replacement. The version 8 line must refuse before settling either toolset.
    older = other if make_old else current
    return '\n'.join([
        'set -e', 'cd /var/lib/ares', 'test "$(readlink at)" = ' + shlex.quote(current + '/at'),
        *(['ln -s retired-tools/' + older.removeprefix('tools-') + ' ' + older] if make_old else []),
        'test -x ' + other + '/at', 'ln -s ' + other + '/at .walk-at', 'mv -T .walk-at at',
        *([] if make_old else ['test -L ' + older, 'rm -- ' + older])])


def verify_no_private_record(before, after):
    assert before == after, 'STOP: a busy or superseded refusal changed the tools or wrote a private record'


def host_paths():
    old = r29.read_json(pathlib.Path(r29.HOST_WALK_RECEIPT))['sources']
    paths = {row['path'] for row in old if pathlib.Path(row['path']).is_file()}
    paths.update(baseline.input_paths())
    paths.update(path for path in r28.git('ls-files', '--', 'os/owner-tools').decode().splitlines())
    paths.update(('os/ci/release_walk.py', str(READ_PROBE), AFTER_UPDATE, r28.GUIDE, 'docs/INSTALL.md',
                  'os/manifest/release.json', 'os/ci/overlay/GuardianGame.java', 'os/ci/overlay/guardian.py',
                  'os/tests/test_release_walk.py', 'reviews/375-release-30/walk-host.py', r29.HOST_WALK_RECEIPT))
    # The prospective host receipt remains usable before the signed R30 record exists.
    return sorted(paths)


def check_host_receipt(receipt):
    assert receipt['status'] == 'passed' and receipt['inherited_from'] == r29.HOST_WALK_RECEIPT
    assert receipt['stick_across_reboot'] is False and receipt['tests'] > 0
    assert [row['path'] for row in receipt['sources']] == host_paths(), 'STOP: host receipt sources differ'
    for row in receipt['sources']:
        assert row['sha256'] == r29.sha256(pathlib.Path(row['path']).read_bytes()), 'STOP: stale host receipt: ' + row['path']


def rehearsal(vm, mode, audit, media, password, hashed, daily_password, version_2, prepared, route, candidate):
    stop_at = route.before.number if route else '29'
    state = baseline.reach(vm, audit, media, password, hashed, daily_password, version_2, prepared, stop_at=stop_at)
    if route is not None:
        UpdateWalk(vm, audit, password, hashed, daily_password, prepared, route, candidate, state).run()
    with prepared.times.stage('final-windows-audits'):
        vm.td.marker(audit, 'release-final-windows')
        vm.td.marker(audit, 'release-final-detached-windows', detached=True)
    if route is None:
        baseline.write_receipt(vm, prepared, state)
    else:
        vm.td.save(mode, dict(status='passed', mode=mode, **registry_auth.baseline_run(),
                              historical_registry=prepared.registry, registry=getattr(prepared, 'candidate_registry', None),
                              equality=candidate['equality'], tools=candidate['fingerprint'],
                              source=route.before.reference, target=route.after.reference, stages=list(route.stages),
                              after_start_check=route.checks_after_start, times=prepared.times.stages,
                              protected_disk_audits=True))
