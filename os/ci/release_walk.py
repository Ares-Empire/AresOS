"""The one-password trial and qualification on the disposable two-disk guest."""

import base64
import contextlib
from dataclasses import dataclass
import json
import os
import pathlib
import re
import shlex
import shutil
import subprocess
import tempfile

from disk_audit import gpt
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
ASKPASS_WINDOWS = {'org.kde.ksshaskpass', 'ksshaskpass'}
ROUTES = {
    'release-trial': ('28', '29', False, (1, 2, 3, 4, 7)),
    'release-qualify': ('29', '30', True, (1, 2, 3, 4, 5, 6, 7, 8)),
}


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
    source, target, automatic, stages = ROUTES[mode]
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


def verify_reader(answer, running, status, reason, stage='result'):
    assert answer['stderr'] == '' and answer['status'] == status, f'STOP: reader exit differs at {stage}: {answer}'
    lines = answer['stdout'].splitlines()
    assert len(lines) == 2 and lines[0] == {0: 'confirmed', 11: 'under way, or waiting for the restart',
        12: 'did not finish', 13: 'stopped before any change', 14: 'not confirmed yet'}[status], \
        f'STOP: reader answer differs at {stage}: {answer}'
    assert reason in lines[1] and lines[1].endswith(f'The running release digest is {running}.'), \
        f'STOP: reader reason or running digest differs at {stage}: {answer}'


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

    def windows(self, stage, probe):
        source = probes.DESKTOP_ENV + r28.program('''import json
command=daily(supervisor())+['/usr/bin/python3', @PATH@, @PROBE@]
print(subprocess.check_output(command, cwd='/', text=True, timeout=6))
''', path=self.probe_path, probe=probe)
        return probes.capture(self.guest, stage + '-' + probe, self.vm, source)

    def focused(self, stage):
        return self.windows(stage, 'focus')

    def launch(self, stage, out, shot):
        assert self.focused(shot) == ['aresos.terminal'], 'STOP: Terminal lacks focus at ' + stage
        super().launch(stage, out, shot)

    def focus_window(self, stage, seen):
        active = self.focused(stage)
        assert len(active) == 1 and active[0] in ASKPASS_WINDOWS, 'STOP: password window lacks focus at ' + stage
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

    def finished_caller(self, stage, out, lines, seconds):
        ready = tools_local.program(tools_local.LAUNCHED, path=out + '/done.json', seconds=seconds)
        done = self.extended_capture(stage + '-caller-ended', ready, seconds)
        assert done['found'], 'STOP: published caller exceeded its deadline at ' + stage
        done = self.result(stage, out, seconds=5)
        probes.caller_in_session(self.guest, stage, self.vm, done)
        self.lines_are(done, lines)
        if 'folder' in lines:
            assert done['folder']['status'] == 0 and 'SHA256SUMS: OK' in done['folder']['stdout']
        return done

    def checked_result(self, stage, out, lines, *, seconds=2100):
        done = self.finished_caller(stage, out, lines, seconds)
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
    # docs/INSTALL.md, "Read the password result", describes sudo's refusal.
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
        self.completed = []

    @contextlib.contextmanager
    def stage(self, number, name):
        with self.times.stage(f'stage-{number}-{name}'):
            yield
        self.completed.append(number)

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
        verify_reader(walk.read(stage, self.after.digest), running, status, reason, stage)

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
        assert initial['entry'] == 'tools-' + baseline.V7_FINGERPRINT + '/at', 'STOP: initial tools are not version 7'
        assert walk.public('stage-1-initial') == {}, 'STOP: the initial boot already has public update records'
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
                    assert result['signalled'] == [prompt['helper']] and result['helper_gone'], \
                        'STOP: unanswered window did not stop only its own password helper'
                else:
                    assert result['signalled'] == [], 'STOP: the caller signalled a helper during a password refusal'
                final = walk.state(stage)
                assert {k: v for k, v in final.items() if k != 'folder'} == {k: v for k, v in initial.items() if k != 'folder'}, \
                    'STOP: a password refusal changed installed tools or private records'
                assert walk.public(stage) == {}, 'STOP: a password refusal left public update records'
                self.shape(walk, stage)
                self.reader(walk, stage, self.before.digest, 14, 'outcome.json is missing')

    def verify_staged(self, walk, stage, result, *, repeat=False):
        # Tools.update() and Tools.standing() supply the details after main()'s PASS.
        expected = ['PASS check', 'PASS update again'] if repeat else ['PASS install', 'PASS check', 'PASS update']
        lines = verify_pass(result, expected)
        assert not any(line.startswith('STOP') for line in lines), 'STOP: the staged log contains a STOP'
        assert 'Signed exact release staged ' + self.after.reference in lines, 'STOP: update did not report the signed staging'
        assert 'Running release stays as rollback ' + self.before.reference in lines, 'STOP: update reported the wrong rollback'
        if not repeat:
            assert 'manifest SHA256 ' + self.candidate['fingerprint'] in lines, 'STOP: install reported the wrong tools fingerprint'
        retired = [line for line in lines if line.endswith(' is removed when the update finishes at shutdown')]
        assert len(retired) == 1 and self.order[1] in retired[0], 'STOP: update has the wrong retirement'
        orders = [line for line in lines if line.startswith('Boot menu after the update finishes at shutdown (expected):')]
        menu = orders[0].split('; ') if len(orders) == 1 else []
        assert len(menu) == len(self.new_order) and all(digest[7:19] in row for digest, row in zip(self.new_order, menu)), \
            'STOP: update reported the wrong boot menu'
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
        return console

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
        if not blocked:
            if self.route.checks_after_start:
                arm_guardian(walk)
                self.guard_home = r28.home(guest, 'stage-4-guardian-world', self.vm, write_saves=True)
            assert ASKPASS_WINDOWS.isdisjoint(walk.windows(stage, 'windows')), 'STOP: a password window is open at restart'
        guest.command(stage + '-approved', 'touch ' + ready)
        if blocked:
            done = walk.result(stage, out, seconds=30)['routine']
            verify_inhibited(done)
        else:
            guest.finish_shutdown(stage, 'guest-reset', timeout=300)

    def restart(self, walk):
        guest = walk.guest
        if self.route.checks_after_start:
            arm_home_parking(walk)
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
        assert self.audit.windows_default is True, 'STOP: Windows did not remain first'

    def finish_evidence(self, walk):
        facts = walk.capture('stage-4-prior-boot', FINALIZER)
        verify_finalizer(facts, self.route.checks_after_start)

    def first_start(self, walk):
        pending = walk.extended_capture('stage-5-pending', tools_local.program(tools_local.WAIT, path=READER_SAMPLE, seconds=120), 120)
        assert pending['active'] == 'activating', 'STOP: no reader sample while the one-shot was running'
        self.vm.td.save('stage-5-reader-while-running', pending)
        reason = pending['reader']['stdout']
        waiting = 'health.json is missing' if 'health.json is missing' in reason else "check after the start hasn't finished yet"
        verify_reader(pending['reader'], self.after.digest, 14, waiting, 'stage-5-pending')
        evidence = after_start(walk, 'stage-5')
        self.confirmed_public = walk.public('stage-5')
        confirmed = verify_health(self.confirmed_public, evidence, 'update', 'confirmed', self.after.digest, 'pass')
        assert all(confirmed[key] == self.staged_change[key] for key in ('change', 'made_in')), \
            'STOP: the check after the start confirmed a different change'
        self.reader(walk, 'stage-5', self.after.digest, 0, 'update outcome and health pass agree')
        refused = walk.capture('stage-5-daily-denials', DAILY_DENIALS)
        start = daily_read(walk.guest, 'stage-5-check-unit-start', self.vm,
                           [*SESSION_RUN, r28.program(SESSION_START, unit=UNIT)])
        verify_denials(refused, start)
        assert walk.public('stage-5-after-denials') == self.confirmed_public, 'STOP: the denials changed a public file'
        walk.guest.command('stage-5-reader-observer-cleanup', 'rm -- ' + READER_UNIT_FILES + ' ' + READER_PROGRAM)

    def second_start(self, walk):
        evidence = after_start(walk, 'stage-6')
        assert 'nothing due:' in evidence['journal'] and 'check due:' not in evidence['journal'], \
            'STOP: the second start tried another check or gave no reason'
        assert not evidence['pending'], 'STOP: the second start has an open journal'
        assert walk.public('stage-6') == self.confirmed_public, 'STOP: the second start rewrote a public file'
        self.shape(walk, 'stage-6', self.new_order, self.after.digest, self.retained)
        self.reader(walk, 'stage-6', self.after.digest, 0, 'update outcome and health pass agree')

    def forward_with_error(self, walk):
        stage = 'stage-8-forward'
        console = baseline.console_login(self.vm, walk.guest, self.password, stage, self.candidate['commands'])
        lines = self.vm.result_lines(console.run('forward', stage))
        assert 'Newest installed AresOS starts next ' + self.after.reference in lines, 'STOP: forward reported the wrong release'
        self.shape(walk, stage, self.new_order, self.before.digest, self.retained, queued=True)
        self.reader(walk, stage, self.before.digest, 14, 'the latest change is forward, with no current update outcome')
        injected = walk.capture(stage + '-inject', r28.program(FINISH_MARKER, content=FINISH_STAMP))
        assert injected['before'] == injected['after'], 'STOP: the guest /boot mount options changed'
        assert injected['content'] == FINISH_STAMP, 'STOP: the finish marker is missing or has the wrong content'
        self.finish_marker = injected['marker']
        r29.save_gate(self.vm, walk.guest, stage)
        console.run('reboot', stage + '-reboot')

    def finish_error(self):
        with self.times.stage('stage-8-first-start'), self.boot('stage-8-first-start', terminal=False) as walk:
            evidence = after_start(walk, 'stage-8-failed')
            verify_finish_error(evidence)
            self.shape(walk, 'stage-8-failed', self.new_order, self.after.digest, self.retained)
            outcome = verify_health(walk.public('stage-8-failed'), evidence, 'forward', 'open', self.after.digest, 'stop')
            assert outcome['finish']['boot_complete'] == 'failed' and outcome['finish']['text'], \
                'STOP: the change did not record the shutdown finish error'
            self.reader(walk, 'stage-8-failed', self.after.digest, 14, FORWARD_FINISH_ERROR)
        with self.times.stage('stage-8-second-start'), self.boot('stage-8-second-start', terminal=False) as walk:
            evidence = after_start(walk, 'stage-8-closed', marker=self.finish_marker)
            # With neither triggering path present, systemd skips the installed oneshot (systemd.unit(5)).
            # RemainAfterExit=yes would leave a successfully executed unit active.
            skipped = dict(LoadState='loaded', ActiveState='inactive', SubState='dead', Result='success')
            assert evidence['boot_complete'] == skipped, 'STOP: boot-complete was not skipped on the second start'
            assert evidence['marker_present'] is False, 'STOP: the finish marker remains on the second start'
            self.shape(walk, 'stage-8-closed', self.new_order, self.after.digest, self.retained)
            closed = verify_health(walk.public('stage-8-closed'), evidence, 'forward', 'confirmed-with-finish-error',
                                   self.after.digest, 'pass')
            assert closed['change'] == outcome['change'] and closed['finish'] == outcome['finish'], \
                'STOP: the second start lost the original finish error'
            self.reader(walk, 'stage-8-closed', self.after.digest, 14, FORWARD_FINISH_ERROR)

    def return_to_old(self, walk, console=None):
        stage = 'stage-7-previous'
        # The trial's manual confirmation is still signed in on tty3, which shows no second login prompt.
        if console is None:
            console = baseline.console_login(self.vm, walk.guest, self.password, stage, self.candidate['commands'])
        lines = self.vm.result_lines(console.run('previous', stage))
        assert 'Previous AresOS queued for the next start ' + self.before.reference in lines, \
            'STOP: previous reported the wrong release'
        self.shape(walk, stage, self.back_order, self.after.digest, self.retained, queued=True)
        r29.save_gate(self.vm, walk.guest, stage)
        console.run('reboot', stage + '-reboot')

    def confirm_return(self, walk):
        stage = 'stage-7-returned'
        self.shape(walk, stage, self.back_order, self.before.digest, self.retained)
        result = self.line(walk, stage, 'check-routine')
        lines = verify_pass(result, ['PASS check'])
        assert 'Return to ' + self.before.reference + ' confirmed after the restart' in lines, \
            'STOP: check did not confirm the return'
        verify_outcome(walk.public(stage), 'previous', 'confirmed', self.before.digest)
        self.reader(walk, stage, self.before.digest, 14, 'the latest change is previous, with no current update outcome')

    @contextlib.contextmanager
    def interruptions(self):
        td = self.vm.td
        names = ('protected.raw', 'vars.fd')
        audit_fields = {key: getattr(self.audit, key) for key in ('nvram', 'all_nvram', 'devices', 'stage')}

        def restore(checkpoint, stage):
            for name in names:
                copy_disk(td, stage, checkpoint / name, td.WORK / name)
            for key, value in audit_fields.items():
                setattr(self.audit, key, value)

        assert td.Guest.target_override is None
        with tempfile.TemporaryDirectory(dir=td.WORK, prefix='one-password-checkpoint-') as tmp:
            checkpoint = pathlib.Path(tmp)
            auxiliary = checkpoint / 'case.qcow2'
            continuing = checkpoint / 'continuing.qcow2'
            target = td.WORK / 'target.raw'
            try:
                with self.stage(2, 'cuts'):
                    for name in names:
                        copy_disk(td, 'stage-2-checkpoint', td.WORK / name, checkpoint / name)
                    for cut, overlay in (('before-staging', auxiliary), ('after-staging', continuing)):
                        stage = 'stage-2-' + cut
                        with self.times.stage(stage):
                            if cut == 'after-staging':
                                restore(checkpoint, stage)
                            target_branch(td, stage, target, overlay)
                            self.cut(cut)
                            if overlay == auxiliary:
                                auxiliary.unlink()
                    # Preserve the second cut's recovered state while sudo's orphan stages on a clean branch.
                    stage = 'stage-2-sudo-term'
                    retained_audit = {key: getattr(self.audit, key) for key in audit_fields}
                    try:
                        for name in names:
                            (td.WORK / name).rename(checkpoint / ('continuing-' + name))
                        with self.times.stage(stage):
                            restore(checkpoint, stage)
                            target_branch(td, stage, target, auxiliary)
                            self.sudo_term(stage)
                    finally:
                        for name in names:
                            saved = checkpoint / ('continuing-' + name)
                            if saved.exists():
                                saved.replace(td.WORK / name)
                        for key, value in retained_audit.items():
                            setattr(self.audit, key, value)
                    auxiliary.unlink()
                    td.Guest.target_override = TargetOverlay(continuing, target)
                yield
            finally:
                td.Guest.target_override = None

    def sudo_term(self, stage):
        with self.boot(stage) as walk:
            self.shape(walk, stage + '-clean')
            out, lines, _ = self.open(walk, stage, 'update-routine')
            seen = watch_update(walk, stage, out, 'sudo-term', self.after.digest)
            done = walk.finished_caller(stage, out, lines, 60)
            proof = walk.extended_capture(stage + '-owner-ended',
                r28.program(ORPHAN_LOG, log=walk.log(stage), seconds=2100), 2100)
            self.verify_staged(walk, stage, verify_sudo_term(done, proof))
            opened = verify_outcome(walk.public(stage), 'update', 'open', self.after.digest)
            assert opened['change'] == seen['change'], 'STOP: a different update was staged after sudo ended'
            # Discard this branch while it is staged. Guest shutdown would run the finalizer.
            walk.guest.hard_reset(stage)

    def cut(self, cut):
        stage = 'stage-2-' + cut
        with self.boot(stage) as walk:
            self.shape(walk, stage + '-clean')
            self.reader(walk, stage + '-before', self.before.digest, 14, 'outcome.json is missing')
            out, _, _ = self.open(walk, stage, 'update-routine')
            seen = watch_update(walk, stage, out, cut, self.after.digest)
            if cut == 'after-staging':
                self.shape(walk, stage + '-frozen', [self.after.digest, *self.order], staged=True)
            opened = verify_outcome(walk.public(stage + '-frozen'), 'update', 'open', self.after.digest)
            self.reader(walk, stage + '-frozen', self.before.digest, 11, 'the update is still open in this boot')
            assert seen['change'] == opened['change'], 'STOP: the cut interrupted a different change'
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
            assert closed['change'] == opened['change'], 'STOP: the retry closed a different change'
            self.reader(walk, stage + '-retry', self.before.digest, 12, 'update was not applied')

    def early_refusals(self, walk):
        stage = 'stage-3-busy'
        holder = walk.capture(stage + '-lock', HOLD_LOCK)
        state = walk.state(stage + '-before')
        try:
            reply = self.line(walk, stage, 'check-routine')
            verify_stop(reply, [], 'Another owner command is running')
            assert reply['status'] == 75, 'STOP: the busy lock did not return status 75'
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
        stage = 'stage-3-owner-term'
        out, lines, _ = self.open(walk, stage, 'update-again-routine')
        seen = watch_update(walk, stage, out, 'owner-term', self.after.digest)
        result = walk.checked_result(stage, out, lines)
        verify_stop(result, ['PASS check'], 'was stopped safely')
        self.shape(walk, stage)
        stopped = verify_outcome(walk.public(stage), 'update', 'stopped-not-applied', self.after.digest)
        assert stopped['change'] == seen['change'], 'STOP: the signal stopped a different change'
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
        assert walk.public(stage) == before, 'STOP: the staged rerun changed the public outcome'
        self.staged_change = verify_outcome(before, 'update', 'open', self.after.digest)
        self.reader(walk, stage, self.before.digest, 11, 'the update is still open in this boot')

    def run(self):
        stages = self.route.stages
        with self.stage(1, 'refusals'), self.boot('one-password-start') as walk:
            walk.setup('one-password-origin')
            self.home = r28.home(walk.guest, 'one-password-start', self.vm, plant=True, write_saves=True)
            self.refused(walk)
        with self.interruptions():
            self.run_after_cuts(stages)
            baseline.final_windows_audits(self.vm, self.audit, self.times)
        return self.completed

    def run_after_cuts(self, stages):
        with self.boot('stage-3-start') as walk:
            with self.stage(3, 'stage-update'):
                self.repeat(walk)
            with self.times.stage('stage-4-session-restart'):
                self.restart(walk)
        with self.boot('candidate-first-start', terminal=False) as walk:
            with self.stage(4, 'finalizer-evidence'):
                self.finish_evidence(walk)
            if 5 in stages:
                with self.stage(5, 'after-start'):
                    # The check after the start stops when it meets another rpm-ostree or bootc client, and
                    # shape() is one. Nothing asks for the deployments before that check has ended.
                    self.first_start(walk)
                    console = self.start_candidate(walk)
                    current = r28.home(walk.guest, 'one-password-booted', self.vm, write_saves=True)
                    walk.guest.command('stage-5-parked-home-unit', f'systemctl --quiet is-active {PARK_UNIT} && test ! -e {LIVE_HOME}'
                                       " || { echo 'STOP: the guardian home was not parked before login'; exit 1; }")
                    current['worlds'].update(parked_home(walk, 'stage-5-parked-home'))
                    walk.guest.command('stage-5-parked-home-cleanup', f'rm -- {PARK_LINK} {PARK_FILE}')
                    r28.home_unchanged(self.guard_home, current, prism_started=True)
            else:
                with self.times.stage('trial-manual-confirmation'):
                    console = self.start_candidate(walk)
                    r28.home_unchanged(self.home, r28.home(walk.guest, 'one-password-booted', self.vm, write_saves=True),
                                       prism_started=True)
            if 6 not in stages:
                with self.times.stage('stage-7-queue-previous'):
                    self.return_to_old(walk, console)
        if 6 in stages:
            with self.boot('stage-6', terminal=False) as walk:
                with self.stage(6, 'next-start'):
                    self.second_start(walk)
                with self.times.stage('stage-7-queue-previous'):
                    self.return_to_old(walk)
        with self.boot('stage-7', terminal=True) as walk:
            with self.stage(7, 'return'):
                self.confirm_return(walk)
                expected, current = self.home, r28.home(walk.guest, 'stage-7-home', self.vm, write_saves=True)
                if self.route.checks_after_start:
                    expected = self.guard_home
                    current['worlds'].update(parked_home(walk, 'stage-7-parked-home'))
                r28.home_unchanged(expected, current, prism_started=True)
                if self.route.checks_after_start:
                    walk.guest.command('stage-7-clean-test-units',
                                       'rm -- ' + ' '.join((READER_UNIT_FILES, PARK_LINK, PARK_FILE)))
            if 8 in stages:
                with self.times.stage('stage-8-queue-forward'):
                    self.forward_with_error(walk)
        if 8 in stages:
            with self.stage(8, 'finish-error'):
                self.finish_error()


