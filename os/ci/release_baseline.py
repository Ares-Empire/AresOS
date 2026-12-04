"""The signed, historical route that supplies the starting disks for package 375."""

import contextlib
import json
import pathlib
import subprocess
import time
from types import SimpleNamespace

import current_release
import registry_auth
import release28_walk as r28
import release29_walk as r29
import stock_image
import tools_local

V7_COMMIT = 'c9d9a57f0207e847f41f4079d8ec50efe11ad09d'
V7_FINGERPRINT = '4b35243c8390b275fb94a7648d81fecb2078b54213d7e28ebfe7c81def3999c8'
V7_TREE = 'f8bff81e6629d0a8093705e506b7b62135c4687e'
R29_DIGEST = 'c00eda36a96459f8528ea47df9b26c372ca0f23c445a28e2f6b0d3d914949ebb'
V7_PATHS = (*r28.BOUND, r28.GUIDE)


def git_rows(head, paths, source='.'):
    rows = r28.git('ls-tree', '-z', head, '--', *paths, source=source).decode().split('\0')[:-1]
    result = {}
    for row in rows:
        fields, path = row.split('\t', 1)
        mode, kind, object_id = fields.split()
        result[path] = dict(mode=mode, kind=kind, object=object_id)
    assert set(result) == set(paths), 'STOP: a bound checkout path is missing'
    return result


def append_checkout(repo, branch, parent, head, paths, source='.'):
    """Keep the source objects and modes in a small guest repository."""
    rows = git_rows(head, paths, source)
    objects = [value['object'] for value in rows.values()]
    listing = r28.git('rev-list', '--objects', *objects, source=source)
    pack = r28.git('pack-objects', '--stdout', data=b''.join(line.split(b' ')[0] + b'\n'
                                                           for line in listing.splitlines()), source=source)
    r28.git('index-pack', '--stdin', data=pack, source=repo)
    root = None
    for path, row in rows.items():
        root = r28.put(repo, root, path.split('/'), (row['mode'], row['kind'], row['object']))
    made = r28.git('commit-tree', root, '-p', parent, '-m', 'Rehearsal checkout for ' + head,
                   env=tools_local.STANDIN_ENV, source=repo).decode().strip()
    r28.git('update-ref', 'refs/heads/' + branch, made, source=repo)
    assert git_rows(made, paths, repo) == rows, 'STOP: the guest checkout differs from the source'
    return made, rows


def archive(repo, destination, branch):
    r28.git('bundle', 'create', str(destination.resolve()), branch, source=repo)
    return destination


def released_v7(directory, historical, record):
    directory.mkdir()
    repo = directory / 'stand-in.git'
    subprocess.run(['git', 'clone', '--quiet', '--bare', str(historical['repository']), str(repo)], check=True)
    v5 = historical['commits']['announced']
    made, rows = append_checkout(repo, 'main', v5, V7_COMMIT, V7_PATHS)
    assert rows['os/owner-tools']['object'] == V7_TREE, 'STOP: released v7 tree differs'
    show = lambda path: r28.git('show', made + ':' + path, source=repo)
    assert show('os/manifest/release.json') == show(r29.PAYLOAD + '/release.json') == record
    assert r29.sha256(show(r29.PAYLOAD + '/SHA256SUMS')) == V7_FINGERPRINT
    assert json.loads(show('os/owner-tools/history.json'))['tools_version'] == 7
    return dict(repository=repo, bundle=archive(repo, directory / 'stand-in.bundle', 'main'),
                commits=dict(announced=made), trees=dict(announced=V7_TREE),
                variants=dict(announced=(V7_FINGERPRINT, 7)), fingerprint=V7_FINGERPRINT, version=7,
                commands=json.loads(show('os/owner-tools/commands.json')))


class Times:
    def __init__(self, td, mode):
        self.td, self.mode, self.stages = td, mode, []

    @contextlib.contextmanager
    def stage(self, name):
        row = dict(stage=name, started=time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()), status='stopped')
        self.stages.append(row)
        start = time.monotonic()
        try:
            yield
            row['status'] = 'passed'
        finally:
            row['seconds'] = round(time.monotonic() - start, 3)
            row['finished'] = time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())
            self.td.save(self.mode + '-timings', self.stages)


def record_29():
    raw = current_release.previous_bytes()
    assert raw == pathlib.Path(r29.RECORD).read_bytes(), 'STOP: baseline must start from the pinned release 29 record'
    assert raw == r28.git('show', V7_COMMIT + ':os/manifest/releases/29.json')
    assert json.loads(raw)['reference'] == registry_auth.BASELINE_IMAGE + '@sha256:' + R29_DIGEST
    return raw