OWNER_RUNNING = tools_local.PROC + '''
def owner_running():
    return any(any(arg.startswith(b'/var/lib/ares/tools-') and arg.endswith(b'/owner.py') for arg in row['argv'])
               for row in rows().values())
'''

OWNER_IDLE = '''import json, pathlib, subprocess
''' + OWNER_RUNNING + '''
labels=subprocess.check_output(['/usr/bin/lsblk', '-no', 'LABEL'],text=True,timeout=10).split()
print(json.dumps(dict(owner_command=owner_running(),tools_stick='ARESTOOLS' in labels)))
'''

INHIBITOR = '''import json, pathlib, subprocess, time
ready=pathlib.Path('/run/aresos-stage-4-inhibitor-ready')
assert not ready.exists()
command=['/usr/bin/systemd-inhibit','--what=shutdown','--mode=block','--who=AresOS rehearsal',
         '--why=Stage 4 rehearsal inhibitor','/usr/bin/bash','-c',f'echo $$ > {ready}; exec sleep 600']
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

# The game writes from its scope under the user manager, so its lines carry the fixture's identifier and not its unit.
FINALIZER = '''import json, subprocess
def prior(*args):
    return subprocess.check_output(['/usr/bin/journalctl','-b','-1','--no-pager','-o','cat',*args],text=True,timeout=25)
print(json.dumps(dict(finalizer=prior('-u','ostree-finalize-staged.service','-u','bootc-finalize-staged.service'),
    game=prior('-t','aresos-walk-game'),guard=prior('-u','aresos-guardian.service'))))
'''


def verify_inhibited(done):
    assert done['status'] != 0 and re.search(r'inhibit|blocked|interactive authentication required',
                                            done['stdout'] + done['stderr'], re.I), \
        'STOP: restart was not refused with the inhibitor in words'
    assert 'password' not in (done['stdout'] + done['stderr']).lower()


def verify_finalizer(facts, guardian):
    # owner.py's observe_finish() reads these same finalizer messages. The save reply
    # comes from GuardianGame.java and the stop acknowledgement from aresos-desktop.
    assert all(text in facts['finalizer'] for text in ('Finalized deployment', 'Cleanup complete')), \
        'STOP: shutdown finalizer has no clean end'
    if guardian:
        asked = re.findall(r'^GUARDIAN_GAME save_asked id=(\d+)$', facts['game'], re.M)
        answered = re.findall(r'^GUARDIAN_GAME save_answered id=(\d+)$', facts['game'], re.M)
        assert len(asked) == 1 and answered == asked and \
            'Stopped: the home was saved first; Minecraft closed.' in facts['guard'].splitlines(), \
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
# The working directory makes systemd require the home's own mount, so the shutdown stops this unit too. The real game
# lives under the user manager, which stops only after the guardian's save. Before= gives the fixture the same order.
fixture['detached']('aresos-walk-game','aresos-walk-game','/usr/libexec/aresos-desktop-java',java,@JAVA@,'save','5000',
    user='ares',properties=['--setenv=INST_ID=AresDesktop','--setenv=INST_DIR='+fixture['INSTANCE'],
                           '--working-directory='+fixture['INSTANCE']+'/minecraft','--property=Before='+fixture['GUARD']])
state=fixture['wait_status'](lambda s: s.get('jvm_pid') and s.get('lifecycle') is True,120,'fixture lifecycle hello')
assert fixture['show'](fixture['GUARD'],'ActiveState')['ActiveState']=='active'
print(json.dumps(dict(lifecycle=state['lifecycle'],state=state['state'])))
''', seed=seed, java=java)
    walk.capture('stage-4-guardian-armed', source)