def check_registry(registry, records, run):
    # The historical checker pins 13/27/28. R29 was pinned by the published v7 tree above.
    old_targets = {key: records[key] for key in ('13', '27', '28')}
    r28_rows = [row for row in registry['targets'] if row['version'] != '29']
    registry_auth.check_baseline_registry(dict(registry, targets=r28_rows), old_targets, run)
    rows_29 = [row for row in registry['targets'] if row['version'] == '29']
    row, = rows_29
    release = json.loads(records['29'])
    assert row == dict(version='29', record_sha256=r29.sha256(records['29']), **registry_auth.candidate_row(release),
                       registry_digest='sha256:' + R29_DIGEST, signature_sha256=row['signature_sha256'])
    registry_auth.check_candidate_registry(dict(status='passed', **run, visibility='private', auth_kind='job-token',
        owner_token_used=False, **registry_auth.candidate_row(release), signature_sha256=row['signature_sha256']), release, run)


def signed_history():
    """The released records, with the host's signature proof of this very run."""
    records = {**registry_auth.historical_records(), '29': record_29()}
    registry = r29.read_json(pathlib.Path('evidence/release-baseline-registry.json'))
    check_registry(registry, records, registry_auth.baseline_run())
    return records, registry


def prepare(vm, mode='release-baseline'):
    records, registry = signed_history()
    tools, commands = r29.historical_tools(vm, records)
    base = stock_image.base()['reference']
    assert all(json.loads(raw)['base'] == base for raw in records.values())
    historical = r28.standin_origin(vm.td.WORK / 'stand-in-28', records['28'])
    assert historical['fingerprint'] == r29.TOOLS_V5 and r28.real_commit(r29.TOOLS_V5_COMMIT, historical)['equal']
    v7 = released_v7(vm.td.WORK / 'stand-in-375-v7', historical, records['29'])
    tools[7] = dict(version=7, fingerprint=V7_FINGERPRINT, commit=V7_COMMIT, tree=V7_TREE, release='29')
    return SimpleNamespace(records=records, tools=tools, commands=commands, historical=historical, v7=v7,
                           iso=r29.installer_download(vm.td.LIVE), registry=registry, times=Times(vm.td, mode),
                           inputs=inputs() if mode == 'release-baseline' else None)


def console_login(vm, guest, password, stage, commands):
    vm.keyboard(guest, stage, 'de')
    console = vm.Console(guest, commands=commands)
    console.login(password, stage)
    console.become_root(password, stage)
    return console


def reach(vm, audit, media, password, hashed, daily_password, version_2, prepared, *, stop_at):
    """Return the confirmed historical deployment identities, with the VM off."""
    td, times, v7 = vm.td, prepared.times, prepared.v7
    old, r27, r28_ref, r29_ref = (json.loads(prepared.records[n])['reference'] for n in ('13', '27', '28', '29'))
    with times.stage('history-through-r28-staging'):
        route, staged, _, _ = r28.stage_update(vm, audit, media, password, hashed, daily_password, version_2, r27,
            r28_ref, prepared.historical, commands=prepared.commands, bootstrap=SimpleNamespace(**r28.bootstrap_of()),
            timing=times.stage)
    assert (route['old'], route['new']) == (old, r27)
    stock, stock_digest = route['stock'], route['stock_digest']
    assert stock_digest == stock_image.base()['digest']
    d27, d28, d29 = (ref.split('@')[1] for ref in (r27, r28_ref, r29_ref))
    order = [d28, d27, stock_digest]
    stage = 'history-r28-v7'
    with times.stage(stage):
        guest = td.start_installed(password, hashed, stage)
        try:
            console, _ = r28.confirm_boot(vm, guest, password, route, r28_ref,
                commands=prepared.commands[5], before_check=r29.terminal)
            identities = r29.shape(vm, guest, stage + '-confirmed', stock, order, d28, {key: staged[key] for key in order})
            r29.installed_v5(vm, guest)
            walk = r29.CandidateWalk(vm, guest, daily_password, v7, bootstrap=SimpleNamespace(**r28.bootstrap_of()))
            walk.setup(stage)
            messages = walk.routine(stage + '-install', 'announced')
            assert 'Tools updated from version 5 to 7' in messages
            installed = r29.installed_tools(vm, guest, stage + '-installed', V7_FINGERPRINT, V7_COMMIT)
            r29.shape(vm, guest, stage + '-v7-only', stock, order, d28, identities)
            if stop_at == '29':
                with times.stage('history-r29-staging'):
                    console.commands = v7['commands']
                    console.select()
                    lines = vm.result_lines(console.run('update', 'history-r29-update'))
                    assert 'Signed exact release staged ' + r29_ref in lines
                    assert 'Older AresOS ' + r27 + ' is removed when the update finishes at shutdown' in lines
                    staged = r29.shape(vm, guest, 'history-r29-staged', stock, [d29, *order], d28, identities, staged=True)
                    r29.save_gate(vm, guest, 'history-r29-reboot')
                    guest.media_absent('history-r29-reboot')
                    console.run('reboot', 'history-r29-reboot')
        finally:
            vm.finish(guest, audit, stage)
    if stop_at == '29':
        stage = 'history-r29-confirmed'
        with times.stage(stage):
            guest = td.start_installed(password, hashed, stage)
            try:
                order = [d29, d28, stock_digest]
                identities = r29.shape(vm, guest, stage, stock, order, d29, {key: staged[key] for key in order})
                console, lines = r29.boot_console(vm, guest, password, stage, v7['commands'])
                r29.confirm(vm, guest, console, stage, lines, 'Update', r29_ref, order, v7)
                installed = r29.installed_tools(vm, guest, stage + '-installed', V7_FINGERPRINT, V7_COMMIT)
            finally:
                vm.finish(guest, audit, stage)
    assert r29.served_webui(td.EVIDENCE) == r29.ui_hashes()
    return SimpleNamespace(stock=stock, order=order, identities=identities, installed=installed)