def copy_disk(td, stage, source, target):
    allocated = source.stat().st_blocks * 512
    free = shutil.disk_usage(target.parent).free
    td.save(stage + '-' + source.name + '-space', dict(allocated_bytes=allocated, free_bytes=free))
    assert allocated <= free, f'STOP: copying {source.name} needs {allocated} allocated bytes but only {free} are free'
    with tempfile.TemporaryDirectory(dir=target.parent, prefix='disk-copy-') as tmp:
        copy = pathlib.Path(tmp) / target.name
        subprocess.run(['cp', '--reflink=auto', '--sparse=always', '--', str(source), str(copy)],
                       check=True, timeout=1800)
        copy.replace(target)


@dataclass(frozen=True)
class TargetOverlay:
    path: pathlib.Path
    backing: pathlib.Path
    format = 'qcow2'

    @contextlib.contextmanager
    def view(self, *, include_esp=False):
        """Read the overlay's GPT and EFI files through the same audit as the raw target."""
        size = self.backing.stat().st_size
        # The GPT audit accepts tables up to 16 MiB. Keep room for their headers too.
        edge = 17 * 1024 ** 2
        with tempfile.TemporaryDirectory(dir=self.path.parent, prefix='target-audit-') as tmp:
            view = pathlib.Path(tmp) / 'view.raw'
            segment = pathlib.Path(tmp) / 'segment.raw'
            with view.open('x+b') as out:
                out.truncate(size)

                def read_range(offset, length):
                    options = (f'driver=raw,offset={offset},size={length},file.driver=qcow2,file.file.driver=file,'
                               'file.file.filename=' + str(self.path).replace(',', ',,'))
                    subprocess.run(['qemu-img', 'convert', '-q', '--image-opts', '-O', 'raw', options, str(segment)],
                                   check=True, timeout=1800)
                    assert segment.stat().st_size == length, 'STOP: incomplete target audit range'
                    out.seek(offset)
                    with segment.open('rb') as source:
                        while chunk := source.read(1024 ** 2):
                            if chunk.count(0) == len(chunk):
                                out.seek(len(chunk), os.SEEK_CUR)
                            else:
                                out.write(chunk)
                    out.flush()
                    segment.unlink()

                read_range(0, edge)
                read_range(size - edge, edge)
                if include_esp:
                    esp, = [p for p in gpt(view)['partitions'] if p['type_guid'] ==
                            'c12a7328-f81f-11d2-ba4b-00a0c93ec93b']
                    assert esp['bytes'] <= 1024 ** 3, 'STOP: unexpected size of the rehearsal target ESP'
                    read_range(esp['start_lba'] * 512, esp['bytes'])
            yield view


def target_branch(td, stage, source, overlay):
    # A new overlay starts with every sector of the powered-off checkpoint, and stores only writes.
    # Keeping its backing raw file read-only in QEMU avoids a second full target beside the ISO.
    td.save(stage + '-target-space', dict(allocated_bytes=source.stat().st_blocks * 512,
            free_bytes=shutil.disk_usage(overlay.parent).free, method='qcow2 overlay'))
    subprocess.run(['qemu-img', 'create', '-q', '-f', 'qcow2', '-F', 'raw', '-b', str(source), str(overlay)],
                   check=True, timeout=1800)
    td.Guest.target_override = TargetOverlay(overlay, source)


def verify_stop(result, passes, reason):
    # owner.py's cli() prints the reason; bootstrap.py's ERR traps add a separate STOP.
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
                elif kind=='owner-term':
                    os.kill(owner,signal.SIGTERM)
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


ORPHAN_LOG = '''import json, pathlib, stat, time
''' + OWNER_RUNNING + '''
deadline=time.monotonic()+@SECONDS@
while owner_running():
    if time.monotonic()>=deadline:
        raise SystemExit('the owner command did not finish after sudo ended')
    time.sleep(.5)
log=pathlib.Path(@LOG@)
info=log.lstat()
assert stat.S_ISREG(info.st_mode)
print(json.dumps(dict(uid=info.st_uid,mode=stat.S_IMODE(info.st_mode),text=log.read_bytes().decode(errors='replace'))))
'''