def input_paths():
    # The old binding also named the entire workflow and the prospective bundle. This route reads the
    # historical commands from their pinned Git objects and uses no candidate checkout or host receipt.
    return sorted(r29.baseline_paths() - {'.github/workflows/os-image.yml', 'os/owner-tools/owner.py'} | {
        'os/ci/release_baseline.py', r29.RECORD, 'os/ci/current_release.py',
        'os/ci/current-release.json',
        'os/ci/installer_webui.py', 'os/ci/checkout_sources.py',
    })


def inputs():
    return [dict(path=path, sha256=r29.sha256(pathlib.Path(path).read_bytes())) for path in input_paths()]


def write_receipt(vm, prepared, state):
    assert prepared.inputs == inputs(), 'STOP: historical walk inputs changed during this run'
    receipt = dict(status='passed', **registry_auth.baseline_run(), registry=prepared.registry, inputs=prepared.inputs,
        iso=prepared.iso, webui=r29.served_webui(vm.td.EVIDENCE), tools=list(prepared.tools.values()),
        booted=json.loads(prepared.records['29'])['reference'], deployments=state.order, identities=state.identities,
        stock_pinned=True, transaction_idle=True, retired=json.loads(prepared.records['27'])['reference'],
        tools_phase=state.installed['phase'], outcome_pending=False, protected_disk_audits=True,
        times=prepared.times.stages)
    check_receipt(vm, receipt)
    vm.td.save('release-baseline', receipt)


def final_windows_audits(vm, audit, times):
    with times.stage('final-windows-audits'):
        vm.td.marker(audit, 'release-final-windows')
        vm.td.marker(audit, 'release-final-detached-windows', detached=True)


def rehearsal(vm, audit, media, password, hashed, daily_password, version_2, prepared):
    state = reach(vm, audit, media, password, hashed, daily_password, version_2, prepared, stop_at='29')
    final_windows_audits(vm, audit, prepared.times)
    write_receipt(vm, prepared, state)


def check_receipt(vm, receipt):
    """Check a passing baseline on unchanged historical inputs, even after a candidate edit."""
    assert receipt['status'] == 'passed' and receipt['inputs'] == inputs(), 'STOP: rerun the historical baseline'
    old = registry_auth.historical_records()
    r29_raw = record_29()
    release = json.loads(r29_raw)
    run = {key: receipt[key] for key in ('commit', 'run_id', 'attempt')}
    check_registry(receipt['registry'], dict(old, **{'29': r29_raw}), run)
    tools, _ = r29.historical_tools(vm, dict(old, **{'29': r29_raw}))
    assert receipt['tools'] == [*tools.values(), dict(version=7, fingerprint=V7_FINGERPRINT, commit=V7_COMMIT,
                                                   tree=V7_TREE, release='29')]
    expected = [release['reference'].split('@')[1], json.loads(old['28'])['reference'].split('@')[1],
                stock_image.base()['digest']]
    assert receipt['booted'] == release['reference'] and receipt['deployments'] == expected
    assert set(receipt['identities']) == set(expected)
    assert all(receipt[key] is True for key in ('stock_pinned', 'transaction_idle', 'protected_disk_audits'))
    assert receipt['outcome_pending'] is False and receipt['tools_phase'] == 'complete'
    assert receipt['retired'] == json.loads(old['27'])['reference']
    assert receipt['iso'] == {key: vm.td.LIVE[key] for key in ('filename', 'sha256', 'bytes')}
    assert receipt['webui'] == r29.ui_hashes()
    times = receipt['times']
    assert times and all(row['status'] == 'passed' and row['seconds'] >= 0 for row in times)


if __name__ == '__main__':
    import sys
    import owner_vm

    action, path = sys.argv[1:]
    assert action == 'check-receipt'
    check_receipt(owner_vm, r29.read_json(pathlib.Path(path)))
    print('PASS baseline receipt matches the historical inputs')