def verify_sudo_term(done, proof):
    routine = done['routine']
    assert routine['status'] != 0, 'STOP: the caller did not end after sudo got SIGTERM'
    lines = routine['stdout'].splitlines()
    assert [line for line in lines if line.startswith('PASS ')] == ['PASS install', 'PASS check'] \
        and not any(line.startswith('STOP') for line in lines), 'STOP: unexpected output when the sudo caller ended'
    assert (proof['uid'], proof['mode']) == (1001, 0o600), 'STOP: the interrupted log is not private'
    assert proof['text'].startswith(done['folder']['stdout'] + routine['stdout']), \
        'STOP: the interrupted log lost the caller output'
    # The surviving owner.py writes the final PASS through its inherited log
    # descriptor. The caller's exit status describes the cut, so judge the log on its own.
    return dict(status=0, stdout=proof['text'], stderr='')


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
READER_UNIT_FILES = ' '.join((READER_LINK, READER_UNIT))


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
        'ConditionPathExists=/usr/lib/systemd/system/' + UNIT + '\n' \
        '[Service]\nType=exec\nExecStart=/usr/bin/python3 ' + READER_PROGRAM + '\n'
    walk.guest.command('stage-5-arm-reader', '\n'.join([
        'set -e', f'printf %s {shlex.quote(source)} > {READER_PROGRAM}',
        f'printf %s {shlex.quote(service)} > {READER_UNIT}',
        'install -d /etc/systemd/system/graphical.target.wants', f'ln -s {READER_UNIT} {READER_LINK}']))


HOME_ROOT = '/var/home/ares'
LIVE_HOME = HOME_ROOT + '/.local/share/aresos/worlds/AresHub'
PARKED_HOME = HOME_ROOT + '/aresos-walk-saved-home'
PARK_UNIT = 'aresos-walk-park-home.service'
PARK_FILE = '/etc/systemd/system/' + PARK_UNIT
PARK_LINK = '/etc/systemd/system/greetd.service.requires/' + PARK_UNIT


def arm_home_parking(walk):
    # The fixture must stay live for the guardian's save, then move before the supervisor sees it.
    service = f'''[Unit]
Description=Park the saved rehearsal home before login
Before=greetd.service
RequiresMountsFor={HOME_ROOT}
ConditionPathExists=!{PARKED_HOME}
[Service]
User=ares
Type=oneshot
RemainAfterExit=yes
ExecStart=/usr/bin/mv -T -- {LIVE_HOME} {PARKED_HOME}
'''
    walk.guest.command('stage-4-arm-home-parking', '\n'.join([
        'set -e', f'printf %s {shlex.quote(service)} > {PARK_FILE}',
        'install -d /etc/systemd/system/greetd.service.requires', f'ln -s {PARK_FILE} {PARK_LINK}']))


def parked_home(walk, stage):
    source = r28.program('''import hashlib, json, os, pathlib, stat
''' + r28.HOME_SNAPSHOT + '''
home=pathlib.Path(@HOME@)
assert home.is_dir() and not home.is_symlink() and os.access(home,os.R_OK|os.W_OK|os.X_OK)
print(json.dumps(snapshot(home,check_access=True)))
''', home=PARKED_HOME)
    result = daily_read(walk.guest, stage, walk.vm, ['/usr/bin/python3', '-c', source])
    assert result['status'] == 0 and not result['stderr'], 'STOP: the parked home is inaccessible to the daily user'
    rows = json.loads(result['stdout'])
    assert '.' in rows, 'STOP: the parked home is missing'
    return {str(pathlib.PurePosixPath('AresHub', name)): row for name, row in rows.items()}


AFTER_START = '''import json, os, pathlib, subprocess, time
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
    boot_complete=show('ostree-boot-complete.service','LoadState','ActiveState','SubState','Result'),
    marker_present=os.path.lexists(@MARKER@) if @MARKER@ else None,
    boot_complete_log=journal('-u','ostree-boot-complete.service'))))
'''


def after_start(walk, stage, *, marker=None):
    evidence = walk.capture(stage + '-one-shot', r28.program(AFTER_START, unit=UNIT, marker=marker))
    verify_service(evidence)
    return evidence


def verify_service(evidence):
    unit = evidence['unit']
    assert (unit['Result'], unit['ExecMainStatus']) == ('success', '0'), 'STOP: the after-start unit failed'
    assert 0 < int(unit['ExecMainStartTimestampMonotonic']) < int(unit['ExecMainExitTimestampMonotonic']), \
        'STOP: the after-start unit did not run'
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
    assert outcome['made_in'] != evidence['boot'], 'STOP: the check ran in the boot that made the change'
    closing_boot = outcome['finish']['boot'] if outcome_status == 'open' else outcome['boot']
    assert closing_boot == evidence['boot'], 'STOP: the outcome does not name this check boot'
    assert evidence['pending'] == (outcome_status == 'open'), 'STOP: the private journal and public outcome disagree'
    if verdict == 'pass':
        assert 'PASS check after-start' in record['lines'] and record['guardian'] == 'active' and record['desktop'] == 'healthy', \
            'STOP: health pass lacks the check, desktop or guardian evidence'
    else:
        # Tools.title() reports "finishing it at the last shutdown reported an error".
        assert any(line.startswith('STOP: ') and 'finishing it at the last shutdown reported an error:' in line
                   for line in record['lines']), 'STOP: health lacks the shutdown finish STOP'
    return outcome


def verify_finish_error(evidence):
    assert evidence['boot_complete'] == dict(LoadState='loaded', ActiveState='failed', SubState='failed',
                                            Result='exit-code'), 'STOP: boot-complete did not fail'
    assert FINISH_STAMP.strip() in evidence['boot_complete_log'], 'STOP: boot-complete did not consume the marker'


FINISH_STAMP = 'B375 rehearsal finish marker\n'
# result.py says both on each start while the forward's outcome keeps the finish error.
FORWARD_FINISH_ERROR = 'the latest change is forward, with no current update outcome. outcome.json records a shutdown finish error'
FINISH_MARKER = r'''import json,pathlib,re,subprocess,sys
def read(*argv):
    return subprocess.check_output(argv,text=True,timeout=10).strip()
def mount_row():
    row,=json.loads(read('/usr/bin/findmnt','--json','--mountpoint','/boot',
                         '--output','SOURCE,FSTYPE,VFS-OPTIONS,FS-OPTIONS'))['filesystems']
    return row

before=mount_row()
parent=read('/usr/bin/lsblk','-dnro','PKNAME',before['source'])
assert before['fstype']=='ext4' and parent and read('/usr/bin/lsblk','-dnro','SERIAL','/dev/'+parent)=='CRUCIAL-TARGET', \
    'STOP: /boot is not the disposable guest boot partition'
unit=pathlib.Path('/usr/lib/systemd/system/ostree-boot-complete.service').read_text()
path,=re.findall(r'^ConditionPathExists=\|?(/boot/[a-zA-Z0-9_./-]+)$',unit,re.M)
marker=pathlib.Path(path)
boot=pathlib.Path('/boot')
assert marker.resolve().is_relative_to(boot) and marker.parent.stat().st_dev==boot.stat().st_dev
mount_ro='ro' in before['vfs-options'].split(',')
fs_ro='ro' in before['fs-options'].split(',')
assert mount_ro or not fs_ro, 'STOP: remounting would make /boot writable outside the private namespace'
writer=r"""import os,pathlib,subprocess,sys
marker=pathlib.Path(sys.argv[1])
def remount(options):
    subprocess.run(['/usr/bin/mount','--internal-only','-o',options,'/boot'],check=True,timeout=10)
# A read-only superblock needs the same remount as OSTree. The outer mount stays read-only
# through its VFS flag, and the original superblock mode is restored before leaving.
if sys.argv[3]=='True': remount('remount,rw')
elif sys.argv[4]=='True': remount('remount,bind,rw')
try:
    with marker.open('x') as stream:
        stream.write(sys.argv[2]); stream.flush(); os.fsync(stream.fileno())
finally:
    if sys.argv[3]=='True': remount('remount,ro')
"""
subprocess.run(['/usr/bin/unshare','--mount','--propagation','private',sys.executable,'-c',
                writer,path,@CONTENT@,str(fs_ro),str(mount_ro)],check=True,timeout=35)
after=mount_row()
assert not marker.is_symlink() and marker.is_file(), 'STOP: the finish marker is missing'
print(json.dumps(dict(marker=path,content=marker.read_bytes().decode(),before=before,after=after)))
'''

DAILY_DENIALS = '''import json,os,pathlib,subprocess
root=pathlib.Path('/var/lib/aresos-change')
fixture=root/'.walk-replacement'
try:
    with fixture.open('x') as stream: stream.write('disposable replacement\\n')
    probe=r"""import errno,json,os,pathlib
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
print(json.dumps(out))
"""
    done=subprocess.run(['runuser','-u','ares','--','/usr/bin/python3','-c',probe],capture_output=True,text=True,timeout=25)
    assert done.returncode==0, done.stderr
    print(done.stdout)
finally:
    fixture.unlink(missing_ok=True)
'''


# His user manager runs the Terminal's processes too, so polkit answers for his desktop session, as it would there.
SESSION_RUN = ('/usr/bin/systemd-run', '--user', '--wait', '--pipe', '--collect', '--quiet', '--expand-environment=no',
               '--setenv=LC_ALL=C', '/usr/bin/python3', '-c')
# The first question has the answer yes only for an active local session: a refusal of the start means nothing without it.
SESSION_START = '''import json, os, subprocess
def ask(*argv):
    done = subprocess.run(argv, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=10)
    return dict(status=done.returncode, stderr=done.stderr.strip())
session = ask('/usr/bin/pkcheck', '--action-id', 'org.freedesktop.NetworkManager.enable-disable-network',
              '--process', str(os.getpid()))
start = ask('/usr/bin/systemctl', '--no-ask-password', '--no-block', 'start', @UNIT@)
print(json.dumps(dict(session=session, start=start)))
'''


def verify_denials(files, answer):
    assert files == {name + ' ' + operation: True for name in ('outcome.json', 'health.json')
                               for operation in ('write', 'replace', 'rename')}, 'STOP: daily user could change the public records'
    assert answer['status'] == 0, 'STOP: the start attempt did not run: ' + json.dumps(answer)
    asked = json.loads(answer['stdout'])
    assert asked['session']['status'] == 0, 'STOP: the start attempt did not count as his active desktop session'
    start = asked['start']
    assert start['status'] != 0 and re.search(r'access denied|interactive authentication required|permission denied',
                                               start['stderr'], re.I), \
        'STOP: daily user could start the check unit'


HOLD_LOCK = '''import json, pathlib, subprocess, time
code="import fcntl,pathlib,time; lock=open('/run/ares-owner.lock','a'); fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB); " \\
     "pathlib.Path('/run/aresos-walk-lock-ready').touch(); time.sleep(600)"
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


def check_receipt(mode, receipt):
    _, _, automatic, stages = ROUTES[mode]
    assert receipt['status'] == 'passed' and receipt['mode'] == mode
    assert receipt['stages'] == list(stages), 'STOP: release receipt has missing or unexpected stages'
    assert receipt['after_start_check'] is automatic and receipt['protected_disk_audits'] is True
    assert receipt['times'] and all(row['status'] == 'passed' and row['seconds'] >= 0 for row in receipt['times'])


def rehearsal(vm, mode, audit, media, password, hashed, daily_password, version_2, prepared, route, candidate):
    state = baseline.reach(vm, audit, media, password, hashed, daily_password, version_2, prepared,
                           stop_at=route.before.number)
    stages = UpdateWalk(vm, audit, password, hashed, daily_password, prepared, route, candidate, state).run()
    receipt = dict(status='passed', mode=mode, **registry_auth.baseline_run(),
                   historical_registry=prepared.registry, registry=getattr(prepared, 'candidate_registry', None),
                   equality=candidate['equality'], tools=candidate['fingerprint'],
                   source=route.before.reference, target=route.after.reference, stages=stages,
                   after_start_check=route.checks_after_start, times=prepared.times.stages, protected_disk_audits=True)
    check_receipt(mode, receipt)
    vm.td.save(mode, receipt)
